"""L33 · /api/scalp/execution-cost: el coste es el del mercado pedido, de la orden ENTERA y de los DOS lados.

- Z4-01: spread y slippage salen de la misma foto del mercado que se pidio; sin foto fresca no hay coste.

Cada prueba llama a la ruta entera sobre Postgres (SQL real) dentro de una transaccion que se deshace:
`now()` queda quieto y los bordes de edad son exactos al microsegundo.
"""

from __future__ import annotations

import json
import os
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from types import SimpleNamespace
from typing import Any

import asyncpg
import pytest
import pytest_asyncio

from app.rutas.scalp import scalp_execution_cost
from app.scalp_logic import execution_assessment

BTC = "BTCUSDT_PERP.A"
SIN = ("SIN EVALUAR", "SIN EVALUAR")
FALTA_FOTO = "spread de una foto fresca del mercado"
UN_PB = ([[99_995, 100]], [[100_005, 100]])
TREINTA_PB = ([[99_850, 100]], [[100_150, 100]])


@pytest_asyncio.fixture
async def bd() -> AsyncIterator[asyncpg.Connection]:
    dsn = os.environ.get("TEST_DATABASE_URL")
    if not dsn:
        pytest.skip("TEST_DATABASE_URL is not configured")
    conn = await asyncpg.connect(dsn, server_settings={"timezone": "UTC"})
    tx = conn.transaction()
    await tx.start()
    try:
        yield conn
    finally:
        await tx.rollback()
        await conn.close()


async def pon(conn: asyncpg.Connection, exchange: str, bids: list, asks: list,
              edad: float = 1.0, simbolo: str = BTC) -> None:
    """La escritura del colector: una fila por (symbol, exchange), sobrescrita."""
    await conn.execute(
        "INSERT INTO orderbook_depth(symbol,exchange,ts,bids,asks,levels) "
        "VALUES($1,$2,now()-make_interval(secs=>$6),$3,$4,$5) ON CONFLICT(symbol,exchange) DO UPDATE "
        "SET ts=EXCLUDED.ts,bids=EXCLUDED.bids,asks=EXCLUDED.asks,levels=EXCLUDED.levels",
        simbolo, exchange, json.dumps(bids), json.dumps(asks), min(len(bids), len(asks)), edad,
    )


async def coste(conn: asyncpg.Connection, exchange: str | None = "bybit", **cambios: Any) -> dict[str, Any]:
    @asynccontextmanager
    async def adquiere() -> AsyncIterator[asyncpg.Connection]:
        yield conn

    peticion = SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(pool=SimpleNamespace(acquire=adquiere))))
    pide: dict[str, Any] = dict(symbol="BTC", sizes="10000", size_usd=10_000, exchange=exchange, entry=100_000,
                                target=101_000, stop=99_000, fee_bps_per_side=2, order_type="market")
    return await scalp_execution_cost(peticion, **{**pide, **cambios})  # type: ignore[arg-type]


def veredicto(respuesta: dict[str, Any]) -> tuple[str, str]:
    return respuesta["assessment"]["status"], respuesta["assessment"]["verdict"]


# ---------------- Z4-01 · el mercado pedido y su foto ----------------


@pytest.mark.parametrize("simbolo", ["BTC", "ETH", "SOL"])
@pytest.mark.parametrize(("exchange", "spread", "total", "dice"), [
    ("binance", 1.0, 5.0, "aceptable"), ("bybit", 30.0, 34.0, "prohibitivo"),
])
async def test_cada_mercado_paga_su_spread(bd, simbolo, exchange, spread, total, dice) -> None:
    await pon(bd, "binance", *UN_PB, simbolo=f"{simbolo}USDT_PERP.A")
    await pon(bd, "bybit", *TREINTA_PB, simbolo=f"{simbolo}USDT_PERP.A")
    a = (await coste(bd, exchange, symbol=simbolo))["assessment"]
    assert a["cost_components_bps"]["spread_bps"] == pytest.approx(spread, abs=1e-9)
    assert (a["total_cost_bps"], a["status"], a["verdict"]) == (total, "EVALUADO", dice)
    assert a["missing_inputs"] == []
    assert (a["spread_warning"] is None) == (exchange == "binance")


async def test_sin_fila_del_mercado_pedido_no_hay_coste_ni_se_presta_el_de_otro(bd) -> None:
    await pon(bd, "binance", *UN_PB)
    r = await coste(bd, "bybit")
    assert [v["exchange"] for v in r["venues"]] == ["binance"]
    assert veredicto(r) == SIN and FALTA_FOTO in r["assessment"]["missing_inputs"]
    piezas = r["assessment"]["cost_components_bps"]
    assert piezas["spread_bps"] is None and piezas["slippage_bps"] is None


