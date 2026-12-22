"""El glosario que se sirve a la IA dice los valores que cada campo puede tomar, y los dice todos (L75).

`field_disambiguation` declara el vocabulario (`values`) de cada sesgo; harness/checks/K101-un-nombre-dos-cosas.sh pone en
rojo el valor servido que no este en el. Aqui, lo mismo sobre las dos bases del banco de rutas: con dato y sin una fila.
"""

from __future__ import annotations

import re

import pytest
from rutas_banco import casos, respuestas, url, valores  # noqa: F401 - la fixture

PUEDEN_FALTAR = {  # sin una fila medida, null: ni «neutral» ni «mixto»
    "trend_matrix.timeframes.<h>.bias", "trend_matrix.medium_term_alignment", "market_structure.layers[i].bias",
    "market_structure.alignment", "passive_flow.horizons.<h>.reading", "operator_read.bias"}


def _campos(cuerpo):
    glosario = cuerpo["field_disambiguation"]
    for grupo in ("publishers", "not_a_bias", "bias_without_a_timeframe"):
        for x in glosario[grupo]:
            if x.get("values") and not any("<" in str(v) for v in x["values"]):  # una plantilla la juzga K101
                yield x["path"], x["values"], valores(cuerpo, re.sub(r"<\w+>", "*", x["path"]).replace("[i]", "[]"))


@pytest.mark.parametrize("con_dato", [True, False])
def test_todo_valor_servido_esta_en_su_vocabulario(respuestas, con_dato):  # noqa: F811
    reloj, r = respuestas(con_dato)
    campos = list(_campos(r[url("ai/context", casos()["ai/context"].q, reloj)]["cuerpo"]))
    assert not PUEDEN_FALTAR - {c for c, _, hay in campos if hay}, "el camino del glosario no lleva a ningun valor"
    fuera = {c: sorted({str(v) for v in hay if v not in puede}) for c, puede, hay in campos if any(v not in puede for v in hay)}
    assert not fuera, fuera


def test_sin_una_fila_son_null_y_el_glosario_y_el_prompt_lo_dicen(respuestas):  # noqa: F811
    from app.analysis_prompt import ANALYSIS_PROMPT

    reloj, r = respuestas(False)
    campos = {c: (puede, hay) for c, puede, hay in _campos(r[url("ai/context", casos()["ai/context"].q, reloj)]["cuerpo"])}
    mal = {c: campos[c] for c in PUEDEN_FALTAR if None not in campos[c][0] or set(campos[c][1]) != {None}}
    assert not mal, mal
    assert "nunca es null" not in ANALYSIS_PROMPT.lower()
