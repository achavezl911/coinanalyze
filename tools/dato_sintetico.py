"""DATO SINTETICO para las rutas que leen tablas que la muestra de mercado no trae (fase 2, PR 24 R2 y R3).

Sin estas filas, 15 rutas comparan vacio contra vacio y un cambio en ellas no se ve. compara_rutas.py las planta en
la base de la corrida DESPUES de la muestra y ANTES de servir, con su reloj ya plantado (los disparadores que fijan
registered_at con clock_timestamp() dan ese reloj), y nunca en la base vacia de referencia.

DETERMINISTA: todo sale del reloj de la corrida y de formulas fijas (ni azar ni la hora de la maquina); en una base
nueva los ids de identidad empiezan en 1, asi que dos bases con el mismo dato de partida acaban con las mismas filas.
NADA REAL: precios y cifras inventados; donde la tabla tiene un texto libre lleva MARCA.

R3 · POR TABLA. MAPA (abajo, en codigo) dice que tablas de dato lee cada una de las 15 y en que ventana; el
comparador cuenta sus filas en cada corrida y una ruta con una de sus tablas a 0 es SIN JUICIO, aunque su URL
difiera de la base vacia. Cada tabla de PLANTAS que esta VACIA se planta, tenga o no filas otra de su ruta; las
hijas cuelgan de las filas que haya en su madre (claves ajenas respetadas). Una tabla con filas no se toca (la copia
del espejo usa las suyas; una segunda corrida no planta otra vez). La que no se puede plantar queda vacia y su
linea dice por que: el comparador la marca. Las de mercado (ohlcv, funding_rate, open_interest, trades) solo se
plantan si estan vacias: con la muestra traen las suyas.
"""

from __future__ import annotations

import hashlib
import json
import math
import sys
from datetime import UTC, date, datetime, time, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

RAIZ = Path(__file__).resolve().parents[1]
MARCA = "sintetico-compara"
SIMBOLOS = ("BTCUSDT_PERP.A", "ETHUSDT_PERP.A", "SOLUSDT_PERP.A")  # los perpetuos de app/config.py
SIMBOLO = SIMBOLOS[0]  # el de MUESTRA en compara_rutas.py
ACTIVO = "BTC"  # su activo base: las tablas de spot se guardan por activo
PRECIO = {"BTCUSDT_PERP.A": 47000.0, "ETHUSDT_PERP.A": 3100.0, "SOLUSDT_PERP.A": 140.0}
VELAS_4H = 240  # 40 dias cerrados por simbolo: /api/level/breakout pide 42 y 10 intentos resueltos en el corpus
VELAS_1M = 360  # 6 h de velas de 1 min, solo si el simbolo no tiene ninguna en el ultimo dia
SESIONES = 90
NUEVA_YORK = ZoneInfo("America/New_York")
RELOJ_PASADO = "reloj_sintetico"  # esquema de un instante: un DISPARADO resuelto se registro ANTES del reloj

# EL MAPA: tabla de dato -> {ruta: ventana que lee}. La ventana es SQL sobre la tabla ($1 = el reloj de la corrida);
# None: la tabla entera. Salido de una sonda por consulta de las 15 sobre la muestra + este sintetico (R3).
SENALES = ("/api/signals/ledger", "/api/signals/outcomes", "/api/signals/execution", "/api/signals/replay",
           "/api/signals/visibility")
SWING = ("/api/swing-score", "/api/external-macro")  # external-macro alinea con swing_score: lee lo mismo y mas
_S = f"symbol = '{SIMBOLO}'"
_DIA = "ts <= $1 AND ts > $1 - interval '1 day'"
# Los DISPARADOS: las velas de 1 min y los cobros de funding de su vida son lo que /api/entradas resuelve.
_VIDAS = ("(SELECT symbol, vela_cierre, date_trunc('minute', registered_at) + interval '1 minute' AS entrada,"
          " least($1, (foto->'plan'->'caducidad'->>'caduca_en')::timestamptz) AS fin"
          " FROM entrada_registro WHERE estado = 'DISPARADO')")
# La sesion asia del dia del reloj (00:00-08:00 UTC), hasta el reloj.
ASIA = (f"symbol = '{ACTIVO}' AND ts >= date_trunc('day', $1 AT TIME ZONE 'UTC') AT TIME ZONE 'UTC'"
        " AND ts < date_trunc('day', $1 AT TIME ZONE 'UTC') AT TIME ZONE 'UTC' + interval '8 hours' AND ts < $1")
