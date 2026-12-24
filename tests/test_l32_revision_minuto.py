"""L32 (Z2-09) · un minuto se da por escrito con la revision que se MANDO, no con la que hay al volver del COMMIT.

El volcado copia el minuto, escribe y confirma; mientras espera a la base siguen entrando operaciones. Lo que entra
despues de la copia tiene que acabar en la celda definitiva, con su cobertura, y una escritura que falla no marca nada.
Contra Postgres de verdad: lo que se comprueba es lo que queda guardado.
"""

from __future__ import annotations

import os
import uuid
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from decimal import Decimal as D
from pathlib import Path

import asyncpg
import pytest

from app import orderflow as of

ROOT = Path(__file__).resolve().parents[1]
V = "binance_spot"


@pytest.fixture
async def esquema():
    dsn = os.environ.get("TEST_DATABASE_URL")
    if not dsn:
        pytest.skip("TEST_DATABASE_URL is not configured")
    nombre = f"l32_{uuid.uuid4().hex}"
    c = await asyncpg.connect(dsn)
    await c.execute(f'CREATE SCHEMA "{nombre}"')
    await c.execute(f'SET search_path TO "{nombre}", public')
    await c.execute("SET TIME ZONE 'UTC'")
    await c.execute((ROOT / "sql/schema.sql").read_text(encoding="utf-8"))
    # Una fila aqui, dentro de una transaccion, hace que falle el COMMIT y no la sentencia.
    await c.execute("CREATE TABLE padre(id int PRIMARY KEY); "
                    "CREATE TABLE falla(id int REFERENCES padre(id) DEFERRABLE INITIALLY DEFERRED)")
    try:
        yield nombre, c
    finally:
        await c.execute("SET search_path TO public")
        await c.execute(f'DROP SCHEMA IF EXISTS "{nombre}" CASCADE')
        await c.close()


class _Pool:
    """Una conexion nueva por acquire (vuelca TERMINA la que falla); `al_pedir` corre mientras se espera por ella."""

    def __init__(self, esquema: str) -> None:
        self.esquema, self.al_pedir = esquema, None

    @asynccontextmanager
    async def acquire(self):
        if self.al_pedir:
            self.al_pedir()
        c = await asyncpg.connect(os.environ["TEST_DATABASE_URL"],
                                  server_settings={"search_path": f'"{self.esquema}", public', "timezone": "UTC"})
        try:
            yield c
        finally:
            if not c.is_closed():
                await c.close()


class _Escena:
    def __init__(self, esquema, monkeypatch, minutos_atras: int = 3) -> None:
        nombre, self.c = esquema
        self.t = int(datetime.now(UTC).timestamp()) // 60 * 60 - 60 * minutos_atras
        self.alm = of.Almacen({"BTC": D(1), "ETH": D(1), "SOL": D(1)}, dict.fromkeys(of.ACTIVOS, D(10**9)), self.t)
        self.alm.coberturas[V].abre(self.t)
        self.pool = _Pool(nombre)
        self.mientras = None  # f(conn, minutos, final), con las sentencias ya hechas y el COMMIT sin hacer
        real = of.escribe_minutos

        async def intercalada(conn, alm, minutos, ahora, final, inicio):
            r = await real(conn, alm, minutos, ahora, final, inicio)
            if self.mientras:
                await self.mientras(conn, minutos, final)
            return r

        monkeypatch.setattr(of, "escribe_minutos", intercalada)

    def compra(self, segundo: float, llega: float, ident: str | None = None, activo: str = "BTC") -> None:
        """Una compra de 100 USD con hora t+segundo que se recibe en t+llega."""
        self.alm.anade(V, [of.Op(activo, int((self.t + segundo) * 1000), D(100), D(1), D(100), True,
                                 ident or f"{activo}-{segundo}")], self.t + llega)

    async def vuelca(self, segundo: float) -> bool:
        return await of.vuelca(self.pool, None, self.alm, self.t + segundo, self.t)

    async def cobertura(self, minuto: int = 0, activo: str = "BTC"):
        f = await self.c.fetchrow("SELECT segundos, operaciones, tardias, definitivo FROM orderflow_cobertura "
                                  "WHERE symbol=$1 AND venue=$2 AND ts=$3", activo, V, of._ts(self.t + 60 * minuto))
        return f and tuple(f)

    async def celda(self, minuto: int = 0, activo: str = "BTC"):
        return await self.c.fetchval("SELECT sum(compra_usd) FROM orderflow_celda WHERE symbol=$1 AND venue=$2 "
                                     "AND ts=$3", activo, V, of._ts(self.t + 60 * minuto))

    async def huecos(self) -> list[tuple]:
        return [tuple(r) for r in await self.c.fetch(
            "SELECT exchange, symbol, evidence_type, start_ts, end_ts FROM data_gap WHERE feed='orderflow' "
            "ORDER BY 1, 2, 3, 4")]


