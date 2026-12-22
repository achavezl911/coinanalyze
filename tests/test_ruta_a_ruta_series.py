"""RUTA A RUTA · app/rutas/series.py: velas, CVD, OI, liquidaciones y ballenas.

Las cuatro pruebas de cada ruta y como se sirven: tests/rutas_banco.py."""

from __future__ import annotations

from rutas_banco import Caso, pruebas, respuestas  # noqa: F401 - la fixture

BTC = {"symbol": "BTC"}
CASOS = {
    "ohlcv": Caso(BTC, malo={"limit": -1}),
    "cvd": Caso(BTC, malo={"limit": -1}),
    "cvd/spot": Caso(BTC, malo={"limit": -1}),
    "cvd/divergence": Caso(BTC, malo={"limit": -1}),
    "oi": Caso(BTC, malo={"limit": -1}),
    "liquidations": Caso(BTC, malo={"limit": -1}),
    "whale/delta": Caso(BTC, malo={"limit": -1}),
}
test_con_dato, test_base_vacia, test_invalido, test_corte = pruebas(CASOS)
