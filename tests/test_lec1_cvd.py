"""LEC-1 · CAB1-N8: la ventana de 1 minuto de /api/cvd-matrix acaba en el ultimo tramo comun, como la de la matriz de delta."""

from __future__ import annotations

from contextlib import asynccontextmanager
from datetime import timedelta
from types import SimpleNamespace

import pytest
from sla_base import CONTADO, CORTE, MIN, SEG, S, cubos, mercado
from test_pan3_ventana_corta import C_FUT, C_SPOT, V_FUT, V_SPOT, llena

from app import scalp_logic as sl
from app import ventana_corta
from app.rutas import contexto

MEDIDAS = ("spot", "futures", "diff_spot_futures", "spot_imbalance", "fut_imbalance", "imbalance_diff", "spot_net_rate_usd_per_min",
           "fut_net_rate_usd_per_min")


async def _lee(monkeypatch, siembra, lectura) -> dict:
    async def reloj(_conn, as_of=None):
        return as_of or lectura

    async with mercado() as c:
        await siembra(c)

        @asynccontextmanager
        async def acquire():
            yield c

        monkeypatch.setattr(contexto, "resolve_matrix_as_of", reloj, raising=False)
        monkeypatch.setattr(sl, "resolve_matrix_as_of", reloj)
        peticion = SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(pool=SimpleNamespace(acquire=acquire))))
        d = await contexto.cvd_matrix_endpoint(peticion, S)
        base = await sl.cvd_matrix(c, S, lectura)
    assert list(d["windows"]) == [n for n, _ in sl._CVD_WINDOWS] and d["as_of"] == lectura.isoformat()
    assert {k: v for k, v in d.items() if k != "windows"} == {k: v for k, v in base.items() if k != "windows"}
    assert {k: v for k, v in d["windows"].items() if k != "1m"} == {k: v for k, v in base["windows"].items() if k != "1m"}  # las largas, igual
    return d["windows"]["1m"]


def _entera(w) -> None:
    assert (w["futures"], w["spot"]) == (12 * (C_FUT - V_FUT), 12 * (C_SPOT - V_SPOT))
    assert w["spot_status"]["available"] and w["futures_status"]["available"]


@pytest.mark.parametrize("tarde", [0, 5, 10])
@pytest.mark.parametrize("segundo", [0, 1.4, 4.999])
async def test_un_minuto_entero_a_cualquier_segundo(monkeypatch, tarde, segundo):
    lectura = CORTE + timedelta(seconds=segundo)
    w = await _lee(monkeypatch, lambda c: llena(c, CORTE - tarde * SEG), lectura)
    _entera(w)
    assert w["futures_status"]["end_gap_seconds"] == round(tarde + segundo + 5, 1)  # contado desde la lectura


async def test_los_dos_mercados_acaban_a_la_vez(monkeypatch):
    async def siembra(c):
        await llena(c, CORTE - 10 * SEG)
        await cubos(c, CORTE - 10 * SEG, CORTE, 5000, 1)  # futuros, dos tramos por delante
    _entera(await _lee(monkeypatch, siembra, CORTE + SEG))


async def test_repetido_y_fuera_de_orden(monkeypatch):
    async def siembra(c):
        await cubos(c, CORTE - 5 * MIN, CORTE, C_SPOT, V_SPOT, pata=CONTADO)
        await llena(c, CORTE)
        await llena(c, CORTE - 20 * SEG, CORTE - 3 * MIN)
    _entera(await _lee(monkeypatch, siembra, CORTE + 2 * SEG))


async def test_sin_un_mercado_no_hay_cifra_ni_un_cero(monkeypatch):
    w = await _lee(monkeypatch, lambda c: cubos(c, CORTE - 40 * MIN, CORTE, C_FUT, V_FUT), CORTE + SEG)
    assert [k for k in MEDIDAS if w.get(k) is not None] == []
    assert not w["spot_status"]["available"] and not w["futures_status"]["available"]


async def test_colector_parado(monkeypatch):
    w = await _lee(monkeypatch, lambda c: llena(c, CORTE - 10 * MIN), CORTE)
    assert [k for k in MEDIDAS if w.get(k) is not None] == []
    assert not w["spot_status"]["available"] and not w["futures_status"]["available"]


@pytest.mark.parametrize("segundo", [0, 1, 4])
async def test_la_misma_cifra_que_la_matriz_de_delta(monkeypatch, segundo):
    lectura = CORTE + segundo * SEG
    w = await _lee(monkeypatch, lambda c: llena(c, CORTE - 10 * SEG), lectura)
    async with mercado() as c:
        await llena(c, CORTE - 10 * SEG)
        fila, = await ventana_corta.matriz(c, S, [("1m", 60)], lectura)
    assert (w["futures"], w["spot"]) == (fila["fut_delta"], fila["spot_delta"])
