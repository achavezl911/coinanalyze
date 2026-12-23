"""La siembra de tests/test_corte_unico.py: por TABLA, dato conocido en el corte T y dato que solo existe DESPUES de T.

La regla que separa los dos, igual para todas: una fila se conoce en T si el instante en que su dato quedo fijo es
<= T. Un cubo (vela, minuto, hora, sesion) queda fijo cuando CIERRA (ts + su duracion), asi que el cubo abierto en T va
con lo de despues aunque su ts sea anterior a T; un suceso (operacion, foto, liquidacion), en su ts.

Lo de despues lleva OTRAS cifras (FACTOR veces el volumen, otro precio, otro reparto): si se cuela en una suma, en una
mediana o en un percentil, la cifra se mueve. NADA REAL. Lo que NO se siembra: una fila vieja corregida despues de T (un
hueco declarado tarde, un cubo reescrito); las tablas guardan una sola version y no dicen cual habia en T. La excepcion
son las velas de 4hour y daily: la que esta en curso en T se guarda ya entonces y se reescribe despues, como hace daily_agg.
Es ademas lo que hace definitiva a la anterior (L39-P, app/datos/ohlcv.py finales).
"""

from __future__ import annotations

import json
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path

from app.config import WS_SYMBOL_MAP
from app.metrics import session_bounds

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ / "tools"))
import dato_sintetico as DS  # noqa: E402

PERP, SPOT, ACTIVO = "BTCUSDT_PERP.A", "BTCUSD.A", "BTC"
FACTOR = 9
DESPUES_H = 12  # horas sembradas despues de T (o tres cubos, si el cubo es mayor)
VENUES = "ARRAY['binance_usdm', 'binance_spot']"
_K = 2_520_000  # la vuelta k se cuenta desde T: los mismos datos sea cual sea el dia en que se corre la prueba
_EPOCA = datetime(1970, 1, 1, tzinfo=UTC)


