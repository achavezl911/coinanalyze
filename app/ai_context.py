from __future__ import annotations

from contextlib import asynccontextmanager
from datetime import UTC, date, datetime, timedelta
from typing import Any, Literal

import asyncpg

from app.analysis_prompt import ANALYSIS_PROMPT
from app.config import WS_SYMBOL_MAP, get_settings
from app.daily_agg import (
    DAILY_VERDICT_LOGIC_VERSION,
    DAILY_VERDICT_OUTCOME_VERSION,
    liquidaciones_que_faltan,
    sesiones_por_version,
    versiones_de_veredicto,
)
from app.db import EDADES_MAX_S, ai_context_required_max_ages, required_heartbeat_failures
from app.direccion import con_motivo_del_nivel
from app.divergencias import INTRADAY_WINDOWS
from app.external_macro import align_with_internal, external_macro_context
from app.field_disambiguation import ENVELOPE_KEY as DISAMBIGUATION_KEY
from app.field_disambiguation import build as build_field_disambiguation
from app.interpretation import (
    cvd_sesiones_de_la_cota,
    cvd_swing_read,
    evaluate_setups,
    notas_de_lo_callado,
)
from app.metrics import (
    SESION_COMPARABLE_SQL,
    corte_de_las_liquidaciones,
    enmascara_para_leer,
    sesiones_con_hueco,
)
from app.scalp_logic import (
    _ALERT_HORIZONS,
    _DIVERGENCE_WINDOWS,
    _MS_LAYER_HORIZONS,
    _PF_HORIZONS,
    _TREND_TF,
    EXECUTION_PROFILES,
    as_float,
    compute_scalp_summary,
    context_metadata,
    cross_asset,
    data_quality,
    divergence_scan,
    feed_quality_view,
    funding_context,
    futures_flow_windows,
    horizon_structure,
    liquidation_burst,
    liquidation_map,
    macro_context,
    market_impact,
    market_memory,
    market_structure,
    oi_context,
    positioning_context,
    price_barriers,
    reference_levels,
    resolve_matrix_as_of,
    scalp_absorption,
    scalp_basis,
    scalp_context,
    scalp_liquidations,
    spot_flow_windows,
    structure_detail,
    volatility_context,
    volume_profile,
    wyckoff_context,
)
from app.scalp_logic import compute_swing_score as _compute_swing_score
from app.scalp_logic import passive_flow as _passive_flow
from app.scalp_logic import trend_matrix as _trend_matrix

# LA CLASIFICACION DEL REGISTRO SE IMPORTA, NO SE COPIA. La palabra que DECIDE pone en 30 px
# tiene que decir la MISMA direccion que el registro de senales guarda para esa observacion; con
# una copia, las dos versiones se separarian en silencio, que es la forma exacta del defecto de
# la campana 132. Y se importa la FUNCION entera, no sus conjuntos de estados: el registro cierra
# la puerta antes de mirar el estado -libro, cobertura- y ahi no guarda ninguna direccion.
from app.signal_ledger import classify_signal_observation
from app.ventana_corta import matriz, matriz_cvd

AIProfile = Literal["lite", "default", "pro", "max"]


def field_disambiguation() -> dict[str, Any]:
    """El glosario de homonimos del sobre, construido con los horizontes DE LOS CALCULOS.

    Las seis tuplas salen de scalp_logic y no de una copia: si alguien anade un marco a
    `_TREND_TF` o mueve un tramo de `_MS_LAYER_HORIZONS`, el glosario lo dice sin que nadie
    se acuerde de editarlo. Es identico para los tres simbolos -no depende de ninguno-, asi
    que en el bundle viaja una sola vez en la raiz, como el prompt.
    """
    return build_field_disambiguation(
        alert_horizons=tuple(label for label, _u, _g in _ALERT_HORIZONS),
        trend_timeframes=tuple(label for label, _u, _k in _TREND_TF),
        layer_horizons=tuple(_MS_LAYER_HORIZONS.values()),
        intraday_divergence_windows=tuple(label for label, _s in INTRADAY_WINDOWS),
        session_divergence_windows=tuple(label for label, _s in _DIVERGENCE_WINDOWS),
        passive_horizons=tuple(label for label, _s in _PF_HORIZONS),
    )

PROFILE_LIMITS: dict[AIProfile, dict[str, Any]] = {
    "lite": {
        "signals": 3,
        "liq_levels": 5,
        "liq_minutes": 30,
        "delta_windows": [("1m", 60), ("3m", 180), ("15m", 900)],
        "include_setup": False,
        "include_recent_signals": True,
        # lite es el unico perfil que sigue SIN el bloque intradia, y para eso existe: es
        # el que se pide cuando el presupuesto de tokens manda. Cuesta 797 tokens medidos
        # -de 652 a 1449 en la seccion-, el 2.3 % de la foto. Antes aqui ponia "~1.9k
        # tokens", que estaba 2.4 veces alto y era la cifra que sostenia dejarlo fuera de
        # todos los perfiles baratos.
        "include_intraday_divergences": False,
    },
    "default": {
        "signals": 6,
        "liq_levels": 8,
        "liq_minutes": 60,
        "delta_windows": [("15s", 15), ("1m", 60), ("3m", 180), ("5m", 300), ("15m", 900)],
        "include_setup": True,
        "include_recent_signals": True,
        # PUERTA ABIERTA POR ALEJANDRO el 2026-08-26, con las dos salidas medidas delante.
        # El panel tiene que pintar las divergencias intradia (K43: la foto trae lo que la
        # ruta trae) y habia dos formas de conseguirlo:
        #   (a) meterlo aqui: 797 tokens por ENVIO al modelo, y los envios del ai-bridge son
        #       CINCO en dos meses -12365 skip_no_structural_change frente a 5 analisis, el
        #       ultimo el 2026-07-16-, o sea unos 4000 tokens cada dos meses;
        #   (b) que el panel pidiese profile=pro: 24454 B de mas por refresco a razon de
        #       ~4000 refrescos diarios, unos 98 MB/dia, todos los dias.
        # Los tokens de (b) no cuentan -el panel no es un modelo- y los bytes de (a) tampoco
        # -el modelo no paga bytes-, asi que por lo que cada una paga de verdad hay seis
        # ordenes de magnitud entre las dos. Eligio (a).
        # EL RIESGO, dicho y no escondido: si algun dia se abre la cadencia de analisis,
        # estos 797 tokens pasan a pagarse en CADA llamada. Sigue siendo el 2.3 % de la
        # foto, pero deja de ser gratis y entonces toca volver a mirar esto.
        "include_intraday_divergences": True,
    },
    "pro": {
        "signals": 12,
        "liq_levels": 15,
        "liq_minutes": 180,
        "delta_windows": [
            ("15s", 15),
            ("30s", 30),
            ("1m", 60),
            ("3m", 180),
            ("5m", 300),
            ("15m", 900),
        ],
        "include_setup": True,
        "include_recent_signals": True,
        "include_intraday_divergences": True,
        "daily_sessions": 30,
    },
    # Sin recortes: para pegar el JSON en una IA por web, donde el coste en tokens no
    # es la restriccion. Trae el trimestre de sesiones para que el modelo pueda juzgar
    # estructura y no solo la foto de hoy.
    "max": {
        "signals": 24,
        "liq_levels": 25,
        "liq_minutes": 240,
        "delta_windows": [
            ("15s", 15),
            ("30s", 30),
            ("1m", 60),
            ("3m", 180),
            ("5m", 300),
            ("15m", 900),
            ("30m", 1800),
            ("1h", 3600),
            ("4h", 14400),
        ],
        "include_setup": True,
        "include_recent_signals": True,
        "include_intraday_divergences": True,
        "daily_sessions": 90,
        "include_verdicts": True,
    },
}
for _name, _limits in PROFILE_LIMITS.items():
    _limits.setdefault("daily_sessions", 0)
    _limits.setdefault("include_verdicts", False)

SIGNIFICANT_FIELDS = {
    "price",
    "oi",
    "oi_chg_24h_pct",
    "oi_vol_24h_ratio",
    "vol_24h",
    "spot_vol_24h",
    "delta_3min",
    "cvd_session",
    "cvd_nyse_session",
    "cvd_spot_24h",
    "cvd_spot_session",
    "cvd_spot_imbalance_24h",
    "cvd_fut_imbalance_24h",
    "cvd_diff_24h",
    "cvd_diff_ses",
    "fr_avg",
    "pfr_avg",
    "pfr_fr_div",
    "long_liq_24h",
    "short_liq_24h",
    "whale_intensity",
    "whale_label",
    "regime_score",
    "regime_label",
    "regime_logic_version",
    "price_dir_1h",
    "btr_15m",
    "btr_1h",
    "btr_24h",
    # Los cinco de abajo los pinta /api/dashboard/state desde la MISMA fila y este filtro
    # los tiraba, asi que la foto llevaba la cifra sin poder decir de cuando es: ts es el
    # instante de la instantanea, y metrics_cutoff_at y price_cutoff_at son los dos cierres
    # de ventana que K38 obliga a declarar -sin ellos, "cambio de 5m" puede ser de 20m y no
    # hay como saberlo-. Medido el 2026-08-26 contra 140: 6 nombres de dashboard/state.
    # snapshot no estaban en la foto (symbol si esta, en la raiz del sobre).
    "ts",
    "metrics_cutoff_at",
    "price_cutoff_at",
    "liq_ratio_24h",
    "oi_bybit",
}


def normalize_profile(profile: str) -> AIProfile:
    value = profile.strip().lower()
    if value in PROFILE_LIMITS:
        return value  # type: ignore[return-value]
    raise ValueError(f"profile must be one of: {', '.join(PROFILE_LIMITS)}")


def _round_number(value: object, digits: int = 4) -> object:
    number = as_float(value)
    if number is None:
        return value
    if abs(number) >= 1000:
        return round(number, 2)
    if abs(number) >= 10:
        return round(number, 3)
    return round(number, digits) or (float(f"{number:.2g}") if number else 0.0)  # lo pequeno no es cero (TAB-1)


def compact_value(value: Any) -> Any:
    if isinstance(value, bool):
        return value
    if isinstance(value, datetime):
        return value.isoformat()
    # date NO es subclase de datetime (es al reves): sin esta rama, session_date llegaba
    # intacto a json.dumps() en rough_token_estimate y reventaba el endpoint.
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, dict):
        return compact_dict(value)
    if isinstance(value, list):
        return [compact_value(item) for item in value]
    return _round_number(value)


def compact_dict(row: dict[str, Any], allowed_fields: set[str] | None = None) -> dict[str, Any]:
    output: dict[str, Any] = {}
    for key, value in row.items():
        if allowed_fields is not None and key not in allowed_fields:
            continue
        if value is None:
            continue
        output[key] = compact_value(value)
    return output


def sin_perder_los_nulos(value: Any) -> Any:
    """Como compact_value pero SIN tirar los None, y con un motivo por seccion.

    compact_dict borra la clave cuando el valor es None, que ahorra tokens y para casi todo
    da igual. Para la seccion de CALIDAD no da igual: ahi el null ES la respuesta -"esta
    metrica no se puede saber ahora mismo"- y borrarla la vuelve indistinguible de una
    metrica que nadie publica. metric_quality lo dice en su propia docstring: lo que no se
    puede saber va como null. Los datetime siguen convirtiendose porque
    rough_token_estimate hace json.dumps PELADO y uno crudo tumba el endpoint entero.
    """
    if value is None:
        return None
    if isinstance(value, dict):
        return {clave: sin_perder_los_nulos(v) for clave, v in value.items()}
    if isinstance(value, list):
        return [sin_perder_los_nulos(v) for v in value]
    return compact_value(value)


def rough_token_estimate(payload: dict[str, Any]) -> int:
    import json

    raw = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
    try:
        import tiktoken

        encoder = tiktoken.get_encoding("cl100k_base")
        return max(1, len(encoder.encode(raw)))
    except Exception:
        # Deployment-safe fallback only. tiktoken is declared as a dependency; this
        # path keeps tests/imports alive if the optional wheel is temporarily absent.
        return max(1, int(len(raw.encode("utf-8")) / 4))


async def latest_snapshot(conn: asyncpg.Connection, symbol: str) -> dict[str, Any] | None:
    row = await conn.fetchrow(
        "SELECT * FROM metrics_snapshot WHERE symbol=$1 ORDER BY ts DESC LIMIT 1", symbol
    )
    return dict(row) if row else None


async def daily_data(conn: asyncpg.Connection, symbol: str, days: int = 60) -> list[dict[str, Any]]:
    rows = await conn.fetch(
        f"""
        WITH selected AS (
          SELECT * FROM daily_session_agg WHERE symbol=$1 AND {SESION_COMPARABLE_SQL}
          ORDER BY session_date DESC LIMIT $2
        ), segmented AS (
          SELECT selected.*,
                 SUM(CASE WHEN cvd_diff_usd IS NULL THEN 1 ELSE 0 END)
                   OVER (ORDER BY session_date) AS diff_gap_group,
                 SUM(CASE WHEN cvd_spot_usd IS NULL THEN 1 ELSE 0 END)
                   OVER (ORDER BY session_date) AS spot_gap_group
          FROM selected
        )
        SELECT session_date,symbol,cvd_spot_usd,cvd_fut_usd,cvd_diff_usd,
               inst_delta_usd,price_open,price_close,price_chg_pct,
               oi_open,oi_close,oi_chg_usd,fr_avg,futures_ohlcv_minutes,spot_2v_minutes,
               CASE WHEN cvd_diff_usd IS NULL THEN NULL
                    ELSE SUM(cvd_diff_usd) OVER (
                      PARTITION BY diff_gap_group ORDER BY session_date)
               END AS cumulative_diff,
               CASE WHEN cvd_spot_usd IS NULL THEN NULL
                    ELSE SUM(cvd_spot_usd) OVER (
                      PARTITION BY spot_gap_group ORDER BY session_date)
               END AS cumulative_spot
        FROM segmented ORDER BY session_date
        """,
        symbol,
        days,
    )
    return [dict(row) for row in rows]


