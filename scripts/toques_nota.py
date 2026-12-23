"""LA NOTA PREREGISTRADA de la tabla de objetivo antes que stop: lo que decide, plazo a plazo, si deja de estar SIN CALIBRAR.

    <python con duckdb y numpy> scripts/toques_nota.py --puntua     # se niega antes de su fecha, sin sello o ya leida
    <python con duckdb y numpy> scripts/toques_nota.py --sella      # rehace el sello; se niega desde el 2027-01-01 y sin la sigma
    <python con duckdb y numpy> scripts/toques_nota.py --comprueba-sello

Escrita el 2026-12-22 y rehecha el 23, sin un solo dato de 2027. Todo lo que se podria escoger mirando el resultado esta fijado
aqui (REGLA) y sellado con su huella en investigacion/2027-toques/sello.json: la tabla y los ficheros de la cinta de que salio,
este programa, el que cuenta las ventanas y la sigma que se sirve, con su regla de dias cortos. Si algo cambia, la nota no se
da: se lee desde la confirmacion sellada. El sello lo rehace scripts/toques_cierra.py, con la tabla.

QUE SE PUNTUA. Entradas desde el 2027-01-01 a las 00 UTC, una detras de otra sin solape, de BTC, ETH y SOL. A cada plazo, dos
stops fijos en logaritmo del precio, cada uno con el objetivo a 1 y a 2 veces: el «escalado», 2 % x raiz(dias), que es del tamano
de lo que se mueve ese plazo; y el «fijo», 2,5 %, que cae entre los del dueno (1,5 a 5 %). Son el mismo suceso para la tabla,
que lo pronostica con la sigma de cada entrada, y para la referencia, que dice con que frecuencia paso en la misma historia sin
mirar la sigma. La sigma es la que se servira (app/volatilidad.py, har-1); con la del estudio va una segunda linea que informa
y no decide. La ventana cuya distancia cae fuera de la rejilla de la tabla no cuenta: ahi no hay nada que puntuar.

QUE HACE FALTA, en las cuatro combinaciones: largo 1:1, largo 2:1, corto 1:1 y corto 2:1 (REGLA_TEXTO, palabra por palabra):
  (1) Las cuatro combinaciones juntas: Brier menos referencia con su margen del 95 % bajo 0; inclinacion (largos menos cortos) y
      error de «ninguno» a no mas de 2,5 puntos de 0.
  (2) En cada una, el error de cada salida con el 0 en su margen del 99 % ensanchado por EXTRA, o a no mas de 2,5 puntos.
  (3) Una moneda contradice solo si deja el 0 fuera de ese margen y pasa de 5 puntos.
  (4) Se lee con 12 meses a 4 h, 24 a 8 y 24 h y 60 a 72 h. A 216 h no se podra comprobar.
El error es lo que paso menos lo anunciado. La inclinacion de un lado es la mitad de lo que el error del objetivo supera al del stop; la
de (1), la media de todas las ventanas con el signo cambiado en los cortos: una tabla que da 5 puntos de mas al objetivo en los largos y
de menos en los cortos la tiene de -5, y no se tapa al sumar. Los margenes son por meses enteros y ensanchados segun los que son; el de
(1), solo por eso; los de (2) y (3), ademas por EXTRA (scripts/toques_tabla.py), porque los errores de la sigma duran mas de un mes. Lo
de mas -Brier e inclinacion de cada combinacion y de cada moneda- se ensena y no decide.

LO QUE NO VE. Una tabla equivocada en 5 puntos en una sola moneda pasa a menudo: con SOL, de 14 a 34 de cada 100 veces. Va dicho en cada
respuesta (app/toques.py NO_VE). Y A 216 H NO SE PODRA COMPROBAR: harian falta unos 16 anos de datos nuevos; no se lee nunca, y se dice
desde hoy (app/toques.py NO_COMPROBABLES).

Y A 72 H UNA TABLA QUE ACIERTA SE QUEDA SIN CALIBRAR HASTA UNA DE CADA CUATRO VECES: en el paseo duro pasa el 74 % con el stop escalado y el
81 % con el fijo (600 porvenires). A ese plazo, «no cumple» no quiere decir que la tabla este equivocada (app/toques.py NO_LLEGA).

QUE GANA. Cada plazo y stop pasa o no por su cuenta. La etiqueta de un plazo vale para la banda que va del menor al mayor de sus
stops que hayan pasado (app/toques.py BANDAS) y para ningun otro: si pasa uno solo, para esa distancia y nada mas.

LO QUE DISTINGUE lo mide scripts/toques_simula.py --potencia: ver alli POTENCIA.

CUANDO. Cada plazo y stop se lee en el primer fin de mes, desde PRIMERA, con el minimo de meses (MESES_MINIMOS) y de ventanas en las
tres monedas (MINIMOS, en torno al 95 % de las que caben en esos meses): 4 h desde el 2028-01-01, 8 y 24 h desde el 2029-01-01 y 72 h el
2032-01-01. Se decide contando ventanas, sin mirar que salio, y las posteriores a ese dia no entran aunque se lea mas tarde. Si llega a
LIMITE sin el minimo, se queda SIN CALIBRAR para siempre: a 72 h, LIMITE es a la vez el primer dia y el ultimo.

UNA SOLA LECTURA, QUE NO SE PIERDE. Un fichero por plazo y stop, que se crea antes de calcular nada. Primero se guarda lo que
decide; despues se calcula la linea que informa, y si falla se escribe «sin dato» con su motivo. Lo que ya se leyo no se vuelve
a leer. Una lectura empezada y parada a medias -no hay cifras que nadie haya visto- se acaba en la siguiente vuelta, con el mismo
corte y diciendolo. Dos a la vez no: la segunda se niega.

DIAS QUE NO CUENTAN, por regla y no por lista: aquel al que le falta el precio de algun minuto, en la cinta y en la vela
publicada, o en que el volumen del perpetuo entre el del spot se aparta mas de 1,8 veces de su mediana de los 30 dias
anteriores (volumen repetido o vacio).
"""

