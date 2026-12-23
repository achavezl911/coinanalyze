"""Que cambio de verdad en lo que lee cada estudio: celdas distintas entre la rejilla vieja y la nueva, por tramo. No mide nada de los estudios.

INSUMOS.tsv: por serie y tramo, celdas con dato antes y ahora, celdas distintas y dias tocados. Sirve para decir por que T39 y TDIV no se repiten.
SUMAS_TCTX.tsv: las sumas de las tres bolsas de TCTX (p3 y s3), mes a mes de 2023, antes y ahora.
HISTOGRAMA.tsv: dias en que cambia el histograma que lee D1, por moneda, mercado y tramo; y si el viejo rehecho es el que estaba guardado.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

import duckdb
import numpy as np
from compara import escribe

DATOS = Path(os.environ.get("REP2_DATOS", "/datos/investigacion/trading12/rep2"))
VIEJAS = Path("/datos/investigacion/trading12")
DIA0 = np.datetime64("2020-01-01")
TRAMOS = {"ajuste": ("2020-01-01", "2024-01-01"), "seleccion": ("2024-01-01", "2025-07-01"), "tramo ya usado": ("2025-07-01", "2026-12-16")}


def compara(estudio: str, serie: str, a: np.ndarray, b: np.ndarray) -> list[list]:
    out, n = [], min(len(a), len(b))
    dif = ~((a[:n] == b[:n]) | (np.isnan(a[:n]) & np.isnan(b[:n])))
    for t, (i, f) in TRAMOS.items():
        i, f = (int((np.datetime64(x) - DIA0).astype(int)) * 1440 for x in (i, f))
        q = slice(i, min(f, n))
        d = np.flatnonzero(dif[q])
        out.append([estudio, serie, t, int(np.isfinite(a[q]).sum()), int(np.isfinite(b[q]).sum()), len(d), len(np.unique(d // 1440))])
    return out


def series() -> None:
    filas = []
    for p in sorted((DATOS / "nuevo" / "tbalc" / "min").glob("*.npy")):
        filas += compara("TBAL", p.stem, *(np.load(x, mmap_mode="r").astype(float) for x in (VIEJAS / "tbalc" / "min" / p.name, p)))
    for p in sorted((DATOS / "nuevo" / "tdisc" / "base").glob("*.npy")):
        filas += compara("TDIS", p.stem, *(np.load(x, mmap_mode="r").astype(float) for x in (VIEJAS / "tdisc" / "base" / p.name, p)))
    sumas = []
    mes = (DIA0 + np.arange(2541)).astype("datetime64[M]").astype(str)[np.arange(2541 * 1440) // 1440]
    for s in ("BTC", "ETH", "SOL"):
        with np.load(VIEJAS / "tctx" / f"m1_{s}.npz") as v, np.load(DATOS / "nuevo" / "tctx" / f"m1_{s}.npz") as w:
            for k in v.files:
                filas += compara("TCTX", f"{s}_{k}", v[k].astype(float), w[k].astype(float))
            for k in ("oi_sabido", "oi_etiqueta"):
                filas += compara("TCTX", f"{s}_oi (crudo) -> {k} (cinta)", v["oi"], w[k])
            for k, nombre in (("p3v", "perpetuo"), ("s3v", "spot")):
                a, b = v[k].astype(float), w[k].astype(float)
                for m in sorted({x for x in np.unique(mes) if x.startswith("2023")}):
                    q = mes == m
                    fa, fb = np.isfinite(a[q]), np.isfinite(b[q])
                    sumas.append([s, nombre, m, int(fa.sum()), int(fb.sum()), f"{np.nansum(a[q]):.6g}", f"{np.nansum(b[q]):.6g}",
                                  f"{100 * (np.nansum(b[q]) / np.nansum(a[q]) - 1):.3g}" if fa.any() else "NA"])
    escribe("INSUMOS.tsv", ["estudio", "serie", "tramo", "con_dato_antes", "con_dato_ahora", "celdas_distintas", "dias_tocados"], filas)
    escribe("SUMAS_TCTX.tsv", ["moneda", "mercado", "mes", "minutos_con_las_tres_antes", "minutos_ahora", "usd_antes", "usd_ahora", "cambio_pct"], sumas)


def igual(x: np.ndarray, y: np.ndarray) -> np.ndarray:
    return np.isclose(x, y, rtol=1e-9, atol=0)  # el orden en que se suma mueve la cifra 15


def histograma() -> None:
    """Tal como se lee, antes de quitar meses."""
    a, b, g = (np.load(x) for x in (DATOS / "viejo" / "tbalc" / "d1_hist.npz", DATOS / "nuevo" / "tbalc" / "d1_hist.npz", VIEJAS / "tbalc" / "d1_hist.npz"))
    print("histograma viejo rehecho = el guardado (salvo la cifra 15):", all(igual(a[k], g[k]).all() for k in g.files), len(g.files))
    hist = []
    for k in g.files:
        if not k.endswith("_0"):
            continue
        s, m, _ = k.split("_")
        x, y = a[k].sum(1), b[k].sum(1)
        for t, (i, f) in TRAMOS.items():
            i, f = (int((np.datetime64(z) - DIA0).astype(int)) for z in (i, f))
            q = slice(i, f)
            hist.append([s, m, t, int((x[q] > 0).sum()), int((y[q] > 0).sum()), int((~igual(a[k][q], b[k][q])).any(1).sum()), f"{x[q].sum():.6g}", f"{y[q].sum():.6g}"])
    escribe("HISTOGRAMA.tsv", ["moneda", "mercado", "tramo", "dias_antes", "dias_ahora", "dias_distintos", "usd_antes", "usd_ahora"], hist)
    # ballena de T52: horas del perpetuo de Binance sin una sola ejecucion, fuera de los meses de la lista
    con = duckdb.connect()
    for brazo, ruta in (("vieja", VIEJAS / "tdisc" / "base"), ("nueva", DATOS / "nuevo" / "tdisc" / "base")):
        print(brazo, con.sql(f"""SELECT simbolo, count(DISTINCT hora) AS horas, min(hora) AS a, max(hora) AS z, max(hora) - min(hora) + 1 - count(DISTINCT hora) AS faltan
            FROM read_parquet('{ruta}/grandes_hora.parquet') GROUP BY 1 ORDER BY 1""").fetchall())


if __name__ == "__main__":
    if sys.argv[1:] != ["histograma"]:
        series()
    histograma()