DAILY_HISTORY_QUERY = """
WITH base AS (
  -- $3 a $7: las sesiones que toca un hueco de velas, futuros 2v, contado, OI y funding (HUECOS_DIARIO). Se callan
  -- AQUI, antes de acumular y de ordenar: ni el acumulado ni el percentil usan una cifra que /api/daily no sirve.
  SELECT session_date,long_liq_usd,short_liq_usd,
         session_date = ANY($3::date[]) AS velas_callada, session_date = ANY($5::date[]) AS spot_callada,
         CASE WHEN session_date <> ALL($3::date[]) THEN price_open END AS price_open, CASE WHEN session_date <> ALL($3::date[]) THEN price_close END AS price_close,
         CASE WHEN session_date <> ALL($3::date[]) THEN price_chg_pct END AS price_chg_pct, CASE WHEN session_date <> ALL($3::date[]) THEN volume_usd END AS volume_usd,
         CASE WHEN session_date <> ALL($3::date[]) THEN cvd_fut_usd END AS cvd_fut_usd,
         CASE WHEN session_date <> ALL($4::date[]) THEN cvd_fut_2v_usd END AS cvd_fut_2v_usd,
         CASE WHEN session_date <> ALL($5::date[]) THEN cvd_spot_usd END AS cvd_spot_usd,
         CASE WHEN session_date <> ALL($3::date[] || $5::date[]) THEN cvd_diff_usd END AS cvd_diff_usd,
         CASE WHEN session_date <> ALL($4::date[] || $5::date[]) THEN cvd_diff_2v_usd END AS cvd_diff_2v_usd,
         CASE WHEN session_date <> ALL($6::date[]) THEN oi_close END AS oi_close, CASE WHEN session_date <> ALL($6::date[]) THEN oi_chg_usd END AS oi_chg_usd,
         CASE WHEN session_date <> ALL($7::date[]) THEN fr_avg END AS fr_avg
  FROM daily_session_agg WHERE symbol=$1
    -- metrics.SESION_COMPARABLE_SQL: ni el percentil ni el acumulado juntan dos definiciones
    AND (session_coverage_version IS NOT NULL OR session_date > DATE '2026-06-28')
), spot_hist AS (
  SELECT session_date, percent_rank() OVER (ORDER BY cvd_spot_usd) * 100 AS pct_spot
  FROM base WHERE cvd_spot_usd IS NOT NULL
), diff_hist AS (
  SELECT session_date, percent_rank() OVER (ORDER BY cvd_diff_usd) * 100 AS pct_diff
  FROM base WHERE cvd_diff_usd IS NOT NULL
), price_hist AS (
  SELECT session_date, percent_rank() OVER (ORDER BY price_chg_pct) * 100 AS pct_ret
  FROM base WHERE price_chg_pct IS NOT NULL
), dated AS (
  -- Cada fecha tiene su sesion, fines de semana incluidos: una fecha SIN FILA es lo mismo que una
  -- fila sin medida, y el acumulado reinicia tras ella igual que tras un NULL.
  SELECT selected.*,
         COALESCE(session_date - lag(session_date) OVER (ORDER BY session_date) > 1, false) AS after_absent
  FROM (SELECT * FROM base ORDER BY session_date DESC LIMIT $2) AS selected
), segmented AS (
  -- Tras una sesion CALLADA no reinicia: el acumulado pasa por encima de una cifra que no se sabe y deja de serlo.
  SELECT dated.*,
         bool_or(spot_callada) OVER (ORDER BY session_date) AS tras_spot,
         bool_or(velas_callada) OVER (ORDER BY session_date) AS tras_velas,
         SUM(CASE WHEN cvd_spot_usd IS NULL OR after_absent THEN 1 ELSE 0 END)
           OVER (ORDER BY session_date) AS spot_gap_group,
         SUM(CASE WHEN cvd_fut_usd IS NULL OR after_absent THEN 1 ELSE 0 END)
           OVER (ORDER BY session_date) AS fut_gap_group,
         SUM(CASE WHEN cvd_diff_usd IS NULL OR after_absent THEN 1 ELSE 0 END)
           OVER (ORDER BY session_date) AS diff_gap_group
  FROM dated
)
SELECT s.session_date,s.price_open,s.price_close,s.price_chg_pct,
       s.cvd_spot_usd,s.cvd_fut_usd,s.cvd_diff_usd,s.cvd_fut_2v_usd,s.cvd_diff_2v_usd,
       s.oi_close,s.oi_chg_usd,s.fr_avg,s.volume_usd,s.long_liq_usd,s.short_liq_usd,
       CASE WHEN s.cvd_spot_usd IS NULL OR s.tras_spot THEN NULL ELSE
         SUM(s.cvd_spot_usd) OVER (PARTITION BY s.spot_gap_group ORDER BY s.session_date) END AS cum_spot,
       CASE WHEN s.cvd_fut_usd IS NULL OR s.tras_velas THEN NULL ELSE
         SUM(s.cvd_fut_usd) OVER (PARTITION BY s.fut_gap_group ORDER BY s.session_date) END AS cum_fut,
       CASE WHEN s.cvd_diff_usd IS NULL OR s.tras_spot OR s.tras_velas THEN NULL ELSE
         SUM(s.cvd_diff_usd) OVER (PARTITION BY s.diff_gap_group ORDER BY s.session_date) END AS cum_diff,
       round(sh.pct_spot::numeric,0)::float8 AS pct_spot,
       round(dh.pct_diff::numeric,0)::float8 AS pct_diff,
       round(ph.pct_ret::numeric,0)::float8  AS pct_ret,
       CASE
         WHEN s.cvd_spot_usd IS NULL OR s.cvd_fut_usd IS NULL THEN 'sin_dato'
         WHEN s.cvd_spot_usd = 0 OR s.cvd_fut_usd = 0 THEN 'neutral'
         WHEN s.cvd_spot_usd > 0 AND s.cvd_fut_usd > 0 THEN 'ambos_compran'
         WHEN s.cvd_spot_usd < 0 AND s.cvd_fut_usd < 0 THEN 'ambos_venden'
         ELSE 'opuestos'
       END AS flow_direction
FROM segmented s
LEFT JOIN spot_hist sh USING (session_date)
LEFT JOIN diff_hist dh USING (session_date)
LEFT JOIN price_hist ph USING (session_date)
ORDER BY s.session_date
"""


async def daily_history(conn: asyncpg.Connection, symbol: str, sessions: int) -> dict[str, Any]:
    """Serie sesion a sesion para que el modelo vea estructura y no solo la foto de hoy.

    El resto del contexto entrega agregados y percentiles ya digeridos; sin la serie cruda
    un modelo no puede juzgar si el CVD spot lleva semanas subiendo o si el ultimo dato es
    un pico aislado. Los percentiles van contra TODA la historia guardada, no contra la
    ventana, para que un valor no parezca extremo solo por el recorte.
    """
    historia = await conn.fetch(
        f"SELECT session_date,cvd_spot_usd,cvd_diff_usd,price_chg_pct FROM daily_session_agg WHERE symbol=$1 AND {SESION_COMPARABLE_SQL}", symbol)
    calladas = await sesiones_con_hueco(conn, symbol, [h["session_date"] for h in historia])
    rows = await conn.fetch(DAILY_HISTORY_QUERY, symbol, sessions, *calladas.values())
    if not rows:
        return {"available": False, "sessions": 0}
    series = [
        {key: compact_value(value) for key, value in dict(row).items()}
        for row in rows
    ]
    # Una fecha sin fila entre la primera y la ultima cuenta como una fila sin medida: total null y
    # una sesion mas en *_unmeasured. No se anade a `series`: no hay fila que servir.
    dates = {r["session_date"] for r in rows}
    absent: list[float | None] = [None] * ((max(dates) - min(dates)).days + 1 - len(dates))
    spot = [as_float(r["cvd_spot_usd"]) for r in rows] + absent
    fut = [as_float(r["cvd_fut_usd"]) for r in rows] + absent
    diff = [as_float(r["cvd_diff_usd"]) for r in rows] + absent
    price_changes = [as_float(r["price_chg_pct"]) for r in rows] + absent
    closes = [as_float(r["price_close"]) for r in rows]

    def total_or_none(values: list[float | None]) -> float | None:
        if any(value is None for value in values):
            return None
        return round(sum(value for value in values if value is not None), 2)

    def direction_counts(values: list[float | None]) -> tuple[int, int, int, int]:
        return (
            sum(value is not None and value > 0 for value in values),
            sum(value is not None and value < 0 for value in values),
            sum(value == 0 for value in values if value is not None),
            sum(value is None for value in values),
        )

    spot_up, spot_down, spot_neutral, spot_unmeasured = direction_counts(spot)
    fut_up, fut_down, fut_neutral, fut_unmeasured = direction_counts(fut)
    price_up, price_down, price_neutral, price_unmeasured = direction_counts(price_changes)
    first_close, last_close = closes[0], closes[-1]
    notas = notas_de_lo_callado([dict(h) for h in historia], calladas, rows[0]["session_date"])
    return {
        "available": True,
        "sessions": len(rows),
        "from": str(rows[0]["session_date"]),
        "to": str(rows[-1]["session_date"]),
        "series": series,
        "totals": {
            "cvd_spot_usd": total_or_none(spot),
            "cvd_fut_usd": total_or_none(fut),
            "cvd_diff_usd": total_or_none(diff),
            "price_change_pct": (
                round((last_close / first_close - 1) * 100, 3)
                if first_close and last_close
                else None
            ),
            "sessions_price_up": price_up,
            "sessions_price_down": price_down,
            "sessions_price_neutral": price_neutral,
            "sessions_price_measured": len(price_changes) - price_unmeasured,
            "sessions_price_unmeasured": price_unmeasured,
            "sessions_spot_buying": spot_up,
            "sessions_spot_selling": spot_down,
            "sessions_spot_neutral": spot_neutral,
            "sessions_spot_measured": len(spot) - spot_unmeasured,
            "sessions_spot_unmeasured": spot_unmeasured,
            "sessions_futures_buying": fut_up,
            "sessions_futures_selling": fut_down,
            "sessions_futures_neutral": fut_neutral,
            "sessions_futures_measured": len(fut) - fut_unmeasured,
            "sessions_futures_unmeasured": fut_unmeasured,
        },
        "field_notes": {
            "cvd_spot_usd": "spot Binance+Bybit; es la serie limpia de un solo universo",
            "cvd_fut_usd": "futuros de BINANCE (simbolo Coinalyze .A), no un agregado",
            "cvd_diff_usd": "spot menos futuros. El perp mueve ~10x el spot, asi que su signo "
            "lo manda futuros: en 92-95% de las sesiones es -CVD_fut. NO es "
            "una lectura de acumulacion spot",
            "cvd_diff_2v_usd": "misma resta con ambas patas en Binance+Bybit; solo desde "
            "v1.3.3, null en sesiones anteriores",
            "cum_*": "acumulado por segmento medido: null rompe la serie y el acumulado "
            "reinicia despues del hueco" + notas["cum"],
            "pct_spot/pct_diff/pct_ret": "percentil del valor frente a toda la historia guardada" + notas["pct"],
            "flow_direction": "solo clasifica ambos_compran/ambos_venden/opuestos cuando "
            "ambas patas fueron medidas; cero es neutral y sin una pata publica sin_dato",
            "totals": "los totales existentes representan toda la ventana y quedan null "
            "si falta una sesion, menos price_change_pct, que solo necesita el primer cierre y el ultimo; "
            "sessions_*_measured/unmeasured exponen la cobertura",
        },
        "note": "sesiones NYSE (09:30 ET a 09:30 ET). Para leer acumulacion o distribucion "
        "usa cvd_spot_usd y su acumulado, no el diferencial." + notas["note"] + await liquidaciones_que_faltan(conn, symbol, rows),
    }


