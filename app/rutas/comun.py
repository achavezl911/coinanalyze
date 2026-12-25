"""Lo que comparten app/api.py y las rutas de app/rutas/ (fase 2, PR 25 · T16b): el simbolo, las filas, el
enmascarado de huecos, el formato UTC, el rechazo de lo desconocido y la llamada comun del orderflow. Y (PR 26a ·
T16c, C0b) los ayudantes de app/api.py que usan rutas de dos o mas grupos de PR 26-27: la ultima foto, el diario, la
ventana pedida y la persistencia de la senal. Y (PR 27) STATIC_DIR, de las paginas y del montaje de /static."""

from __future__ import annotations

import time
from collections.abc import Awaitable, Callable
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

import asyncpg
from fastapi import HTTPException, Request

from app import orderflow_lectura
from app.config import SIMBOLO_POR_NOMBRE, SUPPORTED_SYMBOLS, activo_pedido, get_settings
from app.daily_agg import liquidaciones_que_faltan
from app.data_gaps import GapRequirement, blocking_requirement_keys
from app.interpretation import daily_flow_read, motivo_sin_racha, racha_diaria
from app.metrics import sesiones_con_hueco
from app.scalp_logic import as_float
from app.signal_replay import con_la_regla_vigente, regla_vigente

SETTINGS = get_settings()


def validate_symbol(symbol: str) -> str:
    """El simbolo canonico de lo pedido (T19: el canonico o el activo, app/config.py SIMBOLO_POR_NOMBRE)."""
    pedido = symbol.upper()
    canonico = SIMBOLO_POR_NOMBRE.get(pedido, pedido)
    if canonico not in SETTINGS.SYMBOLS or canonico not in SUPPORTED_SYMBOLS:
        raise HTTPException(status_code=404, detail="Unknown symbol")
    return canonico


def records(rows: list[asyncpg.Record]) -> list[dict[str, Any]]:
    return [dict(row) for row in rows]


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


def _utc_iso(value: datetime | None) -> str | None:
    """El ledger no filtra la zona horaria del servidor: siempre UTC y siempre con Z."""
    if value is None:
        return None
    return value.astimezone(UTC).isoformat().replace("+00:00", "Z")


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


# OF-1 · EL DATO DEL ORDER-FLOW (campana 140). La logica vive en app/orderflow_lectura.py; aqui solo se rechaza lo
# que no se reconoce y un parametro imposible se traduce a 422 con su motivo, nunca a un recorte en silencio.
async def _orderflow(
    request: Request, conocidos: tuple[str, ...], lectura: Callable[..., Any], **parametros: Any
) -> dict[str, Any]:
    rechaza_parametros_desconocidos(request, conocidos)
    if "symbol" in parametros:  # T19: tambien el simbolo canonico
        parametros["symbol"] = activo_pedido(parametros["symbol"])
    try:
        async with request.app.state.pool.acquire() as conn:
            respuesta = await lectura(conn, **parametros)
    except orderflow_lectura.Peticion as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return {**respuesta, "as_of": _utc_iso(datetime.now(UTC))}


VENTANA_POR_DEFECTO = timedelta(hours=1)


