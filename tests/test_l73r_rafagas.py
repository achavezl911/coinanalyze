"""L73-R: lo que una rafaga le hace al escritor y a los lectores del order-flow, y lo que se perdia sin declararlo.

(b) el escritor no se queda en la cinta mientras siga llegando, (c) el lector espera sitio en vez de tirar, (3) un COMMIT sin
respuesta se declara y (4) lo que llega con su minuto ya cerrado, tambien. Contra Postgres donde lo que decide es la base."""

from __future__ import annotations

import asyncio
import contextlib
import json
from collections import defaultdict
from datetime import timedelta
from decimal import Decimal as D
from types import SimpleNamespace

import asyncpg
import pytest
from l76a_base import ayer, esquema, k04, nombre  # noqa: F401 -- las fixtures

from app import orderflow as of

V = "binance_usdm"
NADA_GRANDE = dict.fromkeys(of.ACTIVOS, D(10**12))


@pytest.fixture(autouse=True)
def _instante_de_la_prueba() -> None:
    global T0
    T0 = ayer() + 7 * 3600


def _alm(umbral: dict | None = None) -> of.Almacen:
    return of.Almacen(dict.fromkeys(of.ACTIVOS, D(1)), umbral or NADA_GRANDE, T0)


def _op(t: float, ident: str, activo: str = "BTC") -> of.Op:
    return of.Op(activo, int(t * 1000), D("100.10"), D("0.500"), D("50.05"), True, ident)


class _Pool:
    """Una conexion; `al_escribir(sql, filas)` corre dentro de cada sentencia con lotes, y `corta` lo que hace el COMMIT n."""

    def __init__(self, conn=None, al_escribir=lambda *_a: None, corta=lambda _n: None) -> None:
        self.lotes, self.commits, self.terminadas, pool = [], 0, 0, self

        async def execute(sql, *args, **k):
            if "INSERT INTO orderflow_cinta" in sql or "INSERT INTO orderflow_grande" in sql:
                pool.lotes.append(len(args[0]))
                pool.cinta = True
                al_escribir(sql, args[0])
            return await conn.execute(sql, *args, **k) if conn else None

        @contextlib.asynccontextmanager
        async def transaction(**_k):
            pool.cinta = False
            async with conn.transaction() if conn else contextlib.nullcontext():
                yield
                if pool.cinta and corta(pool.commits + 1) == "antes":
                    pool.commits += 1
                    raise asyncpg.ConnectionDoesNotExistError("se corto antes de aplicarse")
            if pool.cinta:
                pool.commits += 1
                if corta(pool.commits) == "despues":
                    raise asyncpg.ConnectionDoesNotExistError("se corto con el COMMIT ya aplicado")

        async def nada(*_a, **_k):
            return None
        self.conn = SimpleNamespace(execute=execute, transaction=transaction, terminate=lambda: None,
                                    fetchval=conn.fetchval if conn else nada, executemany=conn.executemany if conn else nada,
                                    fetch=conn.fetch if conn else nada)

    @contextlib.asynccontextmanager
    async def acquire(self, **_k):
        yield self.conn


# ------------------------------------------------------------------------------------------- (b) lo que habia al empezar
@pytest.mark.parametrize(("habia", "lotes"), [(1, [1]), (2_000, [2_000]), (2_001, [2_000, 2_000]), (9_999, [2_000, 10_000]), (10_000, [10_000]), (10_001, [10_000, 10_000])])
async def test_los_lotes_escriben_lo_que_habia_y_no_lo_que_sigue_llegando(habia, lotes):
    """Mientras se escribe un lote llegan otras tantas operaciones y 1.000 mas: la cola no se vacia nunca. En la base no acaba."""
    alm, n = _alm(), 0

    def llegan(_sql, filas) -> None:
        nonlocal n
        assert len(pool.lotes) < 50, "el escritor no suelta la cinta"
        for _ in range(len(filas) + 1_000 if habia > 1 else 1):
            alm.cinta.encola(T0 * 1000, V, _op(T0, str(n)))
            n += 1
    for _ in range(habia):
        alm.cinta.encola(T0 * 1000, V, _op(T0, str(n)))
        n += 1
    pool = _Pool(al_escribir=llegan)
    await of._lotes(pool, None, alm.cinta, of.CINTA_SQL, reintenta_ambiguo=False)
    assert pool.lotes == lotes
    assert [int(alm.cinta[i][7]) for i in (0, -1)] == [sum(lotes), n - 1]  # lo que queda es lo ultimo que llego, y en orden


