"""OF-1 ROBUSTO: el colector de order-flow no se queda colgado ni muere por memoria en un pico, y si deja de escribir
se va. Lo que paso en 140 el 2026-12-04 (journal del operador, hora CST): 1006 en todos los venues de 17:07 a 17:12, OOM
con MemoryMax=256M a las 17:12:53, flush de cinta=300000 que cae por «another operation is in progress» (17:17:20) y por
statement_timeout (17:19:06) -vuelca() lo metia TODO en UNA transaccion y, al fallar, lo reencolaba: la siguiente era
mayor-, y «Pool.close() is taking over 60 seconds» a las 17:20:38: 16 h 30 min callado con la unidad «running».
Dobles de asyncpg: sin red, sin base y sin datos del dueno.
"""

from __future__ import annotations

import asyncio
import time
from decimal import Decimal
from types import FunctionType, SimpleNamespace

import asyncpg
import pytest

from app import orderflow as of

T0 = 1_800_000_000 // 60 * 60
PASOS = {"BTC": Decimal("10"), "ETH": Decimal("1"), "SOL": Decimal("0.1")}
NADA_GRANDE = {a: Decimal("1e12") for a in of.ACTIVOS}
P, B = Decimal("90000.5"), Decimal("0.01")
APAGADO = ("APAGA_TAREAS_S", "APAGA_VUELCA_S", "APAGA_POOL_S", "APAGA_CERROJO_S")


class _Base:
    """La base de mentira. Aplica al COMMIT; cancela, como el statement_timeout de 140, toda sentencia de mas de `tope`
    filas; `rechaza` lo cancela todo. `falla(n)` cancela la sentencia n; `ambiguo(n)` aplica el commit n y corta la
    conexion (el cliente no sabe si entro); `interna(n)` lanza en la sentencia n el InternalClientError de 17:17:20."""

    def __init__(self, tope: int = 2500, rechaza: bool = False) -> None:
        self.tope, self.rechaza = tope, rechaza
        self.falla = self.ambiguo = self.interna = lambda n: False
        self.cinta: list[str] = []
        self.grandes: set = set()
        self.cobertura: dict = {}
        self.celdas: dict = {}
        self.huecos: set = set()
        self.max_filas = self.sentencias = self.commits = 0

    def aplica(self, sql: str, filas: list) -> None:
        if "INSERT INTO orderflow_cinta" in sql:
            self.cinta.extend(f[0].split("\x1f", 7)[7] for f in filas)  # L73: cada fila de cinta viaja en un texto
        elif "INSERT INTO orderflow_grande" in sql:
            self.grandes.update((f[1], f[2], f[7]) for f in filas)
        elif "DELETE FROM orderflow_celda WHERE" in sql:
            for activo, ts, venue in filas:
                self.celdas.pop((activo, ts, venue), None)
        elif "INSERT INTO orderflow_celda(" in sql:
            for f in filas:
                self.celdas[(f[2], f[0], f[1])] = self.celdas.get((f[2], f[0], f[1]), 0) + 1
        elif "INSERT INTO orderflow_cobertura" in sql:
            for f in filas:
                self.cobertura[(f[2], f[0], f[1])] = (f[3], f[4], f[7])
        elif "data_gap" in sql:
            for f in filas:
                self.huecos.add((f[0], f[2], f[4], f[3]))


class _Tx:
    def __init__(self, conn: _Conn) -> None:
        self.conn = conn

    async def __aenter__(self):
        self.conn.buf = []
        return self

    async def __aexit__(self, tipo, exc, tb):
        buf, self.conn.buf = self.conn.buf, None
        if tipo is not None or self.conn.terminada:
            return False
        b = self.conn.base
        b.commits += 1
        for aplica in buf:
            aplica()
        if b.ambiguo(b.commits):
            self.conn.terminada = True
            raise asyncpg.ConnectionDoesNotExistError("connection was closed in the middle of operation")
        return False


