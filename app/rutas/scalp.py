"""Las GET de /api/scalp/* (fase 2, PR 26a · T16c), movidas de app/api.py sin cambiar ninguna respuesta; la logica, en
app/scalp_logic.py. app/api.py las monta con include_router."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Annotated, Any

from fastapi import APIRouter, HTTPException, Query, Request

from app.ai_context import (
    ORDERBOOK_EDAD_SQL,
    ORDERBOOK_FRESCAS_SQL,
    ORDERBOOK_MAX_AGE_SECONDS,
    orderbook_freshness,
)
from app.rutas.comun import _utc_iso, records, validate_symbol
from app.scalp_logic import (
    EXECUTION_PROFILES,
    as_float,
    compute_scalp_summary,
    delta_matrix,
    execution_assessment,
    execution_cost,
    market_impact,
    resolve_matrix_as_of,
    scalp_context,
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
from app.ventana_corta import CORTA, a_la_lectura, fin_servido

router = APIRouter()

# El mercado del coste cuando la peticion no nombra ninguno: el operador opera en Bybit y de su libro se
# guardan 50 niveles (de Binance, 10). Lo usan esta ruta y /api/hypothesis, y sale en `inputs.exchange`.
MERCADO_POR_OMISION = "bybit"
TAMANO_MAXIMO_USD = 5_000_000.0
MERCADOS_CON_LIBRO = ("binance", "bybit")  # los dos de los que se guarda la escalera (orderbook_depth)
TIPOS_DE_ORDEN = ("market", "limit", "taker", "maker")


@router.get("/api/scalp/summary")
async def scalp_summary(request: Request, symbol: str) -> dict[str, Any]:
    selected = validate_symbol(symbol)
    async with request.app.state.pool.acquire() as conn:
        ctx = await scalp_context(conn, selected)
    return {"symbol": selected, **compute_scalp_summary(ctx)}


@router.get("/api/scalp/delta-matrix")
async def scalp_delta_matrix(request: Request, symbol: str) -> list[dict[str, Any]]:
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
    async with request.app.state.pool.acquire() as conn:
        as_of = await resolve_matrix_as_of(conn)
        # PAN-3: hasta el minuto, la ventana acaba en el ultimo tramo de 5 s que ya han servido los dos mercados
        fin = await fin_servido(conn, selected, as_of)
        if fin is None:
            filas = await delta_matrix(conn, selected, windows, as_of)
        else:
            filas = await delta_matrix(conn, selected, [w for w in windows if w[1] <= CORTA], fin.corte)
            filas += await delta_matrix(conn, selected, [w for w in windows if w[1] > CORTA], as_of)
        return a_la_lectura(filas, dict(windows), fin, as_of)


@router.get("/api/scalp/execution-cost")
async def scalp_execution_cost(
    request: Request,
    symbol: str,
    sizes: str = "1000,5000,10000,25000,50000",
    profile: str = "intradia",
    entry: float | None = None,
    target: float | None = None,
    stop: float | None = None,
    size_usd: float | str | None = None,
    fee_bps_per_side: float | None = None,
    order_type: str | None = None,
    exchange: str | None = None,
    funding_bps: float | None = None,
) -> dict[str, Any]:
    """Slippage por tamanio sobre la escalera real, y coste TOTAL contra objetivo y riesgo.

    El slippage por venue es una medicion del libro. La ida y vuelta suma el de comprar y el de vender
    el mismo tamano, cada uno en su lado de la foto; que la salida cueste lo que cuesta HOY es un
    supuesto, porque el libro futuro no se conoce. El veredicto de si la operacion sale
    cara depende ademas del objetivo, del stop y de las comisiones, que el sistema no conoce:
    si no se pasan, `assessment` responde SIN EVALUAR y enumera lo que falta. Lo mismo si el
    mercado (`exchange`; sin nombrarlo, MERCADO_POR_OMISION) no tiene foto fresca, si `size_usd` no
    esta en `sizes` o si los niveles guardados no cubren TODO ese tamano en la compra y en la venta.
    Una entrada, un objetivo, un stop, una comision o un funding que no son numeros finitos valen como no dados
    (una entrada `nan` no se cambia por el precio de futuros: ese es el de quien no la escribe).
    """
    exchange = exchange or MERCADO_POR_OMISION
    selected = validate_symbol(symbol)
    size_usd = tamano_pedido(size_usd)
    if exchange not in MERCADOS_CON_LIBRO:
        raise HTTPException(status_code=422, detail=f"exchange debe ser uno de: {', '.join(MERCADOS_CON_LIBRO)}")
    orden_con_sentido(order_type, {"entry": entry, "target": target, "stop": stop}, {"fee_bps_per_side": fee_bps_per_side})
    if profile not in EXECUTION_PROFILES:
        raise HTTPException(
            status_code=422, detail=f"perfil debe ser uno de: {', '.join(EXECUTION_PROFILES)}"
        )
    try:
        parsed = [float(part) for part in sizes.split(",") if part.strip()]
    except ValueError:
        raise HTTPException(status_code=422, detail="sizes debe ser una lista de numeros") from None
    if not parsed or len(parsed) > 8 or any(not 0 < s <= TAMANO_MAXIMO_USD for s in parsed):
        raise HTTPException(
            status_code=422, detail="hasta 8 tamanios, cada uno entre 0 y 5.000.000 USD"
        )
    async with request.app.state.pool.acquire() as conn:
        base = await execution_cost(conn, selected, parsed)
        ctx = await scalp_context(conn, selected)
    summary = compute_scalp_summary(ctx)
    # El slippage que entra en el coste total es el del tamano declarado, no el de un tamano
    # cualquiera de la lista: sin `size_usd` no se elige ninguno. El spread sale de la MISMA foto del
    # MISMO mercado (Z4-01): el del resumen es `combined`, o sea el del mercado mas estrecho.
    slippage = _slippage_para(base, size_usd, exchange)
    base["assessment"] = execution_assessment(
        profile=profile,
        spread_bps=_spread_para(base, exchange),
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


def orden_con_sentido(
    order_type: str | None, precios: dict[str, float | None], costes: dict[str, float | None]
) -> None:
    """422 con el nombre del parametro y lo que admite: un precio es mayor que 0, un coste no es negativo. Con stop=-1 el
    riesgo salia de 100.001 USD y el cociente, casi 0. Lo que no es finito (nan, inf) sigue siendo no darlo (L33-N)."""
    if order_type and order_type not in TIPOS_DE_ORDEN:
        raise HTTPException(status_code=422, detail=f"order_type debe ser uno de: {', '.join(TIPOS_DE_ORDEN)}")
    for nombre, valor in precios.items():
        if (as_float(valor) or 1) <= 0 or valor == 0:
            raise HTTPException(status_code=422, detail=f"{nombre} debe ser un precio en USD mayor que 0")
    for nombre, valor in costes.items():
        if (as_float(valor) or 0) < 0:
            raise HTTPException(status_code=422, detail=f"{nombre} debe ser un número de bps mayor o igual que 0")


def tamano_pedido(size_usd: float | str | None) -> float | None:
    """El `size_usd` de la peticion en USD; None si no viene. Lo que no es un tamaño (texto, nan, inf, <= 0 o
    por encima del tope) es un 422 que lo dice. Las rutas lo reciben como texto para poder decirlo aqui."""
    if size_usd is None:
        return None
    valor = as_float(size_usd)
    if valor is None or not 0 < valor <= TAMANO_MAXIMO_USD:
        raise HTTPException(
            status_code=422, detail="size_usd debe ser un número de USD mayor que 0 y hasta 5.000.000"
        )
    return valor


def _foto_de(base: dict[str, Any], exchange: str | None) -> dict[str, Any]:
    """La foto fresca de ESE mercado, o {} si no esta o no es fresca. Nunca la de otro: una orden se
    ejecuta en uno solo, y el mas barato de cada pata puede ser de mercados distintos."""
    for venue in base.get("venues", []):
        if exchange is not None and venue.get("exchange") == exchange and venue.get("status") == "VALID":
            return venue
    return {}


def _spread_para(base: dict[str, Any], exchange: str | None) -> float | None:
    """Spread de los mejores precios de esa foto, en bps del medio (la formula del colector).

    None si falta un lado o si el libro esta cruzado: un spread negativo no es un coste.
    """
    foto = _foto_de(base, exchange)
    ask, bid = (as_float(((foto.get(lado) or [{}])[0]).get("best_price")) for lado in ("buy", "sell"))
    if ask is None or bid is None or ask < bid:
        return None
    return (ask - bid) / ((ask + bid) / 2) * 10_000


def _slippage_para(
    base: dict[str, Any], size_usd: float | None, exchange: str | None
) -> dict[str, Any]:
    """Las dos patas de ESE tamano en la foto del mercado pedido: compra (asks) y venta (bids).

    Van los recorridos ENTEROS y no solo su slippage (Z4-02, Z3-15): `execution_assessment` exige
    ver en ellos que cabe todo el nominal. La pata que no se recorrio para ese tamano va a None.
    """
    foto = _foto_de(base, exchange)
    patas: dict[str, Any] = {"exchange": foto.get("exchange")}
    for lado in ("buy", "sell"):
        patas[lado] = next((f for f in foto.get(lado) or [] if f.get("size_usd") == size_usd), None)
    return patas


@router.get("/api/scalp/orderbook")
async def scalp_orderbook(request: Request, symbol: str) -> dict[str, Any]:
    # Las dos consultas y los tres estados viven en ai_context y los comparte con la
    # seccion orderbook de la foto: si se separan, la foto vuelve a servir libro viejo
    # sin declararlo y K13 se pierde para quien beba de ella.
    selected = validate_symbol(symbol)
    async with request.app.state.pool.acquire() as conn:
        rows = await conn.fetch(ORDERBOOK_FRESCAS_SQL, selected, ORDERBOOK_MAX_AGE_SECONDS)
        as_of = await conn.fetchval(ORDERBOOK_EDAD_SQL, selected)
    return {
        "symbol": selected,
        "rows": records(rows),
        "freshness": orderbook_freshness(as_of, bool(rows)),
    }


@router.get("/api/scalp/absorption")
async def scalp_absorption(request: Request, symbol: str) -> list[dict[str, Any]]:
    # El SQL vive en scalp_logic desde el 2026-08-26 para que /api/ai/context pueda servir
    # LA MISMA respuesta: api.py importa ai_context, asi que al reves seria un ciclo.
    selected = validate_symbol(symbol)
    async with request.app.state.pool.acquire() as conn:
        return await scalp_absorption_read(conn, selected)


@router.get("/api/scalp/liquidations")
async def scalp_liquidations(request: Request, symbol: str) -> dict[str, Any]:
    selected = validate_symbol(symbol)
    async with request.app.state.pool.acquire() as conn:
        return await scalp_liquidations_read(conn, selected)


@router.get("/api/scalp/alerts")
async def scalp_alerts(request: Request, symbol: str) -> dict[str, Any]:
    selected = validate_symbol(symbol)
    async with request.app.state.pool.acquire() as conn:
        as_of = await resolve_matrix_as_of(conn)
        ctx = await scalp_context(conn, selected, as_of)
        impact = await market_impact(conn, selected, as_of)
    summary = compute_scalp_summary(ctx)
    alerts: list[dict[str, Any]] = []
    if summary["state"] != "No Trade":
        alerts.append(
            {
                "priority": "P1",
                # con datos insuficientes no hay lado: sin nada medido el empate a 0 salia SHORT
                "side": None if summary["state"] == "Sin datos suficientes"
                else "LONG" if summary["long_score"] > summary["short_score"] else "SHORT",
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


@router.get("/api/scalp/signals")
async def scalp_signals(
    request: Request,
    symbol: str,
    limit: Annotated[int, Query(ge=1, le=1000)] = 200,
) -> dict[str, Any]:
    selected = validate_symbol(symbol)
    async with request.app.state.pool.acquire() as conn:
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


@router.get("/api/scalp/basis")
async def scalp_basis(request: Request, symbol: str) -> dict[str, Any]:
    selected = validate_symbol(symbol)
    async with request.app.state.pool.acquire() as conn:
        return await scalp_basis_read(conn, selected)


@router.get("/api/scalp/liquidation-levels")
async def liquidation_levels(
    request: Request,
    symbol: str,
    minutes: Annotated[int, Query(ge=1, le=1440)] = 60,
    bucket_bps: Annotated[int, Query(ge=1, le=100)] = 10,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
) -> dict[str, Any]:
    selected = validate_symbol(symbol)
    async with request.app.state.pool.acquire() as conn:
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
