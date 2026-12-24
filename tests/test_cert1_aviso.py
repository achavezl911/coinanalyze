"""CERT1 · SI LA CERTIFICACION NO ACABA UNA PASADA ENTERA EN 15 MINUTOS, SE DICE.

Una señal sin certificado no cuenta como evidencia, y la certificacion podia llevar dias cortandose sin mas rastro que
una excepcion por vuelta en el log. Ahora lo dicen el log y el latido del proceso (scalp:0/1 en pipeline_heartbeat), que
pasa a «degraded»: es lo que ya miran healthz, el vigia y K05. No hay latido nuevo. La fila «scalp» no se degrada: es la que
leen data_confidence, data_quality y los feeds, y con ella DECIDE callaba (NO EVALUABLE) con las capturas buenas.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
import time

import asyncpg
import pytest
from test_cert1_arranque import _abre, _Corta, _Mundo, _mundo_sin_certificados
from test_certificacion_cursor import _fuera

import app.scalp_collector as sc
import app.signal_visibility as sv
from app.db import (
    ai_context_required_max_ages,
    healthz_required_max_ages,
    required_heartbeat_failures,
)
from app.signal_visibility import CertificationCursor, run_certification_cycle


async def test_d_solo_cuenta_la_pasada_entera_de_las_dos():
    c, esquema = await _abre()
    try:
        m = _Mundo(c)
        await _mundo_sin_certificados(m)
        cursor = CertificationCursor(ultima_entera=-1.0)
        await run_certification_cycle(c, batch_size=5, cursor=cursor)  # se queda en el lote: no llego al final
        assert cursor.ultima_entera == -1.0
        with pytest.raises(asyncpg.QueryCanceledError):
            await run_certification_cycle(_Corta(c, 1), cursor=cursor)  # las observaciones se cortan, las salidas no
        assert cursor.salidas.entera and cursor.ultima_entera == -1.0
        await run_certification_cycle(c, cursor=cursor)
        assert cursor.ultima_entera == pytest.approx(time.monotonic(), abs=30)
        # las observaciones se quedan en el lote y las salidas, sin nada que hacer, llegan al final: no es entera
        await c.execute("DELETE FROM signal_research_bundle_visibility")
        cursor = CertificationCursor(ultima_entera=-1.0)
        await run_certification_cycle(c, batch_size=5, cursor=cursor)
        assert cursor.salidas.entera and not cursor.observaciones.entera and cursor.ultima_entera == -1.0
    finally:
        await _fuera(c, esquema)


def test_d_a_los_quince_minutos_justos():
    cursor = CertificationCursor(ultima_entera=1_000.0)
    assert sv.aviso_de_atraso(cursor, 1_899.9) is None
    assert sv.aviso_de_atraso(cursor, 1_900.0) == "certificacion de señales sin una pasada entera desde hace 15 min"


class _SinBase:
    transaction = staticmethod(contextlib.nullcontext)


async def _latido(monkeypatch, cursor, c=None, frescas=True) -> dict[str, tuple[str, str]]:
    """Una vuelta de monitor() con todo lo demas sano. Da lo que escribe en cada fila: {servicio: (estado, detalle)}.
    Con `c`, una conexion de verdad, lo escriben las funciones de app/db.py y se lee de la tabla."""
    escrito = {}

    async def fila(_conn, servicio, *_a, status, detail, **_k):
        escrito[servicio] = (status, detail)

    class Pool:
        def acquire(self):
            return self

        async def __aenter__(self):
            return c or _SinBase

        async def __aexit__(self, *_):
            return False

    vueltas = iter([None])

    async def duerme(_s):
        if next(vueltas, "fin") == "fin":
            raise asyncio.CancelledError

    async def nada(*_a, **_k):
        return None

    monkeypatch.setattr(sc.asyncio, "sleep", duerme)
    if c is None:
        monkeypatch.setattr(sc, "heartbeat_shard", fila)
        monkeypatch.setattr(sc, "heartbeat", fila)
    monkeypatch.setattr(sc, "persist_liquidation_health_snapshot", nada)
    monkeypatch.setattr(sc, "vigila_canal_mudo", nada)
    monkeypatch.setattr(sc, "all_expected_fresh", lambda *_a: frescas)
    monkeypatch.setattr(sc, "ACTIVE_SYMBOLS", ["BTCUSDT_PERP.A"])
    monkeypatch.setattr(sc, "LAST_FLUSH", {k: time.monotonic() for k in sc.LAST_FLUSH})
    monkeypatch.setattr(sc, "CERTIFICACION", {} if cursor is None else {"cursor": cursor})
    with pytest.raises(asyncio.CancelledError):
        await sc.monitor(Pool())
    if c is not None:
        return {r[0]: (r[1], r[2]) for r in await c.fetch("SELECT service, status, detail FROM pipeline_heartbeat")}
    return escrito


async def test_d_el_latido_de_scalp_y_el_log_lo_dicen(monkeypatch, caplog):
    monkeypatch.setattr(sc, "CERTIFICACION_DICHA", {"en": 0.0})
    sano = await _latido(monkeypatch, CertificationCursor())
    assert list(sano) == ["scalp"] and sano["scalp"][0] == "ok" and sano["scalp"][1].startswith("symbols=")
    sin = await _latido(monkeypatch, None)  # un shard que no certifica no tiene de que avisar
    assert list(sin) == ["scalp"] and sin["scalp"][0] == "ok"
    parada = CertificationCursor(ultima_entera=time.monotonic() - 1_000)
    with caplog.at_level(logging.WARNING, logger=sc.LOGGER.name):
        filas = await _latido(monkeypatch, parada)
        await _latido(monkeypatch, parada)  # el log no lo repite en cada vuelta
        assert {s: f[0] for s, f in filas.items()} == {"scalp": "ok", "scalp:0/1": "degraded"}
        for _, detail in filas.values():
            assert detail.startswith("certificacion de señales sin una pasada entera desde hace 16 min;symbols=")
        assert [r.levelname for r in caplog.records] == ["ERROR"]
        assert "certificacion_atrasada" in caplog.text and "16 min" in caplog.text
        caplog.clear()
        assert {s: f[0] for s, f in (await _latido(monkeypatch, CertificationCursor())).items()} == {"scalp": "ok"}
        assert "certificacion_al_dia" in caplog.text


async def test_d_lo_ven_healthz_y_el_vigia_y_no_calla_la_decision(monkeypatch):
    """Con las filas de verdad. La certificacion atrasada no es un dato malo: data_confidence (collectors_stale resta 40, y
    por debajo de 70 DECIDE dice NO EVALUABLE) no la cuenta; healthz si. Y al ponerse al dia la fila del proceso vuelve a ok."""
    monkeypatch.setattr(sc, "CERTIFICACION_DICHA", {"en": 0.0})
    c, esquema = await _abre()

    async def fallan(umbrales) -> list[str]:
        filas = await c.fetch("SELECT service, status, updated_at FROM pipeline_heartbeat WHERE service LIKE 'scalp%'")
        return required_heartbeat_failures(filas, {s: u for s, u in umbrales.items() if s.startswith("scalp")})

    try:
        healthz = {**healthz_required_max_ages(), "scalp:0/1": 90.0}  # healthz vigila toda fila que late
        assert "scalp" in ai_context_required_max_ages() and "scalp:0/1" not in ai_context_required_max_ages()
        for atras, malas in ((0, []), (1_000, ["scalp:0/1"]), (0, [])):
            filas = await _latido(monkeypatch, CertificationCursor(ultima_entera=time.monotonic() - atras), c)
            assert set(filas) == {"scalp", "scalp:0/1"} and filas["scalp"][0] == "ok"
            assert await fallan(healthz) == malas
            assert await fallan(ai_context_required_max_ages()) == []
        # una captura parada sigue degradando «scalp», tambien con la certificacion atrasada
        filas = await _latido(monkeypatch, CertificationCursor(ultima_entera=time.monotonic() - 1_000), c, frescas=False)
        assert filas["scalp"][0] == filas["scalp:0/1"][0] == "degraded"
        assert await fallan(ai_context_required_max_ages()) == ["scalp"]
    finally:
        await _fuera(c, esquema)


async def test_d_el_bucle_ensena_su_cursor_solo_si_certifica(monkeypatch):
    async def corta(_s):
        raise asyncio.CancelledError

    monkeypatch.setattr(sc.asyncio, "sleep", corta)
    for shard, hay in ((0, True), (1, False)):
        monkeypatch.setattr(sc, "CERTIFICACION", {})
        monkeypatch.setattr(sc.SETTINGS, "COLLECTOR_SHARD_INDEX", shard)
        with pytest.raises(asyncio.CancelledError):
            await sc.persist_scalp_signals(None)
        assert bool(sc.CERTIFICACION) is hay
