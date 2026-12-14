"""DATO SINTETICO para las rutas que leen tablas que la muestra de mercado no trae (fase 2, PR 24 R2).

Sin estas filas, 15 rutas comparan vacio contra vacio y un cambio en ellas no se ve. compara_rutas.py las planta en
la base de la corrida DESPUES de la muestra y ANTES de servir, con su reloj ya plantado (los disparadores que fijan
registered_at con clock_timestamp() dan ese reloj), y nunca en la base vacia de referencia.

DETERMINISTA: todo sale del reloj de la corrida y de formulas fijas (ni azar ni la hora de la maquina); en una base
nueva los ids de identidad empiezan en 1, asi que dos bases con el mismo dato de partida acaban con las mismas filas.
NADA REAL: precios y cifras inventados; donde la tabla tiene un texto libre lleva MARCA. Una tabla (o la cabeza de un
grupo con claves ajenas) que YA tiene filas no se toca: la copia del espejo usa las suyas, y una segunda corrida
sobre la misma base no planta otra vez (las append-only tampoco dejarian borrar).

    tabla(s)                              rutas
    signal_observation + 4 hijas          /api/signals/{ledger,outcomes,execution,replay,visibility}
    scalp_signal_snapshot                 /api/scalp/signals
    daily_session_agg                     /api/daily, /api/macro-context, /api/swing-score, /api/carry/matriz
    daily_verdict_snapshot + outcome      /api/verdicts
    metric_baseline                       /api/baselines
    external_macro_observation, macro_event  /api/external-macro
    entrada_registro, entrada_latido      /api/entradas
    ohlcv 4hour (las que falten, cerradas)   /api/level/breakout
"""

from __future__ import annotations

import hashlib
import json
import math
from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

MARCA = "sintetico-compara"
SIMBOLOS = ("BTCUSDT_PERP.A", "ETHUSDT_PERP.A", "SOLUSDT_PERP.A")  # los perpetuos de app/config.py
SIMBOLO = SIMBOLOS[0]  # el de MUESTRA en compara_rutas.py
PRECIO = {"BTCUSDT_PERP.A": 47000.0, "ETHUSDT_PERP.A": 3100.0, "SOLUSDT_PERP.A": 140.0}
VELAS_4H = 240  # 40 dias cerrados por simbolo: /api/level/breakout pide 42 y 10 intentos resueltos en el corpus
SESIONES = 90
NUEVA_YORK = ZoneInfo("America/New_York")
# Por tabla (o grupo): la que decide si se planta (si ya tiene filas, no) y las que planta con ella.
GRUPOS = {
    "signal_observation": ("signal_observation", "signal_outcome", "signal_execution_snapshot",
                           "signal_replay_frame", "signal_outcome_final_visibility"),
    "scalp_signal_snapshot": ("scalp_signal_snapshot",),
    "daily_session_agg": ("daily_session_agg",),
    "daily_verdict_snapshot": ("daily_verdict_snapshot", "daily_verdict_outcome"),
    "metric_baseline": ("metric_baseline",),
    "external_macro_observation": ("external_macro_observation",),
    "macro_event": ("macro_event",),
    "entrada_registro": ("entrada_registro",),
    "entrada_latido": ("entrada_latido",),
    "ohlcv": ("ohlcv",),
}
TABLAS = tuple(t for ts in GRUPOS.values() for t in ts)


def _h(*partes: object) -> str:
    return hashlib.sha256("|".join(map(str, (MARCA, *partes))).encode()).hexdigest()


def _onda(i: int, a: float = 1.0) -> float:
    return a * (0.035 * math.sin(2 * math.pi * i / 17) + 0.012 * math.sin(2 * math.pi * i / 5.3))


def fin_de_sesion(d: date) -> datetime:
    """La sesion D acaba a las 09:30 de Nueva York de D (app/metrics.py session_bounds)."""
    return datetime.combine(d, time(9, 30), NUEVA_YORK).astimezone(UTC)


# ----------------------------------------------------------------- senales (5 tablas)

