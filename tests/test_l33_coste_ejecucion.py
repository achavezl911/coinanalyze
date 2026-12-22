"""L33 · /api/scalp/execution-cost: el coste es el del mercado pedido, de la orden ENTERA y de los DOS lados.

- Z4-01: spread y slippage salen de la misma foto del mercado que se pidio; sin foto fresca no hay coste.
- Z4-02 y Z3-15: el veredicto exige que quepa todo el nominal en la compra y en la venta, y el evaluador lo comprueba.
- Z4-03: la ida y vuelta es comprar mas vender el mismo nominal, cada uno en su lado; nunca dos veces la compra.

Cada prueba llama a la ruta entera sobre Postgres (SQL real) dentro de una transaccion que se deshace:
`now()` queda quieto y los bordes de edad son exactos al microsegundo.
"""

from __future__ import annotations

import json
import os
import random
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from fractions import Fraction
from types import SimpleNamespace
from typing import Any

import asyncpg
import pytest
import pytest_asyncio
from fastapi import HTTPException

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


async def test_sin_mercado_pedido_es_bybit_y_lo_dice(bd) -> None:
    """Antes de L33: el spread mas estrecho de uno y el slippage mas barato del otro. L33 lo dejo SIN EVALUAR;
    L33-R (decision del operador): bybit, el mismo en las dos patas, y `inputs` dice cual se uso."""
    await pon(bd, "binance", *UN_PB)
    await pon(bd, "bybit", *TREINTA_PB)
    r = await coste(bd, None)
    assert r == await coste(bd, "bybit") and r != await coste(bd, "binance")
    assert r["assessment"]["inputs"]["exchange"] == "bybit"
    assert (veredicto(r), r["assessment"]["total_cost_bps"]) == (("EVALUADO", "prohibitivo"), 34.0)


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
    """El panel llama sin mercado ni plan: los libros salen igual y la evaluacion dice todo lo que falta.
    El mercado ya no falta (L33-R: es bybit); su foto, si."""
    await pon(bd, "binance", *UN_PB)
    r = await coste(bd, None, size_usd=None, target=None, stop=None, fee_bps_per_side=None)
    assert r["venues"][0]["buy"][0]["avg_price"] == 100_005
    assert r["assessment"]["missing_inputs"] == ["objetivo", "stop", "comision", "tamaño", FALTA_FOTO]
    assert r["assessment"]["total_cost_bps"] is None


def test_el_evaluador_no_da_veredicto_sin_spread_ni_sin_mercado() -> None:
    plan = dict(profile="intradia", size_usd=100.0, entry=100.0, target=110.0, stop=90.0, fee_bps_per_side=1.0)
    sin_spread = execution_assessment(**plan, exchange="bybit")
    assert sin_spread["status"] == "SIN EVALUAR" and FALTA_FOTO in sin_spread["missing_inputs"]
    sin_mercado = execution_assessment(**plan, spread_bps=1.0)
    assert sin_mercado["status"] == "SIN EVALUAR" and "mercado" in sin_mercado["missing_inputs"]
    # Una banda es un veredicto: sobre un coste a medias no sale ninguna.
    assert sin_spread["cost_to_target_band"] is None and sin_spread["cost_to_risk_band"] is None


# ---------------- Z4-02 y Z3-15 · la orden entera en cada lado ----------------


def libro_de(usd_compra: float, usd_venta: float) -> tuple[list, list]:
    """Libro de un solo nivel por lado, a 1 pb, con esos USD exactos de profundidad (precios potencia de 2)."""
    return [[65_536.0, usd_venta / 65_536.0]], [[65_544.0, usd_compra / 65_544.0]]


