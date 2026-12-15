from __future__ import annotations

import asyncio
import hmac
import json
import logging
import time
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager, suppress
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from ipaddress import ip_address, ip_network
from pathlib import Path
from typing import Annotated, Any

import asyncpg
import orjson
from fastapi import FastAPI, HTTPException, Query, Request, WebSocket
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.trustedhost import TrustedHostMiddleware
from fastapi.responses import FileResponse, JSONResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles

from app import (
    derivados_lectura,
    estructura_cerrada,
    flujo_neto,
    libro_lectura,
    orderflow_lectura,
    posicion,
)
from app.ai_context import (
    MESA_FRAME_HORIZON,
    ORDERBOOK_EDAD_SQL,
    ORDERBOOK_FRESCAS_SQL,
    ORDERBOOK_MAX_AGE_SECONDS,
    build_ai_context,
    build_ai_symbol_context,
    build_mesa_decide,
    data_confidence_row,
    normalize_profile,
    orderbook_freshness,
)
from app.carry import matriz_de_carry
from app.config import (
    SUPPORTED_SYMBOLS,
    WHALE_THRESHOLD_MAP,
    WS_SYMBOL_MAP,
    get_settings,
)
from app.daily_agg import (
    DAILY_VERDICT_LOGIC_VERSION,
    DAILY_VERDICT_OUTCOME_VERSION,
)
from app.data_gaps import (
    GapRequirement,
    align_down,
    blocking_requirement_keys,
    coverage_entry,
    declared_gap_windows,
    expected_buckets,
)
from app.db import (
    EDADES_MAX_S,
    create_pool,
    db_identity,
    healthz_required_max_ages,
    heartbeat,
    heartbeat_max_age,
    required_heartbeat_failures,
)
from app.delta_profile import delta_profile
from app.entradas import resultados as entradas_resultados
from app.entradas import ruta as entradas_ruta
from app.entradas import vista as entradas_vista
from app.external_macro import align_with_internal, external_macro_context
from app.interpretation import cvd_swing_read, daily_flow_read, evaluate_setups
from app.logging_setup import configure_logging
from app.metrics import session_bounds
from app.rango import estructura_de_rango
from app.scalp_logic import (
    ABSORPTION_MIN_RATIO,
    EXECUTION_PROFILES,
    HYPOTHESES,
    PROFILE_WINDOWS,
    TRADING_PROFILES,
    as_float,
    compute_scalp_summary,
    context_metadata,
    cross_asset,
    cvd_matrix,
    data_quality,
    delta_matrix,
    divergence_scan,
    execution_assessment,
    execution_cost,
    feed_quality_view,
    funding_context,
    hypothesis_evidence,
    level_breakout,
    liquidation_map,
    load_baselines,
    macro_context,
    market_impact,
    market_memory,
    market_structure,
    oi_context,
    passive_flow,
    positioning_context,
    price_barriers,
    profile_view,
    range_validate,
    reference_levels,
    resolve_matrix_as_of,
    scalp_context,
    setup_confirmation_bundle,
    spot_perp_flow,
    structure_detail,
    swing_score,
    trend_matrix,
    volatility_context,
    volume_profile,
    wyckoff_context,
    zone_analysis,
)
from app.scalp_logic import (
    scalp_absorption as scalp_absorption_read,
)
from app.scalp_logic import (
    scalp_basis as scalp_basis_read,
)
from app.scalp_logic import (
    scalp_liquidations as scalp_liquidations_read,
)
from app.setups import DIRECTIONS, SETUP_LABELS, build_setup_context, split_hypothesis

LOGGER = logging.getLogger(__name__)
SETTINGS = get_settings()
configure_logging(SETTINGS.LOG_LEVEL)
STATIC_DIR = Path(__file__).resolve().parent.parent / "static"
if not STATIC_DIR.is_dir():
    # un despliegue que instale el paquete en el venv (lo hacia el guion retirado en
    # D-03) deja en site-packages una copia sin static/. Al importarse de ahi, resolver contra
    # el WorkingDirectory del servicio en vez de reventar en el mount.
    STATIC_DIR = Path.cwd() / "static"
# Los dos intervalos con buy_volume y con historia util: 4h llega a ~300 dias y 5min a ~9.
DELTA_PROFILE_INTERVALS = {"4hour", "5min"}
HISTORICAL_INTERVALS = {
    "1min": timedelta(minutes=1),
    "3min": timedelta(minutes=3),
    "5min": timedelta(minutes=5),
    "15min": timedelta(minutes=15),
    # 18min no existe en Coinalyze (la API responde 400: solo 1min/5min/15min/30min/1hour/
    # 2hour/4hour/6hour/12hour/daily), asi que se construye resampleando 1min. La cuenta sale
    # exacta: 1440/18 = 80 velas por dia UTC, y como date_bin ancla en 1970-01-01T00:00:00Z
    # cada medianoche UTC cae justo en un limite de vela. No hay bucket a caballo entre dias.
    "18min": timedelta(minutes=18),
    "30min": timedelta(minutes=30),
    "1hour": timedelta(hours=1),
    "4hour": timedelta(hours=4),
}


# Ventanas que alimentan la jerarquia de perfiles y la hipotesis. Una sola definicion: si
# /api/profile y /api/hypothesis usaran listas distintas podrian contradecirse.
async def _asienta_resultados(pool: asyncpg.Pool) -> None:
    """EL RESULTADO DE CADA DISPARADO SE GUARDA AUNQUE NADIE MIRE (campana 139, E3): cada RESULTADOS_CADA_S,
    lo FINAL que aun no esta en entrada_resultado (app/entradas/resultados.py). Un fallo se apunta y se
    reintenta en la vuelta siguiente: ningun resultado se pierde por esperar, porque se guarda desde la base."""
    while True:
        try:
            async with pool.acquire() as conn:
                await entradas_resultados.asentar_pendientes(conn)
        except asyncio.CancelledError:
            raise
        except Exception:  # noqa: BLE001 - se apunta y se reintenta
            LOGGER.exception("entradas: asentar los resultados finales fallo; se reintenta")
        await asyncio.sleep(entradas_resultados.RESULTADOS_CADA_S)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    pool = await create_pool(SETTINGS, application_name="coinalyze-api")
    app.state.pool = pool
    async with pool.acquire() as conn:
        await heartbeat(conn, "api")
    asienta = asyncio.create_task(_asienta_resultados(pool))
    try:
        yield
    finally:
        asienta.cancel()
        with suppress(asyncio.CancelledError):
            await asienta
        await pool.close()


app = FastAPI(
    title="Coinalyze Operator Dashboard",
    docs_url=None,
    redoc_url=None,
    openapi_url=None,
    default_response_class=JSONResponse,
    lifespan=lifespan,
)
app.add_middleware(TrustedHostMiddleware, allowed_hosts=list(SETTINGS.TRUSTED_HOSTS))


def valid_internal_token(request: Request) -> bool:
    token = request.headers.get("X-Internal-Token") or ""
    return bool(SETTINGS.API_INTERNAL_TOKEN) and hmac.compare_digest(
        token, SETTINGS.API_INTERNAL_TOKEN
    )


def client_ip_allowed(request: Request) -> bool:
    allowed_cidrs = tuple(SETTINGS.API_INTERNAL_ALLOWED_CIDRS or ())
    if not allowed_cidrs:
        return True
    host = request.client.host if request.client else ""
    if not host:
        return False
    try:
        client_ip = ip_address(host)
    except ValueError:
        return False
    return any(client_ip in ip_network(cidr, strict=False) for cidr in allowed_cidrs)


@app.middleware("http")
async def response_headers(request: Request, call_next):
    protected = request.url.path.startswith("/api/") or request.url.path == "/metrics"
    if protected:
        if not SETTINGS.API_INTERNAL_TOKEN:
            return JSONResponse(
                status_code=503,
                content={"error": "API_INTERNAL_TOKEN is not configured"},
            )
        if not client_ip_allowed(request):
            return JSONResponse(status_code=403, content={"error": "Forbidden source address"})
        if not valid_internal_token(request):
            return JSONResponse(status_code=403, content={"error": "Forbidden"})
    response = await call_next(request)
    # OF-6b: SOLO /flujo se deja enmarcar, y solo por el mismo origen (los marcos de /espacio); todo lo demas, nadie
    enmarcable = request.url.path == "/flujo"
    ancestros = "'self'" if enmarcable else "'none'"
    response.headers["Content-Security-Policy"] = (
        "default-src 'self'; script-src 'self'; style-src 'self'; "
        "style-src-attr 'unsafe-inline'; img-src 'self' data:; connect-src 'self'; "
        "font-src 'self'; object-src 'none'; base-uri 'none'; "
        f"frame-ancestors {ancestros}; "
        "form-action 'none'"
    )
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "SAMEORIGIN" if enmarcable else "DENY"
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
    response.headers["Cache-Control"] = (
        "no-store" if request.url.path.startswith("/api/") else "no-cache"
    )
    return response


@app.exception_handler(RequestValidationError)
async def validation_error(_: Request, __: RequestValidationError) -> JSONResponse:
    return JSONResponse(status_code=422, content={"error": "Invalid parameters"})


def validate_symbol(symbol: str) -> str:
    if symbol not in SETTINGS.SYMBOLS or symbol not in SUPPORTED_SYMBOLS:
        raise HTTPException(status_code=404, detail="Unknown symbol")
    return symbol


def historical_interval_value(interval: str) -> timedelta:
    value = HISTORICAL_INTERVALS.get(interval)
    if value is None:
        raise HTTPException(status_code=422, detail="Invalid interval for historical endpoint")
    return value


def records(rows: list[asyncpg.Record]) -> list[dict[str, Any]]:
    return [dict(row) for row in rows]


OHLC_KEYS = ("open", "high", "low", "close")


def unpriced_candles_are_not_covered(rows: list[dict[str, Any]]) -> None:
    """Una vela sin precio no esta completa ni cubierta, aunque haya filas de 1 min debajo.

    Medido en 140 el 2026-11-18 (BTC, 5 min, apagon 11-16 15:30Z -> 11-18 01:25Z): 278 cubos
    salian con OHLC nulo (el hueco declarado los enmascara) y a la vez is_complete=true y
    coverage_pct=100, porque sample_count se cuenta antes de enmascarar. Un lector que se fia
    de la cobertura los tomaba por velas cerradas y buenas. Aqui la cobertura es la del precio
    SERVIDO: sin precio, 0 muestras, 0 % e incompleta.
    """
    for row in rows:
        if any(row.get(key) is None for key in OHLC_KEYS):
            row["sample_count"] = 0
            row["is_complete"] = False
            row["coverage_pct"] = Decimal("0.0")


async def mask_gapped_series_rows(
    conn: asyncpg.Connection,
    rows: list[dict[str, Any]],
    *,
    bucket: timedelta,
    feed: str,
    exchanges: tuple[str, ...],
    market: str,
    symbol: str,
    value_keys: tuple[str, ...] = (),
    cumulative_keys: tuple[str, ...] = (),
    row_window: Callable[[dict[str, Any]], tuple[datetime, datetime] | None] | None = None,
) -> None:
    """Expose gap buckets as null and never continue an incomplete cumulative value.

    ``row_window`` resolves each row's real window when it is not ``[bucket, bucket+size)``.
    /api/daily lo necesita: su fila NO es un dia UTC sino una sesion de Nueva York, de
    09:30 a 09:30 ET (app/metrics.py:31), que ademas no siempre dura 24 h por los cambios
    de horario. Enmascararla con medianoche UTC y un tamano fijo taparia el DIA
    EQUIVOCADO, que es peor que no enmascarar: pondria a null un dia sano y dejaria
    intacto el roto.
    """
    indexed_starts: list[tuple[int, datetime, datetime]] = []
    for index, row in enumerate(rows):
        if row_window is not None:
            ventana = row_window(row)
            if ventana is None:
                continue
            inicio, fin = ventana
        else:
            candidato = row.get("bucket")
            if not isinstance(candidato, datetime):
                continue
            inicio, fin = candidato, candidato + bucket
        indexed_starts.append((index, inicio, fin))
    if not indexed_starts:
        return
    source_window_start = min(inicio for _, inicio, _ in indexed_starts)
    requirements: list[GapRequirement] = []
    for index, inicio, fin in indexed_starts:
        for exchange in exchanges:
            requirements.append(
                GapRequirement(
                    f"value:{index}",
                    feed,
                    exchange,
                    market,
                    symbol,
                    inicio,
                    fin,
                )
            )
            if cumulative_keys:
                requirements.append(
                    GapRequirement(
                        f"cumulative:{index}",
                        feed,
                        exchange,
                        market,
                        symbol,
                        source_window_start,
                        fin,
                    )
                )
    blocked = await blocking_requirement_keys(conn, requirements)
    blocked_values = {
        int(key.removeprefix("value:")) for key in blocked if key.startswith("value:")
    }
    blocked_cumulative = {
        int(key.removeprefix("cumulative:"))
        for key in blocked
        if key.startswith("cumulative:")
    }
    for index in blocked_values:
        row = rows[index]
        for value_key in value_keys:
            row[value_key] = None
    for index in blocked_cumulative:
        row = rows[index]
        for cumulative_key in cumulative_keys:
            row[cumulative_key] = None


# --- EL HUECO SE DECLARA, NO SE ADIVINA ------------------------------------------
# K02 puso a null lo que no se sabe. Un null es honrado pero es MUDO: no dice de cuando
# a cuando, ni si volvera, ni quien lo apunto. Y hay una perdida que el null ni siquiera
# puede ensenar, medida en 140 el 2026-08-25: en /api/ohlcv de BTC con interval=1hour,
# las 15:00 del 2026-08-14 traen 60 barras, las 16:00 traen 47, las 18:00 traen 47, las
# 19:00 traen 60 y LAS 17:00 NO APARECEN. La serie salta de 16 a 18 sin una fila que
# poner a null, asi que el panel dibuja una linea continua sobre una hora que no existe.
# Lo unico que lo destapa es comparar los buckets servidos contra los esperados.
#
# Asi que la respuesta lleva dos bloques, y son dos preguntas distintas:
#   coverage.served_window  cuantos buckets deberia haber en la ventana que te sirvo y
#                           cuantos hay. Aqui sale el bucket AUSENTE.
#   data_gaps               que ventanas estan declaradas como hueco, con su estado y
#                           quien las apunto. Aqui sale el POR QUE.
# El sistema ya sabia las dos cosas: data_gap las tiene desde el ingest. K03 no detecta
# nada nuevo; deja de esconderlo.
GAP_STATUS_NO_DATA = "no_data"
GAP_STATUS_CLEAN = "clean"
GAP_STATUS_DECLARED = "declared"
GAP_STATUS_UNDECLARED = "undeclared"
# Tope de la comprobacion bucket a bucket. Con los limites de los endpoints la ventana
# mas larga son 3000 buckets; si alguna vez sale de aqui es que una fila trae un bucket
# absurdo, y entonces se devuelven las cuentas sin el detalle en vez de barrer un millon
# de instantes.
MAX_BUCKET_SWEEP = 20000
# EL RETRASO NORMAL DE CADA FEED (M-03 paso 2, P08). La ventana PEDIDA acaba en el ultimo cubo
# cerrado, y un feed sano llega tarde: sus ultimos cubos cerrados aun no tienen fila. Medido en
# 140 por el operador (sobre servido cada 60 s, 2026-11-24 05:27Z a 11-25 04:22Z, 1367
# muestras por ruta, BTC): ohlcv y cvd 1min edad p99 36-37 s, max 94 s, sin declarar max 1;
# cvd/spot y whale/delta 1min edad p99 161-166 s, max 215 s, sin declarar max 4;
# liquidations 1hour (rala, con latido) edad max 279 s, sin declarar 0; oi pedido a 1min edad
# 395-814 s (su cubo nativo es de 5 min y se publica hasta ~574 s despues de cerrar).
# Tolerancia, decision del operador con margen sobre lo medido: 120 s (ohlcv_1min) y 300 s
# (spot_trades). Las de liquidations (300 s, su max medido 279 s; los ceros los sigue dando su
# latido) y open_interest_5min (600 s) son de SOBRE R2. Se pasan a cubos por arriba,
# ceil(s / cubo): a 1min dan 2 y 5; a 1hour, 1 (la ultima hora, que el barrido o el ultimo
# minuto aun no cubren entera, puede no tener fila sin que falte nada). El sobre deja de decir clean/complete cuando la ventana pedida tiene MAS
# cubos sin fila que esos. Un feed fuera de esta tabla se juzga como antes: solo lo servido.
RETRASO_TOLERADO = {
    "ohlcv_1min": 120,
    "spot_trades": 300,
    "liquidations": 300,
    "open_interest_5min": 600,
}
# La cadencia a la que EXISTE el dato. Pedido mas fino, cuatro de cada cinco cubos de 1min del
# OI no pueden tener fila: no es una perdida, asi que el sobre se juzga en el cubo nativo.
CADENCIA_NATIVA = {"open_interest_5min": timedelta(minutes=5)}