async def _senales(c, reloj: datetime) -> None:
    ciclo = ("neutral", "long", "long", "short", "neutral", "unavailable", "unavailable", "short", "long", "neutral")
    inicio = reloj.replace(second=0, microsecond=0) - timedelta(hours=1)
    obs = []
    for i in range(60):
        en = inicio + timedelta(minutes=i, seconds=5)
        d = ciclo[i % len(ciclo)]
        evaluable = d != "unavailable"
        precio = round(PRECIO[SIMBOLO] * (1 + _onda(i, 0.1)), 2)
        obs.append((en, en.replace(second=0), SIMBOLO, "scalp", True, i % 3 != 0, MARCA, 1, 1,
                    "evaluable" if evaluable else "not_evaluable", d, d in ("long", "short"),
                    f"estado-{i % 4}", ("baja", "media", "alta")[i % 3], f"{MARCA}: observacion {i}",
                    precio, MARCA, en - timedelta(seconds=2), 40.0 + i % 50, 55.0 - i % 40, 90.0 + i % 10,
                    en.replace(second=0), float(i % 41 - 20), f"regimen-{i % 3}", 1, 0, 1, _h("obs", i),
                    json.dumps({"marca": MARCA, "i": i}), en + timedelta(seconds=1)))
    await c.executemany(
        "INSERT INTO signal_observation (observed_at, observed_minute, symbol, signal_family, is_periodic,"
        " is_transition, logic_version, evidence_version, sampling_version, decision_status, direction, actionable,"
        " state, confidence, reason, reference_price, reference_price_source, reference_price_at, long_score,"
        " short_score, evidence_coverage_pct, metrics_snapshot_ts, regime_score, regime_label, collector_generation,"
        " collector_shard_index, collector_shard_count, decision_fingerprint, evidence, created_at) VALUES"
        " ($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11,$12,$13,$14,$15,$16,$17,$18,$19,$20,$21,$22,$23,$24,$25,$26,$27,$28,"
        " $29::jsonb,$30)", obs)
    filas = await c.fetch("SELECT observation_id, observed_at, observed_minute, direction, reference_price"
                          " FROM signal_observation WHERE logic_version = $1 ORDER BY observation_id", MARCA)
    salidas, ejecuciones, marcos = [], [], []
    for n, o in enumerate(filas):
        precio, d = o["reference_price"], o["direction"]
        for h in (1, 5, 15):
            ini = o["observed_minute"] + timedelta(minutes=1)
            fin = ini + timedelta(minutes=h)
            final = fin + timedelta(minutes=1)
            estado = "pending" if final > reloj else ("not_evaluable" if d == "unavailable" else "evaluated")
            r = round(_onda(n + h, 0.05), 6)
            valores = (None,) * 12
            if estado == "evaluated":
                sube, baja = abs(r) + 0.01, abs(r / 2) + 0.005
                signo = {"long": 1, "short": -1}.get(d)
                valores = (final, None, precio, round(precio * (1 + r / 100), 2), round(precio * (1 + sube / 100), 2),
                           round(precio * (1 - baja / 100), 2), r, sube, -baja,
                           None if signo is None else signo * r, None if signo is None else sube if signo > 0 else baja,
                           None if signo is None else baja if signo > 0 else sube)
            elif estado == "not_evaluable":
                valores = (final, "sin referencia") + (None,) * 10
            salidas.append((o["observation_id"], h, ini, fin, fin + timedelta(minutes=42), fin + timedelta(minutes=42),
                            55.0, h, h if estado == "evaluated" else 0, estado, 0 if estado == "pending" else 1,
                            None if estado == "pending" else final, *valores, o["observed_at"] + timedelta(seconds=2)))
        if d in ("long", "short"):
            for k, bolsa in enumerate(("binance", "bybit")):
                bid = round(precio - 0.5 - k, 2)
                ask = round(precio + 0.5 + k, 2)
                mid = round((bid + ask) / 2, 3)
                curva = {"marca": MARCA, "1000": {"bps": round(0.4 + k / 10, 3)}, "10000": {"bps": round(1.1 + k / 10, 3)}}
                ejecuciones.append((o["observation_id"], 1, bolsa, o["observed_at"] + timedelta(seconds=1),
                                    o["observed_at"] - timedelta(seconds=1), 2.0, "valid", None, 20, 20, 20, bid, ask,
                                    mid, round((ask - bid) / mid * 10000, 4), 250000.0 + n * 100, 240000.0 + n * 90,
                                    _h("libro", n, bolsa), json.dumps(curva), o["observed_at"] + timedelta(seconds=2)))
        contexto = {"marca": MARCA, "precio": precio, "n": n}
        marcos.append((o["observation_id"], 1, o["observed_at"],
                       hashlib.sha256(json.dumps(contexto, sort_keys=True).encode()).hexdigest(), json.dumps(contexto),
                       o["observed_at"] + timedelta(seconds=3)))
    await c.executemany(
        "INSERT INTO signal_outcome (observation_id, horizon_minutes, window_start, window_end, due_at, next_attempt_at,"
        " path_start_delay_seconds, bars_expected, bars_found, status, attempts, last_attempt_at, finalized_at,"
        " final_reason, entry_reference_price, end_price, max_high, min_low, market_return_pct, up_excursion_pct,"
        " down_excursion_pct, directional_return_pct, mfe_pct, mae_pct, created_at) VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9,"
        " $10,$11,$12,$13,$14,$15,$16,$17,$18,$19,$20,$21,$22,$23,$24,$25)", salidas)
    await c.executemany(
        "INSERT INTO signal_execution_snapshot (observation_id, snapshot_version, exchange, captured_at, book_ts,"
        " book_age_seconds, status, reason, levels_reported, bid_levels_valid, ask_levels_valid, best_bid_px,"
        " best_ask_px, mid_px, spread_bps, bid_depth_usd, ask_depth_usd, source_book_hash, cost_curve, created_at)"
        " VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11,$12,$13,$14,$15,$16,$17,$18,$19::jsonb,$20)", ejecuciones)
    await c.executemany(
        "INSERT INTO signal_replay_frame (observation_id, context_version, context_as_of, context_hash, context,"
        " created_at) VALUES ($1,$2,$3,$4,$5::jsonb,$6)", marcos)
    await c.execute(
        """INSERT INTO signal_outcome_final_visibility (outcome_id, visibility_version, outcome_version, source_status,
             source_finalized_at, verified_visible_at, created_at)
           SELECT so.outcome_id, 1, so.outcome_version, so.status, so.finalized_at,
                  so.finalized_at + interval '5 seconds', so.finalized_at + interval '5 seconds'
           FROM signal_outcome so JOIN signal_observation o USING (observation_id)
           WHERE o.logic_version = $1 AND so.status <> 'pending' AND so.finalized_at + interval '5 seconds' <= $2
           ORDER BY so.outcome_id""", MARCA, reloj)