@pytest.mark.parametrize("cubre", [0.0001, 0.01, 0.999, 1.0, 1.001])
@pytest.mark.parametrize("fino", ["buy", "sell", "los dos"])
async def test_el_veredicto_exige_todo_el_nominal_en_cada_lado(bd, fino, cubre) -> None:
    hondo, corto = 1e9, 10_000 * cubre
    await pon(bd, "bybit", *libro_de(corto if fino != "sell" else hondo, corto if fino != "buy" else hondo))
    r = await coste(bd, "bybit")
    a, v = r["assessment"], r["venues"][0]
    faltan = [f"profundidad de {n} para todo el tamaño (no cabe en los niveles guardados del libro: 1)" for lado, n in (("buy", "compra"), ("sell", "venta"))
              if cubre < 1 and fino in (lado, "los dos")]
    assert [v["buy"][0]["insufficient_depth"], v["sell"][0]["insufficient_depth"]] == [
        cubre < 1 and fino != "sell", cubre < 1 and fino != "buy"]
    assert a["missing_inputs"] == faltan
    # El coste de lo que si se lleno se sigue sirviendo, y no lleva ni veredicto ni banda.
    assert a["cost_components_bps"]["slippage_bps"] == pytest.approx(0, abs=1e-6)
    assert a["total_cost_bps"] == pytest.approx(4 + 8 / 65_540 * 10_000, abs=1e-3)
    if cubre < 1:
        assert veredicto(r) == SIN and a["cost_to_target_band"] is None and a["cost_to_risk_band"] is None
    else:
        assert veredicto(r) == ("EVALUADO", "aceptable")


@pytest.mark.parametrize(("sobra", "vale"), [(-0.01, False), (0.0, True), (0.01, True)])
@pytest.mark.parametrize("fino", ["buy", "sell"])
async def test_borde_de_un_centimo(bd, fino, sobra, vale) -> None:
    justo = 10_000 + sobra
    await pon(bd, "bybit", *libro_de(justo if fino == "buy" else 1e9, justo if fino == "sell" else 1e9))
    assert (veredicto(await coste(bd, "bybit")) == ("EVALUADO", "aceptable")) is vale


async def test_un_lado_vacio_no_suma_medio_slippage(bd) -> None:
    """Sin bids no hay venta que medir: el slippage entero falta, no vale el de la compra ni un cero."""
    await pon(bd, "bybit", [], [[100_005, 0.05], [100_100, 100]])
    a = (await coste(bd, "bybit"))["assessment"]
    assert a["missing_inputs"][-1] == (
        "profundidad de venta para todo el tamaño (no cabe en los niveles guardados del libro: 0)")
    assert not any("de compra" in f for f in a["missing_inputs"])


async def test_un_tamano_que_no_se_recorrio_no_toma_el_coste_de_otro(bd) -> None:
    await pon(bd, "bybit", *UN_PB)
    r = await coste(bd, "bybit", sizes="1000,5000", size_usd=7_000)
    assert veredicto(r) == SIN and r["assessment"]["cost_components_bps"]["slippage_bps"] is None
    # Repetido y desordenado en la lista: la fila de ese tamano es la misma.
    r = await coste(bd, "bybit", sizes="7000,1000,7000", size_usd=7_000)
    assert veredicto(r) == ("EVALUADO", "aceptable")


def patas(tamano: float = 10_000.0, **cambios: Any) -> dict[str, Any]:
    pata = {"size_usd": tamano, "slippage_bps": 0.5, "insufficient_depth": False, "shortfall_usd": 0.0}
    return {"exchange": "bybit", "buy": dict(pata), "sell": {**pata, **cambios}}


PLAN = dict(profile="intradia", spread_bps=1.0, fee_bps_per_side=2.0, size_usd=10_000.0, exchange="bybit",
            entry=100.0, target=102.0, stop=99.0)


@pytest.mark.parametrize("prueba", [
    0.5,  # un numero suelto
    None,
    {},
    patas(5_000.0),  # la prueba de otro tamaño
    {**patas(), "exchange": "binance"},  # la de otro mercado
    {k: v for k, v in patas().items() if k != "exchange"},
    {**patas(), "sell": None},
    {**patas(), "buy": None},
    patas(insufficient_depth=True),
    patas(insufficient_depth=None),
    patas(shortfall_usd=0.01),  # dice que llena y le falta un centimo
    patas(shortfall_usd=None),
    patas(slippage_bps=None),
])
def test_el_evaluador_exige_la_prueba_y_no_se_fia_de_quien_llama(prueba) -> None:
    out = execution_assessment(**PLAN, slippage_bps=prueba)
    assert (out["status"], out["verdict"]) == SIN
    assert any(f.startswith("profundidad de ") for f in out["missing_inputs"])
    assert out["cost_to_target_band"] is None and out["cost_to_risk_band"] is None
    bueno = execution_assessment(**PLAN, slippage_bps=patas())
    assert (bueno["status"], bueno["verdict"], bueno["total_cost_bps"]) == ("EVALUADO", "aceptable", 6.0)


