"""El detector: ventanas de 5 minutos absorbidas y su tamano minimo Q (preregistro/D.md, D2). Solo mira hacia atras."""

from __future__ import annotations

import numpy as np
from lib import BOLSAS, carga

W = 5  # minutos por ventana
VD = 1440 // W  # ventanas por dia
PUBLICA = 15  # ventana del dia desde la que rige el umbral nuevo (01:15Z)


def por_ventana(x: np.ndarray, modo: str) -> np.ndarray:
    """Agrega minutos en ventanas de W. suma: NaN si falta algun minuto; max/min: con lo que haya; ultimo: el del cierre."""
    m = np.asarray(x[: len(x) // W * W], float).reshape(-1, W)
    if modo == "suma":
        return m.sum(axis=1)
    if modo == "ultimo":
        return m[:, -1]
    vacio = ~np.isfinite(m).any(axis=1)
    m = np.where(np.isfinite(m), m, -np.inf if modo == "max" else np.inf)
    out = m.max(axis=1) if modo == "max" else m.min(axis=1)
    out[vacio] = np.nan
    return out


def flujo(activo: str, mercado: str, hasta: int | None = None, bolsas: tuple[str, ...] = BOLSAS
          ) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """(D, bruto, bolsas que cuentan) por ventana: compra menos venta agresoras en USD de las bolsas con los 5 minutos
    cubiertos. Sin ninguna, NaN: una bolsa muda no es un cero."""
    d = b = n = None
    for v in bolsas:
        c = por_ventana(carga(activo, "compra_usd", v, mercado)[:hasta], "suma")
        s = por_ventana(carga(activo, "venta_usd", v, mercado)[:hasta], "suma")
        ok = np.isfinite(c) & np.isfinite(s)
        if d is None:
            d, b, n = np.zeros(len(c)), np.zeros(len(c)), np.zeros(len(c), int)
        d[ok] += c[ok] - s[ok]
        b[ok] += c[ok] + s[ok]
        n += ok
    d[n == 0] = np.nan
    b[n == 0] = np.nan
    return d, b, n


def umbral_diario(tam: np.ndarray, valido: np.ndarray, fraccion: float = 0.10, dias: int = 7) -> np.ndarray:
    """Q por ventana: el tamano desde el que `tam` suma el `fraccion` superior de lo visto en los `dias` dias UTC
    CERRADOS anteriores. El de hoy rige desde las 01:15Z; antes, el de ayer. Sin los dias completos al 90 %, NaN."""
    nd = len(tam) // VD
    q = np.full(nd, np.nan)
    for d in range(dias, nd):
        a, b = (d - dias) * VD, d * VD
        if valido[a:b].mean() < 0.9:
            continue
        x = np.sort(tam[a:b][valido[a:b] & (tam[a:b] > 0)])[::-1]
        if len(x):
            q[d] = x[np.searchsorted(np.cumsum(x), fraccion * x.sum())]
    out = np.repeat(q, VD)
    v = np.arange(nd * VD)
    temprano = v % VD < PUBLICA
    ayer = np.concatenate([[np.nan], q[:-1]])
    out[temprano] = np.repeat(ayer, VD)[temprano]
    cola = np.full(len(tam) - nd * VD, np.nan)
    if len(cola):  # dia en curso: rige el que sale de los dias cerrados
        a, b = (nd - dias) * VD, nd * VD
        if nd >= dias and valido[a:b].mean() >= 0.9:
            x = np.sort(tam[a:b][valido[a:b] & (tam[a:b] > 0)])[::-1]
            cola[:] = x[np.searchsorted(np.cumsum(x), fraccion * x.sum())]
        cola[:PUBLICA] = q[-1]
    return np.concatenate([out, cola])


def ventanas(activo: str, mercado: str, hasta: int | None = None, bolsas: tuple[str, ...] = BOLSAS) -> dict:
    """Todo lo de una serie por ventana de 5 minutos: D, retorno, zona, absorbido, Q y el punto (+1 compra pasiva,
    -1 venta pasiva, 0 nada). La ventana j se CONOCE al cierre, en el minuto (j + 1) * 5."""
    d, b, n = flujo(activo, mercado, hasta, bolsas)
    c = por_ventana(carga(activo, "cierre", "binance", mercado)[:hasta], "ultimo")
    alto = por_ventana(carga(activo, "maximo", "binance", mercado)[:hasta], "max")
    bajo = por_ventana(carga(activo, "minimo", "binance", mercado)[:hasta], "min")
    r = np.concatenate([[np.nan], np.diff(np.log(c))])
    valido = np.isfinite(d) & np.isfinite(r)
    abs_ = np.where(valido & (d * np.where(valido, r, 0) <= 0), np.abs(d), 0.0)
    abs_[~valido] = np.nan
    q = umbral_diario(abs_, valido)
    with np.errstate(invalid="ignore"):
        punto = np.where((abs_ > 0) & (abs_ >= q), -np.sign(d), 0.0)
    return {"D": d, "bruto": b, "n_bolsas": n, "r": r, "cierre": c, "alto": alto, "bajo": bajo, "absorbido": abs_, "Q": q,
            "punto": np.nan_to_num(punto).astype(int), "valido": valido}


def episodios(v: dict, junta: int = 12) -> list[dict]:
    """Une los puntos del mismo lado cuya zona toca la del episodio abierto si llegan <= `junta` ventanas (1 h) despues
    del ultimo. El episodio EXISTE desde el cierre de su primer punto; lo que se le suma despues lleva su hora."""
    out, abiertos = [], {}
    for j in np.flatnonzero(v["punto"]):
        lado = int(v["punto"][j])
        e = abiertos.get(lado)
        if e and j - e["ult"] <= junta and v["bajo"][j] <= e["alto"] and v["alto"][j] >= e["bajo"]:
            e["ult"], e["n"] = int(j), e["n"] + 1
            e["usd"] += float(v["absorbido"][j])
            e["alto"], e["bajo"] = max(e["alto"], float(v["alto"][j])), min(e["bajo"], float(v["bajo"][j]))
            continue
        e = {"j": int(j), "ult": int(j), "lado": lado, "n": 1, "usd": float(v["absorbido"][j]), "usd0": float(v["absorbido"][j]),
             "alto": float(v["alto"][j]), "bajo": float(v["bajo"][j]), "alto0": float(v["alto"][j]), "bajo0": float(v["bajo"][j])}
        abiertos[lado] = e
        out.append(e)
    return out
