"""L73: una rafaga no pierde operaciones de la cinta, y con la base atascada el servicio retiene, declara y sigue escuchando.

Cada prueba que decide usa el escritor y el lector de verdad (escucha, escritor, vuelca) contra Postgres; de mentira, solo el
websocket. Las que se pueden medir en la base (c9e99048) caen alli por su aserto, no por un nombre que no exista."""

from __future__ import annotations

import asyncio
import contextlib
import json
import os
import random
from collections import defaultdict
from datetime import UTC, datetime, timedelta
from decimal import Decimal as D
from types import SimpleNamespace

import asyncpg
import pytest
from l76a_base import ayer, esquema, nombre  # noqa: F401 -- las fixtures

from app import orderflow as of
from app.guardian import Guardian

V = "binance_usdm"
PASOS = {"BTC": D(1), "ETH": D("0.1"), "SOL": D("0.01")}
NADA_GRANDE = dict.fromkeys(of.ACTIVOS, D(10**12))
# La de antes de L73, tal cual: ocho listas con sus tipos.
SQL_DE_ANTES = """INSERT INTO orderflow_cinta(ts,venue,symbol,precio,base,usd,compra,id)
   SELECT * FROM unnest($1::timestamptz[],$2::text[],$3::text[],$4::numeric[],
                        $5::numeric[],$6::numeric[],$7::bool[],$8::text[])"""


@pytest.fixture(autouse=True)
def _instante_de_la_prueba() -> None:
    """Al empezar cada prueba y no al importar (tests/test_reloj_al_importar.py)."""
    global T0
    T0 = ayer() + 7 * 3600


async def _pool(esq: str, **ajustes: str) -> asyncpg.Pool:
    return await asyncpg.create_pool(os.environ["TEST_DATABASE_URL"], min_size=1, max_size=4, command_timeout=30, server_settings={
        "search_path": f"{esq},public", "timezone": "UTC", "statement_timeout": "20s", **ajustes})


def _alm(inicio: float) -> of.Almacen:
    return of.Almacen(PASOS, NADA_GRANDE, inicio)


def _op(t: float, ident: str, activo: str = "BTC") -> of.Op:
    return of.Op(activo, int(t * 1000), D("100.10"), D("0.500"), D("100.10") * D("0.500"), True, ident)


# ------------------------------------------------------------------------------------------- la rafaga (decision 3)
class _Ws:
    """Un venue con todos sus mensajes ya en la cola: recv() no suelta el bucle, como el de verdad en plena rafaga."""

    def __init__(self, mensajes: list[str]) -> None:
        self.mensajes, self.i = mensajes, 0

    async def __aenter__(self) -> _Ws:
        return self

    async def __aexit__(self, *_a) -> bool:
        return False

    async def send(self, _x) -> None:
        pass

    async def recv(self) -> str:
        if self.i == len(self.mensajes):
            await asyncio.sleep(3600)
        self.i += 1
        return self.mensajes[self.i - 1]


async def test_una_rafaga_con_las_colas_llenas_no_pierde_ni_repite_ni_desordena(esquema, monkeypatch):  # noqa: F811
    """260.000 operaciones en cola en cuatro conexiones: mas de lo que cabe. En la base cada conexion lee la suya entera sin
    dejar sitio al escritor, y se pierden 200.000."""
    esq, c = esquema
    inicio = datetime.now(UTC).timestamp()
    ms = int(inicio * 1000)
    colas = {}
    for venue in ("binance_usdm", "binance_spot", "okx_swap", "bybit_linear"):
        s = {"okx_swap": "BTC-USDT-SWAP"}.get(venue, "BTCUSDT")
        colas[of.MERCADOS[venue].url] = [
            json.dumps({"data": {"e": "aggTrade", "s": s, "a": i, "p": "100.10", "q": "0.500", "T": ms, "m": False}}) if venue[:3] == "bin"
            else json.dumps({"arg": {"channel": "trades"}, "data": [{"instId": s, "tradeId": str(i), "px": "100.10", "sz": "50", "side": "buy", "ts": str(ms)}]})
            if venue == "okx_swap" else
            json.dumps({"topic": "publicTrade.BTCUSDT", "data": [{"s": s, "i": str(i), "p": "100.10", "v": "0.500", "S": "Buy", "T": ms}]})
            for i in range(65_000)]
    monkeypatch.setattr(of, "connect", lambda url, **_k: _Ws(colas[url]))
    alm, pool = _alm(inicio), await _pool(esq)
    salud = {"ultimo": {}, "caidas": defaultdict(int), "mal_formados": defaultdict(int)}
    tareas = [asyncio.create_task(of.escritor(pool, None, alm, inicio, salud, Guardian("orderflow", salir=lambda _c: None))),
              *(asyncio.create_task(of.escucha(v, alm, salud)) for v in ("binance_usdm", "binance_spot", "okx_swap", "bybit_linear"))]
    try:
        async with asyncio.timeout(120):
            while sum(m.ops for m in alm.minutos.values()) < 260_000 or alm.cinta:
                await asyncio.sleep(0.2)
    finally:
        for t in tareas:
            t.cancel()
        await asyncio.gather(*tareas, return_exceptions=True)
        await pool.close()
    assert (alm.perdidas_cinta, dict(alm.rota)) == (0, {})
    assert await c.fetchval("SELECT count(*) FROM orderflow_cinta") == 260_000
    for f in await c.fetch("SELECT venue, array_agg(id::int ORDER BY ctid) AS ids FROM orderflow_cinta GROUP BY venue"):
        assert f["ids"] == list(range(65_000)), f["venue"]


