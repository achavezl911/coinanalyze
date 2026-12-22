"""RUTA A RUTA · app/rutas/paginas.py: las paginas.

Las cuatro pruebas de cada ruta y como se sirven: tests/rutas_banco.py."""

from __future__ import annotations

from rutas_banco import Caso, pruebas, respuestas  # noqa: F401 - la fixture

CASOS = {
    "/": Caso(no_lee_dato="una pagina de static/"),
    "/mesa": Caso(no_lee_dato="una pagina de static/"),
    "/panel": Caso(no_lee_dato="una pagina de static/"),
    "/flujo": Caso(no_lee_dato="una pagina de static/"),
    "/espacio": Caso(no_lee_dato="una pagina de static/"),
    "/libro": Caso(no_lee_dato="una pagina de static/"),
}
test_con_dato, test_base_vacia, test_invalido, test_corte = pruebas(CASOS)
