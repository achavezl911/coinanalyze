"""Los escalones de 2^(k/2) USD de los tamanos del order-flow y la forma de lo que le falta a un dia (L3b). Salio de
app/orderflow.py tal cual (K132: aquel no puede pasar de 2000 lineas); no escribe ninguna tabla. FALTA_TAMANO_SQL
y JUICIO_TAMANO_SQL vinieron despues (CIN-1), y juzga_dia y PENDIENTES_TAMANO_SQL tambien (CIN1-R), por lo mismo. Se importa tambien desde app.orderflow."""

from __future__ import annotations

import logging
import math
import os
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from fractions import Fraction
from typing import Any

from app.orderflow_cobertura import AJENOS

LOGGER = logging.getLogger("app.orderflow")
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


# --------------------------------------------------------------------------------------------- los dias del umbral
DIAS_SEMANA = 7
COMPLETO = Decimal("0.98")  # V-12: la COBERTURA_MINIMA de app/metrics.py; el colector no carga ese modulo por una cifra
DIAS_ATRAS = 14  # CAP-10: hasta donde se buscan los DIAS_SEMANA dias completos
ESPERA_MARCA = timedelta(days=2)  # un dia cerrado hace menos puede estar aun sin sumar: se le espera
# Los escalones de unos dias de un activo, por venue; y cuantos de esos dias tienen su histograma.
ESCALONES_SQL = """
SELECT t.venue, t.escalon, sum(t.usd) AS usd
  FROM orderflow_tamano t
 WHERE t.symbol = $1 AND t.dia = ANY($2::date[])
 GROUP BY 1, 2"""
DIAS_COMPLETOS_SQL = """
SELECT count(*) FROM orderflow_tamano_hecha
 WHERE symbol = $1 AND dia = ANY($2::date[]) AND NOT perdida"""
# CAP-10 · los USD del histograma y los de orderflow_minuto, por dia de [$2, $3) y tipo. Lo que se repone de un hueco entra en los
# minutos y no en la cinta de la que sale el histograma: un dia reparado se queda corto y su marca no lo dice.
CUADRE_TAMANO_SQL = """
WITH h AS (
    SELECT dia, venue = ANY($4::text[]) AS spot, sum(usd) AS usd FROM orderflow_tamano
     WHERE symbol = $1 AND dia >= $2::date AND dia < $3::date GROUP BY 1, 2
), m AS (
    SELECT (ts AT TIME ZONE 'UTC')::date AS dia, venue = ANY($4::text[]) AS spot, sum(compra_usd + venta_usd) AS usd
      FROM orderflow_minuto
     WHERE symbol = $1 AND ts >= $2::date::timestamp AT TIME ZONE 'UTC' AND ts < $3::date::timestamp AT TIME ZONE 'UTC'
     GROUP BY 1, 2
)
SELECT m.dia, m.spot, coalesce(h.usd, 0) AS histograma, m.usd AS minuto
  FROM m LEFT JOIN h ON h.dia = m.dia AND h.spot = m.spot
 ORDER BY 1, 2"""
SEGUNDOS_DIA_SQL = """
SELECT (ts AT TIME ZONE 'UTC')::date AS dia, venue = ANY($4::text[]) AS spot, sum(segundos) AS segundos
  FROM orderflow_cobertura
 WHERE symbol = $1 AND ts >= $2::date::timestamp AT TIME ZONE 'UTC' AND ts < $3::date::timestamp AT TIME ZONE 'UTC'
 GROUP BY 1, 2"""
_DICHO: dict[str, str] = {}  # activo -> lo ultimo que se dijo de sus dias: la cuenta se repite cada hora y el journal no


def umbral_movil() -> bool:
    """CAP-10 · APAGADO salvo ORDERFLOW_UMBRAL_7_DIAS=1. Calibrar mueve los umbrales de arranque mas de un 20 % en lo que se pinta
    (hasta +281 % de ordenes muy grandes en el perpetuo de BTC, y -70 % de grandes en el contado de ETH, con tres dias de cinta): encenderlo es
    decision del operador."""
    return os.environ.get("ORDERFLOW_UMBRAL_7_DIAS") == "1"


def umbral_calibra() -> bool:
    """CTR1-N8 · El umbral no cambia solo: lo calibra la regla de la semana natural (ORDERFLOW_UMBRAL_SEMANA=1) o la de los 7 ultimos dias
    completos (umbral_movil), y sin ninguna de las dos sigue el vigente. La de la semana estaba siempre en marcha, y el primer lunes con siete
    dias enteros movia lo mismo que la otra sin que nadie lo decidiera."""
    return umbral_movil() or os.environ.get("ORDERFLOW_UMBRAL_SEMANA") == "1"


