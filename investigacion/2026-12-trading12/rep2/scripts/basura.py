"""Basura despues de T: se cambia todo lo que aun no se sabia en T por numeros al azar y lo que se sabia tiene que salir igual.

    basura.py d1|t49|t48|t52|tctx [cuantos T]

Usa los programas de los brazos `nuevo` y `con` tal como quedan en REP2_ARBOL y las rejillas de REP2_DATOS. Sale con 1 si algo se mueve o si la
basura no cambio nada despues de T (la prueba no estaria probando nada).
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

import numpy as np

ARBOL = Path(os.environ.get("REP2_ARBOL", "/home/impl/scripts-rep2/arbol"))
DATOS = Path(os.environ.get("REP2_DATOS", "/datos/investigacion/trading12/rep2"))
T12 = "investigacion/2026-12-trading12"
RNG = np.random.default_rng(32052)
FAMILIA = sys.argv[1]
VECES = int(sys.argv[2]) if len(sys.argv) > 2 else 20
os.environ |= {"TBAL_DATOS": str(DATOS / "nuevo" / "tbalc"), "TDISC_SALIDA": str(DATOS / "nuevo" / "tdisc"), "TCTX_DATOS": str(DATOS / "nuevo" / "tctx"),
               "REP2_V2": "/datos/derivados/v2", "REP2_MESES": "1"}
brazo, estudio = {"d1": ("nuevo", "tbalc"), "t49": ("nuevo", "tbalc"), "t48": ("nuevo", "tbalc"), "t52": ("nuevo", "tdisc"), "tctx": ("con", "tctxc")}[FAMILIA]
sys.path.insert(0, str(ARBOL / brazo / T12 / estudio / "scripts"))


def ensucia(x: np.ndarray, desde: int) -> np.ndarray:
    """Copia de x con [desde, fin) cambiado por valores de otra hora de la misma serie, multiplicados al azar, y con huecos."""
    y = np.array(x)
    n = len(y) - desde
    if n > 0:
        y[desde:] = y[RNG.integers(0, len(y), n)] * RNG.uniform(0.2, 5.0, n)
        y[desde:][RNG.random(n) < 0.02] = np.nan
    return y


def iguales(a: np.ndarray, b: np.ndarray) -> bool:
    return np.array_equal(np.asarray(a, float), np.asarray(b, float), equal_nan=True)


def d1() -> list[tuple]:
    from d1_umbral import histogramas, reglas

    hs, out = histogramas(), []
    ks = list(hs)
    buena = {k: reglas(hs[k][0]) for k in ks}
    for _ in range(VECES):
        k, d = ks[RNG.integers(len(ks))], int(RNG.integers(400, len(hs[ks[0]][0]) - 30))
        h = np.array(hs[k][0])
        h[d:] = h[RNG.integers(0, len(h), len(h) - d)] * RNG.uniform(0.2, 5, (len(h) - d, 1))
        u = reglas(h)
        out.append((f"{k} dia {d}", all(iguales(u[v][: d + 1], buena[k][v][: d + 1]) for v in u), any(not iguales(u[v][d + 1:], buena[k][v][d + 1:]) for v in u)))
    return out


def con_carga(modulos: list, carga, T: int) -> None:
    for m in modulos:
        m.carga = lambda *a, **k: ensucia(carga(*a, **k), T)


def t49() -> list[tuple]:
    import puntos
    from lib import ACTIVOS, N_MIN, carga

    buena, out = {}, []
    for _ in range(VECES):
        k = (ACTIVOS[RNG.integers(3)], ("perpetuo", "spot")[RNG.integers(2)])
        T = int(RNG.integers(400 * 1440, N_MIN - 1440))
        puntos.carga = carga
        if k not in buena:
            buena[k] = puntos.ventanas(*k)
        con_carga([puntos], carga, T)
        v, j = puntos.ventanas(*k), T // 5
        bien = all(iguales(v[c][:j], buena[k][c][:j]) for c in ("punto", "Q", "D", "absorbido"))
        antes = [e for e in puntos.episodios(buena[k]) if (e["j"] + 1) * 5 <= T]
        ahora = [e for e in puntos.episodios(v) if (e["j"] + 1) * 5 <= T]
        bien &= [(e["j"], e["lado"], e["usd0"], e["alto0"]) for e in antes] == [(e["j"], e["lado"], e["usd0"], e["alto0"]) for e in ahora]
        out.append((f"{k} minuto {T}: {len(antes)} episodios", bien, not iguales(v["punto"][j:], buena[k]["punto"][j:])))
    return out


def t48() -> list[tuple]:
    import mapa
    import puntos
    import sucesos
    from lib import ACTIVOS, N_MIN, carga

    out = []
    for a in ACTIVOS:
        con_carga([puntos, sucesos, mapa], carga, N_MIN)
        S, V = sucesos.Serie(a, "perpetuo"), mapa.volumen(a)
        for _ in range(VECES // 3 + (a == "BTC") * (VECES % 3)):
            T = int(RNG.integers(400, N_MIN // 1440 - 20)) * 1440 + int(RNG.integers(0, 1440))
            con_carga([puntos, sucesos, mapa], carga, T)
            Z, W = sucesos.Serie(a, "perpetuo"), mapa.volumen(a)
            t = T // 1440 * 1440
            m, n = mapa.Mapa(S, V, t), mapa.Mapa(Z, W, t)
            bien = m.vale == n.vale and (not m.vale or (iguales(m.h, n.h) and mapa.cargadas(m.h) == mapa.cargadas(n.h) and mapa.fria(m.h, mapa.cargadas(m.h)) == mapa.fria(n.h, mapa.cargadas(n.h))))
            m, n = mapa.Mapa(S, V, t + 5 * 1440), mapa.Mapa(Z, W, t + 5 * 1440)
            out.append((f"{a} minuto {T}", bien, m.vale != n.vale or not iguales(m.h, n.h)))
    return out


def t52() -> list[tuple]:
    import cambios
    import comun as C
    import pandas as pd

    carga, pagos, lee, out = C.carga, C.pagos_de, pd.read_parquet, []
    todo = lee(C.SALIDA / "avisos.parquet")
    for v in range(VECES):
        s = C.ACTIVOS[v % 3]
        T = int(RNG.integers(500, 2480)) * 1440 + int(RNG.integers(0, 1440))
        hasta = T + 20 * 1440

        def ensucia_tabla(d, col, tarde):
            d, q = d.copy(), tarde.to_numpy()
            d.loc[q, col] = RNG.permutation(d[col].to_numpy())[q] * RNG.uniform(0.2, 5, int(q.sum()))
            return d

        C.carga = lambda s, series=None, hasta=None, T=T: {k: ensucia(x, T) for k, x in carga(s, series, hasta).items()}
        C.pagos_de = lambda s, b, T=T: (lambda p: p.assign(f8=p["tasa"] * 8 / p["horas"]))(ensucia_tabla(pagos(s, b), "tasa", pagos(s, b)["i"] >= T))
        pd.read_parquet = lambda p, *a, T=T, **k: (lambda g: ensucia_tabla(g, "usd", (g["hora"] + 1) * 60 > T) if "hora" in g else g)(lee(p, *a, **k))
        try:
            ahora = cambios.todos(s, hasta)
        finally:
            C.carga, C.pagos_de, pd.read_parquet = carga, pagos, lee
        mal, distinto, n = [], False, 0
        for clase, d in ahora.items():
            if clase == "_rangos":
                continue
            b = todo[(todo["s"] == s) & (todo["clase"] == clase)][["e", "estado", "lado"]].to_numpy()
            d = d[["e", "estado", "lado"]].to_numpy()
            n += int((b[:, 0] <= T).sum())
            if not np.array_equal(b[b[:, 0] <= T], d[d[:, 0] <= T]):
                mal.append(clase)
            distinto |= not np.array_equal(b[(b[:, 0] > T) & (b[:, 0] <= hasta)], d[d[:, 0] > T])
        out.append((f"{s} minuto {T}: {n} avisos {mal or ''}", not mal, distinto))
        print(out[-1], flush=True)
    return out


def tctx() -> list[tuple]:
    import avisos  # noqa: I001 (depende de la carpeta desde la que se corra ruff)

    from lib import N, carga

    def vista(s: str, T: int):
        z = carga(s, "c", "pv", "oi_sabido", "oi_etiqueta")
        desde = {"c": T, "pv": T, "oi_sabido": T + 1, "oi_etiqueta": T - 4}  # el minuto T acaba en T + 1; el OI sabido en T es la fila que cerro en T
        z = {k: ensucia(x, min(desde[k], N)) for k, x in z.items()}  # la lectura con marca m se conoce en m + 5
        z["oi"] = z["oi_etiqueta"]
        return avisos.Vista(z)

    def saca(b, y, T: int) -> list[np.ndarray]:
        i, z = avisos.mueve15(b, solo=-1)
        e, dx, p10 = avisos.cascada(b, i)
        q = e <= T
        h, zy, junta = avisos.subida(b, y)
        k = h <= T
        oi = y.z["oi_sabido"]
        da = oi[np.minimum(h[k], N - 1)] / oi[h[k] - 60]
        return [np.stack([i[q], z[q], e[q], dx[q], p10[q]]), np.stack([h[k], zy[k], junta[k], da])]

    b, y, out = vista("BTC", N + 9), vista("SOL", N + 9), []
    for _ in range(VECES):
        T = int(RNG.integers(400 * 1440, N - 60 * 1440))
        b2, y2 = vista("BTC", T), vista("SOL", T)
        x, z = saca(b, y, T), saca(b2, y2, T)
        antes, ahora = saca(b, y, N), saca(b2, y2, N)
        out.append((f"minuto {T}: {x[0].shape[1]} caidas, {x[1].shape[1]} subidas", all(iguales(p, q) for p, q in zip(x, z, strict=True)),
                    any(p.shape != q.shape or not iguales(p, q) for p, q in zip(antes, ahora, strict=True))))
    return out


if __name__ == "__main__":
    np.seterr(all="ignore")
    res = {"d1": d1, "t49": t49, "t48": t48, "t52": t52, "tctx": tctx}[FAMILIA]()
    for x in res:
        print(*x, sep=" | ")
    bien, dientes = all(x[1] for x in res), all(x[2] for x in res)
    print(f"{FAMILIA}: {len(res)} T; lo sabido no se mueve: {bien}; la basura si cambia lo de despues: {dientes}")
    sys.exit(0 if bien and dientes and len(res) == VECES else 1)
