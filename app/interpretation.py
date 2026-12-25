from __future__ import annotations

import math
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from statistics import median, pstdev
from typing import Any

from app.metrics import cobertura_suficiente


def number(value: Any, default: float = math.nan) -> float:
    try:
        result = float(value)
    except (TypeError, ValueError):
        return default
    return result if math.isfinite(result) else default


@dataclass(frozen=True)
class Condition:
    text: str
    weight: int
    predicate: Callable[[dict[str, Any]], bool]
    mira: tuple[str, ...]  # los datos que mira: si falta uno, la condicion no se evalua (TAB-1, OJO6-08)


SETUPS: tuple[dict[str, Any], ...] = (
    {
        "id": "A",
        "name": "Distribución encubierta",
        "bias": "SHORT de mediano plazo",
        "horizon": "mediano plazo",
        "conditions": (
            Condition("CVD spot 24h vendedor", 25, lambda c: number(c.get("cvd_spot_24h")) < 0, ("cvd_spot_24h",)),
            Condition(
                "Precio lateral o subiendo", 20, lambda c: number(c.get("price_dir_1h")) >= 0,
                ("price_dir_1h",),
            ),
            Condition(
                "Racha de CVD spot vendedor ≥3", 20, lambda c: number(c.get("daily_streak")) <= -3,
                ("daily_streak",),
            ),
            Condition("CVD spot acumulado bajista", 20, lambda c: number(c.get("daily_slope")) < 0, ("daily_slope",)),
            Condition(
                "OI sube con funding positivo",
                15,
                lambda c: number(c.get("oi_chg_24h_pct")) > 0 and number(c.get("fr_avg")) > 0,
                ("oi_chg_24h_pct", "fr_avg"),
            ),
        ),
        "reading": "El spot vende mientras el precio o el apalancamiento sostienen la cotización.",
        "invalidation": "El CVD spot gira comprador o se rompe la racha vendedora.",
    },
    {
        "id": "B",
        "name": "Acumulación silenciosa",
        "bias": "LONG de mediano plazo",
        "horizon": "mediano plazo",
        "conditions": (
            Condition("CVD spot 24h comprador", 25, lambda c: number(c.get("cvd_spot_24h")) > 0, ("cvd_spot_24h",)),
            Condition("Precio lateral o débil", 20, lambda c: number(c.get("price_dir_1h")) <= 0, ("price_dir_1h",)),
            Condition(
                "Racha de CVD spot comprador ≥3", 20, lambda c: number(c.get("daily_streak")) >= 3,
                ("daily_streak",),
            ),
            Condition("CVD spot acumulado alcista", 20, lambda c: number(c.get("daily_slope")) > 0, ("daily_slope",)),
            Condition(
                "Funding neutro/negativo y OI no acelerado",
                15,
                lambda c: (
                    number(c.get("fr_avg")) <= 0.01 and number(c.get("oi_chg_24h_pct")) <= 1.0
                ),
                ("fr_avg", "oi_chg_24h_pct"),
            ),
        ),
        "reading": "Demanda spot absorbe oferta sin que el precio refleje aún toda la presión.",
        "invalidation": "El CVD spot gira vendedor o hay ruptura bajista con spot vendedor.",
    },
    {
        "id": "C",
        "name": "Squeeze de shorts",
        "bias": "LONG de corto plazo",
        "horizon": "corto plazo",
        "conditions": (
            Condition("Funding negativo", 25, lambda c: number(c.get("fr_avg")) < 0, ("fr_avg",)),
            Condition(
                "Predomina liquidación de shorts",
                20,
                lambda c: 0 < number(c.get("liq_ratio_24h"), 1) < 1,
                ("liq_ratio_24h",),
            ),
            Condition(
                "Mercado cargado de OI", 15, lambda c: number(c.get("oi_vol_24h_ratio")) >= 0.5,
                ("oi_vol_24h_ratio",),
            ),
            Condition("Precio rebotando", 15, lambda c: number(c.get("price_dir_1h")) > 0, ("price_dir_1h",)),
            Condition(
                "Participación compradora acelera",
                25,
                lambda c: (
                    number(c.get("btr_15m")) > number(c.get("btr_1h")) > number(c.get("btr_24h"))
                ),
                ("btr_15m", "btr_1h", "btr_24h"),
            ),
        ),
        "reading": "Exceso de cortos vulnerable a liquidación en cascada.",
        "invalidation": "Funding se normaliza o el precio pierde soporte con OI creciente.",
    },
    {
        "id": "D",
        "name": "Euforia / techo táctico",
        "bias": "Reducir LONG / SHORT táctico",
        "horizon": "corto plazo",
        "conditions": (
            Condition("Funding elevado", 25, lambda c: number(c.get("fr_avg")) >= 0.03, ("fr_avg",)),
            Condition(
                "OI y precio suben",
                25,
                lambda c: number(c.get("oi_chg_24h_pct")) > 1 and number(c.get("price_dir_1h")) > 0,
                ("oi_chg_24h_pct", "price_dir_1h"),
            ),
            Condition("CVD spot no confirma", 25, lambda c: number(c.get("cvd_spot_24h")) <= 0, ("cvd_spot_24h",)),
            Condition(
                "Longs comienzan a liquidarse", 25, lambda c: number(c.get("liq_ratio_24h"), 1) > 1,
                ("liq_ratio_24h",),
            ),
        ),
        "reading": "Alza apalancada sin respaldo spot, vulnerable a corrección violenta.",
        "invalidation": "El spot se suma y el funding se normaliza.",
    },
    {
        "id": "E",
        "name": "Capitulación / suelo táctico",
        "bias": "LONG contrarian",
        "horizon": "corto plazo",
        "conditions": (
            Condition(
                "Long liquidations dominantes", 25, lambda c: number(c.get("liq_ratio_24h"), 1) >= 2,
                ("liq_ratio_24h",),
            ),
            Condition("OI cae con fuerza", 20, lambda c: number(c.get("oi_chg_24h_pct")) <= -2, ("oi_chg_24h_pct",)),
            Condition("Spot CVD gira comprador", 25, lambda c: number(c.get("cvd_spot_24h")) > 0, ("cvd_spot_24h",)),
            Condition("Precio aún débil", 15, lambda c: number(c.get("price_dir_1h")) <= 0, ("price_dir_1h",)),
            Condition("Funding neutro o negativo", 15, lambda c: number(c.get("fr_avg")) <= 0, ("fr_avg",)),
        ),
        "reading": "Desapalancamiento forzado con indicios de compra spot institucional.",
        "invalidation": "Continúan liquidaciones sin acumulación spot.",
    },
)


def motivo_sin_racha(daily_rows: list[dict[str, Any]]) -> str:
    """Por que la racha de /api/daily es null y no 0."""
    if not daily_rows:
        return " · racha sin dato: no hay sesiones"
    return f" · racha sin dato: la última sesión ({str(daily_rows[-1].get('session_date'))[:10]}) va sin CVD spot"


def _flujo_sin_medir(daily_rows: list[dict[str, Any]], slope: float | None) -> str:
    """Por que la racha o la pendiente van a null; vacio si se midieron. Un 0 se leeria como «plano» (LR5-N3)."""
    if not daily_rows:
        return " · racha y pendiente sin dato: no hay sesiones"
    session = str(daily_rows[-1].get("session_date") or "")[:10]
    if not math.isfinite(number(daily_rows[-1].get("cvd_spot_usd"))):
        return f" · racha y pendiente sin dato: la última sesión{f' ({session})' if session else ''} no tiene CVD spot"
    if slope is None:
        return " · pendiente sin dato: hacen falta 2 sesiones de fechas seguidas con CVD spot y la última va sola"
    return ""


PENDIENTE_SESIONES = 5  # las que mira la pendiente del acumulado


def _pendiente_corta(daily_rows: list[dict[str, Any]], seguidas: int | None) -> str:
    """Sobre cuantas sesiones sale la pendiente si el acumulado acaba de volver a empezar: con 2 no dice lo que con 5."""
    if seguidas is None or seguidas >= min(PENDIENTE_SESIONES, len(daily_rows)):
        return ""
    primera, mala = (str(daily_rows[-seguidas - k].get("session_date") or "sin fecha")[:10] for k in (0, 1))
    corte = _session_days(daily_rows)[-seguidas - 1 :][:2]
    if None not in corte and corte[1] - corte[0] > timedelta(days=1):
        mala, porque = str(corte[1] - timedelta(days=1)), "no esta"
    else:
        porque = "no tiene CVD spot"
    return (f" · pendiente sobre {seguidas} sesiones y no {PENDIENTE_SESIONES}: el acumulado vuelve a empezar en la"
            f" {primera}, porque la {mala} {porque}")


def racha_diaria(rows: list[dict[str, Any]]) -> int:
    """Sesiones seguidas del mismo signo de CVD spot que acaban en la ultima. Se corta en un cero, en una sin medir y donde dos filas no son
    de dos fechas seguidas (TAB-1, OJO6-07 y F9): de la sesion que no esta nadie sabe que hizo el contado."""
    sign = 0
    streak = 0
    for row in reversed(rows[-_consecutive_run(_session_days(rows))[-1] :] if rows else []):
        spot = number(row.get("cvd_spot_usd"))
        suyo = 1 if spot > 0 else -1 if spot < 0 else 0
        if suyo == 0 or suyo == -sign:
            break
        sign = suyo
        streak += sign
    return streak