async def verdict_history(conn: asyncpg.Connection, symbol: str, limit: int = 90) -> dict[str, Any]:
    """First immutable observed verdict snapshot per captured session.

    La version en vigor y, mientras tenga menos de ``limit`` sesiones, la anterior (como /api/verdicts sin parametro).
    """
    versiones = versiones_de_veredicto()
    rows = await conn.fetch(
        """
        WITH v AS (
          SELECT * FROM daily_verdict_snapshot
          WHERE symbol=$1 AND logic_version=ANY($3::text[])
          ORDER BY array_position($3::text[],logic_version),session_date DESC LIMIT $2
        )
        SELECT v.session_date,v.swing_bias,v.swing_score,v.swing_conviction,v.regime_score,
               v.regime_label,v.setup_id,v.setup_state,v.setup_confidence,
               v.session_price_close,v.session_price_close AS price_close,
               v.observed_at,v.session_end_at,v.snapshot_version,v.logic_version,
               v.reference_price,v.reference_price_at,v.metrics_snapshot_ts,
               v.session_coverage_version,v.regime_logic_version,
               d7.return_pct AS fwd_7s_pct,
               d14.return_pct AS fwd_14s_pct
        FROM v
        LEFT JOIN daily_verdict_outcome d7
          ON d7.snapshot_id=v.snapshot_id
         AND d7.outcome_version=$4
         AND d7.horizon_sessions=7
        LEFT JOIN daily_verdict_outcome d14
          ON d14.snapshot_id=v.snapshot_id
         AND d14.outcome_version=$4
         AND d14.horizon_sessions=14
        ORDER BY v.session_date
        """,
        symbol,
        limit,
        versiones,
        DAILY_VERDICT_OUTCOME_VERSION,
    )
    filas = [dict(row) for row in rows]
    return {
        "available": bool(filas),
        "sessions": len(filas),
        "logic_version": DAILY_VERDICT_LOGIC_VERSION,
        "sessions_by_logic_version": sesiones_por_version(filas, versiones),
        "series": [compact_dict(fila) for fila in filas],
        "note": "first immutable observed verdict snapshot per session. observed_at es el "
        "knowledge time y reference_price_at es el anchor del retorno. La captura es "
        "prospectiva desde PR21 y no reconstruye veredictos legacy ni el estado exacto al "
        "cierre; una serie corta NO alcanza para inferir tasa de acierto. "
        f"logic_version es la regla en vigor y sessions cuenta la serie entera: mientras {versiones[0]} tenga menos "
        f"sesiones que las pedidas la completan las de {' y '.join(versiones[1:])}, cada una con otra regla. Cada fila lleva la suya, "
        "sessions_by_logic_version dice cuantas hay de cada una y una tasa se calcula dentro de una sola version.",
    }


async def data_confidence_row(conn: asyncpg.Connection, symbol: str) -> dict[str, Any]:
    row = await conn.fetchrow(
        """
        WITH snap AS (
          SELECT MAX(ts) AS ts FROM metrics_snapshot WHERE symbol=$1
        ), spot AS (
          SELECT exchange,MAX(ts) AS ts FROM spot_trades_realtime
          WHERE symbol=$2 AND exchange IN ('binance','bybit') GROUP BY exchange
        ), fut AS (
          SELECT exchange,MAX(ts) AS ts FROM futures_trades_realtime
          WHERE symbol=$1 AND exchange IN ('binance','bybit') GROUP BY exchange
        ), book AS (
          SELECT exchange,MAX(ts) AS ts FROM orderbook_snapshot
          WHERE symbol=$1 AND exchange IN ('binance','bybit') GROUP BY exchange
        ), combinado AS (  -- la edad del combinado es la de su fuente mas lenta (Z2-08)
          SELECT COALESCE(oldest_source_ts,ts) AS ts FROM orderbook_snapshot
          WHERE symbol=$1 AND exchange='combined' ORDER BY orderbook_snapshot.ts DESC LIMIT 1
        )
        SELECT $1::text AS symbol,
          EXTRACT(EPOCH FROM now()-(SELECT ts FROM snap))::float8 AS snapshot_lag_seconds,
          (SELECT COUNT(*) FROM spot WHERE ts >= now()-interval '30 seconds') AS spot_venues_live,
          (SELECT COUNT(*) FROM fut WHERE ts >= now()-interval '30 seconds') AS futures_venues_live,
          (SELECT COUNT(*) FROM book WHERE ts >= now()-interval '30 seconds') AS book_venues_live,
          EXTRACT(EPOCH FROM now()-(SELECT ts FROM combinado))::float8 AS combined_book_lag_seconds
        """,
        symbol,
        WS_SYMBOL_MAP[symbol],
    )
    item = dict(row) if row else {"symbol": symbol}
    # Las dos patas por la MISMA ruta que la matriz: completa solo si cada minuto de las 8 h
    # esta en el agg y se escucho entero, mas la cola realtime. El futuro miraba antes solo
    # el MIN/MAX de su realtime: dos extremos, nada de lo de dentro (F3-F5).
    for leg, flow_windows, leg_symbol in (
        ("spot", spot_flow_windows, WS_SYMBOL_MAP[symbol]),
        ("futures", futures_flow_windows, symbol),
    ):
        leg_8h = (
            (await flow_windows(conn, leg_symbol, [("8h", 28800)])).get("8h") or {}
        ).get("combined") or {}
        item[f"flow_8h_{leg}_complete"] = bool(leg_8h.get("complete"))
        item[f"flow_8h_{leg}_source"] = leg_8h.get("source", "unavailable")
        item[f"flow_8h_{leg}_end_gap_seconds"] = leg_8h.get("end_gap_seconds")
        item[f"flow_8h_{leg}_coverage_reason"] = leg_8h.get("coverage_reason")
    item["flow_8h_complete"] = item["flow_8h_spot_complete"] and item["flow_8h_futures_complete"]
    snapshot_lag = as_float(item.get("snapshot_lag_seconds"))
    book_lag = as_float(item.get("combined_book_lag_seconds"))
    live_ok = (
        int(item.get("spot_venues_live") or 0) == 2
        and int(item.get("futures_venues_live") or 0) == 2
    )
    book_ok = int(item.get("book_venues_live") or 0) >= 2 and (
        book_lag is not None and book_lag <= EDADES_MAX_S["libro_combinado"]
    )
    snapshot_ok = snapshot_lag is not None and snapshot_lag <= EDADES_MAX_S["metrics_snapshot"]
    required_heartbeats = ai_context_required_max_ages()
    # Same clock source as /api/healthz: lag_seconds is derived from PostgreSQL's own
    # now(), not the application's. Clock skew between the API process and PostgreSQL
    # could otherwise make healthz degraded while this endpoint reads a heartbeat as
    # fresh (or vice versa), because required_heartbeat_failures() falls back to
    # Python's datetime.now(UTC) whenever a row has no lag_seconds of its own.
    collector_heartbeats = await conn.fetch(
        "SELECT service,status,updated_at,"
        "EXTRACT(EPOCH FROM now()-updated_at)::float8 AS lag_seconds "
        "FROM pipeline_heartbeat WHERE service=ANY($1::text[])",
        list(required_heartbeats),
    )
    item["collectors_stale"] = bool(
        required_heartbeat_failures(collector_heartbeats, required_heartbeats)
    )
    item["status"] = (
        "ok"
        if live_ok
        and book_ok
        and snapshot_ok
        and item["flow_8h_complete"]
        and not item["collectors_stale"]
        else "degraded"
    )
    item["quality_score"] = quality_score(item)
    item["quality_score_basis"] = (
        "conectividad por simbolo + lag de book/snapshot + cobertura 8h spot/futures minuto a "
        "minuto (agg de 1 min presente y escuchado entero, mas la cola realtime)"
    )
    return item


def quality_score(confidence: dict[str, Any]) -> int:
    score = 100
    snapshot_lag = as_float(confidence.get("snapshot_lag_seconds"))
    book_lag = as_float(confidence.get("combined_book_lag_seconds"))
    if snapshot_lag is None or snapshot_lag > EDADES_MAX_S["metrics_snapshot"]:
        score -= 35
    elif snapshot_lag > EDADES_MAX_S["metrics_snapshot_tramo"]:
        score -= 15
    if int(confidence.get("spot_venues_live") or 0) < 2:
        score -= 20
    if int(confidence.get("futures_venues_live") or 0) < 2:
        score -= 20
    if int(confidence.get("book_venues_live") or 0) < 2:
        score -= 15
    if book_lag is None or book_lag > EDADES_MAX_S["libro_combinado"]:
        score -= 10
    if confidence.get("collectors_stale"):
        score -= 40  # colector caido = staleness real
    if confidence.get("flow_8h_complete") is False:
        score -= 20
    return max(0, min(100, score))


# El libro que va en la foto tiene que ser EL MISMO que sirve /api/scalp/orderbook: mismo
# filtro de edad, mismo predicado de venue y los mismos tres estados. Hasta el 2026-08-26 no
# lo era -la foto se traia "lo ultimo que hubiera", sin acotar la edad y sin declararla-, asi
# que un panel que bebiera de la foto (K44) pintaria un libro viejo sin forma de saber que lo
# es: exactamente lo que K13 puso en VERDE en el endpoint y se habria perdido en silencio al
# cambiar de fuente. Los predicados viven aqui y los usan los dos; tenerlos duplicados es
# como se separaron la primera vez.
ORDERBOOK_MAX_AGE_SECONDS = 30
# Z2-08 · en la tabla, el `ts` de la fila combinada es cuando se CONOCIO el conjunto; lo que se sirve como `ts`, y lo que
# se compara con los 30 s, sigue siendo la hora del DATO: la de su fuente mas lenta. Se ordena por el ts de la tabla.
# Las columnas van por su nombre: una nueva en la tabla no es una clave nueva en la respuesta.
ORDERBOOK_FRESCAS_SQL = """
    SELECT DISTINCT ON (o.exchange) COALESCE(o.oldest_source_ts,o.ts) AS ts,o.symbol,o.exchange,
      o.bid_px,o.ask_px,o.mid_px,o.spread_bps,o.bid_notional_l1,o.ask_notional_l1,o.bid_notional_l5,o.ask_notional_l5,
      o.bid_notional_l10,o.ask_notional_l10,o.imbalance_l1,o.imbalance_l5,o.imbalance_l10,
      o.wall_up_pct,o.wall_down_pct,o.venue_count
    FROM orderbook_snapshot o
    WHERE o.symbol=$1 AND o.ts >= now()-make_interval(secs => $2)
      AND COALESCE(o.oldest_source_ts,o.ts) >= now()-make_interval(secs => $2)
      AND (o.exchange <> 'combined' OR o.venue_count=2)
    ORDER BY o.exchange,o.ts DESC
"""
# La edad se pregunta SIN el filtro de 30 s, que es justo lo que el filtro esconde. Va en su
# propia consulta y no quitando el filtro de la de arriba: medido en 140 el 2026-08-26, un
# DISTINCT ON sin acotar tarda 97.8 ms sobre esta tabla y este LIMIT 1 tarda 0.165 ms. El
# predicado de venue es el mismo, o sea que "lo mas nuevo que serviria" y no "lo mas nuevo
# que hay". En dos mitades desde Z2-08: la ultima fila de la tabla seria siempre la combinada, y su dato es el del
# venue mas lento; lo mas nuevo es lo mayor de las dos, cada una con su LIMIT 1.
ORDERBOOK_EDAD_SQL = """
    SELECT max(ts) FROM (
      (SELECT ts FROM orderbook_snapshot
       WHERE symbol=$1 AND exchange <> 'combined'
       ORDER BY ts DESC LIMIT 1)
      UNION ALL
      (SELECT COALESCE(o.oldest_source_ts,o.ts) FROM orderbook_snapshot o
       WHERE o.symbol=$1 AND o.exchange = 'combined' AND o.venue_count=2
       ORDER BY o.ts DESC LIMIT 1)
    ) x
"""


def orderbook_freshness(as_of: datetime | None, hay_filas: bool) -> dict[str, Any]:
    # TRES estados, no dos. "No hay libro" y "el libro es viejo" son hechos distintos y el
    # que decide es quien mira: con cero filas y sin esto, los dos se ven igual.
    edad = (datetime.now(UTC) - as_of).total_seconds() if as_of is not None else None
    return {
        "status": "fresh" if hay_filas else ("empty" if as_of is None else "stale"),
        "as_of": as_of.isoformat() if as_of is not None else None,
        "age_seconds": round(edad, 1) if edad is not None else None,
        "max_age_seconds": ORDERBOOK_MAX_AGE_SECONDS,
    }


async def latest_orderbook(conn: asyncpg.Connection, symbol: str) -> dict[str, Any]:
    rows = await conn.fetch(ORDERBOOK_FRESCAS_SQL, symbol, ORDERBOOK_MAX_AGE_SECONDS)
    as_of = await conn.fetchval(ORDERBOOK_EDAD_SQL, symbol)
    by_exchange = {str(row["exchange"]): compact_dict(dict(row)) for row in rows}
    return {
        "combined": by_exchange.get("combined"),
        "binance": by_exchange.get("binance"),
        "bybit": by_exchange.get("bybit"),
        "freshness": orderbook_freshness(as_of, bool(rows)),
    }


async def recent_signals(conn: asyncpg.Connection, symbol: str, limit: int) -> list[dict[str, Any]]:
    rows = await conn.fetch(
        """
        SELECT ts,state,confidence,long_score,short_score,reason,
               fut_delta_1m,fut_delta_3m,spot_delta_3m,diff_3m,
               spot_fut_divergence_norm,book_status,book_lag_seconds,basis_bps,absorption
        FROM scalp_signal_snapshot
        WHERE symbol=$1
        ORDER BY ts DESC LIMIT $2
        """,
        symbol,
        limit,
    )
    return [compact_dict(dict(row)) for row in rows]


