"""L75 · SIN DATO, LA RESPUESTA DICE QUE NO HAY DATO: ni 0, ni «neutral», ni un voto.

Cada funcion de la tabla de L69 con: nada, una serie de las N, todas menos una, todas; una serie que existe pero es vieja
(con el borde exacto); y los ceros de verdad, que siguen siendo 0. Las que leen SQL, contra Postgres, en una transaccion
que se deshace.
"""

from __future__ import annotations

import logging
import os
from contextlib import asynccontextmanager
from datetime import UTC, date, datetime, timedelta
from types import SimpleNamespace

import asyncpg
import pytest
from test_l26_swing_medido import _bloques
from test_l26v_veredicto_postgres import conn as base_diaria  # noqa: F401 - la fixture

from app import ai_context, daily_agg, scalp_collector, scalp_logic
from app.bot import estructura as bot
from app.config import WS_SYMBOL_MAP
from app.external_macro import _pillar, _state, align_with_internal, build_external_macro_context
from app.rango import _pruebas, _veredicto
from app.rutas import scalp as rutas_scalp
from app.scalp_logic import (
    TRADING_PROFILES,
    _acuerdo,
    _structure_layer,
    compute_scalp_summary,
    compute_swing_score,
    funding_context,
    macro_context,
    market_structure,
    passive_flow,
    profile_view,
    trend_matrix,
)

BTC = "BTCUSDT_PERP.A"
CORTE = datetime(2026, 12, 9, 16, tzinfo=UTC)
MIN, HORA, DIA = timedelta(minutes=1), timedelta(hours=1), timedelta(days=1)
AYER = CORTE.date() - DIA


@pytest.fixture
async def conn():
    dsn = os.environ.get("TEST_DATABASE_URL")
    if not dsn:
        pytest.skip("TEST_DATABASE_URL is not configured")
    c = await asyncpg.connect(dsn)
    t = c.transaction()
    await t.start()
    try:
        await c.execute("SET LOCAL TIME ZONE 'UTC'")
        for tabla in ("ohlcv", "daily_session_agg", "liquidations", "open_interest", "funding_rate", "predicted_funding_rate"):
            await c.execute(f"DELETE FROM {tabla}")  # noqa: S608 - nombres fijos de esta prueba
        await c.execute("INSERT INTO market_assets(base_asset) VALUES('BTC') ON CONFLICT DO NOTHING")
        await c.execute("INSERT INTO symbols(symbol,base_asset) VALUES($1,'BTC') ON CONFLICT DO NOTHING", BTC)
        yield c
    finally:
        await t.rollback()
        await c.close()


async def _velas(c, desde: datetime, hasta: datetime, sube: float = 0.0) -> None:
    """Una vela por minuto en [desde, hasta]; `sube`, lo que gana el precio cada minuto."""
    n = int((hasta - desde) / MIN) + 1
    await c.executemany(
        "INSERT INTO ohlcv(ts,symbol,interval,open,high,low,close,volume,buy_volume,tx,btx) "
        "VALUES($1,$2,'1min',$3,$3,$3,$3,1,0.5,1,1)", [(desde + k * MIN, BTC, 100 + k * sube) for k in range(n)])


async def _sesiones(c, n: int, sube: float = 1.0, cvd: float = 1.0, hasta: date = AYER) -> None:
    await c.executemany(
        "INSERT INTO daily_session_agg(session_date,symbol,cvd_spot_usd,cvd_fut_usd,inst_delta_usd,price_open,price_close) "
        "VALUES($1,$2,$3,1,1,$4,$4)", [(hasta - k * DIA, BTC, cvd, 100 + (n - k) * sube) for k in range(n)])


def _sesgos(r: dict) -> dict:
    return {t: x["bias"] for t, x in r["timeframes"].items()}


# ------------------------------------------------------------------------------------------ fila 4 · marcos y perfil
@pytest.mark.parametrize(("sesgos", "dice"), [
    ([None, None, None], None),                       # nada
    (["alcista", None, None], None),                  # una de tres: no se sabe si coinciden
    (["neutral", None, None], "mixto"),               # con un neutral ya no pueden coincidir
    (["alcista", "alcista", None], None),             # todas menos una
    (["alcista", "bajista", None], "mixto"),          # las medidas ya discrepan
    (["alcista"] * 3, "alcista"), (["bajista"] * 3, "bajista"), (["neutral"] * 3, "mixto"),
    (["alcista", "alcista", "neutral"], "mixto"), ([], None)])