async def test_en_plena_rafaga_los_minutos_se_cierran(esquema):  # noqa: F811
    """Cuatro vueltas del escritor con la cinta creciendo a la vez que se escribe: los minutos que tocan salen a su hora."""
    _, c = esquema
    alm, n = _alm(), 0

    def llegan(_sql, _filas) -> None:
        nonlocal n
        assert len(pool.lotes) < 100, "el escritor no suelta la cinta y ningun minuto se cierra"
        alm.anade(V, [_op(ahora - 1, f"r{n + i}") for i in range(2_000)], ahora)
        n += 2_000
    pool = _Pool(c, al_escribir=llegan)
    for vuelta in range(4):
        ahora = T0 + 60 * vuelta + 75.0
        alm.anade(V, [_op(ahora - 60, f"m{vuelta}-{i}") for i in range(2_000)], ahora)
        assert await of.vuelca(pool, None, alm, ahora, T0)
        hechos = [f[0] for f in await c.fetch("SELECT DISTINCT ts FROM orderflow_cobertura ORDER BY 1")]
        assert hechos == [of._ts(T0 + 60 * m) for m in range(vuelta + 1)]
    assert alm.perdidos_minutos == 0 and alm.perdidas_cinta == 0


# ------------------------------------------------------------------------------------------- (c) esperar sitio
class _Ws:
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


def _msj(i: int, ms: int) -> str:
    return json.dumps({"data": {"e": "aggTrade", "s": "BTCUSDT", "a": i, "p": "100.10", "q": "0.500", "T": ms, "m": False}})


@contextlib.asynccontextmanager
async def _leyendo(monkeypatch, cuantas: int, *, tope: int = 200, frena: int = 150):
    """`escucha` con `cuantas` operaciones en cola y sitio para `tope`; frena en `frena`. Con tope 0, los de verdad."""
    if tope:
        monkeypatch.setattr(of, "CINTA_TOPE", tope)
        monkeypatch.setattr(of, "FRENA_DESDE", frena, raising=False)
    ws = _Ws([_msj(i, T0 * 1000 + 1_000) for i in range(cuantas)])
    monkeypatch.setattr(of, "connect", lambda _u, **_k: ws)
    alm = _alm()
    monkeypatch.setattr(of, "time", SimpleNamespace(time=lambda: T0 + 2.0))
    salud = {"ultimo": {}, "caidas": defaultdict(int), "mal_formados": defaultdict(int)}
    tarea = asyncio.create_task(of.escucha(V, alm, salud))
    try:
        yield alm, salud, tarea, ws
    finally:
        tarea.cancel()
        await asyncio.gather(tarea, return_exceptions=True)


async def test_el_lector_espera_sitio_y_no_tira_nada(monkeypatch):
    """2.000 operaciones de golpe, sitio para 200 y una base que escribe 50 cada vez. En la base se tiran 1.800."""
    escritas = []
    async with _leyendo(monkeypatch, 2_000) as (alm, salud, _tarea, _ws):
        async with asyncio.timeout(20):
            while len(escritas) < 2_000 and not alm.perdidas_cinta:
                await asyncio.sleep(0.001)
                escritas += [t.split("\x1f")[7] for t in alm.cinta[:50]]
                del alm.cinta[:50]
        assert (alm.perdidas_cinta, dict(alm.rota), salud["caidas"][V]) == (0, {}, 0)
        assert escritas == [str(i) for i in range(2_000)]


async def test_con_los_topes_de_verdad_se_para_20000_antes_del_ultimo(monkeypatch):
    """Los nueve lectores estan parados con sitio de sobra para lo que traiga el mensaje que cada uno tenga en la mano."""
    async with _leyendo(monkeypatch, 200_500, tope=0) as (alm, _salud, _tarea, ws):
        async with asyncio.timeout(60):
            while ws.i < 180_000:
                await asyncio.sleep(0.05)
        await asyncio.sleep(0.2)
        assert (ws.i, len(alm.cinta), alm.perdidas_cinta) == (180_000, 180_000, 0)


