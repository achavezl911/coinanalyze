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
from app.guardian import SALIDA_SIN_PROGRESO, Guardian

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

    async def ping(self):
        """El pong vuelve al momento: esta conexion calla, pero no esta muerta (sondea, L73-R)."""
        pong = asyncio.get_running_loop().create_future()
        pong.set_result(0.0)
        return pong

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


@pytest.mark.parametrize("cinta_o_grandes", ["cinta", "grandes"])
@pytest.mark.parametrize("donde", ["en la sentencia", "con el COMMIT mandado"])
async def test_parar_a_mitad_de_un_lote_no_lo_repite_ni_lo_pierde(esquema, monkeypatch, donde, cinta_o_grandes):  # noqa: F811
    """La parada cancela al escritor y vuelca lo que quede. Si el corte pillaba el COMMIT en camino, la base ya tenia el lote y
    la parada lo volvia a escribir: en 20 paradas en plena rafaga, la base repitio 10.043 filas."""
    esq, c = esquema
    pool, alm, en_ello = await _pool(esq), _alm(T0), asyncio.Event()
    alm.umbral = dict.fromkeys(of.ACTIVOS, D(1) if cinta_o_grandes == "grandes" else D(10**12))
    alm.anade(V, [_op(T0 + i / 100, f"{i:05d}") for i in range(of.LOTE_FILAS + 500)], T0 + 30)
    real = of.fenced_transaction

    @contextlib.asynccontextmanager
    async def lenta(conn, own):
        async with real(conn, own):
            yield
        if donde != "en la sentencia" and not en_ello.is_set():  # confirmado en la base; la respuesta no ha llegado
            en_ello.set()
            await asyncio.sleep(3600)
    monkeypatch.setattr(of, "fenced_transaction", lenta)
    tr = c.transaction()
    await tr.start()
    if donde == "en la sentencia":  # espera al candado: la sentencia, en camino
        await c.execute(f"LOCK TABLE orderflow_{'grande' if cinta_o_grandes == 'grandes' else 'cinta'} IN ACCESS EXCLUSIVE MODE")
        asyncio.get_running_loop().call_later(1.0, en_ello.set)
    escritor = asyncio.create_task(of.vuelca(pool, None, alm, T0 + 31, T0))
    await en_ello.wait()
    escritor.cancel()
    await asyncio.gather(escritor, return_exceptions=True)
    await tr.rollback()
    assert await of.vuelca(pool, None, alm, T0 + 31, T0, apagando=True)
    ids = [f[0] for f in await c.fetch("SELECT id FROM orderflow_cinta ORDER BY ctid")]
    assert ids == [f"{i:05d}" for i in range(of.LOTE_FILAS + 500)]
    if cinta_o_grandes == "grandes":
        assert await c.fetchval("SELECT count(*) FROM orderflow_grande") == of.LOTE_FILAS + 500
    await pool.close()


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


@pytest.mark.parametrize(("ops", "tirados"), [
    ([40, 30, 30], 0), ([400, 300, 300], 0),  # los tres de un servicio al dia no se tocan, tengan lo que tengan
    ([40, 20, 20, 20], 0), ([40, 20, 20, 21], 1), ([1, 60, 20, 21], 1), ([30, 30, 60, 20, 21], 2),
    ([1] * 6, 0), ([1] * 7, 1),
])
def test_los_minutos_que_no_caben_por_sus_operaciones(monkeypatch, ops, tirados):
    monkeypatch.setattr(of, "OPS_TOPE", 100)
    alm = _alm(T0)
    for i, n in enumerate(ops):
        alm.anade(V, [_op(T0 + 60 * i + 1, f"{i}-{j}") for j in range(n)], T0 + 60 * i + 2)
    alm.recorta()
    assert alm.perdidos == {T0 + 60 * i for i in range(tirados)} and {k[2] for k in alm.minutos} == {T0 + 60 * i for i in range(tirados, len(ops))}


