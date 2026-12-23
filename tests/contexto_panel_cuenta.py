"""T56-B · LA OTRA CUENTA: lo que tienen que dar /api/correlacion y /api/estacional, hecho a la vista y sin importar nada de app/
(tests/test_contexto_panel.py lo comprueba). Las velas son diccionarios instante -> (cierre, volumen); lo que no está, falta."""

from __future__ import annotations

import math
from datetime import UTC, date, datetime, timedelta

import numpy as np

CINCO, HORA, DIA = timedelta(minutes=5), timedelta(hours=1), timedelta(days=1)
# lunes festivos federales y cambios de hora de Nueva York de las fechas sembradas, a mano
LUNES_FESTIVOS = {date(2026, 1, 19), date(2026, 2, 16), date(2026, 5, 25), date(2026, 9, 7), date(2026, 10, 12)}
VERANO = (date(2026, 3, 8), date(2026, 11, 1))
T975 = {4: 2.7764, 5: 2.5706, 6: 2.4469, 7: 2.3646, 8: 2.3060, 9: 2.2622, 10: 2.2281, 11: 2.2010, 12: 2.1788, 13: 2.1604, 14: 2.1448, 25: 2.0595}


def cero(d: date) -> datetime:
    return datetime(d.year, d.month, d.day, tzinfo=UTC)


def corr_de(x: list[float], y: list[float]) -> float | None:
    if len(x) < 2 or max(x) - min(x) < 1e-13 or max(y) - min(y) < 1e-13:
        return None
    return float(np.corrcoef(x, y)[0, 1])


def dia_de(va: dict, vb: dict, d: date, t: datetime) -> dict | None:
    """(correlación, pendiente de b contra a, n) de los retornos de ese día ya cerrados en t."""
    x, y = [], []
    for k in range(288):
        m = cero(d) + CINCO * k
        if m + CINCO <= t and all(q in v for v in (va, vb) for q in (m, m - CINCO)):
            x.append(math.log(va[m][0]) - math.log(va[m - CINCO][0]))
            y.append(math.log(vb[m][0]) - math.log(vb[m - CINCO][0]))
    if not x:
        return None
    r = corr_de(x, y)
    return {"n": len(x), "corr": r, "beta": None if r is None else float(np.polyfit(x, y, 1)[0])}


def par_de(dias: dict[date, dict | None], hoy: dict | None, d: date) -> dict:
    """`dias`: los días enteros, ya contados; `hoy`, hasta t."""
    def vale(x):
        return x is not None and x["n"] >= 270 and x["corr"] is not None
    mes = [dias.get(d - DIA * k) for k in range(1, 31)]
    buenos = [x for x in mes if vale(x)]
    ano = [x["corr"] for k in range(1, 366) if vale(x := dias.get(d - DIA * k))]
    n = hoy["n"] if hoy else 0
    r = hoy["corr"] if n >= 60 else None
    return {
        "hoy": r, "n": n, "usados": len(buenos), "enteros": sum(x is not None and x["n"] == 288 for x in mes),
        "media30": float(np.tanh(np.mean(np.arctanh([x["corr"] for x in buenos])))) if len(buenos) >= 25 else None,
        "beta30": float(np.median([x["beta"] for x in buenos])) if len(buenos) >= 25 else None,
        "percentil": 100 * float(np.mean(np.array(ano) < r)) if r is not None and len(ano) >= 30 else None, "dias": len(ano),
    }


def hora_ny(d: date, h: int) -> datetime:
    return cero(d) + HORA * (h + (4 if VERANO[0] <= d < VERANO[1] else 5))


def sabido(serie: str, d: date) -> datetime:
    if serie != "usd_broad":
        return cero(d) + DIA
    lunes = next(d + DIA * k for k in range(1, 8) if (d + DIA * k).weekday() == 0)
    return cero(lunes) + DIA * (2 if lunes in LUNES_FESTIVOS else 1)


def externa_de(serie: str, valores: dict[date, float], btc: dict, t: datetime) -> dict:
    hora = 12 if serie == "usd_broad" else 16
    dias = sorted(d for d in valores if sabido(serie, d) <= t and d > t.date() - timedelta(days=150))[-61:]
    x, y = [], []
    for a, b in zip(dias, dias[1:], strict=False):
        pa, pb = (btc.get(hora_ny(d, hora) - CINCO) for d in (a, b))
        if pa and pb and (b - a).days <= 5:
            x.append(math.log(pb[0] / pa[0]))
            y.append(math.log(valores[b] / valores[a]))
    return {"n": len(x), "corr": corr_de(x, y), "ultimo": dias[-1] if dias else None}