def test_acuerdo(sesgos, dice):
    assert _acuerdo(sesgos) == dice


async def test_marcos_sin_nada(conn):
    r = await trend_matrix(conn, BTC, CORTE)
    assert set(_sesgos(r).values()) == {None} and r["medium_term_alignment"] is None
    assert {(x["votes_up"], x["votes_down"]) for x in r["timeframes"].values()} == {(0, 0)}
    assert "Nunca es null" not in r["bias_method"]


async def test_marcos_con_solo_las_sesiones_diarias(conn):
    await _sesiones(conn, 40)
    r = await trend_matrix(conn, BTC, CORTE)
    s = _sesgos(r)
    assert s["1d"] == s["3d"] == "alcista"
    assert {s[t] for t in ("15m", "1h", "4h", "8h")} == {None}
    assert r["medium_term_alignment"] is None  # uno de tres: ni «alcista» ni «mixto»


async def test_marcos_con_todo_menos_las_diarias_y_con_todo(conn):
    await _velas(conn, CORTE - 10 * HORA, CORTE - MIN, sube=0.01)
    r = await trend_matrix(conn, BTC, CORTE)
    s = _sesgos(r)
    assert {s[t] for t in ("15m", "1h", "4h", "8h")} == {"alcista"} and s["1d"] is None
    assert r["medium_term_alignment"] is None
    await _sesiones(conn, 40)
    assert (await trend_matrix(conn, BTC, CORTE))["medium_term_alignment"] == "alcista"


async def test_un_precio_plano_medido_si_es_neutral(conn):
    await _velas(conn, CORTE - 10 * HORA, CORTE - MIN)
    r = await trend_matrix(conn, BTC, CORTE)
    assert {_sesgos(r)[t] for t in ("15m", "1h", "4h", "8h")} == {"neutral"}
    assert r["timeframes"]["4h"]["momentum_pct"] == 0.0
    assert r["medium_term_alignment"] == "mixto"  # 4h y 8h neutrales: con el 1d que sea, no coinciden


@pytest.mark.parametrize(("ultima", "sesgo_15m", "momento"), [
    (CORTE - 3 * DIA, None, None),       # existe, y es de hace tres dias
    (CORTE - 15 * MIN, None, None),      # la que abre la ventana es la referencia, no una vela de dentro
    (CORTE - 14 * MIN, None, None),      # de dentro, pero LEC-1 (REV1-N4): con mas de tres minutos ya no es el precio de ahora
    (CORTE - 3 * MIN, "alcista", 0.113)])  # la mas vieja que lo es
async def test_la_vela_vieja_no_vota_y_el_borde_es_exacto(conn, ultima, sesgo_15m, momento):
    await _velas(conn, ultima - 10 * HORA, ultima, sube=0.01)
    r = await trend_matrix(conn, BTC, CORTE)
    x = r["timeframes"]["15m"]
    assert (x["bias"], x["momentum_pct"]) == (sesgo_15m, pytest.approx(momento, abs=0.005) if momento else None)
    if ultima < CORTE - DIA:
        assert set(_sesgos(r).values()) == {None}


def _marcos(**sesgos) -> dict:
    return {"timeframes": {t: {"bias": sesgos.get("m" + t), "flow_state": "sin_datos"} for t in ("15m", "1h", "4h", "8h", "1d", "3d")}}


@pytest.mark.parametrize("perfil", sorted(TRADING_PROFILES))
def test_perfil_sin_nada_no_cubre_ni_puntua(perfil):
    r = profile_view(_marcos(), [], perfil)
    assert (r["bias"], r["coverage_pct"], r["net_score"]) == ("sin_datos", 0.0, None)
    assert {c["measurable_timeframes"] for c in r["layers"].values()} == {0}
    assert {c["contribution"] for c in r["layers"].values()} == {None}


def test_perfil_un_marco_de_verdad_neutral_si_se_cuenta():
    uno = profile_view(_marcos(m4h="neutral"), [], "intradia")
    assert uno["layers"]["contexto"]["measurable_timeframes"] == 1 and uno["coverage_pct"] > 0
    dos = profile_view(_marcos(m4h="neutral", m1h="alcista"), [], "intradia")
    assert dos["layers"]["contexto"]["measurable_timeframes"] == 2 and dos["coverage_pct"] > uno["coverage_pct"]


