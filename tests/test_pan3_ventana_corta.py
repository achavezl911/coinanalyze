"""PAN-3 · las ventanas de 15 s, 30 s y 1 min de /api/scalp/delta-matrix acaban en el ultimo tramo de 5 s cerrado que tienen los dos mercados.

Antes acababan en la hora de la lectura, donde el ultimo tramo aun no esta: la de 15 s sumaba 5 o 10 s y decia «Completa». La ruta corre
entera, con sus tablas de verdad y el reloj de la lectura plantado; lo esperado se cuenta aqui, tramo a tramo."""

from __future__ import annotations

from contextlib import asynccontextmanager
from datetime import timedelta
from types import SimpleNamespace

import pytest

from app.rutas import scalp as rutas_scalp
from tests.sla_base import CONTADO, CORTE, FUTUROS, MIN, SEG, S, cubo, cubos, mercado, ms

CORTAS = {"15s": 15, "30s": 30, "1m": 60}
C_FUT, V_FUT, C_SPOT, V_SPOT = 100, 40, 10, 3  # cada tramo de 5 s


async def lee(conn, monkeypatch, lectura) -> dict[str, dict]:
    async def reloj(_conn, as_of=None):
        return as_of or lectura

    @asynccontextmanager
    async def acquire():
        yield conn

    monkeypatch.setattr(rutas_scalp, "resolve_matrix_as_of", reloj)
    peticion = SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(pool=SimpleNamespace(acquire=acquire))))
    filas = await rutas_scalp.scalp_delta_matrix(peticion, S)
    assert [f["window"] for f in filas] == ["15s", "30s", "1m", "3m", "5m", "15m", "18m", "30m", "1h", "4h", "8h", "1d"]
    return {f["window"]: f for f in filas}


async def llena(conn, hasta, desde=CORTE - 40 * MIN) -> None:
    await cubos(conn, desde, hasta, C_FUT, V_FUT)
    await cubos(conn, desde, hasta, C_SPOT, V_SPOT, pata=CONTADO)


def mide(fila, tramos: int) -> None:
    assert fila["fut_delta"] == tramos * (C_FUT - V_FUT) and fila["fut_volume"] == tramos * (C_FUT + V_FUT), fila["window"]
    assert fila["spot_delta"] == tramos * (C_SPOT - V_SPOT) and fila["spot_volume"] == tramos * (C_SPOT + V_SPOT), fila["window"]


