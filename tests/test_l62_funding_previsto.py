"""L62, punto 2 · el funding previsto se rellena con derivados_vivo.funding_previsto x 100.

La equivalencia, con lo grabado: la respuesta de Binance del 2026-12-14 04:07:21-23Z (tests/fixtures/
derivados_vivo_20261214.json) contra la barra de las 04:05Z que el proveedor sirvio para ese mismo bucket (muestra de
mercado 20261214-1425, predicted_funding_rate). Es UN instante por moneda: prueba la unidad y el signo, no cuanto se
separan las dos series a lo largo del dia; eso lo mide el operador en produccion con el SELECT de la entrega.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path

import pytest
from l62_apoyo import BTC, P5, PREVISTO, Proveedor, corre, esquema_nuevo, fila, hueco
from test_l62_captura_propia import _captura, _muestras
from test_l62_fila_nula import ciclo

import app.data_gaps as G
from scripts.recupera_huecos import HORIZONTE_METRICAS

GRABADO = json.loads((Path(__file__).parent / "fixtures/derivados_vivo_20261214.json").read_text(encoding="utf-8"))
BARRA_0405 = {"BTC": ("0.001759", "0.001818"), "ETH": ("0.000669", "0.000763"), "SOL": ("0.000554", "0.00067")}  # low, high
T = datetime(2026, 12, 20, 12, tzinfo=UTC)
B = T - timedelta(hours=3)


@pytest.fixture
async def base():
    async with esquema_nuevo() as b:
        await b[0].execute("SELECT ensure_temporal_partitions($1, 12, 3)", T)
        G._DIFERENCIAS.clear()
        yield b[0]


@pytest.mark.parametrize("activo", sorted(BARRA_0405))
def test_unidad_y_signo_contra_la_barra_del_proveedor(activo) -> None:
    prima = GRABADO["binance"][activo]["premiumIndex"]
    cuando = datetime.fromtimestamp(prima["time"] / 1000, UTC)
    assert G.align_down(cuando, P5) == datetime(2026, 12, 14, 4, 5, tzinfo=UTC)
    bajo, alto = map(Decimal, BARRA_0405[activo])
    factor = G.SERIES_CAPTURA["predicted_funding_rate"].factor
    assert bajo <= Decimal(prima["lastFundingRate"]) * factor <= alto
    # y las otras lecturas posibles caen fuera: la fraccion tal cual, el signo cambiado y Bybit
    de_bybit = Decimal(GRABADO["bybit"][activo]["result"]["list"][0]["fundingRate"]) * factor
    for otra in (Decimal(prima["lastFundingRate"]), -Decimal(prima["lastFundingRate"]) * factor, de_bybit):
        assert not bajo <= otra <= alto


@pytest.mark.parametrize("valor,esperado", [("0.00001806", 0.001806), ("-0.00006286", -0.006286), ("0", 0.0)])
async def test_se_rellena_en_puntos_porcentuales_con_su_signo_y_el_cero_medido_vale(base, valor, esperado) -> None:
    gid = await hueco(base, B, feed="predicted_funding_rate")
    await _captura(base, _muestras(), funding=Decimal(valor))
    await corre(base, Proveedor(salta={B}), T)
    assert [tuple(r) for r in await base.fetch("SELECT ts, symbol, pfr_open, pfr_high, pfr_low, pfr_close"
                                               " FROM predicted_funding_rate")] == [(B, BTC, *[esperado] * 4)]
    f = await fila(base, gid)
    assert f["recovered_by"] == G.CAPTURA_POR and json.loads(f["recovery_metadata"])["column"] == "funding_previsto"


async def test_53_muestras_no_llegan_y_el_funding_liquidado_no_se_rellena(base) -> None:
    previsto, liquidado = await hueco(base, B, feed="predicted_funding_rate"), await hueco(base, B, feed="funding_rate")
    await _captura(base, _muestras(cuantas=[i for i in range(60) if i % 9 != 1]))
    await corre(base, Proveedor(), B + HORIZONTE_METRICAS + P5)
    assert [(await fila(base, g))["status"] for g in (previsto, liquidado)] == ["unresolved"] * 2


async def test_la_ingesta_no_lo_pisa(base, monkeypatch) -> None:
    await _captura(base, _muestras(), funding=Decimal("0.00002"))
    p = Proveedor(salta={(PREVISTO, B)}, valor=1.0)
    await ciclo(base, monkeypatch, p, T)
    await corre(base, p, T)
    await ciclo(base, monkeypatch, Proveedor(valor=1.0), T)
    assert await base.fetchval("SELECT pfr_close FROM predicted_funding_rate WHERE ts=$1", B) == 0.002
    assert await base.fetchval("SELECT count(*) FROM predicted_funding_rate WHERE pfr_close <> 1") == 1
