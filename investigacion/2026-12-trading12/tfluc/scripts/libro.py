"""T55: el libro propio por minuto (primera foto de cada minuto, 2026-12-06..21) convertido en desequilibrios y en muros.

Los niveles vienen en MONEDAS y se pasan a USD con el centro del nivel. Nivel de compra k = [compra_nivel - k*paso, + paso), de
venta k = [venta_nivel + k*paso, + paso) (app/libro.py:283-305). Salidas: libro_{S}.parquet (una fila por minuto y bolsa) y
muros_{S}.parquet (una fila por aparicion de un muro o de un nivel corriente).
"""
from __future__ import annotations

import gzip

import numpy as np
import pandas as pd
import vara as V
from comun import ACTIVOS, PROPIO, SALIDA, a_minuto, carga

INI, FIN = a_minuto("2026-12-06"), a_minuto("2026-12-22")
FIN_VELAS = a_minuto("2026-12-16")
BANDAS = {"01": 0.001, "05": 0.005, "1": 0.01}
U = {"BTC": (2_363_219, 491_484), "ETH": (1_477_615, 135_928), "SOL": (346_404, 86_330)}  # T41 vigente el 2026-11-12: futuros, contado
CORTES = [10, 25, 50, 100]  # pb de distancia


def filas(s: str):
    """(minuto, bolsa, compra, venta, paso, nivel compra, compras, nivel venta, ventas, alcance compra, alcance venta) de una moneda."""
    marca = f"|{s}|"
    for f in sorted((PROPIO / "copia-dato/libro-minuto").glob("libro-minuto-*.psv.gz")):
        dia = a_minuto(f.name[13:23])
        with gzip.open(f, "rt") as g:
            for x in g:
                if marca not in x:
                    continue
                q = x.rstrip("\n").split("|")
                i = dia + int(q[0][11:13]) * 60 + int(q[0][14:16])
                yield (i, q[1], float(q[4]), float(q[5]), float(q[6]), float(q[7]), np.fromstring(q[8][1:-1], sep=","), float(q[9]),
                       np.fromstring(q[10][1:-1], sep=","), float(q[11]), float(q[12]))


def desequilibrio(c: float, v: float, paso: float, nc: float, cs: np.ndarray, nv: float, vs: np.ndarray, ac: float, av: float) -> dict:
    """USD de cada lado hasta cada banda y su desequilibrio; NaN si lo guardado no cubre la banda ENTERA."""
    m = (c + v) / 2
    lc, lv = nc - paso * np.arange(len(cs)), nv + paso * np.arange(len(vs))
    uc, uv = cs * (lc + paso / 2), vs * (lv + paso / 2)
    hc, hv = max(ac, lc[-1]), min(av, lv[-1] + paso)  # hasta donde se conoce de verdad
    out = {"medio": m, "alc_c": 1 - hc / m, "alc_v": hv / m - 1}
    for k, b in BANDAS.items():
        if hc <= m * (1 - b) and hv >= m * (1 + b):
            a, z = uc[lc >= m * (1 - b) - 1e-9].sum(), uv[lv + paso <= m * (1 + b) + 1e-9].sum()
            out |= {"c" + k: a, "v" + k: z, "I" + k: (a - z) / (a + z) if a + z > 0 else np.nan}
        else:
            out |= {"c" + k: np.nan, "v" + k: np.nan, "I" + k: np.nan}
    return out


def apariciones(x: np.ndarray, umbral: float, azar: np.random.Generator) -> pd.DataFrame:
    """x[t, nivel] = USD (NaN = no se sabe). Muros que aparecen y niveles corrientes que aparecen igual de repente."""
    with np.errstate(all="ignore"):
        salta = np.isfinite(x[1:]) & np.isfinite(x[:-1]) & (x[:-1] <= x[1:] / 2) & (x[1:] > 0)
        med = np.nanmedian(np.where(x > 0, x, np.nan), 1)[1:, None]
    t, k = np.nonzero(salta & (x[1:] >= umbral))
    a = pd.DataFrame({"t": t + 1, "k": k, "muro": True})
    t, k = np.nonzero(salta & (x[1:] <= umbral / 2) & (x[1:] >= med))
    n = min(len(t), 60 * max(len(a), 1))
    j = azar.permutation(len(t))[:n]
    return pd.concat([a, pd.DataFrame({"t": t[j] + 1, "k": k[j], "muro": False})], ignore_index=True)


