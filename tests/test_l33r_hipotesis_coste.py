"""L33-R · /api/hypothesis recorre el libro del mercado pedido y da el MISMO coste que /api/scalp/execution-cost.

Las dos rutas enteras sobre Postgres, dentro de una transaccion que se deshace: `now()` queda quieto, asi que las
dos ven la misma foto a la misma edad y los bordes son exactos.
"""

from __future__ import annotations

import os
import random
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from types import SimpleNamespace
from typing import Any

import asyncpg
import httpx
import pytest
import pytest_asyncio
from fastapi import HTTPException
from test_l33_coste_ejecucion import (
    FALTA_FOTO,
    NO_ES_UN_TAMANO,
    SIN,
    TREINTA_PB,
    UN_PB,
    libro_de,
    pon,
)

from app import api
from app.rutas.contexto import desk_state
from app.rutas.estructura import hypothesis
from app.rutas.scalp import scalp_execution_cost

DEL_LADO = ("plan_coherence", "plan_incoherencias", "plan_warning")  # solo la hipotesis declara largo o corto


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


def charca(conn: asyncpg.Connection) -> SimpleNamespace:
    @asynccontextmanager
    async def adquiere() -> AsyncIterator[asyncpg.Connection]:
        yield conn

    return SimpleNamespace(acquire=adquiere)


def plan(**cambios: Any) -> dict[str, Any]:
    pide: dict[str, Any] = dict(symbol="BTC", size_usd=10_000, exchange="bybit", entry=100_000, target=101_000,
                                stop=99_000, fee_bps_per_side=2, order_type="market")
    return {**pide, **cambios}


async def hipotesis(conn: asyncpg.Connection, **cambios: Any) -> dict[str, Any]:
    peticion = SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(pool=charca(conn))))
    return await hypothesis(peticion, **plan(**cambios))  # type: ignore[arg-type]


async def ejecucion(conn: asyncpg.Connection, **cambios: Any) -> dict[str, Any]:
    return (await hipotesis(conn, **cambios))["execution"]


async def coste(conn: asyncpg.Connection, **cambios: Any) -> dict[str, Any]:
    peticion = SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(pool=charca(conn))))
    pide = plan(**cambios)
    pide.setdefault("sizes", str(pide["size_usd"] or 1_000))
    return (await scalp_execution_cost(peticion, **pide))["assessment"]  # type: ignore[arg-type]


def comun(a: dict[str, Any]) -> dict[str, Any]:
    """Todo lo que la evaluacion publica menos lo que depende del lado de la tesis."""
    return {**{k: v for k, v in a.items() if k not in DEL_LADO}, "inputs": {**a["inputs"], "side": None}}


def sin_veredicto(a: dict[str, Any]) -> bool:
    return (a["status"], a["verdict"]) == SIN and a["cost_to_target_band"] is None and a["cost_to_risk_band"] is None


# ---------------- el mismo coste en las dos rutas ----------------


@pytest.mark.parametrize(("exchange", "total", "dice"), [("binance", 5.0, "aceptable"), ("bybit", 34.0, "prohibitivo")])
async def test_la_hipotesis_da_el_coste_del_mercado_pedido(bd, exchange, total, dice) -> None:
    await pon(bd, "binance", *UN_PB)
    await pon(bd, "bybit", *TREINTA_PB)
    h = await hipotesis(bd, exchange=exchange)
    a = h["execution"]
    assert (a["status"], a["verdict"], a["total_cost_bps"], a["missing_inputs"]) == ("EVALUADO", dice, total, [])
    assert a["inputs"]["exchange"] == exchange
    assert comun(a) == comun(await coste(bd, exchange=exchange))
    # La otra cifra de spread de la respuesta es la misma, no la del mercado mas estrecho.
    assert h["spread_bps"] == a["cost_components_bps"]["spread_bps"] == pytest.approx(total - 4)


