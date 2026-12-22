"""Los datos de los cinco mapas de calor de muestra (BTC, un dia real, hora de Ciudad de Mexico) -> DATOS/mapas.json.

Lo que no se midio va como null y el dibujo lo raya: un hueco no es una zona fria. Solo salen sumas por celda.
"""

from __future__ import annotations

import glob
import gzip
import json
from datetime import UTC, datetime
from types import SimpleNamespace

import numpy as np
from a_explora import FLUJO, LIBRO, LIBROS, NM, PERP, T1, conexion, propio
from lib import DATOS
from puntos import W, episodios
from sucesos import repartido, sumado

DIA_LIBRO = datetime(2026, 12, 19, 6, tzinfo=UTC)  # 00:00 en Ciudad de Mexico; el hueco propio es de 13:02 a 16:01
DIA_ORDENES = datetime(2026, 12, 13, 6, tzinfo=UTC)  # el ultimo dia entero de ordenes una a una en la muestra de produccion
SPOT = ("binance_spot", "bybit_spot", "coinbase_spot")  # las que guardan >= 1,5 % de libro a cada lado
TRAMO = 10  # minutos por columna
MUESTRA = "/home/impl/muestra-mercado/actual"


def rejilla(p: np.ndarray, paso: float, margen: float) -> np.ndarray:
    p = p[np.isfinite(p)]
    return np.arange(np.floor(p.min() * (1 - margen) / paso), np.ceil(p.max() * (1 + margen) / paso) + 1) * paso


def lista(x: np.ndarray) -> list:
    return [[None if not np.isfinite(v) else round(float(v), 1) for v in f] for f in x]


def libro(con, t0: int, px: np.ndarray, paso: float = 20.0) -> dict:
    """USD medios en espera por celda, sumando las tres bolsas. Hace falta que las tres lleguen a ese precio."""
    b = rejilla(px, paso, 0.010)
    n = len(b) - 1
    suma, veces, fotos = np.zeros((144, len(SPOT), n)), np.zeros((144, len(SPOT), n)), np.zeros((144, len(SPOT)))
    for i, v, cn, cs, vn, vs, q, ac, av in con.execute(
            f"SELECT epoch(ts)::BIGINT // 60 - {t0} AS i, venue, cn, cs, vn, vs, paso, ac, av FROM {LIBROS} "
            f"WHERE symbol = 'BTC' AND venue IN {SPOT} AND epoch(ts)::BIGINT // 60 - {t0} BETWEEN 0 AND 1439").fetchall():
        k, j = i // TRAMO, SPOT.index(v)
        fotos[k, j] += 1
        cs, vs = (np.array(x.strip("{}").split(","), float) for x in (cs, vs))
        pc, pv = cn - q * np.arange(len(cs)), vn + q * np.arange(len(vs))
        h = np.histogram(np.r_[pc, pv], b, weights=np.r_[cs * pc, vs * pv])[0]
        llega = (b[:-1] >= max(ac, pc[-1])) & (b[1:] <= min(av, pv[-1] + q))
        suma[k, j] += np.where(llega, h, 0)
        veces[k, j] += llega
    with np.errstate(invalid="ignore", divide="ignore"):
        m = np.where(veces >= 5, suma / veces, np.nan).sum(axis=1)
    est = np.where(np.isfinite(m), 0, np.where((fotos.min(axis=1) < 5)[:, None], 1, 2))
    return {"bordes": b.tolist(), "celda": lista(m), "estado": est.tolist()}


def ejecutado(con, t0: int, px: np.ndarray, paso: float = 50.0) -> dict:
    """USD comprados y vendidos a mercado en futuros (tres bolsas); cada minuto, a su precio medio en cada bolsa."""
    b = rejilla(px, paso, 0.004)
    n = len(b) - 1
    c, v, mins = np.zeros((144, n)), np.zeros((144, n)), np.zeros((144, len(PERP)))
    for i, ve, cu, vu, p in con.execute(
            f"SELECT epoch(minuto)::BIGINT // 60 - {t0} AS i, venue, sum(cu), sum(vu), sum(cu + vu) / nullif(sum(cb + vb), 0) FROM {FLUJO} "
            f"WHERE symbol LIKE 'BTC%' AND venue IN {PERP} AND epoch(minuto)::BIGINT // 60 - {t0} BETWEEN 0 AND 1439 GROUP BY 1, 2").fetchall():
        k = i // TRAMO
        mins[k, PERP.index(ve)] += 1
        if p is None:
            continue
        j = int(np.searchsorted(b, p, side="right")) - 1
        if 0 <= j < n:
            c[k, j] += cu
            v[k, j] += vu
    falta = mins.min(axis=1) < TRAMO
    return {"bordes": b.tolist(), "compra": lista(c), "venta": lista(v), "falta": falta.tolist()}


