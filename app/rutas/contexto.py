"""Las GET de contexto, derivados y flujo (fase 2, PR 26b2 · T16c), movidas de app/api.py sin cambiar ninguna
respuesta; la logica, en sus modulos de app/. app/api.py las monta con include_router."""

from __future__ import annotations

import asyncio
import logging
import time
from datetime import UTC, datetime, timedelta
from typing import Annotated, Any

import asyncpg
from fastapi import APIRouter, HTTPException, Query, Request

from app import flujo_neto
from app.ai_context import data_confidence_row, enmascara_para_leer
from app.carry import matriz_de_carry
from app.config import SUPPORTED_SYMBOLS
from app.daily_agg import BASELINE_METRICS
from app.datos.ohlcv import tabla_finales
from app.external_macro import align_with_internal, external_macro_context
from app.interpretation import cvd_sesiones_de_la_cota, cvd_swing_read, evaluate_setups
from app.rutas.comun import (
    SETTINGS,
    _orderflow,
    daily_data,
    declara_ventana,
    fin_servido,
    latest_snapshot,
    rechaza_parametros_desconocidos,
    records,
    scalp_persistence,
    validate_symbol,
    ventana_pedida,
)
from app.scalp_logic import (
    ABSORPTION_MIN_RATIO,
    PROFILE_WINDOWS,
    TRADING_PROFILES,
    compute_scalp_summary,
    context_metadata,
    cross_asset,
    cvd_matrix,
    data_quality,
    funding_context,
    hypothesis_evidence,
    liquidation_map,
    load_baselines,
    macro_context,
    market_impact,
    market_memory,
    oi_context,
    passive_flow,
    positioning_context,
    price_barriers,
    profile_view,
    reference_levels,
    resolve_matrix_as_of,
    scalp_context,
    setup_confirmation_bundle,
    spot_perp_flow,
    structure_detail,
    swing_score,
    trend_matrix,
    volatility_context,
)
from app.setups import DIRECTIONS, SETUP_LABELS, build_setup_context
from app.signal_outcomes import outcome_rows_sql
from app.signal_replay import con_la_regla_vigente, regla_vigente
from app.ventana_corta import matriz

router = APIRouter()
LOGGER = logging.getLogger(__name__)


@router.get("/api/snapshot")
async def snapshot(request: Request, symbol: str | None = None) -> Any:
    async with request.app.state.pool.acquire() as conn:
        if symbol:
            selected = validate_symbol(symbol)
            result = await latest_snapshot(conn, selected)
            if result is None:
                raise HTTPException(status_code=404, detail="No data")
            return result
        rows = await conn.fetch(
            """
            SELECT m.* FROM (SELECT DISTINCT unnest($1::text[]) AS symbol) s
            CROSS JOIN LATERAL (  -- la ultima por simbolo, por el indice (symbol, ts DESC): ver /api/healthz
              SELECT * FROM metrics_snapshot WHERE symbol >= s.symbol ORDER BY symbol, ts DESC LIMIT 1) m
            WHERE m.symbol = s.symbol ORDER BY m.symbol
            """,
            list(SETTINGS.SYMBOLS),
        )
        return records(rows)


@router.get("/api/carry/matriz")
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
    async with request.app.state.pool.acquire() as conn:
        return await matriz_de_carry(conn, list(SUPPORTED_SYMBOLS), dias)


@router.get("/api/market-impact")
async def market_impact_endpoint(request: Request, symbol: str) -> dict[str, Any]:
    """Impacto realizado (bps por millon de delta neto) contra su distribucion medida."""
    selected = validate_symbol(symbol)
    async with request.app.state.pool.acquire() as conn:
        return await market_impact(conn, selected)


@router.get("/api/positioning")
async def positioning(request: Request, symbol: str) -> dict[str, Any]:
    """Reparto long/short con percentil contra su propio historico de 30 dias."""
    selected = validate_symbol(symbol)
    async with request.app.state.pool.acquire() as conn:
        return await positioning_context(conn, selected)


