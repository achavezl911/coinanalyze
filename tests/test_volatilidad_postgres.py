"""T24-A · la pasada que escribe el pronóstico, sus dos tablas y GET /api/volatilidad, sobre sql/schema.sql y con el reloj
de la base plantado: la hora de lo escrito y el día pronosticado salen de él."""

from __future__ import annotations

import asyncio
import json
import math
import os
import uuid
from contextlib import asynccontextmanager
from datetime import date, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

import asyncpg
import pytest
from fastapi import HTTPException

from app import daily_agg
from app import volatilidad as v
from app import volatilidad_pasada as vp
from app.datos import volatilidad as datos
from app.db import sync_market_catalog
from app.rutas import volatilidad as ruta

SCHEMA_SQL = (Path(__file__).resolve().parents[1] / "sql/schema.sql").read_text(encoding="utf-8")
BTC, ETH, SOL = SIMBOLOS = ("BTCUSDT_PERP.A", "ETHUSDT_PERP.A", "SOLUSDT_PERP.A")
HOY = date(2026, 12, 22)
CERO = v.medianoche(HOY)
SEG, MIN, DIA, MICRO = timedelta(seconds=1), timedelta(minutes=1), timedelta(days=1), timedelta(microseconds=1)


class _Pool:
    def __init__(self, conn):
        self._conn = conn

    @asynccontextmanager
    async def acquire(self):
        yield self._conn

    async def close(self):
        pass


async def _conecta(esquema: str) -> asyncpg.Connection:
    c = await asyncpg.connect(os.environ["TEST_DATABASE_URL"], server_settings={"timezone": "UTC"})
    await c.execute(f'SET search_path TO "{esquema}", pg_catalog, public')
    return c


@pytest.fixture
async def base():
    if not os.environ.get("TEST_DATABASE_URL"):
        pytest.skip("TEST_DATABASE_URL is not configured")
    esquema = f"t24a_{uuid.uuid4().hex}"
    c = await asyncpg.connect(os.environ["TEST_DATABASE_URL"], server_settings={"timezone": "UTC"})
    await c.execute(f'CREATE SCHEMA "{esquema}"')
    await c.execute(f'SET search_path TO "{esquema}", public')
    await c.execute(SCHEMA_SQL)
    await sync_market_catalog(_Pool(c))
    await c.execute("CREATE TABLE reloj(t timestamptz); INSERT INTO reloj VALUES (now());"
                    "CREATE FUNCTION clock_timestamp() RETURNS timestamptz LANGUAGE sql AS 'SELECT t FROM reloj'")
    await c.execute(f'SET search_path TO "{esquema}", pg_catalog, public')
    c_esquema = SimpleNamespace(c=c, esquema=esquema)
    try:
        yield c_esquema
    finally:
        await c.execute("SET search_path TO public")
        await c.execute(f'DROP SCHEMA "{esquema}" CASCADE')
        await c.close()


async def velas(c, desde: datetime, hasta: datetime, simbolos=SIMBOLOS, factor: float = 1.0) -> None:
    """Velas de 5 min con apertura en [desde, hasta)."""
    await c.execute(
        """INSERT INTO ohlcv (ts, symbol, interval, open, high, low, close, volume, buy_volume, tx, btx)
           SELECT t, s, '5min', p, p, p, p, 10, 5, 1, 1
             FROM generate_series($1::timestamptz, $2::timestamptz - interval '5 minutes', interval '5 minutes') t,
                  unnest($3::text[]) WITH ORDINALITY AS u(s, n),
                  LATERAL (SELECT 100 * $4::float8 * exp(0.002 * n * sin(extract(epoch FROM t)::float8 / 300 * 1.7)) AS p) x
           ON CONFLICT (symbol, interval, ts) DO UPDATE SET open = EXCLUDED.open, high = EXCLUDED.high, low = EXCLUDED.low,
                 close = EXCLUDED.close""", desde, hasta, list(simbolos), factor)