def liquidaciones(t0: int, bordes: list, falta: list) -> dict:
    """USD liquidados por celda y lado, al precio de ejecucion (o al de la orden si no hay otro)."""
    b = np.array(bordes)
    out = {k: np.zeros((144, len(b) - 1)) for k in ("long", "short")}
    n = {"long": 0, "short": 0}
    for f in sorted(glob.glob("/datos/externo/libro-produccion/liq-evento/liq-evento-2026-12-*.psv.gz")):
        with gzip.open(f, "rt") as g:
            for linea in g:
                x = linea.rstrip("\n").split("|")
                if not x[1].startswith("BTC"):
                    continue
                m = int(datetime.fromisoformat(x[0]).timestamp()) // 60 - t0
                if not 0 <= m < 1440:
                    continue
                p = float(x[8] or x[5])
                j = int(np.searchsorted(b, p, side="right")) - 1
                n[x[3]] += 1
                if 0 <= j < len(b) - 1:
                    out[x[3]][m // TRAMO, j] += float(x[4])
    return {"bordes": bordes, **{k: lista(v) for k, v in out.items()}, "n": n, "falta": falta}


def ordenes(t0: int, paso: float = 50.0) -> dict:
    """Ordenes M de al menos U (la definicion de BALLENA.md, ultimo valor publicado), por celda, futuros y spot aparte."""
    d = np.load(DATOS / "d1_u.npz")
    U = {m: float(d[f"BTC_{m}_V3"][-1]) for m in ("perpetuo", "spot")}
    sel = {m: [] for m in U}
    todo = []
    with gzip.open(f"{MUESTRA}/orderflow_orden.csv.gz", "rt") as g:
        cab = next(g).rstrip("\n").split(",")
        col = {k: i for i, k in enumerate(cab)}
        for linea in g:
            x = linea.rstrip("\n").split(",")
            if x[col["symbol"]] != "BTC":
                continue
            m = int(datetime.fromisoformat(x[col["ts"]]).timestamp()) // 60 - t0
            if not 0 <= m < 1440:
                continue
            usd, p = float(x[col["usd"]]), float(x[col["precio_medio"]])
            todo.append((m, p))
            q = "spot" if x[col["tipo"]] == "spot" else "perpetuo"
            if usd >= U[q]:
                sel[q].append((m, p, usd, x[col["compra"]] == "t"))
    t = np.array(todo)
    precio = [float(np.median(t[t[:, 0] // TRAMO == k, 1])) if (t[:, 0] // TRAMO == k).any() else None for k in range(144)]
    b = rejilla(np.array([p for p in precio if p]), paso, 0.004)
    out = {"bordes": b.tolist(), "precio": precio, "U": U}
    for q, xs in sel.items():
        c = {}
        for m, p, usd, co in xs:
            j = int(np.searchsorted(b, p, side="right")) - 1
            if 0 <= j < len(b) - 1:
                e = c.setdefault((m // TRAMO, j, co), [0, 0.0])
                e[0] += 1
                e[1] += usd
        out[q] = [[k, j, co, n, round(u)] for (k, j, co), (n, u) in sorted(c.items())]
    return out


def inventario(o: dict, t0: int) -> dict:
    """Puntos del dia y lo que queda, estimado, de los episodios de los 7 dias previos, a la ultima hora del mapa."""
    w = NM // W
    m = o["px"].reshape(w, W)
    vacio = ~np.isfinite(m).any(axis=1)
    m[vacio] = 0
    alto, bajo = np.where(vacio, np.nan, np.nanmax(m, axis=1)), np.where(vacio, np.nan, np.nanmin(m, axis=1))
    with np.errstate(invalid="ignore"):
        punto = np.where(o["ok"] & (o["ab"] > 0) & (o["ab"] >= o["Q"]), -np.sign(o["D"]), 0)
    v = {"punto": np.nan_to_num(punto).astype(int), "absorbido": o["ab"], "alto": alto, "bajo": bajo}
    j = np.flatnonzero(v["punto"])
    S = SimpleNamespace(pj=j, plado=v["punto"][j], pusd=v["absorbido"][j], palto=np.log(alto[j]), pbajo=np.log(bajo[j]))
    i0 = t0 - T1
    fin = i0 + 1440
    out = []
    for e in episodios(v):
        t = (e["j"] + 1) * W
        if not fin - 7 * 1440 <= t <= fin:
            continue
        hi = np.log(e["alto0"]) if e["lado"] > 0 else -np.log(e["bajo0"])
        tam = sumado(S, e, fin)
        out.append({"t": t - i0, "lado": e["lado"], "bajo": e["bajo0"], "alto": e["alto0"], "usd": round(tam),
                    "queda": round(max(tam - repartido(S, t, hi, e["lado"], fin)[1].sum(), 0.0))})
    return {"episodios": out, "Q": float(o["Q"][i0 // W + 200])}


def main() -> None:
    con = conexion()
    o = propio(con, "BTC")
    t0 = int(DIA_LIBRO.timestamp()) // 60
    i0 = t0 - T1
    px = o["px"][i0:i0 + 1440].copy()
    precio = [None if not np.isfinite(x).any() else float(np.nanmean(x)) for x in px.reshape(144, TRAMO)]
    ej = ejecutado(con, t0, px)
    out = {"dia": "19 de diciembre de 2026", "dia_ordenes": "13 de diciembre de 2026", "precio": precio, "libro": libro(con, t0, px), "ejecutado": ej,
           "liquidaciones": liquidaciones(t0, ej["bordes"], ej["falta"]), "ordenes": ordenes(int(DIA_ORDENES.timestamp()) // 60),
           "inventario": inventario(o, t0)}
    (DATOS / "mapas.json").write_text(json.dumps(out))
    l_ = np.array(out["libro"]["estado"])
    print("libro: celdas con dato, sin captura, fuera de alcance", [(l_ == k).sum() for k in (0, 1, 2)], "| columnas sin flujo", sum(ej["falta"]))
    print("liquidaciones", out["liquidaciones"]["n"], "| ordenes", {k: sum(x[3] for x in out["ordenes"][k]) for k in ("perpetuo", "spot")}, out["ordenes"]["U"])
    print("episodios vivos o del dia", len(out["inventario"]["episodios"]), "Q", out["inventario"]["Q"])
    for x in out["inventario"]["episodios"]:
        print(x)
    print(LIBRO)


if __name__ == "__main__":
    main()