@pytest.mark.parametrize("falta", ["spread_bps", "fee_bps_per_side", "size_usd", "exchange"])
def test_sumar_las_piezas_que_hay_no_da_veredicto_ni_banda(falta) -> None:
    out = execution_assessment(**{**PLAN, falta: None}, slippage_bps=patas())
    assert (out["status"], out["verdict"]) == SIN and out["missing_inputs"]
    assert out["cost_to_target_band"] is None and out["cost_to_risk_band"] is None


def test_sin_stop_la_banda_del_objetivo_se_lee_igual_y_no_hay_veredicto() -> None:
    """Falta el plan, no el coste: la banda del objetivo es la de siempre."""
    out = execution_assessment(**{**PLAN, "stop": None}, slippage_bps=patas())
    assert (out["status"], out["missing_inputs"]) == ("SIN EVALUAR", ["stop"])
    assert (out["cost_to_target_band"], out["cost_to_risk_band"]) == ("aceptable", None)


def test_el_funding_sin_declarar_sigue_sin_impedir_el_veredicto() -> None:
    out = execution_assessment(**PLAN, slippage_bps=patas())
    assert (out["status"], out["cost_components_missing"]) == ("EVALUADO", ["funding_bps"])


# ---------------- Z4-03 · comprar mas vender, cada uno en su lado ----------------


def a_mano(niveles: list, usd: int) -> Fraction | None:
    """Slippage en pb de gastar `usd` en esos niveles, con fracciones exactas y sin mirar walk_book. None: no cabe."""
    queda, monedas = Fraction(usd), Fraction(0)
    for precio, cantidad in niveles:
        p, q = Fraction(precio), Fraction(cantidad)
        gasta = min(queda, p * q)
        monedas, queda = monedas + gasta / p, queda - gasta
    return None if queda else abs(Fraction(usd) / monedas / Fraction(niveles[0][0]) - 1) * 10_000


@pytest.mark.parametrize(("bids", "asks", "caro"), [
    ([[99_995, 0.01], [99_500, 1]], [[100_005, 1]], "sell"),
    ([[99_995, 1]], [[100_005, 0.01], [100_500, 1]], "buy"),
])
async def test_un_lado_caro_se_paga_una_vez_en_cualquier_sentido(bd, bids, asks, caro) -> None:
    await pon(bd, "bybit", bids, asks)
    r = await coste(bd, "bybit")
    a = r["assessment"]
    pagado = {lado: r["venues"][0][lado][0]["slippage_bps"] for lado in ("buy", "sell")}
    assert pagado[caro] > 44 and min(pagado.values()) < 0.01
    assert a["cost_components_bps"]["slippage_bps"] == pagado["buy"] + pagado["sell"]
    assert a["total_cost_bps"] == round(5 + pagado["buy"] + pagado["sell"], 3)
    assert veredicto(r) == ("EVALUADO", "prohibitivo")


