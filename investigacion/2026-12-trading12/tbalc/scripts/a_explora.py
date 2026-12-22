"""EXPLORATORIO de A: (1) ¿la huella por tamano es una entidad o un tamano de moda?; (2) reposicion con el libro propio.

Nada de esto decide. La huella se mira hacia atras en el tiempo y en el mismo lado: si el tamano repetido sale IGUAL en las
ventas de ANTES que en las de despues, no es alguien que compro y luego vende, es un tamano corriente a esa hora.
"""

from __future__ import annotations

import duckdb
import numpy as np
from lib import ACTIVOS, DATOS, T0, V2, escribe_tsv, remuestrea

LIBRO = "/datos/externo/libro-produccion/copia-dato"
PERP = ("binance_usdm", "bybit_linear", "okx_swap")


def huella() -> list[dict]:
    con = conexion()
    base = int(T0.timestamp()) * 1000
    ms = {"ajuste": [f"{y}-{k:02d}" for y in (2021, 2022, 2023) for k in range(1, 13, 2)],
          "seleccion": [f"2024-{k:02d}" for k in range(1, 13, 2)] + ["2025-01", "2025-03", "2025-05"]}
    out = []
    for t in ms:
        for m in ("perpetuo", "spot"):
            r_, bl, red = {k: [] for k in ("ventas despues", "ventas antes", "compras despues", "compras antes")}, [], []
            for mes in ms[t]:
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
                N = {(int(x), int(y), bool(z)): int(w) for x, y, z, w in zip(h, b, co, n, strict=True)}
                a0, a1 = int(h.min()), int(h.max())
                for x, bx in top.items():
                    by = top.get(x - 24)
                    if by is None or by == bx or x + 6 > a1 or x - 6 < a0:
                        continue
                    for nom, sig, lado in (("ventas despues", 1, False), ("ventas antes", -1, False), ("compras despues", 1, True), ("compras antes", -1, True)):
                        cx, cy = (sum(N.get((x + sig * i, z, lado), 0) for i in range(1, 7)) for z in (bx, by))
                        r_[nom].append(np.sign(cx - cy))
                    bl.append(x // (24 * 14)), red.append(bx % 100000 == 0 or bx % 50000 == 0)
            for nom, y in r_.items():
                out.append({"tramo": t, "tipo": m, "que": f"huella: el tamano repetido en compras frente al de ayer, en las {nom} 6 h (signo medio)",
                            **remuestrea(np.array(y, float), np.array(bl)), "nota": f"tamano redondo (0,5 o 1 BTC): {100 * np.mean(red):.0f} %"})
            z = remuestrea(np.array(r_["ventas despues"], float) - np.array(r_["ventas antes"], float), np.array(bl))
            out.append({"tramo": t, "tipo": m, "que": "huella: ventas despues - ventas antes (lo que quedaria para una entidad que compra y luego vende)", **z})
            z = remuestrea(np.array(r_["ventas despues"], float) - np.array(r_["compras despues"], float), np.array(bl))
            out.append({"tramo": t, "tipo": m, "que": "huella: ventas despues - compras despues", **z})
    return out


def prof(precio: float, precios: np.ndarray, tam: np.ndarray, pb: float, lado: int) -> float:
    d = lado * 1e4 * (precio - precios) / precio
    return float(tam[(d >= -1) & (d <= pb)].sum())


FLUJO = (f"read_csv('{LIBRO}/flujo-minuto/*.psv.gz', delim='|', header=false, auto_detect=false, quote='', escape='', "
         "columns={'minuto':'TIMESTAMPTZ','venue':'VARCHAR','symbol':'VARCHAR','cu':'DOUBLE','vu':'DOUBLE','cb':'DOUBLE','vb':'DOUBLE',"
         "'c':'BIGINT','v':'BIGINT','ce':'BIGINT'})")
LIBROS = (f"read_csv('{LIBRO}/libro-minuto/*.psv.gz', delim='|', header=false, auto_detect=false, quote='', escape='', "
          "columns={'ts':'TIMESTAMPTZ','venue':'VARCHAR','symbol':'VARCHAR','ts_libro':'VARCHAR','compra':'DOUBLE','venta':'DOUBLE','paso':'DOUBLE',"
          "'cn':'DOUBLE','cs':'VARCHAR','vn':'DOUBLE','vs':'VARCHAR','ac':'DOUBLE','av':'DOUBLE'})")
T1 = int(np.datetime64("2026-11-09").astype("datetime64[s]").astype(int)) // 60  # primer minuto del flujo propio
NM = 44 * 1440


def conexion() -> duckdb.DuckDBPyConnection:
    con = duckdb.connect()
    con.execute(f"SET memory_limit='5GB'; SET threads=5; SET temp_directory='{DATOS}/tmp'; SET TimeZone='UTC'")
    return con


def propio(con: duckdb.DuckDBPyConnection, a: str) -> dict:
    """Las ventanas de puntos.py con el flujo propio de futuros (tres bolsas con los 5 minutos, o nada). El precio es el
    medio de cada minuto en Binance: la captura por minuto no guarda maximo ni minimo."""
    cu, ve, px, hay = np.zeros(NM), np.zeros(NM), np.full(NM, np.nan), np.zeros(NM, int)
    for v in PERP:
        r = con.execute(f"SELECT epoch(minuto)::BIGINT // 60 - {T1} AS i, sum(cu) AS c, sum(vu) AS v, sum(cu + vu) / nullif(sum(cb + vb), 0) AS p "
                        f"FROM {FLUJO} WHERE venue = '{v}' AND symbol LIKE '{a}%' GROUP BY 1").fetchnumpy()
        i = np.asarray(r["i"]).astype(int)
        ok = (i >= 0) & (i < NM)
        i = i[ok]
        cu[i] += np.asarray(r["c"])[ok]
        ve[i] += np.asarray(r["v"])[ok]
        hay[i] += 1
        if v == "binance_usdm":
            px[i] = np.asarray(r["p"], float)[ok]
    w = NM // 5
    D = np.where((hay.reshape(w, 5) == 3).all(axis=1), (cu - ve).reshape(w, 5).sum(axis=1), np.nan)
    r = np.concatenate([[np.nan], np.diff(np.log(px.reshape(w, 5)[:, -1]))])
    ok = np.isfinite(D) & np.isfinite(r)
    ab = np.where(ok & (D * np.nan_to_num(r) <= 0), np.abs(D), 0)
    Q = np.full(w, np.nan)
    for d in range(7, w // 288):  # como puntos.umbral_diario, pero basta el 60 % de los minutos por los huecos de la captura
        s = slice((d - 7) * 288, d * 288)
        if ok[s].mean() >= 0.6:
            x = np.sort(ab[s][ab[s] > 0])[::-1]
            Q[d * 288:(d + 1) * 288] = x[np.searchsorted(np.cumsum(x), 0.1 * x.sum())]
    return {"D": D, "r": r, "ok": ok, "ab": ab, "Q": Q, "px": px, "hay": hay}


def repone(pb: float = 10.0) -> list[dict]:
    """Ventanas de 5 min con |D| >= Q del flujo propio: absorbidas frente a las que movieron el precio. Profundidad a <= pb
    del precio del lado que recibe el golpe, sumando las tres bolsas de futuros, un minuto antes y al acabar."""
    con = conexion()
    res = []
    for a in ACTIVOS:
        o = propio(con, a)
        D, ok, ab, Q = o["D"], o["ok"], o["ab"], o["Q"]
        with np.errstate(invalid="ignore"):
            k = np.flatnonzero(ok & (np.abs(D) >= Q))
        k = k[k * 5 >= 27 * 1440 + 5]  # el libro empieza el 2026-12-06
        pide = sorted({int(x) for j in k for x in (j * 5 - 1, j * 5 + 4)})
        if not pide:
            continue
        con.register("pide", __import__("pyarrow").table({"i": np.array(pide)}))
        L = {}
        for i, v, p, cn, cs, vn, vs, paso, ac, av in con.execute(
                f"SELECT i, venue, (compra + venta) / 2, cn, cs, vn, vs, paso, ac, av FROM (SELECT *, epoch(ts)::BIGINT // 60 - {T1} AS i FROM {LIBROS} "
                f"WHERE venue IN {PERP} AND symbol LIKE '{a}%') JOIN pide USING (i)").fetchall():
            L[i, v] = (p, cn, np.fromstring(cs.strip("{}"), sep=","), vn, np.fromstring(vs.strip("{}"), sep=","), paso, ac, av)
        for j in k:
            lado = -int(np.sign(D[j]))  # +1: llego venta agresora y recibe la compra
            x = {}
            for nom, i in (("antes", j * 5 - 1), ("despues", j * 5 + 4)):
                tot = 0.0
                for v in PERP:
                    q = L.get((i, v))
                    if q is None:
                        tot = np.nan
                        break
                    n, u = (q[1], q[2]) if lado > 0 else (q[3], q[4])
                    precios = n - lado * np.arange(len(u)) * q[5]
                    tot += q[0] * prof(q[0], precios, u, pb, lado)  # el libro guarda monedas
                x[nom] = tot
            res.append({"activo": a, "bl": int(j // 288), "absorbida": bool(ab[j] > 0), "veces": abs(D[j]) / x["antes"] if x["antes"] else np.nan,
                        "queda": x["despues"] / x["antes"] if x["antes"] else np.nan, "D": abs(D[j])})
    out = []
    A = [x for x in res if x["absorbida"] and np.isfinite(x["queda"])]
    B = [x for x in res if not x["absorbida"] and np.isfinite(x["queda"])]
    # el control, de |D| parecido: los 5 del mismo activo mas cercanos
    par = {"veces": [], "queda": []}
    for x in A:
        c = sorted((abs(np.log(y["D"] / x["D"])), i) for i, y in enumerate(B) if y["activo"] == x["activo"])[:5]
        for z in par:
            par[z].append(np.log(x[z]) - np.mean([np.log(B[i][z]) for _, i in c]) if c and x[z] > 0 else np.nan)
    for z, que in (("veces", "golpe / profundidad previa a 10 pb"), ("queda", "profundidad despues / antes")):
        g = remuestrea(np.array(par[z]), np.array([x["bl"] for x in A]))
        out.append({"tramo": "libro propio 12-06..12-21", "tipo": "perpetuo", "que": f"reposicion: ln({que}), absorbidas - las que movieron el precio", **g,
                    "nota": f"mediana {np.median([x[z] for x in A]):.2f} en absorbidas (n {len(A)}) y {np.median([x[z] for x in B]):.2f} en las otras (n {len(B)}); 16 dias: SIN CALIBRAR"})
    return out


def main() -> None:
    filas = repone() + huella()
    cab = ["tramo", "tipo", "que", "n", "n_ef", "bloques", "efecto", "lo", "hi", "p", "nota"]
    escribe_tsv("A_EXPLORATORIO.tsv", filas, cab)
    for x in filas:
        print("\t".join(f"{x.get(k, ''):.3g}" if isinstance(x.get(k), float) else str(x.get(k, "")) for k in cab))


if __name__ == "__main__":
    main()
