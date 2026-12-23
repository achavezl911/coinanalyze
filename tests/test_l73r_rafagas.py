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
        espera = asyncio.create_task(alm.cinta.espera_sitio(150))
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