@pytest.mark.parametrize(("simbolo", "medio"), [("BTC", 100_000), ("ETH", 4_000), ("SOL", 200)])
async def test_contra_un_recorrido_independiente_del_libro(bd, simbolo, medio) -> None:
    """Tres monedas, 100 a 1.000.000 USD, 6 libros por moneda: el total sale del libro contado con fracciones."""
    azar = random.Random(f"l33-{simbolo}")
    vistos = {"EVALUADO": 0, "SIN EVALUAR": 0}
    tamanos = [100, 1_000, 5_000, 10_000, 50_000, 100_000, 400_000, 1_000_000]
    for _ in range(6):
        hondo = {lado: azar.choice([5_000, 60_000, 400_000]) for lado in ("bids", "asks")}
        libro = {}
        for lado, signo in (("bids", -1), ("asks", 1)):
            precios = [round(medio * (1 + signo * (0.5 + n * azar.uniform(1, 3)) / 10_000), 6) for n in range(10)]
            precios.sort(reverse=signo < 0)
            libro[lado] = [[p, round(azar.uniform(0.2, 1.8) * hondo[lado] / p, 6)] for p in precios]
        await pon(bd, "bybit", libro["bids"], libro["asks"], simbolo=f"{simbolo}USDT_PERP.A")
        ask, bid = Fraction(libro["asks"][0][0]), Fraction(libro["bids"][0][0])
        spread = (ask - bid) / ((ask + bid) / 2) * 10_000
        for usd in tamanos:
            a = (await coste(bd, "bybit", symbol=simbolo, sizes=",".join(map(str, tamanos)), size_usd=usd,
                             entry=medio, target=medio * 1.01, stop=medio * 0.99))["assessment"]
            compra, venta = a_mano(libro["asks"], usd), a_mano(libro["bids"], usd)
            vistos[a["status"]] += 1
            assert (a["status"] == "EVALUADO") is (compra is not None and venta is not None), (usd, a)
            corto = "profundidad de {} para todo el tamaño (no cabe en los niveles guardados del libro: 10)"
            assert (corto.format("compra") in a["missing_inputs"]) is (compra is None)
            assert (corto.format("venta") in a["missing_inputs"]) is (venta is None)
            if compra is None or venta is None:
                continue
            total = float(4 + spread + compra + venta)
            assert a["total_cost_bps"] == pytest.approx(total, abs=2e-3)
            peor = "aceptable" if total <= 10 else "ajustado" if total <= 25 else "prohibitivo"
            assert a["cost_to_target_band"] == peor, (usd, total)
    assert min(vistos.values()) >= 6, vistos


async def test_el_lado_vacio_deja_el_slippage_sin_dato(bd) -> None:
    await pon(bd, "bybit", [], [[100_005, 0.05], [100_100, 100]])
    a = (await coste(bd, "bybit"))["assessment"]
    assert a["cost_components_bps"]["slippage_bps"] is None and "slippage_bps" in a["cost_components_missing"]


async def test_el_texto_declara_el_supuesto_de_la_salida(bd) -> None:
    await pon(bd, "bybit", *UN_PB)
    nota = (await coste(bd, "bybit"))["assessment"]["note"]
    assert "La salida se mide sobre el libro de HOY: es un supuesto" in nota and "SIN EVALUAR" in nota


def test_un_slippage_declarado_sigue_siendo_por_lado_y_solo_diagnostico() -> None:
    """Lo que escribe quien llama, sin libro que lo mida: misma cifra que antes, sin veredicto."""
    out = execution_assessment(**PLAN, slippage_bps=0.5)
    assert out["cost_components_bps"]["slippage_bps"] == 1.0 and out["total_cost_bps"] == 6.0
    assert (out["status"], out["verdict"]) == SIN


# ---------------- L33-R · el tamaño de la peticion ----------------

NO_ES_UN_TAMANO = [0, -1, -0.01, "0", "abc", "", "nan", "inf", "-inf", float("nan"), float("inf"), 5_000_000.01, "1e400"]


@pytest.mark.parametrize("malo", NO_ES_UN_TAMANO)
async def test_lo_que_no_es_un_tamano_es_un_422_que_lo_dice(bd, malo) -> None:
    await pon(bd, "bybit", *UN_PB)
    with pytest.raises(HTTPException) as e:
        await coste(bd, "bybit", size_usd=malo)
    assert (e.value.status_code, e.value.detail) == (
        422, "size_usd debe ser un número de USD mayor que 0 y hasta 5.000.000")


async def test_los_bordes_del_tamano_y_el_texto_de_la_url(bd) -> None:
    await pon(bd, "bybit", *UN_PB)  # 10 millones por lado
    for usd in (0.01, 5_000_000):
        r = await coste(bd, "bybit", sizes=str(usd), size_usd=str(usd))
        assert veredicto(r) == ("EVALUADO", "aceptable") and r["assessment"]["inputs"]["size_usd"] == float(usd)
    # La misma regla en la lista: un nan pasaba las dos comparaciones y el libro se recorria con el.
    with pytest.raises(HTTPException) as e:
        await coste(bd, "bybit", sizes="1000,nan", size_usd=1_000)
    assert e.value.status_code == 422
