"""RUTA A RUTA · app/rutas/registro.py: el registro de operaciones del dueno. En el banco, con UNA operacion inventada
(t51_apoyo.una_apuntada); lo que sirve con muchas lo fija tests/test_t51_rutas.py.

Las cuatro pruebas de cada ruta y como se sirven: tests/rutas_banco.py."""

from __future__ import annotations

import json

import pytest
from rutas_banco import FORMAS, Caso, pruebas, respuestas  # noqa: F401 - la fixture

CASOS = {
    "registro": Caso({"limite": 5}, malo={"limite": 501}),
    "registro/analitica": Caso({"corte": "sesion"}, malo={"corte": "NADA"}),
}
test_con_dato, test_base_vacia, test_invalido, test_corte = pruebas(CASOS)

# T51-R: las claves que las dos rutas ganaron, y por que esta cada una. Ninguna de antes se fue
GANADAS = {
    "registro": {
        "operaciones.[].apertura_de": "de donde sale la hora de la apertura: lecturas, ejecuciones o bolsa",
        "operaciones.[].apertura_texto": "lo mismo, dicho para el dueno",
        "operaciones.[].apertura_vista": "si el bot la vio abrirse: sin eso su contexto podria ser de despues de entrar",
        "operaciones.[].espera": "sin cierre todavia: abierta, espera su control o espera velas, con su hora; null si ya lo tiene",
        "operaciones.[].cierre_motivo": "por que `cierre` es null, en una frase; null si ya lo tiene",
        "operaciones.[].cierre.detalle.sigma_clase": "en que sigma van MAE y MFE: medida y prevista no son la misma unidad",
        "sin_apuntar_por_viejas": "las de hace mas de siete dias que no se apuntan: se cuentan y se dice, no desaparecen",
    },
    "registro/analitica": {
        "celdas.[].por_sigma": "las excursiones de la celda por clase de sigma, para no mezclar dos unidades en una media",
        "fuera.apertura_no_vista": "las que no entran en ninguna celda porque su apertura no se vio",
        "sin_apuntar_por_viejas": "la misma cuenta que en el registro: lo que la muestra no trae",
        "versiones": "cuantas filas hay de cada version del contexto: una vieja puede no traer un campo",
    },
}


def _claves(forma, antes=""):
    """Los caminos de una forma de formas_rutas.json, que junta en una linea las claves del mismo tipo."""
    for juntas, x in forma.items() if isinstance(forma, dict) else ():
        for k in juntas.split(","):
            yield (camino := f"{antes}{k}")
            yield from _claves(x, f"{camino}.")


@pytest.mark.parametrize("ruta", list(CASOS))
def test_cada_clave_ganada_esta_en_su_forma_con_su_por_que(ruta):
    con_dato = set(_claves(json.loads(FORMAS.read_text(encoding="utf-8"))[ruta]["con_dato"]))
    assert set(GANADAS[ruta]) <= con_dato and all(GANADAS[ruta].values())
