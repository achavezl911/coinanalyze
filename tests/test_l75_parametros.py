"""L75 · UN PARAMETRO SIN SENTIDO ES UN 422 que nombra el parametro y lo que admite (filas 13, 14, 16, 17 y 18 de L69).

Se llama a cada ruta con un pool que avisa si se toca: lo rechazado no llega a la base; lo admitido, si. A cada lado del
borde, una unidad.
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest
from fastapi import HTTPException

from app.daily_agg import BASELINE_METRICS, DAILY_VERDICT_LOGIC_VERSION
from app.entradas import reglamento
from app.rutas import contexto, estructura, operacion, scalp


class Llego(Exception):
    """La peticion paso la puerta y fue a por la base."""


class _Pool:
    def acquire(self):
        raise Llego


PIDE = SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(pool=_Pool())), query_params={}, headers={})


def _omisiones(ruta) -> dict:
    """Lo que FastAPI pondria: los `Query(...)` por su valor."""
    import inspect

    fuera = {}
    for nombre, p in inspect.signature(ruta).parameters.items():
        if nombre not in ("request", "response") and p.default is not inspect.Parameter.empty:
            fuera[nombre] = getattr(p.default, "default", p.default)
    return fuera


async def _pide(ruta, **q):
    await ruta(PIDE, **{**_omisiones(ruta), **q})


async def rechaza(ruta, nombre: str, admite: str, **q) -> None:
    with pytest.raises(HTTPException) as e:
        await _pide(ruta, **q)
    assert e.value.status_code == 422
    assert str(e.value.detail).startswith(f"{nombre} debe ser") and admite in str(e.value.detail), e.value.detail


async def admite(ruta, **q) -> None:
    with pytest.raises(Llego):
        await _pide(ruta, **q)


COSTE = (scalp.scalp_execution_cost, {"symbol": "BTC"})
HIPOTESIS = (estructura.hypothesis, {"symbol": "BTC", "direction": "long"})
DOS = pytest.mark.parametrize(("ruta", "q"), [COSTE, HIPOTESIS], ids=["execution-cost", "hypothesis"])


@DOS
@pytest.mark.parametrize("nombre", ["entry", "target", "stop"])
async def test_un_precio_es_mayor_que_cero(ruta, q, nombre):
    for malo in (0.0, -0.01, -99_500.0):
        await rechaza(ruta, nombre, "mayor que 0", **q, **{nombre: malo})
    for bueno in (0.01, 99_500.0, None, float("nan"), float("inf")):  # lo que no es finito sigue siendo no darlo (L33-N)
        await admite(ruta, **q, **{nombre: bueno})


@DOS
async def test_una_comision_no_es_negativa(ruta, q):
    for malo in (-0.01, -5.5):
        await rechaza(ruta, "fee_bps_per_side", "mayor o igual que 0", **q, fee_bps_per_side=malo)
    for bueno in (0.0, 0.01, 5.5, None, float("nan")):
        await admite(ruta, **q, fee_bps_per_side=bueno)


async def test_el_deslizamiento_de_la_hipotesis_no_es_negativo():
    ruta, q = HIPOTESIS
    await rechaza(ruta, "slippage_bps", "mayor o igual que 0", **q, slippage_bps=-0.01)
    await admite(ruta, **q, slippage_bps=0.0)


@DOS
async def test_el_tipo_de_orden_es_uno_de_los_conocidos(ruta, q):
    for malo in ("nada", "MARKET", "stop"):
        await rechaza(ruta, "order_type", "market, limit, taker, maker", **q, order_type=malo)
    for bueno in ("market", "limit", "taker", "maker", None, ""):
        await admite(ruta, **q, order_type=bueno)


@DOS
@pytest.mark.parametrize("malo", ["0", "-1", "nan", "texto"])
async def test_el_tamano_ya_se_rechazaba(ruta, q, malo):
    with pytest.raises(HTTPException) as e:
        await _pide(ruta, **q, size_usd=malo)
    assert e.value.status_code == 422 and "size_usd" in str(e.value.detail)


async def test_el_mercado_es_uno_de_los_que_se_guardan():
    ruta, q = COSTE
    for malo in ("okx", "ninguno", "Binance"):
        await rechaza(ruta, "exchange", "binance, bybit", **q, exchange=malo)
    for bueno in ("binance", "bybit", None, ""):
        await admite(ruta, **q, exchange=bueno)


async def test_la_hipotesis_sigue_admitiendo_el_mercado_de_k79():
    """harness/checks/K79 pide exchange=ninguno y espera un 200 sin veredicto: ahi no se cierra."""
    ruta, q = HIPOTESIS
    await admite(ruta, **q, exchange="ninguno")


async def test_el_funding_si_puede_ser_negativo():
    ruta, q = HIPOTESIS
    await admite(ruta, **q, funding_bps=-3.0)


async def test_la_metrica_de_las_tasas_base():
    for malo in ("nada", "", "DELTA_RATIO"):
        await rechaza(contexto.metric_baselines, "metric", ", ".join(BASELINE_METRICS), symbol="BTC", metric=malo)
    for bueno in BASELINE_METRICS:
        await admite(contexto.metric_baselines, symbol="BTC", metric=bueno)


async def test_la_version_del_reglamento():
    versiones = [v["version"] for v in reglamento.cargar_valido()["versiones"]]
    for malo in ("entradas-v0", "", versiones[0].upper() + "x"):
        await rechaza(operacion.entradas, "version", versiones[-1], version=malo)
    for bueno in (*versiones, None):  # las retiradas tambien: su historia se consulta
        await admite(operacion.entradas, version=bueno)


async def test_un_reglamento_que_no_valida_no_se_convierte_en_un_422(monkeypatch):
    def roto():
        raise ValueError("no valida")

    monkeypatch.setattr(operacion.reglamento, "cargar_valido", roto)
    await admite(operacion.entradas, version="la-que-sea")


async def test_la_version_del_veredicto_diario():
    familia, _, ultima = DAILY_VERDICT_LOGIC_VERSION.rpartition("-v")
    n = int(ultima)
    for malo in (f"{familia}-v0", f"{familia}-v{n + 1}", "scalp-summary-v2", ""):
        await rechaza(estructura.verdicts, "logic_version", f"{familia}-v1 a {DAILY_VERDICT_LOGIC_VERSION}", symbol="BTC", logic_version=malo)
    for bueno in (f"{familia}-v1", f"{familia}-v{n}", None):
        await admite(estructura.verdicts, symbol="BTC", logic_version=bueno)
