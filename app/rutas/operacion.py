"""Las rutas de operacion, salud, ia y mesa (fase 2, PR 27 · T16c), movidas de app/api.py sin cambiar ninguna
respuesta: /api/symbols, /api/entradas, /api/quality/feeds, /api/ai/context, /api/ai/context/bundle, /api/ai/profiles,
/metrics, /api/posicion, /api/healthz, /api/stream, /api/mesa/decide y /api/mesa/entradas. app/api.py las monta con
include_router; las paginas, en app/rutas/paginas.py."""

from __future__ import annotations

import asyncio
import logging
import re
from collections.abc import AsyncIterator
from datetime import UTC, datetime
from typing import Annotated, Any

import asyncpg
import orjson
from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.responses import Response, StreamingResponse

from app import conexiones, posicion
from app.ai_context import (
    MESA_FRAME_HORIZON,
    build_ai_context,
    build_ai_symbol_context,
    build_mesa_decide,
    normalize_profile,
)
from app.config import WS_SYMBOL_MAP
from app.db import (
    EDADES_MAX_S,
    db_identity,
    healthz_required_max_ages,
    heartbeat,
    heartbeat_max_age,
    required_heartbeat_failures,
)
from app.entradas import reglamento
from app.entradas import ruta as entradas_ruta
from app.entradas import vista as entradas_vista
from app.rutas.comun import (
    SETTINGS,
    rechaza_parametros_desconocidos,
    records,
    scalp_persistence,
    validate_symbol,
)
from app.scalp_logic import feed_quality_view, liquidation_burst

# el logger de app/api.py, donde vivia /api/stream: la linea de sse_iteration_failed sale con el mismo nombre
LOGGER = logging.getLogger("app.api")
router = APIRouter()


@router.get("/api/symbols")
async def symbols() -> list[dict[str, str]]:
    return [{"symbol": symbol, "asset": WS_SYMBOL_MAP[symbol]} for symbol in SETTINGS.SYMBOLS]


@router.get("/api/entradas")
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
        symbol = validate_symbol(symbol)
    if version is not None:
        try:
            admitidas = [v["version"] for v in reglamento.cargar_valido()["versiones"]]  # tambien las retiradas
        except Exception:  # noqa: BLE001 - un reglamento que no valida lo cuenta la respuesta, con su motivo
            admitidas = [version]
        if version not in admitidas:
            raise HTTPException(status_code=422, detail=f"version debe ser una de: {', '.join(admitidas)}")
    async with request.app.state.pool.acquire() as conn:
        return await entradas_ruta.construir(
            conn, lado=lado, desde=desde, hasta=hasta, version=version, symbol=symbol,
            limite=limite, foto=foto,
        )


@router.get("/api/quality/feeds")
async def quality_feeds(request: Request, symbol: str) -> dict[str, Any]:
    """Calidad de los FEEDS de mercado y de cada METRICA publicada.

    La pestana de calidad mostraba la salud de los procesos internos bajo el titulo "Fuentes
    de datos". Son cosas distintas: un colector vivo puede estar alimentando un feed al que
    le falta un venue, y un feed completo puede sostener una metrica cuya ventana esta a
    medias. Los tres niveles -servicios, feeds y metricas- los arma feed_quality_view, que
    vive en scalp_logic desde el 2026-08-26 para que /api/ai/context sirva LA MISMA
    respuesta: api.py importa ai_context, asi que al reves seria un ciclo.
    """
    selected = validate_symbol(symbol)
    async with request.app.state.pool.acquire() as conn:
        return await feed_quality_view(conn, selected)


@router.get("/api/ai/context")
async def ai_context(
    request: Request,
    symbol: str,
    profile: str = "default",
    bucket_bps: Annotated[int, Query(ge=1, le=100)] = 10,
) -> dict[str, Any]:
    selected = validate_symbol(symbol)
    try:
        selected_profile = normalize_profile(profile)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    async with request.app.state.pool.acquire() as conn:
        return await build_ai_symbol_context(
            conn, selected, profile=selected_profile, bucket_bps=bucket_bps
        )


