"""LO QUE HOY SE SIRVE SIN HABERLO MEDIDO (L69): con la base vacia, un juicio («neutral», «normal»...) o una cifra (0, 45 %)
donde deberia decir que no hay dato. Por bloque de la respuesta: campo -> por que sale.

SOLO ENCOGE. Un campo de aqui que ya no sale hace caer tests/test_ruta_a_ruta_*.py para que se quite; un campo nuevo
con un juicio, o una cifra nueva, tambien cae. «*» es cualquier clave y «[]», cada fila de una lista.
"""

from __future__ import annotations


def bajo(prefijo: str, *bloques: dict[str, str]) -> dict[str, str]:
    """Los mismos campos, dentro de otra respuesta que lleva el bloque en `prefijo`."""
    return {prefijo + campo: causa for bloque in bloques for campo, causa in bloque.items()}


_FR = "app/scalp_logic.py funding_context: `(cur or 0)` hace del funding que falta un cero, y el cero es «neutro»"
FUNDING = {"regime": _FR}

_PASIVO = "app/scalp_logic.py passive_flow: la ventana sin flujo toma la lectura «neutral», y cuenta como una"
PASIVO = {"horizons.*.reading": _PASIVO, "horizons.*.absorption": "app/scalp_logic.py passive_flow: `absorbed or «ninguna»`",
          "horizons.*.directional_ratio": _PASIVO, "counts.neutral": _PASIVO, "summary": _PASIVO}

_EXT = "app/external_macro.py _state: sin ningun voto dice «mixto», igual que con votos que se anulan"
MACRO_EXTERNO = {
    "alignment.state": _EXT, "pillars.*.state": _EXT, "pillars.*.metrics[].state": _EXT,
    "pillars.*.metrics[].vote": "app/external_macro.py: la serie que falta vota 0",
    "event_risk.level": "app/external_macro.py: «normal» es no haber encontrado evento, tambien con el calendario vacio"}

_CAPA = "app/scalp_logic.py _structure_layer: 0 votos de 0 es «neutral»; market_structure lo llama «mixto»"
CAPAS = {"layers[].bias": _CAPA, "alignment": _CAPA}

_MARCO = "app/scalp_logic.py trend_matrix: 0 votos arriba y 0 abajo es «neutral», y todo neutral, «mixto»"
MARCOS = {"timeframes.*.bias": _MARCO, "medium_term_alignment": _MARCO}

_PERFIL = "app/scalp_logic.py trading_profile: el «neutral» sin votos de trend_matrix cuenta como marco medido"
PERFIL = {"bias": _PERFIL, "coverage_pct": _PERFIL, "net_score": _PERFIL,
          **{f"layers.{capa}.{campo}": _PERFIL for capa in ("confirmacion", "contexto") for campo in (
              "bias", "contribution", "effective_weight", "measurable_timeframes", "score", "timeframes[].bias")}}
_HIPOTESIS = "app/scalp_logic.py hypothesis_view: las capas del perfil sin medir entran como evidencia en contra"
HIPOTESIS = {"context": _HIPOTESIS, "counts.en_contra": _HIPOTESIS, "profile_coverage_pct": _HIPOTESIS}

_SWING = "app/scalp_logic.py swing_score: lo no medido se reparte como neutral"
SWING = {"components[].direction": _SWING, "components[].contribution": _SWING, "score": _SWING, "neutral_share_pct": _SWING}

_RAFAGA = "app/scalp_logic.py liquidation_burst: `or 0.0` sobre una suma sin filas, sin mirar si el canal se escucho"
RAFAGA = {f"liq_burst.{x}": _RAFAGA for x in ("long_liq", "short_liq", "total", "events", "baseline_5m")}

_SCALP = "app/scalp_logic.py compute_scalp_summary: 0 puntos con peso medido 0"
SCALP = {"long_score": _SCALP, "short_score": _SCALP}