from __future__ import annotations

import argparse
import ast
import fcntl
import hashlib
import importlib
import json
import math
import os
import sys
from collections.abc import Iterable
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import ModuleType

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import toques_tabla as G  # noqa: E402

T = G.T
CARPETA = G.RAIZ / "investigacion" / "2027-toques"
DESDE = datetime(2027, 1, 1, tzinfo=UTC)
PRIMERA = datetime(2028, 1, 1, tzinfo=UTC)       # antes de esta fecha no se lee ningun plazo
LIMITE = datetime(2032, 1, 1, tzinfo=UTC)        # y despues de esta, ninguno mas
MINIMOS = {4: 2000, 8: 2000, 24: 690, 72: 570}                    # ventanas por moneda, sin solape. A 216 h no se podra comprobar
MESES_MINIMOS = {4: 12, 8: 24, 24: 24, 72: 60}
RATIOS = (1, 2)
NIVEL, COLAS = .99, (.005, .995)                                  # el margen de cada salida, en cada combinacion y moneda
NIVEL_JUNTAS, COLAS_JUNTAS = .95, (.025, .975)                    # y el del Brier de las cuatro combinaciones juntas
CERCA, LEJOS_MONEDA = .025, .05                                   # 2,5 puntos: a no mas, vale; 5 puntos: una moneda contradice si pasa
DESVIO_VOLUMEN, MEDIANA_DIAS, MEDIANA_MINIMO = 1.8, 30, 15
SIGMA_SERVIDA = "har-1"
DIA_CORTO = {"retornos_min": 276, "dias_min": 27}                 # la regla de app/volatilidad.py con la que se probo la nota
CUALES = tuple(G.stops(24))                                       # «escalado» y «fijo»
REGLA_TEXTO = (
    "(1) Las cuatro combinaciones juntas: Brier menos referencia con su margen del 95 % bajo 0; inclinación (largos menos cortos) y error de "
    "«ninguno» a no más de 2,5 puntos de 0. (2) En cada una, el error de cada salida con el 0 en su margen del 99 % ensanchado por EXTRA, o a "
    "no más de 2,5 puntos. (3) Una moneda contradice solo si deja el 0 fuera de ese margen y pasa de 5 puntos. (4) Se lee con 12 meses a 4 h, "
    "24 a 8 y 24 h y 60 a 72 h. A 216 h no se podrá comprobar.")
REGLA = {
    "texto": REGLA_TEXTO,
    "desde": DESDE.isoformat(), "primera_lectura": PRIMERA.isoformat(), "limite": LIMITE.isoformat(),
    "ventanas_minimas_por_moneda": {str(h): n for h, n in MINIMOS.items()}, "meses_minimos": {str(h): n for h, n in MESES_MINIMOS.items()}, "fase_utc": 0,
    "no_se_podra_comprobar_h": list(T.NO_COMPROBABLES),
    "monedas": list(G.MONEDAS), "lados": list(T.LADOS), "ratios": list(RATIOS), "stops_log": {str(h): G.stops(h) for h in MINIMOS},
    "nivel": NIVEL, "extra": {str(h): list(G.EXTRA[h][:3]) for h in MINIMOS}, "nivel_juntas": NIVEL_JUNTAS, "cerca": CERCA, "lejos_moneda": LEJOS_MONEDA,
    "sigma": SIGMA_SERVIDA, "dia_corto": DIA_CORTO,
    "dia_malo": {"minutos_sin_precio": 1, "desvio_volumen_perpetuo_spot": DESVIO_VOLUMEN, "mediana_dias": MEDIANA_DIAS,
                 "mediana_minimo": MEDIANA_MINIMO},
}


# ---------------------------------------------------------------- los dias que no cuentan
def lee_dias(raiz: Path, moneda: str, fin: datetime) -> tuple[np.ndarray, np.ndarray]:
    """Por dia UTC desde ORIGEN, el volumen, en monedas, del perpetuo y del spot, tal cual esta en la cinta: lo que falta, falta."""
    import duckdb

    con = duckdb.connect(config={"threads": 4, "memory_limit": "4GB"})
    a, n = int(G.ORIGEN.timestamp()), (fin - G.ORIGEN).days
    sale = np.zeros((2, n))
    for k, mercado in enumerate(("perpetuo", "spot")):
        ruta = f"{raiz}/velas_1m/bolsa=binance/mercado={mercado}/simbolo={moneda}/*/*.parquet"
        for dia, volumen in con.execute(f"""select (epoch(ts)::bigint - {a}) // 86400, sum(volumen_base) from '{ruta}'
                where epoch(ts) >= {a} and epoch(ts) < {a + n * 86400} group by 1""").fetchall():
            sale[k, dia] = volumen or 0
    return sale[0], sale[1]