@pytest.mark.parametrize(("hay", "leidas"), [(149, 1), (148, 2), (150, 1), (151, 1)])
async def test_el_borde_de_esperar_sitio(monkeypatch, hay, leidas):
    """El lector anade y mira: con 150 en la cinta se para; con 149, no."""
    async with _leyendo(monkeypatch, 40) as (alm, _salud, _tarea, ws):
        alm.cinta.extend((of._ts(T0), V, "BTC", D(1), D(1), D(1), True, f"x{i}") for i in range(hay))
        await asyncio.sleep(0.15)
        assert (ws.i, len(alm.cinta)) == (leidas, hay + leidas)
        del alm.cinta[:hay + leidas - 149]  # en cuanto baja de 150 sigue, de una en una
        await asyncio.sleep(0.15)
        assert (ws.i, len(alm.cinta)) == (leidas + 1, 150)


async def test_con_la_base_sin_escribir_no_espera_a_nadie_y_al_volver_si(monkeypatch):
    """L73: con la base atascada se sigue leyendo; lo que no cabe se cuenta en su minuto. Al primer lote que confirma, otra vez
    se espera, aunque la cola no se haya vaciado."""
    async with _leyendo(monkeypatch, 400) as (alm, _salud, _tarea, ws):
        async with asyncio.timeout(10):
            while len(alm.cinta) < 150:
                await asyncio.sleep(0.01)
            pool = _Pool(al_escribir=lambda *_a: (_ for _ in ()).throw(asyncpg.QueryCanceledError("statement timeout")))
            assert not await of.vuelca(pool, None, alm, T0 + 5, T0)
            while ws.i < 400:
                await asyncio.sleep(0.01)
        assert len(alm.cinta) == 200 and alm.perdidas_cinta == 200 == sum(alm.rota.values())
        assert alm.cinta.fallo
        del alm.cinta[:10]
        assert alm.cinta.fallo and len(alm.cinta) == 190
        espera = asyncio.create_task(alm.cinta.espera_sitio(150, of.FRENA_S))
        await asyncio.sleep(0.1)
        assert not espera.done()
        del alm.cinta[:41]
        assert await asyncio.wait_for(espera, 1) >= 0.1


async def test_la_parada_corta_la_espera_y_el_bucle_sigue_girando(monkeypatch):
    """Esperando sitio, el pulso del guardian (una tarea del mismo bucle) sigue, y cancelar la tarea la acaba al momento."""
    async with _leyendo(monkeypatch, 400) as (alm, _salud, tarea, _ws):
        while len(alm.cinta) < 150:
            await asyncio.sleep(0.01)
        tic, vueltas = asyncio.get_running_loop().time, 0
        fin = tic() + 0.3
        while tic() < fin:
            await asyncio.sleep(0)
            vueltas += 1
        assert vueltas > 100 and len(alm.cinta) == 150
        t = tic()
        tarea.cancel()
        await asyncio.gather(tarea, return_exceptions=True)
        assert tarea.cancelled() and tic() - t < 0.1
        assert not alm.coberturas[V].abierta()  # y su cobertura, cerrada


async def test_lo_que_se_espera_no_es_silencio_del_venue(monkeypatch):
    """La espera dura mas que SILENCIO_S y lo primero que se lee despues es un pong: la conexion no estaba muda."""
    monkeypatch.setattr(of, "SILENCIO_S", 0.3)
    async with _leyendo(monkeypatch, 150) as (alm, salud, _tarea, ws):
        base = asyncio.get_running_loop().time()
        monkeypatch.setattr(of, "time", SimpleNamespace(time=lambda: T0 + 2.0 + asyncio.get_running_loop().time() - base))
        ws.mensajes.append(json.dumps({"result": None}))
        await asyncio.sleep(0.6)
        assert ws.i == 150 and len(alm.cinta) == 150
        del alm.cinta[:]
        await asyncio.sleep(0.1)
        assert ws.i >= 151 and salud["caidas"][V] == 0


