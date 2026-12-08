"""Remate R1 (R1-4, P16) · el camino del colector EJECUTADO con un doble de pool, no subcadenas.

ws: con la escritura fallando no marca progreso y anota un intento con lo retenido. ingest: con un error de base no
marca; con un error de datos o de la fuente, si. scalp y libro: su intento fallido llega al guardian.
"""

from __future__ import annotations

import asyncio
import time

import asyncpg
import pytest

from app import guardian as g

T0 = 1_000_000.0


def _pg(sqlstate: str) -> asyncpg.PostgresError:
    return asyncpg.PostgresError.new({"C": sqlstate, "M": "plantado", "S": "ERROR"})


class _Tx:
    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False


class _Conn:
    """Contesta SELECT 1; cualquier otra orden lanza `falla` (None: acepta y no devuelve nada)."""

    def __init__(self, falla: BaseException | None) -> None:
        self.falla = falla
        self.ordenes: list[str] = []

    def transaction(self):
        return _Tx()

    async def fetchval(self, sql, *args, **kw):
        if sql.strip() == "SELECT 1":
            return 1
        return await self._orden(sql)

    async def _orden(self, sql="", *args, **kw):
        self.ordenes.append(str(sql)[:40])
        if self.falla is not None:
            raise self.falla
        return None

    def __getattr__(self, nombre):
        return self._orden


class _Acquire:
    def __init__(self, conn):
        self.conn = conn

    async def __aenter__(self):
        return self.conn

    async def __aexit__(self, *exc):
        return False


class _Pool:
    def __init__(self, falla: BaseException | None = None) -> None:
        self.conn = _Conn(falla)

    def acquire(self, timeout=None):
        return _Acquire(self.conn)


class _Guardia:
    def __init__(self) -> None:
        self.progresos: list[str | None] = []
        self.intentos: list[tuple[bool, bool]] = []

    def progreso(self, canal=None):
        self.progresos.append(canal)

    def intento(self, base_contesta, retenido, canal=None):
        self.intentos.append((base_contesta, retenido))


class _Fin(Exception):
    pass


class _AsyncioUnaVuelta:
    """El modulo asyncio del colector con un sleep que deja dar UNA vuelta al bucle infinito."""

    def __init__(self, vueltas: int = 1) -> None:
        self.quedan = vueltas

    async def sleep(self, _s):
        if self.quedan == 0:
            raise _Fin
        self.quedan -= 1

    def __getattr__(self, nombre):
        return getattr(asyncio, nombre)


async def _una_vuelta(monkeypatch, modulo, corrutina):
    monkeypatch.setattr(modulo, "asyncio", _AsyncioUnaVuelta())
    with pytest.raises(_Fin):
        await corrutina


# --------------------------------------------------------------------------------------------------- ws
async def _ws_con_un_minuto(monkeypatch):
    from app import ws_collector

    monkeypatch.setattr(time, "time", lambda: T0)
    monkeypatch.setattr(ws_collector, "STORE", ws_collector.BucketStore())
    await ws_collector.STORE.add("BTC", "binance", int((T0 - 300) * 1000), 100.0, 1.0, True)
    return ws_collector


async def test_ws_con_la_escritura_fallando_no_marca_progreso_y_retiene(monkeypatch):
    ws = await _ws_con_un_minuto(monkeypatch)
    pool, guardia = _Pool(_pg("55P03")), _Guardia()
    await _una_vuelta(monkeypatch, ws, ws.flush_minute(pool, None, guardia))
    assert pool.conn.ordenes, "el doble no llego a recibir la escritura"
    assert guardia.progresos == []
    assert guardia.intentos == [(True, True)]  # la base contesta (SELECT 1) y el minuto sigue en memoria
    assert len(await ws.STORE.minute_snapshot()) == 1


async def test_ws_con_la_escritura_bien_marca_progreso(monkeypatch):
    ws = await _ws_con_un_minuto(monkeypatch)
    pool, guardia = _Pool(None), _Guardia()
    await _una_vuelta(monkeypatch, ws, ws.flush_minute(pool, None, guardia))
    assert guardia.progresos == [None] and guardia.intentos == [(True, False)]
    assert await ws.STORE.minute_snapshot() == []


