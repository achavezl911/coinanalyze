"""L26-V · el veredicto diario cambia de version y no pierde los resultados que faltan por vencer.

El ciclo diario ENTERO (cycle(), sin red) sobre una base con 40 sesiones v4 de las tres monedas y 15 dias despues, uno
por pasada. Al subir de version quedan por escribir 63 resultados v4 (21 a 7 sesiones y 42 a 14): los de produccion.
Todo va en una transaccion sobre `public` que se deshace al salir.
"""

from __future__ import annotations

import os
import re
import subprocess
import types
import uuid
from collections import Counter
from contextlib import asynccontextmanager
from datetime import date, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

import asyncpg
import pytest

from app import daily_agg as d
from app.ai_context import verdict_history
from app.metrics import REGIME_LOGIC_VERSION
from app.rutas import estructura as rutas_estructura

ROOT = Path(__file__).resolve().parents[1]
SCHEMA_SQL = (ROOT / "sql/schema.sql").read_text(encoding="utf-8")
MONEDAS = ("BTCUSDT_PERP.A", "ETHUSDT_PERP.A", "SOLUSDT_PERP.A")
BTC = MONEDAS[0]
V4, V5, V6 = "daily-verdict-v4", "daily-verdict-v5", "daily-verdict-v6"  # PAN-1: la que se escribe es v6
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
    if await c.fetchval("SELECT to_regclass('public.daily_verdict_outcome')") is None:
        await c.execute(SCHEMA_SQL)  # las pruebas de la bajada de PR 24 la borran de `public` y no la reponen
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
            return V4 if origen < primera else V6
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
        (V6, REGIME_LOGIC_VERSION)}


# --- que versiones, y ausente / tarde / fuera de orden / borde exacto --------------------

@pytest.mark.asyncio
async def test_se_escriben_los_de_v4_y_v5_y_ninguno_mas_viejo(conn):
    """Las seis versiones, en sesiones seguidas, con los dos vencimientos medidos: solo salen v4, v5 y v6."""
    origen = date(2026, 9, 1)
    ids = {}
    for n in range(1, 7):
        ids[f"daily-verdict-v{n}"] = await _veredicto(conn, BTC, origen + n * DIA, f"daily-verdict-v{n}")
        for h in (7, 14):
            await _sesion(conn, BTC, origen + (n + h) * DIA, 100 + n)
    assert await d.materialize_daily_verdict_outcomes(conn) == 6
    filas = await conn.fetch("SELECT snapshot_id,horizon_sessions FROM daily_verdict_outcome")
    assert {tuple(f) for f in filas} == {(ids[v], h) for v in (V4, V5, V6) for h in (7, 14)}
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
    assert d.DAILY_VERDICT_OUTCOME_LOGIC_VERSIONS == (V4, V5, V6)
    assert set(d.versiones_de_veredicto()) <= set(d.DAILY_VERDICT_OUTCOME_LOGIC_VERSIONS)


# --- la base: la lista y la pareja -------------------------------------------------------

