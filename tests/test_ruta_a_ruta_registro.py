"""RUTA A RUTA · app/rutas/registro.py: el registro de operaciones del dueno. En el banco, con UNA operacion inventada
(t51_apoyo.una_apuntada); lo que sirve con muchas lo fija tests/test_t51_rutas.py.

Las cuatro pruebas de cada ruta y como se sirven: tests/rutas_banco.py."""

from __future__ import annotations

from rutas_banco import Caso, pruebas, respuestas  # noqa: F401 - la fixture

CASOS = {
    "registro": Caso({"limite": 5}, malo={"limite": 501}),
    "registro/analitica": Caso({"corte": "sesion"}, malo={"corte": "NADA"}),
}
test_con_dato, test_base_vacia, test_invalido, test_corte = pruebas(CASOS)
