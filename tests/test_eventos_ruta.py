"""T54-B · GET /api/eventos entera, con Postgres y el reloj parado: el rango, lo que se lee de la base y lo que se rechaza. Que nada posterior
al corte entre en la respuesta lo prueban además tests/test_corte_unico.py (por ruta) y tests/test_eventos.py (minuto a minuto)."""

from __future__ import annotations

import asyncio
import contextlib
import os
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from typing import Any

import asyncpg
import httpx
import pytest
from test_eventos import CPI, FONDO, MIN, PROHIBIDAS, ev, mundo

from app import api
from app import eventos as E
from app.rutas import eventos as ruta

RUTA = "/api/" + "eventos"
PERP = "BTCUSDT_PERP.A"


class Pool:
    def __init__(self, conn: asyncpg.Connection) -> None:
        self.conn = conn

    @contextlib.asynccontextmanager
    async def acquire(self):
        yield self.conn


@contextlib.asynccontextmanager
async def servicio(monkeypatch: pytest.MonkeyPatch, eventos: list, velas: tuple[dict, dict] = ({}, {})):
    """pide(ahora, **parametros) -> la respuesta, con eso en la base. Todo en una transacción que se deshace."""
    dsn = os.environ.get("TEST_DATABASE_URL")
    if not dsn:
        pytest.skip("TEST_DATABASE_URL is not configured")
    conn = await asyncpg.connect(dsn)
    tr = conn.transaction()
    await tr.start()
    monkeypatch.setattr(api.app.state, "pool", Pool(conn), raising=False)
    monkeypatch.setattr(api, "SETTINGS", SimpleNamespace(API_INTERNAL_TOKEN="t", API_INTERNAL_ALLOWED_CIDRS=("127.0.0.1/32",)))
    try:
        for t in sorted({e.hora.replace(day=1) for e in eventos}):
            await conn.execute("SELECT ensure_temporal_partitions($1::timestamptz, 3, 1)", t)
        await conn.executemany("INSERT INTO macro_event (event_key, event_at, title, importance, source, fetched_at) VALUES ($1, $2, 'x', 3, $3, $4)",
                               [(e.clave, e.hora, e.fuente, e.leido) for e in eventos])
        for intervalo, filas in zip(("1min", "5min"), velas, strict=True):
            await conn.executemany("INSERT INTO ohlcv (ts, symbol, interval, open, high, low, close, volume, buy_volume, tx, btx)"
                                   " VALUES ($1, $2, $3, $6, $4, $5, $6, $7, 1, 2, 1)",
                                   [(E.hora(m), PERP, intervalo, *v) for m, v in filas.items()])
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=api.app), base_url="http://localhost", headers={"X-Internal-Token": "t"}) as c:
            async def pide(ahora: datetime, estado: int = 200, **q: Any) -> Any:
                class Reloj(datetime):
                    @classmethod
                    def now(cls, tz=None):
                        return ahora.astimezone(tz)

                monkeypatch.setattr(ruta, "datetime", Reloj)
                r = await c.get(RUTA, params={"symbol": "BTC"} | {k: v.isoformat() if isinstance(v, datetime) else v for k, v in q.items()})
                assert r.status_code == estado, r.text[:300]
                return r.json()

            yield pide, conn
    finally:
        await tr.rollback()
        await conn.close()


def corre(monkeypatch, prueba, eventos, velas=({}, {})):
    async def todo():
        async with servicio(monkeypatch, eventos, velas) as (pide, conn):
            await prueba(pide, conn)

    asyncio.run(todo())


@pytest.fixture(scope="module")
def ipc():
    e = ev("CPI", CPI)
    return e, *mundo(e, [*FONDO, e])


def test_lo_que_se_sirve_es_la_lectura_pura_y_dice_de_que_velas(monkeypatch, ipc):
    e, uno, cinco = ipc

    async def prueba(pide, conn):
        for m in (-60, 0, 14, 15, 60, 305):
            r = await pide(e.hora + m * MIN)
            x = r["eventos"][0]
            esperado = E.lectura_evento(E.Velas(e.hora + m * MIN, uno, cinco), e, [*FONDO, e])
            assert {k: x[k] for k in ("reaccion", "ruptura")} == esperado and r["as_of"] == E.iso(e.hora + m * MIN)
            assert (x["clave"], x["hora"], x["fuente"], x["leido"], x["duda"], x["mismo_dia"]) == (
                e.clave, "2026-07-14T12:30:00Z", "BLS calendar", "2026-12-20T00:00:00Z", None, [])
            assert not PROHIBIDAS.search(str(r))
        assert x["reaccion"]["velas"] == {"evento": "5min", "normales": "5min"} and x["ruptura"]["velas"] == "1min"
        await conn.execute("DELETE FROM ohlcv WHERE interval = '1min'")  # a los 14 días producción ya no la tiene
        r = (await pide(e.hora + timedelta(days=20), desde=e.hora - MIN))["eventos"][0]
        assert r["ruptura"]["velas"] == "5min" and r["reaccion"] == x["reaccion"]
        await conn.execute("DELETE FROM ohlcv")
        r = (await pide(e.hora + timedelta(days=20), desde=e.hora - MIN))["eventos"][0]
        assert "sin dato" in r["reaccion"]["motivo"] and "sin dato" in r["ruptura"]["motivo"] and r["reaccion"]["mov15_pb"] is None

    corre(monkeypatch, prueba, [*FONDO, e], (uno, cinco))