class _Cuenta:
    """Cuantas filas lleva cada INSERT de la cinta; `falla` tumba los que digan (1 = el primero)."""

    def __init__(self, conn, falla=()) -> None:
        self.lotes, self.falla, real = [], falla, conn.execute

        async def execute(sql, *args, **k):
            if "INSERT INTO orderflow_cinta" in sql:
                self.lotes.append(len(args[0]))
                if len(self.lotes) in self.falla:
                    raise asyncpg.QueryCanceledError("canceling statement due to statement timeout")
            return await real(sql, *args, **k)
        self.conn = SimpleNamespace(execute=execute, transaction=conn.transaction, terminate=lambda: None, fetchval=conn.fetchval)

    @contextlib.asynccontextmanager
    async def acquire(self, **_k):
        yield self.conn


@pytest.mark.parametrize(("filas", "falla", "lotes"), [
    (9_999, (), [2_000] * 4 + [1_999]), (10_000, (), [10_000]), (10_001, (), [10_000, 1]), (21_000, (), [10_000, 10_000, 1_000]),
    (21_000, (2,), [10_000, 10_000, *[2_000] * 5, 1_000, 10_000]),  # tras el fallo, pequenos hasta vaciarla; luego, otra vez grandes
])
async def test_el_lote_grande_solo_con_mucha_cinta_y_la_base_sana(esquema, filas, falla, lotes):  # noqa: F811
    alm, pool = _alm(T0), _Cuenta(esquema[1], falla)
    for i in range(filas):
        alm.cinta.encola(T0 * 1000, V, _op(T0, str(i)))
    for _ in falla:
        assert not await of.vuelca(pool, None, alm, T0 + 5, T0)
    assert await of.vuelca(pool, None, alm, T0 + 5, T0) and not alm.cinta
    if falla:
        for i in range(filas, filas + 10_000):
            alm.cinta.encola(T0 * 1000, V, _op(T0, str(i)))
        assert await of.vuelca(pool, None, alm, T0 + 5, T0)
        filas += 10_000
    assert pool.lotes == lotes
    assert [f[0] for f in await esquema[1].fetch("SELECT id::int FROM orderflow_cinta ORDER BY ctid")] == list(range(filas))


@pytest.mark.parametrize(("esperan", "cede"), [(-1, False), (0, True), (1, True)])
async def test_el_borde_de_dejar_paso(monkeypatch, esperan, cede):
    """Con una fila menos de CEDE_DESDE en la cinta, un lector con mensajes en cola no suelta el bucle: como siempre."""
    ms = T0 * 1000
    alm = _alm(T0)
    alm.anade(V, [_op(T0, f"x{i}") for i in range(of.CEDE_DESDE + esperan)], T0 + 1)
    aviso = json.dumps({"data": {"e": "otra"}})  # un mensaje sin operaciones: la cinta no crece mientras se mide
    ws = _Ws([aviso] * (of.CEDE_CADA * 5) + [json.dumps({"data": {"e": "aggTrade", "s": "BTCUSDT", "a": 1, "p": "1", "q": "1", "T": ms, "m": True}})])
    monkeypatch.setattr(of, "connect", lambda _u, **_k: ws)
    salud = {"ultimo": {}, "caidas": defaultdict(int), "mal_formados": defaultdict(int)}
    tarea, vistos = asyncio.create_task(of.escucha(V, alm, salud)), []
    while ws.i < len(ws.mensajes):
        await asyncio.sleep(0)
        vistos.append(ws.i)
    tarea.cancel()
    await asyncio.gather(tarea, return_exceptions=True)
    entre = {b - a for a, b in zip(vistos, vistos[1:], strict=False)} - {0}
    assert (max(entre) == of.CEDE_CADA) if cede else (entre == set() or max(entre) >= len(ws.mensajes) - 1), vistos


# ------------------------------------------------------------------------------------------- las mismas filas (decision 5)
def _raras(n: int) -> list[of.Op]:
    r = random.Random(73)
    numeros = ["100", "100.10", "0.00000001", "46888.5800", "1E+3", "1E-12", "12.5E+4", "9" * 28, "0.10000000000000000000000001", "7E-20"]
    ids = ["", "1", "-7", "a\x1fb", "\x1f", "x\x1f\x1f", "con\ttab", "con\nsalto", "\\N", "\\x1f", "NULL", '"', "'", "{a,b}", "ñ€😀", " x ", "\x1e"]
    out = []
    for i in range(n):
        p, b = (D(r.choice(numeros)) if r.random() < .5 else D(r.randrange(1, 10**9)).scaleb(-r.randrange(0, 9)) for _ in range(2))
        ms = r.choice((0, 1, 999, 59_999, 86_399_999 - 7 * 3_600_000, r.randrange(60_000)))
        out.append(of.Op(r.choice(of.ACTIVOS), T0 * 1000 + ms, p, b, p * b, r.random() < .5, r.choice(ids) if i % 3 == 0 else f"n{i}"))
    return out


