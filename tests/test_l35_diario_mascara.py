"""L35 (Z4-10 y Z4-11) · /api/daily enmascara ANTES de concluir, y cada campo solo con los huecos de SUS fuentes.

Z4-10: la clasificacion del flujo, la respuesta del precio, la racha y la lectura rapida salian de cifras que la misma
respuesta ponia a null. Z4-11: un hueco de velas (ohlcv_1min) borraba tambien cvd_fut_2v_usd y cvd_diff_2v_usd, que
salen de futures_trades_agg y spot_trades_agg.
"""

from __future__ import annotations

import os
import random
import re
from contextlib import asynccontextmanager
from datetime import date, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

import asyncpg
import pytest

from app import daily_agg
from app.data_gaps import ACUMULADOS_DIARIO, FUENTES_DIARIO
from app.metrics import session_bounds
from app.rutas import comun, estructura

SIMBOLO = "BTCUSDT_PERP.A"
SESIONES = [date(2026, 12, d) for d in range(6, 12)]
ULTIMA = SESIONES[-1]
MINUTO = timedelta(minutes=1)
# (spot, futuros de velas, futuros de dos mercados, apertura, cierre): la penultima es una defensa (venden los dos y el
# precio no cae) y la ultima, compra fuerte de los dos con subida
VALORES = [(100.0, 300.0, 400.0, 100.0, 101.0), (-200.0, 500.0, 600.0, 101.0, 100.0), (300.0, -100.0, -150.0, 100.0, 102.0),
           (400.0, 200.0, 250.0, 102.0, 103.0), (-900.0, -700.0, -800.0, 103.0, 104.0), (1000.0, 3000.0, 4000.0, 100.0, 101.0)]

SIN_FUENTE = {  # lo que identifica la fila o cuenta su cobertura: no es una cifra que un hueco invalide
    "session_date", "symbol", "cvd_fut_2v_minutes", "session_coverage_version", "session_expected_minutes",
    "futures_ohlcv_minutes", "spot_2v_minutes", "session_expected_5m_samples", "oi_5m_samples", "funding_5m_samples",
    "liquidation_coverage_version", "liquidation_observed_at", "liquidation_source_start_at",
    "liquidation_source_cutoff_at", "created_at", "updated_at",
}


def campos_de(*feeds: str) -> set[str]:
    return {c for c, fuentes in FUENTES_DIARIO.items() if set(fuentes) & set(feeds)}


@asynccontextmanager
async def base():
    dsn = os.environ.get("TEST_DATABASE_URL")
    if not dsn:
        pytest.skip("TEST_DATABASE_URL no configurada")
    conn = await asyncpg.connect(dsn, server_settings={"timezone": "UTC"})
    tr = conn.transaction()
    await tr.start()
    try:
        await conn.execute("DELETE FROM daily_session_agg")
        await conn.execute("DELETE FROM data_gap")
        yield conn
    finally:
        await tr.rollback()
        await conn.close()


async def siembra(conn, sesiones=SESIONES, valores=VALORES) -> None:
    await conn.executemany(
        """INSERT INTO daily_session_agg(session_date,symbol,cvd_spot_usd,cvd_fut_usd,cvd_fut_2v_usd,price_open,price_close,
             price_high,price_low,inst_delta_usd,volume_usd,oi_open,oi_close,fr_avg,long_liq_usd,short_liq_usd,
             cvd_fut_2v_minutes,session_expected_minutes,futures_ohlcv_minutes)
           VALUES($1,$2,$3,$4,$5,$6::float8,$7::float8,$7::float8+2,$6::float8-2,7,1e6,500,510,0.01,1,2,1440,1440,1439)""",
        [(s, SIMBOLO, *v) for s, v in zip(sesiones, valores, strict=True)])


