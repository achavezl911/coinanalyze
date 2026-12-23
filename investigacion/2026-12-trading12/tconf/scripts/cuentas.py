"""Cuantos casos tendria cada celda, SIN calcular ningun efecto: con las piezas congeladas que dicen que es un caso, y nada mas.

n = la que escribiria el guion congelado. n_ef = la suya, pero contando solo casos con dato (E4 cuenta semanas vacias y F1 avisos sin precio). Un mes a medias
de llegar no cuenta hasta que tiene la mitad de sus velas: `mira` a principios de mes se queda corta, nunca larga.
Donde una pieza congelada calcula de paso algo del resultado (indicador, recorrido) se tira en la misma linea.
"""
from __future__ import annotations

from functools import cache
from pathlib import Path

import huecos as H
import numpy as np
import pandas as pd


def _limites(h: int) -> tuple[int, int]:
    from comun import TRAMOS, a_minuto

    a, z = TRAMOS["futuro"]
    return a_minuto(a), a_minuto(z) - h


def _velas(s: str, m: int) -> tuple[int, int]:
    import empuje as E
    from comun import mes_de

    v = E.velas(_serie(s), m)
    a, z = _limites(m)
    e = v["e"][v["ok"] & (v["e"] >= a) & (v["e"] <= z)]
    e = e[~np.isin(mes_de(e), E.meses_sin_dato(v, m, a, z + m))]  # la regla del mes del estudio (su enmienda 1), con su misma funcion
    return len(e), len(np.unique((e - a) // 10080))


@cache
def _serie(s: str) -> dict:
    import empuje as E

    return E.series(s)


@cache
def _sigma(s: str) -> np.ndarray:
    from comun import sigma_diaria

    return sigma_diaria(s)


@cache
def _precio(s: str) -> dict:
    from comun import carga

    return carga(s, ["o", "h", "l", "c", "fund"])


@cache
def _fotos():
    import f as F

    return F.fotos()


def e1(celda: str) -> tuple[int, int]:
    s, marco, _ = celda.split(" ")
    return _velas(s, {"1m": 1, "5m": 5, "15m": 15, "1h": 60, "4h": 240, "1d": 1440}[marco])


def e4(celda: str) -> tuple[int, int]:
    return _velas(celda.split(" ")[0], 5)


def _dias(campo: str):
    import e2

    for mes in e2.MESES["futuro"]:
        if not Path(f"{e2.REJILLAS}/s1_futuros_BTC_{mes}.npz").exists():
            continue  # todavia no esta ese mes: el envoltorio lo dice y no deja leer
        g = {}
        for k in ("futuros", "spot"):
            with np.load(f"{e2.REJILLAS}/s1_{k}_BTC_{mes}.npz") as z:
                g[k] = z[campo]
        yield g


def e2(_celda: str) -> tuple[int, int]:
    """Dias con el 90 % de sus segundos utiles: el segundo y los 30 cambios anteriores de los dos precios, como en e2.un_dia."""
    import e2 as X

    n, k = 0, X.RETARDOS
    for g in _dias("p"):
        p = [np.isfinite(pd.Series(g[q]).ffill(limit=60).to_numpy()) for q in ("futuros", "spot")]
        for d in range(len(p[0]) // 86400):
            v = p[0][d * 86400: (d + 1) * 86400] & p[1][d * 86400: (d + 1) * 86400]
            ac = np.r_[0, np.cumsum(v)]
            n += bool((ac[k + 2:] - ac[: -(k + 2)] == k + 2).mean() >= 0.9)
    return n, n


def r3(_celda: str) -> tuple[int, int]:
    n = 0
    for g in _dias("d"):
        for d in range(len(g["spot"]) // 86400):
            n += all(np.nan_to_num(g[q][d * 86400: (d + 1) * 86400]).std() > 0 for q in g)
    return n, n


def e5(celda: str) -> tuple[int, int]:
    import empuje as E

    a, z = _limites(0)
    e = np.arange(E.DESDE, len(_serie(celda)["r"]) - 60, 60)
    e = e[(e >= a + 60) & (e < z)]
    n = int((E.indicador(_serie(celda), _sigma(celda), e)["estado"] != "sin dato").sum())
    return n, n


def t50q1(_celda: str) -> tuple[int, int]:
    import empuje as E
    import vara as V
    from comun import ACTIVOS, sigma_en

    a, z = _limites(240)
    casos = []
    for s in ACTIVOS:
        v = E.velas(_serie(s), 5)
        n = len(v["r"]) // 48
        e = np.arange(n) * 240
        q = v["ok"][: n * 48].reshape(n, 48).all(1) & (e >= a) & (e <= z)
        q[q] = v["r"][: n * 48].reshape(n, 48)[q].sum(1) >= sigma_en(_sigma(s), e[q], 240)
        casos.append(e[q])
    e = np.concatenate(casos)
    return len(e), V.n_efectivo(e, 240)


@cache
def _avisos(banda: str, corto: bool) -> tuple[np.ndarray, np.ndarray]:
    """e de cada momento con historia del libro y si es aviso. r.r1 pide los estados hasta un minuto menos que f.main."""
    import f as F
    from comun import TRAMOS, a_minuto

    fin = len(_precio("BTC")["o"]) - 1 if corto else a_minuto(max(z for _, z in TRAMOS.values()))
    x = F.estados(_fotos(), banda, fin)
    x = x[x["listo"]]
    return x["e"].to_numpy(), (x["compras"] | x["ventas"]).to_numpy()


def _libro(celda: str, robusta: bool) -> tuple[int, int]:
    import vara as V
    from comun import sigma_en

    _, banda, _, _, h, u = celda.split(" ")
    h = int(h) * (60 if u == "h" else 1)
    o = _precio("BTC")["o"]
    e, w = _avisos(banda, robusta)
    a, z = _limites(h)
    e = e[w & (e >= a) & (e <= z) & (e + h < len(o))]
    ok = np.isfinite(o[e]) & np.isfinite(o[e + h]) & np.isfinite(sigma_en(_sigma("BTC"), e, h))
    if robusta:
        import r as R

        ok &= np.isfinite(R.vol60(_precio("BTC")["c"])[e])
    e = e[ok]
    return len(e), V.n_efectivo(e, h)


def f1(celda: str) -> tuple[int, int]:
    return _libro(celda, False)


def r1(celda: str) -> tuple[int, int]:
    return _libro(celda, True)


def _barridas(atras: int) -> pd.DataFrame:
    """Casos de T58 de la ventana futura (y la zona real del ajuste, que da los cortes de R2), con t1 y t2. Si se vuelve o no (t3) no sale de aqui."""
    import gq
    import vara as V
    from comun import ACTIVOS, SALIDA, TRAMOS, a_minuto, mes_de, tramo_de
    from eq import estrato

    todo = []
    for s in ACTIVOS:
        b = _precio(s)
        d = gq.casos(s, b["c"], np.random.default_rng(V.SEMILLA))
        d["tramo"] = tramo_de(d["e"], 3 * gq.DIA)
        d = d[(d["tramo"] == "futuro") | ((d["tramo"] == "ajuste") & (d["juego"] == 0) & (atras > 1))].reset_index(drop=True)
        d = gq.recorrido(b, d).drop(columns="t3")
        d["est"], d["mes"] = estrato(s, d["e"]), mes_de(d["e"])
        todo.append(d)
    d = pd.concat(todo, ignore_index=True)
    return H.marca(d, SALIDA / "base", a_minuto(TRAMOS["futuro"][0]), atras)[0]


def _comunes(d: pd.DataFrame, est: str) -> tuple[int, int]:
    import gq
    import vara as V

    d = d[(d["tramo"] == "futuro") & (d["t1"] >= 0) & (d["t2"] > 0)]
    a, c = d[d["juego"] == 0], d[d["juego"] > 0]
    n = int(a[est].isin(c[est].unique()).sum())  # un caso sin placebo en su estrato no entra en la cuenta congelada
    return n, min(n, V.n_efectivo(a["t2"], gq.DIA))


def t58q4(_celda: str) -> tuple[int, int]:
    return _comunes(_barridas(1), "est")


def r2(_celda: str) -> tuple[int, int]:
    """Los estratos de r.r2: horas sin visitar el nivel y tercil (del ajuste) de la volatilidad previa al toque."""
    import r as R
    from comun import ACTIVOS, sigma_en
    from zonas import ANCHO

    d = _barridas(H.VISITA)
    d = d[d["t1"] >= 0].reset_index(drop=True)
    d["v60"], d["vis"] = np.nan, -1
    for s in ACTIVOS:
        b, q = _precio(s), np.flatnonzero(d["s"] == s)
        t1 = d["t1"].to_numpy()[q]
        d.loc[q, "v60"] = R.vol60(b["c"])[t1] / sigma_en(_sigma(s), t1, 60)
        fut = q[(d["tramo"].to_numpy()[q] == "futuro")]
        px = b["c"][d["e"].to_numpy()[fut] - 1]
        z = d["z"].to_numpy()[fut]
        d.loc[fut, "vis"] = [R.ultima_visita(b["h"], b["l"], e, p * (1 + x - ANCHO), p * (1 + x + ANCHO)) for e, p, x in zip(d["e"].to_numpy()[fut], px, z, strict=True)]
    cortes = d.loc[(d["tramo"] == "ajuste") & (d["juego"] == 0), "v60"].quantile([1 / 3, 2 / 3]).to_numpy()
    d["est2"] = (d["est"] * 4 + np.digitize(d["vis"], [24, 72, 168.5])) * 3 + np.digitize(d["v60"], cortes)
    return _comunes(d[np.isfinite(d["v60"])], "est2")


FAMILIAS = {"E1": e1, "E2": e2, "R3": r3, "E4": e4, "E5": e5, "T50-Q": t50q1, "F1": f1, "R1": r1, "T58-Q": t58q4, "R2": r2}


def cuenta(celdas: pd.DataFrame) -> pd.DataFrame:
    """Tabla id, n, n_ef y si llega a su minimo. Una familia que no se sabe contar para: no se lee a ciegas."""
    nuevas = set(celdas["familia"]) - set(FAMILIAS)
    if nuevas:
        raise SystemExit(f"NO SE LEE: no se sabe contar los casos de la familia {', '.join(sorted(nuevas))}; hay que escribir su cuenta en cuentas.py")
    filas = []
    for x in celdas.to_dict("records"):
        n, n_ef = FAMILIAS[x["familia"]](x["celda"])
        filas.append({"id": x["id"], "celda": f"{x['familia']} {x['celda']}", "n": n, "n_ef": n_ef, "minimo_n": x["minimo_n"], "minimo_n_ef": x["minimo_n_ef"], "llega": n >= x["minimo_n"] and n_ef >= x["minimo_n_ef"]})
    return pd.DataFrame(filas)