@pytest.mark.parametrize("nadie", [None, ""])
async def test_sin_nombrar_mercado_las_dos_usan_bybit_y_lo_dicen(bd, nadie) -> None:
    await pon(bd, "binance", *UN_PB)
    await pon(bd, "bybit", *TREINTA_PB)
    a, c = await ejecucion(bd, exchange=nadie), await coste(bd, exchange=nadie)
    assert a["inputs"]["exchange"] == c["inputs"]["exchange"] == "bybit"
    assert comun(a) == comun(c) == comun(await coste(bd, exchange="bybit"))
    assert a["total_cost_bps"] == 34.0


async def test_un_mercado_que_no_se_guarda_no_toma_prestado_el_de_otro(bd) -> None:
    await pon(bd, "bybit", *UN_PB)
    a = await ejecucion(bd, exchange="okx")
    assert sin_veredicto(a) and FALTA_FOTO in a["missing_inputs"] and a["inputs"]["exchange"] == "okx"
    with pytest.raises(HTTPException) as e:  # L75, fila 13: la otra ruta ya no lo admite, y dice cuales
        await coste(bd, exchange="okx")
    assert e.value.status_code == 422 and "exchange debe ser uno de: binance, bybit" in str(e.value.detail)


def escalera(azar: random.Random, medio: float) -> list[list[list[float]]]:
    hondo, ancho, n = azar.choice([3_000, 50_000, 900_000]), azar.choice([0.05, 1, 9]), azar.choice([1, 10, 50])
    return [[[medio * (1 + s * (ancho + 2 * k) / 10_000), azar.uniform(0.3, 2) * hondo / medio] for k in range(n)]
            for s in (-1, 1)]


async def test_200_planes_al_azar_dan_lo_mismo_en_las_dos_rutas(bd) -> None:
    azar = random.Random("l33r")
    vistos: dict[str, int] = {}
    medio = 0.0
    for n in range(200):
        if n % 4 == 0:
            medio = azar.choice([100_000.0, 4_000.0, 200.0])
            for exchange in ("binance", "bybit"):
                await pon(bd, exchange, *escalera(azar, medio), edad=azar.choice([0.1, 5, 29, 30, 31]))
        largo = azar.choice([1, -1])
        pide: dict[str, Any] = dict(
            size_usd=azar.choice([None, 0.01, 100, 10_000, 10_000, 250_000, 5_000_000]),
            exchange=azar.choice([None, "binance", "bybit"]), entry=medio,
            target=None if n % 10 == 0 else medio * (1 + largo * azar.uniform(0.0005, 0.05)),
            stop=None if n % 10 == 5 else medio * (1 - largo * azar.uniform(0.0005, 0.03)),
            fee_bps_per_side=azar.choice([0, 0.2, 2, 5.5]), funding_bps=azar.choice([None, 0.0, 1.0]),
            profile=azar.choice(["intradia", "swing"]),
        )
        c, lado = await coste(bd, **pide), "long" if largo > 0 else "short"
        a = await ejecucion(bd, **pide, direction=lado)
        assert comun(a) == comun(c), pide
        assert a["inputs"]["side"] == lado
        vistos[a["verdict"]] = vistos.get(a["verdict"], 0) + 1
    assert set(vistos) == {"SIN EVALUAR", "aceptable", "ajustado", "prohibitivo"} and min(vistos.values()) >= 5, vistos


# ---------------- la foto: fresca, en el borde, ausente, de otro, cruzada, repetida ----------------


@pytest.mark.parametrize(("edad", "vale"), [(29.0, True), (30.0, True), (30.000001, False), (31.0, False),
                                            (-0.5, True), (-0.500001, False)])
async def test_la_edad_de_la_foto(bd, edad, vale) -> None:
    await pon(bd, "binance", *UN_PB)
    await pon(bd, "bybit", *UN_PB, edad=edad)
    a = await ejecucion(bd)
    if vale:
        assert (a["status"], a["verdict"], a["total_cost_bps"]) == ("EVALUADO", "aceptable", 5.0)
    else:
        assert sin_veredicto(a) and FALTA_FOTO in a["missing_inputs"]
        assert a["cost_components_bps"]["spread_bps"] is None and a["cost_components_bps"]["slippage_bps"] is None


