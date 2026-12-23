"""Replica desde los ficheros crudos, escrita a partir del preregistro y SIN importar nada del estudio (ni base, ni lib, ni construye).

Otra forma de hacerlo todo: velas con pandas.resample, rangos con un bucle vela a vela, control propio con otra semilla y pocas copias, barreras minuto a minuto.
Compara: numero de alertas, su hora, r12 y neto de cada celda de F1, y la mejora sobre el azar (que solo puede casar hasta el sorteo del control).
Escribe tablas/replica.tsv. Uso: replica.py [--otro-orden]  (con la opcion, la vela que es suelo y techo cuenta como techo antes: tablas/replica_otro_orden.tsv)
"""
from __future__ import annotations

import io
import re
import sys
import zipfile
from multiprocessing import get_context
from pathlib import Path

import numpy as np
import pandas as pd

TABLAS = Path(__file__).resolve().parents[1] / "tablas"
KL = [Path("/datos/externo/binance-vision/klines"), Path("/datos/externo/wyckoff/perp-1m")]
FUND = Path("/datos/externo/binance-vision/funding")
CORTES = {"ajuste": (pd.Timestamp("2020-01-01", tz="UTC"), pd.Timestamp("2024-01-01", tz="UTC")), "seleccion": (pd.Timestamp("2024-01-01", tz="UTC"), pd.Timestamp("2025-07-01", tz="UTC"))}
COPIAS = 40
AL_REVES = "--otro-orden" in sys.argv[1:]


def lee(f: Path) -> pd.DataFrame:
    with zipfile.ZipFile(f) as z:
        t = z.read(z.namelist()[0])
    return pd.read_csv(io.BytesIO(t), header=None, skiprows=int(t[:1].isalpha()))


def minutos(s: str) -> pd.DataFrame:
    x = [lee(f) for d in KL for f in d.glob(f"{s}USDT-1m-*.zip") if re.search(r"1m-20(2[0-4]|25-0[1-6])", f.name)]
    d = pd.concat(x).iloc[:, :6].set_axis(["t", "open", "high", "low", "close", "vol"], axis=1).drop_duplicates("t").sort_values("t")
    assert d["t"].between(1.5e12, 2e12).all()
    d.index = pd.to_datetime(d.pop("t"), unit="ms", utc=True)
    return d.astype(float).asfreq("min")


def velas(d: pd.DataFrame, regla: str) -> pd.DataFrame:
    g = d.resample(regla)
    v = g.agg({"open": "first", "high": "max", "low": "min", "close": "last"})
    v[g["close"].count() < 0.9 * (pd.Timedelta(regla) / pd.Timedelta("1min"))] = np.nan
    r2 = np.log(v["close"]).diff() ** 2
    v["sig"] = np.sqrt(r2.rolling(100, min_periods=90).mean())
    dias = pd.Timedelta("1D") / pd.Timedelta(regla)
    v["p"] = v["sig"].rolling(int(365 * dias), min_periods=int(90 * dias)).rank(pct=True)
    return v


def nace(j: int, h, lo, c, s, piv: list, cual: str):
    """¿Hay rango al cierre de j? Devuelve (S, R) o None. `piv` = pivotes ya confirmados, en orden: (vela, 'T' o 'S')."""
    if cual == "D2":
        if j < 40 or np.isnan(c[j - 39: j + 1]).any() or not s[j - 40] > 0:
            return None
        S, R = lo[j - 39: j + 1].min(), h[j - 39: j + 1].max()
        return (S, R) if np.log(R / S) <= 1.2 * s[j - 40] * np.sqrt(40) else None
    if len(piv) < 4 or piv[-1][0] != j - 3 or not s[j] > 0:
        return None
    q = piv[-4:]
    if len({p for p, _ in q}) < 4 or "".join(t for _, t in q) not in ("STST", "TSTS"):
        return None
    su, te = [lo[p] for p, t in q if t == "S"], [h[p] for p, t in q if t == "T"]
    if abs(np.log(su[0] / su[1])) > s[j] or abs(np.log(te[0] / te[1])) > s[j]:
        return None
    S, R, x = min(su), max(te), c[q[0][0]: j + 1]
    return (S, R) if S < R and np.all((x >= S) & (x <= R)) else None