async def quita(c, symbol: str, *aperturas: datetime) -> None:
    assert await c.execute("DELETE FROM ohlcv WHERE symbol=$1 AND interval='5min' AND ts = ANY($2::timestamptz[])",
                           symbol, list(aperturas)) == f"DELETE {len(aperturas)}"


async def a_las(c, cuando: datetime, simbolos=SIMBOLOS) -> bool:
    await c.execute("UPDATE reloj SET t=$1", cuando)
    return await vp.pasada(c, simbolos)


async def pronosticos(c) -> list[tuple]:
    return [tuple(f) for f in await c.fetch("SELECT * FROM volatilidad_pronostico ORDER BY symbol, dia, metodo, version")]


async def dias(c, symbol: str = BTC) -> dict[date, tuple[float, int]]:
    return {f["dia"]: (f["varianza"], f["retornos"]) for f in await c.fetch("SELECT * FROM volatilidad_dia WHERE symbol=$1", symbol)}


# ------------------------------------------------------------------------------------------------------------- la pasada
async def test_escribe_los_tres_metodos_con_lo_cerrado_y_dos_veces_no_hace_nada(base):
    c = base.c
    await velas(c, CERO - 40 * DIA - v.PASO, CERO + 3 * v.PASO)
    assert await a_las(c, CERO + 45 * SEG) is False
    filas = await c.fetch("SELECT * FROM volatilidad_pronostico")
    assert sorted((f["symbol"], f["metodo"]) for f in filas) == [(s, m) for s in SIMBOLOS for m in ("ayer", "ewma", "har")]
    assert {(f["dia"], f["tarde"], f["escrito"]) for f in filas} == {(HOY, False, CERO + 45 * SEG)}
    for s, activo in zip(SIMBOLOS, ("BTC", "ETH", "SOL"), strict=True):
        cierres = {f["ts"]: f["close"] for f in await c.fetch("SELECT ts, close FROM ohlcv WHERE symbol=$1", s)}
        # el primer día vivo de la serie: le falta el cierre anterior a su primera vela
        espera = {HOY - k * DIA: v.varianza_dia(cierres, HOY - k * DIA) for k in range(1, 41)}
        guardados = await dias(c, s)
        assert guardados.pop(HOY - 41 * DIA, None) is None and guardados == espera
        logs = [math.log(espera[HOY - k * DIA][0]) for k in range(40, 0, -1)]
        suyas = {f["metodo"]: f for f in filas if f["symbol"] == s}
        assert list(suyas["har"]["f"]) == v.camino(logs[-30:], v.coeficientes()["activos"][activo]["w"], v.ESTUDIO)
        assert list(suyas["ayer"]["f"]) == [math.exp(logs[-1])] and list(suyas["ewma"]["f"]) == [math.exp(v.ewma_log(logs))]
        # cada fila se rehace sola: sus 30 días y, la EWMA, su estado anterior
        assert [math.log(x) for x in suyas["ewma"]["entrada_varianzas"]] == logs[-30:]
        assert math.exp(v.ewma_log(logs[-30:], suyas["ewma"]["estado_previo"])) == suyas["ewma"]["f"][0]
        assert suyas["har"]["estado_previo"] is None and list(suyas["har"]["entrada_retornos"]) == [288] * 30
    antes = await pronosticos(c), [tuple(f) for f in await c.fetch("SELECT * FROM volatilidad_dia ORDER BY 1, 2")]
    for otra in (CERO + 46 * SEG, CERO + 5 * MIN, CERO + timedelta(hours=9)):
        assert await a_las(c, otra) is False
    assert antes == (await pronosticos(c), [tuple(f) for f in await c.fetch("SELECT * FROM volatilidad_dia ORDER BY 1, 2")])