# ------------------------------------------------------------------------------------------- (2) demasiado tarde
async def _retrasos(monkeypatch, retrasos: list[float], hay: int = 0) -> tuple:
    """`escucha` leyendo operaciones que tardan esos segundos en llegar a leerse, con `hay` filas ya en la cinta (sitio desde 150)."""
    async with _leyendo(monkeypatch, 0) as (alm, salud, _tarea, ws):
        alm.cinta.extend((of._ts(T0), V, "BTC", D(1), D(1), D(1), True, f"x{i}") for i in range(hay))
        ahora = [T0 + 1_000.0]
        monkeypatch.setattr(of, "time", SimpleNamespace(time=lambda: ahora[0]))
        ws.transport = SimpleNamespace(abort=lambda: cortes.append(ws.i))
        cortes: list[int] = []
        for i, r in enumerate(retrasos):
            ws.mensajes.append(_msj(i, round((ahora[0] - r) * 1000)))
        for _ in range(200):
            await asyncio.sleep(0.001)
        return ws.i, cortes, salud["caidas"][V], len(alm.cinta) - hay


@pytest.mark.parametrize(("retrasos", "corte"), [
    ([0, 50, 99.9, 100.0], None), ([0, 50, 100.1, 0], 3),  # el borde, y la tercera es la que corta
    ([30, 130.0], None), ([30, 130.1], 2),  # cuenta desde lo que tardaba al abrir...
    ([300, 300, 400.0], None), ([300, 250, 350.1], 3),  # ...que un reloj torcido no la corte para siempre
])
async def test_cuando_casi_nada_cabe_se_corta_para_volver_a_ahora(monkeypatch, retrasos, corte):
    leidas, cortes, caidas, _ = await _retrasos(monkeypatch, retrasos)
    assert (cortes, caidas) == (([corte], 1) if corte else ([], 0))
    assert corte or leidas == len(retrasos)


@pytest.mark.parametrize(("retraso", "espera"), [(0, True), (44.9, True), (45.0, False), (60, False)])
async def test_quien_ya_va_tarde_no_espera_sitio(monkeypatch, retraso, espera):
    """Con 150 en la cinta y ese retraso ganado desde que abrio: esperar mas haria llegar fuera de plazo lo que falta."""
    leidas, *_ = await _retrasos(monkeypatch, [0, retraso, retraso, retraso], 148)
    assert leidas == (2 if espera else 4)


# ------------------------------------------------------------------------------------------- (3) el COMMIT sin respuesta
def _oye(alm: of.Almacen, desde: float, hasta: float) -> None:
    """La conexion de V entrega de `desde` a `hasta`, y se oye a sus tres activos cada 5 s."""
    if not alm.coberturas[V].abierta():
        alm.coberturas[V].abre(desde)
    for x in range(int(desde), int(hasta) + 1, 5):
        for a in of.ACTIVOS:
            alm._oye(V, a, x)


async def _huecos(c) -> list[tuple]:
    return [(int((f["start_ts"] - of._ts(T0)) / timedelta(minutes=1)), int((f["end_ts"] - of._ts(T0)) / timedelta(minutes=1)), f["symbol"],
             f["evidence_type"], json.loads(f["recovery_metadata"])["method"], f["detection_reason"])
            for f in await c.fetch("SELECT * FROM data_gap WHERE exchange=$1 ORDER BY start_ts, symbol, id", V)]


DUDA = "orderflow: {} operaciones sin cinta o grande confirmada (COMMIT sin respuesta de la base: pueden estar o no); celdas enteras"