@router.get("/api/desk/state")
async def desk_state(
    request: Request,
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
    async with request.app.state.pool.acquire() as conn:
        as_of = await resolve_matrix_as_of(conn)
        trend = await trend_matrix(conn, selected, as_of)
        matrix = await matriz(conn, selected, PROFILE_WINDOWS, as_of)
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


@router.get("/api/baselines")
async def metric_baselines(request: Request, symbol: str, metric: str = "delta_ratio") -> dict[str, Any]:
    """Distribucion medida que sustenta cada umbral. Sin esto el score seria caja negra."""
    selected = validate_symbol(symbol)
    if metric not in BASELINE_METRICS:
        raise HTTPException(status_code=422, detail=f"metric debe ser una de: {', '.join(BASELINE_METRICS)}")
    async with request.app.state.pool.acquire() as conn:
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


@router.get("/api/flow/spot-vs-perp")
async def flow_spot_vs_perp(
    request: Request,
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
    fin = fin_servido(a, b)
    async with request.app.state.pool.acquire() as conn:
        payload = await spot_perp_flow(conn, selected, interval, days, a, fin)
    declara_ventana(payload, a, b, fin)
    return payload


@router.get("/api/funding-context")
async def funding_context_endpoint(request: Request, symbol: str) -> dict[str, Any]:
    selected = validate_symbol(symbol)
    async with request.app.state.pool.acquire() as conn:
        return await funding_context(conn, selected)


@router.get("/api/liquidation-map")
async def liquidation_map_endpoint(request: Request, symbol: str) -> dict[str, Any]:
    selected = validate_symbol(symbol)
    async with request.app.state.pool.acquire() as conn:
        return await liquidation_map(conn, selected)


@router.get("/api/context-metadata")
async def context_metadata_endpoint(request: Request, symbol: str) -> dict[str, Any]:
    selected = validate_symbol(symbol)
    async with request.app.state.pool.acquire() as conn:
        return await context_metadata(conn, selected)


@router.get("/api/cross-asset")
async def cross_asset_endpoint(request: Request, symbol: str) -> dict[str, Any]:
    selected = validate_symbol(symbol)
    async with request.app.state.pool.acquire() as conn:
        return await cross_asset(conn, selected)


@router.get("/api/oi-context")
async def oi_context_endpoint(request: Request, symbol: str) -> dict[str, Any]:
    selected = validate_symbol(symbol)
    async with request.app.state.pool.acquire() as conn:
        return await oi_context(conn, selected)


@router.get("/api/volatility")
async def volatility_endpoint(request: Request, symbol: str) -> dict[str, Any]:
    selected = validate_symbol(symbol)
    async with request.app.state.pool.acquire() as conn:
        return await volatility_context(conn, selected)


@router.get("/api/passive-flow")
async def passive_flow_endpoint(request: Request, symbol: str) -> dict[str, Any]:
    selected = validate_symbol(symbol)
    async with request.app.state.pool.acquire() as conn:
        return await passive_flow(conn, selected)


@router.get("/api/cvd-matrix")
async def cvd_matrix_endpoint(request: Request, symbol: str) -> dict[str, Any]:
    selected = validate_symbol(symbol)
    async with request.app.state.pool.acquire() as conn:
        as_of = await resolve_matrix_as_of(conn)
        return await cvd_matrix(conn, selected, as_of)


@router.get("/api/macro-context")
async def macro_context_endpoint(request: Request, symbol: str) -> dict[str, Any]:
    selected = validate_symbol(symbol)
    async with request.app.state.pool.acquire() as conn:
        return await macro_context(conn, selected)


@router.get("/api/external-macro")
async def external_macro_endpoint(request: Request, symbol: str) -> dict[str, Any]:
    selected = validate_symbol(symbol)
    async with request.app.state.pool.acquire() as conn:
        external = await external_macro_context(
            conn, etf_configured=bool(SETTINGS.COINGLASS_API_KEY)
        )
        return align_with_internal(external, await swing_score(conn, selected))


@router.get("/api/data-confidence")
async def data_confidence(request: Request, symbol: str | None = None) -> dict[str, Any]:
    selected_symbols = [validate_symbol(symbol)] if symbol else list(SETTINGS.SYMBOLS)
    async with request.app.state.pool.acquire() as conn:
        rows = [await data_confidence_row(conn, selected) for selected in selected_symbols]
    return {"rows": rows}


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
# CERT1-N1 (CAP-10): BASE_RATE_SQL lee signal_outcome entera y en 140 pasaba de los 20 s que tiene una peticion (SOL, dos veces el
# 2026-12-24). La cuenta vigila_tasa_base una vez por hora y la peticion sirve la ultima, con su hora.
_BASE_RATE_CACHE: dict[str, dict[str, Any]] = {}  # simbolo -> la ultima cuenta que acabo
_BASE_RATE_FALLO: dict[str, str] = {}  # simbolo -> por que no acabo la ultima, si no acabo
BASE_RATE_TTL_S = 3600
BASE_RATE_REINTENTO_S = 300
BASE_RATE_PLAZO_S = 120
BASE_RATE_DIAS = 30
BASE_RATE_HORIZONTE_MIN = 60

# LAS TRES CIFRAS SALEN DE UNA SOLA PASADA, y los limites del arco entran COMO PARAMETRO en
# vez de resolverse con now() dentro: asi lo que se publica en `desde`/`hasta` es exactamente
# lo que se midio, y un check puede REPRODUCIRLO. Con `now()` dentro, cada reejecucion mide
# otra ventana y ninguna comparacion seria exacta.
#
# UNA SOLA VERSION DEL RESULTADO (L56-R), y es la 2: parte del punto medio de Binance congelado con la observacion.
# `{resultados}` es outcome_rows_sql(BASE_RATE_OUTCOME_VERSION): las filas guardadas con la 2 y, CALCULADAS al leer, las
# guardadas con la 1, asi que el dia del cambio no se vacia la tarjeta. `reference_price` es aqui el precio de PARTIDA
# del resultado (el punto medio), no signal_observation.reference_price, que es el ultimo cruce de cualquiera de los
# dos mercados. Las tres ultimas columnas dicen con cuantas filas se midio y de donde salen.
#
# Y UNA SOLA REGLA DE LA SEÑAL (OJO6-09), la que hoy se escribe: el filtro lo pone con_la_regla_vigente al ejecutar, y si la
# ventana empieza con otra regla se publica recortada (`ventana_pedida_desde`), que es lo que K95 vuelve a medir.
BASE_RATE_OUTCOME_VERSION = 2
# Con menos bloques que estos la tarjeta dice «pocos casos» y cuantos, y no «hay» ni «no hay» ventaja. Es el mismo minimo con
# el que los estudios de la señal juzgan un grupo (signal_walk_forward.DEFAULT_MIN_GROUP_N); no decide ninguna operacion.
BASE_RATE_MIN_BLOQUES = 30
BASE_RATE_SQL = """
WITH r AS (
  SELECT s.direction, s.actionable, o.entry_reference_price AS reference_price,
         o.end_price, o.directional_return_pct, o.market_return_pct,
         o.status, o.computed, o.final_reason,
         (EXTRACT(EPOCH FROM o.window_start)/60/$4)::bigint AS blk
  FROM {resultados} o
  JOIN signal_observation s ON s.observation_id = o.observation_id
  WHERE s.symbol = $1 AND s.is_periodic IS TRUE
    AND o.status <> 'pending' AND o.horizon_minutes = $4
    AND s.observed_at >= $2 AND s.observed_at < $3
),
p AS (
  SELECT * FROM r
  WHERE r.status = 'evaluated' AND r.end_price IS NOT NULL AND r.reference_price IS NOT NULL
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
                                                       AS arco_hasta,
       (SELECT COUNT(*) FROM p)                        AS filas_resultado,
       (SELECT COUNT(*) FROM p WHERE p.computed)       AS filas_calculadas,
       (SELECT COUNT(*) FROM r WHERE r.final_reason LIKE 'own_market_book%')
                                                       AS filas_sin_libro
FROM porbloque
"""

# EL ALCANCE. `ohlcv` daily llega mucho mas atras que la señal -762 dias contra 26.7-, asi
# que se puede decir con una cifra, y no con una impresion, en que percentil cae la unica
# ventana en la que la señal existe. El instrumento es EXTERNO al dato que se juzga.
BASE_RATE_ALCANCE_SQL = """
WITH d AS (
  SELECT ts::date AS dia, close
  FROM ohlcv WHERE interval='daily' AND symbol = $1
),
-- EL FIN DE LA VENTANA SE BUSCA POR FECHA (dia + n), no por filas: con LEAD, una fecha que
-- falta en ohlcv daily estiraba la ventana un dia sin decirlo (Z4-25). Sin ese cierre, no hay
-- ventana.
v AS (SELECT a.dia, 100.0*(f.close-a.close)/a.close AS ret
      FROM d a JOIN d f ON f.dia = a.dia + $2::int
      WHERE a.close > 0),
actual AS (SELECT ret FROM v WHERE dia = $3::date)
SELECT COUNT(*)                                              AS ventanas,
       ROUND(MIN(a.ret)::numeric, 2)                         AS ret_de_la_ventana_pct,
       -- NULLIF: sin la ventana actual no hay filas, y el percentil es «sin dato» (Z4-12).
       ROUND((100.0*COUNT(*) FILTER (WHERE v.ret < a.ret)/NULLIF(COUNT(*), 0))::numeric, 1) AS percentil,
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
# UN MINUTO SIN FILA NO ES UNA SEÑAL MUERTA (OJO6-10): nadie miro. Esa pareja sale tambien del denominador, y por eso el cruce
# es JOIN y no LEFT JOIN. Con el LEFT JOIN, cada reinicio del colector la daba por acabada.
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
FROM s JOIN o f ON f.mi = s.mi + 1
"""


# La frase de cada salida, por su codigo corto: el panel decide por `lectura_codigo` y no
# comparando frases (Z4-13 en pantalla: lo que no era «se come» se pintaba como ventaja).
LECTURAS_TASA_BASE = {
    "sin_dato": "sin dato: sin t_neta o sin coste de entrada que comparar",
    "se_come": "el coste de entrada se come la ventaja",
    "ventaja": "hay ventaja direccional medible ademas del coste de entrada",
    "desventaja": "hay desventaja direccional medible ademas del coste de entrada",
}


def lectura_codigo_tasa_base(t_neta: float | None, entrada: float) -> str:
    """La salida de la tarjeta, CUATRO y ninguna residual (Z4-13): antes «hay ventaja» era la
    rama por omision y la decian tambien t_neta nula, entrada 0 y t_neta <= -2."""
    if t_neta is None or entrada == 0:
        return "sin_dato"
    if abs(t_neta) < 2:
        return "se_come"
    if t_neta >= 2:
        return "ventaja"
    return "desventaja"


def lectura_tasa_base(t_neta: float | None, entrada: float) -> str:
    return LECTURAS_TASA_BASE[lectura_codigo_tasa_base(t_neta, entrada)]


def _version_de_la_tasa_base(fila: asyncpg.Record) -> str:
    """Con que version del resultado se midio y con cuantas filas. Va dentro de textos que la ruta ya servia."""
    calculadas = int(fila["filas_calculadas"])
    return (
        f"resultado version {BASE_RATE_OUTCOME_VERSION}, desde el punto medio de Binance: {fila['filas_resultado']} filas, "
        f"{int(fila['filas_resultado']) - calculadas} guardadas y {calculadas} calculadas sobre filas de la version 1; "
        f"{fila['filas_sin_libro']} sin libro valido de Binance, no evaluables"
    )


async def signal_base_rate(conn: asyncpg.Connection, symbol: str) -> dict[str, Any]:
    """La tasa base de la señal, con su alcance pegado. Es la tarjeta de evidencia.

    TRES CIFRAS Y NO UNA, porque una sola no distingue las dos hipotesis que importan:
      ventaja_bruta   lo que el minuto accionable rinde de mas -o de menos- que el minuto en
                      que el producto dice que no hay setup, por el lado que el mismo nombra.
      coste_entrada   donde entra respecto al precio medio de su propia ventana. Positivo =
                      el largo compra por encima y el corto vende por debajo. «Donde entra» es
                      el punto medio de Binance de la observacion (resultado version 2).
      ventaja_neta    la misma comparacion midiendo desde el precio medio del bloque. Es la
                      ventaja DIRECCIONAL, sin el punto de partida.
    Si `neta` es indistinguible de cero y `bruta` es negativa, lo que se mide no es que la
    señal se equivoque: es lo que cuesta entrar donde entra.

    `t_neta` viaja al lado a proposito y es el CONTROL de la lectura: sin el, un cero podria
    ser «no hay efecto» o «no hay muestra», y son cosas distintas.

    Es LA CUENTA, y no la llama ninguna peticion: la corre vigila_tasa_base una vez por hora y la ruta sirve lo ultimo que
    salio (tasa_base_servida). El `as_of` es el del CALCULO, no el de la peticion.

    SOLO LA REGLA EN VIGOR (OJO6-09), que va nombrada y con su fecha en `lectura`, o en `motivo` cuando no hay bastantes
    bloques: entonces `available` es false y se dice «pocos casos» con cuantos.
    """
    hasta = datetime.now(UTC)
    desde = hasta - timedelta(days=BASE_RATE_DIAS)
    regla = await regla_vigente(conn, symbol, desde, hasta)
    if regla.desde is not None and not regla.cubre_la_ventana:
        desde = regla.desde
    fila = await conn.fetchrow(
        con_la_regla_vigente(BASE_RATE_SQL).replace("{resultados}", outcome_rows_sql(BASE_RATE_OUTCOME_VERSION)),
        symbol, desde, hasta, BASE_RATE_HORIZONTE_MIN, timeout=BASE_RATE_PLAZO_S,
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
    bloques = 0 if fila is None else int(fila["bloques"])
    pocos = (
        f"pocos casos: {bloques} bloques de {BASE_RATE_HORIZONTE_MIN} min con señal y base a la vez y hacen falta "
        f"{BASE_RATE_MIN_BLOQUES} · {regla.texto()}"
        + (f" · {_version_de_la_tasa_base(fila)}" if fila is not None else "")
    ) if bloques < BASE_RATE_MIN_BLOQUES else None
    if not bloques:
        base.update({"available": False, "motivo": pocos})
        return base

    arco_desde = fila["arco_desde"]
    arco_hasta = fila["arco_hasta"]
    dias_reales = round((arco_hasta - arco_desde).total_seconds() / 86400.0, 2)
    base.update({
        "arco_desde": arco_desde.isoformat(),
        "arco_hasta": arco_hasta.isoformat(),
        "dias_de_arco": dias_reales,
    })

    dias_ventana = max(1, int(dias_reales))
    fin_ventana = arco_desde.date() + timedelta(days=dias_ventana)
    alcance: dict[str, Any] = {
        "available": False,
        "motivo": f"sin dato: ohlcv daily sin el cierre de {arco_desde.date()} o el de {fin_ventana}",
    }
    # EL ALCANCE SE SITUA SOBRE EL ARCO REAL, no sobre la ventana pedida. Con la pedida, el
    # percentil de BTC salia 96.1 y con el arco real 95.8: son tres dias de diferencia y una
    # cifra distinta. Medido antes de dejarlo asi.
    # L39-P: la diaria cerrada que aun no tiene su ultima hora se rehace o falta (datos/ohlcv.py finales); la de hoy, en
    # curso, sigue entrando como antes.
    fa = await conn.fetchrow(
        BASE_RATE_ALCANCE_SQL.replace("FROM ohlcv", "FROM " + tabla_finales("$1", "daily", "$4"), 1),
        symbol, dias_ventana, arco_desde.date(), hasta,
    )
    if fa is not None and fa["ventanas"] and fa["percentil"] is not None:
        alcance = {
            "available": True,
            "percentil_de_la_ventana": float(fa["percentil"]),
            "ventanas_comparadas": int(fa["ventanas"]),
            "ret_de_la_ventana_pct": float(fa["ret_de_la_ventana_pct"]),
            "mediana_historica_pct": float(fa["mediana_pct"]),
            "ventanas_negativas": int(fa["ventanas_negativas"]),
            "dias_de_la_ventana": dias_ventana,
            "fuente": "ohlcv daily del mismo simbolo",
        }

    # CERO SEÑALES NO ES UNA SUPERVIVENCIA DE CERO: es que no se pudo medir, y entonces la
    # frase de la tarjeta no puede apoyarse en ella. Misma regla de tres estados de siempre.
    supervivencia: dict[str, Any] = {
        "supervivencia_1min_pct": None,
        "supervivencia_n": 0,
        "supervivencia_definicion": (
            "el minuto siguiente es periodico, accionable y con la MISMA direccion; si no se escribio, no cuenta"
        ),
    }
    fs = await conn.fetchrow(con_la_regla_vigente(SUPERVIVENCIA_SQL), symbol, desde, hasta, timeout=BASE_RATE_PLAZO_S)
    if fs is not None and fs["senales"]:
        supervivencia["supervivencia_n"] = int(fs["senales"])
        supervivencia["supervivencia_1min_pct"] = round(
            100.0 * int(fs["siguen_vivas"]) / int(fs["senales"]), 1
        )

    bruta = float(fila["ventaja_bruta_pct"])
    neta = float(fila["ventaja_neta_pct"])
    entrada = float(fila["coste_entrada_pct"])
    t_neta = None if fila["t_neta"] is None else float(fila["t_neta"])
    lectura_codigo = lectura_codigo_tasa_base(t_neta, entrada)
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
        "lectura": f"{LECTURAS_TASA_BASE[lectura_codigo]} · {regla.texto()} · {_version_de_la_tasa_base(fila)}",
        "lectura_codigo": lectura_codigo,
        "alcance": alcance,
    })
    if pocos:  # las cifras se quedan para quien audite; la tarjeta no las pinta, porque no estan disponibles
        base.update({"available": False, "motivo": pocos, "lectura": pocos, "lectura_codigo": "pocos_casos"})
    return base


async def calcula_tasa_base(pool: asyncpg.Pool, symbol: str) -> bool:
    """Una cuenta de la tasa base, con su propio plazo. Si no acaba, queda la anterior con su hora y por que no hay otra."""
    try:
        async with pool.acquire() as conn, conn.transaction():
            await conn.execute(f"SET LOCAL statement_timeout = '{BASE_RATE_PLAZO_S}s'")
            _BASE_RATE_CACHE[symbol] = await signal_base_rate(conn, symbol)
    except Exception as exc:  # noqa: BLE001 - se apunta y se reintenta: la tarea no puede morir por una cuenta
        LOGGER.warning("signal_base_rate_failed symbol=%s error=%s", symbol, type(exc).__name__)
        _BASE_RATE_FALLO[symbol] = type(exc).__name__
        return False
    _BASE_RATE_FALLO.pop(symbol, None)
    return True


async def vigila_tasa_base(pool: asyncpg.Pool) -> None:
    """La tasa base de cada simbolo, uno detras de otro, al arrancar y cada hora; la que falla, a los BASE_RATE_REINTENTO_S."""
    toca = {s: 0.0 for s in SUPPORTED_SYMBOLS if s in SETTINGS.SYMBOLS}
    while toca:
        for simbolo, cuando in toca.items():
            if time.monotonic() >= cuando:
                acabo = await calcula_tasa_base(pool, simbolo)
                toca[simbolo] = time.monotonic() + (BASE_RATE_TTL_S if acabo else BASE_RATE_REINTENTO_S)
        await asyncio.sleep(max(0.0, min(toca.values()) - time.monotonic()))


def tasa_base_servida(symbol: str) -> dict[str, Any]:
    """La ultima cuenta que acabo, con su hora en el texto que la tarjeta ya pinta. Sin ninguna, por que no la hay."""
    base, fallo = _BASE_RATE_CACHE.get(symbol), _BASE_RATE_FALLO.get(symbol)
    if base is None:
        return {"available": False, "motivo": f"sin dato: la consulta fallo ({fallo})" if fallo
                else "sin dato: la tasa base se calcula una vez por hora y la primera cuenta desde el arranque aun no ha acabado"}
    hora = f" · calculado el {base['as_of'][:16].replace('T', ' ')} UTC" + (f"; la ultima cuenta fallo ({fallo})" if fallo else "")
    return {**base, **{k: base[k] + hora for k in ("lectura", "motivo") if k in base}}


@router.get("/api/dashboard/state")
async def dashboard_state(request: Request, symbol: str) -> dict[str, Any]:
    selected = validate_symbol(symbol)
    async with request.app.state.pool.acquire() as conn:
        snap = await latest_snapshot(conn, selected)
        ctx = await scalp_context(conn, selected)
        setup_result = None
        cvd_swing = None
        barriers = await price_barriers(conn, selected)
        memory = await market_memory(conn, selected)
        persistencia = await scalp_persistence(conn, selected)
        if snap:
            daily_result = await daily_data(conn, selected, 730)
            await enmascara_para_leer(conn, selected, daily_result["rows"], lectura_90=cvd_sesiones_de_la_cota)
            setup_result = evaluate_setups(snap, daily_result["rows"][-60:])
            cvd_swing = cvd_swing_read(daily_result["rows"])
    return {
        "symbol": selected,
        "snapshot": snap,
        "scalp": compute_scalp_summary(ctx),
        # el rotulo de la tarjeta de corto, MEDIDO. Ver scalp_persistence().
        "scalp_persistence": persistencia,
        # la tasa base de la señal CON SU ALCANCE, de la ultima cuenta: si fallo, ese bloque lo dice y el resto se sirve (Z4-12).
        "signal_base_rate": tasa_base_servida(selected),
        "setup": setup_result,
        "cvd_swing": cvd_swing,
        "barriers": barriers,
        "market_memory": memory,
    }


@router.get("/api/flujo/neto")
async def flujo_neto_ruta(
    request: Request, symbol: str, rango: str | None = None, desde: str | None = None,
) -> dict[str, Any]:
    return await _orderflow(request, ("symbol", "rango", "desde"), flujo_neto.neto,
                            symbol=symbol, rango=rango, desde=desde)