def _esquema_de_main() -> str:
    """El schema.sql de antes de v5: la lista, la pareja y el comentario de siempre."""
    sql = SCHEMA_SQL
    for nuevo, viejo in (
        ("'daily-verdict-v4','daily-verdict-v5','daily-verdict-v6')\n", "'daily-verdict-v4')\n"),
        ("(logic_version <> 'daily-verdict-v6' AND regime_logic_version IS NOT DISTINCT FROM 2)", "regime_logic_version IS NOT DISTINCT FROM 2"),
        ("logic_version IN ('daily-verdict-v4','daily-verdict-v5','daily-verdict-v6') AND", "logic_version = 'daily-verdict-v4' AND"),
        ("'Daily verdict v2/v3 requires regime logic v2, v4/v5 requires v2 or v3, v6 requires v3, or a completely",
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
    """Lo para UNIQUE(symbol,session_date). El ciclo que pasa otra vez por una sesion con v4 no escribe la v6."""
    dia = d.latest_closed_session_date()
    await _dia_nuevo(conn, dia, 200)
    await _regimen(conn)
    await _veredicto(conn, BTC, dia, V4)
    with pytest.raises(asyncpg.UniqueViolationError, match="symbol_session_date"):
        async with conn.transaction():
            await _veredicto(conn, BTC, dia, V6)
    foto = await conn.fetch("SELECT * FROM daily_verdict_snapshot")
    await _pasada(conn, monkeypatch, dia)
    assert await conn.fetch("SELECT * FROM daily_verdict_snapshot WHERE symbol=$1", BTC) == foto
    otras = await conn.fetch("SELECT symbol,logic_version FROM daily_verdict_snapshot WHERE symbol<>$1 ORDER BY 1", BTC)
    assert [tuple(f) for f in otras] == [(m, V6) for m in MONEDAS[1:]]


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
    """Dos dias con v6, dos con el codigo de main y otra vez v6: nadie se para y cada fila guarda su etiqueta."""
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
    # Main registra la suya; la v6 de `a`, que vencio en `e`, no la mira y se queda pendiente.
    assert await escritos() == [(V4, a - DIA, 7)]
    await pasa(d, f_, 220, monkeypatch)
    assert sorted(await escritos()) == [(V4, a - DIA, 7), (V6, a, 7), (V6, b, 7)]
    filas = await conn.fetch("SELECT session_date,logic_version,regime_logic_version FROM daily_verdict_snapshot"
                             " WHERE symbol=$1 AND session_date>=$2 ORDER BY session_date", BTC, a)
    assert [tuple(f) for f in filas] == [(dia, v, REGIME_LOGIC_VERSION) for dia, v in zip(
        (a, b, c_, e, f_), (V6, V6, V4, V4, V6), strict=True)]


# --- lo que se sirve el dia despues -------------------------------------------------------

BASE = date(2026, 11, 1)  # la primera sesion con v6 de estas pruebas; las v4 acaban el dia antes


async def _siembra(c, nuevas: int, viejas: int = 40) -> None:
    for n in range(viejas):
        await _veredicto(c, BTC, BASE - (n + 1) * DIA, V4)
    for n in range(nuevas):
        await _veredicto(c, BTC, BASE + n * DIA, V6)


async def _api(c, limite: int = 90, version: str | None = None) -> dict:
    peticion = SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(pool=_Pool(c))))
    return await rutas_estructura.verdicts(peticion, BTC, limite, version)


def _fechas_y_reglas(filas: list[dict]) -> list[tuple]:
    # El sobre de la IA manda la fecha como texto; la ruta, como fecha.
    return [(date.fromisoformat(str(f["session_date"])), f["logic_version"]) for f in filas]


@pytest.mark.asyncio
@pytest.mark.parametrize("limite", [90, 20, 1])
@pytest.mark.parametrize("nuevas", [0, 1, 5, 40])
async def test_sin_parametro_la_vigente_y_detras_v4_hasta_completar_lo_pedido(conn, nuevas, limite):
    await _siembra(conn, nuevas)
    de_v5 = min(nuevas, limite)
    de_v4 = min(40, limite - de_v5)
    esperadas = [(BASE + n * DIA, V6) for n in range(nuevas - 1, nuevas - 1 - de_v5, -1)] + [
        (BASE - n * DIA, V4) for n in range(1, de_v4 + 1)]
    r = await _api(conn, limite)
    assert _fechas_y_reglas(r["rows"]) == esperadas
    assert (r["logic_version"], r["sessions_by_logic_version"]) == (V6, {V6: de_v5, V5: 0, V4: de_v4})
    assert r["coverage"]["served_window"]["observed_buckets"] == len(esperadas) == de_v5 + de_v4 > 0
    assert all(v in r["note"] for v in (V6, V5, V4))
    sobre = await verdict_history(conn, BTC, limite)
    assert _fechas_y_reglas(sobre["series"]) == esperadas[::-1]
    assert (sobre["available"], sobre["sessions"]) == (True, len(esperadas))
    assert (sobre["logic_version"], sobre["sessions_by_logic_version"]) == (V6, {V6: de_v5, V5: 0, V4: de_v4})