async def hueco(conn, inicio: datetime, fin: datetime, feed="ohlcv_1min", exchange="binance", market="perpetual",
                symbol=SIMBOLO, status="unresolved") -> None:
    await conn.execute(
        """INSERT INTO data_gap(feed,feed_class,exchange,market,symbol,granularity,start_ts,end_ts,evidence_type,
             detection_reason,detection_source,status,resolved_at,recovered_at)
           VALUES($1,'event_stream',$2,$3,$4,'1min',$5,$6,'source_failure','plantado','prueba',$7::text,
                  CASE WHEN $7::text<>'unresolved' THEN now() END, CASE WHEN $7::text='recovered' THEN now() END)""",
        feed, exchange, market, symbol, inicio, fin, status)


async def pide(conn, days: int = 60) -> dict:
    @asynccontextmanager
    async def adquirir():
        yield conn

    peticion = SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(pool=SimpleNamespace(acquire=adquirir))),
                               query_params={})
    return await estructura.daily(peticion, "BTC", days=days)


def fila(r: dict, sesion: date) -> dict:
    return next(f for f in r["rows"] if f["session_date"] == sesion)


def dentro(sesion: date, minutos: int = 90) -> tuple[datetime, datetime]:
    inicio = session_bounds(sesion)[0] + minutos * MINUTO
    return inicio, inicio + MINUTO


PERCENTILES = ("cvd_spot_percentile", "cvd_diff_percentile")


def anulados(limpia: dict, r: dict, sesion: date) -> set[str]:
    """Los campos que cambian en esa fila; todo cambio tiene que ser a null o a 'sin_dato'."""
    a, b = fila(limpia, sesion), fila(r, sesion)
    # REV-3: el orden de las demas se hace sin la sesion callada, asi que su percentil se mueve sin que nada lo anule
    cambian = {c for c in a if a[c] != b[c] and not (c in PERCENTILES and b[c] is not None)}
    assert all(b[c] is None or b[c] == "sin_dato" for c in cambian), {c: b[c] for c in cambian}
    return cambian


# ---- Z4-10 ----------------------------------------------------------------------------------------------------------
async def test_z4_10_nada_de_la_respuesta_concluye_con_lo_que_la_fila_calla():
    async with base() as conn:
        await siembra(conn)
        limpia = await pide(conn)
        assert (limpia["quick_read"]["available"], fila(limpia, ULTIMA)["flow_direction"]) == (True, "ambos_compran")
        await hueco(conn, *dentro(ULTIMA))
        r = await pide(conn)
        f = fila(r, ULTIMA)
        assert f["price_chg_pct"] is None and f["cvd_fut_usd"] is None
        assert (f["flow_direction"], f["price_response"]) == ("sin_dato", "sin_dato")
        assert r["quick_read"] == {"available": False, "as_of": str(ULTIMA),
                                   "reason": "La última sesión no tiene CVD spot, futuros, precio y percentil completos."}
        assert r["streak"] == limpia["streak"] == 1  # la racha es del contado, que esta entero
        assert set(r) == set(limpia) and set(f) == set(fila(limpia, ULTIMA))  # ninguna clave nueva
        assert r["data_gaps"]["status"] == "declared"


async def test_z4_10_una_defensa_con_hueco_no_sostiene_una_posible_reversion():
    async with base() as conn:
        await siembra(conn)
        antes = (await pide(conn))["quick_read"]
        assert antes["state"] == "confirmando" and str(SESIONES[-2]) in antes["interpretation"]
        await hueco(conn, *dentro(SESIONES[-2]))
        despues = (await pide(conn))["quick_read"]
        assert despues["available"] is True and despues["state"] == "demanda"
        assert despues["metrics"] == antes["metrics"]  # la ultima sesion, sin hueco, conserva sus cifras


async def test_z4_10_la_racha_se_corta_en_la_sesion_de_contado_con_hueco():
    async with base() as conn:
        await siembra(conn, valores=[(100.0 + i, *VALORES[-1][1:]) for i in range(6)])
        assert (await pide(conn))["streak"] == 6
        await hueco(conn, *dentro(SESIONES[2]), feed="spot_trades", market="spot", symbol="BTC", exchange="combined")
        assert (await pide(conn))["streak"] == 3
        await hueco(conn, *dentro(ULTIMA), feed="spot_trades", market="spot", symbol="BTC", exchange="bybit")
        r = await pide(conn)
        assert r["streak"] is None and r["quick_read"]["available"] is False  # null: 0 seria una sesion plana (LR7-R)


