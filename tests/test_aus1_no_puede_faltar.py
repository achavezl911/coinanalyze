"""AUS-1 · los sitios de K134-ausentes.tsv donde el valor no puede faltar: cada prueba cae si alguien quita lo que lo impide (la
restriccion de la tabla, el filtro o la guarda de antes). Las lineas de la lista citan estas pruebas por su nombre."""

from __future__ import annotations

import random
from datetime import UTC, date, datetime, timedelta

import pytest
import slc_base
from fastapi import HTTPException
from slc_base import CIERRE as CORTE
from slc_base import S, mercado
from test_l40_wyckoff_dos_bordes import RESISTENCIA, SOPORTE, _barras
from test_libro import SIN_CONEXION, _bin, _bybit, _foto_rest, _libros
from test_v150_ausencia import ctx_completo
from test_zones import BASELINE, _bars, _visit

from app import (
    ai_context,
    breakout,
    daily_agg,
    delta_profile,
    scalp_logic,
    setups,
    signal_outcomes,
    wyckoff,
    zones,
)
from app import libro as lb
from app import signal_walk_forward as wf
from app.bot import vidas
from app.diario import velas
from app.rutas import contexto, estructura

COLUMNAS = [("ohlcv", c) for c in ("high", "low", "close", "volume", "buy_volume")] + [
    ("metric_baseline", "mad"), ("liquidations", "long_liq"), ("liquidations", "short_liq"), ("liquidations_realtime", "notional_usd"),
    ("signal_outcome", "horizon_minutes"), ("bot_evaluacion", "ts")]


@pytest.mark.parametrize("tabla,columna", COLUMNAS, ids=[f"{t}.{c}" for t, c in COLUMNAS])
async def test_la_columna_no_admite_que_falte_el_dato(tabla, columna):
    """NOT NULL, y en las de coma flotante tambien su CHECK de numero finito: as_float() daria None de un NaN."""
    async with mercado() as c:
        r = await c.fetchrow(
            "SELECT a.attnotnull AS lleno, format_type(a.atttypid, NULL) AS tipo, EXISTS (SELECT 1 FROM pg_constraint k WHERE"
            " k.conrelid = a.attrelid AND k.contype = 'c' AND position('finite_float8(' || a.attname || ')' IN pg_get_constraintdef(k.oid)) > 0)"
            " AS finita FROM pg_attribute a WHERE a.attrelid = ('public.' || $1)::regclass AND a.attname = $2", tabla, columna)
        assert r["lleno"] and (r["finita"] or r["tipo"] != "double precision"), dict(r)


# ------------------------------------------------------------------ app/ai_context.py
async def test_la_calidad_del_dato_siempre_lleva_su_puntuacion():
    """Sin una sola fila de nada, la puntuacion es un entero que se calcula: no falta nunca."""
    async with mercado("metrics_snapshot", "spot_trades_realtime", "futures_trades_realtime", "orderbook_snapshot", "spot_trades_agg",
                       "futures_trades_agg", "pipeline_heartbeat") as c:
        fila = await ai_context.data_confidence_row(c, S)
    assert type(fila["quality_score"]) is int and fila["status"] == "degraded"


PIEZAS = ["fut_delta_1m", "fut_volume_1m", "fut_delta_3m", "fut_volume_3m", "spot_delta_3m", "spot_volume_3m", "imbalance_l5", "first_px_3m",
          "last_px_3m", "price", "long_liq", "short_liq", "oi_now", "oi_start", "oi_px_now", "first_px_15m", "last_px_15m", "session_vwap",
          "now_ms", "fut_event_ms", "book_status"]


def test_con_confianza_media_o_alta_las_dos_puntuaciones_estan_siempre():
    """local_alerts elige LONG o SHORT comparando las dos: solo llega ahi con confianza media o alta."""
    azar, vistas = random.Random(1), 0
    for _ in range(1500):
        falta = azar.sample(PIEZAS, azar.randint(0, 12))
        r = scalp_logic.compute_scalp_summary(ctx_completo(imbalance_l5=azar.choice([0.6, 0.95, 0.1]), **dict.fromkeys(set(falta) - {"imbalance_l5"})))
        if r["confidence"] in ("media", "alta"):
            vistas += 1
            assert r["long_score"] is not None and r["short_score"] is not None, falta
    assert vistas > 50
    nada = scalp_logic.compute_scalp_summary(ctx_completo(**dict.fromkeys(PIEZAS)))
    assert nada["confidence"] == "baja" and nada["long_score"] is None, "sin nada medido no hay puntuacion, y la confianza es baja"
    lados = [[a["side"] for a in ai_context.local_alerts(nada | {"state": "Long", "confidence": x}, {}) if a["side"] in ("LONG", "SHORT")]
             for x in ("baja", "media")]
    assert lados == [[], ["SHORT"]], "quien lo impide es el filtro de confianza: sin el, dos puntuaciones que faltan darian un SHORT"