@pytest.mark.parametrize(("cuando", "en_la_primera", "tardias"), [
    ("antes", 2, 0), ("esperando la conexion", 2, 0), ("escribiendo", 1, 1), ("despues", 1, 1)])
async def test_una_operacion_antes_durante_o_despues_del_primer_volcado_acaba_en_la_celda(
        esquema, monkeypatch, cuando, en_la_primera, tardias):
    """«escribiendo» es Z2-09: en la base quedaban 100 USD de 200, para siempre."""
    e = _Escena(esquema, monkeypatch)
    e.compra(55, 55)
    if cuando == "antes":
        e.compra(59, 65)
    if cuando == "esperando la conexion":
        e.pool.al_pedir = lambda: e.compra(59, 70.05) if e.alm.minutos else None

    async def mientras(_conn, minutos, final):
        if cuando == "escribiendo" and not final and minutos == [e.t]:  # y no otra vez con t ya cerrado (L73-R: lo declara)
            e.compra(59, 70.1)

    e.mientras = mientras
    assert await e.vuelca(70)
    e.pool.al_pedir = None
    # la primera escritura, celdas y cobertura de la MISMA copia
    assert await e.cobertura() == (60, en_la_primera, 0, False)
    assert await e.celda() == 100 * en_la_primera
    if cuando == "despues":
        e.compra(59, 75)
    assert await e.vuelca(129) and (await e.cobertura())[3] is False  # el cierre es a los 70 s justos, no a los 69
    assert await e.vuelca(130)
    assert await e.cobertura() == (60, 2, tardias, True)
    assert await e.celda() == 200
    assert await e.c.fetchval("SELECT sum(usd) FROM orderflow_cinta") == 200
    assert not e.alm.minutos


async def test_un_minuto_que_nace_mientras_se_escribe_el_grupo_no_se_da_por_escrito(esquema, monkeypatch):
    """ETH no tenia ni una operacion al copiar: en la base solo esta su cobertura con 0."""
    e = _Escena(esquema, monkeypatch)
    e.compra(55, 55)

    async def mientras(_conn, _minutos, final):
        if not final:
            e.compra(58, 70.1, activo="ETH")

    e.mientras = mientras
    assert await e.vuelca(70)
    assert (await e.cobertura(activo="ETH"))[1] == 0 and await e.celda(activo="ETH") is None
    assert await e.vuelca(130)
    assert (await e.cobertura(activo="ETH"))[1] == 1 and await e.celda(activo="ETH") == 100
    assert await e.celda() == 100


async def test_una_repetida_mientras_se_escribe_no_cambia_el_minuto_ni_lo_reescribe(esquema, monkeypatch):
    e = _Escena(esquema, monkeypatch)
    e.compra(55, 55, "unica")

    async def mientras(_conn, minutos, _final):
        if minutos == [e.t]:  # con t ya cerrado no quedan sus ids: no se sabria que es repetida
            e.compra(55, 70.1, "unica")

    e.mientras = mientras
    assert await e.vuelca(70)
    fila = await e.c.fetchrow("SELECT xmin::text, ctid::text FROM orderflow_celda")
    assert e.alm.duplicadas == 1 and not e.alm.minutos[(V, "BTC", e.t)].sucio
    assert await e.vuelca(130)
    assert await e.cobertura() == (60, 1, 0, True)
    assert await e.c.fetchrow("SELECT xmin::text, ctid::text FROM orderflow_celda") == fila  # ni se toco


@pytest.mark.parametrize("cierre", [False, True])
async def test_un_commit_fallido_no_marca_nada_y_el_reintento_lleva_lo_que_entro_entretanto(
        esquema, monkeypatch, cierre):
    """Falla el COMMIT (clave ajena diferida), con las sentencias ya aceptadas y una operacion recibida entretanto."""
    e = _Escena(esquema, monkeypatch)
    e.compra(55, 55)
    if cierre:
        assert await e.vuelca(70)
    previo = await e.cobertura()

    async def mientras(conn, _minutos, _final):
        e.compra(59, 70.1)
        await conn.execute("INSERT INTO falla VALUES (1)")

    e.mientras = mientras
    mi = e.alm.minutos[(V, "BTC", e.t)]
    antes = mi.escrito, mi.segundos, e.alm.proximo_primera, e.alm.proximo_final
    assert await e.vuelca(130 if cierre else 70) is False
    assert (mi.escrito, mi.segundos, e.alm.proximo_primera, e.alm.proximo_final) == antes
    assert await e.cobertura() == previo and await e.celda() == (100 if cierre else None)
    assert mi.tardias == (1 if cierre else 0)  # tarde solo si su primera escritura ya estaba confirmada
    e.mientras = None
    if not cierre:
        assert await e.vuelca(71)
        assert await e.cobertura() == (60, 2, 0, False) and await e.celda() == 200
    assert await e.vuelca(131)
    assert await e.cobertura() == (60, 2, int(cierre), True) and await e.celda() == 200
    assert await e.c.fetchval("SELECT count(*) FROM orderflow_cinta") == 2