@pytest.mark.parametrize("hay", [[], ["binance"]])
async def test_sin_foto_del_mercado_no_hay_coste(bd, hay) -> None:
    for exchange in hay:
        await pon(bd, exchange, *UN_PB)
    h = await hipotesis(bd)
    a = h["execution"]
    assert sin_veredicto(a) and FALTA_FOTO in a["missing_inputs"]
    assert h["spread_bps"] is None and a["total_cost_bps"] == 4.0  # solo las comisiones declaradas


async def test_sin_foto_no_se_presta_el_spread_del_resumen(bd) -> None:
    """El resumen (`combined`) si tiene spread, y /api/desk/state lo sirve; un plan de bybit sin foto, no."""
    await bd.execute(
        "INSERT INTO orderbook_snapshot(ts,symbol,exchange,bid_px,ask_px,mid_px,spread_bps,venue_count) "
        "VALUES(now(),'BTCUSDT_PERP.A','combined',99995,100005,100000,1.0,2)")
    peticion = SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(pool=charca(bd))))
    mesa = (await desk_state(peticion, "BTC"))["components"]["hypothesis"]  # type: ignore[arg-type]
    assert mesa["spread_bps"] == mesa["execution"]["cost_components_bps"]["spread_bps"] == 1.0
    h = await hipotesis(bd)
    assert h["spread_bps"] is None and h["execution"]["cost_components_bps"]["spread_bps"] is None
    assert FALTA_FOTO in h["execution"]["missing_inputs"]


@pytest.mark.parametrize(("ask", "vale"), [(100_000.1, True), (100_000, True), (99_999.9, False)])
async def test_el_libro_cruzado_no_da_veredicto(bd, ask, vale) -> None:
    await pon(bd, "bybit", [[100_000, 100]], [[ask, 100]])
    a = await ejecucion(bd)
    assert (a["status"] == "EVALUADO") is vale and sin_veredicto(a) is not vale
    assert (a["cost_components_bps"]["spread_bps"] is not None) is vale


async def test_la_foto_repetida_no_cambia_y_la_nueva_sustituye(bd) -> None:
    await pon(bd, "bybit", *UN_PB, edad=5)
    una = await ejecucion(bd)
    await pon(bd, "bybit", *UN_PB, edad=5)
    assert await ejecucion(bd) == una
    await pon(bd, "bybit", *TREINTA_PB, edad=1)
    assert (await ejecucion(bd))["total_cost_bps"] == 34.0


# ---------------- la orden entera y el plan ----------------


@pytest.mark.parametrize("fino", ["buy", "sell"])
@pytest.mark.parametrize(("usd", "vale"), [(9_999, True), (10_000, True), (10_001, False)])
async def test_la_profundidad_exacta_y_un_dolar_mas(bd, fino, usd, vale) -> None:
    await pon(bd, "bybit", *libro_de(10_000 if fino == "buy" else 1e9, 10_000 if fino == "sell" else 1e9))
    a = await ejecucion(bd, size_usd=usd)
    if vale:
        assert (a["status"], a["missing_inputs"]) == ("EVALUADO", [])
        return
    lado = "compra" if fino == "buy" else "venta"
    assert sin_veredicto(a) and len(a["missing_inputs"]) == 1
    assert a["missing_inputs"][0].startswith(f"profundidad de {lado} para todo el tamaño")


@pytest.mark.parametrize(("quita", "falta", "bandas"), [
    ("target", "objetivo", (None, "aceptable")), ("stop", "stop", ("aceptable", None)),
    ("fee_bps_per_side", "comision", (None, None)), ("size_usd", "tamaño", (None, None)),
])
async def test_cada_dato_del_plan_que_falta_solo(bd, quita, falta, bandas) -> None:
    """Sin objetivo o sin stop falta plan, no coste: la banda que si se puede leer es la de L33."""
    await pon(bd, "bybit", *UN_PB)
    a = await ejecucion(bd, **{quita: None})
    assert (a["status"], a["verdict"], a["missing_inputs"]) == (*SIN, [falta])
    assert (a["cost_to_target_band"], a["cost_to_risk_band"]) == bandas
    assert a["cost_components_bps"]["spread_bps"] == pytest.approx(1.0)  # sin tamaño, el spread del mercado sigue
    assert (a["cost_components_bps"]["slippage_bps"] is None) is (quita == "size_usd")
    assert comun(a) == comun(await coste(bd, **{quita: None}))