async def liquidation_levels(
    conn: asyncpg.Connection, symbol: str, *, minutes: int, bucket_bps: int, limit: int
) -> list[dict[str, Any]]:
    rows = await conn.fetch(
        """
        WITH ref AS (
          SELECT COALESCE(
            (SELECT last_px FROM futures_trades_realtime WHERE symbol=$1 AND exchange='combined' ORDER BY ts DESC LIMIT 1),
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
        SELECT price_bucket,long_liq,short_liq,total_notional,events,
               CASE
                 WHEN short_liq > long_liq THEN 'historical_short_liq_cluster'
                 WHEN long_liq > short_liq THEN 'historical_long_liq_cluster'
                 ELSE 'mixed'
               END AS cluster_type
        FROM levels
        ORDER BY total_notional DESC NULLS LAST
        LIMIT $4
        """,
        symbol,
        minutes,
        bucket_bps,
        limit,
    )
    return [compact_dict(dict(row)) for row in rows]


def build_operator_read(summary: dict[str, Any], confidence: dict[str, Any]) -> dict[str, Any]:
    long_score = as_float(summary.get("long_score"))
    short_score = as_float(summary.get("short_score"))
    puntuado = long_score is not None and short_score is not None  # sin puntuacion no hay balance: ni lado ni ventaja 0
    medido = puntuado and summary.get("book_status") == "ok"  # un quinto del peso es el libro: con uno viejo tampoco (CRUZ2-N1)
    state = str(summary.get("state") or "No Trade")
    confidence_label = str(summary.get("confidence") or "baja")
    bias = None if not medido else (
        "Long" if long_score > short_score else "Short" if short_score > long_score else "No Trade"
    )
    edge = abs(long_score - short_score) if medido else None
    quality = int(confidence.get("quality_score") or 0)
    no_trade_reasons: list[str] = []
    if confidence.get("status") != "ok":
        no_trade_reasons.append("data_confidence_degraded")
    if summary.get("book_status") != "ok":
        no_trade_reasons.append("book_not_ok")
    if not puntuado:
        no_trade_reasons.append("score_sin_dato")
    elif edge is not None and (state == "No Trade" or edge < 12):
        no_trade_reasons.append("score_edge_low")
    # El spread ANCHO deja de ser motivo de no-trade: es un aviso dependiente del perfil.
    # Vetar con un umbral universal declaraba "caro" un spread irrelevante para un swing.
    # El veredicto de ejecucion sale de `execution_assessment()` (coste sobre objetivo).
    spread = as_float(summary.get("spread_bps"))
    umbral = EXECUTION_PROFILES["intradia"]["spread_warn_bps"]
    warnings: list[str] = []
    if spread is not None and spread > umbral:
        warnings.append(f"spread_above_intraday_warning_{umbral:g}bps")
    return {
        "state": state,
        "bias": bias,
        "confidence": confidence_label,
        "edge": None if edge is None else round(edge, 2),
        "quality_score": quality,
        "no_trade_reasons": no_trade_reasons,
        "warnings": warnings,
        "spread_warning_note": (
            "El spread NO veta: el umbral es un aviso por perfil, no una clasificacion. "
            "La ejecucion se juzga con coste_total/objetivo, no con bps sueltos."
        ),
        "invalidates_long": [
            "price_rejects_below_vwap",
            "spot_delta_turns_negative_with_futures_follow_through",
            "book_l5_turns_offer_dominant",
        ],
        "invalidates_short": [
            "price_recovers_vwap_with_spot_delta_positive",
            "futures_sell_delta_gets_absorbed",
            "book_l5_turns_bid_dominant",
        ],
    }


def local_alerts(summary: dict[str, Any], confidence: dict[str, Any]) -> list[dict[str, Any]]:
    alerts: list[dict[str, Any]] = []
    if confidence.get("status") != "ok":
        alerts.append(
            {
                "priority": "P1",
                "side": "NO_TRADE",
                "message": "Calidad de datos degradada",
                "detail": compact_dict(confidence),
            }
        )
    if summary.get("book_status") in {"missing", "stale"}:
        alerts.append(
            {
                "priority": "P1",
                "side": "NO_TRADE",
                "message": "Order book no confiable",
                "detail": f"book_status={summary.get('book_status')} lag={summary.get('book_lag_seconds')}",
            }
        )
    spread = as_float(summary.get("spread_bps"))
    umbral = EXECUTION_PROFILES["intradia"]["spread_warn_bps"]
    if spread is not None and spread > umbral:
        alerts.append(
            {
                # AVISO, no NO_TRADE: el mismo spread que estrangula un scalp es ruido en un
                # swing. Quien decide es el coste total contra el objetivo de la operacion.
                "priority": "P2",
                "side": "AVISO",
                "message": f"Spread ancho para intradía (> {umbral:g} bps)",
                "detail": (
                    f"spread_bps={spread:.2f}; umbral de AVISO por perfil, no un veto. "
                    "Sin objetivo/stop/comision no hay veredicto de ejecucion."
                ),
            }
        )
    if str(summary.get("state")) != "No Trade" and str(summary.get("confidence")) in {
        "media",
        "alta",
    }:
        side = (
            "LONG"
            if (as_float(summary.get("long_score")) or 0)
            > (as_float(summary.get("short_score")) or 0)
            else "SHORT"
        )
        alerts.append(
            {
                "priority": "P2" if summary.get("confidence") == "media" else "P1",
                "side": side,
                "message": summary.get("state"),
                "detail": summary.get("reason"),
            }
        )
    return alerts


@asynccontextmanager
async def _corte_unico(conn: asyncpg.Connection):
    """UNA instantanea MVCC para todos los statements del sobre. Devuelve (modo, razon).

    UN `as_of` COMPARTIDO NO ES UN CORTE. Todos los bloques que lo reciben filtran por el
    MISMO tiempo de evento, pero cada uno lanza su `SELECT` en un instante de reloj de pared
    distinto contra una base que se esta escribiendo, asi que una fila con `ts <= as_of` que
    se INSERTA a mitad del armado la ve el bloque tardio y no el temprano. El colector de
    trades escribe cada bucket de 5 s al menos 3 s DESPUES de cerrarlo y con `ts` = su
    inicio, o sea que esa fila existe en cada armado. Medido por el operador en 140 el
    2026-09-28: 126 de 432 parejas de `delta_matrix`/`cvd_matrix` con el MISMO `as_of` y
    cifras distintas, y la diferencia CONSTANTE en todas las ventanas de cada pata -esa
    constancia es la firma de UNA fila en el borde, no de dos definiciones distintas-.

    En `REPEATABLE READ` la instantanea se toma en el PRIMER statement de la transaccion, y
    el primero que lanza el sobre es el `SELECT clock_timestamp()` de `resolve_matrix_as_of`:
    el corte de tiempo de evento y la instantanea nacen en el mismo instante.

    `READ ONLY` no es decorativo: el sobre entero es de lectura -comprobado contra el espejo
    de 143, que lo arma igual en los tres modos- y asi un escritor que se colara aqui por
    descuido falla en vez de escribir dentro de la foto.

    Un DOBLE de conexion no ofrece `transaction()`. Entonces NO hay instantanea, y el sobre
    lo DICE en `envelope_cut.snapshot` en vez de prometer un corte que no tuvo.
    """
    fabrica = getattr(conn, "transaction", None)
    if fabrica is None:
        yield "none", "la conexion no ofrece transaction(): es un doble, no una conexion"
        return
    tx = fabrica(isolation="repeatable_read", readonly=True)
    await tx.start()
    try:
        yield "repeatable_read", None
    finally:
        await tx.rollback()


async def build_ai_symbol_context(
    conn: asyncpg.Connection,
    symbol: str,
    *,
    profile: AIProfile = "default",
    bucket_bps: int = 10,
) -> dict[str, Any]:
    async with _corte_unico(conn) as (corte_modo, corte_razon):
        return await _armar_sobre(
            conn,
            symbol,
            profile=profile,
            bucket_bps=bucket_bps,
            corte_modo=corte_modo,
            corte_razon=corte_razon,
        )


