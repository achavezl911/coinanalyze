"""T52-A · app/cambios.py sobre la cinta publica del estudio T52: los pesos de la sigma del dia y cada cuanto sale cada clase.

    python cinta.py sigma       ajusta los pesos (SIGMA4H.tsv)
    python cinta.py frecuencia  cuenta los avisos de cada clase con el codigo de la app (FRECUENCIA.tsv), junto a los del estudio
    python cinta.py lapso       cuanto crece con el tiempo el cambio del OI, en desviaciones de una hora por raiz de horas (LAPSO_OI.tsv)

Los datos son los del estudio (TDISC_SALIDA/base, minuto a minuto desde 2020-01-01), llevados a velas de 5 min como las que guarda
el sistema. Se corre con el python de la investigacion (numpy, pandas, duckdb); la app no los usa."""
from __future__ import annotations

import os
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd

AQUI = Path(__file__).resolve().parents[1]
RAIZ = AQUI.parents[2]
sys.path.insert(0, str(RAIZ))
BASE = Path(os.environ.get("TDISC_SALIDA", "/datos/investigacion/trading12/tdisc")) / "base"
HISTOGRAMA = "/datos/derivados/v2/histograma/bolsa=binance/mercado=perpetuo/*/*/*.parquet"
ACTIVOS = ("BTC", "ETH", "SOL")
ORIGEN = 1577836800
TRAMOS = {"ajuste": ("2020-01-01", "2024-01-01"), "seleccion": ("2024-01-01", "2025-07-01")}


def segundo(fecha: str) -> int:
    return int(pd.Timestamp(fecha, tz="UTC").timestamp())


def minutos(s: str, col: str) -> np.ndarray:
    return np.load(BASE / f"{s}_{col}.npy", mmap_mode="r")


def velas(s: str, m: int) -> dict[str, np.ndarray]:
    """Velas de m minutos; con menos del 90 % de sus minutos, NaN."""
    out, n = {}, len(minutos(s, "c")) // m
    hay = np.isfinite(np.asarray(minutos(s, "c"))[: n * m].reshape(n, m))
    ok, filas = hay.mean(1) >= 0.9, np.arange(n)
    for k, col in (("o", "o"), ("h", "h"), ("l", "l"), ("c", "c"), ("v", "v"), ("d", "dperp"), ("ds", "dspot")):
        x = np.asarray(minutos(s, col))[: n * m].reshape(n, m)
        with np.errstate(all="ignore"):
            if k == "o":
                y = x[filas, np.argmax(hay, 1)]
            elif k == "c":
                y = x[filas, m - 1 - np.argmax(hay[:, ::-1], 1)]
            elif k in "hl":
                y = (np.fmax if k == "h" else np.fmin).reduce(x, 1)
            else:
                y = np.where(np.isfinite(x).mean(1) >= 0.9, np.nansum(x, 1), np.nan)
        out[k] = np.where(ok, y, np.nan)
    return out


def serie(s: str):
    from app.cambios import DIA, Serie

    v5, v4 = velas(s, 5), velas(s, 240)
    x = Serie(ORIGEN, ORIGEN + 300 * len(v5["c"]))
    for k in ("h", "l", "c", "v", "d", "ds"):
        x.col[k] = v5[k].tolist()
    x.col["oi"] = np.asarray(minutos(s, "oi"))[4::5].tolist()
    x.velas4h = {ORIGEN + 14400 * i: f for i, f in enumerate(zip(*(v4[k].tolist() for k in "ohlc"), strict=True)) if f[0] == f[0]}
    p = pd.read_parquet(BASE / f"{s}_pagos.parquet")
    p = p[p["bolsa"] == "binance"].sort_values("i")
    horas = p["i"].diff() / 60
    f8 = p["tasa"] * 8 / horas.where(horas <= 8.01)
    x.funding = {ORIGEN + 60 * int(i): float(f) for i, f in zip(p["i"], f8, strict=True) if i % 480 == 0 and f == f}
    x.tramos = {"binance_usdm": [(ORIGEN, ORIGEN + 5000 * DIA)]}
    return x


