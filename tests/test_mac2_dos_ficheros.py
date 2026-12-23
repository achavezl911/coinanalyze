"""MAC-2: el .ics de BLS y la pagina anual solo se contradicen donde los dos hablan.

Dos fechas del mismo nombre a quince dias o menos, una en cada fichero, valian por una, y ganaba la del .ics aunque no
llegara hasta la otra: el de 2026 no trae enero de 2027.
"""

from __future__ import annotations

from datetime import datetime

import pytest
from test_l43b_calendario_bls import JOLTS, PPI, banco, utc  # noqa: F401
from test_mac1r_pasadas import BLOQUES, ICS, el_de, ics_con

AHORA = utc(2026, 11, 20, 12)


def con_dia(bloque: str, dia: str, nueva: datetime) -> str:
    assert bloque.count(f":{dia}T") == 1
    return bloque.replace(f":{dia}T", f":{nueva:%Y%m%d}T")


@pytest.mark.parametrize(("dia", "nombre", "titulo", "nueva", "enero"), [
    ("20261201", "Job Openings and Labor Turnover Survey", JOLTS, utc(2026, 12, 21, 15), utc(2027, 1, 5, 15)),  # al 21, a 15 dias de la de enero
    ("20261215", "Producer Price Index", PPI, utc(2027, 1, 4, 13, 30), utc(2027, 1, 14, 13, 30)),  # al 4 de enero, a 10
])
@pytest.mark.parametrize("ya_estaba", [True, False])
async def test_una_de_diciembre_movida_no_se_lleva_la_de_enero(banco, caplog, dia, nombre, titulo, nueva, enero, ya_estaba):  # noqa: F811
    """La de enero de 2027 solo la da la pagina: el .ics no llega hasta ella. Con la cuenta de dias eran «la misma», y la de
    enero salia del calendario o no llegaba a entrar."""
    banco.reloj(AHORA)
    i = el_de(dia, nombre)
    if ya_estaba:
        await banco.refresca(ics=ICS, _2026=403)
    await banco.refresca(ics=ics_con(**{f"b{i}": con_dia(BLOQUES[i], dia, nueva)}), _2026=403)
    fechas = [f for f, _ in await banco.filas(titulo, AHORA)]
    assert fechas[:2] == [nueva, enero] and "bls_fechas_distintas" not in caplog.text and caplog.text.count("bls_fecha_retirada") == ya_estaba
