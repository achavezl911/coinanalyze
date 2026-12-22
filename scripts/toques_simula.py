"""LO QUE CUBRE EL MARGEN de la tabla de objetivo antes que stop, y LO QUE DISTINGUE SU NOTA, medidos con un paseo sin deriva.

    <python con duckdb y numpy> scripts/toques_simula.py --cobertura --historias 600 --carpeta <dir> [--procesos 4]
    <python con duckdb y numpy> scripts/toques_simula.py --potencia --historias 400 --carpeta <dir>   # despues de la otra

EL PASEO tiene la volatilidad de la cinta y ninguna direccion. De cada moneda se ajusta el HAR del logaritmo de la varianza
diaria con todos sus dias; cada historia lo recorre con sus residuos sorteados, reparte la varianza del dia con el perfil
horario de un dia de verdad sorteado (el cuadrado de sus retornos de 5 min, alisado a una hora) y anda minuto a minuto con
el maximo y el minimo de un puente browniano. Las ventanas y las cuentas las hace scripts/toques_tabla.py, las mismas
funciones que la tabla; la sigma es la prevision del HAR con lo que esa historia lleva visto.

LA COBERTURA: 45 meses por historia, y dentro dos tramos de 16. La verdad de cada celda es la media de todas las historias
de su moneda. Se guarda, por celda, la cuenta y el margen, y se resume segun CASOS_MINIMOS de app/toques.py.

LA POTENCIA: anos de las tres monedas a la vez (mismos dias sorteados y retornos correlados como en la cinta), puntuados con
scripts/toques_nota.py: una tabla buena (las frecuencias del propio paseo) y la misma con 8 puntos movidos del stop al
objetivo en los largos y al reves en los cortos.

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
ERROR_PLANTADO = 0.08                            # lo que se tuerce la tabla mala: 8 puntos del stop al objetivo, o al reves
ENTRADA = 31                                     # el primer dia con ventanas: 1 de febrero, con 30 dias detras
MESES_LARGO, MESES_CORTO = 45, 16
REMUESTREOS = 2000                               # en vez de 10.000: el extremo baila 0,06 desviaciones, nada que se note
CELDAS_I = (*range(0, len(G.PASOS), 2), len(G.PASOS) - 1)       # una de cada dos celdas de la rejilla
CELDAS_J = tuple(range(0, len(G.PASOS_STOP), 2))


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
    return {"w": w, "residuo": z[ok] - X[ok] @ w, "perfil": alisado / alisado.sum(1, keepdims=True), "dia": dias, "media": z[ok].mean()}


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
        v = np.exp(np.array(z[30 + previos:]))[:, None] * x["perfil"][en[previos:]] / 5
        s = np.sqrt(np.repeat(v.ravel(), 5))
        r = s * e
        cierra = np.cumsum(r)
        abre = np.r_[0.0, cierra[:-1]]
        arriba, abajo = (np.sqrt(r * r - 2 * s * s * np.log(1 - g.random(len(r)))) for _ in range(2))
        cintas.append({"o": np.exp(abre), "h": np.exp(abre + (r + arriba) / 2), "l": np.exp(abre + (r - abajo) / 2), "c": np.exp(cierra)})
    return cintas


def prevista(c: np.ndarray, fase: int, w: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """La varianza prevista de cada dia con los pesos de la ley, y la de 5 min que pide G.ventanas."""
    rv = G.varianza_5m(c)
    z, X = G.regresores(G.dias(rv, fase))
    sale = np.full((len(z), 3), np.nan)
    for i in np.flatnonzero(np.isfinite(X).all(1)):
        sale[i] = G.camino(z[i - 30:i], w)
    return sale, rv


def dia_del_mes(meses: int) -> int:
    """El dia, desde ORIGEN, en que empieza el mes que va `meses` despues del 1 de febrero de 2020."""
    return int((np.datetime64("2020-02", "M") + np.timedelta64(meses, "M")).astype("datetime64[D]").astype(int) - np.datetime64("2020-01-01").astype(int))


# ---------------------------------------------------------------- la cobertura
def una_historia(arg: tuple) -> str:
    carpeta, k, x, moneda = arg
    sale = Path(carpeta) / f"c{k:04d}.npz"
    if sale.exists():
        return sale.name
    g = np.random.default_rng([SEMILLA, 1, k])
    cinta = pasea([x], dia_del_mes(MESES_LARGO), g, np.eye(1))[0]
    previstas = {f: prevista(cinta["c"], f, x["w"]) for f in G.FASES}
    ii, jj = (a.ravel() for a in np.meshgrid(CELDAS_I, CELDAS_J, indexing="ij"))
    todas_i, todas_j = (a.ravel() for a in np.meshgrid(np.arange(len(G.PASOS)), np.arange(len(G.PASOS_STOP)), indexing="ij"))
    tramos = ((0, MESES_LARGO), (0, MESES_CORTO), (MESES_CORTO, 2 * MESES_CORTO))
    datos, cuentas, fijas, ns = [], [], [], []
    for h in G.HORIZONTES:
        fija = G.BARRERA_FIJA * math.sqrt(h / 24)
        v = G.junta([G.ventanas(cinta, moneda, h, f, *previstas[f], np.array(G.PASOS), np.array([fija, 2 * fija])) for f in G.FASES])
        v["fin"] = h * 60
        for q, (a, b) in enumerate(tramos):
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
                    tp, sl, _ = G.resultado(v, vale, lado, np.array([p, p + 1]), np.array([p, p]))
                    fijas.append(np.stack([tp.sum(0), sl.sum(0)]))
    forma = (len(G.HORIZONTES), 3, 2, 4, 3, len(ii))
    np.savez_compressed(sale, datos=np.array(datos, np.float32).reshape(forma), n=np.array(ns).reshape(len(G.HORIZONTES), 3, 3),
                        cuentas=np.array(cuentas, np.int32), fijas=np.array(fijas, np.int32), moneda=moneda)
    return sale.name


def junta_historias(carpeta: Path) -> dict:
    partes = [np.load(f) for f in sorted(carpeta.glob("c*.npz"))]
    return {k: np.stack([p[k] for p in partes]) for k in ("datos", "n", "cuentas", "fijas", "moneda")}


def cubre(d: dict) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """(dentro, dentro sin ensanchar, casos sin solape de la salida menos frecuente), con la forma (historia, plazo, tramo,
    lado, cifra, celda). La verdad: la media de las historias de esa moneda, con los dos lados juntos salvo en el saldo."""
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
    dentro = (valor + (lo - valor) * f <= verdad) & (verdad <= valor + (hi - valor) * f)
    casos = np.minimum(valor, 1 - valor) * n[..., 1][..., None, None, None]
    casos[..., 3, :] = np.minimum(casos[..., 0, :], casos[..., 1, :])
    return dentro, (lo <= verdad) & (verdad <= hi), casos


def cobertura(carpeta: Path) -> dict:
    """La que va en la tabla: por meses y plazo, el % de margenes dados que contienen la verdad, y el de la peor celda entre
    las que lo dan al menos la mitad de las veces."""
    d = junta_historias(carpeta)
    dentro, _, casos = cubre(d)
    dado = casos >= T.CASOS_MINIMOS
    medidas = {}
    for meses, tramos in ((MESES_CORTO, [1, 2]), (MESES_LARGO, [0])):
        for q, h in enumerate(G.HORIZONTES):
            a, b = dentro[:, q][:, tramos], dado[:, q][:, tramos]
            veces = b.sum((0, 1, 2))                                     # (cifra, celda)
            celdas = (a & b).sum((0, 1, 2))[veces >= b[..., 0, 0].size / 2] / veces[veces >= b[..., 0, 0].size / 2]
            medidas.setdefault(str(meses), {})[str(h)] = {
                **{k: round(100 * float(a[..., c, :][b[..., c, :]].mean()), 1) for c, k in enumerate((*T.SALIDAS, "diferencia"))},
                "peor_celda": round(100 * float(celdas.min()), 1)}
    return {"paseo": "paseo sin deriva con la volatilidad de la cinta (scripts/toques_simula.py): % de los márgenes dados que "
                     "contienen la frecuencia verdadera; peor_celda, el de la peor distancia", "historias": len(d["moneda"]), "medidas": medidas}


# ---------------------------------------------------------------- la potencia de la nota
def un_porvenir(arg: tuple) -> str:
    """Tres anos de las tres monedas a la vez: por plazo, mes, sigma y que toco cada barrera fija, en las ventanas de la nota."""
    carpeta, k, leyes, raiz = arg
    sale = Path(carpeta) / f"p{k:04d}.npz"
    if not sale.exists():
        g = np.random.default_rng([SEMILLA, 2, k])
        datos = {}
        for q, (cinta, x) in enumerate(zip(pasea(leyes, dia_del_mes(36), g, raiz), leyes, strict=True)):
            pre, rv = prevista(cinta["c"], 0, x["w"])
            for h in G.HORIZONTES:
                fija = G.BARRERA_FIJA * math.sqrt(h / 24)
                v = G.ventanas(cinta, G.MONEDAS[q], h, 0, pre, rv, np.array([]), np.array([r * fija for r in N.RATIOS]), malos=set())
                s = (v["motivo"] == "") & (v["inicio"] >= ENTRADA * G.DIA)
                datos[f"{h}_{q}"] = np.column_stack([v["inicio"][s], v["sigma"][s] * 1e9, v["sube"][s], v["baja"][s]]).astype(np.int64)
        np.savez_compressed(sale, **datos)
    return sale.name


def tablas(d: dict) -> tuple[dict, dict]:
    """La tabla buena -las cuentas de todas las historias de la cobertura- y la referencia, por moneda, lado y plazo."""
    buena, ref = {}, {}
    for q, m in enumerate(G.MONEDAS):
        s = d["moneda"] == m
        for a, h in enumerate(G.HORIZONTES):
            n = int(d["n"][s, a, 0, 0].sum())
            for b, lado in enumerate(T.LADOS):
                c = d["cuentas"][s, 2 * a + b].sum(0).reshape(2, len(G.PASOS), len(G.PASOS_STOP))
                buena[q, lado, h] = [{"n": n, "celdas": c.transpose(1, 2, 0).tolist()}]
                ref[q, lado, h] = [np.array([x[0], x[1], n - x[0] - x[1]]) / n for x in d["fijas"][s, 2 * a + b].sum(0).T]
    return buena, ref


def nota_simulada(arg: tuple) -> list[tuple]:
    """(plazo, meses, tabla, combinacion, reparos por clase, anchura de la inclinacion) de un porvenir. Clases: Brier, salida y moneda."""
    fichero, buena, ref, cortes = arg
    datos, ejes, filas = np.load(fichero), {"objetivo": list(G.PASOS), "stop": list(G.PASOS_STOP)}, []
    for h in G.HORIZONTES:
        fija = G.BARRERA_FIJA * math.sqrt(h / 24)
        for lado in T.LADOS:
            for r, ratio in enumerate(N.RATIOS):
                partes = []
                for q in range(3):
                    x = datos[f"{h}_{q}"]
                    s, sube, baja = x[:, 1] / 1e9, x[:, 2:4], x[:, 4:6]
                    fav, adv = (sube, baja) if lado == "largo" else (baja, sube)
                    gana, pierde, _ = G.compara(fav[:, r], adv[:, 0], h * 60)
                    p = [N.pronostica(buena[q, lado, h], ejes, ratio * fija / y, fija / y) or (np.nan,) * 3 for y in s]
                    fin = (x[:, 0] + h * 60) // G.DIA
                    partes.append((G.meses(x[:, 0]), np.full(len(x), q), np.array(p), np.tile(ref[q, lado, h][r], (len(x), 1)),
                                   np.where(gana, 0, np.where(pierde, 1, 2)), fin))
                mes, moneda, p, base, salio, fin = (np.concatenate(z) for z in zip(*partes, strict=True))
                de = 0 if lado == "corto" else 1                         # de donde salen los 8 puntos de la tabla torcida
                torcida = p.copy()
                mueve = np.minimum(ERROR_PLANTADO, p[:, de])
                torcida[:, de] -= mueve
                torcida[:, 1 - de] += mueve
                for corte in cortes:
                    vale = np.isfinite(p[:, 0]) & (mes < 601 + corte) & (fin <= dia_del_mes(corte))    # 601 = febrero de 2020
                    for nombre, tabla in (("buena", p), ("torcida", torcida)):
                        m = N.medidas(mes[vale], moneda[vale], tabla[vale], base[vale], salio[vale])
                        pegas = N.reparos(m)
                        filas.append((h, corte, nombre, f"{lado} {ratio}:1", "no se equivoca" in " ".join(pegas), any("no cabe" in z for z in pegas),
                                      any("contradice" in z for z in pegas), float(m["ls"][0, 4] - m["li"][0, 4]) / 2))
    return filas


def potencia(carpeta: Path, procesos: int, cortes: tuple = (12, 18, 24, 30, 36)) -> list[list]:
    """Por plazo, meses de ventanas y tabla: % de porvenires que pasan y % en que falla cada condicion."""
    buena, ref = tablas(junta_historias(carpeta))
    with ProcessPoolExecutor(procesos) as ex:
        porvenires = list(ex.map(nota_simulada, [(f, buena, ref, cortes) for f in sorted(carpeta.glob("p*.npz"))]))
    sale = [["plazo_h", "meses", "tabla", "pasa_%", "falla_brier_%", "falla_salida_%", "falla_moneda_%", "medio_margen_inclinacion_puntos"]]
    for h in G.HORIZONTES:
        for corte in cortes:
            for nombre in ("buena", "torcida"):
                x = np.array([[f[4:] for f in p if f[:3] == (h, corte, nombre)] for p in porvenires], float)     # (porvenir, combinacion, 4)
                f = x[..., :3].astype(bool)
                sale.append([h, corte, nombre, 100 * (~f.any((1, 2))).mean(), *(100 * f[..., k].any(1).mean() for k in range(3)), 100 * x[..., 3].mean()])
    return [[round(y, 1) if isinstance(y, float) else y for y in fila] for fila in sale]


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--cinta", type=Path, default=G.CINTA)
    p.add_argument("--carpeta", type=Path, required=True)
    p.add_argument("--historias", type=int, default=600)
    p.add_argument("--procesos", type=int, default=4)
    p.add_argument("--cobertura", action="store_true")
    p.add_argument("--potencia", action="store_true")
    p.add_argument("--resume", action="store_true", help="solo el resumen de las historias que ya hay")
    a = p.parse_args()
    a.carpeta.mkdir(parents=True, exist_ok=True)
    if not a.resume:
        cierres = {m: G.lee_cinta(a.cinta, m)["c"] for m in G.MONEDAS}
        leyes = {m: ley(c) for m, c in cierres.items()}
        if a.cobertura:
            hace, tareas = una_historia, [(a.carpeta, k, leyes[m], m) for k in range(a.historias) for m in [G.MONEDAS[k % 3]]]
        else:
            n = min(map(len, cierres.values()))
            r = np.stack([np.diff(np.log(c[4:n:5])) for c in cierres.values()])
            raiz = np.linalg.cholesky(np.corrcoef(r[:, np.isfinite(r).all(0)]))
            hace, tareas = un_porvenir, [(a.carpeta, k, list(leyes.values()), raiz) for k in range(a.historias)]
        with ProcessPoolExecutor(a.procesos) as ex:
            for k, _ in enumerate(ex.map(hace, tareas)):
                if k % 30 == 29:
                    print(k + 1, file=sys.stderr, flush=True)
    if a.cobertura:
        print(json.dumps(cobertura(a.carpeta), ensure_ascii=False, indent=1))
    if a.potencia:
        print("\n".join("\t".join(map(str, f)) for f in potencia(a.carpeta, a.procesos)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