MAPA: dict[str, dict[str, str | None]] = {
    "signal_observation": dict.fromkeys(SENALES, f"{_S} AND observed_at <= $1"),
    "signal_outcome": dict.fromkeys(("/api/signals/outcomes", "/api/signals/visibility")),
    "signal_execution_snapshot": {"/api/signals/execution": None},
    "signal_replay_frame": {"/api/signals/replay": None},
    "signal_outcome_final_visibility": {"/api/signals/visibility": None},
    "scalp_signal_snapshot": {"/api/scalp/signals": f"{_S} AND ts <= $1"},
    "daily_session_agg": {**dict.fromkeys(("/api/daily", "/api/macro-context", *SWING), _S),
                          "/api/carry/matriz": None},
    "daily_verdict_snapshot": {"/api/verdicts": _S},
    "daily_verdict_outcome": {"/api/verdicts": None},
    "metric_baseline": {"/api/baselines": f"{_S} AND metric = 'delta_ratio'"},
    # app/external_macro.py: observed_on >= current_date - 800 (la fecha de la maquina); y todos los eventos pasados
    # (dicen hasta donde publico cada fuente del calendario) mas los de los 180 dias siguientes
    "external_macro_observation": {"/api/external-macro": "observed_on >= current_date - 800"},
    "macro_event": {"/api/external-macro": "event_at < $1::timestamptz + interval '180 days'"},
    "entrada_registro": {"/api/entradas": None},
    "entrada_reglamento": {"/api/entradas": None},
    "entrada_resultado": {"/api/entradas": None},
    "entrada_latido": {"/api/entradas": None},
    "ohlcv": {"/api/level/breakout": f"{_S} AND interval = '4hour' AND ts + interval '4 hours' <= $1",
              **dict.fromkeys(SWING, f"{_S} AND interval = '1min' AND {_DIA}"),
              "/api/entradas": f"interval = '1min' AND EXISTS (SELECT 1 FROM {_VIDAS} d WHERE d.symbol = ohlcv.symbol"
                               " AND ohlcv.ts >= d.vela_cierre AND ohlcv.ts <= d.fin)"},
    "funding_rate": {"/api/entradas": "interval = '5min' AND extract(minute FROM ts) = 55 AND extract(hour FROM ts"
                                      " + interval '5 minutes') IN (0, 8, 16) AND EXISTS (SELECT 1 FROM"
                                      f" {_VIDAS} d WHERE d.symbol = funding_rate.symbol AND funding_rate.ts"
                                      " + interval '5 minutes' BETWEEN d.entrada AND d.fin)"},
    "open_interest": dict.fromkeys(SWING, f"{_S} AND {_DIA}"),
    "futures_trades_realtime": dict.fromkeys(SWING, f"{_S} AND {_DIA}"),
    "spot_trades_agg": dict.fromkeys(SWING, f"symbol = '{ACTIVO}' AND {_DIA}"),
    "spot_trades_realtime": dict.fromkeys(SWING, f"symbol = '{ACTIVO}' AND {_DIA}"),
    "data_gap": dict.fromkeys(("/api/daily", *SWING, "/api/entradas")),
    # PR 25: la sesion asia de las rutas de sesion (la muestra no la trae) y las dos del lote 2 que leen tablas de fuera
    "orderflow_celda": dict.fromkeys(("/api/orderflow/sesiones", "/api/orderflow/tpo", "/api/orderflow/vwap"), ASIA),
    "derivados_vivo": {"/api/derivados/vivo": f"symbol = '{ACTIVO}'",
                       "/api/base/trimestrales": f"starts_with(symbol, '{ACTIVO}') AND ts <= $1"},
    "funding_pago": dict.fromkeys(("/api/funding/bolsas", "/api/base/trimestrales", "/api/carry/bolsas"),
                                  f"symbol = '{ACTIVO}' AND ts <= $1"),
    "bot_estado": {"/api/posicion": "clave = 'bot'"},
}
# Las que se leen y con 0 filas estan BIEN: no deciden el juicio (se listan igual, con sus filas).
HUECO = {"data_gap": "huecos declarados: 0 filas es que no hay hueco que tape el dato"}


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


# Las hijas cuelgan de las ultimas 60 observaciones que haya, sinteticas o no.
_MADRES = ("SELECT * FROM (SELECT observation_id, observed_at, observed_minute, direction,"
           " coalesce(reference_price, $1) AS reference_price FROM signal_observation ORDER BY observation_id DESC"
           " LIMIT 60) o ORDER BY observation_id")


async def _salidas(c, reloj: datetime) -> str | None:
    """signal_outcome: 1, 5 y 15 min de cada una de las ultimas 60 observaciones que haya (sinteticas o no)."""
    filas = await c.fetch(_MADRES, PRECIO[SIMBOLO])
    salidas = []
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
    await c.executemany(
        "INSERT INTO signal_outcome (observation_id, horizon_minutes, window_start, window_end, due_at, next_attempt_at,"
        " path_start_delay_seconds, bars_expected, bars_found, status, attempts, last_attempt_at, finalized_at,"
        " final_reason, entry_reference_price, end_price, max_high, min_low, market_return_pct, up_excursion_pct,"
        " down_excursion_pct, directional_return_pct, mfe_pct, mae_pct, created_at) VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9,"
        " $10,$11,$12,$13,$14,$15,$16,$17,$18,$19,$20,$21,$22,$23,$24,$25)", salidas)
    return None if filas else "sin filas madre en signal_observation"