async def _armar_sobre(
    conn: asyncpg.Connection,
    symbol: str,
    *,
    profile: AIProfile,
    bucket_bps: int,
    corte_modo: str,
    corte_razon: str | None,
) -> dict[str, Any]:
    # La foto se arma en ~3 s y cada seccion resuelve su propio reloj, asi que un solo
    # instante NO la describe: medido el 2026-08-26 en 140, generated_at cae A MITAD del
    # armado, con 13 secciones calculadas antes de su propia etiqueta y dos despues
    # (liquidation_map a +2.650 s). Una etiqueta unica sobre datos de vendimias distintas
    # miente mas que ninguna porque parece autoritativa. Lo que describe la foto es una
    # VENTANA, y es lo que se declara para que K43 la compruebe desde fuera.
    build_started_at = datetime.now(UTC)
    limits = PROFILE_LIMITS[profile]
    matrix_as_of = await resolve_matrix_as_of(conn)
    snap = await latest_snapshot(conn, symbol)
    ctx = await scalp_context(conn, symbol, matrix_as_of)
    summary = compute_scalp_summary(ctx)
    confidence = await data_confidence_row(conn, symbol)
    daily_rows = await daily_data(conn, symbol, 730)
    await enmascara_para_leer(conn, symbol, daily_rows, lectura_90=cvd_sesiones_de_la_cota)
    setup = None
    if snap and limits["include_setup"]:
        setup = evaluate_setups(snap, daily_rows[-60:])
    external = await external_macro_context(
        conn, etf_configured=bool(get_settings().COINGLASS_API_KEY)
    )
    calidad = await data_quality(conn, symbol)
    payload: dict[str, Any] = {
        "schema_version": "ai_context.v2",
        "interpretation_prompt": ANALYSIS_PROMPT,
        # EL SOBRE SE EXPLICA SOLO. Va JUNTO AL PROMPT y no al final porque quien reciba
        # esto sin nadie que se lo explique -el bridge, la skill de la mesa, o alguien que
        # lo pega en una IA por web- tiene que tropezar con el glosario antes que con los
        # campos. No trae ni un valor calculado: dice que mide cada 'bias' y cada
        # 'structure' del sobre y de cual de los otros se diferencia.
        DISAMBIGUATION_KEY: field_disambiguation(),
        # EL CORTE DEL SOBRE, DICHO POR EL SOBRE. Sin esto, «las dos matrices dicen lo
        # mismo» es una promesa que nadie puede comprobar desde fuera: quien lea el sobre no
        # sabe si los bloques leyeron las mismas filas o filas de dos instantes. Con esto, un
        # sobre que no pudo abrir la instantanea lo declara en vez de prometer un corte que
        # no tuvo.
        "envelope_cut": {
            "as_of": matrix_as_of.isoformat(),
            "snapshot": corte_modo,
            "snapshot_reason": corte_razon,
            "meaning": (
                "UN corte. 'as_of' es el cutoff de tiempo de EVENTO que comparten los "
                "bloques que lo reciben; 'snapshot'='repeatable_read' dice que ademas TODOS "
                "los statements de este sobre leyeron la MISMA instantanea MVCC. Hacen "
                "falta las dos: con solo el as_of, una fila con ts<=as_of escrita a mitad "
                "del armado la ve el bloque tardio y no el temprano, y dos bloques que "
                "publican la misma cantidad publican cifras distintas. Con "
                "'snapshot'='none' no hubo instantanea y esa igualdad NO esta garantizada"
            ) + corte_de_las_liquidaciones(snap),
            "same_number_twice": (
                "bajo 'repeatable_read', delta_matrix y cvd_matrix calculan cada ventana "
                "comun y cada pata sobre LAS MISMAS filas, y structure_horizons.<h> "
                "sale de la MISMA evaluacion que structure_detail.horizons.<h>. La de 1m, en las "
                "dos, no acaba en as_of sino en el ultimo tramo de 5 s que ya han servido los dos "
                "mercados (as_of menos end_gap_seconds, mas 5 s)"
            ),
        },
        "generated_at": datetime.now(UTC).isoformat(),
        "profile": profile,
        "symbol": symbol,
        "asset": WS_SYMBOL_MAP[symbol],
        "data_confidence": compact_dict(confidence),
        "snapshot": compact_dict(snap or {}, SIGNIFICANT_FIELDS),
        "scalp": compact_dict(summary),
        "operator_read": build_operator_read(summary, confidence),
        "local_alerts": local_alerts(summary, confidence),
        "cvd_swing_90d": cvd_swing_read(daily_rows),
        "delta_matrix": await matriz(conn, symbol, limits["delta_windows"], matrix_as_of),
        "orderbook": await latest_orderbook(conn, symbol),
        "market_structure": await market_structure(conn, symbol, matrix_as_of),
        "structure_horizons": await horizon_structure(conn, symbol, matrix_as_of),
        "structure_detail": await structure_detail(conn, symbol, matrix_as_of),
        "cvd_matrix": await matriz_cvd(conn, symbol, matrix_as_of),
        "passive_flow": await _passive_flow(conn, symbol, matrix_as_of),
        "trend_matrix": await _trend_matrix(conn, symbol, matrix_as_of),
        "oi_context": await oi_context(conn, symbol),
        "volatility": await volatility_context(conn, symbol),
        "reference_levels": await reference_levels(conn, symbol),
        "cross_asset": await cross_asset(conn, symbol, matrix_as_of),
        "funding_context": await funding_context(conn, symbol),
        "liquidation_map": await liquidation_map(conn, symbol),
        "volume_profile": await volume_profile(conn, symbol, matrix_as_of),
        "price_barriers": await price_barriers(conn, symbol),
        "market_memory_2y": await market_memory(conn, symbol),
        # K43 · estado ambiente del instante: solo dependen de symbol, asi que caben
        # bajo la ventana del sobre y el panel deja de pedirlos por separado. Medido el
        # 2026-08-26 en 140: los tres suman 17021 B y 0.08 s, sobre una foto de 71586 B
        # y 3.15 s. No entran aqui ni las series -una serie no tiene un instante, tiene
        # una ventana, y su contrato es el coverage de K03- ni lo que depende de algo
        # que elige el operador, que necesita su propio as_of por respuesta.
        "market_impact": await market_impact(conn, symbol, matrix_as_of),
        # compact_dict y no la salida cruda: positioning_context devuelve ts como datetime
        # y por el endpoint no se nota -FastAPI lo serializa solo- pero aqui rough_token_estimate
        # llama a json.dumps pelado y reventaba la foto entera con TypeError. Lo cazo el
        # espejo antes de desplegar; contra 140 habria sido un 500 en /api/ai/context.
        "positioning": compact_dict(await positioning_context(conn, symbol)),
        "wyckoff": await wyckoff_context(conn, symbol),
        # K43 · las tres ultimas de la familia FOTO. No estaban aqui por un motivo de
        # imports y no de diseno: su SQL vivia dentro de app/api.py, y api.py importa este
        # modulo, asi que traerlas habria hecho el ciclo. Movidas a scalp_logic, la foto
        # llama a LA MISMA funcion que el endpoint, que es la unica forma de que "esta en la
        # foto" no signifique "hay algo parecido en la foto". Medido el 2026-08-26 en 140:
        # los tres endpoints suman 5708 B (absorption 2195, liquidations 3103, basis 410).
        # compact_dict en las dos que traen datetime -recent.ts de liquidations y los dos
        # fut_ts/spot_ts de basis-: rough_token_estimate hace json.dumps PELADO y un
        # datetime crudo tumba /api/ai/context entero, que ya paso con positioning.
        "absorption": [
            compact_dict(fila)
            for fila in await scalp_absorption(conn, symbol, matrix_as_of)
        ],
        "scalp_liquidations": compact_dict(await scalp_liquidations(conn, symbol)),
        "basis": compact_dict(await scalp_basis(conn, symbol)),
        "context_metadata": await context_metadata(conn, symbol),
        "data_quality": calidad,
        # K43 · lo que sirve /api/quality/feeds, con LA MISMA funcion y las MISMAS ventanas
        # (PROFILE_WINDOWS, que no son las del perfil de la foto: metric_quality juzga la de
        # 30 s y la de 4 h, que el perfil por defecto ni pide). Se le pasan el resumen de
        # scalp y data_quality que esta foto ya calculo bajo este mismo corte, en vez de
        # dejar que los lea otra vez: dos lecturas dentro de la misma respuesta pueden no
        # coincidir. Y va SIN compactar los nulos porque aqui el null es la respuesta.
        "feed_quality": sin_perder_los_nulos(
            await feed_quality_view(conn, symbol, matrix_as_of, scalp=summary, calidad=calidad)
        ),
        "macro_context": await macro_context(conn, symbol, as_of=matrix_as_of),
        "external_macro_context": external,
        "divergences": await divergence_scan(
            conn, symbol, include_intraday=bool(limits["include_intraday_divergences"])
        ),
        "liq_burst": await liquidation_burst(conn, symbol),
        "liquidation_levels": await liquidation_levels(
            conn,
            symbol,
            minutes=int(limits["liq_minutes"]),
            bucket_bps=bucket_bps,
            limit=int(limits["liq_levels"]),
        ),
    }
    if setup:
        # compact_dict quita la clave de un null, y aqui el null dice «sin dato» (LR5-N3)
        payload["setup"] = compact_dict(setup) | {k: None for k in ("daily_streak", "daily_slope") if k in setup and setup[k] is None}
    if limits["include_recent_signals"]:
        payload["recent_signals"] = await recent_signals(conn, symbol, int(limits["signals"]))
    if limits["daily_sessions"]:
        payload["daily_history"] = await daily_history(conn, symbol, int(limits["daily_sessions"]))
    if limits["include_verdicts"]:
        payload["verdict_history"] = await verdict_history(conn, symbol)
    payload["swing_score"] = _compute_swing_score(payload)
    payload["external_macro_context"] = align_with_internal(
        payload["external_macro_context"], payload["swing_score"]
    )
    # generated_at se queda donde estaba y significa lo que siempre significo -lo consume
    # el ai-bridge-, pero NO describe el sobre: para eso estan estas dos. Todo instante de
    # CONSTRUCCION de cualquier seccion cae dentro de [build_started_at, build_finished_at].
    # Quedan fuera a proposito dos familias que no son tiempo de armado: los *_reference_ts
    # de K38 y window_start/window_end de K42, que apuntan al pasado porque esa es su
    # semantica; y fetched_at, que dice cuando se trajo el dato de su origen -medido:
    # external_macro_context viene con 52 min porque esa es la cadencia de esa fuente-.
    payload["build_started_at"] = build_started_at.isoformat()
    payload["build_finished_at"] = datetime.now(UTC).isoformat()
    payload["rough_token_estimate"] = rough_token_estimate(payload)
    return payload


async def build_ai_context(
    conn: asyncpg.Connection,
    symbols: list[str],
    *,
    profile: AIProfile = "default",
    bucket_bps: int = 10,
) -> dict[str, Any]:
    # El bundle arma N fotos EN SERIE, asi que su ventana es aun mas ancha que la de una
    # sola: la de la primera empieza y la de la ultima acaba. Se declara igual.
    build_started_at = datetime.now(UTC)
    symbol_payloads = [
        await build_ai_symbol_context(conn, symbol, profile=profile, bucket_bps=bucket_bps)
        for symbol in symbols
    ]
    prio = {"P1": 0, "CRITICAL": 0, "HIGH": 1, "P2": 2}
    root_alerts: list[dict[str, Any]] = []
    for p in symbol_payloads:
        for al in p.get("local_alerts") or []:
            if not isinstance(al, dict):
                continue
            root_alerts.append(
                {
                    "symbol": p.get("symbol"),
                    "asset": p.get("asset"),
                    **{k: al[k] for k in ("message", "priority", "side", "detail") if k in al},
                    "source": "symbol.local_alerts",
                }
            )
    root_alerts.sort(key=lambda x: prio.get(str(x.get("priority", "")).upper(), 9))
    for _p in symbol_payloads:
        _p.pop("interpretation_prompt", None)  # solo al root, no 3x
        # El glosario no depende del simbolo: los tres traian el MISMO texto. Sube al root
        # por la misma razon que el prompt, y ahorra dos copias de ~7 KB.
        _p.pop(DISAMBIGUATION_KEY, None)
    payload = {
        "schema_version": "ai_context_bundle.v2",
        "interpretation_prompt": ANALYSIS_PROMPT,
        DISAMBIGUATION_KEY: field_disambiguation(),
        "generated_at": datetime.now(UTC).isoformat(),
        "profile": profile,
        "local_alerts": root_alerts,
        "symbols": symbol_payloads,
    }
    payload["build_started_at"] = build_started_at.isoformat()
    payload["build_finished_at"] = datetime.now(UTC).isoformat()
    payload["rough_token_estimate"] = rough_token_estimate(payload)
    return payload


# ---------------------------------------------------------------------------
# LA MESA · EL BLOQUE «DECIDE», SERVIDO YA DECIDIDO
# ---------------------------------------------------------------------------
# POR QUE EXISTE ESTA RUTA Y NO SE REUSA EL SOBRE. Medido contra 140 el 2026-09-28:
#
#     /api/ai/context?profile=default ....... 7.026 · 6.318 · 7.497 s   141639 B
#     /api/scalp/summary .................... 0.021 · 0.019 · 0.026 s     2447 B
#     /api/data-confidence .................. 0.178 · 0.162 · 0.474 s      549 B
#     /api/snapshot ......................... 0.011 s                     1152 B
#     /api/price-barriers ................... 0.113 · 0.110 · 0.102 s     3221 B
#     /api/structure-detail ................. 0.371 · 0.349 · 0.350 s     3757 B
#
# `operator_read` -que ES el bloque DECIDE- sale de `build_operator_read(summary,
# confidence)`, o sea de las DOS primeras lineas de esa tabla. El sobre tarda 7 s porque
# `_armar_sobre` es un unico diccionario literal con ~40 `await` EN SERIE: pedir DECIDE por
# ahi paga las otras 38 secciones para leer dos. No es una consulta lenta: es la cuenta
# equivocada.
#
# LO QUE ESTA RUTA NO HACE: no calcula nada nuevo. Llama a las MISMAS funciones que el sobre
# y devuelve los MISMOS valores; lo unico que anade es el mapeo del veredicto a la palabra
# que se pinta, y lo anade AQUI a proposito -ver abajo-.
#
# POR QUE EL VEREDICTO SE DECIDE EN EL SERVIDOR. El encargo pide que cada cosa que DECIDE
# ensena salga de una clave del backend que se pueda nombrar y que NINGUNA la deduzca el
# cliente. Si el navegador tradujese `bias='Long'` a LONG, o aplicase el umbral de 70 del
# handoff, esa traduccion seria una regla de negocio viviendo en `static/` sin test ni
# version. Asi que cada campo viaja con su `source_key`, y el cliente PINTA lo que le llega:
# la red de K102 puede exigir que cada celda de la pantalla coincida con el valor servido en
# su `source_key`, que es una comprobacion que no existiria si el cliente dedujese.
#
# Y SIGUE SIENDO UNA INSTANTANEA DECLARADA (la garantia de la 129): todo lo que se lee aqui
# va dentro de `_corte_unico`, y `envelope_cut` lo declara igual que el sobre. Lo unico que
# cae FUERA del corte es el horizonte, porque es un agregado de 30 dias con su propio
# `as_of` y su propia cache de 5 min -meterlo dentro le borraria su ventana, que es el mismo
# motivo por el que las familias SERIE y DEMANDA no entran en el sobre-. Va declarado con
# `outside_cut: true` por quien lo anade.

# v3 (campana 138): `decide.bias` pasa a ser la palabra que el sistema SOSTIENE (ver el bloque de
# `palabra_sostenida`), y la del instante viaja aparte en `decide.instante`.
MESA_DECIDE_SCHEMA = "mesa.decide.v3"

# EL UMBRAL DEL HANDOFF, EN UN SITIO. «data_confidence por debajo de 70 -> NO EVALUABLE».
# Va aqui arriba porque `palabra_de_la_decision` lo toma como valor por omision.
MESA_NO_EVALUABLE_UNDER = 70.0

# LAS CUATRO PALABRAS DE «QUE HACER», Y DE DONDE SALE CADA UNA.
#
# La v1 sacaba la palabra de `operator_read.bias`, que es el SIGNO de `long_score - short_score`
# sin ningun umbral. El `state` -que es lo que el sistema DECIDE y lo que el registro de senales
# guarda- exige ademas `edge >= 12` y que el score ganador llegue a 58 (`scalp_bias_label`).
# Entre esas dos cuentas hay una franja entera donde el estado dice «No Trade» y el signo sigue
# diciendo un lado: medido en PRODUCCION el 2026-09-30T05:24:30Z (BTC, release a15a89d), la
# palabra decia SHORT con `state` «No Trade», `edge` 5.0 y `no_trade_reasons` ["score_edge_low"].
#
# LA PALABRA SALE DE DOS REGLAS, EN ESTE ORDEN, Y NINGUNA DE LAS DOS SE COPIA AQUI:
#
#   1 · EL HANDOFF.  `data_confidence` por debajo de `MESA_NO_EVALUABLE_UNDER` -> NO EVALUABLE,
#       con su umbral y su motivo. Es la regla explicita del diseno
#       (`entregas/mesa-handoff/README-handoff.md:27`) y no es callar un lado: es decir «no se»
#       con su regla, con la decision del sistema a la vista en ESTADO, dos lineas mas abajo. La
#       calidad se hunde justo en los transitorios -reinicios, feeds reconectando- que es cuando
#       menos conviene una palabra de 30 px afirmando un lado.
#   2 · EL REGISTRO DE SENALES, ENTERO. `classify_signal_observation` IMPORTADA, no reescrita:
#       devuelve `long` / `short` / `neutral` / `unavailable` y la palabra es su traduccion.
#
#       long -> LONG · short -> SHORT · neutral -> NO OPERAR · unavailable -> NO EVALUABLE
#
# POR QUE LA CLASIFICACION ENTERA Y NO SOLO SUS CONJUNTOS DE ESTADOS. El registro cierra la
# puerta ANTES de mirar el estado -libro, cobertura, «Sin datos suficientes»-, y en esos casos no
# guarda ninguna direccion: guarda `unavailable`. Una version que solo mirase los conjuntos diria
# un lado donde el registro dice «no se». Medido en el espejo de 143 el 2026-10-01: los tres
# activos traen `book_status='stale'` y `evidence_coverage_pct=20.0`, y con el estado forzado a
# «Long Momentum» el registro sigue devolviendo `('not_evaluable','unavailable',False)`.
#
# «NO OPERAR» Y «NO EVALUABLE» SON DOS COSAS Y SE PINTAN DISTINTAS. La primera es una decision
# -el sistema evaluo y no toma lado-; la segunda es la ausencia de una.
MESA_PALABRA_LONG = "LONG"
MESA_PALABRA_SHORT = "SHORT"
MESA_PALABRA_SIN_LADO = "NO OPERAR"
MESA_PALABRA_NO_EVALUABLE = "NO EVALUABLE"

