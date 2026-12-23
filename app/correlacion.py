"""T56-B · cómo se mueven juntas BTC, ETH y SOL.

Describe; no dice hacia dónde ni qué viene. Las reglas de los pares son las del estudio (investigacion/2026-12-trading12/tctxc): Pearson
de los retornos de 5 min del día UTC, un día vale desde 270 de sus 288 y la media de 30 días es la de Fisher y pide 25. Un retorno que
falta en una moneda falta en el par: no se rellena."""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from datetime import UTC, date, datetime, timedelta
from statistics import median
from typing import Any

import asyncpg

from app.config import WS_SYMBOL_MAP
from app.contexto_congelado import CORRELACION, congelado
from app.datos import correlacion_dia as datos

PASO, GRACIA = timedelta(minutes=5), timedelta(minutes=2)  # GRACIA: lo que tarda en llegar una vela cerrada antes de contarla como falta
DIA, RETORNOS_DIA = timedelta(days=1), 288
PARES = (("BTC", "ETH"), ("BTC", "SOL"), ("ETH", "SOL"))
HOY_MIN, DIA_MIN, MES, MES_MIN, ANO, ANO_MIN = 60, 270, 30, 25, 365, 30
FUENTE_VELAS = "ohlcv: velas de 5 min del perpetuo"


def _iso(t: datetime | None) -> str | None:
    return None if t is None else t.astimezone(UTC).isoformat().replace("+00:00", "Z")


def _coma(x: float, cifras: int = 2) -> str:
    return f"{x:.{cifras}f}".replace(".", ",")


def medianoche(d: date) -> datetime:
    return datetime(d.year, d.month, d.day, tzinfo=UTC)


# --------------------------------------------------------------------------------------------------------------- las cuentas
def z_de(r: float) -> float:
    """Fisher; una correlación de 1 exacto (dos series iguales) no se va al infinito."""
    return math.atanh(max(-0.999999, min(0.999999, r)))


def media_fisher(rs: Sequence[float]) -> float:
    return math.tanh(math.fsum(z_de(r) for r in rs) / len(rs))


def pearson(xs: Sequence[float], ys: Sequence[float]) -> float | None:
    """None si una de las dos no se movió: ahí la correlación no existe, no es 0 ni 1."""
    n = len(xs)
    if n < 2:
        return None
    mx, my = math.fsum(xs) / n, math.fsum(ys) / n
    sxx, syy = math.fsum((x - mx) ** 2 for x in xs), math.fsum((y - my) ** 2 for y in ys)
    if min(sxx, syy) <= 1e-24 * n:
        return None
    return max(-1.0, min(1.0, math.fsum((x - mx) * (y - my) for x, y in zip(xs, ys, strict=True)) / math.sqrt(sxx * syy)))


def intervalo(r: float, n: int, factor: float) -> tuple[float, float]:
    """El 95 % de Fisher, ensanchado por `factor`: lo que dio remuestrear los días de esa serie en el estudio."""
    ancho = 1.96 * factor / math.sqrt(n - 3)
    return math.tanh(z_de(r) - ancho), math.tanh(z_de(r) + ancho)


def percentil(x: float, otros: Sequence[float]) -> float:
    menores, iguales = sum(o < x for o in otros), sum(o == x for o in otros)
    return round(100 * (menores + iguales / 2) / len(otros), 1)


