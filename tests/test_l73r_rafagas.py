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