async def test_espera_la_ultima_vela_de_ayer_hasta_las_00_28(base):
    c = base.c
    await velas(c, CERO - 31 * DIA - v.PASO, CERO)
    await quita(c, ETH, CERO - v.PASO)
    ayer = HOY - DIA
    assert await a_las(c, CERO + 45 * SEG) is True
    assert {f[0] for f in await pronosticos(c)} == {BTC, SOL}  # los demás no esperan por ETH
    assert ayer not in await dias(c, ETH) and ayer - DIA in await dias(c, ETH)
    assert await a_las(c, CERO + vp.ESPERA_HASTA - MICRO) is True and ayer not in await dias(c, ETH)
    async with _deshecho(c):  # llega a tiempo: día entero
        await velas(c, CERO - v.PASO, CERO, (ETH,))
        assert await a_las(c, CERO + 10 * MIN) is False
        assert (await dias(c, ETH))[ayer][1] == 288
    assert await a_las(c, CERO + vp.ESPERA_HASTA) is False  # no llegó: el día, con lo que tiene, y a tiempo
    assert (await dias(c, ETH))[ayer][1] == 287
    f = await c.fetchrow("SELECT * FROM volatilidad_pronostico WHERE symbol=$1 AND metodo='har'", ETH)
    assert f["tarde"] is False and f["entrada_retornos"][-1] == 287


@asynccontextmanager
async def _deshecho(c):
    tr = c.transaction()
    await tr.start()
    try:
        yield
    finally:
        await tr.rollback()


async def test_tarde_desde_un_microsegundo_despues_de_las_00_30(base):
    c = base.c
    await velas(c, CERO - 31 * DIA - v.PASO, CERO)
    for cuando, tarde in ((CERO + v.PLAZO, False), (CERO + v.PLAZO + MICRO, True), (CERO + DIA - MICRO, True)):
        async with _deshecho(c):
            assert await a_las(c, cuando) is False
            assert {f["tarde"] for f in await c.fetch("SELECT tarde FROM volatilidad_pronostico")} == {tarde}


async def test_tras_una_parada_recupera_dias_y_ningun_pronostico_pasado(base):
    c = base.c
    await velas(c, CERO - 35 * DIA - v.PASO, CERO)
    await a_las(c, CERO - 3 * DIA + MIN)
    assert max(await dias(c)) == HOY - 4 * DIA
    await a_las(c, CERO + timedelta(hours=14))
    assert max(await dias(c)) == HOY - DIA and len(await dias(c)) == 35
    assert {(f["dia"], f["tarde"]) for f in await c.fetch("SELECT dia, tarde FROM volatilidad_pronostico")} == {
        (HOY - 3 * DIA, False), (HOY, True)}
    # y la tabla tampoco lo admite, lo pida quien lo pida
    for dia in (HOY - DIA, HOY + DIA):
        with pytest.raises(asyncpg.CheckViolationError, match="en_su_dia"):
            await datos.guarda_pronostico(c, BTC, dia, "ayer", "ayer-1", [0.001], [0.001] * 30, [288] * 30, None)
    with pytest.raises(asyncpg.CheckViolationError, match="cerrado"):
        await datos.guarda_dias(c, BTC, [(HOY, 0.001, 288)])


async def test_una_vela_reparada_no_toca_el_pronostico(base):
    c = base.c
    await velas(c, CERO - 31 * DIA - v.PASO, CERO)
    hueco = CERO - 5 * DIA + 100 * v.PASO
    await quita(c, BTC, hueco)
    await a_las(c, CERO + MIN)
    antes = await pronosticos(c)
    corto = (await dias(c))[HOY - 5 * DIA]
    assert corto[1] == 286
    await velas(c, hueco, hueco + v.PASO, (BTC,))  # llega la que faltaba
    await velas(c, CERO - 9 * DIA, CERO - 8 * DIA, (BTC,), factor=1.5)  # y otro día cambia de cifras sin cambiar de cuenta
    otro = (await dias(c))[HOY - 9 * DIA]
    await a_las(c, CERO + timedelta(hours=2))
    ahora = await dias(c)
    assert ahora[HOY - 5 * DIA][1] == 288 and ahora[HOY - 5 * DIA][0] > corto[0]  # el día mejora
    assert ahora[HOY - 9 * DIA] == otro
    assert await pronosticos(c) == antes  # el pronóstico, y lo que lo hizo, como estaba
    for sql in ("UPDATE volatilidad_pronostico SET f = f", "DELETE FROM volatilidad_pronostico", "TRUNCATE volatilidad_pronostico"):
        with pytest.raises(asyncpg.ObjectNotInPrerequisiteStateError, match="append-only"):
            await c.execute(sql)
    assert await pronosticos(c) == antes


