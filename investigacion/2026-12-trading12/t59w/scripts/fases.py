"""La secuencia A-E de Wyckoff como maquina de estados que no mira adelante, y cuantas veces cambia de nombre. Solo descriptivo.

Acumulacion: clImax vendedor (SC) -> reaccion automatica (AR) -> prueba secundaria (ST) [fase A -> B] -> spring [C] -> cierre con fuerza sobre el techo (SOS)
-> ultimo apoyo (LPS) [D] -> cierre en maximos nuevos [E]. Distribucion: lo mismo sobre el precio invertido (1/precio).
El control son las mismas velas con el signo de cada una echado a suertes: mismo volumen, misma volatilidad, ninguna direccion.
"""
from __future__ import annotations

from multiprocessing import get_context

import lib as L
import numpy as np
import pandas as pd
from base import ACTIVOS, carga
from contrastes import escribe

AZARES = 200
FASES = ("A", "B", "C", "D", "E")


def rasgos_fijos(v: dict) -> dict[str, np.ndarray]:
    """Lo que no cambia al echar a suertes el signo: amplitud y volumen en su percentil 95 previo, y volumen sobre su mediana previa."""
    amp, vol = pd.Series(np.log(v["h"] / v["l"])), pd.Series(v["v"])
    with np.errstate(all="ignore"):
        fuerte = (amp >= amp.rolling(100).quantile(0.95).shift(1)) & (vol >= vol.rolling(100).quantile(0.95).shift(1))
        sobre = vol > vol.rolling(100).median().shift(1)
    return {"fuerte": fuerte.to_numpy(), "sobre": sobre.to_numpy()}


def espejo(v: dict) -> dict:
    return {**v, "h": 1 / v["l"], "l": 1 / v["h"], "c": 1 / v["c"]}


def refleja(v: dict, rng: np.random.Generator) -> dict:
    """Cada vela, vista desde el cierre anterior, se queda como esta o se da la vuelta, a cara o cruz."""
    ant = pd.Series(v["c"]).ffill().shift(1).bfill().to_numpy()
    hi, lo, r = (np.log(v[k] / ant) for k in ("h", "l", "c"))
    g = rng.random(len(r)) < 0.5
    hi, lo, r = np.where(g, -lo, hi), np.where(g, -hi, lo), np.where(g, -r, r)
    c = np.cumsum(np.nan_to_num(r))
    previo = np.r_[0.0, c[:-1]]
    return {**v, "h": np.exp(previo + hi), "l": np.exp(previo + lo), "c": np.where(np.isfinite(r), np.exp(c), np.nan)}


def climax(v: dict, f: dict) -> np.ndarray:
    """Velas de climax vendedor, conocidas a su cierre."""
    c, s = v["c"], v["s"]
    cae = np.r_[np.full(20, np.nan), np.log(c[20:] / c[:-20]) / (s[:-20] * np.sqrt(20))]
    with np.errstate(invalid="ignore"):
        return f["fuerte"] & (v["l"] <= pd.Series(v["l"]).rolling(L.DURA).min().to_numpy()) & (cae <= -1)