async def test_ws_sin_nada_que_escribir_basta_el_select_1(monkeypatch):
    from app import ws_collector as ws

    monkeypatch.setattr(ws, "STORE", ws.BucketStore())
    pool, guardia = _Pool(_pg("55P03")), _Guardia()
    await _una_vuelta(monkeypatch, ws, ws.flush_minute(pool, None, guardia))
    assert guardia.progresos == [None] and guardia.intentos == [(True, False)]


# --------------------------------------------------------------------------------------------------- ingest
@pytest.mark.parametrize(
    ("exc", "marca"),
    [
        (_pg("55P03"), False),  # lock_timeout
        (_pg("57014"), False),  # statement_timeout
        (_pg("40P01"), False),  # deadlock
        (_pg("53100"), False),  # disco lleno
        (asyncpg.InterfaceError("conexion cerrada"), False),
        (_pg("22003"), True),  # un dato que desborda: la base contesto
        (_pg("23505"), True),  # choque de unicidad
        (RuntimeError("Coinalyze 503"), True),  # la fuente
    ],
    ids=["55P03", "57014", "40P01", "53100", "InterfaceError", "22003", "23505", "fuente"],
)
async def test_ingest_la_rama_de_error_marca_solo_si_no_es_de_base(monkeypatch, exc, marca):
    from app import ingest

    pool, guardia = _Pool(None), _Guardia()

    async def ciclo():
        raise exc

    stop = asyncio.Event()

    async def on_error(e):
        await ingest.marca_error(pool, guardia, None, "metrics_5m", e)
        stop.set()

    monkeypatch.setattr(ingest, "seconds_until_aligned_run", lambda *a: 0.0)
    await asyncio.wait_for(
        ingest.run_aligned_feed(stop, ciclo, cadence_seconds=300, offset_seconds=15, name="metrics_5m",
                                on_error=on_error),
        timeout=5,
    )
    assert pool.conn.ordenes, "el latido 'error' no llego a la base"
    assert guardia.progresos == (["ingest:metrics_5m"] if marca else [])


async def test_ingest_si_el_latido_de_error_tampoco_entra_no_marca():
    from app import ingest

    pool, guardia = _Pool(_pg("55P03")), _Guardia()
    with pytest.raises(asyncpg.LockNotAvailableError):
        await ingest.marca_error(pool, guardia, None, "ohlcv_1m", RuntimeError("Coinalyze 503"))
    assert guardia.progresos == []


def test_ingest_el_progreso_va_antes_de_publish_snapshot():
    """F-4. Estructural (no ejecuta el ciclo): en los dos ciclos el progreso precede a publish_snapshot."""
    import inspect

    from app import ingest

    for ciclo in (ingest.ingest_ohlcv_cycle, ingest.ingest_metrics_cycle):
        fuente = inspect.getsource(ciclo)
        assert fuente.index("guardia.progreso(") < fuente.index("await publish_snapshot(") < fuente.index(
            "await heartbeat_component("), ciclo.__name__


# --------------------------------------------------------------------------------------------------- scalp y libro
async def test_scalp_con_la_escritura_fallando_anota_el_intento_y_no_progresa(monkeypatch):
    from app import scalp_collector as sc

    class _Store:
        async def realtime_snapshot(self):
            return [("plantado",)]

        async def minute_snapshot(self):
            return []

        async def prune(self):
            return None

    monkeypatch.setattr(sc, "TRADE_STORE", _Store())

    async def _falla(*a, **kw):
        raise _pg("55P03")

    monkeypatch.setattr(sc, "_write_trade_rows", _falla)
    pool, guardia = _Pool(None), _Guardia()
    await _una_vuelta(monkeypatch, sc, sc.flush_trades(pool, None, guardia))
    assert guardia.progresos == [] and guardia.intentos == [(True, True)]


async def test_libro_un_minuto_que_no_entra_es_un_intento_retenido(monkeypatch):
    from app import libro

    async def _falla_vuelca(*a, **kw):
        return False

    monkeypatch.setattr(libro, "vuelca", _falla_vuelca)

    class _Alm:
        escrito = 0.0

    pool, guardia = _Pool(None), _Guardia()
    await _una_vuelta(monkeypatch, libro, libro.escritor(pool, None, _Alm(), [], T0, {}, guardia))
    assert guardia.progresos == [] and guardia.intentos == [(True, True)]


def test_el_guardian_de_verdad_tiene_intento():
    assert callable(g.Guardian.intento)