def ventana_por_defecto(desde: str | None, hasta: str | None) -> tuple[str | None, str | None]:
    """T19 · las rutas de orderflow y libro que exigen ventana: sin desde NI hasta, la ultima hora CERRADA (en borde de
    hora UTC, que vale para el marco por defecto y para la rejilla de 60 min de grandes-zona); la respuesta la dice en
    su desde/hasta. Con uno de los dos, tal cual: la lectura dice lo que falta, como hoy."""
    if desde is not None or hasta is not None:
        return desde, hasta
    fin = datetime.now(UTC).replace(minute=0, second=0, microsecond=0)
    return _utc_iso(fin - VENTANA_POR_DEFECTO), _utc_iso(fin)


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
    enmascara: Callable[[list[dict[str, Any]]], Awaitable[None]] | None = None,
) -> dict[str, Any]:
    """Las sesiones servidas y lo que se concluye de ellas.

    `enmascara` anula en las filas lo que un hueco declarado invalida, y corre ANTES de concluir: la racha, la lectura
    rapida y las dos clasificaciones de la fila salen de la fila ya enmascarada, nunca de una cifra que la misma
    respuesta calla. Los percentiles tampoco: ordenan solo las sesiones que se sirven, tambien las de fuera de `days`, asi
    que las que calla un hueco no entran en el orden (REV-3), con o sin `enmascara`: quien enmascara despues lee los mismos.
    """
    historia = await conn.fetch(
        "SELECT session_date FROM daily_session_agg WHERE symbol=$1 AND ($2::date IS NULL OR session_date <= $2)",
        symbol, through_session_date)
    calladas = await sesiones_con_hueco(conn, symbol, [h["session_date"] for h in historia])
    rows = await conn.fetch(
        """
        WITH spot_hist AS (
          SELECT session_date, percent_rank() OVER (ORDER BY cvd_spot_usd) * 100 AS pct_spot
          FROM daily_session_agg
          WHERE symbol=$1 AND cvd_spot_usd IS NOT NULL
            AND ($3::date IS NULL OR session_date <= $3) AND session_date <> ALL($4::date[])
        ), diff_hist AS (
          SELECT session_date, percent_rank() OVER (ORDER BY cvd_diff_usd) * 100 AS pct_diff
          FROM daily_session_agg
          WHERE symbol=$1 AND cvd_diff_usd IS NOT NULL
            AND ($3::date IS NULL OR session_date <= $3) AND session_date <> ALL($4::date[] || $5::date[])
        ), selected AS (
          SELECT * FROM daily_session_agg
          WHERE symbol=$1 AND ($3::date IS NULL OR session_date <= $3)
          ORDER BY session_date DESC LIMIT $2
        ), dated AS (  -- una fecha SIN FILA reinicia el acumulado igual que un NULL: la regla de DAILY_HISTORY_QUERY (TAB-1, F9)
          SELECT selected.*, COALESCE(session_date - lag(session_date) OVER (ORDER BY session_date) > 1, false) AS after_absent
          FROM selected
        ), segmented AS (
          SELECT dated.*,
                 SUM(CASE WHEN cvd_spot_usd IS NULL OR after_absent THEN 1 ELSE 0 END)
                   OVER (ORDER BY session_date) AS spot_gap_group,
                 SUM(CASE WHEN cvd_diff_usd IS NULL OR after_absent THEN 1 ELSE 0 END)
                   OVER (ORDER BY session_date) AS diff_gap_group
          FROM dated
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
               sh.pct_spot AS cvd_spot_rank,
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
        symbol, days, through_session_date, calladas["spot_trades"], calladas["ohlcv_1min"],
    )
    values = records(rows)
    if enmascara is not None:
        await enmascara(values)
        for row in values:
            for clasificacion in ("flow_direction", "price_response"):
                if row[clasificacion] is None:  # el CASE de arriba nunca da NULL: la anulo la mascara
                    row[clasificacion] = "sin_dato"
    # null y no 0 si la ultima sesion no tiene CVD spot: 0 es una sesion medida que quedo plana (LR5-N3).
    measured = bool(values) and as_float(values[-1].get("cvd_spot_usd")) is not None
    streak = racha_diaria(values) if measured else None
    quick_read = daily_flow_read(values)
    for row in values:  # el rango sin redondear es para decidir el cuartil; se sirve el redondeado
        row.pop("cvd_spot_rank", None)
    return {
        "symbol": symbol,
        "streak": streak,
        "streak_source": "cvd_spot_usd" + ("" if measured else motivo_sin_racha(values)),
        "rows": values,
        "through_session_date": (
            str(through_session_date) if through_session_date is not None else None
        ),
        "projection_latest_session_date": (
            str(values[-1]["session_date"]) if values else None
        ),
        "temporal_semantics": "mutable_current_projection",
        "knowledge_time_replay": False,
        "quick_read": quick_read,
        "sources": DAILY_SOURCES,
        "coverage_note": (
            "session_coverage_version=NULL significa legacy/unverified. En v1/v2 cada pata se publica "
            "solo con lo suyo medido sobre la duracion DST real. "
            "precio, volumen y cvd_fut_usd: el 95 % de las velas de 1 min. "
            "cvd_spot_usd e inst_delta_usd: el 95 % de los segundos de la sesion escuchados en los "
            "dos mercados. cvd_fut_2v_usd: igual, en segundos (las sesiones escritas antes de contar "
            "segundos, las dos por minutos con fila). OI: el 95 % de sus muestras de 5 min. "
            "funding: el 95 % de sus muestras de 5 min. liquidaciones: no van por porcentaje, sino "
            "por el barrido del historico que cubre la sesion entera. "
            "NULL no significa cero. liquidation_coverage_version=NULL significa que una suma "
            "de liquidaciones no es publicable como total de sesion. "
            "liquidation_coverage_version=1: el historico publicado cubre la sesion entera. "
            "liquidation_coverage_version=2: suma reconstruida despues con nuestra serie de 5 min, "
            "sin ese certificado; liquidation_observed_at es la hora en que se rehizo."
            + await liquidaciones_que_faltan(conn, symbol, rows)
        ),
    }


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


def fin_servido(a: datetime | None, b: datetime | None) -> datetime | None:
    """El fin de la ventana, fijado UNA vez por peticion y ANTES de la primera consulta: el pedido o, abierto, ahora.

    El mismo instante va a la productora y a declara_ventana. Con dos lecturas del reloj, una vela que cierra entre las
    dos queda fuera de la respuesta y dentro de la ventana que la respuesta declara. Sin `desde` no hay ventana que
    declarar: None, y el retroceso lo cuenta la productora con su propio (y unico) reloj.
    """
    return b if a is None or b is not None else datetime.now(UTC)


def declara_ventana(
    payload: dict[str, Any], a: datetime | None, b: datetime | None, fin: datetime | None
) -> None:
    """Echa la ventana que SE USO, no la que se pidio. Con fin abierto son distintas: `b` es lo pedido (None = abierto)
    y `fin` -el de fin_servido(a, b)- el instante que recibio la productora.

    MUTA y devuelve None A PROPOSITO. Devolverla y escribir `return declara_ventana(...)`
    cambia la productora que K31 lee del AST (K31-cubos.py:99-115): pasaria a ser esta
    ayudante compartida en vez de la productora real, y tres rutas distintas apareceerian
    compartiendo origen. Un envoltorio de formato no puede cambiar de quien es el dato.
    """
    if a is None:
        return
    assert fin is not None  # fin_servido lo da siempre que hay `desde`: aqui no se vuelve a leer el reloj
    payload["ventana_servida"] = {
        "desde": a.isoformat(),
        "hasta": fin.isoformat(),
        "fin_abierto": b is None,
        "auditable": b is not None,
        "nota": (
            "el retroceso «days» NO se aplico: manda la ventana pedida"
            if b is not None
            else "fin abierto: se sirvio hasta el instante de arriba, que es el que hay que "
                 "repetir para volver a obtener esta respuesta"
        ),
    }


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
PERSISTENCIA_MIN_EPISODIOS = 30  # con menos, «pocos casos» y cuantos: el minimo con que los estudios juzgan un grupo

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

    SOLO LA REGLA EN VIGOR (OJO6-09): si empezo a regir dentro de los 30 dias, `dias` dice los que lleva y no 30.
    """
    ahora = time.monotonic()
    hit = _PERSISTENCIA_CACHE.get(symbol)
    if hit and ahora - hit[0] < PERSISTENCIA_TTL_S:
        return hit[1]
    hasta = datetime.now(UTC)
    regla = await regla_vigente(conn, symbol, hasta - timedelta(days=PERSISTENCIA_DIAS), hasta)
    dias: float = PERSISTENCIA_DIAS
    if regla.desde is not None and not regla.cubre_la_ventana:  # hacia abajo: esos dias no llegan a la regla anterior
        dias = int((hasta - regla.desde).total_seconds() / 86400 * 1000) / 1000
    fila = await conn.fetchrow(con_la_regla_vigente(PERSISTENCIA_SQL), symbol, PERSISTENCIA_DIAS)
    episodios = int(fila["episodios"])  # un COUNT: siempre hay fila y siempre hay numero
    if episodios < PERSISTENCIA_MIN_EPISODIOS:
        # CERO EPISODIOS NO ES UNA PERSISTENCIA DE CERO: es que no se pudo medir.
        out = {
            "available": False,
            "motivo": f"pocos casos: {episodios} episodios accionables y hacen falta {PERSISTENCIA_MIN_EPISODIOS} · {regla.texto()}",
            "dias": dias,
            "as_of": datetime.now(UTC).isoformat(),
        }
    else:
        out = {
            "available": True,
            "mediana_min": int(fila["mediana"]),
            "p90_min": int(fila["p90"]),
            "maximo_min": int(fila["maximo"]),
            "episodios": episodios,
            "minutos_muestra": int(fila["minutos_muestra"]),
            "p90_no_accionable_min": (None if fila["p90_no_accionable"] is None
                                      else int(fila["p90_no_accionable"])),
            "dias": dias,
            "as_of": datetime.now(UTC).isoformat(),
            "etiqueta": f"mediana {int(fila['mediana'])} min · p90 {int(fila['p90'])} min",
        }
    _PERSISTENCIA_CACHE[symbol] = (ahora, out)
    return out


# PR 27 · el static/ de la raiz del arbol (app/rutas/comun.py -> tres niveles arriba, como dos desde app/api.py): lo
# sirven las paginas de app/rutas/paginas.py y lo monta app/api.py en /static.
STATIC_DIR = Path(__file__).resolve().parent.parent.parent / "static"
if not STATIC_DIR.is_dir():
    # un despliegue que instale el paquete en el venv (lo hacia el guion retirado en
    # D-03) deja en site-packages una copia sin static/. Al importarse de ahi, resolver contra
    # el WorkingDirectory del servicio en vez de reventar en el mount.
    STATIC_DIR = Path.cwd() / "static"