class _Conn:
    def __init__(self, base: _Base) -> None:
        self.base, self.buf, self.terminada = base, None, False

    def transaction(self):
        return _Tx(self)

    def is_in_transaction(self) -> bool:
        return self.buf is not None

    def is_closed(self) -> bool:
        return self.terminada

    def terminate(self) -> None:
        self.terminada = True

    async def close(self) -> None:
        self.terminada = True

    async def _sentencia(self, sql: str, filas: list) -> None:
        b = self.base
        if self.terminada:
            raise asyncpg.InterfaceError("connection is closed")
        b.sentencias += 1
        await asyncio.sleep(0)
        if b.interna(b.sentencias):
            raise asyncpg.InternalClientError("cannot switch to state 12; another operation (2) is in progress")
        if b.rechaza or b.falla(b.sentencias) or len(filas) > b.tope:
            raise asyncpg.QueryCanceledError("canceling statement due to statement timeout")
        b.max_filas = max(b.max_filas, len(filas))
        if self.buf is None:
            b.aplica(sql, filas)
        else:
            self.buf.append(lambda: b.aplica(sql, filas))

    async def execute(self, sql: str, *args):
        filas = list(zip(*args, strict=True)) if args and isinstance(args[0], list) else [args]
        await self._sentencia(sql, filas)

    async def executemany(self, sql: str, filas):
        await self._sentencia(sql, list(filas))

    async def fetchval(self, sql: str, *args):
        await self._sentencia(sql, [args])
        return 1

    async def fetch(self, sql: str, *args):
        return [{"symbol": a, "paso": str(p)} for a, p in PASOS.items()] if "orderflow_paso" in sql else []


class _Adquiere:
    def __init__(self, pool: _Pool) -> None:
        self.pool = pool

    async def __aenter__(self):
        if not self.pool.conns or self.pool.conns[-1].terminada:
            self.pool.conns.append(_Conn(self.pool.base))
        return self.pool.conns[-1]

    async def __aexit__(self, *_):
        return False


class _Pool:
    def __init__(self, base: _Base, cuelga: bool = False) -> None:
        self.base, self.cuelga, self.conns, self.terminado = base, cuelga, [], False

    def acquire(self, timeout=None):
        return _Adquiere(self)

    async def close(self) -> None:
        if self.cuelga:  # el Pool.close() de 17:20:38: espera a una conexion que nunca vuelve
            await asyncio.Event().wait()

    def terminate(self) -> None:
        self.terminado = True


class _Own:
    service, shard_index, shard_count, generation = "orderflow", 0, 1, 1  # _Conn.fetchval da 1: la generacion es suya

    def __init__(self, base: _Base, cuelga: bool = False) -> None:
        self.connection, self.cuelga = _Conn(base), cuelga

    async def close(self) -> None:
        if self.cuelga:
            await asyncio.Event().wait()


def _op(ts: float, ident: str, activo: str = "BTC", precio: Decimal = P) -> of.Op:
    return of.Op(activo, int(ts * 1000), precio, B, precio * B, True, ident)


def _minutos(alm: of.Almacen) -> set[int]:
    return {k[2] for k in alm.minutos}


async def test_a_un_atasco_de_300000_filas_se_vacia_por_bloques_acotados_sin_perder_ni_duplicar():
    """Cinta 300000 y ~160 (venue, activo, minuto) pendientes, como a las 17:17:20. La base cancela toda sentencia de
    mas de 2500 filas, cancela algunas sueltas y en otras corta la conexion DESPUES de aplicar el commit."""
    alm = of.Almacen(PASOS, NADA_GRANDE, T0)
    for c in alm.coberturas.values():
        c.abre(T0)
    for k in range(6):
        m = T0 + 60 * k
        for venue in of.MERCADOS:
            alm.anade(venue, [_op(m + 1 + i, f"{venue}-{m}-{a}-{i}", a, PASOS[a] * (100 + i)) for a in of.ACTIVOS
                              for i in range(2)], m + 30)
    assert len(alm.minutos) >= 160
    alm.cinta.extend((of._ts(T0), "binance_usdm", "BTC", P, B, P * B, True, f"c{i}") for i in range(300_000))
    total = len(alm.cinta)
    base = _Base(tope=2500)
    base.falla = lambda n: n in {3, 60, 61, 140}
    base.ambiguo = lambda n: n in {2, 30, 31, 90}
    pool = _Pool(base)
    ahora, quieto = T0 + 6 * 60 + of.REESCRIBE_S + 61, 0
    for i in range(1000):
        antes = (len(alm.cinta), len(alm.minutos), alm.proximo_final)
        await of.vuelca(pool, None, alm, ahora + i, T0)
        if not alm.cinta and not alm.minutos:
            break
        quieto = quieto + 1 if (len(alm.cinta), len(alm.minutos), alm.proximo_final) == antes else 0
        if quieto >= 5:
            break
    assert len(alm.cinta) == 0, f"la cola no se vacia: quedan {len(alm.cinta)} filas de cinta"
    assert not alm.minutos, f"quedan {len(alm.minutos)} minutos sin cerrar"
    assert len(base.cinta) == total and len(set(base.cinta)) == total, "filas perdidas o duplicadas al reintentar"
    assert base.max_filas <= 2500
    for k in range(6):
        for venue in of.MERCADOS:
            for a in of.ACTIVOS:
                assert base.cobertura[(a, of._ts(T0 + 60 * k), venue)][2] is True


