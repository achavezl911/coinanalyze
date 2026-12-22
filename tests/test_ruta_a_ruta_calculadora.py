"""RUTA A RUTA · app/rutas/calculadora.py: la calculadora de tamano (T53-A).

Las cuatro pruebas de cada ruta y como se sirven: tests/rutas_banco.py."""

from __future__ import annotations

from rutas_banco import Caso, pruebas, respuestas  # noqa: F401 - la fixture

PLAN = {"symbol": "BTC", "lado": "largo", "entrada": "50000", "stop": "49000", "riesgo": "5", "apalancamiento": "50", "horas": "24",
        "tamano": "0.01"}
CASOS = {"calculadora": Caso(PLAN, malo={"stop": "51000"})}
test_con_dato, test_base_vacia, test_invalido, test_corte = pruebas(CASOS)
