"""CAB1-N4 · /api/market-impact no lee una historia en una division entre casi nada ni en una ventana a medias (app/impacto.py)."""

from __future__ import annotations

from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import pytest
from slc_base import MIN, SEG, S, mercado, vela
from test_slc_umbral import umbral

from app.rutas import scalp as rutas_scalp
from app.scalp_logic import IMPACT_WINDOWS, PRECIO_HOLGURA, market_impact

T = datetime(2026, 9, 2, 16, tzinfo=UTC)
VOL = 100_000
FRASES = {"el mercado absorbe: mucho flujo movio poco precio", "impacto en su rango habitual", "el libro empieza a ceder mas de lo normal",
          "libro fino: el precio se mueve facil con poco flujo", "libro muy fino o movimiento no explicado por el flujo agresivo"}


async def _lee(corte, velas, neto=0.5, sin=()):
    """Velas de VOL unidades a 100 USD con ese neto (parte del volumen) y el precio subiendo; `sin`: minutos antes de T sin vela."""
    async with mercado("ohlcv", "metric_baseline") as c:
        for v, s in IMPACT_WINDOWS:
            # la referencia: cualquier cociente de estas velas cae en una banda con frase
            await umbral(c, T - timedelta(days=1), T - timedelta(hours=2), v, s, metrica="impact_bps_per_musd")
        for k in range(velas, 0, -1):
            if k not in sin:
                await vela(c, T - k * MIN, 100 + 0.01 * (velas - k), VOL, compra=VOL / 2 * (1 + neto))
        return {w["window"]: w for w in (await market_impact(c, S, corte))["windows"]}


@pytest.mark.asyncio
async def test_un_neto_de_casi_nada_no_dice_que_el_libro_cede():
    """El caso de produccion del 2026-12-25 02:40Z: se dividia el movimiento de siempre entre un neto de casi nada."""
    r = await _lee(T, 70, neto=0.012)
    for w in r.values():
        assert w["reading"] is None and w["context"]["band"] is None, w
        assert w["context"]["status"] == "neto_bajo_suelo"
        assert w["impact_bps_per_musd"] is not None and w["net_delta_musd"] > 0.01  # la cifra cruda sigue, con su neto al lado


@pytest.mark.asyncio
async def test_control_con_un_neto_de_verdad_y_todo_medido_se_lee():
    r = await _lee(T, 70)
    assert all(w["reading"] in FRASES and w["context"]["status"] == "ok" for w in r.values()), r


@pytest.mark.asyncio
@pytest.mark.parametrize(("neto", "lee"), [(0.0199, False), (0.0201, True), (0.0, False), (-0.0199, False), (-0.0201, True)])
async def test_el_borde_del_suelo_por_los_dos_lados(neto, lee):
    w = (await _lee(T, 70, neto=neto))["15m"]
    assert (w["reading"] is not None) is lee, w


@pytest.mark.asyncio
@pytest.mark.parametrize(("sin", "ventana", "lee"), [
    ((7,), "15m", False), ((7,), "18m", False), ((7,), "5m", True),  # falta dentro: 14 de 15; la de 5 ni lo toca
    ((30,), "1h", True), ((30, 31), "1h", False),  # V-12: 59 de 60 minutos si, 58 no
])
async def test_una_ventana_a_medias_no_se_lee(sin, ventana, lee):
    w = (await _lee(T, 70, sin=sin))[ventana]
    assert (w["reading"] is not None) is lee, w
    assert w["context"]["status"] == ("ok" if lee else "ventana_incompleta")


@pytest.mark.asyncio
@pytest.mark.parametrize("corte", [T, T + SEG, T + 30 * SEG, T + 59 * SEG])
async def test_a_cualquier_segundo_la_ventana_tiene_sus_minutos(corte):
    """Contada desde la hora de la lectura, a la de 5 minutos le tocaban 4 velas en cuanto no caia en el minuto exacto."""
    r = await _lee(corte, 70)
    assert {n: w["coverage"] for n, w in r.items()} == {"5m": "5/5", "15m": "15/15", "18m": "18/18", "1h": "60/60"}
    assert all(w["coverage_complete"] for w in r.values())


@pytest.mark.asyncio
@pytest.mark.parametrize(("sin", "lee"), [((1,), True), ((1, 2), True), ((1, 2, 3), False)])
async def test_la_vela_que_tarda_no_deja_la_ventana_a_medias_y_la_que_no_llega_si(sin, lee):
    w = (await _lee(T, 70, sin=sin))["5m"]
    assert (w["reading"] is not None) is lee, w
    assert w["coverage"] == ("5/5" if lee else "2/5")


@pytest.mark.asyncio
async def test_sin_velas_no_hay_nada_que_leer():
    for w in (await _lee(T, 0)).values():
        assert (w["reading"], w["impact_bps_per_musd"], w["coverage"], w["context"]["status"]) == (None, None, f"0/{w['coverage'].split('/')[1]}", "ventana_incompleta")


def test_la_espera_de_la_vela_es_la_de_siempre():
    from app import impacto

    assert impacto.LLEGA == PRECIO_HOLGURA and set(impacto.LECTURAS.values()) == FRASES


async def test_el_impacto_extremo_no_avisa(monkeypatch) -> None:
    """Con la ventana entera el aviso saltaria mas de 40 veces al dia por moneda y no adelanta nada: la ruta sigue callada."""
    async def nada(*_a, **_k):
        return {}

    async def extremo(*_a, **_k):
        return {"windows": [{"window": "5m", "impact_bps_per_musd": 99.0, "coverage_complete": True,
                             "context": {"band": "extremo", "robust_z": 9.0}, "reading": "x"}]}

    @asynccontextmanager
    async def acquire():
        yield None

    monkeypatch.setattr(rutas_scalp, "resolve_matrix_as_of", nada)
    monkeypatch.setattr(rutas_scalp, "scalp_context", nada)
    monkeypatch.setattr("app.scalp_logic.market_impact", extremo)
    assert not hasattr(rutas_scalp, "market_impact")  # la ruta no lo mira; si vuelve a importarlo, esta prueba lo dice
    monkeypatch.setattr(rutas_scalp, "compute_scalp_summary", lambda _c: {
        "state": "No Trade", "reason": "x", "absorption": None, "book_status": "ok",
        "absorption_context": {"band": "extremo", "robust_z": 3.0, "sample_count": 50}, "absorption_delta_ratio": 0.7})
    peticion = SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(pool=SimpleNamespace(acquire=acquire))))
    r = await rutas_scalp.scalp_alerts(peticion, "BTC")
    assert [a["message"] for a in r["alerts"]] == ["Flujo agresivo extremo en 3m"]  # el control: el otro aviso si sale
