"""L45 (Z2-21) · una foto honda lleva la hora en que LLEGO, y ninguna lectura a un corte ve una que aun no existia.

`ts` era el instante previsto de la peticion: medido en la muestra de 140 (2026-12-14), anterior a la hora del venue en
4320 de 4320 fotos. Una lectura en el instante previsto recibia los niveles de un segundo despues.
"""

from __future__ import annotations

import json
import os
import uuid
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from decimal import Decimal as D
from pathlib import Path
from types import SimpleNamespace

import asyncpg
import pytest

from app import libro_honda as lh
from app import libro_lectura as lec

ROOT = Path(__file__).resolve().parents[1]
OKX = next(f for f in lh.FUENTES if (f.venue, f.activo) == ("okx_swap", "BTC"))
MS = timedelta(milliseconds=1)
VIVO = SimpleNamespace(valido=True, mejores=lambda: (D(99999), D(100001)), alcances=lambda: (D(99900), D(100100)))


@pytest.fixture
async def conn():
    dsn = os.environ.get("TEST_DATABASE_URL")
    if not dsn:
        pytest.skip("TEST_DATABASE_URL is not configured")
    schema = f"l45_{uuid.uuid4().hex}"
    c = await asyncpg.connect(dsn, server_settings={"timezone": "UTC"})
    await c.execute(f'CREATE SCHEMA "{schema}"')
    await c.execute(f'SET search_path TO "{schema}", public')
    await c.execute((ROOT / "sql/schema.sql").read_text(encoding="utf-8"))
    try:
        yield c
    finally:
        await c.execute("SET search_path TO public")
        await c.execute(f'DROP SCHEMA IF EXISTS "{schema}" CASCADE')
        await c.close()


def cuerpo(ts_ms: int) -> bytes:
    return json.dumps({"code": "0", "data": [{
        "ts": str(ts_ms), "bids": [["99999", "3"], ["99890", "2"], ["99880", "1"]],
        "asks": [["100001", "1"], ["100110", "3"], ["100120", "1"]]}]}).encode()


async def pide(conn, monkeypatch, previsto: int, venue: float, llega: float, crudos: Path | None = None) -> str:
    """Una foto pedida para `previsto` (epoch), con la hora del venue en previsto+venue y recibida en previsto+llega."""
    # `llega` en fracciones exactas en binario (.125, .25): el redondeo al ms por arriba no depende del dia
    async def get(*_a, **_k):
        monkeypatch.setattr(lh.time, "time", lambda: previsto + llega)
        c = cuerpo(round((previsto + venue) * 1000))
        return SimpleNamespace(content=c, num_bytes_downloaded=len(c), raise_for_status=lambda: None)

    @asynccontextmanager
    async def adquirir():
        yield conn

    monkeypatch.setattr(lh.time, "time", lambda: float(previsto))
    return await lh.una(SimpleNamespace(get=get), OKX, VIVO, previsto, SimpleNamespace(acquire=adquirir), None, crudos)


@pytest.fixture
async def previsto(conn) -> int:
    return int((await conn.fetchval("SELECT now()")).timestamp()) // 30 * 30 - 300


def en(previsto: int, s: float) -> datetime:
    return datetime.fromtimestamp(previsto, UTC) + timedelta(seconds=s)


async def ultima(conn, ahora: datetime) -> list[dict]:
    return (await lec.honda(conn, symbol="BTC", venues="okx_swap", desde=None, hasta=None, ahora=ahora))["fotos"]


@pytest.mark.parametrize(("venue", "llega"), [(1.003, 1.137), (0.0, 0.0), (4.0, 9.9995), (1.003, 1.1370001)])
async def test_la_fila_lleva_la_hora_en_que_llego_y_nunca_una_anterior(conn, monkeypatch, previsto, venue, llega):
    assert await pide(conn, monkeypatch, previsto, venue, llega) == "ok"
    f = await conn.fetchrow("SELECT ts, ts_libro FROM libro_honda")
    assert timedelta(0) <= f["ts"] - en(previsto, llega) < MS + timedelta(microseconds=1)
    assert f["ts"].microsecond % 1000 == 0  # lo servido va al ms: la misma hora en la base y en la respuesta
    assert f["ts_libro"] == en(previsto, venue) and f["ts_libro"] <= f["ts"]


async def test_una_lectura_a_un_corte_no_ve_la_foto_hasta_que_ha_llegado(conn, monkeypatch, previsto):
    """Pedida en T, producida en T+4, recibida en T+4,25: el borde, un ms a cada lado."""
    await pide(conn, monkeypatch, previsto, 4, 4.25)
    for s in (0, 2, 4, 4.1, 4.249):
        assert await ultima(conn, en(previsto, s)) == [], s
    (o,) = await ultima(conn, en(previsto, 4.25))
    assert o["compras"] == {"desde": "99890", "cantidades": ["0.02", "0.01"]} and not o["rancia"] and o["edad_s"] == 0.25
    r = await lec.honda(conn, symbol="BTC", venues=None, desde=lec.iso(en(previsto, 0)), hasta=lec.iso(en(previsto, 4.25)))
    assert r["fotos"] == []  # el rango [desde, hasta) tampoco
    r = await lec.honda(conn, symbol="BTC", venues=None, desde=lec.iso(en(previsto, 0)), hasta=lec.iso(en(previsto, 4.251)))
    assert [(x["ts"], x["rancia"]) for x in r["fotos"]] == [(lec.iso(en(previsto, 4.25)), False)]


