"""Familia E (preregistro/E.md): direccion de los puntos de futuros que no son la absorcion de produccion, y tres huellas mas.

Las huellas se comparan con SU PASADO: lo que ya salia igual antes de la compra no es alguien que compro y luego vende.
"""

from __future__ import annotations

import duckdb
import numpy as np
from a_ballena import BLOQUE, TR, absorcion_prod, media
from lib import (
    ACTIVOS,
    BOLSAS,
    COSTE_PB,
    DATOS,
    ESTRES_PB,
    FRICCION_PB,
    T0,
    V2,
    carga,
    escribe_tsv,
    exige_preregistro,
    holm,
    remuestrea,
)
from puntos import VD, W, por_ventana
from sucesos import SEMANA, Serie, azar, con_signo, eventos
from sucesos import tramo as limites

MESES = {"ajuste": [f"{y}-{k:02d}" for y in (2021, 2022, 2023) for k in range(1, 13, 2)],
         "seleccion": [f"2024-{k:02d}" for k in range(1, 13, 2)] + ["2025-01", "2025-03", "2025-05"]}
HORA = 3_600_000
VECES = {"grupo": 3, "cadencia": 5}


# ------------------------------------------------------------------ E1 y E2: direccion
def direccion(SS: dict) -> list[dict]:
    out = []
    for t in TR:
        y = {k: [] for k in ("E1", "E2")}
        neto = {k: [] for k in y}
        bl = {k: [] for k in y}
        for a in ACTIVOS:
            S = SS[a, "perpetuo"]
            ab, _ = absorcion_prod(S)
            fc = np.concatenate([[0.0], np.cumsum(np.nan_to_num(np.asarray(carga(a, "funding_tasa"), float)))])
            evs = eventos(S, t)
            for e, c in zip(evs, azar(S, evs, t), strict=True):
                for k, h in (("E1", 4), ("E2", 24)):
                    if k == "E1" and ab[e["j"]] == e["lado"]:
                        continue
                    x = con_signo(S, e["t"], e["lado"], h)
                    y[k].append(x - media(con_signo(S, z["t"], z["lado"], h) for z in c))
                    fin = min(e["t"] + h * 60, len(fc) - 1)
                    neto[k].append(1e4 * (x * e["s"] * np.sqrt(h / 24) - e["lado"] * (fc[fin] - fc[e["t"]])) - COSTE_PB - FRICCION_PB)
                    bl[k].append(e["t"] // BLOQUE)
        for k, que in (("E1", "puntos que NO son absorcion de produccion: efecto con signo a 4 h - AZAR (sigmas)"),
                       ("E2", "todos los puntos: efecto con signo a 24 h - AZAR (sigmas)")):
            n = remuestrea(np.array(neto[k]), np.array(bl[k]))
            out.append({"contraste": k, "tramo": t, "tipo": "perpetuo", "que": que, **remuestrea(np.array(y[k]), np.array(bl[k])), "neto_pb": n["efecto"],
                        "neto_lo": n["lo"], "neto_hi": n["hi"], "neto_estres_pb": n["efecto"] - ESTRES_PB})
    return out


# ------------------------------------------------------------------ E3 a E6: huellas en la cinta de BTC
def moda(ms: np.ndarray, b: np.ndarray, veces: int) -> dict[int, tuple[int, np.ndarray]]:
    """{hora: (tamano mas repetido, sus instantes en orden)} de las horas en que se repite >= `veces`. Empate: el mayor."""
    h = ms // HORA
    o = np.lexsort((ms, b, h))
    h, b, ms = h[o], b[o], ms[o]
    corte = np.flatnonzero(np.r_[True, (np.diff(h) != 0) | (np.diff(b) != 0), True])
    out: dict[int, tuple[int, np.ndarray]] = {}
    for i, f in zip(corte[:-1], corte[1:], strict=True):
        if f - i < veces:
            continue
        ya = out.get(int(h[i]))
        if ya is None or f - i > len(ya[1]) or (f - i == len(ya[1]) and b[i] > ya[0]):
            out[int(h[i])] = (int(b[i]), ms[i:f])
    return out


def cuenta(ts: np.ndarray, a: int, b: int, cad: float | None) -> int:
    """Ventas de ese tamano en [a, b) ms; con cadencia, pares seguidos separados entre 0,8 y 1,25 veces `cad`."""
    i, f = np.searchsorted(ts, (a, b))
    if cad is None:
        return int(f - i)
    d = np.diff(ts[i:f])
    return int(((d >= 0.8 * cad) & (d <= 1.25 * cad)).sum())


def tras_menos_antes(compra_ms, compra_b, venta_ms, venta_b, veces: int, cadencia: bool, borde: tuple[int, int]) -> tuple[list, list, list]:
    """(signo despues - antes, hora, (antes, despues)) por hora de compra con tamano repetido. Ventanas de 6 h a cada lado de la hora."""
    o = np.lexsort((venta_ms, venta_b))
    vb, vt = venta_b[o], venta_ms[o]
    y, hs, par = [], [], []
    for h, (b, ts) in sorted(moda(compra_ms, compra_b, veces).items()):
        cad = float(np.median(np.diff(ts))) if cadencia else None
        a = h * HORA
        if (cadencia and cad < 1000) or a - 6 * HORA < borde[0] or a + 7 * HORA > borde[1]:
            continue
        i, f = np.searchsorted(vb, (b, b + 1))
        antes, tras = (cuenta(vt[i:f], u, u + 6 * HORA, cad) for u in (a - 6 * HORA, a + HORA))
        y.append(float(np.sign(tras - antes))), hs.append(h), par.append((antes, tras))
    return y, hs, par


def cinta(con, mercado: str, mes: str) -> dict[str, tuple]:
    """Compras y ventas de BTC en Binance >= 50 mil USD: ejecuciones sueltas y grupos de 1 ms COMPUESTOS (sin ejecucion igual en el mismo ms)."""
    base = int(T0.timestamp()) * 1000
    f = f"read_parquet('{V2}/grandes/bolsa=binance/mercado={mercado}/simbolo=BTC/mes={mes}/datos.parquet', hive_partitioning=0)"
    out = {}
    for nom, sql in (("cadencia", f"SELECT ts_ms, lado, base FROM {f} WHERE tipo = 'ejecucion' AND lado IS NOT NULL"),
                     ("grupo", f"SELECT g.ts_ms, g.lado, g.base FROM (SELECT * FROM {f} WHERE tipo = 'grupo_1ms') g ANTI JOIN (SELECT * FROM {f} WHERE tipo = 'ejecucion') e "
                               "ON g.ts_ms = e.ts_ms AND g.lado = e.lado AND abs(g.base - e.base) < 1e-9")):
        r = con.execute(f"SELECT ts_ms - {base} AS ms, lado = 'compra' AS co, round(base * 100000)::BIGINT AS b FROM ({sql})").fetchnumpy()
        co = np.asarray(r["co"]).astype(bool)
        ms, b = np.asarray(r["ms"], np.int64), np.asarray(r["b"], np.int64)
        out[nom] = (ms[co], b[co], ms[~co], b[~co])
    return out


def huellas() -> list[dict]:
    con = duckdb.connect()
    con.execute(f"SET memory_limit='5GB'; SET threads=5; SET temp_directory='{DATOS}/tmp'; SET TimeZone='UTC'")
    out = []
    for t, ms in MESES.items():
        for m in ("perpetuo", "spot"):
            y, bl, par = ({k: [] for k in VECES} for _ in range(3))
            for mes in ms:
                for k, x in cinta(con, m, mes).items():
                    if not len(x[0]) or not len(x[2]):
                        continue
                    todo = np.concatenate([x[0], x[2]])
                    v, hs, p = tras_menos_antes(*x, VECES[k], k == "cadencia", (int(todo.min()) // HORA * HORA, (int(todo.max()) // HORA + 1) * HORA))
                    y[k] += v
                    bl[k] += [h * 60 // BLOQUE for h in hs]
                    par[k] += p
            for k, nom, que in (("grupo", {"perpetuo": "E3", "spot": "E4"}[m], "BTC: el total de un grupo de 1 ms repetido en compras, en ventas despues - antes (signo medio)"),
                                ("cadencia", {"perpetuo": "E5", "spot": "E6"}[m], "BTC: el tamano con su cadencia de las compras, en ventas despues - antes (signo medio)")):
                p = np.array(par[k]).reshape(-1, 2)
                nota = (f"sale alguna vez antes {100 * np.mean(p[:, 0] > 0):.1f} % y despues {100 * np.mean(p[:, 1] > 0):.1f} %; veces de media {p[:, 0].mean():.2f} y {p[:, 1].mean():.2f}"
                        if len(p) else "sin casos")
                out.append({"contraste": nom, "tramo": t, "tipo": m, "que": que, **remuestrea(np.array(y[k], float), np.array(bl[k], int)), "nota": nota})
    return out


# ------------------------------------------------------------------ E7 y E8: la bolsa
def dominante(S: Serie, hasta: int | None = None) -> np.ndarray:
    """Por punto de S (S.pj): la bolsa (0, 1, 2) con mas empuje para su costumbre de 7 dias; -1 si no estan las tres."""
    D = []
    for b in BOLSAS:
        c, s = (por_ventana(carga(S.activo, k, b, S.mercado)[:hasta], "suma") for k in ("compra_usd", "venta_usd"))
        D.append(c - s)
    D = np.array(D)
    out = np.full(len(S.pj), -1)
    for i, j in enumerate(S.pj):
        a = j - 7 * VD
        if a < 0 or S.v["n_bolsas"][j] < 3:
            continue
        with np.errstate(invalid="ignore"):
            esc = np.nanmedian(np.abs(D[:, a:j]), axis=1) if np.isfinite(D[:, a:j]).any(axis=1).all() else np.full(3, np.nan)
        x = D[:, j] * np.sign(S.v["D"][j]) / esc
        if np.isfinite(x).all():
            out[i] = int(np.argmax(x))
    return out


def vecino(S: Serie, dom: np.ndarray, i: int, sentido: int) -> int | None:
    """Indice del punto contrario mas cercano en el tiempo (sentido +1 despues, -1 antes), a <= 7 dias, con la zona entera al otro lado."""
    lado = S.plado[i]
    k = i + sentido
    while 0 <= k < len(S.pj) and abs(int(S.pj[k]) - int(S.pj[i])) * W <= SEMANA:
        fuera = S.pbajo[k] >= S.palto[i] if lado > 0 else S.palto[k] <= S.pbajo[i]
        if S.plado[k] == -lado and fuera and dom[k] >= 0:
            return k
        k += sentido
    return None


def bolsa(SS: dict) -> list[dict]:
    out = []
    dom = {k: dominante(S) for k, S in SS.items()}
    for t in TR:
        a, b = limites(t)
        for m in ("perpetuo", "spot"):
            y, bl, an, de = [], [], [], []
            for act in ACTIVOS:
                S, d = SS[act, m], dom[act, m]
                for i, j in enumerate(S.pj):
                    q = (int(j) + 1) * W
                    if d[i] < 0 or not a <= q < b - SEMANA:
                        continue
                    k, z = vecino(S, d, i, 1), vecino(S, d, i, -1)
                    if k is None or z is None:
                        continue
                    de.append(d[k] == d[i]), an.append(d[z] == d[i])
                    y.append(float(de[-1]) - float(an[-1])), bl.append(q // BLOQUE)
            z = remuestrea(np.array(y, float), np.array(bl, int))
            z["media"], z["control"] = (float(np.mean(de)), float(np.mean(an))) if y else (np.nan, np.nan)
            out.append({"contraste": {"perpetuo": "E7", "spot": "E8"}[m], "tramo": t, "tipo": m,
                        "que": "la bolsa dominante del punto repite en el punto contrario de despues - en el de antes (proporcion)", **z})
    return out


def main() -> None:
    exige_preregistro("E.md")
    SS = {(a, m): Serie(a, m) for a in ACTIVOS for m in ("perpetuo", "spot")}
    filas = direccion(SS) + huellas() + bolsa(SS)
    for t in TR:
        g = sorted((x for x in filas if x["tramo"] == t), key=lambda x: x["contraste"])
        assert [x["contraste"] for x in g] == [f"E{i}" for i in range(1, 9)]
        for x, p in zip(g, holm([x["p"] for x in g]), strict=True):
            x["p_holm"] = p
    filas.sort(key=lambda x: (x["tramo"], x["contraste"]))
    cab = ["contraste", "tramo", "tipo", "que", "n", "n_ef", "bloques", "media", "control", "efecto", "lo", "hi", "p", "p_holm", "neto_pb", "neto_lo", "neto_hi", "neto_estres_pb", "nota"]
    escribe_tsv("E_CONTRASTES.tsv", filas, cab)
    for x in filas:
        print("\t".join(f"{x.get(k, ''):.3g}" if isinstance(x.get(k), float) else str(x.get(k, "")) for k in cab if k != "bloques"))


if __name__ == "__main__":
    main()
