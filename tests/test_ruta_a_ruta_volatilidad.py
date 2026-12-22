"""RUTA A RUTA · app/rutas/volatilidad.py: el pronóstico diario de volatilidad (T24-A).

Las cuatro pruebas de la ruta las da tests/rutas_banco.py: con dato, con la base vacía, con el parámetro malo y el corte.
"""

from __future__ import annotations

from rutas_banco import Caso, pruebas, respuestas  # noqa: F401

CASOS = {
    "volatilidad": Caso(malo={"symbol": "NOPE"}, estado_malo=404),
}

test_con_dato, test_base_vacia, test_invalido, test_corte = pruebas(CASOS)