def _suelo(t: datetime, paso: int) -> datetime:
    return _EPOCA + timedelta(seconds=((t - _EPOCA) // timedelta(seconds=paso)) * paso)


def _serie(t: datetime, paso: int, cierra: int, horas: float, despues: bool) -> str:
    """generate_series de los ts de la rejilla `paso` conocidos en t (ts + cierra <= t), o de los que no lo son."""
    ultimo = _suelo(t - timedelta(seconds=cierra), paso)
    ini, fin = ultimo - timedelta(hours=horas), ultimo
    if despues:
        ini, fin = ultimo + timedelta(seconds=paso), ultimo + max(timedelta(hours=DESPUES_H), timedelta(seconds=3 * paso))
    return f"generate_series('{ini.isoformat()}'::timestamptz, '{fin.isoformat()}', interval '{paso} seconds') AS g(t)"


def _velas(intervalo: str) -> str:
    # 20 dias fuera de la zona (x 1,2): /zone/analysis tiene dos visitas, una acabada mucho antes de T
    return f"""INSERT INTO ohlcv (ts, symbol, interval, open, high, low, close, volume, buy_volume, tx, btx)
SELECT t, s, '{intervalo}', p, p * 1.003, p * 0.997, p * (1 + 0.001 * sin({{k}})), v, v * (0.3 + 0.05 * ({{k}} % 7)) / {{raiz}},
       10, 5
  FROM {{serie}}, unnest(ARRAY['{PERP}', '{SPOT}']) AS s, LATERAL (SELECT (10 + {{k}} % 5) * {{f}} AS v,
       {{px}} * (1 + 0.002 * sin({{k}} / 9.0)) * CASE WHEN t >= {{T}} - interval '40 days' AND t < {{T}} - interval '20 days'
                                                  THEN 1.2 ELSE 1 END AS p) x
 ON CONFLICT (symbol, interval, ts) DO UPDATE SET open = EXCLUDED.open, high = EXCLUDED.high, low = EXCLUDED.low,
       close = EXCLUDED.close, volume = EXCLUDED.volume, buy_volume = EXCLUDED.buy_volume"""


OTROS = ", ".join(f"('{s}', {i})" for i, s in enumerate(sorted(set(WS_SYMBOL_MAP) - {PERP}), 1))
_OTROS = f"""INSERT INTO ohlcv (ts, symbol, interval, open, high, low, close, volume, buy_volume, tx, btx)
SELECT t, o.s, '1min', p, p * 1.003, p * 0.997, p, 10 * {{f}}, 4 * {{f}}, 10, 5 FROM {{serie}}, (VALUES {OTROS}) AS o(s, n),
       LATERAL (SELECT {{px}} / (10 * o.n) * (1 + 0.003 * sin({{k}} / (5.0 + o.n))) AS p) x"""


def _de_5min(tabla: str, p: str, valor: str) -> str:
    return f"""INSERT INTO {tabla} (ts, symbol, interval, {p}_open, {p}_high, {p}_low, {p}_close)
SELECT t, '{PERP}', '5min', x, x, x, x FROM {{serie}}, LATERAL (SELECT {valor} * {{f}} * (1 + 0.01 * sin({{k}})) AS x) y"""


def _agg(tabla: str, simbolo: str, mas: str, ceros: str) -> str:
    return f"""INSERT INTO {tabla} (ts, symbol, exchange, interval, buy_vol_usd, sell_vol_usd, {mas}, trade_count,
       covered_seconds, venue_count)
SELECT t, '{simbolo}', e.x, '1min', 1000.0 * {{f}} * (1 + {{k}} % 3) * e.n, 1500.0 * (1 + {{k}} % 2) * e.n, {ceros}, 5, 60, e.n
  FROM {{serie}}, (VALUES ('binance', 1), ('bybit', 1), ('combined', 2)) AS e(x, n)"""


def _rt(tabla: str, simbolo: str, mas: str) -> str:
    # compras x FACTOR^2: un solo cubo de 5 s que se cuele da la vuelta al signo de la ventana, que es lo que se vota
    return f"""INSERT INTO {tabla} (ts, symbol, exchange, buy_vol_usd, sell_vol_usd, {mas}, trade_count, last_px,
       last_event_ms, venue_count)
SELECT t, '{simbolo}', e.x, 100.0 * {{f}} * {{f}} * (1 + {{k}} % 3) * e.n, 150.0 * (1 + {{k}} % 2) * e.n, 0, 0, 5,
       {{px}} * (1 + 0.0005 * sin({{k}})), (extract(epoch FROM t) * 1000)::bigint + 4000, e.n
  FROM {{serie}}, (VALUES ('binance', 1), ('bybit', 1), ('combined', 2)) AS e(x, n)"""


_POR_HORA = """INSERT INTO {tabla} SELECT h, venue, symbol, {cols}
  FROM (SELECT date_bin('1 hour', ts, '2000-01-01 00:00Z') AS h, * FROM orderflow_celda) c
 WHERE h + interval '1 hour' <= {hasta} GROUP BY h, venue, symbol{nivel} ON CONFLICT DO NOTHING"""

# tabla -> [(paso s, cierra s, horas antes de T, SQL)]. cierra 0: un suceso, conocido en su ts.
SERIES: dict[str, list[tuple[int, int, float, str]]] = {
    "ohlcv": [(60, 60, 34, _velas("1min")), (60, 60, 26, _OTROS), (300, 300, 34, _velas("5min")), (14400, 14400, 2400, _velas("4hour")),
              (86400, 86400, 2400, _velas("daily"))],
    "spot_trades_agg": [(60, 60, 34, _agg("spot_trades_agg", ACTIVO, "inst_buy_usd, inst_sell_usd, mid_buy_usd, "
                                          "mid_sell_usd, retail_buy_usd, retail_sell_usd",
                                          "100.0 * {f}, 50, 0, 0, 100, 100"))],
    "futures_trades_agg": [(60, 60, 34, _agg("futures_trades_agg", PERP, "large_buy_usd, large_sell_usd", "0, 0"))],
    "futures_trades_realtime": [(15, 5, 9, _rt("futures_trades_realtime", PERP, "large_buy_usd, large_sell_usd"))],
    "spot_trades_realtime": [(15, 5, 9, _rt("spot_trades_realtime", ACTIVO, "inst_buy_usd, inst_sell_usd"))],
    "open_interest": [(300, 300, 34, _de_5min("open_interest", "oi", "1e9"))],
    "oi_bybit": [(300, 300, 34, _de_5min("oi_bybit", "oi", "5e8"))],
    "funding_rate": [(300, 300, 34, _de_5min("funding_rate", "fr", "0.01"))],
    "predicted_funding_rate": [(300, 300, 34, _de_5min("predicted_funding_rate", "pfr", "0.01"))],
    "long_short_ratio": [(300, 300, 34, f"""INSERT INTO long_short_ratio (ts, symbol, interval, long_pct, short_pct, ratio)
SELECT t, '{PERP}', '5min', 50 + {{f}}, 50 - {{f}}, (50.0 + {{f}}) / (50 - {{f}}) FROM {{serie}}""")],
    "liquidations": [(300, 300, 34, f"""INSERT INTO liquidations (ts, symbol, interval, long_liq, short_liq)
SELECT t, '{PERP}', '5min', 1000.0 * {{f}}, 5000 FROM {{serie}}""")],
    "liquidations_realtime": [(60, 0, 26, f"""INSERT INTO liquidations_realtime (ts, symbol, exchange, side, notional_usd,
       price, qty, event_id)
SELECT t, '{PERP}', CASE WHEN {{k}} % 2 = 0 THEN 'binance' ELSE 'bybit' END, CASE WHEN {{k}} % 3 = 0 THEN 'long' ELSE 'short' END,
       700.0 * {{f}}, {{px}}, 0.01, 'corte-' || {{k}} FROM {{serie}}""")],
    "orderbook_snapshot": [(5, 0, 1, f"""INSERT INTO orderbook_snapshot (ts, symbol, exchange, bid_px, ask_px, mid_px,
       spread_bps, imbalance_l1, imbalance_l5, imbalance_l10, wall_up_pct, wall_down_pct, venue_count)
SELECT t, '{PERP}', 'combined', {{px}}, {{px}} + 1, {{px}}, 0.1 * {{f}}, 0.1 * {{f}}, 0.1 * {{f}}, 0.1 * {{f}}, 1, 1, 2
  FROM {{serie}}""")],
    "orderflow_celda": [(60, 60, 41, f"""INSERT INTO orderflow_celda
SELECT t, v, '{ACTIVO}', n, 0.1 * {{f}}, 0.08 * (1 + {{k}} % 4), 0.1 * {{f}} * n, 0.08 * (1 + {{k}} % 4) * n, 1, 1
  FROM {{serie}}, unnest({VENUES}) AS v, LATERAL (SELECT {{px}}::numeric + d + {{k}} % 6 AS n FROM generate_series(-2, 2) d) x""")],
    "orderflow_cobertura": [(60, 60, 41, f"""INSERT INTO orderflow_cobertura (ts, venue, symbol, segundos, operaciones,
       definitivo) SELECT t, v, '{ACTIVO}', 60 / {{f}}, 5 * {{f}}, true FROM {{serie}}, unnest({VENUES}) AS v""")],
    "orderflow_cinta": [(20, 0, 8, f"""INSERT INTO orderflow_cinta
SELECT t, v, '{ACTIVO}', {{px}}, 80000.0 * {{f}} / {{px}}, 80000.0 * {{f}}, {{k}} % 3 = 0, 'c' || {{k}}
  FROM {{serie}}, unnest({VENUES}) AS v""")],
    "orderflow_grande": [(600, 0, 26, f"""INSERT INTO orderflow_grande
SELECT t, v, '{ACTIVO}', {{px}}, 2e6 * {{f}} / {{px}}, 2e6 * {{f}}, {{k}} % 2 = 0, 'g' || {{k}}, 1e6
  FROM {{serie}}, unnest({VENUES}) AS v""")],
    # las MISMAS operaciones que la cinta: la capa lee una u otra segun la hora este marcada o no
    "orderflow_orden": [(20, 0, 26, f"""INSERT INTO orderflow_orden
SELECT t, v, '{ACTIVO}', {{k}} % 3 = 0, CASE v WHEN 'binance_spot' THEN 'spot' ELSE 'perp' END, 80000.0 * {{f}},
       80000.0 * {{f}} / {{px}}, 1, {{px}}, t, 1000 FROM {{serie}}, unnest({VENUES}) AS v""")],
    "orderflow_orden_hecha": [(3600, 3600, 26, f"""INSERT INTO orderflow_orden_hecha (ts, symbol, filas, perdida)
SELECT t, '{ACTIVO}', 24, false FROM {{serie}}""")],
    "libro_foto": [(60, 0, 26, f"""INSERT INTO libro_foto
SELECT t, v, '{ACTIVO}', t, 99995, 100005, 10, 99990, ARRAY[{{f}}, 2, 3]::numeric[], 100000, ARRAY[1, {{f}}, 3]::numeric[],
       99000, 101000 FROM {{serie}}, unnest({VENUES}) AS v""")],
    "libro_cobertura": [(60, 60, 26, f"""INSERT INTO libro_cobertura (ts, venue, symbol, segundos, fotos)
SELECT t, v, '{ACTIVO}', 60 / {{f}}, 12 FROM {{serie}}, unnest({VENUES}) AS v""")],
    "libro_honda": [(900, 0, 26, f"""INSERT INTO libro_honda
SELECT t, 'okx_swap', '{ACTIVO}', t, 'sintetica', 10, 10, 100000, 99900, 100100, 99890, ARRAY[{{f}}, 2]::numeric[], 100110,
       ARRAY[1, {{f}}]::numeric[], 98000, 102000, 100 FROM {{serie}}""")],
    "data_gap": [(7200, 1800, 26, f"""INSERT INTO data_gap (feed, feed_class, exchange, market, symbol, granularity,
       start_ts, end_ts, evidence_type, detection_reason, detection_source)
SELECT x.feed, 'event_stream', x.ex, 'perpetual', x.s, 'event', t + interval '20 minutes', t + interval '30 minutes',
       'disconnect', 'sintetico', 'corte-unico' FROM {{serie}},
       (VALUES ('orderflow', 'binance_usdm', '{ACTIVO}'), ('libro', 'binance_usdm', '{ACTIVO}'),
               ('liquidations', 'binance', '{PERP}')) AS x(feed, ex, s)""")],
}


async def _celda_hora(c, t: datetime, despues: bool) -> None:
    hasta = f"'{(t + timedelta(hours=DESPUES_H if despues else 0)).isoformat()}'::timestamptz"
    await c.execute(_POR_HORA.format(tabla="orderflow_celda_hora", hasta=hasta, nivel=", nivel", cols=(
        "nivel, sum(compra_base), sum(venta_base), sum(compra_usd), sum(venta_usd), sum(compras), sum(ventas)")))


async def _hora_hecha(c, t: datetime, despues: bool) -> None:
    hasta = f"'{(t + timedelta(hours=DESPUES_H if despues else 0)).isoformat()}'::timestamptz"
    await c.execute(_POR_HORA.format(tabla="orderflow_hora_hecha", hasta=hasta, nivel="",
                                     cols="now(), min(nivel), max(nivel)"))


async def _umbral(c, t: datetime, despues: bool) -> None:
    """Como app/orderflow.py: el U nuevo cierra el vigente (UPDATE hasta) y entra con su desde."""
    if not despues:
        await c.execute("DELETE FROM orderflow_umbral")
    else:
        await c.execute("UPDATE orderflow_umbral SET hasta = $1 WHERE hasta IS NULL", t + timedelta(hours=1))
    sube, desde = (4, t + timedelta(hours=1)) if despues else (0, t - timedelta(days=30))
    await c.executemany(
        "INSERT INTO orderflow_umbral (symbol, tipo, nivel, usd, escalon, desde, origen, dias, calibrada, creada)"
        " VALUES ($1, $2, $3, round(power(2::float8, $4::int / 2.0))::numeric, $4, $5, 'semanal', 7, true, $5)",
        [(ACTIVO, tipo, nivel, k + sube, desde) for tipo in ("perp", "spot") for nivel, k in (("grande", 32), ("muy_grande", 40))])


async def _sesiones(c, t: datetime, despues: bool) -> None:
    dias = [t.date() + timedelta(days=d) for d in range(-150, 5)]
    # la sesion D acaba a las 09:30 de Nueva York del dia D: en T solo se conocen las que ya acabaron
    dias = [d for d in dias if (session_bounds(d)[1] <= t) != despues]
    f, px = (FACTOR, 80_000.0) if despues else (1, 100_000.0)
    base = t.date() - timedelta(days=2520)
    filas = [(d, PERP, (-1) ** (d - base).days * 1e6 * f + 3e5, 2e6 * f, 1e5, px, px * (1 + 0.004 * ((d - base).days % 5 - 1)),
              px * 1.03, px * 0.97, 1e9, 1e9 * (1 + 0.01 * ((d - base).days % 4)), 0.001 * f * (1 + (d - base).days % 9), 5e8 * f,
              3e6 * f, 1440, session_bounds(d)[1] + timedelta(minutes=10)) for d in dias]
    await c.executemany(
        "INSERT INTO daily_session_agg (session_date, symbol, cvd_spot_usd, cvd_fut_usd, inst_delta_usd, price_open,"
        " price_close, price_high, price_low, oi_open, oi_close, fr_avg, volume_usd, cvd_fut_2v_usd, cvd_fut_2v_minutes,"
        " updated_at) VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11,$12,$13,$14,$15,$16)", filas)


async def _umbrales_medidos(c, t: datetime, despues: bool) -> None:
    """metric_baseline guarda UNA version por ventana. `15m`: solo la recalculada despues; `1h`: su ultimo intervalo aun
    no habia acabado en T aunque ya lleve ts <= T; las demas, medidas antes y no tocadas."""
    ventanas = {"15m": (900, t - timedelta(hours=1), t + timedelta(hours=2)),
                "1h": (3600, t - timedelta(minutes=30), t - timedelta(seconds=1))} if despues else {
        "1m": (60, t - timedelta(minutes=30), t - timedelta(minutes=20)),
        "3m": (180, t - timedelta(minutes=30), t - timedelta(minutes=20)),
        "5m": (300, t - timedelta(minutes=30), t - timedelta(minutes=20)),
        "4h": (14400, t - timedelta(hours=9), t - timedelta(hours=1))}
    p = 0.05 * (FACTOR if despues else 1)
    await c.executemany(
        "INSERT INTO metric_baseline (symbol, metric, window_label, window_seconds, source_interval, sample_count, p50,"
        " p75, p90, p95, mad, sample_start, sample_end, updated_at) VALUES ($1,$2,$3,$4,'1min',100,$5,$6,$7,$8,$9,$10,$11,$12)",
        [(PERP, m, v, s, p, p * 2, p * 3, p * 4, p / 2, t - timedelta(days=5), fin, calculada)
         for m in ("delta_ratio", "impact_bps_per_musd") for v, (s, fin, calculada) in ventanas.items()])


async def _salud(c, t: datetime, despues: bool) -> None:
    await c.execute("DELETE FROM market_feed_health")
    momento = t + timedelta(hours=1) if despues else t - timedelta(seconds=3)
    await c.executemany("INSERT INTO market_feed_health (feed, exchange, status, healthy_since, updated_at)"
                        " VALUES ('liquidations', $1, $2, $3, $4)",
                        [(e, "degraded" if despues else "ok", t - timedelta(days=2), momento) for e in ("binance", "bybit")])


async def _libro_ahora(c, t: datetime, despues: bool) -> None:
    """orderbook_depth: solo el libro de ahora, se pisa."""
    f, px = (FACTOR, 97_000) if despues else (1, 100_000)
    lados = [json.dumps([[px + s * n, n * f] for n in range(1, 4)]) for s in (-1, 1)]
    await c.executemany("INSERT INTO orderbook_depth (symbol, exchange, ts, bids, asks, levels) VALUES ($1,$2,$3,$4,$5,3)"
                        " ON CONFLICT (symbol, exchange) DO UPDATE SET ts = EXCLUDED.ts, bids = EXCLUDED.bids,"
                        " asks = EXCLUDED.asks", [(PERP, e, t + timedelta(seconds=3600 if despues else -2), *lados)
                                                  for e in ("binance", "bybit")])


async def _latido(c, t: datetime, despues: bool) -> None:
    """El barrido de liquidaciones de la ingesta: una fila por servicio, se pisa."""
    corte = t + timedelta(hours=DESPUES_H if despues else -1)
    detalle = json.dumps({"source_start_ts": int((t - timedelta(days=2)).timestamp()), "source_cutoff_ts": int(corte.timestamp())})
    await c.execute("INSERT INTO pipeline_heartbeat (service, updated_at, status, detail) VALUES"
                    " ('ingest:liquidations_history', $1, 'ok', $2) ON CONFLICT (service) DO UPDATE SET"
                    " updated_at = EXCLUDED.updated_at, detail = EXCLUDED.detail", corte, detalle)


async def _reglamento(c, t: datetime, despues: bool) -> None:
    if not despues:
        await DS._reglamento(c, t)
        return
    from app.entradas import reglamento as R

    falta = R.registros_esperados(R.cargar_valido())[-1]  # la que DS._reglamento deja sin registrar
    await c.execute("INSERT INTO entrada_reglamento (etiqueta, bloque, huella, contenido) VALUES ($1,$2,$3,$4::json)",
                    falta["etiqueta"], falta["bloque"], falta["huella"], json.dumps(falta["contenido"]))


async def _entradas(c, t: datetime, despues: bool) -> None:
    """Un DISPARADO de antes de T cuyo stop solo se toca con las velas de despues, un VIGILANDO y una SOMBRA; y otra
    tanda igual con su vela despues de T."""
    vela = _suelo(t, 3600) + timedelta(hours=2 if despues else -2)
    marca = "despues" if despues else "antes"
    caduca = vela + timedelta(hours=10)
    foto = DS._foto(98_500.0, 110_000.0, 98_000.0, 100_000.0, vela, caduca, "DISPARADO")
    simple = {"filtros": {}, "decision": {"tipo_sombra": DS.MARCA, "estado": marca}}
    filas = [DS._fila("v2", f"{marca}-d", "DISPARADO", vela, caduca, foto),
             DS._fila("v2", f"{marca}-v", "VIGILANDO", vela, caduca, {**simple, "decision": {"estado": marca}}),
             DS._fila("v1", f"{marca}-s", "SOMBRA", vela, caduca, simple)]
    async with c.transaction():
        await DS._con_reloj(c, vela + timedelta(seconds=30), DS._REGISTRO, filas)


async def _resultados(c, t: datetime, despues: bool) -> None:
    from app.entradas import resultados

    if despues:  # antes de T ninguno habia acabado
        await resultados.asentar_pendientes(c)


async def _calendario(c, t: datetime, despues: bool) -> None:
    """T54-B. Conocido en T: el IPC de las 08:30 de Nueva York de la víspera, lo que hace falta para sus semanas de control y dos de los días
    que vienen, que el calendario trae antes de que pasen. Después, uno que sale a la hora de T."""
    ny = t.astimezone(DS.NUEVA_YORK) - timedelta(hours=11, minutes=30)
    ipc = ny.replace(hour=8, minute=30, second=0, microsecond=0)
    filas = ([("bls-ppi-despues", t + timedelta(hours=1))] if despues else
             [("bls-cpi-antes", ipc), ("bls-jolts-antes", ipc - timedelta(days=80)), ("fomc-antes", ipc - timedelta(days=75)),
              ("bls-nfp-proximo", ipc + timedelta(days=6)), ("bls-cpi-proximo", ipc + timedelta(days=28))])
    await c.executemany("INSERT INTO macro_event (event_key, event_at, title, importance, source, fetched_at) VALUES ($1, $2, 'sintetico', 1,"
                        " 'BLS calendar', $3)", [(k, x, t) for k, x in filas])


async def _latidos(c, t: datetime, despues: bool) -> None:
    momento = _suelo(t, 3600) + timedelta(hours=1 if despues else 0)
    async with c.transaction():
        await DS._con_reloj(c, momento, "INSERT INTO entrada_latido (vela_cierre, estado, duracion_s, codigo_version,"
                            " detalle) VALUES ($1,'ok',1.5,'sintetico',$2::json)", [(momento, json.dumps({"k": despues}))])


PROPIAS = {
    "orderflow_celda_hora": _celda_hora, "orderflow_hora_hecha": _hora_hecha, "orderflow_umbral": _umbral,
    "daily_session_agg": _sesiones, "metric_baseline": _umbrales_medidos, "market_feed_health": _salud, "orderbook_depth": _libro_ahora,
    "pipeline_heartbeat": _latido, "entrada_reglamento": _reglamento, "entrada_registro": _entradas,
    "entrada_latido": _latidos, "entrada_resultado": _resultados, "macro_event": _calendario,
}
SEMBRADAS = frozenset(SERIES) | frozenset(PROPIAS)
PISADAS = frozenset({"pipeline_heartbeat", "market_feed_health", "orderbook_depth"})  # una fila por clave: no crecen


async def siembra(c, t: datetime, despues: bool) -> None:
    """Todas las tablas de SEMBRADAS: lo conocido en t, o lo que solo se conoce despues."""
    f, px, raiz = (FACTOR, 97_000, 3) if despues else (1, 100_000, 1)
    async with c.transaction():
        for tabla, lista in SERIES.items():
            for paso, cierra, horas, sql in lista:
                if tabla == "ohlcv" and paso >= 14400 and not despues:
                    cierra = 0  # con la vela en curso
                await c.execute(sql.format(f=f, px=px, raiz=raiz, T=f"'{t.isoformat()}'::timestamptz",
                                           k=f"({_K} + extract(epoch FROM t - '{_suelo(t, paso).isoformat()}')::bigint / {paso})",
                                           serie=_serie(t, paso, cierra, horas, despues)))
        for funcion in PROPIAS.values():
            await funcion(c, t, despues)
