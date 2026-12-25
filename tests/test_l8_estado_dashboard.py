"""L8 · /api/dashboard/state no se cae ni afirma de mas (Z4-12, Z4-13, Z4-25; app/rutas/contexto.py).

  (a) regresion de las tres pruebas de la auditoria, con sus mismos datos y sus mismas aserciones;
  (b) ausente: el daily atrasado (sin el cierre de fin de ventana) -> 200, el alcance «sin dato» y el resto del estado
      igual; y si la consulta de la tasa base falla, ese bloque dice «sin dato» y el resto se sirve igual;
  (c) falta una fecha en ohlcv daily -> la ventana no se estira (ninguna ventana que la cruce entra en la poblacion);
  (d) borde de la frase: t = 2 y t = -2 exactos, t_neta nula y entrada 0;
  (e) con el daily completo, el alcance por fecha da las mismas filas que el LEAD por filas de antes.

Con Postgres de prueba (TEST_DATABASE_URL): todo dentro de una transaccion que se deshace; las tablas de senal, en un
esquema propio por delante de public (como tests/test_rutas_contexto.py, K95); ohlcv, la de public.
"""

from __future__ import annotations

import os
import uuid
from contextlib import asynccontextmanager
from datetime import date, timedelta
from types import SimpleNamespace

import asyncpg
import httpx
import pytest
from fastapi import FastAPI
from reloj_fijo import RelojFijo

from app.rutas import comun, contexto
from app.signal_replay import SCALP_SIGNAL_LOGIC_VERSION

BTC = "BTCUSDT_PERP.A"

# El BASE_RATE_ALCANCE_SQL de antes de L8 (main 3234db22), para la comparacion (e).
ALCANCE_LEAD_SQL = """
WITH d AS (
  SELECT ts::date AS dia, close,
         LEAD(close, $2) OVER (ORDER BY ts) AS close_fin
  FROM ohlcv WHERE interval='daily' AND symbol = $1
),
v AS (SELECT dia, 100.0*(close_fin-close)/close AS ret FROM d
      WHERE close_fin IS NOT NULL AND close > 0),
actual AS (SELECT ret FROM v WHERE dia = $3::date)
SELECT COUNT(*)                                              AS ventanas,
       ROUND(MIN(a.ret)::numeric, 2)                         AS ret_de_la_ventana_pct,
       ROUND((100.0*COUNT(*) FILTER (WHERE v.ret < a.ret)/COUNT(*))::numeric, 1) AS percentil,
       ROUND(PERCENTILE_CONT(0.5) WITHIN GROUP (ORDER BY v.ret)::numeric, 2)     AS mediana_pct,
       COUNT(*) FILTER (WHERE v.ret < 0)                     AS ventanas_negativas
FROM v CROSS JOIN actual a
"""

TABLAS = """
CREATE TABLE {e}.signal_observation (observation_id bigint PRIMARY KEY, symbol text, is_periodic boolean,
  direction text, actionable boolean, reference_price float8, observed_at timestamptz, observed_minute timestamptz,
  logic_version text NOT NULL DEFAULT '{regla}');  -- SEN-1: las lecturas filtran por ella
CREATE TABLE {e}.signal_outcome (observation_id bigint, status text, horizon_minutes int, end_price float8,
  directional_return_pct float8, market_return_pct float8, window_start timestamptz,
  outcome_id bigint GENERATED ALWAYS AS IDENTITY, outcome_version smallint NOT NULL DEFAULT 1, final_reason text,
  window_end timestamptz, due_at timestamptz, finalized_at timestamptz, entry_reference_price float8, max_high float8,
  min_low float8, up_excursion_pct float8, down_excursion_pct float8, mfe_pct float8, mae_pct float8);
CREATE TABLE {e}.signal_execution_snapshot (observation_id bigint, exchange text, status text, reason text, mid_px float8);
"""

# L56-R: la tasa base parte del punto medio de Binance. Aqui el libro da el mismo precio que el ultimo cruce, asi que las
# dos versiones del resultado son la misma cifra y lo que se prueba sigue siendo la tasa, no el precio de partida.
LIBROS = """
INSERT INTO signal_execution_snapshot
SELECT observation_id, 'binance', 'valid', NULL, reference_price FROM signal_observation;
"""

# 150 bloques de una hora con dos senales y dos neutrales cada uno (la siembra de K95): arco de 149 h -> ventana de 6 d.
SENALES = """
INSERT INTO signal_observation
SELECT h * 4 + k, 'BTCUSDT_PERP.A', true, (ARRAY['long','short','neutral','neutral'])[k + 1], k < 2,
       50000 + 40 * sin(h) + 7 * k * cos(h * 3), t, date_trunc('minute', t)
FROM generate_series(2, 151) h, generate_series(0, 3) k,
     LATERAL (SELECT date_trunc('hour', now()) - make_interval(hours => h) + interval '10 min' AS t) x;
INSERT INTO signal_outcome
SELECT o.observation_id, 'evaluated', 60, o.reference_price * (1 + 0.001 * sin(o.observation_id)),
       0.05 * cos(o.observation_id), 0.03 * sin(o.observation_id * 2), o.observed_at
FROM signal_observation o;
""" + LIBROS