# ------------------------------------------------------------------------------------------- la base atascada (decision 4)
class _Reloj:
    def __init__(self) -> None:
        self.t = 0.0

    def __call__(self) -> float:
        return self.t


class _Basta(Exception):
    pass


async def _un_intento(pool, alm, guardia: Guardian, ahora: float, monkeypatch) -> None:
    """Una vuelta del escritor de verdad, con la hora que se le diga."""
    vueltas = iter([None])

    async def duerme(_s) -> None:
        if next(vueltas, _Basta) is _Basta:
            raise _Basta
    with monkeypatch.context() as m:
        m.setattr(of, "asyncio", SimpleNamespace(**{**vars(asyncio), "sleep": duerme}))
        m.setattr(of, "time", SimpleNamespace(time=lambda: ahora))
        with pytest.raises(_Basta):
            await of.escritor(pool, None, alm, T0, {}, guardia)


def _guardia(salidas: list[int], monkeypatch) -> tuple[Guardian, _Reloj]:
    """El guardian que se hace run(), con sus plazos, pero con reloj de mentira y sin salir de verdad."""
    reloj, visto = _Reloj(), []

    def apunta(*a, **k):
        visto.append((a, k))
        raise InterruptedError
    with monkeypatch.context() as m:
        m.setattr(of, "Guardian", apunta)
        m.setattr(of, "configure_logging", lambda *_a: None)
        with pytest.raises(InterruptedError):
            of.run().send(None)
    a, k = visto[0]
    g = Guardian(*a, **{**k, "salir": salidas.append}, reloj=reloj, notify="")
    g.progreso()
    return g, reloj


