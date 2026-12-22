"""T52 · que es un «cambio»: cada clase de aviso, con su histeresis. Todo mira hacia atras: `e` es el minuto en que ya se podia avisar.

Cada detector devuelve una tabla (e, estado, lado): el aviso se conoce al cierre del minuto e - 1 y el estado nuevo vale desde e. `lado` es el del
precio (+1, -1) o 0 si la clase no dice direccion. Lo que ya existe en el repositorio se repite con su misma regla:
- tendencia: `_pivot_structure` (app/scalp_logic.py:941), k = 3; como el bot, solo cuentan los patrones decisivos (app/bot/estructura.py:47).
- rafaga: app/rafagas.py:69-114 con los umbrales del centinela, Z = 4 (app/bot/centinela.py:22).
- pasivo: `_classify_passive` (app/scalp_logic.py:6155-6199), con el area de valor de las 24 h anteriores.
- ballena: el umbral p99,9 de los 7 dias anteriores (app/orderflow.py:1665), aqui sobre el flujo neto de la hora.
"""
from __future__ import annotations

import comun as C
import numpy as np
import pandas as pd
import t57

TENDENCIAS = {"tendencia_1h": 60, "tendencia_4h": 240, "tendencia_1d": 1440}
PASIVOS = {"pasivo_1h": 60, "pasivo_4h": 240, "pasivo_8h": 480}
DIVERGENCIAS = {"divergencia_1h": 60, "divergencia_4h": 240}
CON_LADO = [*TENDENCIAS, "rafaga", "ballena", *PASIVOS, *DIVERGENCIAS, "rango_rompe"]
SIN_LADO = ["regimen_vol", "salto_oi", "funding_signo_binance", "funding_signo_bybit", "funding_extremo_binance", "funding_extremo_bybit", "empuja",
            "rango_entra"]
CLASES = CON_LADO + SIN_LADO
SERIES = ["o", "h", "l", "c", "v", "dperp", "vspot", "dspot", "oi"]


def tabla(filas) -> pd.DataFrame:
    d = pd.DataFrame(filas, columns=["e", "estado", "lado"])
    return d.astype({"e": np.int64, "estado": np.int64, "lado": np.int64})


def confirma(crudo: np.ndarray, veces: int, conserva=0) -> np.ndarray:
    """Estado con histeresis: cambia solo cuando un valor distinto de `conserva` se repite `veces` seguidas; `conserva` no cambia nada."""
    out, act, cand, n = np.zeros(len(crudo), dtype=int), 0, 0, 0
    for i, x in enumerate(crudo):
        if x == conserva:
            cand, n = 0, 0
        elif x == cand:
            n += 1
        else:
            cand, n = x, 1
        if n >= veces:
            act = cand
        out[i] = act
    return out


def giros(est: np.ndarray, e: np.ndarray, con_lado: bool) -> pd.DataFrame:
    """Los pasos de un estado a otro (el primero no es un cambio: no se avisa, pero abre la serie con lado 0 y estado propio)."""
    i = np.flatnonzero(np.r_[False, est[1:] != est[:-1]])
    i = i[est[i] != 0]
    hay = np.isin(np.arange(len(i)), np.flatnonzero(est[i - 1] != 0)) if len(i) else np.array([], dtype=bool)
    i = i[hay]
    return tabla(np.stack([e[i], est[i], est[i] if con_lado else 0 * i], 1))


# ------------------------------------------------------------------ tendencia y divergencias, por velas
def patron(v: dict, k: int = 3) -> np.ndarray:
    """+1 maximos y minimos mas altos, -1 mas bajos, 0 mixto o sin historia, con los pivotes ya confirmados en cada cierre."""
    n = len(v["c"])
    j = np.arange(n)
    s = []
    for x in (v["h"], -v["l"]):
        p = C.pivotes(x, k)
        u = np.searchsorted(p + k, j, side="right") - 1
        d = np.zeros(n)
        ok = u >= 1
        d[ok] = np.sign(x[p[u[ok]]] - x[p[u[ok] - 1]])
        s.append(d)
    alto, bajo = s[0], -s[1]
    return np.where((alto > 0) & (bajo > 0), 1, np.where((alto < 0) & (bajo < 0), -1, 0)) * v["ok"]


def tendencia(b: dict, m: int) -> pd.DataFrame:
    v = C.velas(b, m, ("h", "l", "c"))
    return giros(confirma(patron(v), 2), (np.arange(len(v["c"])) + 1) * m, True)


