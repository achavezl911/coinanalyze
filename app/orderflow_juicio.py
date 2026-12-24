"""Los escalones de 2^(k/2) USD de los tamanos del order-flow y la forma de lo que le falta a un dia (L3b). Salio de
app/orderflow.py tal cual (K132: aquel no puede pasar de 2000 lineas); no escribe ninguna tabla. FALTA_TAMANO_SQL
y JUICIO_TAMANO_SQL vinieron despues (CIN-1), y juzga_dia y PENDIENTES_TAMANO_SQL tambien (CIN1-R), por lo mismo. Se importa tambien desde app.orderflow."""

from __future__ import annotations

import math
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from decimal import Decimal
from fractions import Fraction
from typing import Any

from app.orderflow_cobertura import AJENOS

ZERO = Decimal(0)
# L3b · lo que un dia necesita para poder juzgarse: sus 24 horas sumadas en orderflow_minuto y velas de sus minutos.
# `velas` son las que hay, las mismas que cuenta JUICIO_TAMANO_SQL; 0 si ninguna tiene volumen, que no pesan nada.
FALTA_TAMANO_SQL = """
SELECT ARRAY(SELECT to_char(h.ts AT TIME ZONE 'UTC', 'HH24')
               FROM generate_series($2::timestamptz, $2::timestamptz + interval '23 hours', interval '1 hour') h(ts)
              WHERE NOT EXISTS (SELECT 1 FROM orderflow_minuto_hecha d WHERE d.symbol = $1 AND d.ts = h.ts)
              ORDER BY h.ts) AS horas,
       (SELECT CASE WHEN max(v.volume) > 0 THEN count(*) ELSE 0 END FROM ohlcv v
         WHERE v.symbol = $3 AND v.interval = '1min' AND v.ts >= $2 AND v.ts < $2 + interval '24 hours'
           AND v.ts = date_trunc('minute', v.ts)) AS velas"""
# L3b · los datos del juicio, por venue: los segundos perdidos de cada minuto pesados con el volumen de la vela de 1 min
# del perpetuo de Binance (`con_vela`), los de los minutos sin vela sin pesar (`sin_vela`: juzga_dia les da el peso medio
# del dia), el volumen y el numero de velas, y los USD de las celdas. Un minuto sin fila de cobertura definitiva se
# perdio entero. El producto en numeric: el limite se compara exacto. Un minuto de AJENOS cuenta como lo dejo el vivo: su volumen
# repuesto no tiene cinta.
JUICIO_TAMANO_SQL = f"""
WITH ajenos AS MATERIALIZED ({AJENOS.format(symbol="$1", desde="$2::timestamptz", hasta="$2::timestamptz + interval '24 hours'")}
), velas AS MATERIALIZED (
    SELECT ts, volume::numeric * close::numeric AS usd FROM ohlcv
     WHERE symbol = $3 AND interval = '1min' AND ts >= $2::timestamptz AND ts < $2::timestamptz + interval '24 hours'
), oido AS MATERIALIZED (
    SELECT venue, ts, coalesce(a.segundos, c.segundos) AS segundos FROM orderflow_cobertura c LEFT JOIN ajenos a USING (venue, ts)
     WHERE symbol = $1 AND ts >= $2 AND ts < $2 + interval '24 hours' AND definitivo
), celdas AS MATERIALIZED (
    SELECT venue, sum(coalesce(a.usd, compra_usd + venta_usd)) AS usd FROM orderflow_minuto LEFT JOIN ajenos a USING (venue, ts)
     WHERE symbol = $1 AND ts >= $2 AND ts < $2 + interval '24 hours' GROUP BY venue
)
SELECT v.venue, coalesce(sum((60 - coalesce(o.segundos, 0)) * w.usd), 0) AS con_vela,
       coalesce(sum(60 - coalesce(o.segundos, 0)) FILTER (WHERE w.usd IS NULL), 0) AS sin_vela,
       coalesce(sum(w.usd), 0) AS volumen, count(w.usd) AS velas,
       coalesce((SELECT c.usd FROM celdas c WHERE c.venue = v.venue), 0) AS celdas,
       (SELECT count(*) FROM ajenos a WHERE a.venue = v.venue) AS ajenos
  FROM unnest($4::text[]) AS v(venue)
 CROSS JOIN generate_series($2, $2 + interval '1439 minutes', interval '1 minute') AS m(ts)
  LEFT JOIN velas w ON w.ts = m.ts
  LEFT JOIN oido o ON o.venue = v.venue AND o.ts = m.ts
 GROUP BY v.venue"""