async def _ejecuciones(c, reloj: datetime) -> str | None:
    filas = await c.fetch(_MADRES, PRECIO[SIMBOLO])
    ejecuciones = []
    for n, o in enumerate(filas):
        precio = o["reference_price"]
        if o["direction"] not in ("long", "short"):
            continue
        for k, bolsa in enumerate(("binance", "bybit")):
            bid = round(precio - 0.5 - k, 2)
            ask = round(precio + 0.5 + k, 2)
            mid = round((bid + ask) / 2, 3)
            curva = {"marca": MARCA, "1000": {"bps": round(0.4 + k / 10, 3)}, "10000": {"bps": round(1.1 + k / 10, 3)}}
            ejecuciones.append((o["observation_id"], 1, bolsa, o["observed_at"] + timedelta(seconds=1),
                                o["observed_at"] - timedelta(seconds=1), 2.0, "valid", None, 20, 20, 20, bid, ask,
                                mid, round((ask - bid) / mid * 10000, 4), 250000.0 + n * 100, 240000.0 + n * 90,
                                _h("libro", n, bolsa), json.dumps(curva), o["observed_at"] + timedelta(seconds=2)))
    await c.executemany(
        "INSERT INTO signal_execution_snapshot (observation_id, snapshot_version, exchange, captured_at, book_ts,"
        " book_age_seconds, status, reason, levels_reported, bid_levels_valid, ask_levels_valid, best_bid_px,"
        " best_ask_px, mid_px, spread_bps, bid_depth_usd, ask_depth_usd, source_book_hash, cost_curve, created_at)"
        " VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11,$12,$13,$14,$15,$16,$17,$18,$19::jsonb,$20)", ejecuciones)
    return None if ejecuciones else "sin observaciones long/short en signal_observation"


async def _marcos(c, reloj: datetime) -> str | None:
    filas = await c.fetch(_MADRES, PRECIO[SIMBOLO])
    marcos = []
    for n, o in enumerate(filas):
        contexto = {"marca": MARCA, "precio": o["reference_price"], "n": n}
        marcos.append((o["observation_id"], 1, o["observed_at"],
                       hashlib.sha256(json.dumps(contexto, sort_keys=True).encode()).hexdigest(), json.dumps(contexto),
                       o["observed_at"] + timedelta(seconds=3)))
    await c.executemany(
        "INSERT INTO signal_replay_frame (observation_id, context_version, context_as_of, context_hash, context,"
        " created_at) VALUES ($1,$2,$3,$4,$5::jsonb,$6)", marcos)
    return None if filas else "sin filas madre en signal_observation"