def evaluate_setups(snapshot: dict[str, Any], daily_rows: list[dict[str, Any]]) -> dict[str, Any]:
    # null y no 0 si la ultima sesion no tiene CVD spot: 0 es una sesion medida que quedo plana.
    measured = bool(daily_rows) and math.isfinite(number(daily_rows[-1].get("cvd_spot_usd")))
    streak = racha_diaria(daily_rows) if measured else None
    seguidas = _consecutive_run(_session_days(daily_rows))[-1] if daily_rows else 0  # las de fechas seguidas que acaban en la ultima

    # PR20 segmenta cumulative_spot al encontrar un hueco. Usar todos los valores finitos
    # reconectaba segmentos separados y fabricaba una pendiente a traves de evidencia ausente.
    cumulative: list[float] = []
    for row in reversed(daily_rows[-seguidas:]):  # tampoco cruza una fecha sin fila
        value = number(row.get("cumulative_spot"))
        if not math.isfinite(value):
            break
        cumulative.append(value)
    cumulative.reverse()
    slope: float | None = None  # con una sola sesion no hay pendiente: tampoco es 0
    if measured and len(cumulative) >= 2:
        sample = cumulative[-min(PENDIENTE_SESIONES, len(cumulative)) :]
        slope = (sample[-1] - sample[0]) / max(len(sample) - 1, 1)

    context = dict(snapshot)
    context["daily_streak"] = streak
    context["daily_slope"] = slope

    evaluations: list[dict[str, Any]] = []
    for setup in SETUPS:
        matched: list[str] = []
        missing: list[str] = []
        sin_dato: list[str] = []
        score = 0
        for condition in setup["conditions"]:
            if not all(math.isfinite(number(context.get(dato))) for dato in condition.mira):
                sin_dato.append(condition.text)
            elif condition.predicate(context):
                matched.append(condition.text)
                score += condition.weight
            else:
                missing.append(condition.text)
        evaluada = bool(matched or missing)  # sin una sola condicion que se pudiera mirar no hay confianza 0: no hay confianza
        state = None if not evaluada else "activo" if score >= 70 else "vigilancia" if score >= 50 else "inactivo"
        evaluations.append(
            {
                "id": setup["id"],
                "name": setup["name"],
                "bias": setup["bias"],
                "horizon": setup["horizon"],
                "confidence": score if evaluada else None,
                "state": state,
                "matched": matched,
                "missing": missing,
                "sin_dato": sin_dato,
                "reading": setup["reading"],
                "invalidation": setup["invalidation"],
            }
        )
    evaluations.sort(key=lambda item: -1 if item["confidence"] is None else item["confidence"], reverse=True)
    return {
        "daily_streak": streak,
        "daily_slope": slope,
        "daily_flow_source": "cvd_spot_usd (Binance+Bybit)" + _flujo_sin_medir(daily_rows, slope)
        + _pendiente_corta(daily_rows, len(cumulative) if slope is not None else None),
        "primary": evaluations[0] if evaluations and evaluations[0]["confidence"] is not None else None,
        "setups": evaluations,
        "warning": "Sesgo probabilístico. No constituye señal mecánica ni recomendación financiera.",
    }


def notas_de_lo_callado(
    history: list[dict[str, Any]], hidden: dict[str, list[date]], first: date
) -> dict[str, str]:
    """Que calla el historico diario del sobre por un hueco declarado, para sus tres textos; vacios si no calla nada.

    `history` es toda la guardada (los percentiles van contra ella) y `first`, la primera sesion servida.
    """
    notes = {"cum": "", "pct": "", "note": ""}
    if not any(hidden.values()):
        return notes
    spot, candles = set(hidden["spot_trades"]), set(hidden["ohlcv_1min"])
    counts = [
        f"{name} {sum(row[key] is not None and row['session_date'] not in out for row in history)}"
        for name, key, out in (
            ("pct_spot", "cvd_spot_usd", spot),
            ("pct_diff", "cvd_diff_usd", spot | candles),
            ("pct_ret", "price_chg_pct", candles),
        )
    ]
    notes["pct"] = f", sin las sesiones calladas por un hueco declarado: n de {', '.join(counts)}"
    served = {feed: sorted(day for day in days if day >= first) for feed, days in hidden.items()}
    since = [
        f"{name} desde la sesion {min(days)}"
        for name, days in (
            ("cum_spot", served["spot_trades"]),
            ("cum_fut", served["ohlcv_1min"]),
            ("cum_diff", served["spot_trades"] + served["ohlcv_1min"]),
        )
        if days
    ]
    if since:
        notes["cum"] = f". Un hueco declarado no reinicia: desde el, el acumulado es null ({'; '.join(since)})"
    said = [
        f"{name} en {', '.join(map(str, days))}"
        for name, days in (
            ("precio, volumen y CVD de futuros", served["ohlcv_1min"]),
            ("CVD de futuros de dos mercados", served["futures_trades"]),
            ("CVD spot", served["spot_trades"]),
            ("OI", served["open_interest_5min"]),
            ("funding", served["funding_rate"]),
        )
        if days
    ]
    if said:
        notes["note"] = f" Sin dato (null, no cero) por un hueco declarado dentro de la sesion: {'; '.join(said)}."
    return notes


def _rango_spot(row: dict[str, Any], default: float = math.nan) -> float:
    """El rango con el que se decide el cuartil: sin redondear si la fila lo trae (REV-3). Un 74,5 se sirve como 75 y no esta en el
    cuartil de arriba."""
    return number(row.get("cvd_spot_rank", row.get("cvd_spot_percentile")), default)