@pytest.mark.parametrize(("edad", "estado", "vale"), [
    (30.0, "VALID", True), (30.000001, "STALE", False), (-0.5, "VALID", True), (-0.500001, "ERROR", False),
])
async def test_borde_de_edad_de_la_foto(bd, edad, estado, vale) -> None:
    await pon(bd, "binance", *UN_PB)
    await pon(bd, "bybit", *UN_PB, edad=edad)
    r = await coste(bd, "bybit")
    assert r["venues"][1]["status"] == estado
    a = r["assessment"]
    if vale:
        assert (veredicto(r), a["total_cost_bps"]) == (("EVALUADO", "aceptable"), 5.0)
        return
    assert veredicto(r) == SIN and FALTA_FOTO in a["missing_inputs"]
    assert a["cost_components_bps"]["spread_bps"] is None and a["cost_components_bps"]["slippage_bps"] is None
    # El otro mercado, con su foto fresca, se sigue evaluando.
    assert veredicto(await coste(bd, "binance")) == ("EVALUADO", "aceptable")


async def test_una_foto_repetida_o_mas_nueva_sustituye_a_la_anterior(bd) -> None:
    await pon(bd, "bybit", *UN_PB, edad=5)
    una = await coste(bd, "bybit")
    await pon(bd, "bybit", *UN_PB, edad=5)
    assert await coste(bd, "bybit") == una
    await pon(bd, "bybit", *TREINTA_PB, edad=1)
    assert (await coste(bd, "bybit"))["assessment"]["total_cost_bps"] == 34.0


async def test_sin_mercado_pedido_no_se_elige_uno(bd) -> None:
    """Antes: el spread mas estrecho de uno y el slippage mas barato del otro."""
    await pon(bd, "binance", *UN_PB)
    await pon(bd, "bybit", *TREINTA_PB)
    r = await coste(bd, None)
    assert veredicto(r) == SIN and "mercado" in r["assessment"]["missing_inputs"]
    assert r["assessment"]["cost_components_bps"]["spread_bps"] is None


@pytest.mark.parametrize(("bids", "asks"), [([], UN_PB[1]), (UN_PB[0], []), ([], [])])
async def test_un_lado_vacio_no_tiene_spread(bd, bids, asks) -> None:
    await pon(bd, "bybit", bids, asks)
    a = (await coste(bd, "bybit"))["assessment"]
    assert (a["status"], a["verdict"]) == SIN and FALTA_FOTO in a["missing_inputs"]
    assert a["cost_components_bps"]["spread_bps"] is None and "spread_bps" in a["cost_components_missing"]


@pytest.mark.parametrize(("ask", "spread"), [(100_000.1, 0.01), (100_000, 0.0), (99_999.9, None)])
async def test_el_libro_cruzado_no_abarata(bd, ask, spread) -> None:
    await pon(bd, "bybit", [[100_000, 100]], [[ask, 100]])
    a = (await coste(bd, "bybit"))["assessment"]
    if spread is None:
        assert a["cost_components_bps"]["spread_bps"] is None and (a["status"], a["verdict"]) == SIN
    else:
        assert a["cost_components_bps"]["spread_bps"] == pytest.approx(spread, abs=1e-6)
        assert a["status"] == "EVALUADO"


async def test_un_primer_nivel_basura_no_es_el_mejor_precio(bd) -> None:
    await pon(bd, "bybit", [[0, 5], *TREINTA_PB[0]], [[100_001, 0], *TREINTA_PB[1]])
    assert (await coste(bd, "bybit"))["assessment"]["cost_components_bps"]["spread_bps"] == pytest.approx(30)


async def test_sin_tamano_el_spread_del_mercado_se_sirve_y_no_hay_veredicto(bd) -> None:
    await pon(bd, "bybit", *TREINTA_PB)
    a = (await coste(bd, "bybit", size_usd=None))["assessment"]
    assert (a["status"], a["missing_inputs"]) == ("SIN EVALUAR", ["tamaño"])
    assert a["total_cost_bps"] == 34.0 and a["cost_to_target_band"] is None


async def test_lo_que_pide_el_panel_no_presta_el_spread_de_nadie(bd) -> None:
    """El panel llama sin mercado ni plan: los libros salen igual y la evaluacion dice todo lo que falta."""
    await pon(bd, "binance", *UN_PB)
    r = await coste(bd, None, size_usd=None, target=None, stop=None, fee_bps_per_side=None)
    assert r["venues"][0]["buy"][0]["avg_price"] == 100_005
    assert r["assessment"]["missing_inputs"] == ["objetivo", "stop", "comision", "tamaño", "mercado", FALTA_FOTO]
    assert r["assessment"]["total_cost_bps"] is None


def test_el_evaluador_no_da_veredicto_sin_spread_ni_sin_mercado() -> None:
    plan = dict(profile="intradia", size_usd=100.0, entry=100.0, target=110.0, stop=90.0, fee_bps_per_side=1.0)
    sin_spread = execution_assessment(**plan, exchange="bybit")
    assert sin_spread["status"] == "SIN EVALUAR" and FALTA_FOTO in sin_spread["missing_inputs"]
    sin_mercado = execution_assessment(**plan, spread_bps=1.0)
    assert sin_mercado["status"] == "SIN EVALUAR" and "mercado" in sin_mercado["missing_inputs"]
    # Una banda es un veredicto: sobre un coste a medias no sale ninguna.
    assert sin_spread["cost_to_target_band"] is None and sin_spread["cost_to_risk_band"] is None