# ---- Z4-11 ----------------------------------------------------------------------------------------------------------
async def test_z4_11_un_hueco_de_velas_no_borra_las_series_de_dos_mercados():
    async with base() as conn:
        await siembra(conn)
        await hueco(conn, *dentro(ULTIMA))
        f = fila(await pide(conn), ULTIMA)
        assert (f["cvd_fut_2v_usd"], f["cvd_diff_2v_usd"]) == (4000.0, -3000.0)


HUECOS = {  # caso: (hueco, feeds cuyos campos se anulan)
    "velas": ({}, ("ohlcv_1min",)),
    "futuros_dos_mercados": ({"feed": "futures_trades", "exchange": "combined"}, ("futures_trades",)),
    "futuros_bybit": ({"feed": "futures_trades", "exchange": "bybit"}, ("futures_trades",)),
    "contado": ({"feed": "spot_trades", "market": "spot", "symbol": "BTC"}, ("spot_trades",)),
    # de otro: otro simbolo, otra bolsa, otro mercado, o el contado apuntado con el simbolo del perpetuo
    "velas_de_eth": ({"symbol": "ETHUSDT_PERP.A"}, ()),
    "velas_de_bybit": ({"exchange": "bybit"}, ()),
    "contado_de_eth": ({"feed": "spot_trades", "market": "spot", "symbol": "ETH"}, ()),
    "velas_de_5min": ({"feed": "ohlcv_5min"}, ()),
    "oi": ({"feed": "open_interest_5min"}, ("open_interest_5min",)),  # L35-M: el OI y el funding, con su feed
    "funding": ({"feed": "funding_rate"}, ("funding_rate",)),
    # el canal en directo, no el historico de 5 min del que sale el total de la sesion
    "liquidaciones": ({"feed": "liquidations"}, ()),
}


@pytest.mark.parametrize("caso", HUECOS)
async def test_z4_11_cada_hueco_anula_los_campos_de_su_fuente_y_ninguno_mas(caso):
    donde, feeds = HUECOS[caso]
    async with base() as conn:
        await siembra(conn)
        limpia = await pide(conn)
        sesion = SESIONES[2]
        await hueco(conn, *dentro(sesion), **donde)
        r = await pide(conn)
        assert anulados(limpia, r, sesion) == campos_de(*feeds)
        for otra in SESIONES:
            if otra != sesion:  # las siguientes solo pierden los acumulados; las anteriores, nada
                esperado = campos_de(*feeds) & set(ACUMULADOS_DIARIO) if otra > sesion else set()
                assert anulados(limpia, r, otra) == esperado, otra


# ---- la tabla campo -> fuentes ----------------------------------------------------------------------------------------
async def test_todo_campo_servido_esta_en_la_tabla_o_no_es_una_cifra():
    async with base() as conn:
        await siembra(conn)
        servidos = set((await pide(conn))["rows"][0])
        assert servidos == set(FUENTES_DIARIO) | SIN_FUENTE and not set(FUENTES_DIARIO) & SIN_FUENTE
        assert set(ACUMULADOS_DIARIO) == {c for c in servidos if c.startswith("cumulative_")}


FEED_DE_TABLA = {"ohlcv": "ohlcv_1min", "futures_trades_agg": "futures_trades", "spot_trades_agg": "spot_trades",
                 "open_interest": "open_interest_5min", "funding_rate": "funding_rate", "liquidations": "liquidations"}
