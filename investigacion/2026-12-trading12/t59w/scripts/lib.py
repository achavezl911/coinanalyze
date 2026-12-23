"""Piezas comunes de T59-W: velas, sigma, pivotes, las dos definiciones de rango, la vida de un rango y los contrastes.

Convenio de tiempo (R1): el minuto i va de ORIGEN + i a ORIGEN + i + 1 min. La vela j de un marco de m minutos cubre los minutos
[j*m, (j+1)*m) y se conoce en el minuto (j+1)*m. Un aviso que nace al cierre de la vela a entra a la apertura del minuto (a+1)*m.
Nada de lo que devuelve este modulo para la vela j usa una vela > j, salvo los desenlaces (`universo`, `carrera`).
Las piezas `pivotes`, `contra_estratos`, `media`, `holm` y `n_efectivo` son las de T47 (tdivc/scripts/lib.py), ya auditadas.
"""
from __future__ import annotations

import numpy as np
import pandas as pd
from base import ORIGEN
from numpy.lib.stride_tricks import sliding_window_view

MARCOS = {"1h": 60, "4h": 240, "1d": 1440}
DEFINICIONES = ("D1", "D2")  # D1 = cuatro pivotes alternos; D2 = cuarenta velas estrechas
VELAS_SIGMA = 100  # sigma de UNA vela: raiz de la media de los ultimos 100 rendimientos al cuadrado
K = 3  # velas a cada lado de un pivote (app/scalp_logic.py, _pivot_structure)
TOL = 1.0  # D1: los dos suelos, y los dos techos, a 1 sigma de vela como mucho
DURA = 40  # D2: velas minimas de un rango (app/wyckoff.py:20, la ventana mas corta de RANGE_WINDOWS)
ANCHO = 1.2  # D2: altura maxima en sigmas del plazo (consulta #41, P-41-1)
FONDO = 0.2  # la mecha tiene que pasar el borde en 0,2 sigmas (app/wyckoff.py:233 usa 0,20 ATR)
VUELTA = 3  # velas para cerrar de vuelta dentro, contando la de la ruptura
PLAZO = 12  # velas del marco que dura la operacion
PLAZOS = (1, 3, 6, 12)
TP, SL = 1.5, 1.0  # barreras en sigmas de vela
OTRO = 60  # velas como mucho para llegar al otro lado del rango
MAX_ORDEN = 3  # alertas por lado y rango que se anotan (solo la primera decide)
COSTE = 11 + 1 + 0.5  # pb ida y vuelta: comision + diferencial + deslizamiento; el funding va aparte
ESTRES = 2.0
SEMILLA, REPLICAS = 32052, 10_000
TRAMOS = {"ajuste": ("2020-01-01", "2024-01-01"), "seleccion": ("2024-01-01", "2025-07-01"), "usado": ("2025-07-01", "2026-12-22")}