def divergencia(b: dict, m: int, separacion: int = 60, k: int = 3) -> pd.DataFrame:
    """Regular del CVD de futuros: maximo mas alto con CVD menor (-1) o minimo mas bajo con CVD mayor (+1); la de T47."""
    v = C.velas(b, m, ("h", "l", "c", "dperp"))
    malas = np.r_[0, np.cumsum(~v["ok"] | ~np.isfinite(v["dperp"]))]
    cvd = np.nancumsum(v["dperp"])
    out = []
    for lado, x in ((-1, v["h"]), (1, -v["l"])):
        p = C.pivotes(x, k)
        p1, p2 = p[:-1], p[1:]
        ok = (p2 - p1 <= separacion) & (malas[np.minimum(p2 + k + 1, len(malas) - 1)] == malas[p1]) & (x[p2] > x[p1]) & (lado * (cvd[p2] - cvd[p1]) > 0)
        out.append(np.stack([(p2[ok] + k + 1) * m, np.full(ok.sum(), lado), np.full(ok.sum(), lado)], 1))
    return tabla(np.concatenate(out)).sort_values(["e", "lado"], ignore_index=True)


# ------------------------------------------------------------------ rafaga, OI, funding, ballena
def rafaga(b: dict, W: int = 5, base: int = 120, Z: float = 4.0, M: float = 2.0, D: float = 0.25, calla: int = 60) -> pd.DataFrame:
    """rasgos() y detecta_rasgos() de app/rafagas.py, vectorizados. Un minuto sin fila: el cierre anterior y volumen 0 (como el centinela)."""
    c = pd.Series(b["c"]).ffill().to_numpy()
    v, d = np.nan_to_num(b["v"]), np.nan_to_num(b["dperp"])
    lr = np.zeros(len(c))
    with np.errstate(all="ignore"):
        lr[1:] = np.log(c[1:] / c[:-1])
    lr = np.nan_to_num(lr)
    p1, p2, pv, pd_ = (np.r_[0, np.cumsum(x)] for x in (lr, lr * lr, v, d))
    i = np.arange(W + base, len(c))
    a, z0 = i - W - base + 1, i - W + 1
    s1, s2 = p1[z0] - p1[a], p2[z0] - p2[a]
    var = (s2 - s1 * s1 / base) / (base - 1)
    vb, vw = (pv[z0] - pv[a]) / base, pv[i + 1] - pv[z0]
    with np.errstate(all="ignore"):
        ok = (var > 1e-14) & (vb > 0) & (vw > 0) & np.isfinite(c[i - W])
        z = np.log(c[i] / c[i - W]) / np.sqrt(var * W)
        s = np.where(z > 0, 1, -1)
        si = ok & (s * z >= Z) & (vw / (W * vb) >= M) & (s * (pd_[i + 1] - pd_[z0]) / vw >= D)
    out, libre = [], 0
    for k in np.flatnonzero(si):
        if i[k] >= libre:
            out.append((i[k] + 1, s[k], s[k]))
            libre = i[k] + calla
    return tabla(out)


def dispara(z: np.ndarray, e: np.ndarray, sube: float, baja: float, calla: int, con_lado: bool) -> pd.DataFrame:
    """Avisa con |z| >= sube; se rearma cuando |z| < baja y han pasado `calla` minutos."""
    out, armado, libre = [], True, -1
    for i in np.flatnonzero(np.isfinite(z)):
        if not armado and abs(z[i]) < baja and e[i] >= libre:
            armado = True
        if armado and abs(z[i]) >= sube:
            s = 1 if z[i] > 0 else -1
            out.append((e[i], s, s if con_lado else 0))
            armado, libre = False, e[i] + calla
    return tabla(out)


def salto_oi(b: dict) -> pd.DataFrame:
    """Cambio del OI en contratos en 60 min, entre su desviacion tipica de los 30 dias anteriores."""
    x = np.log(b["oi"][4::5])
    d = np.full(len(x), np.nan)
    d[12:] = x[12:] - x[:-12]
    s = pd.Series(d).shift().rolling(8640, min_periods=4320).std().to_numpy()
    return dispara(d / s, 5 * (np.arange(len(x)) + 1), 4.0, 2.0, 240, False)


def funding_signo(p: pd.DataFrame, umbral: float = 1e-5) -> pd.DataFrame:
    """Cambia de signo solo al pasar de +-0,001 % por 8 h; en medio se queda como estaba."""
    f = p["f8"].to_numpy()
    crudo = np.where(f >= umbral, 1, np.where(f <= -umbral, -1, 0))
    return giros(confirma(crudo, 1), p["i"].to_numpy() + 1, False)