def minutos_con_precio(cinta: dict, dias: int) -> np.ndarray:
    """Cuantos minutos de cada dia tienen sus cuatro precios, de la cinta o de la vela publicada: los mismos con que se cuenta."""
    hay = np.isfinite(np.stack([cinta[k] for k in "ohlc"])).all(0)[:dias * G.DIA]
    return np.pad(hay, (0, dias * G.DIA - len(hay))).reshape(dias, G.DIA).sum(1)


def dias_malos(minutos: np.ndarray, perpetuo: np.ndarray, spot: np.ndarray) -> np.ndarray:
    """Que dias no cuentan, con lo de ese dia y los 30 anteriores. Sin con que comparar, tampoco cuenta."""
    ratio = np.full(len(perpetuo), np.nan)
    hay = (perpetuo > 0) & (spot > 0)
    ratio[hay] = perpetuo[hay] / spot[hay]
    malo = (minutos < G.DIA) | ~hay
    for i in np.flatnonzero(~malo):
        antes = ratio[max(0, i - MEDIANA_DIAS):i]
        antes = antes[np.isfinite(antes)]
        veces = ratio[i] / np.median(antes) if len(antes) >= MEDIANA_MINIMO else np.inf
        malo[i] = not 1 / DESVIO_VOLUMEN <= veces <= DESVIO_VOLUMEN
    return malo


# ---------------------------------------------------------------- la sigma que se sirve
def prueba_sigma(V: ModuleType) -> list[float]:
    """Una cuenta fija con las funciones de app/volatilidad.py: el sello guarda lo que da, no el texto del modulo."""
    logs = [None if k in (3, 17) else -7.5 + 0.6 * math.sin(k) for k in range(V.HISTORIA)]
    f = V.camino(logs, V.coeficientes()["activos"]["BTC"]["w"], V.REGLA)
    t = datetime(2026, 1, 2, tzinfo=UTC)
    cierres = {t + k * V.PASO: 100 * math.exp(0.01 * math.sin(k)) for k in range(-1, V.RETORNOS_DIA) if k != 100}
    varianza, n = V.varianza_dia(cierres, t.date())
    return [float(f"{x:.10g}") for x in (*(V.sigma(f, d) for d in (1, 3, 9)), varianza, n, V.log_usable(varianza, n, V.REGLA))]


def volatilidad_servida() -> tuple[ModuleType | None, dict]:
    """(app/volatilidad.py, su huella) o (None, por que no). La nota no lleva una copia: si no esta, no se puntua ni se sella."""
    try:
        V = importlib.import_module("app.volatilidad")
        crudo = (V.CONFIG / f"{SIGMA_SERVIDA}.json").read_bytes()
        if V.VERSION != SIGMA_SERVIDA:
            return None, {"motivo": f"la σ que se sirve es {V.VERSION} y la nota es de {SIGMA_SERVIDA}"}
        corto = {k: getattr(V.REGLA, k) for k in DIA_CORTO}
        if corto != DIA_CORTO:
            return None, {"motivo": f"la regla de días cortos de la σ es {corto} y la nota es de {DIA_CORTO}"}
        faltan = [m for m in G.MONEDAS if len(V.coeficientes()["activos"].get(m, {}).get("w", ())) != 4]
        if faltan:
            return None, {"motivo": f"los pesos de {SIGMA_SERVIDA} no traen {', '.join(faltan)}"}
        return V, {"version": V.VERSION, "coeficientes_sha256": hashlib.sha256(crudo).hexdigest(), "dia_corto": corto, "prueba": prueba_sigma(V)}
    except (ImportError, OSError, AttributeError, KeyError, ValueError, TypeError) as e:
        return None, {"motivo": f"no se puede usar la σ {SIGMA_SERVIDA} que se sirve (app/volatilidad.py y su fichero de pesos): {type(e).__name__} {e}"}