def sigue(j0: int, S: float, R: float, h, lo, c, s) -> tuple[int, dict]:
    """La vida de un rango, vela a vela. Devuelve su ultima vela y la primera alerta de cada lado: {+1: vela, -1: vela}."""
    al, abajo, arriba = {}, None, None
    for t in range(j0 + 1, len(c)):
        if np.isnan(c[t]) or np.isnan(s[t - 1]):
            return t, al
        if lo[t] < S * np.exp(-0.2 * s[t - 1]) and abajo is None:
            abajo = t
        if h[t] > R * np.exp(0.2 * s[t - 1]) and arriba is None:
            arriba = t
        if S <= c[t] <= R:
            if abajo is not None and arriba is None:
                al.setdefault(1, t)
            if arriba is not None and abajo is None:
                al.setdefault(-1, t)
            abajo = arriba = None
        elif min([q for q in (abajo, arriba) if q is not None], default=t) <= t - 2:
            return t, al
    return len(c) - 1, al


def opera(d1, t0: int, lado: int, sg: float, n: int, pagos) -> float:
    """Neto en pb con +1,5 y -1 sigma, minuto a minuto. d1 = (apertura, maximo, minimo, cierre) en matrices de 1 min; t0 = minuto de entrada."""
    o, h, lo, c = d1
    p = o[t0]
    sube, baja = h[t0: t0 + n] / p - 1, 1 - lo[t0: t0 + n] / p
    favor, contra = (sube, baja) if lado > 0 else (baja, sube)
    a, b = np.flatnonzero(favor >= 1.5 * sg), np.flatnonzero(contra >= sg)
    ta, tb = a[0] if len(a) else n, b[0] if len(b) else n
    if ta < tb:
        x, t = 1.5 * sg, ta
    elif tb < n:
        x, t = min(-sg, lado * (o[t0 + tb] / p - 1)), tb
    else:
        x, t = lado * (c[t0 + n - 1] / p - 1), n - 1
    pago = pagos[(pagos.index > d1_t0(t0)) & (pagos.index <= d1_t0(t0 + t + 1))].sum()
    return 1e4 * x - 12.5 - lado * 1e4 * pago


def d1_t0(i: int) -> pd.Timestamp:
    return INICIO + pd.Timedelta(minutes=int(i))


INICIO = pd.Timestamp("2020-01-01", tz="UTC")