async def _visibilidad(c, reloj: datetime) -> str | None:
    await c.execute(
        """INSERT INTO signal_outcome_final_visibility (outcome_id, visibility_version, outcome_version, source_status,
             source_finalized_at, verified_visible_at, created_at)
           SELECT outcome_id, 1, outcome_version, status, finalized_at,
                  finalized_at + interval '5 seconds', finalized_at + interval '5 seconds'
           FROM (SELECT * FROM signal_outcome WHERE status <> 'pending' AND finalized_at + interval '5 seconds' <= $1
                 ORDER BY outcome_id DESC LIMIT 500) so
           ORDER BY outcome_id""", reloj)
    return "sin salidas finales en signal_outcome"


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
        # Las ultimas cinco sesiones con la regla en vigor y el resto con la anterior, cada una con su regimen: la
        # respuesta por defecto de /api/verdicts sirve las dos y asi se compara con filas de ambas.
        version, regimen = ("daily-verdict-v5", 3) if k >= len(sesiones) - 5 else ("daily-verdict-v4", 2)
        fin = fin_de_sesion(d)
        visto = fin + timedelta(minutes=5)
        cierre = round(PRECIO[SIMBOLO] * (1 + _onda(k + 1)), 4)
        filas.append((d, SIMBOLO, 1, version, visto, fin, fin - timedelta(minutes=1), regimen, 2,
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


async def _retornos(c, reloj: datetime) -> str | None:
    """Los retornos a +7 y +14 sesiones de calendario de cada veredicto que haya, contra el cierre de
    daily_session_agg de esa sesion si lo hay."""
    await c.execute(
        """INSERT INTO daily_verdict_outcome (snapshot_id, outcome_version, horizon_sessions, target_session_date,
             target_price_close, target_session_coverage_version, source_projection_updated_at, return_pct, recorded_at)
           SELECT v.snapshot_id, 1, h.h, t.session_date, t.price_close, 2, t.updated_at,
                  round(((t.price_close / v.session_price_close - 1) * 100)::numeric, 6)::float8,
                  t.updated_at + interval '1 minute'
           FROM daily_verdict_snapshot v
           CROSS JOIN (VALUES (7), (14)) AS h(h)
           JOIN daily_session_agg t ON t.symbol = v.symbol AND t.session_date = v.session_date + h.h
           WHERE t.updated_at + interval '1 minute' <= $1
           ORDER BY v.snapshot_id, h.h""", reloj)
    return "sin veredicto en daily_verdict_snapshot con su sesion +7/+14 en daily_session_agg"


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

_REGISTRO = ("INSERT INTO entrada_registro (version, familia, perfil, lado, symbol, clave, episodio, estado, motivo,"
             " vela_cierre, inicio_episodio, caduca_en, tope_retraso_s, huella_familia, huella_comun, huella_calendario,"
             " huella_lectura, huella_papel, codigo_version, huella_codigo, huella_foto, foto) VALUES ($1,$2,$3,$4,$5,"
             " $6,$7,$8,$9,$10,$11,$12,$13,$14,$15,$16,$17,$18,$19,$20,$21,$22::json)")


def _app():
    """Los modulos de app/entradas de ESTE arbol (el del comparador): el resolutor da el resultado que se guarda."""
    if str(RAIZ) not in sys.path:
        sys.path.insert(0, str(RAIZ))
    from app.entradas import reglamento, resolutor, resultados

    return reglamento, resolutor, resultados


async def _con_reloj(c, instante: datetime, sql: str, filas: list) -> None:
    """Inserta con now() y clock_timestamp() = `instante`: el disparador de entrada_registro pone registered_at con
    el reloj de la BASE, y un DISPARADO que ya acabo se registro antes del reloj de la corrida. Esquema propio solo
    dentro de esta transaccion; el search_path de antes se repone (SET LOCAL dura hasta el final de la de fuera)."""
    previo = await c.fetchval("SELECT current_setting('search_path')")
    literal = "'" + instante.isoformat() + "'"
    await c.execute(f"CREATE SCHEMA IF NOT EXISTS {RELOJ_PASADO}")
    for funcion in ("now", "clock_timestamp", "statement_timestamp", "transaction_timestamp"):
        await c.execute(f"CREATE OR REPLACE FUNCTION {RELOJ_PASADO}.{funcion}() RETURNS timestamptz"
                        f" LANGUAGE sql STABLE AS $$ SELECT timestamptz {literal} $$")
    await c.execute(f"SET LOCAL search_path = {RELOJ_PASADO}, pg_catalog, public")
    await c.executemany(sql, filas)
    await c.execute("SELECT set_config('search_path', $1, true)", previo)
    await c.execute(f"DROP SCHEMA {RELOJ_PASADO} CASCADE")


def _foto(stop: float, t1: float, nivel: float, entrada: float, vela: datetime, caduca: datetime,
          estado: str) -> dict:
    """La foto de un plan en largo con lo que el resolutor lee: entrada a mercado, stop, T1-T3, invalidacion,
    caducidad, costes por pata (con P&L) y la vela del perfil."""
    return {"marca": MARCA, "plan": {
        "entrada": {"tipo": "mercado", "precio": None, "banda_pesimista_bps": 1.0},
        "stop": {"precio": stop}, "objetivos": [t1, round(t1 * 1.01, 4), round(t1 * 1.02, 4)],
        "invalidacion": {"nivel": nivel, "reloj": vela.isoformat()}, "caducidad": {"caduca_en": caduca.isoformat()},
        "costes": {"entrada": {"componentes_bps": {"taker": 5.5, "spread": 1.0}, "total_bps": 6.5},
                   "objetivo": {"componentes_bps": {"maker": 2.0}, "total_bps": 2.0},
                   "stop": {"componentes_bps": {"taker": 5.5, "deslizamiento": 1.5}, "total_bps": 7.0}},
        "distancias_bps": {"stop": round((entrada - stop) / entrada * 10_000, 4)}},
        "parametros": {"comun": {"perfiles": {"intradia": {"vela_min": 60}}}},
        "filtros": {"tendencia": {"estado": "pasa", "valor": 1, "umbral": 1, "motivo": MARCA}},
        "decision": {"tipo_sombra": MARCA if estado == "SOMBRA" else None, "estado": estado.lower()}}


def _fila(version: str, clave: str, estado: str, vela: datetime, caduca: datetime, foto: dict) -> tuple:
    return (version, "sintetica", "intradia", "largo", SIMBOLO, clave, _h("episodio", version, clave), estado, MARCA,
            vela, vela - timedelta(hours=1), caduca if estado == "DISPARADO" else None, 60, _h("familia"),
            _h("comun"), _h("calendario"), _h("lectura"), _h("papel"), MARCA, _h("codigo"), _h("foto", clave),
            json.dumps(foto))


async def _episodio(c, reloj: datetime) -> str | None:
    """El DISPARADO de v2 que acaba en STOP, FINAL, y su SOMBRA de v1 (mismo episodio y vela: el barrido emparejado),
    sobre las velas de 1 min de SIMBOLO que haya: la primera pareja (a, b), de la mas reciente hacia atras, en que
    el resolutor da STOP FINAL con el stop en el minimo de b. Se registran a vela+30 s (entrada en b)."""
    _, RES, RS = _app()
    velas = await c.fetch("SELECT ts, open, high, low FROM ohlcv WHERE symbol = $1 AND interval = '1min'"
                          " AND ts > $2::timestamptz - interval '1 day' AND ts <= $2::timestamptz - interval '46 minutes'"
                          " ORDER BY ts DESC",
                          SIMBOLO, reloj)
    for b, a in zip(velas, velas[1:], strict=False):
        if b["ts"] - a["ts"] != timedelta(minutes=1) or not a["low"] > b["low"] < b["open"]:
            continue
        vela, stop = a["ts"], float(b["low"])
        t1, caduca = round(max(float(a["high"]), float(b["high"])) * 1.02, 4), vela + timedelta(hours=4)
        foto = _foto(stop, t1, round(stop * 0.98, 4), float(b["open"]), vela, caduca, "DISPARADO")
        r = await RS.resolver_fila(c, {"registro_id": None, "version": "v2", "estado": "DISPARADO", "lado": "largo",
                                       "perfil": "intradia", "symbol": SIMBOLO, "vela_cierre": vela,
                                       "registered_at": vela + timedelta(seconds=30), "foto": foto}, reloj)
        if r["salida"] == RES.STOP and r["firmeza"] == RES.FINAL:
            sombra = {**foto, "decision": {"tipo_sombra": MARCA, "estado": "sombra"}}
            await _con_reloj(c, vela + timedelta(seconds=30), _REGISTRO, [
                _fila("v1", f"{MARCA}-barrido", "SOMBRA", vela, caduca, sombra),
                _fila("v2", f"{MARCA}-barrido", "DISPARADO", vela, caduca, foto)])
            return None
    return f"sin DISPARADO resuelto: ninguna pareja de velas de 1 min de {SIMBOLO} acaba en STOP FINAL"


async def _abierto(c, reloj: datetime) -> None:
    """Un DISPARADO de v2 ABIERTO (stop, T1 y nivel fuera de todo precio) registrado una hora antes del ultimo
    cobro de funding (00, 08 o 16 UTC) anterior al reloj: sin resultado guardado, la ruta lee su foto, sus velas,
    sus huecos y ese cobro de funding_rate."""
    cobro = (reloj - timedelta(minutes=10)).replace(minute=0, second=0, microsecond=0)
    while cobro.hour % 8:
        cobro -= timedelta(hours=1)
    vela, caduca = cobro - timedelta(hours=1), reloj.replace(second=0, microsecond=0) + timedelta(days=2)
    foto = _foto(1.0, 1e9, 0.5, PRECIO[SIMBOLO], vela, caduca, "DISPARADO")
    await _con_reloj(c, vela + timedelta(seconds=30), _REGISTRO, [_fila("v2", f"{MARCA}-abierto", "DISPARADO", vela,
                                                                         caduca, foto)])


async def _entradas(c, reloj: datetime) -> str | None:
    filas = []
    for k, (lado, estado) in enumerate((("largo", "VIGILANDO"), ("largo", "SOMBRA"), ("largo", "SOMBRA"),
                                        ("corto", "VIGILANDO"), ("corto", "SOMBRA"), ("corto", "SOMBRA"))):
        vela = reloj.replace(minute=0, second=0, microsecond=0) - timedelta(hours=k + 1)
        foto = {"marca": MARCA, "filtros": {"tendencia": {"estado": "pasa" if k % 2 else "no", "valor": k,
                                                           "umbral": 3, "motivo": MARCA}},
                "decision": {"tipo_sombra": MARCA if estado == "SOMBRA" else None, "estado": estado.lower()}}
        filas.append((MARCA, "sintetica", "intradia", lado, SIMBOLO, f"{MARCA}-{lado}-{k}", _h("episodio", k), estado,
                      MARCA, vela, vela - timedelta(hours=1), None, 60, _h("familia"), _h("comun"), _h("calendario"),
                      _h("lectura"), _h("papel"), MARCA, _h("codigo"), _h("foto", k), json.dumps(foto)))
    await c.executemany(_REGISTRO, filas)
    # R3: la rama de resultado, resolutor y barrido de /api/entradas (un DISPARADO que acabo y uno abierto)
    nota = await _episodio(c, reloj)
    await _abierto(c, reloj)
    return nota


async def _resultados(c, reloj: datetime) -> str | None:
    """entrada_resultado: lo que la API guarda en segundo plano (app/entradas/resultados.asentar_pendientes) con el
    reloj de la corrida: el FINAL de cada DISPARADO y el hipotetico de su SOMBRA emparejada."""
    _, _, RS = _app()
    await RS.asentar_pendientes(c)
    return "ningun DISPARADO de entrada_registro tiene resultado FINAL"


async def _reglamento(c, reloj: datetime) -> None:
    """entrada_reglamento: las filas que el reglamento del arbol espera, salvo la penultima con OTRA huella y la
    ultima sin registrar (las tres ramas de registro_en_base)."""
    R, _, _ = _app()
    esperados = R.registros_esperados(R.cargar_valido())
    filas = [(f["etiqueta"], f["bloque"], f["huella"], json.dumps(f["contenido"])) for f in esperados[:-2]]
    filas.append((esperados[-2]["etiqueta"], esperados[-2]["bloque"], _h("reglamento"), json.dumps({"marca": MARCA})))
    await c.executemany("INSERT INTO entrada_reglamento (etiqueta, bloque, huella, contenido) VALUES ($1,$2,$3,$4::json)",
                        filas)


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


async def _velas_1m(c, reloj: datetime) -> int:
    """VELAS_1M de 1 min de SIMBOLO hasta el minuto anterior al reloj, solo si no tiene ninguna en el ultimo dia."""
    if await c.fetchval("SELECT count(*) FROM ohlcv WHERE symbol = $1 AND interval = '1min' AND ts <= $2"
                        " AND ts > $2 - interval '1 day'", SIMBOLO, reloj):
        return 0
    fin = reloj.replace(second=0, microsecond=0)
    filas = []
    for j in range(VELAS_1M, 0, -1):
        abre, cierre = (PRECIO[SIMBOLO] * (1 + _onda(k, 0.1)) for k in (j + 1, j))
        vol = 10.0 + j % 7
        filas.append((fin - timedelta(minutes=j), SIMBOLO, "1min", round(abre, 2), round(max(abre, cierre) + 3, 2),
                      round(min(abre, cierre) - 3, 2), round(cierre, 2), vol, round(vol * 0.55, 4), 300 + j, 160 + j))
    await c.executemany("INSERT INTO ohlcv (ts, symbol, interval, open, high, low, close, volume, buy_volume, tx,"
                        " btx) VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11)", filas)
    return len(filas)


# ----------------------------------------------------------------- mercado: solo si la tabla esta vacia

def _cada(reloj: datetime, minutos: int, n: int) -> list[datetime]:
    """Los n instantes de `minutos` en `minutos` anteriores al reloj, del mas viejo al mas reciente."""
    fin = reloj.replace(second=0, microsecond=0)
    fin -= timedelta(minutes=fin.minute % minutos)
    return [fin - timedelta(minutes=minutos * k) for k in range(n, 0, -1)]


async def _funding(c, reloj: datetime) -> None:
    filas = []
    for s in SIMBOLOS:
        for k, ts in enumerate(_cada(reloj, 5, 288)):
            v = [round(0.01 + _onda(k + j, 0.05), 6) for j in range(3)]
            filas.append((ts, s, "5min", v[0], max(v) + 0.0005, min(v) - 0.0005, v[2]))
    await c.executemany("INSERT INTO funding_rate (ts, symbol, interval, fr_open, fr_high, fr_low, fr_close)"
                        " VALUES ($1,$2,$3,$4,$5,$6,$7)", filas)


async def _interes(c, reloj: datetime) -> None:
    filas = []
    for s in SIMBOLOS:
        for k, ts in enumerate(_cada(reloj, 5, 288)):
            v = [round(PRECIO[s] * 1000 * (1 + _onda(k + j, 0.1)), 2) for j in range(2)]
            filas.append((ts, s, "5min", v[0], max(v) * 1.001, min(v) * 0.999, v[1]))
    await c.executemany("INSERT INTO open_interest (ts, symbol, interval, oi_open, oi_high, oi_low, oi_close)"
                        " VALUES ($1,$2,$3,$4,$5,$6,$7)", filas)


def _flujo(k: int, bolsa: str) -> tuple[float, float]:
    peso = {"binance": 0.6, "bybit": 0.4}[bolsa]
    return round(peso * (50000 + _onda(k, 30000)), 2), round(peso * (50000 + _onda(k + 3, 30000)), 2)


def _bolsas(k: int) -> dict[str, tuple[float, float]]:
    """(compra, venta) en USD por bolsa y la suma de las dos ('combined', venue_count 2)."""
    partes = {b: _flujo(k, b) for b in ("binance", "bybit")}
    partes["combined"] = tuple(round(sum(p[i] for p in partes.values()), 2) for i in (0, 1))
    return partes


async def _trades(c, reloj: datetime, tabla: str, simbolo: str) -> None:
    """Tiempo real de futuros o de spot: un cubo por minuto en 6 h, por bolsa y combinado."""
    grandes = "large_buy_usd, large_sell_usd" if tabla.startswith("futures") else "inst_buy_usd, inst_sell_usd"
    filas = []
    for k, ts in enumerate(_cada(reloj, 1, 360)):
        for bolsa, (compra, venta) in _bolsas(k).items():
            filas.append((ts, simbolo, bolsa, compra, venta, round(compra * 0.3, 2), round(venta * 0.3, 2),
                          40 + k % 13, round(PRECIO[SIMBOLO] * (1 + _onda(k, 0.1)), 2),
                          int(ts.timestamp() * 1000) + 59_000, 2 if bolsa == "combined" else 1))
    await c.executemany(f"INSERT INTO {tabla} (ts, symbol, exchange, buy_vol_usd, sell_vol_usd, {grandes},"
                        " trade_count, last_px, last_event_ms, venue_count) VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11)",
                        filas)


async def _spot_agg(c, reloj: datetime) -> None:
    filas = []
    for k, ts in enumerate(_cada(reloj, 1, 360)):
        for bolsa, (compra, venta) in _bolsas(k + 1).items():
            tercio_c, tercio_v = round(compra * 0.3, 2), round(venta * 0.3, 2)
            filas.append((ts, ACTIVO, bolsa, "1min", compra, venta, tercio_c, tercio_v, tercio_c, tercio_v,
                          tercio_c, tercio_v, 40 + k % 13, 60, 2 if bolsa == "combined" else 1))
    await c.executemany(
        "INSERT INTO spot_trades_agg (ts, symbol, exchange, interval, buy_vol_usd, sell_vol_usd, inst_buy_usd,"
        " inst_sell_usd, mid_buy_usd, mid_sell_usd, retail_buy_usd, retail_sell_usd, trade_count, covered_seconds,"
        " venue_count) VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11,$12,$13,$14,$15)", filas)


async def _futuros_rt(c, reloj: datetime) -> None:
    await _trades(c, reloj, "futures_trades_realtime", SIMBOLO)


async def _spot_rt(c, reloj: datetime) -> None:
    await _trades(c, reloj, "spot_trades_realtime", ACTIVO)


# ----------------------------------------------------------------- PR 25 · lo que la muestra no trae de las rutas movidas
# y de las del lote 2 que la red de PR 24 no conocia (derivados en vivo, posicion del bot)

def _dia(reloj: datetime) -> datetime:
    return reloj.astimezone(UTC).replace(hour=0, minute=0, second=0, microsecond=0)


async def _celdas_asia(c, reloj: datetime) -> int:
    """La muestra guarda 6 h de orderflow_celda y la sesion asia (00:00-08:00 UTC) cae fuera: las celdas de ACTIVO de
    esa sesion del dia del reloj (hasta el reloj), por minuto en dos venues y tres niveles, si no tiene ninguna. Se
    planta por VENTANA: la tabla tiene las suyas."""
    if await c.fetchval(f"SELECT count(*) FROM orderflow_celda WHERE {ASIA}", reloj):
        return 0
    filas, t = [], _dia(reloj)
    fin = min(t + timedelta(hours=8), reloj.replace(second=0, microsecond=0))
    k = 0
    while t < fin:
        centro = round(PRECIO[SIMBOLO] * (1 + _onda(k, 0.2)))
        for j, venue in enumerate(("binance_usdm", "binance_spot")):
            for d in (-1, 0, 1):
                compra = round(0.05 + 0.01 * ((k + j + d) % 7), 4)
                venta = round(0.05 + 0.01 * ((k + 2 * j - d) % 5), 4)
                filas.append((t, venue, ACTIVO, centro + d, compra, venta, round(compra * (centro + d), 2),
                              round(venta * (centro + d), 2), 1 + (k + d) % 3, 1 + (k + j) % 2))
        t += timedelta(minutes=1)
        k += 1
    await c.executemany("INSERT INTO orderflow_celda (ts, venue, symbol, nivel, compra_base, venta_base, compra_usd,"
                        " venta_usd, compras, ventas) VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9,$10)", filas)
    return len(filas)


def _trimestral(reloj: datetime) -> str:
    """El trimestral de Binance que vence el ultimo viernes del trimestre que viene (AAMMDD)."""
    mes = (reloj.month - 1) // 3 * 3 + 7  # el primero de detras del trimestre que viene
    fin = date(reloj.year + (mes - 1) // 12, (mes - 1) % 12 + 1, 1) - timedelta(days=1)
    return f"{FUTURES_PAR}_{fin - timedelta(days=(fin.weekday() - 4) % 7):%y%m%d}"


async def _pagos(c, reloj: datetime) -> None:
    """funding_pago de ACTIVO: 100 dias de pagos cada 8 h de Binance y cada 4 h de Bybit, con signos distintos."""
    for venue, horas, signo in (("binance_usdm", 8, 1), ("bybit_linear", 4, -1)):
        fin = reloj.astimezone(UTC).replace(minute=0, second=0, microsecond=0)
        fin -= timedelta(hours=fin.hour % horas)
        pagos = [fin - timedelta(hours=horas * k) for k in range(100 * 24 // horas)]
        await c.executemany("INSERT INTO funding_pago (venue, symbol, ts, tasa, intervalo_h, recibido) VALUES ($1,$2,$3,$4,$5,$6)",
                            [(venue, ACTIVO, ts, round(signo * (0.0001 + _onda(k, 0.001)), 8), horas, ts)
                             for k, ts in enumerate(pagos)])


async def _derivados(c, reloj: datetime) -> None:
    """derivados_vivo de ACTIVO: un valor por minuto y venue en la ultima hora (edad corta: estado ok)."""
    filas = []
    for k, ts in enumerate(_cada(reloj, 1, 60)):
        for j, venue in enumerate(("binance_usdm", "bybit_linear")):
            marca = round(PRECIO[SIMBOLO] * (1 + _onda(k + j, 0.1)), 2)
            oi = round(80000 + 1000 * _onda(k, 10) + 5000 * j, 3)
            filas.append((ts, ts + timedelta(seconds=2), venue, ACTIVO, oi, round(oi * marca, 2), marca,
                          round(marca * 0.9998, 2), round(0.0001 + _onda(k, 0.001), 8),
                          ts.replace(minute=0) + timedelta(hours=8 - ts.hour % 8)))
        filas.append((ts, ts + timedelta(seconds=2), "binance_usdm", _trimestral(reloj), oi, round(oi * marca, 2),
                      round(marca * 1.01, 2), marca, None, None))
    await c.executemany("INSERT INTO derivados_vivo (ts, recibido, venue, symbol, oi_base, oi_usd, marca, indice,"
                        " funding_previsto, funding_proximo) VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9,$10)", filas)


async def _bot(c, reloj: datetime) -> None:
    """La fila 'bot' de bot_estado con UNA posicion de SIMBOLO abierta 10 h antes del reloj (lo que /api/posicion
    lee); leida 30 s antes del reloj. MARCA en una clave que la lista blanca de la ruta no deja salir."""
    entrada = PRECIO[SIMBOLO]
    pos = {"marca_sintetica": MARCA, "leida": _iso_z(reloj - timedelta(seconds=30)), "lista": [{
        "symbol": FUTURES_PAR, "lado": "largo", "cantidad": 0.01, "entrada": entrada, "marca": entrada * 1.002,
        "liquidacion": entrada * 0.8, "stop": entrada * 0.98, "objetivo": entrada * 1.04, "apalancamiento": 5,
        "pnl_abierto": 0.94, "actualizada": _iso_z(reloj - timedelta(seconds=30)),
        "abierta": _iso_z(reloj - timedelta(hours=10))}]}
    await c.execute("INSERT INTO bot_estado (clave, ts, estado) VALUES ('bot', $1, $2::jsonb)", reloj,
                    json.dumps({"posiciones": pos}))


def _iso_z(t: datetime) -> str:
    return t.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


FUTURES_PAR = "BTCUSDT"  # el futures_pair de SIMBOLO en app/config.py (MARKET_SYMBOL_CATALOG)
POR_VENTANA = {"orderflow_celda"}  # se plantan si su VENTANA esta vacia aunque la tabla tenga filas; dan sus filas


# Por TABLA, en orden de claves ajenas (madre antes que hija): cada una se planta si esta VACIA. ohlcv aparte.
PLANTAS = {
    "ohlcv": None, "funding_rate": _funding, "open_interest": _interes, "futures_trades_realtime": _futuros_rt,
    "spot_trades_agg": _spot_agg, "spot_trades_realtime": _spot_rt,
    "signal_observation": _senales, "signal_outcome": _salidas, "signal_execution_snapshot": _ejecuciones,
    "signal_replay_frame": _marcos, "signal_outcome_final_visibility": _visibilidad,
    "scalp_signal_snapshot": _scalp, "daily_session_agg": _diario, "daily_verdict_snapshot": _veredictos,
    "daily_verdict_outcome": _retornos, "metric_baseline": _baselines, "external_macro_observation": _macro,
    "macro_event": _eventos, "entrada_reglamento": _reglamento, "entrada_registro": _entradas,
    "entrada_resultado": _resultados, "entrada_latido": _latidos,
    "orderflow_celda": _celdas_asia, "derivados_vivo": _derivados, "funding_pago": _pagos, "bot_estado": _bot,
}
TABLAS = tuple(PLANTAS)
assert set(MAPA) == set(PLANTAS) | set(HUECO), set(MAPA) ^ (set(PLANTAS) | set(HUECO))


async def planta(c, reloj: datetime, fuera: set[str] = frozenset()) -> list[str]:
    """Planta cada tabla VACIA y devuelve una linea por tabla: «<tabla>: N filas sinteticas», por que no se planta,
    o por que se quedo en 0 (y el comparador marcara SIN JUICIO sus rutas)."""
    lineas = []
    # Las particiones del dia del reloj y del anterior. La funcion crea en current_schema(), que con el reloj
    # plantado seria el esquema del reloj: aqui, solo para ella, el search_path sin el.
    async with c.transaction():
        await c.execute("SET LOCAL search_path = public, pg_catalog")
        await c.execute("SELECT ensure_temporal_partitions($1::timestamptz, 1, 0)", reloj)
    for tabla, funcion in PLANTAS.items():
        if tabla in fuera:
            lineas.append(f"{tabla}: no se planta (--sin-sintetico)")
            continue
        if funcion is None:
            n4, n1 = await _velas_4h(c, reloj), await _velas_1m(c, reloj)
            lineas.append(f"ohlcv: {n4} velas 4hour sinteticas cerradas (hasta {VELAS_4H} por perpetuo) y {n1} de"
                          f" 1min (solo si {SIMBOLO} no tiene ninguna en el ultimo dia)")
            continue
        if tabla in POR_VENTANA:
            try:
                async with c.transaction():
                    n = await funcion(c, reloj)
            except Exception as e:  # noqa: BLE001 - nunca en silencio, como abajo
                lineas.append(f"{tabla}: 0 filas sinteticas: no se pudo plantar ({type(e).__name__}: {e})"[:400])
                continue
            lineas.append(f"{tabla}: {n} filas sinteticas" if n else f"{tabla}: ya tiene filas en su ventana; no se planta")
            continue
        antes = await c.fetchval(f"SELECT count(*) FROM {tabla}")
        if antes:
            lineas.append(f"{tabla}: ya tiene filas ({tabla}: {antes}); no se planta")
            continue
        try:
            async with c.transaction():
                nota = await funcion(c, reloj)
        except Exception as e:  # noqa: BLE001 - nunca en silencio: la tabla queda vacia y la linea dice por que
            lineas.append(f"{tabla}: 0 filas sinteticas: no se pudo plantar ({type(e).__name__}: {e})"[:400])
            continue
        n = await c.fetchval(f"SELECT count(*) FROM {tabla}")
        con_nota = nota and (n == 0 or tabla == "entrada_registro")  # entrada_registro: si falta el DISPARADO resuelto
        lineas.append(f"{tabla}: {n} filas sinteticas" + (f"; {nota}" if con_nota else ""))
    return lineas