async def _scalp(c, reloj: datetime) -> None:
    inicio = reloj.replace(second=0, microsecond=0) - timedelta(hours=1)
    filas = []
    for i in range(120):
        filas.append((inicio + timedelta(seconds=30 * i), SIMBOLO, 30.0 + i % 60, 70.0 - i % 55,
                      ("vigilar", "esperar", "neutral")[i % 3], ("baja", "media", "alta")[i % 3],
                      f"{MARCA}: instantanea {i}", round(_onda(i, 1000), 3), round(_onda(i + 1, 2000), 3),
                      round(_onda(i + 2, 500), 3), round(_onda(i + 3, 1500), 3), round(_onda(i, 10), 4),
                      ("ok", "stale", "ok")[i % 3], float(i % 4), round(_onda(i, 100), 3), ("sin", "compra")[i % 2]))
    await c.executemany(
        "INSERT INTO scalp_signal_snapshot (ts, symbol, long_score, short_score, state, confidence, reason,"
        " fut_delta_1m, fut_delta_3m, spot_delta_3m, diff_3m, spot_fut_divergence_norm, book_status, book_lag_seconds,"
        " basis_bps, absorption) VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11,$12,$13,$14,$15,$16)", filas)


# ----------------------------------------------------------------- sesiones diarias y veredictos

def _sesiones(reloj: datetime) -> list[date]:
    """Las SESIONES fechas cerradas (y asentadas: +10 min) antes del reloj."""
    d = reloj.date()
    while fin_de_sesion(d) + timedelta(minutes=10) > reloj:
        d -= timedelta(days=1)
    return [d - timedelta(days=k) for k in range(SESIONES - 1, -1, -1)]