def escalon(usd: Decimal) -> int:
    """El escalon k de una orden de `usd` dolares, exacto: 2^(k/2) <= usd < 2^((k+1)/2), o sea 2^k <= usd^2 < 2^(k+1).
    Es la referencia en Python de TAMANO_HORA_SQL."""
    cuadrado = Fraction(usd) ** 2
    k = math.floor(2 * math.log2(usd))
    while Fraction(2) ** k > cuadrado:
        k -= 1
    while Fraction(2) ** (k + 1) <= cuadrado:
        k += 1
    return k


def borde_usd(k: int) -> Decimal:
    """El borde inferior del escalon k redondeado al dolar (el CHECK de orderflow_umbral)."""
    return Decimal(round(2 ** (k / 2)))


def umbral_de(escalones: dict[int, Decimal], fraccion: Decimal) -> int | None:
    """El escalon mas ALTO tal que el volumen de ese escalon y los de encima llega a `fraccion` del total."""
    total = sum(escalones.values(), ZERO)
    if total <= 0:
        return None
    acumulado = ZERO
    for k in sorted(escalones, reverse=True):
        acumulado += escalones[k]
        if acumulado >= fraccion * total:
            return k
    return None  # inalcanzable: con todos los escalones el acumulado es el total


@dataclass(frozen=True)
class Falta:
    """Lo que le falta a un tipo o a un venue en un dia, en partes de 1 de su volumen estimado y por causa."""

    segundos: Fraction  # lo que paso sin que nadie escuchara
    cinta: Fraction  # lo que se oyo (esta en las celdas) y no llego a la cinta
    sin: tuple[str, ...] = ()  # venues mudos el dia entero, fuera de la cuenta de su tipo

    @property
    def total(self) -> Fraction:
        return self.segundos + self.cinta

    def __str__(self) -> str:
        return (f"{float(self.total) * 100:.3f}%(segundos={float(self.segundos) * 100:.3f},"
                f"cinta={float(self.cinta) * 100:.3f},pesa={'segundos' if self.segundos >= self.cinta else 'cinta'}"
                + (f",sin={'+'.join(self.sin)}" if self.sin else "") + ")")


def _texto_falta(por: dict[str, Falta | None], fallan: list[str]) -> str:
    """Los dos tipos siempre; de los venues, los que pasan de su limite o, si no pasa ninguno, el peor."""
    peores = [k for k in por if k not in ("perp", "spot")]
    venues = [k for k in peores if k in fallan] or peores[:1]
    return " ".join(f"{k}={por[k] or 'sin_volumen'}" for k in ("perp", "spot", *venues))