async def test_con_la_base_atascada_20_minutos_retiene_sigue_y_al_volver_escribe_lo_que_guardo_y_declara_el_resto(esquema, monkeypatch):  # noqa: F811
    """La cinta y las celdas bloqueadas y SELECT 1 contestando. En la base salia con 70 a los 180 s y tiraba lo retenido."""
    monkeypatch.setattr(of, "CINTA_TOPE", 1_500)
    esq, c = esquema
    pool, salidas = await _pool(esq, lock_timeout="60ms"), []
    guardia, reloj = _guardia(salidas, monkeypatch)
    alm = _alm(T0)
    for venue in of.MERCADOS:
        alm.coberturas[venue].abre(T0)
    tr = c.transaction()
    await tr.start()
    await c.execute("LOCK TABLE orderflow_cinta, orderflow_celda, orderflow_cobertura IN ACCESS EXCLUSIVE MODE")
    n = 0
    for t in range(20, 1_201, 20):  # 100 operaciones cada 20 s
        alm.anade(V, [_op(T0 + t - 20 + i / 10, f"{n + i:05d}") for i in range(100)], T0 + t)
        n += 100
        reloj.t = guardia.pulso = float(t)
        await _un_intento(pool, alm, guardia, T0 + t, monkeypatch)
        guardia.revisa()
        assert salidas == [], f"sale con {salidas} a los {t} s"
        assert len(alm.cinta) <= 1_500 and len({k[2] for k in alm.minutos}) <= of.MINUTOS_TOPE
    await tr.rollback()
    for t in range(1_220, 1_400, 20):  # vuelve la base y todo sigue, sin reiniciar nada
        alm.anade(V, [_op(T0 + t - 20 + i / 10, f"{n + i:05d}") for i in range(100)], T0 + t)
        n += 100
        reloj.t = guardia.pulso = float(t)
        await _un_intento(pool, alm, guardia, T0 + t, monkeypatch)
        assert guardia.revisa().motivo == "ok"
    ids = [f[0] for f in await c.fetch("SELECT id FROM orderflow_cinta ORDER BY ctid")]
    assert ids == [f"{i:05d}" for i in (*range(1_500), *range(6_100, n))]  # lo guardado y lo de despues, una vez y en orden
    # cada minuto al que le falta cinta esta declarado, y ninguno al que no
    con_hueco = {int((f["start_ts"] + timedelta(minutes=k) - of._ts(T0)).total_seconds()) // 60 for f in await c.fetch(
        "SELECT start_ts, end_ts FROM data_gap WHERE exchange=$1 AND symbol='BTC' AND evidence_type='queue_full'", V)
        for k in range(int((f["end_ts"] - f["start_ts"]).total_seconds()) // 60)}
    assert {i // 300 for i in range(1_500, 6_100)} <= con_hueco and 21 not in con_hueco
    await pool.close()


@pytest.mark.parametrize(("t", "sale"), [(1_800, []), (1_801, [SALIDA_SIN_PROGRESO])])
async def test_el_borde_de_lo_que_se_espera_a_una_base_atascada(esquema, monkeypatch, t, sale):  # noqa: F811
    esq, c = esquema
    pool, salidas = await _pool(esq, lock_timeout="60ms"), []
    guardia, reloj = _guardia(salidas, monkeypatch)
    alm = _alm(T0)
    alm.anade(V, [_op(T0 + 1, "a")], T0 + 2)
    async with c.transaction():
        await c.execute("LOCK TABLE orderflow_cinta IN ACCESS EXCLUSIVE MODE")
        reloj.t = guardia.pulso = float(t)
        await _un_intento(pool, alm, guardia, T0 + 5, monkeypatch)
        guardia.revisa()
    assert salidas == sale and len(alm.cinta) == 1
    await pool.close()


@pytest.mark.parametrize("averia", ["dato", "base"])
@pytest.mark.parametrize(("t", "sale"), [(180, []), (181, [SALIDA_SIN_PROGRESO])])
async def test_un_dato_que_la_base_rechaza_o_una_base_que_no_contesta_salen_a_los_180_s_como_antes(esquema, monkeypatch, averia, t, sale):  # noqa: F811
    """Retener ahi no arregla nada: reiniciar si."""
    esq, _c = esquema
    pool, salidas = await _pool(esq), []
    guardia, reloj = _guardia(salidas, monkeypatch)
    alm = _alm(T0)
    alm.anade(V, [_op(T0 + 1, "nulo\x00" if averia == "dato" else "a")], T0 + 2)
    if averia == "base":
        await pool.close()
    reloj.t = guardia.pulso = float(t)
    await _un_intento(pool, alm, guardia, T0 + 5, monkeypatch)
    guardia.revisa()
    assert salidas == sale
    if averia == "dato":
        await pool.close()


@pytest.mark.parametrize(("atraso", "esperas"), [(119.9, 0), (120.0, 0), (120.1, 1), (131.0, 3)])
async def test_la_vuelta_horaria_espera_a_que_la_cinta_retenida_este_escrita(monkeypatch, atraso, esperas):
    """La hora cerrada hace HORA_MARGEN se suma una vez y se marca: con cinta suya aun en memoria, la suma saldria corta."""
    hora, dormidas, vueltas = [T0 + atraso], [], []

    async def duerme(s: float) -> None:
        dormidas.append(s)
        if vueltas:
            raise _Basta
        if s == 5 and len(dormidas) > esperas:  # al final el escritor se pone al dia
            salud["escrito"] = hora[0]

    async def vuelta(*_a) -> None:
        vueltas.append(len(dormidas) - 1)
    salud = {"escrito": T0}
    with monkeypatch.context() as m:
        m.setattr(of, "asyncio", SimpleNamespace(**{**vars(asyncio), "sleep": duerme}))
        m.setattr(of, "time", SimpleNamespace(time=lambda: hora[0]))
        m.setattr(of, "vuelta_horaria", vuelta)
        with pytest.raises(_Basta):
            await of.poda(None, None, salud)
    assert vueltas == [esperas]
    assert of.HORA_MARGEN.total_seconds() > of.RETRASO_MAX_S