@pytest.mark.asyncio
@pytest.mark.parametrize("nuevas", [0, 1, 5, 40])
async def test_con_el_parametro_una_sola_version(conn, nuevas):
    await _siembra(conn, nuevas)
    r = await _api(conn, 90, V6)
    assert _fechas_y_reglas(r["rows"]) == [(BASE + n * DIA, V6) for n in range(nuevas - 1, -1, -1)]
    assert (r["logic_version"], r["sessions_by_logic_version"]) == (V6, {V6: nuevas})
    assert ("0 filas" in r["note"]) is (nuevas == 0)  # vacia, pero con su motivo
    r = await _api(conn, 90, V4)
    assert _fechas_y_reglas(r["rows"]) == [(BASE - n * DIA, V4) for n in range(1, 41)]
    assert (r["logic_version"], r["sessions_by_logic_version"]) == (V4, {V4: 40})
    assert V6 not in r["note"] and r["note"].endswith("un target no medido deja el retorno null.")


@pytest.mark.asyncio
@pytest.mark.parametrize(("limite", "de_v4"), [(4, 0), (5, 0), (6, 1)])
async def test_borde_la_anterior_entra_cuando_falta_una_y_no_antes(conn, limite, de_v4):
    await _siembra(conn, 5)
    assert (await _api(conn, limite))["sessions_by_logic_version"] == {V6: min(limite, 5), V5: 0, V4: de_v4}
    assert (await verdict_history(conn, BTC, limite))["sessions_by_logic_version"] == {V6: min(limite, 5), V5: 0, V4: de_v4}


@pytest.mark.asyncio
async def test_sin_ninguna_de_las_tres_la_respuesta_dice_por_que(conn):
    """Ausente: ni v6 ni v5 ni v4. Una v3 guardada no se cuela, y cero filas no son una ventana de cero sesiones."""
    await _veredicto(conn, BTC, BASE, "daily-verdict-v3")
    r = await _api(conn)
    assert (r["rows"], r["coverage"], r["sessions_by_logic_version"]) == (
        [], {"served_window": None}, {V6: 0, V5: 0, V4: 0})
    assert f"0 filas: {BTC} no tiene ningun veredicto guardado de {V6} ni de {V5} ni de {V4}." in r["note"]
    sobre = await verdict_history(conn, BTC)
    assert (sobre["available"], sobre["sessions"], sobre["series"]) == (False, 0, [])


@pytest.mark.asyncio
async def test_fuera_de_orden_una_v4_posterior_a_las_v6(conn):
    """Un dia de vuelta atras deja una v4 despues de las v6: manda la version y las filas salen por fecha."""
    await _siembra(conn, 3, viejas=0)
    await _veredicto(conn, BTC, BASE + 3 * DIA, V4)
    assert _fechas_y_reglas((await _api(conn, 4))["rows"]) == [
        (BASE + 3 * DIA, V4), (BASE + 2 * DIA, V6), (BASE + DIA, V6), (BASE, V6)]
    assert (await _api(conn, 3))["sessions_by_logic_version"] == {V6: 3, V5: 0, V4: 0}
    assert (await verdict_history(conn, BTC, 3))["sessions_by_logic_version"] == {V6: 3, V5: 0, V4: 0}


@pytest.mark.asyncio
async def test_cada_retorno_va_en_la_fila_de_su_veredicto(conn):
    """La v4 con su resultado y la v6 pendiente: null, nunca 0. Y la sesion que falta entre las dos se ve."""
    await _veredicto(conn, BTC, BASE - 2 * DIA, V4)
    await _veredicto(conn, BTC, BASE, V6)
    await _sesion(conn, BTC, BASE + 5 * DIA, 107)
    assert await d.materialize_daily_verdict_outcomes(conn) == 1
    r = await _api(conn)
    assert [(f["logic_version"], f["fwd_return_7s_pct"], f["fwd_return_14s_pct"]) for f in r["rows"]] == [
        (V6, None, None), (V4, pytest.approx(7), None)]
    ventana = r["coverage"]["served_window"]
    assert (ventana["expected_buckets"], ventana["observed_buckets"], ventana["complete"]) == (3, 2, False)