# ------------------------------------------------------------------------------------------------ fila 6 · estructura
def test_capa_nada_un_cero_medido_y_un_voto():
    assert _structure_layer("micro", "x", {"cvd": None}, None, (None, None))["bias"] is None
    assert _structure_layer("micro", "x", {"cvd": None}, None, (None, 0.0))["bias"] == "neutral"
    assert _structure_layer("micro", "x", {"cvd": True, "px": None}, None, (5.0, None))["bias"] == "alcista"
    assert _structure_layer("micro", "x", {"cvd": True, "px": False}, None, (5.0, -1.0))["bias"] == "neutral"


async def test_estructura_nada_una_capa_y_el_cero_de_verdad(conn):
    r = await market_structure(conn, BTC, CORTE)
    assert [c["bias"] for c in r["layers"]] == [None, None, None] and r["alignment"] is None
    await _sesiones(conn, 40)
    r = await market_structure(conn, BTC, CORTE)
    assert [c["bias"] for c in r["layers"]] == [None, None, "alcista"] and r["alignment"] is None
    # Cero liquidaciones en una hora CUBIERTA (la fila esta y dice 0): medido, y no vota.
    await conn.execute("INSERT INTO liquidations(ts,symbol,interval,long_liq,short_liq) VALUES($1,$2,'5min',0,0)", CORTE - HORA, BTC)
    r = await market_structure(conn, BTC, CORTE)
    assert [c["bias"] for c in r["layers"]] == [None, "neutral", "alcista"] and r["alignment"] == "mixto"


async def test_estructura_con_velas_viejas_y_con_todas(conn):
    await _velas(conn, CORTE - 3 * DIA - 40 * HORA, CORTE - 3 * DIA, sube=0.01)
    assert [c["bias"] for c in (await market_structure(conn, BTC, CORTE))["layers"]] == [None, None, None]
    await _velas(conn, CORTE - 40 * HORA, CORTE - MIN, sube=0.01)
    await _sesiones(conn, 40)
    # Todas menos una: el precio de 4 h solo confirma al OI. Sin OI la capa media se midio (precio, pivotes) y no vota.
    r = await market_structure(conn, BTC, CORTE)
    assert [c["bias"] for c in r["layers"]] == ["alcista", "neutral", "alcista"] and r["alignment"] == "mixto"
    await conn.executemany("INSERT INTO open_interest(ts,symbol,interval,oi_open,oi_high,oi_low,oi_close) VALUES($1,$2,'5min',$3,$3,$3,$3)",
                           [(CORTE - 4 * HORA - 10 * MIN, BTC, 100.0), (CORTE - 10 * MIN, BTC, 110.0)])  # REV-1: a 4 h justas
    # PAN-2: con el precio de cada barra, que el OI se mide en monedas
    await conn.executemany("INSERT INTO ohlcv(ts, symbol, interval, open, high, low, close, volume, buy_volume, tx, btx) "
                           "VALUES($1,$2,'5min',100,100,100,100,1,0.5,1,1)", [(CORTE - 4 * HORA - 10 * MIN, BTC), (CORTE - 10 * MIN, BTC)])
    r = await market_structure(conn, BTC, CORTE)
    assert [c["bias"] for c in r["layers"]] == ["alcista"] * 3 and r["alignment"] == "alineado_alcista"


@pytest.mark.parametrize(("ultima", "micro", "mid"), [
    (CORTE - 15 * MIN, None, "neutral"), (CORTE - 14 * MIN, "alcista", "neutral"),
    (CORTE - 4 * HORA - MIN, None, None), (CORTE - 4 * HORA, None, "neutral")])
async def test_estructura_el_borde_de_cada_capa(conn, ultima, micro, mid):
    await _velas(conn, ultima - 40 * HORA, ultima, sube=0.01)
    assert [c["bias"] for c in (await market_structure(conn, BTC, CORTE))["layers"]][:2] == [micro, mid]


# ---------------------------------------------------------------------------------------------- fila 5 · flujo pasivo
VENTANAS = {"15m": 900, "1h": 3600, "4h": 14400, "8h": 28800}


