"""L76A-N7 · resweep_cadence_gaps.py --archive-exhausted solo cierra por horizonte con dos respuestas que hablen de lo pedido.

La ventana de otro simbolo se leia como vacia, y el control contaba filas sin mirar de quien eran ni si traian hora. La fuente es
de mentira y con reloj: contesta vacio por lo viejo y con su serie por lo reciente, salvo lo que cada caso le estropea."""

from __future__ import annotations

import os
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import asyncpg
import pytest
from l76a_base import ayer, esquema, nombre  # noqa: F401 -- las fixtures

import scripts.resweep_cadence_gaps as rs
from app.coinalyze import Historial
from app.data_gaps import record_data_gap

BTC, ETH = "BTCUSDT_PERP.A", "ETHUSDT_PERP.A"
MIN, DIA = timedelta(minutes=1), timedelta(days=1)


def _vela(t: int) -> dict:
    return {"t": t, "o": 1, "h": 1, "l": 1, "c": 1, "v": 1, "bv": 1, "tx": 1, "btx": 1}


def _con_nula(filas):
    h = Historial({BTC: filas})
    h.descartadas = 1
    return h


# lo que se le hace a la respuesta buena -> si con ella se cierra el hueco
RESPUESTAS = {
    "buena": (lambda filas: {BTC: filas}, True),
    "otro simbolo": (lambda filas: {ETH: filas}, False),
    "sin hora": (lambda filas: {BTC: [*filas, {**_vela(0), "t": None}]}, False),
    "fuera de lo pedido": (lambda filas: {BTC: [*filas, _vela(1_000_000_000)]}, False),
    "una nula que tira el cliente": (_con_nula, False),
}


async def _corre(monkeypatch, conn, esq, en_ventana, en_control) -> tuple[dict, tuple]:
    viejo = datetime.fromtimestamp(ayer(), UTC) - 20 * DIA
    gid = await record_data_gap(conn, feed="ohlcv_1min", feed_class="cadence", exchange="binance", market="perpetual", symbol=BTC,
                                granularity="1min", start=viejo, end=viejo + 5 * MIN, evidence_type="missing_interval",
                                detection_reason="r", detection_source="prueba", expected_cadence=MIN)

    class Fuente:
        async def history(self, _endpoint, symbols, *, interval, start_ts, end_ts):
            assert symbols == [BTC] and interval == "1min"
            reciente = start_ts > (viejo + DIA).timestamp()
            filas = [_vela(t) for t in range(-(-start_ts // 60) * 60, end_ts + 1, 60)] if reciente else []
            return (en_control if reciente else en_ventana)(filas)

    @asynccontextmanager
    async def cliente(*_a):
        yield Fuente()

    async def crea(*_a, **_k):
        return await asyncpg.create_pool(os.environ["TEST_DATABASE_URL"], min_size=1, max_size=2, server_settings={
            "search_path": f"{esq},public", "timezone": "UTC"})
    for que, valor in {"CoinalyzeClient": cliente, "create_pool": crea, "get_settings": lambda: SimpleNamespace(
            COINALYZE_RATE_LIMIT_UNITS=35, COINALYZE_BASE_URL="x", API_KEY="x", SYMBOLS=[BTC])}.items():
        monkeypatch.setattr(rs, que, valor)
    resumen = await rs.run("ohlcv_1min", 200, False, True)
    fila = await conn.fetchrow("SELECT status, recovery_metadata->>'method' AS m, recovery_metadata->>'control_returned_rows' AS n "
                               "FROM data_gap WHERE id=$1", gid)
    return resumen, tuple(fila)


@pytest.mark.parametrize("caso", list(RESPUESTAS))
async def test_la_ventana(esquema, monkeypatch, caso):  # noqa: F811
    esq, conn = esquema
    como, cierra = RESPUESTAS[caso]
    resumen, fila = await _corre(monkeypatch, conn, esq, como, RESPUESTAS["buena"][0])
    if cierra:
        assert fila[:2] == ("unrecoverable", "provider_horizon_exhausted") and 360 <= int(fila[2]) <= 361
    else:
        assert fila == ("unresolved", None, None)
    assert (resumen["huecos_archivados_horizonte"], resumen["control_mudo"]) == (int(cierra), 0)


@pytest.mark.parametrize("caso", [*RESPUESTAS, "vacia"])
async def test_el_control(esquema, monkeypatch, caso):  # noqa: F811
    esq, conn = esquema
    como, cierra = {**RESPUESTAS, "vacia": (lambda filas: {BTC: []}, False)}[caso]
    resumen, fila = await _corre(monkeypatch, conn, esq, RESPUESTAS["buena"][0], como)
    assert fila[0] == ("unrecoverable" if cierra else "unresolved")
    assert (resumen["huecos_archivados_horizonte"], resumen["control_mudo"]) == (int(cierra), int(not cierra))