COLUMNA = {  # alias de SESSION_QUERY -> columna de daily_session_agg
    "cvd_fut": "cvd_fut_usd", "cvd_fut_2v": "cvd_fut_2v_usd", "cvd_spot": "cvd_spot_usd", "inst_delta": "inst_delta_usd",
    "long_liq": "long_liq_usd", "short_liq": "short_liq_usd"}


async def test_la_tabla_es_la_de_session_query_y_la_del_esquema():
    # lo que se lee: cada CTE de SESSION_QUERY lee UNA tabla, y sus alias son columnas
    leidas: dict[str, tuple[str, ...]] = {}
    # CAP-6: el flujo de dos mercados va por partes; fut2v y spot suman los minutos que salen de la fila de su tabla o, corta, de orderflow
    de = {"fut2v_minutos": "futures_trades_agg", "spot_minutos": "spot_trades_agg"}
    for nombre, cuerpo in re.findall(r"\b(\w+) AS \(\n(.*?)\n\)", daily_agg.SESSION_QUERY, re.S):
        if nombre.startswith(("fut2v_", "spot_")):
            continue
        (tabla,) = {de.get(t, t) for t in re.findall(r"\bFROM (\w+)", cuerpo)}  # REV4-N1: inst la lee dos veces (la suma y podado)
        for alias in re.findall(r"\bAS (\w+)", cuerpo):
            leidas[COLUMNA.get(alias, alias)] = (FEED_DE_TABLA[tabla],)
    assert set(leidas.values()) == {(f,) for f in FEED_DE_TABLA.values()}
    for campo in set(leidas) & set(FUENTES_DIARIO):
        assert FUENTES_DIARIO[campo] == leidas[campo], campo
    # lo que genera el esquema: las fuentes de una columna GENERATED son las de sus operandos
    async with base() as conn:
        generadas = dict(await conn.fetch(
            "SELECT column_name, generation_expression FROM information_schema.columns WHERE table_schema='public'"
            " AND table_name='daily_session_agg' AND is_generated='ALWAYS'"))
    assert set(generadas) == {"cvd_diff_usd", "cvd_diff_2v_usd", "price_chg_pct", "oi_chg_usd"}
    for campo, expresion in generadas.items():
        operandos = set(re.findall(r"[a-z]\w+", expresion)) & set(leidas)
        assert operandos and set(FUENTES_DIARIO[campo]) == {f for o in operandos for f in leidas[o]}, campo
    # lo que calcula daily_data
    de = FUENTES_DIARIO
    assert set(de["cumulative_diff"]) == set(de["cvd_diff_percentile"]) == set(de["cvd_diff_usd"])
    assert de["cumulative_spot"] == de["cvd_spot_percentile"] == de["cvd_spot_usd"]
    assert set(de["flow_direction"]) == set(de["cvd_spot_usd"]) | set(de["cvd_fut_usd"])
    assert set(de["price_response"]) == set(de["flow_direction"]) | set(de["price_chg_pct"])


# ---- las cinco clases ---------------------------------------------------------------------------------------------------
async def test_ausente_sin_filas_sin_hueco_y_cero_medido():
    async with base() as conn:
        vacia = await pide(conn)
        assert vacia["rows"] == [] and vacia["streak"] is None and vacia["data_gaps"]["status"] == "no_data"
        assert vacia["quick_read"] == {"available": False, "reason": "No hay sesiones cerradas para interpretar."}
        # un cero medido es neutral; el mismo cero con hueco no se sabe, y no es ni cero ni neutral
        await siembra(conn, valores=[*VALORES[:-1], (1000.0, 0.0, 4000.0, 100.0, 101.0)])
        f = fila(await pide(conn), ULTIMA)
        assert (f["cvd_fut_usd"], f["flow_direction"], f["price_response"]) == (0.0, "neutral", "neutral")
        await hueco(conn, *dentro(ULTIMA))
        f = fila(await pide(conn), ULTIMA)
        assert (f["cvd_fut_usd"], f["flow_direction"], f["price_response"]) == (None, "sin_dato", "sin_dato")


