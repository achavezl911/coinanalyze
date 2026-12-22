"""L26-V · el veredicto diario cambia de version y no pierde los resultados que faltan por vencer.

El ciclo diario ENTERO (cycle(), sin red) sobre una base con 40 sesiones v4 de las tres monedas y 15 dias despues, uno
por pasada. Al subir de version quedan por escribir 63 resultados v4 (21 a 7 sesiones y 42 a 14): los de produccion.
Todo va en una transaccion sobre `public` que se deshace al salir.
"""

from __future__ import annotations

import os
import subprocess
import types
import uuid
from collections import Counter
from contextlib import asynccontextmanager
from datetime import date, datetime, timedelta
from pathlib import Path

import asyncpg
import pytest

from app import daily_agg as d
from app.metrics import REGIME_LOGIC_VERSION

ROOT = Path(__file__).resolve().parents[1]
SCHEMA_SQL = (ROOT / "sql/schema.sql").read_text(encoding="utf-8")
MONEDAS = ("BTCUSDT_PERP.A", "ETHUSDT_PERP.A", "SOLUSDT_PERP.A")
BTC = MONEDAS[0]
V4, V5 = "daily-verdict-v4", "daily-verdict-v5"
DIA = timedelta(days=1)
MIN = timedelta(minutes=1)
VIEJAS, NUEVAS = 40, 15
RESULTADOS = """
    SELECT f.logic_version AS version,f.symbol,f.session_date,o.horizon_sessions AS h,o.target_session_date AS destino,
           o.return_pct,o.target_price_close,f.reference_price
    FROM daily_verdict_outcome o JOIN daily_verdict_snapshot f USING(snapshot_id) ORDER BY o.outcome_id"""


@pytest.fixture
async def conn():
    dsn = os.environ.get("TEST_DATABASE_URL")
    if not dsn:
        pytest.skip("TEST_DATABASE_URL is not configured")
    c = await asyncpg.connect(dsn)  # la base ya trae el esquema (conftest)
    t = c.transaction()
    await t.start()
    try:
        await c.execute("SET LOCAL TIME ZONE 'UTC'")
        await c.execute("ALTER TABLE daily_verdict_outcome DISABLE TRIGGER USER")
        await c.execute("ALTER TABLE daily_verdict_snapshot DISABLE TRIGGER USER")
        for tabla in ("daily_verdict_outcome", "daily_verdict_snapshot", "daily_verdict", "daily_session_agg", "ohlcv",
                      "metrics_snapshot", "pipeline_heartbeat"):
            await c.execute(f"DELETE FROM {tabla}")  # noqa: S608 - nombres fijos de esta prueba
        await c.execute("ALTER TABLE daily_verdict_outcome ENABLE TRIGGER USER")
        await c.execute("ALTER TABLE daily_verdict_snapshot ENABLE TRIGGER USER")
        await c.executemany("INSERT INTO market_assets(base_asset) VALUES($1) ON CONFLICT DO NOTHING",
                            [(m[:3],) for m in MONEDAS])
        await c.executemany("INSERT INTO symbols(symbol,base_asset) VALUES($1,$2) ON CONFLICT DO NOTHING",
                            [(m, m[:3]) for m in MONEDAS])
        yield c
    finally:
        await t.rollback()
        await c.close()


class _Pool:
    def __init__(self, c) -> None:
        self._c = c

    @asynccontextmanager
    async def acquire(self):
        yield self._c


class _Cliente:
    async def history(self, *_a, **_k) -> dict:
        return {}


async def _velas(c, moneda: str, desde: datetime, hasta: datetime, precio: float) -> None:
    await c.execute(
        """INSERT INTO ohlcv(ts,symbol,interval,open,high,low,close,volume,buy_volume,tx,btx)
           SELECT t,$1,'1min',$4,$4,$4,$4,1,0.5,1,1
           FROM generate_series($2::timestamptz,$3::timestamptz - interval '1 minute',interval '1 minute') t""",
        moneda, desde, hasta, precio)


