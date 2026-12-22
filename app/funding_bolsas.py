"""T57 · FUNDING, BASE Y CARRY POR BOLSA: lo que sirven /api/funding/bolsas, /api/base/trimestrales y /api/carry/bolsas.

Describe, no aconseja. Lo medido (investigacion/2026-12-trading12/tdisc, T57) y lo que por eso NO se dice aqui: el funding no
adelanta lo que hara el precio; el corto solo para cobrar un funding alto perdio dinero; el carry (contado + corto) esta SIN
CALIBRAR; y las dos bolsas marcan signo distinto en un 10-25 % de los pagos, asi que no hay «media del mercado».

UNIDADES. funding_pago.tasa es la fraccion de UN pago. Aqui todo va en % por 8 h con el intervalo REAL de ese pago:
tasa x 100 x 8 / horas. Lo cobrado es la suma de las tasas tal cual. Positivo: pagan los largos.

SOLO LO SABIDO EN `ahora`: cada consulta corta por la hora del dato y por la de recepcion. Lo que falta es null con su
motivo; una ventana a la que le falta un pago no tiene ni media ni suma."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

import asyncpg

from app.funding_pago import GRACIA, HORA, NOMBRE, VENUES, intervalos

SIN_CALIBRAR = "SIN CALIBRAR"
DIAS_MEDIA = 3
DIAS_PERCENTIL, PAGOS_PERCENTIL = 90, 90
PREVISTO_VIEJO_S = 600.0  # DISENO.md, seccion 5: open interest y funding, 10 min


@dataclass(frozen=True)
class Cobro:
    ts: datetime
    tasa: float
    horas: int | None  # las reales desde el pago anterior; None si no se sabe

    @property
    def ocho(self) -> float | None:
        return None if self.horas is None else self.tasa * 100 * 8 / self.horas


# ------------------------------------------------------------------------------------------------ nucleo puro
def completa(filas: list[tuple[datetime, float, int | None]]) -> list[Cobro]:
    """El intervalo guardado al recibir el pago; donde entonces no se sabia, el que ya dicen los pagos conocidos."""
    if all(f[2] is not None for f in filas):
        return [Cobro(*f) for f in filas]
    ahora_se_sabe = intervalos([f[0] for f in filas])
    return [Cobro(ts, tasa, h if h is not None else d) for (ts, tasa, h), d in zip(filas, ahora_se_sabe, strict=True)]


def tocaba(pagos: list[Cobro]) -> datetime | None:
    """Cuando toca el pago siguiente al ultimo conocido, al ritmo de ahora."""
    ritmo = next((p.horas for p in reversed(pagos) if p.horas is not None), None)
    return None if ritmo is None else pagos[-1].ts + ritmo * HORA


def atrasado(pagos: list[Cobro], ahora: datetime) -> str | None:
    toca = tocaba(pagos)
    if toca is None:
        return "no se sabe cada cuanto paga: hay un solo pago guardado o les falta uno en medio"
    return f"falta el pago de {_hora(toca)}" if toca + GRACIA <= ahora else None


def ventana(pagos: list[Cobro], ahora: datetime, dias: int) -> tuple[list[Cobro], str | None]:
    """Los pagos de (ahora - dias, ahora] y, si no cubren la ventana entera, por que."""
    dentro = [p for p in pagos if ahora - timedelta(days=dias) < p.ts <= ahora]
    if not dentro:
        return dentro, f"ningún pago en los últimos {dias} días"
    # horas = lo que va desde el pago anterior: si todas se saben, no falta ninguno en medio y el de antes ya es de fuera
    sin = sum(1 for p in dentro if p.horas is None)
    if sin:
        return dentro, f"{sin} de {len(dentro)} pagos sin intervalo sabido: puede faltar alguno en la ventana"
    return dentro, atrasado(pagos, ahora)


def media_8h(pagos: list[Cobro]) -> float:
    """% por 8 h de una ventana entera: lo pagado entre las horas que cubre."""
    return sum(p.tasa for p in pagos) * 100 * 8 / sum(p.horas for p in pagos if p.horas is not None)


def percentil(pagos: list[Cobro], ahora: datetime) -> tuple[float | None, int, str | None]:
    """El puesto del ultimo pago entre los de 90 dias, el incluido (los iguales cuentan la mitad), y con cuantos."""
    valores = [p.ocho for p in pagos if ahora - timedelta(days=DIAS_PERCENTIL) < p.ts <= ahora and p.ocho is not None]
    n, ultimo = len(valores), pagos[-1].ocho
    if ultimo is None:
        return None, n, "el último pago no tiene intervalo sabido"
    if n < PAGOS_PERCENTIL:
        return None, n, f"sin calibrar: {n} pagos en {DIAS_PERCENTIL} días, hacen falta {PAGOS_PERCENTIL}"
    menos = sum(1 for v in valores if v < ultimo)
    return 100.0 * (menos + sum(1 for v in valores if v == ultimo) / 2) / n, n, None




# ------------------------------------------------------------------------------------------------ formatos
def _hora(ts: datetime | None) -> str | None:
    return None if ts is None else ts.astimezone(UTC).isoformat().replace("+00:00", "Z")


def _r(v: float | None, decimales: int = 6) -> float | None:
    return None if v is None else round(v, decimales) + 0.0  # + 0.0: que un -0.0 no salga


def _es(v: float, decimales: int) -> str:
    return f"{v + 0.0:.{decimales}f}".replace(".", ",")


def _junta(partes: list[str]) -> str:
    return partes[0] if len(partes) == 1 else f"{', '.join(partes[:-1])} y {partes[-1]}"


# ------------------------------------------------------------------------------------------------ las lecturas
PAGOS_SQL = """
SELECT venue, ts, tasa::float8 AS tasa, intervalo_h FROM funding_pago
 WHERE venue = ANY($1::text[]) AND symbol = $2 AND ts > $3 AND ts <= $4 AND recibido <= $4
 ORDER BY venue, ts"""
# La ventana de una hora acota las particiones: sin ella, una bolsa sin filas recorreria los 90 dias de su simbolo.
VIVO_SQL = """
SELECT v.venue, d.ts, d.marca::float8 AS marca, d.indice::float8 AS indice, d.funding_previsto::float8 AS previsto,
       d.funding_proximo
  FROM unnest($1::text[]) WITH ORDINALITY AS v(venue, n)
  JOIN LATERAL (SELECT * FROM derivados_vivo x WHERE x.symbol = $2 AND x.venue = v.venue
                   AND x.ts > $3::timestamptz - interval '1 hour' AND x.ts <= $3 AND x.recibido <= $3
                 ORDER BY x.ts DESC LIMIT 1) d ON true
 ORDER BY v.n"""


async def pagos_por_bolsa(conn: asyncpg.Connection, symbol: str, ahora: datetime, desde: datetime) -> dict[str, list[Cobro]]:
    por: dict[str, list[tuple[datetime, float, int | None]]] = {}
    for f in await conn.fetch(PAGOS_SQL, list(VENUES), symbol, desde, ahora):
        por.setdefault(f["venue"], []).append((f["ts"], f["tasa"], f["intervalo_h"]))
    return {v: completa(filas) for v, filas in por.items()}


def _previsto(fila: Any, pagos: list[Cobro], ahora: datetime) -> tuple[dict[str, Any], str | None]:
    """El funding que la bolsa preve para su proximo pago, a 8 h, y por que no si no se puede decir."""
    vacio = {"previsto_8h_pct": None, "previsto_hora": None, "falta_min": None}
    if fila is None:
        return vacio, "previsto: esta bolsa no tiene captura en vivo en la última hora"
    edad = (ahora - fila["ts"]).total_seconds()
    fuera = {**vacio, "previsto_hora": _hora(fila["ts"])}
    if edad > PREVISTO_VIEJO_S:
        return fuera, f"previsto: el último es de hace {edad:.0f} s (tope {PREVISTO_VIEJO_S:.0f})"
    falta = (fila["funding_proximo"] - ahora).total_seconds() / 60
    if falta <= 0:
        return fuera, "previsto: la hora de su pago ya pasó"
    fuera["falta_min"] = round(falta, 1)
    horas, resto = divmod(fila["funding_proximo"] - pagos[-1].ts, HORA)
    if resto or not 1 <= horas <= 8:
        return fuera, "previsto: el pago anterior al que se prevé no está guardado y no se sabe su intervalo"
    return {**fuera, "previsto_8h_pct": _r(fila["previsto"] * 100 * 8 / horas)}, None


async def funding_bolsas(conn: asyncpg.Connection, symbol: str, ahora: datetime) -> dict[str, Any]:
    por = await pagos_por_bolsa(conn, symbol, ahora, ahora - timedelta(days=DIAS_PERCENTIL + 5))
    vivo = {f["venue"]: f for f in await conn.fetch(VIVO_SQL, list(VENUES), symbol, ahora)}
    bolsas, sin_dato, al_dia = [], [], {}
    for v in VENUES:
        pagos = por.get(v)
        if not pagos:
            sin_dato.append({"venue": v, "motivo": "ningún pago guardado en funding_pago"})
            continue
        ultimo, tarde = pagos[-1], atrasado(pagos, ahora)
        if tarde:
            sin_dato.append({"venue": v, "motivo": tarde})
        elif ultimo.ocho is not None:
            al_dia[v] = ultimo.ocho
        dentro, no_media = ventana(pagos, ahora, DIAS_MEDIA)
        puesto, n, no_puesto = percentil(pagos, ahora)
        previsto, no_previsto = _previsto(vivo.get(v), pagos, ahora)
        no_ultimo = None if ultimo.ocho is not None else "último pago: no se sabe su intervalo (falta el anterior o acaba de cambiar)"
        bolsas.append({
            "venue": v, "ultimo_pago_8h_pct": _r(ultimo.ocho), "hora": _hora(ultimo.ts), "intervalo_h": ultimo.horas, **previsto,
            "media_3d_8h_pct": None if no_media else _r(media_8h(dentro)), "media_3d_n": len(dentro),
            "percentil_90d": _r(puesto, 1), "n": n, "clase": "DESCRIPTIVO" if puesto is not None else SIN_CALIBRAR,
            "motivos": [m for m in (no_ultimo, no_media and f"media de 3 días: {no_media}",
                                    no_puesto and f"percentil: {no_puesto}", no_previsto) if m],
        })
    signos = {v > 0 for v in al_dia.values() if v}
    distinto = len(signos) == 2 if len(al_dia) >= 2 else None
    frase = [f"Funding de {symbol}: "
             + (f"{_junta([f'{NOMBRE[v]} {_es(x, 4)} %' for v, x in al_dia.items()])} por 8 horas." if al_dia else "sin dato.")]
    frase += [f"{NOMBRE[s['venue']]}: sin dato ({s['motivo']})." for s in sin_dato]
    if distinto:
        frase.append("Las bolsas marcan signo distinto: no saques el signo de una sola.")
    frase.append("Medido, no dice qué hará el precio.")
    return {
        "symbol": symbol, "bolsas": bolsas,
        "diferencia_8h_pct": _r(max(al_dia.values()) - min(al_dia.values())) if len(al_dia) >= 2 else None,
        "signo_distinto": distinto, "sin_dato": sin_dato, "frase": " ".join(frase),
        "fuente": "funding_pago (historia pública de cada bolsa) y derivados_vivo (previsto)",
        "unidades": "% por 8 h con el intervalo real de cada pago; positivo, pagan los largos",
        "hora": _hora(ahora),
    }