def ethbtc_de(btc: dict, eth: dict, d: date) -> dict:
    x, y = [], []
    for k in range(60):
        b, a = cero(d) - DIA * k, cero(d) - DIA * (k + 1)
        if all(q - CINCO in v for v in (btc, eth) for q in (a, b)):
            rb = math.log(btc[b - CINCO][0] / btc[a - CINCO][0])
            x.append(rb)
            y.append(math.log(eth[b - CINCO][0] / eth[a - CINCO][0]) - rb)
    return {"n": len(x), "corr": corr_de(x, y)}


# ------------------------------------------------------------------------------------------------------------- por hora
def horas_de(velas: dict, variable: str, desde: datetime, hasta: datetime) -> dict[datetime, float]:
    fuera, h = {}, desde
    while h < hasta:
        ms = [h + CINCO * k for k in range(12)]
        if variable == "volumen" and all(m in velas for m in ms):
            fuera[h] = sum(velas[m][1] for m in ms)
        if variable == "volatilidad" and all(m in velas for m in [h - CINCO, *ms]):
            fuera[h] = math.sqrt(sum(math.log(velas[m][0] / velas[m - CINCO][0]) ** 2 for m in ms))
        h += HORA
    return fuera


def perfil_de(horas: dict[datetime, float], t: datetime) -> dict[tuple[bool, int], dict]:
    """(fin de semana, hora) -> media geométrica de lo relativo, su intervalo por semanas y n."""
    fin = t.replace(minute=0, second=0, microsecond=0)
    todas = np.array([horas.get(fin - HORA * k, math.nan) for k in range(180 * 24 + 720, 0, -1)])  # de vieja a nueva
    grupos: dict[tuple[bool, int], list] = {}
    for i in range(720, len(todas)):
        h, antes = fin - HORA * (len(todas) - i), todas[i - 720:i]
        antes = antes[~np.isnan(antes)]
        if todas[i] > 0 and len(antes) >= 576:
            grupos.setdefault((h.weekday() > 4, h.hour), []).append((h.isocalendar()[:2], math.log(todas[i] / antes.mean())))
    fuera = {}
    for casilla, ys in grupos.items():
        m = float(np.mean([y for _, y in ys]))
        semanas: dict = {}
        for s, y in ys:
            semanas[s] = semanas.get(s, 0) + y - m
        g = len(semanas)
        error = math.sqrt(g / (g - 1) * sum(x * x for x in semanas.values())) / len(ys) if g >= 5 else None
        fuera[casilla] = {"valor": math.exp(m), "n": len(ys), "semanas": g, "error": error, "media": m}
    return fuera


def ahora_de(minutos: dict, variable: str, t: datetime) -> dict:
    uno, h = timedelta(minutes=1), t.replace(minute=0, second=0, microsecond=0)
    cerrados = [k for k in range(60) if h + uno * (k + 1) <= t]

    def esta(b, k):
        return b + uno * k in minutos and (variable == "volumen" or b + uno * (k - 1) in minutos)

    def suma(b, ks):
        if variable == "volumen":
            return sum(minutos[b + uno * k][1] for k in ks)
        return math.sqrt(sum(math.log(minutos[b + uno * k][0] / minutos[b + uno * (k - 1)][0]) ** 2 for k in ks))
    ks = [k for k in cerrados if esta(h, k)]
    dias = [h - DIA * j for j in range(1, 31) if ((h - DIA * j).weekday() > 4) == (h.weekday() > 4)]
    otros = [suma(b, ks) for b in dias if all(esta(b, k) for k in ks)] if ks else []
    if len(otros) < 5:
        return {"minutos": len(ks), "n": len(otros), "valor": None}
    media = float(np.mean(otros))
    p10, p90 = np.quantile(np.array(otros) / media, [0.1, 0.9])
    return {"minutos": len(ks), "n": len(otros), "valor": suma(h, ks) / media, "p10": float(p10), "p90": float(p90)}