def ordenes(x, s: str, tipo: str, medio_log2: bool = False) -> None:
    """El flujo por tamano de Binance: `ejecucion` (la del estudio) o `grupo_1ms` (la orden de orderflow_orden)."""
    import duckdb

    k = "floor(2 * log2(sqrt(usd_desde * usd_hasta)))::int" if medio_log2 else "cubo"
    d = duckdb.connect().execute(
        f"select epoch(ts)::bigint // 3600 * 3600 as h, {k} as k, sum(n)::double as n,"
        f" sum(case when lado = 'compra' then usd else -usd end) as neto from read_parquet('{HISTOGRAMA}', hive_partitioning = 1)"
        f" where simbolo = '{s}' and tipo = '{tipo}' and lado is not null group by all").df()
    x.tamanos, x.grandes = {}, {}
    for h, c, neto in zip(d["h"].tolist(), d["k"].tolist(), d["neto"].tolist(), strict=True):
        x.grandes.setdefault(h, {})[c] = neto
    dia = d.groupby([d["h"] // 86400 * 86400, "k"])["n"].sum()
    for (t, c), n in dia.items():
        x.tamanos.setdefault(int(t), {})[int(c)] = float(n)
    x.memoria.clear()


def rv5(s: str) -> dict[int, float]:
    c5 = np.asarray(minutos(s, "c"))[4::5]
    r2 = np.full(len(c5), np.nan)
    r2[1:] = np.diff(np.log(c5)) ** 2
    n = len(r2) // 288
    x = r2[: n * 288].reshape(n, 288).sum(1)
    return {ORIGEN + 86400 * i: float(np.log(y)) for i, y in enumerate(x) if np.isfinite(y) and y > 0}


def sigma() -> None:
    """MCO de ln(varianza de 5 min del dia) contra la de Garman-Klass de 4 h de ayer, 7 y 30 dias. Ajuste: hasta 2023-12-31."""
    from app import cambios as k

    filas = []
    for s in ACTIVOS:
        x = serie(s)
        y, z = k.varianzas(x), rv5(s)
        dias, reg = [], []
        for d in sorted(z):
            v = [y.get(d - j * 86400) for j in range(1, 31)]
            hay = [u for u in v if u is not None]
            siete = [u for u in v[:7] if u is not None]
            if v[0] is not None and len(hay) >= 27 and len(siete) >= 6:
                dias.append(d)
                reg.append((1.0, v[0], np.mean(siete), np.mean(hay)))
        dias, reg, obj = np.array(dias), np.array(reg), np.array([z[d] for d in dias])
        aj = dias < segundo("2024-01-01")
        w = np.linalg.lstsq(reg[aj], obj[aj], rcond=None)[0]
        for t, m in (("ajuste", aj), ("seleccion", ~aj & (dias < segundo("2025-07-01")))):
            r = obj[m] - reg[m] @ w
            filas.append({"moneda": s, "tramo": t, "dias": int(m.sum()), "w0": w[0], "w1": w[1], "w7": w[2], "w30": w[3],
                          "r2": 1 - r.var() / obj[m].var(), "qlike": float(np.mean(np.exp(r) - r - 1)),
                          "sesgo_ln": float(r.mean())})
    d = pd.DataFrame(filas)
    d.to_csv(AQUI / "tablas" / "SIGMA4H.tsv", sep="\t", index=False, float_format="%.10g")
    print(d.to_string())


def sigma_del_estudio(s: str) -> dict[int, float]:
    """La de M1 con velas de 5 min y reajuste mensual (scripts/comun.py del estudio; TDISC_SCRIPTS dice donde esta)."""
    sys.path.insert(0, os.environ.get("TDISC_SCRIPTS", str(AQUI.parent / "tdisc" / "scripts")))
    import comun

    return {ORIGEN + 86400 * i: float(y) for i, y in enumerate(comun.sigma_m1(np.asarray(minutos(s, "c")))) if np.isfinite(y)}


def frecuencia() -> None:
    """Cada clase se cuenta desde el primer aviso del estudio en esa moneda: antes, a uno de los dos le faltaba historia."""
    from app import cambios as k

    est = pd.read_csv(AQUI.parent / "tdisc" / "tablas" / "T52_frecuencia.tsv", sep="\t").set_index(["clase", "tramo", "moneda"])
    suya = {"funding_signo": "funding_signo_binance", "funding_extremo": "funding_extremo_binance", "en rango": "rango_entra", "sale": "rango_rompe"}
    filas = []
    for s in ACTIVOS:
        x = serie(s)
        variantes = [(n, n, None) for n in k.CLASES if not n.startswith(("hueco", "tendencia", "ballena"))]
        variantes += [("rango", "rango, con la sigma del estudio", "sigma"), ("regimen_vol", "regimen_vol, con la sigma del estudio", "sigma")]
        variantes += [("ballena", "ballena, ejecuciones como el estudio", ("ejecucion", False)), ("ballena", "ballena, orden de 1 ms", ("grupo_1ms", False)),
                      ("ballena", "ballena, orden de 1 ms en medios log2 (la app)", ("grupo_1ms", True))]
        for clase, nombre, carga in variantes:
            x.memoria.clear()
            if carga == "sigma":
                x.memoria["sigmas"] = sigma_del_estudio(s)
            elif isinstance(carga, tuple):
                ordenes(x, s, *carga)
            c, t0 = k.CLASES[clase], time.perf_counter()
            hechos = k.avanza(c, k.Estado(c.inicial, vista=ORIGEN), k.marcas(c, x, s, ORIGEN, x.hasta))
            dt = time.perf_counter() - t0
            grupos = {f"{nombre} · entra": [h for h in hechos if h.a == "en rango"], f"{nombre} · sale": [h for h in hechos if h.a != "en rango"]} \
                if clase == "rango" else {nombre: hechos}
            for g, hs in grupos.items():
                e = np.array([h.e for h in hs])
                ref = suya.get("en rango" if g.endswith("entra") else "sale" if g.endswith("sale") else clase, clase)
                for t, (a, z) in TRAMOS.items():
                    f = est.loc[(ref, t, s)] if (ref, t, s) in est.index else None
                    n0 = int(f["avisos"]) if f is not None else 0
                    ini = segundo(z) - round(f["avisos"] / f["por_semana"] * 7 * 86400) if n0 else segundo(a)
                    n = int(((e >= max(segundo(a), ini - 86400)) & (e < segundo(z))).sum())
                    filas.append({"clase": g, "moneda": s, "tramo": t, "app": n, "estudio": n0, "diferencia_pct": 100 * (n / n0 - 1) if n0 else np.nan,
                                  "segundos": dt})
    d = pd.DataFrame(filas)
    d.to_csv(AQUI / "tablas" / "FRECUENCIA.tsv", sep="\t", index=False, float_format="%.4g")
    t = d.groupby(["clase", "tramo"], sort=False)[["app", "estudio"]].sum()
    t["diferencia_pct"] = 100 * (t["app"] / t["estudio"] - 1)
    print(d.pivot_table(index="clase", columns=["tramo", "moneda"], values="diferencia_pct", sort=False).round(1).to_string())
    print(t.round(2).to_string())


def lapso() -> None:
    """Hasta que silencio vale comparar con la misma linea: si el cambio crece con la raiz del tiempo, su desviacion se queda en 1."""
    filas = []
    for s in ACTIVOS:
        x = np.log(np.asarray(minutos(s, "oi"))[4::5].astype(float))
        x[~np.isfinite(x)] = np.nan
        e = ORIGEN + 300 * (np.arange(len(x)) + 1)
        hora = np.full(len(x), np.nan)
        hora[12:] = x[12:] - x[:-12]
        sd = pd.Series(hora).shift().rolling(8640, min_periods=4320).std().to_numpy()
        for t, (a, z) in TRAMOS.items():
            for h in (1, 3, 6, 12, 24, 48, 72, 168):
                d = np.full(len(x), np.nan)
                d[12 * h:] = x[12 * h:] - x[:-12 * h]
                r = (d / (sd * np.sqrt(h)))[(e >= segundo(a)) & (e < segundo(z))]
                r = r[np.isfinite(r)]
                filas.append({"moneda": s, "tramo": t, "horas": h, "n": len(r), "n_efectivo": len(r) // (12 * h), "desviacion": r.std(),
                              "pct_mas_de_4": 100 * (abs(r) >= 4).mean()})
    pd.DataFrame(filas).to_csv(AQUI / "tablas" / "LAPSO_OI.tsv", sep="\t", index=False, float_format="%.4g")


if __name__ == "__main__":
    {"sigma": sigma, "frecuencia": frecuencia, "lapso": lapso}[sys.argv[1]]()