async def _sesion(c, moneda: str, dia: date, cierre: float) -> None:
    """Una sesion ya cerrada y COMPLETA, con la vela de su cierre firme: backfill no la vuelve a tocar."""
    inicio, fin = d.session_bounds(dia)
    minutos = int((fin - inicio) / MIN)
    await c.execute(
        """INSERT INTO daily_session_agg(session_date,symbol,cvd_spot_usd,cvd_fut_usd,inst_delta_usd,price_open,
             price_close,oi_open,oi_close,fr_avg,cvd_fut_2v_usd,cvd_fut_2v_minutes,long_liq_usd,short_liq_usd,
             session_coverage_version,session_expected_minutes,futures_ohlcv_minutes,spot_2v_minutes,
             session_expected_5m_samples,oi_5m_samples,funding_5m_samples,updated_at,liquidation_coverage_version,
             liquidation_observed_at,liquidation_source_start_at,liquidation_source_cutoff_at)
           VALUES($1,$2,1,1,1,100,$3,1,1,0.01,1,$4,0,0,2,$4,$4,$4,$4/5,$4/5,$4/5,$6,1,$6,$5,$6)""",
        dia, moneda, cierre, minutos, inicio, fin)
    await _velas(c, moneda, fin - MIN, fin, cierre)


async def _veredicto(c, moneda: str, dia: date, version: str, referencia: float | None = 100) -> int:
    fin = d.session_bounds(dia)[1]
    return await c.fetchval(
        """INSERT INTO daily_verdict_snapshot(session_date,symbol,snapshot_version,logic_version,observed_at,
             session_end_at,session_price_close,reference_price,reference_price_at,created_at)
           VALUES($1,$2,1,$3,$4,$4,$5,$5,CASE WHEN $5::float8 IS NULL THEN NULL ELSE $4::timestamptz END,$4)
           RETURNING snapshot_id""",
        dia, moneda, version, fin, referencia)


async def _regimen(c) -> None:
    for m in MONEDAS:
        await c.execute(
            """INSERT INTO metrics_snapshot(ts,symbol,price,whale_intensity,whale_label,regime_score,regime_label,
                 regime_logic_version) VALUES(clock_timestamp(),$1,100,0,'neutral',12,'mixto',$2)""",
            m, REGIME_LOGIC_VERSION)


async def _cuarenta_v4(c, ultima: date) -> None:
    """40 sesiones v4 que acaban en `ultima`, con todos los resultados que ya habian vencido."""
    for m in MONEDAS:
        for k in range(VIEJAS):
            dia = ultima - (VIEJAS - 1 - k) * DIA
            await _sesion(c, m, dia, 100 + k)
            await _veredicto(c, m, dia, V4, 100 + k)
    assert await d.materialize_daily_verdict_outcomes(c) == 3 * ((VIEJAS - 7) + (VIEJAS - 14))


async def _pasada(c, monkeypatch, dia: date) -> list[asyncpg.Record]:
    """El ciclo diario entero del dia `dia`. Devuelve los resultados que ha escrito."""
    antes = len(await c.fetch(RESULTADOS))

    async def sin_espera(*_a) -> None:
        return None

    monkeypatch.setattr(d, "latest_closed_session_date", lambda *_a: dia)
    monkeypatch.setattr(d.asyncio, "sleep", sin_espera)
    await d.cycle(_Pool(c), _Cliente(), None, aplicar_retencion=False)
    return (await c.fetch(RESULTADOS))[antes:]


async def _dia_nuevo(c, dia: date, cierre: float) -> None:
    for m in MONEDAS:
        await _velas(c, m, *d.session_bounds(dia), cierre)


# --- el ciclo entero ---------------------------------------------------------------------

