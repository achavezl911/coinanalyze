"""CTR1-N3 · K111 compara con libro_foto lo que la ruta sirvio, no lo que la pagina agrupa despues a su paso."""

from __future__ import annotations

import copy
from decimal import Decimal

import pytest

from tests.test_pag1_jueces import _juez

URL = "/api/libro/fotos?symbol=ETH&venues=okx_swap&desde=2026-12-25T11:30:00.000Z&hasta=2026-12-25T12:00:00.000Z&paso=0.5&cada=5"
COMPRAS, VENTAS = ["292.226", "601.038", "560.249", "438.368", "1312.798"], ["339.757", "622.066", "595.841", "625.611", "1061.814"]
FOTO = {"ts": "2026-12-25T11:30:00.000Z", "venue": "okx_swap", "ts_libro": "2026-12-25T11:29:59.903Z", "compra": "1605.18", "venta": "1605.19",
        "compras": {"desde": "1605", "cantidades": COMPRAS}, "ventas": {"desde": "1605", "cantidades": VENTAS},
        "alcance": {"compra": "1601.15", "venta": "1609.25"}}
FILA = (FOTO["ts"], "okx_swap", FOTO["ts_libro"], "1605.18", "1605.19", "0.5", "1605.0", ",".join(COMPRAS), "1605.0", ",".join(VENTAS), "1601.15", "1609.25")


def _juzga(vista, foto):
    k111 = _juez("K111-libro.py")
    k111.sql = lambda _q: [FILA]
    cuerpo = {"paso": "0.5", "paso_guardado": "0.5", "as_of": "2026-12-25T13:00:00.000Z", "venues": ["okx_swap"], "fotos": [foto]}
    e = k111.lee_vista(vista)
    esp = k111.esperado_mapa({"fotos": [{"url": URL, "cuerpo": cuerpo}]}, e)
    rojos, nomed, info = [], [], []
    k111.juzga_servido({"e": e, "q": esp["q"], "servido": esp["servido"], "K110": _juez("K110-libro.py")}, rojos, nomed, info)
    return esp, rojos, nomed, info


@pytest.mark.parametrize("paso", ["0.5", "1", "2"])
def test_una_vista_mas_gruesa_que_lo_guardado_no_condena_a_la_ruta(paso):
    esp, rojos, nomed, info = _juzga(f"#ETH/okx_swap/{paso}/30m/hasta=2026-12-25T12:00:00Z", FOTO)
    assert (rojos, nomed) == ([], [])
    assert len(info) == 1 and "1 fotos servidas == libro_foto" in info[0]
    assert Decimal(esp["d"]["paso"]) == Decimal(paso)  # y (F) sigue juzgando lo pintado al paso de la vista


@pytest.mark.parametrize("paso", ["0.5", "1"])
def test_una_cantidad_servida_de_mas_sigue_siendo_roja_a_cualquier_paso(paso):
    mala = copy.deepcopy(FOTO)
    mala["compras"]["cantidades"][1] = "602.038"
    _esp, rojos, _nomed, info = _juzga(f"#ETH/okx_swap/{paso}/30m/hasta=2026-12-25T12:00:00Z", mala)
    assert len(rojos) == 1 and "lo servido no es libro_foto" in rojos[0] and not info