def test_la_cobertura_de_la_evidencia_es_siempre_un_numero_y_sin_ella_se_escribe_nd():
    for ctx in (ctx_completo(), ctx_completo(**dict.fromkeys(PIEZAS))):
        assert isinstance(scalp_logic.compute_scalp_summary(ctx)["evidence_coverage_pct"], (int, float))
    pide = {"state": "raro", "book_status": "ok", "quality_score": 100.0}
    assert "evidencia N/D" in ai_context.palabra_de_la_decision(coverage=None, **pide)[2]
    assert "evidencia 40" in ai_context.palabra_de_la_decision(coverage=40.0, **pide)[2]


# ------------------------------------------------------------------ app/bot/vidas.py
@pytest.mark.parametrize("falta", ["b", "q", "e"])
def test_una_fila_sin_cantidad_sin_hora_o_sin_entrada_no_entra_en_el_libro(falta):
    f = {"orden": "a", "symbol": "BTCUSDT", "b": 1000, "h": 2000, "q": 2.0, "e": 100.0, "x": 101.0, "pnl": 1.0}
    lib = vidas.Libro()
    lib.fila(f | {falta: None})
    assert lib.filas == {} and lib.ordenes == {}
    lib.fila(f)
    assert vidas._suma(lib.filas["BTCUSDT"]) == 2.0


# ------------------------------------------------------------------ app/breakout.py, app/delta_profile.py
def test_con_las_velas_que_pide_la_ruptura_siempre_hay_atr():
    minimo = breakout.ATTEMPT_LOOKBACK + breakout.OUTCOME_HORIZON
    t0 = datetime(2026, 1, 1, tzinfo=UTC)
    barras = [{"ts": t0 + timedelta(hours=4 * k), "open": 100.0, "high": 100.0, "low": 100.0, "close": 100.0, "volume": 1.0, "buy_volume": 0.5}
              for k in range(minimo)]
    assert breakout._atr(barras, minimo) == 0.0, "velas planas: un 0 medido, no una falta"
    assert breakout.breakout_read({}, barras[1:], 100.0, True)["reason"] == "Historia insuficiente para el activo consultado."
    assert "intentos históricos" in breakout.breakout_read({}, barras, 100.0, True)["reason"]


# ------------------------------------------------------------------ app/daily_agg.py
@pytest.mark.parametrize("fuente,segundos", [("4hour", 14400), ("1min", 60)])
@pytest.mark.parametrize("utiles,guarda", [(0, 0), (29, 0), (30, 1)])
async def test_solo_se_guarda_una_vara_con_30_muestras_y_entonces_tiene_su_mad(fuente, segundos, utiles, guarda):
    """`utiles` velas con su razon y tres sin ella (delta 0): las que no la tienen no cuentan en n ni dejan la MAD vacia."""
    async with mercado("ohlcv", "metric_baseline") as c:
        for k in range(utiles + 3):
            await slc_base.vela(c, CORTE - (k + 2) * timedelta(seconds=segundos), 100.0, volumen=10.0, intervalo=fuente,
                                compra=5.0 if k < 3 else 6.0 + k % 4)
        leidas = []

        class Espia:
            execute = c.execute

            async def fetch(self, *a):
                leidas.extend(await c.fetch(*a))
                return leidas
        r = await daily_agg._store_baseline(Espia(), (S,), "x", segundos, fuente, 1, "m", "CASE WHEN delta <> 0 THEN abs(delta)/volume END", CORTE)
        filas = await c.fetch("SELECT sample_count, mad FROM metric_baseline")
    assert (r, len(filas)) == (guarda, guarda) and [f["n"] for f in leidas] == [utiles] * bool(utiles)
    assert all(f["mad"] is not None for f in leidas) and all(f["mad"] > 0 for f in filas)


