"""CAB-1 · PAN1-N6: el texto para la IA servia wall_up_pct sin decir que mide ni en que unidad."""

from __future__ import annotations

import json
import re

from app.field_disambiguation import build


def test_el_glosario_dice_que_es_wall_y_en_que_unidad_va() -> None:
    texto = json.dumps(build(*[("1h",)] * 6), ensure_ascii=False)
    for campo in ("wall_up_pct", "wall_down_pct"):
        assert campo in texto
    assert re.search(r"DIEZ PRIMEROS niveles.*YA EN PORCENTAJE: 0\.0003 es el 0\.0003 %, no el 0\.03 %", texto)