async def _diario(c, reloj: datetime) -> None:
    filas = []
    for s in SIMBOLOS:
        for k, d in enumerate(_sesiones(reloj)):
            fin = fin_de_sesion(d)
            ini = fin_de_sesion(d - timedelta(days=1))
            abre = round(PRECIO[s] * (1 + _onda(k)), 4)
            cierra = round(PRECIO[s] * (1 + _onda(k + 1)), 4)
            oi = PRECIO[s] * 1000 * (1 + _onda(k + 3))
            filas.append((d, s, round(_onda(k, 3e8), 2), round(_onda(k + 2, 9e8), 2), round(_onda(k + 4, 1e8), 2),
                          abre, cierra, round(oi, 2), round(oi * (1 + _onda(k, 0.2)), 2), round(_onda(k, 0.002), 8),
                          fin + timedelta(minutes=10), round(_onda(k + 5, 8e8), 2), 1440, round(PRECIO[s] * 2e5, 2),
                          round(max(abre, cierra) * 1.01, 4), round(min(abre, cierra) * 0.99, 4),
                          round(abs(_onda(k, 4e6)), 2), round(abs(_onda(k + 7, 4e6)), 2), 2, 1440, 1440, 1440, 288,
                          288, 288 - k % 3, fin + timedelta(minutes=10), 1, fin + timedelta(minutes=5), ini, fin))
    await c.executemany(
        "INSERT INTO daily_session_agg (session_date, symbol, cvd_spot_usd, cvd_fut_usd, inst_delta_usd, price_open,"
        " price_close, oi_open, oi_close, fr_avg, created_at, cvd_fut_2v_usd, cvd_fut_2v_minutes, volume_usd,"
        " price_high, price_low, long_liq_usd, short_liq_usd, session_coverage_version, session_expected_minutes,"
        " futures_ohlcv_minutes, spot_2v_minutes, session_expected_5m_samples, oi_5m_samples, funding_5m_samples,"
        " updated_at, liquidation_coverage_version, liquidation_observed_at, liquidation_source_start_at,"
        " liquidation_source_cutoff_at) VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11,$12,$13,$14,$15,$16,$17,$18,$19,"
        " $20,$21,$22,$23,$24,$25,$26,$27,$28,$29,$30)", filas)


async def _veredictos(c, reloj: datetime) -> None:
    sesiones = _sesiones(reloj)
    filas = []
    for k, d in enumerate(sesiones):
        fin = fin_de_sesion(d)
        visto = fin + timedelta(minutes=5)
        cierre = round(PRECIO[SIMBOLO] * (1 + _onda(k + 1)), 4)
        filas.append((d, SIMBOLO, 1, "daily-verdict-v4", visto, fin, fin - timedelta(minutes=1), 2, 2,
                      ("LONG", "SHORT", "NEUTRAL")[k % 3], round(_onda(k, 100), 3), ("baja", "media", "alta")[k % 3],
                      round(50 + _onda(k, 400), 3), json.dumps([{"marca": MARCA, "k": k}]), round(_onda(k + 2, 900), 3),
                      f"regimen-{k % 3}", f"S{k % 5}", f"{MARCA} {k % 5}", ("activo", "vigilancia", "inactivo")[k % 3],
                      k % 101, k % 7 - 3, cierre, cierre, visto - timedelta(seconds=1), visto))
    await c.executemany(
        "INSERT INTO daily_verdict_snapshot (session_date, symbol, snapshot_version, logic_version, observed_at,"
        " session_end_at, metrics_snapshot_ts, regime_logic_version, session_coverage_version, swing_bias,"
        " swing_score, swing_conviction, long_share_pct, swing_components, regime_score, regime_label, setup_id,"
        " setup_name, setup_state, setup_confidence, daily_streak, session_price_close, reference_price,"
        " reference_price_at, created_at) VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11,$12,$13,$14::jsonb,$15,$16,$17,"
        " $18,$19,$20,$21,$22,$23,$24,$25)", filas)
    # Los retornos a +7 y +14 sesiones de calendario, contra el cierre de daily_session_agg de esa sesion si lo hay.
    await c.execute(
        """INSERT INTO daily_verdict_outcome (snapshot_id, outcome_version, horizon_sessions, target_session_date,
             target_price_close, target_session_coverage_version, source_projection_updated_at, return_pct, recorded_at)
           SELECT v.snapshot_id, 1, h.h, t.session_date, t.price_close, 2, t.updated_at,
                  round(((t.price_close / v.session_price_close - 1) * 100)::numeric, 6)::float8,
                  t.updated_at + interval '1 minute'
           FROM daily_verdict_snapshot v
           CROSS JOIN (VALUES (7), (14)) AS h(h)
           JOIN daily_session_agg t ON t.symbol = v.symbol AND t.session_date = v.session_date + h.h
           WHERE v.setup_name LIKE $1 || '%' AND t.updated_at + interval '1 minute' <= $2
           ORDER BY v.snapshot_id, h.h""", MARCA, reloj)


