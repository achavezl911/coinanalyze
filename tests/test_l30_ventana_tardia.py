"""L30 (Z2-07): una operacion tardia se SUMA a su ventana de 5 s; no la sustituye.

El colector admite operaciones de hasta REALTIME_MAX_EVENT_AGE_SECONDS y escribe la ventana a los 3 s de cerrarse. Hasta
L30 olvidaba el acumulador al confirmarla: la siguiente operacion admitida recreaba uno vacio y el UPSERT cambiaba el
total por ese trozo. Ahora el acumulador vive mientras algo suyo siga siendo admisible y cada volcado escribe el total.
CAP-1 (L73T-N6): los 15 s deciden si la ventana SALE, con que llegue una suya a tiempo, y ya no que operaciones entran en ella: la que
llegaba despues dejaba la fila corta, y corta entraba en el total de los dos mercados. Entran todas las que se guardan (120 s).

Se prueban los dos colectores (futuros: scalp_collector; spot: ws_collector) con su bucle de volcado de verdad, su SQL
de verdad y un reloj plantado. Todo va en una transaccion que se deshace: la base queda como estaba.
"""

from __future__ import annotations

import asyncio
import os
import random
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from typing import Any

import asyncpg
import pytest

from app import scalp_collector, ws_collector

VENUES = ("binance", "bybit")
PLAZO_MS = 15_000  # a mano y no importado: si alguien cambia el plazo, la prueba lo dice
VOLCADO_MS = 2_000


class _Fin(BaseException):
    """Corta el bucle `while True` del volcado en su siguiente espera."""


@dataclass
class Colector:
    nombre: str
    mod: Any
    almacen: str
    tabla: str
    minutos: str
    simbolo: str

    def nuevo_almacen(self) -> Any:
        return self.mod.TradeStore() if self.nombre == "futuros" else self.mod.BucketStore()

    def volcado(self, pool: Any) -> Any:
        return self.mod.flush_trades(pool) if self.nombre == "futuros" else self.mod.flush_realtime(pool)

    def volcado_minutos(self, pool: Any) -> Any:
        return self.mod.flush_trades(pool) if self.nombre == "futuros" else self.mod.flush_minute(pool)

    def drenaje(self, pool: Any, fin: float) -> Any:
        if self.nombre == "futuros":
            return self.mod.drenar_minutos(pool, fin=fin)
        return self.mod.drain_closed_minutes(pool, fin=fin)


COLECTORES = [
    Colector("futuros", scalp_collector, "TRADE_STORE", "futures_trades_realtime", "futures_trades_agg", "BTCUSDT_PERP.A"),
    Colector("spot", ws_collector, "STORE", "spot_trades_realtime", "spot_trades_agg", "BTC"),
]


class _Conexion:
    """La conexion de verdad, con dos ganchos: `antes` de cada executemany (puede lanzar) y `despues`."""

    def __init__(self, conn: asyncpg.Connection) -> None:
        self._conn = conn
        self.antes: Any = None
        self.despues: Any = None
        self.lotes: list[tuple[str, list]] = []

    def __getattr__(self, nombre: str) -> Any:
        return getattr(self._conn, nombre)

    async def executemany(self, sql: str, filas: Any) -> Any:
        filas = list(filas)
        if self.antes is not None:
            await self.antes()
        await self._conn.executemany(sql, filas)
        self.lotes.append((sql, filas))
        if self.despues is not None:
            await self.despues()


class _Pool:
    def __init__(self, conn: _Conexion) -> None:
        self.conn = conn
        self.al_soltar: Any = None

    def acquire(self) -> _Pool:
        return self

    async def __aenter__(self) -> _Conexion:
        return self.conn

    async def __aexit__(self, *_exc: object) -> None:
        if self.al_soltar is not None:
            self.al_soltar()