async def _incompletos(conn: Any, activo: str, a: date, b: date) -> dict[date, str]:
    """Por que no cuenta cada dia de [a, b); '' si esta completo. Completo (V-12): su histograma tiene COMPLETO de los USD de
    orderflow_minuto y se oyo COMPLETO de sus segundos, en perp y en spot."""
    from app.orderflow import MERCADOS, VENUES_SPOT  # tarde: app.orderflow importa este modulo
    spot = [v for v in MERCADOS if v in VENUES_SPOT]
    marcas = {f["dia"]: f["perdida"] for f in await conn.fetch(
        "SELECT dia, perdida FROM orderflow_tamano_hecha WHERE symbol = $1 AND dia >= $2 AND dia < $3", activo, a, b)}
    usd = {(f["dia"], f["spot"]): f for f in await conn.fetch(CUADRE_TAMANO_SQL, activo, a, b, spot)}
    oidos = {(f["dia"], f["spot"]): f["segundos"] for f in await conn.fetch(SEGUNDOS_DIA_SQL, activo, a, b, spot)}
    out: dict[date, str] = {}
    for dia in (a + timedelta(days=i) for i in range((b - a).days)):
        mal = [] if marcas.get(dia) is False else ["sin_sumar" if marcas.get(dia) is None else "perdido"]
        for tipo, es_spot, n in () if mal else (("perp", False, len(MERCADOS) - len(spot)), ("spot", True, len(spot))):
            f, s = usd.get((dia, es_spot)), oidos.get((dia, es_spot))
            if f is None or f["histograma"] < COMPLETO * f["minuto"]:
                mal.append(f"{tipo}:sin_minutos" if f is None else f"{tipo}:usd={100 * f['histograma'] / f['minuto']:.2f}%")
            if s is None or s < COMPLETO * 86400 * n:
                mal.append(f"{tipo}:sin_cobertura" if s is None else f"{tipo}:segundos={100 * s / (86400 * n):.2f}%")
        out[dia] = "+".join(mal)
    return out


async def dias_del_umbral(conn: Any, activo: str, hoy: date) -> tuple[date, datetime, list[date]]:
    """CAP-10 · (corte, desde, dias): los DIAS_SEMANA dias completos mas recientes de los DIAS_ATRAS anteriores a `corte`, el primer dia
    de esta semana (desde el lunes) en que ya los hay. Asi el U sigue cambiando una vez por semana y, con la semana anterior entera,
    sale lo mismo que con la regla de la semana natural. Menos de DIAS_SEMANA: no los hay, y el U de antes sigue. Un dia recien cerrado
    que aun no se ha sumado se espera, para que no decida la hora de la vuelta. `desde` no pasa de ayer, que es lo
    que la cinta puede volver a sumar con el suelo nuevo."""
    lunes = hoy - timedelta(days=hoy.weekday())
    mal = await _incompletos(conn, activo, lunes - timedelta(days=DIAS_ATRAS), hoy)
    corte, dias, espera = lunes, [], False
    for corte in (lunes + timedelta(days=i) for i in range((hoy - lunes).days + 1)):
        dias, espera = [], False
        for dia in (corte - timedelta(days=i) for i in range(1, DIAS_ATRAS + 1)):
            if espera := mal[dia] == "sin_sumar" and hoy - dia <= ESPERA_MARCA:
                break
            if not mal[dia]:
                dias.append(dia)
            if len(dias) == DIAS_SEMANA:
                break
        if espera or len(dias) == DIAS_SEMANA:
            break
    fuera = ",".join(f"{d.isoformat()}({x})" for d, x in sorted(mal.items()) if x and corte - timedelta(days=DIAS_ATRAS) <= d < corte)
    texto = (f"corte={corte.isoformat()} usa={','.join(d.isoformat() for d in sorted(dias)) or '-'} fuera={fuera or '-'}"
             + ("" if len(dias) == DIAS_SEMANA else f" hay={len(dias)} de {DIAS_SEMANA}: "
                + ("se espera al dia que falta por sumar" if espera else "el umbral sigue como estaba")))
    if _DICHO.get(activo) != texto:
        _DICHO[activo] = texto
        LOGGER.info("orderflow_umbral_dias symbol=%s %s", activo, texto)
    desde = max(corte, hoy - timedelta(days=1))
    return corte, datetime(desde.year, desde.month, desde.day, tzinfo=UTC), sorted(dias)