def maquina(v: dict, f: dict) -> pd.DataFrame:
    """Una fila por estructura: vela en que se conoce cada fase (-1 si no llego), vela en que acaba y por que."""
    n = len(v["c"])
    sc = climax(v, f)
    alto, bajo = np.zeros(n, bool), np.zeros(n, bool)
    alto[L.pivotes(v["h"])] = True
    bajo[L.pivotes(-v["l"])] = True
    h, lo, c, vo = (v[k].tolist() for k in ("h", "l", "c", "v"))
    s, sob = np.nan_to_num(v["s"], nan=-1).tolist(), f["sobre"].tolist()
    malo = (~np.isfinite(v["c"])).tolist()
    filas, libre = [], -1
    for j0 in np.flatnonzero(sc):
        if j0 <= libre or s[j0] <= 0:
            continue
        S, minimo, v_sc, R, techo, p0, fase = lo[j0], lo[j0], vo[j0], np.nan, np.nan, j0, "A1"
        x = {"A": int(j0), "B": -1, "C": -1, "D": -1, "LPS": -1, "E": -1, "relevos": 0}
        pend = [-1, -1]
        t, motivo = j0 + 1, "viva"
        while t < n:
            if malo[t] or s[t - 1] <= 0:
                motivo = "hueco"
                break
            p = t - L.K
            if fase == "A1":
                if lo[t] < S * np.exp(-L.FONDO * s[t - 1]) and sc[t]:
                    S, minimo, v_sc, p0 = lo[t], lo[t], vo[t], t  # otro climax mas bajo: el primero no lo era
                    x["relevos"] += 1
                elif c[t] < S:
                    motivo = "abajo"
                    break
                elif p > p0 and alto[p]:
                    R, p0, fase = h[p], p, "A2"
            elif fase in ("A2", "B", "C"):
                if fase == "C" and c[t] > R and sob[t]:
                    fase, techo, v_sos, p0, x["D"] = "D1", h[t], vo[t], t, t
                    t += 1
                    continue
                for q, rompe in ((0, lo[t] < S * np.exp(-L.FONDO * s[t - 1])), (1, h[t] > R * np.exp(L.FONDO * s[t - 1]))):
                    if rompe and pend[q] < 0:
                        pend[q] = t
                if S <= c[t] <= R:
                    if fase == "B" and pend[0] >= 0 and pend[1] < 0:
                        fase, x["C"] = "C", t
                    pend = [-1, -1]
                elif any(q >= 0 and t - q + 1 >= L.VUELTA for q in pend):
                    motivo = "arriba" if c[t] > R else "abajo"
                    break
                if fase == "A2" and p > p0 and bajo[p] and abs(np.log(lo[p] / minimo)) <= L.TOL * s[t] and vo[p] < v_sc:
                    S, fase, x["B"], pend = min(S, lo[p]), "B", t, [-1, -1]
            else:
                medio = (S + R) / 2
                if c[t] < medio:
                    motivo = "abajo"
                    break
                if fase == "D2" and c[t] > techo:
                    x["E"], motivo = t, "completa"
                    break
                if fase == "D1" and p > p0 and bajo[p] and lo[p] > medio and vo[p] < v_sos:
                    fase, x["LPS"] = "D2", t
                techo = max(techo, h[t])
            t += 1
        libre = min(t, n - 1)
        filas.append({**x, "fin": libre, "motivo": motivo})
    return pd.DataFrame(filas, columns=["A", "B", "C", "D", "LPS", "E", "relevos", "fin", "motivo"])


def cuenta(e: pd.DataFrame) -> dict[str, float]:
    return {"climax": len(e), **{f"llega_{k}": int((e[k] >= 0).sum()) for k in ("B", "C", "D", "E")}}


def nombres(e: pd.DataFrame, plazos=(12, 40, 100)) -> pd.DataFrame:
    """Por fase: velas que llevaron ese nombre en directo, y parte cuya estructura ya estaba anulada h velas despues y al final."""
    filas = []
    e = e[~e["motivo"].isin(["viva", "hueco"])]
    for i, fase in enumerate(FASES[:4]):
        ini, sig = e[fase].to_numpy(), e[FASES[i + 1]].to_numpy()
        q = ini >= 0
        hasta = np.where(sig >= 0, sig, e["fin"])[q]
        fin, cae = e["fin"].to_numpy()[q], (e["motivo"] != "completa").to_numpy()[q]
        largo = np.maximum(hasta - ini[q], 0)
        f = {"fase": fase, "estructuras": int(q.sum()), "velas": int(largo.sum()), "final": float((largo * cae).sum()), "anuladas": int(cae.sum())}
        for h in plazos:
            f[f"a{h}"] = float((np.clip(hasta - np.maximum(ini[q], fin - h), 0, largo) * cae).sum())
        filas.append(f)
    return pd.DataFrame(filas)


def prepara(s: str, marco: str, hasta: str) -> tuple[dict, dict]:
    b = carga(s, L.a_minuto(hasta), ["o", "h", "l", "c", "v"])
    v = L.velas(b, L.MARCOS[marco])
    return v, rasgos_fijos(v)


