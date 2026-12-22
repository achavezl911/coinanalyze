"""RUTA A RUTA · app/rutas/senales.py: el libro de senales.

Las cuatro pruebas de cada ruta y como se sirven: tests/rutas_banco.py."""

from __future__ import annotations

from rutas_banco import Caso, pruebas, respuestas  # noqa: F401 - la fixture

BTC = {"symbol": "BTC"}
CASOS = {
    "signals/ledger": Caso(BTC, malo={"since": "ayer"}),
    "signals/outcomes": Caso(BTC, malo={"horizon": 7}),
    "signals/execution": Caso(BTC, malo={"exchange": "nadie"}),
    "signals/replay": Caso(BTC, malo={"until": "ayer"}),
    "signals/visibility": Caso(BTC, malo={"status": "nada"}),
}
test_con_dato, test_base_vacia, test_invalido, test_corte = pruebas(CASOS)