def cubos_tolerados(feed: str, paso: timedelta) -> int | None:
    """Cuantos cubos de ``paso`` puede llevar de retraso un feed sano. None: no se juzga."""
    segundos = RETRASO_TOLERADO.get(feed)
    if segundos is None:
        return None
    return -(-segundos // int(paso.total_seconds()))


def minutos_de_las_filas(rows: list[dict[str, Any]]) -> dict[str, Any]:
    """Lo que el sobre tiene que decir sobre los MINUTOS que sus filas declaran ausentes.

    EL SOBRE Y LA FILA HABLAN DE COSAS DISTINTAS CON LA MISMA PALABRA, y hasta el 2026-09-10
    la unidad habia que adivinarla: `coverage.served_window.complete` cuenta CUBOS -estan los
    384 que se esperaban- y `missing_minutes` de cada fila cuenta MINUTOS dentro de SU cubo
    -14 de 15-. Las dos afirmaciones son ciertas a la vez y no se contradicen. Por eso el sobre
    declara ahora su `unit` y, al lado, cuantos cubos traen minutos ausentes y cuantos minutos
    son en total. `complete` NO cambia de significado: sigue siendo cosa de cubos.

    LOS TRES ESTADOS DEL CONTADOR POR FILA, medidos en 140 el 2026-09-10 sobre las 576 filas de
    /api/whale/delta?interval=5min: 573 traen un entero 0, 1 trae un entero 1, y **2 traen
    NULO** -los dos cubos mas recientes, que todavia se estan llenando-. Un NULO NO es un cero:
    es «no se pudo medir», y sumarlo como cero seria inventar un dato tranquilizador justo en
    los cubos donde menos se sabe. Se cuenta aparte y se declara.
    """
    con_falta = minutos = sin_medir = 0
    declaran = False
    for fila in rows:
        if "missing_minutes" not in fila:
            continue
        declaran = True
        valor = fila["missing_minutes"]
        if valor is None:
            sin_medir += 1
        elif valor > 0:
            con_falta += 1
            minutos += valor
    if not declaran:
        # La serie no publica minutos por fila. Se dice la unidad igual: el que lee no tiene
        # por que saber de antemano en que habla este bloque.
        return {"unit": "bucket"}
    return {
        "unit": "bucket",
        "buckets_con_minutos_incompletos": con_falta,
        "missing_minutes_total": minutos,
        "buckets_con_minutos_sin_medir": sin_medir,
    }


async def lo_pedido(
    conn: asyncpg.Connection,
    starts: list[datetime],
    *,
    bucket: timedelta,
    limit: int | None,
    ahora: datetime | None,
    barrido: dict[str, Any] | None,
    feed: str,
    exchanges: tuple[str, ...],
    market: str,
    symbol: str,
) -> dict[str, Any]:
    """La EDAD del sobre y la ventana PEDIDA, al lado de la servida (M-03).

    La ventana servida sale de las filas: si el proveedor se para, la ultima fila se queda
    atras, la ventana con ella, y el hueco del final queda FUERA de lo que se mira. Por eso
    aqui se dice de cuando es lo ultimo servido (`as_of`, `age_seconds`) y se cuentan los
    cubos de lo que se PIDIO -[fin - limit x bucket, fin), con fin el ultimo cubo cerrado-
    que no traen fila ni hueco declarado; el cubo en formacion no cuenta. El veredicto lo
    pone `declared_series_response` con `cubos_tolerados` (P08). `_faltan` son los cubos
    sin fila, declarados o no; no sale en el sobre. Pedido mas fino que la CADENCIA_NATIVA
    del feed, se juzga en la nativa: `undeclared_buckets` cuenta cubos de 5 min en el OI.

    ``barrido`` es el latido de una serie RALA (/api/liquidations: sin fila = cero, pero
    solo donde el latido `ingest:liquidations_history` lo certifica con estado ok). Ahi la
    edad es la del barrido y un cubo sin fila dentro de lo certificado no falta.
    """
    ahora = ahora or datetime.now(UTC)
    paso = max(bucket, CADENCIA_NATIVA.get(feed, bucket))
    certificado: tuple[datetime, datetime] | None = None
    if barrido and barrido.get("estado") == "ok" and barrido.get("desde") and barrido.get("hasta"):
        certificado = (barrido["desde"], barrido["hasta"])
    finales = [m for m in (starts[-1] + paso if starts else None, certificado and certificado[1]) if m]
    # El cubo en curso acaba en el futuro: lo servido llega, como mucho, hasta ahora.
    as_of = min(max(finales), ahora) if finales else None
    bloque: dict[str, Any] = {
        "as_of": as_of.isoformat() if as_of else None,
        "age_seconds": int((ahora - as_of).total_seconds()) if as_of else None,
        "requested_window": None,
        "_faltan": None,
    }
    if limit is None or limit <= 0:
        return bloque
    pasos = -(-(limit * bucket) // paso)
    fin = align_down(ahora, paso)
    inicio = fin - pasos * paso
    declared = await declared_gap_windows(
        conn, feed=feed, exchanges=exchanges, market=market, symbol=symbol, start=inicio, end=fin
    )
    ventanas = [
        (datetime.fromisoformat(item["start"]), datetime.fromisoformat(item["end"]))
        for item in declared
    ]
    presentes = {align_down(s, paso) for s in starts}
    undeclared: int | None = 0
    faltan: int | None = 0
    if pasos > MAX_BUCKET_SWEEP:
        undeclared = faltan = None
    else:
        for n in range(pasos):
            cubo = inicio + n * paso
            final = cubo + paso
            if cubo in presentes:
                continue
            if certificado and certificado[0] <= cubo and final <= certificado[1]:
                continue
            faltan += 1
            if not any(a < final and b > cubo for a, b in ventanas):
                undeclared += 1
    bloque["requested_window"] = {
        "window_start": inicio.isoformat(),
        "window_end": fin.isoformat(),
        "limit": limit,
        "declared": declared,
        "undeclared_buckets": undeclared,
    }
    bloque["_faltan"] = faltan
    return bloque


async def declared_series_response(
    conn: asyncpg.Connection,
    rows: list[dict[str, Any]],
    *,
    interval: str,
    bucket: timedelta,
    feed: str,
    exchanges: tuple[str, ...],
    market: str,
    symbol: str,
    gap_symbol: str | None = None,
    limit: int | None = None,
    ahora: datetime | None = None,
    rala: bool = False,
) -> dict[str, Any]:
    """El sobre de una serie: las filas, la cobertura de su ventana y sus huecos.

    ``gap_symbol`` es la identidad con la que se apunto el hueco cuando no coincide con
    el simbolo pedido: las series de spot se guardan con el simbolo de websocket.
    ``limit`` y ``ahora`` van a `lo_pedido`: la edad y la ventana pedida. ``rala`` es
    /api/liquidations: sin fila = cero solo donde lo certifica el latido de su historia.
    """
    barrido = await orderflow_lectura._barrido_liquidaciones(conn) if rala else None
    identidad = gap_symbol or symbol
    starts = sorted(
        row["bucket"].astimezone(UTC) for row in rows if isinstance(row.get("bucket"), datetime)
    )
    pedido = await lo_pedido(
        conn,
        starts,
        bucket=bucket,
        limit=limit,
        ahora=ahora,
        barrido=barrido,
        feed=feed,
        exchanges=exchanges,
        market=market,
        symbol=identidad,
    )
    if not starts:
        return {
            "symbol": symbol,
            "interval": interval,
            "rows": rows,
            # served_window a null y la unidad dicha igual: la ausencia de ventana no
            # convierte el bloque en mudo sobre en que habla.
            "coverage": {"served_window": None, "unit": "bucket"},
            "data_gaps": {
                "feed": feed,
                "exchanges": list(exchanges),
                "market": market,
                "symbol": identidad,
                "window_start": None,
                "window_end": None,
                "status": GAP_STATUS_NO_DATA,
                "declared": [],
                "undeclared_buckets": None,
                "as_of": pedido["as_of"],
                "age_seconds": pedido["age_seconds"],
                "requested_window": pedido["requested_window"],
            },
        }
    # Pedido mas fino que su cadencia nativa (el OI a 1min), la ventana servida tambien se
    # cuenta en cubos nativos: los cuatro minutos sin fila de cada cinco no faltan.
    paso = max(bucket, CADENCIA_NATIVA.get(feed, bucket))
    starts = sorted({align_down(s, paso) for s in starts})
    window_start, window_end = starts[0], starts[-1] + paso
    esperados = expected_buckets(window_start, window_end, paso)
    declared = await declared_gap_windows(
        conn,
        feed=feed,
        exchanges=exchanges,
        market=market,
        symbol=identidad,
        start=window_start,
        end=window_end,
    )
    ventanas = [
        (datetime.fromisoformat(item["start"]), datetime.fromisoformat(item["end"]))
        for item in declared
    ]
    presentes = set(starts)
    undeclared: int | None = 0
    if esperados > MAX_BUCKET_SWEEP:
        undeclared = None
    else:
        instante = window_start
        while instante < window_end:
            fin = instante + paso
            if instante not in presentes and not any(
                inicio < fin and final > instante for inicio, final in ventanas
            ):
                undeclared += 1
            instante = fin
    if undeclared:
        # Faltan buckets que NADIE apunto. Es el caso de /api/whale/delta: spot_trades_agg
        # pierde minutos y no hay detector que los escriba en data_gap, asi que "no hay
        # huecos declarados" no significa "no falta nada" y aqui se dice cual de las dos.
        status = GAP_STATUS_UNDECLARED
    elif declared:
        status = GAP_STATUS_DECLARED
    else:
        status = GAP_STATUS_CLEAN
    # P08: lo servido puede estar entero y llegar 8 h tarde. Si la ventana PEDIDA tiene mas
    # cubos sin fila que el retraso normal de su feed, el sobre no dice clean ni complete:
    # undeclared si lo que sobra no lo apunto nadie, declared si lo tapa un hueco declarado.
    tolerados = cubos_tolerados(feed, paso)
    sin_fila = pedido["_faltan"]
    sin_declarar = (pedido["requested_window"] or {}).get("undeclared_buckets")
    atrasada = tolerados is not None and sin_fila is not None and sin_fila > tolerados
    if atrasada and sin_declarar is not None and sin_declarar > tolerados:
        status = GAP_STATUS_UNDECLARED
    elif atrasada and status == GAP_STATUS_CLEAN:
        status = GAP_STATUS_DECLARED
    servida = coverage_entry(window_start, window_end, sources=((feed, esperados, len(starts)),))
    if atrasada:
        servida["complete"] = False
    return {
        "symbol": symbol,
        "interval": interval,
        "rows": rows,
        "coverage": {"served_window": servida | minutos_de_las_filas(rows)},
        "data_gaps": {
            "feed": feed,
            "exchanges": list(exchanges),
            "market": market,
            "symbol": identidad,
            "window_start": window_start.isoformat(),
            "window_end": window_end.isoformat(),
            "status": status,
            "declared": declared,
            "undeclared_buckets": undeclared,
            "as_of": pedido["as_of"],
            "age_seconds": pedido["age_seconds"],
            "requested_window": pedido["requested_window"],
        },
    }


def _session_window(row: dict[str, Any]) -> tuple[datetime, datetime] | None:
    """La ventana REAL de una fila de /api/daily: la sesion de Nueva York que agrego.

    session_bounds la define de 09:30 a 09:30 ET, asi que no empieza a medianoche y no
    siempre mide 24 h. La fila puede traer session_date como date o como str segun por
    donde haya pasado; si no se puede resolver, se devuelve None y esa fila no se
    enmascara, que es preferible a enmascarar una ventana inventada.
    """
    valor = row.get("session_date")
    if isinstance(valor, str):
        try:
            valor = date.fromisoformat(valor)
        except ValueError:
            return None
    if not isinstance(valor, date) or isinstance(valor, datetime):
        return None
    return session_bounds(valor)


async def latest_snapshot(conn: asyncpg.Connection, symbol: str) -> dict[str, Any] | None:
    row = await conn.fetchrow(
        "SELECT * FROM metrics_snapshot WHERE symbol=$1 ORDER BY ts DESC LIMIT 1", symbol
    )
    return dict(row) if row else None


DAILY_SOURCES = {
    "cvd_spot_usd": {"venues": "binance+bybit", "table": "spot_trades_agg"},
    "cvd_fut_usd": {"venues": "binance (simbolo Coinalyze .A)", "table": "ohlcv"},
    "cvd_diff_usd": {
        "venues": "DESIGUAL: spot de binance+bybit menos futuros de binance",
        "warning": (
            "el perp mueve ~10x el spot ($9.7B vs $1.0B/24h en BTC), asi que el signo de esta "
            "columna lo manda la pata de futuros: en 92-95% de las sesiones equivale al CVD de "
            "futuros con el signo cambiado. No la leas como acumulacion spot; usa cvd_spot_usd."
        ),
    },
    "cvd_diff_2v_usd": {
        "venues": "binance+bybit en ambas patas",
        "note": "alinea los venues de las dos patas, pero NO corrige la asimetria de escala: "
        "el volumen de perp sigue siendo ~10x el de spot, asi que el diff sigue "
        "dominado por futuros. Solo existe desde v1.3.3, sin historico previo.",
    },
}


async def daily_data(
    conn: asyncpg.Connection,
    symbol: str,
    days: int,
    through_session_date: date | None = None,
) -> dict[str, Any]:
    rows = await conn.fetch(
        """
        WITH spot_hist AS (
          SELECT session_date, percent_rank() OVER (ORDER BY cvd_spot_usd) * 100 AS pct_spot
          FROM daily_session_agg
          WHERE symbol=$1 AND cvd_spot_usd IS NOT NULL
            AND ($3::date IS NULL OR session_date <= $3)
        ), diff_hist AS (
          SELECT session_date, percent_rank() OVER (ORDER BY cvd_diff_usd) * 100 AS pct_diff
          FROM daily_session_agg
          WHERE symbol=$1 AND cvd_diff_usd IS NOT NULL
            AND ($3::date IS NULL OR session_date <= $3)
        ), selected AS (
          SELECT * FROM daily_session_agg
          WHERE symbol=$1 AND ($3::date IS NULL OR session_date <= $3)
          ORDER BY session_date DESC LIMIT $2
        ), segmented AS (
          SELECT selected.*,
                 SUM(CASE WHEN cvd_spot_usd IS NULL THEN 1 ELSE 0 END)
                   OVER (ORDER BY session_date) AS spot_gap_group,
                 SUM(CASE WHEN cvd_diff_usd IS NULL THEN 1 ELSE 0 END)
                   OVER (ORDER BY session_date) AS diff_gap_group
          FROM selected
        )
        SELECT s.session_date,s.symbol,s.cvd_spot_usd,s.cvd_fut_usd,s.cvd_diff_usd,
               s.cvd_fut_2v_usd,s.cvd_diff_2v_usd,s.cvd_fut_2v_minutes,
               s.session_coverage_version,s.session_expected_minutes,
               s.futures_ohlcv_minutes,s.spot_2v_minutes,s.session_expected_5m_samples,
               s.oi_5m_samples,s.funding_5m_samples,
               s.liquidation_coverage_version,s.liquidation_observed_at,
               s.liquidation_source_start_at,s.liquidation_source_cutoff_at,
               s.created_at,s.updated_at,
               s.inst_delta_usd,s.price_open,s.price_high,s.price_low,s.price_close,s.price_chg_pct,
               s.oi_open,s.oi_close,s.oi_chg_usd,s.fr_avg,
               s.volume_usd,s.long_liq_usd,s.short_liq_usd,
               CASE WHEN s.cvd_diff_usd IS NULL THEN NULL
                    ELSE SUM(s.cvd_diff_usd) OVER (
                      PARTITION BY s.diff_gap_group ORDER BY s.session_date) END AS cumulative_diff,
               CASE WHEN s.cvd_spot_usd IS NULL THEN NULL
                    ELSE SUM(s.cvd_spot_usd) OVER (
                      PARTITION BY s.spot_gap_group ORDER BY s.session_date) END AS cumulative_spot,
               round(dh.pct_diff::numeric,0)::float8 AS cvd_diff_percentile,
               round(sh.pct_spot::numeric,0)::float8 AS cvd_spot_percentile,
               CASE
                 WHEN s.cvd_spot_usd IS NULL OR s.cvd_fut_usd IS NULL THEN 'sin_dato'
                 WHEN s.cvd_spot_usd = 0 OR s.cvd_fut_usd = 0 THEN 'neutral'
                 WHEN s.cvd_spot_usd > 0 AND s.cvd_fut_usd > 0 THEN 'ambos_compran'
                 WHEN s.cvd_spot_usd < 0 AND s.cvd_fut_usd < 0 THEN 'ambos_venden'
                 WHEN s.cvd_spot_usd > 0 AND s.cvd_fut_usd < 0 THEN 'spot_compra_futuros_venden'
                 WHEN s.cvd_spot_usd < 0 AND s.cvd_fut_usd > 0 THEN 'spot_vende_futuros_compran'
                 ELSE 'neutral'
               END AS flow_direction,
               CASE
                 WHEN s.cvd_spot_usd IS NULL OR s.cvd_fut_usd IS NULL THEN 'sin_dato'
                 WHEN s.cvd_spot_usd = 0 OR s.cvd_fut_usd = 0 THEN 'neutral'
                 WHEN s.price_chg_pct IS NULL THEN 'sin_dato'
                 WHEN s.cvd_spot_usd < 0 AND s.cvd_fut_usd < 0
                      AND s.price_chg_pct >= 0 THEN 'venta_sin_caida'
                 WHEN s.cvd_spot_usd < 0 AND s.cvd_fut_usd < 0 THEN 'venta_con_caida'
                 WHEN s.cvd_spot_usd > 0 AND s.cvd_fut_usd > 0
                      AND s.price_chg_pct <= 0 THEN 'compra_sin_subida'
                 WHEN s.cvd_spot_usd > 0 AND s.cvd_fut_usd > 0 THEN 'compra_con_subida'
                 WHEN s.cvd_spot_usd * s.cvd_fut_usd < 0 THEN 'flujo_dividido'
                 ELSE 'sin_dato'
               END AS price_response
        FROM segmented s
        LEFT JOIN spot_hist sh USING (session_date)
        LEFT JOIN diff_hist dh USING (session_date)
        ORDER BY s.session_date
        """,
        symbol, days, through_session_date,
    )
    values = records(rows)
    streak = 0
    for row in reversed(values):
        spot = as_float(row.get("cvd_spot_usd"))
        if spot is None or spot == 0:
            break
        sign = 1 if spot > 0 else -1
        if streak == 0:
            streak = sign
        elif (streak > 0 and sign > 0) or (streak < 0 and sign < 0):
            streak += sign
        else:
            break
    return {
        "symbol": symbol,
        "streak": streak,
        "streak_source": "cvd_spot_usd",
        "rows": values,
        "through_session_date": (
            str(through_session_date) if through_session_date is not None else None
        ),
        "projection_latest_session_date": (
            str(values[-1]["session_date"]) if values else None
        ),
        "temporal_semantics": "mutable_current_projection",
        "knowledge_time_replay": False,
        "quick_read": daily_flow_read(values),
        "sources": DAILY_SOURCES,
        "coverage_note": (
            "session_coverage_version=NULL significa legacy/unverified. En v1/v2 cada pata densa "
            "se publica solo con >=95% de sus muestras esperadas para la duracion DST real; "
            "NULL no significa cero. liquidation_coverage_version=NULL significa que una suma "
            "de liquidaciones no es publicable como total de sesion."
        ),
    }


@app.get("/api/symbols")
async def symbols() -> list[dict[str, str]]:
    return [{"symbol": symbol, "asset": WS_SYMBOL_MAP[symbol]} for symbol in SETTINGS.SYMBOLS]


@app.get("/api/snapshot")
async def snapshot(symbol: str | None = None) -> Any:
    async with app.state.pool.acquire() as conn:
        if symbol:
            selected = validate_symbol(symbol)
            result = await latest_snapshot(conn, selected)
            if result is None:
                raise HTTPException(status_code=404, detail="No data")
            return result
        rows = await conn.fetch(
            """
            SELECT DISTINCT ON (symbol) * FROM metrics_snapshot
            WHERE symbol = ANY($1::text[])
            ORDER BY symbol, ts DESC
            """,
            list(SETTINGS.SYMBOLS),
        )
        return records(rows)


@app.get("/api/ohlcv")
async def ohlcv(
    symbol: str,
    interval: str = "5min",
    limit: Annotated[int, Query(ge=10, le=2000)] = 288,
) -> dict[str, Any]:
    selected = validate_symbol(symbol)
    bucket = historical_interval_value(interval)
    async with app.state.pool.acquire() as conn:
        rows = await conn.fetch(
            """
            WITH grouped AS (
              SELECT date_bin($2::interval, ts, '1970-01-01'::timestamptz) AS bucket,
                (array_agg(open ORDER BY ts))[1] AS open,
                MAX(high) AS high, MIN(low) AS low,
                (array_agg(close ORDER BY ts DESC))[1] AS close,
                SUM(volume * close) AS volume_usd,
                -- La cobertura cuenta muestras CON precio: una fila de 1 min sin OHLC no es un minuto.
                COUNT(*) FILTER (WHERE open IS NOT NULL AND high IS NOT NULL
                                   AND low IS NOT NULL AND close IS NOT NULL)::int AS sample_count,
                $4::int AS expected_count,
                MAX(ts) AS last_sample
              FROM ohlcv WHERE symbol=$1 AND interval='1min'
              GROUP BY 1 ORDER BY 1 DESC LIMIT $3
            )
            SELECT *,
              -- Una vela derivada no es una vela cerrada. Sin estos campos, un bucket con
              -- 2 de 5 minutos (o el que esta abriendose ahora) era indistinguible de uno
              -- completo y alimentaba ATR, estructura, rupturas y perfiles.
              (sample_count = expected_count) AS is_complete,
              (bucket + $2::interval <= now()) AS is_closed,
              round(sample_count::numeric * 100 / expected_count, 1) AS coverage_pct
            FROM grouped ORDER BY bucket
            """,
            selected,
            bucket,
            limit,
            int(bucket.total_seconds() // 60),
        )
        result = records(rows)
        # Un bucket con hueco declarado no puede seguir devolviendo precios como si
        # nada: sample_count y coverage_pct son material para ADIVINAR la cobertura,
        # y adivinar es justo lo que el panel no debe tener que hacer. Aqui la vela
        # entera se pone a null, que es una afirmacion y no una pista.
        await mask_gapped_series_rows(
            conn,
            result,
            bucket=bucket,
            feed="ohlcv_1min",
            exchanges=("binance",),
            market="perpetual",
            symbol=selected,
            value_keys=("open", "high", "low", "close", "volume_usd"),
        )
        unpriced_candles_are_not_covered(result)
        return await declared_series_response(
            conn,
            result,
            interval=interval,
            bucket=bucket,
            feed="ohlcv_1min",
            exchanges=("binance",),
            market="perpetual",
            symbol=selected,
            limit=limit,
        )


@app.get("/api/cvd")
async def cvd(
    symbol: str,
    interval: str = "5min",
    limit: Annotated[int, Query(ge=10, le=3000)] = 576,
) -> dict[str, Any]:
    selected = validate_symbol(symbol)
    bucket = historical_interval_value(interval)
    async with app.state.pool.acquire() as conn:
        rows = await conn.fetch(
            """
            WITH grouped AS (
              SELECT date_bin($2::interval, ts, '1970-01-01'::timestamptz) AS bucket,
                     SUM(delta * close) AS delta_usd
              FROM ohlcv WHERE symbol=$1 AND interval='1min'
              GROUP BY 1 ORDER BY 1 DESC LIMIT $3
            )
            SELECT bucket,delta_usd,SUM(delta_usd) OVER (ORDER BY bucket) AS cvd
            FROM grouped ORDER BY bucket
            """,
            selected,
            bucket,
            limit,
        )
        result = records(rows)
        await mask_gapped_series_rows(
            conn,
            result,
            bucket=bucket,
            feed="ohlcv_1min",
            exchanges=("binance",),
            market="perpetual",
            symbol=selected,
            value_keys=("delta_usd",),
            cumulative_keys=("cvd",),
        )
        return await declared_series_response(
            conn,
            result,
            interval=interval,
            bucket=bucket,
            feed="ohlcv_1min",
            exchanges=("binance",),
            market="perpetual",
            symbol=selected,
            limit=limit,
        )


# MARGEN DE ASENTAMIENTO de spot_trades_agg, en minutos. Un cubo no declara minutos ausentes
# hasta que ha terminado Y ha pasado este margen, porque el colector escribe con retraso y su
# ultimo minuto tarda en aparecer.
#
# MEDIDO, no elegido: `now() - max(ts)` en cinco muestras separadas 20 s el 2026-09-08T21:1xZ dio
# 3.34, 3.68, 4.02, 3.36 y 3.70 minutos, y las TRES monedas dieron exactamente el mismo valor en
# cada muestra -mismo colector, mismo volcado-. Diez minutos son mas del doble del peor caso.
#
# Si el colector se cae y el frente se retrasa mas de esto, los cubos de esa franja SI saldran
# con hueco. Es lo correcto: entonces el dato falta de verdad y quien lea la serie tiene que
# saberlo.
MINUTOS_DE_ASENTAMIENTO = 10

@app.get("/api/cvd/spot")
async def cvd_spot(
    symbol: str,
    interval: str = "5min",
    limit: Annotated[int, Query(ge=10, le=3000)] = 576,
) -> dict[str, Any]:
    selected = validate_symbol(symbol)
    ws_symbol = WS_SYMBOL_MAP[selected]
    bucket = historical_interval_value(interval)
    async with app.state.pool.acquire() as conn:
        rows = await conn.fetch(
            """
            WITH grouped AS (
              SELECT date_bin($2::interval, ts, '1970-01-01'::timestamptz) AS bucket,
                     SUM(buy_vol_usd-sell_vol_usd) AS delta_usd,
                     -- LAS MISMAS CUATRO QUE /api/whale/delta, y por el mismo motivo: esta
                     -- ruta lee spot_trades_agg con el MISMO WHERE que ella, o sea la unica
                     -- tabla -con futures_trades_agg- que declara cobertura por segundo. Sin
                     -- esto, un cubo construido sobre minutos cortos es indistinguible de uno
                     -- completo, y `spot_trades` no tiene detector de huecos que lo delate por
                     -- otra via: data_gap no tiene ni una fila suya (medido en 140).
                     -- Publicarlo en una ruta y no en la otra era que la misma pregunta
                     -- tuviera dos respuestas segun por donde entres.
                     MIN(covered_seconds) AS covered_seconds_min,
                     count(*) FILTER (WHERE covered_seconds < 60) AS short_minutes,
                     -- los NULOS aparte: `covered_seconds < 60` no los satisface, y sin esta
                     -- linea un cubo de legado saldria min=null short=0, IDENTICO a uno
                     -- completo de verdad. "No falta nada" y "no lo se" no son lo mismo.
                     count(*) FILTER (WHERE covered_seconds IS NULL) AS unknown_minutes,
                     -- y las tres de arriba solo saben de minutos PRESENTES: el minuto que no
                     -- llega a existir como 'combined' no suma en ninguna.
                     -- K52c/2026-09-08: LOS MINUTOS QUE NO ESTAN. Las tres cuentas de
                     -- arriba son agregados SOBRE LAS FILAS DEL CUBO, y ningun agregado puede
                     -- ver una fila que no esta en el grupo. No estan mal calculadas: contestan
                     -- otra pregunta. Para ver un minuto AUSENTE hace falta un ESPERADO, y el
                     -- esperado no esta en los datos: esta en el ancho del cubo.
                     --
                     -- SALE DE $2 Y NO DE UNA CONSTANTE: /api/whale/delta sirve cubos de 15 min
                     -- y /api/cvd/spot de 5, asi que un numero fijo seria correcto en una ruta
                     -- y falso en la otra.
                     (EXTRACT(EPOCH FROM $2::interval) / 60)::int AS minutes_expected,
                     -- Y SOLO SI EL CUBO YA TERMINO Y SE ASENTO. El ultimo cubo de CADA
                     -- respuesta tiene menos minutos de los que tendra -aun no han pasado- y
                     -- contarlo como hueco sacaria un falso positivo en el 100 % de las
                     -- respuestas. El criterio es TEMPORAL y no posicional: «el ultimo no
                     -- cuenta» se cae con otro limit, otro interval o si el orden cambia; esto
                     -- vale igual sea cual sea la posicion de la fila.
                     -- NULL significa «todavia no se puede decir», que NO es cero.
                     CASE WHEN date_bin($2::interval, ts, '1970-01-01'::timestamptz) + $2::interval
                               <= now() - make_interval(mins => $4)
                          THEN GREATEST((EXTRACT(EPOCH FROM $2::interval) / 60)::int - count(*), 0)
                     END AS missing_minutes,
                     count(*) AS minutes_present
              FROM spot_trades_agg
              WHERE symbol=$1 AND exchange='combined' AND venue_count=2 AND interval='1min'
              GROUP BY 1 ORDER BY 1 DESC LIMIT $3
            )
            -- LAS SEIS SE ARRASTRAN POR EL SELECT EXTERIOR A MANO. whale/delta hace
            -- `SELECT * FROM grouped` y aqui el exterior enumera columnas porque necesita la
            -- ventana del acumulado, asi que una copia ciega de su SQL las habria perdido
            -- justo aqui, sin error y sin aviso.
            SELECT bucket,delta_usd,SUM(delta_usd) OVER (ORDER BY bucket) AS cvd,
                   covered_seconds_min,short_minutes,unknown_minutes,minutes_present,
                   -- LAS DOS NUEVAS, A MANO Y AQUI: el comentario de arriba avisa de que este
                   -- SELECT enumera columnas, asi que añadirlas solo al WITH las habria perdido
                   -- en esta ruta sin error y sin aviso, y la misma pregunta habria tenido dos
                   -- respuestas segun por donde entres. Que es justo lo que este bloque existe
                   -- para impedir.
                   minutes_expected,missing_minutes
            FROM grouped ORDER BY bucket
            """,
            ws_symbol,
            bucket,
            limit,
            MINUTOS_DE_ASENTAMIENTO,
        )
        result = records(rows)
        await mask_gapped_series_rows(
            conn,
            result,
            bucket=bucket,
            feed="spot_trades",
            exchanges=("binance", "bybit", "combined"),
            market="spot",
            symbol=ws_symbol,
            value_keys=("delta_usd",),
            cumulative_keys=("cvd",),
        )
        return await declared_series_response(
            conn,
            result,
            interval=interval,
            bucket=bucket,
            feed="spot_trades",
            exchanges=("binance", "bybit", "combined"),
            market="spot",
            symbol=selected,
            gap_symbol=ws_symbol,
            limit=limit,
        )


@app.get("/api/cvd/divergence")
async def cvd_divergence(
    symbol: str,
    interval: str = "5min",
    limit: Annotated[int, Query(ge=10, le=3000)] = 576,
) -> dict[str, Any]:
    selected = validate_symbol(symbol)
    ws_symbol = WS_SYMBOL_MAP[selected]
    bucket = historical_interval_value(interval)
    async with app.state.pool.acquire() as conn:
        rows = await conn.fetch(
            """
            WITH bounds AS (
              SELECT LEAST(
                (SELECT MAX(ts)+interval '1 minute' FROM ohlcv
                 WHERE symbol=$1 AND interval='1min'),
                (SELECT MAX(ts)+interval '1 minute' FROM spot_trades_agg
                 WHERE symbol=$2 AND exchange='combined' AND venue_count=2 AND interval='1min')
              ) AS complete_until
            ), fut AS (
              SELECT date_bin($3::interval, ts, '1970-01-01'::timestamptz) AS bucket,
                     SUM(delta*close) AS value
              FROM ohlcv WHERE symbol=$1 AND interval='1min'
              GROUP BY 1
            ), spot AS (
              SELECT date_bin($3::interval, ts, '1970-01-01'::timestamptz) AS bucket,
                     SUM(buy_vol_usd-sell_vol_usd) AS value
              FROM spot_trades_agg
              WHERE symbol=$2 AND exchange='combined' AND venue_count=2 AND interval='1min'
              GROUP BY 1
            ), joined AS (
              SELECT fut.bucket,fut.value AS fut_delta,spot.value AS spot_delta
              FROM fut JOIN spot USING(bucket),bounds
              WHERE fut.bucket+$3::interval <= bounds.complete_until
              ORDER BY fut.bucket DESC LIMIT $4
            ), cumulative AS (
              SELECT bucket,
                SUM(fut_delta) OVER (ORDER BY bucket) AS cvd_fut,
                SUM(spot_delta) OVER (ORDER BY bucket) AS cvd_spot
              FROM joined
            )
            SELECT bucket,cvd_fut,cvd_spot,cvd_spot-cvd_fut AS cvd_diff
            FROM cumulative ORDER BY bucket
            """,
            selected,
            ws_symbol,
            bucket,
            limit,
        )
        result = records(rows)
        await mask_gapped_series_rows(
            conn,
            result,
            bucket=bucket,
            feed="ohlcv_1min",
            exchanges=("binance",),
            market="perpetual",
            symbol=selected,
            cumulative_keys=("cvd_fut", "cvd_diff"),
        )
        await mask_gapped_series_rows(
            conn,
            result,
            bucket=bucket,
            feed="spot_trades",
            exchanges=("binance", "bybit", "combined"),
            market="spot",
            symbol=ws_symbol,
            cumulative_keys=("cvd_spot", "cvd_diff"),
        )
        # K43 · esta ruta servia un ARRAY PELADO: no tenia donde declarar su ventana, que es
        # justo lo que la familia SERIE promete. Ahora va en sobre. La cobertura lleva las DOS
        # patas por separado porque la serie es un JOIN de futuros y contado: un bucket falta
        # si falta en CUALQUIERA de los dos, y con una sola cifra no se sabria cual fallo.
        # Los observados se cuentan contra las tablas FUENTE y no contra las filas servidas:
        # las filas ya vienen enmascaradas por el hueco declarado, o sea que contarlas diria
        # que esta todo mientras se pinta un null.
        cobertura = None
        if result:
            ventana_ini = result[0]["bucket"]
            ventana_fin = result[-1]["bucket"] + bucket
            esperados = expected_buckets(ventana_ini, ventana_fin, bucket)
            patas = await conn.fetchrow(
                """
                SELECT (SELECT count(DISTINCT date_bin($3::interval, ts, '1970-01-01'::timestamptz))
                          FROM ohlcv WHERE symbol=$1 AND interval='1min'
                           AND ts >= $4 AND ts < $5) AS fut,
                       -- OJO al repetir esta consulta a mano: el simbolo de la pata de
                       -- contado es el de websocket ('BTC'), no el de derivados
                       -- ('BTCUSDT_PERP.A'). Con el de derivados devuelve 0 y la pata
                       -- parece muerta cuando esta sana.
                       (SELECT count(DISTINCT date_bin($3::interval, ts, '1970-01-01'::timestamptz))
                          FROM spot_trades_agg
                         WHERE symbol=$2 AND exchange='combined' AND venue_count=2
                           AND interval='1min' AND ts >= $4 AND ts < $5) AS spot
                """,
                selected,
                ws_symbol,
                bucket,
                ventana_ini,
                ventana_fin,
            )
            cobertura = coverage_entry(
                ventana_ini,
                ventana_fin,
                sources=(
                    ("ohlcv_1min", esperados, int(patas["fut"])),
                    ("spot_trades", esperados, int(patas["spot"])),
                ),
            )
    return {
        "symbol": selected,
        "interval": interval,
        "rows": result,
        "coverage": {"served_window": cobertura, "status": None if result else "no_data"},
    }


@app.get("/api/oi")
async def oi(
    symbol: str,
    interval: str = "15min",
    limit: Annotated[int, Query(ge=10, le=2000)] = 384,
) -> dict[str, Any]:
    selected = validate_symbol(symbol)
    bucket = historical_interval_value(interval)
    async with app.state.pool.acquire() as conn:
        rows = await conn.fetch(
            """
            WITH grouped AS (
              SELECT date_bin($2::interval, ts, '1970-01-01'::timestamptz) AS bucket,
                     (array_agg(oi_close ORDER BY ts DESC))[1] AS oi
              FROM open_interest WHERE symbol=$1 AND interval='5min'
              GROUP BY 1 ORDER BY 1 DESC LIMIT $3
            ) SELECT * FROM grouped ORDER BY bucket
            """,
            selected,
            bucket,
            limit,
        )
        result = records(rows)
        # open_interest sale de la fuente binance (upsert_ohlc_metric con la clave
        # "oi"); la de bybit va a su propia tabla y no la sirve este endpoint, asi
        # que enmascarar por bybit aqui bloquearia por un hueco que no afecta al dato
        # que se esta devolviendo.
        await mask_gapped_series_rows(
            conn,
            result,
            bucket=bucket,
            feed="open_interest_5min",
            exchanges=("binance",),
            market="perpetual",
            symbol=selected,
            value_keys=("oi",),
        )
        return await declared_series_response(
            conn,
            result,
            interval=interval,
            bucket=bucket,
            feed="open_interest_5min",
            exchanges=("binance",),
            market="perpetual",
            symbol=selected,
            limit=limit,
        )


@app.get("/api/liquidations")
async def liquidation_series(
    symbol: str,
    interval: str = "1hour",
    limit: Annotated[int, Query(ge=10, le=1000)] = 336,
) -> dict[str, Any]:
    selected = validate_symbol(symbol)
    bucket = historical_interval_value(interval)
    async with app.state.pool.acquire() as conn:
        rows = await conn.fetch(
            """
            WITH grouped AS (
              SELECT date_bin($2::interval, ts, '1970-01-01'::timestamptz) AS bucket,
                     SUM(long_liq) AS long_liq,SUM(short_liq) AS short_liq
              FROM liquidations WHERE symbol=$1 AND interval='5min'
              GROUP BY 1 ORDER BY 1 DESC LIMIT $3
            ) SELECT * FROM grouped ORDER BY bucket
            """,
            selected,
            bucket,
            limit,
        )
        result = records(rows)
        # Las liquidaciones son un flujo de EVENTOS, y su hueco se apunta como
        # event_stream desde scalp_collector.safe_liq_put (queue_full) en binance y
        # bybit. Una suma a la que le falta un evento no es una suma menor: es una
        # suma que no se sabe. Los dos exchanges cuentan porque el endpoint suma los
        # dos, asi que perder uno ya invalida el bucket.
        await mask_gapped_series_rows(
            conn,
            result,
            bucket=bucket,
            feed="liquidations",
            exchanges=("binance", "bybit"),
            market="perpetual",
            symbol=selected,
            value_keys=("long_liq", "short_liq"),
        )
        return await declared_series_response(
            conn,
            result,
            interval=interval,
            bucket=bucket,
            feed="liquidations",
            exchanges=("binance", "bybit"),
            market="perpetual",
            symbol=selected,
            limit=limit,
            rala=True,
        )


def declarar_tramo_no_medible(payload: dict[str, Any], ws_symbol: str) -> None:
    """EL CERO NO ES UNA RESPUESTA.

    `coverage` y `data_gaps` hablan del FEED y dicen la verdad -llega entero-, pero de ahi un
    consumidor deducia "medido, y no hubo manos grandes". Es lo contrario: el umbral exige UNA
    OPERACION SUELTA de `whale_threshold_usd` -5 000 000 USD en BTC- y en spot eso no pasa nunca.

    MEDIDO el 2026-09-07 contra 140, en 7 dias: BTC 0 de 20 118 minutos con tramo, ETH 3 de
    20 117, SOL 65 de 20 118. Y en metrics_snapshot, 24 h: BTC 0 de 1727 filas con
    whale_intensity, SOL 1727 de 1727.

    EL CONTROL QUE DECIDE es el FUTURO DEL MISMO BTC en los mismos 7 dias: su umbral es
    `large_trade_threshold_usd` = 1 000 000 -CINCO VECES MENOR- y dispara 117 de 4 340 minutos.
    Mismo activo, mismos dias, misma idea de «una operacion grande»: el futuro la ve 117 veces
    y el spot ninguna. No es que no haya manos grandes; es que este umbral no llega.

    NO SE INVENTA UN UMBRAL. Cual seria el bueno NO SE PUEDE calcular con lo que se guarda: la
    casa solo tiene agregados por minuto. El unico proxy de operacion suelta -los cubos con
    trade_count=1- da OCHO casos en toda la historia (2026-07-28..2026-09-06, mayor 7 004 USD,
    mediana 78), y ocho observaciones no describen ninguna distribucion. ESO es el hallazgo, y
    se publica junto con lo que haria falta para medirlo.

    Y se CALCULA, no se decreta: 0 de N cubos con tramo lo enciende, 1 de N lo apaga. Por eso
    SOL, cuyo umbral si se alcanza, no lo lleva. El control se mueve solo, dentro del producto.
    """
    servidas = payload.get("rows") or []
    con_tramo = sum(1 for fila in servidas if (fila.get("whale_delta") or 0) != 0)
    if not servidas or con_tramo:
        return
    payload["tramo_no_medible"] = {
        "medido": False,
        "que_pasa": (
            f"El tramo de operaciones grandes vale cero en los {len(servidas)} cubos servidos. "
            f"NO significa que no haya manos grandes: significa que con este umbral no se ven."
        ),
        "umbral_usd": WHALE_THRESHOLD_MAP[ws_symbol],
        "umbral_es_por": "UNA OPERACION SUELTA, no el volumen del cubo",
        "cubos_con_tramo": con_tramo,
        "cubos_servidos": len(servidas),
        "para_poder_medirlo": (
            "haria falta guardar el tamaño de cada operacion -aunque fuese un histograma-; hoy "
            "solo se guardan agregados por minuto, asi que el umbral correcto NO SE PUEDE "
            "calcular con los datos que hay."
        ),
        "no_vota": (
            "este tramo no participa en el regimen: whale_classification se abstiene (K59) y "
            "compute_regime renormaliza sobre los componentes medidos."
        ),
    }
    return payload


@app.get("/api/whale/delta")
async def whale_delta(
    symbol: str,
    interval: str = "15min",
    limit: Annotated[int, Query(ge=10, le=2000)] = 384,
) -> dict[str, Any]:
    selected = validate_symbol(symbol)
    ws_symbol = WS_SYMBOL_MAP[selected]
    bucket = historical_interval_value(interval)
    async with app.state.pool.acquire() as conn:
        rows = await conn.fetch(
            """
            WITH grouped AS (
              SELECT date_bin($2::interval, ts, '1970-01-01'::timestamptz) AS bucket,
                     SUM(inst_buy_usd-inst_sell_usd) AS whale_delta,
                     -- K52: el minuto que contiene un arranque del colector se escribe
                     -- CORTO. Sin esto la fila es indistinguible de una completa y quien
                     -- lee el delta no puede saber que le faltan segundos de mercado.
                     MIN(covered_seconds) AS covered_seconds_min,
                     count(*) FILTER (WHERE covered_seconds < 60) AS short_minutes,
                     -- K52b: y los NULOS hay que contarlos APARTE. Un filtro
                     -- covered_seconds < 60 no los satisface, asi que sin esta linea un
                     -- bucket de legado salia covered_seconds_min=null short_minutes=0,
                     -- IDENTICO a uno completo de verdad. "No falta nada" y "no lo se"
                     -- no pueden ser la misma respuesta: es la regla de K03 aplicada a
                     -- una columna nueva, y la incumplio el codigo que la anadio.
                     count(*) FILTER (WHERE covered_seconds IS NULL) AS unknown_minutes,
                     -- K52c: las tres cuentas de arriba solo saben de minutos PRESENTES.
                     -- El minuto que no llega a EXISTIR como 'combined' -un arranque a
                     -- las 05:20:58 deja a bybit sin operar en el resto del minuto, y
                     -- ws_collector.py:288 exige los dos venues para emitirlo- no suma en
                     -- ninguna de las tres, y el bucket sale IDENTICO a uno completo.
                     -- count(*) es exacto: la PK (symbol,exchange,interval,ts) hace que
                     -- cada minuto aparezca una sola vez bajo este WHERE.
                     -- K52c/2026-09-08: LOS MINUTOS QUE NO ESTAN. Las tres cuentas de
                     -- arriba son agregados SOBRE LAS FILAS DEL CUBO, y ningun agregado puede
                     -- ver una fila que no esta en el grupo. No estan mal calculadas: contestan
                     -- otra pregunta. Para ver un minuto AUSENTE hace falta un ESPERADO, y el
                     -- esperado no esta en los datos: esta en el ancho del cubo.
                     --
                     -- SALE DE $2 Y NO DE UNA CONSTANTE: /api/whale/delta sirve cubos de 15 min
                     -- y /api/cvd/spot de 5, asi que un numero fijo seria correcto en una ruta
                     -- y falso en la otra.
                     (EXTRACT(EPOCH FROM $2::interval) / 60)::int AS minutes_expected,
                     -- Y SOLO SI EL CUBO YA TERMINO Y SE ASENTO. El ultimo cubo de CADA
                     -- respuesta tiene menos minutos de los que tendra -aun no han pasado- y
                     -- contarlo como hueco sacaria un falso positivo en el 100 % de las
                     -- respuestas. El criterio es TEMPORAL y no posicional: «el ultimo no
                     -- cuenta» se cae con otro limit, otro interval o si el orden cambia; esto
                     -- vale igual sea cual sea la posicion de la fila.
                     -- NULL significa «todavia no se puede decir», que NO es cero.
                     CASE WHEN date_bin($2::interval, ts, '1970-01-01'::timestamptz) + $2::interval
                               <= now() - make_interval(mins => $4)
                          THEN GREATEST((EXTRACT(EPOCH FROM $2::interval) / 60)::int - count(*), 0)
                     END AS missing_minutes,
                     count(*) AS minutes_present
              FROM spot_trades_agg
              WHERE symbol=$1 AND exchange='combined' AND venue_count=2 AND interval='1min'
              GROUP BY 1 ORDER BY 1 DESC LIMIT $3
            ) SELECT * FROM grouped ORDER BY bucket
            """,
            ws_symbol,
            bucket,
            limit,
            MINUTOS_DE_ASENTAMIENTO,
        )
        # LA MARCA NO ES UN FACTOR DE ESCALA, y quien la use para "reparar" el volumen se
        # pasa. Medido sobre los 21 arranques del 2026-08-26 con bucket presente: la
        # fraccion DECLARADA -covered_seconds/60- tiene mediana 0.367 y la fraccion de
        # VOLUMEN observada contra los vecinos, 0.182; la razon entre las dos es 0.452 y
        # 17 de 21 quedan por debajo de lo declarado. Los primeros segundos tras
        # reconectar no son productivos. covered_seconds dice QUE falta, no CUANTO.
        #
        # Aqui NO se enmascara -y es deliberado-: spot_trades_agg no tiene detector que
        # escriba sus huecos en data_gap (COLA.md), asi que no hay identidad de hueco que
        # consultar y llamar a mask_gapped_series_rows seria una llamada hueca. Pero la
        # cobertura SI se puede medir contra la cadencia, y por eso este endpoint es el que
        # sale con status "undeclared": faltan buckets y nadie los ha apuntado. Es la
        # diferencia entre "no falta nada" y "no lo estamos mirando".
        payload = await declared_series_response(
            conn,
            records(rows),
            interval=interval,
            bucket=bucket,
            feed="spot_trades",
            exchanges=("binance", "bybit", "combined"),
            market="spot",
            symbol=selected,
            gap_symbol=ws_symbol,
            limit=limit,
        )
        declarar_tramo_no_medible(payload, ws_symbol)
        return payload


@app.get("/api/carry/matriz")
async def carry_matriz(
    request: Request,
    dias: Annotated[int, Query(ge=2, le=90)] = 15,
) -> dict[str, Any]:
    """LO QUE CUESTA ESTAR DENTRO: funding y cambio de interes abierto, por simbolo y por dia.

    NO LLEVA `symbol` A PROPOSITO: lo que sirve es la MATRIZ de los tres perpetuos a la vez, que
    es justo lo que ninguna ruta daba -las que hay son todas de un simbolo-. Pedirla simbolo a
    simbolo serian tres peticiones para pintar una tarjeta.

    Devuelve `dias_servidos` junto a `dias_pedidos` y el recuento de celdas sin dato: un panel
    que pida mas historia de la que hay no se pinta, se declara.
    """
    rechaza_parametros_desconocidos(request, ("dias",))
    async with app.state.pool.acquire() as conn:
        return await matriz_de_carry(conn, list(SUPPORTED_SYMBOLS), dias)


@app.get("/api/entradas")
async def entradas(
    request: Request,
    lado: Annotated[str, Query(pattern="^(ambos|largo|corto)$")] = "ambos",
    desde: datetime | None = None,
    hasta: datetime | None = None,
    version: Annotated[str | None, Query(max_length=64)] = None,
    symbol: str | None = None,
    limite: Annotated[int, Query(ge=1, le=1000)] = 200,
    foto: bool = False,
) -> dict[str, Any]:
    """EL REGISTRO DE ENTRADAS (campana 135, E1): planes en largo y en corto apuntados ANTES de
    saber como acaban, con su foto. Vivos y ventana por lado, sombras con su vector, reglamento
    vigente y su diferencia con el padre, cuentas por celda y el estado del generador.

    NO sirve ninguna fraccion ni tasa de aciertos de los candidatos (app/entradas/ruta.py). Todo
    parametro tiene valor por defecto; la ventana por defecto son las 24 h hasta ahora.
    """
    rechaza_parametros_desconocidos(
        request, ("lado", "desde", "hasta", "version", "symbol", "limite", "foto")
    )
    if symbol is not None:
        validate_symbol(symbol)
    async with app.state.pool.acquire() as conn:
        return await entradas_ruta.construir(
            conn, lado=lado, desde=desde, hasta=hasta, version=version, symbol=symbol,
            limite=limite, foto=foto,
        )


@app.get("/api/scalp/summary")
async def scalp_summary(symbol: str) -> dict[str, Any]:
    selected = validate_symbol(symbol)
    async with app.state.pool.acquire() as conn:
        ctx = await scalp_context(conn, selected)
    return {"symbol": selected, **compute_scalp_summary(ctx)}


@app.get("/api/scalp/delta-matrix")
async def scalp_delta_matrix(symbol: str) -> list[dict[str, Any]]:
    selected = validate_symbol(symbol)
    # 18m es una VENTANA MOVIL de 1080 s, no la vela de 18 m: para la vela cerrada y
    # alineada a medianoche UTC esta /api/ohlcv?interval=18min. Son cosas distintas y el
    # dashboard no debe mezclarlas.
    # 3d no entra aqui: futures_trades_agg retiene 168 h (SCALP_MINUTE_RETENTION_HOURS, 7
    # dias), y aun asi 3d solo podria devolver `partial` porque la ventana movil de 3 dias
    # necesita el arco entero y esta tabla lo pierde por abajo con la poda. El horizonte de
    # varios dias vive en daily_session_agg.
    windows = [
        ("15s", 15),
        ("30s", 30),
        ("1m", 60),
        ("3m", 180),
        ("5m", 300),
        ("15m", 900),
        ("18m", 1080),
        ("30m", 1800),
        ("1h", 3600),
        ("4h", 14400),
        ("8h", 28800),
        ("1d", 86400),
    ]
    async with app.state.pool.acquire() as conn:
        as_of = await resolve_matrix_as_of(conn)
        return await delta_matrix(conn, selected, windows, as_of)


@app.get("/api/market-impact")
async def market_impact_endpoint(symbol: str) -> dict[str, Any]:
    """Impacto realizado (bps por millon de delta neto) contra su distribucion medida."""
    selected = validate_symbol(symbol)
    async with app.state.pool.acquire() as conn:
        return await market_impact(conn, selected)


@app.get("/api/positioning")
async def positioning(symbol: str) -> dict[str, Any]:
    """Reparto long/short con percentil contra su propio historico de 30 dias."""
    selected = validate_symbol(symbol)
    async with app.state.pool.acquire() as conn:
        return await positioning_context(conn, selected)


@app.get("/api/hypothesis")
async def hypothesis(
    symbol: str,
    profile: str = "intradia",
    direction: str | None = None,
    setup: str = "ninguno",
    hypothesis: str | None = None,
    entry: float | None = None,
    target: float | None = None,
    stop: float | None = None,
    size_usd: float | None = None,
    fee_bps_per_side: float | None = None,
    order_type: str | None = None,
    exchange: str | None = None,
    slippage_bps: float | None = None,
    funding_bps: float | None = None,
) -> dict[str, Any]:
    """Clasifica la evidencia disponible frente a la tesis del operador.

    `direction` y `setup` son independientes. `hypothesis` sigue aceptandose para los valores
    guardados de la version anterior y se traduce al par correspondiente.
    """
    selected = validate_symbol(symbol)
    if hypothesis is not None and hypothesis not in HYPOTHESES:
        raise HTTPException(
            status_code=422, detail=f"hipotesis debe ser una de: {', '.join(HYPOTHESES)}"
        )
    if direction is not None and direction not in DIRECTIONS:
        raise HTTPException(
            status_code=422, detail=f"direccion debe ser una de: {', '.join(DIRECTIONS)}"
        )
    if setup not in SETUP_LABELS:
        raise HTTPException(
            status_code=422, detail=f"setup debe ser uno de: {', '.join(SETUP_LABELS)}"
        )
    if profile not in TRADING_PROFILES:
        raise HTTPException(
            status_code=422, detail=f"perfil debe ser uno de: {', '.join(TRADING_PROFILES)}"
        )
    if direction is None and hypothesis is None:
        direction = "long"
    async with app.state.pool.acquire() as conn:
        as_of = await resolve_matrix_as_of(conn)
        trend = await trend_matrix(conn, selected, as_of)
        matrix = await delta_matrix(conn, selected, PROFILE_WINDOWS, as_of)
        ctx = await scalp_context(conn, selected, as_of)
        barriers = await price_barriers(conn, selected)
        structure = await structure_detail(conn, selected, as_of)
        observ_bundle = await setup_confirmation_bundle(conn, selected, profile)
    view = profile_view(trend, matrix, profile)
    scalp = compute_scalp_summary(ctx)
    return {
        "symbol": selected,
        "as_of": as_of.isoformat(),
        **hypothesis_evidence(
            hypothesis,
            view,
            scalp,
            direction=direction,
            setup=setup,
            setup_context=build_setup_context(
                scalp, view, trend, barriers, structure,
                direction=direction or split_hypothesis(hypothesis)[0],
                setup=setup if setup != "ninguno" else split_hypothesis(hypothesis)[1],
                observ_bundle=observ_bundle,
            ),
            plan={
                "entry": entry,
                "target": target,
                "stop": stop,
                "size_usd": size_usd,
                "fee_bps_per_side": fee_bps_per_side,
                "order_type": order_type,
                "exchange": exchange,
                "slippage_bps": slippage_bps,
                "funding_bps": funding_bps,
            },
        ),
    }


@app.get("/api/desk/state")
async def desk_state(
    symbol: str,
    profile: str = "intradia",
    direction: str | None = None,
    setup: str = "ninguno",
) -> dict[str, Any]:
    """Evaluacion de Mesa con un cutoff de tiempo de evento compartido.

    La Mesa pedia `/api/trend-matrix`, `/api/profile`, `/api/hypothesis` y
    `/api/dashboard/state` por separado. Cada uno volvia a calcular `trend_matrix`,
    `delta_matrix` y `scalp_context` con su propio `now()`, asi que dos paneles contiguos
    podian estar describiendo instantes distintos y contradecirse sin que se viera por que.

    Aqui los componentes compartidos se calculan UNA vez, en una sola conexion, y trend y
    delta reciben el mismo `as_of` de PostgreSQL. Esto alinea el cutoff de tiempo de evento;
    varias sentencias autocommit NO constituyen un snapshot MVCC atomico. Los endpoints
    originales siguen existiendo: otras vistas los usan y no todas necesitan el paquete completo.
    """
    selected = validate_symbol(symbol)
    if profile not in TRADING_PROFILES:
        raise HTTPException(
            status_code=422, detail=f"perfil debe ser uno de: {', '.join(TRADING_PROFILES)}"
        )
    if direction is not None and direction not in DIRECTIONS:
        raise HTTPException(
            status_code=422, detail=f"direccion debe ser una de: {', '.join(DIRECTIONS)}"
        )
    if setup not in SETUP_LABELS:
        raise HTTPException(
            status_code=422, detail=f"setup debe ser uno de: {', '.join(SETUP_LABELS)}"
        )
    async with app.state.pool.acquire() as conn:
        as_of = await resolve_matrix_as_of(conn)
        trend = await trend_matrix(conn, selected, as_of)
        matrix = await delta_matrix(conn, selected, PROFILE_WINDOWS, as_of)
        ctx = await scalp_context(conn, selected, as_of)
        quality = await data_quality(conn, selected)
        barriers = await price_barriers(conn, selected)
        structure = await structure_detail(conn, selected, as_of)
        observ_bundle = await setup_confirmation_bundle(conn, selected, profile)
        # DENTRO del `async with`: fuera, la conexion ya se ha devuelto al pool y esto
        # revienta en ejecucion. Se me escapo a la primera y `py_compile` no lo ve, porque
        # es sintacticamente valido: el fallo solo aparece al pedir la ruta.
        niveles = await reference_levels(conn, selected)
    scalp = compute_scalp_summary(ctx)
    view = profile_view(trend, matrix, profile)
    evidence = hypothesis_evidence(
        None,
        view,
        scalp,
        direction=direction or "long",
        setup=setup,
        setup_context=build_setup_context(
            scalp, view, trend, barriers, structure,
            direction=direction or "long",
            setup=setup,
            observ_bundle=observ_bundle,
        ),
    )
    stamp = as_of.isoformat()
    componentes = {
        "trend_matrix": trend,
        "delta_matrix": matrix,
        "profile": view,
        "hypothesis": evidence,
        "scalp": scalp,
        "data_quality": quality,
        # LOS NIVELES DE REFERENCIA, en el snapshot y no en una peticion aparte, para que
        # compartan el `computed_at` del resto de la Mesa: un nivel pedido suelto traeria su
        # propio instante y la tarjeta pintaria dos relojes como si fueran uno.
        # Son REFERENCIA, no prediccion: nadie deriva de ellos una regla de entrada.
        "reference_levels": niveles,
    }
    # Cada componente lleva el MISMO `computed_at`: es la prueba de que salieron del mismo
    # calculo. La frescura de cada FUENTE va aparte, porque un dato viejo no se vuelve actual
    # por haberse leido ahora.
    for bloque in componentes.values():
        if isinstance(bloque, dict):
            bloque["computed_at"] = stamp
    return {
        "symbol": selected,
        "as_of": stamp,
        "profile": profile,
        "direction": direction or "long",
        "setup": setup,
        "components": componentes,
        "source_timestamps": {
            "book_lag_seconds": scalp.get("book_lag_seconds"),
            "book_status": scalp.get("book_status"),
            "basis_status": scalp.get("basis_status"),
            "liquidations_measured": scalp.get("liquidations_measured"),
            "collectors": quality.get("collectors"),
            "liquidations_last_event_age_s": (quality.get("event_recency") or {}).get(
                "liquidations_last_event_age_s"
            ),
        },
        "partial": {
            "scalp_missing_components": scalp.get("missing_components"),
            "profile_missing_data": view.get("missing_data"),
            "scalp_coverage_pct": scalp.get("evidence_coverage_pct"),
            "profile_coverage_pct": view.get("coverage_pct"),
        },
        "note": (
            "«as_of» es el cutoff de tiempo de evento compartido por trend y delta, no un "
            "snapshot MVCC atomico de las sentencias autocommit. Los estados parciales NO se "
            "ocultan: se declaran en «partial» y en el propio bloque."
        ),
    }


@app.get("/api/quality/feeds")
async def quality_feeds(symbol: str) -> dict[str, Any]:
    """Calidad de los FEEDS de mercado y de cada METRICA publicada.

    La pestana de calidad mostraba la salud de los procesos internos bajo el titulo "Fuentes
    de datos". Son cosas distintas: un colector vivo puede estar alimentando un feed al que
    le falta un venue, y un feed completo puede sostener una metrica cuya ventana esta a
    medias. Los tres niveles -servicios, feeds y metricas- los arma feed_quality_view, que
    vive en scalp_logic desde el 2026-08-26 para que /api/ai/context sirva LA MISMA
    respuesta: api.py importa ai_context, asi que al reves seria un ciclo.
    """
    selected = validate_symbol(symbol)
    async with app.state.pool.acquire() as conn:
        return await feed_quality_view(conn, selected)


@app.get("/api/baselines")
async def metric_baselines(symbol: str, metric: str = "delta_ratio") -> dict[str, Any]:
    """Distribucion medida que sustenta cada umbral. Sin esto el score seria caja negra."""
    selected = validate_symbol(symbol)
    async with app.state.pool.acquire() as conn:
        rows = await load_baselines(conn, selected, metric)
    return {
        "symbol": selected,
        "metric": metric,
        "fallback_min_ratio": ABSORPTION_MIN_RATIO,
        "note": (
            "El umbral de magnitud es el p75 de cada ventana. |delta|/volumen decae al alargar "
            "la ventana, asi que una constante unica o pasa casi todo o no pasa nada."
        ),
        "windows": rows,
    }


@app.get("/api/profile")
async def trading_profile(symbol: str, profile: str = "intradia") -> dict[str, Any]:
    """Jerarquia de temporalidades del perfil elegido. No altera ningun dato bruto."""
    selected = validate_symbol(symbol)
    if profile not in TRADING_PROFILES:
        raise HTTPException(
            status_code=422,
            detail=f"perfil debe ser uno de: {', '.join(TRADING_PROFILES)}",
        )
    async with app.state.pool.acquire() as conn:
        as_of = await resolve_matrix_as_of(conn)
        trend = await trend_matrix(conn, selected, as_of)
        matrix = await delta_matrix(conn, selected, PROFILE_WINDOWS, as_of)
    return {
        "symbol": selected,
        "as_of": as_of.isoformat(),
        **profile_view(trend, matrix, profile),
    }


@app.get("/api/scalp/execution-cost")
async def scalp_execution_cost(
    symbol: str,
    sizes: str = "1000,5000,10000,25000,50000",
    profile: str = "intradia",
    entry: float | None = None,
    target: float | None = None,
    stop: float | None = None,
    size_usd: float | None = None,
    fee_bps_per_side: float | None = None,
    order_type: str | None = None,
    exchange: str | None = None,
    funding_bps: float | None = None,
) -> dict[str, Any]:
    """Slippage por tamanio sobre la escalera real, y coste TOTAL contra objetivo y riesgo.

    El slippage por venue es una medicion del libro. El veredicto de si la operacion sale
    cara depende ademas del objetivo, del stop y de las comisiones, que el sistema no conoce:
    si no se pasan, `assessment` responde SIN EVALUAR y enumera lo que falta.
    """
    selected = validate_symbol(symbol)
    if profile not in EXECUTION_PROFILES:
        raise HTTPException(
            status_code=422, detail=f"perfil debe ser uno de: {', '.join(EXECUTION_PROFILES)}"
        )
    try:
        parsed = [float(part) for part in sizes.split(",") if part.strip()]
    except ValueError:
        raise HTTPException(status_code=422, detail="sizes debe ser una lista de numeros") from None
    if not parsed or len(parsed) > 8 or any(s <= 0 or s > 5_000_000 for s in parsed):
        raise HTTPException(
            status_code=422, detail="hasta 8 tamanios, cada uno entre 0 y 5.000.000 USD"
        )
    async with app.state.pool.acquire() as conn:
        base = await execution_cost(conn, selected, parsed)
        ctx = await scalp_context(conn, selected)
    summary = compute_scalp_summary(ctx)
    # El slippage que entra en el coste total es el del tamano declarado, no el de un tamano
    # cualquiera de la lista: sin `size_usd` no se elige ninguno.
    slippage = _slippage_para(base, size_usd, exchange)
    base["assessment"] = execution_assessment(
        profile=profile,
        spread_bps=as_float(summary.get("spread_bps")),
        slippage_bps=slippage,
        fee_bps_per_side=fee_bps_per_side,
        order_type=order_type,
        size_usd=size_usd,
        exchange=exchange,
        entry=entry if entry is not None else as_float(summary.get("fut_price")),
        target=target,
        stop=stop,
        funding_bps=funding_bps,
    )
    base["profiles"] = EXECUTION_PROFILES
    return base


def _slippage_para(
    base: dict[str, Any], size_usd: float | None, exchange: str | None
) -> float | None:
    """Slippage publicado para ESE tamano y venue, o None si no se puede identificar."""
    if size_usd is None:
        return None
    candidatos = [
        v for v in base.get("venues", []) if v.get("status") == "VALID" and (exchange in (None, v.get("exchange")))
    ]
    valores = [
        fila.get("slippage_bps")
        for venue in candidatos
        for fila in (venue.get("buy") or [])
        if fila.get("size_usd") == size_usd and fila.get("slippage_bps") is not None
    ]
    return min(valores) if valores else None


def ventana_pedida(
    desde: str | None, hasta: str | None, *, obligatoria: bool = False
) -> tuple[datetime | None, datetime | None]:
    """Traduce `desde`/`hasta` a dos instantes, o revienta con 422 diciendo por que.

    UN SOLO SITIO para las cuatro rutas que aceptan ventana, porque cuatro copias de una
    validacion son cuatro criterios distintos en cuanto alguien toque uno.

    `hasta` ausente = FIN ABIERTO, hasta ahora. Es deliberado que se pueda: el panel tiene que
    saber hacer las dos cosas. Lo que no puede pasar es que una respuesta de fin abierto no diga
    QUE instante uso, porque entonces no se puede volver a pedir cerrada ni auditar.

    La casa ya tenia rango en /api/signals/* con los nombres `since`/`until`. Aqui se usan
    `desde`/`hasta` porque asi se pidio; los dos vocabularios conviven y conviene unificarlos.
    """
    if desde is None and hasta is None:
        if obligatoria:
            raise HTTPException(status_code=422, detail="hace falta «desde»")
        return None, None
    if desde is None:
        raise HTTPException(status_code=422, detail="«hasta» sin «desde» no acota nada")
    try:
        a = datetime.fromisoformat(desde)
        b = datetime.fromisoformat(hasta) if hasta else None
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=f"desde/hasta no son ISO-8601: {exc}") from exc
    if a.tzinfo is None or (b is not None and b.tzinfo is None):
        raise HTTPException(status_code=422, detail="desde/hasta necesitan zona horaria explicita")
    if b is not None and b <= a:
        raise HTTPException(status_code=422, detail="hasta tiene que ser posterior a desde")
    return a, b


def declara_ventana(payload: dict[str, Any], a: datetime | None, b: datetime | None) -> None:
    """Echa la ventana que SE USO, no la que se pidio. Con fin abierto son distintas.

    MUTA y devuelve None A PROPOSITO. Devolverla y escribir `return declara_ventana(...)`
    cambia la productora que K31 lee del AST (K31-cubos.py:99-115): pasaria a ser esta
    ayudante compartida en vez de la productora real, y tres rutas distintas apareceerian
    compartiendo origen. Un envoltorio de formato no puede cambiar de quien es el dato.
    """
    if a is None:
        return
    payload["ventana_servida"] = {
        "desde": a.isoformat(),
        "hasta": (b or datetime.now(UTC)).isoformat(),
        "fin_abierto": b is None,
        "auditable": b is not None,
        "nota": (
            "el retroceso «days» NO se aplico: manda la ventana pedida"
            if b is not None
            else "fin abierto: se sirvio hasta el instante de arriba, que es el que hay que "
                 "repetir para volver a obtener esta respuesta"
        ),
    }


@app.get("/api/flow/spot-vs-perp")
async def flow_spot_vs_perp(
    symbol: str,
    interval: str = "4hour",
    days: Annotated[int, Query(ge=1, le=730)] = 90,
    desde: str | None = None,
    hasta: str | None = None,
) -> dict[str, Any]:
    """Spot vs perp del mismo venue con historia real (300 d a 4hour, ~2 anios a daily).

    ACEPTA VENTANA porque acumula flujo: la respuesta depende del periodo, asi que el periodo
    tiene que poder elegirse. Sin `desde` sigue mandando el retroceso `days`.
    """
    selected = validate_symbol(symbol)
    if interval not in {"4hour", "daily"}:
        raise HTTPException(
            status_code=422,
            detail="interval debe ser 4hour o daily: son los que Coinalyze sirve con historia",
        )
    a, b = ventana_pedida(desde, hasta)
    async with app.state.pool.acquire() as conn:
        payload = await spot_perp_flow(conn, selected, interval, days, a, b)
    declara_ventana(payload, a, b)
    return payload


@app.get("/api/scalp/orderbook")
async def scalp_orderbook(symbol: str) -> dict[str, Any]:
    # Las dos consultas y los tres estados viven en ai_context y los comparte con la
    # seccion orderbook de la foto: si se separan, la foto vuelve a servir libro viejo
    # sin declararlo y K13 se pierde para quien beba de ella.
    selected = validate_symbol(symbol)
    async with app.state.pool.acquire() as conn:
        rows = await conn.fetch(ORDERBOOK_FRESCAS_SQL, selected, ORDERBOOK_MAX_AGE_SECONDS)
        as_of = await conn.fetchval(ORDERBOOK_EDAD_SQL, selected)
    return {
        "symbol": selected,
        "rows": records(rows),
        "freshness": orderbook_freshness(as_of, bool(rows)),
    }


@app.get("/api/scalp/absorption")
async def scalp_absorption(symbol: str) -> list[dict[str, Any]]:
    # El SQL vive en scalp_logic desde el 2026-08-26 para que /api/ai/context pueda servir
    # LA MISMA respuesta: api.py importa ai_context, asi que al reves seria un ciclo.
    selected = validate_symbol(symbol)
    async with app.state.pool.acquire() as conn:
        return await scalp_absorption_read(conn, selected)


@app.get("/api/scalp/liquidations")
async def scalp_liquidations(symbol: str) -> dict[str, Any]:
    selected = validate_symbol(symbol)
    async with app.state.pool.acquire() as conn:
        return await scalp_liquidations_read(conn, selected)


@app.get("/api/scalp/alerts")
async def scalp_alerts(symbol: str) -> dict[str, Any]:
    selected = validate_symbol(symbol)
    async with app.state.pool.acquire() as conn:
        as_of = await resolve_matrix_as_of(conn)
        ctx = await scalp_context(conn, selected, as_of)
        impact = await market_impact(conn, selected, as_of)
    summary = compute_scalp_summary(ctx)
    alerts: list[dict[str, Any]] = []
    if summary["state"] != "No Trade":
        alerts.append(
            {
                "priority": "P1",
                "side": "LONG" if summary["long_score"] > summary["short_score"] else "SHORT",
                "message": summary["state"],
                "detail": summary["reason"],
            }
        )
    if "Absorción" in str(summary["absorption"]):
        alerts.append(
            {
                "priority": "P2",
                "side": "LONG" if "ventas" in str(summary["absorption"]) else "SHORT",
                "message": summary["absorption"],
                "detail": "Delta agresivo sin desplazamiento proporcional del precio",
            }
        )
    if summary.get("book_status") in {"missing", "stale"}:
        alerts.append(
            {
                "priority": "P1",
                "side": "NO TRADE",
                "message": "Order book no confiable",
                "detail": f"book_status={summary.get('book_status')} lag={summary.get('book_lag_seconds')}",
            }
        )
    spread_bps = summary.get("spread_bps")
    spread_warn = EXECUTION_PROFILES["intradia"]["spread_warn_bps"]
    if spread_bps is not None and spread_bps > spread_warn:
        alerts.append(
            {
                # Aviso por perfil, no veto universal: 5 bps arruinan un scalp de 20 bps y no
                # significan nada en un swing de 400. El veredicto lo da el coste/objetivo.
                "priority": "P2",
                "side": "AVISO",
                "message": f"Spread ancho para intradía (> {spread_warn:g} bps)",
                "detail": f"Spread {spread_bps:.2f} bps · umbral de aviso, no operativo",
            }
        )
    # El basis dejo de publicarse como numero cuando las patas se desfasan (P0); si nadie lo
    # avisa, el operador solo ve un hueco y no sabe por que.
    if summary.get("basis_status") in {"STALE", "UNAVAILABLE"}:
        detail = (summary.get("basis_detail") or {}).get("reason") or ""
        alerts.append(
            {
                "priority": "P2",
                "side": "NO TRADE",
                "message": f"Basis no utilizable ({summary['basis_status']})",
                "detail": detail,
            }
        )
    alerts.extend(statistical_alerts(summary, impact))
    return {"symbol": selected, "alerts": alerts}


def statistical_alerts(summary: dict[str, Any], impact: dict[str, Any]) -> list[dict[str, Any]]:
    """Avisos que solo tienen sentido contra la distribucion historica, no contra un umbral.

    Una alerta por valor absoluto ("delta > X USD") se dispara sola en un activo liquido y no
    salta nunca en uno fino. Estas comparan cada lectura con SU propia distribucion medida, y
    por eso callan si no hay baseline en vez de inventar un umbral.
    """
    out: list[dict[str, Any]] = []
    absorption = summary.get("absorption_context") or {}
    if absorption.get("band") in {"alto", "extremo"}:
        out.append(
            {
                "priority": "P2",
                "side": "OBSERVAR",
                "message": f"Flujo agresivo {absorption['band']} en 3m",
                "detail": (
                    f"|delta|/volumen={summary.get('absorption_delta_ratio')} "
                    f"(z robusto {absorption.get('robust_z')}, n={absorption.get('sample_count')})"
                ),
            }
        )
    for window in impact.get("windows", []):
        band = (window.get("context") or {}).get("band")
        # Solo los extremos de liquidez: 'alto' aparece por definicion el 5-10% del tiempo.
        if band != "extremo" or not window.get("coverage_complete"):
            continue
        out.append(
            {
                "priority": "P2",
                "side": "OBSERVAR",
                "message": f"Impacto de mercado extremo en {window['window']}",
                "detail": (
                    f"{window['impact_bps_per_musd']} bps por millon "
                    f"(z robusto {(window.get('context') or {}).get('robust_z')}): "
                    f"{window.get('reading')}"
                ),
            }
        )
    return out


@app.get("/api/funding-context")
async def funding_context_endpoint(symbol: str) -> dict[str, Any]:
    selected = validate_symbol(symbol)
    async with app.state.pool.acquire() as conn:
        return await funding_context(conn, selected)


@app.get("/api/liquidation-map")
async def liquidation_map_endpoint(symbol: str) -> dict[str, Any]:
    selected = validate_symbol(symbol)
    async with app.state.pool.acquire() as conn:
        return await liquidation_map(conn, selected)


@app.get("/api/volume-profile")
async def volume_profile_endpoint(symbol: str) -> dict[str, Any]:
    selected = validate_symbol(symbol)
    async with app.state.pool.acquire() as conn:
        return await volume_profile(conn, selected)


@app.get("/api/delta-profile")
async def delta_profile_endpoint(
    symbol: str,
    interval: str = "4hour",
    days: Annotated[int, Query(ge=1, le=400)] = 90,
    price: Annotated[float | None, Query(gt=0)] = None,
    desde: str | None = None,
    hasta: str | None = None,
) -> dict[str, Any]:
    """Volumen y delta por nivel de precio sobre la ventana pedida.

    Distinto de /api/volume-profile, que es la sesion UTC en curso sin separar compra de venta.

    ACEPTA VENTANA: el docstring ya decia «sobre la ventana pedida», pero la ventana solo podia
    terminar en `now()`, o sea que no se pedia: se heredaba.
    """
    selected = validate_symbol(symbol)
    if interval not in DELTA_PROFILE_INTERVALS:
        raise HTTPException(
            status_code=422,
            detail=f"interval must be one of {sorted(DELTA_PROFILE_INTERVALS)}",
        )
    a, b = ventana_pedida(desde, hasta)
    async with app.state.pool.acquire() as conn:
        payload = await delta_profile(conn, selected, interval, days, price, a, b)
    declara_ventana(payload, a, b)
    return payload


@app.get("/api/price-barriers")
async def price_barriers_endpoint(symbol: str) -> dict[str, Any]:
    selected = validate_symbol(symbol)
    async with app.state.pool.acquire() as conn:
        return await price_barriers(conn, selected)


def sella_respuesta(payload: dict[str, Any]) -> dict[str, Any]:
    """El instante en que se CONTESTO. Es lo unico que promete la familia DEMANDA de K43.

    NO ES LA VENTANA, y la confusion es facil y cara. `/api/range/validate` trae ademas `from`
    y `to` -las fechas del tramo que valido- y `/api/zone/analysis` trae su ventana declarada:
    esas dicen DE QUE habla la respuesta, y `as_of` dice CUANDO se contesto. Medido el
    2026-09-10, el `to` de range/validate era 2026-09-09 -la ultima sesion CERRADA-, asi que
    tomarlo por el instante de la respuesta habria publicado un sello con un dia de atraso.

    El nombre no es nuevo: `as_of` es el que ya usan las demas DEMANDA de la casa y el primero
    que K43 busca.
    """
    payload["as_of"] = _utc_iso(datetime.now(UTC))
    return payload


@app.get("/api/zone/analysis")
async def zone_analysis_endpoint(
    symbol: str,
    low: Annotated[float, Query(gt=0)],
    high: Annotated[float, Query(gt=0)],
    days: Annotated[int, Query(ge=7, le=365)] = 365,
    desde: str | None = None,
    hasta: str | None = None,
) -> dict[str, Any]:
    """Caracter de una zona de precio: acumulacion, distribucion o rotacion sin caracter.

    ACEPTA VENTANA, y es la que mas falta hacia: ya nombraba acumulacion y distribucion, pero
    solo sabia mirar hacia atras desde ahora, asi que no se le podia preguntar por UN tramo.
    """
    selected = validate_symbol(symbol)
    if low >= high:
        raise HTTPException(status_code=422, detail="low must be below high")
    if high / low > 3:
        raise HTTPException(status_code=422, detail="zone spans more than 3x; narrow it")
    a, b = ventana_pedida(desde, hasta)
    async with app.state.pool.acquire() as conn:
        payload = await zone_analysis(conn, selected, low, high, days, a, b)
    declara_ventana(payload, a, b)
    return sella_respuesta(payload)


@app.get("/api/range/validate")
async def range_validate_endpoint(
    symbol: str,
    low: Annotated[float, Query(gt=0)],
    high: Annotated[float, Query(gt=0)],
    days: Annotated[int, Query(ge=40, le=730)] = 180,
    end_days_ago: Annotated[int, Query(ge=0, le=690)] = 0,
    start_date: date | None = None,
    end_date: date | None = None,
) -> dict[str, Any]:
    """Valida si un tramo es realmente un rango, con cinco tests de umbral explicito.

    El tramo se acota por fechas (start_date/end_date) o por ventana movil (days).
    """
    selected = validate_symbol(symbol)
    if low >= high:
        raise HTTPException(status_code=422, detail="low must be below high")
    if high / low > 3:
        raise HTTPException(status_code=422, detail="range spans more than 3x; narrow it")
    if (start_date is None) != (end_date is None):
        raise HTTPException(status_code=422, detail="start_date and end_date must come together")
    if start_date is not None and end_date is not None:
        if start_date >= end_date:
            raise HTTPException(status_code=422, detail="start_date must be before end_date")
        if (end_date - start_date).days > 730:
            raise HTTPException(status_code=422, detail="span exceeds the 730 days of history")
    elif days + end_days_ago > 730:
        raise HTTPException(status_code=422, detail="days + end_days_ago exceeds daily history")
    async with app.state.pool.acquire() as conn:
        return sella_respuesta(await range_validate(
            conn, selected, low, high, days, end_days_ago, start_date, end_date
        ))


@app.get("/api/level/breakout")
async def level_breakout_endpoint(
    symbol: str,
    level: Annotated[float, Query(gt=0)],
    direction: str = "up",
) -> dict[str, Any]:
    """Tasa base historica de ruptura de un nivel, con n e intervalo de confianza."""
    selected = validate_symbol(symbol)
    if direction not in {"up", "down"}:
        raise HTTPException(status_code=422, detail="direction must be 'up' or 'down'")
    async with app.state.pool.acquire() as conn:
        return sella_respuesta(
            await level_breakout(conn, selected, level, direction == "up")
        )


@app.get("/api/wyckoff")
async def wyckoff_endpoint(symbol: str) -> dict[str, Any]:
    """Detecta el rango reciente y explica su sesgo Wyckoff sin entrada manual."""
    selected = validate_symbol(symbol)
    async with app.state.pool.acquire() as conn:
        return await wyckoff_context(conn, selected)


@app.get("/api/context-metadata")
async def context_metadata_endpoint(symbol: str) -> dict[str, Any]:
    selected = validate_symbol(symbol)
    async with app.state.pool.acquire() as conn:
        return await context_metadata(conn, selected)


@app.get("/api/rango/estructura")
async def rango_estructura(
    request: Request,
    symbol: str,
    desde: str,
    hasta: str | None = None,
) -> dict[str, Any]:
    """Que estructura estaba ocurriendo ENTRE DOS INSTANTES, con su ventana de control.

    Es la unica ruta estructural que acepta un RANGO. Las once que habia toman `symbol` a secas o
    un RETROCESO (`days`, `limit`), que es «hacia atras desde ahora» y no un rango: no habia donde
    escribir la pregunta.

    `hasta` es opcional. Sin el, la ventana acaba AHORA y la respuesta echa el instante que uso,
    para que se pueda volver a pedir cerrada y dar lo mismo.
    """
    rechaza_parametros_desconocidos(request, ("symbol", "desde", "hasta"))
    selected = validate_symbol(symbol)
    a, b = ventana_pedida(desde, hasta, obligatoria=True)
    assert a is not None  # `obligatoria` lo garantiza; lo dice para el comprobador de tipos
    # `spot_trades_agg` se indexa por el ACTIVO BASE -'BTC'-, no por el simbolo del perpetuo.
    # `WS_SYMBOL_MAP` es el mapa que la casa ya tiene para eso (app/config.py:122).
    base = WS_SYMBOL_MAP.get(selected, selected.split("USDT")[0])
    async with app.state.pool.acquire() as conn:
        return await estructura_de_rango(conn, selected, base, a, b)


@app.get("/api/reference-levels")
async def reference_levels_endpoint(symbol: str) -> dict[str, Any]:
    selected = validate_symbol(symbol)
    async with app.state.pool.acquire() as conn:
        return await reference_levels(conn, selected)


@app.get("/api/cross-asset")
async def cross_asset_endpoint(symbol: str) -> dict[str, Any]:
    selected = validate_symbol(symbol)
    async with app.state.pool.acquire() as conn:
        return await cross_asset(conn, selected)


@app.get("/api/oi-context")
async def oi_context_endpoint(symbol: str) -> dict[str, Any]:
    selected = validate_symbol(symbol)
    async with app.state.pool.acquire() as conn:
        return await oi_context(conn, selected)


@app.get("/api/volatility")
async def volatility_endpoint(symbol: str) -> dict[str, Any]:
    selected = validate_symbol(symbol)
    async with app.state.pool.acquire() as conn:
        return await volatility_context(conn, selected)


@app.get("/api/swing-score")
async def swing_score_endpoint(symbol: str) -> dict[str, Any]:
    selected = validate_symbol(symbol)
    async with app.state.pool.acquire() as conn:
        return await swing_score(conn, selected)


@app.get("/api/trend-matrix")
async def trend_matrix_endpoint(symbol: str) -> dict[str, Any]:
    selected = validate_symbol(symbol)
    async with app.state.pool.acquire() as conn:
        return await trend_matrix(conn, selected)


@app.get("/api/passive-flow")
async def passive_flow_endpoint(symbol: str) -> dict[str, Any]:
    selected = validate_symbol(symbol)
    async with app.state.pool.acquire() as conn:
        return await passive_flow(conn, selected)


@app.get("/api/cvd-matrix")
async def cvd_matrix_endpoint(symbol: str) -> dict[str, Any]:
    selected = validate_symbol(symbol)
    async with app.state.pool.acquire() as conn:
        as_of = await resolve_matrix_as_of(conn)
        return await cvd_matrix(conn, selected, as_of)


@app.get("/api/structure-detail")
async def structure_detail_endpoint(symbol: str) -> dict[str, Any]:
    selected = validate_symbol(symbol)
    async with app.state.pool.acquire() as conn:
        return await structure_detail(conn, selected)


@app.get("/api/macro-context")
async def macro_context_endpoint(symbol: str) -> dict[str, Any]:
    selected = validate_symbol(symbol)
    async with app.state.pool.acquire() as conn:
        return await macro_context(conn, selected)


@app.get("/api/external-macro")
async def external_macro_endpoint(symbol: str) -> dict[str, Any]:
    selected = validate_symbol(symbol)
    async with app.state.pool.acquire() as conn:
        external = await external_macro_context(
            conn, etf_configured=bool(SETTINGS.COINGLASS_API_KEY)
        )
        return align_with_internal(external, await swing_score(conn, selected))


@app.get("/api/divergences")
async def divergences_endpoint(symbol: str) -> dict[str, Any]:
    selected = validate_symbol(symbol)
    async with app.state.pool.acquire() as conn:
        return await divergence_scan(conn, selected)


@app.get("/api/market-memory")
async def market_memory_endpoint(symbol: str) -> dict[str, Any]:
    selected = validate_symbol(symbol)
    async with app.state.pool.acquire() as conn:
        return await market_memory(conn, selected)


@app.get("/api/verdicts")
async def verdicts(
    symbol: str,
    limit: Annotated[int, Query(ge=1, le=730)] = 90,
    logic_version: Annotated[str, Query(min_length=1, max_length=80)] = (
        DAILY_VERDICT_LOGIC_VERSION
    ),
) -> dict[str, Any]:
    """First immutable observed verdict snapshot for each captured session.

    The snapshot is evidence of what the system emitted and when it became knowable; it is
    not represented as an exact reconstruction of the session-close state.
    """
    selected = validate_symbol(symbol)
    async with app.state.pool.acquire() as conn:
        rows = await conn.fetch(
            """
            WITH v AS (
              SELECT * FROM daily_verdict_snapshot
              WHERE symbol=$1 AND logic_version=$2
              ORDER BY session_date DESC LIMIT $3
            )
            SELECT v.session_date,v.swing_bias,v.swing_score,v.swing_conviction,
                   v.long_share_pct,v.regime_score,v.regime_label,
                   v.setup_id,v.setup_name,v.setup_state,v.setup_confidence,
                   v.daily_streak,
                   v.session_price_close,v.session_price_close AS price_close,
                   v.observed_at,v.session_end_at,v.snapshot_version,v.logic_version,
                   v.reference_price,v.reference_price_at,v.metrics_snapshot_ts,
                   v.session_coverage_version,v.regime_logic_version,
                   d7.return_pct AS fwd_return_7s_pct,
                   d14.return_pct AS fwd_return_14s_pct
            FROM v
            LEFT JOIN daily_verdict_outcome d7
              ON d7.snapshot_id=v.snapshot_id
             AND d7.outcome_version=$4
             AND d7.horizon_sessions=7
            LEFT JOIN daily_verdict_outcome d14
              ON d14.snapshot_id=v.snapshot_id
             AND d14.outcome_version=$4
             AND d14.horizon_sessions=14
            ORDER BY v.session_date DESC
            """,
            selected,
            logic_version,
            limit,
            DAILY_VERDICT_OUTCOME_VERSION,
        )
    filas = records(rows)
    # K43 · es una SERIE y su ventana es su coverage. Declaraba las filas y una nota en prosa,
    # o sea QUE se sirvio pero no cuanto falta: medido el 2026-08-26, entre la primera y la
    # ultima sesion servidas hay 13 fechas y solo 12 filas, y no habia forma de verlo desde la
    # respuesta. La ventana son las sesiones SERVIDAS -de la primera a la ultima- y no las
    # `limit` pedidas: pedir 90 cuando el ledger tiene 12 no es un hueco, es un ledger corto, y
    # medirlo contra lo pedido daria incompletos falsos (el mismo motivo de api.py:1990).
    # Los bordes salen de session_bounds y no de medianoche UTC: la sesion va de 09:30 a 09:30
    # de Nueva York, asi que una ventana de dias UTC describiria otra cosa.
    # AVISO A QUIEN AUDITE ESTA CIFRA: por dia NATURAL sale lo contrario. Medido el
    # 2026-08-26, la unica sesion ausente de las 13 es la etiquetada 2026-08-15, que va de
    # 08-14 13:30Z a 08-15 13:30Z y contiene el hueco de ohlcv_1min de 08-14 16:47 a 18:13:
    # tiene 1354 velas de 1440, mientras las cuatro sesiones vecinas tienen 1440 de 1440 y
    # las cuatro SI tienen veredicto. Correspondencia 1 a 1: la unica sesion con velas
    # ausentes es la unica sin veredicto, o sea hueco de DATO y no de calculo, y el motor
    # hizo bien en no publicarla. Agrupando por dia natural el 08-15 tiene sus 1440 velas y
    # se concluye justo lo contrario. El borde esta a las 13:30Z. Y los esperados se
    # cuentan por FECHA de sesion, no dividiendo la ventana entre 24 h, porque con el cambio de
    # horario una sesion no siempre dura 24 h y la division truncaria una sesion entera.
    cobertura = None
    ventanas = [v for v in (_session_window(fila) for fila in filas) if v]
    if ventanas:
        ini, fin = min(v[0] for v in ventanas), max(v[1] for v in ventanas)
        fechas = {str(fila.get("session_date"))[:10] for fila in filas}
        esperadas = (date.fromisoformat(max(fechas)) - date.fromisoformat(min(fechas))).days + 1
        cobertura = coverage_entry(
            ini, fin, sources=(("daily_verdict_snapshot", esperadas, len(fechas)),)
        )
    return {
        "symbol": selected,
        "logic_version": logic_version,
        "rows": filas,
        "coverage": {"served_window": cobertura},
        "note": (
            "snapshot = primera emision inmutable capturada para la sesion; observed_at = "
            "momento en que fue conocible; reference_price_at = anchor de fwd_return_*_pct. "
            "Los retornos usan exclusivamente daily_verdict_outcome inmutable en la fecha "
            "calendario exacta +7/+14; un target no medido deja el retorno null."
        ),
    }


@app.get("/api/structure")
async def structure(symbol: str) -> dict[str, Any]:
    selected = validate_symbol(symbol)
    async with app.state.pool.acquire() as conn:
        return await market_structure(conn, selected)


@app.get("/api/daily")
async def daily(
    symbol: str,
    days: Annotated[int, Query(ge=2, le=730)] = 60,
    through_session_date: date | None = None,
    as_of: Annotated[date | None, Query(deprecated=True)] = None,
) -> dict[str, Any]:
    if as_of is not None:
        raise HTTPException(
            status_code=400,
            detail=(
                "PIT replay is not supported by /api/daily; use "
                "through_session_date to limit the current mutable projection"
            ),
        )
    selected = validate_symbol(symbol)
    async with app.state.pool.acquire() as conn:
        result = await daily_data(conn, selected, days, through_session_date)
        # La sesion NO es un dia UTC: va de 09:30 a 09:30 de Nueva York
        # (app/metrics.py:31 session_bounds), y por los cambios de horario ni siquiera
        # dura siempre 24 h. Por eso la ventana se pide FILA A FILA en vez de derivarla
        # de un tamano fijo: con medianoche UTC se enmascararia el dia equivocado, que
        # es peor que no enmascarar -pondria a null un dia sano y dejaria intacto el
        # roto-.
        # Solo se anulan las claves que dependen del ohlcv de FUTUROS. Las de spot
        # (cvd_spot_usd, cumulative_spot, inst_delta_usd) y las de otros feeds (oi_*,
        # fr_avg, *_liq_usd) tienen su propia identidad de hueco y no las invalida esto.
        await mask_gapped_series_rows(
            conn,
            result["rows"],
            bucket=timedelta(days=1),  # inerte: manda row_window
            feed="ohlcv_1min",
            exchanges=("binance",),
            market="perpetual",
            symbol=selected,
            value_keys=(
                "price_open", "price_high", "price_low", "price_close",
                "price_chg_pct", "price_response", "volume_usd",
                "cvd_fut_usd", "cvd_fut_2v_usd",
                "cvd_diff_usd", "cvd_diff_2v_usd", "cvd_diff_percentile",
            ),
            cumulative_keys=("cumulative_diff",),
            row_window=_session_window,
        )
        # El hueco declarado, sobre la union de las sesiones servidas. Aqui NO se anade
        # coverage por bucket: la fila de /api/daily ya trae futures_ohlcv_minutes contra
        # session_expected_minutes, que es su propia cuenta de cobertura y esta medida
        # sobre la sesion de verdad. Inventar un "expected de sesiones" a partir de days
        # daria falsos incompletos cada vez que el historico es mas corto que lo pedido.
        ventanas = [v for v in (_session_window(row) for row in result["rows"]) if v]
        inicio = min((v[0] for v in ventanas), default=None)
        fin = max((v[1] for v in ventanas), default=None)
        declarados = (
            await declared_gap_windows(
                conn,
                feed="ohlcv_1min",
                exchanges=("binance",),
                market="perpetual",
                symbol=selected,
                start=inicio,
                end=fin,
            )
            if inicio and fin
            else []
        )
        result["data_gaps"] = {
            "feed": "ohlcv_1min",
            "exchanges": ["binance"],
            "market": "perpetual",
            "symbol": selected,
            "window_start": inicio.astimezone(UTC).isoformat() if inicio else None,
            "window_end": fin.astimezone(UTC).isoformat() if fin else None,
            "status": (
                GAP_STATUS_NO_DATA
                if not ventanas
                else GAP_STATUS_DECLARED
                if declarados
                else GAP_STATUS_CLEAN
            ),
            "declared": declarados,
            "undeclared_buckets": None,
        }
    return result


@app.get("/api/setup")
async def setup(symbol: str) -> dict[str, Any]:
    selected = validate_symbol(symbol)
    async with app.state.pool.acquire() as conn:
        snap = await latest_snapshot(conn, selected)
        if snap is None:
            raise HTTPException(status_code=404, detail="No data")
        daily_result = await daily_data(conn, selected, 60)
    return {
        "symbol": selected,
        "snapshot_ts": snap["ts"],
        **evaluate_setups(snap, daily_result["rows"]),
    }


@app.get("/api/scalp/signals")
async def scalp_signals(
    symbol: str,
    limit: Annotated[int, Query(ge=1, le=1000)] = 200,
) -> dict[str, Any]:
    selected = validate_symbol(symbol)
    async with app.state.pool.acquire() as conn:
        rows = await conn.fetch(
            """
            SELECT ts,symbol,long_score,short_score,state,confidence,reason,
                   fut_delta_1m,fut_delta_3m,spot_delta_3m,diff_3m,
                   spot_fut_divergence_norm,book_status,book_lag_seconds,
                   basis_bps,absorption
            FROM scalp_signal_snapshot
            WHERE symbol=$1
            ORDER BY ts DESC LIMIT $2
            """,
            selected,
            limit + 1,
        )
    # SE PIDE UNA FILA DE MAS, igual que en el ledger: es la unica forma de saber si el LIMIT
    # corto sin volver a contar. Antes esta ruta devolvia 200 filas y callaba si habia 20 000
    # detras; quien la pintara no podia distinguir "esto es todo" de "esto es lo que cupo".
    truncated = len(rows) > limit
    filas = records(rows[:limit])
    # ESTA RUTA NO TIENE PARAMETRO DE TIEMPO -ni since ni until- y por eso NO le aplica el tope
    # de 24 h de LEDGER_MAX_WINDOW: su unico limite es de FILAS. La ventana que se publica aqui
    # no es una ventana PEDIDA sino la SERVIDA: el ts de la fila mas vieja y el de la mas nueva
    # de las que se devuelven. Con ORDER BY ts DESC, la primera es la mas nueva.
    return {
        "symbol": selected,
        "limit": limit,
        "count": len(filas),
        "truncated": truncated,
        "servida_desde": _utc_iso(filas[-1]["ts"]) if filas else None,
        "servida_hasta": _utc_iso(filas[0]["ts"]) if filas else None,
        "ventana_maxima_h": None,
        "as_of": _utc_iso(datetime.now(UTC)),
        "rows": filas,
    }


def _utc_iso(value: datetime | None) -> str | None:
    """El ledger no filtra la zona horaria del servidor: siempre UTC y siempre con Z."""
    if value is None:
        return None
    return value.astimezone(UTC).isoformat().replace("+00:00", "Z")


LEDGER_MAX_WINDOW = timedelta(hours=24)
# Y `as_of` ES EL INSTANTE EN QUE SE CONSTRUYO LA RESPUESTA. Lo pide K43 a la familia
# DEMANDA -las cinco dejan elegir al llamante que pedir, asi que la foto de ambiente no
# puede saber de antemano que le van a preguntar y cada respuesta tiene que fecharse a si
# misma-. No es lo mismo que `since`/`until`, que dicen QUE VENTANA se sirvio: `as_of`
# dice CUANDO se sirvio. Una respuesta cacheada con la ventana correcta y el as_of viejo
# se distingue; sin as_of, no.
# EL TOPE SE PUBLICA como `ventana_maxima_h` en el sobre de ledger, execution, replay y
# visibility. Sin el, quien las pinta no puede distinguir dos cosas que no se parecen:
# pedir 48 h NO devuelve 24 h recortadas en silencio, devuelve 422 y CERO filas. Un panel
# que no lo sepa ensenia un hueco donde hay un rechazo. `truncated` cubre el otro corte,
# el de FILAS; este cubre el de TIEMPO. /api/scalp/signals no lo tiene -no acepta ventana-
# y por eso publica null: el null dice "no aplica", no "no lo se".

# Las columnas del ledger se nombran una a una a proposito. Un SELECT * ata la
# respuesta publica a lo que schema.sql tenga ese dia: una columna nueva se filtraria
# sola y una renombrada romperia al cliente sin que nada lo dijera.
LEDGER_COLUMNS = """
    observation_id, observed_at, observed_minute, symbol, signal_family,
    is_periodic, is_transition, logic_version, evidence_version, sampling_version,
    decision_status, direction, actionable, state, confidence, reason,
    reference_price, reference_price_source, reference_price_at,
    long_score, short_score, evidence_coverage_pct, metrics_snapshot_ts,
    regime_score, regime_label, regime_logic_version
"""
# EL TIPO DE TRANSICION · vocabulario CERRADO, y va DENTRO de la respuesta a proposito.
#
# `is_transition` es un booleano, y bajo ese unico bit conviven poblaciones que miden cosas
# distintas. Medido en 140 sobre las 270 342 filas de signal_observation del arco
# 2026-08-10T15:20:16Z..2026-09-11T04:30:32Z (3 simbolos):
#
#     direction_flip        2 170   long<->short
#     opinion_taken        80 801   neutral -> long/short
#     opinion_dropped      80 801   long/short -> neutral
#     availability_change  17 030   la direccion cambia y uno de los dos lados es 'unavailable'
#     same_direction        6 504   la direccion NO cambia; cambia `state`
#     not_a_transition     83 036   is_transition = false
#                         -------
#                         270 342   = el total de la tabla. Cubos disjuntos y exhaustivos.
#
# LA VENTAJA DIRECCIONAL, Y SOLO PARA LOS DOS CUBOS QUE ALGUIEN MIDIO. Es la tabla de gradacion
# de COLA.md 110 §3, h=1 min, ventaja sobre una moneda lanzada sobre las MISMAS filas. Cada
# cifra de aqui abajo senala la fila de la que sale, y la poblacion de esa fila ES este cubo:
#
#     direction_flip   +9.28 pp   COLA 110 §3 fila A «giro REAL long<->short», n=2 160
#     opinion_taken    +4.24 pp   COLA 110 §3 fila B «toma opinion», n=80 592
#
# Y LO QUE NO SE PUEDE ESCRIBIR, que es lo que importa:
#   · `opinion_dropped` NO TIENE CIFRA PROPIA. COLA 110 lo cuenta en su §2 -«abandona op.
#     long/short -> neutral, 80 695»- pero esa tabla NO trae columna de ventaja, y la de §3 no
#     tiene fila para el. Lo unico que el bloque le atribuye es el RANGO de la oscilacion
#     ENTERA -«oscilacion neutral 161 388 casos, ventaja +0.94..+4.24 pp»-, cuya poblacion es
#     `opinion_taken` + `opinion_dropped` juntos, no este cubo solo. Asi que es un RANGO
#     COMPARTIDO y no un punto: ponerle +4.24 seria atribuirle la medida de su hermano.
#   · `availability_change`, `same_direction` y `not_a_transition` no tienen ninguna cifra en
#     COLA 110, y por eso aqui tampoco. La fila C de §3 -«otra transicion», n=9 564- no declara
#     que poblacion es, y 9 564 no coincide con ninguno de estos cubos: no se le atribuye.
#     `same_direction` ademas es el cubo que el propio bloque 110 declara NO haber medido
#     («LO QUE NO MIDE ESTE BLOQUE», punto 3: el `state`).
#
# ESTO ES INFORMACION DE CONTEXTO, NO UNA SENAL DE ENTRADA, y esta MEDIDO que no paga: el mejor
# subconjunto -direction_flip- da +1.71 bps brutos en su mejor horizonte contra 4.013 bps de
# comision maker de Bybit sin VIP; la comision de equilibrio serian 0.855 bps por lado. Le falta
# un factor 2.3 contra el maker y 6.4 contra el taker (COLA.md 110). Por eso ningun nombre de
# aqui dice «entrada», «oportunidad» ni «senal»: dicen QUE cambio de casilla la clasificacion.
#
# NO SE RECALCULA NADA. El tipo sale de `direction` y de la `direction` de la fila anterior del
# MISMO simbolo, las dos ya guardadas. `is_transition` y `decision_fingerprint` no se tocan:
# redefinir la transicion partiria la serie historica en dos.
# LAS DESCRIPCIONES TIENEN QUE SER EXCLUYENTES ENTRE SI, y la primera version no lo era: dos
# pares de descripciones se cumplian a la vez y lo unico que desempataba era el ORDEN de los
# `WHEN` del CASE, que el consumidor no ve. Un vocabulario cuyo desempate esta escondido no es
# cerrado: es ambiguo. Los dos solapes, medidos sobre las 270 697 filas del arco
# 2026-08-10T15:20:16Z..2026-09-11T05:24:00Z:
#
#   VIVO, 13 filas · `unavailable -> unavailable` con is_transition. La direccion no cambia Y
#     uno de los dos lados es unavailable, asi que cumplia las dos descripciones. Se afina
#     `availability_change` exigiendo que la direccion CAMBIE. Son 13 de 15 pares posibles: se
#     enumeraron los 15 y es el UNICO que se solapaba.
#   LATENTE, 3 filas · la primerisima observacion de cada simbolo no tiene anterior Y no es
#     transicion, asi que cumplia `not_a_transition` y `no_predecessor` a la vez. Las 3 tienen
#     is_transition=false, o sea que hoy ninguna llega a la rama de `no_predecessor`: la
#     ambiguedad esta en el TEXTO y no en el reparto. Se declara igual, y se afina exigiendo
#     que haya transicion que clasificar.
#
# Con estas tres frases, quien lea el vocabulario puede predecir el cubo de cualquier fila sin
# leer el SQL. El CASE no se toca: lo que estaba mal era lo que se publicaba, no el reparto.
TIPOS_DE_TRANSICION = {
    "direction_flip": "la direccion paso de long a short o al reves",
    "opinion_taken": "la direccion paso de neutral a long o short",
    "opinion_dropped": "la direccion paso de long o short a neutral",
    "availability_change": "la direccion CAMBIO y uno de los dos lados es unavailable",
    "same_direction": "hubo transicion y la direccion NO cambio -incluido unavailable a "
                      "unavailable-: lo que cambio es el state",
    "not_a_transition": "is_transition es false: no hay salto de casilla que clasificar",
    "no_predecessor": "hubo transicion y no hay observacion anterior de este simbolo, asi que "
                      "no se puede determinar de que tipo fue. Se declara en vez de adivinarse",
}
TIPOS_NOTA = (
    "Informacion de CONTEXTO, no una senal de entrada: medido que el mejor de estos tipos "
    "no cubre la comision minorista (COLA.md 110). El tipo de una observacion es el MISMO se "
    "pida la ventana que se pida: se deriva de la fila anterior de la tabla, no de la anterior "
    "de la respuesta."
)

LEDGER_TIMESTAMPS = (
    "observed_at",
    "observed_minute",
    "reference_price_at",
    "metrics_snapshot_ts",
)


def rechaza_parametros_desconocidos(request: Request, conocidos: tuple[str, ...]) -> None:
    """Un filtro que nadie reconoce no puede parecer un filtro que se honra.

    FastAPI ignora en silencio lo que no declara, asi que ?hour=15 se cae por el desague
    y la ruta devuelve OTRA ventana sin decir nada. Lo unico que salvaba al llamante era
    leerse el since/until que la respuesta declara. Aqui se le dice.
    """
    sobran = sorted(set(request.query_params) - set(conocidos))
    if sobran:
        raise HTTPException(
            status_code=422,
            detail=f"parametros no reconocidos: {', '.join(sobran)}. Admitidos: {', '.join(conocidos)}",
        )


@app.get("/api/signals/ledger")
async def signals_ledger(
    request: Request,
    symbol: str,
    since: str | None = None,
    until: str | None = None,
    limit: Annotated[int, Query(ge=1, le=5000)] = 1000,
) -> dict[str, Any]:
    """signal_observation, el ledger de senales, servido tal cual se escribio.

    Una observacion es una fila y se devuelven todas las de la ventana. Lo que la base
    guarda como NULL se sirve como null: la clave no se borra nunca, porque "no lo se"
    y "esta metrica no existe" no pueden ser la misma respuesta.
    """
    rechaza_parametros_desconocidos(request, ("symbol", "since", "until", "limit"))
    selected = validate_symbol(symbol)
    try:
        end = datetime.fromisoformat(until) if until else datetime.now(UTC)
        start = (
            datetime.fromisoformat(since) if since else end - timedelta(hours=1)
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=f"since/until no son ISO-8601: {exc}") from exc
    if start.tzinfo is None or end.tzinfo is None:
        raise HTTPException(status_code=422, detail="since/until necesitan zona horaria explicita")
    if end <= start:
        raise HTTPException(status_code=422, detail="until tiene que ser posterior a since")
    if end - start > LEDGER_MAX_WINDOW:
        raise HTTPException(
            status_code=422,
            detail=f"la ventana maxima es {int(LEDGER_MAX_WINDOW.total_seconds() // 3600)} h",
        )

    async with app.state.pool.acquire() as conn:
        # EL LAG CORRE FUERA DE LA VENTANA PEDIDA, y esa es toda la gracia. Si se calculara
        # sobre las filas de la respuesta, la PRIMERA de cada respuesta no tendria anterior y su
        # tipo dependeria de la ventana: la misma observacion saldria `no_predecessor` pedida de
        # una forma y `direction_flip` pedida de otra. Y no seria una rareza: le pasaria a la
        # primera fila de CADA peticion.
        #
        # No hace falta recorrer el historico entero del simbolo: basta con arrastrar UNA fila
        # anterior al inicio de la ventana. Medido en 140 el 2026-09-11 sobre una ventana de 1 h
        # (161 filas): recorrer la particion entera cuesta 19 182 y hace Parallel Seq Scan de
        # 97 470 filas; arrastrar la anterior cuesta 1 713 y usa indice sobre 162. Y las dos dan
        # el MISMO tipo en las 161 filas, 0 discrepancias -por eso se elige la barata-.
        #
        # El `max(observed_at) < $2` coge el instante de la predecesora, y el `>=` incluye todas
        # las filas de ese instante: si hubiera empate, la de verdad esta entre ellas y el orden
        # por (observed_at, observation_id) la elige. `COALESCE` a $2 para la primerisima
        # observacion del simbolo, que no tiene anterior y sale `no_predecessor`.
        rows = await conn.fetch(
            f"""
            WITH base AS (
              SELECT {LEDGER_COLUMNS},
                     LAG(direction) OVER w AS prev_direction
              FROM signal_observation
              WHERE symbol=$1
                AND observed_at >= COALESCE(
                      (SELECT max(observed_at) FROM signal_observation
                        WHERE symbol=$1 AND observed_at < $2), $2)
                AND observed_at < $3
              WINDOW w AS (PARTITION BY symbol ORDER BY observed_at, observation_id)
            )
            SELECT {LEDGER_COLUMNS},
                   CASE
                     WHEN NOT is_transition THEN 'not_a_transition'
                     WHEN prev_direction IS NULL THEN 'no_predecessor'
                     WHEN direction = prev_direction THEN 'same_direction'
                     WHEN direction IN ('long','short')
                          AND prev_direction IN ('long','short') THEN 'direction_flip'
                     WHEN prev_direction = 'neutral'
                          AND direction IN ('long','short') THEN 'opinion_taken'
                     WHEN direction = 'neutral'
                          AND prev_direction IN ('long','short') THEN 'opinion_dropped'
                     ELSE 'availability_change'
                   END AS transition_type
            FROM base
            WHERE observed_at >= $2
            ORDER BY observed_at, observation_id
            LIMIT $4
            """,
            selected,
            start,
            end,
            limit + 1,
        )
    # Se pide una fila de mas: es la unica forma de saber si el LIMIT corto sin
    # volver a contar. Un ledger que corta en silencio miente sobre la ventana.
    truncated = len(rows) > limit
    observations = records(rows[:limit])
    for observation in observations:
        for column in LEDGER_TIMESTAMPS:
            observation[column] = _utc_iso(observation[column])

    return {
        "symbol": selected,
        "since": _utc_iso(start),
        "until": _utc_iso(end),
        "ventana_maxima_h": int(LEDGER_MAX_WINDOW.total_seconds() // 3600),
        "as_of": _utc_iso(datetime.now(UTC)),
        "limit": limit,
        # EL VOCABULARIO VIAJA CON EL DATO. Un tipo que hay que adivinar desde fuera no es un
        # vocabulario cerrado: es una convencion no escrita.
        "transition_types": TIPOS_DE_TRANSICION,
        "transition_types_nota": TIPOS_NOTA,
        "count": len(observations),
        "truncated": truncated,
        "observations": observations,
    }


OUTCOME_COLUMNS = """
    so.outcome_id, so.observation_id, o.symbol, o.direction, o.observed_at,
    so.horizon_minutes, so.window_start, so.window_end, so.due_at,
    so.status, so.outcome_version, so.attempts, so.bars_expected, so.bars_found,
    so.finalized_at, so.final_reason,
    so.entry_reference_price, so.end_price, so.max_high, so.min_low,
    so.market_return_pct, so.up_excursion_pct, so.down_excursion_pct,
    so.directional_return_pct, so.mfe_pct, so.mae_pct, so.created_at
"""
OUTCOME_TIMESTAMPS = (
    "observed_at",
    "window_start",
    "window_end",
    "due_at",
    "finalized_at",
    "created_at",
)
HORIZONS = (1, 3, 5, 15, 30, 60, 120, 240)


@app.get("/api/signals/outcomes")
async def signals_outcomes(
    request: Request,
    symbol: str,
    since: str | None = None,
    until: str | None = None,
    horizon: Annotated[int | None, Query()] = None,
    limit: Annotated[int, Query(ge=1, le=5000)] = 1000,
) -> dict[str, Any]:
    """signal_outcome: que paso a 1, 3, 5, 15, 30, 60, 120 y 240 minutos de cada senal.

    La ventana filtra por window_start, que es lo que define el periodo del resultado, y
    no por observed_at: dos observaciones del mismo minuto tienen ventanas distintas
    segun el horizonte. La direccion viaja en cada fila porque sin ella las cifras
    direccionales -directional_return_pct, mfe_pct, mae_pct- no se pueden ni leer ni
    recalcular. Lo que la base guarda como NULL se sirve como null.
    """
    rechaza_parametros_desconocidos(
        request, ("symbol", "since", "until", "horizon", "limit")
    )
    selected = validate_symbol(symbol)
    if horizon is not None and horizon not in HORIZONS:
        raise HTTPException(
            status_code=422,
            detail=f"horizon tiene que ser uno de {list(HORIZONS)}",
        )
    try:
        end = datetime.fromisoformat(until) if until else datetime.now(UTC)
        start = datetime.fromisoformat(since) if since else end - timedelta(hours=1)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=f"since/until no son ISO-8601: {exc}") from exc
    if start.tzinfo is None or end.tzinfo is None:
        raise HTTPException(status_code=422, detail="since/until necesitan zona horaria explicita")
    if end <= start:
        raise HTTPException(status_code=422, detail="until tiene que ser posterior a since")
    if end - start > LEDGER_MAX_WINDOW:
        raise HTTPException(
            status_code=422,
            detail=f"la ventana maxima es {int(LEDGER_MAX_WINDOW.total_seconds() // 3600)} h",
        )

    async with app.state.pool.acquire() as conn:
        rows = await conn.fetch(
            f"""
            SELECT {OUTCOME_COLUMNS}
            FROM signal_outcome so
            JOIN signal_observation o USING (observation_id)
            WHERE o.symbol=$1 AND so.window_start >= $2 AND so.window_start < $3
              AND ($4::int IS NULL OR so.horizon_minutes = $4)
            ORDER BY so.window_start, so.observation_id, so.horizon_minutes
            LIMIT $5
            """,
            selected,
            start,
            end,
            horizon,
            limit + 1,
        )
    truncated = len(rows) > limit
    outcomes = records(rows[:limit])
    for outcome in outcomes:
        for column in OUTCOME_TIMESTAMPS:
            outcome[column] = _utc_iso(outcome[column])

    return {
        "symbol": selected,
        "since": _utc_iso(start),
        "until": _utc_iso(end),
        "horizon": horizon,
        "limit": limit,
        "count": len(outcomes),
        "truncated": truncated,
        "outcomes": outcomes,
    }


EXECUTION_COLUMNS = """
    s.execution_snapshot_id, s.observation_id, o.symbol, o.direction, o.observed_at,
    s.snapshot_version, s.exchange, s.captured_at, s.book_ts, s.book_age_seconds,
    s.status, s.reason, s.levels_reported, s.bid_levels_valid, s.ask_levels_valid,
    s.best_bid_px, s.best_ask_px, s.mid_px, s.spread_bps,
    s.bid_depth_usd, s.ask_depth_usd, s.source_book_hash, s.cost_curve, s.created_at
"""
EXECUTION_TIMESTAMPS = ("observed_at", "captured_at", "book_ts", "created_at")


@app.get("/api/signals/execution")
async def signals_execution(
    request: Request,
    symbol: str,
    since: str | None = None,
    until: str | None = None,
    exchange: str | None = None,
    limit: Annotated[int, Query(ge=1, le=5000)] = 1000,
) -> dict[str, Any]:
    """signal_execution_snapshot: el coste real de ejecutar cada senal.

    La curva de coste viaja entera. Se sirve tal cual la escribio el productor -es un
    jsonb- porque compactarla o resumirla aqui haria imposible recalcularla desde fuera,
    que es lo unico que demuestra que es correcta. Lo que la base guarda como NULL se
    sirve como null; en particular market_cost_bps_vs_mid es null cuando no hubo
    profundidad para llenar, y esa ausencia es informacion, no un hueco.
    """
    rechaza_parametros_desconocidos(
        request, ("symbol", "since", "until", "exchange", "limit")
    )
    selected = validate_symbol(symbol)
    if exchange is not None and exchange not in ("binance", "bybit"):
        raise HTTPException(status_code=422, detail="exchange tiene que ser binance o bybit")
    try:
        end = datetime.fromisoformat(until) if until else datetime.now(UTC)
        start = datetime.fromisoformat(since) if since else end - timedelta(hours=1)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=f"since/until no son ISO-8601: {exc}") from exc
    if start.tzinfo is None or end.tzinfo is None:
        raise HTTPException(status_code=422, detail="since/until necesitan zona horaria explicita")
    if end <= start:
        raise HTTPException(status_code=422, detail="until tiene que ser posterior a since")
    if end - start > LEDGER_MAX_WINDOW:
        raise HTTPException(
            status_code=422,
            detail=f"la ventana maxima es {int(LEDGER_MAX_WINDOW.total_seconds() // 3600)} h",
        )

    async with app.state.pool.acquire() as conn:
        rows = await conn.fetch(
            f"""
            SELECT {EXECUTION_COLUMNS}
            FROM signal_execution_snapshot s
            JOIN signal_observation o USING (observation_id)
            WHERE o.symbol=$1 AND s.captured_at >= $2 AND s.captured_at < $3
              AND ($4::text IS NULL OR s.exchange = $4)
            ORDER BY s.captured_at, s.observation_id, s.exchange
            LIMIT $5
            """,
            selected,
            start,
            end,
            exchange,
            limit + 1,
        )
    truncated = len(rows) > limit
    snapshots = records(rows[:limit])
    for snapshot in snapshots:
        for column in EXECUTION_TIMESTAMPS:
            snapshot[column] = _utc_iso(snapshot[column])
        # asyncpg devuelve el jsonb como texto; el llamante quiere la curva, no su fuente.
        if isinstance(snapshot["cost_curve"], str):
            snapshot["cost_curve"] = json.loads(snapshot["cost_curve"])

    return {
        "symbol": selected,
        "since": _utc_iso(start),
        "until": _utc_iso(end),
        "ventana_maxima_h": int(LEDGER_MAX_WINDOW.total_seconds() // 3600),
        "as_of": _utc_iso(datetime.now(UTC)),
        "exchange": exchange,
        "limit": limit,
        "count": len(snapshots),
        "truncated": truncated,
        "snapshots": snapshots,
    }


REPLAY_COLUMNS = """
    fr.frame_id, fr.observation_id, o.symbol, o.observed_at,
    fr.context_version, fr.context_as_of, fr.context_hash,
    o.logic_version, o.evidence_version,
    fr.context, o.evidence, fr.created_at
"""
REPLAY_TIMESTAMPS = ("observed_at", "context_as_of", "created_at")
REPLAY_JSON = ("context", "evidence")


@app.get("/api/signals/replay")
async def signals_replay(
    request: Request,
    symbol: str,
    since: str | None = None,
    until: str | None = None,
    limit: Annotated[int, Query(ge=1, le=1000)] = 200,
) -> dict[str, Any]:
    """signal_replay_frame: los insumos congelados con los que se decidio.

    El context viaja ENTERO y como objeto, junto a su context_hash y a la evidence que
    produjo. Resumirlo o recortarlo dejaria la capacidad sin sentido: lo unico que
    demuestra que una decision del pasado es correcta es volver a ejecutar el nucleo
    sobre estos mismos insumos y obtener la misma evidence, y para eso hacen falta
    todos. logic_version viaja porque sin ella el llamante no sabe QUE nucleo aplicar.

    El limite por defecto es mas bajo que en las otras rutas de senales a proposito:
    cada fila arrastra dos JSON completos, no una decena de columnas.
    """
    rechaza_parametros_desconocidos(request, ("symbol", "since", "until", "limit"))
    selected = validate_symbol(symbol)
    try:
        end = datetime.fromisoformat(until) if until else datetime.now(UTC)
        start = datetime.fromisoformat(since) if since else end - timedelta(hours=1)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=f"since/until no son ISO-8601: {exc}") from exc
    if start.tzinfo is None or end.tzinfo is None:
        raise HTTPException(status_code=422, detail="since/until necesitan zona horaria explicita")
    if end <= start:
        raise HTTPException(status_code=422, detail="until tiene que ser posterior a since")
    if end - start > LEDGER_MAX_WINDOW:
        raise HTTPException(
            status_code=422,
            detail=f"la ventana maxima es {int(LEDGER_MAX_WINDOW.total_seconds() // 3600)} h",
        )

    async with app.state.pool.acquire() as conn:
        rows = await conn.fetch(
            f"""
            SELECT {REPLAY_COLUMNS}
            FROM signal_replay_frame fr
            JOIN signal_observation o USING (observation_id)
            WHERE o.symbol=$1 AND fr.context_as_of >= $2 AND fr.context_as_of < $3
            ORDER BY fr.context_as_of, fr.frame_id
            LIMIT $4
            """,
            selected,
            start,
            end,
            limit + 1,
        )
    truncated = len(rows) > limit
    frames = records(rows[:limit])
    for frame in frames:
        for column in REPLAY_TIMESTAMPS:
            frame[column] = _utc_iso(frame[column])
        # asyncpg devuelve el jsonb como texto. Servirlo como cadena obligaria a cada
        # llamante a re-parsearlo, y el hash canonico dejaria de poder recalcularse
        # sobre lo que se sirve, que es justo lo que hace verificable esta ruta.
        for column in REPLAY_JSON:
            if isinstance(frame[column], str):
                frame[column] = json.loads(frame[column])

    return {
        "symbol": selected,
        "since": _utc_iso(start),
        "until": _utc_iso(end),
        "ventana_maxima_h": int(LEDGER_MAX_WINDOW.total_seconds() // 3600),
        "as_of": _utc_iso(datetime.now(UTC)),
        "limit": limit,
        "count": len(frames),
        "truncated": truncated,
        "frames": frames,
    }


VISIBILITY_COLUMNS = """
    v.final_visibility_id, v.outcome_id, so.observation_id, o.symbol,
    so.horizon_minutes, v.visibility_version, v.outcome_version,
    v.source_status, v.source_finalized_at, v.verified_visible_at, v.created_at
"""
VISIBILITY_TIMESTAMPS = ("source_finalized_at", "verified_visible_at", "created_at")


@app.get("/api/signals/visibility")
async def signals_visibility(
    request: Request,
    symbol: str,
    since: str | None = None,
    until: str | None = None,
    status: str | None = None,
    limit: Annotated[int, Query(ge=1, le=5000)] = 1000,
) -> dict[str, Any]:
    """signal_outcome_final_visibility: la prueba de que un resultado ya era visible.

    Cada fila certifica que el estado final de un signal_outcome estaba escrito y se
    podia leer desde fuera no mas tarde de verified_visible_at. Ese instante NO es el
    commit timestamp de PostgreSQL y no se puede leer como tal: el productor abre una
    transaccion nueva, lee el estado ya comprometido y solo DESPUES pide el reloj, asi
    que es una cota SUPERIOR conservadora (app/signal_visibility.py:20).

    La ventana filtra por verified_visible_at, que es el instante que la capacidad
    afirma, y no por cuando se finalizo el outcome: preguntar "que era demostrablemente
    final a las 19:00" es justo lo que esta tabla contesta.
    """
    rechaza_parametros_desconocidos(
        request, ("symbol", "since", "until", "status", "limit")
    )
    selected = validate_symbol(symbol)
    if status is not None and status not in ("evaluated", "not_evaluable"):
        raise HTTPException(
            status_code=422,
            detail="status tiene que ser evaluated o not_evaluable",
        )
    try:
        end = datetime.fromisoformat(until) if until else datetime.now(UTC)
        start = datetime.fromisoformat(since) if since else end - timedelta(hours=1)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=f"since/until no son ISO-8601: {exc}") from exc
    if start.tzinfo is None or end.tzinfo is None:
        raise HTTPException(status_code=422, detail="since/until necesitan zona horaria explicita")
    if end <= start:
        raise HTTPException(status_code=422, detail="until tiene que ser posterior a since")
    if end - start > LEDGER_MAX_WINDOW:
        raise HTTPException(
            status_code=422,
            detail=f"la ventana maxima es {int(LEDGER_MAX_WINDOW.total_seconds() // 3600)} h",
        )

    async with app.state.pool.acquire() as conn:
        rows = await conn.fetch(
            f"""
            SELECT {VISIBILITY_COLUMNS}
            FROM signal_outcome_final_visibility v
            JOIN signal_outcome so USING (outcome_id)
            JOIN signal_observation o USING (observation_id)
            WHERE o.symbol=$1 AND v.verified_visible_at >= $2 AND v.verified_visible_at < $3
              AND ($4::text IS NULL OR v.source_status = $4)
            ORDER BY v.verified_visible_at, v.final_visibility_id
            LIMIT $5
            """,
            selected,
            start,
            end,
            status,
            limit + 1,
        )
    truncated = len(rows) > limit
    certificates = records(rows[:limit])
    for certificate in certificates:
        for column in VISIBILITY_TIMESTAMPS:
            certificate[column] = _utc_iso(certificate[column])

    return {
        "symbol": selected,
        "since": _utc_iso(start),
        "until": _utc_iso(end),
        "ventana_maxima_h": int(LEDGER_MAX_WINDOW.total_seconds() // 3600),
        "as_of": _utc_iso(datetime.now(UTC)),
        "status": status,
        "limit": limit,
        "count": len(certificates),
        "truncated": truncated,
        "certificates": certificates,
    }


@app.get("/api/scalp/basis")
async def scalp_basis(symbol: str) -> dict[str, Any]:
    selected = validate_symbol(symbol)
    async with app.state.pool.acquire() as conn:
        return await scalp_basis_read(conn, selected)


@app.get("/api/scalp/liquidation-levels")
async def liquidation_levels(
    symbol: str,
    minutes: Annotated[int, Query(ge=1, le=1440)] = 60,
    bucket_bps: Annotated[int, Query(ge=1, le=100)] = 10,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
) -> dict[str, Any]:
    selected = validate_symbol(symbol)
    async with app.state.pool.acquire() as conn:
        rows = await conn.fetch(
            """
            WITH ref AS (
              SELECT COALESCE(
                (SELECT last_px FROM futures_trades_realtime WHERE symbol=$1 AND exchange='combined' AND venue_count=2 ORDER BY ts DESC LIMIT 1),
                (SELECT close FROM ohlcv WHERE symbol=$1 AND interval='1min' ORDER BY ts DESC LIMIT 1)
              ) AS px
            ), levels AS (
              SELECT
                ROUND(price / NULLIF(ref.px * ($3::float8 / 10000.0),0)) * ref.px * ($3::float8 / 10000.0) AS price_bucket,
                SUM(CASE WHEN side='long' THEN notional_usd ELSE 0 END) AS long_liq,
                SUM(CASE WHEN side='short' THEN notional_usd ELSE 0 END) AS short_liq,
                SUM(notional_usd) AS total_notional,
                COUNT(*) AS events
              FROM liquidations_realtime, ref
              WHERE symbol=$1 AND ts >= now()-($2::int * interval '1 minute') AND ref.px > 0
              GROUP BY 1
            )
            SELECT price_bucket,long_liq,short_liq,total_notional,events
            FROM levels
            ORDER BY total_notional DESC NULLS LAST
            LIMIT $4
            """,
            selected,
            minutes,
            bucket_bps,
            limit,
        )
    # D2 · ESTA RUTA NO PUBLICABA NINGUNA MARCA TEMPORAL, Y SU VENTANA TERMINA AHORA.
    # Medido en la foto del 2026-09-04: 400 B con symbol, minutes, bucket_bps y rows[], y
    # CERO marcas — ni as_of, ni ts, ni edad. Era una de las 8 rutas sin ninguna, mientras
    # la promesa de la familia /api/scalp/* es publicar su edad y el umbral con que juzgarla.
    #
    # No son niveles historicos por diseño: `minutes` es un parametro (ge=1, le=1440) y
    # "los ultimos N minutos" describe una ventana que ACABA EN ESTE INSTANTE. Sin fecharla,
    # unos niveles de hace un minuto y unos de hace seis horas son indistinguibles.
    #
    # Los tres campos se DERIVAN del `minutes` que la ruta ya recibe: no hay consulta nueva,
    # no cambia ninguna fila, y es ADITIVO -ningun consumidor existente se rompe-.
    as_of = datetime.now(UTC)
    return {
        "symbol": selected,
        "minutes": minutes,
        "bucket_bps": bucket_bps,
        "as_of": as_of.isoformat(),
        "window_start": (as_of - timedelta(minutes=minutes)).isoformat(),
        "window_end": as_of.isoformat(),
        "rows": records(rows),
    }


@app.get("/api/data-confidence")
async def data_confidence(symbol: str | None = None) -> dict[str, Any]:
    selected_symbols = [validate_symbol(symbol)] if symbol else list(SETTINGS.SYMBOLS)
    async with app.state.pool.acquire() as conn:
        rows = [await data_confidence_row(conn, selected) for selected in selected_symbols]
    return {"rows": rows}


# D1 · EL ROTULO DE LA TARJETA DE CORTO DEJA DE SER UNA PROMESA Y PASA A SER UNA MEDIDA.
#
# `static/app.js:1435` decia `time: '1-15 minutos'` — una cadena escrita a mano que
# prometia un horizonte que la señal no sostiene. Medido contra 140, 30 dias, 34 439 minutos
# por simbolo: p90 de la racha accionable BTC 3 · ETH 3 · SOL 4, contra un umbral de 8 que
# salia del propio rotulo. Mediana: 1 minuto.
#
# NO SE LE METE HISTERESIS A LA SEÑAL, y esta descartado con motivo: eso cambia lo que el
# sistema CALCULA, no lo que DECLARA. `signal_outcome`, el walk-forward y K21-K25 quedarian
# medidos contra una señal distinta de la que produjo el historico.
#
# POR QUE SE PUBLICA AQUI Y NO SE CALCULA EN EL PANEL.
# `app.js` puede contar rachas, pero no puede FECHAR lo que cuenta: quedaria una cifra en
# pantalla sin instante ni ventana, que es exactamente el defecto que esta misma ruta ya
# tiene medido -no publica instante de raiz y 5 de sus 6 bloques tampoco-. Publicarla aqui
# permite que viaje con su `as_of` y sus dias, y ademas deja a K90 con sujeto: puede
# comparar LO PUBLICADO contra LO MEDIDO.
_PERSISTENCIA_CACHE: dict[str, tuple[float, dict]] = {}
PERSISTENCIA_TTL_S = 300
PERSISTENCIA_DIAS = 30

PERSISTENCIA_SQL = """
WITH u AS (
  SELECT DISTINCT symbol, observed_minute AS m, (actionable IS TRUE) AS acc
  FROM signal_observation
  WHERE is_periodic IS TRUE AND symbol = $1
    AND observed_minute >= now() - make_interval(days => $2)
),
g AS (
  SELECT symbol, m, acc,
         (EXTRACT(EPOCH FROM m)/60)::bigint
           - ROW_NUMBER() OVER (PARTITION BY symbol, acc ORDER BY m) AS grupo
  FROM u
),
ep AS (SELECT acc, COUNT(*) AS minutos FROM g GROUP BY acc, grupo)
SELECT
  COUNT(*) FILTER (WHERE acc)                                              AS episodios,
  percentile_disc(0.5) WITHIN GROUP (ORDER BY minutos) FILTER (WHERE acc)  AS mediana,
  percentile_disc(0.9) WITHIN GROUP (ORDER BY minutos) FILTER (WHERE acc)  AS p90,
  MAX(minutos) FILTER (WHERE acc)                                          AS maximo,
  percentile_disc(0.9) WITHIN GROUP (ORDER BY minutos) FILTER (WHERE NOT acc) AS p90_no_accionable,
  (SELECT COUNT(*) FROM u)                                                 AS minutos_muestra
FROM ep
"""


async def scalp_persistence(conn: asyncpg.Connection, symbol: str) -> dict[str, Any]:
    """Cuanto dura de verdad la señal de corto. Es el rotulo de la tarjeta.

    Con cache de 5 min: la persistencia de 30 dias no se mueve en los 15 s del refresco del
    panel, y sin cache esta agregacion correria en cada peticion sobre ~34 000 filas por
    simbolo. El `as_of` que se publica es el del CALCULO, no el de la peticion — si no, la
    cifra diria una frescura que no tiene.

    `p90_no_accionable` viaja al lado a proposito: es el CONTROL. Si los dos lados salieran
    igual de cortos, el sujeto seria el muestreo y no la señal, y esta cifra no se sostendria.
    """
    ahora = time.monotonic()
    hit = _PERSISTENCIA_CACHE.get(symbol)
    if hit and ahora - hit[0] < PERSISTENCIA_TTL_S:
        return hit[1]
    fila = await conn.fetchrow(PERSISTENCIA_SQL, symbol, PERSISTENCIA_DIAS)
    if fila is None or fila["episodios"] in (None, 0):
        # CERO EPISODIOS NO ES UNA PERSISTENCIA DE CERO: es que no se pudo medir.
        out = {
            "available": False,
            "motivo": "sin episodios accionables en la ventana",
            "dias": PERSISTENCIA_DIAS,
            "as_of": datetime.now(UTC).isoformat(),
        }
    else:
        out = {
            "available": True,
            "mediana_min": int(fila["mediana"]),
            "p90_min": int(fila["p90"]),
            "maximo_min": int(fila["maximo"]),
            "episodios": int(fila["episodios"]),
            "minutos_muestra": int(fila["minutos_muestra"]),
            "p90_no_accionable_min": (None if fila["p90_no_accionable"] is None
                                      else int(fila["p90_no_accionable"])),
            "dias": PERSISTENCIA_DIAS,
            "as_of": datetime.now(UTC).isoformat(),
            "etiqueta": f"mediana {int(fila['mediana'])} min · p90 {int(fila['p90'])} min",
        }
    _PERSISTENCIA_CACHE[symbol] = (ahora, out)
    return out


# ---------------------------------------------------------------------------
# LA TASA BASE DE LA SEÑAL · lo que la evidencia dice, en la pantalla
# ---------------------------------------------------------------------------
# POR QUE ESTA AQUI Y NO EN UNA RUTA NUEVA. Las seis rutas del grupo ENCHUFAR sirven listas
# largas -/api/signals/outcomes devuelve 856 observaciones en UNA hora- y una tarjeta no
# pinta 856 filas: alguien tiene que agregar. Medido el 2026-09-06 para decidir donde:
#     la consulta pareada de 30 dias, 8 horizontes ...... 1258 ms   (canal: 191 ms)
#     la misma con UN horizonte ......................... 569 ms
#     el desplazamiento de entrada solo ................. 355 ms
#     /api/dashboard/state hoy .......................... 184-224 ms
# O sea que la cifra NO es cara -crei que costaba decenas de segundos y me equivoque-, pero
# meterla sin cache TRIPLICARIA el agregado que el panel pide cada 15 s. Con el mismo patron
# que `scalp_persistence` -cache de 5 min, ver arriba- el coste se amortiza a cero y no hace
# falta ni ruta nueva ni tabla nueva. La opcion "que agregue el panel" no se descarta por
# gusto: no cabe por el cable, porque para 30 dias son del orden de un millon de filas.
#
# LO QUE LA CIFRA DICE, Y ESTO ES LO QUE HAY QUE NO TORCER. Lo medido en la campana de S3
# sobre los tres simbolos, 42 celdas y su placebo: la señal **no anticipa nada, ni a favor ni
# en contra**, y **entra al peor precio de su propia ventana**. Asi que esto NO publica «el
# sistema pierde». Publica: **el coste de entrada es del orden de la ventaja**, que es una
# afirmacion sobre la EJECUCION y no sobre el acierto.
#
# Y EL ALCANCE VIAJA COMO CAMPO, NO COMO NOTA AL PIE. Una tasa base medida en 26.7 dias que
# resultan estar en el percentil 95.8 de dos anos de historia **tiene que decir que lo es**,
# o es un dato que miente (P0). Por eso `alcance` es un objeto del payload y no una frase.
_BASE_RATE_CACHE: dict[str, tuple[float, dict]] = {}
BASE_RATE_TTL_S = 300
BASE_RATE_DIAS = 30
BASE_RATE_HORIZONTE_MIN = 60

# LAS TRES CIFRAS SALEN DE UNA SOLA PASADA, y los limites del arco entran COMO PARAMETRO en
# vez de resolverse con now() dentro: asi lo que se publica en `desde`/`hasta` es exactamente
# lo que se midio, y un check puede REPRODUCIRLO. Con `now()` dentro, cada reejecucion mide
# otra ventana y ninguna comparacion seria exacta.
BASE_RATE_SQL = """
WITH p AS (
  SELECT s.direction, s.actionable, s.reference_price,
         o.end_price, o.directional_return_pct, o.market_return_pct,
         (EXTRACT(EPOCH FROM o.window_start)/60/$4)::bigint AS blk
  FROM signal_outcome o
  JOIN signal_observation s ON s.observation_id = o.observation_id
  WHERE s.symbol = $1 AND s.is_periodic IS TRUE
    AND o.status = 'evaluated' AND o.horizon_minutes = $4
    AND o.end_price IS NOT NULL AND s.reference_price IS NOT NULL
    AND s.observed_at >= $2 AND s.observed_at < $3
),
pm AS (SELECT blk, AVG(reference_price) AS pm FROM p GROUP BY blk),
senal AS (
  SELECT p.blk, p.direction,
         AVG(p.directional_return_pct) AS bruto,
         AVG((CASE WHEN p.direction='long' THEN 1 ELSE -1 END)
             * 100.0*(p.end_price - m.pm)/m.pm) AS neto,
         AVG((CASE WHEN p.direction='long' THEN 1 ELSE -1 END)
             * 100.0*(p.reference_price - m.pm)/m.pm) AS entrada,
         COUNT(*) AS n
  FROM p JOIN pm m ON m.blk = p.blk
  WHERE p.actionable IS TRUE AND p.direction IN ('long','short')
  GROUP BY 1,2
),
base AS (
  SELECT p.blk, AVG(p.market_return_pct) AS bruto,
         AVG(100.0*(p.end_price - m.pm)/m.pm) AS neto
  FROM p JOIN pm m ON m.blk = p.blk
  WHERE p.actionable IS NOT TRUE
  GROUP BY 1
),
dif AS (
  SELECT sn.blk, sn.n,
         sn.bruto - (CASE WHEN sn.direction='long' THEN 1 ELSE -1 END)*b.bruto AS d_bruto,
         sn.neto  - (CASE WHEN sn.direction='long' THEN 1 ELSE -1 END)*b.neto  AS d_neto,
         sn.entrada
  FROM senal sn JOIN base b ON b.blk = sn.blk
),
-- UN BLOQUE ES UNA FILA, Y ANTES ERAN DOS. `dif` sale de `senal`, que agrupa por
-- (bloque, LADO), asi que un bloque con señal larga y corta producia DOS filas: 1 191 pares
-- donde hay 604 bloques. Contarlas como `n_efectiva` publicaba **el doble de la muestra**
-- en la unica cifra cuyo proposito es ser honesta sobre el tamaño de muestra (P5.2 y P5.3).
-- Y no es solo la etiqueta: los dos lados del MISMO bloque de 60 min comparten el mismo
-- tramo de mercado, asi que no son dos muestras independientes de tiempo. Encontrado por el
-- operador el 2026-09-06; medido: t 0.124 con pares contra 0.052 con bloques, que es el
-- factor raiz(2) de haber doblado la n. La conclusion no cambia -la ventaja es cero de las
-- dos formas- pero la cifra publicada tiene que salir de la n buena.
porbloque AS (
  SELECT blk, SUM(n) AS n, AVG(d_bruto) AS d_bruto, AVG(d_neto) AS d_neto,
         AVG(entrada) AS entrada
  FROM dif GROUP BY blk
)
SELECT COUNT(*)                                        AS bloques,
       SUM(n)                                          AS observaciones,
       (SELECT COUNT(*) FROM dif)                      AS pares_bloque_lado,
       ROUND(AVG(d_bruto)::numeric, 4)                 AS ventaja_bruta_pct,
       ROUND(AVG(d_neto)::numeric, 4)                  AS ventaja_neta_pct,
       -- EL COSTE DE ENTRADA VA PONDERADO POR BLOQUE, igual que la ventaja, y esa es la
       -- razon: la frase de la tarjeta COMPARA los dos numeros, y una comparacion entre dos
       -- medias ponderadas de forma distinta no decompone nada. La ventaja TIENE que ser por
       -- bloque -el emparejamiento es lo que quita el factor de mercado-, luego el coste
       -- tambien. Medido: por bloque 0.0531, por observacion 0.0476; la diferencia es
       -- ponderacion, no señal.
       ROUND(AVG(entrada)::numeric, 4)                 AS coste_entrada_pct,
       -- Y LA OTRA PONDERACION VIAJA AL LADO, porque contesta otra pregunta legitima: cada
       -- entrada es UNA observacion, no un bloque, asi que esto es lo que le cuesta al que
       -- opera. Se publica con su propio nombre para que nadie las confunda.
       -- VA SOBRE `dif` Y NO SOBRE `porbloque`, y esa es toda la diferencia: en `dif` cada
       -- fila trae su propio n, asi que SUM(entrada*n)/SUM(n) recupera la media POR
       -- OBSERVACION. Sobre `porbloque` el `entrada` ya viene promediado por bloque y
       -- ponderarlo por n da una tercera cosa que no es ninguna de las dos: lo escribi asi
       -- primero y daba 0.0558 donde la medida directa da 0.0476.
       (SELECT ROUND((SUM(entrada*n)/NULLIF(SUM(n),0))::numeric, 4) FROM dif)
                                                       AS coste_entrada_por_obs_pct,
       ROUND((AVG(d_neto)/NULLIF(STDDEV_SAMP(d_neto)/SQRT(COUNT(*)),0))::numeric, 3) AS t_neta,
       -- EL ARCO QUE DE VERDAD SE CUBRE, no el que se pidio. Publicar la ventana PEDIDA como
       -- si fuera la cubierta es el mismo defecto que esta tarjeta existe para no cometer:
       -- se piden 30 dias y la señal solo existe desde el 2026-08-10, asi que decir «30 dias»
       -- seria decir cuatro dias de dato que no hay.
       (SELECT MIN(observed_at) FROM signal_observation
        WHERE symbol=$1 AND is_periodic IS TRUE AND observed_at >= $2 AND observed_at < $3)
                                                       AS arco_desde,
       (SELECT MAX(observed_at) FROM signal_observation
        WHERE symbol=$1 AND is_periodic IS TRUE AND observed_at >= $2 AND observed_at < $3)
                                                       AS arco_hasta
FROM porbloque
"""

# EL ALCANCE. `ohlcv` daily llega mucho mas atras que la señal -762 dias contra 26.7-, asi
# que se puede decir con una cifra, y no con una impresion, en que percentil cae la unica
# ventana en la que la señal existe. El instrumento es EXTERNO al dato que se juzga.
BASE_RATE_ALCANCE_SQL = """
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


# CUANTO DURA LA SEÑAL · la cifra que cambia la LECTURA de la tasa base, no la tasa base.
#
# POR QUE ESTA AQUI. Hasta el 2026-09-06 la tarjeta decia «es un problema de ejecucion, no de
# acierto». La campana de la regla de entrada midio que **ninguna regla alcanzable recupera la
# ventaja**: el retraso fijo solo la recupera entera cuando k = 60 min, o sea el horizonte
# completo; la orden limitada es PEOR que no esperar en las 18 celdas medidas en cuanto se
# contabiliza que hace uno cuando el precio no vuelve; y la razon de fondo es esta cifra.
# Llamar «de ejecucion» a algo que ninguna ejecucion arregla es un eufemismo.
#
# DEFINICION, y viaja con la cifra: *sigue viva en t+1* = el minuto siguiente es periodico, es
# accionable Y su `direction` es LA MISMA. Las tres condiciones: un minuto accionable del lado
# contrario no es la misma señal.
#
# NO CAMBIA NINGUNA CIFRA DE LA TASA BASE. Es un campo mas, y lo que cambia es la frase.
SUPERVIVENCIA_SQL = """
WITH o AS (
  SELECT observed_minute, direction, actionable,
         (EXTRACT(EPOCH FROM observed_minute)/60)::bigint AS mi
  FROM signal_observation
  WHERE symbol = $1 AND is_periodic IS TRUE
    AND observed_at >= $2 AND observed_at < $3
),
s AS (SELECT mi, direction FROM o WHERE actionable IS TRUE AND direction IN ('long','short'))
SELECT COUNT(*) AS senales,
       COUNT(*) FILTER (WHERE f.actionable IS TRUE AND f.direction = s.direction) AS siguen_vivas
FROM s LEFT JOIN o f ON f.mi = s.mi + 1
"""


async def signal_base_rate(conn: asyncpg.Connection, symbol: str) -> dict[str, Any]:
    """La tasa base de la señal, con su alcance pegado. Es la tarjeta de evidencia.

    TRES CIFRAS Y NO UNA, porque una sola no distingue las dos hipotesis que importan:
      ventaja_bruta   lo que el minuto accionable rinde de mas -o de menos- que el minuto en
                      que el producto dice que no hay setup, por el lado que el mismo nombra.
      coste_entrada   donde entra respecto al precio medio de su propia ventana. Positivo =
                      el largo compra por encima y el corto vende por debajo.
      ventaja_neta    la misma comparacion midiendo desde el precio medio del bloque. Es la
                      ventaja DIRECCIONAL, sin el punto de partida.
    Si `neta` es indistinguible de cero y `bruta` es negativa, lo que se mide no es que la
    señal se equivoque: es lo que cuesta entrar donde entra.

    `t_neta` viaja al lado a proposito y es el CONTROL de la lectura: sin el, un cero podria
    ser «no hay efecto» o «no hay muestra», y son cosas distintas.

    Cache de 5 min, mismo patron y mismo motivo que `scalp_persistence`: 30 dias de tasa base
    no se mueven en los 15 s del refresco del panel, y sin cache esta agregacion correria
    sobre ~1.3 M filas en cada peticion. El `as_of` es el del CALCULO, no el de la peticion.
    """
    ahora = time.monotonic()
    hit = _BASE_RATE_CACHE.get(symbol)
    if hit and ahora - hit[0] < BASE_RATE_TTL_S:
        return hit[1]

    hasta = datetime.now(UTC)
    desde = hasta - timedelta(days=BASE_RATE_DIAS)
    fila = await conn.fetchrow(
        BASE_RATE_SQL, symbol, desde, hasta, BASE_RATE_HORIZONTE_MIN
    )
    base: dict[str, Any] = {
        "dias_pedidos": BASE_RATE_DIAS,
        "horizonte_min": BASE_RATE_HORIZONTE_MIN,
        "ventana_pedida_desde": desde.isoformat(),
        "ventana_pedida_hasta": hasta.isoformat(),
        "as_of": hasta.isoformat(),
    }
    # CERO BLOQUES NO ES UNA VENTAJA DE CERO: es que no se pudo medir. Es la misma regla de
    # tres estados que sostiene el arnes, aplicada a un payload.
    if fila is None or not fila["bloques"]:
        base.update({
            "available": False,
            "motivo": "sin bloques con señal y base a la vez en la ventana",
        })
        _BASE_RATE_CACHE[symbol] = (ahora, base)
        return base

    arco_desde = fila["arco_desde"]
    arco_hasta = fila["arco_hasta"]
    dias_reales = round((arco_hasta - arco_desde).total_seconds() / 86400.0, 2)
    base.update({
        "arco_desde": arco_desde.isoformat(),
        "arco_hasta": arco_hasta.isoformat(),
        "dias_de_arco": dias_reales,
    })

    alcance: dict[str, Any] = {"available": False,
                              "motivo": "sin historial diario para situar la ventana"}
    # EL ALCANCE SE SITUA SOBRE EL ARCO REAL, no sobre la ventana pedida. Con la pedida, el
    # percentil de BTC salia 96.1 y con el arco real 95.8: son tres dias de diferencia y una
    # cifra distinta. Medido antes de dejarlo asi.
    fa = await conn.fetchrow(
        BASE_RATE_ALCANCE_SQL, symbol, max(1, int(dias_reales)), arco_desde.date()
    )
    if fa is not None and fa["ventanas"] and fa["percentil"] is not None:
        alcance = {
            "available": True,
            "percentil_de_la_ventana": float(fa["percentil"]),
            "ventanas_comparadas": int(fa["ventanas"]),
            "ret_de_la_ventana_pct": float(fa["ret_de_la_ventana_pct"]),
            "mediana_historica_pct": float(fa["mediana_pct"]),
            "ventanas_negativas": int(fa["ventanas_negativas"]),
            "dias_de_la_ventana": max(1, int(dias_reales)),
            "fuente": "ohlcv daily del mismo simbolo",
        }

    # CERO SEÑALES NO ES UNA SUPERVIVENCIA DE CERO: es que no se pudo medir, y entonces la
    # frase de la tarjeta no puede apoyarse en ella. Misma regla de tres estados de siempre.
    supervivencia: dict[str, Any] = {
        "supervivencia_1min_pct": None,
        "supervivencia_n": 0,
        "supervivencia_definicion": (
            "el minuto siguiente es periodico, accionable y con la MISMA direccion"
        ),
    }
    fs = await conn.fetchrow(SUPERVIVENCIA_SQL, symbol, desde, hasta)
    if fs is not None and fs["senales"]:
        supervivencia["supervivencia_n"] = int(fs["senales"])
        supervivencia["supervivencia_1min_pct"] = round(
            100.0 * int(fs["siguen_vivas"]) / int(fs["senales"]), 1
        )

    bruta = float(fila["ventaja_bruta_pct"])
    neta = float(fila["ventaja_neta_pct"])
    entrada = float(fila["coste_entrada_pct"])
    t_neta = None if fila["t_neta"] is None else float(fila["t_neta"])
    base.update({
        "available": True,
        "observaciones": int(fila["observaciones"]),
        # n_efectiva SON BLOQUES DE TIEMPO DISTINTOS, no pares (bloque, lado). Los dos lados
        # del mismo bloque leen el mismo tramo de mercado: no son dos muestras de tiempo.
        "n_efectiva": int(fila["bloques"]),
        # se publica el recuento de pares para que la distincion sea auditable desde fuera y
        # no haya que creerse la etiqueta.
        "pares_bloque_lado": int(fila["pares_bloque_lado"]),
        "ventaja_bruta_pct": bruta,
        "ventaja_neta_pct": neta,
        "t_neta": t_neta,
        "coste_entrada_pct": entrada,
        "coste_entrada_por_obs_pct": float(fila["coste_entrada_por_obs_pct"]),
        **supervivencia,
        # LA FRASE DE LA TARJETA SE COMPONE AQUI y no en el panel, para que el texto y la
        # cifra no puedan separarse: si alguien cambia el umbral, cambia la frase con el.
        "lectura": (
            "el coste de entrada se come la ventaja"
            if t_neta is not None and abs(t_neta) < 2 and entrada > 0
            else "hay ventaja direccional medible ademas del coste de entrada"
        ),
        "alcance": alcance,
    })
    _BASE_RATE_CACHE[symbol] = (ahora, base)
    return base


@app.get("/api/dashboard/state")
async def dashboard_state(symbol: str) -> dict[str, Any]:
    selected = validate_symbol(symbol)
    async with app.state.pool.acquire() as conn:
        snap = await latest_snapshot(conn, selected)
        ctx = await scalp_context(conn, selected)
        setup_result = None
        cvd_swing = None
        barriers = await price_barriers(conn, selected)
        memory = await market_memory(conn, selected)
        persistencia = await scalp_persistence(conn, selected)
        tasa_base = await signal_base_rate(conn, selected)
        if snap:
            daily_result = await daily_data(conn, selected, 730)
            setup_result = evaluate_setups(snap, daily_result["rows"][-60:])
            cvd_swing = cvd_swing_read(daily_result["rows"])
    return {
        "symbol": selected,
        "snapshot": snap,
        "scalp": compute_scalp_summary(ctx),
        # el rotulo de la tarjeta de corto, MEDIDO. Ver scalp_persistence().
        "scalp_persistence": persistencia,
        # la tasa base de la señal CON SU ALCANCE. Ver signal_base_rate().
        "signal_base_rate": tasa_base,
        "setup": setup_result,
        "cvd_swing": cvd_swing,
        "barriers": barriers,
        "market_memory": memory,
    }


@app.get("/api/ai/context")
async def ai_context(
    symbol: str,
    profile: str = "default",
    bucket_bps: Annotated[int, Query(ge=1, le=100)] = 10,
) -> dict[str, Any]:
    selected = validate_symbol(symbol)
    try:
        selected_profile = normalize_profile(profile)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    async with app.state.pool.acquire() as conn:
        return await build_ai_symbol_context(
            conn, selected, profile=selected_profile, bucket_bps=bucket_bps
        )


@app.get("/api/ai/context/bundle")
async def ai_context_bundle(
    symbols: str | None = None,
    profile: str = "default",
    bucket_bps: Annotated[int, Query(ge=1, le=100)] = 10,
) -> dict[str, Any]:
    if symbols:
        requested = [part.strip() for part in symbols.split(",") if part.strip()]
    else:
        requested = list(SETTINGS.SYMBOLS)
    selected_symbols = [validate_symbol(symbol) for symbol in requested]
    try:
        selected_profile = normalize_profile(profile)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    async with app.state.pool.acquire() as conn:
        return await build_ai_context(
            conn, selected_symbols, profile=selected_profile, bucket_bps=bucket_bps
        )


@app.get("/api/ai/profiles")
async def ai_profiles() -> dict[str, Any]:
    return {
        "profiles": {
            "lite": {"purpose": "mínimo costo y menor payload", "recommended_for": "consultas frecuentes de bajo coste"},
            "default": {"purpose": "operativa diaria", "recommended_for": "análisis rutinario"},
            "pro": {
                "purpose": "análisis extendido bajo demanda, incluye 30 sesiones de histórico diario",
                "recommended_for": "análisis bajo demanda",
            },
            "max": {
                "purpose": "sin recortes: 90 sesiones de CVD diario, divergencias intradía, "
                "veredictos pasados. Pensado para pegar el JSON en una IA por web, "
                "donde el coste en tokens no es la restricción",
                "recommended_for": "revisión manual del JSON completo",
            },
        },
        "endpoints": [
            "/api/ai/context?symbol=ETHUSDT_PERP.A&profile=default",
            "/api/ai/context/bundle?symbols=BTCUSDT_PERP.A,ETHUSDT_PERP.A&profile=lite",
        ],
    }


def _parse_heartbeat_detail(detail: object) -> dict[str, float]:
    if not isinstance(detail, str):
        return {}
    values: dict[str, float] = {}
    for segment in detail.replace(";", ",").split(","):
        if ":" not in segment:
            continue
        key, raw = segment.split(":", 1)
        key = key.strip().replace("-", "_")
        raw = raw.strip().rstrip("s")
        try:
            values[key] = float(raw)
        except ValueError:
            continue
    return values


@app.get("/metrics")
async def prometheus_metrics() -> Response:
    if not SETTINGS.METRICS_ENABLED:
        raise HTTPException(status_code=404, detail="Metrics disabled")
    async with app.state.pool.acquire() as conn:
        heartbeats = await conn.fetch(
            """
            SELECT service,status,detail,
                   EXTRACT(EPOCH FROM now()-updated_at)::float8 AS lag_seconds
            FROM pipeline_heartbeat ORDER BY service
            """
        )
        latest = await conn.fetch(
            """
            SELECT symbol,EXTRACT(EPOCH FROM now()-MAX(ts))::float8 AS lag_seconds
            FROM metrics_snapshot GROUP BY symbol ORDER BY symbol
            """
        )
        counts = await conn.fetch(
            """
            SELECT 'futures_trades_realtime' AS table_name, COUNT(*)::bigint AS rows FROM futures_trades_realtime
            UNION ALL SELECT 'orderbook_snapshot', COUNT(*)::bigint FROM orderbook_snapshot
            UNION ALL SELECT 'liquidations_realtime', COUNT(*)::bigint FROM liquidations_realtime
            UNION ALL SELECT 'scalp_signal_snapshot', COUNT(*)::bigint FROM scalp_signal_snapshot
            """
        )
    lines = [
        "# HELP coinalyze_heartbeat_lag_seconds Seconds since service heartbeat.",
        "# TYPE coinalyze_heartbeat_lag_seconds gauge",
    ]
    for row in heartbeats:
        status_ok = 1 if row["status"] == "ok" else 0
        lines.append(
            f'coinalyze_heartbeat_lag_seconds{{service="{row["service"]}"}} {float(row["lag_seconds"]):.3f}'
        )
        lines.append(f'coinalyze_service_ok{{service="{row["service"]}"}} {status_ok}')
    lines.extend(
        [
            "# HELP coinalyze_symbol_snapshot_lag_seconds Seconds since latest metrics snapshot per symbol.",
            "# TYPE coinalyze_symbol_snapshot_lag_seconds gauge",
        ]
    )
    for row in latest:
        lines.append(
            f'coinalyze_symbol_snapshot_lag_seconds{{symbol="{row["symbol"]}"}} {float(row["lag_seconds"]):.3f}'
        )
    lines.extend(
        [
            "# HELP coinalyze_table_rows Current row count for key realtime tables.",
            "# TYPE coinalyze_table_rows gauge",
        ]
    )
    for row in counts:
        lines.append(f'coinalyze_table_rows{{table="{row["table_name"]}"}} {int(row["rows"])}')

    scalp_detail = next((row["detail"] for row in heartbeats if row["service"] == "scalp"), None)
    scalp_values = _parse_heartbeat_detail(scalp_detail)
    metric_keys = {
        "liq_dropped": "coinalyze_scalp_liquidations_dropped_total",
        "trade_dropped_buckets": "coinalyze_scalp_tradestore_dropped_buckets_total",
        "trade_dropped_trades": "coinalyze_scalp_tradestore_dropped_trades_total",
        "binance_book_stale": "coinalyze_scalp_binance_book_stale_total",
        "binance_reconnects": "coinalyze_scalp_binance_book_reconnect_total",
        "trade_buckets_rt": "coinalyze_scalp_tradestore_realtime_buckets",
        "trade_buckets_minute": "coinalyze_scalp_tradestore_minute_buckets",
    }
    lines.extend(
        [
            "# HELP coinalyze_scalp_runtime_value Runtime values published by scalp heartbeat detail.",
            "# TYPE coinalyze_scalp_runtime_value gauge",
        ]
    )
    for key, metric_name in metric_keys.items():
        if key in scalp_values:
            lines.append(f"{metric_name} {scalp_values[key]:.0f}")
    return Response("\n".join(lines) + "\n", media_type="text/plain; version=0.0.4")


# OF-1 · EL DATO DEL ORDER-FLOW (campana 140). La logica vive en app/orderflow_lectura.py; aqui solo se rechaza lo
# que no se reconoce y un parametro imposible se traduce a 422 con su motivo, nunca a un recorte en silencio.
async def _orderflow(
    request: Request, conocidos: tuple[str, ...], lectura: Callable[..., Any], **parametros: Any
) -> dict[str, Any]:
    rechaza_parametros_desconocidos(request, conocidos)
    try:
        async with app.state.pool.acquire() as conn:
            respuesta = await lectura(conn, **parametros)
    except orderflow_lectura.Peticion as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return {**respuesta, "as_of": _utc_iso(datetime.now(UTC))}


@app.get("/api/orderflow/referencia")
async def orderflow_referencia(request: Request) -> dict[str, Any]:
    return await _orderflow(request, (), orderflow_lectura.referencia)


FOOTPRINT_TIEMPO_AGOTADO = "la consulta paso de 20 s: pide menos velas o un marco menor"


@app.get("/api/orderflow/footprint")
async def orderflow_footprint(
    request: Request,
    symbol: str,
    desde: str | None = None,
    hasta: str | None = None,
    marco: str = "1m",
    paso: str | None = None,
    venues: str | None = None,
    unidad: str | None = None,
) -> dict[str, Any]:
    # REMATE 3 (148): ETH 1d dio «HTTP 500» (medido por el operador el 2026-11-03): la consulta paso del statement_timeout
    # de 20 s (app/db.py) y asyncpg la cancelo. Un tiempo agotado no es un fallo del servidor: 503 con su porque.
    try:
        return await _orderflow(
            request, ("symbol", "desde", "hasta", "marco", "paso", "venues", "unidad"), orderflow_lectura.footprint,
            symbol=symbol, desde=desde, hasta=hasta, marco=marco, paso=paso, venues=venues, unidad=unidad,
        )
    except asyncpg.QueryCanceledError as exc:
        raise HTTPException(status_code=503, detail=FOOTPRINT_TIEMPO_AGOTADO) from exc


@app.get("/api/orderflow/perfil")
async def orderflow_perfil(
    request: Request,
    symbol: str,
    desde: str | None = None,
    hasta: str | None = None,
    paso: str | None = None,
    venues: str | None = None,
    unidad: str | None = None,
) -> dict[str, Any]:
    return await _orderflow(
        request, ("symbol", "desde", "hasta", "paso", "venues", "unidad"), orderflow_lectura.perfil,
        symbol=symbol, desde=desde, hasta=hasta, paso=paso, venues=venues, unidad=unidad,
    )


@app.get("/api/orderflow/cinta")
async def orderflow_cinta(
    request: Request,
    symbol: str,
    venues: str | None = None,
    min_usd: str | None = None,
    minutos: Annotated[int, Query(ge=1, le=2880)] = 60,
    limit: Annotated[int, Query(ge=1, le=1000)] = 200,
) -> dict[str, Any]:
    return await _orderflow(
        request, ("symbol", "venues", "min_usd", "minutos", "limit"), orderflow_lectura.cinta,
        symbol=symbol, venues=venues, min_usd=min_usd, minutos=minutos, limit=limit,
    )


@app.get("/api/orderflow/grandes")
async def orderflow_grandes(
    request: Request,
    symbol: str,
    desde: str | None = None,
    hasta: str | None = None,
    venues: str | None = None,
    limit: Annotated[int, Query(ge=1, le=5000)] = 500,
) -> dict[str, Any]:
    return await _orderflow(
        request, ("symbol", "desde", "hasta", "venues", "limit"), orderflow_lectura.grandes,
        symbol=symbol, desde=desde, hasta=hasta, venues=venues, limit=limit,
    )


@app.get("/api/orderflow/cobertura")
async def orderflow_cobertura(
    request: Request,
    symbol: str,
    desde: str | None = None,
    hasta: str | None = None,
    venues: str | None = None,
) -> dict[str, Any]:
    return await _orderflow(
        request, ("symbol", "desde", "hasta", "venues"), orderflow_lectura.cobertura,
        symbol=symbol, desde=desde, hasta=hasta, venues=venues,
    )


# OF-3 · LOS PERFILES (campana 143): el perfil de cada sesion y su compuesto, el TPO y el VWAP de la sesion con sus
# bandas. Solo se anaden rutas; la logica, en app/orderflow_lectura.py, y aqui, como en OF-1, se rechaza lo desconocido.
@app.get("/api/orderflow/sesiones")
async def orderflow_sesiones(
    request: Request,
    symbol: str,
    desde: str | None = None,
    hasta: str | None = None,
    sesion: str | None = None,
    paso: str | None = None,
    venues: str | None = None,
    unidad: str | None = None,
) -> dict[str, Any]:
    return await _orderflow(
        request, ("symbol", "desde", "hasta", "sesion", "paso", "venues", "unidad"), orderflow_lectura.sesiones,
        symbol=symbol, desde=desde, hasta=hasta, sesion=sesion, paso=paso, venues=venues, unidad=unidad,
    )


@app.get("/api/orderflow/tpo")
async def orderflow_tpo(
    request: Request,
    symbol: str,
    desde: str | None = None,
    hasta: str | None = None,
    sesion: str | None = None,
    paso: str | None = None,
    venues: str | None = None,
) -> dict[str, Any]:
    return await _orderflow(
        request, ("symbol", "desde", "hasta", "sesion", "paso", "venues"), orderflow_lectura.tpo,
        symbol=symbol, desde=desde, hasta=hasta, sesion=sesion, paso=paso, venues=venues,
    )


@app.get("/api/orderflow/vwap")
async def orderflow_vwap(
    request: Request,
    symbol: str,
    desde: str | None = None,
    hasta: str | None = None,
    marco: str = "1m",
    sesion: str | None = None,
    venues: str | None = None,
) -> dict[str, Any]:
    return await _orderflow(
        request, ("symbol", "desde", "hasta", "marco", "sesion", "venues"), orderflow_lectura.vwap,
        symbol=symbol, desde=desde, hasta=hasta, marco=marco, sesion=sesion, venues=venues,
    )


# OF-5a · LOS INDICADORES (campana 146): las series de 5 min de Coinalyze y las liquidaciones sueltas en la ventana y el
# marco del footprint, y la ORDEN AGREGADA de la cinta (vivo: solo lo nuevo). Solo se anaden rutas; la logica, en
# app/orderflow_lectura.py, y aqui, como en OF-1, se rechaza lo desconocido.
@app.get("/api/orderflow/indicadores")
async def orderflow_indicadores(
    request: Request,
    symbol: str,
    desde: str | None = None,
    hasta: str | None = None,
    marco: str = "1m",
) -> dict[str, Any]:
    return await _orderflow(
        request, ("symbol", "desde", "hasta", "marco"), orderflow_lectura.indicadores,
        symbol=symbol, desde=desde, hasta=hasta, marco=marco,
    )


@app.get("/api/orderflow/ordenes")
async def orderflow_ordenes(
    request: Request,
    symbol: str,
    venues: str | None = None,
    min_usd: str | None = None,
    desde: str | None = None,
    hasta: str | None = None,
    limit: Annotated[int, Query(ge=1, le=1000)] = 200,
) -> dict[str, Any]:
    return await _orderflow(
        request, ("symbol", "venues", "min_usd", "desde", "hasta", "limit"), orderflow_lectura.ordenes,
        symbol=symbol, venues=venues, min_usd=min_usd, desde=desde, hasta=hasta, limit=limit,
    )


# T41 PR-3a · las lecturas de «orden grande» (barra Ahora y Zona, matriz de tamanos, tabla spot), cada una con su edad
# y su estado. Solo se anaden rutas; la logica, en app/orderflow_lectura.py, y aqui, como en OF-1, se rechaza lo
# desconocido. dias y horas se validan alli: el 422 dice el tope.
@app.get("/api/orderflow/grandes-ahora")
async def orderflow_grandes_ahora(request: Request, symbol: str) -> dict[str, Any]:
    return await _orderflow(request, ("symbol",), orderflow_lectura.grandes_ahora, symbol=symbol)


# F2 PR 10 (T30b) · la posicion abierta que publica el bot; la logica y la lista blanca, en app/posicion.py. Pasa por el
# mismo middleware que todo /api/* (token interno y lista de origenes) y sale con Cache-Control: no-store.
@app.get("/api/posicion")
async def posicion_abierta(request: Request) -> dict[str, Any]:
    rechaza_parametros_desconocidos(request, ())
    async with app.state.pool.acquire() as conn:
        return await posicion.posicion(conn)


@app.get("/api/orderflow/grandes-zona")
async def orderflow_grandes_zona(
    request: Request,
    symbol: str,
    desde: str | None = None,
    hasta: str | None = None,
    paso: str | None = None,
) -> dict[str, Any]:
    return await _orderflow(
        request, ("symbol", "desde", "hasta", "paso"), orderflow_lectura.grandes_zona,
        symbol=symbol, desde=desde, hasta=hasta, paso=paso,
    )


@app.get("/api/orderflow/tamanos")
async def orderflow_tamanos(request: Request, symbol: str, dias: int = 7) -> dict[str, Any]:
    return await _orderflow(request, ("symbol", "dias"), orderflow_lectura.tamanos, symbol=symbol, dias=dias)


@app.get("/api/orderflow/grandes-spot")
async def orderflow_grandes_spot(request: Request, symbol: str, horas: int = 24) -> dict[str, Any]:
    return await _orderflow(request, ("symbol", "horas"), orderflow_lectura.grandes_spot, symbol=symbol, horas=horas)


# T41 PR-3b · la capa «ordenes grandes» del footprint: mismas reglas de ventana, marco, paso y venues que
# /api/orderflow/footprint, para superponerla celda a celda. Un tiempo agotado, 503 como el footprint.
@app.get("/api/orderflow/grandes-capa")
async def orderflow_grandes_capa(
    request: Request,
    symbol: str,
    desde: str | None = None,
    hasta: str | None = None,
    marco: str = "1m",
    paso: str | None = None,
    venues: str | None = None,
) -> dict[str, Any]:
    try:
        return await _orderflow(
            request, ("symbol", "desde", "hasta", "marco", "paso", "venues"), orderflow_lectura.grandes_capa,
            symbol=symbol, desde=desde, hasta=hasta, marco=marco, paso=paso, venues=venues,
        )
    except asyncpg.QueryCanceledError as exc:
        raise HTTPException(status_code=503, detail=FOOTPRINT_TIEMPO_AGOTADO) from exc


# OF-4a · EL DATO DEL LIBRO (campana 144): la foto agregada de un rango (el mapa de liquidez) y el libro VIVO por
# websocket (la escalera). La logica vive en app/libro_lectura.py; aqui, como en OF-1, se rechaza lo desconocido y un
# parametro imposible es 422 con su motivo.
@app.get("/api/libro/referencia")
async def libro_referencia(request: Request) -> dict[str, Any]:
    return await _orderflow(request, (), libro_lectura.referencia)


@app.get("/api/libro/fotos")
async def libro_fotos(
    request: Request,
    symbol: str,
    desde: str | None = None,
    hasta: str | None = None,
    venues: str | None = None,
    paso: str | None = None,
    cada: Annotated[int | None, Query(ge=1, le=86400)] = None,
) -> dict[str, Any]:
    return await _orderflow(
        request, ("symbol", "desde", "hasta", "venues", "paso", "cada"), libro_lectura.fotos,
        symbol=symbol, desde=desde, hasta=hasta, venues=venues, paso=paso, cada=cada,
    )


@app.get("/api/libro/mapa")
async def libro_mapa(
    request: Request,
    symbol: str,
    desde: str | None = None,
    hasta: str | None = None,
    marco: str = "1m",
    paso: str | None = None,
    venues: str | None = None,
    estadistica: str = "media",
) -> dict[str, Any]:
    return await _orderflow(
        request, ("symbol", "desde", "hasta", "marco", "paso", "venues", "estadistica"), libro_lectura.mapa,
        symbol=symbol, desde=desde, hasta=hasta, marco=marco, paso=paso, venues=venues, estadistica=estadistica,
    )


# 151-A · la capa HONDA del libro (libro_honda), aparte de lo vivo.
@app.get("/api/libro/honda")
async def libro_honda(
    request: Request,
    symbol: str,
    venues: str | None = None,
    desde: str | None = None,
    hasta: str | None = None,
) -> dict[str, Any]:
    return await _orderflow(
        request, ("symbol", "venues", "desde", "hasta"), libro_lectura.honda,
        symbol=symbol, venues=venues, desde=desde, hasta=hasta,
    )


# T30a (fase 2, PR 9) · los derivados en vivo: la ruta vive en app/derivados_lectura.py.
app.include_router(derivados_lectura.router)


@app.get("/api/libro/cobertura")
async def libro_cobertura(
    request: Request,
    symbol: str,
    desde: str | None = None,
    hasta: str | None = None,
    venues: str | None = None,
) -> dict[str, Any]:
    return await _orderflow(
        request, ("symbol", "desde", "hasta", "venues"), libro_lectura.cobertura,
        symbol=symbol, desde=desde, hasta=hasta, venues=venues,
    )


def websocket_prohibido(websocket: WebSocket) -> str | None:
    """El middleware http de arriba NO corre en un websocket: el token interno y la lista de origenes se miran aqui."""
    if not SETTINGS.API_INTERNAL_TOKEN:
        return "API_INTERNAL_TOKEN is not configured"
    if not client_ip_allowed(websocket):  # type: ignore[arg-type] - lee .client y .headers, que los dos tienen
        return "Forbidden source address"
    if not valid_internal_token(websocket):  # type: ignore[arg-type]
        return "Forbidden"
    return None


@app.websocket("/api/libro/vivo")
async def libro_vivo(websocket: WebSocket) -> None:
    await libro_lectura.vivo(websocket, app.state.pool, SETTINGS.pg_dsn, websocket_prohibido(websocket))


# OF-4b (campana 145) · el libro VIVO por GET, para cuando el websocket no pasa (el nginx de 140 no lleva Upgrade): lo
# ultimo que la API oyo del relevo, sin tocar la base por peticion; los parametros, los del websocket. La pantalla lo
# sondea cada segundo.
@app.get("/api/libro/ultimo")
async def libro_ultimo(
    request: Request,
    symbol: str,
    venues: str | None = None,
    paso: str | None = None,
    niveles: str | None = None,
) -> dict[str, Any]:
    rechaza_parametros_desconocidos(request, ("symbol", "venues", "paso", "niveles"))
    q = {k: v for k, v in (("symbol", symbol), ("venues", venues), ("paso", paso), ("niveles", niveles)) if v}
    try:
        respuesta = await libro_lectura.ultimo(app.state.pool, SETTINGS.pg_dsn, q)
    except orderflow_lectura.Peticion as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return {**respuesta, "as_of": _utc_iso(datetime.now(UTC))}


# OF-1 · lo que late y se INFORMA sin degradar el status global en esta campana. Sigue gobernado -sale en
# governed_services con su umbral, asi que K05 lo ve como a cualquiera- pero su fallo no pone degraded. OF-4a (campana
# 144) anade el latido del libro, por lo mismo: un venue sin libro no tumba la API.
HEALTHZ_INFORMATIVOS = ("orderflow", "libro", "derivados")  # T30a (PR 9): un exchange callado tampoco
# Fase 1, PR 3 (T5 A): el latido del vigia de 140 es la fila 'vigia' de bot_estado, que escribe cada pasada (cada 5 min).
# Se publica como informativo y nada mas: ni pone degraded, ni entra en governed_services (el smoke del despliegue no lo
# juzga: un vigia parado no puede cerrar un despliegue). Edad maxima, aqui y solo aqui (P5): tres pasadas perdidas.
VIGIA_MAX_AGE_S = 900.0


async def latido_vigia(conn) -> dict[str, Any]:
    """La entrada 'vigia' de informative_services. Sin fila: «ausente»; si no se puede leer: «sin_leer»."""
    try:
        lag = await conn.fetchval("SELECT EXTRACT(EPOCH FROM now()-ts)::float8 FROM bot_estado WHERE clave = 'vigia'")
    except asyncpg.PostgresError as e:
        return {"service": "vigia", "status": "sin_leer", "lag_seconds": None, "max_age_seconds": VIGIA_MAX_AGE_S,
                "failing": True, "detail": type(e).__name__}
    if lag is None:
        return {"service": "vigia", "status": "ausente", "lag_seconds": None, "max_age_seconds": VIGIA_MAX_AGE_S, "failing": True}
    lag = float(lag)
    return {"service": "vigia", "status": "ok" if lag <= VIGIA_MAX_AGE_S else "stale", "lag_seconds": lag,
            "max_age_seconds": VIGIA_MAX_AGE_S, "failing": lag > VIGIA_MAX_AGE_S}


@app.get("/api/healthz")
async def health() -> dict[str, Any]:
    # 'required' dice que servicios tienen que EXISTIR. No dice cuales se vigilan:
    # eso se deriva de pipeline_heartbeat mas abajo, porque un latido que no esta
    # en esta lista es exactamente un colector que puede morir en silencio.
    required = healthz_required_max_ages()
    async with app.state.pool.acquire() as conn:
        await conn.fetchval("SELECT 1")
        await heartbeat(conn, "api")
        heartbeats = await conn.fetch(
            "SELECT service,updated_at,status,detail,release,"
            "EXTRACT(EPOCH FROM now()-updated_at)::float8 AS lag_seconds "
            "FROM pipeline_heartbeat ORDER BY service"
        )
        latest = await conn.fetch(
            """
            SELECT symbol,MAX(ts) AS latest_snapshot,
                   EXTRACT(EPOCH FROM now()-MAX(ts))::float8 AS lag_seconds
            FROM metrics_snapshot GROUP BY symbol ORDER BY symbol
            """
        )
        vigia = await latido_vigia(conn)
    services = records(heartbeats)
    releases: dict[str, list[str]] = {}
    for row in services:
        releases.setdefault(row.pop("release", None) or "sin_release", []).append(row["service"])
    by_service = {str(row["service"]): row for row in heartbeats}
    # Todo lo que late se vigila; ademas, lo de 'required' tiene que estar.
    thresholds = {
        service: heartbeat_max_age(service, required) for service in by_service
    }
    thresholds.update(required)
    missing_services = sorted(set(required) - set(by_service))
    informativos = sorted(s for s in thresholds if s.split(":", 1)[0] in HEALTHZ_INFORMATIVOS)
    degraded = bool(
        required_heartbeat_failures(
            heartbeats, {s: t for s, t in thresholds.items() if s not in informativos}
        )
    )
    latest_by_symbol = {str(row["symbol"]): row for row in latest}
    missing_symbols = sorted(set(SETTINGS.SYMBOLS) - set(latest_by_symbol))
    if missing_symbols or any(float(row["lag_seconds"]) > EDADES_MAX_S["metrics_snapshot"] for row in latest):
        degraded = True
    return {
        "status": "degraded" if degraded else "ok",
        # K08 · a que base esta enganchado lo que corre. Se lee UNA vez, al abrir el pool
        # (db.py create_pool) y ANTES de la primera escritura; aqui solo se publica. Sin
        # esto, un despliegue mal apuntado escribe igual y no se distingue de uno bueno.
        # No gatea el status: decir donde estas es una cosa y estar sano es otra.
        "database": db_identity(),
        "missing_services": missing_services,
        "missing_symbols": missing_symbols,
        "governed_services": sorted(thresholds),
        "informative_services": [
            {
                "service": s,
                "status": by_service[s]["status"],
                "lag_seconds": by_service[s]["lag_seconds"],
                "max_age_seconds": thresholds[s],
                "failing": bool(required_heartbeat_failures([by_service[s]], {s: thresholds[s]})),
            }
            for s in informativos
        ]
        + [vigia],
        "services": services,
        "releases": releases,
        "symbols": records(latest),
    }


async def stream_generator(request: Request) -> AsyncIterator[bytes]:
    while not await request.is_disconnected():
        try:
            async with app.state.pool.acquire() as conn:
                rows = await conn.fetch(
                    """
                    SELECT DISTINCT ON (symbol) symbol,ts,last_px,
                      buy_vol_usd-sell_vol_usd AS delta_5s,
                      inst_buy_usd-inst_sell_usd AS whale_delta_5s,
                      trade_count
                    FROM spot_trades_realtime
                    WHERE exchange='combined' AND venue_count=2 AND ts >= now()-interval '30 seconds'
                    ORDER BY symbol,ts DESC
                    """
                )
                scalp = await conn.fetch(
                    """
                    SELECT DISTINCT ON (symbol) symbol,ts,last_px,
                      buy_vol_usd-sell_vol_usd AS fut_delta_5s,
                      large_buy_usd-large_sell_usd AS large_delta_5s,
                      trade_count
                    FROM futures_trades_realtime
                    WHERE exchange='combined' AND venue_count=2 AND ts >= now()-interval '30 seconds'
                    ORDER BY symbol,ts DESC
                    """
                )
                books = await conn.fetch(
                    """
                    SELECT DISTINCT ON (symbol) symbol,ts,spread_bps,imbalance_l5
                    FROM orderbook_snapshot
                    WHERE exchange='combined' AND venue_count=2 AND ts >= now()-interval '30 seconds'
                    ORDER BY symbol,ts DESC
                    """
                )
                payload = {
                    "type": "tick",
                    "rows": records(rows),
                    "scalp": records(scalp),
                    "books": records(books),
                }
            yield b"data: " + orjson.dumps(payload) + b"\n\n"
        except Exception:
            LOGGER.exception("sse_iteration_failed")
            yield b'event: status\ndata: {"status":"degraded"}\n\n'
        await asyncio.sleep(3)


@app.get("/api/stream")
async def stream(request: Request) -> StreamingResponse:
    return StreamingResponse(
        stream_generator(request),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@app.get("/api/mesa/decide")
async def mesa_decide(symbol: str, frame: str = "scalp") -> dict[str, Any]:
    """DECIDE, servido ya decidido. Ver el bloque de `ai_context.build_mesa_decide`.

    EL HORIZONTE VA APARTE Y LO DICE. `scalp_persistence` es un agregado de 30 dias con su
    propio `as_of` y su propia cache de 5 min: meterlo dentro del corte de `build_mesa_decide`
    le borraria su ventana, que es justo lo que hace falta para no volver a escribir un
    horizonte a mano -el defecto que D1 midio y que K90 vigila-. Asi que entra declarado con
    `outside_cut: true` y con el `as_of` del CALCULO, no el de la peticion.
    """
    selected = validate_symbol(symbol)
    if frame not in MESA_FRAME_HORIZON:
        raise HTTPException(
            status_code=422,
            detail=f"frame must be one of: {', '.join(MESA_FRAME_HORIZON)}",
        )
    async with app.state.pool.acquire() as conn:
        payload = await build_mesa_decide(conn, selected, frame=frame)
        persistencia = await scalp_persistence(conn, selected)
    # EL HORIZONTE ES LA PERSISTENCIA DE LA SENAL DE CORTO, asi que en un marco que no es
    # scalp va donde va el resto de la lectura del scalp: en `lectura_scalp`. Poner «mediana 1
    # min · p90 3 min» bajo el DECIDE de LARGO seria la misma mentira que esta corrigiendo R1,
    # y ademas la mas facil de creer, porque es una cifra medida.
    destino = payload["lectura_scalp"] if "lectura_scalp" in payload else payload["decide"]
    destino["horizon"] = {
        "value": persistencia.get("etiqueta") if persistencia.get("available") else None,
        "source_key": "scalp_persistence.etiqueta",
        # CERO EPISODIOS NO ES UN HORIZONTE DE CERO. Si no se pudo medir, sale el motivo.
        "status": "ok" if persistencia.get("available") else "ausente",
        "motivo": persistencia.get("motivo"),
        "outside_cut": True,
        "as_of": persistencia.get("as_of"),
        "dias": persistencia.get("dias"),
        "mediana_min": persistencia.get("mediana_min"),
        "p90_min": persistencia.get("p90_min"),
    }
    return payload


@app.get("/api/mesa/entradas")
async def mesa_entradas(request: Request, symbol: str) -> dict[str, Any]:
    """LA VISTA ENTRADAS DE LA MESA (campana 137, E2): lo que esa pantalla pinta para UN activo,
    con UN as_of. Planes apuntados antes de saber como acaban, la palabra de DECIDE que acompana
    a cada perfil y lo que significa para un plan. Ver app/entradas/vista.py.

    NO sirve ninguna fraccion ni tasa de aciertos: pasa por la misma red que /api/entradas.
    """
    rechaza_parametros_desconocidos(request, ("symbol",))
    selected = validate_symbol(symbol)
    async with app.state.pool.acquire() as conn:
        return await entradas_vista.construir(
            conn, symbol=selected, activo=WS_SYMBOL_MAP[selected],
            palabra_de_decide=build_mesa_decide,
        )


@app.get("/api/flujo/neto")
async def flujo_neto_ruta(
    request: Request, symbol: str, rango: str | None = None, desde: str | None = None,
) -> dict[str, Any]:
    return await _orderflow(request, ("symbol", "rango", "desde"), flujo_neto.neto,
                            symbol=symbol, rango=rango, desde=desde)


@app.get("/api/estructura/cerrada")
async def estructura_cerrada_endpoint(
    request: Request, symbol: str, tf: str = "15m,4h", n: Annotated[int, Query(ge=1, le=20)] = 3,
) -> dict[str, Any]:
    rechaza_parametros_desconocidos(request, ("symbol", "tf", "n"))
    selected = validate_symbol(estructura_cerrada.POR_ACTIVO.get(symbol, symbol))
    async with app.state.pool.acquire() as conn:
        ahora = await resolve_matrix_as_of(conn)
        return await estructura_cerrada.leer(conn, selected, tf, n, ahora)


@app.get("/mesa")
async def mesa() -> FileResponse:
    """LA MESA DE OPERACION, tambien en la ruta donde nacio (campana 130).

    Desde la campana 133 la mesa es la PUERTA y la sirve `/`, aqui abajo. Esta ruta se queda y
    sirve los MISMOS bytes: hay marcadores, auditorias y una red (K102) que la abren por `/mesa`.
    """
    return FileResponse(STATIC_DIR / "mesa.html")


@app.get("/panel")
async def panel() -> FileResponse:
    """EL PANEL VIEJO, que hasta la campana 133 servia `/`. El mismo fichero en otra puerta."""
    return FileResponse(STATIC_DIR / "index.html")


@app.get("/flujo")
async def flujo() -> FileResponse:
    """EL FOOTPRINT (campana 142, OF-2): por vela y nivel de precio, el volumen del agresor vendedor y comprador, el
    delta, los desequilibrios, el POC y la value area. La pinta static/flujo.html desde /api/orderflow/footprint."""
    return FileResponse(STATIC_DIR / "flujo.html")


@app.get("/espacio")
async def espacio() -> FileResponse:
    """EL ESPACIO (campana OF-6b, OF-6 segunda parte): 1, 2 o 4 marcos de /flujo a la vez, cada uno con su activo, su
    marco temporal y su raton y teclado; la disposicion y la vista de cada marco, en el hash. La pinta
    static/espacio.html con static/espacio/; /flujo es la unica ruta que se deja enmarcar (y solo por el mismo origen)."""
    return FileResponse(STATIC_DIR / "espacio.html")


@app.get("/libro")
async def libro() -> FileResponse:
    """EL LIBRO (campana 145, OF-4b): la escalera en vivo y el mapa de liquidez de BTC, ETH y SOL. La pinta
    static/libro.html con la historia de /api/libro/fotos y el vivo del websocket /api/libro/vivo o, si no pasa,
    /api/libro/ultimo cada segundo."""
    return FileResponse(STATIC_DIR / "libro.html")


@app.get("/")
async def index() -> FileResponse:
    """LA PUERTA ES LA MESA (campana 133; lo decidio el operador por delegacion de Alejandro).

    El panel viejo sigue entero en `/panel`, y desde cada pantalla se llega a la otra con un
    enlace a la vista. `index` conserva el nombre: es la funcion de la raiz, no la de un fichero.
    """
    return FileResponse(STATIC_DIR / "mesa.html")


app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")