async def _baselines(c, reloj: datetime) -> None:
    ventanas = (("1m", 60, "1min"), ("3m", 180, "1min"), ("5m", 300, "1min"), ("15m", 900, "1min"),
                ("1h", 3600, "5min"), ("4h", 14400, "4hour"))
    filas = []
    for s in SIMBOLOS:
        for k, (etiqueta, segundos, fuente) in enumerate(ventanas):
            p50 = round(0.34 / (k + 1), 4)
            filas.append((s, "delta_ratio", etiqueta, segundos, fuente, 1000 - 100 * k, p50, round(p50 * 1.5, 4),
                          round(p50 * 2, 4), round(p50 * 2.4, 4), round(p50 / 2, 4), reloj - timedelta(days=7),
                          reloj - timedelta(hours=1), reloj - timedelta(minutes=30)))
    await c.executemany(
        "INSERT INTO metric_baseline (symbol, metric, window_label, window_seconds, source_interval, sample_count, p50,"
        " p75, p90, p95, mad, sample_start, sample_end, updated_at) VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11,$12,$13,"
        " $14)", filas)


# ----------------------------------------------------------------- macro externo

async def _macro(c, reloj: datetime) -> None:
    series = {"treasury_2y": 4.1, "real_yield_10y": 1.9, "usd_broad": 121.0, "nasdaq": 17500.0, "sp500": 5600.0,
              "vix": 16.0, "stablecoin_supply_usd": 1.6e11}
    hoy = reloj.date()
    filas = [(nombre, hoy - timedelta(days=k), round(base * (1 + _onda(k, 0.5)), 4), MARCA, reloj - timedelta(hours=1))
             for nombre, base in series.items() for k in range(300, 0, -1)]
    await c.executemany("INSERT INTO external_macro_observation (series, observed_on, value, source, fetched_at)"
                        " VALUES ($1,$2,$3,$4,$5)", filas)


async def _eventos(c, reloj: datetime) -> None:
    base = reloj.replace(hour=13, minute=30, second=0, microsecond=0)
    filas = [(f"{MARCA}-{k}", base + timedelta(days=d), f"{MARCA}: evento {k}", 1 + k % 3, MARCA,
              reloj - timedelta(hours=1)) for k, d in enumerate((3, 10, 24, 45))]
    await c.executemany("INSERT INTO macro_event (event_key, event_at, title, importance, source, fetched_at)"
                        " VALUES ($1,$2,$3,$4,$5,$6)", filas)


# ----------------------------------------------------------------- registro de entradas

async def _entradas(c, reloj: datetime) -> None:
    filas = []
    for k, (lado, estado) in enumerate((("largo", "VIGILANDO"), ("largo", "SOMBRA"), ("largo", "SOMBRA"),
                                        ("corto", "VIGILANDO"), ("corto", "SOMBRA"), ("corto", "SOMBRA"))):
        vela = reloj.replace(minute=0, second=0, microsecond=0) - timedelta(hours=k + 1)
        foto = {"marca": MARCA, "filtros": {"tendencia": {"estado": "pasa" if k % 2 else "no", "valor": k,
                                                           "umbral": 3, "motivo": MARCA}},
                "decision": {"tipo_sombra": MARCA if estado == "SOMBRA" else None, "estado": estado.lower()}}
        filas.append((MARCA, "sintetica", "intradia", lado, SIMBOLO, f"{MARCA}-{lado}-{k}", _h("episodio", k), estado,
                      MARCA, vela, vela - timedelta(hours=1), 60, _h("familia"), _h("comun"), _h("calendario"),
                      _h("lectura"), _h("papel"), MARCA, _h("codigo"), _h("foto", k), json.dumps(foto)))
    await c.executemany(
        "INSERT INTO entrada_registro (version, familia, perfil, lado, symbol, clave, episodio, estado, motivo,"
        " vela_cierre, inicio_episodio, tope_retraso_s, huella_familia, huella_comun, huella_calendario,"
        " huella_lectura, huella_papel, codigo_version, huella_codigo, huella_foto, foto) VALUES ($1,$2,$3,$4,$5,$6,"
        " $7,$8,$9,$10,$11,$12,$13,$14,$15,$16,$17,$18,$19,$20,$21::json)", filas)


