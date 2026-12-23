"""RUTA A RUTA · app/rutas/colas.py: el panel de colas y el recorrido en contra a cada edad (T53-B).

Las cuatro pruebas de cada ruta las da tests/rutas_banco.py: con dato, con la base vacía, con el parámetro malo y el corte.
"""

from __future__ import annotations

from rutas_banco import Caso, pruebas, respuestas  # noqa: F401

CASOS = {
    "colas": Caso({"symbol": "BTC"}, malo={"symbol": "NOPE"}, estado_malo=404),
    "excursion": Caso({"symbol": "BTC", "lado": "largo", "horas": "30", "pregunta": "entro", "contra_pct": "2"}, malo={"lado": "arriba"}),
}

test_con_dato, test_base_vacia, test_invalido, test_corte = pruebas(CASOS)