# ------------------------------------------------------------------------------------------------------------------ los pares
def esperados_hoy(t: datetime, ultima: datetime | None) -> int:
    """Cuántos retornos debería haber ya: las velas cerradas hace más de GRACIA, o hasta la última que llegó si es posterior."""
    cero = medianoche(t.date())
    llegadas = 0 if ultima is None else (ultima + PASO - cero) // PASO
    return max(0, (t - GRACIA - cero) // PASO, llegadas)


def par(a: str, b: str, dias: Mapping[date, Mapping[str, Any]], t: datetime, estudio: Mapping[str, Any], simbolo: str) -> dict[str, Any]:
    """`dias`: lo de cada día de ese par (corr, beta, n, ultima); el de hoy, hasta t. Un día sin fila no tuvo ni un retorno en las dos."""
    hoy = t.date()
    d = dias.get(hoy, {"corr": None, "beta": None, "n": 0, "ultima": None})
    esperados = esperados_hoy(t, d["ultima"])
    vale_hoy = d["n"] >= HOY_MIN and d["corr"] is not None
    motivo_hoy = None if vale_hoy else (
        f"sin dato: {d['n']} tramos de 5 min con las dos monedas; hacen falta {HOY_MIN}" if d["n"] < HOY_MIN
        else "sin dato: una de las dos no se movió, y ahí la correlación no existe")

    def valido(x: Mapping[str, Any] | None) -> bool:
        return x is not None and x["n"] >= DIA_MIN and x["corr"] is not None
    mes = [hoy - DIA * k for k in range(MES, 0, -1)]
    usados = [dias[x] for x in mes if valido(dias.get(x))]
    enteros = sum(x in dias and dias[x]["n"] == RETORNOS_DIA for x in mes)
    con_huecos = [{"dia": str(x), "n": n, "faltan": RETORNOS_DIA - n, "cuenta": valido(dias.get(x))}
                  for x in mes for n in [dias[x]["n"] if x in dias else 0] if n < RETORNOS_DIA]
    media = media_fisher([x["corr"] for x in usados]) if len(usados) >= MES_MIN else None
    ano = [x["corr"] for k in range(1, ANO + 1) if valido(x := dias.get(hoy - DIA * k))]
    puesto = percentil(d["corr"], ano) if vale_hoy and len(ano) >= ANO_MIN else None
    distancia = estudio["distancia_semana"]
    texto = [f"Hoy, {_coma(d['corr'])} con {d['n']} tramos de 5 min." if vale_hoy else "Hoy, sin dato.",
             f"Media de 30 días, {_coma(media)}; la semana siguiente se aparta de ella {_coma(distancia)} de media." if media is not None
             else "Media de 30 días, sin dato."]
    if puesto is not None and d["n"] < DIA_MIN:
        texto.append(f"El día va a medias: con {HOY_MIN} tramos cae en un extremo del año {round(100 * estudio['extremos_con_60_retornos'])} de cada 100 "
                     f"veces, y entero, {round(100 * estudio['extremos_con_288_retornos'])}.")
    return {
        "par": f"{a}-{b}", "del_simbolo": simbolo in (a, b),
        "hoy": {"corr": round(d["corr"], 4) if vale_hoy else None, "n": d["n"], "esperados": esperados, "faltan": max(0, esperados - d["n"]),
                "hasta": _iso(d["ultima"] and d["ultima"] + PASO), "motivo": motivo_hoy},
        "media30": {"corr": None if media is None else round(media, 4), "dias": MES, "usados": len(usados), "enteros": enteros,
                    "desde": str(mes[0]), "hasta": str(mes[-1]), "con_huecos": con_huecos,
                    "motivo": None if media is not None else f"sin dato: {len(usados)} de {MES} días valen; hacen falta {MES_MIN}"},
        "distancia_semana": {"valor": round(distancia, 3), "semanas": estudio["semanas"], "desde": estudio["desde"], "hasta": estudio["hasta"]},
        "beta": {"que": f"lo que se mueve {b} por cada 1 % de {a}", "hoy": round(d["beta"], 3) if vale_hoy else None,
                 "mediana30": round(median(x["beta"] for x in usados), 3) if media is not None else None, "n": len(usados)},
        "percentil": {"valor": puesto, "n": len(ano), "dias": ANO,
                      "motivo": None if puesto is not None else motivo_hoy or f"sin dato: {len(ano)} días guardados; hacen falta {ANO_MIN}"},
        "texto": " ".join(texto),
    }


# ---------------------------------------------------------------------------------------------------------------- la respuesta
async def respuesta(conn: asyncpg.Connection, symbol: str, t: datetime) -> dict[str, Any]:
    """Todo a la hora t: velas cerradas en t y valores externos que en t ya se conocían. Hoy y ayer salen de las velas; lo de antes, de
    correlacion_dia (app/correlacion_pasada.py)."""
    t = t.astimezone(UTC)
    hoy, doc = t.date(), congelado(CORRELACION)
    dias: dict[tuple[str, str], dict[date, Mapping[str, Any]]] = {p: {} for p in PARES}
    ayer = hoy - DIA
    for f in await datos.lee(conn, hoy - DIA * ANO, ayer):
        dias[f["a"], f["b"]][f["dia"]] = f
    simbolos = {activo: s for s, activo in WS_SYMBOL_MAP.items()}
    for f in await datos.de_las_velas(conn, [simbolos[x] for x in ("BTC", "ETH", "SOL")], medianoche(ayer), t - PASO + timedelta(microseconds=1)):
        dias[f["a"], f["b"]][f["dia"]] = f
    return {
        "symbol": symbol, "corte": _iso(t), "dia": str(hoy), "clase": "DESCRIPTOR", "version": doc["version"], "fuente": FUENTE_VELAS,
        "que": "cuánto se mueven a la vez, en tramos de 5 min del día UTC: 1, siempre a la par; 0, cada una por su lado",
        "pares": [par(a, b, dias[a, b], t, doc["pares"][f"{a}-{b}"], WS_SYMBOL_MAP[symbol]) for a, b in PARES],
    }
