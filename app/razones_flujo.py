"""CAB-1 · por que una ventana de flujo no tiene cifra: cada motivo que puede salir en cvd_matrix (spot_status y futures_status, «reason») y
en delta_matrix (spot_coverage_reason y futures_coverage_reason), con lo que quiere decir.

El texto para la IA nombraba dos y salian once. De aqui lo toman los dos textos que los explican, y tests/test_cab1_textos.py compara
estas claves con las que escribe el codigo (app/flujo_ventana.py, app/ventana_corta.py y app/scalp_logic.py): uno nuevo sin su linea es un rojo."""

from __future__ import annotations

RAZONES_DE_NULO = {
    "data_gap": "hay una perdida de datos apuntada dentro de la ventana",
    "missing_recent_bucket": "no ha llegado flujo de los ultimos segundos",
    "no_rows": "no hay ni una fila",
    "insufficient_retention": "la ventana es mas larga que lo que se guarda",
    "span_incomplete": "las filas no llegan de una punta a otra de la ventana",
    "partial_coverage": "hay filas, pero no cubren la ventana",
    "internal_gap": "faltan filas de 5 s dentro y nada prueba que nadie operara",
    "silence_unconfirmed": "callada al final, sin una operacion detras que pruebe que se escuchaba",
    "agg_minutes_missing": "faltan minutos enteros",
    "agg_minutes_short": "hay minutos oidos a medias",
    "agg_coverage_unknown": "no consta cuantos segundos se oyeron",
}
# con la cifra puesta, el unico que puede acompanarla
CON_CIFRA = "con cifra y agg_minutes_short le faltan segundos, como mucho el 2 %"

LISTA = "; ".join(f"{razon} -{dice}-" for razon, dice in RAZONES_DE_NULO.items())