def _flujos(monkeypatch, medidas, *, fut=0.0, spot=0.0, zona=True) -> None:
    """Las ventanas de `medidas` tienen el flujo completo en las dos patas; las demas, nada."""
    segundos = {VENTANAS[m] for m in medidas}

    async def futuros(_c, _t, _s, seg, _corte):
        return {"complete": True, "delta": fut, "volume": 1e7} if seg in segundos else {"complete": False}

    async def contado(_c, _ws, ventanas, _corte):
        return {lab: {"combined": {"complete": seg in segundos, "delta": spot if seg in segundos else None}} for lab, seg in ventanas}

    async def perfil(*_a):
        return {"session": {"poc": 100, "vah": 200, "val": 150}} if zona else None

    monkeypatch.setattr(scalp_logic, "_realtime_flow", futuros)
    monkeypatch.setattr(scalp_logic, "spot_flow_windows", contado)
    monkeypatch.setattr(scalp_logic, "volume_profile", perfil)


@pytest.mark.parametrize("medidas", [(), ("1h",), ("15m", "1h", "4h"), tuple(VENTANAS)])
async def test_pasivo_cuenta_solo_las_ventanas_medidas(conn, monkeypatch, medidas):
    await _velas(conn, CORTE - 10 * HORA, CORTE - MIN)
    _flujos(monkeypatch, medidas)
    r = await passive_flow(conn, BTC, CORTE)
    for h, x in r["horizons"].items():
        assert (x["reading"], x["absorption"], x["directional_ratio"]) == (("neutral", "ninguna", 0.0) if h in medidas else (None,) * 3)
        assert (x["confidence"] is None) == (h not in medidas)
    assert r["counts"] == {"reacumulacion_silenciosa": 0, "redistribucion_silenciosa": 0, "neutral": len(medidas)}
    assert r["summary"] == ("neutral" if medidas else None)


async def test_pasivo_una_absorcion_sin_area_de_valor_no_se_lee(conn, monkeypatch):
    await _velas(conn, CORTE - 10 * HORA, CORTE - MIN)
    _flujos(monkeypatch, VENTANAS, fut=-5e6, spot=5e6)
    con = await passive_flow(conn, BTC, CORTE)
    assert con["summary"] == "reacumulacion_silenciosa" and con["counts"]["reacumulacion_silenciosa"] == 4
    _flujos(monkeypatch, VENTANAS, fut=-5e6, spot=5e6, zona=False)
    sin = await passive_flow(conn, BTC, CORTE)
    assert {x["reading"] for x in sin["horizons"].values()} == {None} and sin["summary"] is None
    assert {x["absorption"] for x in sin["horizons"].values()} == {x["absorption"] for x in con["horizons"].values()}  # eso si se midio