async def test_una_purga_a_medias_no_encoge_el_dia(base):
    c = base.c
    await velas(c, CERO - 31 * DIA - v.PASO, CERO)
    await quita(c, BTC, CERO - 3 * DIA + 7 * v.PASO)
    await a_las(c, CERO + MIN)
    antes = await dias(c)
    assert antes[HOY - 3 * DIA][1] == 286
    await c.execute("DELETE FROM ohlcv WHERE ts < $1", CERO - 3 * DIA + 50 * v.PASO)
    await a_las(c, CERO + timedelta(hours=1))
    assert await dias(c) == antes


async def test_nada_posterior_entra_en_un_pronostico(base):
    """El mismo día, con los datos cortados en T y con todo lo que vino después: las mismas filas."""
    c = base.c
    ayer = CERO - 6 * DIA
    await velas(c, ayer - 33 * DIA - v.PASO, ayer)
    async with _deshecho(c):
        await a_las(c, ayer + MIN)
        cortado = await pronosticos(c), await dias(c)
    await velas(c, ayer, CERO + DIA, factor=3.0)
    await a_las(c, ayer + MIN)
    assert (await pronosticos(c), await dias(c)) == cortado and len(cortado[0]) == 9


async def test_dos_pasadas_a_la_vez_escriben_una_fila(base):
    c = base.c
    await velas(c, CERO - 31 * DIA - v.PASO, CERO)
    await c.execute("UPDATE reloj SET t=$1", CERO + MIN)
    otras = [await _conecta(base.esquema) for _ in range(3)]
    try:
        assert await asyncio.gather(*(vp.pasada(o, SIMBOLOS) for o in (c, *otras))) == [False] * 4
    finally:
        for o in otras:
            await o.close()
    assert len(await pronosticos(c)) == 9
    assert await c.fetchval("SELECT count(*) FROM volatilidad_dia") == 3 * 31


async def test_el_fallo_de_un_activo_no_para_a_los_demas(base, monkeypatch):
    c = base.c
    await velas(c, CERO - 31 * DIA - v.PASO, CERO)
    de_verdad = datos.cierres

    async def falla(conn, symbol, dias_):
        if symbol == ETH:
            await conn.execute("SELECT 1/0")
        return await de_verdad(conn, symbol, dias_)

    monkeypatch.setattr(vp.datos, "cierres", falla)
    assert await a_las(c, CERO + MIN) is True  # aún se llega: vuelve
    assert {f[0] for f in await pronosticos(c)} == {BTC, SOL}
    assert await a_las(c, CERO + timedelta(hours=3)) is False  # ya no: hasta la pasada siguiente
    monkeypatch.setattr(vp.datos, "cierres", de_verdad)
    # unos coeficientes ilegibles no impiden guardar los días
    monkeypatch.setattr(vp.v, "coeficientes", lambda: (_ for _ in ()).throw(ValueError("roto")))
    assert await a_las(c, CERO + 2 * MIN) is True
    assert len(await dias(c, ETH)) == 31 and {f[0] for f in await pronosticos(c)} == {BTC, SOL}


