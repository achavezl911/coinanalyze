"""L32-P · el volcado del order-flow ante una respuesta de COMMIT que se pierde.

La base confirmo el cierre de un minuto (y su hueco) pero la respuesta no llego: el volcado lo repite entero.
Declarar otra vez el mismo hueco tiene que encontrarlo y seguir: ni otra fila, ni un volcado que ya no vuelve a pasar.
Con la clase de verdad (Almacen, vuelca) y Postgres de verdad: el COMMIT se hace y es su respuesta la que se pierde.
"""

from __future__ import annotations

import os
import random
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from decimal import Decimal as D

import asyncpg
import pytest
from fixtures.data_gap_sql_5c3a4305 import HUECO_ORDERFLOW_SQL as HUECO_DE_ANTES
from test_l32_revision_minuto import V, _Pool, esquema  # noqa: F401 -- la fixture

from app import orderflow as of
from app.datos import data_gap as DG


@pytest.fixture(autouse=True)
def _instante_de_la_prueba() -> None:
    """Al empezar cada prueba y no al importar: entre las dos cosas pueden pasar las 00:00Z (tests/test_reloj_al_importar.py)."""
    global INICIO
    INICIO = int(datetime.now(UTC).timestamp()) // 60 * 60 - 1200


FOTO = {
    "huecos": "SELECT exchange, symbol, evidence_type, start_ts, end_ts, status FROM data_gap WHERE feed='orderflow' "
              "ORDER BY 1, 2, 3, 4, 5",
    "cobertura": "SELECT ts, venue, symbol, segundos, operaciones, tardias, reconexiones, definitivo "
                 "FROM orderflow_cobertura ORDER BY 1, 2, 3",
    "celdas": "SELECT * FROM orderflow_celda ORDER BY ts, venue, symbol, nivel",
    "cinta": "SELECT * FROM orderflow_cinta ORDER BY ts, venue, symbol, id",
    "grandes": "SELECT * FROM orderflow_grande ORDER BY ts, venue, symbol, id",
}
TABLAS = "data_gap, orderflow_cobertura, orderflow_celda, orderflow_cinta, orderflow_grande"


class _SinRespuesta(asyncpg.Connection):
    """El COMMIT numero `desde` y los `veces - 1` siguientes llegan a la base y se cumplen; su respuesta no vuelve."""

    commits, desde, veces = 0, 0, 0

    async def execute(self, query, *args, **kw):
        r = await super().execute(query, *args, **kw)
        if query == "COMMIT;":
            c = type(self)
            c.commits += 1
            if c.desde <= c.commits < c.desde + c.veces:
                self.terminate()
                raise asyncpg.ConnectionDoesNotExistError("connection was closed in the middle of operation")
        return r


class _PoolSinRespuesta(_Pool):
    """La misma conexion mientras viva; tras una respuesta perdida, otra."""

    c = None

    @asynccontextmanager
    async def acquire(self):
        if self.c is None or self.c.is_closed():
            self.c = await asyncpg.connect(
                os.environ["TEST_DATABASE_URL"], connection_class=_SinRespuesta,
                server_settings={"search_path": f'"{self.esquema}", public', "timezone": "UTC",
                                 "synchronous_commit": "off"})
        yield self.c


async def _foto(c) -> dict[str, list]:
    return {n: [tuple(f) for f in await c.fetch(q)] for n, q in FOTO.items()}


def _op(activo: str, segundo: float) -> of.Op:
    return of.Op(activo, int((INICIO + segundo) * 1000), D(100), D(1), D(100), True, f"{activo}-{segundo}")