@pytest.mark.parametrize("corta", ["antes", "despues"])
async def test_el_commit_sin_respuesta_declara_sus_minutos_con_su_cuenta(esquema, k04, corta):  # noqa: F811
    """El primer lote (2.000 filas de dos minutos y dos activos) se queda en un COMMIT sin respuesta. Ni se repite ni se calla."""
    _, c = esquema
    alm = _alm()
    _oye(alm, T0, T0 + 200)
    alm.anade(V, [_op(T0 + 59, f"a{i}") for i in range(1_200)] + [_op(T0 + 61, f"b{i}", "ETH") for i in range(800)]
              + [_op(T0 + 62, f"c{i}", "ETH") for i in range(300)], T0 + 100)
    pool = _Pool(c, corta=lambda n: corta if n == 1 else None)
    assert await of.vuelca(pool, None, alm, T0 + 100, T0)
    assert await _huecos(c) == []  # sus minutos no se han cerrado: aun no se sabe si tienen sus 60 s
    _oye(alm, T0 + 200, T0 + 260)
    assert await of.vuelca(pool, None, alm, T0 + 200, T0)
    assert await _huecos(c) == [(0, 1, "BTC", "queue_full", "orderflow_tope", DUDA.format(1_200)),
                                (1, 2, "ETH", "queue_full", "orderflow_tope", DUDA.format(800))]
    ids = [f[0] for f in await c.fetch("SELECT id FROM orderflow_cinta ORDER BY ctid")]
    assert len(ids) == len(set(ids)) == (300 if corta == "antes" else 2_300)  # nunca dos veces
    assert not alm.cinta.dudosas and pool.lotes == [2_000, 300]
    assert await of.vuelca(pool, None, alm, T0 + 210, T0)
    assert len(await _huecos(c)) == 2
    rc, texto = k04()
    assert rc == 0, texto


async def test_el_commit_sin_respuesta_de_un_minuto_ya_cerrado_o_incompleto(esquema, k04):  # noqa: F811
    """La cinta de un minuto se escribe despues de cerrarlo: se declara en esa misma vuelta. Al de 40 s, con el otro metodo."""
    _, c = esquema
    alm = _alm()
    _oye(alm, T0, T0 + 100)
    alm.cierra(V, T0 + 100)  # el minuto 1, con 40 s
    alm.anade(V, [_op(T0 + 5, "a"), _op(T0 + 70, "b")], T0 + 100)
    pool = _Pool(c, corta=lambda n: "despues" if n == 1 else None)
    assert await of.vuelca(pool, None, alm, T0 + 191, T0)
    h = await _huecos(c)
    assert [x[:5] for x in h if x[3] == "queue_full"] == [(0, 1, "BTC", "queue_full", "orderflow_tope"), (1, 2, "BTC", "queue_full", "orderflow_sin_cobertura")]
    # CER-1: el de 60 s tiene cortado el siguiente, y el de 40 s esta corto: de sus celdas no se afirma nada
    assert {x[5] for x in h if x[3] == "queue_full"} == {DUDA.format(1).removesuffix(of.ENTERAS)}
    rc, texto = k04()
    assert rc == 0, texto


async def test_si_declararlo_falla_se_vuelve_a_intentar(esquema):  # noqa: F811
    _, c = esquema
    alm = _alm()
    _oye(alm, T0, T0 + 130)
    alm.cinta.dudosas[V, "BTC", T0] = 7
    alm.anade(V, [_op(T0 + 5, "a")], T0 + 100)
    malo = _Pool(c)

    async def fetchval(sql, *a, **k):
        if "segundos = 60" in sql:
            raise asyncpg.LockNotAvailableError("canceling statement due to lock timeout")
        return await c.fetchval(sql, *a, **k)
    malo.conn.fetchval = fetchval
    assert not await of.vuelca(malo, None, alm, T0 + 131, T0)
    assert alm.cinta.dudosas == {(V, "BTC", T0): 7} and await _huecos(c) == []
    assert await of.vuelca(_Pool(c), None, alm, T0 + 132, T0)
    assert [x[5] for x in await _huecos(c)] == [DUDA.format(7)] and not alm.cinta.dudosas