# --------------------------------------------------------------------------------------------------- fila 2 · funding
async def _tasa(c, hace: timedelta, valor: float) -> None:
    ahora = datetime.now(UTC)
    ts = datetime.fromtimestamp(int(ahora.timestamp()) // 300 * 300, UTC) - hace
    await c.execute("INSERT INTO funding_rate(ts,symbol,interval,fr_open,fr_high,fr_low,fr_close) VALUES($1,$2,'5min',$3,$3,$3,$3)", ts, BTC, valor)


@pytest.mark.parametrize(("hace", "valor", "regimen"), [
    # PAN-1: la tasa base (0,01 % por 8 h) la paga el largo aunque nadie empuje; el sesgo empieza por encima de ella.
    (5 * MIN, 0.01, "longs pagan la tasa base (0.01 %) o menos: sin sesgo"), (5 * MIN, 0.0101, "longs pagan (sesgo largo apalancado)"),
    (5 * MIN, -0.01, "shorts pagan (sesgo corto)"),
    (5 * MIN, 0.0, "neutro"),                    # un cero cobrado es un cero
    # TAB-1 (F6): pasado el limite de su serie (15 min desde que empieza la barra) ya no es la actual: sin tasa ni regimen, pero con su hora
    (10 * MIN, 0.0, "neutro"), (15 * MIN + timedelta(minutes=5), 0.01, None), (8 * HORA - 5 * MIN, 0.0, None), (9 * DIA, 0.01, None)])
async def test_funding(conn, hace, valor, regimen):
    assert (await funding_context(conn, BTC))["regime"] is None
    await _tasa(conn, hace, valor)
    r = await funding_context(conn, BTC)
    assert (r["regime"], r["current_pct"]) == (regimen, None if regimen is None else valor) and r["current_ts"] is not None


# --------------------------------------------------------------------------------------------- fila 9 · tension macro
@pytest.mark.parametrize(("sesiones", "medida"), [(0, False), (1, False), (19, False), (20, True), (60, True)])
async def test_tension_solo_de_algun_percentil_medido(conn, sesiones, medida):
    if sesiones:
        await _sesiones(conn, sesiones)
    r = await macro_context(conn, BTC, as_of=CORTE)
    extremos = sum(m["regime"].startswith("extremo") for m in r["metrics"])
    assert r["sessions"] == sesiones and r["tension"] == (extremos if medida else None)


async def test_tension_un_cero_medido_es_cero(conn):
    # ciclo de cinco cierres: la ultima sesion cae a media tabla en todas las cifras que se miden
    n = 60
    await conn.executemany(
        "INSERT INTO daily_session_agg(session_date,symbol,cvd_spot_usd,cvd_fut_usd,inst_delta_usd,price_open,price_close) "
        "VALUES($1,$2,$3,$4,1,100,$5)",
        [(CORTE.date() - DIA - k * DIA, BTC, v, 3 * v, 100 + v) for k in range(n) for v in [(k * 7 + 30) % n]])
    r = await macro_context(conn, BTC, as_of=CORTE)
    assert any(m["percentile"] is not None for m in r["metrics"]) and r["tension"] == 0


# ---------------------------------------------------------------------------------------- fila 7 · balance de fondo
TODOS = tuple(c["name"] for c in compute_swing_score(_bloques())["components"])
CUOTAS = ("long_share_pct", "short_share_pct", "neutral_share_pct")


def test_balance_nada_y_todo_medido_a_cero():
    nada = compute_swing_score({})
    assert nada["bias"] == "SIN_DATOS" and nada["evidence_coverage_pct"] == 0
    assert [nada[k] for k in ("score", *CUOTAS)] == [None] * 4
    assert {(c["direction"], c["contribution"]) for c in nada["components"]} == {(None, None)}
    todo = compute_swing_score(_bloques())
    assert (todo["bias"], todo["score"], [todo[k] for k in CUOTAS]) == ("NEUTRAL", 0, [0.0, 0.0, 100.0])
    assert {(c["direction"], c["contribution"]) for c in todo["components"]} == {("neutral", 0.0)}


@pytest.mark.parametrize("cual", TODOS)
def test_balance_una_y_todas_menos_una(cual):
    pesos = {c["name"]: c["weight"] for c in compute_swing_score(_bloques())["components"]}
    una = compute_swing_score(_bloques(sin=tuple(set(TODOS) - {cual})))
    assert (una["bias"], una["score"], una["measured_weight"]) == ("NEUTRAL", 0, pesos[cual])
    assert {c["name"] for c in una["components"] if c["contribution"] is not None} == {cual}
    menos = compute_swing_score(_bloques(sin=(cual,)))
    assert menos["measured_weight"] == 100 - pesos[cual] and menos["score"] == 0
    assert {c["name"] for c in menos["components"] if c["direction"] is None} == {cual}


async def test_el_diario_guarda_null_y_no_un_cero(base_diaria, monkeypatch):  # noqa: F811
    from test_l26v_veredicto_postgres import _sesion

    dia = date(2026, 9, 1)
    await _sesion(base_diaria, BTC, dia, 100)
    medido = {"v": {}}

    async def balance(*_a, **_k):
        return compute_swing_score(medido["v"])

    monkeypatch.setattr(daily_agg, "latest_closed_session_date", lambda *_a: dia)
    monkeypatch.setattr(daily_agg, "swing_score", balance)
    await daily_agg.persist_verdicts(base_diaria, (BTC,))
    for tabla in ("daily_verdict", "daily_verdict_snapshot"):
        f = await base_diaria.fetchrow(f"SELECT swing_bias,swing_score FROM {tabla} WHERE symbol=$1", BTC)  # noqa: S608
        assert f["swing_score"] is None and f["swing_bias"] in (None, "SIN_DATOS"), (tabla, f)
    medido["v"] = _bloques()  # y el cero medido se guarda como cero
    await daily_agg.persist_verdicts(base_diaria, (BTC,))
    f = await base_diaria.fetchrow("SELECT swing_bias,swing_score FROM daily_verdict WHERE symbol=$1", BTC)
    assert tuple(f) == ("NEUTRAL", 0.0)


# ----------------------------------------------------------------------------------------------- fila 3 · macro externo
AHORA = datetime(2026, 12, 9, 12, tzinfo=UTC)
SERIES = ("treasury_2y", "real_yield_10y", "usd_broad", "nasdaq", "sp500", "vix", "stablecoin_supply_usd")


def _obs(*series, paso=1.01, ultimo=AYER) -> list[dict]:
    return [{"series": s, "observed_on": ultimo - (39 - k) * DIA, "value": 100.0 * paso**k, "source": "x", "fetched_at": None}
            for s in series for k in range(40)]


def _macro(obs) -> dict:
    return build_external_macro_context(obs, [], [], now=AHORA)


@pytest.mark.parametrize(("votos", "estado"), [
    ([], None), ([None], None), ([None, None], None), ([None, 0], "mixto"), ([0, 0], "mixto"), ([None, 1], "favorable"),
    ([None, -1, -1], "restrictivo"), ([1, -1], "mixto")])
def test_estado_de_los_votos(votos, estado):
    assert _state(votos) == estado


@pytest.mark.parametrize("obs", [[], _obs(*SERIES, ultimo=AHORA.date() - 91 * DIA)], ids=["nada", "de hace 91 dias"])
def test_macro_sin_nada_medido(obs):
    r = _macro(obs)
    for p in r["pillars"].values():
        assert p["state"] is None and p["narrative"].startswith("Sin dato")
        assert {(m["vote"], m["state"]) for m in p["metrics"]} == {(None, None)}
    assert (r["regime"], r["regime_label"], r["available"]) == ("sin_datos", "Datos insuficientes", False)


def test_macro_una_todas_menos_una_y_todas():
    una = _macro(_obs("nasdaq", paso=0.99))["pillars"]
    assert (una["monetary"]["state"], una["liquidity"]["state"]) == (None, None)
    assert una["risk"]["state"] == "restrictivo" and una["risk"]["narrative"].endswith("Medidas 1 de 3 series.")
    menos = _macro(_obs(*SERIES[1:]))
    assert menos["pillars"]["monetary"]["narrative"].endswith("Medidas 2 de 3 series.")
    assert menos["regime"] != "sin_datos"
    todas = _macro(_obs(*SERIES))
    assert not any("Medidas" in p["narrative"] or "Sin dato" in p["narrative"] for p in todas["pillars"].values())


def test_macro_una_serie_quieta_vota_cero_de_verdad():
    r = _macro(_obs(*SERIES, paso=1.0))
    assert {(m["vote"], m["state"]) for p in r["pillars"].values() for m in p["metrics"]} == {(0, "mixto")}
    assert {p["state"] for p in r["pillars"].values()} == {"mixto"} and r["regime"] == "mixto"


def test_pilar_las_medidas_dicen_cuantas_solo_si_faltan():
    frases = {"favorable": "F.", "restrictivo": "R.", "mixto": "M."}
    assert _pillar("x", [{"vote": 1}, {"vote": None}], frases)["narrative"] == "F. Medidas 1 de 2 series."
    assert _pillar("x", [{"vote": 1}, {"vote": 0}], frases)["narrative"] == "F."


@pytest.mark.parametrize(("regimen", "swing", "estado", "dice"), [
    ("sin_datos", {}, None, "ni en el sesgo interno"), ("sin_datos", {"bias": "LONG"}, None, "Sin dato en el filtro externo:"),
    ("favorable", {"bias": "SIN_DATOS"}, None, "Sin dato en el sesgo interno:"), ("favorable", {"bias": None}, None, "sesgo interno"),
    ("favorable", {"bias": "LONG"}, "alineado", ""), ("favorable", {"bias": "SHORT"}, "conflicto", ""),
    ("mixto", {"bias": "NEUTRAL"}, "mixto", "")])
def test_alineacion_macro(regimen, swing, estado, dice):
    a = align_with_internal({"regime": regimen, "event_risk": {"level": "normal"}}, swing)["alignment"]
    assert a["state"] == estado and dice in a["reading"]


# ------------------------------------------------------------------------------- filas 1, 10 y 11 · puntuacion corta
def test_puntuacion_sin_peso_medido_no_es_cero():
    r = compute_scalp_summary({})
    assert (r["measured_weight"], r["long_score"], r["short_score"], r["state"]) == (0, None, None, "Sin datos suficientes")
    o = ai_context.build_operator_read(r, {})
    assert (o["bias"], o["edge"]) == (None, None)
    assert "score_sin_dato" in o["no_trade_reasons"] and "score_edge_low" not in o["no_trade_reasons"]


@pytest.mark.parametrize(("largo", "corto", "sesgo", "ventaja"), [
    (0.0, 0.0, "No Trade", 0.0), (60, 40, "Long", 20.0), (40, 60, "Short", 20.0), (None, 0.0, None, None), (0.0, None, None, None)])
def test_lectura_del_operador(largo, corto, sesgo, ventaja):
    o = ai_context.build_operator_read({"long_score": largo, "short_score": corto, "state": "Long Bias", "book_status": "ok"}, {"status": "ok"})
    assert (o["bias"], o["edge"]) == (sesgo, ventaja)


@pytest.mark.parametrize("libro", ["stale", "missing", None])
@pytest.mark.parametrize("estado", ["No Trade", "Sin datos suficientes"])
def test_sin_libro_de_ahora_no_hay_lado_ni_ventaja(libro, estado):
    """CRUZ2-N1: con todo parado Mesa ensenaba «Long, ventaja 39,80» hecha con un libro de hace 3.031 s, al lado de «Sin datos suficientes»."""
    o = ai_context.build_operator_read({"long_score": 69.9, "short_score": 30.1, "state": estado, "book_status": libro}, {"status": "ok"})
    assert (o["state"], o["bias"], o["edge"]) == (estado, None, None)
    assert o["no_trade_reasons"] == ["book_not_ok"]


@pytest.mark.parametrize(("largo", "corto", "estado", "lado"), [
    (None, None, "Sin datos suficientes", None), (12.0, 0.0, "Sin datos suficientes", None),
    (60.0, 20.0, "Long Bias", "LONG"), (20.0, 60.0, "Short Bias", "SHORT")])
async def test_el_aviso_no_inventa_un_lado(monkeypatch, largo, corto, estado, lado):
    async def nada(*_a, **_k):
        return {}

    monkeypatch.setattr(rutas_scalp, "resolve_matrix_as_of", nada)
    monkeypatch.setattr(rutas_scalp, "scalp_context", nada)
    monkeypatch.setattr(rutas_scalp, "compute_scalp_summary", lambda _c: {
        "long_score": largo, "short_score": corto, "state": estado, "reason": "x", "absorption": None, "book_status": "ok"})
    peticion = SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(pool=_Pool(None))))
    r = await rutas_scalp.scalp_alerts(peticion, "BTC")
    assert [a["side"] for a in r["alerts"] if a["message"] == estado] == [lado]