async def test_con_menos_historia_no_hay_pronostico_a_medias(base):
    c = base.c
    await velas(c, CERO - 26 * DIA - v.PASO, CERO)
    await a_las(c, CERO + MIN)
    assert len(await dias(c)) == 26 and await pronosticos(c) == []  # ni siquiera los rivales: se puntúan juntos
    await velas(c, CERO - 27 * DIA - v.PASO, CERO - 26 * DIA)
    await a_las(c, CERO + 2 * MIN)
    f = await c.fetchrow("SELECT * FROM volatilidad_pronostico WHERE symbol=$1 AND metodo='har'", BTC)
    assert list(f["entrada_varianzas"][:3]) == [None] * 3 and list(f["entrada_retornos"][:4]) == [0, 0, 0, 288]


# ------------------------------------------------------------------------------------------------- al lado del ciclo diario
async def _corre_diario(monkeypatch, vigila) -> list[str]:
    """daily_agg._corre de verdad con dos pasadas; lo de fuera, de pega."""
    hechos: list[str] = []

    class Cliente:
        def __init__(self, *a):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *a):
            pass

    async def ciclo(*a, **k):
        await asyncio.sleep(0.01)
        hechos.append("ciclo")

    async def espera(stop, monitor, timeout):
        if len(hechos) < 2:
            return False
        stop.set()
        return True

    async def nada(*a, **k):
        return SimpleNamespace(close=nada)

    async def siempre(*a, **k):
        await asyncio.Event().wait()

    for nombre, por in {"acquire_service_lock": nada, "create_pool": nada, "monitor_service_lock": siempre, "cycle": ciclo,
                        "PostgresSlidingWindowRateLimiter": lambda *a, **k: None, "CoinalyzeClient": Cliente,
                        "wait_for_stop_or_lock_loss": espera}.items():
        monkeypatch.setattr(daily_agg, nombre, por)
    monkeypatch.setattr(vp, "vigila", vigila)
    await asyncio.wait_for(daily_agg._corre(daily_agg.get_settings(), SimpleNamespace(progreso=lambda: hechos.append("progreso"))), 5)
    return hechos


async def test_ni_colgada_ni_rota_retrasa_el_ciclo_diario(monkeypatch):
    vidas: list[str] = []

    async def colgada(*a):
        vidas.append("empieza")
        try:
            await asyncio.Event().wait()
        finally:
            vidas.append("acaba")

    assert await _corre_diario(monkeypatch, colgada) == ["ciclo", "progreso"]
    assert vidas == ["empieza", "acaba"]  # una sola, y la parada la recoge

    async def rota(*a):
        raise RuntimeError("rota")

    assert await _corre_diario(monkeypatch, rota) == ["ciclo", "progreso"]


async def test_una_tarea_viva_no_se_duplica_y_una_acabada_se_relanza(monkeypatch):
    puerta = asyncio.Event()

    async def vigila(*a):
        await puerta.wait()

    monkeypatch.setattr(vp, "vigila", vigila)
    una = vp.lanza(None, None, (), None)
    assert vp.lanza(una, None, (), None) is una
    puerta.set()
    await una
    otra = vp.lanza(una, None, (), None)
    assert otra is not una
    await otra


async def test_vigila_vuelve_mientras_espera_y_se_rinde(monkeypatch):
    vueltas: list[int] = []

    async def pasada(*a):
        vueltas.append(1)
        if len(vueltas) == 2:
            raise asyncpg.PostgresConnectionError("se fue")
        return len(vueltas) < 4

    monkeypatch.setattr(vp, "pasada", pasada)
    monkeypatch.setattr(vp, "ESPERA_S", 0.001)
    await vp.vigila(_Pool(None), ())
    assert len(vueltas) == 4
    vueltas.clear()
    monkeypatch.setattr(vp.v, "PLAZO", timedelta(seconds=0.05))

    async def nunca(*a):
        vueltas.append(1)
        return True

    monkeypatch.setattr(vp, "pasada", nunca)
    await asyncio.wait_for(vp.vigila(_Pool(None), ()), 5)
    assert len(vueltas) > 2


