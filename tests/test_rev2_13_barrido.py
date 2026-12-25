"""REV-2 · de quien es el silencio que certifica un barrido de liquidaciones (hallazgo 13 de la revision externa del
2026-12-25): uno que solo pidio ETH daba ceros a BTC.

Primero la prueba de la revision tal como llego, con su control: roja en 231b8870."""

from __future__ import annotations

import json
import os
from datetime import UTC, datetime
from types import SimpleNamespace

import asyncpg
import pytest
from base_barrido import BTC, ETH, SOL, detalle
from slc_base import DIA, HORA, MIN, S
from starlette.requests import Request

from app import db, ingest, metrics
from app import orderflow_lectura as of
from app.datos import liquidations
from app.rutas import orderflow, series


async def _barrido(pedidos: tuple[str, ...], respondidos: tuple[str, ...] | None = None, *, quita: tuple[str, ...] = ()):
    """(ceros del cubo de /api/orderflow/indicadores, suma de /api/liquidations, estado servido del barrido) para BTC, con el
    latido que escribe la ingesta. `quita`: claves que le faltan al detalle."""
    async with asyncpg.create_pool(os.environ["TEST_DATABASE_URL"], min_size=1, max_size=1) as pool:
        request = Request({"type": "http", "query_string": b"", "app": SimpleNamespace(state=SimpleNamespace(pool=pool))})
        async with pool.acquire() as c:
            for tab in ("pipeline_heartbeat", "data_gap", "liquidations_realtime", "orderflow_cinta", "daily_session_agg",
                        *(r[1] for r in of.SERIES_5M)):
                await c.execute(f"CREATE TEMP TABLE {tab} (LIKE public.{tab} INCLUDING ALL)")
            end = await c.fetchval("SELECT date_bin('5min',now(),'2000-01-01'::timestamptz)")
            a = end.replace(minute=0) - HORA
            status, detail = detalle(end - 74 * HORA, end, pedidos, respondidos)
            detail = json.dumps({k: v for k, v in json.loads(detail).items() if k not in quita})
            await db.heartbeat(c, ingest.LIQUIDATION_HISTORY_HEARTBEAT, status=status, detail=detail)
            certified = await metrics.liquidation_history_observation(c, symbol=S, required_start=a, required_end=a + 5 * MIN)
            # A prior sweep provided one BTC observation in the next quarter hour.
            await c.execute(liquidations.UPSERT_SQL, a + 15 * MIN, S, "5min", 2500, 0)
        d = await orderflow.orderflow_indicadores(
            request, symbol="BTC", desde=a.isoformat(), hasta=(a + 5 * MIN).isoformat(), marco="5m")
        b = d["series"]["liquidaciones"]["cubos"][0]
        history = await series.liquidation_series(request, S, "15min", 10)
        total = history["rows"][0]["long_liq"]
        expected = (1, 2500) if certified else (0, None)
        assert (b["ceros"], total) == expected, b  # los tres lectores dicen lo mismo
        assert (b["valores"] is None) == (not certified)
        return certified is not None, d["liquidaciones_barrido"]


async def test_rev13_un_barrido_de_solo_eth_no_certifica_a_btc():
    assert await _barrido((ETH,)) == (False, {
        "estado": f"ok (no certifica {BTC})", "desde": None, "hasta": None, "regla": of.REGLA_LIQ})


async def test_rev13_control_el_de_btc_si():
    certifica, servido = await _barrido((BTC,))
    assert certifica and servido["estado"] == "ok" and servido["desde"] and servido["hasta"]


@pytest.mark.parametrize(("pedidos", "respondidos", "quita", "certifica"), [
    ((BTC, ETH), None, (), True), ((ETH, BTC), None, (), True), ((BTC, ETH, SOL), None, (), True),
    ((SOL, ETH), None, (), False),
    ((BTC, ETH, SOL), (ETH, SOL), (), False), ((BTC, ETH, SOL), (BTC, SOL), (), False),  # falta uno: el barrido sale degraded
    ((BTC,), None, ("requested_symbol_names", "observed_symbol_names"), False),
    ((BTC,), None, ("observed_symbol_names",), False), ((BTC,), None, ("missing_symbols",), False),
])
async def test_el_barrido_certifica_a_quien_pidio_y_respondio(pedidos, respondidos, quita, certifica):
    assert (await _barrido(pedidos, respondidos, quita=quita))[0] is certifica


def test_pedido_y_no_respondido_no_certifica_aunque_el_latido_diga_ok():
    """La ingesta lo escribiria degraded; la regla mira las dos listas y no se fia de eso."""
    ahora = datetime(2026, 12, 25, 12, tzinfo=UTC)
    d = json.loads(detalle(ahora - DIA, ahora - MIN, (BTC, ETH))[1])
    d.update(observed_symbol_names=[ETH], observed_symbols=1)
    fila = {"updated_at": ahora, "status": "ok", "detail": json.dumps(d)}
    _, de_quien = metrics.barrido_de_liquidaciones(fila)
    assert de_quien == {ETH}
    assert of.barrido_del_simbolo({"estado": "ok", "desde": 1, "hasta": 2, "simbolos": de_quien}, BTC)["desde"] is None
    d.update(source_cutoff_ts=int(ahora.timestamp()))  # el corte, justo en la hora del latido; y un segundo despues, no vale
    assert metrics.barrido_de_liquidaciones({**fila, "detail": json.dumps(d)})
    d.update(source_cutoff_ts=int(ahora.timestamp()) + 1)
    assert metrics.barrido_de_liquidaciones({**fila, "detail": json.dumps(d)}) is None