MESA_PALABRA_POR_DIRECCION = {
    "long": MESA_PALABRA_LONG,
    "short": MESA_PALABRA_SHORT,
    "neutral": MESA_PALABRA_SIN_LADO,
}


def palabra_de_la_decision(
    *,
    state: Any,
    book_status: Any,
    coverage: Any,
    quality_score: float | None,
    threshold: float = MESA_NO_EVALUABLE_UNDER,
) -> tuple[str, str, str | None]:
    """La palabra de DECIDE, su `source_key` y su motivo.

    Las CINCO entradas son las que el sobre sirve, para que la respuesta se pueda auditar contra
    si misma: `data_confidence.quality_score` contra `decide.evaluable.threshold`, y el trio que
    `classify_signal_observation` mira -`operator_read.state`, `scalp.book_status`,
    `scalp.evidence_coverage_pct`-.

    El motivo es None cuando la pantalla ya tiene algo mejor que ensenar en su linea: con lado no
    hace falta, y con NO OPERAR esa linea publica `no_trade_reasons`, que dice POR QUE no se opera
    en vez de repetir que no se opera.
    """
    if quality_score is None:
        return (
            MESA_PALABRA_NO_EVALUABLE,
            "data_confidence.quality_score",
            "data_confidence.quality_score no llega",
        )
    if quality_score < threshold:
        return (
            MESA_PALABRA_NO_EVALUABLE,
            "data_confidence.quality_score",
            f"data_confidence {quality_score:g} < {threshold:g}",
        )
    _decision, direccion, _accionable = classify_signal_observation(
        {
            "state": state,
            "book_status": book_status,
            "evidence_coverage_pct": coverage,
        }
    )
    palabra = MESA_PALABRA_POR_DIRECCION.get(direccion)
    if palabra is not None:
        return palabra, "operator_read.state", None
    # `unavailable`. EL MOTIVO NOMBRA LAS TRES ENTRADAS Y NINGUN UMBRAL: cual de las puertas se
    # cerro lo decide el registro, y repetir aqui sus condiciones seria la copia que R2 prohibe.
    cob = "N/D" if coverage is None else f"{as_float(coverage) or 0:g}"
    return (
        MESA_PALABRA_NO_EVALUABLE,
        "signal_ledger.classify_signal_observation",
        f"el registro no evalua: ESTADO {state or 'N/D'}, libro {book_status or 'N/D'}, "
        f"evidencia {cob}",
    )

# LA EDAD MAXIMA DE LO QUE LA MESA ENSENA, DECLARADA. No es un adorno: el encargo pide que
# se declare Y se ensene en pantalla. 120 s sale de la cadencia real de ingesta -el lag de
# instantanea medido en 140 el 2026-09-28 era 36.6 s- con holgura para un tick perdido.
# Por encima de esto el campo sale `rancio`, que NO es `nulo` ni `ausente` ni cero.
MESA_DECIDE_MAX_AGE_S = 120.0

# QUE HORIZONTE ESTRUCTURAL MIRA CADA MARCO. El cliente manda el marco y el servidor dice
# QUE horizonte uso, en vez de que el navegador elija una clave de un mapa que vive en el JS.
MESA_FRAME_HORIZON: dict[str, str] = {"scalp": "1h", "swing": "4h", "largo": "9d"}

# AUSENTE · NULO · RANCIO · ERROR son cuatro cosas, y ninguna es cero.
#   ausente -> el backend no trae la clave
#   nulo    -> la trae y vale null
#   rancio  -> la trae con valor, pero mas viejo que su edad maxima declarada
#   error   -> no se pudo leer
MESA_ESTADOS = ("ok", "ausente", "nulo", "rancio", "error")


def campo_mesa(
    origen: dict[str, Any] | None,
    ruta: str,
    source_key: str,
    *,
    venue: str | None = None,
    rancio: bool = False,
) -> dict[str, Any]:
    """Un campo de DECIDE con su procedencia y su estado, sin confundir los cuatro «no se».

    `origen` es el diccionario CRUDO, no el que paso por `compact_dict`: ese borra la clave
    cuando el valor es None y con eso vuelve un `nulo` indistinguible de un `ausente`. La
    distincion es justo lo que el encargo pide ensenar, asi que aqui se lee el crudo.
    """
    out: dict[str, Any] = {"source_key": source_key}
    if venue is not None:
        out["venue"] = venue
    if origen is None:
        out["value"] = None
        out["status"] = "ausente"
        out["motivo"] = f"no se pudo leer el bloque de {source_key}"
        return out
    nodo: Any = origen
    for tramo in ruta.split("."):
        if not isinstance(nodo, dict) or tramo not in nodo:
            out["value"] = None
            out["status"] = "ausente"
            out["motivo"] = f"el backend no trae {source_key}"
            return out
        nodo = nodo[tramo]
    if nodo is None:
        out["value"] = None
        out["status"] = "nulo"
        out["motivo"] = f"{source_key} llega con valor null"
        return out
    out["value"] = compact_value(nodo)
    out["status"] = "rancio" if rancio else "ok"
    return out


def _sin_lado(source_key: str, palabra: str = "") -> dict[str, Any]:
    """Un campo que no existe porque DECIDE no publica un lado. El motivo dice CUAL de los dos.

    No es lo mismo «el sistema evaluo y no toma lado» que «no se pudo evaluar», y una sola frase
    para los dos casos es FALSA en uno de ellos: con `data_confidence` por debajo del umbral el
    sistema puede estar tomando lado perfectamente, y lo que pasa es que no se juzga.
    """
    if palabra == MESA_PALABRA_SIN_LADO:
        motivo = "sin lado: el sistema no sostiene un lado"
    elif palabra == MESA_PALABRA_NO_EVALUABLE:
        motivo = "sin lado: la palabra es NO EVALUABLE, asi que no hay lado que ensenar"
    else:
        motivo = "sin lado: DECIDE no publica un lado en este instante"
    return {
        "value": None,
        "status": "ausente",
        "source_key": source_key,
        "motivo": motivo,
    }


# LA PALABRA GRANDE DICE LO QUE EL SISTEMA SOSTIENE, NO LO QUE DICE EN UN INSTANTE (campana 138).
#
# `palabra_de_la_decision` clasifica UNA evaluacion, y la ruta la pedia en cada peticion: con la
# mesa refrescando cada 15 s, la palabra de 30 px cambiaba en el 37 % de las evaluaciones seguidas
# de BTC (140, 72 h de scalp_signal_snapshot, 2026-10-11/14), casi siempre NO OPERAR <-> un lado.
# Lo que el sistema CALCULA no se toca: cambia lo que se PRESENTA como la decision.
#
# LA REGLA, que la respuesta sirve en `memoria.regla` y que se recalcula desde scalp_signal_snapshot
# (una fila por evaluacion del colector):
#   1 · las puertas del INSTANTE mandan: si la palabra de esta peticion es NO EVALUABLE (calidad por
#       debajo de 70, o el registro no evalua AHORA), la grande tambien, con su motivo.
#   2 · el colector: si su ultima evaluacion registrada tiene mas de 60 s, NO EVALUABLE.
#   3 · cada evaluacion registrada se clasifica con `palabra_de_la_decision` por su estado y su
#       libro. La cobertura no se registra, pero va dentro del estado (`compute_scalp_summary`
#       escribe «Sin datos suficientes» por debajo de 50); la calidad no se registra y es puerta del
#       instante. Por eso las dos se pasan como «no cierra».
#   4 · la ventana son las evaluaciones de (ultima - 300 s, ultima]. Con menos de 10, o con la
#       ultima NO EVALUABLE: NO EVALUABLE. Si al menos el 60 % son LONG (o SHORT): ese lado. Si no,
#       NO OPERAR, y el motivo dice cuanto oscila.
#
# POR QUE ESTOS NUMEROS (medido antes de escribir esto, entregas/*-decide-con-memoria.md): con
# refrescos de 15 s simulados sobre 18 771 evaluaciones por activo, cambia en el 2.2-2.5 % de los
# refrescos (el criterio era no mas del 5 %; el peor dia, 2.77 %). Con «mas de la mitad» llegaba al
# 4.2 % algun dia; con 10 min o con bloques cerrados de 5 min decia un lado mucho menos.
#
# LA VENTANA ACABA EN LA ULTIMA EVALUACION VISTA, NO EN EL RELOJ: el colector confirma las filas de
# un activo en orden, asi que la que esta ruta no vio es posterior a todas las que vio, y lo servido
# se recalcula despues EXACTAMENTE desde sus instantes.
MEMORIA_VENTANA_S = 300.0
MEMORIA_UMBRAL = 0.6
MEMORIA_MINIMO = 10
MEMORIA_FRESCURA_S = 60.0
# Hasta donde se mira hacia atras para la EDAD: la palabra que mas duro en esas 72 h, 141 min.
MEMORIA_BUSQUEDA_S = 3 * 3600.0
MEMORIA_FUENTE = "mesa.decide.memoria"
_NO_REGISTRADA = 100.0

MEMORIA_SQL = """
SELECT ts, state, book_status FROM scalp_signal_snapshot
WHERE symbol = $1 AND ts > $2 AND ts <= $3
ORDER BY ts
"""

MEMORIA_REGLA = {
    "fuente": "scalp_signal_snapshot, una fila por evaluacion del colector",
    "ventana_s": MEMORIA_VENTANA_S,
    "umbral": MEMORIA_UMBRAL,
    "minimo": MEMORIA_MINIMO,
    "frescura_s": MEMORIA_FRESCURA_S,
    "busqueda_s": MEMORIA_BUSQUEDA_S,
    "texto": (
        f"La palabra grande es LONG (o SHORT) si al menos el {MEMORIA_UMBRAL * 100:g} % de las evaluaciones que el "
        f"colector registro en los {MEMORIA_VENTANA_S / 60:g} min que acaban en la ultima son LONG (o SHORT); si no, "
        "NO OPERAR. Antes "
        "mandan tres puertas, y cualquiera da NO EVALUABLE: la del instante (la palabra de esta "
        f"peticion es NO EVALUABLE), la del colector (su ultima evaluacion tiene mas de {MEMORIA_FRESCURA_S:g} s) y "
        f"la de la ventana (menos de {MEMORIA_MINIMO} evaluaciones, o la ultima no evaluable). Cada evaluacion "
        "registrada se clasifica como la del instante, por su estado y su libro. La edad es la de la palabra sin "
        f"interrupcion: un hueco de mas de {MEMORIA_FRESCURA_S:g} s sin evaluaciones la reinicia, y cuenta desde la "
        "primera evaluacion tras el hueco"
    ),
}

_PALABRAS = (MESA_PALABRA_LONG, MESA_PALABRA_SHORT, MESA_PALABRA_SIN_LADO, MESA_PALABRA_NO_EVALUABLE)

# LO QUE SALE DE LA EVALUACION DE ESTA PETICION, ROTULADO COMO DEL INSTANTE (campana 138, remate R1). La palabra grande
# dice lo que el sistema SOSTIENE; las cifras de la evaluacion de esta peticion -estado, confianza, ventaja, razon,
# evidencia, balance- son de la palabra del instante, que a menudo no es la grande, y se pintaban a su lado sin decirlo.
# Cada una lleva su rotulo, y lo sirve la ruta (A86). Son los campos de `decide` que salen de `summary` o de `read` de
# ESTA peticion, salvo `invalidates`: una lista fija ELEGIDA por el lado de la palabra grande, como confirma y el nivel.
# tests/test_mesa_memoria.py ata la lista a las claves servidas (operator_read.* y scalp.*).
CAMPOS_DEL_INSTANTE = ("state", "book_status", "reason", "confidence", "edge", "evidence", "evidence_balance",
                       "no_trade_reasons", "warnings")
ROTULO_DEL_INSTANTE = "del instante"
ROTULO_DE_LA_LINEA_DEL_INSTANTE = "instante"


def palabra_registrada(state: Any, book_status: Any) -> str:
    """La palabra de UNA evaluacion registrada: la misma clasificacion que la del instante."""
    return palabra_de_la_decision(
        state=state, book_status=book_status, coverage=_NO_REGISTRADA, quality_score=_NO_REGISTRADA
    )[0]


def _hora(t: datetime) -> str:
    return t.astimezone(UTC).strftime("%H:%M:%SZ")


def _dura(s: float) -> str:
    if s < 120:
        return f"{s:.0f} s"
    if s < 7200:
        return f"{s // 60:.0f} min"
    return f"{s / 3600:.1f} h"