@pytest.mark.parametrize("segundo", [0, 0.001, 1.4, 2.5, 4.999])
@pytest.mark.parametrize("tarde", [0, 5, 10])
async def test_la_ventana_mide_entera_a_cualquier_segundo_de_la_lectura(monkeypatch, segundo, tarde):
    """El tramo que se esta llenando no cuenta, y el que llega tarde tampoco: la ventana se corre entera hacia atras."""
    fin, lectura = CORTE - tarde * SEG, CORTE + timedelta(seconds=segundo)
    async with mercado() as c:
        await llena(c, fin)
        filas = await lee(c, monkeypatch, lectura)
    for nombre, s in CORTAS.items():
        f = filas[nombre]
        mide(f, s // 5)
        assert f["coverage_status"] == f["spot_coverage_status"] == f["futures_coverage_status"] == "complete"
        assert f["as_of"] == lectura.isoformat()  # el pie de la mesa lee de aqui la hora de la lectura
        # de aqui saca la pagina a que hora acaba: as_of - end_gap + 5
        assert f["spot_end_gap_seconds"] == f["futures_end_gap_seconds"] == round((lectura - fin).total_seconds() + 5, 1)
        assert f["fut_net_rate_usd_per_min"] == (C_FUT - V_FUT) * 12


@pytest.mark.parametrize("evento", [None, ms(CORTE - 5 * SEG)], ids=["a los 4 s", "en el milisegundo en que empieza"])
async def test_los_dos_mercados_acaban_a_la_vez_aunque_uno_vaya_por_delante(monkeypatch, evento):
    """Futuros ya tiene un tramo mas que spot: ese no entra en ninguna de las dos patas, ni con su operacion justo en el borde."""
    async with mercado() as c:
        await llena(c, CORTE - 5 * SEG)
        await cubo(c, CORTE - 5 * SEG, 9_000, 0, evento)
        filas = await lee(c, monkeypatch, CORTE + 2 * SEG)
    for nombre, s in CORTAS.items():
        mide(filas[nombre], s // 5)
        assert filas[nombre]["spot_end_gap_seconds"] == filas[nombre]["futures_end_gap_seconds"] == 12


async def test_repetido_y_fuera_de_orden_da_lo_mismo(monkeypatch):
    async with mercado() as c:
        await llena(c, CORTE)
        antes = await lee(c, monkeypatch, CORTE + SEG)
        for t in ("futures", "spot"):  # las mismas filas, escritas en otro orden y dos veces
            await c.execute(f"CREATE TEMP TABLE otra_{t} AS SELECT * FROM {t}_trades_realtime ORDER BY ts DESC")
            await c.execute(f"DELETE FROM {t}_trades_realtime")
            for _ in range(2):
                await c.execute(f"INSERT INTO {t}_trades_realtime SELECT * FROM otra_{t} ON CONFLICT DO NOTHING")
        assert await lee(c, monkeypatch, CORTE + SEG) == antes


@pytest.mark.parametrize(("quita", "partidas"), [(10, {"15s", "30s", "1m"}), (15, {"15s", "30s", "1m"}), (20, {"30s", "1m"}), (30, {"30s", "1m"}),
                                                 (35, {"1m"}), (60, {"1m"}), (65, set())])
@pytest.mark.parametrize("pata", [FUTUROS, CONTADO], ids=["futuros", "spot"])
async def test_completa_solo_si_se_oyeron_los_segundos_de_la_ventana(monkeypatch, pata, quita, partidas):
    """Sin un tramo de 5 s, las ventanas que lo llevan dentro son «Parcial»; en el borde exacto, solo ellas."""
    async with mercado() as c:
        await llena(c, CORTE)
        await c.execute(f"DELETE FROM {pata[0]}_trades_realtime WHERE ts = $1", CORTE - quita * SEG)
        filas = await lee(c, monkeypatch, CORTE + 2 * SEG)
    otra = {"futures": "spot", "spot": "futures"}[pata[0]]
    for nombre in CORTAS:
        f, parcial = filas[nombre], nombre in partidas
        assert f["coverage_status"] == f[f"{pata[0]}_coverage_status"] == ("partial" if parcial else "complete"), nombre
        assert f[f"{pata[0]}_coverage_reason"] == ("internal_gap" if parcial else None)
        assert f[f"{otra}_coverage_status"] == "complete" and f[f"{otra}_coverage_reason"] is None


async def test_colector_parado_ninguna_corta_es_completa(monkeypatch):
    """A los 30 s justos aun se ancla; un poco despues, no: la ventana acaba en la lectura y le falta el final."""
    async with mercado() as c:
        await llena(c, CORTE)
        justo = await lee(c, monkeypatch, CORTE + 30 * SEG)
        pasado = await lee(c, monkeypatch, CORTE + 30.1 * SEG)
        mudo = await lee(c, monkeypatch, CORTE + 10 * MIN)
    for nombre, s in CORTAS.items():
        mide(justo[nombre], s // 5)
        assert justo[nombre]["coverage_status"] == "complete" and justo[nombre]["futures_end_gap_seconds"] == 35
        for filas in (pasado, mudo):
            assert filas[nombre]["coverage_status"] != "complete" and filas[nombre]["fut_delta"] is None and filas[nombre]["spot_delta"] is None
    assert mudo["15s"]["futures_end_gap_seconds"] == 605


async def test_los_dos_mercados_a_ratos_distintos_no_dan_una_completa(monkeypatch):
    """Cada uno tiene su tramo reciente, pero ninguno a la vez: no hay fin comun, y la corta no se da por entera."""
    async with mercado() as c:
        await llena(c, CORTE - 40 * SEG)
        for k in range(8):
            pata = (FUTUROS, CONTADO)[k % 2]
            await cubo(c, CORTE - (40 - 5 * k) * SEG, 5, 1, pata=pata)
        filas = await lee(c, monkeypatch, CORTE + SEG)
    for nombre in CORTAS:
        assert filas[nombre]["coverage_status"] == "partial"
        assert {filas[nombre]["spot_coverage_reason"], filas[nombre]["futures_coverage_reason"]} & {"span_incomplete", "internal_gap"}


@pytest.mark.parametrize("pata", [None, FUTUROS, CONTADO], ids=["nada", "solo futuros", "solo spot"])
async def test_sin_un_mercado_no_hay_cifra_suya_ni_un_cero(monkeypatch, pata):
    async with mercado() as c:
        if pata:
            await cubos(c, CORTE - 40 * MIN, CORTE, C_FUT, V_FUT, pata=pata)
        filas = await lee(c, monkeypatch, CORTE + SEG)
    for nombre in CORTAS:
        f = filas[nombre]
        assert f["coverage_status"] == ("partial" if pata else "unavailable") and f["diff"] is None
        if pata is not CONTADO:
            assert f["spot_delta"] is None and f["spot_volume"] is None
        if pata is not FUTUROS:
            assert f["fut_delta"] is None and f["fut_volume"] is None


async def test_las_largas_siguen_acabando_en_la_lectura(monkeypatch):
    """De 3 min en adelante, la fila es la que da delta_matrix en la hora de la lectura."""
    lectura = CORTE + 2 * SEG
    async with mercado() as c:
        await llena(c, CORTE)
        filas = await lee(c, monkeypatch, lectura)
        largas = [(n, s) for n, s in (("3m", 180), ("5m", 300), ("15m", 900), ("18m", 1080), ("30m", 1800))]
        assert [filas[n] for n, _ in largas] == await rutas_scalp.delta_matrix(c, S, largas, lectura)