DAILY = """
INSERT INTO public.ohlcv (ts, symbol, interval, open, high, low, close, volume, buy_volume, tx, btx)
SELECT d::timestamptz, 'BTCUSDT_PERP.A', 'daily', c, c * 1.01, c * 0.99, c, 1000, 500, 10, 5
FROM generate_series($1::date, $2::date, interval '1 day') d,
     LATERAL (SELECT 50000 + 3000 * sin(extract(epoch FROM d) / 86400 / 7) AS c) x
WHERE NOT (d::date = ANY($3::date[]))
"""


@pytest.fixture
async def conn(monkeypatch):
    dsn = os.environ.get("TEST_DATABASE_URL")
    if not dsn:
        pytest.skip("TEST_DATABASE_URL is not configured")
    c = await asyncpg.connect(dsn, server_settings={"timezone": "UTC"})  # el pool de la API va en UTC (app/db.py)
    tx = c.transaction()
    await tx.start()
    esquema = f"l8_{uuid.uuid4().hex[:10]}"
    await c.execute(f"CREATE SCHEMA {esquema}; SET LOCAL search_path = {esquema}, public;" + TABLAS.format(e=esquema, regla=SCALP_SIGNAL_LOGIC_VERSION))
    monkeypatch.setattr(contexto, "_BASE_RATE_CACHE", {})
    monkeypatch.setattr(comun, "_PERSISTENCIA_CACHE", {})
    # un solo instante para app/ y para la base, el de esta transaccion: es tambien el de su CURRENT_DATE
    await RelojFijo(monkeypatch, await c.fetchval("SELECT now()")).en(c)
    try:
        yield c
    finally:
        await tx.rollback()
        await c.close()


async def _hoy(c) -> date:
    return await c.fetchval("SELECT current_date")


async def _daily(c, desde: date, hasta: date, faltan: tuple[date, ...] = ()) -> None:
    await c.execute(DAILY, desde, hasta, list(faltan))


async def _estado(c) -> tuple[int, dict]:
    contexto._BASE_RATE_CACHE.clear()
    comun._PERSISTENCIA_CACHE.clear()

    @asynccontextmanager
    async def adquirir():
        yield c

    app = FastAPI()
    app.include_router(contexto.router)
    app.state.pool = SimpleNamespace(acquire=adquirir)
    contexto._BASE_RATE_FALLO.clear()
    await contexto.calcula_tasa_base(app.state.pool, BTC)  # CERT1-N1: la cuenta ya no la hace la peticion, la hace una tarea
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://l8") as cli:
        r = await cli.get("/api/dashboard/state", params={"symbol": "BTC"})
    return r.status_code, r.json()


# ----------------------------------------------------------------------------------------------------------- (a)
# Los datos de hallazgos/Z4/pruebas (apoyo.preparar_senales): una senal larga y una neutral en el mismo bloque.
async def _z4(c, *extra_obs) -> None:
    obs = [(1, "2026-12-10 12:10Z", "long", True), (2, "2026-12-10 12:11Z", "neutral", False), *extra_obs]
    for i, t, d, a in obs:
        await c.execute(
            "INSERT INTO signal_observation VALUES ($1, $2, true, $3, $4, 100000, $5::text::timestamptz, $5::text::timestamptz)",
            i, BTC, d, a, t)
    await c.execute("""
        INSERT INTO signal_outcome
        SELECT observation_id, 'evaluated', 60, 100000, CASE WHEN actionable THEN 0::float8 END, 0,
               observed_at + interval '1 min'
        FROM signal_observation""")
    await c.execute(LIBROS)


async def _tasa_z4(c, monkeypatch) -> dict:
    from datetime import datetime

    class Reloj(datetime):
        @classmethod
        def now(cls, tz=None):
            return datetime(2026, 12, 15, 10, tzinfo=tz)

    monkeypatch.setattr(contexto, "datetime", Reloj)
    contexto._BASE_RATE_CACHE.clear()
    return await contexto.signal_base_rate(c, BTC)


async def test_a_z4_12_sin_historia_diaria_se_conserva_la_tasa_sin_alcance(conn, monkeypatch):
    await _z4(conn)
    r = await _tasa_z4(conn, monkeypatch)  # antes: DivisionByZeroError
    # SEN-1: un bloque son «pocos casos» y la tarjeta no lo da por medido; las cifras y el alcance siguen en la respuesta.
    assert not r["available"] and r["lectura_codigo"] == "pocos_casos" and not r["alcance"]["available"]
    assert r["alcance"]["motivo"] == "sin dato: ohlcv daily sin el cierre de 2026-12-10 o el de 2026-12-11"