def daily_flow_read(daily_rows: list[dict[str, Any]]) -> dict[str, Any]:
    """Resume la última sesión cerrada sin convertir CVD en inventario no observable.

    El cuartil mide si la agresión spot fue excepcional frente a la historia disponible.
    La respuesta del precio dice si esa agresión logró desplazar la cotización. Una posible
    reversión sólo se eleva cuando una defensa previa recibe confirmación compradora después.
    """
    rows = sorted(daily_rows, key=lambda row: str(row.get("session_date") or ""))
    if not rows:
        return {"available": False, "reason": "No hay sesiones cerradas para interpretar."}

    latest = rows[-1]
    spot = number(latest.get("cvd_spot_usd"))
    futures = number(latest.get("cvd_fut_usd"))
    price = number(latest.get("price_chg_pct"))
    percentile = number(latest.get("cvd_spot_percentile"))
    if not all(math.isfinite(value) for value in (spot, futures, price, percentile)):
        return {
            "available": False,
            "as_of": str(latest.get("session_date") or ""),
            "reason": "La última sesión no tiene CVD spot, futuros, precio y percentil completos.",
        }

    strong_buy = spot > 0 and _rango_spot(latest) >= 75
    strong_sell = spot < 0 and _rango_spot(latest) <= 25
    both_buy = spot > 0 and futures > 0
    both_sell = spot < 0 and futures < 0
    prior_defense = next(
        (
            row
            for row in reversed(_cvd_calendar(rows)[-4:-1])  # cuatro sesiones por FECHA: la que no tiene fila ocupa su sitio (REV-3)
            if row.get("price_response") == "venta_sin_caida"
            and _rango_spot(row, 50.0) <= 25
        ),
        None,
    )

    tone = "neutral"
    state = "sin_ventaja"
    headline = "Flujo sin ventaja clara"
    interpretation = "La agresión spot no es extrema o spot y futuros no producen una respuesta concluyente."
    action = "ESPERAR · no forzar una lectura direccional"
    confirmation = "Esperar agresión spot extrema y una respuesta del precio coherente."
    invalidation = "No aplica mientras no exista una hipótesis direccional."
    evidence = 1

    if strong_buy and both_buy and price > 0 and prior_defense is not None:
        defense_date = str(prior_defense.get("session_date") or "la sesión previa")
        tone, state, evidence = "positive", "confirmando", 4
        headline = "Posible reversión: compra spot fuerte"
        interpretation = (
            f"Después de la defensa del {defense_date}, spot y futuros compraron y el precio "
            "avanzó. La secuencia es compatible con oferta absorbida y demanda tomando control."
        )
        action = "VIGILAR LONG · confirmación en curso"
        confirmation = "La siguiente sesión debe conservar el avance y evitar volver al cuartil vendedor spot."
        invalidation = "Nueva venta spot fuerte con caída del precio; la defensa habría fallado."
    elif strong_buy and both_buy and price > 0:
        tone, state, evidence = "positive", "demanda", 3
        headline = "Se está comprando fuerte en spot"
        interpretation = "Spot y futuros compran con agresión y el precio responde al alza; hay demanda efectiva, todavía basada en una sesión."
        action = "SESGO LONG · esperar continuidad o retroceso defendido"
        confirmation = "Otra sesión con CVD spot comprador o un retroceso que no pierda el avance."
        invalidation = "Compra agresiva sin nueva subida o giro al cuartil vendedor spot."
    elif strong_buy and price <= 0:
        tone, state, evidence = "negative", "oferta", 3 if both_buy else 2
        headline = "Compran fuerte, pero el precio no sube"
        interpretation = "La demanda agresiva spot no consigue desplazar el precio; es compatible con oferta pasiva absorbiendo compras."
        action = "NO PERSEGUIR LONG · posible techo o rango"
        confirmation = "Para invalidar la oferta, el precio debe cerrar al alza con spot aún comprador."
        invalidation = "Si spot gira vendedor y el precio cae, la lectura pasa a continuación bajista."
    elif strong_buy and futures < 0:
        tone, state, evidence = "positive", "defensa_inicial", 2
        headline = "Spot compra fuerte contra futuros vendedores"
        interpretation = "La demanda spot compensa presión vendedora apalancada. Es una primera defensa, no una reversión confirmada."
        action = "VIGILAR LONG · aún no entrar por esta señal sola"
        confirmation = "Futuros deben dejar de vender y el precio mantener un cierre positivo."
        invalidation = "Venta spot y futuros conjunta con caída del precio."
    elif strong_sell and both_sell and price >= 0:
        tone, state, evidence = "positive", "defensa", 3
        headline = "Por más que venden, el precio no cae"
        interpretation = "La venta agresiva spot y de futuros no desplaza el precio; es una huella de posible absorción compradora, no prueba directa de acumulación."
        action = "POSIBLE REVERSIÓN · esperar compra que confirme"
        confirmation = "CVD spot en cuartil comprador y cierre positivo en una de las próximas sesiones."
        invalidation = "Nueva venta fuerte con caída; la supuesta defensa no sostuvo el precio."
    elif strong_sell and price < 0:
        tone, state, evidence = "negative", "oferta", 3 if both_sell else 2
        headline = "Venta spot fuerte con caída"
        interpretation = "La oferta agresiva sí produce desplazamiento bajista; todavía no aparece una huella de suelo."
        action = "NO ANTICIPAR SUELO · sesgo defensivo"
        confirmation = "Un suelo exige venta fuerte sin caída y después demanda spot con seguimiento."
        invalidation = "El escenario bajista pierde fuerza si la venta deja de mover el precio."
    elif both_sell and price >= 0:
        tone, state, evidence = "positive", "defensa", 2
        headline = "Venden, pero el precio no cae"
        interpretation = "Hay posible defensa, aunque la venta spot no alcanza el cuartil extremo."
        action = "VIGILAR · falta intensidad para hablar de reversión"
        confirmation = "Compra spot fuerte con avance del precio."
        invalidation = "Venta conjunta con caída en la siguiente sesión."
    elif both_buy and price > 0:
        tone, state, evidence = "positive", "demanda", 2
        headline = "Compras con seguimiento, aún no extremas"
        interpretation = "Spot y futuros compran y el precio avanza, pero el CVD spot no está en su cuartil fuerte."
        action = "VIGILAR LONG · exigir continuidad"
        confirmation = "CVD spot debe entrar al cuartil comprador o sostener varios cierres positivos."
        invalidation = "Compra sin subida o giro vendedor conjunto."
    elif both_sell and price < 0:
        tone, state, evidence = "negative", "oferta", 2
        headline = "Venden y el precio cae, sin intensidad extrema"
        interpretation = "La oferta tiene seguimiento bajista, aunque el CVD spot no está en su cuartil vendedor."
        action = "SESGO DEFENSIVO · no anticipar un suelo"
        confirmation = "La presión se vuelve extrema si el CVD spot entra al cuartil vendedor."
        invalidation = "La venta deja de mover el precio o aparece compra spot fuerte."
    elif both_buy and price <= 0:
        tone, state, evidence = "negative", "oferta", 2
        headline = "Compran, pero el precio no sube"
        interpretation = "La compra conjunta no logra avance; posible oferta, todavía sin intensidad spot extrema."
        action = "ESPERAR · no perseguir el precio"
        confirmation = "Un cierre positivo con CVD spot fuerte invalidaría la posible oferta."
        invalidation = "Venta conjunta con caída confirmaría que la demanda falló."

    confluence = "alta" if evidence >= 3 else "media" if evidence == 2 else "baja"
    oi_change = number(latest.get("oi_chg_usd"))
    return {
        "available": True,
        "as_of": str(latest.get("session_date") or ""),
        "headline": headline,
        "tone": tone,
        "state": state,
        "confluence": confluence,
        "action": action,
        "interpretation": interpretation,
        "confirmation": confirmation,
        "invalidation": invalidation,
        "metrics": {
            "cvd_spot_usd": spot,
            "cvd_spot_percentile": percentile,
            "cvd_fut_usd": futures,
            "price_chg_pct": price,
            "oi_chg_usd": oi_change if math.isfinite(oi_change) else None,  # sin medir no es «no cambio»
        },
        "method": "Cuartiles históricos de CVD spot + dirección de futuros + respuesta del precio + secuencia de hasta 4 sesiones.",
        "warning": "La confluencia mide acuerdo entre evidencias, no probabilidad de ganancia ni una orden de entrada.",
    }


CVD_LOOKBACK_SESSIONS = 90
CVD_SIGNAL_WINDOW = 3
CVD_HORIZON_SESSIONS = 2
CVD_SIGNAL_THRESHOLD = 30.0
# Decision del dueno (LR7): de las 91 sesiones de la lectura, hasta 3 pueden no contar (les faltan mas minutos de los que
# caben, FALTA_MAXIMA_DE_SESION en app/metrics.py, o no tienen cifra) y van como null, nunca como 0. Con mas, sin dato.
CVD_MAX_NULL_SESSIONS = 3

BARRIER_LOOKBACK_SESSIONS = 730
BARRIER_PIVOT_WIDTH = 2
# 720 barras de 4h = 120 dias. Depende de que ohlcv 5min tenga esa profundidad; el rollup en
# vivo solo la construye hacia adelante, asi que sin backfill la cobertura real es mucho menor
# y hay que declararla en vez de dejar que el panel aparente 120 dias de pivotes.
BARRIER_INTRADAY_TARGET_BARS = 720
MARKET_MEMORY_DAYS = 730
MARKET_MEMORY_ANALOGS = 5


def _percentile(value: float, sample: list[float]) -> float:
    return sum(item <= value for item in sample) / len(sample) * 100.0


_MEMORY_AGO = tuple(timedelta(days=k) for k in range(59, -1, -1))  # los 60 dias del rango, del mas viejo al de hoy


def _memory_days(rows: list[dict[str, Any]]) -> dict[date, dict[str, float]]:
    """Las velas diarias por su fecha, ya en numeros: cada una entra en 60 regimenes, y convertirla en cada uno era un tercio de lo que tardaba.
    Un dia sin fila, con dos, o sin maximo, minimo y cierre que sean un precio, no esta."""
    days = {}
    for day, row in zip(_session_days(rows, "date", "bucket"), rows, strict=True):
        candle = {key: number(row.get(key)) for key in ("close", "high", "low", "volume_usd")}
        if day is not None and all(math.isfinite(candle[key]) and candle[key] > 0 for key in ("close", "high", "low")):
            days[day] = candle
    return days


def _memory_features(days: dict[date, dict[str, float]], day: date) -> dict[str, float] | None:
    """El regimen de un dia, por FECHA (REV-1): contar filas daba el retorno de 6 dias con el nombre del de 5.

    LA REGLA DE LO QUE FALTA. Los retornos van de cierre a cierre de su fecha exacta: sin la vela de hace 5 o de hace 20 dias ese dia no
    tiene regimen. La volatilidad sale solo de pares de dias seguidos. El rango y el drawdown de 60 dias admiten el dia que quepa en
    COBERTURA_MINIMA (59 de 60; con 58, no) y salen de los que estan. Asi un dia ausente apaga 2 lecturas y no 60, y la respuesta dice
    en `warning` cual falta.
    """
    window = [other for ago in _MEMORY_AGO if (other := day - ago) in days]
    before = [days.get(day - timedelta(days=k)) for k in (5, 20)]
    if day not in days or None in before or not cobertura_suficiente(len(window), 60):
        return None
    close = {other: days[other]["close"] for other in window}
    low_60 = min(days[other]["low"] for other in window)
    high_60 = max(days[other]["high"] for other in window)
    volumes = {other: days[other]["volume_usd"] for other in window}
    returns = [
        (close[other] / close[previous] - 1) * 100
        for previous, other in zip(window, window[1:], strict=False)
        if (day - other).days < 20 and (other - previous).days == 1
    ]
    span = high_60 - low_60
    valid_volumes = [value for value in volumes.values() if math.isfinite(value) and value > 0]
    volume_ratio = 1.0
    if len(valid_volumes) >= 20:
        recent = [value for other, value in volumes.items() if (day - other).days < 5 and math.isfinite(value) and value > 0]
        volume_ratio = median(recent) / median(valid_volumes) if recent else 1.0
    return {
        "return_5d_pct": (close[day] / close[day - timedelta(days=5)] - 1) * 100,
        "return_20d_pct": (close[day] / close[day - timedelta(days=20)] - 1) * 100,
        "drawdown_60d_pct": (close[day] / high_60 - 1) * 100,
        "range_position_60d_pct": (close[day] - low_60) / span * 100 if span > 0 else 50.0,
        "volatility_20d_pct": pstdev(returns),
        "volume_ratio_5d": volume_ratio,
    }


def _memory_absent(days: dict[date, dict[str, Any]], last: date) -> str:
    """Que dias faltan entre la primera vela y la ultima: los extremos salen sin ellos, y se dice."""
    absent = [day for k in range(1, (last - min(days)).days) if (day := last - timedelta(days=k)) not in days]
    if not absent:
        return ""
    text = (
        f" Falta la vela diaria del {absent[0]}: los extremos salen sin ella." if len(absent) == 1
        else f" Faltan {len(absent)} velas diarias, la última la del {absent[0]}: los extremos salen sin ellas."
    )
    if (last - absent[0]).days < 60:
        text += " El rango de 60 días de hoy también."
    if (last - absent[0]).days <= 20:
        text += " Y la volatilidad de 20 días."
    return text