@pytest.mark.asyncio
async def test_el_ciclo_escribe_cada_resultado_su_dia_con_la_version_de_su_veredicto(conn, monkeypatch):
    hoy = d.latest_closed_session_date()
    primera = hoy - (NUEVAS - 1) * DIA  # la primera sesion con la version en vigor
    await _cuarenta_v4(conn, primera - DIA)
    await _regimen(conn)
    fijos = await conn.fetch("SELECT * FROM daily_verdict_snapshot ORDER BY snapshot_id")
    escritos: list[asyncpg.Record] = []
    for n in range(NUEVAS):
        dia = primera + n * DIA
        await _dia_nuevo(conn, dia, 200 + n)
        nuevos = await _pasada(conn, monkeypatch, dia)
        # Vencen ESE dia, y ninguno otro: los de hace 7 y 14 sesiones, sean de la version que sean.
        def version(origen: date) -> str:
            return V4 if origen < primera else V5
        assert Counter((f["version"], f["symbol"], f["session_date"], f["h"], f["destino"]) for f in nuevos) == Counter(
            (version(dia - h * DIA), m, dia - h * DIA, h, dia) for m in MONEDAS for h in (7, 14)), dia
        for f in nuevos:
            assert f["target_price_close"] == 200 + n
            assert f["return_pct"] == pytest.approx((f["target_price_close"] / f["reference_price"] - 1) * 100)
        # Repetida dentro del mismo dia, no escribe nada.
        if n in (0, 7, NUEVAS - 1):
            foto = await conn.fetch("SELECT * FROM daily_verdict_snapshot ORDER BY snapshot_id")
            assert await _pasada(conn, monkeypatch, dia) == []
            assert await conn.fetch("SELECT * FROM daily_verdict_snapshot ORDER BY snapshot_id") == foto
        escritos += nuevos
    de_v4 = [f for f in escritos if f["version"] == V4 and f["session_date"] < primera]
    assert Counter(f["h"] for f in de_v4) == {7: 21, 14: 42}  # los 63 de produccion
    # Ninguna fila anterior se ha tocado, y cada sesion nueva trae una sola fila por moneda.
    assert (await conn.fetch("SELECT * FROM daily_verdict_snapshot ORDER BY snapshot_id"))[:len(fijos)] == fijos
    nuevas = await conn.fetch("SELECT * FROM daily_verdict_snapshot WHERE session_date>=$1", primera)
    assert len(nuevas) == 3 * NUEVAS
    assert {(f["logic_version"], f["regime_logic_version"]) for f in nuevas} == {
        (V5, REGIME_LOGIC_VERSION)}


# --- que versiones, y ausente / tarde / fuera de orden / borde exacto --------------------

@pytest.mark.asyncio
async def test_se_escriben_los_de_v4_y_v5_y_ninguno_mas_viejo(conn):
    """Las cinco versiones, en sesiones seguidas, con los dos vencimientos medidos: solo salen v4 y v5."""
    origen = date(2026, 9, 1)
    ids = {}
    for n in range(1, 6):
        ids[f"daily-verdict-v{n}"] = await _veredicto(conn, BTC, origen + n * DIA, f"daily-verdict-v{n}")
        for h in (7, 14):
            await _sesion(conn, BTC, origen + (n + h) * DIA, 100 + n)
    assert await d.materialize_daily_verdict_outcomes(conn) == 4
    filas = await conn.fetch("SELECT snapshot_id,horizon_sessions FROM daily_verdict_outcome")
    assert {tuple(f) for f in filas} == {(ids[v], h) for v in (V4, V5) for h in (7, 14)}
    assert await d.materialize_daily_verdict_outcomes(conn) == 0  # repetida


@pytest.mark.asyncio
@pytest.mark.parametrize("version", [V4, V5])
async def test_vence_a_las_7_exactas_ni_una_sesion_antes_ni_despues(conn, version):
    origen = date(2026, 10, 1)
    await _veredicto(conn, BTC, origen, version)
    await _sesion(conn, BTC, origen + 6 * DIA, 106)
    await _sesion(conn, BTC, origen + 8 * DIA, 108)
    assert await d.materialize_daily_verdict_outcomes(conn) == 0
    # Llega fuera de orden: la 14 antes que la 7.
    await _sesion(conn, BTC, origen + 14 * DIA, 114)
    assert await d.materialize_daily_verdict_outcomes(conn) == 1
    await _sesion(conn, BTC, origen + 7 * DIA, 107)
    assert await d.materialize_daily_verdict_outcomes(conn) == 1
    assert [(f["version"], f["h"], round(f["return_pct"], 6)) for f in await conn.fetch(RESULTADOS)] == [
        (version, 14, 14), (version, 7, 7)]