def trabajo(x: tuple[str, str]) -> list[dict]:
    s, regla = x
    global INICIO
    d = minutos(s)
    INICIO = d.index[0]
    v = velas(d, regla)
    paso = int(pd.Timedelta(regla) / pd.Timedelta("1min"))
    hueco0 = int((INICIO - v.index[0]) / pd.Timedelta("1min"))  # SOL no empieza a las 00:00
    h, lo, c, sg, pr = (v[k].to_numpy() for k in ("high", "low", "close", "sig", "p"))
    d1 = tuple(d[k].to_numpy() for k in ("open", "high", "low", "close"))
    f = pd.concat([lee(q) for q in FUND.glob(f"{s}USDT-fundingRate-*.zip")])
    pagos = pd.Series(f.iloc[:, -1].astype(float).to_numpy(), index=pd.to_datetime(f.iloc[:, 0].astype("int64"), unit="ms", utc=True).dt.round("min")).sort_index()
    piv = []
    for p in range(3, len(c) - 3):
        w = slice(p - 3, p + 4)
        if np.isnan(c[w]).any():
            continue
        # una vela que es suelo Y techo: el preregistro no dice cual va antes. Con el suelo antes (lo que hace el estudio) casan los avisos de D1 uno a uno;
        # al reves cambian 1 o 2 avisos en 8 de las 12 celdas de D1 (tablas/replica_otro_orden.tsv)
        if lo[p] < lo[p - 3: p].min() and lo[p] <= lo[p + 1: p + 4].min():
            piv.append((p, "S"))
        if h[p] > h[p - 3: p].max() and h[p] >= h[p + 1: p + 4].max():
            piv.append((p, "T"))
            if AL_REVES and len(piv) > 1 and piv[-2] == (p, "S"):
                piv[-2:] = [(p, "T"), (p, "S")]
    rng = np.random.default_rng(99)
    cierre = v.index + pd.Timedelta(regla)
    ter = np.where(np.isnan(pr), 0, np.where(pr <= 1 / 3, 1, np.where(pr <= 2 / 3, 2, 3)))
    filas = []
    for cual in ("D1", "D2"):
        j, k, ya = 0, 0, []
        while j < len(c):
            while k < len(piv) and piv[k][0] <= j - 3:
                ya.append(piv[k])
                k += 1
            b = nace(j, h, lo, c, sg, ya, cual)
            if b is None:
                j += 1
                continue
            fin, al = sigue(j, *b, h, lo, c, sg)
            for tr, (a0, a1) in CORTES.items():
                def anota(alertas, tipo):
                    for lado, a in alertas.items():
                        e = cierre[a]
                        if ter[a] == 0 or e < a0 or e + 12 * pd.Timedelta(regla) > a1:  # noqa: B023
                            continue
                        t0 = (a + 1) * paso - hueco0
                        r12 = lado * np.log(c[a + 12] / d1[0][t0]) / sg[a] if a + 12 < len(c) else np.nan
                        filas.append({"tipo": tipo, "definicion": cual, "marco": {"1h": "1h", "4h": "4h", "1D": "1d"}[regla], "moneda": s, "tramo": tr, "lado": lado, "alerta": e, "terc": ter[a], "r12": r12,  # noqa: B023
                                      "neto": opera(d1, t0, lado, sg[a], 12 * paso, pagos) if tipo == "real" else np.nan})
                anota(al, "real")
                if a0 <= cierre[j] < a1 and ter[j]:
                    dS, dR = np.log(c[j] / b[0]) / sg[j], np.log(b[1] / c[j]) / sg[j]
                    pozo = np.flatnonzero((cierre >= a0) & (cierre < a1) & (ter == ter[j]) & np.isfinite(c))
                    for q in rng.choice(pozo, COPIAS):
                        anota(sigue(int(q), c[q] * np.exp(-dS * sg[q]), c[q] * np.exp(dR * sg[q]), h, lo, c, sg)[1], "azar")
            j = fin + 1
            while k < len(piv) and piv[k][0] <= j - 3:
                ya.append(piv[k])
                k += 1
    return filas


def main() -> None:
    with get_context("fork").Pool(5) as p:
        t = pd.DataFrame([q for x in p.imap_unordered(trabajo, [(s, r) for r in ("1h", "4h", "1D") for s in ("BTC", "ETH", "SOL")]) for q in x])
    f1 = pd.read_csv(TABLAS / "F1.tsv", sep="\t")
    filas = []
    for _, r in f1.iterrows():
        for tr in CORTES:
            q = t[(t["definicion"] == r["definicion"]) & (t["marco"] == r["marco"]) & (t["tramo"] == tr) & (t["lado"] == (1 if r["aviso"] == "spring" else -1))]
            real, azar = q[q["tipo"] == "real"], q[q["tipo"] == "azar"]
            m = azar.groupby(["moneda", "terc"])["r12"].mean()
            y = real["r12"] - [m.get((a, b), np.nan) for a, b in zip(real["moneda"], real["terc"], strict=True)]
            filas.append({"definicion": r["definicion"], "marco": r["marco"], "aviso": r["aviso"], "tramo": tr, "n_estudio": r[f"n_{tr}"], "n_replica": len(real),
                          "r12_estudio": r[f"x_{tr}"] + r[f"control_{tr}"], "r12_replica": real["r12"].mean(), "neto_estudio": r[f"neto_{tr}"], "neto_replica": real["neto"].mean(),
                          "mejora_estudio": r[f"x_{tr}"], "mejora_replica": y.mean()})
    o = pd.DataFrame(filas)
    o.to_csv(TABLAS / f"replica{'_otro_orden' if AL_REVES else ''}.tsv", sep="\t", index=False, float_format="%.6g")
    print(o.round(3).to_string(index=False))


if __name__ == "__main__":
    main()