class _Pool:
    def __init__(self, c) -> None:
        self.c = c

    @asynccontextmanager
    async def acquire(self):
        yield self.c


async def test_el_colector_no_guarda_un_cero_inventado_ni_se_para(monkeypatch, caplog):
    """BTC sin nada medido, ETH con un 0/0 MEDIDO y SOL normal: BTC no deja fila en ninguna de las dos tablas; los otros si."""
    medido = {"state": "No Trade", "confidence": "baja", "reason": "r"}
    por = {"BTC": {"long_score": None, "short_score": None, **medido}, "ETH": {"long_score": 0.0, "short_score": 0.0, **medido},
           "SOL": {"long_score": 60.0, "short_score": 20.0, **medido}}
    filas, libro, vueltas = [], [], []

    class Conexion:
        async def executemany(self, _sql, registros):
            filas.extend(registros)

        @asynccontextmanager
        async def transaction(self):
            yield

    @asynccontextmanager
    async def vallada(*_a):
        yield

    async def contexto(_c, simbolo):
        return simbolo

    async def observa(_c, simbolo, *_a, **_k):
        libro.append(simbolo)

    class _Fin(BaseException):
        pass

    async def duerme(_s):
        vueltas.append(1)
        if len(vueltas) > 1:
            raise _Fin

    monkeypatch.setattr(scalp_collector, "asyncio", SimpleNamespace(sleep=duerme))
    monkeypatch.setattr(scalp_collector, "ACTIVE_SYMBOLS", tuple(por))
    monkeypatch.setattr(scalp_collector, "fenced_transaction", vallada)
    monkeypatch.setattr(scalp_collector, "scalp_context", contexto)
    monkeypatch.setattr(scalp_collector, "compute_scalp_summary", por.__getitem__)
    monkeypatch.setattr(scalp_collector, "persist_signal_observations", observa)
    monkeypatch.setattr(scalp_collector, "owns_global_cleanup", lambda _i: False)
    caplog.set_level(logging.WARNING)
    with pytest.raises(_Fin):
        await scalp_collector.persist_scalp_signals(_Pool(Conexion()))
    assert [f[1:4] for f in filas] == [("ETH", 0.0, 0.0), ("SOL", 60.0, 20.0)] and libro == ["ETH", "SOL"]
    assert [r.getMessage() for r in caplog.records] == ["scalp_signal_sin_medida symbol=BTC"]


