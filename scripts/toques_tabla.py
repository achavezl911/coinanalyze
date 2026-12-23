"""LA TABLA DE OBJETIVO ANTES QUE STOP (M2): hace config/volatilidad/toques-3.json, byte a byte, desde la cinta publica.

    <python con duckdb y numpy> scripts/toques_tabla.py --salida config/volatilidad/toques-3.json
    <python con duckdb y numpy> scripts/toques_tabla.py --comprueba     # la rehace y la compara con la del repo

Para cambiar la del repo la orden es scripts/toques_cierra.py, que ademas pone su huella y rehace el sello.

Las velas de 1 min son las del perpetuo de Binance en /datos/derivados/v2; solo la lectura usa duckdb, y el calculo solo
numpy. La lee app/toques.py, que explica que es y que no es: aqui esta como se cuenta.

EL MINUTO SIN PRECIO: la cinta sale de las operaciones, y donde faltan no hay precio. Entonces los cuatro -apertura, maximo,
minimo y cierre- son los de la vela que publico Binance (<cinta>/precio_vela/datos.parquet), siempre los cuatro juntos y
nunca en lugar de uno que la cinta tenga. El volumen no se toca: sigue faltando. Sin ese fichero no se rellena nada, y la
tabla dice cuantos minutos salieron de alli (fuente.minutos_de_la_vela_publicada).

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

LA REJILLA: 22 pasos de stop, de 0,1 a 4 sigmas, y 26 de objetivo, los mismos y cuatro mas hasta 8. Cada uno es entre un
17 y un 25 % mayor que el anterior: crecen en proporcion porque la frecuencia depende del cociente entre distancias, y un
paso fijo de 0,17 dejaria sin detalle los stops cortos. Lleva el 1 y el 2 exactos, que son las celdas del estudio.

EL MARGEN: remuestrear G meses da un intervalo estrecho en una cantidad conocida (la varianza de G datos se queda en
(G - 1) / G y los extremos son los de una normal). Cada mitad, de la frecuencia al extremo, se ensancha por
raiz(G / (G - 1)) x t(0,975; G - 1) / 1,96. No basta: remuestrear meses los trata como sueltos, y los errores de la sigma
duran mas de un mes. Por eso cada mitad se multiplica ademas por EXTRA, un factor fijo por plazo y cifra: el menor, de 0,05
en 0,05, con el que el margen contiene la verdad al menos el 94 % de las veces con 16 y con 45 meses, en todas las celdas
juntas y en las corrientes (USUALES), en un paseo sin deriva cuya volatilidad recuerda lo que la de la cinta
(scripts/toques_simula.py, el paseo «dura»). Se fijo con el paseo, nunca con las cuentas de la cinta.
La cinta solo puede quitar: UN ANO CONTRA TODOS. Cada 12 meses de cada moneda dan su margen, y se mira cuantas veces
contiene la media de todos los anos. La cifra que no llegue al 90 % a un plazo se queda sin margen a ese plazo, con su motivo.
Lo que cubre va en la tabla (COBERTURA): la menor de las que dan los dos paseos, medida a cada plazo con los
meses que tienen sus bloques (scripts/toques_simula.py MESES_TABLA). `contraste_m2` conserva el metodo del
estudio, sin ensanchar, porque su trabajo es compararse con M2.tsv; con otra cinta la diferencia se dice y no decide.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
import os
import sys
from datetime import UTC, datetime, timedelta
from functools import lru_cache
from pathlib import Path

import numpy as np

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))
from app import toques as T  # noqa: E402

# Lo que cubre de verdad el margen, en %, medido con scripts/toques_simula.py --cobertura (ver alli el paseo y las historias)
COBERTURA: dict = {
    "paseo": "dos paseos sin deriva con la volatilidad de la cinta (scripts/toques_simula.py): % de los márgenes dados que contienen la frecuencia verdadera, el menor de los dos; peor_celda, el de la peor distancia",
    "historias": {"dura": 600, "exacto": 600},
    "medidas": {
        "16": {
            "216": {"objetivo": 96.2, "stop": 96.2, "ninguno": 95.6, "diferencia": 95.3, "peor_celda": 93.7},
        },
        "17": {
            "4": {"objetivo": 95.6, "stop": 95.6, "ninguno": 94.8, "diferencia": 96.2, "peor_celda": 91.5},
            "8": {"objetivo": 95.6, "stop": 95.6, "ninguno": 95.4, "diferencia": 96.2, "peor_celda": 93.2},
            "24": {"objetivo": 95.1, "stop": 95.1, "ninguno": 95.5, "diferencia": 96.2, "peor_celda": 94.1},
            "72": {"objetivo": 95.1, "stop": 95.1, "ninguno": 95.3, "diferencia": 95.1, "peor_celda": 94.0},
        },
        "38": {
            "216": {"objetivo": 94.8, "stop": 94.8, "ninguno": 94.2, "diferencia": 95.2, "peor_celda": 92.6},
        },
        "39": {
            "24": {"objetivo": 94.6, "stop": 94.6, "ninguno": 94.8, "diferencia": 95.2, "peor_celda": 92.8},
            "72": {"objetivo": 94.4, "stop": 94.4, "ninguno": 94.4, "diferencia": 94.1, "peor_celda": 92.4},
        },
        "40": {
            "4": {"objetivo": 94.5, "stop": 94.5, "ninguno": 93.6, "diferencia": 95.5, "peor_celda": 91.0},
            "8": {"objetivo": 94.3, "stop": 94.3, "ninguno": 94.2, "diferencia": 95.6, "peor_celda": 92.5},
        },
        "47": {
            "216": {"objetivo": 95.3, "stop": 95.3, "ninguno": 94.6, "diferencia": 95.5, "peor_celda": 92.3},
        },
        "48": {
            "24": {"objetivo": 94.5, "stop": 94.5, "ninguno": 94.6, "diferencia": 95.6, "peor_celda": 91.8},
            "72": {"objetivo": 94.4, "stop": 94.4, "ninguno": 94.4, "diferencia": 94.7, "peor_celda": 92.8},
        },
        "49": {
            "4": {"objetivo": 94.7, "stop": 94.7, "ninguno": 94.0, "diferencia": 96.1, "peor_celda": 90.3},
            "8": {"objetivo": 94.8, "stop": 94.8, "ninguno": 94.5, "diferencia": 95.9, "peor_celda": 92.5},
            "216": {"objetivo": 95.5, "stop": 95.5, "ninguno": 94.7, "diferencia": 95.6, "peor_celda": 92.2},
        },
        "50": {
            "24": {"objetivo": 94.8, "stop": 94.8, "ninguno": 95.2, "diferencia": 96.0, "peor_celda": 92.8},
            "72": {"objetivo": 94.6, "stop": 94.6, "ninguno": 94.7, "diferencia": 95.1, "peor_celda": 92.8},
        },
        "51": {
            "4": {"objetivo": 94.9, "stop": 94.9, "ninguno": 94.3, "diferencia": 96.3, "peor_celda": 91.0},
            "8": {"objetivo": 94.9, "stop": 94.9, "ninguno": 94.9, "diferencia": 96.2, "peor_celda": 92.5},
        },
    },
    # la de cada paseo: [en todas las celdas, en las corrientes]
    "por_paseo": {
        "dura": {
            "16": {
                "216": {"objetivo": [96.2, 96.2], "stop": [96.2, 96.2], "ninguno": [97.1, 95.6], "diferencia": [95.5, 96.3], "peor_celda": 93.7},
            },
            "17": {
                "4": {"objetivo": [97.3, 95.6], "stop": [96.9, 95.6], "ninguno": [96.5, 94.8], "diferencia": [96.2, 96.5], "peor_celda": 91.5},
                "8": {"objetivo": [96.9, 95.6], "stop": [96.6, 95.6], "ninguno": [97.1, 95.4], "diferencia": [96.3, 96.5], "peor_celda": 93.2},
                "24": {"objetivo": [96.2, 95.1], "stop": [96.1, 95.1], "ninguno": [97.3, 95.5], "diferencia": [96.2, 96.5], "peor_celda": 94.1},
                "72": {"objetivo": [95.8, 95.1], "stop": [95.8, 95.1], "ninguno": [96.9, 95.3], "diferencia": [95.4, 95.4], "peor_celda": 94.2},
            },
            "38": {
                "216": {"objetivo": [95.9, 94.8], "stop": [95.8, 94.8], "ninguno": [96.4, 94.2], "diferencia": [95.4, 95.2], "peor_celda": 92.6},
            },
            "39": {
                "24": {"objetivo": [95.8, 94.6], "stop": [95.6, 94.6], "ninguno": [97.0, 94.8], "diferencia": [95.6, 95.2], "peor_celda": 92.8},
                "72": {"objetivo": [95.2, 94.4], "stop": [95.0, 94.4], "ninguno": [96.5, 94.4], "diferencia": [94.5, 94.1], "peor_celda": 92.4},
            },
            "40": {
                "4": {"objetivo": [97.1, 94.5], "stop": [96.7, 94.5], "ninguno": [96.4, 93.6], "diferencia": [95.7, 95.5], "peor_celda": 91.0},
                "8": {"objetivo": [96.6, 94.3], "stop": [96.2, 94.3], "ninguno": [96.8, 94.2], "diferencia": [95.6, 95.6], "peor_celda": 92.5},
            },
            "47": {
                "216": {"objetivo": [96.3, 95.3], "stop": [96.2, 95.3], "ninguno": [96.5, 94.6], "diferencia": [95.8, 95.5], "peor_celda": 92.3},
            },
            "48": {
                "24": {"objetivo": [96.0, 94.5], "stop": [95.7, 94.5], "ninguno": [96.9, 94.6], "diferencia": [96.1, 95.6], "peor_celda": 91.8},
                "72": {"objetivo": [95.5, 94.4], "stop": [95.4, 94.4], "ninguno": [96.7, 94.4], "diferencia": [95.0, 94.7], "peor_celda": 92.8},
            },
            "49": {
                "4": {"objetivo": [97.2, 94.7], "stop": [96.8, 94.7], "ninguno": [96.4, 94.0], "diferencia": [96.2, 96.1], "peor_celda": 90.3},
                "8": {"objetivo": [96.9, 94.8], "stop": [96.5, 94.8], "ninguno": [96.9, 94.5], "diferencia": [96.2, 95.9], "peor_celda": 92.5},
                "216": {"objetivo": [96.2, 95.5], "stop": [96.1, 95.5], "ninguno": [96.6, 94.7], "diferencia": [95.7, 95.7], "peor_celda": 92.2},
            },
            "50": {
                "24": {"objetivo": [95.9, 94.8], "stop": [95.7, 94.8], "ninguno": [97.2, 95.2], "diferencia": [96.1, 96.0], "peor_celda": 92.8},
                "72": {"objetivo": [95.5, 94.6], "stop": [95.4, 94.6], "ninguno": [96.7, 94.7], "diferencia": [95.1, 95.2], "peor_celda": 92.8},
            },
            "51": {
                "4": {"objetivo": [97.3, 94.9], "stop": [96.9, 94.9], "ninguno": [96.5, 94.3], "diferencia": [96.3, 96.4], "peor_celda": 91.0},
                "8": {"objetivo": [97.0, 94.9], "stop": [96.5, 94.9], "ninguno": [97.0, 94.9], "diferencia": [96.2, 96.2], "peor_celda": 92.5},
            },
        },
        "exacto": {
            "16": {
                "216": {"objetivo": [96.3, 96.6], "stop": [96.4, 96.6], "ninguno": [98.0, 97.6], "diferencia": [95.3, 96.0], "peor_celda": 93.8},
            },
            "17": {
                "4": {"objetivo": [99.1, 99.3], "stop": [99.1, 99.3], "ninguno": [99.7, 99.7], "diferencia": [96.2, 96.4], "peor_celda": 95.5},
                "8": {"objetivo": [98.3, 98.6], "stop": [98.3, 98.6], "ninguno": [99.5, 99.6], "diferencia": [96.2, 96.2], "peor_celda": 95.1},
                "24": {"objetivo": [96.9, 96.8], "stop": [96.9, 96.8], "ninguno": [98.6, 98.6], "diferencia": [96.2, 96.3], "peor_celda": 95.3},
                "72": {"objetivo": [96.0, 96.0], "stop": [96.1, 96.0], "ninguno": [97.8, 97.7], "diferencia": [95.1, 95.4], "peor_celda": 94.0},
            },
            "38": {
                "216": {"objetivo": [96.5, 96.4], "stop": [96.5, 96.4], "ninguno": [97.7, 97.6], "diferencia": [95.8, 96.0], "peor_celda": 93.9},
            },
            "39": {
                "24": {"objetivo": [96.9, 96.9], "stop": [96.9, 96.9], "ninguno": [98.6, 98.6], "diferencia": [96.4, 96.5], "peor_celda": 95.2},
                "72": {"objetivo": [96.3, 96.4], "stop": [96.3, 96.4], "ninguno": [98.1, 98.1], "diferencia": [95.5, 95.9], "peor_celda": 93.9},
            },
            "40": {
                "4": {"objetivo": [99.3, 99.4], "stop": [99.3, 99.4], "ninguno": [99.8, 99.8], "diferencia": [96.2, 96.6], "peor_celda": 94.5},
                "8": {"objetivo": [98.4, 98.7], "stop": [98.4, 98.7], "ninguno": [99.6, 99.5], "diferencia": [96.4, 96.7], "peor_celda": 94.7},
            },
            "47": {
                "216": {"objetivo": [96.4, 96.1], "stop": [96.3, 96.1], "ninguno": [97.7, 97.7], "diferencia": [95.7, 95.7], "peor_celda": 94.6},
            },
            "48": {
                "24": {"objetivo": [96.9, 96.9], "stop": [96.9, 96.9], "ninguno": [98.8, 98.9], "diferencia": [96.5, 96.8], "peor_celda": 95.3},
                "72": {"objetivo": [96.3, 96.2], "stop": [96.3, 96.2], "ninguno": [98.2, 98.2], "diferencia": [95.5, 95.7], "peor_celda": 93.5},
            },
            "49": {
                "4": {"objetivo": [99.3, 99.5], "stop": [99.3, 99.5], "ninguno": [99.8, 99.8], "diferencia": [96.4, 96.3], "peor_celda": 94.8},
                "8": {"objetivo": [98.5, 98.8], "stop": [98.5, 98.8], "ninguno": [99.6, 99.7], "diferencia": [96.4, 96.7], "peor_celda": 94.7},
                "216": {"objetivo": [96.4, 96.1], "stop": [96.4, 96.1], "ninguno": [97.6, 97.7], "diferencia": [95.7, 95.6], "peor_celda": 94.5},
            },
            "50": {
                "24": {"objetivo": [97.0, 97.1], "stop": [97.0, 97.1], "ninguno": [98.9, 99.0], "diferencia": [96.7, 97.2], "peor_celda": 95.5},
                "72": {"objetivo": [96.4, 96.6], "stop": [96.4, 96.6], "ninguno": [98.2, 98.3], "diferencia": [95.5, 96.2], "peor_celda": 93.7},
            },
            "51": {
                "4": {"objetivo": [99.3, 99.5], "stop": [99.3, 99.4], "ninguno": [99.8, 99.8], "diferencia": [96.4, 96.3], "peor_celda": 94.2},
                "8": {"objetivo": [98.6, 98.9], "stop": [98.6, 98.9], "ninguno": [99.7, 99.7], "diferencia": [96.5, 96.8], "peor_celda": 94.0},
            },
        },
    },
}

CINTA = Path("/datos/derivados/v2")
PUBLICADAS = "precio_vela/datos.parquet"
M2 = RAIZ / "investigacion" / "2026-12-revision" / "M2.tsv"
MONEDAS = ("BTC", "ETH", "SOL")
HORIZONTES = (4, 8, 24, 72, 216)
FASES = (0, 6, 12, 18)
PASOS_STOP = (0.1, 0.12, 0.14, 0.17, 0.2, 0.24, 0.28, 0.34, 0.4, 0.48, 0.57, 0.67, 0.8, 1.0, 1.2, 1.4, 1.7, 2.0, 2.4, 2.8, 3.4, 4.0)
PASOS = (*PASOS_STOP, 4.8, 5.6, 6.8, 8.0)         # los del objetivo: el doble de 2,4, 2,8, 3,4 y 4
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
STOP_DUENO = 0.025                               # y la otra: 2,5 %, a cualquier plazo, dentro de los stops del dueno (1,5 a 5 %)
USUALES = (0.57, 0.8, 1.2, 1.7)                  # las distancias corrientes, de 0,5 a 2 sigmas: 16 celdas
CIFRAS = (*T.SALIDAS, "diferencia")
# Lo que se ensancha ademas cada mitad, por plazo y cifra (CIFRAS): ver EL MARGEN
EXTRA = {4: (1.4, 1.4, 1.7, 1.05), 8: (1.25, 1.25, 1.55, 1.05), 24: (1.1, 1.1, 1.3, 1.05), 72: (1.05, 1.05, 1.2, 1.0), 216: (1.05, 1.05, 1.15, 1.0)}
CASOS, SEMILLA_CASOS = 500, 20261222
LEJOS, SEMILLA_LEJOS = "de_4_a_8", 20261223       # otros 500 casos, con el objetivo en la parte nueva de la rejilla
CERCA = "hasta_4"
Z95, Z99 = 1.96, 2.576
A_MEDIAS = ".a-medias"                            # como acaba un fichero que se esta escribiendo


def stops(h: int) -> dict[str, float]:
    """Los dos stops que puntua la nota a ese plazo, en logaritmo del precio."""
    return {"escalado": BARRERA_FIJA * math.sqrt(h / 24), "fijo": STOP_DUENO}


def fijas(h: int) -> np.ndarray:
    """Las cuatro barreras fijas de la nota: cada stop y su doble, que es el objetivo 2:1."""
    return np.array([r * x for x in stops(h).values() for r in (1, 2)])


def minuto(fecha: str) -> int:
    return int((datetime.fromisoformat(fecha).replace(tzinfo=UTC) - ORIGEN) / timedelta(minutes=1))


def texto(m: int) -> str:
    return (ORIGEN + timedelta(minutes=int(m))).strftime("%Y-%m-%dT%H:%MZ")


# ---------------------------------------------------------------- la cinta
def lee_cinta(raiz: Path, moneda: str, fin: datetime = FIN, publicados: dict | None = None) -> dict:
    """{o, h, l, c}: un valor por minuto desde ORIGEN; NaN = sin precio. Solo velas completas y conocidas a su cierre; donde no la hay,
    la publicada. En `publicados[moneda]`, cuantos minutos salen de ella."""
    import duckdb

    con = duckdb.connect(config={"threads": 4, "memory_limit": "6GB"})
    a, b = int(ORIGEN.timestamp()), int(fin.timestamp())
    minuto_ = f"(epoch(ts)::bigint - {a}) // 60 m"
    cuatro = {"apertura": "o", "maximo": "h", "minimo": "l", "cierre": "c"}
    completa = "cobertura = 1 and conocido_ts = ts + interval '1 minute'"           # lo demas deja su minuto, sin precio

    def velas(consulta: str) -> tuple[np.ndarray, np.ndarray]:
        v = con.execute(f"{consulta} and epoch(ts) >= {a} and epoch(ts) < {b} order by ts").fetchnumpy()
        return np.asarray(v["m"]), np.stack([np.ma.filled(np.ma.asarray(v[k], dtype=float), np.nan) for k in "ohlc"])
    m, x = velas(f"""select {minuto_}, {', '.join(f'case when {completa} then {k} end {v}' for k, v in cuatro.items())}
                     from '{raiz}/velas_1m/bolsa=binance/mercado=perpetuo/simbolo={moneda}/*/*.parquet' where true""")
    otra = Path(raiz) / PUBLICADAS
    mp, xp = velas(f"""select {minuto_}, {', '.join(f'{k} {v}' for k, v in cuatro.items())} from '{otra}' where bolsa = 'binance' and mercado = 'perpetuo' and simbolo = '{moneda}'
                       and fuente = 'binance_klines_1m'""") if otra.exists() else (m[:0], x[:, :0])
    m, x, n = con_publicadas(m, x, mp, xp)
    if publicados is not None:
        publicados[moneda] = n
    return coloca(m, dict(zip("ohlc", x, strict=True)))


def con_publicadas(m: np.ndarray, x: np.ndarray, mp: np.ndarray, xp: np.ndarray) -> tuple[np.ndarray, np.ndarray, int]:
    """La cinta (minutos y sus cuatro precios, (4, minutos)) con los de la vela publicada en los minutos en que le falta alguno: los
    cuatro de un sitio o los cuatro del otro. Tambien los minutos que la cinta no trae. Una vela publicada a medias, o con el maximo y el
    minimo que no encierran a los otros dos, no es un precio. El tercero es cuantos se han usado."""
    for quien, t in (("la cinta", m), ("la vela publicada", mp)):
        if len(t) and (np.diff(t) <= 0).any():
            raise ValueError(f"{quien} trae minutos repetidos o en desorden")
    if not len(m):
        return m, x, 0
    o, hi, lo, c = xp
    vale = np.isfinite(xp).all(0) & (lo > 0) & (lo <= np.minimum(o, c)) & (hi >= np.maximum(o, c))
    con_precio = m[np.isfinite(x).all(0)]
    usa = vale & ~np.isin(mp, con_precio)
    todos = np.union1d(m, mp[usa])
    sale = np.full((4, len(todos)), np.nan)
    sale[:, np.searchsorted(todos, m)] = x
    sale[:, np.searchsorted(todos, mp[usa])] = xp[:, usa]
    return todos, sale, int(usa.sum())


def ficheros(raiz: Path) -> str:
    """Los ficheros de la cinta que usa la tabla, uno por linea: ruta, bytes y sha256. Su huella es la de este texto."""
    raiz, lineas = Path(raiz), []
    for m in MONEDAS:
        lineas += sorted((raiz / "velas_1m/bolsa=binance/mercado=perpetuo" / f"simbolo={m}").glob("*/*.parquet"))
    lineas += [x for x in [raiz / PUBLICADAS] if x.exists()]
    return "".join(f"{x.relative_to(raiz)}\t{len(crudo)}\t{hashlib.sha256(crudo).hexdigest()}\n" for x in lineas for crudo in [x.read_bytes()])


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


def regresores(y: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """El logaritmo de la varianza de cada dia y, por fila, lo que se sabia al empezarlo: 1, ayer y las medias de 7 y 30."""
    with np.errstate(invalid="ignore", divide="ignore"):
        z = np.log(np.where(y > 0, y, np.nan))
    n = len(z)
    X = np.full((n, 4), np.nan)
    X[:, 0] = 1
    for j, k in enumerate((1, 7, 30), 1):
        for i in range(k, n):
            X[i, j] = z[i - k:i].mean()
    return z, X


def ajuste(z: np.ndarray, X: np.ndarray, i: int) -> np.ndarray | None:
    """Los pesos con los que se pronostica desde el dia `i`: de los dias hasta i - PURGA, incluido. None si no hay 365."""
    j = np.flatnonzero((np.isfinite(X).all(1) & np.isfinite(z))[:max(0, i - PURGA + 1)])
    return np.linalg.lstsq(X[j], z[j], rcond=None)[0] if len(j) >= 365 else None


def camino(z30: np.ndarray, w: np.ndarray) -> tuple[float, float, float]:
    """La varianza de 1, 3 y 9 dias desde los logaritmos de los 30 anteriores: cada prevision entra en la siguiente."""
    x = list(z30)
    for _ in range(9):
        x.append(w[0] + w[1] * x[-1] + w[2] * sum(x[-7:]) / 7 + w[3] * sum(x[-30:]) / 30)
    f = np.exp(x[-9:])
    return f[0], f[:3].sum(), f.sum()


def modelo(y: np.ndarray, fase: int) -> np.ndarray:
    """(dias, 3): la varianza prevista para 1, 3 y 9 dias al empezar cada dia, solo con los dias anteriores. NaN = sin ella."""
    z, X = regresores(y)
    sale = np.full((len(z), 3), np.nan)
    mes_ajuste, w = None, None
    for i in np.flatnonzero(np.isfinite(X).all(1)):
        t = ORIGEN + timedelta(days=int(i), hours=fase)
        if mes_ajuste != (t.year, t.month):
            nuevos = ajuste(z, X, int(i))
            if nuevos is None:
                continue
            w, mes_ajuste = nuevos, (t.year, t.month)
        sale[i] = camino(z[i - 30:i], w)
    return sale


def sigma_del_plazo(prevista: np.ndarray, h: int) -> np.ndarray:
    v = prevista[:, 0] * h / 24 if h <= 24 else prevista[:, {72: 1, 216: 2}[h]]
    return np.sqrt(v)


# ---------------------------------------------------------------- las ventanas
def primeros(fav: np.ndarray, barreras: np.ndarray) -> np.ndarray:
    """El primer minuto en que el recorrido llega a cada barrera (llegar justo cuenta); len(fav) si no llega."""
    return np.searchsorted(np.maximum.accumulate(fav), barreras, side="left")


def ventanas(cinta: dict, moneda: str, h: int, fase: int, prevista: np.ndarray, rv: np.ndarray, pasos: np.ndarray,
             fijas: np.ndarray, malos: set[int] | None = None) -> dict:
    """Todas las ventanas de una fase: inicio, sigma, si se puede usar y el minuto en que toca cada barrera arriba y abajo.
    `pasos` va en sigmas y `fijas` en logaritmo del precio; `malos`, los dias (desde ORIGEN) que no cuentan. motivo: '' (se puede contar), 'sin_precio' o 'sin_sigma'."""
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
    malos = {minuto(x) // DIA for x in DIAS_MALOS[moneda]} if malos is None else malos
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
@lru_cache(maxsize=32)
def pesos(k: int) -> np.ndarray:
    """Los de base.py del estudio: 10.000 remuestreos de k meses, semilla 32052."""
    return np.random.default_rng(32052).multinomial(k, [1 / k] * k, 10000).astype(float)


def meses(inicios: np.ndarray) -> np.ndarray:
    t = np.datetime64(ORIGEN.replace(tzinfo=None), "m") + inicios.astype("timedelta64[m]")
    return t.astype("datetime64[M]").astype(int)


def margenes(suma: np.ndarray, n: np.ndarray, w: np.ndarray, colas: tuple = (.025, .975)) -> np.ndarray:
    """(2, celdas): el 95 % de la media, suma/n, remuestreando meses (una fila por mes). El del estudio, sin ensanchar."""
    return np.quantile((w @ suma) / (w @ n), colas, axis=0)


def t_student(p: float, gl: int) -> float:
    """El valor que deja P(|t| < valor) = p con `gl` grados enteros: la suma finita exacta (Abramowitz y Stegun 26.7.3 y 4)."""
    def dentro(t: float) -> float:
        a = math.atan(t / math.sqrt(gl))
        s, c, suma, termino = math.sin(a), math.cos(a), 0.0, 1.0
        for k in range(gl % 2, gl - 1, 2):                               # potencias de c: 1, 3, 5... o 0, 2, 4...
            if k > 1:
                termino *= (k - 1) / k
            suma += termino * c ** k
        return (a + s * suma) * 2 / math.pi if gl % 2 else s * suma
    lo, hi = 0.0, 1e5
    for _ in range(200):
        t = (lo + hi) / 2
        lo, hi = (t, hi) if dentro(t) < p else (lo, t)
    return (lo + hi) / 2


def factor(k: int, nivel: float = .95) -> float:
    """Lo que se ensancha cada mitad de un margen hecho remuestreando k meses."""
    if k < 2:
        raise ValueError("con un solo mes no hay margen")
    return math.sqrt(k / (k - 1)) * t_student(nivel, k - 1) / {.95: Z95, .99: Z99}[nivel]


def ensanches(k: int, h: int) -> tuple[float, ...]:
    """Por cifra (CIFRAS), lo que se ensancha a ese plazo un margen de k meses: por los que son y por lo que dura el error."""
    return tuple(factor(k) * x for x in EXTRA[h])


def ensancha(centro: np.ndarray, extremos: np.ndarray, f: float, suelo: float, techo: float) -> np.ndarray:
    """(2, celdas): cada mitad, del centro a su extremo, por `f`, sin salir de lo que la cifra puede valer."""
    return np.clip(centro + (extremos - centro) * f, suelo, techo)


def por_mes(x: np.ndarray, m: np.ndarray) -> np.ndarray:
    """(meses, celdas): las cuentas de cada mes, con las ventanas ya en orden de fecha."""
    return np.add.reduceat(x.astype(float), np.flatnonzero(np.r_[True, m[1:] != m[:-1]]), axis=0)


def saldos(v: dict, vale: np.ndarray, lado: str, d_obj: np.ndarray, d_stop: np.ndarray, tp: np.ndarray, sl: np.ndarray) -> np.ndarray:
    """El resultado simple de cada ventana -el objetivo, el stop, o el cierre del plazo si no toca- entre objetivo + stop."""
    s, signo = v["sigma"][vale][:, None], T.LADOS[lado]
    gana, pierde = np.abs(np.expm1(signo * d_obj * s)), np.abs(np.expm1(-signo * d_stop * s))
    return np.where(tp, gana, np.where(sl, -pierde, signo * (v["cierre"][vale][:, None] - 1))) / (gana + pierde)


def cuenta(v: dict, vale: np.ndarray, lado: str, i: np.ndarray, j: np.ndarray, pasos: np.ndarray | None = None,
           del_estudio: bool = False) -> np.ndarray:
    """(celdas, columnas) en el orden de app/toques.py COLUMNAS, para los pares de barreras (i[k], j[k]). Sin `pasos` (las
    distancias en sigmas de esas barreras), solo las cuentas; el resto queda NaN. `del_estudio`: margenes sin ensanchar."""
    tp, sl, ms = resultado(v, vale, lado, i, j)
    sale = np.full((len(i), len(T.COLUMNAS)), np.nan)
    sale[:, 0], sale[:, 1], sale[:, 2] = tp.sum(0), sl.sum(0), ms.sum(0)
    if pasos is not None and len(tp):
        m = meses(v["inicio"][vale])
        a, b = por_mes(tp, m), por_mes(sl, m)
        n = por_mes(np.ones((len(m), 1)), m)
        w, f = pesos(len(n)), (1.0,) * 4 if del_estudio else ensanches(len(n), v["fin"] // 60)
        r = saldos(v, vale, lado, pasos[i], pasos[j], tp, sl)
        sale[:, 9] = r.mean(0)
        for q, (k, x, suelo) in enumerate(((3, a, 0), (5, b, 0), (7, n - a - b, 0), (10, por_mes(r, m), -1))):   # el saldo va de -1 a 1
            sale[:, k:k + 2] = ensancha(x.sum(0) / n.sum(), margenes(x, n, w), f[q], suelo, 1).T
    return sale


def un_ano(v: dict, vale: np.ndarray) -> np.ndarray:
    """(4, 2): por cifra, cuantos margenes hechos con 12 meses seguidos contienen la media de todos los que hay, y cuantos se dan.
    En las celdas corrientes, a los dos lados; los meses de mas que no llegan a 12 no forman ano."""
    pasos, sale = np.array(PASOS), np.zeros((4, 2), int)
    i, j = (x.ravel() for x in np.meshgrid(*[[PASOS.index(x) for x in USUALES]] * 2, indexing="ij"))
    donde = np.flatnonzero(vale)
    m = meses(v["inicio"][donde])
    hay = np.unique(m)
    for lado in T.LADOS if len(hay) >= 24 else ():                       # con un solo ano no hay contra que mirar
        x = cuenta(v, vale, lado, i, j, pasos)
        media = np.column_stack([x[:, 0], x[:, 1], len(m) - x[:, 0] - x[:, 1], x[:, 9] * len(m)]) / len(m)
        for k in range(0, len(hay) // 12 * 12, 12):
            suyas = np.zeros(len(vale), bool)
            suyas[donde[np.isin(m, hay[k:k + 12])]] = True
            c = cuenta(v, suyas, lado, i, j, pasos)
            b = {"n": int(suyas.sum()), "n_efectivo": T.sin_solape(v["inicio"][suyas].tolist(), v["fin"])}
            dados = np.array([[T.con_margen(x, b) for x in (o, s, b["n"] - o - s)] for o, s in c[:, :2]])
            dados = np.column_stack([dados, dados[:, 0] & dados[:, 1]])
            dentro = np.column_stack([(c[:, q] <= media[:, z]) & (media[:, z] <= c[:, q + 1]) for z, q in enumerate((3, 5, 7, 10))])
            sale += np.column_stack([(dentro & dados).sum(0), dados.sum(0)])
    return sale


# ---------------------------------------------------------------- la tabla
def en_entero(fila: np.ndarray) -> list:
    return [int(x) for x in fila[:3]] + [round(float(x) * 1e4) for x in fila[3:]]


def bloque(v: dict, moneda: str, lado: str, h: int, periodo: dict) -> dict:
    vale, fuera = elige(v, h, periodo["desde"], periodo["hasta"])
    k, q = len(PASOS), len(PASOS_STOP)
    i, j = (x.ravel() for x in np.meshgrid(np.arange(k), np.arange(q), indexing="ij"))
    c = cuenta(v, vale, lado, i, j, np.array(PASOS))
    inicio, sg = v["inicio"][vale], v["sigma"][vale]
    return {"moneda": moneda, "lado": lado, "horizonte_h": h, "periodo": periodo["id"], "n": int(vale.sum()),
            "n_efectivo": T.sin_solape(inicio.tolist(), h * 60), "meses": (g := len(np.unique(meses(inicio)))),
            "ensanche": dict(zip(CIFRAS, (float(f"{x:.6g}") for x in ensanches(g, h)), strict=True)),
            "primera": texto(inicio[0]), "ultima": texto(inicio[-1]), "fuera": fuera,
            "sigma_min": float(f"{sg.min():.6g}"), "sigma_max": float(f"{sg.max():.6g}"),
            "celdas": [[en_entero(c[a * q + b]) for b in range(q)] for a in range(k)]}


def casos_al_azar() -> list[dict]:
    """Posiciones al azar (moneda, lado, plazo y dos distancias, uniformes en logaritmo) para medir la regla: 500 con el
    objetivo de 0,1 a 4 sigmas y otras 500 de 4 a 8. El stop va siempre de 0,1 a 4."""
    lo, hi = math.log(PASOS_STOP[0]), math.log(PASOS_STOP[-1])
    casos = []
    for parte, semilla, (a, b) in ((CERCA, SEMILLA_CASOS, (lo, hi)), (LEJOS, SEMILLA_LEJOS, (hi, math.log(PASOS[-1])))):
        g = np.random.default_rng(semilla)
        casos += [{"moneda": MONEDAS[g.integers(3)], "lado": ("largo", "corto")[g.integers(2)], "h": HORIZONTES[g.integers(len(HORIZONTES))],
                   "objetivo": math.exp(g.uniform(a, b)), "stop": math.exp(g.uniform(lo, hi)), "parte": parte} for _ in range(CASOS)]
    return casos


def mas_cercana(d: float, pasos: tuple) -> list[tuple[int, float]]:
    return [(int(np.argmin([abs(math.log(d / p)) for p in pasos])), 1.0)]


def error_regla(casos: list[dict], exactos: dict, bloques: dict) -> dict:
    """Por plazo y en total, y aparte con el objetivo hasta 4 sigmas y de 4 a 8, lo que se aparta cada regla del recuento
    exacto en puntos porcentuales: mediana, p95 y maximo de las tres frecuencias y, en la regla usada, de los extremos del
    margen que se da y del saldo, con los dos periodos."""
    filas = []
    for k, c in enumerate(casos):
        for p in PERIODOS:
            b, exacto = bloques[c["moneda"], c["lado"], c["h"], p["id"]], exactos[k, p["id"]]
            verdad = np.array([exacto[0], exacto[1], b["n"] - exacto[0] - exacto[1]]) / b["n"]
            for regla, eje in (("reparto", T.vecinos), ("cercana", mas_cercana)):
                usa = [(x * y, b["celdas"][i][j]) for i, x in eje(c["objetivo"], PASOS) for j, y in eje(c["stop"], PASOS_STOP)]
                f = T._mezcla(usa, b)
                e = [abs(f[s]["valor"] - verdad[q]) for q, s in enumerate(T.SALIDAS)]
                m = [abs(f[s]["ic95"][z] - exacto[3 + 2 * q + z]) for q, s in enumerate(T.SALIDAS) if f[s]["ic95"] for z in (0, 1)]
                q = abs(sum(p * cel[9] for p, cel in usa) / 1e4 - exacto[9])
                filas.append(((c["h"], c["parte"]), regla, e, m, [q]))
    def resume(x: list) -> dict:
        if not x:
            return None
        x = 100 * np.array(x)
        return {"mediana": round(float(np.median(x)), 2), "p95": round(float(np.quantile(x, .95)), 2), "maximo": round(float(x.max()), 2)}
    sale = {}
    for h, parte in ((h, parte) for h in (*HORIZONTES, None) for parte in (CERCA, LEJOS)):
        suyas = [f for f in filas if h in (None, f[0][0]) and parte == f[0][1]]
        sale.setdefault(str(h) if h else "todos", {})[parte] = {
            "unidad": "puntos porcentuales", "casos": sum(h in (None, c["h"]) and parte == c["parte"] for c in casos),
            **resume([x for f in suyas if f[1] == "reparto" for x in f[2]]),
            "margen": resume([x for f in suyas if f[1] == "reparto" for x in f[3]]),
            "diferencia_con_el_empate": resume([x for f in suyas if f[1] == "reparto" for x in f[4]]),
            "si_fuera_la_celda_mas_cercana": resume([x for f in suyas if f[1] == "cercana" for x in f[2]])}
    return sale


def contraste_m2(partes: dict, moneda: str) -> list[list]:
    """Las celdas 1:1 y 2:1 fase a fase, en los tramos de m2.py, sin quitar los dias defectuosos y con el margen sin
    ensanchar, como el estudio."""
    uno, dos, filas = PASOS.index(1.0), PASOS.index(2.0), []
    for h in HORIZONTES[1:]:
        for fase in FASES:
            v = partes[h, fase]
            for tramo, desde, hasta in TRAMOS_M2:
                vale, _ = elige(v, h, desde, hasta, con_defectos=True)
                for lado in T.LADOS:
                    c = cuenta(v, vale, lado, np.array([uno, dos]), np.array([uno, uno]), np.array(PASOS), del_estudio=True)
                    filas += [[moneda, h, fase, tramo, lado, r, int(vale.sum()), *en_entero(c[r - 1, :9])] for r in (1, 2)]
    return filas


def construye(cintas: dict, fuente: dict, avisa=lambda *_: None, contraste: list | None = None) -> dict:
    """La tabla. `contraste`: si se da, ahi quedan las cuentas con el metodo del estudio, que no van en ella."""
    casos = casos_al_azar()
    bloques, exactos, referencia, anual = {}, {}, [], {h: np.zeros((4, 2), int) for h in HORIZONTES}
    for moneda, cinta in cintas.items():
        rv = varianza_5m(cinta["c"])
        prevista = {f: modelo(dias(rv, f), f) for f in FASES}
        partes = {}
        for h in HORIZONTES:
            suyos = [k for k, c in enumerate(casos) if (c["moneda"], c["h"]) == (moneda, h)]
            pasos = np.array([*PASOS, *(casos[k][x] for k in suyos for x in ("objetivo", "stop"))])
            for f in FASES:
                partes[h, f] = ventanas(cinta, moneda, h, f, prevista[f], rv, pasos, fijas(h)) | {"fin": h * 60}
            v = junta([{k: x for k, x in partes[h, f].items() if k != "fin"} for f in FASES]) | {"fin": h * 60}
            anual[h] += un_ano(v, (v["motivo"] == "") & ~v["defecto"])
            for p in PERIODOS:
                vale, _ = elige(v, h, p["desde"], p["hasta"])
                for lado in T.LADOS:
                    bloques[moneda, lado, h, p["id"]] = bloque(v, moneda, lado, h, p)
                    q = len(pasos)
                    c = cuenta(v, vale, lado, q + np.array([0, 1, 2, 3]), q + np.array([0, 0, 2, 2]))
                    referencia += [[moneda, lado, h, cual, r, p["id"], int(vale.sum()), int(c[2 * k + r - 1, 0]), int(c[2 * k + r - 1, 1])]
                                   for k, cual in enumerate(stops(h)) for r in (1, 2)]
                for z, k in enumerate(suyos):
                    i = len(PASOS) + 2 * z                                # pares objetivo, stop
                    exactos[k, p["id"]] = cuenta(v, vale, casos[k]["lado"], np.array([i]), np.array([i + 1]), pasos)[0]
            avisa(moneda, h)
        if contraste is not None:
            contraste += contraste_m2(partes, moneda)
    completa = set(cintas) == set(MONEDAS)
    return {
        "version": T.VERSION, "estado": T.ESTADO, "hecha_por": "scripts/toques_tabla.py",
        "fuente": {"hasta": texto(max(len(c["o"]) for c in cintas.values())), **fuente},
        "sigma": {"version": "m2.py v2", "texto": "HAR diario del logaritmo de la varianza de 5 min; a 3 y 9 dias, suma de las previsiones"},
        "monedas": list(cintas), "horizontes_h": list(HORIZONTES), "fases_utc": list(FASES),
        "rejilla_sigma": {"objetivo": list(PASOS), "stop": list(PASOS_STOP)}, "columnas": list(T.COLUMNAS), "periodos": list(PERIODOS),
        "dias_malos": {m: sorted(DIAS_MALOS[m]) for m in cintas},
        "error_regla": error_regla(casos, exactos, bloques) if completa else None,
        "margen": {"texto": "95 % por meses enteros remuestreados, cada mitad ensanchada por raíz(G/(G-1)) x t(0,975; G-1) / 1,96 y por un factor "
                            "fijo por plazo y cifra, porque los errores de la σ duran más de un mes; G = meses del bloque",
                   "no_se_da": T.REGLA_MARGEN, "cobertura": COBERTURA,
                   "factor_fijo": {str(h): dict(zip(CIFRAS, EXTRA[h], strict=True)) for h in HORIZONTES},
                   "un_ano": {"texto": "de los márgenes hechos con 12 meses seguidos de la cinta, en las distancias corrientes: cuántos contienen la media de todos los años, y cuántos son",
                              "medido": {str(h): dict(zip(CIFRAS, x.tolist(), strict=True))
                                         for h, x in anual.items()}}},
        "sin_sigma": {"texto": "barreras fijas en logaritmo, objetivo a `ratio` veces el stop: 2 % x raiz(dias) («escalado») y 2,5 % («fijo»). La referencia de la nota",
                      "stops": {str(h): stops(h) for h in HORIZONTES},
                      "columnas": ["moneda", "lado", "horizonte_h", "cual", "ratio", "periodo", "n", "objetivo", "stop"], "filas": referencia},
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


def contra_m2(contraste: list[list]) -> str:
    """Lo que se apartan de M2.tsv las mismas celdas contadas con esta cinta. Se dice y no decide: con la cinta de entonces, nada."""
    lado, iguales, puntos, ventanas_ = {"L": "largo", "C": "corto"}, 0, [], 0
    mias = {tuple(f[:6]): f[6:10] for f in contraste}
    with M2.open(encoding="utf-8") as f:
        for x in csv.DictReader(f, delimiter="\t"):
            clave = (x["activo"], int(x["h"]), int(x["hora"]), x["tramo"], lado[x["lado"]], int(x["ratio"]))
            if x["sigma"] == "suma" and clave in mias:
                suyas, mia = [int(x[k]) for k in ("N", "nTP", "nSL", "empates")], mias[clave]
                iguales, ventanas_ = iguales + (suyas == mia), ventanas_ + mia[0] - suyas[0]
                puntos.append(100 * max(abs(mia[k] / mia[0] - suyas[k] / suyas[0]) for k in (1, 2)))
    return (f"contra M2.tsv: {iguales} de {len(puntos)} filas iguales; ventanas de más, {ventanas_}; la frecuencia se aparta "
            f"{np.median(puntos):.2f} puntos (mediana) y {max(puntos):.2f} (máximo)")


def escribe_fichero(ruta: Path, contenido: str) -> None:
    """Entero o nada: una parada a medias deja el que habia."""
    ruta.parent.mkdir(parents=True, exist_ok=True)
    provisional = ruta.with_name(ruta.name + A_MEDIAS)
    provisional.write_text(contenido, encoding="utf-8")
    os.replace(provisional, ruta)


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--cinta", type=Path, default=CINTA)
    p.add_argument("--salida", type=Path)
    p.add_argument("--ficheros", type=Path, help="donde dejar la lista de los ficheros de la cinta que ha usado")
    p.add_argument("--comprueba", action="store_true", help="rehace la tabla y la compara con la del repo")
    a = p.parse_args(argv)
    lista, publicados, contraste = ficheros(a.cinta), {}, []
    cintas = {m: lee_cinta(a.cinta, m, publicados=publicados) for m in MONEDAS}
    if (ahora := ficheros(a.cinta)) != lista:
        cuales = sorted({x.split("\t")[0] for x in {*lista.splitlines()} ^ {*ahora.splitlines()}})
        print(f"NO MEDIDO: la cinta ha cambiado mientras se leía ({len(cuales)}: {', '.join(cuales[:3])}): no hay tabla", file=sys.stderr)
        return 2
    fuente = {"texto": "perpetuo USDT de Binance, velas de 1 min de la cinta pública (derivados v2)",
              "huellas": {m: hashlib.sha256(b"".join(c[k].tobytes() for k in "ohlc")).hexdigest() for m, c in cintas.items()},
              "ficheros": {"n": lista.count("\n"), "sha256": hashlib.sha256(lista.encode()).hexdigest()}, "minutos_de_la_vela_publicada": publicados}
    sale = escribe(construye(cintas, fuente, lambda *x: print(*x, file=sys.stderr, flush=True), contraste))
    T.prepara(json.loads(sale))
    print("minutos de la vela publicada:", ", ".join(f"{m} {n}" for m, n in publicados.items()), "" if (a.cinta / PUBLICADAS).exists() else f"(no está {PUBLICADAS})")
    print(contra_m2(contraste))
    print("ficheros de la cinta:", fuente["ficheros"]["n"], "sha256", fuente["ficheros"]["sha256"])
    print("tabla: sha256", hashlib.sha256(sale.encode()).hexdigest())
    if a.ficheros:
        escribe_fichero(a.ficheros, lista)
    if a.salida:
        escribe_fichero(a.salida, sale)
    if a.comprueba:
        igual = T.RUTA.read_text(encoding="utf-8") == sale
        print("IGUAL byte a byte" if igual else "DISTINTA de la del repo")
        return 0 if igual else 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
