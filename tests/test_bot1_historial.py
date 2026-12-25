"""BOT-1 (OJO5-07): una ventana del historial de Bybit a la que le falta una pagina es una ventana fallida, y se vuelve a pedir."""

import time

import pytest
from test_ojo5_07 import AHORA, Bolsa, _fila

from app.bot import historial as hi


class Intermitente(Bolsa):
    """La segunda pagina sale rota `veces` veces y luego bien."""

    def __init__(self, rota, veces):
        super().__init__(rota)
        self.veces, self.pedidas = veces, 0

    async def get(self, ruta, **p):
        if p.get("cursor") == "dos":
            self.pedidas += 1
            self.rota = self.rota if self.pedidas <= self.veces else None
        return await super().get(ruta, **p)


@pytest.mark.parametrize("rota", [{"retCode": 0}, {"retCode": 0, "result": None}, {"retCode": 0, "result": {"list": None}}])
@pytest.mark.parametrize("veces, entera", [(1, True), (3, True), (4, False)])  # la primera y tres reintentos
async def test_una_pagina_sin_lista_se_vuelve_a_pedir(rota, veces, entera):
    esperas, b = [], Intermitente(rota, veces)

    async def duerme(s):
        esperas.append(s)
    d = await hi.descarga(b, AHORA, dias=14, dormir=duerme)
    assert hi.completo(d) is entera and d["n_cierres"] == (6 if entera else 2)
    assert [e for e in esperas if e >= 1] == list(hi.ESPERAS[:veces])
    if not entera:
        f, = d["ventanas_fallidas"]
        assert "pagina sin lista" in f["error"] and "ventanas fallidas: 1" in hi.resumen(d, False)


async def test_una_lista_vacia_si_es_una_pagina():
    async def nada(_s):
        return None
    d = await hi.descarga(Bolsa({"retCode": 0, "result": {"list": [], "nextPageCursor": ""}}), AHORA, dias=14, dormir=nada)
    assert hi.completo(d) and d["n_cierres"] == 2


@pytest.mark.parametrize("fallidas, segundos, vigente", [
    ([], 7 * 86400 - 60, True), ([], 7 * 86400 + 60, False), ([{"error": "x"}], 86400 - 60, True), ([{"error": "x"}], 86400 + 60, False)])
def test_con_ventanas_fallidas_se_pide_otra_vez_al_dia_siguiente(tmp_path, fallidas, segundos, vigente):
    ruta = str(tmp_path / "h" / "historial.json")
    d = {"desde": 0, "cierres": [_fila(0)], "ejecuciones": [], "ventanas_fallidas": fallidas, "permiso_ejecuciones": "ok"}
    assert hi.guarda(ruta, d) == ruta
    assert hi.vigente(ruta, time.time() + segundos) is vigente
