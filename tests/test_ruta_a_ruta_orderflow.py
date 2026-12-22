"""RUTA A RUTA · app/rutas/orderflow.py: el order-flow.

Las cuatro pruebas de cada ruta y como se sirven: tests/rutas_banco.py."""

from __future__ import annotations

from rutas_banco import Caso, pruebas, respuestas  # noqa: F401 - la fixture

BTC = {"symbol": "BTC"}
VENTANA = {**BTC, "desde": "T-2h", "hasta": "T"}
CASOS = {
    "orderflow/referencia": Caso(no_lee_dato="constantes de app/orderflow_lectura.py y los pasos base"),
    "orderflow/footprint": Caso(VENTANA, malo={"marco": "7x"}),
    "orderflow/perfil": Caso(VENTANA, malo={"paso": "0"}),
    "orderflow/cinta": Caso(BTC, malo={"minutos": 0}),
    "orderflow/grandes": Caso(VENTANA, malo={"limit": 0}),
    "orderflow/cobertura": Caso(VENTANA, malo={"venues": "nadie"}),
    "orderflow/sesiones": Caso(VENTANA, malo={"sesion": "marte"}),
    "orderflow/tpo": Caso(VENTANA, malo={"sesion": "marte"}),
    "orderflow/vwap": Caso(VENTANA, malo={"hasta": "T-3h"}),
    "orderflow/indicadores": Caso(VENTANA, malo={"marco": "7x"}),
    "orderflow/ordenes": Caso({**BTC, "desde": "T-1h", "hasta": "T"}, malo={"desde": "T-2h"}),
    "orderflow/grandes-ahora": Caso(BTC, malo={"symbol": "NADA"}),
    "orderflow/grandes-zona": Caso(VENTANA, malo={"paso": "0"}),
    "orderflow/tamanos": Caso(BTC, malo={"dias": 0}),
    "orderflow/grandes-spot": Caso(BTC, malo={"horas": 0}),
    "orderflow/grandes-capa": Caso(VENTANA, malo={"marco": "7x"}),
}
test_con_dato, test_base_vacia, test_invalido, test_corte = pruebas(CASOS)