@router.get("/api/ai/context/bundle")
async def ai_context_bundle(
    request: Request,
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
    async with request.app.state.pool.acquire() as conn:
        return await build_ai_context(
            conn, selected_symbols, profile=selected_profile, bucket_bps=bucket_bps
        )


@router.get("/api/ai/context/liq-burst")
async def ai_context_liq_burst(request: Request, symbols: str | None = None) -> dict[str, Any]:
    """Solo las liquidaciones masivas, con la misma lectura que el contexto completo."""
    pedidos = [s.strip() for s in symbols.split(",") if s.strip()] if symbols else SETTINGS.SYMBOLS
    seleccion = list(dict.fromkeys(validate_symbol(s) for s in pedidos))
    async with request.app.state.pool.acquire() as conn, conn.transaction(isolation="repeatable_read", readonly=True):
        # La suma de 5 min solo tiene cota inferior. Si hay fechas futuras, no publicar esa suma.
        # La comprobacion y las dos consultas por activo ven la misma foto y el mismo now().
        futuros = {r[0] for r in await conn.fetch(
            "SELECT DISTINCT symbol FROM liquidations_realtime WHERE symbol = ANY($1::text[]) AND ts > now()", seleccion)}
        filas = [{"symbol": s, "liq_burst": None if s in futuros else await liquidation_burst(conn, s)} for s in seleccion]
    return {"generated_at": datetime.now(UTC).isoformat(), "symbols": filas}


@router.get("/api/ai/profiles")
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


DETALLE_TOPE = 500  # el CHECK de pipeline_heartbeat.detail: un texto de este largo pudo llegar cortado
CIFRA_DEL_DETALLE = re.compile(r"-?[0-9]+(?:\.[0-9]+)?s?")


def _parse_heartbeat_detail(detail: object) -> dict[str, float]:
    """Los pares clave:cifra del detalle. De un texto lleno se tira la ultima pieza: «1» puede ser la mitad de «1234» (FIN1-N5)."""
    if not isinstance(detail, str):
        return {}
    if len(detail) >= DETALLE_TOPE:
        detail = detail[: max(detail.rfind(";"), detail.rfind(","), 0)]
    values: dict[str, float] = {}
    for segment in detail.replace(";", ",").split(","):
        if ":" not in segment:
            continue
        key, raw = segment.split(":", 1)
        key = key.strip().replace("-", "_")
        raw = raw.strip()
        if CIFRA_DEL_DETALLE.fullmatch(raw):
            values[key] = float(raw.rstrip("s"))
    return values


@router.get("/metrics")
async def prometheus_metrics(request: Request) -> Response:
    if not SETTINGS.METRICS_ENABLED:
        raise HTTPException(status_code=404, detail="Metrics disabled")
    async with request.app.state.pool.acquire() as conn:
        heartbeats = await conn.fetch(
            """
            SELECT service,status,detail,
                   EXTRACT(EPOCH FROM now()-updated_at)::float8 AS lag_seconds
            FROM pipeline_heartbeat ORDER BY service
            """
        )
        latest = await conn.fetch(
            """
            WITH RECURSIVE m AS (  -- la ultima por simbolo, de simbolo en simbolo (ver /api/healthz)
              (SELECT symbol, ts FROM metrics_snapshot ORDER BY symbol, ts DESC LIMIT 1)
              UNION ALL SELECT n.symbol, n.ts FROM m CROSS JOIN LATERAL (
                SELECT symbol, ts FROM metrics_snapshot WHERE symbol > m.symbol ORDER BY symbol, ts DESC LIMIT 1) n
            )
            SELECT symbol,EXTRACT(EPOCH FROM now()-ts)::float8 AS lag_seconds FROM m ORDER BY symbol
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
    # FIN1-N6 · el juicio de healthz: la palabra guardada no caduca y un colector muerto deja su «ok» puesto.
    exigidos = healthz_required_max_ages()
    fallan = required_heartbeat_failures(heartbeats, {row["service"]: heartbeat_max_age(row["service"], exigidos) for row in heartbeats})
    for row in heartbeats:
        status_ok = 0 if row["service"] in fallan else 1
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


# F2 PR 10 (T30b) · la posicion abierta que publica el bot; la logica y la lista blanca, en app/posicion.py. Pasa por el
# mismo middleware que todo /api/* (token interno y lista de origenes) y sale con Cache-Control: no-store.
@router.get("/api/posicion")
async def posicion_abierta(request: Request) -> dict[str, Any]:
    rechaza_parametros_desconocidos(request, ())
    async with request.app.state.pool.acquire() as conn:
        return await posicion.posicion(conn)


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


@router.get("/api/healthz")
async def health(request: Request) -> dict[str, Any]:
    # 'required' dice que servicios tienen que EXISTIR. No dice cuales se vigilan:
    # eso se deriva de pipeline_heartbeat mas abajo, porque un latido que no esta
    # en esta lista es exactamente un colector que puede morir en silencio.
    required = healthz_required_max_ages()
    async with request.app.state.pool.acquire() as conn:
        await conn.fetchval("SELECT 1")
        # POOL-1: las plazas del pool van en el detalle del latido que ya se escribe aqui, sin fila ni clave nueva
        plazas = conexiones.plazas_dichas(request.app.state.pool)
        await heartbeat(conn, "api", detail=plazas and f"plazas del pool vivas: {plazas}")
        heartbeats = await conn.fetch(
            "SELECT service,updated_at,status,detail,release,"
            "EXTRACT(EPOCH FROM now()-updated_at)::float8 AS lag_seconds "
            "FROM pipeline_heartbeat ORDER BY service"
        )
        latest = await conn.fetch(
            """
            -- la ultima por simbolo sin agrupar la tabla: un salto por simbolo en el indice (symbol, ts DESC), la
            -- primera fila del siguiente simbolo es su ultima foto. ORDER BY symbol, ts DESC solo lo sirve ese indice
            -- (con symbol = x el plan puede bajar por el de ts y recorrerlo entero si x no tiene filas)
            WITH RECURSIVE m AS (
              (SELECT symbol, ts FROM metrics_snapshot ORDER BY symbol, ts DESC LIMIT 1)
              UNION ALL SELECT n.symbol, n.ts FROM m CROSS JOIN LATERAL (
                SELECT symbol, ts FROM metrics_snapshot WHERE symbol > m.symbol ORDER BY symbol, ts DESC LIMIT 1) n
            )
            SELECT symbol,ts AS latest_snapshot,EXTRACT(EPOCH FROM now()-ts)::float8 AS lag_seconds
            FROM m ORDER BY symbol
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
            async with request.app.state.pool.acquire() as conn:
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
                    SELECT DISTINCT ON (o.symbol) o.symbol,COALESCE(o.oldest_source_ts,o.ts) AS ts,o.spread_bps,o.imbalance_l5
                    FROM orderbook_snapshot o  -- ts servido y 30 s: la hora de la fuente mas lenta (Z2-08)
                    WHERE o.exchange='combined' AND venue_count=2 AND o.ts >= now()-interval '30 seconds'
                      AND COALESCE(o.oldest_source_ts,o.ts) >= now()-interval '30 seconds'
                    ORDER BY o.symbol,o.ts DESC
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


@router.get("/api/stream")
async def stream(request: Request) -> StreamingResponse:
    return StreamingResponse(
        stream_generator(request),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@router.get("/api/mesa/decide")
async def mesa_decide(request: Request, symbol: str, frame: str = "scalp") -> dict[str, Any]:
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
    async with request.app.state.pool.acquire() as conn:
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


@router.get("/api/mesa/entradas")
async def mesa_entradas(request: Request, symbol: str) -> dict[str, Any]:
    """LA VISTA ENTRADAS DE LA MESA (campana 137, E2): lo que esa pantalla pinta para UN activo,
    con UN as_of. Planes apuntados antes de saber como acaban, la palabra de DECIDE que acompana
    a cada perfil y lo que significa para un plan. Ver app/entradas/vista.py.

    NO sirve ninguna fraccion ni tasa de aciertos: pasa por la misma red que /api/entradas.
    """
    rechaza_parametros_desconocidos(request, ("symbol",))
    selected = validate_symbol(symbol)
    async with request.app.state.pool.acquire() as conn:
        return await entradas_vista.construir(
            conn, symbol=selected, activo=WS_SYMBOL_MAP[selected],
            palabra_de_decide=build_mesa_decide,
        )
