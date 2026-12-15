from __future__ import annotations

import asyncio
import hmac
import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager, suppress
from datetime import UTC, date, datetime, timedelta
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

from app import derivados_lectura, libro_lectura, posicion
from app.ai_context import (
    MESA_FRAME_HORIZON,
    build_ai_context,
    build_ai_symbol_context,
    build_mesa_decide,
    normalize_profile,
)
from app.config import (
    WS_SYMBOL_MAP,
)
from app.daily_agg import (
    DAILY_VERDICT_LOGIC_VERSION,
    DAILY_VERDICT_OUTCOME_VERSION,
)
from app.data_gaps import (
    coverage_entry,
    declared_gap_windows,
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
from app.interpretation import evaluate_setups
from app.logging_setup import configure_logging
from app.metrics import session_bounds
from app.rango import estructura_de_rango
from app.rutas import contexto as rutas_contexto
from app.rutas import libro as rutas_libro
from app.rutas import orderflow as rutas_orderflow
from app.rutas import scalp as rutas_scalp
from app.rutas import senales as rutas_senales
from app.rutas import series as rutas_series
from app.rutas.comun import (
    GAP_STATUS_CLEAN,
    GAP_STATUS_DECLARED,
    GAP_STATUS_NO_DATA,
    SETTINGS,
    _utc_iso,
    daily_data,
    declara_ventana,
    latest_snapshot,
    mask_gapped_series_rows,
    rechaza_parametros_desconocidos,
    records,
    scalp_persistence,
    validate_symbol,
    ventana_pedida,
)
from app.scalp_logic import (
    HYPOTHESES,
    PROFILE_WINDOWS,
    TRADING_PROFILES,
    compute_scalp_summary,
    delta_matrix,
    divergence_scan,
    feed_quality_view,
    hypothesis_evidence,
    level_breakout,
    market_memory,
    market_structure,
    price_barriers,
    profile_view,
    range_validate,
    reference_levels,
    resolve_matrix_as_of,
    scalp_context,
    setup_confirmation_bundle,
    structure_detail,
    swing_score,
    trend_matrix,
    volume_profile,
    wyckoff_context,
    zone_analysis,
)
from app.setups import DIRECTIONS, SETUP_LABELS, build_setup_context, split_hypothesis

LOGGER = logging.getLogger(__name__)
configure_logging(SETTINGS.LOG_LEVEL)
STATIC_DIR = Path(__file__).resolve().parent.parent / "static"
if not STATIC_DIR.is_dir():
    # un despliegue que instale el paquete en el venv (lo hacia el guion retirado en
    # D-03) deja en site-packages una copia sin static/. Al importarse de ahi, resolver contra
    # el WorkingDirectory del servicio en vez de reventar en el mount.
    STATIC_DIR = Path.cwd() / "static"
# Los dos intervalos con buy_volume y con historia util: 4h llega a ~300 dias y 5min a ~9.
DELTA_PROFILE_INTERVALS = {"4hour", "5min"}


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


@app.get("/api/symbols")
async def symbols() -> list[dict[str, str]]:
    return [{"symbol": symbol, "asset": WS_SYMBOL_MAP[symbol]} for symbol in SETTINGS.SYMBOLS]


# Fase 2, PR 25 (T16b) · las series de mercado (velas, cvd, oi, liquidaciones, whale): viven en app/rutas/series.py.
app.include_router(rutas_series.router)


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


app.include_router(rutas_scalp.router)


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


@app.get("/api/structure-detail")
async def structure_detail_endpoint(symbol: str) -> dict[str, Any]:
    selected = validate_symbol(symbol)
    async with app.state.pool.acquire() as conn:
        return await structure_detail(conn, selected)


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


app.include_router(rutas_senales.router)
app.include_router(rutas_contexto.router)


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


# Fase 2, PR 25 (T16b) · las GET de /api/orderflow/*: viven en app/rutas/orderflow.py.
app.include_router(rutas_orderflow.router)


# F2 PR 10 (T30b) · la posicion abierta que publica el bot; la logica y la lista blanca, en app/posicion.py. Pasa por el
# mismo middleware que todo /api/* (token interno y lista de origenes) y sale con Cache-Control: no-store.
@app.get("/api/posicion")
async def posicion_abierta(request: Request) -> dict[str, Any]:
    rechaza_parametros_desconocidos(request, ())
    async with app.state.pool.acquire() as conn:
        return await posicion.posicion(conn)


# Fase 2, PR 25 (T16b) · las GET de /api/libro/*: viven en app/rutas/libro.py (el websocket, aqui abajo).
app.include_router(rutas_libro.router)


# T30a (fase 2, PR 9) · los derivados en vivo: la ruta vive en app/derivados_lectura.py.
app.include_router(derivados_lectura.router)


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