def frase_del_instante(cambios: int | None) -> str:
    """Lo que la linea pequena del instante dice de el, corto: va en la columna estrecha de DECIDE."""
    if cambios is None:
        return "sin evaluaciones en 5 min"
    return f"{cambios} {'cambio' if cambios == 1 else 'cambios'} en 5 min"


def palabra_sostenida(
    serie: list[tuple[datetime, str]],
    *,
    instante: str,
    motivo_instante: str | None,
    as_of: datetime,
) -> dict[str, Any]:
    """La palabra grande, su motivo, su EDAD y lo necesario para recalcularlas desde lo servido.

    `serie`: las evaluaciones registradas (instante, palabra), en orden, de las ultimas
    MEMORIA_BUSQUEDA_S + MEMORIA_VENTANA_S antes de `as_of`. `instante` y `motivo_instante`: lo
    que `palabra_de_la_decision` dice en esta peticion.
    """
    ts = [t for t, _ in serie]
    pal = [p for _, p in serie]
    ventana_td = timedelta(seconds=MEMORIA_VENTANA_S)
    piso = as_of - timedelta(seconds=MEMORIA_BUSQUEDA_S)

    # La palabra grande en CADA evaluacion cuya ventana cabe entera en la serie: la ultima es la de
    # ahora, y las de antes dan la edad. Ventana deslizante con dos punteros.
    grande: list[str | None] = [None] * len(ts)
    lo = cl = cs = 0
    for j, p in enumerate(pal):
        cl += p == MESA_PALABRA_LONG
        cs += p == MESA_PALABRA_SHORT
        while ts[lo] <= ts[j] - ventana_td:
            cl -= pal[lo] == MESA_PALABRA_LONG
            cs -= pal[lo] == MESA_PALABRA_SHORT
            lo += 1
        if ts[j] < piso:
            continue
        n = j - lo + 1
        if p == MESA_PALABRA_NO_EVALUABLE or n < MEMORIA_MINIMO:
            grande[j] = MESA_PALABRA_NO_EVALUABLE
        elif cl >= MEMORIA_UMBRAL * n:
            grande[j] = MESA_PALABRA_LONG
        elif cs >= MEMORIA_UMBRAL * n:
            grande[j] = MESA_PALABRA_SHORT
        else:
            grande[j] = MESA_PALABRA_SIN_LADO

    ventana = cambios = None
    desde_serie = 0
    if ts:
        corte = ts[-1] - ventana_td
        desde_serie = next(i for i, t in enumerate(ts) if t > corte)
        w = pal[desde_serie:]
        cambios = sum(a != b for a, b in zip(w, w[1:], strict=False))
        ventana = {
            "despues_de": corte.isoformat(),
            "hasta": ts[-1].isoformat(),
            "n": len(w),
            "cuenta": {k: w.count(k) for k in _PALABRAS},
        }

    sin_edad = {"source_key": f"{MEMORIA_FUENTE}.edad", "desde": None, "s": None, "al_menos": False,
                "antes": None}
    if instante == MESA_PALABRA_NO_EVALUABLE:
        value, motivo = MESA_PALABRA_NO_EVALUABLE, motivo_instante
        edad = {**sin_edad, "frase": "puerta del instante: no se sabe desde cuando"}
    elif not ts:
        value = MESA_PALABRA_NO_EVALUABLE
        motivo = "el colector no registro ninguna evaluacion en las ultimas 3 h: la memoria no ve nada"
        edad = {**sin_edad, "frase": "sin evaluaciones: no se sabe desde cuando"}
    elif (hueco := (as_of - ts[-1]).total_seconds()) > MEMORIA_FRESCURA_S:
        value = MESA_PALABRA_NO_EVALUABLE
        motivo = (f"el colector no escribe desde hace {_dura(hueco)} (ultima {_hora(ts[-1])}): la "
                  "memoria no ve el presente")
        desde = ts[-1] + timedelta(seconds=MEMORIA_FRESCURA_S)
        s = (as_of - desde).total_seconds()
        edad = {**sin_edad, "desde": desde.isoformat(), "s": round(s, 1),
                "frase": f"desde las {_hora(desde)} ({_dura(s)})"}
    else:
        value = grande[-1]
        c, n = ventana["cuenta"], ventana["n"]
        # CORTOS A PROPOSITO: van en la columna estrecha de DECIDE, y una frase larga ahi la ensancha y
        # estira la tarjeta (medido: -110 px de pliegue en ETH 1440x900). Cuanto cambio el instante lo
        # dice SU linea, no esta.
        if value in (MESA_PALABRA_LONG, MESA_PALABRA_SHORT):
            motivo = f"{value} en {c[value]} de {n} evaluaciones de 5 min (umbral 60 %)"
        elif value == MESA_PALABRA_SIN_LADO and not c[MESA_PALABRA_LONG] + c[MESA_PALABRA_SHORT]:
            motivo = f"sin lado en 5 min: NO OPERAR {c[value]} de {n}"
        elif value == MESA_PALABRA_SIN_LADO:
            no_ev = c[MESA_PALABRA_NO_EVALUABLE]
            motivo = (f"no sostiene un lado en 5 min: LONG {c[MESA_PALABRA_LONG]} · SHORT "
                      f"{c[MESA_PALABRA_SHORT]} · NO OPERAR {c[value]}"
                      f"{f' · NO EVALUABLE {no_ev}' if no_ev else ''} de {n} (umbral 60 %)")
        elif pal[-1] == MESA_PALABRA_NO_EVALUABLE:
            motivo = f"el registro no evaluo la ultima evaluacion ({_hora(ts[-1])})"
        else:
            motivo = f"solo {n} evaluaciones en 5 min (minimo {MEMORIA_MINIMO}): la memoria no ve lo bastante"
        # LA RACHA NO CRUZA UN HUECO: entre dos filas mas separadas que la frescura, esta misma
        # funcion dijo NO EVALUABLE (la puerta del colector, arriba, con el mismo «mas de»). La edad
        # cuenta desde la primera fila tras el corte, y ese principio se sabe: no es «al menos».
        def tras_hueco(k: int) -> bool:
            return k > 0 and (ts[k] - ts[k - 1]).total_seconds() > MEMORIA_FRESCURA_S

        j = len(ts) - 1
        while j > 0 and grande[j - 1] == value and not tras_hueco(j):
            j -= 1
        al_menos = not tras_hueco(j) and (j == 0 or grande[j - 1] is None)
        antes = None if al_menos else grande[j - 1]
        s = (as_of - ts[j]).total_seconds()
        edad = {
            "source_key": f"{MEMORIA_FUENTE}.edad",
            "desde": ts[j].isoformat(),
            "s": round(s, 1),
            "al_menos": al_menos,
            "antes": None if antes is None else {"ts": ts[j - 1].isoformat(), "palabra": antes},
            "frase": (f"desde antes de las {_hora(ts[j])} (mas de {_dura(s)})"
                      if al_menos else f"desde las {_hora(ts[j])} ({_dura(s)})"),
        }
        # Lo que hace falta para recalcular la palabra de la evaluacion de ANTES de la racha: su
        # ventana entera. Si la racha llega al principio de la busqueda, la serie entera.
        if not al_menos:
            corte_antes = ts[j - 1] - ventana_td
            desde_serie = next(i for i, t in enumerate(ts) if t > corte_antes)
        else:
            desde_serie = 0

    return {
        "value": value,
        "motivo": motivo,
        "regla": MEMORIA_REGLA,
        "ultima_registrada": ts[-1].isoformat() if ts else None,
        "ventana": ventana,
        "cambios_del_instante": cambios,
        "edad": edad,
        "serie": [[t.isoformat(), p] for t, p in serie[desde_serie:]],
    }