async def test_la_parada_a_mitad_del_commit_tambien_lo_declara(esquema, monkeypatch):  # noqa: F811
    """El escritor se cancela con el COMMIT mandado: el lote no se repite, y la parada declara sus minutos, el que esta en curso
    tambien (el proceso que siga no lo sabe)."""
    _, c = esquema
    alm, en_ello = _alm(), asyncio.Event()
    _oye(alm, T0, T0 + 90)
    alm.anade(V, [_op(T0 + 5, "a"), _op(T0 + 65, "b"), _op(T0 + 66, "c")], T0 + 90)
    real = of.fenced_transaction

    @contextlib.asynccontextmanager
    async def lenta(conn, own):
        async with real(conn, own):
            yield
        if pool.lotes and not en_ello.is_set():
            en_ello.set()
            await asyncio.sleep(3600)
    monkeypatch.setattr(of, "fenced_transaction", lenta)
    pool = _Pool(c)
    escritor = asyncio.create_task(of.vuelca(pool, None, alm, T0 + 90, T0))
    await en_ello.wait()
    escritor.cancel()
    await asyncio.gather(escritor, return_exceptions=True)
    assert await of.vuelca(pool, None, alm, T0 + 90, T0, apagando=True)
    assert [f[0] for f in await c.fetch("SELECT id FROM orderflow_cinta ORDER BY id")] == ["a", "b", "c"]
    assert [(x[0], x[1], x[4], x[5]) for x in await _huecos(c) if x[3] == "queue_full"] == [
        # CER-1: del minuto 0 no se afirma que sus celdas esten enteras: el de despues es el de la parada, y no se oyo entero
        (0, 1, "orderflow_tope", DUDA.format(1).removesuffix(of.ENTERAS)),
        (1, 2, "orderflow_sin_cobertura", DUDA.format(2).removesuffix(of.ENTERAS))]


# ------------------------------------------------------------------------------------------- (4) la que llega con su minuto cerrado
async def _cierra_el_minuto(c, alm: of.Almacen, ops: int = 1) -> None:
    _oye(alm, T0, T0 + 200)
    alm.anade(V, [_op(T0 + 5 + i, f"a{i}") for i in range(ops)], T0 + 60)
    assert await of.vuelca(_Pool(c), None, alm, T0 + 130, T0)


async def _minuto(c, activo: str = "BTC") -> tuple:
    return tuple(await c.fetchrow("SELECT segundos, operaciones, fuera, definitivo FROM orderflow_cobertura WHERE venue=$1 AND symbol=$2 AND ts=$3",
                                  V, activo, of._ts(T0)))


@pytest.mark.parametrize("ops", [1, 0])
async def test_la_que_llega_con_su_minuto_cerrado_lo_declara_una_vez(esquema, k04, ops):  # noqa: F811
    """El minuto salio con 60 s y le falta una operacion: en la base solo sube `fuera` y nadie lo dice. Llegan luego otras dos."""
    _, c = esquema
    alm = _alm()
    await _cierra_el_minuto(c, alm, ops)
    assert await _minuto(c) == (60, ops, 0, True) and await _huecos(c) == []
    for i, t in enumerate((131, 132, 400)):
        _oye(alm, T0 + 200, T0 + t)
        alm.anade(V, [_op(T0 + 6, f"tarde{i}")], T0 + t)
        assert await of.vuelca(_Pool(c), None, alm, T0 + t, T0)
        assert await _minuto(c) == (59, ops, i + 1, True)
        assert await _huecos(c) == [(0, 1, "BTC", "disconnect", "orderflow_sin_cobertura",
                                     "orderflow: 1 operaciones llegaron con su minuto ya cerrado y no estan en el")]
    assert not alm.fuera and await _minuto(c, "ETH") == (60, 0, 0, True)
    assert await c.fetchval("SELECT count(*) FROM orderflow_cinta") == ops
    rc, texto = k04()
    assert rc == 0, texto


@pytest.mark.parametrize(("cuando", "queda", "huecos"), [(129.9, (60, 2, 0, True), 0), (130.0, (59, 1, 1, True), 1)])
async def test_el_borde_del_plazo(esquema, cuando, queda, huecos):  # noqa: F811
    """A los 130 s de empezar el minuto ya no entra, aunque aun no se haya cerrado; su cierre no le devuelve los 60."""
    _, c = esquema
    alm = _alm()
    _oye(alm, T0, T0 + 200)
    alm.anade(V, [_op(T0 + 5, "a")], T0 + 60)
    alm.anade(V, [_op(T0 + 90, "lectura mas alla")], T0 + 125)
    alm.anade(V, [_op(T0 + 6, "b")], T0 + cuando)
    if huecos:  # y con el minuto por cerrar, la cuenta espera
        assert await of.vuelca(_Pool(c), None, alm, T0 + 100, T0) and alm.fuera == {(V, "BTC", T0): 1}
    assert await of.vuelca(_Pool(c), None, alm, T0 + 130, T0)
    assert await _minuto(c) == queda and len(await _huecos(c)) == huecos and not alm.fuera