async def test_sin_huecos_la_mascara_no_toca_nada():
    async with base() as conn:
        await siembra(conn)
        r = await pide(conn)
        r.pop("data_gaps")
        assert r == await comun.daily_data(conn, SIMBOLO, 60)


async def test_tarde_el_hueco_recuperado_devuelve_la_cifra_y_el_irrecuperable_no():
    async with base() as conn:
        await siembra(conn)
        limpia = await pide(conn)
        await hueco(conn, *dentro(ULTIMA), status="recovered")
        assert await pide(conn) == limpia
        await hueco(conn, *dentro(ULTIMA, 91), status="unrecoverable")
        assert anulados(limpia, await pide(conn), ULTIMA) == campos_de("ohlcv_1min")


async def test_repetidos_anidados_y_en_desorden_dan_la_misma_respuesta():
    async with base() as conn:
        await siembra(conn)
        await hueco(conn, *dentro(SESIONES[3]))
        await hueco(conn, *dentro(ULTIMA))
        una = await pide(conn)
        inicio = session_bounds(ULTIMA)[0]
        for k in random.Random(35).sample(range(80), 80):  # 80 filas anidadas, como las del 2026-08-14, barajadas
            await hueco(conn, inicio + k * MINUTO, inicio + 91 * MINUTO)
        muchas = await pide(conn)
        assert muchas["rows"] == una["rows"] and muchas["quick_read"] == una["quick_read"]
        assert muchas["streak"] == una["streak"]
    async with base() as conn:  # las sesiones escritas en otro orden
        pares = random.Random(35).sample(list(zip(SESIONES, VALORES, strict=True)), 6)
        await siembra(conn, *zip(*pares, strict=True))
        await hueco(conn, *dentro(ULTIMA))
        await hueco(conn, *dentro(SESIONES[3]))
        otra = await pide(conn)
        quita = {"created_at", "updated_at"}
        assert [{k: v for k, v in f.items() if k not in quita} for f in otra["rows"]] == [
            {k: v for k, v in f.items() if k not in quita} for f in una["rows"]]


@pytest.mark.parametrize("sesion", [date(2026, 12, 9), date(2026, 11, 1), date(2026, 3, 8)])  # 24 h, 25 h y 23 h
async def test_borde_exacto_un_microsegundo_a_cada_lado(sesion):
    un = timedelta(microseconds=1)
    inicio, fin = session_bounds(sesion)
    for a, b, toca in ((inicio - MINUTO, inicio, False), (inicio - MINUTO, inicio + un, True),
                       (fin, fin + MINUTO, False), (fin - un, fin + MINUTO, True)):
        async with base() as conn:
            await siembra(conn, [sesion], VALORES[-1:])
            limpia = await pide(conn)
            await hueco(conn, a, b)
            r = await pide(conn)
            assert anulados(limpia, r, sesion) == (campos_de("ohlcv_1min") if toca else set()), (a, b)
            assert r["quick_read"]["available"] is (not toca)


def test_nadie_lee_las_filas_diarias_sin_la_mascara():
    """LR5 (AUD-LR3, 5): /api/setup, /api/dashboard/state y /api/ai/context las leian tal cual. Lo que cambia, en
    tests/test_lr5_diario.py; aqui, que quien llame a daily_data la aplique antes de leer nada."""
    raiz = Path(comun.__file__).parents[1]
    codigo = {f: (raiz / f).read_text(encoding="utf-8") for f in ("rutas/estructura.py", "rutas/contexto.py", "ai_context.py")}
    llamadas = {f: re.findall(r"= await daily_data\(([^)]*)\)", x) for f, x in codigo.items()}
    assert llamadas == {"rutas/estructura.py": ["conn, selected, days, through_session_date, enmascara", "conn, selected, 60"],
                        "rutas/contexto.py": ["conn, selected, 730"], "ai_context.py": ["conn, symbol, 730"]}
    assert [len(re.findall(r"await enmascara_para_leer\(", x)) for x in codigo.values()] == [1, 1, 1]