# Dias UTC cerrados sin marca. Desde la primera marca se detectan tambien los huecos entre marcas.
# Al arrancar, una hija creada de antemano no acredita que el activo ya se escuchara ese dia.
PENDIENTES_TAMANO_SQL = """
WITH activos AS (
    SELECT a.symbol, min(d.dia) + 1 AS desde
      FROM unnest($1::text[]) a(symbol)
      LEFT JOIN orderflow_tamano_hecha d ON d.symbol = a.symbol AND d.dia < $3::date
     GROUP BY a.symbol
)
SELECT a.symbol, h.ts
  FROM activos a,
       generate_series(least(a.desde, $2::date)::timestamp AT TIME ZONE 'UTC',
                       ($3::date - 1)::timestamp AT TIME ZONE 'UTC', interval '24 hours') h(ts)
 WHERE NOT EXISTS (SELECT 1 FROM orderflow_tamano_hecha d
                    WHERE d.symbol = a.symbol AND d.dia = (h.ts AT TIME ZONE 'UTC')::date)
   AND ((h.ts AT TIME ZONE 'UTC')::date >= a.desde
        OR EXISTS (SELECT 1 FROM orderflow_cinta c
                    WHERE c.symbol = a.symbol AND c.ts >= h.ts AND c.ts < h.ts + interval '24 hours')
        OR EXISTS (SELECT 1 FROM orderflow_cobertura c
                    WHERE c.symbol = a.symbol AND c.ts >= h.ts AND c.ts < h.ts + interval '24 hours')
        OR EXISTS (SELECT 1 FROM data_gap g WHERE g.feed = 'orderflow' AND g.symbol = a.symbol
                      AND g.status IN ('unresolved','unrecoverable')
                      AND g.start_ts < h.ts + interval '24 hours' AND g.end_ts > h.ts))
 ORDER BY h.ts DESC, a.symbol"""


def juzga_dia(filas: Iterable[Mapping[str, Any]], cinta: Mapping[str, Decimal], max_tipo: Decimal,
              max_venue: Decimal) -> tuple[dict[str, Falta | None], list[str]]:
    """L3b · Lo que le falta a un dia por tipo y por venue, y quien pasa de su limite (vacio: el dia cuenta).

    `filas` son las de JUICIO_TAMANO_SQL y `cinta`, los USD de la cinta por venue (el total del histograma). De cada venue:
      s      parte de su volumen perdida en los segundos sin escucha, pesados con el volumen de cada minuto;
      oido   el mayor de celdas y cinta: una cinta que pasa de las celdas no es una falta ni un credito;
      real   oido / (1 - s), lo que se habria oido con el dia entero.
    Le falta real * s + (celdas - cinta): asi lo que nadie oyo no se cuenta dos veces. Un tipo suma los USD de sus venues.
    Un venue mudo el dia entero (s = 1) no dice cuanto habria movido: le falta todo y su tipo se da sin el. None: nadie de
    ese tipo oyo una sola operacion, y entonces solo lo juzgan los segundos de sus venues."""
    from app.orderflow import tipo_venue  # tarde: app.orderflow importa este modulo
    por: dict[str, Falta | None] = {}
    usd: dict[str, list[Fraction]] = {"perp": [Fraction(0)] * 3, "spot": [Fraction(0)] * 3}
    mudos: dict[str, list[str]] = {"perp": [], "spot": []}
    venues: dict[str, Falta] = {}
    for f in filas:
        venue, tipo, dia = f["venue"], tipo_venue(f["venue"]), Fraction(f["volumen"])
        # Un minuto sin vela pesa la media de los que la tienen: dia / velas. El dia entero pesa entonces 1440 medias.
        s = (f["velas"] * Fraction(f["con_vela"]) + dia * f["sin_vela"]) / (86400 * dia)
        if s >= 1:
            mudos[tipo].append(venue)
            venues[venue] = Falta(Fraction(1), Fraction(0))
            continue
        celdas, en_cinta = Fraction(f["celdas"]), Fraction(cinta.get(venue, ZERO))
        real = max(celdas, en_cinta) / (1 - s)
        falta = max(celdas - en_cinta, Fraction(0))
        venues[venue] = Falta(s, falta / real if real else Fraction(0))
        usd[tipo] = [a + b for a, b in zip(usd[tipo], (real, real * s, falta), strict=True)]
    for tipo, (real, sin_oir, falta) in usd.items():
        por[tipo] = Falta(sin_oir / real, falta / real, tuple(sorted(mudos[tipo]))) if real else None
    por.update(sorted(venues.items(), key=lambda v: (-v[1].total, v[0])))
    fallan = [k for k, v in por.items()
              if v is not None and v.total > Fraction(max_venue if k in venues else max_tipo)]
    return por, fallan