async def _vida(pool, desde: int = 0, veces: int = 0) -> int:
    """Ocho minutos de binance_spot (los otros ocho mercados, sin conectar): el primer cierre junta dos minutos, los demas
    van de uno en uno, la conexion se corta en el minuto 4 y hay una tardia y una fuera de plazo. Cada volcado se repite,
    como hace el escritor, hasta que la base contesta. Devuelve cuantos COMMIT hubo."""
    _SinRespuesta.commits, _SinRespuesta.desde, _SinRespuesta.veces = 0, desde, veces
    alm = of.Almacen({a: D(1) for a in of.ACTIVOS}, dict.fromkeys(of.ACTIVOS, D(100)), INICIO)
    alm.coberturas[V].abre(INICIO)
    llegan = sorted([(s, a, s) for a in of.ACTIVOS for s in range(5, 480, 20) if not 250 <= s < 290]
                    + [(125, "BTC", 61.5), (400, "ETH", 2.5)])    # hora de llegada, activo, hora de la operacion
    for ahora in (195, 200, 255, 315, 375, 435, 500):
        while llegan and llegan[0][0] <= ahora:
            llega, activo, segundo = llegan.pop(0)
            if llega > 290:
                alm.coberturas[V].abre(INICIO + 300)
            alm.anade(V, [_op(activo, segundo)], INICIO + llega)
        if ahora == 255:
            alm.cierra(V, INICIO + 250)
        for _intento in range(veces + 1):
            if await of.vuelca(pool, None, alm, INICIO + ahora, INICIO):
                break
        else:
            pytest.fail(f"el volcado de +{ahora} s no pasa: COMMIT {desde}, {veces} seguidos sin respuesta")
    return _SinRespuesta.commits


@pytest.mark.parametrize("un_grupo_por_minuto", [False, True])
@pytest.mark.parametrize("veces", [1, 3])
async def test_4_la_respuesta_perdida_de_cualquier_commit_acaba_como_sin_perderla(
        esquema, monkeypatch, veces, un_grupo_por_minuto):  # noqa: F811
    nombre, c = esquema
    if un_grupo_por_minuto:
        monkeypatch.setattr(of, "LOTE_FILAS", 27)
    pool = _PoolSinRespuesta(nombre)
    total = await _vida(pool)
    buena = await _foto(c)
    assert total >= 20 and all(buena.values())
    assert {f[:3] for f in buena["huecos"]} >= {(v, a, "disconnect") for v in of.MERCADOS for a in of.ACTIVOS}
    # L73-R (4): y ETH en el minuto 0, al que le llego una con el minuto ya cerrado
    assert len(buena["huecos"]) == 28 and [f[2:4] for f in buena["huecos"] if f[:2] == (V, "ETH")][0] == (D_, datetime.fromtimestamp(INICIO, UTC))
    dudas: list[tuple] = []
    for k in range(1, total + 1):
        await c.execute(f"TRUNCATE {TABLAS} RESTART IDENTITY")
        await _vida(pool, k, veces)
        foto = await _foto(c)
        # L73-R (3): si el COMMIT sin respuesta es el de un lote de cinta, quien lo mando no sabe que entro y declara sus minutos
        dudas += (suyas := [f for f in foto["huecos"] if f[2] == Q_])
        foto["huecos"] = [f for f in foto["huecos"] if f not in suyas]
        espera, cero = buena, datetime.fromtimestamp(INICIO, UTC)
        if any(f[1] == "ETH" and f[3] == cero for f in suyas):  # ese minuto ya tiene su hueco: la que llega tarde no abre otro
            espera = {**buena, "huecos": [f for f in buena["huecos"] if f[:4] != (V, "ETH", D_, cero)],
                      "cobertura": [(*f[:3], 60, *f[4:]) if f[:3] == (cero, V, "ETH") else f for f in buena["cobertura"]]}
        assert foto == espera, f"COMMIT {k} de {total}"
    assert dudas and {f[0] for f in dudas} == {V}
    await pool.c.close()


# ----------------------------------------------------------------------------- 4: la sentencia que declara, sola
T = datetime(2026, 12, 1, 12, tzinfo=UTC)
MIN = timedelta(minutes=1)
D_, O_, Q_, U = "disconnect", "collector_outage", "queue_full", "unrecoverable"


async def _declara(c, a: float, b: float, evidencia: str = D_, activo: str = "BTC") -> None:
    await DG.declara_hueco(c, "orderflow", V, "spot", activo, evidencia, T + a * MIN, T + b * MIN, "m")


async def _filas(c, activo: str = "BTC") -> list[tuple]:
    return [((f[0] - T) / MIN, (f[1] - T) / MIN, f[2], f[3]) for f in await c.fetch(
        "SELECT start_ts, end_ts, evidence_type, status FROM data_gap WHERE symbol=$1 ORDER BY 1, 2, 3, 4", activo)]