class Banco:
    """Un colector con su almacen, su reloj en milisegundos y la base."""

    def __init__(self, c: Colector, conn: asyncpg.Connection, mp: pytest.MonkeyPatch) -> None:
        self.c, self.mp = c, mp
        self.conn = _Conexion(conn)
        self.pool = _Pool(self.conn)
        self.ms = 0
        # medio milisegundo de mas: (t-15)*1000 queda lejos del entero y el truncado no decide el borde
        self.reloj = SimpleNamespace(time=lambda: (self.ms + 0.5) / 1000, monotonic=lambda: self.ms / 1000)
        mp.setattr(c.mod, "time", self.reloj)
        self.arranca(0)

    def arranca(self, ms: int) -> None:
        """Un proceso nuevo: memoria vacia y la hora de arranque de ahora."""
        self.ms = ms or self.ms
        self.almacen = self.c.nuevo_almacen()
        self.mp.setattr(self.c.mod, self.c.almacen, self.almacen)
        self.mp.setattr(self.c.mod, "PROCESO_INICIADO", self.reloj.time() if ms else 0.0)

    async def llega(self, ms: int, evento_ms: int, usd: float, *, venue: str = "binance", compra: bool = True,
                    px: float = 100.0) -> None:
        self.ms = ms
        await self.almacen.add(self.c.simbolo, venue, evento_ms, px, usd / px, compra)

    async def _una_vuelta(self, corrutina: Any) -> None:
        esperas = 0

        async def espera(_s: float) -> None:
            nonlocal esperas
            esperas += 1
            if esperas == 2:
                raise _Fin

        self.mp.setattr(self.c.mod, "asyncio", SimpleNamespace(**{**vars(asyncio), "sleep": espera}))
        try:
            await corrutina
        except _Fin:
            pass

    async def vuelca(self, ms: int) -> None:
        self.ms = ms
        await self._una_vuelta(self.c.volcado(self.pool))

    async def vuelca_minutos(self, ms: int) -> None:
        self.ms = ms
        await self._una_vuelta(self.c.volcado_minutos(self.pool))

    async def fila(self, ventana_s: int, venue: str = "binance") -> tuple | None:
        r = await self.conn.fetchrow(
            f"SELECT trade_count, buy_vol_usd, sell_vol_usd, last_px, last_event_ms FROM {self.c.tabla} "
            "WHERE symbol=$1 AND exchange=$2 AND ts=$3",
            self.c.simbolo, venue, datetime.fromtimestamp(ventana_s, UTC),
        )
        return None if r is None else tuple(r)

    async def minuto(self, minuto_s: int, venue: str = "binance") -> tuple | None:
        r = await self.conn.fetchrow(
            f"SELECT trade_count, buy_vol_usd, covered_seconds FROM {self.c.minutos} "
            "WHERE symbol=$1 AND exchange=$2 AND ts=$3",
            self.c.simbolo, venue, datetime.fromtimestamp(minuto_s, UTC),
        )
        return None if r is None else tuple(r)


@pytest.fixture(params=COLECTORES, ids=lambda c: c.nombre)
def colector(request: pytest.FixtureRequest) -> Colector:
    return request.param


@pytest.fixture
async def banco(colector: Colector, monkeypatch: pytest.MonkeyPatch):
    dsn = os.environ.get("TEST_DATABASE_URL")
    if not dsn:
        pytest.skip("TEST_DATABASE_URL is not configured")
    conn = await asyncpg.connect(dsn, server_settings={"timezone": "UTC"})
    tx = conn.transaction()
    await tx.start()
    try:
        await conn.execute(f"DELETE FROM {colector.tabla}")
        await conn.execute(f"DELETE FROM {colector.minutos}")
        yield Banco(colector, conn, monkeypatch)
    finally:
        await tx.rollback()
        await conn.close()


def _w0() -> int:
    """Las 12:00Z de ayer: hay particion y quedan 12 h hasta la siguiente."""
    ayer = datetime.now(UTC).replace(hour=12, minute=0, second=0, microsecond=0) - timedelta(days=1)
    return int(ayer.timestamp())