# --------------------------------------------------------------------------------------------------- GET /api/volatilidad
async def pide(c, monkeypatch, ahora: datetime, symbol: str | None = "BTC", **extra) -> dict:
    monkeypatch.setattr(ruta, "datetime", type("Reloj", (datetime,), {"now": classmethod(lambda _, tz=None: ahora)}))
    peticion = SimpleNamespace(query_params={**({"symbol": symbol} if symbol else {}), **extra}, app=SimpleNamespace(state=SimpleNamespace(pool=_Pool(c))))
    return json.loads(json.dumps(await ruta.volatilidad(peticion, symbol)))


async def test_ruta_sin_nada_dice_por_que_y_nunca_un_cero(base, monkeypatch):
    c = base.c
    r = await pide(c, monkeypatch, CERO + 5 * MIN, None)
    assert [a["symbol"] for a in r["activos"]] == list(SIMBOLOS) and r["dia_utc"] == "2026-12-22"
    a = r["activos"][0]
    assert (a["estado"], a["sigma_pct"], a["escrito"], a["tarde"]) == ("sin dato", None, None, None)
    assert "aún no ha cerrado el 2026-12-21" in a["motivo"]
    assert a["en_vivo"]["estado"] == "SIN CALIBRAR" and a["en_vivo"]["n"] == 0 and a["en_vivo"]["qlike"] is None
    assert a["estudio"]["n"] == 452 and a["estudio"]["qlike"]["har"] == pytest.approx(0.3018794778)
    motivo = lambda r: r["activos"][0]["motivo"]  # noqa: E731
    assert "aún no ha cerrado" in motivo(await pide(c, monkeypatch, CERO + v.PLAZO - MICRO))
    assert "no tiene varianza guardada" in motivo(await pide(c, monkeypatch, CERO + v.PLAZO))
    await c.execute("UPDATE reloj SET t=$1", CERO + MIN)
    await datos.guarda_dias(c, BTC, [(HOY - DIA, 0.001, 275)])
    assert "tiene 275 de 288 retornos; hacen falta 276" in motivo(await pide(c, monkeypatch, CERO + MIN))
    await datos.guarda_dias(c, BTC, [(HOY - k * DIA, 0.001, 288) for k in range(1, 27)])
    assert "26 de los 30 días anteriores cuentan; hacen falta 27" in motivo(await pide(c, monkeypatch, CERO + MIN))
    await datos.guarda_dias(c, BTC, [(HOY - 27 * DIA, 0.001, 276)])
    r = await pide(c, monkeypatch, CERO + MIN)
    assert "aún no ha escrito" in motivo(r) and r["activos"][0]["entrada"]["texto"] == "26 de 30 días completos"
    with pytest.raises(HTTPException) as e:
        await pide(c, monkeypatch, CERO, "NOPE")
    assert e.value.status_code == 404
    with pytest.raises(HTTPException) as e:
        await pide(c, monkeypatch, CERO, "BTC", dias="3")
    assert e.value.status_code == 422