# ------------------------------------------------------------------ app/diario/velas.py
@pytest.mark.parametrize("cobertura,entra", [(None, 0), (98.9, 0), (99.0, 1), (100.0, 1)])
def test_una_vela_sin_cobertura_no_entra(cobertura, entra):
    fila = {"bucket": "2026-12-01T00:00:00+00:00", "is_closed": True, "open": 1, "high": 2, "low": 1, "close": 2, "coverage_pct": cobertura}
    intervalo = next(i for i, v in velas.COBERTURA_MIN.items() if v == 99.0)
    assert len(velas.filas_a_velas([fila], intervalo)) == entra


# ------------------------------------------------------------------ app/libro.py
def test_binance_solo_compara_la_secuencia_de_un_libro_que_vale():
    v, libros = lb.VENUES["binance_spot"], _libros("binance_spot")
    lib = libros["BTC"]
    assert lib.seq is None and not lib.valido
    lb.procesa(v, libros, _bin(1, 1, 0, b=[("81000.0", "1")]), 1.0, SIN_CONEXION)  # con 0 en vez de None, U=1 seguiria a la nada
    assert not lib.valido and lib.compras.q == {} and len(lib.buffer) == 1
    lib.foto_rest = _foto_rest(1, [("81000.0", "1")], [("81002.0", "3")])
    lb.procesa(v, libros, _bin(2, 2, 1), 1.1, SIN_CONEXION)
    assert lib.valido and lib.seq == 2


def test_bybit_solo_compara_la_secuencia_de_un_libro_que_vale():
    v, libros = lb.VENUES["bybit_linear"], _libros("bybit_linear")
    lib = libros["BTC"]
    lb.procesa(v, libros, _bybit("delta", 1, b=[("81000.0", "1")]), 1.0, SIN_CONEXION)
    assert not lib.valido and lib.compras.q == {} and lib.seq is None
    lb.procesa(v, libros, _bybit("snapshot", 7, b=[("81000.0", "1")], a=[("81000.1", "1")]), 1.1, SIN_CONEXION)
    assert lib.valido and lib.seq == 7


# ------------------------------------------------------------------ app/scalp_logic.py
def test_el_percentil_de_cada_valor_de_la_serie_existe(monkeypatch):
    """_conditional_outcome solo mira valores que estan, y con 20 o mas: _pct_rank no devuelve None para ninguno."""
    dados, original = [], scalp_logic._pct_rank
    monkeypatch.setattr(scalp_logic, "_pct_rank", lambda s, v: dados.append(original(s, v)) or dados[-1])
    dias = [date(2026, 1, 1) + timedelta(days=k) for k in range(60)]
    serie = [None if k % 3 == 0 else float(k) for k in range(60)]
    scalp_logic._conditional_outcome(dias, serie, [100.0 + k for k in range(60)], 30.0)
    assert len(dados) == 41 and None not in dados
    dados.clear()
    assert scalp_logic._conditional_outcome(dias[:19], serie[1:20], [1.0] * 19, 1.0) == {} and dados == []


async def test_sin_filas_el_hueco_del_final_es_sin_dato_y_no_cero_segundos():
    async with mercado("spot_trades_realtime", "spot_trades_agg", "futures_trades_realtime", "futures_trades_agg") as c:
        ventanas = await scalp_logic._flow_windows(c, "BTCUSDT", [("5m", 300)], CORTE)
        assert [x["end_gap_seconds"] for x in ventanas["5m"].values()] == [None] * 3
        assert (await scalp_logic._realtime_flow(c, "futures_trades_realtime", S, 300, CORTE))["end_gap_seconds"] is None


def test_sin_mad_no_hay_z_robusta():
    base = {"sample_count": 30, "p50": 1.0, "p75": 2.0, "p90": 3.0, "p95": 4.0}
    assert scalp_logic.baseline_band(2.5, base | {"mad": 0.0})["robust_z"] is None
    assert scalp_logic.baseline_band(2.5, base | {"mad": 1.0})["robust_z"] == 1.01


