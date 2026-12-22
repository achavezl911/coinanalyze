"""LO QUE HOY SE SIRVE SIN HABERLO MEDIDO (L69): con la base vacia, un juicio («neutral», «normal»...) o una cifra (0, 45 %)
donde deberia decir que no hay dato. Por bloque de la respuesta: campo -> por que sale.

SOLO ENCOGE. Un campo de aqui que ya no sale hace caer tests/test_ruta_a_ruta_*.py para que se quite; un campo nuevo
con un juicio, o una cifra nueva, tambien cae. «*» es cualquier clave y «[]», cada fila de una lista.
"""

from __future__ import annotations


def bajo(prefijo: str, *bloques: dict[str, str]) -> dict[str, str]:
    """Los mismos campos, dentro de otra respuesta que lleva el bloque en `prefijo`."""
    return {prefijo + campo: causa for bloque in bloques for campo, causa in bloque.items()}


_RAFAGA = "app/scalp_logic.py liquidation_burst: `or 0.0` sobre una suma sin filas, sin mirar si el canal se escucho"
RAFAGA = {f"liq_burst.{x}": _RAFAGA for x in ("long_liq", "short_liq", "total", "events", "baseline_5m")}
