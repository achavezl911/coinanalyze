"""RUTA A RUTA · app/rutas/libro.py y app/derivados_lectura.py: el libro guardado y los derivados en vivo.

Las cuatro pruebas de cada ruta y como se sirven: tests/rutas_banco.py."""

from __future__ import annotations

from rutas_banco import Caso, pruebas, respuestas  # noqa: F401 - la fixture

BTC = {"symbol": "BTC"}
VENTANA = {**BTC, "desde": "T-2h", "hasta": "T"}
CASOS = {
    "libro/referencia": Caso(no_lee_dato="constantes de app/libro.py y los pasos base"),
    "libro/fotos": Caso({**VENTANA, "cada": 60}, malo={"cada": 0}),
    "libro/mapa": Caso(VENTANA, malo={"estadistica": "moda"}),
    "libro/honda": Caso(VENTANA, malo={"venues": "nadie"}),
    "libro/cobertura": Caso(VENTANA, malo={"venues": "nadie"}),
    "derivados/vivo": Caso(BTC, malo={"symbol": "NADA"}),
}
test_con_dato, test_base_vacia, test_invalido, test_corte = pruebas(CASOS)