async def test_dos_minutos_a_la_vez_y_solo_cambia_uno_en_vuelo(esquema, monkeypatch):
    """Tras un atasco tocan juntos el cierre de t y la primera de t+1. Durante cada escritura entra una de t+1, y una
    de t que llega justo en el plazo (t+130) no entra: se cuenta y el minuto lo dice (L73-R: 59 s)."""
    e = _Escena(esquema, monkeypatch, 4)
    e.compra(55, 55)
    e.compra(100, 100)

    async def mientras(_conn, minutos, final):
        if final:
            assert minutos == [e.t]
            e.compra(110, 130.1)  # aun no se copio t+1: va en su primera escritura
            e.compra(59, 130.0)  # fuera de plazo por el borde exacto
        else:
            assert minutos == [e.t + 60]
            e.compra(115, 130.2)

    e.mientras = mientras
    assert await e.vuelca(130)
    e.mientras = None
    assert await e.cobertura(0) == (59, 1, 0, True) and await e.celda(0) == 100
    assert await e.cobertura(1) == (60, 2, 0, False) and await e.celda(1) == 200
    assert await e.c.fetchval("SELECT sum(fuera) FROM orderflow_cobertura") == 1
    assert await e.vuelca(190)
    assert await e.cobertura(1) == (60, 3, 1, True) and await e.celda(1) == 300
    assert await e.celda(0) == 100


@pytest.mark.parametrize("un_grupo_por_minuto", [False, True])
async def test_un_minuto_que_cambia_durante_su_cierre_se_cierra_otra_vez_entero(
        esquema, monkeypatch, un_grupo_por_minuto):
    """Solo pasa si el reloj de pared retrocede: la operacion se recibe con hora anterior a la del cierre. El minuto
    no sale de la memoria, los que le siguen esperan su turno y ningun hueco se declara dos veces."""
    monkeypatch.setattr(of, "SILENCIO_S", 10**6)  # los activos sin operaciones no cuentan aqui como mudos
    if un_grupo_por_minuto:
        monkeypatch.setattr(of, "LOTE_FILAS", 1)
    e = _Escena(esquema, monkeypatch, 6)
    for k in range(3):
        e.compra(60 * k + 30, 60 * k + 30)
    veces = []

    async def mientras(_conn, minutos, final):
        veces.append(final)
        if e.t + 60 in minutos and len([v for v in veces if v]) <= 2 and not e.alm.cerrados:
            e.compra(90, 189, "atrasada")

    e.mientras = mientras
    assert await e.vuelca(250)  # los tres minutos, a cerrar a la vez
    assert e.alm.proximo_final == e.t + 60 and (V, "BTC", e.t) not in e.alm.minutos
    assert (await e.cobertura(0))[3] is True
    assert await e.vuelca(251)
    assert not e.alm.minutos and not e.alm.cerrados and e.alm.proximo_final == e.t + 180
    assert [await e.celda(k) for k in range(3)] == [100, 200, 100]
    assert [(await e.cobertura(k))[1:] for k in range(3)] == [(1, 0, True), (2, 1, True), (1, 0, True)]
    # Un hueco por venue y activo sin conexion, de t a t+3: ni repetido ni solapado.
    huecos = await e.huecos()
    assert len(huecos) == (len(of.MERCADOS) - 1) * len(of.ACTIVOS)
    assert {(a, b) for *_, a, b in huecos} == {(of._ts(e.t), of._ts(e.t + 180))}


async def test_los_segundos_marcados_son_los_mandados(esquema, monkeypatch):
    """La conexion cae mientras se confirma la primera escritura y con hora de dentro del minuto (silencio del venue):
    en la base hay 60 s y el cierre lleva los que quedaron, con sus celdas."""
    e = _Escena(esquema, monkeypatch)
    e.compra(20, 20)

    async def mientras(_conn, _minutos, final):
        if not final:
            e.alm.cierra(V, e.t + 45)

    e.mientras = mientras
    assert await e.vuelca(70)
    assert await e.cobertura() == (60, 1, 0, False)
    assert e.alm.minutos[(V, "BTC", e.t)].segundos == 60
    assert await e.vuelca(130)
    assert await e.cobertura() == (45, 1, 0, True) and await e.celda() == 100


async def test_un_cierre_pendiente_de_repetir_que_ya_no_cabe_en_memoria_se_declara():
    """MINUTOS_TOPE con la base caida: lo que se tira se escribe con 0 s y SU hueco, tambien si estaba en `cerrados`."""
    alm = of.Almacen({"BTC": D(1)}, {"BTC": D(10**9)}, 0)
    for k in range(of.MINUTOS_TOPE + 1):
        alm.anade(V, [of.Op("BTC", 60_000 * k, D(100), D(1), D(100), True, str(k))], 60 * k)
    alm.cerrados = {0}
    alm.recorta()
    assert alm.perdidos == {0} and alm.cerrados == set()
