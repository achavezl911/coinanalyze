"""RUTA A RUTA · app/rutas/scalp.py: la lectura corta y el coste de ejecucion.

Las cuatro pruebas de cada ruta y como se sirven: tests/rutas_banco.py."""

from __future__ import annotations

from rutas_banco import Caso, pruebas, respuestas  # noqa: F401 - la fixture
from rutas_sin_medir import SCALP

BTC = {"symbol": "BTC"}
CASOS = {
    "scalp/summary": Caso(BTC, malo={"symbol": "NADA"}, estado_malo=404, sin_medir=SCALP),
    "scalp/delta-matrix": Caso(BTC, malo={"symbol": "NADA"}, estado_malo=404),
    "scalp/orderbook": Caso(BTC, malo={"symbol": "NADA"}, estado_malo=404),
    "scalp/absorption": Caso(BTC, malo={"symbol": "NADA"}, estado_malo=404),
    "scalp/liquidations": Caso(BTC, malo={"symbol": "NADA"}, estado_malo=404),
    "scalp/alerts": Caso(BTC, malo={"symbol": "NADA"}, estado_malo=404, sin_medir={
        "alerts[].side": "app/rutas/scalp.py scalp_alerts: sin puntos de ningun lado, el «si no» dice SHORT"}),
    "scalp/basis": Caso(BTC, malo={"symbol": "NADA"}, estado_malo=404),
    "scalp/execution-cost": Caso({**BTC, "entry": 100_000, "target": 101_000, "stop": 99_500, "size_usd": 100,
                                 "fee_bps_per_side": 5.5}, malo={"size_usd": -1}),
    "scalp/signals": Caso(BTC, malo={"limit": 0}),
    "scalp/liquidation-levels": Caso(BTC, malo={"minutes": 0}),
}
test_con_dato, test_base_vacia, test_invalido, test_corte = pruebas(CASOS)