async def test_hasta_que_llega_la_nueva_se_sirve_la_anterior(conn, monkeypatch, previsto):
    """Tarde y desordenada: la foto de T+30 llega 9 s despues; a T+32 la conocida sigue siendo la de T."""
    await pide(conn, monkeypatch, previsto, 1, 1.125)
    await pide(conn, monkeypatch, previsto + 30, 8.8, 9)
    (o,) = await ultima(conn, en(previsto, 32))
    assert o["ts"] == lec.iso(en(previsto, 1.125)) and not o["rancia"] and o["compras"]
    (o,) = await ultima(conn, en(previsto, 39))
    assert o["ts"] == lec.iso(en(previsto, 39)) and o["edad_s"] == 0.2


async def test_sin_respuesta_no_hay_fila(conn, monkeypatch, previsto):
    async def cae(*_a, **_k):
        raise lh.httpx.ReadTimeout("sin respuesta")

    with pytest.raises(lh.httpx.ReadTimeout):
        await lh.una(SimpleNamespace(get=cae), OKX, VIVO, previsto, None, None, None)
    assert await conn.fetchval("SELECT count(*) FROM libro_honda") == 0
    assert await ultima(conn, en(previsto, 60)) == []


def test_una_edad_negativa_no_es_fresca_y_los_bordes_son_0_y_75_s():
    t0 = datetime(2026, 12, 14, tzinfo=UTC)
    lado = (D("77500"), [D(1), D(2)])
    for edad, fuera in ((-1.0, True), (-0.001, True), (0.0, False), (75.0, False), (75.001, True)):
        ahora = t0 + timedelta(seconds=edad)
        assert lh.rancia(t0, ahora) is fuera, edad
        assert lh.junta(lado, "b", D("10"), D("77510"), t0, ahora) == (None if fuera else lado), edad


async def test_una_fila_antigua_fechada_en_el_instante_previsto_conserva_sus_niveles(conn, monkeypatch, previsto):
    """Las guardadas antes de L45 (ts < ts_libro) no se reescriben. El rango las juzga en la hora de su libro, que viaja al
    lado de ts. La ultima foto a un corte anterior a su libro sigue sin darlos."""
    monkeypatch.setattr(lec, "L45_EN_PRODUCCION", en(previsto, 0.001))  # REV-3: antigua es la guardada antes de L45, no la que cae en la rejilla
    f = lh.parsea(OKX, cuerpo((previsto * 1000) + 1003))
    await conn.execute(lh.HONDA_SQL, *lh.fila(OKX, f, previsto, (D(99900), D(100100)), D(100000), "x"))
    r = await lec.honda(conn, symbol="BTC", venues=None, desde=lec.iso(en(previsto, 0)), hasta=lec.iso(en(previsto, 60)))
    (o,) = r["fotos"]
    assert (o["rancia"], o["edad_s"]) == (False, 0.0) and o["compras"] and o["ventas"]
    assert o["ts"] < o["ts_libro"]  # se ve que es de las antiguas
    assert o["alcance"] == {"compra": "99880", "venta": "100120"}
    assert [x["compras"] is None for x in await ultima(conn, en(previsto, 1.002))] == [True]
    assert [x["compras"] is None for x in await ultima(conn, en(previsto, 1.003))] == [False]


@pytest.mark.parametrize("adelanto", [0.5, 20, 600])
async def test_un_venue_con_el_reloj_adelantado_no_sale_fresco(conn, monkeypatch, previsto, adelanto):
    """Una foto nueva (al ms, fuera de la rejilla de 5 s) cuyo libro dice ser posterior a su llegada: rancia, sin niveles."""
    await pide(conn, monkeypatch, previsto, 1.137 + adelanto, 1.137)
    r = await lec.honda(conn, symbol="BTC", venues=None, desde=lec.iso(en(previsto, 0)), hasta=lec.iso(en(previsto, 60)))
    (o,) = r["fotos"]
    assert (o["rancia"], o["compras"], o["ventas"]) == (True, None, None) and o["edad_s"] == -adelanto


async def test_con_la_misma_respuesta_solo_cambia_la_hora_de_la_fila(conn, monkeypatch, previsto):
    f = lh.parsea(OKX, cuerpo(previsto * 1000 + 1003))
    f.bytes_red = len(cuerpo(previsto * 1000 + 1003))
    antes = lh.fila(OKX, f, previsto, (D(99900), D(100100)), D(100000), lh.nombre_de(OKX))
    await pide(conn, monkeypatch, previsto, 1.003, 1.25)
    ahora = tuple(await conn.fetchrow("SELECT * FROM libro_honda"))
    assert ahora[1:] == antes[1:] and antes[0] == en(previsto, 0) and ahora[0] == en(previsto, 1.25)


async def test_el_crudo_lleva_la_hora_prevista_y_la_de_su_fila(conn, monkeypatch, previsto, tmp_path):
    await pide(conn, monkeypatch, previsto, 1, 1.25, tmp_path)
    ts = await conn.fetchval("SELECT (extract(epoch FROM ts) * 1000)::bigint FROM libro_honda")
    assert [p.name for p in tmp_path.iterdir()] == [f"okx_swap_BTC_{previsto}_{ts}.json"]
