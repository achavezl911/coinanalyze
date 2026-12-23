"""RUTA A RUTA · app/rutas/contexto_panel.py: la correlacion entre monedas y con lo externo, y lo normal por hora (T56-B).

Las cuatro pruebas de cada ruta y como se sirven: tests/rutas_banco.py."""

from __future__ import annotations

from rutas_banco import Caso, pruebas, respuestas  # noqa: F401 - la fixture

BTC = {"symbol": "BTC"}
CASOS = {
    "correlacion": Caso(BTC, malo={"symbol": "NADA"}, estado_malo=404),
    "estacional": Caso({**BTC, "variable": "volumen"}, malo={"variable": "nada"}),
}
test_con_dato, test_base_vacia, test_invalido, test_corte = pruebas(CASOS)