async def test_sin_entrada_la_hipotesis_no_toma_el_precio_de_futuros(bd) -> None:
    """La ruta del coste pone por omision el precio de futuros del resumen; la hipotesis dice que falta, como siempre."""
    await pon(bd, "bybit", *UN_PB)
    a = await ejecucion(bd, entry=None)
    assert sin_veredicto(a) and a["missing_inputs"] == ["entrada"] and a["total_cost_bps"] == 5.0


# ---------------- el slippage que escribe quien llama ----------------


@pytest.mark.parametrize("escrito", [0, 0.5, 10, 500])
async def test_el_slippage_escrito_no_mueve_lo_que_mide_el_libro(bd, escrito) -> None:
    await pon(bd, "bybit", *UN_PB)
    con, sin = await ejecucion(bd, slippage_bps=escrito), await ejecucion(bd)
    assert (con["status"], con["verdict"]) == ("EVALUADO", "aceptable")
    assert {**con, "note": ""} == {**sin, "note": ""}


@pytest.mark.parametrize("caso", ["sin foto", "vieja", "un lado", "sin tamaño"])
async def test_el_slippage_escrito_se_sirve_de_diagnostico_sin_veredicto(bd, caso) -> None:
    """Donde el libro no da la cifra, la de siempre: dos veces la escrita, sin veredicto ni bandas."""
    if caso != "sin foto":
        await pon(bd, "bybit", [] if caso == "un lado" else UN_PB[0], UN_PB[1], edad=31 if caso == "vieja" else 1)
    a = await ejecucion(bd, slippage_bps=10, size_usd=None if caso == "sin tamaño" else 10_000)
    assert sin_veredicto(a) and a["missing_inputs"]
    assert a["cost_components_bps"]["slippage_bps"] == 20.0
    assert a["total_cost_bps"] == (25.0 if caso == "sin tamaño" else 24.0)


async def test_un_slippage_escrito_que_no_es_numero_no_es_un_cero(bd) -> None:
    a = await ejecucion(bd, slippage_bps=float("nan"))
    assert a["cost_components_bps"]["slippage_bps"] is None and sin_veredicto(a)


# ---------------- por HTTP: el tamaño de la peticion · /api/desk/state ----------------


@pytest_asyncio.fixture
async def cliente(bd, monkeypatch) -> AsyncIterator[httpx.AsyncClient]:
    monkeypatch.setattr(api, "SETTINGS",
                        SimpleNamespace(API_INTERNAL_TOKEN="t", API_INTERNAL_ALLOWED_CIDRS=("127.0.0.1/32",)))
    monkeypatch.setattr(api.app.state, "pool", charca(bd), raising=False)
    await pon(bd, "bybit", *UN_PB)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=api.app), base_url="http://localhost",
                                 headers={"X-Internal-Token": "t"}) as c:
        yield c


@pytest.mark.parametrize("ruta", ["/api/hypothesis", "/api/scalp/execution-cost"])
async def test_por_http_un_tamano_malo_es_un_422_con_su_frase(cliente, ruta) -> None:
    frase = {"detail": "size_usd debe ser un número de USD mayor que 0 y hasta 5.000.000"}
    for malo in sorted({str(x) for x in NO_ES_UN_TAMANO}):
        r = await cliente.get(ruta, params={"symbol": "BTC", "size_usd": malo})
        assert (r.status_code, r.json()) == (422, frase), malo
    sin = await cliente.get(ruta, params={"symbol": "BTC"})
    a = sin.json().get("execution") or sin.json()["assessment"]
    assert sin.status_code == 200 and sin_veredicto(a) and "tamaño" in a["missing_inputs"]


