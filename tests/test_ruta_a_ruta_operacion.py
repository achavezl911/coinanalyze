"""RUTA A RUTA · app/rutas/operacion.py: operacion, salud, ia y mesa.

Las cuatro pruebas de cada ruta y como se sirven: tests/rutas_banco.py."""

from __future__ import annotations

from rutas_banco import Caso, pruebas, respuestas  # noqa: F401 - la fixture
from rutas_sin_medir import (
      CAPAS,
      FUNDING,
      MACRO_EXTERNO,
      MARCOS,
      PASIVO,
      RAFAGA,
      SCALP,
      SWING,
      bajo,
)

BTC = {"symbol": "BTC"}
IA = {**bajo("external_macro_context.", MACRO_EXTERNO), **bajo("funding_context.", FUNDING), **bajo("market_structure.", CAPAS),
      **bajo("passive_flow.", PASIVO), **bajo("swing_score.", SWING), **bajo("trend_matrix.", MARCOS), **bajo("scalp.", SCALP),
      **RAFAGA}
CASOS = {
    "symbols": Caso(no_lee_dato="el catalogo de app/config.py"),
    "entradas": Caso(malo={"lado": "arriba"}),
    "quality/feeds": Caso(BTC, malo={"symbol": "NADA"}, estado_malo=404),
    "mesa/entradas": Caso(BTC, malo={"symbol": "NADA"}, estado_malo=404),
    "mesa/decide": Caso(BTC, malo={"frame": "nada"}, sin_medir={
        "age.stale": "app/ai_context.py build_mesa_decide: sin ninguna foto dice que no esta rancia",
        "decide.edge.value": "app/ai_context.py: la ventaja es la resta de dos puntuaciones sin medir"}),
    "ai/context": Caso(BTC, malo={"bucket_bps": 0}, sin_medir=IA),
    "ai/context/bundle": Caso({"symbols": "BTC,ETH"}, malo={"profile": "nada"}, sin_medir=bajo("symbols[].", IA)),
    "ai/context/liq-burst": Caso(malo={"symbols": "NADA"}, estado_malo=404, sin_medir=bajo("symbols[].", RAFAGA)),
    "ai/profiles": Caso(no_lee_dato="los perfiles de app/ai_profiles.py"),
    "/metrics": Caso(),
    "posicion": Caso(),
    "healthz": Caso(),
}
test_con_dato, test_base_vacia, test_invalido, test_corte = pruebas(CASOS)