async def test_a_z4_13_con_cero_ventaja_y_sin_estadistico_no_se_afirma_ventaja_medible(conn, monkeypatch):
    await _z4(conn)
    await _daily(conn, date(2026, 12, 10), date(2026, 12, 11))
    r = await _tasa_z4(conn, monkeypatch)
    assert r["n_efectiva"] == 1 and r["t_neta"] is None
    assert r["ventaja_neta_pct"] == r["coste_entrada_pct"] == 0
    assert r["lectura"].startswith("pocos casos: 1 bloques") and not r["available"]  # SEN-1; antes «sin dato»: tampoco ventaja


async def test_a_z4_25_no_se_publica_un_retorno_de_dos_dias_como_un_dia(conn, monkeypatch):
    await _z4(conn, (3, "2026-12-11 12:11Z", "neutral", False))
    await _daily(conn, date(2026, 12, 10), date(2026, 12, 12), faltan=(date(2026, 12, 11),))
    alcance = (await _tasa_z4(conn, monkeypatch))["alcance"]
    assert not alcance["available"], alcance  # antes: available, 1 dia y +10 % (el retorno de dos dias)
    assert alcance["motivo"].startswith("sin dato")


# ----------------------------------------------------------------------------------------------------------- (b)
async def test_b_daily_atrasado_da_200_con_el_alcance_sin_dato_y_el_resto_igual(conn, monkeypatch):
    hoy = await _hoy(conn)
    await _daily(conn, hoy - timedelta(days=90), hoy - timedelta(days=3))  # sin el cierre de arco_desde + 6
    await conn.execute(SENALES)
    codigo, con = await _estado(conn)  # antes: 500 (DivisionByZeroError)
    assert codigo == 200, con
    tb = con["signal_base_rate"]
    assert tb["available"] and tb["n_efectiva"] == 150 and not tb["alcance"]["available"]
    assert tb["alcance"]["motivo"].startswith("sin dato: ohlcv daily sin el cierre de ")
    # el resto del estado, el mismo que con la tasa base fuera del camino (un sustituto que no toca la base)
    async def sustituto(c, symbol):
        return {"sustituto": True, "as_of": "2026-12-25T10:00:00+00:00"}

    monkeypatch.setattr(contexto, "signal_base_rate", sustituto)
    codigo, sin = await _estado(conn)
    assert codigo == 200 and sin["signal_base_rate"] == {"sustituto": True, "as_of": "2026-12-25T10:00:00+00:00"}
    resto = [k for k in con if k != "signal_base_rate"]
    assert resto == [k for k in sin if k != "signal_base_rate"] and len(resto) == 8
    assert {k: con[k] for k in resto} == {k: sin[k] for k in resto}  # con el reloj parado, tambien los as_of
    assert con["barriers"] and con["market_memory"]  # hay daily: el resto no es un estado vacio


async def test_b_si_la_tasa_base_falla_ese_bloque_dice_sin_dato_y_el_resto_se_sirve(conn, monkeypatch):
    hoy = await _hoy(conn)
    await _daily(conn, hoy - timedelta(days=90), hoy)
    await conn.execute(SENALES)
    codigo, sano = await _estado(conn)
    assert codigo == 200 and sano["signal_base_rate"]["available"]
    monkeypatch.setattr(contexto, "BASE_RATE_SQL", "SELECT $1::text, $2::timestamptz, $3::timestamptz, 1/($4::int - $4)")
    codigo, roto = await _estado(conn)
    assert codigo == 200, roto
    assert roto["signal_base_rate"] == {"available": False, "motivo": "sin dato: la consulta fallo (DivisionByZeroError)"}
    resto = [k for k in sano if k != "signal_base_rate"]
    assert {k: roto[k] for k in resto} == {k: sano[k] for k in resto}


# ----------------------------------------------------------------------------------------------------------- (c)
async def test_c_una_fecha_que_falta_en_daily_no_estira_ninguna_ventana(conn):
    hoy = await _hoy(conn)
    desde, hueco = hoy - timedelta(days=90), hoy - timedelta(days=40)
    await _daily(conn, desde, hoy, faltan=(hueco,))
    await conn.execute(SENALES)
    tb = await contexto.signal_base_rate(conn, BTC)
    n = tb["alcance"]["dias_de_la_ventana"]
    assert tb["alcance"]["available"] and n == 6
    dias = {desde + timedelta(days=i) for i in range((hoy - desde).days + 1)} - {hueco}
    ventanas = sum(1 for d in dias if d + timedelta(days=n) in dias)
    # 90 cierres: 85 ventanas de 6 dias sin el hueco, menos la que empieza y la que acaba en el
    assert tb["alcance"]["ventanas_comparadas"] == ventanas == 83
    viejo = await conn.fetchrow(ALCANCE_LEAD_SQL, BTC, n, date.fromisoformat(tb["arco_desde"][:10]))
    assert viejo["ventanas"] == 84  # antes: 6 filas por delante, y las 6 que cruzaban el hueco median 7 dias