def _memory_reason(days: dict[date, dict[str, Any]], last: date) -> str:
    """Por que el ultimo dia no tiene regimen."""
    if last not in days:
        return f"La vela diaria del {last} no trae precios válidos."
    for k in (5, 20):
        if last - timedelta(days=k) not in days:
            return f"Falta la vela diaria del {last - timedelta(days=k)}, contra la que se mide el retorno de {k} días."
    seen = sum(last - timedelta(days=k) in days for k in range(60))
    return f"Historia diaria incompleta: hay {seen} velas de los últimos 60 días y se admite que falte una."


def market_memory_read(rows: list[dict[str, Any]]) -> dict[str, Any]:
    """Compara el régimen de precio actual con episodios pasados sin mirar su futuro.

    Es memoria descriptiva de dos años, no una predicción: el CVD spot táctico conserva
    su ventana de 90 sesiones porque responde a un horizonte distinto.
    """
    ordered = sorted(rows, key=lambda row: str(row.get("date") or row.get("bucket") or ""))
    ordered = ordered[-MARKET_MEMORY_DAYS:]
    if len(ordered) < 120:
        return {
            "available": False,
            "sessions": len(ordered),
            "reason": "Se necesitan al menos 120 días diarios completos para comparar regímenes.",
        }
    days = _memory_days(ordered)
    last = _session_days(ordered[-1:], "date", "bucket")[0]
    current = _memory_features(days, last) if last is not None else None
    if last is None or current is None:
        reason = "La última vela diaria no trae fecha." if last is None else _memory_reason(days, last)
        return {"available": False, "sessions": len(ordered), "reason": reason}

    feature_names = tuple(current)
    # Un episodio cuenta si estan los 20 dias de DESPUES, uno a uno (REV-1): sin alguno, su «+10 dias» o su peor momento no se saben.
    candidates: list[tuple[date, dict[str, float]]] = []
    for k in range(60, (last - min(days)).days - 20):
        day = min(days) + timedelta(days=k)
        if all(day + timedelta(days=ahead) in days for ahead in range(1, 21)) and (features := _memory_features(days, day)):
            candidates.append((day, features))
    if len(candidates) < 20:
        return {"available": False, "sessions": len(ordered), "reason": "No hay suficientes episodios comparables."}

    scales: dict[str, float] = {}
    for name in feature_names:
        values = [features[name] for _, features in candidates]
        center = median(values)
        mad = median([abs(value - center) for value in values])
        scales[name] = mad if mad > 1e-9 else max(abs(center) * 0.1, 1.0)
    ranked = sorted(
        (
            sum(abs(features[name] - current[name]) / scales[name] for name in feature_names),
            day,
            features,
        )
        for day, features in candidates
    )
    selected: list[tuple[float, date, dict[str, float]]] = []
    for item in ranked:
        if all(abs((item[1] - other[1]).days) >= 20 for other in selected):
            selected.append(item)
        if len(selected) == MARKET_MEMORY_ANALOGS:
            break

    analogs: list[dict[str, Any]] = []
    for distance, day, features in selected:
        close = days[day]["close"]
        future_closes = [days[day + timedelta(days=ahead)]["close"] for ahead in range(1, 21)]
        future = {f"return_{ahead}d_pct": (future_closes[ahead - 1] / close - 1) * 100 for ahead in (5, 10, 20)}
        analogs.append(
            {
                "date": str(day),
                "similarity_score": round(100 / (1 + distance), 1),
                "state": {name: round(value, 2) for name, value in features.items()},
                "forward": {
                    **{name: round(value, 2) for name, value in future.items()},
                    "best_20d_pct": round((max(future_closes) / close - 1) * 100, 2),
                    "worst_20d_pct": round((min(future_closes) / close - 1) * 100, 2),
                },
            }
        )

    forward_20 = [item["forward"]["return_20d_pct"] for item in analogs]
    median_20 = median(forward_20)
    positive = sum(value > 0 for value in forward_20)
    tilt = "LONG" if median_20 >= 3 and positive >= 3 else "SHORT" if median_20 <= -3 and positive <= 2 else "NEUTRAL"
    position = current["range_position_60d_pct"]
    ret20 = current["return_20d_pct"]
    if position <= 30 and current["return_5d_pct"] > 0:
        phase = "rebote desde zona baja"
    elif position <= 30 and ret20 < 0:
        phase = "presión bajista en zona baja"
    elif position >= 70 and ret20 > 0:
        phase = "expansión cerca de máximos del rango"
    elif abs(ret20) <= 4:
        phase = "compresión lateral"
    else:
        phase = "transición de régimen"

    highs = [candle["high"] for candle in days.values()]
    lows = [candle["low"] for candle in days.values()]
    close = days[last]["close"]
    return {
        "available": True,
        "coverage": {
            "days": len(days),
            "from": str(min(days)),
            "to": str(last),
            "target_days": MARKET_MEMORY_DAYS,
        },
        "phase": phase,
        "historical_tilt": tilt,
        "current": {
            **{name: round(value, 2) for name, value in current.items()},
            "two_year_high": round(max(highs), 8),
            "two_year_low": round(min(lows), 8),
            "distance_from_high_pct": round((close / max(highs) - 1) * 100, 2),
            "distance_from_low_pct": round((close / min(lows) - 1) * 100, 2),
        },
        "analogs": analogs,
        "analog_summary": {
            "sample": len(analogs),
            "median_return_5d_pct": round(median(item["forward"]["return_5d_pct"] for item in analogs), 2),
            "median_return_10d_pct": round(median(item["forward"]["return_10d_pct"] for item in analogs), 2),
            "median_return_20d_pct": round(median_20, 2),
            "positive_20d_count": positive,
        },
        "method": "5 vecinos no solapados por retorno 5/20d, posición y drawdown 60d, volatilidad 20d y volumen relativo; distancia robusta por MAD",
        "source": "OHLCV diario de futuros Binance vía Coinalyze; no contiene CVD spot histórico.",
        "warning": "Los análogos describen lo que ocurrió después en pocos casos similares; no son probabilidad, señal autónoma ni garantía de repetición."
        + _memory_absent(days, last),
    }


def _session_days(rows: list[dict[str, Any]], *keys: str) -> list[date | None]:
    """La fecha de cada fila; None si no se lee o si la llevan dos filas (dos cierres no son uno)."""
    days: list[date | None] = []
    for row in rows:
        try:
            days.append(date.fromisoformat(str(next(filter(None, map(row.get, keys or ("session_date",))), ""))[:10]))
        except ValueError:
            days.append(None)
    times = Counter(days)
    return [day if times[day] == 1 else None for day in days]


def _consecutive_run(days: list[date | None]) -> list[int]:
    """Cuantas sesiones de calendario seguidas acaban en cada fila, contandola.

    Cada fecha tiene UNA sesion, fines de semana incluidos (app/metrics.py, `session_bounds`): una
    fecha ausente, repetida o ilegible corta la cuenta.
    """
    run: list[int] = []
    for index, day in enumerate(days):
        previous = days[index - 1] if index else None
        follows = day is not None and previous is not None and day - previous == timedelta(days=1)
        run.append(run[-1] + 1 if follows else 1)
    return run


