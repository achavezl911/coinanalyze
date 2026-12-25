"""OJO-8 · 04: una foto de opciones sin ninguna fila queda como «ok» y no se vuelve a pedir en su hora.

app/opciones_oi.py foto(): el estado sale solo de las excepciones. Una lista vacia, o una en que ninguna fila se puede leer, es «ok» con 0 filas:
foto_de_la_hora no reintenta (faltan esta vacio) y esa hora no la da nadie despues."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest
from ojo8_util import Base
from test_opciones_oi import FIXTURE

from app import opciones_oi as oo


def _sin_subyacente(filas):
    return [{**x, "underlying_price": None} for x in filas]


CASOS = {"control": lambda f: f, "lista_vacia": lambda f: [], "ninguna_se_puede_leer": _sin_subyacente}


@pytest.mark.parametrize("caso", CASOS)
async def test_una_foto_sin_filas_no_es_una_foto_buena(caso):
    pedidas = []

    def servidor(req: httpx.Request) -> httpx.Response:
        c = parse_qs(urlsplit(str(req.url)).query)["currency"][0]
        pedidas.append(c)
        primera = len(pedidas) <= len(oo.GRUPOS)  # a la segunda la fuente ya contesta bien
        return httpx.Response(200, content=json.dumps({"jsonrpc": "2.0", "result": CASOS[caso](FIXTURE[c]) if primera else FIXTURE[c]}))

    async def espera(_s):
        return None

    ahora = datetime.now(UTC).replace(hour=1, minute=5, second=2, microsecond=0)
    async with Base() as base, httpx.AsyncClient(transport=httpx.MockTransport(servidor)) as cliente:
        pool = await base.pool()
        await oo.foto_de_la_hora(pool, None, client=cliente, reloj=lambda: ahora, espera=espera)
        n = await base.conn.fetchval("SELECT count(*) FROM opciones_oi")
        f = await base.conn.fetchrow("SELECT estado, filas, saltadas, detalle FROM opciones_oi_foto")
        await pool.close()
    assert n > 0 or f["estado"] != "ok", f"0 filas y {dict(f)}; peticiones: {len(pedidas)} (ningun reintento)"