def funding_extremo(p: pd.DataFrame) -> pd.DataFrame:
    """Entra en extremo (preregistro/T57.md) y no vuelve a avisar hasta cruzar la mediana fijada al entrar."""
    out, act, med = [], 0, np.nan
    for i, f, x, m in zip(p["i"], p["f8"], p["extremo"], p["mediana"], strict=True):
        if act and np.isfinite(f) and act * (f - med) <= 0:
            act = 0
        if x in (1, -1) and act != x:
            act, med = int(x), m
            out.append((i + 1, act, 0))
    return tabla(out)


def ballena(g: pd.DataFrame, s: str, n: int) -> pd.DataFrame:
    """Flujo neto de la hora en ejecuciones por encima del p99,9 de tamano de los 7 dias anteriores, en desviaciones de 30 dias."""
    g = g[(g["simbolo"] == s) & ((g["hora"] + 1) * 60 <= n)]
    if g.empty:
        return tabla([])
    h0, k0 = int(g["hora"].min()), int(g["cubo"].min())
    H, K = int(g["hora"].max()) - h0 + 1, int(g["cubo"].max()) - k0 + 1
    ix = (g["hora"].to_numpy() - h0) * K + g["cubo"].to_numpy() - k0
    num = np.bincount(ix, g["n"], H * K).reshape(H, K)
    neto = np.bincount(ix, np.where(g["lado"] == "compra", 1, -1) * g["usd"], H * K).reshape(H, K)
    ac = np.r_[np.zeros((1, K)), np.cumsum(num, 0)]
    z = np.full(H, np.nan)
    pre = ac[168:-1] - ac[:-169]  # las 168 horas anteriores a cada hora desde la 168
    encima = np.cumsum(pre[:, ::-1], 1)[:, ::-1] / np.maximum(pre.sum(1), 1)[:, None]
    corte = np.argmax(encima <= 0.001, 1)
    grande = np.arange(K)[None, :] >= corte[:, None]
    z[168:] = (neto[168:] * grande).sum(1)
    z = z / pd.Series(z).shift().rolling(720, min_periods=360).std().to_numpy()
    return dispara(z, (h0 + np.arange(H) + 1) * 60, 4.0, 2.0, 240, True)


# ------------------------------------------------------------------ quien empuja, regimen, pasivo y rango, por hora
def empuja(s: str, n: int, hasta: int | None) -> pd.DataFrame:
    """+1 contado, -1 futuros: |z| de 4 h mayor por mas de 0,5, dos horas seguidas."""
    import t53

    e = np.arange(1440, n + 1, 60)
    d = t53.empuje(s, e, 240, hasta)
    m = (d["z_con"].abs() - d["z_fut"].abs()).to_numpy()
    with np.errstate(invalid="ignore"):
        crudo = np.where(m > 0.5, 1, np.where(m < -0.5, -1, 0))
    return giros(confirma(crudo, 2), e, False)


def regimen_vol(sig: np.ndarray, margen: float = 1.05) -> pd.DataFrame:
    """Tercil de M1 a las 00:00Z; solo cambia si la sigma pasa el corte por mas del 5 %. estado 1, 2, 3."""
    s = pd.Series(sig)
    q1, q2 = (s.shift().rolling(365, min_periods=180).quantile(q).to_numpy() for q in (1 / 3, 2 / 3))
    out, act = [], 0
    for d in np.flatnonzero(np.isfinite(sig) & np.isfinite(q1)):
        x = sig[d]
        nuevo = 1 + (x > q1[d]) + (x > q2[d]) if act == 0 else act
        while act and nuevo < 3 and x > (q1[d], q2[d])[nuevo - 1] * margen:
            nuevo += 1
        while act and nuevo > 1 and x < (q1[d], q2[d])[nuevo - 2] / margen:
            nuevo -= 1
        if act and nuevo != act:
            out.append((d * 1440, nuevo, 0))
        act = nuevo
    return tabla(out)