# ---------------------------------------------------------------------------------------------------- fila 12 · rango
VACIA = {"precio_pct": None, "velas_1min": 0, "cvd_spot_usd": None, "minutos_spot": 0, "oi_pct": None, "muestras_oi": 0,
         "liq_largos_usd": None, "liq_cortos_usd": None, "muestras_liq": 0, "funding_medio_pct_8h": None,
         "muestras_funding": 0, "ballena_spot_usd": None}
MEDIDO = {"precio_pct": {"precio_pct": 1.0, "velas_1min": 360}, "cvd": {"cvd_spot_usd": -5e6, "minutos_spot": 720},
          "oi": {"oi_pct": 0.5, "muestras_oi": 72}, "liq": {"liq_largos_usd": 1e6, "liq_cortos_usd": 3e6, "muestras_liq": 72},
          "funding": {"funding_medio_pct_8h": 0.005, "muestras_funding": 72}}


def _juzga(*cuales, **cambios) -> dict:
    return _veredicto(_pruebas(VACIA | {k: v for c in cuales for k, v in MEDIDO[c].items()} | cambios, {}))


def test_rango_nada_una_y_todas_menos_una():
    nada = _juzga()
    assert nada["estructura"] is None and nada["porque"].startswith("sin dato: ninguna de las")
    una = _juzga("precio_pct")
    assert una["estructura"] == "ninguna" and una["pruebas_que_votan"] == 1 and "Sin dato: " in una["porque"]
    menos = _juzga(*(set(MEDIDO) - {"cvd"}))
    assert menos["estructura"] == "ninguna" and "el spot" in menos["porque"].split("Sin dato: ")[1]
    assert "Sin dato" not in _juzga(*MEDIDO)["porque"]