def a_minuto(fecha: str) -> int:
    return int((pd.Timestamp(fecha, tz="UTC") - ORIGEN).total_seconds() // 60)


def a_fecha(i):
    return ORIGEN + pd.to_timedelta(np.asarray(i), unit="min")


# ------------------------------------------------------------------ velas, sigma y volumen de su hora
def velas(b: dict, m: int) -> dict[str, np.ndarray]:
    """Velas CERRADAS de m minutos con sigma, tercil de volatilidad y volumen relativo. Con menos del 90 % de sus minutos, no hay vela."""
    n = len(b["c"]) // m
    f = {k: b[k][: n * m].reshape(n, m) for k in b if k != "fund"}
    filas = np.arange(n)
    out: dict[str, np.ndarray] = {}
    with np.errstate(all="ignore"):
        for pre in ("", "s"):
            if pre + "c" not in f:
                continue
            c = f[pre + "c"]
            hay = np.isfinite(c)
            ok = hay.mean(1) >= 0.9
            prim, ult = np.argmax(hay, 1), m - 1 - np.argmax(hay[:, ::-1], 1)
            out[pre + "ok"] = ok
            out[pre + "o"] = np.where(ok, f[pre + "o"][filas, prim], np.nan)
            out[pre + "c"] = np.where(ok, c[filas, ult], np.nan)
            out[pre + "h"] = np.where(ok, np.fmax.reduce(f[pre + "h"], 1), np.nan)
            out[pre + "l"] = np.where(ok, np.fmin.reduce(f[pre + "l"], 1), np.nan)
            for k in ("v", "d"):
                if pre + k in f:
                    out[pre + k] = np.where(ok, np.nansum(f[pre + k], 1), np.nan)
        if "oi" in f:  # el ultimo OI conocido al cierre, de hace 10 min como mucho
            cola = f["oi"][:, -min(m, 10):]
            v = np.isfinite(cola)
            out["oi"] = np.where(v.any(1), cola[filas, cola.shape[1] - 1 - np.argmax(v[:, ::-1], 1)], np.nan)
    out["s"] = sigma(out["c"])
    dia = 1440 / m
    r = pd.Series(out["s"]).rolling(int(365 * dia), min_periods=int(90 * dia)).rank(pct=True).to_numpy()
    out["terc"] = np.where(np.isfinite(r), np.clip(np.ceil(r * 3), 1, 3), 0).astype(np.int8)  # 0 = todavia no se sabe
    if "v" in out:
        out["vrel"] = volumen_relativo(out["v"], m)
    return out


def sigma(c: np.ndarray, w: int = VELAS_SIGMA) -> np.ndarray:
    """Sigma de una vela conocida al cierre de j: raiz de la media de los ultimos w rendimientos ln al cuadrado (minimo el 90 %)."""
    r = np.diff(np.log(c), prepend=np.nan)
    s = np.sqrt(pd.Series(r * r).rolling(w, min_periods=int(0.9 * w)).mean().to_numpy())
    return np.where(s > 0, s, np.nan)


def volumen_relativo(v: np.ndarray, m: int) -> np.ndarray:
    """ln(volumen de la vela / mediana de su misma hora de la semana en las 8 semanas anteriores); hacen falta 6 de las 8."""
    q = 10080 // m
    x = np.full((8, len(v)), np.nan)
    for k in range(1, 9):
        if k * q < len(v):
            x[k - 1, k * q:] = v[: len(v) - k * q]
    ok = np.isfinite(x).sum(0) >= 6
    out = np.full(len(v), np.nan)
    with np.errstate(all="ignore"):
        out[ok] = np.log(v[ok] / np.nanmedian(x[:, ok], 0))
    return np.where(np.isfinite(out), out, np.nan)


def pivotes(x: np.ndarray, k: int = K) -> np.ndarray:
    """Maximos fractales de x: mayor que las k velas anteriores y no menor que las k siguientes. Existe al cierre de p + k."""
    if len(x) < 2 * k + 1:
        return np.empty(0, dtype=int)
    w = sliding_window_view(x, 2 * k + 1)
    centro, izq, der = w[:, k], w[:, :k].max(1), w[:, k + 1:].max(1)  # max propaga NaN: comparacion falsa
    with np.errstate(invalid="ignore"):
        return np.flatnonzero((centro > izq) & (centro >= der)) + k


# ------------------------------------------------------------------ las dos definiciones de rango
def candidatos(v: dict, definicion: str) -> pd.DataFrame:
    """Velas j0 a cuyo cierre se cumple la definicion, con soporte S, resistencia R y la primera vela del rango (`ini`).

    D1 (pivotes): los cuatro ultimos pivotes confirmados se alternan (suelo, techo, suelo, techo o al reves); los dos suelos
    distan 1 sigma como mucho y los dos techos tambien; ningun cierre fuera desde el primer pivote. S = el suelo mas bajo, R = el
    techo mas alto. Nace al CONFIRMARSE el cuarto pivote (3 velas despues de su extremo).
    D2 (anchura): las ultimas 40 velas caben en 1,2 sigmas de 40 velas, con la sigma de ANTES de esas 40. S = minimo, R = maximo.
    """
    n = len(v["c"])
    if definicion == "D2":
        if n <= DURA:
            return pd.DataFrame(columns=["j0", "ini", "S", "R"])
        bajo = pd.Series(v["l"]).rolling(DURA).min().to_numpy()
        alto = pd.Series(v["h"]).rolling(DURA).max().to_numpy()
        antes = np.r_[np.full(DURA, np.nan), v["s"][:-DURA]]
        with np.errstate(all="ignore"):
            j = np.flatnonzero(np.log(alto / bajo) <= ANCHO * antes * np.sqrt(DURA))
        return pd.DataFrame({"j0": j, "ini": j - DURA + 1, "S": bajo[j], "R": alto[j]})
    piv = sorted([(p, 1) for p in pivotes(v["h"])] + [(p, -1) for p in pivotes(-v["l"])])
    c, h, lo, s = (v[k] for k in ("c", "h", "l", "s"))
    filas = []
    for q in range(3, len(piv)):
        cuatro = piv[q - 3: q + 1]
        p = [x for x, _ in cuatro]
        if any(cuatro[i][1] == cuatro[i + 1][1] or p[i] == p[i + 1] for i in range(3)):
            continue
        j = p[3] + K
        if j >= n or not np.isfinite(s[j]) or (q + 1 < len(piv) and piv[q + 1][0] == p[3]):
            continue  # el ultimo caso: la vela del cuarto pivote es techo y suelo a la vez, y no se sabe cual fue antes
        techos, suelos = [h[x] for x, t in cuatro if t == 1], [lo[x] for x, t in cuatro if t == -1]
        if abs(np.log(techos[0] / techos[1])) > TOL * s[j] or abs(np.log(suelos[0] / suelos[1])) > TOL * s[j]:
            continue
        S, R = min(suelos), max(techos)
        dentro = c[p[0]: j + 1]
        if S < R and ((dentro >= S) & (dentro <= R)).all():  # un NaN da falso
            filas.append((j, p[0], S, R))
    return pd.DataFrame(filas, columns=["j0", "ini", "S", "R"])


# ------------------------------------------------------------------ la vida de un rango
def vida(v: dict, j0, S, R) -> dict[str, np.ndarray]:
    """Recorre las velas posteriores a j0 con S y R FIJOS. Sirve igual para un rango de verdad que para uno trasplantado.

    Ruptura: la mecha pasa el borde en mas de 0,2 sigmas (sigma de la vela anterior). Alerta (lado +1 = spring, -1 = upthrust): el
    primer cierre de vuelta entre S y R en 3 velas, contando la de la ruptura. Si en ese cierre estaban rotos los DOS lados, no hay
    alerta de ninguno. Tres velas sin cerrar dentro: el rango ha muerto («roto»). Una vela sin dato tambien lo mata («hueco»).
    Devuelve por rango: fin, motivo (1 roto, 2 hueco, 0 sigue vivo al acabar los datos), lado_fin, y por lado (0 = abajo, 1 = arriba)
    rupt = primera vela de ruptura; al, br, ex = vela de alerta, de su ruptura y extremo, hasta MAX_ORDEN por lado; -1 si no hay.
    """
    j0, S, R = np.asarray(j0, dtype=np.int64), np.asarray(S, float), np.asarray(R, float)
    n, nv = len(j0), len(v["c"])
    out = {"fin": np.full(n, nv - 1), "motivo": np.zeros(n, np.int8), "lado_fin": np.zeros(n, np.int8), "dobles": np.zeros(n, int),
           "rupt": np.full((n, 2), -1), "n_al": np.zeros((n, 2), int), "al": np.full((n, 2, MAX_ORDEN), -1),
           "br": np.full((n, 2, MAX_ORDEN), -1), "ex": np.full((n, 2, MAX_ORDEN), np.nan)}
    pend, ext = np.full((n, 2), -1), np.full((n, 2), np.nan)
    act, j = np.arange(n), j0 + 1
    bordes = np.stack([S, R], 1)
    while True:
        q = j[act] < nv
        act = act[q]
        if not len(act):
            return out
        t = j[act]
        lo, hi, c, s = v["l"][t], v["h"][t], v["c"][t], v["s"][t - 1]
        mala = ~(np.isfinite(c) & np.isfinite(s))
        pasa = np.stack([lo < S[act] * np.exp(-FONDO * np.nan_to_num(s)), hi > R[act] * np.exp(FONDO * np.nan_to_num(s))], 1) & ~mala[:, None]
        for x, precio in ((0, lo), (1, hi)):
            nueva = act[pasa[:, x] & (pend[act, x] < 0)]
            pend[nueva, x], ext[nueva, x] = j[nueva], bordes[nueva, x]
            prim = nueva[out["rupt"][nueva, x] < 0]
            out["rupt"][prim, x] = j[prim]
            con = pend[act, x] >= 0
            ext[act[con], x] = (np.fmin if x == 0 else np.fmax)(ext[act[con], x], precio[con])
        dentro = (c >= S[act]) & (c <= R[act]) & ~mala
        vuelve = act[dentro]
        dos = (pend[vuelve] >= 0).all(1)
        out["dobles"][vuelve[dos]] += 1
        for x in (0, 1):
            g = vuelve[~dos]
            g = g[pend[g, x] >= 0]
            orden = out["n_al"][g, x]
            cabe = orden < MAX_ORDEN
            gg, oo = g[cabe], orden[cabe]
            out["al"][gg, x, oo], out["br"][gg, x, oo], out["ex"][gg, x, oo] = j[gg], pend[gg, x], ext[gg, x]
            out["n_al"][g, x] += 1
        pend[vuelve], ext[vuelve] = -1, np.nan
        vieja = np.where(pend[act] >= 0, t[:, None] - pend[act] + 1, 0).max(1)
        roto = ~dentro & ~mala & (vieja >= VUELTA)
        out["fin"][act[roto | mala]] = t[roto | mala]
        out["motivo"][act[roto]], out["motivo"][act[mala]] = 1, 2
        out["lado_fin"][act[roto]] = np.where(c[roto] > R[act][roto], 1, -1)
        act = act[~(roto | mala)]
        j[act] += 1


def rangos(v: dict, definicion: str) -> tuple[pd.DataFrame, dict[str, np.ndarray]]:
    """Los rangos de verdad, uno vivo a la vez: mientras hay uno, no se busca otro. Con ellos, su vida."""
    d = candidatos(v, definicion)
    if d.empty:
        return d, vida(v, d["j0"], d["S"], d["R"])
    x = vida(v, d["j0"], d["S"], d["R"])
    quedan, libre = [], -1
    for i, j in enumerate(d["j0"].to_numpy()):
        if j > libre:
            quedan.append(i)
            libre = x["fin"][i]
    d = d.iloc[quedan].reset_index(drop=True)
    x = {k: a[quedan] for k, a in x.items()}
    c0, s0 = v["c"][d["j0"]], v["s"][d["j0"]]
    d["dS"], d["dR"], d["terc"] = np.log(c0 / d["S"]) / s0, np.log(d["R"] / c0) / s0, v["terc"][d["j0"]]
    d["fin"], d["motivo"], d["lado_fin"], d["dobles"] = x["fin"], x["motivo"], x["lado_fin"], x["dobles"]
    # las velas que dieron S y R: ahi se mira el borde del contado
    d["iS"] = [i + int(np.argmax(v["l"][i: j + 1] == S)) for i, j, S in zip(d["ini"], d["j0"], d["S"], strict=True)]
    d["iR"] = [i + int(np.argmax(v["h"][i: j + 1] == R)) for i, j, R in zip(d["ini"], d["j0"], d["R"], strict=True)]
    return d, x


def primer_toque(v: dict, j0, fin, S, R) -> tuple[np.ndarray, np.ndarray]:
    """Primera vela viva que toca UN borde y cierra dentro: su indice (-1 si no hay) y el lado de la entrada (+1 desde abajo, -1 desde arriba)."""
    j, fin, S, R = np.array(j0, dtype=np.int64) + 1, np.asarray(fin), np.asarray(S, float), np.asarray(R, float)
    a, lado, act = np.full(len(j), -1), np.zeros(len(j), int), np.arange(len(j))
    while len(act := act[j[act] <= fin[act]]):
        t = j[act]
        c = v["c"][t]
        bajo, alto = v["l"][t] <= S[act], v["h"][t] >= R[act]
        si = (bajo ^ alto) & (c >= S[act]) & (c <= R[act]) & np.isfinite(v["s"][t])
        a[act[si]], lado[act[si]] = t[si], np.where(bajo[si], 1, -1)
        act = act[~si]
        j[act] += 1
    return a, lado


def eventos(d: pd.DataFrame, x: dict, orden: int = 1) -> pd.DataFrame:
    """Una fila por alerta de ese orden: rango, lado (+1 spring, -1 upthrust), j (ruptura), a (alerta), ext, S, R."""
    trozos = []
    for lado, q in ((1, 0), (-1, 1)):
        i = np.flatnonzero(x["al"][:, q, orden - 1] >= 0)
        trozos.append(pd.DataFrame({"rango": i, "lado": lado, "j": x["br"][i, q, orden - 1], "a": x["al"][i, q, orden - 1],
                                    "ext": x["ex"][i, q, orden - 1], "S": d["S"].to_numpy()[i], "R": d["R"].to_numpy()[i]}))
    return pd.concat(trozos, ignore_index=True)


def trasplanta(v: dict, d: pd.DataFrame, m: int, copias: int, semilla: int) -> pd.DataFrame:
    """Rangos de mentira: los MISMOS dos bordes, a la misma distancia en sigmas del precio, puestos en un cierre al azar.

    El cierre al azar es de la misma moneda, el mismo marco, el mismo tramo y el mismo tercil de volatilidad que la confirmacion de verdad.
    """
    rng = np.random.default_rng(semilla)
    t = np.arange(len(v["c"]))
    tramo = tramo_de((t + 1) * m, 0)
    vale = np.isfinite(v["s"]) & np.isfinite(v["c"]) & (v["terc"] > 0)
    grupos = {(a, z): np.flatnonzero(vale & (tramo == a) & (v["terc"] == z)) for a in TRAMOS for z in (1, 2, 3)}
    clave = list(zip(tramo[d["j0"]], d["terc"], strict=True))
    trozos = []
    for i, g in enumerate(clave):
        if g in grupos and len(grupos[g]):
            trozos.append(pd.DataFrame({"origen": i, "j0": rng.choice(grupos[g], copias), "dS": d["dS"].iloc[i], "dR": d["dR"].iloc[i]}))
    if not trozos:
        return pd.DataFrame(columns=["origen", "j0", "dS", "dR", "S", "R"])
    f = pd.concat(trozos, ignore_index=True)
    c, s = v["c"][f["j0"]], v["s"][f["j0"]]
    f["S"], f["R"] = c * np.exp(-f["dS"] * s), c * np.exp(f["dR"] * s)
    return f


# ------------------------------------------------------------------ desenlaces
def universo(b: dict, v: dict, m: int, trozo: int = 6_000_000) -> pd.DataFrame:
    """Lo que paso tras cada vela a: entrada a la apertura del minuto (a+1)*m, para largo (L) y corto (C).

    r1..r12 = ln(cierre de la vela a+h / entrada) en sigmas de una vela, con signo de LARGO. L_res, C_res: 1 si toca antes +1,5 sigmas a
    favor que 1 sigma en contra (camino de 1 min), -1 si no, 0 si vence a las 12 velas; los dos en el mismo minuto = -1. L_pb, C_pb = bruto
    en pb (si el minuto abre mas alla del stop, sale a esa apertura). L_fund, C_fund = funding pagado en pb. L_mae, C_mae: peor momento
    dentro de las 12 velas, en sigmas. Falta de dato = NaN.
    """
    n = len(v["c"])
    u = {"p0": np.full(n, np.nan)}
    e = (np.arange(n) + 1) * m
    M = PLAZO * m
    p = np.full(n, np.nan)
    q = e < len(b["o"])
    p[q] = b["o"][e[q]]
    u["p0"] = p
    with np.errstate(all="ignore"):
        for h in PLAZOS:
            fut = np.r_[v["c"][h:], np.full(min(h, n), np.nan)][:n]
            u[f"r{h}"] = np.log(fut / p) / v["s"]
    for k in ("L_res", "C_res", "L_pb", "C_pb", "L_fund", "C_fund", "L_mae", "C_mae"):
        u[k] = np.full(n, np.nan)
    malos = np.r_[0, np.cumsum(~np.isfinite(b["c"]))]
    fund = b.get("fund", np.zeros(len(b["c"])))
    ac_f, sin_f = np.r_[0, np.cumsum(np.nan_to_num(fund))] * 1e4, np.r_[0, np.cumsum(~np.isfinite(fund))]
    val = np.flatnonzero(e + M <= len(b["c"]))
    val = val[np.isfinite(p[val]) & np.isfinite(v["s"][val])]
    val = val[malos[e[val] + M] - malos[e[val]] <= 0.05 * M]
    rel, paso = np.arange(M), max(1, trozo // M)
    for i in range(0, len(val), paso):
        g = val[i: i + paso]
        ix = e[g][:, None] + rel
        pp, s = p[g], v["s"][g]
        sube = np.nan_to_num(b["h"][ix] / pp[:, None] - 1, nan=-1)
        baja = np.nan_to_num(1 - b["l"][ix] / pp[:, None], nan=-1)
        c = b["c"][ix[:, ::-1]]
        ret = c[np.arange(len(g)), np.argmax(np.isfinite(c), 1)] / pp - 1
        u["L_mae"][g], u["C_mae"][g] = np.maximum(baja.max(1), 0) / s, np.maximum(sube.max(1), 0) / s

        def primero(x, nivel):
            t = x >= nivel[:, None]
            k = np.argmax(t, 1)
            return np.where(t[np.arange(len(t)), k], k, M)

        for nom, signo, tp, sl in (("L", 1, primero(sube, TP * s), primero(baja, SL * s)), ("C", -1, primero(baja, TP * s), primero(sube, SL * s))):
            gana, pierde = tp < sl, (sl <= tp) & (sl < M)
            sal = np.where(gana, tp, np.where(pierde, sl, M - 1))
            abre = signo * (b["o"][e[g] + sal] / pp - 1)
            stop = np.where(np.isfinite(abre), np.minimum(-SL * s, abre), -SL * s)
            u[nom + "_pb"][g] = np.where(gana, TP * s, np.where(pierde, stop, signo * ret)) * 1e4
            u[nom + "_res"][g] = np.where(gana, 1, np.where(pierde, -1, 0))
            z = np.minimum(e[g] + sal + 2, len(ac_f) - 1)  # pagos despues de entrar y hasta el final del minuto de salida
            f = signo * (ac_f[z] - ac_f[e[g] + 1])
            u[nom + "_fund"][g] = np.where(sin_f[z] == sin_f[e[g] + 1], f, np.nan)
    return pd.DataFrame(u)


def con_lado(u: pd.DataFrame, a: np.ndarray, lado: np.ndarray) -> pd.DataFrame:
    """El desenlace visto desde el lado que da la teoria (+1 largo tras spring, -1 corto tras upthrust)."""
    x = u.iloc[np.asarray(a)].reset_index(drop=True)
    lado = np.asarray(lado)
    d = pd.DataFrame({f"r{h}": lado * x[f"r{h}"] for h in PLAZOS})
    for k in ("res", "pb", "fund", "mae"):
        d[k] = np.where(lado > 0, x["L_" + k], x["C_" + k])
    d["tp"] = np.where(np.isfinite(d["res"]), d["res"] == 1, np.nan)
    d["neto"] = d["pb"] - d["fund"] - COSTE
    return d


def carrera(v: dict, a, p0, favor, contra, lado, tope: int = OTRO) -> pd.DataFrame:
    """Desde el cierre de a, ¿que toca antes el precio: el otro lado (`favor`) o el nivel que lo desmiente (`contra`)?

    gana = 1 (favor), 0 (contra, o los dos en la misma vela), NaN si faltan datos; en `tope` velas sin tocar ninguno, gana = 0 y resuelto = 0.
    valor = 1, 0 o, si vence, la posicion del precio entre los dos niveles (0..1): en un precio sin direccion su media es `justa`, que es la
    distancia al nivel en contra partida por la suma de las dos. t = velas hasta resolver; t_favor = velas hasta tocar el otro lado, pase lo
    que pase por el camino (NaN si no lo toca en `tope`).
    """
    a, lado = np.asarray(a, dtype=np.int64), np.asarray(lado)
    p0, favor, contra = (np.asarray(x, float) for x in (p0, favor, contra))
    n, nv = len(a), len(v["c"])
    with np.errstate(all="ignore"):
        da, db = np.abs(np.log(favor / p0)), np.abs(np.log(p0 / contra))
    out = {"gana": np.full(n, np.nan), "valor": np.full(n, np.nan), "justa": db / (da + db), "t": np.full(n, np.nan),
           "t_favor": np.full(n, np.nan), "resuelto": np.full(n, np.nan)}
    vivo = np.isfinite(p0) & (lado * (favor - p0) > 0) & (lado * (p0 - contra) > 0)
    completo = np.zeros(n, bool)
    completo[vivo] = a[vivo] + tope < nv
    ac = np.r_[0, np.cumsum(~v["ok"])]
    i = np.flatnonzero(completo)
    i = i[ac[a[i] + tope + 1] == ac[a[i] + 1]]  # ninguna vela mala en el camino
    for x in range(0, len(i), 50_000):
        g = i[x: x + 50_000]
        ix = a[g][:, None] + np.arange(1, tope + 1)
        hi, lo = v["h"][ix], v["l"][ix]
        L = lado[g][:, None] > 0
        fa = np.where(L, hi >= favor[g][:, None], lo <= favor[g][:, None])
        co = np.where(L, lo <= contra[g][:, None], hi >= contra[g][:, None])
        tf = np.where(fa.any(1), np.argmax(fa, 1), tope)
        tc = np.where(co.any(1), np.argmax(co, 1), tope)
        gana = tf < tc
        res = np.minimum(tf, tc) < tope
        pos = np.abs(np.log(v["c"][a[g] + tope] / contra[g])) / (da[g] + db[g])
        out["gana"][g], out["resuelto"][g] = gana, res
        out["valor"][g] = np.where(res, gana, np.clip(pos, 0, 1))
        out["t"][g] = np.where(res, np.minimum(tf, tc) + 1, np.nan)
        out["t_favor"][g] = np.where(tf < tope, tf + 1, np.nan)
    d = pd.DataFrame(out)
    d["exceso"] = d["valor"] - d["justa"]
    d["pb"] = 1e4 * (d["valor"] * (da + db) - db)  # bruto en pb si se sale en el primero que toque, o al vencer
    return d


# ------------------------------------------------------------------ tramos, bloques y celdas
def tramo_de(e: np.ndarray, m_h: int) -> np.ndarray:
    """Tramo del minuto de entrada, vacio si el horizonte cruza el final del tramo (purga)."""
    out = np.full(len(e), "", dtype=object)
    for nom, (a, z) in TRAMOS.items():
        out[(e >= a_minuto(a)) & (e + m_h <= a_minuto(z))] = nom
    return out


def bloque_de(e: np.ndarray, m: int) -> np.ndarray:
    """Bloque del remuestreo: mes natural en 1h y 4h, trimestre en 1d (siempre mas largo que el horizonte). Las tres monedas van juntas."""
    t = a_fecha(e)
    return t.year.to_numpy() * 4 + (t.month.to_numpy() - 1) // 3 if m >= 1440 else t.year.to_numpy() * 12 + t.month.to_numpy()


def celda_de(e: np.ndarray) -> np.ndarray:
    """Celda de la tasa base: trimestre x hora UTC x (fin de semana o no)."""
    t = a_fecha(e)
    trim = t.year.to_numpy() * 4 + (t.month.to_numpy() - 1) // 3
    return (trim * 24 + t.hour.to_numpy()) * 2 + (t.day_of_week.to_numpy() >= 5)


# ------------------------------------------------------------------ contrastes
_PESOS: dict[int, np.ndarray] = {}


def pesos(k: int) -> np.ndarray:
    if k not in _PESOS:
        _PESOS[k] = np.random.default_rng(SEMILLA).multinomial(k, [1 / k] * k, REPLICAS).astype(float)
    return _PESOS[k]


def _p(x: float, bs: np.ndarray) -> tuple[float, float, float]:
    bs = bs[np.isfinite(bs)]
    if len(bs) < REPLICAS / 2 or not np.isfinite(x):
        return np.nan, np.nan, np.nan
    lo, hi = np.quantile(bs, [0.025, 0.975])
    return lo, hi, (1 + (np.abs(bs - x) >= abs(x)).sum()) / (1 + len(bs))


def _medias(y, bloque, estrato, yc, bloque_c, estrato_c, todos) -> tuple[int, int, np.ndarray, float]:
    """n, n del control, [diferencia; sus replicas] y media del control, casando estrato a estrato."""
    y, yc = np.asarray(y, float), np.asarray(yc, float)
    a, c = np.isfinite(y), np.isfinite(yc)
    y, bloque, estrato = y[a], np.asarray(bloque)[a], np.asarray(estrato)[a]
    yc, bloque_c, estrato_c = yc[c], np.asarray(bloque_c)[c], np.asarray(estrato_c)[c]
    comunes = np.intersect1d(estrato, estrato_c)
    a, c = np.isin(estrato, comunes), np.isin(estrato_c, comunes)
    y, bloque, estrato, yc, bloque_c, estrato_c = y[a], bloque[a], estrato[a], yc[c], bloque_c[c], estrato_c[c]
    if len(y) == 0:
        return 0, 0, np.full(REPLICAS + 1, np.nan), np.nan
    k, q = len(todos), len(comunes)

    def tabla(z, bl, es):
        ij = np.searchsorted(todos, bl) * q + np.searchsorted(comunes, es)
        return np.bincount(ij, z, k * q).reshape(k, q), np.bincount(ij, minlength=k * q).reshape(k, q)

    sy, ny = tabla(y, bloque, estrato)
    sc, nc = tabla(yc, bloque_c, estrato_c)
    w = np.vstack([np.ones(k), pesos(k)])
    with np.errstate(all="ignore"):
        cn, mc = w @ ny, np.divide(w @ sc, w @ nc)
        falta = (cn > 0) & ~np.isfinite(mc)  # estrato con casos y sin control en esa replica: fuera de esa replica
        cn, mc = np.where(falta, 0, cn), np.where(np.isfinite(mc), mc, 0)
        tot = cn.sum(1)
        d = np.where(falta, 0, w @ sy).sum(1) / tot - (cn * mc).sum(1) / tot
    return len(y), len(yc), d, float(y.mean() - d[0])


def contra_estratos(y, bloque, estrato, yc, bloque_c, estrato_c, todos) -> dict:
    """Media de los casos menos la de su control, estrato a estrato (peso = casos), con los bloques remuestreados a la vez."""
    n, nc, d, control = _medias(y, bloque, estrato, yc, bloque_c, estrato_c, todos)
    lo, hi, p = _p(d[0], d[1:])
    return {"n": n, "nc": nc, "x": d[0], "li": lo, "ls": hi, "p": p, "control": control}


def diferencia(uno: tuple, otro: tuple, todos) -> dict:
    """(casos 1 - control 1) - (casos 2 - control 2), con las mismas replicas. Cada tupla: y, bloque, estrato, yc, bloque_c, estrato_c."""
    n1, _, a, _ = _medias(*uno, todos)
    n2, _, b, _ = _medias(*otro, todos)
    d = a - b
    lo, hi, p = _p(d[0], d[1:])
    return {"n": n1, "n2": n2, "x": d[0], "li": lo, "ls": hi, "p": p}


def media(y, bloque, todos) -> dict:
    """Media con IC 95 % por remuestreo de bloques."""
    y = np.asarray(y, float)
    ok = np.isfinite(y)
    y, i = y[ok], np.searchsorted(todos, np.asarray(bloque)[ok])
    if len(y) == 0:
        return {"n": 0, "x": np.nan, "li": np.nan, "ls": np.nan, "p": np.nan}
    k, w = len(todos), pesos(len(todos))
    with np.errstate(all="ignore"):
        bs = (w @ np.bincount(i, y, k)) / (w @ np.bincount(i, minlength=k))
    lo, hi, p = _p(y.mean(), bs)
    return {"n": len(y), "x": y.mean(), "li": lo, "ls": hi, "p": p}


def n_efectivo(e: np.ndarray, m_h: int) -> int:
    """Casos que no se pisan: en orden de hora, las monedas juntas, cuenta el que entra tras vencer el anterior."""
    libre, n = -1, 0
    for x in np.sort(np.asarray(e)):
        if x >= libre:
            n, libre = n + 1, x + m_h
    return n


def holm(p: np.ndarray) -> np.ndarray:
    """p ajustada de Holm; las NaN no cuentan como prueba."""
    p = np.asarray(p, float)
    out = np.full(len(p), np.nan)
    v = np.flatnonzero(np.isfinite(p))
    o = v[np.argsort(p[v], kind="stable")]
    ac = 0.0
    for r, i in enumerate(o):
        ac = max(ac, min(1.0, (len(o) - r) * p[i]))
        out[i] = ac
    return out
