"""REV-3 (N9) · la regla de las fotos hondas viejas es solo de las viejas. Lo vio la revision externa (sus pruebas: test_rev_10.py, test_rev_11.py y test_rev_12.py). """

from __future__ import annotations

from datetime import timedelta

import pytest
from slc_base import SEG

from app import libro_lectura as ll

MS = timedelta(milliseconds=1)




@pytest.mark.parametrize(("ts", "suya"), [
    (ll.L45_EN_PRODUCCION - 5 * SEG, False),  # de antes y en la rejilla: se juzga en la hora de su libro
    (ll.L45_EN_PRODUCCION - 5 * SEG + MS, True),  # de antes y fuera de la rejilla: ya era de las nuevas
    (ll.L45_EN_PRODUCCION, True), (ll.L45_EN_PRODUCCION + 5 * SEG, True), (ll.L45_EN_PRODUCCION + 5 * SEG + MS, True)])
def test_la_regla_de_las_filas_viejas_es_solo_de_las_viejas(ts, suya) -> None:
    adelantado = {"ts": ts, "ts_libro": ts + 100 * MS}
    assert ll.hora_de_foto(adelantado) == (ts if suya else ts + 100 * MS)
    assert ll.hora_de_foto({"ts": ts, "ts_libro": ts - 100 * MS}) == ts
