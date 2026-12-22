"""Las GET de estructura y niveles (fase 2, PR 26b1 · T16c), movidas de app/api.py sin cambiar ninguna respuesta;
la logica, en app/scalp_logic.py y sus vecinos. app/api.py las monta con include_router."""

from __future__ import annotations

from datetime import UTC, date, datetime
from typing import Annotated, Any

import asyncpg
from fastapi import APIRouter, HTTPException, Query, Request

from app import estructura_cerrada
from app.config import WS_SYMBOL_MAP
from app.daily_agg import (
    DAILY_VERDICT_LOGIC_VERSION,
    DAILY_VERDICT_OUTCOME_VERSION,
    sesiones_por_version,
    versiones_de_veredicto,
)
from app.data_gaps import GAP_ISLANDS_SQL, coverage_entry
from app.delta_profile import delta_profile
from app.interpretation import evaluate_setups
from app.metrics import session_bounds
from app.rango import estructura_de_rango
from app.rutas.comun import (
    GAP_STATUS_CLEAN,
    GAP_STATUS_DECLARED,
    GAP_STATUS_NO_DATA,
    _utc_iso,
    daily_data,
    declara_ventana,
    fin_servido,
    latest_snapshot,
    rechaza_parametros_desconocidos,
    records,
    validate_symbol,
    ventana_pedida,
)
from app.rutas.scalp import (
    MERCADO_POR_OMISION,
    _slippage_para,
    _spread_para,
    orden_con_sentido,
    tamano_pedido,
)
from app.scalp_logic import (
    HYPOTHESES,
    PROFILE_WINDOWS,
    TRADING_PROFILES,
    compute_scalp_summary,
    delta_matrix,
    divergence_scan,
    execution_cost,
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

router = APIRouter()


# Los dos intervalos con buy_volume y con historia util: 4h llega a ~300 dias y 5min a ~9.
DELTA_PROFILE_INTERVALS = {"4hour", "5min"}


# DE QUE FUENTES SALE CADA CIFRA DE UNA FILA DE /api/daily: un hueco anula las suyas y ninguna otra. Es la SESSION_QUERY
# de app/daily_agg.py (que tabla lee cada columna) y las columnas GENERATED de daily_session_agg en sql/schema.sql
# (cvd_diff_usd = spot - futuros de velas; cvd_diff_2v_usd = spot - futuros de dos mercados; price_chg_pct; oi_chg_usd);
# lo que calcula daily_data lleva las fuentes de lo que usa. Los nombres son los `feed` de data_gap: ohlcv_1min = ohlcv,
# futures_trades = futures_trades_agg, spot_trades = spot_trades_agg.
FUENTES_DIARIO: dict[str, tuple[str, ...]] = {
    "price_open": ("ohlcv_1min",),
    "price_high": ("ohlcv_1min",),
    "price_low": ("ohlcv_1min",),
    "price_close": ("ohlcv_1min",),
    "price_chg_pct": ("ohlcv_1min",),
    "volume_usd": ("ohlcv_1min",),
    "cvd_fut_usd": ("ohlcv_1min",),
    "cvd_fut_2v_usd": ("futures_trades",),
    "cvd_spot_usd": ("spot_trades",),
    "inst_delta_usd": ("spot_trades",),
    "cumulative_spot": ("spot_trades",),
    "cvd_spot_percentile": ("spot_trades",),
    "cvd_diff_usd": ("spot_trades", "ohlcv_1min"),
    "cumulative_diff": ("spot_trades", "ohlcv_1min"),
    "cvd_diff_percentile": ("spot_trades", "ohlcv_1min"),
    "cvd_diff_2v_usd": ("spot_trades", "futures_trades"),
    "flow_direction": ("spot_trades", "ohlcv_1min"),
    "price_response": ("spot_trades", "ohlcv_1min"),
    "oi_open": ("open_interest_5min",),
    "oi_close": ("open_interest_5min",),
    "oi_chg_usd": ("open_interest_5min",),
    "fr_avg": ("funding_rate",),
    # Los huecos «liquidations» de data_gap son del canal en directo (liquidations_realtime), no de esta tabla, que
    # llena el historico de 5 min: no la anulan. Su propia prueba es liquidation_coverage_version: sin ella ya es null
    "long_liq_usd": ("liquidations",),
    "short_liq_usd": ("liquidations",),
}
# Acumulan desde la primera sesion servida: un hueco anula la suya y todas las siguientes.
ACUMULADOS_DIARIO = ("cumulative_diff", "cumulative_spot")
# los agregados de dos mercados se cuentan en 'combined': un hueco de cualquiera de los tres los invalida
DOS_MERCADOS = ("binance", "bybit", "combined")


# Los feeds cuyos huecos anulan algo de /api/daily, en el orden en que se declaran: (feed, exchanges, market, en spot).
# open_interest y funding_rate son de binance; el OI de bybit va a su tabla y esta ruta no lo sirve
HUECOS_DIARIO = (
    ("ohlcv_1min", ("binance",), "perpetual", False),
    ("futures_trades", DOS_MERCADOS, "perpetual", False),
    ("spot_trades", DOS_MERCADOS, "spot", True),
    ("open_interest_5min", ("binance",), "perpetual", False),
    ("funding_rate", ("binance",), "perpetual", False),
)


def _consulta_huecos_diario() -> str:
    """GAP_ISLANDS_SQL una vez por feed, en UN viaje: los mismos tramos y el mismo orden que preguntando feed a feed."""
    de_un_feed = GAP_ISLANDS_SQL
    for hueco, valor in (
        ("$1", "f.feed"), ("$2::text[]", "string_to_array(f.exchanges, ',')"), ("$3", "f.market"), ("$4", "f.symbol"),
    ):
        de_un_feed = de_un_feed.replace(hueco, valor)
    return f"""
SELECT f.orden, h.*
FROM unnest($1::text[], $2::text[], $3::text[], $4::text[]) WITH ORDINALITY AS f(feed, exchanges, market, symbol, orden),
LATERAL ({de_un_feed}) AS h
"""


HUECOS_DIARIO_SQL = _consulta_huecos_diario()


async def _huecos_diarios(
    conn: asyncpg.Connection, symbol: str, inicio: datetime, fin: datetime
) -> list[asyncpg.Record]:
    """Los huecos que bloquean en [inicio, fin) de todos los feeds de HUECOS_DIARIO, fundidos en islas."""
    filas = await conn.fetch(
        HUECOS_DIARIO_SQL,
        [feed for feed, _, _, _ in HUECOS_DIARIO],
        [",".join(bolsas) for _, bolsas, _, _ in HUECOS_DIARIO],
        [mercado for _, _, mercado, _ in HUECOS_DIARIO],
        [WS_SYMBOL_MAP[symbol] if en_spot else symbol for _, _, _, en_spot in HUECOS_DIARIO],
        inicio,
        fin,
    )
    return sorted(filas, key=lambda fila: fila["orden"])  # estable: dentro de cada feed, el orden de la consulta


def _anula_diario(
    filas: list[dict[str, Any]],
    ventanas: list[tuple[datetime, datetime] | None],
    huecos: list[asyncpg.Record],
) -> None:
    """Pone a null, en cada sesion, los campos cuya fuente (FUENTES_DIARIO) tiene un hueco dentro de ella.

    Una isla es la union, sin agujeros, de sus huecos: tocar la isla es tocar alguno. Los acumulados suman desde la
    primera sesion servida, asi que un hueco anula el suyo y todos los siguientes.
    """
    for hueco in huecos:
        campos = [campo for campo, fuentes in FUENTES_DIARIO.items() if hueco["feed"] in fuentes]
        for fila, ventana in zip(filas, ventanas, strict=True):
            if ventana is None or hueco["start_ts"] >= ventana[1]:
                continue
            for campo in campos:
                if campo in ACUMULADOS_DIARIO or hueco["end_ts"] > ventana[0]:
                    fila[campo] = None


def _hueco_declarado(fila: asyncpg.Record) -> dict[str, Any]:
    """Un tramo como lo sirve declared_gap_windows (app/data_gaps.py): las mismas claves, en el mismo orden."""
    return {
        "feed": fila["feed"],
        "exchange": fila["exchange"],
        "market": fila["market"],
        "symbol": fila["symbol"],
        "granularity": fila["granularity"],
        "start": fila["start_ts"].astimezone(UTC).isoformat(),
        "end": fila["end_ts"].astimezone(UTC).isoformat(),
        "status": fila["status"],
        "declarations": fila["declarations"],
        "detection_sources": sorted(fila["detection_sources"] or ()),
        "reason": fila["resolution_reason"],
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


@router.get("/api/hypothesis")
async def hypothesis(
    request: Request,
    symbol: str,
    profile: str = "intradia",
    direction: str | None = None,
    setup: str = "ninguno",
    hypothesis: str | None = None,
    entry: float | None = None,
    target: float | None = None,
    stop: float | None = None,
    size_usd: float | str | None = None,
    fee_bps_per_side: float | None = None,
    order_type: str | None = None,
    exchange: str | None = None,
    slippage_bps: float | None = None,
    funding_bps: float | None = None,
) -> dict[str, Any]:
    """Clasifica la evidencia disponible frente a la tesis del operador.

    `direction` y `setup` son independientes. `hypothesis` sigue aceptandose para los valores
    guardados de la version anterior y se traduce al par correspondiente.

    El coste de `execution` es el de /api/scalp/execution-cost para el mismo plan: la misma foto del
    mercado pedido (`exchange`; sin nombrarlo, MERCADO_POR_OMISION) y los mismos recorridos. `slippage_bps`
    lo escribe quien llama: es un diagnostico, entra en la cifra solo si el libro no da la suya y nunca
    da veredicto. Si falta `entry`, aqui falta la entrada: no se toma el precio de futuros por ella.
    """
    selected = validate_symbol(symbol)
    size_usd = tamano_pedido(size_usd)
    # `exchange` no se cierra aqui: K79 pide exchange=ninguno para probar que sin su libro no hay veredicto.
    exchange = exchange or MERCADO_POR_OMISION
    orden_con_sentido(order_type, {"entry": entry, "target": target, "stop": stop},
                      {"fee_bps_per_side": fee_bps_per_side, "slippage_bps": slippage_bps})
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
    async with request.app.state.pool.acquire() as conn:
        as_of = await resolve_matrix_as_of(conn)
        trend = await trend_matrix(conn, selected, as_of)
        matrix = await delta_matrix(conn, selected, PROFILE_WINDOWS, as_of)
        ctx = await scalp_context(conn, selected, as_of)
        barriers = await price_barriers(conn, selected)
        structure = await structure_detail(conn, selected, as_of)
        observ_bundle = await setup_confirmation_bundle(conn, selected, profile)
        # Sin tamaño se recorre 1 USD solo para leer los mejores precios: ese recorrido no entra en la cuenta.
        libro = await execution_cost(conn, selected, [1.0 if size_usd is None else size_usd])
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
                "spread_bps": _spread_para(libro, exchange),
                "slippage_bps": {**_slippage_para(libro, size_usd, exchange), "declarado": slippage_bps},
                "funding_bps": funding_bps,
            },
        ),
    }


