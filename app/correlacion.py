"""T56-B · cómo se mueven juntas BTC, ETH y SOL, y BTC con el Nasdaq, el S&P 500, el VIX, el dólar y ETH/BTC.

Describe; no dice hacia dónde ni qué viene. Las reglas de los pares son las del estudio (investigacion/2026-12-trading12/tctxc): Pearson
de los retornos de 5 min del día UTC, un día vale desde 270 de sus 288 y la media de 30 días es la de Fisher y pide 25. Un retorno que
falta en una moneda falta en el par: no se rellena.

Lo externo, un valor por día de mercado: el cambio entre dos valores seguidos contra el de BTC entre las MISMAS dos horas (un festivo alarga
el tramo de los dos; no es un cambio cero). Un valor entra cuando se podía conocer, no cuando lleva su fecha."""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from datetime import UTC, date, datetime, timedelta
from statistics import median
from typing import Any
from zoneinfo import ZoneInfo

import asyncpg

from app.config import WS_SYMBOL_MAP
from app.contexto_congelado import CORRELACION, congelado
from app.datos import correlacion_dia as datos
from app.external_macro import MAX_AGE_DAYS

NY = ZoneInfo("America/New_York")
PASO, GRACIA = timedelta(minutes=5), timedelta(minutes=2)  # GRACIA: lo que tarda en llegar una vela cerrada antes de contarla como falta
DIA, RETORNOS_DIA = timedelta(days=1), 288
PARES = (("BTC", "ETH"), ("BTC", "SOL"), ("ETH", "SOL"))
HOY_MIN, DIA_MIN, MES, MES_MIN, ANO, ANO_MIN = 60, 270, 30, 25, 365, 30
ANO_MEDIDO = 300  # los extremos del año se midieron con más de 300 de sus 365 días (scripts/contexto_congela.py, F2): con menos, SIN CALIBRAR

VENTANA, VENTANA_MIN = 60, 30  # retornos entre días de mercado
SALTO_MAX = 5  # días naturales entre dos valores seguidos: más no es un festivo, es un hueco de la fuente
SERIES = {"nasdaq": ("Nasdaq", 16), "sp500": ("S&P 500", 16), "vix": ("VIX", 16), "usd_broad": ("Dólar amplio", 12)}  # hora de Nueva York
EDAD_ETHBTC = 2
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
    corto, a_medias = len(ano) <= ANO_MEDIDO, d["n"] < DIA_MIN
    if puesto is not None and corto:
        texto.append(f"Su puesto en el año, SIN CALIBRAR: solo hay {len(ano)} días guardados{', y hoy va a medias' if a_medias else ''}.")
    elif puesto is not None and a_medias:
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
                      "clase": "sin dato" if puesto is None else "SIN CALIBRAR" if corto else "DESCRIPTOR",
                      "motivo": None if puesto is not None else motivo_hoy or f"sin dato: {len(ano)} días guardados; hacen falta {ANO_MIN}"},
        "texto": " ".join(texto),
    }


# ------------------------------------------------------------------------------------------------------------------ lo externo
def lunes_festivo(d: date) -> bool:
    """¿Es un lunes festivo federal de EE. UU.? El dólar amplio (H.10) sale el lunes por la tarde; si es festivo, el martes."""
    if d.weekday():
        return False
    movil = {1: range(15, 22), 2: range(15, 22), 5: range(25, 32), 9: range(1, 8), 10: range(8, 15)}
    fijos = {(1, 1), (6, 19), (7, 4), (11, 11), (12, 25)}  # el que cae en domingo se guarda el lunes
    ayer = d - DIA
    return d.day in movil.get(d.month, ()) or (d.month, d.day) in fijos or (ayer.month, ayer.day) in fijos


def conocido_en(serie: str, d: date) -> datetime:
    """Desde cuándo se da por conocido el valor del día d. El cierre de la bolsa, a las 00:00Z siguientes; el dólar amplio sale una vez por
    semana, el lunes por la tarde: a las 00:00Z del martes de la semana siguiente (del miércoles, si ese lunes es festivo)."""
    if serie != "usd_broad":
        return medianoche(d + DIA)
    lunes = d + timedelta(days=7 - d.weekday())
    return medianoche(lunes + DIA * (2 if lunes_festivo(lunes) else 1))


def fijado_en(serie: str, d: date) -> datetime:
    """La hora de mercado del valor del día d: el cierre de Nueva York, o el mediodía del dólar. Con su cambio de hora."""
    return datetime(d.year, d.month, d.day, SERIES[serie][1], tzinfo=NY).astimezone(UTC)


