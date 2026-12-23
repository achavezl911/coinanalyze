"""RUTA A RUTA · app/rutas/eventos.py: los eventos del calendario (T54-B).

Las cuatro pruebas de cada ruta y como se sirven: tests/rutas_banco.py."""

from __future__ import annotations

from rutas_banco import Caso, pruebas, respuestas  # noqa: F401 - la fixture

CASOS = {"eventos": Caso({"symbol": "BTC"}, malo={"symbol": "NADA"}, estado_malo=404)}
test_con_dato, test_base_vacia, test_invalido, test_corte = pruebas(CASOS)