def test_la_unica_clave_nueva_es_el_recuento_por_version():
    """Las claves de siempre siguen, en su orden; el operador admite una nueva."""
    fuente = (ROOT / "app/rutas/estructura.py").read_text(encoding="utf-8")
    cuerpo = fuente[fuente.index("async def verdicts("):fuente.index('@router.get("/api/structure")')]
    claves = re.findall(r'^        "(\w+)": ', cuerpo[cuerpo.rindex("    return {"):], flags=re.M)
    assert claves == ["symbol", "logic_version", "sessions_by_logic_version", "rows", "coverage", "note"]


# --- la foto y el cierre firme ------------------------------------------------------------

DISTINTA = "daily_verdict_foto_distinta_del_cierre"


def _avisos(caplog) -> list[str]:
    return [r.getMessage() for r in caplog.records if "daily_verdict_foto" in r.getMessage()]


@pytest.mark.asyncio
async def test_la_foto_igual_al_cierre_no_dice_nada_y_la_distinta_si(conn, monkeypatch, caplog):
    """Tarde: la ultima hora llega despues de la foto y trae otro cierre. El ciclo lo dice y sigue hasta el final."""
    dia = d.latest_closed_session_date()
    inicio, fin = d.session_bounds(dia)
    for m in MONEDAS:
        await _velas(conn, m, inicio, fin - 60 * MIN if m == BTC else fin, 110)
    await _pasada(conn, monkeypatch, dia)
    assert _avisos(caplog) == []  # con el cierre provisional, foto y sesion dicen lo mismo
    await _velas(conn, BTC, fin - 60 * MIN, fin, 90)
    for _ in range(2):
        caplog.clear()
        await _pasada(conn, monkeypatch, dia)
        assert _avisos(caplog) == [f"{DISTINTA} n=1 {BTC}/{dia}:foto=110.0,cierre=90.0"]
        assert await conn.fetchval("SELECT status FROM pipeline_heartbeat WHERE service='daily'") == "ok"
    # Solo mira: la foto es la primera emision y no se corrige.
    assert await conn.fetchval("SELECT session_price_close FROM daily_verdict_snapshot WHERE symbol=$1", BTC) == 110


@pytest.mark.asyncio
async def test_que_sesiones_se_miran_y_que_es_distinto(conn, monkeypatch, caplog):
    hoy = date(2026, 12, 20)
    monkeypatch.setattr(d, "latest_closed_session_date", lambda *_a: hoy)
    # La ultima que backfill revisa (offset 12 de 13) entra; la siguiente, no. En las dos la foto es distinta.
    for atras in (12, 13):
        await _sesion(conn, BTC, hoy - atras * DIA, 101)
        await _veredicto(conn, BTC, hoy - atras * DIA, V4, 100)
    await _veredicto(conn, BTC, hoy - DIA, V5, 100)  # sin fila de sesion no hay con que comparar
    await _sesion(conn, BTC, hoy - 2 * DIA, 100.00000000000001)  # un ulp
    await _veredicto(conn, BTC, hoy - 2 * DIA, V5, 100)
    await _sesion(conn, BTC, hoy, 100)
    await _veredicto(conn, BTC, hoy, V5, None)  # foto sin cierre: ausente no es igual
    assert await d.fotos_distintas_del_cierre(conn, MONEDAS, 13) == 3
    aviso, = _avisos(caplog)
    assert aviso.startswith(f"{DISTINTA} n=3 {BTC}/{hoy - 12 * DIA}:foto=100.0,cierre=101.0 ")
    assert f"{BTC}/{hoy}:foto=None,cierre=100.0" in aviso
    assert await d.fotos_distintas_del_cierre(conn, MONEDAS[1:], 13) == 0


