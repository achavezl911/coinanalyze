"""LO QUE CUBRE EL MARGEN de la tabla de objetivo antes que stop, y LO QUE DISTINGUE SU NOTA, medidos con un paseo sin deriva.

    <python con duckdb y numpy> scripts/toques_simula.py --cobertura --paseo dura --historias 900 --carpeta <dir> [--procesos 4]
    <python con duckdb y numpy> scripts/toques_simula.py --cobertura --paseo exacto --historias 600 --carpeta <dir>
    <python con duckdb y numpy> scripts/toques_simula.py --potencia --historias 300 --carpeta <dir>   # despues de la primera

DOS PASEOS, los dos con la volatilidad de la cinta y sin ninguna direccion. En los dos la varianza del dia se reparte con el perfil
horario de un dia de verdad sorteado (el cuadrado de sus retornos de 5 min, alisado a una hora) y se anda minuto a minuto con el
maximo y el minimo de un puente browniano. Las ventanas y las cuentas las hace scripts/toques_tabla.py, las mismas funciones que
la tabla. Se diferencian en como cambia la varianza, de un dia a otro y dentro del dia, y en lo que sabe quien la pronostica:

  «exacto»  recorre el HAR ajustado a la moneda con sus residuos sorteados, y la sigma se pronostica con esa misma ley: sus
            errores nacen y mueren cada dia. La cinta no es asi: olvida demasiado pronto.
  «dura»    el logaritmo de la varianza es la suma de una parte lenta (vida media de 180 dias), una rapida (3 dias) y ruido, con
            colas de t(4), y el patron de cada dia de la semana. Los perfiles horarios de cada 365 dias salen de un mismo ano de
            verdad, porque a 4 y 8 horas tambien cambia de un ano a otro cuando se mueve el dia. La sigma se pronostica como la de la
            tabla, con un HAR reajustado cada mes a lo que esa historia lleva visto: se equivoca durante meses, como la de verdad.
            Las vidas y las partes se eligieron para dar la memoria de la cinta. Correlacion del logaritmo de la varianza a
            1 / 10 / 30 / 60 / 90 dias, media de las tres monedas: cinta 0,77 / 0,47 / 0,38 / 0,30 / 0,26; paseo 0,76 / 0,49 /
            0,40 / 0,35 / 0,29. Varianza de las medias de cada ano: cinta 0,26 a 0,29; paseo 0,27 a 0,28.

LA COBERTURA: 51 meses por historia, y dentro un tramo por cada numero de meses que tiene algun bloque de la tabla a ese plazo
(MESES_TABLA): lo que cubre un margen se dice con sus meses, no con otros parecidos. Si la tabla sale con otros, cae
tests/test_toques.py y hay que medir de nuevo. La verdad de cada celda es la media de todas las historias de su moneda. Se guarda, por
celda, la cuenta y el margen sin ensanchar, y se resume segun CASOS_MINIMOS de app/toques.py: es COBERTURA, la menor de los dos paseos.
El factor fijo (EXTRA de toques_tabla.py) se fijo antes, con historias de 45 y de 16 meses, y no se ha movido.

LA POTENCIA: cinco anos de las tres monedas a la vez, con los choques correlados como en la cinta, puntuados con
scripts/toques_nota.py en su primera fecha posible: una tabla buena (las frecuencias del propio paseo) y la misma equivocada en 5 puntos
de cuatro maneras (TORCIDAS). La sigma, con los pesos congelados de los anos de antes, como la que se sirve. Lo que dio en cada paseo va
en POTENCIA.

No decide nada ni lee precios posteriores al 2026-11-12.
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import toques_nota as N  # noqa: E402
import toques_tabla as G  # noqa: E402

T = G.T
SEMILLA = 20261224
ERROR_PLANTADO = 0.05                            # lo que se tuerce una tabla mala: 5 puntos
# De cuantas maneras: del stop al objetivo en los largos y al reves en los cortos, en las tres monedas o solo en SOL; del stop al objetivo en
# los dos lados; y de los otros dos, por mitades, a «ninguno»
TORCIDAS = ("opuesta", "solo_sol", "igual", "ninguno")
PASO_EXTRA, CUBRE_MINIMO = .05, 94               # el factor fijo: de cuanto en cuanto, y a que cobertura tiene que llegar, en %
MESES_NOTA = 60                                  # del 2027-01-01 al limite de la nota
ENTRADA = 31                                     # el primer dia con ventanas: 1 de febrero, con 30 dias detras
# Los meses de los bloques de la tabla, por plazo: BTC, ETH y SOL en 2020-2025, y los tres en 2025-2026
MESES_TABLA = {4: (51, 49, 40, 17), 8: (51, 49, 40, 17), 24: (50, 48, 39, 17), 72: (50, 48, 39, 17), 216: (49, 47, 38, 16)}
MESES_LARGO = max(x[0] for x in MESES_TABLA.values())
REMUESTREOS = 2000                               # en vez de 10.000: el extremo baila 0,06 desviaciones, nada que se note
CELDAS_I = (*range(0, len(G.PASOS), 2), len(G.PASOS) - 1)       # una de cada dos celdas de la rejilla
CELDAS_J = tuple(range(0, len(G.PASOS_STOP), 2))
# El paseo cuyos errores duran: el logaritmo de la varianza diaria es la suma de una parte lenta, una rapida y ruido, los tres
# con colas de t(4), mas el patron de cada dia de la semana. Vida media en dias y parte de la varianza; el ruido, el resto
VIDA_LENTA, PARTE_LENTA = 180, .55
VIDA_RAPIDA, PARTE_RAPIDA = 3, .32
COLA = 4
EPOCA = 365                                      # dias que dura un reparto horario: los de un ano salen de un ano de verdad, sorteado
PREVIOS, PREVIOS_NOTA = 378, 2002                # dias de antes, semanas enteras: el primer ajuste tiene 365 filas, y el de la nota, mas de cinco anos
PASEOS = {"exacto": ("c", "p"), "dura": ("d", "q")}             # como empiezan los ficheros de historias y de porvenires


# ---------------------------------------------------------------- el paseo
def ley(c: np.ndarray) -> dict:
    """Lo que el paseo copia de una moneda: el HAR, sus residuos por dia y el perfil de 5 min de cada dia completo."""
    rv = G.varianza_5m(c)
    y = G.dias(rv, 0)
    z, X = G.regresores(y)
    ok = np.isfinite(X).all(1) & np.isfinite(z)
    w = np.linalg.lstsq(X[ok], z[ok], rcond=None)[0]
    dias = np.flatnonzero(ok)
    r = np.pad(rv[:len(rv) // 288 * 288].reshape(-1, 288)[dias], ((0, 0), (6, 6)), mode="edge")
    alisado = np.stack([r[:, k:k + 288] for k in range(13)]).mean(0)
    z[~np.isfinite(z)] = np.nan
    hoy = np.arange(len(z)) % 7
    semana = np.array([np.nanmean(z[hoy == k]) for k in range(7)]) - np.nanmean(z)
    return {"w": w, "residuo": z[ok] - X[ok] @ w, "perfil": alisado / alisado.sum(1, keepdims=True), "dia": dias, "media": z[ok].mean(),
            "semana": semana, "logs": z - semana[hoy], "desvio": float(np.nanstd(z - semana[hoy]))}


def pasea(leyes: list[dict], n_dias: int, g: np.random.Generator, raiz: np.ndarray) -> list[dict]:
    """Una cinta de n_dias por ley, con los mismos dias sorteados para todas y los retornos correlados por `raiz` (Cholesky)."""
    comunes = np.array(sorted(set.intersection(*(set(x["dia"].tolist()) for x in leyes))))
    previos = 200                                                        # para olvidar el arranque
    sorteo = g.integers(len(comunes), size=previos + n_dias)
    choque = raiz @ g.standard_normal((len(leyes), n_dias * G.DIA))
    cintas = []
    for x, e in zip(leyes, choque, strict=True):
        en = np.searchsorted(x["dia"], comunes)[sorteo]
        z = [x["media"]] * 30
        for k in en:
            z.append(x["w"] @ (1, z[-1], sum(z[-7:]) / 7, sum(z[-30:]) / 30) + x["residuo"][k])
        cintas.append(minutos(np.exp(np.array(z[30 + previos:]))[:, None] * x["perfil"][en[previos:]], e, g))
    return cintas


def minutos(v: np.ndarray, e: np.ndarray, g: np.random.Generator) -> dict:
    """La cinta de 1 min con esa varianza cada 5 min (dias, 288) y esos choques, y los extremos de un puente browniano."""
    s = np.sqrt(np.repeat(v.ravel() / 5, 5))
    r = s * e
    cierra = np.cumsum(r)
    abre = np.r_[0.0, cierra[:-1]]
    arriba, abajo = (np.sqrt(r * r - 2 * s * s * np.log(1 - g.random(len(r)))) for _ in range(2))
    return {"o": np.exp(abre), "h": np.exp(abre + (r + arriba) / 2), "l": np.exp(abre + (r - abajo) / 2), "c": np.exp(cierra)}


def logs_que_duran(leyes: list[dict], n: int, g: np.random.Generator, raiz: np.ndarray) -> np.ndarray:
    """(monedas, n): el logaritmo de la varianza de cada dia del paseo cuyos errores duran. `raiz`, la de sus correlaciones."""
    previos = 8 * VIDA_LENTA                                             # para olvidar el arranque
    def choques() -> np.ndarray:                                         # t(4) de varianza 1, con la cola comun a las monedas
        return raiz @ g.standard_normal((len(leyes), previos + n)) / np.sqrt(g.chisquare(COLA, previos + n) / (COLA - 2))
    y = np.sqrt(1 - PARTE_LENTA - PARTE_RAPIDA) * choques()
    for vida, parte in ((VIDA_LENTA, PARTE_LENTA), (VIDA_RAPIDA, PARTE_RAPIDA)):
        a, x = .5 ** (1 / vida), np.zeros(len(leyes))
        e = math.sqrt((1 - a * a) * parte) * choques()
        for k in range(previos + n):
            x = a * x + e[:, k]
            y[:, k] += x
    return np.stack([x["media"] + x["semana"][np.arange(n) % 7] + x["desvio"] * z for x, z in zip(leyes, y[:, previos:], strict=True)])


def pasea_dura(leyes: list[dict], n_dias: int, g: np.random.Generator, raiz: np.ndarray, raiz_logs: np.ndarray, previos: int) -> list[tuple]:
    """Por ley, (cinta de n_dias, la varianza de 5 min de los `previos` dias de antes): lo que hace falta para ajustar la sigma."""
    z = logs_que_duran(leyes, previos + n_dias, g, raiz_logs)
    comunes = np.array(sorted(set.intersection(*(set(x["dia"].tolist()) for x in leyes))))
    epoca = g.integers(len(comunes) - EPOCA + 1, size=(previos + n_dias) // EPOCA + 2)       # donde empieza cada ano de verdad
    desfase = g.integers(EPOCA)                                          # y a que altura de uno empieza la historia
    sorteo = epoca[(np.arange(previos + n_dias) + desfase) // EPOCA] + g.integers(EPOCA, size=previos + n_dias)
    choque = raiz @ g.standard_normal((len(leyes), n_dias * G.DIA))
    sale = []
    for x, y, e in zip(leyes, z, choque, strict=True):
        v = np.exp(y)[:, None] * x["perfil"][np.searchsorted(x["dia"], comunes)[sorteo]]
        antes = (v[:previos] * g.standard_normal((previos, 288)) ** 2).ravel()
        sale.append((minutos(v[previos:], e, g), antes))
    return sale


def prevista(c: np.ndarray, fase: int, w: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """La varianza prevista de cada dia con los pesos de la ley, y la de 5 min que pide G.ventanas."""
    rv = G.varianza_5m(c)
    z, X = G.regresores(G.dias(rv, fase))
    sale = np.full((len(z), 3), np.nan)
    for i in np.flatnonzero(np.isfinite(X).all(1)):
        sale[i] = G.camino(z[i - 30:i], w)
    return sale, rv


def prevista_ajustada(c: np.ndarray, antes: np.ndarray, fase: int, congelada: bool = False) -> tuple[np.ndarray, np.ndarray]:
    """Como prevista(), con los pesos que la historia lleva vistos: reajustados cada mes, como la tabla, o `congelada`, con los de los
    dias de antes y nada mas, como la sigma que se sirve en la nota."""
    rv, n = G.varianza_5m(c), len(antes) // 288
    y = G.dias(np.concatenate([antes, antes[-1:], rv[1:]]), fase)       # el primer retorno de la cinta no tiene anterior
    if not congelada:
        return G.modelo(y, fase)[n:], rv
    z, X = G.regresores(y)
    ok = np.isfinite(X[:n]).all(1) & np.isfinite(z[:n])
    w = np.linalg.lstsq(X[:n][ok], z[:n][ok], rcond=None)[0]
    return np.array([G.camino(z[i - 30:i], w) if i >= 30 and np.isfinite(X[i]).all() else (np.nan,) * 3 for i in range(n, len(z))]), rv


def dia_del_mes(meses: int) -> int:
    """El dia, desde ORIGEN, en que empieza el mes que va `meses` despues del 1 de febrero de 2020."""
    return int((np.datetime64("2020-02", "M") + np.timedelta64(meses, "M")).astype("datetime64[D]").astype(int) - np.datetime64("2020-01-01").astype(int))


# ---------------------------------------------------------------- la cobertura
def tramos(h: int) -> list[tuple[int, int, int]]:
    """(meses, desde, hasta) de cada tramo de una historia a ese plazo. Los largos, desde el principio y el mayor el primero; el corto, dos
    veces, al final: en la cinta lleva anos detras."""
    *largos, corto = MESES_TABLA[h]
    return [(m, 0, m) for m in largos] + [(corto, MESES_LARGO - k * corto, MESES_LARGO - (k - 1) * corto) for k in (2, 1)]


def una_historia(arg: tuple) -> str:
    carpeta, k, x, moneda, paseo = arg
    sale = Path(carpeta) / f"{PASEOS[paseo][0]}{k:04d}.npz"
    if sale.exists():
        return sale.name
    dura = paseo == "dura"
    g = np.random.default_rng([SEMILLA, 3 if dura else 1, k])
    if dura:
        cinta, antes = pasea_dura([x], dia_del_mes(MESES_LARGO), g, np.eye(1), np.eye(1), PREVIOS)[0]
        previstas = {f: prevista_ajustada(cinta["c"], antes, f) for f in G.FASES}
    else:
        cinta = pasea([x], dia_del_mes(MESES_LARGO), g, np.eye(1))[0]
        previstas = {f: prevista(cinta["c"], f, x["w"]) for f in G.FASES}
    ii, jj = (a.ravel() for a in np.meshgrid(CELDAS_I, CELDAS_J, indexing="ij"))
    todas_i, todas_j = (a.ravel() for a in np.meshgrid(np.arange(len(G.PASOS)), np.arange(len(G.PASOS_STOP)), indexing="ij"))
    datos, cuentas, fijas, ns = [], [], [], []
    for h in G.HORIZONTES:
        v = G.junta([G.ventanas(cinta, moneda, h, f, *previstas[f], np.array(G.PASOS), G.fijas(h)) for f in G.FASES])
        v["fin"] = h * 60
        for q, (_, a, b) in enumerate(tramos(h)):
            vale = (v["motivo"] == "") & (v["inicio"] >= dia_del_mes(a) * G.DIA) & (v["inicio"] + h * 60 <= dia_del_mes(b) * G.DIA)
            m = G.meses(v["inicio"][vale])
            n = G.por_mes(np.ones((len(m), 1)), m)
            w = G.pesos(len(n))[:REMUESTREOS]
            ns.append((int(vale.sum()), T.sin_solape(v["inicio"][vale].tolist(), h * 60), len(n)))
            for lado in T.LADOS:
                tp, sl, _ = G.resultado(v, vale, lado, ii, jj)
                r = G.saldos(v, vale, lado, np.array(G.PASOS)[ii], np.array(G.PASOS)[jj], tp, sl)
                for y in (tp, sl, ~tp & ~sl, r):
                    y = G.por_mes(y, m)
                    datos.append(np.stack([y.sum(0) / n.sum(), *G.margenes(y, n, w)]))
                if not q:
                    tp, sl, _ = G.resultado(v, vale, lado, todas_i, todas_j)
                    cuentas.append(np.stack([tp.sum(0), sl.sum(0)]))
                    p = len(G.PASOS)
                    tp, sl, _ = G.resultado(v, vale, lado, p + np.array([0, 1, 2, 3]), p + np.array([0, 0, 2, 2]))
                    fijas.append(np.stack([tp.sum(0), sl.sum(0)]))
    forma = (len(G.HORIZONTES), 5, 2, 4, 3, len(ii))
    np.savez_compressed(sale, datos=np.array(datos, np.float32).reshape(forma), n=np.array(ns).reshape(len(G.HORIZONTES), 5, 3),
                        cuentas=np.array(cuentas, np.int32), fijas=np.array(fijas, np.int32), moneda=moneda)
    return sale.name


def junta_historias(carpeta: Path, paseo: str = "dura") -> dict:
    partes = [np.load(f) for f in sorted(carpeta.glob(f"{PASEOS[paseo][0]}*.npz"))]
    return {k: np.stack([p[k] for p in partes]) for k in partes[0].files}


def hace_falta(d: dict) -> tuple[np.ndarray, np.ndarray]:
    """(lo que habria que ensanchar ademas cada margen para que contenga la verdad, casos sin solape de la salida menos frecuente), con
    la forma (historia, plazo, tramo, lado, cifra, celda). La verdad: la media de las historias de esa moneda, con los dos lados
    juntos salvo en el saldo."""
    x, n = d["datos"].astype(float), d["n"].astype(float)
    valor, lo, hi = x[..., 0, :], x[..., 1, :], x[..., 2, :]
    verdad = np.empty_like(valor)
    for m in np.unique(d["moneda"]):
        s = d["moneda"] == m
        pesa = n[s, :, 0, 0]
        v = (valor[s, :, 0] * pesa[:, :, None, None, None]).sum(0) / pesa.sum(0)[:, None, None, None]     # (plazo, lado, cifra, celda)
        v[:, :, :3] = v[:, :, :3].mean(1, keepdims=True)
        verdad[s] = v[None, :, None]
    f = np.vectorize(lambda k: G.factor(int(k)))(n[..., 2])[..., None, None, None]
    with np.errstate(invalid="ignore", divide="ignore"):
        veces = np.where(valor > verdad, (valor - verdad) / (valor - lo), (verdad - valor) / (hi - valor)) / f
    casos = np.minimum(valor, 1 - valor) * n[..., 1][..., None, None, None]
    casos[..., 3, :] = np.minimum(casos[..., 0, :], casos[..., 1, :])
    return np.where(np.isnan(veces), np.inf, veces), casos


def corrientes() -> np.ndarray:
    """De las celdas de `datos`, las de las dos distancias corrientes."""
    i, j = np.meshgrid(np.isin(np.array(G.PASOS)[list(CELDAS_I)], G.USUALES), np.isin(np.array(G.PASOS)[list(CELDAS_J)], G.USUALES), indexing="ij")
    return (i & j).ravel()


def cubre(visto: tuple[np.ndarray, np.ndarray], extra: dict) -> dict:
    """Por meses, plazo y cifra, el % de margenes dados que contienen la verdad: [en todas las celdas, en las corrientes], y el de la peor
    celda entre las que lo dan al menos la mitad de las veces. `visto`: hace_falta(); `extra`: por plazo, el factor de cada cifra."""
    veces, casos = visto
    dado, usuales, sale = casos >= T.CASOS_MINIMOS, corrientes(), {}
    for q, h in enumerate(G.HORIZONTES):
        suyos = [m for m, _, _ in tramos(h)]
        for meses in sorted(set(suyos)):
            cuales = [k for k, m in enumerate(suyos) if m == meses]
            b = dado[:, q][:, cuales]
            a = b & (veces[:, q][:, cuales] <= np.array(extra[h])[:, None])
            cuantas, medio = b.sum((0, 1, 2)), b[..., 0, 0].size / 2     # (cifra, celda)
            sale.setdefault(str(meses), {})[str(h)] = {
                **{k: [100 * float(a[..., c, s].sum() / b[..., c, s].sum()) for s in (slice(None), usuales)] for c, k in enumerate(G.CIFRAS)},
                "peor_celda": 100 * float((a.sum((0, 1, 2))[cuantas >= medio] / cuantas[cuantas >= medio]).min())}
    return dict(sorted(sale.items(), key=lambda x: int(x[0])))


def factor_fijo(visto: tuple[np.ndarray, np.ndarray]) -> dict:
    """El de cada plazo y cifra: el menor, de PASO_EXTRA en PASO_EXTRA, que llega a CUBRE_MINIMO con todos los meses medidos a ese plazo, en
    todas las celdas y en las corrientes."""
    sale = {h: [None] * 4 for h in G.HORIZONTES}
    for k in range(41):
        x = round(1 + k * PASO_EXTRA, 2)
        medido = cubre(visto, dict.fromkeys(G.HORIZONTES, (x,) * 4))
        for h in G.HORIZONTES:
            for c, cifra in enumerate(G.CIFRAS):
                if sale[h][c] is None and min(y for m in medido.values() if str(h) in m for y in m[str(h)][cifra]) >= CUBRE_MINIMO:
                    sale[h][c] = x
    return {h: tuple(x) for h, x in sale.items()}


def cobertura(carpeta: Path) -> dict:
    """La que va en la tabla, con el factor fijo de G.EXTRA: por meses, plazo y cifra, la menor de los dos paseos y de los dos grupos de
    celdas; y al lado la de cada paseo en todas las celdas."""
    por_paseo, historias = {}, {}
    for paseo, (prefijo, _) in sorted(PASEOS.items()):
        if any(carpeta.glob(f"{prefijo}*.npz")):
            d = junta_historias(carpeta, paseo)
            por_paseo[paseo], historias[paseo] = cubre(hace_falta(d), G.EXTRA), len(d["moneda"])
    medidas = {m: {h: {**{k: round(min(y for p in por_paseo.values() for y in p[m][h][k]), 1) for k in G.CIFRAS},
                       "peor_celda": round(min(p[m][h]["peor_celda"] for p in por_paseo.values()), 1)} for h in x}
               for m, x in next(iter(por_paseo.values())).items()}
    return {"paseo": "dos paseos sin deriva con la volatilidad de la cinta (scripts/toques_simula.py): % de los márgenes dados que contienen la "
                     "frecuencia verdadera, el menor de los dos; peor_celda, el de la peor distancia",
            "historias": historias, "medidas": medidas,
            "por_paseo": {p: {m: {h: {k: [round(z, 1) for z in y] if isinstance(y, list) else round(y, 1) for k, y in v.items()} for h, v in x.items()}
                              for m, x in medido.items()} for p, medido in por_paseo.items()}}


# ---------------------------------------------------------------- la potencia de la nota
def un_porvenir(arg: tuple) -> str:
    """Cinco anos de las tres monedas a la vez: por plazo, inicio, sigma y que toco cada barrera fija, en las ventanas de la nota."""
    carpeta, k, leyes, raiz, raiz_logs, paseo = arg
    sale = Path(carpeta) / f"{PASEOS[paseo][1]}{k:04d}.npz"
    if not sale.exists():
        dura = paseo == "dura"
        g = np.random.default_rng([SEMILLA, 4 if dura else 2, k])
        datos, dias = {}, dia_del_mes(MESES_NOTA)
        cintas = pasea_dura(leyes, dias, g, raiz, raiz_logs, PREVIOS_NOTA) if dura else [(c, None) for c in pasea(leyes, dias, g, raiz)]
        for q, ((cinta, antes), x) in enumerate(zip(cintas, leyes, strict=True)):
            pre, rv = prevista_ajustada(cinta["c"], antes, 0, congelada=True) if dura else prevista(cinta["c"], 0, x["w"])
            for h in G.HORIZONTES:
                v = G.ventanas(cinta, G.MONEDAS[q], h, 0, pre, rv, np.array([]), G.fijas(h), malos=set())
                s = (v["motivo"] == "") & (v["inicio"] >= ENTRADA * G.DIA)
                datos[f"{h}_{q}"] = np.column_stack([v["inicio"][s], v["sigma"][s] * 1e9, v["sube"][s], v["baja"][s]]).astype(np.int64)
        np.savez_compressed(sale, **datos)
    return sale.name


def tablas(d: dict) -> tuple[dict, dict]:
    """La tabla buena -las cuentas de todas las historias de la cobertura, por celda (objetivo, stop)- y la referencia de cada stop y
    ratio, por moneda, lado y plazo, en frecuencias de objetivo y stop."""
    buena, ref = {}, {}
    for q, m in enumerate(G.MONEDAS):
        s = d["moneda"] == m
        for a, h in enumerate(G.HORIZONTES):
            n = int(d["n"][s, a, 0, 0].sum())
            for b, lado in enumerate(T.LADOS):
                buena[q, lado, h] = d["cuentas"][s, 2 * a + b].sum(0).reshape(2, len(G.PASOS), len(G.PASOS_STOP)).transpose(1, 2, 0) / n
                ref[q, lado, h] = d["fijas"][s, 2 * a + b].sum(0).T / n
    return buena, ref


def anuncia(buena: np.ndarray, d_obj: np.ndarray, d_stop: np.ndarray) -> np.ndarray:
    """(ventanas, 3): lo que dice la tabla, como N.pronostica pero de una vez; NaN si alguna distancia cae fuera de la rejilla."""
    reparto, fuera = [], np.zeros(len(d_obj), bool)
    for d, pasos in ((d_obj, np.array(G.PASOS)), (d_stop, np.array(G.PASOS_STOP))):
        k = np.clip(np.searchsorted(pasos, d), 1, len(pasos) - 1)
        reparto.append((k, np.log(d / pasos[k - 1]) / np.log(pasos[k] / pasos[k - 1])))
        fuera |= (d < pasos[0] * (1 - T.MISMO_PASO)) | (d > pasos[-1] * (1 + T.MISMO_PASO))
    (i, a), (j, b) = reparto
    a, b = a[:, None], b[:, None]
    p = (1 - a) * ((1 - b) * buena[i - 1, j - 1] + b * buena[i - 1, j]) + a * ((1 - b) * buena[i, j - 1] + b * buena[i, j])
    p[fuera] = np.nan
    return np.column_stack([p, 1 - p.sum(1)])


def tuerce(p: np.ndarray, como: str, lado: str, moneda: np.ndarray) -> np.ndarray:
    """Lo que anunciaria la tabla equivocada en ERROR_PLANTADO de esa manera; lo que no hay no se puede quitar."""
    y = p.copy()
    if como == "ninguno":
        for de in (0, 1):
            mueve = np.minimum(ERROR_PLANTADO / 2, p[:, de])
            y[:, de] -= mueve
            y[:, 2] += mueve
    elif como != "buena":
        de = 0 if lado == "corto" and como != "igual" else 1
        mueve = np.where((moneda == G.MONEDAS.index("SOL")) | (como != "solo_sol"), np.minimum(ERROR_PLANTADO, p[:, de]), 0)
        y[:, de] -= mueve
        y[:, 1 - de] += mueve
    return y


def nota_simulada(arg: tuple) -> dict:
    """(plazo, stop, tabla) -> (meses hasta que se lee, reparos por clase) de un porvenir, o None si no junta el minimo en cinco anos.
    Clases: las cuatro juntas, salida y moneda."""
    fichero, buena, ref = arg
    datos, sale = np.load(fichero), {}
    for h in N.MINIMOS:
        for c, (cual, fija) in enumerate(G.stops(h).items()):
            partes = {}
            for lado in T.LADOS:
                for r, ratio in enumerate(N.RATIOS):
                    suyas = []
                    for q in range(3):
                        x = datos[f"{h}_{q}"]
                        s, sube, baja = x[:, 1] / 1e9, x[:, 2:6], x[:, 6:10]
                        fav, adv = (sube, baja) if lado == "largo" else (baja, sube)
                        gana, pierde, _ = G.compara(fav[:, 2 * c + r], adv[:, 2 * c], h * 60)
                        p = anuncia(buena[q, lado, h], ratio * fija / s, fija / s)
                        o, t = ref[q, lado, h][2 * c + r]
                        suyas.append((G.meses(x[:, 0]), np.full(len(x), q), p, np.tile((o, t, 1 - o - t), (len(x), 1)),
                                      np.where(gana, 0, np.where(pierde, 1, 2)), -(-(x[:, 0] + h * 60) // G.DIA)))
                    junto = [np.concatenate(z) for z in zip(*suyas, strict=True)]
                    partes[lado, ratio] = [z[np.isfinite(junto[2][:, 0])] for z in junto]
            def llega(corte: int, partes: dict = partes, h: int = h) -> bool:
                return all(((x[1] == q) & (x[5] <= dia_del_mes(corte))).sum() >= N.MINIMOS[h] for x in partes.values() for q in range(3))
            corte = next((k for k in range(N.MESES_MINIMOS[h], MESES_NOTA + 1) if llega(k)), None)
            for tabla in ("buena", *TORCIDAS):
                if corte is None:
                    sale[h, cual, tabla] = None
                    continue
                hasta = {}
                for (lado, r), (mes, moneda, p, base, salio, fin) in partes.items():
                    vale = fin <= dia_del_mes(corte)
                    hasta[lado, r] = (mes[vale], moneda[vale], tuerce(p, tabla, lado, moneda)[vale], base[vale], salio[vale])
                pegas = [x for y in hasta.values() for x in N.reparos(N.medidas(*y, G.EXTRA[h][:3]))]
                sale[h, cual, tabla] = (corte, bool(N.reparos_juntas(N.medidas_juntas(hasta))), *(any(z in x for x in pegas) for z in ("no cabe", "contradice")))
    return sale


# LO QUE DIO (23-dic-2026, 300 porvenires de cinco anos y tres monedas en cada paseo): % de las veces que pasa la nota la tabla que
# acierta y, detras, la equivocada en 5 puntos de cada una de las TORCIDAS, en su orden.
# A 72 H NO SE LLEGA AL 80 % CON LA QUE ACIERTA en el paseo duro: con 600 porvenires, el 74 % con el stop escalado y el 81 % con el fijo.
# Unir porvenires sueltos hasta los cinco anos daba 80 y 88, pero anos sueltos no se acuerdan unos de otros, y los de verdad si.
POTENCIA = {  # (plazo en horas, stop): por paseo, (buena, opuesta, solo_sol, igual, ninguno)
    (4, "escalado"): {"dura": (89.7, 0.0, 13.0, 0.0, 8.0), "exacto": (99.3, 0.0, 18.7, 0.0, 0.3)},
    (4, "fijo"): {"dura": (96.7, 0.3, 29.7, 0.3, 1.7), "exacto": (99.7, 0.0, 34.3, 0.0, 0.0)},
    (8, "escalado"): {"dura": (94.0, 0.0, 14.7, 0.0, 2.7), "exacto": (99.3, 0.0, 13.3, 0.0, 0.0)},
    (8, "fijo"): {"dura": (93.0, 0.0, 16.0, 0.0, 3.3), "exacto": (100.0, 0.0, 17.7, 0.0, 0.0)},
    (24, "escalado"): {"dura": (83.0, 0.0, 26.7, 0.0, 6.7), "exacto": (94.7, 0.3, 24.3, 0.0, 0.3)},
    (24, "fijo"): {"dura": (85.0, 0.0, 20.7, 0.0, 8.7), "exacto": (95.3, 0.0, 19.3, 0.0, 0.7)},
    (72, "escalado"): {"dura": (73.3, 1.0, 19.0, 0.0, 4.3), "exacto": (90.0, 1.3, 23.0, 0.0, 0.3)},
    (72, "fijo"): {"dura": (77.7, 2.7, 26.7, 0.0, 1.7), "exacto": (91.7, 1.3, 26.3, 0.0, 0.0)},
}


def potencia(carpeta: Path, procesos: int, paseo: str = "dura") -> list[list]:
    """Por plazo, stop y tabla: % de porvenires que juntan el minimo antes del limite, a cuantos meses, % que pasan, y en que fallan."""
    buena, ref = tablas(junta_historias(carpeta, paseo))
    with ProcessPoolExecutor(procesos) as ex:
        todos = list(ex.map(nota_simulada, [(f, buena, ref) for f in sorted(carpeta.glob(f"{PASEOS[paseo][1]}*.npz"))]))
    sale = [["plazo_h", "stop", "stop_%", "tabla", "porvenires", "llega_%", "meses_mediana", "pasa_%", "fallan_juntas_%", "falla_salida_%", "falla_moneda_%"]]
    for h, cual, tabla in todos[0]:
        x = [p[h, cual, tabla] for p in todos if p[h, cual, tabla]]
        fallos = np.array([y[1:] for y in x], bool).reshape(-1, 3)
        sale.append([h, cual, 100 * G.stops(h)[cual], tabla, len(todos), 100 * len(x) / len(todos), float(np.median([y[0] for y in x])) if x else None,
                     100 * float((~fallos.any(1)).sum()) / len(todos), *(100 * float(y) / len(todos) for y in fallos.sum(0))])
    return [[round(y, 2) if isinstance(y, float) else y for y in fila] for fila in sale]


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--cinta", type=Path, default=G.CINTA)
    p.add_argument("--carpeta", type=Path, required=True)
    p.add_argument("--historias", type=int, default=600)
    p.add_argument("--procesos", type=int, default=4)
    p.add_argument("--paseo", choices=sorted(PASEOS), default="dura", help="con cual se anda: «dura», el de los errores que duran")
    p.add_argument("--cobertura", action="store_true")
    p.add_argument("--potencia", action="store_true")
    p.add_argument("--resume", action="store_true", help="solo el resumen de las historias que ya hay")
    a = p.parse_args()
    a.carpeta.mkdir(parents=True, exist_ok=True)
    if not a.resume:
        cierres = {m: G.lee_cinta(a.cinta, m)["c"] for m in G.MONEDAS}
        leyes = {m: ley(c) for m, c in cierres.items()}
        if a.cobertura:
            hace, tareas = una_historia, [(a.carpeta, k, leyes[m], m, a.paseo) for k in range(a.historias) for m in [G.MONEDAS[k % 3]]]
        else:
            n = min(map(len, cierres.values()))
            r = np.stack([np.diff(np.log(c[4:n:5])) for c in cierres.values()])
            z = np.stack([x["logs"][:n // G.DIA] for x in leyes.values()])
            raiz, raiz_logs = (np.linalg.cholesky(np.corrcoef(x[:, np.isfinite(x).all(0)])) for x in (r, z))
            hace, tareas = un_porvenir, [(a.carpeta, k, list(leyes.values()), raiz, raiz_logs, a.paseo) for k in range(a.historias)]
        with ProcessPoolExecutor(a.procesos) as ex:
            for k, _ in enumerate(ex.map(hace, tareas)):
                if k % 30 == 29:
                    print(k + 1, file=sys.stderr, flush=True)
    if a.cobertura:
        if a.paseo == "dura":
            print("EXTRA =", factor_fijo(hace_falta(junta_historias(a.carpeta))), file=sys.stderr)
        print(json.dumps(cobertura(a.carpeta), ensure_ascii=False, indent=1))
    if a.potencia:
        print("\n".join("\t".join(map(str, f)) for f in potencia(a.carpeta, a.procesos, a.paseo)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