def trabajo(x: tuple[str, str]) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """Real y azar de una moneda y un marco. El tramo ya usado no entra."""
    s, marco = x
    v, f = prepara(s, marco, L.TRAMOS["seleccion"][1])
    m = L.MARCOS[marco]
    u = L.universo(carga(s, L.a_minuto(L.TRAMOS["seleccion"][1])), v, m)
    reales, noms, desp = [], [], []
    for lado, tipo, w in ((1, "acumulacion", v), (-1, "distribucion", espejo(v))):
        e = maquina(w, f)
        reales.append({"moneda": s, "marco": marco, "tipo": tipo, **cuenta(e), "climax_relevado": int((e["relevos"] > 0).sum()),
                       "anios": float(np.isfinite(v["s"]).sum() * m / 525_960)})
        noms.append(nombres(e).assign(moneda=s, marco=marco, tipo=tipo))
        for fase in FASES:
            a = e.loc[e[fase] >= 0, fase].to_numpy()
            a = a[v["terc"][a] > 0]
            base = np.nanmean(lado * u["r12"].to_numpy()[v["terc"] > 0])
            desp.append(pd.DataFrame({"moneda": s, "marco": marco, "tipo": tipo, "fase": fase, "e": (a + 1) * m, "m": m, "r12": lado * u["r12"].to_numpy()[a] - base}))
    rng = np.random.default_rng(L.SEMILLA + 100 * ACTIVOS.index(s) + m)
    az, an = [], []
    for k in range(AZARES):
        w = refleja(v, rng)
        for tipo, q in (("acumulacion", w), ("distribucion", espejo(w))):
            e = maquina(q, f)
            az.append({"tipo": tipo, "k": k, **cuenta(e)})
            an.append(nombres(e).assign(tipo=tipo))
    az, an = pd.DataFrame(az), pd.concat(an)
    r = pd.DataFrame(reales)
    for i, fila in r.iterrows():
        z = az[az["tipo"] == fila["tipo"]]
        for c in ("climax", "llega_B", "llega_C", "llega_D", "llega_E"):
            r.loc[i, f"azar_{c}"], r.loc[i, f"azar_li_{c}"], r.loc[i, f"azar_ls_{c}"] = z[c].mean(), z[c].quantile(0.025), z[c].quantile(0.975)
    g = an.groupby(["tipo", "fase"])[["velas", "final"]].sum()
    n = pd.concat(noms)
    n["azar_final"] = [g.loc[(a, b), "final"] / max(1, g.loc[(a, b), "velas"]) for a, b in zip(n["tipo"], n["fase"], strict=True)]
    return r, n, pd.concat(desp)


def main() -> None:
    with get_context("fork").Pool(5) as p:
        x = p.map(trabajo, [(s, k) for k in L.MARCOS for s in ACTIVOS], chunksize=1)
    r, n, d = (pd.concat([q[i] for q in x], ignore_index=True) for i in range(3))
    escribe(r, "fases")
    escribe(n, "fases_nombres")
    # cuanto se mueve el precio a favor en las 12 velas siguientes a conocerse cada fase, sobre lo corriente; y los casos que harian falta
    filas = []
    for (marco, fase), g in d.groupby(["marco", "fase"], sort=False):
        g = g[np.isfinite(g["r12"])]
        bl = L.bloque_de(g["e"].to_numpy(), int(g["m"].iloc[0])) if len(g) else np.array([])
        y = L.media(g["r12"], bl, np.unique(bl)) if len(g) else {"n": 0, "x": np.nan, "li": np.nan, "ls": np.nan, "p": np.nan}
        anios = r[(r["marco"] == marco) & (r["moneda"] == "BTC")]["anios"].iloc[0]
        sd = g["r12"].std(ddof=1) if len(g) > 9 else np.sqrt(L.PLAZO)
        hacen_falta = (1.96 + 0.84) ** 2 * sd**2 / 0.5**2  # para ver medio sigma con potencia del 80 %
        filas.append({"marco": marco, "fase": fase, **y, "n_ef": L.n_efectivo(g["e"].to_numpy(), L.PLAZO * L.MARCOS[marco]), "casos_por_anio": len(g) / anios,
                      "casos_que_hacen_falta": hacen_falta, "anios_que_hacen_falta": hacen_falta / max(len(g) / anios, 1e-9)})
    escribe(pd.DataFrame(filas), "fases_despues")
    print(r.groupby(["marco", "tipo"], sort=False).sum(numeric_only=True).round(1).to_string())
    g = n.groupby(["marco", "fase"], sort=False)[["estructuras", "anuladas", "velas", "final", "a12", "a40", "a100"]].sum()
    print(g.assign(**{k: (g[k] / g["velas"]).round(3) for k in ("final", "a12", "a40", "a100")}).to_string())


if __name__ == "__main__":
    main()
