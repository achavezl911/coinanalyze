"""RUTA A RUTA · app/rutas/cambios.py: que cambio en cada moneda (T52-A).

Las cuatro pruebas de cada ruta y como se sirven: tests/rutas_banco.py."""

from __future__ import annotations

from rutas_banco import Caso, pruebas, respuestas  # noqa: F401 - la fixture

CASOS = {"cambios": Caso({"symbol": "BTC"}, malo={"clases": "nada"})}
test_con_dato, test_base_vacia, test_invalido, test_corte = pruebas(CASOS)