async def test_las_filas_son_las_de_antes_byte_a_byte_y_en_su_orden(esquema):  # noqa: F811
    esq, c = esquema
    pool, ops = await _pool(esq), _raras(6_001)  # tres lotes enteros y una fila
    venues = [random.Random(i).choice(of.VENUES_CELDA) for i in range(len(ops))]
    tuplas = [(of.EPOCH + timedelta(milliseconds=o.ts_ms), v, o.activo, o.precio, o.base, o.usd, o.compra, o.id)
              for v, o in zip(venues, ops, strict=True)]
    foto = "SELECT row_to_json(t)::text FROM orderflow_cinta t ORDER BY tableoid, ctid"
    for i in range(0, len(tuplas), of.LOTE_FILAS):
        await c.execute(SQL_DE_ANTES, *map(list, zip(*tuplas[i:i + of.LOTE_FILAS], strict=True)))
    antes = [f[0] for f in await c.fetch(foto)]
    await c.execute("TRUNCATE orderflow_cinta")
    alm = _alm(T0)
    for v, o in zip(venues, ops, strict=True):
        alm.cinta.encola(o.ts_ms, v, o)
    assert [alm.cinta[i] for i in range(len(tuplas))] == tuplas  # cinta[i] y extend: la fila con sus tipos, para quien la mire
    otra = of.Cinta()
    otra.extend(tuplas)
    assert otra[:] == alm.cinta[:]
    await of._lotes(pool, None, alm.cinta, of.CINTA_SQL, reintenta_ambiguo=False)
    assert not alm.cinta and [f[0] for f in await c.fetch(foto)] == antes and len(antes) == 6_001
    await pool.close()


@pytest.mark.parametrize("raw", ['{"data": 1.10}', b'{"data": 1.10}', "[]", '"x"', "pong", b"pong", '{"a": NaN}'])
def test_el_descodificador_lee_lo_mismo_que_json_loads(raw):
    if raw not in ("pong", b"pong"):
        assert repr(of.DESCODIFICA(raw if isinstance(raw, str) else raw.decode())) == repr(json.loads(raw, parse_float=D))
    assert of.interpreta(V, raw) == []


@pytest.mark.parametrize("raw", ["", "{", "\ufeff{}", '{"a": 1} x'])
def test_lo_que_no_es_json_sigue_siendo_un_error(raw):
    with pytest.raises(json.JSONDecodeError):
        of.interpreta(V, raw)


# ------------------------------------------------------------------------------------------- topes
async def test_lo_repetido_lo_tardio_y_lo_de_fuera_de_orden_van_como_siempre(esquema):  # noqa: F811
    esq, c = esquema
    pool, alm = await _pool(esq), _alm(T0)
    alm.anade(V, [_op(T0 + 9, "b"), _op(T0 + 3, "a"), _op(T0 + 9, "b")], T0 + 10)  # desordenada y repetida
    assert await of.vuelca(pool, None, alm, T0 + 75, T0)
    alm.anade(V, [_op(T0 + 5, "tarde"), _op(T0 + 3, "a")], T0 + 80)  # tardia dentro de plazo, y otra repetida
    assert await of.vuelca(pool, None, alm, T0 + 131, T0)
    alm.anade(V, [_op(T0 + 6, "fuera")], T0 + 131)  # fuera de plazo: solo se cuenta
    assert await of.vuelca(pool, None, alm, T0 + 132, T0)
    assert [f[0] for f in await c.fetch("SELECT id FROM orderflow_cinta ORDER BY ctid")] == ["b", "a", "tarde"]
    f = await c.fetchrow("SELECT operaciones, tardias, fuera FROM orderflow_cobertura WHERE venue=$1 AND symbol='BTC' AND ts=$2", V, of._ts(T0))
    assert tuple(f) == (3, 1, 1) and alm.duplicadas == 2
    await pool.close()


@pytest.mark.parametrize("de_mas", [-1, 0, 1])
def test_el_borde_del_tope_de_la_cinta(monkeypatch, de_mas):
    monkeypatch.setattr(of, "CINTA_TOPE", 50)
    alm = _alm(T0)
    alm.anade(V, [_op(T0 + 1, str(i)) for i in range(50 + de_mas)], T0 + 2)
    assert (len(alm.cinta), alm.perdidas_cinta) == (min(50, 50 + de_mas), max(0, de_mas))
    assert dict(alm.rota) == ({(V, "BTC", T0): 1} if de_mas > 0 else {})