# ----------------------------------------------------------------------------------------------------------- (d)
@pytest.mark.parametrize(("t", "entrada", "lectura"), [
    (2.0, 0.05, "hay ventaja direccional medible ademas del coste de entrada"),
    (1.999, 0.05, "el coste de entrada se come la ventaja"),
    (-1.999, 0.05, "el coste de entrada se come la ventaja"),
    (-2.0, 0.05, "hay desventaja direccional medible ademas del coste de entrada"),
    (-3.0, 0.05, "hay desventaja direccional medible ademas del coste de entrada"),
    (None, 0.05, "sin dato: sin t_neta o sin coste de entrada que comparar"),
    (2.5, 0.0, "sin dato: sin t_neta o sin coste de entrada que comparar"),
    (0.5, -0.05, "el coste de entrada se come la ventaja"),
])
def test_d_la_frase_tiene_cuatro_salidas_y_sus_bordes(t, entrada, lectura):
    assert contexto.lectura_tasa_base(t, entrada) == lectura


# L8-R1: la RUTA publica el codigo corto junto a la frase (el panel decide por el, no por la frase). La fila de la
# tasa base sale fija de la consulta sustituida, con el t y el coste de cada caso.
FILA_FIJA_SQL = """
SELECT 150::bigint AS bloques, 300::bigint AS observaciones, 300::bigint AS pares_bloque_lado,
       0.01::numeric AS ventaja_bruta_pct, 0.001::numeric AS ventaja_neta_pct, {entrada}::numeric AS coste_entrada_pct,
       {entrada}::numeric AS coste_entrada_por_obs_pct, {t}::numeric AS t_neta,
       $2::timestamptz AS arco_desde, $3::timestamptz AS arco_hasta, $1::text AS s, $4::int AS h,
       300::bigint AS filas_resultado, 200::bigint AS filas_calculadas, 7::bigint AS filas_sin_libro
"""


@pytest.mark.parametrize(("t", "entrada", "codigo"), [
    ("2", "0.05", "ventaja"),
    ("1.999", "0.05", "se_come"),
    ("-1.999", "0.05", "se_come"),
    ("-2", "0.05", "desventaja"),
    ("NULL", "0.05", "sin_dato"),
    ("2.5", "0", "sin_dato"),
])
async def test_d_la_ruta_da_el_codigo_de_cada_salida(conn, monkeypatch, t, entrada, codigo):
    monkeypatch.setattr(contexto, "BASE_RATE_SQL", FILA_FIJA_SQL.format(t=t, entrada=entrada))
    status, estado = await _estado(conn)
    assert status == 200, estado
    tb = estado["signal_base_rate"]
    assert tb["available"] and tb["lectura_codigo"] == codigo
    # L56-R: la frase de siempre y, detras, con que version del resultado se midio y con cuantas filas. SEN-1: y con que regla.
    assert tb["lectura"] == contexto.LECTURAS_TASA_BASE[codigo] + f" · regla {SCALP_SIGNAL_LOGIC_VERSION}, aun sin observaciones" + (
        " · resultado version 2, desde el punto medio de Binance: 300 filas, 100 guardadas y 200 calculadas sobre filas "
        "de la version 1; 7 sin libro valido de Binance, no evaluables"
        f" · calculado el {tb['as_of'][:10]} {tb['as_of'][11:16]} UTC")  # CERT1-N1: y a que hora se conto
    assert sorted(contexto.LECTURAS_TASA_BASE) == ["desventaja", "se_come", "sin_dato", "ventaja"]


# ----------------------------------------------------------------------------------------------------------- (e)
async def test_e_con_el_daily_completo_el_alcance_por_fecha_es_el_de_antes(conn):
    hoy = await _hoy(conn)
    await _daily(conn, hoy - timedelta(days=90), hoy)
    await conn.execute(SENALES)
    tb = await contexto.signal_base_rate(conn, BTC)
    assert tb["available"] and tb["alcance"]["available"] and tb["alcance"]["ventanas_comparadas"] == 85
    args = (BTC, tb["alcance"]["dias_de_la_ventana"], date.fromisoformat(tb["arco_desde"][:10]))
    assert dict(await conn.fetchrow(contexto.BASE_RATE_ALCANCE_SQL, *args)) == dict(
        await conn.fetchrow(ALCANCE_LEAD_SQL, *args))