@router.get("/api/profile")
async def trading_profile(request: Request, symbol: str, profile: str = "intradia") -> dict[str, Any]:
    """Jerarquia de temporalidades del perfil elegido. No altera ningun dato bruto."""
    selected = validate_symbol(symbol)
    if profile not in TRADING_PROFILES:
        raise HTTPException(
            status_code=422,
            detail=f"perfil debe ser uno de: {', '.join(TRADING_PROFILES)}",
        )
    async with request.app.state.pool.acquire() as conn:
        as_of = await resolve_matrix_as_of(conn)
        trend = await trend_matrix(conn, selected, as_of)
        matrix = await delta_matrix(conn, selected, PROFILE_WINDOWS, as_of)
    return {
        "symbol": selected,
        "as_of": as_of.isoformat(),
        **profile_view(trend, matrix, profile),
    }


@router.get("/api/volume-profile")
async def volume_profile_endpoint(request: Request, symbol: str) -> dict[str, Any]:
    selected = validate_symbol(symbol)
    async with request.app.state.pool.acquire() as conn:
        return await volume_profile(conn, selected)


@router.get("/api/delta-profile")
async def delta_profile_endpoint(
    request: Request,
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
    fin = fin_servido(a, b)
    async with request.app.state.pool.acquire() as conn:
        payload = await delta_profile(conn, selected, interval, days, price, a, fin)
    declara_ventana(payload, a, b, fin)
    return payload


@router.get("/api/price-barriers")
async def price_barriers_endpoint(request: Request, symbol: str) -> dict[str, Any]:
    selected = validate_symbol(symbol)
    async with request.app.state.pool.acquire() as conn:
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


@router.get("/api/zone/analysis")
async def zone_analysis_endpoint(
    request: Request,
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
    fin = fin_servido(a, b)
    async with request.app.state.pool.acquire() as conn:
        payload = await zone_analysis(conn, selected, low, high, days, a, fin)
    declara_ventana(payload, a, b, fin)
    return sella_respuesta(payload)


@router.get("/api/range/validate")
async def range_validate_endpoint(
    request: Request,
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
    async with request.app.state.pool.acquire() as conn:
        return sella_respuesta(await range_validate(
            conn, selected, low, high, days, end_days_ago, start_date, end_date
        ))


@router.get("/api/level/breakout")
async def level_breakout_endpoint(
    request: Request,
    symbol: str,
    level: Annotated[float, Query(gt=0)],
    direction: str = "up",
) -> dict[str, Any]:
    """Tasa base historica de ruptura de un nivel, con n e intervalo de confianza."""
    selected = validate_symbol(symbol)
    if direction not in {"up", "down"}:
        raise HTTPException(status_code=422, detail="direction must be 'up' or 'down'")
    async with request.app.state.pool.acquire() as conn:
        return sella_respuesta(
            await level_breakout(conn, selected, level, direction == "up")
        )


@router.get("/api/wyckoff")
async def wyckoff_endpoint(request: Request, symbol: str) -> dict[str, Any]:
    """Detecta el rango reciente y explica su sesgo Wyckoff sin entrada manual."""
    selected = validate_symbol(symbol)
    async with request.app.state.pool.acquire() as conn:
        return await wyckoff_context(conn, selected)


@router.get("/api/rango/estructura")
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
    async with request.app.state.pool.acquire() as conn:
        return await estructura_de_rango(conn, selected, base, a, b)


@router.get("/api/reference-levels")
async def reference_levels_endpoint(request: Request, symbol: str) -> dict[str, Any]:
    selected = validate_symbol(symbol)
    async with request.app.state.pool.acquire() as conn:
        return await reference_levels(conn, selected)


@router.get("/api/swing-score")
async def swing_score_endpoint(request: Request, symbol: str) -> dict[str, Any]:
    selected = validate_symbol(symbol)
    async with request.app.state.pool.acquire() as conn:
        return await swing_score(conn, selected)


@router.get("/api/trend-matrix")
async def trend_matrix_endpoint(request: Request, symbol: str) -> dict[str, Any]:
    selected = validate_symbol(symbol)
    async with request.app.state.pool.acquire() as conn:
        return await trend_matrix(conn, selected)


@router.get("/api/structure-detail")
async def structure_detail_endpoint(request: Request, symbol: str) -> dict[str, Any]:
    selected = validate_symbol(symbol)
    async with request.app.state.pool.acquire() as conn:
        return await structure_detail(conn, selected)


@router.get("/api/divergences")
async def divergences_endpoint(request: Request, symbol: str) -> dict[str, Any]:
    selected = validate_symbol(symbol)
    async with request.app.state.pool.acquire() as conn:
        return await divergence_scan(conn, selected)


@router.get("/api/market-memory")
async def market_memory_endpoint(request: Request, symbol: str) -> dict[str, Any]:
    selected = validate_symbol(symbol)
    async with request.app.state.pool.acquire() as conn:
        return await market_memory(conn, selected)


@router.get("/api/verdicts")
async def verdicts(
    request: Request,
    symbol: str,
    limit: Annotated[int, Query(ge=1, le=730)] = 90,
    logic_version: Annotated[str | None, Query(min_length=1, max_length=80)] = None,
) -> dict[str, Any]:
    """First immutable observed verdict snapshot for each captured session.

    The snapshot is evidence of what the system emitted and when it became knowable; it is
    not represented as an exact reconstruction of the session-close state.

    Sin ``logic_version`` van las filas de la version en vigor y, mientras tenga menos sesiones que ``limit``, detras
    las de la anterior: el dia que cambia la regla la respuesta no se queda vacia. Con el parametro, una sola version.
    """
    selected = validate_symbol(symbol)
    familia, _, ultima = DAILY_VERDICT_LOGIC_VERSION.rpartition("-v")
    if logic_version is not None and logic_version not in {f"{familia}-v{n}" for n in range(1, int(ultima) + 1)}:
        raise HTTPException(
            status_code=422, detail=f"logic_version debe ser una de: {familia}-v1 a {DAILY_VERDICT_LOGIC_VERSION}"
        )
    versiones = versiones_de_veredicto(logic_version)
    async with request.app.state.pool.acquire() as conn:
        rows = await conn.fetch(
            """
            WITH v AS (
              SELECT * FROM daily_verdict_snapshot
              WHERE symbol=$1 AND logic_version=ANY($2::text[])
              ORDER BY array_position($2::text[],logic_version),session_date DESC LIMIT $3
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
            versiones,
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
    nota = (
        "snapshot = primera emision inmutable capturada para la sesion; observed_at = "
        "momento en que fue conocible; reference_price_at = anchor de fwd_return_*_pct. "
        "Los retornos usan exclusivamente daily_verdict_outcome inmutable en la fecha "
        "calendario exacta +7/+14; un target no medido deja el retorno null."
    )
    if logic_version is None:
        nota += (
            f" Sin logic_version se sirven las sesiones de {versiones[0]} y, mientras sean menos que limit, "
            f"detras las de {versiones[1]}: son dos reglas, cada fila lleva la suya y sessions_by_logic_version dice "
            "cuantas hay de cada una. coverage cuenta fechas de sesion con veredicto, sea de la regla que sea. "
            "Una tasa se calcula dentro de una sola version."
        )
    if not filas:
        nota += (
            f" 0 filas: {selected} no tiene ningun veredicto guardado de " + " ni de ".join(versiones) + ". "
            "Se guarda uno por sesion, despues de su cierre a las 09:30 de Nueva York."
        )
    return {
        "symbol": selected,
        "logic_version": logic_version or DAILY_VERDICT_LOGIC_VERSION,
        "sessions_by_logic_version": sesiones_por_version(filas, versiones),
        "rows": filas,
        "coverage": {"served_window": cobertura},
        "note": nota,
    }


@router.get("/api/structure")
async def structure(request: Request, symbol: str) -> dict[str, Any]:
    selected = validate_symbol(symbol)
    async with request.app.state.pool.acquire() as conn:
        return await market_structure(conn, selected)


@router.get("/api/daily")
async def daily(
    request: Request,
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
    async with request.app.state.pool.acquire() as conn:
        # La sesion NO es un dia UTC: va de 09:30 a 09:30 de Nueva York
        # (app/metrics.py:31 session_bounds), y por los cambios de horario ni siquiera
        # dura siempre 24 h. Por eso la ventana se pide FILA A FILA en vez de derivarla
        # de un tamano fijo: con medianoche UTC se enmascararia el dia equivocado, que
        # es peor que no enmascarar -pondria a null un dia sano y dejaria intacto el
        # roto-.
        # Cada feed anula SOLO los campos que salen de el (FUENTES_DIARIO), y daily_data
        # lo aplica antes de concluir nada de las filas.
        # Una sola consulta para los cinco feeds, y vale para las dos cosas: lo que se anula aqui es lo que se declara abajo.
        ventanas: list[tuple[datetime, datetime] | None] = []
        huecos: list[asyncpg.Record] = []

        async def enmascara(filas: list[dict[str, Any]]) -> None:
            ventanas.extend(_session_window(fila) for fila in filas)
            if servidas := [v for v in ventanas if v]:
                inicio, fin = min(v[0] for v in servidas), max(v[1] for v in servidas)
                huecos.extend(await _huecos_diarios(conn, selected, inicio, fin))
                _anula_diario(filas, ventanas, huecos)

        result = await daily_data(conn, selected, days, through_session_date, enmascara)
        # El hueco declarado, sobre la union de las sesiones servidas. Aqui NO se anade
        # coverage por bucket: la fila de /api/daily ya trae futures_ohlcv_minutes contra
        # session_expected_minutes, que es su propia cuenta de cobertura y esta medida
        # sobre la sesion de verdad. Inventar un "expected de sesiones" a partir de days
        # daria falsos incompletos cada vez que el historico es mas corto que lo pedido.
        servidas = [v for v in ventanas if v]
        inicio = min((v[0] for v in servidas), default=None)
        fin = max((v[1] for v in servidas), default=None)
        # Todo lo que anula una cifra sale en `declared`, cada ventana con su feed, su desde, su hasta y su estado. Los
        # campos del bloque (feed, exchanges, market, symbol) siguen siendo los de las velas.
        declarados = [_hueco_declarado(hueco) for hueco in huecos]
        result["data_gaps"] = {
            "feed": "ohlcv_1min",
            "exchanges": ["binance"],
            "market": "perpetual",
            "symbol": selected,
            "window_start": inicio.astimezone(UTC).isoformat() if inicio else None,
            "window_end": fin.astimezone(UTC).isoformat() if fin else None,
            "status": (
                GAP_STATUS_NO_DATA
                if not servidas
                else GAP_STATUS_DECLARED
                if declarados
                else GAP_STATUS_CLEAN
            ),
            "declared": declarados,
            "undeclared_buckets": None,
        }
    return result


@router.get("/api/setup")
async def setup(request: Request, symbol: str) -> dict[str, Any]:
    selected = validate_symbol(symbol)
    async with request.app.state.pool.acquire() as conn:
        snap = await latest_snapshot(conn, selected)
        if snap is None:
            raise HTTPException(status_code=404, detail="No data")
        daily_result = await daily_data(conn, selected, 60)
    return {
        "symbol": selected,
        "snapshot_ts": snap["ts"],
        **evaluate_setups(snap, daily_result["rows"]),
    }


# lote 3 · la estructura cerrada (app/estructura_cerrada.py); vino de app/api.py con el grupo de PR 26b1
@router.get("/api/estructura/cerrada")
async def estructura_cerrada_endpoint(
    request: Request, symbol: str, tf: str = "15m,4h", n: Annotated[int, Query(ge=1, le=20)] = 3,
) -> dict[str, Any]:
    rechaza_parametros_desconocidos(request, ("symbol", "tf", "n"))
    selected = validate_symbol(symbol)
    async with request.app.state.pool.acquire() as conn:
        ahora = await resolve_matrix_as_of(conn)
        return await estructura_cerrada.leer(conn, selected, tf, n, ahora)
