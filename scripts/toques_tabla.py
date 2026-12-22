"""LA TABLA DE OBJETIVO ANTES QUE STOP (M2): hace config/volatilidad/toques-1.json, byte a byte, desde la cinta publica.

    <python con duckdb y numpy> scripts/toques_tabla.py --salida config/volatilidad/toques-1.json
    <python con duckdb y numpy> scripts/toques_tabla.py --comprueba     # la rehace y la compara con la del repo

Las velas de 1 min son las del perpetuo de Binance en /datos/derivados/v2; solo la lectura usa duckdb, y el calculo solo
numpy. La lee app/toques.py, que explica que es y que no es: aqui esta como se cuenta.

LA SIGMA es la `v2` de investigacion/2026-12-revision/scripts/m2.py: HAR del logaritmo de la varianza diaria (cuadrados de
retornos de 5 min), con ayer y las medias de 7 y 30 dias, reajustado cada mes con todo lo anterior menos 9 dias. A 3 y 9
dias suma las previsiones de cada dia; a 4 y 8 h y 1 dia es la de un dia por la raiz del tiempo. En cada entrada se usa la
ultima conocida, de menos de un dia antes. Aqui esta reescrita sin pandas; `contraste_m2` prueba que cuenta lo mismo.

UNA VENTANA empieza en la apertura de un minuto y dura el plazo. Las barreras son logaritmicas: entrada x exp(+-d sigma).
Gana la que se toca antes con el maximo y el minimo de cada minuto (tocar justo el precio cuenta); un minuto que toca las
dos cuenta como stop y se anota aparte. Queda fuera, y contada, la que no tiene sigma, cruza de un periodo a otro, le
falta el precio de algun minuto o pisa un dia con la cinta defectuosa (DIAS_MALOS).

LAS CUATRO FASES (00, 06, 12 y 18 UTC): en cada una las ventanas van seguidas, sin solape, y el dia de la varianza se corta
a esa hora. Se juntan todas: `n` son las ventanas de las cuatro y `n_efectivo` cuantas caben sin pisarse (en torno a
n / 4), que es prudente: cuatro relojes solapados dicen algo mas que uno, pero nunca cuatro veces mas. El margen del 95 %
no sale de ninguno de los dos: remuestrea MESES enteros con las cuatro fases dentro, con los pesos del estudio, asi que
las ventanas que se pisan entran o salen juntas. A 4 h las fases 00 y 12 (y 06 y 18) son las mismas ventanas con otra
sigma: suman en n y no en n_efectivo.

DESDE CUANDO: la sigma pide 30 dias seguidos completos y un ajuste con 365, y la cinta tiene huecos. Por eso la primera
ventana de «2020-2025» es de 2021 o 2022 segun la moneda: `primera` y `ultima` lo dicen en cada bloque.

LA REJILLA: 22 pasos de 0,1 a 4 sigmas, cada uno entre un 17 y un 25 % mas que el anterior. Crecen en proporcion porque la
frecuencia depende del cociente entre distancias: un paso fijo de 0,17 dejaria sin detalle los stops cortos. Lleva el 1 y
el 2 exactos, que son las celdas del estudio.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path

import numpy as np

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))
from app import toques as T  # noqa: E402

CINTA = Path("/datos/derivados/v2")
MONEDAS = ("BTC", "ETH", "SOL")
HORIZONTES = (4, 8, 24, 72, 216)
FASES = (0, 6, 12, 18)
PASOS = (0.1, 0.12, 0.14, 0.17, 0.2, 0.24, 0.28, 0.34, 0.4, 0.48, 0.57, 0.67, 0.8, 1.0, 1.2, 1.4, 1.7, 2.0, 2.4, 2.8, 3.4, 4.0)
ORIGEN = datetime(2020, 1, 1, tzinfo=UTC)        # el minuto 0 de las series
FIN = datetime(2026, 11, 13, tzinfo=UTC)         # sin incluirlo: la cinta se congelo ahi
PERIODOS = (
    {"id": "2020-2025", "desde": "2020-01-01", "hasta": "2025-06-30"},
    {"id": "2025-2026", "desde": "2025-07-01", "hasta": "2026-11-12"},
)
TRAMOS_M2 = (("A", "2020-01-01", "2023-12-31"), ("S", "2024-01-01", "2025-06-30"), ("G", "2025-07-01", "2026-11-12"))
# Dias con el volumen del perpetuo repetido, inflado, a 0 o a medias (AVISOS-CINTA-V2 y v_dias.tsv de tctxc). El precio de
# los repetidos es bueno y el de los vacios falta; una ventana que pise cualquiera de ellos queda fuera igual. Los ceros
# del interes abierto no cuentan aqui: esta tabla no lo lee. SOL antes del 2020-09-14 no cotizaba: la rejilla no empieza.
_VACIOS_2022 = ("2022-08-28", "2022-08-29", "2022-08-30", "2022-09-01", "2022-10-29", "2022-11-07", "2022-11-14")
DIAS_MALOS = {
    "BTC": ("2020-04-13", "2020-04-14", "2020-04-18", "2020-05-04", "2020-05-06", "2020-05-08", "2020-05-13", "2020-05-27",
            "2020-05-29", "2020-11-03", "2020-11-05", "2020-11-08", "2020-11-09", "2020-11-12", "2020-11-21", "2020-11-25",
            "2020-11-27", "2020-11-30", "2022-09-10", "2022-09-12", "2022-09-13", *_VACIOS_2022),
    "ETH": ("2022-09-06", "2022-09-11", "2022-09-12", "2022-09-13", *_VACIOS_2022),
    "SOL": ("2021-02-09", "2021-05-19", "2022-09-06", "2022-09-11", "2022-09-12", "2022-09-13", "2025-07-16", *_VACIOS_2022),
}
DIA = 1440
PURGA = 9                                        # dias entre el ajuste y la primera entrada, como en m2.py
BARRERA_FIJA = 0.02                              # la nota preregistrada: +-2 % x raiz(dias), en logaritmo
CASOS, SEMILLA_CASOS = 500, 20261222


def minuto(fecha: str) -> int:
    return int((datetime.fromisoformat(fecha).replace(tzinfo=UTC) - ORIGEN) / timedelta(minutes=1))


def texto(m: int) -> str:
    return (ORIGEN + timedelta(minutes=int(m))).strftime("%Y-%m-%dT%H:%MZ")


# ---------------------------------------------------------------- la cinta
def lee_cinta(raiz: Path, moneda: str, fin: datetime = FIN) -> dict:
    """{o, h, l, c}: un valor por minuto desde ORIGEN; NaN = sin precio. Solo velas completas y conocidas a su cierre."""
    import duckdb

    con = duckdb.connect(config={"threads": 4, "memory_limit": "6GB"})
    ruta = f"{raiz}/velas_1m/bolsa=binance/mercado=perpetuo/simbolo={moneda}/*/*.parquet"
    v = con.execute(f"""select (epoch(ts)::bigint - {int(ORIGEN.timestamp())}) // 60 m, apertura o, maximo h, minimo l, cierre c
                        from '{ruta}' where cobertura = 1 and conocido_ts = ts + interval '1 minute'
                        and epoch(ts) >= {int(ORIGEN.timestamp())} and epoch(ts) < {int(fin.timestamp())} order by 1""").fetchnumpy()
    return coloca(np.asarray(v["m"]), {k: np.ma.filled(np.ma.asarray(v[k], dtype=float), np.nan) for k in "ohlc"})


def coloca(m: np.ndarray, velas: dict) -> dict:
    """Cada vela en su minuto; donde no hay vela, NaN. Con minutos repetidos o en desorden no se escoge: se para."""
    if not len(m) or (np.diff(m) <= 0).any():
        raise ValueError("la cinta no trae velas, o las trae repetidas o en desorden")
    serie = {k: np.full(m[-1] + 1, np.nan) for k in velas}
    for k, x in velas.items():
        serie[k][m] = x
    return serie


# ---------------------------------------------------------------- la sigma (la v2 de m2.py)
def varianza_5m(c: np.ndarray) -> np.ndarray:
    """El cuadrado del retorno logaritmico de cada bloque de 5 min, contra el cierre del anterior."""
    x = c[4::5]
    r = np.full(len(x), np.nan)
    with np.errstate(invalid="ignore", divide="ignore"):
        r[1:] = np.log(x[1:] / x[:-1]) ** 2
    return r


def dias(rv: np.ndarray, fase: int) -> np.ndarray:
    """La varianza de cada dia que empieza a la hora `fase`; NaN si le falta algun bloque, y el ultimo si va a medias."""
    x = rv[fase * 12:]
    n = -(-len(x) // 288)
    x = np.concatenate([x, np.full(n * 288 - len(x), np.nan)]).reshape(n, 288)
    return x.sum(1)


def modelo(y: np.ndarray, fase: int) -> np.ndarray:
    """(dias, 3): la varianza prevista para 1, 3 y 9 dias al empezar cada dia, solo con los dias anteriores. NaN = sin ella."""
    with np.errstate(invalid="ignore", divide="ignore"):
        z = np.log(np.where(y > 0, y, np.nan))
    n = len(z)
    X = np.full((n, 4), np.nan)
    X[:, 0] = 1
    for j, k in enumerate((1, 7, 30), 1):
        for i in range(k, n):
            X[i, j] = z[i - k:i].mean()
    ok = np.isfinite(X).all(1)
    ajusta = ok & np.isfinite(z)
    sale = np.full((n, 3), np.nan)
    mes_ajuste, w = None, None
    for i in np.flatnonzero(ok):
        t = ORIGEN + timedelta(days=int(i), hours=fase)
        if mes_ajuste != (t.year, t.month):
            j = np.flatnonzero(ajusta[:max(0, i - PURGA + 1)])
            if len(j) < 365:
                continue
            w = np.linalg.lstsq(X[j], z[j], rcond=None)[0]
            mes_ajuste = (t.year, t.month)
        camino = list(z[i - 30:i])
        for _ in range(9):
            camino.append(w[0] + w[1] * camino[-1] + w[2] * sum(camino[-7:]) / 7 + w[3] * sum(camino[-30:]) / 30)
        f = np.exp(camino[-9:])
        sale[i] = f[0], f[:3].sum(), f.sum()
    return sale


def sigma_del_plazo(prevista: np.ndarray, h: int) -> np.ndarray:
    v = prevista[:, 0] * h / 24 if h <= 24 else prevista[:, {72: 1, 216: 2}[h]]
    return np.sqrt(v)


# ---------------------------------------------------------------- las ventanas
def primeros(fav: np.ndarray, barreras: np.ndarray) -> np.ndarray:
    """El primer minuto en que el recorrido llega a cada barrera (llegar justo cuenta); len(fav) si no llega."""
    return np.searchsorted(np.maximum.accumulate(fav), barreras, side="left")


def ventanas(cinta: dict, moneda: str, h: int, fase: int, prevista: np.ndarray, rv: np.ndarray, pasos: np.ndarray,
             fijas: np.ndarray) -> dict:
    """Todas las ventanas de una fase: inicio, sigma, si se puede usar y el minuto en que toca cada barrera arriba y abajo.
    `pasos` va en sigmas y `fijas` en logaritmo del precio. motivo: '' (se puede contar), 'sin_precio' o 'sin_sigma'."""
    o, hi, lo = cinta["o"], cinta["h"], cinta["l"]
    n = h * 60
    sigma = sigma_del_plazo(prevista, h)
    con_precio = np.flatnonzero(np.isfinite(o))
    inicios = np.arange(fase * 60, len(o) - n + 1, n)
    inicios = inicios[inicios >= con_precio[0]] if len(con_precio) else inicios[:0]
    d = len(pasos) + len(fijas)
    sube, baja = np.full((len(inicios), d), n, np.int32), np.full((len(inicios), d), n, np.int32)
    sg, motivo = np.full(len(inicios), np.nan), np.full(len(inicios), "", "<U10")
    cierre = np.full(len(inicios), np.nan)
    for k, i in enumerate(inicios):
        a, b = hi[i:i + n], lo[i:i + n]
        suma = rv[i // 5:(i + n) // 5].sum()
        if not (np.isfinite(a).all() and np.isfinite(b).all() and np.isfinite(suma) and suma > 0 and o[i] > 0):
            motivo[k] = "sin_precio"
            continue
        s = sigma[(i - fase * 60) // DIA]
        if not np.isfinite(s):
            motivo[k] = "sin_sigma"
            continue
        sg[k], cierre[k] = s, cinta["c"][i + n - 1] / o[i]
        barreras = np.concatenate([pasos * s, fijas])
        sube[k] = primeros(np.log(a / o[i]), barreras)
        baja[k] = primeros(-np.log(b / o[i]), barreras)
    malos = {minuto(x) // DIA for x in DIAS_MALOS[moneda]}
    pisa = np.array([any(x in malos for x in range(i // DIA, (i + n - 1) // DIA + 1)) for i in inicios], bool)
    return {"inicio": inicios, "sigma": sg, "cierre": cierre, "motivo": motivo, "sube": sube, "baja": baja, "defecto": pisa,
            "fase": np.full(len(inicios), fase)}


def junta(partes: list[dict]) -> dict:
    v = {k: np.concatenate([p[k] for p in partes]) for k in partes[0]}
    orden = np.lexsort((v["fase"], v["inicio"]))
    return {k: x[orden] for k, x in v.items()}


def elige(v: dict, h: int, desde: str, hasta: str, con_defectos: bool = False) -> tuple[np.ndarray, dict]:
    """Las ventanas de un periodo que cuentan, y cuantas quedan fuera por cada motivo (el primero que se cumple)."""
    a, b = minuto(desde), minuto(hasta) + DIA
    dentro = (v["inicio"] >= a) & (v["inicio"] < b)
    cruza = dentro & (v["inicio"] + h * 60 > b)
    resto = dentro & ~cruza
    precio = resto & (v["motivo"] == "sin_precio")
    malo = resto & ~precio & v["defecto"] & (not con_defectos)
    sigma = resto & ~precio & ~malo & (v["motivo"] == "sin_sigma")
    vale = resto & ~precio & ~malo & ~sigma
    return vale, {"ventanas": int(dentro.sum()), "cruza_el_periodo": int(cruza.sum()), "sin_precio": int(precio.sum()),
                  "dia_defectuoso": int(malo.sum()), "sin_sigma": int(sigma.sum())}


def resultado(v: dict, vale: np.ndarray, lado: str, i, j) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """(objetivo antes, stop antes o a la vez, a la vez) por ventana; `i` y `j` eligen las barreras de objetivo y stop."""
    fav, adv = (v["sube"], v["baja"]) if lado == "largo" else (v["baja"], v["sube"])
    return compara(fav[vale][:, i], adv[vale][:, j], v["fin"])


def compara(t: np.ndarray, u: np.ndarray, fin: int) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    return t < u, (u <= t) & (u < fin), (t == u) & (u < fin)


# ---------------------------------------------------------------- los margenes
def pesos(k: int) -> np.ndarray:
    """Los de base.py del estudio: 10.000 remuestreos de k meses, semilla 32052."""
    return np.random.default_rng(32052).multinomial(k, [1 / k] * k, 10000).astype(float)


def meses(inicios: np.ndarray) -> np.ndarray:
    t = np.datetime64(ORIGEN.replace(tzinfo=None), "m") + inicios.astype("timedelta64[m]")
    return t.astype("datetime64[M]").astype(int)


def margenes(suma: np.ndarray, n: np.ndarray, w: np.ndarray) -> np.ndarray:
    """(2, celdas): el 95 % de la media, suma/n, remuestreando meses (una fila por mes)."""
    return np.quantile((w @ suma) / (w @ n), [.025, .975], axis=0)


def por_mes(x: np.ndarray, m: np.ndarray) -> np.ndarray:
    """(meses, celdas): las cuentas de cada mes, con las ventanas ya en orden de fecha."""
    return np.add.reduceat(x.astype(float), np.flatnonzero(np.r_[True, m[1:] != m[:-1]]), axis=0)


def saldos(v: dict, vale: np.ndarray, lado: str, d_obj: np.ndarray, d_stop: np.ndarray, tp: np.ndarray, sl: np.ndarray) -> np.ndarray:
    """El resultado simple de cada ventana -el objetivo, el stop, o el cierre del plazo si no toca- entre objetivo + stop."""
    s, signo = v["sigma"][vale][:, None], T.LADOS[lado]
    gana, pierde = np.abs(np.expm1(signo * d_obj * s)), np.abs(np.expm1(-signo * d_stop * s))
    return np.where(tp, gana, np.where(sl, -pierde, signo * (v["cierre"][vale][:, None] - 1))) / (gana + pierde)


def cuenta(v: dict, vale: np.ndarray, lado: str, i: np.ndarray, j: np.ndarray, pasos: np.ndarray | None = None) -> np.ndarray:
    """(celdas, columnas) en el orden de app/toques.py COLUMNAS, para los pares de barreras (i[k], j[k]). Sin `pasos` (las
    distancias en sigmas de esas barreras), solo las cuentas; el resto queda NaN."""
    tp, sl, ms = resultado(v, vale, lado, i, j)
    sale = np.full((len(i), len(T.COLUMNAS)), np.nan)
    sale[:, 0], sale[:, 1], sale[:, 2] = tp.sum(0), sl.sum(0), ms.sum(0)
    if pasos is not None and len(tp):
        m = meses(v["inicio"][vale])
        a, b = por_mes(tp, m), por_mes(sl, m)
        n = por_mes(np.ones((len(m), 1)), m)
        w = pesos(len(n))
        r = saldos(v, vale, lado, pasos[i], pasos[j], tp, sl)
        sale[:, 9] = r.mean(0)
        for k, x in ((3, a), (5, b), (7, n - a - b), (10, por_mes(r, m))):
            sale[:, k:k + 2] = margenes(x, n, w).T
    return sale


# ---------------------------------------------------------------- la tabla
def en_entero(fila: np.ndarray) -> list:
    return [int(x) for x in fila[:3]] + [round(float(x) * 1e4) for x in fila[3:]]


def bloque(v: dict, moneda: str, lado: str, h: int, periodo: dict) -> dict:
    vale, fuera = elige(v, h, periodo["desde"], periodo["hasta"])
    k = len(PASOS)
    i, j = (x.ravel() for x in np.meshgrid(np.arange(k), np.arange(k), indexing="ij"))
    c = cuenta(v, vale, lado, i, j, np.array(PASOS))
    inicio, sg = v["inicio"][vale], v["sigma"][vale]
    return {"moneda": moneda, "lado": lado, "horizonte_h": h, "periodo": periodo["id"], "n": int(vale.sum()),
            "n_efectivo": T.sin_solape(inicio.tolist(), h * 60), "meses": len(np.unique(meses(inicio))),
            "primera": texto(inicio[0]), "ultima": texto(inicio[-1]), "fuera": fuera,
            "sigma_min": float(f"{sg.min():.6g}"), "sigma_max": float(f"{sg.max():.6g}"),
            "celdas": [[en_entero(c[a * k + b]) for b in range(k)] for a in range(k)]}


def casos_al_azar() -> list[dict]:
    """500 posiciones al azar (moneda, lado, plazo y dos distancias, uniformes en logaritmo) para medir la regla."""
    g = np.random.default_rng(SEMILLA_CASOS)
    lo, hi = math.log(PASOS[0]), math.log(PASOS[-1])
    return [{"moneda": MONEDAS[g.integers(3)], "lado": ("largo", "corto")[g.integers(2)], "h": HORIZONTES[g.integers(len(HORIZONTES))],
             "objetivo": math.exp(g.uniform(lo, hi)), "stop": math.exp(g.uniform(lo, hi))} for _ in range(CASOS)]


def mas_cercana(d: float) -> list[tuple[int, float]]:
    return [(int(np.argmin([abs(math.log(d / p)) for p in PASOS])), 1.0)]


def error_regla(casos: list[dict], exactos: dict, bloques: dict) -> dict:
    """Por plazo y en total, lo que se aparta cada regla del recuento exacto en puntos porcentuales: mediana, p95 y maximo
    de las tres frecuencias y, en la regla usada, de los extremos del margen y del saldo, con los dos periodos."""
    filas = []
    for k, c in enumerate(casos):
        for p in PERIODOS:
            b, exacto = bloques[c["moneda"], c["lado"], c["h"], p["id"]], exactos[k, p["id"]]
            verdad = np.array([exacto[0], exacto[1], b["n"] - exacto[0] - exacto[1]]) / b["n"]
            for regla, eje in (("reparto", lambda d: T.vecinos(d, list(PASOS))), ("cercana", mas_cercana)):
                usa = [(x * y, b["celdas"][i][j]) for i, x in eje(c["objetivo"]) for j, y in eje(c["stop"])]
                f = T._mezcla(usa, b["n"])
                e = [abs(f[s]["valor"] - verdad[q]) for q, s in enumerate(T.SALIDAS)]
                m = [abs(f[s]["ic95"][z] - exacto[3 + 2 * q + z]) for q, s in enumerate(T.SALIDAS) if f[s]["ic95"] for z in (0, 1)]
                q = abs(sum(p * cel[9] for p, cel in usa) / 1e4 - exacto[9])
                filas.append((c["h"], regla, e, m, [q]))
    def resume(x: list) -> dict:
        x = 100 * np.array(x)
        return {"mediana": round(float(np.median(x)), 2), "p95": round(float(np.quantile(x, .95)), 2), "maximo": round(float(x.max()), 2)}
    sale = {}
    for h in (*HORIZONTES, None):
        suyas = [f for f in filas if h in (None, f[0])]
        sale[str(h) if h else "todos"] = {
            "unidad": "puntos porcentuales", "casos": len({k for k, c in enumerate(casos) if h in (None, c["h"])}),
            **resume([x for f in suyas if f[1] == "reparto" for x in f[2]]),
            "margen": resume([x for f in suyas if f[1] == "reparto" for x in f[3]]),
            "diferencia_con_el_empate": resume([x for f in suyas if f[1] == "reparto" for x in f[4]]),
            "si_fuera_la_celda_mas_cercana": resume([x for f in suyas if f[1] == "cercana" for x in f[2]])}
    return sale


def contraste_m2(partes: dict, moneda: str) -> list[list]:
    """Las celdas 1:1 y 2:1 fase a fase, en los tramos de m2.py y sin quitar los dias defectuosos, como el estudio."""
    uno, dos, filas = PASOS.index(1.0), PASOS.index(2.0), []
    for h in HORIZONTES[1:]:
        for fase in FASES:
            v = partes[h, fase]
            for tramo, desde, hasta in TRAMOS_M2:
                vale, _ = elige(v, h, desde, hasta, con_defectos=True)
                for lado in T.LADOS:
                    c = cuenta(v, vale, lado, np.array([uno, dos]), np.array([uno, uno]))
                    filas += [[moneda, h, fase, tramo, lado, r, int(vale.sum()), *(int(x) for x in c[r - 1, :3])] for r in (1, 2)]
    return filas


def construye(cintas: dict, huellas: dict, fuente: str, avisa=lambda *_: None) -> dict:
    casos = casos_al_azar()
    bloques, exactos, contraste, fijas = {}, {}, [], []
    for moneda, cinta in cintas.items():
        rv = varianza_5m(cinta["c"])
        prevista = {f: modelo(dias(rv, f), f) for f in FASES}
        partes = {}
        for h in HORIZONTES:
            suyos = [k for k, c in enumerate(casos) if (c["moneda"], c["h"]) == (moneda, h)]
            pasos = np.array([*PASOS, *(casos[k][x] for k in suyos for x in ("objetivo", "stop"))])
            fija = BARRERA_FIJA * math.sqrt(h / 24)
            for f in FASES:
                partes[h, f] = ventanas(cinta, moneda, h, f, prevista[f], rv, pasos, np.array([fija, 2 * fija])) | {"fin": h * 60}
            v = junta([{k: x for k, x in partes[h, f].items() if k != "fin"} for f in FASES]) | {"fin": h * 60}
            for p in PERIODOS:
                vale, _ = elige(v, h, p["desde"], p["hasta"])
                for lado in T.LADOS:
                    bloques[moneda, lado, h, p["id"]] = bloque(v, moneda, lado, h, p)
                    q = len(pasos)
                    c = cuenta(v, vale, lado, np.array([q, q + 1]), np.array([q, q]))
                    fijas += [[moneda, lado, h, r, p["id"], int(vale.sum()), int(c[r - 1, 0]), int(c[r - 1, 1])] for r in (1, 2)]
                for z, k in enumerate(suyos):
                    i = len(PASOS) + 2 * z
                    exactos[k, p["id"]] = cuenta(v, vale, casos[k]["lado"], np.array([i]), np.array([i + 1]), pasos)[0]
            avisa(moneda, h)
        contraste += contraste_m2(partes, moneda)
    completa = set(cintas) == set(MONEDAS)
    return {
        "version": "toques-1", "estado": T.ESTADO, "hecha_por": "scripts/toques_tabla.py",
        "fuente": {"texto": fuente, "hasta": texto(max(len(c["o"]) for c in cintas.values())), "huellas": huellas},
        "sigma": {"version": "m2.py v2", "texto": "HAR diario del logaritmo de la varianza de 5 min; a 3 y 9 dias, suma de las previsiones"},
        "monedas": list(cintas), "horizontes_h": list(HORIZONTES), "fases_utc": list(FASES),
        "rejilla_sigma": list(PASOS), "columnas": list(T.COLUMNAS), "periodos": list(PERIODOS),
        "dias_malos": {m: sorted(DIAS_MALOS[m]) for m in cintas},
        "error_regla": error_regla(casos, exactos, bloques) if completa else None,
        "sin_sigma": {"texto": "barreras fijas de 2 % x raiz(dias) en logaritmo, stop a 1 y objetivo a `ratio`: la referencia de puntua()",
                      "columnas": ["moneda", "lado", "horizonte_h", "ratio", "periodo", "n", "objetivo", "stop"], "filas": fijas},
        "contraste_m2": {"texto": "celdas 1:1 y 2:1 por fase y tramo, sin quitar dias defectuosos: tienen que ser las de M2.tsv (sigma suma)",
                         "columnas": ["moneda", "horizonte_h", "fase", "tramo", "lado", "ratio", "n", "objetivo", "stop", "mismo_minuto"],
                         "filas": contraste},
        "bloques": list(bloques.values()),
    }


def escribe(tabla: dict) -> str:
    """JSON con una linea por fila de celdas: siempre el mismo texto para los mismos datos."""
    def j(x) -> str:
        return json.dumps(x, ensure_ascii=False, separators=(",", ":"))
    lineas = ["{"]
    for k, x in tabla.items():
        if k == "bloques":
            continue
        if isinstance(x, dict) and "filas" in x:
            resto = j({a: b for a, b in x.items() if a != "filas"})[:-1]
            lineas += [f'{j(k)}:{resto},"filas":[', ",\n".join(j(f) for f in x["filas"]), "]},"]
        else:
            lineas.append(f"{j(k)}:{j(x)},")
    lineas.append('"bloques":[')
    trozos = []
    for b in tabla["bloques"]:
        cabeza = j({a: x for a, x in b.items() if a != "celdas"})[:-1]
        trozos.append(f'{cabeza},"celdas":[\n' + ",\n".join(j(f) for f in b["celdas"]) + "\n]}")
    return "\n".join([*lineas, ",\n".join(trozos), "]}"]) + "\n"


# ---------------------------------------------------------------- la nota con ventanas nuevas (no se ha corrido)
def casos_nuevos(cinta: dict, moneda: str, tabla: dict, desde: datetime) -> list[dict]:
    """Los casos de app.toques.puntua: fase 00, barreras fijas de 2 % x raiz(dias), a 1:1 y sin dias malos. La tabla
    pronostica con la sigma de cada entrada; la referencia, con lo que paso con esas mismas barreras sin mirar la sigma."""
    rv, casos = varianza_5m(cinta["c"]), []
    prevista = modelo(dias(rv, 0), 0)
    refs = {}
    for m, lado, h, ratio, _, n, tp, sl in tabla["sin_sigma"]["filas"]:
        if (m, ratio) == (moneda, 1):
            a = refs.setdefault((lado, h), [0, 0, 0])
            refs[lado, h] = [a[0] + n, a[1] + tp, a[2] + sl]
    for h in HORIZONTES:
        fija = BARRERA_FIJA * math.sqrt(h / 24)
        v = ventanas(cinta, moneda, h, 0, prevista, rv, np.array([]), np.array([fija]))
        for k, i in enumerate(v["inicio"]):
            t = ORIGEN + timedelta(minutes=int(i))
            if t < desde or v["motivo"][k] == "sin_precio" or v["defecto"][k]:
                continue
            for lado, signo in T.LADOS.items():
                s = v["sigma"][k]
                sigma = {"valor": float(s), "horizonte_h": h, "version": tabla["sigma"]["version"],
                         "hora": t.replace(hour=0)} if np.isfinite(s) else None
                r = T.mide(moneda, lado, 1.0, math.exp(signo * fija), math.exp(-signo * fija), h, sigma, t, tabla=tabla)
                n, tp, sl = refs[lado, h]
                f, a = (v["sube"][k, 0], v["baja"][k, 0]) if lado == "largo" else (v["baja"][k, 0], v["sube"][k, 0])
                gana, pierde, _ = compara(f, a, h * 60)
                casos.append({"moneda": moneda, "lado": lado, "horizonte_h": h, "entrada_ts": t,
                              "conocido_ts": t + timedelta(hours=h), "tabla": T.unida(r),
                              "referencia": {"objetivo": tp / n, "stop": sl / n, "ninguno": 1 - (tp + sl) / n},
                              "salio": None if sigma is None else "objetivo" if gana else "stop" if pierde else "ninguno"})
    return casos


def main(argv: list[str] | None = None, ahora: datetime | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--cinta", type=Path, default=CINTA)
    p.add_argument("--salida", type=Path)
    p.add_argument("--comprueba", action="store_true", help="rehace la tabla y la compara con la del repo")
    p.add_argument("--puntua", action="store_true", help="la nota preregistrada; se niega antes de su fecha")
    a = p.parse_args(argv)
    if a.puntua:
        ahora = ahora or datetime.now(UTC)
        if ahora < T.CALIBRA_HASTA:
            print(f"NO MEDIDO: la nota se lee una sola vez, desde el {T.CALIBRA_HASTA:%Y-%m-%d}")
            return 2
        tabla = T.carga()
        casos = [c for m in MONEDAS for c in casos_nuevos(lee_cinta(a.cinta, m, T.CALIBRA_HASTA), m, tabla, T.CALIBRA_DESDE)]
        print(json.dumps(T.puntua(casos, ahora), ensure_ascii=False, indent=1))
        return 0
    cintas = {m: lee_cinta(a.cinta, m) for m in MONEDAS}
    huellas = {m: hashlib.sha256(b"".join(c[k].tobytes() for k in "ohlc")).hexdigest() for m, c in cintas.items()}
    sale = escribe(construye(cintas, huellas, "perpetuo USDT de Binance, velas de 1 min de la cinta pública (derivados v2)",
                             lambda *x: print(*x, file=sys.stderr, flush=True)))
    T.prepara(json.loads(sale))
    if a.salida:
        a.salida.parent.mkdir(parents=True, exist_ok=True)
        a.salida.write_text(sale, encoding="utf-8")
    if a.comprueba:
        igual = T.RUTA.read_text(encoding="utf-8") == sale
        print("IGUAL byte a byte" if igual else "DISTINTA de la del repo")
        return 0 if igual else 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
