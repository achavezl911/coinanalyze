"""RUTA A RUTA · app/rutas/contexto.py: contexto, derivados y flujo.

Las cuatro pruebas de cada ruta y como se sirven: tests/rutas_banco.py."""

from __future__ import annotations

from rutas_banco import Caso, pruebas, respuestas  # noqa: F401 - la fixture

BTC = {"symbol": "BTC"}
CASOS = {
    "snapshot": Caso(BTC, malo={"symbol": "NADA"}, estado_malo=404, estado_vacia=404),
    "carry/matriz": Caso({"dias": 90}, malo={"dias": 1}),
    "desk/state": Caso({**BTC, "direction": "long"}, malo={"setup": "nada"}),
    "baselines": Caso(BTC, malo={"metric": "nada"}),
    "flow/spot-vs-perp": Caso({**BTC, "interval": "4hour", "days": 30}, malo={"interval": "7min"}),
    "flujo/neto": Caso(BTC, malo={"rango": "7m"}),
    "impacto-flujo": Caso(BTC, malo={"symbol": "NADA"}),
    "data-confidence": Caso(BTC, malo={"symbol": "NADA"}, estado_malo=404),
    "market-impact": Caso(BTC, malo={"symbol": "NADA"}, estado_malo=404),
    "positioning": Caso(BTC, malo={"symbol": "NADA"}, estado_malo=404),
    "funding-context": Caso(BTC, malo={"symbol": "NADA"}, estado_malo=404),
    "liquidation-map": Caso(BTC, malo={"symbol": "NADA"}, estado_malo=404),
    "context-metadata": Caso(BTC, malo={"symbol": "NADA"}, estado_malo=404),
    "cross-asset": Caso(BTC, malo={"symbol": "NADA"}, estado_malo=404),
    "oi-context": Caso(BTC, malo={"symbol": "NADA"}, estado_malo=404),
    "volatility": Caso(BTC, malo={"symbol": "NADA"}, estado_malo=404),
    "passive-flow": Caso(BTC, malo={"symbol": "NADA"}, estado_malo=404),
    "cvd-matrix": Caso(BTC, malo={"symbol": "NADA"}, estado_malo=404),
    "macro-context": Caso(BTC, malo={"symbol": "NADA"}, estado_malo=404),
    "external-macro": Caso(BTC, malo={"symbol": "NADA"}, estado_malo=404),
    "dashboard/state": Caso(BTC, malo={"symbol": "NADA"}, estado_malo=404),
}
test_con_dato, test_base_vacia, test_invalido, test_corte = pruebas(CASOS)