async def test_sin_precio_de_salida_no_se_clasifica_la_absorcion(monkeypatch):
    """Los dos que llaman a classify_absorption miran antes que haya movimiento: un None no llega a pasar por plano."""
    vistos, original = [], scalp_logic.classify_absorption
    monkeypatch.setattr(scalp_logic, "classify_absorption", lambda d, m, *a: vistos.append(m) or original(d, m, *a))
    r = scalp_logic.compute_scalp_summary(ctx_completo(first_px_3m=None))
    assert r["absorption"] == "No evaluable" and vistos == []
    scalp_logic.compute_scalp_summary(ctx_completo())
    assert len(vistos) == 1 and vistos[0] is not None
    async with mercado("futures_trades_realtime", "futures_trades_agg", "metric_baseline") as c:
        sin = await scalp_logic.scalp_absorption(c, S, CORTE)
    assert len(vistos) == 1 and "No evaluable" in str(sin)



async def test_el_reloj_lo_pone_la_consulta_y_sin_patas_no_hay_edad():
    async with mercado("spot_trades_realtime", "futures_trades_realtime") as c:
        ctx = await scalp_logic.scalp_context(c, S, CORTE)
        assert ctx["now_ms"] == CORTE.timestamp() * 1000
        r = await scalp_logic.scalp_basis(c, S)  # sin ninguna de las dos patas no hay fila: ni reloj ni nada que fechar
        assert (r["fut_age_seconds"], r["spot_age_seconds"], r["basis_bps"]) == (None, None, None)
        await c.execute(
            "INSERT INTO futures_trades_realtime (ts, symbol, exchange, venue_count, buy_vol_usd, sell_vol_usd, large_buy_usd, large_sell_usd, trade_count, last_px, last_event_ms)"
            " SELECT now(), $1, 'combined', 2, 1, 1, 0, 0, 1, 100, (extract(epoch FROM now()) * 1000)::bigint", S)
        r = await scalp_logic.scalp_basis(c, S)
        assert r["now_ms"] > 0 and 0 <= r["fut_age_seconds"] < 60 and r["spot_age_seconds"] is None


@pytest.mark.parametrize("plan", [{}, {"entry": 100.0}, {"entry": 100.0, "stop": 99.0}, {"entry": 100.0, "target": 100.0, "stop": 99.0}])
def test_sin_distancia_al_objetivo_no_hay_coste_sobre_el_objetivo(plan):
    r = scalp_logic.execution_assessment(profile="intradia", spread_bps=1.0, fee_bps_per_side=2.0, exchange="binance", **plan)
    assert r["cost_to_target"] is None and r["verdict"] == "SIN EVALUAR"


@pytest.mark.parametrize("filas,evaluado", [(0, False), (287, False), (288, True)])
async def test_con_percentil_siempre_hay_dias_de_muestra(filas, evaluado):
    async with mercado("long_short_ratio") as c:
        await c.execute(
            "INSERT INTO long_short_ratio (symbol, interval, ts, long_pct, short_pct, ratio)"
            " SELECT $1, '5min', date_bin('5 minutes', now(), 'epoch') - k * interval '5 minutes', 50, 50, 1 FROM generate_series(0, $2::int - 1) k",
            S, filas)
        r = await scalp_logic.positioning_context(c, S)
    dicho = [x for x in r.get("limitations", []) if x.startswith("El percentil se calcula sobre")]
    assert [x.startswith("El percentil se calcula sobre 1.0 dias") for x in dicho] == [True] * evaluado, r


@pytest.mark.parametrize("tabla", ["liquidations_realtime", "liquidations"])
@pytest.mark.parametrize("lado,voto", [("long", "bajista"), ("short", "alcista"), (None, None)])
async def test_un_lado_sin_liquidaciones_es_cero_y_sin_ninguna_no_se_vota(tabla, lado, voto):
    """La suma por lado sale de un CASE ... ELSE 0 sobre columnas NOT NULL: solo es NULL sin una sola fila, y entonces no hay voto."""
    hondo, capa = ("liquidations_realtime", 0) if tabla == "liquidations_realtime" else ("liquidations", 1)
    async with mercado("ohlcv", "liquidations_realtime", "liquidations", "open_interest", "futures_trades_realtime", "futures_trades_agg",
                       "daily_session_agg") as c:
        if lado and capa == 0:
            await c.execute(f"INSERT INTO {hondo} (symbol, exchange, ts, side, price, qty, notional_usd, event_id) VALUES ($1,'binance',$2,$3,1,5,5,'x')",
                            S, CORTE - timedelta(minutes=3), lado)
        elif lado:
            await c.execute(f"INSERT INTO {hondo} (symbol, interval, ts, long_liq, short_liq) VALUES ($1,'5min',$2,$3,$4)",
                            S, CORTE - timedelta(minutes=30), 5.0 * (lado == "long"), 5.0 * (lado == "short"))
        r = (await scalp_logic.market_structure(c, S, CORTE))["layers"][capa]
    assert r["bias"] == voto, r