# ------------------------------------------------------------------------------------------------ 500 ordenes al azar
async def test_quinientos_ordenes_de_llegada_contra_la_suma_a_secas(banco: Banco) -> None:
    """Cada orden: una ventana, 1..14 operaciones de dos venues con retrasos de 0 a 30 s (los bordes incluidos).

    Tras CADA volcado la fila guardada es la suma de lo llegado hasta ese volcado si alguna llego en su plazo; si no, no hay fila.
    """
    azar = random.Random(20261221)
    w0 = _w0()
    tardias = fuera = reescritas = 0
    for n in range(500):
        w = w0 + n * 60
        llegadas = []
        for _ in range(azar.randint(1, 14)):
            evento = w * 1000 + azar.randrange(5_000)
            retraso = azar.choice([
                azar.randrange(0, 1_500), azar.randrange(1_500, 8_000), azar.randrange(8_000, PLAZO_MS + 1),
                PLAZO_MS, PLAZO_MS + 1, azar.randrange(PLAZO_MS + 1, 30_000),
            ])
            llegadas.append((evento + retraso, evento, azar.choice(VENUES), azar.random() < 0.5,
                             round(azar.uniform(1, 9_000), 2), round(azar.uniform(90, 110), 2)))
        llegadas.sort(key=lambda x: x[0])
        fase = azar.randrange(VOLCADO_MS)
        volcados = [w * 1000 + fase + k * VOLCADO_MS for k in range(24)]
        suma: dict[str, list] = {}
        sale: set[str] = set()
        guardada: dict[str, list] = {}
        movida = True
        for ms, que in sorted([(x[0], x) for x in llegadas] + [(v, None) for v in volcados], key=lambda x: (x[0], x[1] is None)):
            if que is not None:
                _, evento, venue, compra, usd, px = que
                await banco.llega(ms, evento, usd, venue=venue, compra=compra, px=px)
                s = suma.setdefault(venue, [0, 0.0, 0.0, 0.0, 0])  # la suma a secas, con la regla de salida escrita aparte
                s[0] += 1
                s[1 if compra else 2] += px * (usd / px)
                if evento >= s[4]:
                    s[3], s[4] = px, evento
                if evento >= ms - PLAZO_MS:
                    sale.add(venue)
                    tardias += ms >= (w + 8) * 1000
                else:
                    fuera += 1
                movida = True
                abiertas = [k for k in banco.almacen.realtime if k[1] == venue]
                assert len(abiertas) <= 4
                continue
            antes = {v: list(f) for v, f in guardada.items()}
            await banco.vuelca(ms)
            if ms >= (w + 8) * 1000:
                guardada = {v: list(s) for v, s in suma.items() if v in sale}
                reescritas += sum(1 for v in antes if guardada[v] != antes[v])
            if not movida and ms != volcados[-1]:
                continue  # nada llego desde el volcado anterior: la fila ya se miro
            movida = ms < (w + 8) * 1000
            for venue in VENUES:
                esperada = guardada.get(venue)
                assert await banco.fila(w, venue) == (None if esperada is None else tuple(esperada)), (n, ms, venue)
        assert banco.almacen.realtime == {}, "una ventana cerrada y confirmada sigue en memoria"
        combinada = await banco.fila(w, "combined")
        if len(sale) < 2:
            assert combinada is None
        else:
            a, b = suma["binance"], suma["bybit"]
            ultima = a if a[4] >= b[4] else b
            assert combinada == (a[0] + b[0], a[1] + b[1], a[2] + b[2], ultima[3], ultima[4])
    # la muestra ejercita lo que dice ejercitar
    assert tardias > 300 and fuera > 300 and reescritas > 200, (tardias, fuera, reescritas)