def prevista_servida(V: ModuleType, c: np.ndarray, moneda: str, primer_dia: int) -> np.ndarray:
    """(dias, 3): la varianza de 1, 3 y 9 dias al empezar cada dia, como la da la pasada diaria: con los 30 dias de antes."""
    n = -(-len(c) // G.DIA)
    pesos = V.coeficientes()["activos"][moneda]["w"]
    sale, logs = np.full((n, 3), np.nan), {}
    for i in range(max(0, primer_dia - V.HISTORIA), n):
        a = max(4, i * G.DIA - 1)                                         # el cierre de las 23:59 de la vispera
        cierres = {G.ORIGEN + timedelta(minutes=int(m) - 4): float(c[m]) for m in range(a, min(len(c), (i + 1) * G.DIA), 5)}
        logs[i] = V.log_usable(*V.varianza_dia(cierres, (G.ORIGEN + timedelta(days=i)).date()), V.REGLA)
        if i >= primer_dia and i >= V.HISTORIA:
            f = V.camino([logs[k] for k in range(i - V.HISTORIA, i)], pesos, V.REGLA)
            if f is not None:
                sale[i] = [V.sigma(f, d) ** 2 for d in (1, 3, 9)]
    return sale


# ---------------------------------------------------------------- los casos
def pronostica(bloques: list[dict], ejes: dict, d_obj: float, d_stop: float) -> tuple[float, float, float] | None:
    """Lo que dice la tabla: los DOS periodos sumados por su n, sin escoger. None si alguna distancia cae fuera."""
    i, j = T.vecinos(d_obj, ejes["objetivo"]), T.vecinos(d_stop, ejes["stop"])
    if not i or not j:
        return None
    n = sum(b["n"] for b in bloques)
    tp, sl = (sum(p * q * b["celdas"][x][y][k] for b in bloques for x, p in i for y, q in j) / n for k in (0, 1))
    return tp, sl, 1 - tp - sl


def casos(cinta: dict, moneda: str, prevista: np.ndarray, malos: Iterable[int], tabla: dict,
          desde: datetime | None = None) -> list[dict]:
    """Los de una moneda: fase 00, los plazos que se leen, los dos lados, stops y ratios, sin las ventanas que pisan un dia malo."""
    desde, refs = desde or DESDE, {}
    for m, lado, h, cual, ratio, _, n, tp, sl in tabla["sin_sigma"]["filas"]:
        a = refs.get((m, lado, h, cual, ratio), (0, 0, 0))
        refs[m, lado, h, cual, ratio] = (a[0] + n, a[1] + tp, a[2] + sl)
    rv, sale = G.varianza_5m(cinta["c"]), []
    for h in MINIMOS:
        v = G.ventanas(cinta, moneda, h, 0, prevista, rv, np.array([]), G.fijas(h), malos=set(malos))
        for lado in T.LADOS:
            bloques = [b for b in tabla["bloques"] if (b["moneda"], b["lado"], b["horizonte_h"]) == (moneda, lado, h)]
            fav, adv = (v["sube"], v["baja"]) if lado == "largo" else (v["baja"], v["sube"])
            for q, (cual, fija, ratio) in enumerate((cual, x, r) for cual, x in G.stops(h).items() for r in RATIOS):
                gana, pierde, _ = G.compara(fav[:, q], adv[:, q // 2 * 2], h * 60)       # el stop, el de esa pareja
                n, tp, sl = refs[moneda, lado, h, cual, ratio]
                for k, i in enumerate(v["inicio"]):
                    t = G.ORIGEN + timedelta(minutes=int(i))
                    if t < desde or v["motivo"][k] == "sin_precio" or v["defecto"][k]:
                        continue
                    s = v["sigma"][k]
                    p = pronostica(bloques, tabla["rejilla_sigma"], ratio * fija / s, fija / s) if np.isfinite(s) else None
                    sale.append({"moneda": moneda, "lado": lado, "cual": cual, "ratio": ratio, "horizonte_h": h, "entrada_ts": t,
                                 "conocido_ts": t + timedelta(hours=h), "tabla": p, "referencia": (tp / n, sl / n, 1 - (tp + sl) / n),
                                 "salio": None if p is None else 0 if gana[k] else 1 if pierde[k] else 2})
    return sale


def filtra(todos: list[dict], hasta: datetime) -> tuple[list[dict], dict]:
    """Los casos que valen de los conocidos a `hasta`, y cuantos no y por que."""
    fuera = {"anterior_al_preregistro": 0, "posterior_a_la_lectura": 0, "repetido": 0, "sin_dato": 0, "imposible": 0}
    vistos, valen = set(), []
    for c in sorted(todos, key=lambda c: (c["entrada_ts"], c["conocido_ts"], c["moneda"], c["lado"], c["cual"], c["ratio"], c["horizonte_h"])):
        clave = (c["moneda"], c["lado"], c["cual"], c["ratio"], c["horizonte_h"], c["entrada_ts"])
        if c["entrada_ts"] < DESDE:
            fuera["anterior_al_preregistro"] += 1
        elif c["conocido_ts"] > hasta:
            fuera["posterior_a_la_lectura"] += 1
        elif clave in vistos:
            fuera["repetido"] += 1
        elif c["tabla"] is None or c["referencia"] is None or c["salio"] is None:
            fuera["sin_dato"] += 1
        elif (c["horizonte_h"] not in MINIMOS or c["moneda"] not in G.MONEDAS or c["lado"] not in T.LADOS or c["ratio"] not in RATIOS
              or c["cual"] not in CUALES or c["salio"] not in (0, 1, 2) or c["conocido_ts"] < c["entrada_ts"] + timedelta(hours=c["horizonte_h"])
              or any(len(c[p]) != 3 or not all(-1e-9 <= x <= 1 + 1e-9 for x in c[p]) or abs(sum(c[p]) - 1) > 1e-6
                     for p in ("tabla", "referencia"))):
            fuera["imposible"] += 1
        else:
            vistos.add(clave)
            valen.append(c)
    return valen, fuera


# ---------------------------------------------------------------- cuando se lee
def fines_de_mes() -> list[datetime]:
    sale, t = [], PRIMERA
    while t <= LIMITE:
        sale.append(t)
        t = (t + timedelta(days=32)).replace(day=1)
    return sale


def de(valen: list[dict], h: int, cual: str, hasta: datetime) -> list[dict]:
    return [c for c in valen if c["horizonte_h"] == h and c["cual"] == cual and c["conocido_ts"] <= hasta]


def cuentas(valen: list[dict], h: int, cual: str, hasta: datetime) -> tuple[dict, int]:
    """Ventanas sin solape por moneda -la combinacion de lado y ratio que menos tenga- y meses, sin mirar que salio."""
    suyos = de(valen, h, cual, hasta)
    grupos = {(m, lado, r): [] for m in G.MONEDAS for lado in T.LADOS for r in RATIOS}
    for c in suyos:
        grupos[c["moneda"], c["lado"], c["ratio"]].append(c["entrada_ts"])
    n = {k: T.sin_solape(v, timedelta(hours=h)) for k, v in grupos.items()}
    return ({m: min(x for k, x in n.items() if k[0] == m) for m in G.MONEDAS},
            len({(c["entrada_ts"].year, c["entrada_ts"].month) for c in suyos}))


def corte(valen: list[dict], h: int, cual: str, ahora: datetime) -> datetime | None:
    """El primer fin de mes ya pasado con el minimo de meses y de ventanas en las tres monedas; None si no lo hay todavia."""
    for t in fines_de_mes():
        if t <= ahora:
            n, meses = cuentas(valen, h, cual, t)
            if min(n.values()) >= MINIMOS[h] and meses >= MESES_MINIMOS[h]:
                return t
    return None


# ---------------------------------------------------------------- la nota
def con_margen(x: np.ndarray, mes: np.ndarray, nivel: float, colas: tuple, extra: tuple | float = 1.0) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """(la media de cada columna, su margen por abajo y por arriba): por meses enteros, ensanchado segun los que son y por `extra`."""
    hay, d = np.unique(mes, return_inverse=True)
    suma = np.zeros((len(hay), x.shape[1]))
    np.add.at(suma, d, x)
    n = np.bincount(d, minlength=len(hay)).astype(float)[:, None]
    valor = suma.sum(0) / n.sum()
    return valor, *G.ensancha(valor, G.margenes(suma, n, G.pesos(len(hay)), colas), G.factor(len(hay), nivel) * np.asarray(extra), -2, 2)


def medidas(mes: np.ndarray, grupo: np.ndarray, p: np.ndarray, ref: np.ndarray, salio: np.ndarray, extra: tuple, monedas: int = 3) -> dict:
    """Las cinco cifras de unas ventanas de un lado y un ratio -diferencia de Brier, error de cada salida e inclinacion- en
    total (fila 0) y por moneda, con su margen del 99 % por meses; el de cada salida, ensanchado ademas por `extra`. `p`, `ref`:
    (ventanas, 3); `salio`: 0, 1 o 2."""
    y = np.eye(3)[salio]
    brier, brier_ref = ((p - y) ** 2).sum(1), ((ref - y) ** 2).sum(1)
    error = y - p
    x = np.column_stack([brier - brier_ref, error, (error[:, 0] - error[:, 1]) / 2])
    valor, li, ls = (np.empty((monedas + 1, x.shape[1])) for _ in range(3))
    for g in range(monedas + 1):
        s = np.ones(len(x), bool) if g == 0 else grupo == g - 1
        valor[g], li[g], ls[g] = con_margen(x[s], mes[s], NIVEL, COLAS, (1, *extra, 1))
    return {"n": len(x), "meses": len(np.unique(mes)), "brier_tabla": brier.mean(), "brier_sin_sigma": brier_ref.mean(),
            "anunciada": p.mean(0), "observada": y.mean(0), "valor": valor, "li": li, "ls": ls}


def medidas_juntas(partes: dict[tuple[str, int], tuple]) -> dict:
    """De las cuatro combinaciones juntas: diferencia de Brier, inclinacion (con el signo cambiado en los cortos) y error de «ninguno»,
    con su margen del 95 % por meses. `partes`: (lado, ratio) -> (mes, moneda, tabla, referencia, salio)."""
    x = []
    for (lado, _), (_, _, p, ref, salio) in partes.items():
        y = np.eye(3)[salio]
        error = y - p
        x.append(np.column_stack([((p - y) ** 2).sum(1) - ((ref - y) ** 2).sum(1), T.LADOS[lado] * (error[:, 0] - error[:, 1]) / 2, error[:, 2]]))
    return dict(zip(("valor", "li", "ls"), con_margen(np.concatenate(x), np.concatenate([z[0] for z in partes.values()]), NIVEL_JUNTAS, COLAS_JUNTAS), strict=True))


def reparos_juntas(m: dict) -> list[str]:
    """(1) de la regla: lo que impide que las cuatro juntas pasen."""
    sale = [] if m["ls"][0] < 0 else ["la tabla no se equivoca menos que la frecuencia sin σ"]
    return sale + [f"{que}: a más de 2,5 puntos de 0" for que, x in (("inclinación, largos menos cortos", m["valor"][1]), ("error de «ninguno»", m["valor"][2]))
                   if not abs(x) <= CERCA]


def reparos(m: dict) -> list[str]:
    """(2) y (3) de la regla: lo que impide que ese lado y ese ratio pasen; vacio si pasan."""
    dentro, lejos = (m["li"] <= 0) & (m["ls"] >= 0), np.abs(m["valor"])
    sale = [f"{s}: lo anunciado no cabe en lo observado" for k, s in enumerate(T.SALIDAS) if not (dentro[0, 1 + k] or lejos[0, 1 + k] <= CERCA)]
    return sale + [f"{moneda} contradice en {s}" for g, moneda in enumerate(G.MONEDAS) for k, s in enumerate(T.SALIDAS)
                   if not dentro[1 + g, 1 + k] and lejos[1 + g, 1 + k] > LEJOS_MONEDA]


def cifra(m: dict, margen: str, *donde: int) -> dict:
    return {"valor": round(float(m["valor"][donde]), 5), margen: [round(float(m[x][donde]), 5) for x in ("li", "ls")]}


def puntua(valen: list[dict], h: int, cual: str, hasta: datetime) -> dict:
    """La nota de un plazo y un stop con las ventanas conocidas a `hasta`. `cumple` pide las cuatro combinaciones juntas y
    cada una por su lado."""
    suyos = de(valen, h, cual, hasta)
    crudas = {}
    for lado in T.LADOS:
        for ratio in RATIOS:
            c = [x for x in suyos if (x["lado"], x["ratio"]) == (lado, ratio)]
            crudas[lado, ratio] = (np.array([x["entrada_ts"].year * 12 + x["entrada_ts"].month for x in c]),
                                   np.array([G.MONEDAS.index(x["moneda"]) for x in c]), np.array([x["tabla"] for x in c]),
                                   np.array([x["referencia"] for x in c]), np.array([x["salio"] for x in c]))
    partes = []
    for (lado, ratio), x in crudas.items():
        m = medidas(*x, G.EXTRA[h][:3])
        pegas = reparos(m)
        partes.append({
            "lado": lado, "ratio": ratio, "n": m["n"], "meses": m["meses"], "brier_tabla": round(float(m["brier_tabla"]), 5),
            "brier_sin_sigma": round(float(m["brier_sin_sigma"]), 5), "diferencia": cifra(m, "ic99", 0, 0),
            "salidas": {s: {"anunciada": round(float(m["anunciada"][k]), 5), "observada": round(float(m["observada"][k]), 5),
                            "error": cifra(m, "ic99", 0, 1 + k)} for k, s in enumerate(T.SALIDAS)},
            "inclinacion": cifra(m, "ic99", 0, 4),
            "monedas": {x: {"diferencia": cifra(m, "ic99", 1 + g, 0), **{s: cifra(m, "ic99", 1 + g, 1 + k) for k, s in enumerate(T.SALIDAS)}}
                        for g, x in enumerate(G.MONEDAS)},
            "reparos": pegas, "pasa": not pegas})
    j = medidas_juntas(crudas)
    pegas = reparos_juntas(j)
    juntas = {"diferencia": cifra(j, "ic95", 0), "inclinacion": cifra(j, "ic95", 1), "ninguno": cifra(j, "ic95", 2), "reparos": pegas, "pasa": not pegas}
    return {"juntas": juntas, "partes": partes, "cumple": juntas["pasa"] and all(x["pasa"] for x in partes)}


# ---------------------------------------------------------------- el sello y la lectura
def huella_funciones(ruta: Path, nombres: tuple[str, ...]) -> str:
    """De app/toques.py solo se sella lo que usa la nota: su texto y su etiqueta pueden cambiar sin romperla."""
    crudo = ruta.read_text(encoding="utf-8")
    trozos = {n.name: ast.get_source_segment(crudo, n) for n in ast.parse(crudo).body if isinstance(n, ast.FunctionDef)}
    return hashlib.sha256("\n".join(trozos[n] for n in nombres).encode()).hexdigest()


def sello(sigma: dict) -> dict:
    def de(x: bytes) -> str:
        return hashlib.sha256(x).hexdigest()
    crudo = T.RUTA.read_bytes()
    return {"tabla": {"version": T.VERSION, "sha256": de(crudo)}, "cinta_de_la_tabla": json.loads(crudo)["fuente"]["ficheros"],
            "codigo": {"scripts/toques_nota.py": de(Path(__file__).read_bytes()), "scripts/toques_tabla.py": de(Path(G.__file__).read_bytes()),
                       "app/toques.py: vecinos, sin_solape": huella_funciones(Path(T.__file__), ("vecinos", "sin_solape"))},
            "sigma": sigma, "regla": REGLA, "regla_sha256": de(json.dumps(REGLA, sort_keys=True).encode())}


def comprueba_sello(carpeta: Path, sigma: dict) -> str | None:
    """None si todo es lo sellado; si no, que ha cambiado."""
    try:
        guardado = json.loads((carpeta / "sello.json").read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        return f"no hay sello que se pueda leer: {type(e).__name__}"
    actual = json.loads(json.dumps(sello(sigma)))
    distintos = [k for k in actual if not isinstance(guardado, dict) or guardado.get(k) != actual[k]]
    return f"no es lo que se selló ({', '.join(distintos)}): se lee desde la confirmación sellada" if distintos else None


def ruta_lectura(carpeta: Path, h: int, cual: str) -> Path:
    return carpeta / f"lectura-{h}h-{cual}.json"


EMPEZADA = "empezada y sin acabar"


def reserva(ruta: Path, lo_que_se_sabe: dict) -> dict:
    """Crea la lectura ANTES de calcular nada; FileExistsError si ya la hay. Devuelve lo que ha escrito."""
    escrito = lo_que_se_sabe | {"estado": EMPEZADA}
    with ruta.open("x", encoding="utf-8") as f:
        f.write(json.dumps(escrito, ensure_ascii=False) + "\n")
    return escrito


def empezada(ruta: Path) -> dict | None:
    """Lo que dejo escrito una lectura que se paro antes de guardar ninguna cifra; {} si se paro antes de escribir. None si es otra
    cosa: una lectura hecha, o un fichero que no se entiende y no se toca."""
    crudo = ruta.read_bytes()
    if not crudo.strip():
        return {}
    try:
        x = json.loads(crudo)
    except ValueError:
        return None
    return x if isinstance(x, dict) and x.get("estado") == EMPEZADA else None


def acaba(ruta: Path, lectura: dict) -> None:
    provisional = ruta.with_suffix(".tmp")
    provisional.write_text(json.dumps(lectura, ensure_ascii=False, indent=1, allow_nan=False) + "\n", encoding="utf-8")
    os.replace(provisional, ruta)


def informa(estudio: list[dict] | str, h: int, cual: str, hasta: datetime, tope: datetime) -> dict:
    """La nota con la sigma del estudio, que no decide. Nunca lanza: lo que falle, sea lo que sea, es «sin dato» con su motivo."""
    try:
        if isinstance(estudio, str):
            return {"decide": False, "disponible": False, "motivo": f"sin dato: {estudio}"}
        nota = puntua(filtra(estudio, tope)[0], h, cual, hasta)
        json.dumps(nota, allow_nan=False)
        return {"decide": False, "disponible": True, **nota}
    except Exception as e:
        return {"decide": False, "disponible": False, "motivo": f"sin dato: no se pudo puntuar con la σ del estudio ({type(e).__name__}: {e})"}


def lee(por_sigma: dict[str, list[dict] | str], carpeta: Path, ahora: datetime, comun: dict) -> tuple[list[str], int]:
    """Lee los plazos y stops que toquen y deja un fichero por cada uno. `por_sigma`: los casos con la sigma que se sirve y con la
    del estudio (o por que no los hay). Devuelve lo que dice y cuantas se han quedado sin acabar, que se acaban en otra vuelta."""
    candado = os.open(carpeta, os.O_RDONLY)
    try:
        fcntl.flock(candado, fcntl.LOCK_EX | fcntl.LOCK_NB)              # lo suelta el sistema, tambien si el proceso muere
    except BlockingIOError:
        os.close(candado)
        return ["otra lectura está en marcha: no se empieza una segunda"], 1
    try:
        tope = min(ahora, LIMITE)
        valen, fuera = filtra(por_sigma[SIGMA_SERVIDA], tope)
        dice, a_medias = [], 0
        for h, cual in ((h, cual) for h in MINIMOS for cual in CUALES):
            quien = f"{h} h, stop {cual} ({100 * G.stops(h)[cual]:.2f} %)".replace(".", ",")
            try:
                dice.append(f"{quien}: {_lee_una(valen, fuera, por_sigma['estudio'], carpeta, ahora, h, cual, comun)}")
            except Exception as e:                                       # la reserva queda y no hay cifras: se acaba en otra vuelta
                a_medias += 1
                dice.append(f"{quien}: SIN ACABAR, {type(e).__name__}: {e}. No se ha perdido: se acaba al volver a correr")
        return dice + [f"{h} h: no se podrá comprobar; no se lee" for h in T.NO_COMPROBABLES], a_medias
    finally:
        os.close(candado)


def _lee_una(valen: list[dict], fuera: dict, estudio: list[dict] | str, carpeta: Path, ahora: datetime, h: int, cual: str, comun: dict) -> str:
    ruta, tope, antes = ruta_lectura(carpeta, h, cual), min(ahora, LIMITE), None
    if ruta.exists():
        antes = empezada(ruta)
        if antes is None:
            return f"ya leída; no hay segunda lectura ({ruta.name})"
    hasta = datetime.fromisoformat(antes["hasta"]) if antes and antes.get("hasta") else corte(valen, h, cual, ahora)
    if hasta is None and ahora < LIMITE:
        n, meses = cuentas(valen, h, cual, tope)
        return f"sin dato, {n} ventanas de {MINIMOS[h]} por moneda y {meses} meses de {MESES_MINIMOS[h]}; se prorroga mes a mes hasta el {LIMITE:%Y-%m-%d}"
    base = {"horizonte_h": h, "cual": cual, "stop_log": G.stops(h)[cual], "momento": ahora.isoformat(), "hasta": hasta and hasta.isoformat(), **comun}
    if antes is None:
        reserva(ruta, base)
    else:                                                                # lo que habia de aquella vuelta queda dicho
        base["empezada_antes"] = {k: antes.get(k) for k in ("momento", "hasta", "huellas_cinta")}
    n, meses = cuentas(valen, h, cual, hasta or tope)
    base |= {"n_por_moneda": n, "n_minimo": MINIMOS[h], "meses": meses, "meses_minimo": MESES_MINIMOS[h], "fuera": fuera}
    if hasta is None:
        acaba(ruta, base | {"estado": "SIN CALIBRAR para siempre", "cumple": None, "motivo": f"no llegó a {MINIMOS[h]} ventanas por moneda en {MESES_MINIMOS[h]} meses"})
        return "SIN CALIBRAR para siempre, no llegó al mínimo"
    lectura = base | {"estado": "leída", **puntua(valen, h, cual, hasta)}
    acaba(ruta, lectura | {"con_la_sigma_del_estudio": {"decide": False, "disponible": False, "motivo": "sin dato: la lectura se paró antes de calcularla"}})
    dice = f"leída, {'cumple' if lectura['cumple'] else 'no cumple'}"    # desde aqui lo que decide esta guardado
    try:
        acaba(ruta, lectura | {"con_la_sigma_del_estudio": informa(estudio, h, cual, hasta, tope)})
    except Exception as e:
        dice += f"; la línea que informa no se pudo guardar ({type(e).__name__}: {e})"
    return dice


def bandas(carpeta: Path) -> dict[int, tuple[float, float] | None]:
    """Por plazo, del menor al mayor de los stops que han pasado: lo que iria en app/toques.py BANDAS."""
    sale: dict[int, tuple[float, float] | None] = dict.fromkeys(T.NO_COMPROBABLES)
    for h in MINIMOS:
        pasan = []
        for cual, x in G.stops(h).items():
            ruta = ruta_lectura(carpeta, h, cual)
            if ruta.exists() and empezada(ruta) is None and json.loads(ruta.read_text(encoding="utf-8")).get("cumple") is True:
                pasan.append(x)
        sale[h] = (min(pasan), max(pasan)) if pasan else None
    return sale


def main(argv: list[str] | None = None, ahora: datetime | None = None, carpeta: Path = CARPETA) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--cinta", type=Path, default=G.CINTA)
    p.add_argument("--sella", action="store_true")
    p.add_argument("--comprueba-sello", action="store_true")
    p.add_argument("--puntua", action="store_true")
    a = p.parse_args(argv)
    ahora = ahora or datetime.now(UTC)

    def no(motivo: str) -> int:
        print(f"NO MEDIDO: {motivo}")
        return 2
    V, sigma = volatilidad_servida()
    if a.sella:
        if ahora >= DESDE:
            return no(f"ya hay datos que se podrían mirar: no se sella desde el {DESDE:%Y-%m-%d}")
        if V is None:                                                    # nunca con la sigma de otro sello: despues no se podria leer
            return no(f"no se sella: {sigma['motivo']}")
        if not (tabla := T.carga())["disponible"]:
            return no(f"no se sella: {tabla['motivo']}")
        G.escribe_fichero(carpeta / "sello.json", json.dumps(sello(sigma), ensure_ascii=False, indent=1) + "\n")
        print(f"sellado con los pesos {sigma['version']}, sha256 {sigma['coeficientes_sha256']}")
        return 0
    if a.comprueba_sello:
        malo = sigma["motivo"] if V is None else comprueba_sello(carpeta, sigma)
        print(f"EL SELLO NO VALE: {malo}" if malo else "el sello es el de este árbol")
        return 1 if malo else 0
    if not a.puntua:
        p.error("falta --puntua, --sella o --comprueba-sello")
    if ahora < PRIMERA:
        return no(f"cada plazo se lee una sola vez, desde el {PRIMERA:%Y-%m-%d}; a {' y '.join(map(str, T.NO_COMPROBABLES))} horas no se podrá comprobar")
    if V is None:
        return no(sigma["motivo"])
    if (malo := comprueba_sello(carpeta, sigma)):
        return no(malo)
    hasta = max(t for t in fines_de_mes() if t <= ahora)
    tabla, primer_dia = json.loads(T.RUTA.read_bytes()), (DESDE - G.ORIGEN).days
    servida, estudio, huellas, sin_contar = [], [], {}, {}
    for m in G.MONEDAS:
        cinta = G.lee_cinta(a.cinta, m, hasta)
        if len(cinta["c"]) < (hasta - G.ORIGEN) / timedelta(minutes=1):
            return no(f"la cinta de {m} no llega al {hasta:%Y-%m-%d}")
        huellas[m] = hashlib.sha256(b"".join(cinta[k].tobytes() for k in "ohlc")).hexdigest()
        malos = np.flatnonzero(dias_malos(minutos_con_precio(cinta, (hasta - G.ORIGEN).days), *lee_dias(a.cinta, m, hasta)))
        sin_contar[m] = [G.texto(d * G.DIA)[:10] for d in malos if d >= primer_dia]
        servida += casos(cinta, m, prevista_servida(V, cinta["c"], m, primer_dia), malos, tabla)
        try:                                                             # la linea que informa no puede impedir la que decide
            if isinstance(estudio, list):
                estudio += casos(cinta, m, G.modelo(G.dias(G.varianza_5m(cinta["c"]), 0), 0), malos, tabla)
        except Exception as e:
            estudio = f"la σ del estudio falló con {m} ({type(e).__name__}: {e})"
    dice, a_medias = lee({SIGMA_SERVIDA: servida, "estudio": estudio}, carpeta, ahora, {"cinta": str(a.cinta), "huellas_cinta": huellas, "dias_sin_contar": sin_contar,
                                                                                        "regla_sha256": sello(sigma)["regla_sha256"]})
    print("\n".join(dice))
    print("stops comprobados por plazo, en logaritmo del precio (app/toques.py BANDAS):", bandas(carpeta))
    return 1 if a_medias else 0


if __name__ == "__main__":
    raise SystemExit(main())