@pytest.mark.asyncio
@pytest.mark.parametrize("version", [V4, V5])
async def test_sin_cierre_firme_o_sin_referencia_no_hay_resultado(conn, version):
    """Ausente: falta la vela del cierre o el precio de referencia. Tarde: la vela llega y entonces si."""
    origen = date(2026, 10, 1)
    await _veredicto(conn, BTC, origen, version)
    await _veredicto(conn, BTC, origen + DIA, version, None)
    for n in (7, 8):
        await _sesion(conn, BTC, origen + n * DIA, 100 + n)
    await conn.execute("DELETE FROM ohlcv WHERE ts=$1", d.vela_de_cierre(origen + 7 * DIA))
    assert await d.materialize_daily_verdict_outcomes(conn) == 0
    fin = d.session_bounds(origen + 7 * DIA)[1]
    await _velas(conn, BTC, fin - MIN, fin, 107)
    assert await d.materialize_daily_verdict_outcomes(conn) == 1
    assert [(f["session_date"], f["h"]) for f in await conn.fetch(RESULTADOS)] == [(origen, 7)]


def test_la_version_en_vigor_esta_entre_las_que_registran_resultado():
    """Subir la version sin sumarla a la lista dejaria sus resultados sin escribir para siempre."""
    assert d.DAILY_VERDICT_OUTCOME_LOGIC_VERSIONS == (V4, V5)
    assert d.DAILY_VERDICT_LOGIC_VERSION in d.DAILY_VERDICT_OUTCOME_LOGIC_VERSIONS


# --- la base: la lista y la pareja -------------------------------------------------------

def _esquema_de_main() -> str:
    """El schema.sql de antes de v5: la lista, la pareja y el comentario de siempre."""
    sql = SCHEMA_SQL
    for nuevo, viejo in (
        ("'daily-verdict-v4','daily-verdict-v5')\n    OR regime", "'daily-verdict-v4')\n    OR regime"),
        ("logic_version IN ('daily-verdict-v4','daily-verdict-v5') AND", "logic_version = 'daily-verdict-v4' AND"),
        ("'Daily verdict v2/v3 requires regime logic v2, v4/v5 requires v2 or v3, or a completely",
         "'Daily verdict v2/v3/v4 requires regime logic v2 or a completely"),
    ):
        assert sql.count(nuevo) == 1, nuevo
        sql = sql.replace(nuevo, viejo)
    return sql


async def _con_regimen(c, dia: date, version: str, regimen: int | None, nota: float | None) -> None:
    await c.execute(
        """INSERT INTO daily_verdict_snapshot(session_date,symbol,snapshot_version,logic_version,observed_at,
             session_end_at,regime_logic_version,regime_score) VALUES($1,$2,1,$3,$4,$4,$5,$6)""",
        dia, BTC, version, d.session_bounds(dia)[1], regimen, nota)


@pytest.mark.asyncio
@pytest.mark.parametrize("version", [V4, V5])
@pytest.mark.parametrize(("regimen", "nota", "entra"), [
    (3, 10.0, True), (2, 10.0, True), (None, None, True),  # el del dia, el heredado y «no hubo regimen»
    (None, 10.0, False), (1, 10.0, False), (4, 10.0, False),  # nota sin version, y uno a cada lado
])
async def test_v5_con_regimen_3_entra_y_sin_procedencia_no(conn, version, regimen, nota, entra):
    if entra:
        await _con_regimen(conn, date(2026, 12, 1), version, regimen, nota)
        assert await conn.fetchval("SELECT count(*) FROM daily_verdict_snapshot") == 1
    else:
        with pytest.raises(asyncpg.CheckViolationError, match="pr24_regime_provenance"):
            async with conn.transaction():
                await _con_regimen(conn, date(2026, 12, 1), version, regimen, nota)