def area_de_valor(b: dict, e: np.ndarray, cubos: int = 50) -> tuple[np.ndarray, np.ndarray]:
    """(VAL, VAH) del 70 % del volumen de las 24 h anteriores a cada e, por precio tipico en 50 cubos entre su minimo y su maximo."""
    tip, vol = (b["h"] + b["l"] + b["c"]) / 3, np.nan_to_num(b["v"])
    va = np.full((2, len(e)), np.nan)
    rel = np.arange(-1440, 0)
    for a in range(0, len(e), 2000):
        q = np.arange(a, min(a + 2000, len(e)))
        q = q[e[q] >= 1440]
        ix = e[q][:, None] + rel
        t, w = tip[ix], vol[ix]
        q, t, w = (x[np.isfinite(t).mean(1) >= 0.9] for x in (q, t, w))
        if len(q) == 0:
            continue
        lo, hi = np.nanmin(t, 1)[:, None], np.nanmax(t, 1)[:, None]
        k = np.where(np.isfinite(t), np.clip((t - lo) / np.maximum(hi - lo, 1e-12) * cubos, 0, cubos - 1), 0).astype(int)
        w = np.where(np.isfinite(t), w, 0)
        pf = np.bincount((np.arange(len(q))[:, None] * cubos + k).ravel(), w.ravel(), len(q) * cubos).reshape(-1, cubos)
        f, tot = np.arange(len(q)), pf.sum(1)
        izq = der = np.argmax(pf, 1)
        izq, der, ac = izq.copy(), der.copy(), pf.max(1)
        for _ in range(cubos):  # crece hacia el vecino con mas volumen hasta el 70 %
            falta = ac < 0.7 * tot
            if not falta.any():
                break
            a_i = np.where(izq > 0, pf[f, np.maximum(izq - 1, 0)], -1)
            a_d = np.where(der < cubos - 1, pf[f, np.minimum(der + 1, cubos - 1)], -1)
            sube = falta & (a_d >= a_i)
            baja = falta & ~sube
            der, izq = der + sube, izq - baja
            ac = ac + np.where(sube, a_d, 0) + np.where(baja, a_i, 0)
        paso = (hi - lo)[:, 0] / cubos
        va[0, q], va[1, q] = lo[:, 0] + izq * paso, lo[:, 0] + (der + 1) * paso
    return va[0], va[1]


def lectura_pasiva(fut_delta, fut_vol, mueve_pct, con_delta, precio, val, vah, atr_pct) -> np.ndarray:
    """`_classify_passive` vectorizada: +1 reacumulacion silenciosa, -1 redistribucion, 0 neutral o sin dato."""
    with np.errstate(all="ignore"):
        dire = np.where(fut_vol > 0, np.abs(fut_delta) / fut_vol, 0)
        tol = 0.5 * np.where(np.isfinite(atr_pct) & (atr_pct != 0), atr_pct, 0.4)
        ventas = (dire >= 0.10) & (fut_delta < 0) & (mueve_pct >= -tol)
        compras = (dire >= 0.10) & (fut_delta > 0) & (mueve_pct <= tol)
        sabe = np.isfinite(fut_delta + fut_vol + mueve_pct + con_delta + val + vah)
        return np.where(sabe & ventas & (con_delta > 0) & (precio < vah), 1, np.where(sabe & compras & (con_delta < 0) & (precio > val), -1, 0))


