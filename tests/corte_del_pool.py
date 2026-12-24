"""El corte por llamada del pool (command_timeout), puesto solo a la consulta que se prueba.

Con una conexion entera a command_timeout=1, en una maquina cargada pasa del segundo cualquier otra consulta de la misma vuelta
y la prueba cae sin que nada este mal. Aqui el corte es del driver de verdad, pero solo lo tiene la consulta LENTA: tarda diez
veces su corte, y el limite que le da el codigo es cien veces lo que tarda."""

from __future__ import annotations

import asyncpg

CORTE_S = 0.15
TARDA_S = 1.5
MARCA = "/* la lenta */"


def lenta(sql: str, antes_de: str, cuando: str = "TRUE") -> str:
    """`sql` con TARDA_S de espera delante de `antes_de`, en las llamadas en que `cuando` se cumple."""
    assert sql.count(antes_de) == 1
    return MARCA + sql.replace(antes_de, f"WHERE (SELECT pg_sleep(CASE WHEN {cuando} THEN {TARDA_S} ELSE 0 END)::text) IS NOT NULL "
                                         f"AND {antes_de.removeprefix('WHERE ')}")


class ConCorte(asyncpg.Connection):
    """Sin timeout propio, la consulta marcada se queda con el de la conexion. Las demas no llevan ninguno."""

    async def fetch(self, query, *args, timeout=None, **k):
        return await super().fetch(query, *args, timeout=self._corte(query, timeout), **k)

    async def execute(self, query, *args, timeout=None):
        return await super().execute(query, *args, timeout=self._corte(query, timeout))

    @staticmethod
    def _corte(query: str, timeout: float | None) -> float | None:
        return CORTE_S if timeout is None and query.startswith(MARCA) else timeout