async def build_mesa_decide(
    conn: asyncpg.Connection,
    symbol: str,
    *,
    frame: str = "scalp",
) -> dict[str, Any]:
    """El bloque DECIDE de la mesa, con UN corte declarado y cada campo con su procedencia."""
    build_started_at = datetime.now(UTC)
    horizonte_clave = MESA_FRAME_HORIZON.get(frame, MESA_FRAME_HORIZON["scalp"])
    async with _corte_unico(conn) as (corte_modo, corte_razon):
        # El PRIMER statement del corte, igual que en el sobre: aqui nace la instantanea.
        matrix_as_of = await resolve_matrix_as_of(conn)
        snap = await latest_snapshot(conn, symbol)
        ctx = await scalp_context(conn, symbol, matrix_as_of)
        summary = compute_scalp_summary(ctx)
        confidence = await data_confidence_row(conn, symbol)
        barriers = await price_barriers(conn, symbol)
        detail = await structure_detail(conn, symbol, matrix_as_of)
        # LA MEMORIA, DENTRO DEL MISMO CORTE: las evaluaciones que el colector registro.
        registradas = await conn.fetch(
            MEMORIA_SQL,
            symbol,
            matrix_as_of - timedelta(seconds=MEMORIA_BUSQUEDA_S + MEMORIA_VENTANA_S),
            matrix_as_of,
        )

    read = build_operator_read(summary, confidence)

    # EL VEREDICTO. La palabra sale del `state`, que es lo que el sistema DECIDE; `evaluable`
    # sigue siendo la regla del handoff sobre `data_confidence.quality_score` -con SU umbral y SU
    # regla- pero ya NO decide la palabra: ver el bloque de `palabra_de_la_decision`.
    calidad = as_float(confidence.get("quality_score"))
    evaluable = calidad is not None and calidad >= MESA_NO_EVALUABLE_UNDER
    # LAS TRES ENTRADAS QUE MIRA EL REGISTRO, leidas UNA VEZ y servidas las tres: el `state` es
    # el que va en `decide.state` -el de `operator_read`, no el crudo del summary- para que la
    # respuesta se pueda auditar contra si misma, campo a campo.
    estado_crudo = str(read.get("state") or "")
    libro_crudo = summary.get("book_status")
    cobertura_cruda = summary.get("evidence_coverage_pct")
    bias_crudo = str(read.get("bias") or "")

    # LA LECTURA DEL OPERADOR ES DEL SCALP, Y EN OTRO MARCO NO ES UN VEREDICTO DE ESE MARCO.
    #
    # `operator_read` sale de `compute_scalp_summary(scalp_context(...))`: deltas de 1 y 3
    # minutos, libro L5, liquidaciones de 5 minutos. Servirla igual para los tres marcos
    # -que es lo que esta ruta hacia- hace que en `#largo/SOL` se lea un SHORT de 30 px con
    # la razon «ΔFut1m N/D, div spot-fut N/D, book stale/L5 0.45»: un minuto de libro
    # presentado como una tesis de semanas. Medido por el operador el 2026-09-29: la palabra
    # servida era LA MISMA en los tres marcos, 18 de 18 pares.
    #
    # DECISION DEL OPERADOR, y no la re-abre esta ruta: para un marco que NO es scalp, el
    # veredicto de ESE marco es NO EVALUABLE con su motivo servido, y lo que sale de la
    # lectura del scalp viaja aparte -en `lectura_scalp`- para que la pantalla no pueda
    # presentarlo como del marco. Lo PROPIO del marco -nivel y horizonte estructurales- se
    # queda en `decide`.
    #
    # ESTO NO ELIGE QUE LECTURA VA EN CADA MARCO. El backend publica varias con horizonte
    # propio -`swing_score` declara «largo plazo (dias-semanas)`, `market_structure.layers`
    # micro/mid/macro, `setup.primary` «mediano plazo», `trend_matrix` por marco- y escoger
    # entre ellas es una campana, no un remate. Aqui solo se deja de mentir.
    es_scalp = frame == "scalp"

    # SON DOS VEREDICTOS DISTINTOS Y ANTES ERAN UNO, QUE ES LO QUE ROMPIO LA TARJETA.
    #
    #   `bias_scalp`   lo que la lectura del SCALP dice, y solo depende de la CALIDAD del dato
    #   `bias_display` lo que DECIDE publica en ESTE marco, que ademas depende del marco
    #
    # La version anterior calculaba solo el segundo y derivaba el LADO de el. En swing y largo
    # ese segundo vale NO EVALUABLE por el marco, asi que el lado salia None y `lectura_scalp`
    # -la tarjeta que existe justo para ensenar lo que el scalp SI sabe- publicaba
    # «sin lado: el sesgo no es LONG ni SHORT» sobre un scalp que tenia lado.
    # Medido por el operador con la calidad forzada a 85 en el espejo: el scalp daba SHORT con
    # sus dos `confirms`, tres `invalidates` e `invalidation_level` 63756.07 (BTC), y la
    # tarjeta de swing y largo decia «sin lado», confirms [null, null], invalidates [].
    # O sea: arreglar R1 rompio la tarjeta que R1 creo.
    #
    # EL LADO SALE SIEMPRE DEL VEREDICTO DEL SCALP, nunca del de la pantalla. Y el veredicto del
    # scalp sale del umbral del handoff y de la clasificacion ENTERA del registro, sobre las
    # MISMAS cinco cifras que este sobre sirve: ver `palabra_de_la_decision`.
    bias_scalp, bias_scalp_source, bias_scalp_motivo = palabra_de_la_decision(
        state=estado_crudo,
        book_status=libro_crudo,
        coverage=cobertura_cruda,
        quality_score=calidad,
        threshold=MESA_NO_EVALUABLE_UNDER,
    )
    # LA DEL INSTANTE NO DECIDE LA PALABRA GRANDE: la decide lo que el sistema sostiene. Ver el
    # bloque de `palabra_sostenida`. Desde aqui, `bias_scalp` es la grande.
    memoria = palabra_sostenida(
        [(r["ts"], palabra_registrada(r["state"], r["book_status"])) for r in registradas],
        instante=bias_scalp,
        motivo_instante=bias_scalp_motivo,
        as_of=matrix_as_of,
    )
    instante = {
        "value": bias_scalp,
        "source_key": bias_scalp_source,
        "status": "ok",
        "motivo": bias_scalp_motivo,
        "cambios_en_ventana": memoria["cambios_del_instante"],
        "frase": frase_del_instante(memoria["cambios_del_instante"]),
        "rotulo_instante": ROTULO_DE_LA_LINEA_DEL_INSTANTE,
    }
    bias_scalp, bias_scalp_source, bias_scalp_motivo = (
        memoria["value"],
        MEMORIA_FUENTE,
        memoria["motivo"],
    )

    if not es_scalp:
        bias_display = "NO EVALUABLE"
        bias_source = "mesa.decide.frame"
        # CORTO A PROPOSITO. El motivo largo que tenia aqui -211 caracteres- vive en la columna
        # estrecha de DECIDE y estiraba la tarjeta hasta 908 px, sacandola del primer pliegue en
        # swing y en largo. Lo que decia de mas -la ventana del scalp y donde verlo- lo publica
        # `lectura_scalp` en su cabecera, que es donde corresponde y donde ya se lee.
        bias_motivo = f"la lectura del operador es del SCALP, no de {frame.upper()}"
    else:
        bias_display = bias_scalp
        bias_source = bias_scalp_source
        bias_motivo = bias_scalp_motivo

    lado = (
        "long"
        if bias_scalp == MESA_PALABRA_LONG
        else "short"
        if bias_scalp == MESA_PALABRA_SHORT
        else None
    )

    # EL BALANCE DE EVIDENCIA, ROTULADO COMO LO QUE ES. Es lo que la palabra decia hasta la v1;
    # no se pierde, pero deja de llamarse una decision. Se sirve con SU regla al lado para que la
    # pantalla no tenga que explicarlo y para que un lector -humano o IA- vea por que puede
    # discrepar del estado sin que ninguno de los dos este roto.
    balance_evidencia = {
        "value": bias_crudo or None,
        "source_key": "operator_read.bias",
        "status": "ok" if bias_crudo else "nulo",
        "rule": (
            "signo de long_score - short_score. NO es la decision: el estado exige ademas "
            "edge >= 12 y que el score ganador llegue a 58"
        ),
        "motivo": None if bias_crudo else "operator_read.bias llega vacio",
    }

    # LA EDAD, y si lo que se ensena esta rancio contra su tope DECLARADO.
    lag = as_float(confidence.get("snapshot_lag_seconds"))
    rancio = None if lag is None else lag > MESA_DECIDE_MAX_AGE_S  # sin edad no se sabe: ni rancio ni fresco

    # QUE INVALIDA, Y CON QUE NIVEL. Las cadenas de `invalidates_*` son constantes del
    # backend sin numero dentro; el NIVEL sale de dos claves servidas distintas, y cada una
    # dice de donde viene: la barrera mas cercana del lado que se invalida, y el nivel
    # estructural del horizonte de ESTE marco.
    invalida_ruta = f"invalidates_{lado}" if lado else None
    invalidaciones: list[dict[str, Any]] = []
    if invalida_ruta:
        for i, texto in enumerate(read.get(invalida_ruta) or []):
            invalidaciones.append(
                {
                    "value": texto,
                    "source_key": f"operator_read.{invalida_ruta}[{i}]",
                    "status": "ok",
                }
            )
    else:
        # SIN LADO, LA LISTA NO VA VACIA: VA CON SU MOTIVO SERVIDO. Una lista vacia obligaba al
        # cliente a escribir el «por que no hay nada», y ese texto suyo decia «el sistema no toma
        # lado» tambien cuando el sistema SI lo tomaba y lo que fallaba era la calidad. El cliente
        # no deduce: aqui va la misma entrada que ya lleva `confirms`.
        invalidaciones.append(_sin_lado("operator_read.invalidates_<lado>", bias_scalp))

    barrera_ruta = "nearest_support" if lado == "long" else "nearest_resistance"
    horizontes = (detail or {}).get("horizons") or {}
    caso = f"{lado}_case" if lado else None

    payload: dict[str, Any] = {
        "schema_version": MESA_DECIDE_SCHEMA,
        "symbol": symbol,
        "asset": WS_SYMBOL_MAP[symbol],
        "frame": frame,
        "generated_at": datetime.now(UTC).isoformat(),
        "max_age_s": MESA_DECIDE_MAX_AGE_S,
        "no_evaluable_under": MESA_NO_EVALUABLE_UNDER,
        # LA GARANTIA DE LA 129, dicha por esta ruta igual que por el sobre.
        "envelope_cut": {
            "as_of": matrix_as_of.isoformat(),
            "snapshot": corte_modo,
            "snapshot_reason": corte_razon,
            # SIN COMILLAS INVERSAS: esta cadena SE PUBLICA, y `test_prosa_sin_markdown`
            # prohibe marcas de markdown en lo publicable -quien lo lea puede estar en un
            # panel, en un log o en una IA, y ninguno las renderiza-.
            "meaning": (
                "UN corte. Todo lo que DECIDE ensena -salvo horizon, que lo declara aparte- "
                "se leyo dentro de la MISMA instantanea MVCC y con el MISMO cutoff de evento, "
                "asi que dos campos de esta pantalla no pueden salir de dos instantes"
            ),
        },
        "age": {
            "snapshot_lag_seconds": campo_mesa(
                confidence, "snapshot_lag_seconds", "data_confidence.snapshot_lag_seconds"
            ),
            "price_cutoff_at": campo_mesa(snap, "price_cutoff_at", "snapshot.price_cutoff_at"),
            "metrics_cutoff_at": campo_mesa(
                snap, "metrics_cutoff_at", "snapshot.metrics_cutoff_at"
            ),
            "stale": rancio,
            "stale_rule": f"snapshot_lag_seconds > max_age_s ({MESA_DECIDE_MAX_AGE_S:g} s)",
        },
        "decide": {
            "bias": {
                "value": bias_display,
                "source_key": bias_source,
                "status": "rancio" if (rancio and evaluable) else "ok",
                "motivo": bias_motivo,
            },
            "evidence_balance": balance_evidencia,
            "instante": instante,
            "memoria": {k: v for k, v in memoria.items() if k not in ("value", "motivo")},
            "evaluable": {
                "value": evaluable,
                "source_key": "data_confidence.quality_score",
                "status": "ok" if calidad is not None else "ausente",
                "threshold": MESA_NO_EVALUABLE_UNDER,
                "rule": "handoff: data_confidence por debajo de 70 -> NO EVALUABLE",
            },
            "state": campo_mesa(read, "state", "operator_read.state"),
            # LA TERCERA ENTRADA DE LA REGLA, SERVIDA PARA QUE LA RESPUESTA SE AUDITE SOLA.
            # `state`, `evidence` y `data_confidence` ya viajaban; `book_status` no, y sin el la
            # red no puede recomputar la palabra con la regla completa a partir del sobre.
            # NO SE PINTA, y es una decision medida: una fila mas en la columna de DECIDE son
            # ~22-26 px y la vista mas estrecha de las 18 dejaba 28 px (scalp 1440x900, SOL, el
            # 2026-09-30). El estado del libro YA se lee en pantalla dentro de `scalp.reason`
            # («book stale/L5 0.07») y, cuando decide la palabra, dentro de su motivo.
            "book_status": campo_mesa(summary, "book_status", "scalp.book_status"),
            "reason": campo_mesa(summary, "reason", "scalp.reason", rancio=bool(rancio)),
            "zone": {
                "center": campo_mesa(
                    barriers, "active_zone.center", "price_barriers.active_zone.center"
                ),
                "low": campo_mesa(barriers, "active_zone.low", "price_barriers.active_zone.low"),
                "high": campo_mesa(
                    barriers, "active_zone.high", "price_barriers.active_zone.high"
                ),
                "difficulty": campo_mesa(
                    barriers, "active_zone.difficulty", "price_barriers.active_zone.difficulty"
                ),
            },
            "zone_decision": campo_mesa(barriers, "decision", "price_barriers.decision"),
            "confirms": [
                campo_mesa(barriers, f"{caso}.rejection", f"price_barriers.{caso}.rejection")
                if caso
                else _sin_lado("price_barriers.<lado>_case.rejection", bias_scalp),
                campo_mesa(
                    barriers,
                    f"{caso}.flow_requirement",
                    f"price_barriers.{caso}.flow_requirement",
                )
                if caso
                else _sin_lado("price_barriers.<lado>_case.flow_requirement", bias_scalp),
            ],
            "invalidates": invalidaciones,
            "invalidation_level": (
                campo_mesa(
                    barriers,
                    f"{barrera_ruta}.center",
                    f"price_barriers.{barrera_ruta}.center",
                )
                if lado
                else _sin_lado("price_barriers.nearest_*.center", bias_scalp)
            ),
            "structural_invalidation": con_motivo_del_nivel(campo_mesa(
                horizontes, f"{horizonte_clave}.invalidation_level",
                f"structure_detail.horizons.{horizonte_clave}.invalidation_level",
            ), horizonte_clave, horizontes),
            "structural_horizon": {
                "value": horizonte_clave,
                "source_key": f"structure_detail.horizons.{horizonte_clave}",
                "status": "ok" if horizonte_clave in horizontes else "ausente",
            },
            "confidence": campo_mesa(read, "confidence", "operator_read.confidence"),
            "data_confidence": campo_mesa(
                confidence, "quality_score", "data_confidence.quality_score"
            ),
            "evidence": campo_mesa(
                summary, "evidence_coverage_pct", "scalp.evidence_coverage_pct"
            ),
            "edge": campo_mesa(read, "edge", "operator_read.edge"),
            "no_trade_reasons": {
                "value": list(read.get("no_trade_reasons") or []),
                "source_key": "operator_read.no_trade_reasons",
                "status": "ok",
            },
            "warnings": {
                "value": list(read.get("warnings") or []),
                "source_key": "operator_read.warnings",
                "status": "ok",
            },
        },
    }

    # Lo que sale de la evaluacion de ESTA peticion, con su rotulo de instante: ver CAMPOS_DEL_INSTANTE. Va en el
    # campo, asi que viaja con el a `lectura_scalp` en los otros marcos.
    for k in CAMPOS_DEL_INSTANTE:
        payload["decide"][k]["rotulo_instante"] = ROTULO_DEL_INSTANTE

    # EL REPARTO POR MARCO. Para un marco que NO es scalp, todo lo que sale de la lectura del
    # scalp SALE DE `decide` y viaja en `lectura_scalp`, marcado con el marco del que es. Asi
    # la pantalla no PUEDE presentarlo como del marco aunque quiera: no esta donde lo busca.
    #
    # LO QUE SE QUEDA EN `decide` PARA TODOS LOS MARCOS, y por que:
    #   structural_invalidation / structural_horizon  son del marco (1h / 4h / 9d)
    #   data_confidence                               es del SIMBOLO, no del marco
    #   zone / zone_decision                          `price_barriers` mide 730 sesiones
    #                                                 diarias y 720 barras de 4h: no es scalp
    # LO QUE SE VA, y por que: state, reason, confidence, edge, evidence, confirms,
    # invalidates, invalidation_level y horizon salen todos de `operator_read`, de
    # `compute_scalp_summary` o se eligen POR EL LADO que decide la lectura del scalp.
    if not es_scalp:
        d = payload["decide"]
        movidos = [
            "state", "book_status", "reason", "confidence", "edge", "evidence", "confirms",
            "invalidates", "invalidation_level", "no_trade_reasons", "warnings",
            # `evidence_balance` sale de `operator_read.bias`, o sea de la lectura del scalp:
            # se va con ella. Si se quedase en `decide`, SWING publicaria como suyo un balance
            # de scores de un minuto, que es el defecto de la 130 en otra clave.
            "evidence_balance",
            # la palabra del instante y la memoria son de la lectura del scalp (campana 138)
            "instante", "memoria",
        ]
        payload["lectura_scalp"] = {
            "de_marco": "scalp",
            "aviso": (
                "esto es la lectura del SCALP, no un veredicto de " + frame.upper() + ". Se "
                "sirve aparte para que no se lea como del marco"
            ),
            "donde": f"/mesa#scalp/{WS_SYMBOL_MAP[symbol]}",
            "ventana": "deltas de 1 y 3 min, libro L5, liquidaciones de 5 min",
            # SU PROPIO VEREDICTO, que es lo que la hace una lectura y no una lista de campos
            # sueltos. Sin esto la tarjeta ensenaba `confirms` e `invalidates` sin decir DE QUE
            # lado son, que es medio dato.
            "bias": {
                "value": bias_scalp,
                "source_key": bias_scalp_source,
                "status": "ok",
                "motivo": bias_scalp_motivo,
            },
            **{k: d.pop(k) for k in movidos if k in d},
        }

    payload["build_started_at"] = build_started_at.isoformat()
    payload["build_finished_at"] = datetime.now(UTC).isoformat()
    return payload