def pasivos(b: dict) -> dict[str, pd.DataFrame]:
    """La lectura de flujo pasivo de cada marco, mirada cada hora; no repite hasta dos horas seguidas en neutral (o la lectura contraria)."""
    n = len(b["c"])
    e = np.arange(1440, n + 1, 60)
    ult = C.ultimo(b["c"], 5)
    val, vah = area_de_valor(b, e)
    out = {}
    for nom, m in PASIVOS.items():
        v = C.velas(b, m, ("h", "l", "c"))
        a = np.r_[np.nan, 100 * C.atr(v) / v["c"]][e // m]  # la ultima vela cerrada de m minutos
        r = lectura_pasiva(C.suma_movil(b["dperp"], m)[e], C.suma_movil(b["v"], m)[e], 100 * (ult[e] / ult[e - m] - 1), C.suma_movil(b["dspot"], m)[e],
                           ult[e], val, vah, a)
        filas, act, neutras = [], 0, 0
        for t, x in zip(e, r, strict=True):
            if x == 0:
                neutras += 1
                if neutras >= 2:
                    act = 0
                continue
            neutras = 0
            if x != act:
                act = int(x)
                filas.append((t, act, act))
        out[nom] = tabla(filas)
    return out


def rangos(b: dict, sig: np.ndarray, ancho: float = 1.25, tope: int = 7 * 1440) -> pd.DataFrame:
    """Rango: el recorrido de 24 h no pasa de 1,25 sigma_d. La caja queda fija al nacer y muere con un cierre horario fuera de ella o a los 7 dias.

    Filas: nace (minuto en que se conoce), lo, hi, muere (minuto en que se conoce; -1 si sigue viva), rompe (+1, -1; 0 caduca o viva).
    """
    n = len(b["c"])
    e = np.arange(1440, n + 1, 60)
    hi, lo = C.extremo_movil(b["h"], 1440, False)[e], C.extremo_movil(b["l"], 1440, True)[e]
    ult, s = C.ultimo(b["c"], 5)[e], C.sigma_en(sig, e, 1440)
    out, caja = [], None
    for i in range(len(e)):
        if caja and np.isfinite(ult[i]):
            rompe = 1 if ult[i] > caja[2] else -1 if ult[i] < caja[1] else 0
            if rompe or e[i] - caja[0] >= tope:
                out.append((*caja, e[i], rompe))
                caja = None
                continue
        if caja is None and np.isfinite(hi[i] + lo[i] + s[i]) and np.log(hi[i] / lo[i]) <= ancho * s[i]:
            caja = (e[i], lo[i], hi[i])
    if caja:
        out.append((*caja, -1, 0))
    return pd.DataFrame(out, columns=["nace", "lo", "hi", "muere", "rompe"])


# ------------------------------------------------------------------ todo junto
def todos(s: str, hasta: int | None = None, clases=None) -> dict[str, pd.DataFrame]:
    """Los avisos de una moneda con los datos cortados en el minuto `hasta` (excluido): solo sale lo que ya se podia avisar entonces."""
    quiere = set(clases or CLASES)
    b = C.carga(s, SERIES, hasta)
    n, out = len(b["c"]), {}
    sig = C.sigma_m1(b["c"]) if quiere & {"regimen_vol", "rango_entra", "rango_rompe"} else None
    for nom, m in TENDENCIAS.items():
        if nom in quiere:
            out[nom] = tendencia(b, m)
    for nom, m in DIVERGENCIAS.items():
        if nom in quiere:
            out[nom] = divergencia(b, m)
    if "rafaga" in quiere:
        out["rafaga"] = rafaga(b)
    if "ballena" in quiere:
        out["ballena"] = ballena(pd.read_parquet(C.SALIDA / "base" / "grandes_hora.parquet"), s, n)
    if quiere & set(PASIVOS):
        out |= pasivos(b)
    if "regimen_vol" in quiere:
        out["regimen_vol"] = regimen_vol(sig)
    if "salto_oi" in quiere:
        out["salto_oi"] = salto_oi(b)
    if "empuja" in quiere:
        out["empuja"] = empuja(s, n, hasta)
    for bolsa in ("binance", "bybit"):
        if quiere & {f"funding_signo_{bolsa}", f"funding_extremo_{bolsa}"}:
            p = C.pagos_de(s, bolsa)
            p = t57.marca_extremos(p[p["i"] < n].reset_index(drop=True))
            out[f"funding_signo_{bolsa}"], out[f"funding_extremo_{bolsa}"] = funding_signo(p), funding_extremo(p)
    if quiere & {"rango_entra", "rango_rompe"}:
        r = rangos(b, sig)
        out["rango_entra"] = tabla(np.stack([r["nace"], 0 * r["nace"] + 1, 0 * r["nace"]], 1))
        x = r[r["rompe"] != 0]
        out["rango_rompe"] = tabla(np.stack([x["muere"], x["rompe"], x["rompe"]], 1))
        out["_rangos"] = r
    return {k: (v if k == "_rangos" else v[v["e"] <= n].reset_index(drop=True)) for k, v in out.items()}


def estado_en(ev: pd.DataFrame, t: np.ndarray) -> np.ndarray:
    """Estado vigente en cada minuto t segun los avisos con e <= t (0 si todavia no hubo ninguno)."""
    e, x = ev["e"].to_numpy(), np.r_[0, ev["estado"].to_numpy()]
    return x[np.searchsorted(e, t, side="right")]


def en_rango(r: pd.DataFrame, t: np.ndarray) -> np.ndarray:
    """Numero del rango vivo en cada minuto t (nace <= t < muere), o -1."""
    t = np.asarray(t)
    k = np.searchsorted(r["nace"].to_numpy(), t, side="right") - 1
    fin = np.where(r["muere"] < 0, np.iinfo(np.int64).max, r["muere"]).astype(np.int64)
    if len(r) == 0:
        return np.full(len(t), -1)
    return np.where((k >= 0) & (t < fin[np.maximum(k, 0)]), k, -1)