@pytest.mark.parametrize("largos,cortos", [(None, 5_000.0), (20_000.0, None), (None, None)])
def test_con_las_liquidaciones_medidas_la_evidencia_guarda_los_dos_lados(largos, cortos):
    """signal_attribution lee esas dos claves: con liquidations_measured cierto las dos son numeros; sin el, no vota."""
    r = scalp_logic.compute_scalp_summary(ctx_completo(long_liq=largos, short_liq=cortos))
    assert r["liquidations_measured"] is True and (r["long_liq_5m"], r["short_liq_5m"]) == (largos or 0.0, cortos or 0.0)
    sin = scalp_logic.compute_scalp_summary(ctx_completo(long_liq=largos, short_liq=cortos, liq_bybit_status="down"))
    assert sin["liquidations_measured"] is False and sin["long_liq_5m"] is None and sin["short_liq_5m"] is None


# ------------------------------------------------------------------ app/setups.py
def test_la_direccion_llega_siempre_validada():
    for vieja in (*setups.LEGACY_HYPOTHESES, None, "", "no existe"):
        assert setups.split_hypothesis(vieja)[0] in setups.DIRECTIONS
    assert setups.DIRECTIONS["neutral"]["sign"] == 0, "en neutral el 0 es el signo, no una falta"
    with pytest.raises(ValueError, match="direccion desconocida: arriba"):
        setups.evaluate_setup(next(iter(setups.SETUP_SPECS)), "arriba", {})


@pytest.mark.parametrize("ruta", [contexto.desk_state, estructura.hypothesis])
async def test_las_dos_rutas_que_montan_el_contexto_rechazan_una_direccion_que_no_existe(ruta):
    with pytest.raises(HTTPException) as e:
        await ruta(None, symbol=S, direction="arriba")
    assert e.value.status_code == 422 and "direccion debe ser una de" in e.value.detail


# ------------------------------------------------------------------ app/signal_outcomes.py, app/signal_walk_forward.py
def _fila(**k) -> dict:
    return {"observation_id": 1, "status": "evaluated", "outcome_version": 1, "window_end": CORTE, "usable": True, "actionable": False,
            "direction": None, "directional_return_pct": None, "mfe_pct": None, "mae_pct": None} | k


@pytest.mark.parametrize("filas", [[], [_fila()], [_fila(status="pending")], [_fila(status=None)]], ids=["ninguna", "una", "pendiente", "sin_pedir"])
@pytest.mark.parametrize("cerrado", [False, True])
def test_la_cuenta_de_integridad_trae_siempre_todas_sus_claves(filas, cerrado):
    r = wf._integrity_counters(filas, period_end=CORTE, expected_outcome_version=1, cut_closed=cerrado)
    for clave in ("missing_or_wrong_version_outcome_rows", "directional_metric_anomalies", "pending_outcome_rows",
                  "outside_cutoff_outcome_rows", "knowledge_eligible_outcome_rows"):
        assert type(r[clave]) is int, clave
    assert signal_outcomes.outside_cutoff_excess(r) is (cerrado and [f["status"] for f in filas] == ["pending"])


async def test_la_integridad_de_la_ejecucion_cuenta_tambien_sin_filas():
    """Seis COUNT(*): sin una observacion son 0 contados. Las claves son las que _execution_integrity_blocked mira, ni una menos."""
    miradas = []

    class Mira(dict):
        def get(self, k, d=None):
            miradas.append(k)
            return 0
    assert wf._execution_integrity_blocked(Mira()) is False and len(miradas) == 6
    periodo = {"period_start": CORTE - timedelta(days=1), "period_end": CORTE}
    async with mercado() as c:
        uno = await wf._fetch_execution_integrity(c, options=wf.WalkForwardManifestOptions(symbols=(S,)), **periodo)
        dos = await wf._fetch_execution_integrity_v2(
            c, options=wf.WalkForwardManifestOptions(symbols=(S,), spec_version=2, research_visibility_version=1), knowledge_cutoff=CORTE, **periodo)
    for r in (uno, dos):
        assert {type(r[k]) for k in miradas} == {int}, r