def _cvd_rows(ordered: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Las filas con la regla de la cobertura puesta: la sesion a la que le falta poco cuenta con su cifra, y la que no
    cuenta calla la de la fuente que le falta. `cobertura_90` lo pone cobertura_para_leer (app/metrics.py)."""
    rows = []
    for row in ordered:
        if coverage := row.get("cobertura_90"):
            row = {**row, **(coverage["valores"] if coverage["cuenta"] else dict.fromkeys(coverage["calla"]))}
        rows.append(row)
    return rows


def _cvd_calendar(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Con una fila vacia en cada fecha sin fila entre dos que la tienen: es una sesion mas que no cuenta."""
    present = set()
    for row in rows:
        try:
            present.add(date.fromisoformat(str(row.get("session_date") or "")[:10]))
        except ValueError:
            continue
    if not present or len(present) == (max(present) - min(present)).days + 1:
        return rows
    calendar = (min(present) + timedelta(days=i) for i in range((max(present) - min(present)).days))
    absent = [{"session_date": day} for day in calendar if day not in present]
    return sorted(rows + absent, key=lambda row: str(row.get("session_date") or ""))


def _cvd_counts(row: dict[str, Any]) -> bool:
    """La sesion tiene las tres cifras de la lectura, y su cierre es un precio."""
    legs = [number(row.get(key)) for key in ("cvd_spot_usd", "cvd_fut_usd", "price_close")]
    return all(math.isfinite(leg) for leg in legs) and legs[2] > 0


def _cvd_window_ok(index: int, counts: list[bool]) -> bool:
    """Hasta CVD_MAX_NULL_SESSIONS de las 91 pueden no contar, y ninguna de las 4 de hoy: el flujo de 3 sesiones y el cierre
    contra el que se mide son sumas y restas de esas, y sin una no son una cifra."""
    window = counts[index - CVD_LOOKBACK_SESSIONS : index + 1]
    return window.count(False) <= CVD_MAX_NULL_SESSIONS and all(window[-CVD_SIGNAL_WINDOW - 1 :])


def _cvd_observation(
    rows: list[dict[str, Any]], index: int, run: list[int], counts: list[bool]
) -> dict[str, float] | None:
    history = rows[index - CVD_LOOKBACK_SESSIONS : index]
    if len(history) < CVD_LOOKBACK_SESSIONS or index < CVD_SIGNAL_WINDOW:
        return None
    # La base de 90, el flujo de 3 y el cierre previo caben en estas 91 filas: si a una le falta la
    # fecha anterior, «3 sesiones» serian 4 dias y la observacion no existe.
    if run[index] <= CVD_LOOKBACK_SESSIONS or not _cvd_window_ok(index, counts):
        return None
    known = counts[index - CVD_LOOKBACK_SESSIONS : index]
    spot_history = [number(row.get("cvd_spot_usd")) for row in history]
    fut_history = [number(row.get("cvd_fut_usd")) for row in history]
    close_history = [number(row.get("price_close")) for row in history]
    current = rows[index - CVD_SIGNAL_WINDOW + 1 : index + 1]
    current_spot = [number(row.get("cvd_spot_usd")) for row in current]
    current_fut = [number(row.get("cvd_fut_usd")) for row in current]
    current_close = number(rows[index].get("price_close"))
    prior_close = number(rows[index - CVD_SIGNAL_WINDOW].get("price_close"))

    # Una ventana de la base con una sesion que no cuenta no se sabe cuanto sumo: sale de la muestra del percentil.
    spot_windows = [
        sum(spot_history[i : i + CVD_SIGNAL_WINDOW])
        for i in range(len(spot_history) - CVD_SIGNAL_WINDOW + 1)
        if all(known[i : i + CVD_SIGNAL_WINDOW])
    ]
    fut_windows = [
        sum(fut_history[i : i + CVD_SIGNAL_WINDOW])
        for i in range(len(fut_history) - CVD_SIGNAL_WINDOW + 1)
        if all(known[i : i + CVD_SIGNAL_WINDOW])
    ]
    price_windows = [
        (close_history[i] / close_history[i - CVD_SIGNAL_WINDOW] - 1) * 100
        for i in range(CVD_SIGNAL_WINDOW, len(close_history))
        if known[i] and known[i - CVD_SIGNAL_WINDOW]
    ]
    spot_sum = sum(current_spot)
    fut_sum = sum(current_fut)
    price_change = (current_close / prior_close - 1) * 100
    spot_percentile = _percentile(spot_sum, spot_windows)
    fut_percentile = _percentile(fut_sum, fut_windows)
    price_percentile = _percentile(price_change, price_windows)
    score = spot_percentile - price_percentile
    return {
        "score": score,
        "spot_sum": spot_sum,
        "fut_sum": fut_sum,
        "price_change_pct": price_change,
        "spot_percentile": spot_percentile,
        "fut_percentile": fut_percentile,
        "price_percentile": price_percentile,
        "spot_futures_gap": spot_percentile - fut_percentile,
    }


def cvd_sesiones_de_la_cota(rows: list[dict[str, Any]]) -> list[date]:
    """De que sesiones necesita la lectura saber cuanto pueden mover los minutos que faltan; ninguna si la lectura no sale."""
    ordered = _cvd_rows(sorted(rows, key=lambda row: str(row.get("session_date") or "")))
    if len(ordered) < CVD_LOOKBACK_SESSIONS + CVD_SIGNAL_WINDOW:
        return []
    ordered = _cvd_calendar(ordered)
    counts = [_cvd_counts(row) for row in ordered]
    if _cvd_observation(ordered, len(ordered) - 1, _consecutive_run(_session_days(ordered)), counts) is None:
        return []
    window, known = ordered[-(CVD_LOOKBACK_SESSIONS + 1) :], counts[-(CVD_LOOKBACK_SESSIONS + 1) :]
    return [row["session_date"] for row, counted in zip(window, known, strict=True) if counted and row.get("cobertura_90")]


def _cvd_range(rows: list[dict[str, Any]], counts: list[bool]) -> tuple[float, float] | None:
    """Entre que dos scores deja la lectura de hoy lo que pueden mover los minutos que faltan. None si de alguna sesion ya
    no quedan los minutos.

    Cada sesion trae su margen (_pone_margenes, app/metrics.py). Como son independientes se suman en cuadratura, y solo los
    de las sesiones que no estan a la vez en la ventana de hoy y en la de la base: lo que mueve a las dos por igual no cambia
    cual es mayor. Una ventana de la base cuenta en un extremo del percentil si su distancia a la de hoy cabe en ese margen.
    """
    window, known = rows[-(CVD_LOOKBACK_SESSIONS + 1) :], counts[-(CVD_LOOKBACK_SESSIONS + 1) :]
    margins = {key: [0.0] * len(window) for key in ("cvd_spot_usd", "price_close")}  # a la que no le falta nada no se mueve
    for k, (row, counted) in enumerate(zip(window, known, strict=True)):
        if counted and row.get("cobertura_90"):
            for key, margin in row["cobertura_90"]["margen"].items():
                if margin is None:
                    return None
                margins[key][k] = margin
    n, last = CVD_SIGNAL_WINDOW, CVD_LOOKBACK_SESSIONS
    spot = [number(row.get("cvd_spot_usd")) for row in window]
    close = [number(row.get("price_close")) for row in window]

    def flow(end: int) -> tuple[float, dict[int, float]]:
        days = range(end - n + 1, end + 1)
        return sum(spot[i] for i in days), {i: margins["cvd_spot_usd"][i] for i in days}

    def move(end: int) -> tuple[float, dict[int, float]]:
        ratio = close[end] / close[end - n]
        return (ratio - 1) * 100, {k: sign * ratio * 100 * margins["price_close"][k] for k, sign in ((end, 1), (end - n, -1))}

    def percentile(leg: Callable[[int], tuple[float, dict[int, float]]], ends: list[int]) -> tuple[float, float]:
        today, mine = leg(last)
        below = above = 0
        for value, its in map(leg, ends):
            apart = mine | {k: mine[k] - margin if k in mine else -margin for k, margin in its.items()}
            slack = math.hypot(*apart.values())
            below += value + slack <= today
            above += value - slack <= today
        return below / len(ends) * 100, above / len(ends) * 100

    flows = percentile(flow, [i for i in range(n - 1, last) if all(known[i - n + 1 : i + 1])])
    moves = percentile(move, [i for i in range(n, last) if known[i] and known[i - n]])
    return flows[0] - moves[1], flows[1] - moves[0]


def _minutos(cuantos: int) -> str:
    return f"{cuantos:,}".replace(",", ".")


def _cvd_coverage(rows: list[dict[str, Any]], counts: list[bool]) -> str:
    """Lo que le falta a las 91 sesiones de una lectura que si sale, y cuanto podria moverla; vacio si no falta nada."""
    window = rows[-(CVD_LOOKBACK_SESSIONS + 1) :]
    known = counts[-(CVD_LOOKBACK_SESSIONS + 1) :]
    incomplete: list[tuple[float, str, str]] = []  # (cuanto falta, sesion, dicho)
    for row, counted in zip(window, known, strict=True):
        day, coverage = str(row.get("session_date"))[:10], row.get("cobertura_90")
        if coverage:
            incomplete.append((coverage["faltan"] / coverage["esperados"], day,
                               f"faltan {_minutos(coverage['faltan'])} de {_minutos(coverage['esperados'])} minutos"
                               f" (caben {coverage['caben']})"))
        elif not counted:
            incomplete.append((math.inf, day, "sin cifra ni cuenta de minutos" if len(row) > 1 else "sin fila"))
    uncounted = [str(row.get("session_date"))[:10] for row, counted in zip(window, known, strict=True) if counted and any(
        key in row and row[key] is None for key in ("spot_2v_minutes", "futures_ohlcv_minutes"))]
    text = "" if not uncounted else (  # sin la cuenta no se sabe si les falta alguno: no es que no les falte (AUS-1)
        f" De {len(uncounted)} de las {len(window)} sesiones no se guardó cuántos minutos tuvieron (la última, la {uncounted[-1]}):"
        " de esas solo se saben los que están declarados.")
    if not incomplete:
        return text
    _, worst, said = max(incomplete)
    text += (
        f" Cobertura: a {len(incomplete)} de las {len(window)} sesiones les falta algo; la peor es la {worst}: {said}."
    )
    if hidden := [str(row.get("session_date"))[:10] for row, counted in zip(window, known, strict=True) if not counted]:
        text += (
            f" No cuentan y van sin dato {len(hidden)} ({', '.join(hidden)}): {'; '.join(cvd_lo_que_falta(window))}."
            " Una sesión cuenta si no le falta más del 1 % de sus minutos."
        )
    if len(incomplete) == len(hidden):
        return text
    short = [coverage for row, counted in zip(window, known, strict=True) if counted and (coverage := row.get("cobertura_90"))]
    if strong := sum(coverage["fuertes"] for coverage in short if coverage["fuertes"]):
        gone = sum(coverage["faltan"] for coverage in short)
        text += (
            f" En las que cuentan {'falta 1 minuto' if gone == 1 else f'faltan {_minutos(gone)} minutos'}, de {len(short)}"
            f" {'sesión' if len(short) == 1 else 'sesiones'}, y"
            f" {'estuvo' if gone == 1 else 'uno de ellos estuvo' if strong == 1 else f'{_minutos(strong)} de ellos estuvieron'}"
            " entre los 5 de más volumen de su hora."
        )
    bound = _cvd_range(rows, counts)
    if bound is None:
        return text + " Cuánto moverían el score los minutos que faltan: sin dato, de alguna sesión ya no se guardan."
    low, high = bound
    sides = [side for side, inside in (
        ("SHORT", low <= -CVD_SIGNAL_THRESHOLD),
        ("ESPERAR", low < CVD_SIGNAL_THRESHOLD and high > -CVD_SIGNAL_THRESHOLD),
        ("LONG", high >= CVD_SIGNAL_THRESHOLD),
    ) if inside]
    return text + (
        " Con el volumen de cada minuto que falta (donde no se sabe, el del más fuerte) y lo que mueve ese volumen en su día"
        " (dos desviaciones típicas), las que cuentan dejan"
        f" el score entre {low:.1f} y {high:.1f}"
        + (" (la misma señal)." if len(sides) == 1 else f": la lectura está en el borde, caben {' y '.join(sides)}.")
    )


def _cvd_side(score: float) -> str:
    if score >= CVD_SIGNAL_THRESHOLD:
        return "LONG"
    if score <= -CVD_SIGNAL_THRESHOLD:
        return "SHORT"
    return "ESPERAR"


def cvd_lo_que_falta(rows: list[dict[str, Any]]) -> list[str]:
    """Que falta en estas filas y desde cuando, dicho una vez para la tarjeta, el sobre y /api/daily.

    Falta una cifra donde la TABLA no la tiene. La que esta callada por minutos que faltan si esta: de esa sesion se dicen
    los minutos, y solo si por ellos no cuenta en la lectura de 90 sesiones.
    """
    stored = [{**row, **coverage["valores"]} if (coverage := row.get("cobertura_90")) else row for row in rows]
    missing: list[str] = []
    without: set[int] = set()
    for key, name in (
        ("cvd_spot_usd", "el CVD spot"),
        ("cvd_fut_usd", "el CVD de futuros"),
        ("price_close", "el cierre"),
    ):
        where = [
            k for k, row in enumerate(stored)
            if len(row) > 1 and (not math.isfinite(value := number(row.get(key))) or (key == "price_close" and value <= 0))
        ]
        without.update(where)
        missing += _since(name, [str(stored[k].get("session_date") or "sin fecha")[:10] for k in where])
    present: dict[date, bool] = {}
    for row in rows:
        try:
            day = date.fromisoformat(str(row.get("session_date") or "")[:10])
        except ValueError:
            continue
        present[day] = len(row) > 1  # la que solo lleva fecha es la vacia que pone _cvd_calendar
    if present:
        first, last = min(present), max(present)
        calendar = (first + timedelta(days=i) for i in range((last - first).days))
        missing += _since("la fila", [str(day) for day in calendar if not present.get(day)])
    said = [f"falta {'; '.join(missing)}"] if missing else []
    short = [
        (coverage["faltan"] / coverage["esperados"], str(row.get("session_date"))[:10], coverage)
        for k, row in enumerate(rows)
        if k not in without and (coverage := row.get("cobertura_90")) and not coverage["cuenta"]
    ]
    if short:
        _, day, worst = max(short, key=lambda item: item[:2])
        minutes = f"{_minutos(worst['faltan'])} de {_minutos(worst['esperados'])}, el {day}"
        said.append(
            f"a 1 sesión le faltan minutos ({minutes})" if len(short) == 1
            else f"a {len(short)} sesiones les faltan minutos (la peor, {minutes})"
        )
    return said


def _cvd_missing(ordered: list[dict[str, Any]]) -> str:
    """Que falta en las filas que usa la lectura de hoy (la base de 90 y la de hoy), y desde cuando."""
    if not (missing := cvd_lo_que_falta(ordered[-(CVD_LOOKBACK_SESSIONS + 1) :])):
        return "La ventana contiene datos incompletos."
    return f"La ventana contiene datos incompletos: {'; '.join(missing)}."


def _cvd_vuelve(days: list[date | None], run: list[int], counts: list[bool]) -> str:
    """Con que sesion vuelve la lectura si las que quedan por llegar cuentan todas: hasta cuando dura el «sin dato».

    Lo dice la misma regla que la apago (_cvd_window_ok), no una resta: una sesion que no cuenta apaga la lectura mientras
    es una de las 4 ultimas, y despues solo si hay mas de CVD_MAX_NULL_SESSIONS dentro de las 91."""
    if days[-1] is None:
        return ""
    for k in range(1, CVD_LOOKBACK_SESSIONS + 2):
        if run[-1] + k > CVD_LOOKBACK_SESSIONS and _cvd_window_ok(len(counts) + k - 1, counts + [True] * k):
            return f" Vuelve con la sesión {days[-1] + timedelta(days=k)} si las que faltan por llegar vienen enteras."
    return ""


def _since(name: str, days: list[str]) -> list[str]:
    if not days:
        return []
    if len(days) == 1:
        return [f"{name} de la sesión {days[0]}"]
    return [f"{name} de {len(days)} sesiones, desde la {days[0]} hasta la {days[-1]}"]


def cvd_swing_read(rows: list[dict[str, Any]]) -> dict[str, Any]:
    """Interpreta CVD spot frente a precio para una operación de dos sesiones.

    La escala de cada activo cambia con el tiempo, por eso se comparan percentiles y no
    USD crudos. El backtest es walk-forward: cada observación solo ve sus 90 sesiones
    anteriores. Las señales se solapan y no incluyen costes, por lo que la tasa de acierto
    es contexto histórico, no una probabilidad futura.

    La salida es la sesión con la fecha EXACTA del vencimiento. Sin ella (ausente o repetida) esa
    entrada no tiene resultado y no cuenta en la muestra: la siguiente fila disponible es otro plazo.

    Una sesión a la que le faltan pocos minutos cuenta, y hasta CVD_MAX_NULL_SESSIONS de las 91 pueden no contar: `warning`
    dice a cuántas les falta algo, cuál es la peor y entre qué valores estaría el score (LR7).
    """
    served = sorted(rows, key=lambda row: str(row.get("session_date") or ""))
    ordered = _cvd_rows(served)
    minimum = CVD_LOOKBACK_SESSIONS + CVD_SIGNAL_WINDOW
    if len(ordered) < minimum:
        return {
            "available": False,
            "reason": f"Se necesitan al menos {minimum} sesiones completas y hay {len(ordered)}"
            + (f", desde la {str(ordered[0].get('session_date'))[:10]}." if ordered else "."),
            "sessions": len(ordered),
        }
    ordered = _cvd_calendar(ordered)
    days = _session_days(ordered)
    run = _consecutive_run(days)
    counts = [_cvd_counts(row) for row in ordered]
    latest = _cvd_observation(ordered, len(ordered) - 1, run, counts)
    if latest is None:
        return {"available": False, "reason": _cvd_missing(_cvd_calendar(served)) + _cvd_vuelve(days, run, counts)}

    signed_returns: list[float] = []
    longs = shorts = 0
    by_day = {day: row for day, row in zip(days, ordered, strict=True) if day is not None}
    for index in range(CVD_LOOKBACK_SESSIONS, len(ordered)):
        day = days[index]
        exit_row = by_day.get(day + timedelta(days=CVD_HORIZON_SESSIONS)) if day else None
        if exit_row is None:
            continue
        observation = _cvd_observation(ordered, index, run, counts)
        if observation is None:
            continue
        side = _cvd_side(observation["score"])
        if side == "ESPERAR":
            continue
        close_now = number(ordered[index].get("price_close"))
        close_future = number(exit_row.get("price_close"))
        if not (math.isfinite(close_now) and math.isfinite(close_future) and close_now > 0):
            continue
        raw_return = (close_future / close_now - 1) * 100
        signed_returns.append(raw_return if side == "LONG" else -raw_return)
        longs += side == "LONG"
        shorts += side == "SHORT"

    side = _cvd_side(latest["score"])
    strength = (
        "alta" if abs(latest["score"]) >= 50 else "media" if side != "ESPERAR" else "sin ventaja"
    )
    if side == "LONG":
        thesis = "El CVD spot supera a la respuesta del precio: hay demanda que el precio todavía no refleja por completo."
        invalidation = "Cancelar si el score baja de +15 o el CVD spot de 3 sesiones gira vendedor."
    elif side == "SHORT":
        thesis = "El precio supera al CVD spot: el avance no tiene confirmación equivalente de demanda spot."
        invalidation = (
            "Cancelar si el score sube de -15 o el CVD spot de 3 sesiones gira comprador."
        )
    else:
        thesis = "Precio y CVD spot no están lo bastante separados frente a su historia; no hay ventaja CVD clara."
        invalidation = (
            "Esperar a que la separación alcance ±30 puntos y la estructura de 4h/8h confirme."
        )

    previous_closes = [number(row.get("price_close")) for row in ordered[-4:-1]]
    levels = {
        "last_close": round(number(ordered[-1].get("price_close")), 8),
        "confirm_above": round(max(previous_closes), 8),
        "confirm_below": round(min(previous_closes), 8),
    }
    trades = len(signed_returns)
    return {
        "available": True,
        "as_of": str(ordered[-1].get("session_date")),
        "signal": side,
        "score": round(latest["score"], 1),
        "strength": strength,
        "horizon": "2 sesiones",
        "thesis": thesis,
        "invalidation": invalidation,
        "evidence": {
            "cvd_spot_3s_usd": round(latest["spot_sum"], 2),
            "cvd_futures_3s_usd": round(latest["fut_sum"], 2),
            "price_change_3s_pct": round(latest["price_change_pct"], 3),
            "cvd_spot_percentile_90s": round(latest["spot_percentile"], 1),
            "cvd_futures_percentile_90s": round(latest["fut_percentile"], 1),
            "price_percentile_90s": round(latest["price_percentile"], 1),
            "spot_vs_price_points": round(latest["score"], 1),
            "spot_vs_futures_points": round(latest["spot_futures_gap"], 1),
        },
        "reference_levels": levels,
        "backtest": {
            "method": "walk-forward 90 sesiones; retorno firmado a 2 sesiones",
            "trades": trades,
            "longs": longs,
            "shorts": shorts,
            "win_rate_pct": round(sum(value > 0 for value in signed_returns) / trades * 100, 1)
            if trades
            else None,
            "mean_return_pct": round(sum(signed_returns) / trades, 3) if trades else None,
            "median_return_pct": round(median(signed_returns), 3) if trades else None,
            "sample_status": "ok" if trades >= 30 else "insuficiente",
        },
        "method": {
            "lookback_sessions": CVD_LOOKBACK_SESSIONS,
            "signal_window_sessions": CVD_SIGNAL_WINDOW,
            "signal_threshold_points": CVD_SIGNAL_THRESHOLD,
            "spot_venues": "Binance+Bybit",
            "futures_venues": "Binance; solo contexto, no entra en la señal",
        },
        "warning": "Backtest con señales solapadas, sin comisiones ni slippage; no es probabilidad ni recomendación financiera."
        + _cvd_coverage(ordered, counts),
    }


def _barrier_candidates(
    rows: list[dict[str, Any]],
    *,
    source: str,
    time_key: str,
    high_key: str,
    low_key: str,
    close_key: str,
    volume_key: str,
    bar_days: float,
    cvd_key: str | None = None,
) -> tuple[list[dict[str, Any]], float | None]:
    clean: list[dict[str, Any]] = []
    for row in sorted(rows, key=lambda item: str(item.get(time_key) or "")):
        close = number(row.get(close_key))
        if not math.isfinite(close) or close <= 0:
            continue
        high = number(row.get(high_key))
        low = number(row.get(low_key))
        # El rollup conserva cierres desde antes que high/low/volumen. Los cierres antiguos
        # siguen aportando un nivel, pero sin puntos de volumen ni falsa precision de mecha.
        high = high if math.isfinite(high) and high > 0 else close
        low = low if math.isfinite(low) and low > 0 else close
        cvd = number(row.get(cvd_key)) if cvd_key else math.nan
        clean.append(
            {
                "time": str(row.get(time_key) or ""),
                "high": high,
                "low": low,
                "close": close,
                "volume": number(row.get(volume_key)),
                "cvd": cvd,
                "cvd_known": math.isfinite(cvd),
            }
        )
    if len(clean) < BARRIER_PIVOT_WIDTH * 2 + 3:
        return [], None

    true_ranges = []
    for index, row in enumerate(clean):
        previous = clean[index - 1]["close"] if index else row["close"]
        true_ranges.append(
            max(row["high"] - row["low"], abs(row["high"] - previous), abs(row["low"] - previous))
        )
    atr_sample = [value for value in true_ranges[-14:] if value > 0]
    atr = median(atr_sample) if atr_sample else None
    volumes = [row["volume"] for row in clean if math.isfinite(row["volume"]) and row["volume"] > 0]
    normal_volume = median(volumes) if volumes else None
    if not atr:
        return [], None

    candidates: list[dict[str, Any]] = []
    k = BARRIER_PIVOT_WIDTH
    for index in range(k, len(clean) - k):
        row = clean[index]
        neighbors = clean[index - k : index] + clean[index + 1 : index + k + 1]
        following = clean[index + 1 : min(len(clean), index + 4)]
        if not following:
            continue
        pivots = []
        # absorbed queda en None cuando la barra no trae CVD: sin ese dato la absorcion es
        # DESCONOCIDA, no "no hubo". Tratarla como False dejaba el componente muerto.
        if row["high"] > max(item["high"] for item in neighbors):
            reaction = max(0.0, (row["high"] - min(item["low"] for item in following)) / atr)
            pivots.append(
                ("rechazo_alto", row["high"], reaction, row["cvd"] > 0 if row["cvd_known"] else None)
            )
        if row["low"] < min(item["low"] for item in neighbors):
            reaction = max(0.0, (max(item["high"] for item in following) - row["low"]) / atr)
            pivots.append(
                ("rechazo_bajo", row["low"], reaction, row["cvd"] < 0 if row["cvd_known"] else None)
            )
        for origin, level, reaction, absorbed in pivots:
            raw_volume = (
                row["volume"] if math.isfinite(row["volume"]) and row["volume"] > 0 else None
            )
            candidates.append(
                {
                    "level": level,
                    "origin": origin,
                    "source": source,
                    "time": row["time"],
                    "age_days": (len(clean) - 1 - index) * bar_days,
                    "reaction_atr": reaction,
                    "volume_usd": raw_volume,
                    "volume_multiple": raw_volume / normal_volume
                    if raw_volume and normal_volume
                    else None,
                    "absorbed": absorbed,
                    "touch_weight": 1.5 if source == "1d" else 1.0,
                }
            )
    return candidates, atr


def _barrier_zones(
    candidates: list[dict[str, Any]], price: float, tolerance: float
) -> list[dict[str, Any]]:
    clusters: list[list[dict[str, Any]]] = []
    centers: list[float] = []
    for candidate in sorted(candidates, key=lambda item: item["level"]):
        matches = [
            (abs(candidate["level"] - center), index)
            for index, center in enumerate(centers)
            if abs(candidate["level"] - center) <= tolerance
        ]
        if not matches:
            clusters.append([candidate])
            centers.append(candidate["level"])
            continue
        _, selected = min(matches)
        clusters[selected].append(candidate)
        weights = [item["touch_weight"] for item in clusters[selected]]
        centers[selected] = sum(
            item["level"] * weight for item, weight in zip(clusters[selected], weights, strict=True)
        ) / sum(weights)

    zones = []
    for cluster, center in zip(clusters, centers, strict=True):
        touches = len(cluster)
        touch_equivalent = sum(item["touch_weight"] for item in cluster)
        reactions = [item["reaction_atr"] for item in cluster]
        volume_multiples = [
            item["volume_multiple"] for item in cluster if item["volume_multiple"] is not None
        ]
        reaction_atr = median(reactions)
        volume_multiple = median(volume_multiples) if volume_multiples else None
        known_absorption = [item["absorbed"] for item in cluster if item["absorbed"] is not None]
        absorption_rate = sum(known_absorption) / len(known_absorption) if known_absorption else None
        age_days = min(item["age_days"] for item in cluster)
        # El score se reparte sobre los componentes que SI se pudieron medir. Sumar 0 por un
        # componente ausente no es neutral: hunde el score y desplaza la etiqueta
        # fuerte/media/debil hacia abajo sin que nada lo indique.
        parts = [
            ("toques", min(touch_equivalent / 4, 1), 35.0),
            ("reaccion_atr", min(reaction_atr / 2, 1), 25.0),
            (
                "volumen_relativo",
                min(max(volume_multiple - 0.5, 0) / 1.5, 1) if volume_multiple is not None else None,
                20.0,
            ),
            ("absorcion_cvd", absorption_rate, 10.0),
            ("recencia", max(0.0, 1 - age_days / BARRIER_LOOKBACK_SESSIONS), 10.0),
        ]
        available = [(name, value, weight) for name, value, weight in parts if value is not None]
        weight_total = sum(weight for _, _, weight in available)
        score = (
            min(100.0, sum(value * weight for _, value, weight in available) / weight_total * 100)
            if weight_total
            else 0.0
        )
        missing = [name for name, value, _ in parts if value is None]
        difficulty = "fuerte" if score >= 70 else "media" if score >= 50 else "débil"
        references = {}
        for source in ("4h", "1d"):
            values = [
                item["volume_usd"]
                for item in cluster
                if item["source"] == source and item["volume_usd"]
            ]
            references[source] = round(median(values), 2) if values else None
        lows = [item["level"] for item in cluster]
        pad = tolerance * 0.2
        zones.append(
            {
                "center": round(center, 8),
                "low": round(min(lows) - pad, 8),
                "high": round(max(lows) + pad, 8),
                "score": round(score, 1),
                "difficulty": difficulty,
                "touches": touches,
                "weighted_touches": round(touch_equivalent, 1),
                "high_rejections": sum(item["origin"] == "rechazo_alto" for item in cluster),
                "low_rejections": sum(item["origin"] == "rechazo_bajo" for item in cluster),
                "reaction_atr": round(reaction_atr, 2),
                "absorption_rate": round(absorption_rate, 2)
                if absorption_rate is not None
                else None,
                "scored_components": [name for name, _, _ in available],
                "unavailable_components": missing,
                "score_weight_pct": round(weight_total, 1),
                "volume_multiple": round(volume_multiple, 2)
                if volume_multiple is not None
                else None,
                "volume_reference_usd": references,
                "last_touch": min(cluster, key=lambda item: item["age_days"])["time"],
                "age_days": round(age_days, 1),
                "sources": sorted({item["source"] for item in cluster}),
            }
        )
    return zones


def _por_rechazo(lado: str, zona: dict[str, Any]) -> str:
    """PAN1-N4 · una zona junta los rechazos por arriba y por abajo: se dice cuantos son del lado del que se habla."""
    abajo, arriba = zona["low_rejections"], zona["high_rejections"]
    como, propios = ("soporte", abajo) if lado == "LONG" else ("resistencia", arriba)
    return f"VIGILAR {lado} por rechazo (como {como}, {propios} de {abajo + arriba} rechazos)"


def price_barrier_read(
    daily_rows: list[dict[str, Any]],
    intraday_rows: list[dict[str, Any]],
    current_price: Any,
    live: dict[str, Any] | None = None,
    price_ts: datetime | None = None,
) -> dict[str, Any]:
    """Estima dificultad de soportes/resistencias; no pretende ver liquidez oculta."""
    price = number(current_price)
    if not math.isfinite(price) or price <= 0:
        return {"available": False, "reason": "Precio actual no disponible."}
    daily = daily_rows[-BARRIER_LOOKBACK_SESSIONS:]
    daily_candidates, daily_atr = _barrier_candidates(
        daily,
        source="1d",
        time_key="session_date",
        high_key="price_high",
        low_key="price_low",
        close_key="price_close",
        volume_key="volume_usd",
        cvd_key="cvd_spot_usd",
        bar_days=1.0,
    )
    intraday_candidates, _ = _barrier_candidates(
        intraday_rows,
        source="4h",
        time_key="bucket",
        high_key="high",
        low_key="low",
        close_key="close",
        volume_key="volume_usd",
        cvd_key="cvd_spot_usd",
        bar_days=1 / 6,
    )
    intraday_coverage = round(
        min(100.0, len(intraday_rows) / BARRIER_INTRADAY_TARGET_BARS * 100), 1
    )
    intraday_status = (
        "complete"
        if intraday_coverage >= 90
        else "partial"
        if intraday_coverage >= 25
        else "insufficient"
    )
    candidates = daily_candidates + intraday_candidates
    if len(candidates) < 2:
        return {
            "available": False,
            "reason": "No hay suficientes pivotes para formar barreras.",
            "current_price": price,
        }
    tolerance = max(price * 0.0035, (daily_atr or 0) * 0.25)
    zones = _barrier_zones(candidates, price, tolerance)
    active = [zone for zone in zones if zone["low"] <= price <= zone["high"]]
    supports = sorted(
        (zone for zone in zones if zone["center"] < price and zone not in active),
        key=lambda zone: zone["center"],
        reverse=True,
    )
    resistances = sorted(
        (zone for zone in zones if zone["center"] > price and zone not in active),
        key=lambda zone: zone["center"],
    )
    support = supports[0] if supports else None
    resistance = resistances[0] if resistances else None
    active_zone = max(active, key=lambda zone: zone["score"]) if active else None

    for zone, side in ((support, "support"), (resistance, "resistance")):
        if zone is None:
            continue
        edge = zone["high"] if side == "support" else zone["low"]
        zone["distance_pct"] = round(abs(edge / price - 1) * 100, 3)

    live = live or {}
    volume_multiple = number(live.get("volume_multiple_15m"))
    delta_ratio = number(live.get("delta_ratio_15m"))
    price_move = number(live.get("price_move_15m_pct"))
    imbalance = number(live.get("imbalance_l5"))
    bull_pressure = 50.0
    if math.isfinite(delta_ratio):
        bull_pressure += max(-1.0, min(1.0, delta_ratio / 0.15)) * 25
    if math.isfinite(price_move):
        bull_pressure += max(-1.0, min(1.0, price_move / 0.30)) * 15
    if live.get("book_status") == "ok" and math.isfinite(imbalance):
        bull_pressure += max(-1.0, min(1.0, (imbalance - 0.5) / 0.15)) * 10
    absorption = None  # sin el flujo o sin el precio no se sabe: «ninguna» es que se midieron y no la hay
    if math.isfinite(delta_ratio) and math.isfinite(price_move):
        absorption = "ninguna"
        if delta_ratio >= 0.10 and price_move <= 0:
            absorption = "compras absorbidas"
            bull_pressure -= 25
        elif delta_ratio <= -0.10 and price_move >= 0:
            absorption = "ventas absorbidas"
            bull_pressure += 25
    bull_pressure = max(0.0, min(100.0, bull_pressure))
    effort = (
        min(max(volume_multiple, 0.0) / 1.5 * 100, 100) if math.isfinite(volume_multiple) else 50.0
    )
    attack_up = round(bull_pressure * 0.75 + effort * 0.25, 1)
    attack_down = round((100 - bull_pressure) * 0.75 + effort * 0.25, 1)
    near_support = bool(support and support["distance_pct"] <= 1.0)
    near_resistance = bool(resistance and resistance["distance_pct"] <= 1.0)

    if active_zone or (near_support and near_resistance):
        decision = "ESPERAR: zona en disputa"
    elif near_resistance:
        if attack_up >= 70:
            decision = "VIGILAR LONG de ruptura"
        elif resistance["score"] >= 50 and attack_down >= 55:
            decision = _por_rechazo("SHORT", resistance)
        else:
            decision = "ESPERAR frente a resistencia"
    elif near_support:
        if attack_down >= 70:
            decision = "VIGILAR SHORT de ruptura"
        elif support["score"] >= 50 and attack_up >= 55:
            decision = _por_rechazo("LONG", support)
        else:
            decision = "ESPERAR frente a soporte"
    else:
        decision = "ESPERAR: precio entre barreras"

    return {
        "available": True,
        "current_price": round(price, 8),
        "decision": decision,
        "active_zone": active_zone,
        "nearest_support": support,
        "nearest_resistance": resistance,
        "live_pressure": {
            "bull_score": round(bull_pressure, 1),
            "bear_score": round(100 - bull_pressure, 1),
            "breakout_up_score": attack_up,
            "breakdown_score": attack_down,
            # el tramo de los 15 minutos -el mismo para el volumen, el reparto, el precio y la absorcion- y, si no hay cifra, por que
            "window_start": live.get("window_start"),
            "window_end": live.get("window_end"),
            "reason": live.get("reason"),
            "volume_15m_usd": live.get("volume_15m_usd"),
            "normal_volume_15m_usd": live.get("normal_volume_15m_usd"),
            "volume_multiple_15m": round(volume_multiple, 2)
            if math.isfinite(volume_multiple)
            else None,
            "delta_ratio_15m": round(delta_ratio, 3) if math.isfinite(delta_ratio) else None,
            "price_move_15m_pct": round(price_move, 3) if math.isfinite(price_move) else None,
            "absorption_15m": absorption,
            "book_imbalance_l5": round(imbalance, 3) if math.isfinite(imbalance) else None,
            "book_status": live.get("book_status", "missing"),
            "baseline_buckets": live.get("baseline_buckets"),
        },
        "long_case": {
            "rejection": f"Rechazo confirmado sobre {support['low']:.2f}" if support else None,
            "breakout": f"Cierre 15m sobre {resistance['high']:.2f} + retest"
            if resistance
            else None,
            "flow_requirement": "breakout_up_score >= 70 y volumen 15m >= 1.0x normal",
        },
        "short_case": {
            "rejection": f"Rechazo confirmado bajo {resistance['high']:.2f}"
            if resistance
            else None,
            "breakdown": f"Cierre 15m bajo {support['low']:.2f} + retest" if support else None,
            "flow_requirement": "breakdown_score >= 70 y volumen 15m >= 1.0x normal",
        },
        "method": {
            "lookback_daily_sessions": len(daily),
            "intraday_bars": len(intraday_rows),
            "intraday_target_bars": BARRIER_INTRADAY_TARGET_BARS,
            "intraday_coverage_pct": intraday_coverage,
            "intraday_coverage_status": intraday_status,
            "intraday_timeframe": "4h",
            "zone_tolerance_pct": round(tolerance / price * 100, 3),
            "score_components": "pesos toques 35 / reaccion ATR 25 / volumen relativo 20 / "
            "absorcion CVD 10 / recencia 10, RENORMALIZADOS sobre los componentes medibles de "
            "cada zona (ver scored_components y unavailable_components). Las velas diarias no "
            "llevan CVD: daily_session_agg va en sesion NYSE, desalineada del dia UTC de ohlcv.",
        },
        "warnings": (
            [
                f"Pivotes 4h calculados sobre {len(intraday_rows)} barras de "
                f"{BARRIER_INTRADAY_TARGET_BARS} objetivo ({intraday_coverage}%): las zonas "
                "intradia solo reflejan ese tramo reciente, no 120 dias."
            ]
            if intraday_status != "complete"
            else []
        ) + ([] if daily_atr else [
            f"Sin ATR diario ({len(daily)} sesiones con las que medirlo): las zonas se juntan con la tolerancia mínima, el 0,35 % "
            "del precio, y no con la que pide el movimiento del día."
        ]),
        "warning": "La dificultad es evidencia historica, no volumen oculto ni probabilidad. Una ruptura exige cierre 15m, volumen relativo, delta direccional y retest; no basta una mecha."
        + (f" Precio: cierre de la vela de 1 min de las {price_ts:%H:%M} UTC." if price_ts else ""),
    }