def test_las_velas_se_piden_por_su_indice_y_no_recorriendo_la_tabla(monkeypatch, ipc):
    """Con 36.000 velas ya se nota: sin la valla (OFFSET 0) el planificador junta las ventanas y lee la tabla entera."""
    e, uno, cinco = ipc

    async def prueba(pide, conn):
        await conn.execute("ANALYZE ohlcv")
        v = E.ventanas([e], [*FONDO, e])
        plan = "\n".join(f[0] for f in await conn.fetch("EXPLAIN " + E.VELAS_SQL, PERP, *([x[k] for x in v] for k in range(3)), CPI + timedelta(days=1)))
        assert "Seq Scan" not in plan and "Hash" not in plan and "ohlcv_pkey" in plan, plan

    corre(monkeypatch, prueba, [*FONDO, e], (uno, cinco))


def test_un_corte_pasado_contesta_lo_de_entonces(monkeypatch, ipc):
    """Ni por los dos que salieron después: uno ese mismo día y otro IPC que, contado, lo volvería dudoso."""
    e, uno, cinco = ipc

    async def prueba(pide, conn):
        t = e.hora + 100 * MIN
        entonces = await pide(t, desde=t - timedelta(days=7), hasta=t)
        ahora = await pide(t + timedelta(days=3), desde=t - timedelta(days=7), hasta=t)
        assert ahora == entonces and [(x["tipo"], x["duda"], x["mismo_dia"]) for x in ahora["eventos"]] == [("CPI", None, [])]
        assert "no se sabe hasta dónde llegaba" in ahora["calendario"]["motivo"]
        x = (await pide(t + timedelta(days=3)))["eventos"][0]  # sin ese corte, los dos cuentan
        assert "15 días" in x["duda"] and [y["tipo"] for y in x["mismo_dia"]] == ["PPI"]

    corre(monkeypatch, prueba, [*FONDO, e, ev("PPI", CPI + timedelta(hours=8)), ev("CPI", CPI + timedelta(days=10))], (uno, cinco))


def test_el_rango_por_omision_y_sus_bordes(monkeypatch):
    ahora = datetime(2026, 7, 14, 12, 0, tzinfo=UTC)
    horas = [ahora - timedelta(days=7, seconds=1), ahora - timedelta(days=7), ahora + timedelta(days=45, seconds=-1), ahora + timedelta(days=45)]
    eventos = [ev(t, h) for t, h in zip(("CPI", "NFP", "PPI", "JOLTS"), horas, strict=True)]

    async def prueba(pide, conn):
        r = await pide(ahora)
        assert [x["tipo"] for x in r["eventos"]] == ["NFP", "PPI"] and (r["desde"], r["hasta"]) == ("2026-07-07T12:00:00Z", "2026-08-28T12:00:00Z")
        r = await pide(ahora, desde=horas[0])
        assert [x["tipo"] for x in r["eventos"]] == ["CPI", "NFP", "PPI"]

    corre(monkeypatch, prueba, eventos)


def test_lo_que_se_rechaza(monkeypatch):
    ahora = datetime(2026, 7, 14, 12, 0, tzinfo=UTC)
    d = timedelta(days=1)

    async def prueba(pide, conn):
        assert (await pide(ahora, desde=ahora - 400 * d, hasta=ahora))["eventos"] == []  # 400 días justos
        for estado, q in ((422, {"desde": ahora - 400 * d - timedelta(seconds=1), "hasta": ahora}), (422, {"desde": ahora, "hasta": ahora}),
                          (422, {"desde": ahora + d, "hasta": ahora}), (422, {"desde": ahora + 50 * d}), (422, {"desde": "ayer"}),
                          (422, {"dias": 7}), (404, {"symbol": "NADA"})):
            assert "detail" in await pide(ahora, estado, **q), q

    corre(monkeypatch, prueba, [])


def test_sin_calendario_lo_dice_y_no_inventa(monkeypatch):
    async def prueba(pide, conn):
        r = await pide(datetime(2026, 7, 14, 12, 0, tzinfo=UTC))
        assert r["eventos"] == [] and any("El calendario de BLS y de FOMC acaba antes" in n for n in r["notas"])
        assert r["calendario"] == {"BLS": {"ultimo": None, "leido": None}, "FOMC": {"ultimo": None, "leido": None}}
        assert r["referencia"]["tipos"]["CPI"]["tramos"]["5"]["servido"]["n"] == 42

    corre(monkeypatch, prueba, [])


def test_un_evento_movido_o_retirado_deja_de_estar(monkeypatch):
    """El calendario manda: lo que ya no está en la base no se enseña, y a su hora nueva se enseña una vez."""
    ahora = datetime(2026, 7, 13, 12, 0, tzinfo=UTC)
    e = ev("CPI", CPI)

    async def prueba(pide, conn):
        assert [x["hora"] for x in (await pide(ahora))["eventos"]] == ["2026-07-14T12:30:00Z"]
        await conn.execute("UPDATE macro_event SET event_at = event_at + interval '1 day' WHERE event_key = $1", e.clave)
        assert [x["hora"] for x in (await pide(ahora))["eventos"]] == ["2026-07-15T12:30:00Z"]
        await conn.execute("DELETE FROM macro_event WHERE event_key = $1", e.clave)
        assert (await pide(ahora))["eventos"] == []

    corre(monkeypatch, prueba, [*FONDO, e])