async def test_repetida_no_es_que_falte(esquema):  # noqa: F811
    """La misma operacion otra vez, pasado el plazo y con su minuto aun en memoria."""
    _, c = esquema
    alm = _alm()
    _oye(alm, T0, T0 + 200)
    alm.anade(V, [_op(T0 + 5, "a")], T0 + 60)
    alm.anade(V, [_op(T0 + 5, "a")], T0 + 130)
    assert await of.vuelca(_Pool(c), None, alm, T0 + 130, T0)
    assert await _minuto(c) == (60, 1, 0, True) and await _huecos(c) == [] and alm.duplicadas == 1


@pytest.mark.parametrize("como", ["repuesto", "tope", "ya corto"])
async def test_el_minuto_que_ya_tiene_su_hueco_no_se_toca(esquema, k04, como, monkeypatch):  # noqa: F811
    """Repuesto desde el historico (la tiene) o con menos de 60 (ya declarado). Con orderflow_tope si baja (union con LR6-N3 de
    HAL-2): la operacion no esta en sus celdas, asi que su hueco deja de afirmar los 60 s."""
    _, c = esquema
    alm = _alm()
    if como == "tope":
        monkeypatch.setattr(of, "CINTA_TOPE", 1)
    if como == "ya corto":
        _oye(alm, T0, T0 + 30)
        alm.cierra(V, T0 + 30)
        alm.anade(V, [_op(T0 + 5, "a")], T0 + 60)
        assert await of.vuelca(_Pool(c), None, alm, T0 + 130, T0)
    else:
        await _cierra_el_minuto(c, alm, 2)
    if como == "repuesto":
        ts = of._ts(T0)
        await of.declara_hueco(c, V, "BTC", T0, T0 + 60, "disconnect", "orderflow: minuto con 20 s de 60")
        await c.execute("UPDATE data_gap SET status='recovered', recovered_at=now(), recovered_by='x' WHERE symbol='BTC' AND start_ts=$1", ts)
    antes, huecos = await _minuto(c), await c.fetch("SELECT * FROM data_gap ORDER BY id")
    alm.anade(V, [_op(T0 + 6, "tarde")], T0 + 140)
    assert await of.vuelca(_Pool(c), None, alm, T0 + 140, T0)
    assert await _minuto(c) == (59 if como == "tope" else antes[0], antes[1], 1, True)
    if como == "tope":
        assert {(h["evidence_type"], json.loads(h["recovery_metadata"])["method"]) for h in await c.fetch(
            "SELECT * FROM data_gap WHERE symbol='BTC' AND start_ts<=$1 AND end_ts>$1", of._ts(T0))} == {
                ("queue_full", of.SIN_COBERTURA), ("disconnect", of.SIN_COBERTURA)}
    else:
        assert await c.fetch("SELECT * FROM data_gap ORDER BY id") == huecos
    if como != "repuesto":
        rc, texto = k04()
        assert rc == 0, texto


async def test_si_despues_se_sabe_que_se_oyo_aun_menos_tambien_baja(esquema):  # noqa: F811
    """La rebaja de LR6 parte de los segundos escritos: si no supiera del 59, ya no podria bajarlo."""
    _, c = esquema
    alm = _alm()
    await _cierra_el_minuto(c, alm)
    alm.anade(V, [_op(T0 + 6, "tarde")], T0 + 131)
    assert await of.vuelca(_Pool(c), None, alm, T0 + 131, T0)
    alm.mudos[V, "BTC"].append((T0 + 20.0, T0 + 60.0))
    assert await of.vuelca(_Pool(c), None, alm, T0 + 132, T0)
    assert await _minuto(c) == (20, 1, 1, True) and len(await _huecos(c)) == 1
