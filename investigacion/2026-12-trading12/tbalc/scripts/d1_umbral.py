"""D1 · que regla de calculo del umbral U capta de verdad el 10 % del volumen (plan preregistro/D.md)."""

from __future__ import annotations

import glob
import sys

import duckdb
import numpy as np
from lib import (
    ACTIVOS,
    DATOS,
    N_DIA,
    T0,
    TRAMOS,
    V2,
    carga,
    escribe_tsv,
    exige_preregistro,
    holm,
    remuestrea,
    rv_diaria,
    sigma_m1,
    tercil_previo,
)

LN = np.log(10) / 20  # ancho de un cubo del histograma en ln(usd)
KMAX = 200
FIJO = {"BTC": 1_000_000.0, "ETH": 400_000.0, "SOL": 150_000.0}  # config/orderflow.json


def cola(h: np.ndarray, u: float) -> float:
    """USD por encima de u en el histograma h (USD por cubo), repartido por igual en ln(usd) dentro del cubo."""
    if not np.isfinite(u) or u <= 0:
        return np.nan
    x = np.log(u) / LN
    k = int(np.floor(x))
    if k < 0:
        return float(h.sum())
    return float(h[k + 1:].sum() + h[k] * (k + 1 - x)) if k < KMAX else 0.0


def corte_exacto(h: np.ndarray, fraccion: float) -> float:
    """El tamano por encima del cual queda exactamente `fraccion` del USD."""
    tot = h.sum()
    if not tot > 0:
        return np.nan
    arriba = np.cumsum(h[::-1])[::-1]  # USD en el cubo k y los de encima
    k = int(np.where(arriba >= fraccion * tot)[0][-1])
    resto = arriba[k + 1] if k + 1 < len(h) else 0.0
    return float(np.exp((k + 1 - (fraccion * tot - resto) / h[k]) * LN))


def corte_escalera(h: np.ndarray, fraccion: float) -> float:
    """El de produccion: el escalon de medio log2 mas ALTO cuya cola llega a la fraccion."""
    u = corte_exacto(h, fraccion)
    return float(2 ** (np.floor(2 * np.log2(u)) / 2)) if np.isfinite(u) else np.nan


def histogramas() -> dict:
    """{(activo, mercado): (dia entero, tramo 02-24 h, ordenes del tramo)} con forma (dia, cubo). Cache en DATOS."""
    ruta = DATOS / "d1_hist.npz"
    if not ruta.exists():
        con = duckdb.connect()
        con.execute(f"SET memory_limit='5GB'; SET threads=5; SET temp_directory='{DATOS}/tmp'; SET TimeZone='UTC'")
        out = {}
        for a in ACTIVOS:
            for m in ("perpetuo", "spot"):
                fs = sorted(glob.glob(f"{V2}/histograma/bolsa=*/mercado={m}/simbolo={a}/mes=*/datos.parquet"))
                r = con.execute(
                    f"SELECT (epoch(ts)::BIGINT - {int(T0.timestamp())}) // 86400 AS d, greatest(cubo, 0) AS k, sum(usd) AS usd, "
                    f"coalesce(sum(usd) FILTER (hour(ts) >= 2), 0) AS usd2, coalesce(sum(n) FILTER (hour(ts) >= 2), 0) AS n2 "
                    f"FROM read_parquet({fs!r}, hive_partitioning=0) WHERE tipo = 'grupo_1ms' GROUP BY 1, 2").fetchnumpy()
                d, k = r["d"].astype(int), r["k"].astype(int)
                ok = (d >= 0) & (d < N_DIA) & (k < KMAX)
                for j, c in enumerate(("usd", "usd2", "n2")):
                    z = np.zeros((N_DIA, KMAX))
                    z[d[ok], k[ok]] = r[c][ok].astype(float)
                    out[f"{a}_{m}_{j}"] = z
                print(a, m, len(d), flush=True)
        np.savez_compressed(ruta, **out)
    z = np.load(ruta)
    return {(a, m): tuple(z[f"{a}_{m}_{j}"] for j in range(3)) for a in ACTIVOS for m in ("perpetuo", "spot")}


def sigmas() -> dict:
    out = {}
    for a in ACTIVOS:
        s, es = sigma_m1(rv_diaria(carga(a, "cierre")))
        out[a] = (s[:N_DIA], es[:N_DIA])
    return out


def reglas(dia: np.ndarray) -> dict[str, np.ndarray]:
    """U de cada dia con cada regla, solo con dias CERRADOS antes de el."""
    n = len(dia)
    vivo = dia.sum(axis=1) > 0
    ac = np.vstack([np.zeros(KMAX), np.cumsum(dia, axis=0)])
    lunes = np.array([(d + 2) % 7 == 0 for d in range(n)])  # 2020-01-01 fue miercoles; el dia 5, lunes
    u = {v: np.full(n, np.nan) for v in ("V1", "V2", "V3", "V4")}
    v1 = np.nan
    for d in range(n):
        if d >= 7 and vivo[d - 7:d].all():
            h = ac[d] - ac[d - 7]
            u["V3"][d], u["V2"][d] = corte_exacto(h, 0.10), corte_escalera(h, 0.10)
            if lunes[d]:
                v1 = u["V2"][d]
        u["V1"][d] = v1
        if d >= 28 and vivo[d - 28:d].all():
            u["V4"][d] = corte_exacto(ac[d] - ac[d - 28], 0.10)
    return u