async def _aplica(c, sql: str) -> list[str]:
    avisos: list[str] = []

    def oye(_c, m) -> None:
        avisos.append(m.message)

    c.add_log_listener(oye)
    try:
        await c.execute(sql)
    finally:
        c.remove_log_listener(oye)
    return [a for a in avisos if a.startswith("esquema_ddl: aplica")]


@pytest.mark.asyncio
async def test_actualizar_la_base_repetir_y_volver_atras():
    """La base de main con sus filas: subir, 0 cambios en la segunda, ni una fila reescrita, y la vuelta."""
    dsn = os.environ.get("TEST_DATABASE_URL")
    if not dsn:
        pytest.skip("TEST_DATABASE_URL is not configured")
    schema = f"l26v_{uuid.uuid4().hex}"
    c = await asyncpg.connect(dsn, server_settings={"search_path": f"{schema}, public", "timezone": "UTC"})
    estado = """SELECT c.relfilenode,array_agg(r.oid::text||pg_get_constraintdef(r.oid) ORDER BY r.oid) AS checks
                FROM pg_class c JOIN pg_constraint r ON r.conrelid=c.oid
                WHERE c.oid='daily_verdict_snapshot'::regclass GROUP BY 1"""
    filas = "SELECT xmin::text,ctid::text,* FROM daily_verdict_snapshot ORDER BY snapshot_id"
    viejo = _esquema_de_main()
    try:
        await c.execute(f'CREATE SCHEMA "{schema}"')
        await _aplica(c, viejo)
        await c.execute("INSERT INTO market_assets(base_asset) VALUES('BTC') ON CONFLICT DO NOTHING")
        await c.execute("INSERT INTO symbols(symbol,base_asset) VALUES($1,'BTC') ON CONFLICT DO NOTHING", BTC)
        for n, regimen in enumerate((2, 3, 3)):
            await _con_regimen(c, date(2026, 12, 1) + n * DIA, V4, regimen, 5.0)
        antes, foto = await c.fetchrow(estado), await c.fetch(filas)

        pasos = await _aplica(c, SCHEMA_SQL)
        assert pasos and all("daily_verdict_snapshot_pr24_regime_provenance_check" in p for p in pasos), pasos
        subida = await c.fetchrow(estado)
        assert subida["relfilenode"] == antes["relfilenode"] and subida["checks"] != antes["checks"]
        assert await c.fetch(filas) == foto
        await _con_regimen(c, date(2026, 12, 4), V5, 3, 5.0)

        assert await _aplica(c, SCHEMA_SQL) == []  # segunda vez: 0 cambios
        assert await c.fetchrow(estado) == subida

        # Vuelta atras: el esquema de main entra con filas v5 ya escritas, no borra ninguna y sigue admitiendo v4.
        foto = await c.fetch(filas)
        assert len(await _aplica(c, viejo)) == len(pasos)
        assert await c.fetch(filas) == foto and len(foto) == 4
        await _con_regimen(c, date(2026, 12, 5), V4, 3, 5.0)
    finally:
        await c.execute(f'DROP SCHEMA IF EXISTS "{schema}" CASCADE')
        await c.close()


# --- una sesion, una version ------------------------------------------------------------

