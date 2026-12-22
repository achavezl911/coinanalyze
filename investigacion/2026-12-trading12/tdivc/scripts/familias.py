"""Los avisos de cada familia, con la hora exacta a la que existen (el cierre de su vela).

Todas las funciones reciben las velas CERRADAS `v` (lib.velas) y devuelven un DataFrame con `j` = vela a cuyo cierre se
puede avisar y `lado` = +1 (alcista) o -1 (bajista). Nada usa una vela posterior a j (tests/test_r1.py lo comprueba).
"""
from __future__ import annotations

import numpy as np
import pandas as pd
from lib import MARCOS, K, divergencias, pivotes, rsi

SIN_OI = {"3m", "9m"}  # el OI llega cada 5 min: esos dos marcos no se miden
W_ROTURA, W_FIGURA = 60, 20  # velas de vida de un nivel de pivote y de la linea de cuello de una figura


# ------------------------------------------------------------------ indicadores
def volumen3(v: dict) -> np.ndarray:
    """Volumen medio de las tres velas centradas en el pivote (se conoce una vela despues del pivote)."""
    x = v["v"]
    out = np.full(len(x), np.nan)
    out[1:-1] = (x[:-2] + x[1:-1] + x[2:]) / 3
    return out


def volumen_relativo(v: dict, m: int) -> np.ndarray:
    """Volumen de la vela entre la media de su misma franja UTC en los 30 dias anteriores (20 como minimo)."""
    q = 1440 // m
    x = v["v"]
    dias = -(-len(x) // q)
    t = np.full(dias * q, np.nan)
    t[: len(x)] = x
    t = pd.DataFrame(t.reshape(dias, q))
    base = t.rolling(30, min_periods=20).mean().shift()
    return (t / base).to_numpy().ravel()[: len(x)]


def acumulado(v: dict, k: str) -> tuple[np.ndarray, dict]:
    """CVD en monedas y las velas con esa serie presente (a una pareja no la puede cruzar un hueco)."""
    hay = np.isfinite(v[k])
    return np.cumsum(np.where(hay, v[k], 0.0)), {**v, "ok": v["ok"] & hay}


def delta_oi3(v: dict, k: str = "oi") -> np.ndarray:
    """Contratos que entran (+) o salen (-) en las tres velas centradas en el pivote."""
    x = v[k]
    out = np.full(len(x), np.nan)
    out[2:-1] = x[3:] - x[:-3]
    return out


# ------------------------------------------------------------------ F1 a F4
def _dos_cvd(v: dict, a: str, b: str) -> pd.DataFrame:
    """Pareja de pivotes con el veredicto de los dos CVD: clase = ambas / solo_perp / solo_spot / ninguna."""
    ia, va = acumulado(v, a)
    ib, vb = acumulado(v, b)
    ok = {**v, "ok": va["ok"] & vb["ok"]}
    d, e = divergencias(ok, ia, "regular"), divergencias(ok, ib, "regular")
    d["clase"] = np.select([d["div"] & e["div"], d["div"], e["div"]], ["ambas", "solo_perp", "solo_spot"], "ninguna")
    return d


def avisos(fam: str, var: str, v: dict, marco: str) -> pd.DataFrame | None:
    """Parejas de pivotes de la familia; `div` = hay aviso, y las demas filas (`ctrl`) son su control B."""
    m = MARCOS[marco]
    if fam == "F1":
        if var == "vol3":
            d = divergencias(v, volumen3(v), "regular", sin_signo=True)
        elif var == "volhora":
            if m >= 1440:
                return None
            d = divergencias(v, volumen3({"v": volumen_relativo(v, m)}), "regular", sin_signo=True)
    elif fam == "F2":
        if var in ("perp", "spot", "perp3", "spot3"):
            i, w = acumulado(v, "d" + var)
            d = divergencias(w, i, "regular")
        else:  # ambas, solo_perp, solo_spot
            d = _dos_cvd(v, "dperp", "dspot")
            d["div"] = d["clase"] == var
            d["ctrl"] = d["clase"] == "ninguna"
            return d
    elif fam == "F3":
        if marco in SIN_OI:
            return None
        k = "oi_bybit" if var.endswith("_bybit") else "oi"
        w = {**v, "ok": v["ok"] & np.isfinite(v[k])}
        d = divergencias(w, v[k] if var.startswith("oi") else delta_oi3(v, k), "regular", sin_signo=True)
    elif fam == "F4":
        i = rsi(v["c"])
        if var == "zona":
            d = divergencias(v, i, "regular", extremo=(70, 30))
        else:
            d = divergencias(v, i, var)
    d["ctrl"] = ~d["div"]
    return d


VARIANTES = {"F1": ["vol3", "volhora"], "F2": ["perp", "spot", "ambas"], "F3": ["oi", "doi3"],
             "F4": ["regular", "oculta", "zona"]}


# ------------------------------------------------------------------ F7: tendencia
def ultimos_dos(x: np.ndarray, p: np.ndarray, n: int) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Para cada vela: valor del penultimo y del ultimo pivote CONFIRMADO, y la vela del ultimo (-1 si no hay)."""
    c = p + K
    q = np.searchsorted(c, np.arange(n), side="right") - 1  # ultimo confirmado a la hora de la vela
    u = np.where(q >= 0, x[p[np.maximum(q, 0)]] if len(p) else np.nan, np.nan)
    a = np.where(q >= 1, x[p[np.maximum(q - 1, 0)]] if len(p) else np.nan, np.nan)
    return a, u, np.where(q >= 0, p[np.maximum(q, 0)] if len(p) else -1, -1)


def tendencia_estructura(v: dict) -> np.ndarray:
    """E: +1 si los dos ultimos maximos y los dos ultimos minimos confirmados suben y el cierre no perdio el ultimo minimo;
    -1 al reves; 0 sin tendencia; -9 sin dato."""
    n = len(v["c"])
    h1, h2, _ = ultimos_dos(v["h"], pivotes(v["h"]), n)
    l1, l2, _ = ultimos_dos(v["l"], pivotes(-v["l"]), n)
    c = v["c"]
    with np.errstate(invalid="ignore"):
        e = np.where((h2 > h1) & (l2 > l1) & (c >= l2), 1, np.where((h2 < h1) & (l2 < l1) & (c <= h2), -1, 0))
    return np.where(np.isfinite(c) & np.isfinite(h1) & np.isfinite(l1), e, -9).astype(np.int8)


def tendencia_desplazamiento(v: dict, n: int = 20, s: int = 50) -> np.ndarray:
    """D: +1 si el cierre se ha movido en n velas mas de una desviacion normal de n velas hacia arriba; -1 hacia abajo."""
    x = pd.Series(np.log(v["c"]))
    r = x.diff()
    z = ((x - x.shift(n)) / (r.rolling(s, min_periods=s).std() * np.sqrt(n))).to_numpy()
    with np.errstate(invalid="ignore"):
        e = np.where(z > 1, 1, np.where(z < -1, -1, 0))
    return np.where(np.isfinite(z), e, -9).astype(np.int8)


TENDENCIAS = {"E": tendencia_estructura, "D": tendencia_desplazamiento}


def giros(e: np.ndarray) -> pd.DataFrame:
    """Cambios de tendencia: velas en que el estado pasa a +1 o -1 y el ultimo estado con signo era el contrario."""
    i = np.flatnonzero(np.abs(e) == 1)
    s = e[i].astype(int)
    c = np.flatnonzero(s[1:] != s[:-1]) + 1 if len(i) else np.empty(0, dtype=int)
    return pd.DataFrame({"j": i[c], "lado": s[c]})


# ------------------------------------------------------------------ F5: roturas y figuras
def atr(v: dict, n: int = 14) -> np.ndarray:
    ca = np.r_[np.nan, v["c"][:-1]]
    tr = np.fmax(v["h"] - v["l"], np.fmax(np.abs(v["h"] - ca), np.abs(v["l"] - ca)))
    return pd.Series(tr).rolling(n, min_periods=n).mean().to_numpy()


def primer_cierre(c: np.ndarray, nace: np.ndarray, nivel: np.ndarray, lado: np.ndarray, w: int) -> np.ndarray:
    """Primera vela en (nace, nace + w] que cierra mas alla del nivel (lado +1 por arriba, -1 por abajo); -1 si ninguna."""
    out = np.full(len(nace), -1)
    if not len(nace):
        return out
    ext = np.r_[c, np.full(w + 1, np.nan)]
    for a in range(0, len(nace), 200_000):
        q = slice(a, a + 200_000)
        x = ext[nace[q][:, None] + np.arange(1, w + 1)]
        with np.errstate(invalid="ignore"):
            t = (x - nivel[q][:, None]) * lado[q][:, None] > 0
        i = np.argmax(t, 1)
        out[q] = np.where(t[np.arange(len(t)), i], nace[q] + 1 + i, -1)
    return out


def roturas(v: dict) -> pd.DataFrame:
    """Primer cierre mas alla de cada pivote confirmado (60 velas de vida). bos: a favor de la tendencia E de la vela anterior;
    choch: en contra. Columnas: j, lado, clase, nace (vela en que el nivel existe), nivel, w."""
    e = tendencia_estructura(v)
    c = v["c"]
    out = []
    for lado, x in ((1, v["h"]), (-1, -v["l"])):
        p = pivotes(x)
        nace = p + K
        nivel = x[p] * lado
        ok = (c[nace] - nivel) * lado <= 0
        p, nace, nivel = p[ok], nace[ok], nivel[ok]
        j = primer_cierre(c, nace, nivel, np.full(len(p), lado), W_ROTURA)
        t = j > 0
        d = pd.DataFrame({"j": j[t], "lado": lado, "nace": nace[t], "nivel": nivel[t], "w": W_ROTURA})
        d["clase"] = np.select([e[d["j"] - 1] == lado, e[d["j"] - 1] == -lado], ["bos", "choch"], "")
        # varios niveles rotos por el mismo cierre son UN aviso: queda el pivote mas reciente
        out.append(d[d["clase"] != ""].sort_values("nace").drop_duplicates("j", keep="last"))
    return pd.concat(out).sort_values(["j", "lado"], ignore_index=True)


def figuras(v: dict) -> pd.DataFrame:
    """Doble techo/suelo y hombro-cabeza-hombro (y su inverso) con linea de cuello horizontal; avisa el cierre que la rompe."""
    a14, c = atr(v), v["c"]
    malas = np.r_[0, np.cumsum(~v["ok"])]
    out = []
    for lado, x, y in ((-1, v["h"], v["l"]), (1, -v["l"], -v["h"])):  # techo: maximos x, valles y
        p = pivotes(x)
        for clase, q in (("doble", 2), ("hch", 3)):
            for i in range(q - 1, len(p)):
                g = p[i - q + 1: i + 1]
                if g[-1] - g[0] > 60 * (q - 1) or min(np.diff(g)) < 5:
                    continue
                r = a14[g[-1]]
                if not np.isfinite(r) or malas[g[-1] + K + 1] - malas[g[0]]:
                    continue
                t = x[g]
                if clase == "doble":
                    vale = abs(t[1] - t[0]) <= 0.5 * r
                else:
                    vale = t[1] >= max(t[0], t[2]) + 0.5 * r and abs(t[0] - t[2]) <= r
                cuello = min(y[g[0]: g[-1] + 1])
                nace = g[-1] + K
                precio = c[nace] * -lado
                if vale and precio >= cuello:
                    out.append((nace, cuello * -lado, lado, clase, max(t) * -lado))
    if not out:
        tipos = {"j": "int64", "lado": "int64", "nace": "int64", "nivel": "float64", "w": "int64", "clase": "str"}
        return pd.DataFrame(columns=list(tipos)).astype(tipos)
    d = pd.DataFrame(out, columns=["nace", "nivel", "lado", "clase", "techo"])
    n, s = d["nace"].to_numpy(), d["lado"].to_numpy()
    d["j"] = primer_cierre(c, n, d["nivel"].to_numpy(), s, W_FIGURA)
    anula = primer_cierre(c, n, d["techo"].to_numpy(), -s, W_FIGURA)  # antes cierra mas alla de la figura: no hay figura
    d["w"] = W_FIGURA
    d = d[(d["j"] > 0) & ((anula < 0) | (anula > d["j"]))]
    d = d.sort_values("nace").drop_duplicates(["j", "lado", "clase"], keep="last")
    return d[["j", "lado", "nace", "nivel", "w", "clase"]].sort_values(["j", "lado", "clase"], ignore_index=True)