async def _latidos(c, reloj: datetime) -> None:
    filas = [(reloj.replace(second=0, microsecond=0) - timedelta(minutes=5 * k), ("ok", "ok", "sin_vela")[k - 1], 1.5 + k,
              MARCA, json.dumps({"marca": MARCA, "k": k})) for k in range(3, 0, -1)]
    await c.executemany("INSERT INTO entrada_latido (vela_cierre, estado, duracion_s, codigo_version, detalle)"
                        " VALUES ($1,$2,$3,$4,$5::json)", filas)


# ----------------------------------------------------------------- velas de 4 h que falten, cerradas

async def _velas_4h(c, reloj: datetime) -> int:
    """Hasta VELAS_4H cerradas por perpetuo: las que falten, ANTES de la primera que haya (y empalmando con su
    apertura), o hasta la ultima cerrada antes del reloj si no hay ninguna."""
    total = 0
    tope = reloj.replace(minute=0, second=0, microsecond=0)
    tope -= timedelta(hours=tope.hour % 4)  # la vela abierta; las cerradas empiezan como tarde 4 h antes
    for s in SIMBOLOS:
        hay = await c.fetchval("SELECT count(*) FROM ohlcv WHERE symbol = $1 AND interval = '4hour'"
                               " AND ts + interval '4 hours' <= $2", s, reloj)
        faltan = VELAS_4H - hay
        if faltan <= 0:
            continue
        primera = await c.fetchrow("SELECT ts, open FROM ohlcv WHERE symbol = $1 AND interval = '4hour'"
                                   " ORDER BY ts LIMIT 1", s)
        ancla, base = (primera["ts"], float(primera["open"])) if primera else (tope, PRECIO[s])
        filas = []
        previo = base * (1 + _onda(-faltan - 1))
        for j in range(-faltan, 0):
            cierre = base * (1 + _onda(j))
            abre = previo
            alto = max(abre, cierre) * (1 + 0.004 + 0.002 * (j % 5) / 5)
            bajo = min(abre, cierre) * (1 - 0.004 - 0.002 * (j % 3) / 3)
            vol = 1000.0 + (j * 37) % 500
            filas.append((ancla + timedelta(hours=4 * j), s, "4hour", round(abre, 4), round(alto, 4), round(bajo, 4),
                          round(cierre, 4), vol, round(vol * (0.45 + 0.1 * ((j * 13) % 7) / 7), 4), 5000 - j,
                          2400 - j // 2))
            previo = cierre
        await c.executemany("INSERT INTO ohlcv (ts, symbol, interval, open, high, low, close, volume, buy_volume, tx,"
                            " btx) VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11)", filas)
        total += len(filas)
    return total


PLANTAS = {
    "signal_observation": _senales, "scalp_signal_snapshot": _scalp, "daily_session_agg": _diario,
    "daily_verdict_snapshot": _veredictos, "metric_baseline": _baselines, "external_macro_observation": _macro,
    "macro_event": _eventos, "entrada_registro": _entradas, "entrada_latido": _latidos,
}


async def planta(c, reloj: datetime, fuera: set[str] = frozenset()) -> list[str]:
    """Planta lo que falte y devuelve una linea por tabla: «<tabla>: N filas sinteticas» o por que no."""
    lineas = []
    # La particion del dia de scalp_signal_snapshot. La funcion crea en current_schema(), que con el reloj plantado
    # seria el esquema del reloj: aqui, solo para ella, el search_path sin el.
    async with c.transaction():
        await c.execute("SET LOCAL search_path = public, pg_catalog")
        await c.execute("SELECT ensure_temporal_partitions($1::timestamptz, 1, 0)", reloj)
    for cabeza, tablas in GRUPOS.items():
        if cabeza in fuera:
            lineas += [f"{t}: no se planta (--sin-sintetico)" for t in tablas]
            continue
        if cabeza == "ohlcv":
            n = await _velas_4h(c, reloj)
            lineas.append(f"ohlcv: {n} velas 4hour sinteticas cerradas (hasta {VELAS_4H} por perpetuo)")
            continue
        antes = await c.fetchval(f"SELECT count(*) FROM {cabeza}")
        if antes:
            lineas += [f"{t}: ya tiene filas ({cabeza}: {antes}); no se planta" for t in tablas]
            continue
        async with c.transaction():
            await PLANTAS[cabeza](c, reloj)
        for t in tablas:
            lineas.append(f"{t}: {await c.fetchval(f'SELECT count(*) FROM {t}')} filas sinteticas")
    return lineas
