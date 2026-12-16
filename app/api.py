from __future__ import annotations

import asyncio
import hmac
import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager, suppress
from datetime import datetime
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
from app.db import (
    EDADES_MAX_S,
    create_pool,
    db_identity,
    healthz_required_max_ages,
    heartbeat,
    heartbeat_max_age,
    required_heartbeat_failures,
)
from app.entradas import resultados as entradas_resultados
from app.entradas import ruta as entradas_ruta
from app.entradas import vista as entradas_vista
from app.logging_setup import configure_logging
from app.rutas import contexto as rutas_contexto
from app.rutas import estructura as rutas_estructura
from app.rutas import libro as rutas_libro
from app.rutas import orderflow as rutas_orderflow
from app.rutas import scalp as rutas_scalp
from app.rutas import senales as rutas_senales
from app.rutas import series as rutas_series
from app.rutas.comun import (
    SETTINGS,
    rechaza_parametros_desconocidos,
    records,
    scalp_persistence,
    validate_symbol,
)
from app.scalp_logic import (
    feed_quality_view,
)

LOGGER = logging.getLogger(__name__)
configure_logging(SETTINGS.LOG_LEVEL)
STATIC_DIR = Path(__file__).resolve().parent.parent / "static"
if not STATIC_DIR.is_dir():
    # un despliegue que instale el paquete en el venv (lo hacia el guion retirado en
    # D-03) deja en site-packages una copia sin static/. Al importarse de ahi, resolver contra
    # el WorkingDirectory del servicio en vez de reventar en el mount.
    STATIC_DIR = Path.cwd() / "static"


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


app.include_router(rutas_estructura.router)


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
