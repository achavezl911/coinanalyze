"""OJO5-07. La descarga del historial de Bybit da por entera una ventana a la que le faltan cierres: una pagina con retCode 0 y
sin `list`, o un cursor que se repite, acaban la ventana «sin fallos» (historial.ventana). El fichero sale «ventanas
fallidas: 0», completo() lo cree y no se vuelve a pedir en una semana. El bot curo lo mismo en su closed-pnl (L10-R)."""

import pytest

from app.bot import historial as hi

AHORA = 1_798_000_000_000


def _fila(n):
    return {"orderId": str(n), "createdTime": str(AHORA - 1000 * n), "updatedTime": str(AHORA - 1000 * n)}


class Bolsa:
    """closed-pnl con tres paginas de dos cierres en la ventana mas nueva; `rota`: la respuesta que da la segunda pagina."""

    def __init__(self, rota=None):
        self.rota = rota

    async def get(self, ruta, **p):
        if not ruta.endswith("/closed-pnl") or p["endTime"] != AHORA:
            return {"retCode": 0, "result": {"list": [], "nextPageCursor": ""}}
        paginas = {None: (0, "dos"), "dos": (2, "tres"), "tres": (4, "")}
        n, sig = paginas[p.get("cursor")]
        if p.get("cursor") == "dos" and self.rota:
            return self.rota
        return {"retCode": 0, "result": {"list": [_fila(n), _fila(n + 1)], "nextPageCursor": sig}}


async def _baja(rota):
    async def nada(_s):
        return None
    return await hi.descarga(Bolsa(rota), AHORA, dias=14, dormir=nada)


async def test_control_las_tres_paginas_sanas():
    d = await _baja(None)
    assert d["n_cierres"] == 6 and hi.completo(d)


@pytest.mark.parametrize("rota", [{"retCode": 0, "result": {}},
                                  {"retCode": 0, "result": {"list": [_fila(2), _fila(3)], "nextPageCursor": "dos"}}],
                         ids=["sin-lista", "cursor-repetido"])
async def test_una_ventana_cortada_no_se_da_por_entera(rota):
    d = await _baja(rota)
    assert d["n_cierres"] == 6 or not hi.completo(d), hi.resumen(d, False)
