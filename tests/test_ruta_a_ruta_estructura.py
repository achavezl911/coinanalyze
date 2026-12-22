"""RUTA A RUTA · app/rutas/estructura.py: estructura, niveles, zonas, diario y veredictos.

Las cuatro pruebas de cada ruta y como se sirven: tests/rutas_banco.py."""

from __future__ import annotations

from rutas_banco import Caso, pruebas, respuestas  # noqa: F401 - la fixture
from rutas_sin_medir import CAPAS, HIPOTESIS, MARCOS, PERFIL, SWING

BTC = {"symbol": "BTC"}
CASOS = {
    "hypothesis": Caso({**BTC, "direction": "long", "entry": 100_000, "target": 101_000, "stop": 99_500, "size_usd": 100,
                       "fee_bps_per_side": 5.5}, malo={"direction": "arriba"}, sin_medir=HIPOTESIS),
    "profile": Caso(BTC, malo={"profile": "nada"}, sin_medir=PERFIL),
    "volume-profile": Caso(BTC, malo={"symbol": "NADA"}, estado_malo=404),
    "delta-profile": Caso({**BTC, "interval": "5min", "days": 1}, malo={"interval": "7min"}),
    "price-barriers": Caso(BTC, malo={"symbol": "NADA"}, estado_malo=404),
    "zone/analysis": Caso({**BTC, "low": 94_000, "high": 106_000}, malo={"low": -1}),
    "range/validate": Caso({**BTC, "low": 94_000, "high": 106_000}, malo={"low": 107_000}),
    "level/breakout": Caso({**BTC, "level": 100_000}, malo={"level": 0}),
    "wyckoff": Caso(BTC, malo={"symbol": "NADA"}, estado_malo=404),
    "rango/estructura": Caso({**BTC, "desde": "T-6h", "hasta": "T"}, malo={"desde": "ayer"}, sin_medir={
        "veredicto.estructura": "app/rango.py: «ninguna» tambien cuando no vota ninguna prueba"}),
    "reference-levels": Caso(BTC, malo={"symbol": "NADA"}, estado_malo=404),
    "swing-score": Caso(BTC, malo={"symbol": "NADA"}, estado_malo=404, sin_medir=SWING),
    "trend-matrix": Caso(BTC, malo={"symbol": "NADA"}, estado_malo=404, sin_medir=MARCOS),
    "structure-detail": Caso(BTC, malo={"symbol": "NADA"}, estado_malo=404),
    "divergences": Caso(BTC, malo={"symbol": "NADA"}, estado_malo=404),
    "market-memory": Caso(BTC, malo={"symbol": "NADA"}, estado_malo=404),
    "verdicts": Caso(BTC, malo={"limit": 0}),
    "structure": Caso(BTC, malo={"symbol": "NADA"}, estado_malo=404, sin_medir=CAPAS),
    "daily": Caso(BTC, malo={"days": 0}),
    "setup": Caso(BTC, malo={"symbol": "NADA"}, estado_malo=404, estado_vacia=404),
    "estructura/cerrada": Caso(BTC, malo={"tf": "7m"}),
}
test_con_dato, test_base_vacia, test_invalido, test_corte = pruebas(CASOS)