async def test_ruta_con_pronostico_y_marcador_en_los_mismos_dias(base, monkeypatch):
    c = base.c
    primero = CERO - 31 * DIA  # el primer día pronosticado; con HOY, 32 pronósticos
    await velas(c, primero - 31 * DIA - v.PASO, CERO)
    await quita(c, BTC, CERO - 10 * DIA + 50 * v.PASO)
    for k in range(31, -1, -1):  # el del día -20 llega tarde; los demás, a tiempo
        await a_las(c, CERO - k * DIA + (31 * MIN if k == 20 else MIN), (BTC,))
    assert await c.fetchval("SELECT count(*) FROM volatilidad_pronostico") == 96
    r = await pide(c, monkeypatch, CERO + timedelta(hours=9), "btc")
    a = r["activos"][0]
    har = await c.fetchrow("SELECT * FROM volatilidad_pronostico WHERE dia=$1 AND metodo='har'", HOY)
    assert a["estado"] == "ok" and a["motivo"] is None and a["escrito"] == "2026-12-22T00:01:00Z" and a["tarde"] is False
    assert a["sigma_pct"] == pytest.approx({f"{h}d": 100 * math.sqrt(sum(har["f"][:h])) for h in (1, 3, 9)})
    assert a["entrada"]["texto"] == "29 de 30 días completos" and a["entrada"]["cortos_escalados"] == 1
    # 31 días pasados, menos el corto y el tarde
    vivo = a["en_vivo"]
    assert (vivo["n"], vivo["estado"], vivo["desde"], vivo["hasta"]) == (29, "SIN CALIBRAR", str(HOY - 31 * DIA), str(HOY - DIA))
    reales = {d: x for d, (x, n) in (await dias(c)).items() if n == 288}
    for metodo in ("har", "ayer", "ewma"):
        filas = await c.fetch("SELECT dia, f[1] AS f FROM volatilidad_pronostico WHERE metodo=$1 AND NOT tarde AND dia < $2", metodo, HOY)
        q = [v.qlike(reales[f["dia"]], f["f"]) for f in filas if f["dia"] in reales]
        assert len(q) == 29 and vivo["qlike"][metodo] == pytest.approx(sum(q) / 29)
    # el corto se completa: treinta, y ya no dice SIN CALIBRAR
    await velas(c, CERO - 10 * DIA + 50 * v.PASO, CERO - 10 * DIA + 51 * v.PASO, (BTC,))
    await a_las(c, CERO + timedelta(hours=10), (BTC,))
    vivo = (await pide(c, monkeypatch, CERO + timedelta(hours=11)))["activos"][0]["en_vivo"]
    assert (vivo["n"], vivo["estado"]) == (30, "MEDIDO")
    # mañana, sin pasada: no se sirve el de hoy
    r = await pide(c, monkeypatch, CERO + DIA)
    assert r["activos"][0]["sigma_pct"] is None and r["activos"][0]["estado"] == "sin dato"


async def test_un_dia_sin_los_tres_metodos_no_se_puntua(base):
    c = base.c
    ayer = HOY - DIA
    await c.execute("UPDATE reloj SET t=$1", CERO - DIA + MIN)
    for metodo, version, f in (("har", "har-1", [0.001] * 9), ("ayer", "ayer-1", [0.001]), ("ewma", "ewma-0", [0.001])):
        assert await datos.guarda_pronostico(c, BTC, ayer, metodo, version, f, [0.001] * 30, [288] * 30, None) is False
    await c.execute("UPDATE reloj SET t=$1", CERO + MIN)
    await datos.guarda_dias(c, BTC, [(ayer, 0.002, 288)])
    assert await datos.puntuables(c, BTC, HOY, v.VERSIONES) == []
    await c.execute("UPDATE reloj SET t=$1", CERO - DIA + MIN)
    await datos.guarda_pronostico(c, BTC, ayer, "ewma", "ewma-1", [0.001], [0.001] * 30, [288] * 30, None)
    assert [f["dia"] for f in await datos.puntuables(c, BTC, HOY, v.VERSIONES)] == [ayer]
    assert await datos.puntuables(c, BTC, ayer, v.VERSIONES) == []  # el día en curso no se puntúa


async def test_la_poda_de_mercado_no_toca_las_dos_tablas(base):
    c = base.c
    await velas(c, CERO - 31 * DIA - v.PASO, CERO)
    await a_las(c, CERO + MIN)
    antes = await pronosticos(c), await dias(c)
    await daily_agg.apply_retention(c, 1, 1, 1, 48, 1)
    assert (await pronosticos(c), await dias(c)) == antes


def test_ningun_texto_servido_aconseja():
    import re

    import app.volatilidad as pura
    textos = " ".join([ruta.NOTA, *(ruta._por_que_no(b, [n] * 30, CERO + h * DIA / 24) for b in (True, False) for n in (0, 200, 288) for h in (0, 3)),
                       Path(pura.__file__).read_text(encoding="utf-8").split("class Pronostico")[1]])
    assert not re.search(r"\b(compra|vende|entrar|cerrar|mueve|mover|conviene|recomend\w*)\b", textos, re.I)
