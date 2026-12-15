"""Las GET de /api/signals/* (fase 2, PR 26a · T16c): el ledger de senales y lo que cuelga de el (resultados,
ejecucion, reproduccion y visibilidad), movidas de app/api.py sin cambiar ninguna respuesta. app/api.py las monta con
include_router."""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from typing import Annotated, Any

from fastapi import APIRouter, HTTPException, Query, Request

from app.rutas.comun import _utc_iso, rechaza_parametros_desconocidos, records, validate_symbol

router = APIRouter()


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


@router.get("/api/signals/ledger")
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

    async with request.app.state.pool.acquire() as conn:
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


@router.get("/api/signals/outcomes")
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

    async with request.app.state.pool.acquire() as conn:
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


@router.get("/api/signals/execution")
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

    async with request.app.state.pool.acquire() as conn:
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


@router.get("/api/signals/replay")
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

    async with request.app.state.pool.acquire() as conn:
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


@router.get("/api/signals/visibility")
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

    async with request.app.state.pool.acquire() as conn:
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