def _externa(clave: str, nombre: str, contra: Sequence[tuple[date, float | None, float | None]], ultimo: date | None, conocido: datetime | None,
             edad_max: int, t: datetime, fuente: str | None, leido: datetime | None, estudio: Mapping[str, Any]) -> dict[str, Any]:
    """`contra`: los últimos tramos (día en que acaban, BTC, la serie), de viejo a nuevo; None es un tramo sin medir."""
    cuentan = [(b, x) for _, b, x in contra if b is not None and x is not None]
    n = len(cuentan)
    r = pearson([b for b, _ in cuentan], [x for _, x in cuentan]) if n >= VENTANA_MIN else None
    motivo = None
    if ultimo is None:
        motivo = "sin dato: la serie no tiene ningún valor conocido a esta hora"
    elif (t.date() - ultimo).days > edad_max:
        motivo = f"sin dato: el último valor es del {ultimo}, hace más de {edad_max} días"
    elif n < VENTANA_MIN:
        motivo = f"sin dato: {n} días de mercado con los dos precios; hacen falta {VENTANA_MIN}"
    elif r is None:
        motivo = "sin dato: una de las dos no se movió, y ahí la correlación no existe"
    lo, hi = intervalo(r, n, estudio["factor"]) if motivo is None and r is not None else (None, None)
    sigue, habitual = estudio["dia_siguiente"], estudio["habitual"]
    dias = f"{sigue['n']:,}".replace(",", ".")
    nada = sigue["lo"] <= 0 <= sigue["hi"]
    return {
        "serie": clave, "nombre": nombre, "contra": "BTC", "clase": "DESCRIPTOR",
        "corr60": round(r, 4) if motivo is None and r is not None else None, "lo": lo and round(lo, 4), "hi": hi and round(hi, 4),
        "n": n, "faltan": VENTANA - n, "desde": str(contra[0][0]) if contra else None, "ultimo_dia": None if ultimo is None else str(ultimo),
        "conocido_en": _iso(conocido), "leido_en": _iso(leido), "fuente": fuente,
        "habitual": {k: round(v, 3) if k in ("p10", "p90") else v for k, v in habitual.items()},
        "motivo": motivo,
        "texto": f"Mismo día; del siguiente, nada que se distinga del azar ({dias} días)." if nada
        else f"Mismo día; del siguiente, casi nada: {_coma(sigue['corr'])} ({dias} días).",
    }


def _log(a: float | None, b: float | None) -> float | None:
    return math.log(b / a) if a is not None and b is not None and a > 0 and b > 0 else None


def tramos(serie: str, valores: Sequence[tuple[date, float]], precios: Mapping[datetime, float]) -> list[tuple[date, float | None, float | None]]:
    """Los cambios entre valores seguidos, con el de BTC entre las mismas horas. `precios`: BTC por la hora a la que cierra su vela."""
    fuera = []
    for (d0, x0), (d1, x1) in zip(valores, valores[1:], strict=False):
        seguido = (d1 - d0).days <= SALTO_MAX
        fuera.append((d1, _log(precios.get(fijado_en(serie, d0)), precios.get(fijado_en(serie, d1))) if seguido else None,
                      _log(x0, x1) if seguido else None))
    return fuera


EXTERNAS_SQL = """
SELECT series, observed_on, value, source, fetched_at FROM external_macro_observation
 WHERE series = ANY($1::text[]) AND observed_on > $2 AND observed_on <= $3 ORDER BY series, observed_on
"""
PRECIOS_SQL = "SELECT symbol, ts, close FROM ohlcv WHERE interval = '5min' AND symbol = ANY($1::text[]) AND ts = ANY($2::timestamptz[])"


async def externas(conn: asyncpg.Connection, t: datetime, estudio: Mapping[str, Any]) -> list[dict[str, Any]]:
    hoy = t.date()
    filas = await conn.fetch(EXTERNAS_SQL, list(SERIES), hoy - timedelta(days=150), hoy)
    por_serie = {s: [f for f in filas if f["series"] == s and conocido_en(s, f["observed_on"]) <= t][-(VENTANA + 1):] for s in SERIES}
    noches = [medianoche(hoy - DIA * k) for k in range(VENTANA, -1, -1)]
    simbolos = {activo: s for s, activo in WS_SYMBOL_MAP.items()}
    horas = {fijado_en(s, f["observed_on"]) for s, fs in por_serie.items() for f in fs} | set(noches)
    precios: dict[str, dict[datetime, float]] = {"BTC": {}, "ETH": {}}
    for f in await conn.fetch(PRECIOS_SQL, [simbolos["BTC"], simbolos["ETH"]], [h - PASO for h in sorted(horas)]):
        precios[WS_SYMBOL_MAP[f["symbol"]]][f["ts"] + PASO] = f["close"]
    fuera = []
    for s, (nombre, _) in SERIES.items():
        fs = por_serie[s]
        ultimo = fs[-1] if fs else None
        fuera.append(_externa(
            s, nombre, tramos(s, [(f["observed_on"], f["value"]) for f in fs], precios["BTC"]), ultimo and ultimo["observed_on"],
            ultimo and conocido_en(s, ultimo["observed_on"]), MAX_AGE_DAYS[s], t, ultimo and ultimo["source"], ultimo and ultimo["fetched_at"], estudio[s]))
    btc = [precios["BTC"].get(x) for x in noches]
    cruce = [e / b if e is not None and b is not None else None for e, b in zip([precios["ETH"].get(x) for x in noches], btc, strict=True)]
    pares_dia = [((noches[k] - DIA).date(), _log(btc[k - 1], btc[k]), _log(cruce[k - 1], cruce[k])) for k in range(1, len(noches))]
    con_dato = [x[0] for x in pares_dia if x[1] is not None and x[2] is not None]
    ultimo_dia = con_dato[-1] if con_dato else None
    fuera.append(_externa("ethbtc", "ETH/BTC", pares_dia, ultimo_dia, ultimo_dia and medianoche(ultimo_dia + DIA), EDAD_ETHBTC, t, FUENTE_VELAS, None, estudio["ethbtc"]))
    return fuera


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
        "externas": await externas(conn, t, doc["series"]),
    }