def test_sin_horizonte_no_hay_hueco_independiente():
    fila = {"symbol": S, "observed_minute": CORTE}
    assert wf._nonoverlap_slot(fila) is None and wf._nonoverlap_slot(fila | {"horizon_minutes": 0}) is None
    assert wf._nonoverlap_slot(fila | {"horizon_minutes": 5}) is not None


def test_un_manifiesto_sin_version_se_rechaza():
    assert 0 not in wf.SUPPORTED_WALK_FORWARD_SPEC_VERSIONS and wf.WALK_FORWARD_MANIFEST_VERSION != 0
    with pytest.raises(ValueError, match="unsupported stored walk-forward spec_version: 0"):
        wf._options_from_spec("x", {"versions": {}})
    fila = {"manifest_name": "x", "manifest_version": wf.WALK_FORWARD_MANIFEST_VERSION}
    for spec, motivo in (({}, "spec_version: 0"), ({"spec_version": wf.WALK_FORWARD_SPEC_VERSION}, "manifest JSON version")):
        with pytest.raises(ValueError, match=motivo):
            wf._validate_manifest_row(fila | {"spec": spec, "manifest_hash": wf._spec_hash(spec)})


# ------------------------------------------------------------------ app/wyckoff.py, app/zones.py
def test_cada_evento_de_wyckoff_dice_cuantas_velas_hace():
    barras = _barras(low=97, high=109, close=105)
    vistos = wyckoff._events(barras + _barras()[:3], SOPORTE, RESISTENCIA)
    assert [e["bars_ago"] for e in vistos] == [3] and vistos[0]["type"] == "spring"
    r = wyckoff.wyckoff_auto_read(barras)
    assert r["events"] and all(type(e["bars_ago"]) is int for e in r["events"])


def test_el_esfuerzo_trae_siempre_su_delta():
    velas_4h = _bars(20, start_px=60000, end_px=60000, buy_share=0.4)
    for barras, atr, escala in ((velas_4h, 1.0, 0.04), (velas_4h, None, None), ([], 1.0, 0.04)):
        r = zones._effort_result(barras, atr, escala)
        assert type(r["delta_usd"]) is float and (r["value"] is None) == (atr is None or not barras)


@pytest.mark.parametrize("vara", [None, 0.0])
def test_sin_las_medianas_de_referencia_no_se_vota_ni_se_compara(vara):
    barras = _bars(20, start_px=60000, end_px=60000, buy_share=0.4)
    r = zones.zone_character_read(_visit(barras, cvd_spot=4e8), BASELINE | {"median_abs_cvd_spot": vara, "median_bar_volume_usd": vara})
    assert "cvd_spot" in r["method"]["unavailable"] and r["measurements"]["volumen_relativo"] is None
    con = zones.zone_character_read(_visit(barras, cvd_spot=4e8), BASELINE)
    assert "cvd_spot" not in con["method"]["unavailable"] and con["measurements"]["volumen_relativo"] is not None


# ------------------------------------------------------------------ app/delta_profile.py
async def test_el_perfil_de_delta_lee_la_compra_de_la_columna_que_no_puede_faltar():
    """Sus velas salen de ohlcv: una sin compra no se puede guardar, y una con compra 0 es toda venta de verdad."""
    async with mercado("ohlcv") as c:
        import asyncpg
        with pytest.raises(asyncpg.NotNullViolationError):
            await c.execute("INSERT INTO ohlcv (ts, symbol, interval, open, high, low, close, volume, buy_volume, tx, btx)"
                            " VALUES ($1, $2, '1min', 1, 1, 1, 1, 1, NULL, 1, 1)", CORTE, S)
        await slc_base.vela(c, CORTE, 100.0, compra=0.0)
        fila = dict(await c.fetchrow("SELECT * FROM ohlcv"))
    r = delta_profile.profile_read([fila] * delta_profile.MIN_BARS, "1min", 100.0)
    assert r["available"] and all(x["delta_usd"] < 0 for x in r["rows"])