def sigue(x: np.ndarray, t: int, k: int, toca: np.ndarray, h: int = 1440) -> tuple[int, int, int]:
    """Minutos hasta desaparecer, hasta el toque y hasta perderlo de vista (99999 si no pasa en h minutos). toca[0] = minuto t."""
    w = x[t + 1: t + 1 + h, k]
    b = np.flatnonzero(w < x[t, k] / 2)
    q = np.flatnonzero(toca[:h])
    c = np.flatnonzero(np.isnan(w))
    return tuple(int(z[0]) + 1 if len(z) else 99999 for z in (b, q, c))


def main() -> None:
    for s in ACTIVOS:
        res, por_bolsa = [], {}
        for i, ve, c, v, paso, nc, cs, nv, vs, ac, av in filas(s):
            if len(cs) == 0 or len(vs) == 0:
                continue
            res.append({"i": i, "bolsa": ve} | desequilibrio(c, v, paso, nc, cs, nv, vs, ac, av))
            if i < FIN_VELAS:
                por_bolsa.setdefault(ve, []).append((i, round(nc / paso), cs, round(nv / paso), vs, (c + v) / 2, paso))
        d = pd.DataFrame(res)
        num = d.columns.drop(["i", "bolsa"])
        d[num] = d[num].astype("float32")
        d["medio"] = [r["medio"] for r in res]
        d.to_parquet(SALIDA / f"libro_{s}.parquet")
        print(s, len(d), "filas", flush=True)
        b = {k: x[INI:FIN_VELAS] for k, x in carga(s, ["h", "l"]).items()}
        n, azar, todo = FIN_VELAS - INI, np.random.default_rng(V.SEMILLA), []
        bin_m = d[(d["bolsa"] == "binance_usdm") & (d["i"] < FIN_VELAS)].set_index("i")["medio"].reindex(np.arange(INI, FIN_VELAS)).to_numpy()
        for ve, lista in por_bolsa.items():
            paso = lista[0][6]
            k0 = min(min(r[1] - len(r[2]) for r in lista), min(r[3] for r in lista))
            nk = max(max(r[3] + len(r[4]) for r in lista), max(r[1] for r in lista)) - k0 + 1
            medio = np.full(n, np.nan)
            for r in lista:
                medio[r[0] - INI] = r[5]
            razon = medio / bin_m
            for lado in ("compra", "venta"):
                x = np.full((n, nk), np.nan, np.float32)
                for i, kc, cs, kv, vs, _m, _p in lista:
                    if lado == "compra":
                        q = kc - np.arange(len(cs)) - k0
                        x[i - INI, q] = cs * ((q + k0 + 0.5) * paso)
                    else:
                        q = kv + np.arange(len(vs)) - k0
                        x[i - INI, q] = vs * ((q + k0 + 0.5) * paso)
                a = apariciones(x, U[s][int(ve.endswith("spot"))], azar)
                a["cual"], a["usd"] = lado, x[a["t"], a["k"]]
                nivel = (a["k"].to_numpy() + k0) * paso
                a["nivel"], a["dist_pb"] = nivel, np.abs((nivel + (paso if lado == "compra" else 0)) / medio[a["t"]] - 1) * 1e4
                sg = []
                for t, k in zip(a["t"].to_numpy(), a["k"].to_numpy(), strict=True):
                    borde = (k + k0) * paso
                    w = slice(t, t + 1441)
                    toca = (b["l"][w] * razon[w] <= borde + paso) if lado == "compra" else (b["h"][w] * razon[w] >= borde)
                    de, to, pe = sigue(x, t, k, toca)
                    frena = np.nan
                    if to < 99999 and t + to + 15 <= n:
                        y = slice(t + to - 1, t + to + 14)
                        lim = borde * (1 - 5e-4) if lado == "compra" else (borde + paso) * (1 + 5e-4)
                        z = b["l"][y] * razon[y] if lado == "compra" else b["h"][y] * razon[y]
                        frena = float(np.nanmin(z) >= lim) if lado == "compra" else float(np.nanmax(z) <= lim)
                    sg.append((de, to, pe, frena))
                a[["desaparece", "tocado", "perdido", "frena"]] = np.array(sg, float).reshape(-1, 4)
                a["bolsa"] = ve
                todo.append(a)
        m = pd.concat(todo, ignore_index=True)
        m["i"], m["s"] = m["t"] + INI, s
        m.to_parquet(SALIDA / f"muros_{s}.parquet")
        print(s, m.groupby(["bolsa", "muro"]).size().unstack().to_string(), flush=True)


if __name__ == "__main__":
    main()