@pytest.mark.parametrize(("declarados", "queda"), [
    pytest.param([(0, 1)], [(0, 1)], id="ausente: abre fila"),
    pytest.param([(0, 1), (1, 2)], [(0, 2)], id="contiguo: la alarga"),
    pytest.param([(0, 1), (0, 1)], [(0, 1)], id="repetido"),
    pytest.param([(0, 1), (1, 2), (1, 2)], [(0, 2)], id="repetido el que alargo"),
    pytest.param([(0, 1), (1, 2), (0, 1), (1, 2), (0, 1), (1, 2)], [(0, 2)], id="el grupo entero, tres veces"),
    pytest.param([(0, 1), (1, 2), (2, 3), (1, 2), (0, 1), (3, 4)], [(0, 4)], id="tarde y desordenado"),
    pytest.param([(0, 5), (0, 7)], [(0, 7)], id="el arranque repetido con mas parada"),
    pytest.param([(0, 1), (1, 5), (1, 7)], [(0, 7)], id="idem, el que alargo"),
    pytest.param([(0, 2), (3, 4)], [(0, 2), (3, 4)], id="borde: un minuto por medio, dos filas"),
    pytest.param([(3, 4), (0, 2), (2, 3)], [(0, 3), (3, 4)], id="borde: acaba donde empieza la otra"),
])
async def test_4_declarar_dos_veces_el_mismo_hueco(esquema, declarados, queda):  # noqa: F811
    _nombre, c = esquema
    for a, b in declarados:
        await _declara(c, a, b)
    assert await _filas(c) == [(*q, D_, U) for q in queda]


async def test_4_lo_que_no_es_el_mismo_hueco_abre_su_fila(esquema):  # noqa: F811
    """Otra evidencia, otro activo y una fila que ya se cerro (la herramienta repuso esos minutos) no lo tapan."""
    _nombre, c = esquema
    await _declara(c, 0, 5)
    await _declara(c, 1, 2, Q_)
    await _declara(c, 1, 2, activo="ETH")
    assert await _filas(c) == [(0, 5, D_, U), (1, 2, Q_, U)] and await _filas(c, "ETH") == [(1, 2, D_, U)]
    await c.execute("UPDATE data_gap SET status='recovered', recovered_at=now(), recovered_by='x' "
                    "WHERE evidence_type='disconnect'")
    await _declara(c, 1, 2)
    await _declara(c, 5, 6)
    assert await _filas(c) == [(0, 5, D_, "recovered"), (1, 2, D_, U), (1, 2, Q_, U), (5, 6, D_, U)]


async def test_4_con_las_filas_pisadas_que_dejo_la_version_anterior_sigue_una_sola(esquema):  # noqa: F811
    _nombre, c = esquema
    for a, b in ((0, 6), (5, 6)):
        await c.execute(
            "INSERT INTO data_gap(feed,feed_class,exchange,market,symbol,granularity,start_ts,end_ts,evidence_type,"
            "detection_reason,detection_source,status,resolved_at) VALUES ('orderflow','event_stream',$1,'spot','BTC',"
            "'event',$2,$3,'disconnect','m','app.orderflow','unrecoverable',now())", V, T + a * MIN, T + b * MIN)
    await _declara(c, 6, 7)
    await _declara(c, 7, 8)
    assert await _filas(c) == [(0, 8, D_, U), (5, 6, D_, U)]


async def test_4_sin_repetir_nada_las_filas_son_las_de_antes(esquema):  # noqa: F811
    """Diferencial: 300 minutos al azar en orden (como los declara el servicio), con la sentencia de antes y la de ahora."""
    _nombre, c = esquema
    azar = random.Random(53)
    huecos = [(m, azar.choice((D_, O_, Q_))) for m in range(300) if azar.random() < .6]
    for m, ev in huecos:
        await c.execute(HUECO_DE_ANTES, V, "spot", "BTC", ev, T + m * MIN, T + (m + 1) * MIN, "m")
        await _declara(c, m, m + 1, ev, "ETH")
    assert await _filas(c) == await _filas(c, "ETH") and len(await _filas(c)) > 50