# ------------------------------------------------------------------------------------------------------ borde exacto
async def test_borde_del_plazo_una_unidad_a_cada_lado(banco: Banco) -> None:
    w = _w0()
    await banco.llega((w + 1) * 1000, (w + 1) * 1000, 100)
    await banco.vuelca((w + 9) * 1000)
    evento = (w + 4) * 1000
    # la ventana ya tenia una a su hora: 15 000 ms de retraso entra, y 15 001 tambien (hasta CAP-1 no, y la fila se quedaba corta)
    await banco.llega(evento + PLAZO_MS, evento, 7)
    await banco.llega(evento + PLAZO_MS + 1, evento, 1000)
    await banco.vuelca(evento + PLAZO_MS + 2)
    assert (await banco.fila(w))[:2] == (3, 1107.0)
    minuto = banco.almacen.minute[(banco.c.simbolo, "binance", w // 60 * 60)]
    assert minuto.trade_count == 3
    # la que no tiene ninguna: con 15 001 no sale (y si esta en su minuto, como siempre); con 15 000 si
    for v, retraso, sale in ((w + 300, PLAZO_MS + 1, False), (w + 600, PLAZO_MS, True)):
        await banco.llega(v * 1000 + retraso, v * 1000, 9)
        await banco.vuelca(v * 1000 + PLAZO_MS + 2)
        assert (await banco.fila(v) is not None) is sale
        assert banco.almacen.minute[(banco.c.simbolo, "binance", v)].trade_count == 1


async def test_la_ventana_se_suelta_justo_cuando_ya_no_admite_nada(banco: Banco) -> None:
    w = _w0()
    clave = (banco.c.simbolo, "binance", w)
    ultimo = (w + 5) * 1000 - 1  # el ultimo milisegundo de la ventana
    await banco.llega((w + 1) * 1000, (w + 1) * 1000, 100)
    await banco.vuelca((w + 9) * 1000)
    await banco.vuelca(ultimo + PLAZO_MS)  # aun admitiria ese milisegundo: sigue viva
    assert clave in banco.almacen.realtime
    await banco.llega(ultimo + PLAZO_MS, ultimo, 5)
    await banco.vuelca(ultimo + PLAZO_MS)
    assert (await banco.fila(w))[:2] == (2, 105.0)
    assert clave in banco.almacen.realtime
    await banco.vuelca(ultimo + PLAZO_MS + 1)
    assert clave not in banco.almacen.realtime


async def test_la_ventana_no_sale_antes_de_tres_segundos_de_cerrada(banco: Banco) -> None:
    w = _w0()
    await banco.llega((w + 1) * 1000, (w + 1) * 1000, 100)
    await banco.vuelca((w + 8) * 1000 - 1)
    assert await banco.fila(w) is None
    await banco.vuelca((w + 8) * 1000)
    assert (await banco.fila(w))[:2] == (1, 100.0)


# -------------------------------------------------------------------------------------------- repetida, ausente, vuelo
async def test_sin_cambios_no_se_vuelve_a_escribir(banco: Banco) -> None:
    w = _w0()
    await banco.vuelca((w + 9) * 1000)
    assert banco.conn.lotes == [] and await banco.fila(w) is None  # nada que escribir no es una fila a 0
    await banco.llega((w + 9) * 1000, (w + 1) * 1000, 100)
    for s in (9, 11, 13, 15):
        await banco.vuelca((w + s) * 1000)
    assert [len(filas) for _, filas in banco.conn.lotes] == [1, 1]  # la del venue y el intento de combinada, una vez
    assert await banco.fila(w, "combined") is None  # un venue ausente: no hay combinada, tampoco a medias


async def test_lo_que_llega_con_el_volcado_en_vuelo_queda_pendiente_y_entra_despues(banco: Banco) -> None:
    """Se confirma la revision ENVIADA: si se confirmara lo que hay al volver, los 11 USD no saldrian nunca."""
    w = _w0()
    await banco.llega((w + 1) * 1000, (w + 1) * 1000, 100)

    async def entra_otra() -> None:
        banco.conn.antes = None
        await banco.llega((w + 9) * 1000, (w + 2) * 1000, 11)

    banco.conn.antes = entra_otra
    await banco.vuelca((w + 9) * 1000)
    assert (await banco.fila(w))[:2] == (1, 100.0)
    await banco.vuelca((w + 11) * 1000)
    assert (await banco.fila(w))[:2] == (2, 111.0)


async def test_volcado_fallido_y_su_reintento(banco: Banco) -> None:
    """El primer volcado cae a mitad (la fila del venue ya mandada): se deshace entero y el siguiente lleva el total."""
    w = _w0()
    await banco.llega((w + 1) * 1000, (w + 1) * 1000, 100)

    async def cae() -> None:
        banco.conn.despues = None
        raise asyncpg.LockNotAvailableError("plantado")

    banco.conn.despues = cae
    await banco.vuelca((w + 9) * 1000)
    assert await banco.fila(w) is None
    await banco.llega((w + 10) * 1000, (w + 2) * 1000, 11)
    # la base tarda mas que el plazo: la ventana sin confirmar NO se suelta aunque ya no admita nada
    await banco.vuelca((w + 60) * 1000)
    assert (await banco.fila(w))[:2] == (2, 111.0)
    assert banco.almacen.realtime == {}


async def test_confirmada_en_la_base_pero_no_en_memoria_se_repite_sin_dano(banco: Banco) -> None:
    """El COMMIT entra y la conexion se rompe al soltarla: el reintento manda la misma revision."""
    w = _w0()
    await banco.llega((w + 1) * 1000, (w + 1) * 1000, 100)

    def rompe() -> None:
        banco.pool.al_soltar = None
        raise OSError("plantado")

    banco.pool.al_soltar = rompe
    await banco.vuelca((w + 9) * 1000)
    primera = await banco.fila(w)
    assert primera[:2] == (1, 100.0)
    await banco.vuelca((w + 11) * 1000)
    assert await banco.fila(w) == primera


# --------------------------------------------------------------------------------------------------------- reinicio
async def test_reinicio_el_trozo_del_proceso_nuevo_no_pisa_la_fila(banco: Banco) -> None:
    w = _w0()
    for s, usd in ((1, 100), (2, 50), (3, 25)):
        await banco.llega((w + s) * 1000, (w + s) * 1000, usd)
        await banco.llega((w + s) * 1000, (w + s) * 1000, usd, venue="bybit")
    await banco.vuelca((w + 9) * 1000)
    antes = await banco.fila(w), await banco.fila(w, "bybit"), await banco.fila(w, "combined")
    assert antes[0][:2] == (3, 175.0) and antes[2][:2] == (6, 350.0)
    banco.arranca((w + 11) * 1000)
    # mas USD y menos operaciones; y al reves en el otro venue: ninguna de las dos es «mayor»
    await banco.llega((w + 12) * 1000, (w + 4) * 1000, 9_000)
    for _ in range(4):
        await banco.llega((w + 12) * 1000, (w + 4) * 1000, 1, venue="bybit")
    await banco.vuelca((w + 13) * 1000)
    assert (await banco.fila(w), await banco.fila(w, "bybit"), await banco.fila(w, "combined")) == antes


@pytest.mark.parametrize("compra", [True, False])
async def test_reinicio_ventana_de_una_operacion_el_empate_no_la_cambia(banco: Banco, compra: bool) -> None:
    """Una operacion guardada y una rezagada de otro proceso, mayor en USD: se queda la que ya estaba."""
    w = _w0()
    await banco.llega((w + 1) * 1000, (w + 1) * 1000, 100, compra=compra)
    await banco.vuelca((w + 9) * 1000)
    antes = await banco.fila(w)
    banco.arranca((w + 11) * 1000)
    await banco.llega((w + 12) * 1000, (w + 4) * 1000, 900, compra=compra)
    await banco.vuelca((w + 13) * 1000)
    assert await banco.fila(w) == antes
    # y con dos operaciones pero menos volumen en ese lado, tampoco
    banco.arranca((w + 14) * 1000)
    for _ in range(2):
        await banco.llega((w + 15) * 1000, (w + 4) * 1000, 40, compra=compra)
    await banco.vuelca((w + 16) * 1000)
    assert await banco.fila(w) == antes


async def test_reinicio_a_mitad_de_ventana_escribe_lo_oido_y_lo_completa(banco: Banco) -> None:
    """La ventana que estaba abierta no la escribio nadie: el proceso nuevo guarda lo que oyo desde que arranco."""
    w = _w0()
    await banco.llega((w + 1) * 1000, (w + 1) * 1000, 100)
    banco.arranca((w + 2) * 1000)
    await banco.llega((w + 3) * 1000, (w + 3) * 1000, 30)
    await banco.vuelca((w + 9) * 1000)
    assert (await banco.fila(w))[:2] == (1, 30.0)
    await banco.llega((w + 12) * 1000, (w + 4) * 1000, 5)
    await banco.vuelca((w + 13) * 1000)
    assert (await banco.fila(w))[:2] == (2, 35.0)
    # quien dice que falta un trozo es el minuto: 58 s oidos, no 60 (las tablas de 5 s no tienen esa columna)
    await banco.vuelca_minutos((w + 60 + 126) * 1000)
    assert await banco.minuto(w) == (2, 35.0, 58)


async def test_reinicio_un_minuto_drenado_no_lo_encoge_una_rezagada(banco: Banco) -> None:
    """El drenaje escribe el minuto cerrado; al proceso nuevo le llega una operacion de ese minuto, que no escucho."""
    m = _w0()
    for s in range(0, 60, 10):
        await banco.llega((m + s) * 1000, (m + s) * 1000, 100)
    banco.ms = (m + 62) * 1000
    assert await banco.c.drenaje(banco.pool, fin=m + 62.0) == 1
    assert await banco.minuto(m) == (6, 600.0, 60)
    banco.arranca((m + 70) * 1000)
    await banco.llega((m + 71) * 1000, (m + 59) * 1000, 5_000)
    await banco.vuelca_minutos((m + 60 + 126) * 1000)
    assert await banco.minuto(m) == (6, 600.0, 60)


@pytest.mark.parametrize(("segundos", "queda"), [(60, (1, 100.0, 60)), (1, (1, 100.0, 1)), (0, (1, 900.0, 0))])
async def test_reinicio_con_las_mismas_operaciones_decide_covered_seconds(banco: Banco, segundos: int, queda: tuple) -> None:
    """Un minuto de UNA operacion: el trozo empata en numero y gana en USD. Decide quien lo escucho (borde: 1 s y 0 s)."""
    m = _w0()
    banco.arranca((m + 60 - segundos) * 1000)
    await banco.llega((m + 60) * 1000 - 1, (m + 60) * 1000 - 1, 100)
    banco.ms = (m + 62) * 1000
    assert await banco.c.drenaje(banco.pool, fin=m + 62.0) == 1
    assert await banco.minuto(m) == (1, 100.0, segundos)
    banco.arranca((m + 70) * 1000)
    await banco.llega((m + 71) * 1000, (m + 59) * 1000, 900)
    await banco.vuelca_minutos((m + 60 + 126) * 1000)
    assert await banco.minuto(m) == queda


async def test_reinicio_sin_fila_previa_el_minuto_dice_cero_segundos(banco: Banco) -> None:
    """Si el proceso anterior murio sin drenar, lo rezagado se guarda y covered_seconds=0 dice que no se escucho."""
    m = _w0()
    banco.arranca((m + 70) * 1000)
    await banco.llega((m + 71) * 1000, (m + 59) * 1000, 5)
    await banco.vuelca_minutos((m + 60 + 126) * 1000)
    assert await banco.minuto(m) == (1, 5.0, 0)


async def test_reinicio_dos_procesos_que_no_escucharon_el_minuto(banco: Banco) -> None:
    """Los dos dicen 0 segundos: manda el numero de operaciones, aunque el segundo trozo traiga mas USD."""
    m = _w0()
    banco.arranca((m + 70) * 1000)
    for _ in range(3):
        await banco.llega((m + 71) * 1000, (m + 59) * 1000, 10)
    banco.ms = (m + 72) * 1000
    assert await banco.c.drenaje(banco.pool, fin=m + 72.0) == 1
    assert await banco.minuto(m) == (3, 30.0, 0)
    banco.arranca((m + 80) * 1000)
    await banco.llega((m + 81) * 1000, (m + 59) * 1000, 900)
    await banco.vuelca_minutos((m + 60 + 126) * 1000)
    assert await banco.minuto(m) == (3, 30.0, 0)


async def test_una_fila_de_antes_de_l30_solo_cambia_por_otra_mayor(banco: Banco) -> None:
    """Las filas viejas se quedan como estan: solo las cambia el total, nunca un trozo."""
    w = _w0()
    grandes = "large_buy_usd,large_sell_usd" if banco.c.nombre == "futuros" else "inst_buy_usd,inst_sell_usd"
    await banco.conn.execute(
        f"INSERT INTO {banco.c.tabla}(ts,symbol,exchange,venue_count,buy_vol_usd,sell_vol_usd,{grandes},"
        "trade_count,last_px,last_event_ms) VALUES($1,$2,'binance',1,40,0,0,0,2,100,1)",
        datetime.fromtimestamp(w, UTC), banco.c.simbolo,
    )
    await banco.llega((w + 9) * 1000, (w + 1) * 1000, 100)
    await banco.vuelca((w + 9) * 1000)
    assert (await banco.fila(w))[:2] == (2, 40.0)
    for _ in range(2):
        await banco.llega((w + 10) * 1000, (w + 2) * 1000, 100)
    await banco.vuelca((w + 11) * 1000)
    assert (await banco.fila(w))[:2] == (3, 300.0)