async def test_por_http_el_tamano_del_tope_y_el_minimo(cliente) -> None:
    for usd in ("0.01", "25000", "5000000"):
        q = {k: str(v) for k, v in plan(size_usd=usd).items()}
        a = (await cliente.get("/api/hypothesis", params=q)).json()["execution"]
        c = (await cliente.get("/api/scalp/execution-cost", params={**q, "sizes": usd})).json()["assessment"]
        assert (a["status"], a["inputs"]["size_usd"]) == ("EVALUADO", float(usd))
        assert comun(a) == comun(c)


async def test_desk_state_no_recorre_ningun_libro_ni_da_veredicto(bd) -> None:
    await pon(bd, "bybit", *UN_PB)
    peticion = SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(pool=charca(bd))))
    a = (await desk_state(peticion, "BTC"))["components"]["hypothesis"]["execution"]  # type: ignore[arg-type]
    assert sin_veredicto(a) and a["inputs"]["exchange"] is None and a["cost_components_bps"]["slippage_bps"] is None


# ---------------- los textos dicen lo que se sabe ----------------

SUPUESTO = "La salida se mide sobre el libro de HOY: es un supuesto"
NO_RECORRE = "En esta evaluacion no entra ningun recorrido del libro"
LIMITE = "Que no quepa en ellos no dice que el mercado no tenga esa profundidad."


async def test_la_nota_es_verdad_en_las_tres_rutas(bd) -> None:
    await pon(bd, "bybit", *UN_PB)
    peticion = SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(pool=charca(bd))))
    mesa = (await desk_state(peticion, "BTC"))["components"]["hypothesis"]["execution"]["note"]  # type: ignore[arg-type]
    con, ruta = (await ejecucion(bd))["note"], (await coste(bd))["note"]
    assert con == ruta and SUPUESTO in con and NO_RECORRE not in con and "mercado mas estrecho" not in con
    # La Mesa no recorre ningun libro y su spread es el del resumen: ni supuesto de salida ni mercado.
    assert NO_RECORRE in mesa and "queda sin dato" in mesa and SUPUESTO not in mesa and "mercado mas estrecho" in mesa
    for nota in (mesa, con, (await ejecucion(bd, size_usd=None))["note"], (await coste(bd, size_usd=None))["note"]):
        assert LIMITE in nota and "SIN EVALUAR" in nota
    # Sin tamaño tampoco entra ningun recorrido, aunque la ruta haya leido el libro.
    assert NO_RECORRE in (await ejecucion(bd, size_usd=None))["note"]


async def test_la_nota_dice_que_se_hizo_con_el_slippage_escrito(bd) -> None:
    sin_libro = (await ejecucion(bd, slippage_bps=7.5))["note"]
    assert "el slippage es el declarado (7.5 pb por lado) y no prueba que la orden quepa" in sin_libro
    await pon(bd, "bybit", *UN_PB)
    con_libro = (await ejecucion(bd, slippage_bps=7.5))["note"]
    assert "El slippage declarado (7.5 pb por lado) no entra en la cuenta" in con_libro and SUPUESTO in con_libro
    assert "declarado" not in (await ejecucion(bd))["note"]


@pytest.mark.parametrize("niveles", [1, 10, 50])
async def test_la_profundidad_que_falta_dice_cuantos_niveles_se_miraron(bd, niveles) -> None:
    lados = [[[100_000 + s * (n + 1), 0.001] for n in range(niveles)] for s in (-1, 1)]
    lados[0][-1] = [0, 5]  # un nivel guardado que no vale cuenta como guardado
    await pon(bd, "bybit", *lados)
    for a in (await ejecucion(bd), await coste(bd)):
        assert sin_veredicto(a) and a["missing_inputs"][-2:] == [
            f"profundidad de {lado} para todo el tamaño (no cabe en los niveles guardados del libro: {niveles})"
            for lado in ("compra", "venta")]


async def test_sin_recorrido_no_se_habla_de_niveles(bd) -> None:
    """Con la foto vieja no se ha mirado ningun nivel: falta la profundidad, y no se dice que no quepa."""
    await pon(bd, "bybit", *UN_PB, edad=31)
    for a in (await ejecucion(bd), await coste(bd)):
        assert a["missing_inputs"] == [FALTA_FOTO, "profundidad de compra para todo el tamaño",
                                       "profundidad de venta para todo el tamaño"]
