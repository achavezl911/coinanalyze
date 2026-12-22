"""RUTA A RUTA · app/rutas/operacion.py: operacion, salud, ia y mesa.

Las cuatro pruebas de cada ruta y como se sirven: tests/rutas_banco.py."""

from __future__ import annotations

from rutas_banco import Caso, pruebas, respuestas  # noqa: F401 - la fixture

BTC = {"symbol": "BTC"}
CASOS = {
    "symbols": Caso(no_lee_dato="el catalogo de app/config.py"),
    "entradas": Caso(malo={"version": "entradas-v0"}),
    "quality/feeds": Caso(BTC, malo={"symbol": "NADA"}, estado_malo=404),
    "mesa/entradas": Caso(BTC, malo={"symbol": "NADA"}, estado_malo=404),
    "mesa/decide": Caso(BTC, malo={"frame": "nada"}),
    "ai/context": Caso(BTC, malo={"bucket_bps": 0}),
    "ai/context/bundle": Caso({"symbols": "BTC,ETH"}, malo={"profile": "nada"}),
    "ai/context/liq-burst": Caso(malo={"symbols": "NADA"}, estado_malo=404),
    "ai/profiles": Caso(no_lee_dato="los perfiles de app/ai_profiles.py"),
    "/metrics": Caso(),
    "posicion": Caso(),
    "healthz": Caso(),
}
test_con_dato, test_base_vacia, test_invalido, test_corte = pruebas(CASOS)