@pytest.mark.asyncio
async def test_una_sesion_no_puede_tener_las_dos_versiones(conn, monkeypatch):
    """Lo para UNIQUE(symbol,session_date). El ciclo que pasa otra vez por una sesion con v4 no escribe la v5."""
    dia = d.latest_closed_session_date()
    await _dia_nuevo(conn, dia, 200)
    await _regimen(conn)
    await _veredicto(conn, BTC, dia, V4)
    with pytest.raises(asyncpg.UniqueViolationError, match="symbol_session_date"):
        async with conn.transaction():
            await _veredicto(conn, BTC, dia, V5)
    foto = await conn.fetch("SELECT * FROM daily_verdict_snapshot")
    await _pasada(conn, monkeypatch, dia)
    assert await conn.fetch("SELECT * FROM daily_verdict_snapshot WHERE symbol=$1", BTC) == foto
    otras = await conn.fetch("SELECT symbol,logic_version FROM daily_verdict_snapshot WHERE symbol<>$1 ORDER BY 1", BTC)
    assert [tuple(f) for f in otras] == [(m, V5) for m in MONEDAS[1:]]


def _ciclo_de_main(mp, forma: str):
    """El daily_agg de antes de v5. `constantes`: el de la rama con las suyas; `fuente`: el fichero de aquel commit."""
    if forma == "constantes":
        mp.setattr(d, "DAILY_VERDICT_LOGIC_VERSION", V4)
        mp.setattr(d, "DAILY_VERDICT_OUTCOME_LOGIC_VERSIONS", (V4,))
        return d
    r = subprocess.run(["git", "-C", str(ROOT), "show", "6f92698e:app/daily_agg.py"], capture_output=True, text=True)
    if r.returncode != 0:
        pytest.skip("6f92698e no esta en este clon (la CI clona con profundidad 1)")
    m = types.ModuleType("daily_agg_de_main")
    exec(compile(r.stdout, "daily_agg_de_main.py", "exec"), m.__dict__)  # noqa: S102 - codigo del propio repo
    assert m.DAILY_VERDICT_LOGIC_VERSION == V4
    return m


@pytest.mark.asyncio
@pytest.mark.parametrize("forma", ["constantes", "fuente"])
async def test_volver_al_codigo_de_main_sobre_la_base_nueva(conn, monkeypatch, forma):
    """Dos dias con v5, dos con el codigo de main y otra vez v5: nadie se para y cada fila guarda su etiqueta."""
    hoy = d.latest_closed_session_date()
    a, b, c_, e, f_ = (hoy - n * DIA for n in (9, 8, 3, 2, 1))
    await _regimen(conn)
    await _veredicto(conn, BTC, a - DIA, V4)  # vence a +7 en c_, un dia de main

    async def pasa(modulo, dia: date, cierre: float, mp) -> None:
        await _dia_nuevo(conn, dia, cierre)
        mp.setattr(modulo, "latest_closed_session_date", lambda *_a: dia)
        await modulo.cycle(_Pool(conn), _Cliente(), None, aplicar_retencion=False)

    async def escritos() -> list[tuple]:
        return [(f["version"], f["session_date"], f["h"]) for f in await conn.fetch(RESULTADOS) if f["symbol"] == BTC]

    async def sin_espera(*_a) -> None:
        return None

    monkeypatch.setattr(d.asyncio, "sleep", sin_espera)
    for n, dia in enumerate((a, b)):
        await pasa(d, dia, 200 + n, monkeypatch)
    with monkeypatch.context() as mp:
        viejo = _ciclo_de_main(mp, forma)
        for n, dia in enumerate((c_, e)):
            await pasa(viejo, dia, 210 + n, mp)
    # Main registra la suya; la v5 de `a`, que vencio en `e`, no la mira y se queda pendiente.
    assert await escritos() == [(V4, a - DIA, 7)]
    await pasa(d, f_, 220, monkeypatch)
    assert sorted(await escritos()) == [(V4, a - DIA, 7), (V5, a, 7), (V5, b, 7)]
    filas = await conn.fetch("SELECT session_date,logic_version,regime_logic_version FROM daily_verdict_snapshot"
                             " WHERE symbol=$1 AND session_date>=$2 ORDER BY session_date", BTC, a)
    assert [tuple(f) for f in filas] == [(dia, v, REGIME_LOGIC_VERSION) for dia, v in zip(
        (a, b, c_, e, f_), (V5, V5, V4, V4, V5), strict=True)]
