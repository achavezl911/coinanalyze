"""OJO3-05 · Una respuesta vacia da por perdidos todos los cubos que se pidieron, aunque la fuente los publique despues."""
from __future__ import annotations

import httpx
import pytest
from test_ratio_posiciones import (  # noqa: F401
    AHORA,
    PASO,
    _Anota,
    _cuenta,
    _fuente_completa,
    _limpio,
    _siembra,
    _ventana,
    _vuelta,
    conn,
)

from app import ratio_posiciones as rp


@pytest.mark.parametrize("como", ["vacia", "error_500"])
async def test_lo_que_la_fuente_publica_tarde_se_guarda(conn, como) -> None:  # noqa: F811
    """La ingesta vuelve tras 12 h parada y la fuente contesta [] (200) una vez; a los 15 min lo da todo. Control: contesta 500."""
    desde, hasta = _ventana()
    for s in rp.SIMBOLOS:
        await _siembra(conn, s, desde, hasta - 144 * PASO)
    primera = _Anota(lambda _p: httpx.Response(200, json=[]) if como == "vacia" else httpx.Response(500))
    await _vuelta(conn, primera)
    antes = await _cuenta(conn)
    segunda = _Anota(_fuente_completa)
    await _vuelta(conn, segunda, AHORA + 3 * PASO)
    puestas, faltaban = await _cuenta(conn) - antes, 3 * (144 + 3)
    assert puestas == faltaban, f"de {faltaban} cubos que la fuente ya da se piden y guardan {puestas}; {len(rp._perdidos)} no se piden mas"