async def test_b_con_la_base_caida_la_memoria_tiene_tope_y_lo_perdido_se_cuenta_y_se_declara():
    """30 minutos con la base rechazandolo todo, 9000 operaciones por minuto (todas grandes): ni la cinta, ni las grandes,
    ni los minutos pasan su tope; lo que no cabe se cuenta y, al volver la base, sale como cobertura incompleta y data_gap
    queue_full."""
    alm = of.Almacen(PASOS, {a: Decimal("1") for a in of.ACTIVOS}, T0)
    alm.coberturas["binance_usdm"].abre(T0)
    base = _Base(rechaza=True)
    pool = _Pool(base)
    n, ahora = 0, T0
    for paso in range(30 * 6 + 1):
        ahora = T0 + 10 * paso + 10
        alm.anade("binance_usdm", [_op(ahora - 10 + j / 150, f"o{n + j}") for j in range(1500)], ahora)
        n += 1500
        await of.vuelca(pool, None, alm, ahora, T0)
        assert len(alm.cinta) <= of.CINTA_TOPE <= 200_000  # L73: la fila ocupa 133 B y no 517; en memoria, lo de antes
        assert len(alm.grandes) <= getattr(of, "GRANDES_TOPE", 0) <= 10_000
        assert len(_minutos(alm)) <= getattr(of, "MINUTOS_TOPE", 0) <= 6
    assert alm.perdidas_cinta > 0 and alm.perdidas_grandes > 0 and alm.perdidos_minutos > 0
    base.rechaza = False
    for paso in range(1, 40):
        alm.anade("binance_usdm", [_op(ahora + 10 * paso - 10 + j / 15, f"r{paso}-{j}") for j in range(150)],
                  ahora + 10 * paso)
        await of.vuelca(pool, None, alm, ahora + 10 * paso, T0)
    tirado = of._ts(T0 + 60)  # de los primeros en salir de la memoria
    assert base.cobertura[("BTC", tirado, "binance_usdm")][0] < 60
    assert ("binance_usdm", "BTC", tirado, "queue_full") in base.huecos
    sano = of._ts(int(ahora) // 60 * 60 + 120)  # entero despues de volver la base
    assert base.cobertura[("BTC", sano, "binance_usdm")][0] == 60
    assert not any(h[2] == sano for h in base.huecos if h[0] == "binance_usdm" and h[1] == "BTC")


def _run_con_dobles(monkeypatch, pool: _Pool, own: _Own, **tareas) -> list[int]:
    monkeypatch.setattr(of, "get_settings", lambda: SimpleNamespace(LOG_LEVEL="INFO", ORDERFLOW_CELL_HOUR_RETENTION_DAYS=400))
    monkeypatch.setattr(of, "configure_logging", lambda *_a, **_k: None)
    monkeypatch.setattr(of, "carga_config", lambda: {"grandes_usd": NADA_GRANDE})

    async def lock(*_a, **_k):
        return own

    async def crea(*_a, **_k):
        return pool

    async def cero(*_a, **_k):
        return 0

    async def duerme(*_a, **_k):
        await asyncio.sleep(3600)

    monkeypatch.setattr(of, "acquire_service_lock", lock)
    monkeypatch.setattr(of, "create_pool", crea)
    monkeypatch.setattr(of, "declara_parada_anterior", cero)
    for nombre in ("monitor_service_lock", "poda", "escucha", "latido", "escritor"):
        monkeypatch.setattr(of, nombre, tareas.get(nombre, duerme))
    salidas: list[int] = []
    monkeypatch.setattr(of, "_salir", salidas.append, raising=False)  # nunca un os._exit dentro de pytest
    return salidas


async def test_c_un_pool_close_que_no_acaba_no_cuelga_el_apagado_y_un_fallo_sale_distinto_de_cero(monkeypatch):
    reales = [getattr(of, n, 999) for n in APAGADO]

    async def latido_cae(*_a, **_k):
        await asyncio.sleep(0.05)
        raise RuntimeError("latido roto a proposito")

    base = _Base()
    pool, own = _Pool(base, cuelga=True), _Own(base, cuelga=True)
    salidas = _run_con_dobles(monkeypatch, pool, own, latido=latido_cae)
    for n in APAGADO:
        monkeypatch.setattr(of, n, 0.3, raising=False)
    # Lo acotado, por el hecho y no por el reloj de pared (con la CPU llena no hay margen que valga): cada paso del
    # apagado espera como mucho SU presupuesto, y el pool y el cerrojo, que no acaban, se abandonan. Se miran TODAS las
    # llamadas de _acota a wait_for (exactamente una por paso, con el plazo que recibe) y lo que dura cada paso, con un
    # margen de 10x: una gracia o un reintento tras el corte caen. Y, como en main, el apagado entero en menos de 5 s:
    # una espera escondida bajo el margen de cada paso tambien cae.
    acotar, acotados, usados, duran, paso, wait_for = of._acota, {}, {}, {}, [], asyncio.wait_for
    real = FunctionType(wait_for.__code__, wait_for.__globals__, wait_for.__name__)

    async def apunta(aw, segundos, que):
        paso.append(que)
        usados[que], t0 = [], time.monotonic()
        try:
            acotados[que] = (segundos, await acotar(aw, segundos, que))
        finally:
            duran[que] = time.monotonic() - t0
            paso.pop()
        return acotados[que][1]

    def espia(aw, timeout):
        if paso:
            usados[paso[-1]].append(timeout)
        return real(aw, timeout)

    async def puente(fut, timeout, _espia=None):
        return await _espia(fut, timeout)

    monkeypatch.setattr(of, "_acota", apunta)
    # Se espia el OBJETO wait_for (su codigo), no el nombre: un alias tomado al importar tambien pasa por el espia.
    monkeypatch.setattr(wait_for, "__defaults__", (espia,))
    monkeypatch.setattr(wait_for, "__code__", puente.__code__)
    t = time.monotonic()
    with pytest.raises(RuntimeError, match="latido roto"):  # se propaga: asyncio.run sale con 1, no con 0
        await real(of.run(), 30)  # la red, por si algo no se acota: no pasa del TimeoutStopSec=30s
    assert time.monotonic() - t < 5, "el apagado entero pasa de los 5 s de main"
    presupuesto = dict.fromkeys(("tareas", "vuelca", "pool", "cerrojo"), 0.3)
    assert {q: s for q, (s, _) in acotados.items()} == presupuesto
    assert usados == {q: [s] for q, s in presupuesto.items()}, f"_acota no espera UNA vez con el plazo que recibe: {usados}"
    assert all(duran[q] < 10 * s for q, s in presupuesto.items()), f"un paso del apagado pasa de 10x su plazo: {duran}"
    assert acotados["pool"][1] is False and acotados["cerrojo"][1] is False, acotados
    assert pool.terminado and own.connection.terminada
    assert salidas == []
    assert sum(reales) <= 30, f"el presupuesto de apagado {reales} no cabe en el TimeoutStopSec=30s de la unidad"


async def test_d_sin_escribir_vivo_s_el_proceso_sale_distinto_de_cero(monkeypatch):
    base = _Base(rechaza=True)
    salidas = _run_con_dobles(monkeypatch, _Pool(base), _Own(base), escritor=of.escritor)
    monkeypatch.setattr(of, "VIVO_S", 0.5, raising=False)
    monkeypatch.setattr(of, "VIGILA_CADA_S", 0.05, raising=False)
    tarea = asyncio.create_task(of.run())
    for _ in range(60):
        await asyncio.sleep(0.1)
        if salidas:
            break
    tarea.cancel()
    await asyncio.gather(tarea, return_exceptions=True)
    assert salidas and salidas[0] != 0, "el escritor no escribe y nadie para el proceso"


async def test_e_una_conexion_que_fallo_a_medias_no_se_reutiliza():
    """«cannot switch to state 12; another operation (2) is in progress» (17:17:20): asyncpg abandona una operacion por
    un error y la conexion se reutiliza antes de que el servidor cierre la anterior. No se reproduce con dobles (es la
    maquina de estados en Cython contra un servidor de verdad: asyncpg/protocol/coreproto.pyx:868-871); lo que si se
    prueba es lo que lo arregla: la conexion de una escritura que fallo se termina y la siguiente es otra."""
    alm = of.Almacen(PASOS, NADA_GRANDE, T0)
    alm.cinta.extend((of._ts(T0), "binance_usdm", "BTC", P, B, P * B, True, f"c{i}") for i in range(10))
    base = _Base()
    base.interna = lambda n: n == 1
    pool = _Pool(base)
    await of.vuelca(pool, None, alm, T0 + 5, T0)
    assert pool.conns[0].terminada, "la conexion con la operacion a medias vuelve al pool"
    await of.vuelca(pool, None, alm, T0 + 6, T0)
    assert len(pool.conns) == 2 and len(base.cinta) == 10