@pytest.mark.asyncio
async def test_si_la_comprobacion_falla_el_ciclo_sigue(conn, monkeypatch, caplog):
    dia = d.latest_closed_session_date()
    await _dia_nuevo(conn, dia, 200)
    escribe = d.persist_verdicts

    async def y_se_rompe(c, monedas):
        n = await escribe(c, monedas)
        await c.execute("ALTER TABLE daily_verdict_snapshot RENAME COLUMN session_price_close TO otra")
        return n

    async def sin_resultados(_c) -> int:
        return 0

    monkeypatch.setattr(d, "persist_verdicts", y_se_rompe)
    monkeypatch.setattr(d, "materialize_daily_verdict_outcomes", sin_resultados)
    await _pasada(conn, monkeypatch, dia)
    aviso, = _avisos(caplog)
    assert aviso.startswith("daily_verdict_foto_sin_comprobar")
    assert await conn.fetchval("SELECT status FROM pipeline_heartbeat WHERE service='daily'") == "ok"
    assert await conn.fetchval("SELECT count(*) FROM daily_verdict_snapshot") == 3


# --- daily_verdict: swing_components es una lista -----------------------------------------

LISTA = "daily_verdict_swing_components_lista_check"


async def _componentes(c, dia: date, valor: str | None) -> None:
    await c.execute("INSERT INTO daily_verdict(session_date,symbol,swing_components) VALUES($1,$2,$3::jsonb)",
                    dia, BTC, valor)


@pytest.mark.asyncio
@pytest.mark.parametrize(("valor", "entra"), [
    ("[]", True), ('[{"name": "x"}]', True), (None, True),
    ("{}", False), ('"[]"', False), ("0", False), ("null", False),  # el null de JSON no es la ausencia de SQL
])
async def test_daily_verdict_solo_admite_una_lista_o_nada(conn, valor, entra):
    if entra:
        await _componentes(conn, BASE, valor)
    else:
        with pytest.raises(asyncpg.CheckViolationError, match=LISTA):
            async with conn.transaction():
                await _componentes(conn, BASE, valor)


@pytest.mark.asyncio
async def test_la_lista_entra_sin_fallar_aunque_haya_filas_malas(conn):
    """Base vieja: con una fila mala avisa y queda NOT VALID; corregida, se valida; validada, no se vuelve a tocar."""
    bloque = SCHEMA_SQL[SCHEMA_SQL.index("-- L26V componentes >>>"):SCHEMA_SQL.index("-- <<< L26V componentes")]
    bloque = bloque.replace("\nBEGIN;\n", "\n", 1).replace("\nCOMMIT;\n", "\n")  # aqui dentro ya hay transaccion
    estado = "SELECT oid,convalidated FROM pg_constraint WHERE conrelid='daily_verdict'::regclass AND conname=$1"
    avisos: list[str] = []
    conn.add_log_listener(lambda _c, m: avisos.append(m.message))
    await conn.execute(f"ALTER TABLE daily_verdict DROP CONSTRAINT {LISTA}")
    await _componentes(conn, BASE, "{}")
    await _componentes(conn, BASE + DIA, "[]")
    for _ in range(2):
        avisos.clear()
        await conn.execute(bloque)
        assert [a for a in avisos if a.startswith("L26V: 1 filas")], avisos
        assert (await conn.fetchrow(estado, LISTA))["convalidated"] is False
    with pytest.raises(asyncpg.CheckViolationError, match=LISTA):  # lo nuevo ya no entra mal
        async with conn.transaction():
            await _componentes(conn, BASE + 2 * DIA, "{}")
    await conn.execute("DELETE FROM daily_verdict WHERE session_date=$1", BASE)
    await conn.execute(bloque)
    validada = await conn.fetchrow(estado, LISTA)
    assert validada["convalidated"] is True
    await conn.execute(bloque)
    assert await conn.fetchrow(estado, LISTA) == validada
