"""RUTA A RUTA · app/rutas/contexto.py: contexto, derivados y flujo.

Las cuatro pruebas de cada ruta y como se sirven: tests/rutas_banco.py."""

from __future__ import annotations

from rutas_banco import Caso, pruebas, respuestas  # noqa: F401 - la fixture
from rutas_sin_medir import (
    FUNDING,
    HIPOTESIS,
    MACRO_EXTERNO,
    MARCOS,
    PASIVO,
    PERFIL,
    SCALP,
    bajo,
)

BTC = {"symbol": "BTC"}
CASOS = {
    "snapshot": Caso(BTC, malo={"symbol": "NADA"}, estado_malo=404, estado_vacia=404),
    "carry/matriz": Caso({"dias": 90}, malo={"dias": 1}),
    "desk/state": Caso({**BTC, "direction": "long"}, malo={"setup": "nada"}, sin_medir={
        **bajo("components.hypothesis.", HIPOTESIS), **bajo("components.profile.", PERFIL),
        **bajo("components.trend_matrix.", MARCOS)}),
    "baselines": Caso(BTC, malo={"symbol": "NADA"}, estado_malo=404),
    "flow/spot-vs-perp": Caso({**BTC, "interval": "4hour", "days": 30}, malo={"interval": "7min"}),
    "flujo/neto": Caso(BTC, malo={"rango": "7m"}),
    "data-confidence": Caso(BTC, malo={"symbol": "NADA"}, estado_malo=404),
    "market-impact": Caso(BTC, malo={"symbol": "NADA"}, estado_malo=404),
    "positioning": Caso(BTC, malo={"symbol": "NADA"}, estado_malo=404),
    "funding-context": Caso(BTC, malo={"symbol": "NADA"}, estado_malo=404, sin_medir=FUNDING),
    "liquidation-map": Caso(BTC, malo={"symbol": "NADA"}, estado_malo=404),
    "context-metadata": Caso(BTC, malo={"symbol": "NADA"}, estado_malo=404),
    "cross-asset": Caso(BTC, malo={"symbol": "NADA"}, estado_malo=404),
    "oi-context": Caso(BTC, malo={"symbol": "NADA"}, estado_malo=404),
    "volatility": Caso(BTC, malo={"symbol": "NADA"}, estado_malo=404),
    "passive-flow": Caso(BTC, malo={"symbol": "NADA"}, estado_malo=404, sin_medir=PASIVO),
    "cvd-matrix": Caso(BTC, malo={"symbol": "NADA"}, estado_malo=404),
    "macro-context": Caso(BTC, malo={"symbol": "NADA"}, estado_malo=404, sin_medir={"tension": "app/scalp_logic.py macro_context: 0 tensiones sin una sesion"}),
    "external-macro": Caso(BTC, malo={"symbol": "NADA"}, estado_malo=404, sin_medir=MACRO_EXTERNO),
    "dashboard/state": Caso(BTC, malo={"symbol": "NADA"}, estado_malo=404, sin_medir=bajo("scalp.", SCALP)),
}
test_con_dato, test_base_vacia, test_invalido, test_corte = pruebas(CASOS)
