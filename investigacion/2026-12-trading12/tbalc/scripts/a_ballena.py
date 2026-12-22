"""Familia A · la ballena pasiva: identidad con la absorcion, aguante, inventario, magnitud, OI y huellas (A.md)."""

from __future__ import annotations

import sys

import duckdb
import numpy as np
from lib import ACTIVOS, DATOS, T0, V2, carga, escribe_tsv, exige_preregistro, holm, remuestrea
from puntos import VD, W, por_ventana
from sucesos import (
    DIA,
    Serie,
    azar,
    eventos,
    flujo_igual,
    magnitud,
    repartido,
    sumado,
    vivos,
    vuelve,
)
from sucesos import tramo as limites

BLOQUE = 14 * DIA
TR = ("ajuste", "seleccion")


def absorcion_prod(S: Serie) -> tuple[np.ndarray, np.ndarray]:
    """La ABS de app/bot/seguimiento.py sobre el mismo flujo: +1 compra pasiva, -1 venta pasiva, 0 nada, por ventana.
    Devuelve tambien si la ventana cumple su condicion de PRECIO, sin mirar el tamano."""
    v = S.v
    d, n = np.abs(v["D"]), len(v["D"])
    p95 = np.full(n, np.nan)
    for dia in range(30, n // VD + 1):
        x = d[(dia - 30) * VD:dia * VD]
        x = x[np.isfinite(x)]
        if len(x) >= 0.9 * 30 * VD:
            p95[dia * VD:(dia + 1) * VD] = np.quantile(x, 0.95)
    # ATR: media del rango verdadero de las 14 velas de 15 min cerradas antes del cierre de la ventana
    alto, bajo = por_ventana(np.exp(S.h), "max"), por_ventana(np.exp(S.l), "min")
    m = n // 3 * 3
    a15, b15, c15 = alto[:m].reshape(-1, 3).max(axis=1), bajo[:m].reshape(-1, 3).min(axis=1), v["cierre"][2:m:3]
    prev = np.concatenate([[np.nan], c15[:-1]])
    tr = np.maximum(a15, prev) - np.minimum(b15, prev)
    ac = np.concatenate([[0.0], np.cumsum(np.nan_to_num(tr))])
    mal = np.concatenate([[0], np.cumsum(~np.isfinite(tr))])
    k = (np.arange(n) + 1) // 3  # velas de 15 min cerradas al cierre de la ventana j
    atr = np.full(n, np.nan)
    ok = (k >= 14) & (k <= len(tr))
    atr[ok] = (ac[k[ok]] - ac[k[ok] - 14]) / 14
    atr[ok] = np.where(mal[k[ok]] - mal[k[ok] - 14] > 0, np.nan, atr[ok])
    mov = np.concatenate([[np.nan], np.diff(v["cierre"])])
    sg = np.sign(v["D"])
    with np.errstate(invalid="ignore"):
        precio = (d > 0) & (sg * mov <= 0.1 * atr)
        on = precio & (d >= p95)
    return np.where(on, -np.nan_to_num(sg), 0).astype(int), precio


def identidad(SS: dict) -> list[dict]:
    out = []
    for (a, m), S in SS.items():
        ab, precio = absorcion_prod(S)
        for t in TR:
            i, f = (x // W for x in limites(t))
            p, q, r, d = S.v["punto"][i:f], ab[i:f], S.v["r"][i:f], S.v["D"][i:f]
            k = p != 0
            out.append({"activo": a, "tipo": m, "tramo": t, "puntos": int(k.sum()), "absorciones": int((q != 0).sum()),
                        "pct_puntos_que_son_absorcion": 100 * np.mean(q[k] == p[k]),
                        "pct_puntos_que_cumplen_su_regla_de_precio": 100 * np.mean(precio[i:f][k]),
                        "pct_absorciones_que_son_punto": 100 * np.mean(p[q != 0] == q[q != 0]),
                        "pct_puntos_delta_y_precio_mismo_signo": 100 * np.mean(d[k] * r[k] > 0),
                        "pct_ventanas_delta_y_precio_mismo_signo": 100 * np.nanmean(np.where(np.isfinite(d * r), d * r > 0, np.nan))})
    return out


def media(xs) -> float:
    xs = np.asarray([x for x in xs if np.isfinite(x)], float)
    return float(xs.mean()) if len(xs) else np.nan


def aguante(S: Serie, e: dict, fin: int, propio: bool) -> tuple[float, float]:
    """(aguanta 1/0/NaN, fraccion del inventario que queda al volver)."""
    k, r = vuelve(S, e["t"], e["lo"], e["hi"], e["lado"], e["s"], fin)
    if k < 0 or r < 0:
        return np.nan, np.nan
    tam = sumado(S, e, k) if propio else e["usd0"]
    return float(r), 1.0 - repartido(S, e["t"], e["hi"], e["lado"], k)[1].sum() / tam


def oi_ventana(oi: np.ndarray, j: int) -> float:
    """Cambio en % del OI en contratos: del conocido justo antes de la ventana al que se publica 5 min tras su cierre.
    Un OI <= 0 en cualquiera de los dos extremos es un fallo de la fuente: sin dato, no un -100 %."""
    a, b = j * W - 1, j * W + 9
    return 100 * (oi[b] / oi[a] - 1) if a >= 0 and b < len(oi) and oi[a] > 0 and oi[b] > 0 else np.nan


def mide(SS: dict) -> tuple[list[dict], dict]:
    filas, crudo = [], {}
    for t in TR:
        fin = limites(t)[1]
        for m in ("perpetuo", "spot"):
            r = {k: [] for k in ("a1", "a2_v", "a2_c", "b2_v", "b2_c", "a3", "a4", "a5", "oi_pv", "bl", "bl2v", "bl2c", "ag", "agc")}
            for a in ACTIVOS:
                S = SS[a, m]
                evs = eventos(S, t)
                cs, fs = azar(S, evs, t), flujo_igual(S, evs, t)
                oi = np.asarray(carga(a, "oi_base"), float) if m == "perpetuo" else None
                for e, c, f in zip(evs, cs, fs, strict=True):
                    b = e["t"] // BLOQUE
                    ag, inv = aguante(S, e, fin, True)
                    ca = [aguante(S, x, fin, False) for x in c]
                    r["bl"].append(b)
                    r["a1"].append(ag - media(x[0] for x in ca))
                    r["ag"].append(ag), r["agc"].append(media(x[0] for x in ca))
                    # A2: aguante menos el del azar con el inventario en el mismo estado
                    if np.isfinite(ag):
                        lleno = inv >= 0.5
                        cc = media(x[0] for x in ca if (x[1] >= 0.5) == lleno)
                        r["a2_v" if lleno else "a2_c"].append(ag - cc)
                        r["bl2v" if lleno else "bl2c"].append(b)
                        r["b2_v" if lleno else "b2_c"].append(ag)
                    mg = magnitud(S, e["t"])
                    r["a3"].append(mg - media(magnitud(S, (j + 1) * W) for j in f))
                    r["a4"].append(mg - media(magnitud(S, x["t"]) for x in c))
                    if oi is not None:
                        x = oi_ventana(oi, e["j"])
                        r["a5"].append(x - media(oi_ventana(oi, j) for j in f))
                        if e["lado"] < 0:  # venta pasiva por encima de una compra viva de los 7 dias previos
                            r["oi_pv"].append((any(y["alto0"] <= e["bajo0"] for y, _ in vivos(S, e["t"], 1)), x))
            x = {k: np.array(v, float) for k, v in r.items() if k != "oi_pv"}
            crudo[t, m] = r
            def pon(nom, que, z):
                filas.append({"familia": "A", "tramo": t, "tipo": m, "contraste": nom, "que": que, **z})  # noqa: B023
            z = remuestrea(x["a1"], x["bl"])
            z["media"], z["control"] = np.nanmean(x["ag"]), np.nanmean(x["agc"][np.isfinite(x["a1"])])
            pon("A1", "la zona aguanta - AZAR (proporcion)", z)
            z = remuestrea(x["a2_v"], x["bl2v"], x["a2_c"], x["bl2c"])
            pon("A2", "aguante con inventario >=50 % - <50 %, neto de AZAR", z)
            filas[-1]["nota"] = f"aguante {np.mean(x['b2_v']):.3f} con inventario (n {len(x['b2_v'])}) y {np.mean(x['b2_c']) if len(x['b2_c']) else np.nan:.3f} sin el (n {len(x['b2_c'])})"
            pon("A3", "magnitud 4 h - FLUJO igual (sigmas)", remuestrea(x["a3"], x["bl"]))
            pon("A4m", "magnitud 4 h - AZAR (sigmas)", remuestrea(x["a4"], x["bl"]))
            if m == "perpetuo":
                pon("A5", "cambio de OI en contratos en la ventana - FLUJO igual (%)", remuestrea(x["a5"], x["bl"]))
                pv = [y for v, y in r["oi_pv"] if v and np.isfinite(y)]
                pn = [y for v, y in r["oi_pv"] if not v and np.isfinite(y)]
                filas[-1]["nota"] = (f"venta pasiva sobre un inventario vivo: OI {np.mean(pv):+.3f} % (n {len(pv)}), baja en el "
                                     f"{100 * np.mean(np.array(pv) < 0):.0f} %; sin inventario debajo: {np.mean(pn):+.3f} % (n {len(pn)}), baja en el "
                                     f"{100 * np.mean(np.array(pn) < 0):.0f} %")
    return filas, crudo


def huellas() -> list[dict]:
    """A6: ¿el tamano exacto mas repetido en las compras de una hora vuelve en las ventas de las 6 h siguientes?"""
    con = duckdb.connect()
    con.execute(f"SET memory_limit='5GB'; SET threads=5; SET temp_directory='{DATOS}/tmp'; SET TimeZone='UTC'")
    base = int(T0.timestamp()) * 1000
    meses = {"ajuste": [f"{y}-{k:02d}" for y in (2021, 2022, 2023) for k in range(1, 13, 2)],
             "seleccion": [f"2024-{k:02d}" for k in range(1, 13, 2)] + ["2025-01", "2025-03", "2025-05"]}
    out = []
    for t, ms in meses.items():
        for m in ("perpetuo", "spot"):
            sg, bl, ap, apc = [], [], [], []
            for mes in ms:
                f = f"{V2}/grandes/bolsa=binance/mercado={m}/simbolo=BTC/mes={mes}/datos.parquet"
                r = con.execute(
                    f"SELECT (ts_ms - {base}) // 3600000 AS h, lado = 'compra' AS compra, round(base * 100000)::BIGINT AS b, count(*) AS n "
                    f"FROM read_parquet('{f}', hive_partitioning=0) WHERE tipo = 'ejecucion' AND lado IS NOT NULL GROUP BY 1, 2, 3").fetchnumpy()
                h, co, b, n = (np.asarray(r[k]) for k in ("h", "compra", "b", "n"))
                co = co.astype(bool)
                top = {}
                k = np.flatnonzero(co & (n >= 5))
                for i in k[np.lexsort((-b[k], -n[k], h[k]))]:
                    top.setdefault(int(h[i]), int(b[i]))
                ventas = {(int(x), int(y)): int(z) for x, y, z in zip(h[~co], b[~co], n[~co], strict=True)}
                ult = int(h.max())
                for x, bx in top.items():
                    by = top.get(x - 24)
                    if by is None or by == bx or x + 6 > ult:
                        continue
                    cx, cy = (sum(ventas.get((x + i, z), 0) for i in range(1, 7)) for z in (bx, by))
                    sg.append(np.sign(cx - cy)), ap.append(cx > 0), apc.append(cy > 0), bl.append(x * 60 // BLOQUE)
            z = remuestrea(np.array(sg, float), np.array(bl))
            out.append({"familia": "A", "tramo": t, "tipo": m, "contraste": "A6",
                        "que": "BTC: el tamano repetido en compras vuelve en ventas mas que el del dia anterior (signo medio)", **z,
                        "nota": f"aparece alguna vez: {100 * np.mean(ap):.1f} % frente a {100 * np.mean(apc):.1f} % el de control"})
    return out


def main() -> None:
    exige_preregistro("A.md")
    SS = {(a, m): Serie(a, m) for a in ACTIVOS for m in ("perpetuo", "spot")}
    ide = identidad(SS)
    escribe_tsv("A0_IDENTIDAD.tsv", ide)
    for x in ide:
        print({k: (round(v, 1) if isinstance(v, float) else v) for k, v in x.items()})
    if "--solo-identidad" in sys.argv:
        return
    filas, _ = mide(SS)
    filas += huellas()
    for t in TR:
        g = [x for x in filas if x["tramo"] == t]
        for x, p in zip(g, holm([x["p"] for x in g]), strict=True):
            x["p_holm"] = p
    cab = ["familia", "tramo", "tipo", "contraste", "que", "n", "n_ef", "bloques", "media", "control", "efecto", "lo", "hi", "p", "p_holm", "nota"]
    escribe_tsv("A_CONTRASTES.tsv", filas, cab)
    for x in filas:
        print("\t".join(f"{x.get(k, ''):.4g}" if isinstance(x.get(k), float) else str(x.get(k, "")) for k in cab[1:]))


if __name__ == "__main__":
    main()