def test_rango_cero_liquidaciones_en_una_ventana_cubierta_no_es_sin_dato():
    r = _juzga(liq_largos_usd=0.0, liq_cortos_usd=0.0, muestras_liq=72)
    assert r["estructura"] == "ninguna" and r["pruebas_que_votan"] == 0


# ---------------------------------------------------------------------------------------------------- fila 10 · Mesa, y bot
def _pasivo(lectura, confianza="alta") -> list[dict]:
    x = {"reading": lectura, "confidence": confianza if lectura else None}
    return [{"symbol": BTC, "passive_flow": {"location": "bajo_valor", "horizons": {"1h": x}}}]


def test_bot_un_null_ni_avisa_ni_rearma():
    assert bot.pasivos(_pasivo(None)) == []
    clave = f"passive:{BTC}:1h"
    est = {"kv": {clave: "neutral"}, "t": {}}

    def pasa(lectura):
        return bot.construye("x", _pasivo(lectura), est, SimpleNamespace(), 0.0)

    texto = pasa("reacumulacion_silenciosa")
    assert "flujo pasivo 1h" in texto
    assert pasa("reacumulacion_silenciosa") is None  # ya avisado
    assert pasa(None) is None and est["kv"][clave] == "reacumulacion_silenciosa"
    assert pasa("reacumulacion_silenciosa") is None  # el hueco no rearma el mismo aviso
    assert pasa("neutral") is None and pasa("reacumulacion_silenciosa") == texto  # un neutral medido, si


def test_ws_symbol_map_sigue_teniendo_el_activo_de_estas_pruebas():
    assert BTC in WS_SYMBOL_MAP