def main() -> None:
    exige_preregistro("D.md")
    hs, sg = histogramas(), sigmas()
    usado = "--usado" in sys.argv
    tramo_de = np.full(N_DIA, "", object)
    for t, (a, b) in TRAMOS.items():
        tramo_de[a // 1440:b // 1440] = t
    U, base = {}, {}
    for (a, m), (dia, tr, nt) in hs.items():
        u = reglas(dia)
        u["V0"] = np.where(np.isfinite(u["V3"]), FIJO[a], np.nan)
        s = sg[a][0]
        f = np.full(N_DIA, np.nan)
        for d in range(7, N_DIA):
            v = s[d - 7:d]
            if np.isfinite(s[d]) and np.isfinite(v).all():
                f[d] = np.log(s[d] / v.mean())
        real = np.array([corte_exacto(tr[d], 0.10) if tr[d].sum() > 0 else np.nan for d in range(N_DIA)])
        U[a, m], base[a, m] = u, (tr, nt, f, real)
    beta = {}
    for m in ("perpetuo", "spot"):
        x, y = [], []
        for a in ACTIVOS:
            tr, nt, f, real = base[a, m]
            y1 = np.log(real / U[a, m]["V3"])
            ok = np.isfinite(y1) & np.isfinite(f) & (tramo_de == "ajuste")
            x.append(f[ok]), y.append(y1[ok] - y1[ok].mean())
        x, y = np.concatenate(x), np.concatenate(y)
        beta[m] = float(((x - x.mean()) * y).sum() / ((x - x.mean()) ** 2).sum())
    print("beta", beta)
    filas, L, cuota, nh = [], {}, {}, {}
    for (a, m), u in U.items():
        tr, nt, f, real = base[a, m]
        u["V5"] = u["V3"] * np.exp(beta[m] * f)
        for v in u:
            c = np.array([cola(tr[d], u[v][d]) / tr[d].sum() if tr[d].sum() > 0 else np.nan for d in range(N_DIA)])
            cuota[a, m, v] = c
            L[a, m, v] = np.abs(np.log(np.clip(c, 1e-6, None) / 0.10)) + 0 * c
            nh[a, m, v] = np.array([cola(nt[d], u[v][d]) / 22 if np.isfinite(u[v][d]) else np.nan for d in range(N_DIA)])
    np.savez_compressed(DATOS / "d1_u.npz", **{f"{a}_{m}_{v}": U[a, m][v] for (a, m) in U for v in U[a, m]})
    bloque = np.arange(N_DIA) // 30
    tramos = ("ajuste", "seleccion") + (("usado",) if usado else ())
    for t in tramos:
        fam = []
        for m in ("perpetuo", "spot"):
            # el tramo ya usado, solo para la regla adoptada (V3) frente a la de produccion (V1)
            for v, ref in ((("V3", "V1"),) if t == "usado" else
                           (("V0", "V1"), ("V2", "V1"), ("V3", "V1"), ("V4", "V1"), ("V5", "V3"))):
                dif, bl = [], []
                for a in ACTIVOS:
                    x = L[a, m, v] - L[a, m, ref]
                    ok = (tramo_de == t) & np.isfinite(x)
                    dif.append(x[ok]), bl.append(bloque[ok])
                r = remuestrea(np.concatenate(dif), np.concatenate(bl))
                fam.append({"tramo": t, "tipo": m, "contraste": f"{v}-{ref}", "n_dias": r["n"], "bloques": r["bloques"],
                            "efecto_L": r["efecto"], "lo": r["lo"], "hi": r["hi"], "p": r["p"]})
        for x, p in zip(fam, holm([x["p"] for x in fam]), strict=True):
            x["p_holm"] = p
        filas += fam
    escribe_tsv("D1_CONTRASTES.tsv", filas)
    niv = []
    for (a, m, v), c in cuota.items():
        ter = tercil_previo(sg[a][0])
        for t in tramos:
            if t == "usado" and v not in ("V1", "V3"):
                continue
            for q in (-9, 0, 1, 2):
                ok = (tramo_de == t) & np.isfinite(c) & ((ter == q) if q >= 0 else True)
                if ok.sum() == 0:
                    continue
                niv.append({"activo": a, "tipo": m, "regla": v, "tramo": t, "tercil": "todos" if q < 0 else q, "n_dias": int(ok.sum()),
                            "cuota_media_pct": 100 * c[ok].mean(), "cuota_p10": 100 * np.quantile(c[ok], 0.1),
                            "cuota_p90": 100 * np.quantile(c[ok], 0.9), "L": L[a, m, v][ok].mean(),
                            "ordenes_hora": nh[a, m, v][ok].mean(), "U_p50": np.median(U[a, m][v][ok])})
    escribe_tsv("D1_NIVELES.tsv", niv)
    v1 = [np.mean(np.diff(U[k]["V1"][5::7][np.isfinite(U[k]["V1"][5::7])]) != 0) for k in U]
    print("semanas con cambio de U (V1):", np.round(v1, 3))
    for x in filas:
        print({k: (round(y, 4) if isinstance(y, float) else y) for k, y in x.items()})


if __name__ == "__main__":
    main()
