"""RUTA A RUTA · app/rutas/funding.py: funding, base y carry por bolsa.

Las cuatro pruebas de cada ruta y como se sirven: tests/rutas_banco.py."""

from __future__ import annotations

from rutas_banco import Caso, pruebas, respuestas  # noqa: F401 - la fixture

BTC = {"symbol": "BTC"}
CASOS = {
    "funding/bolsas": Caso(BTC, malo={"symbol": "NADA"}),
    "base/trimestrales": Caso(BTC, malo={"symbol": "NADA"}),
    "carry/bolsas": Caso({**BTC, "dias": 7}, malo={"dias": 91}),
}
test_con_dato, test_base_vacia, test_invalido, test_corte = pruebas(CASOS)
