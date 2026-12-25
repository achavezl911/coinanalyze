# ruff: noqa: F811
"""PAG-1 · 04. /flujo: una vela en curso de 1h, 4h o 1d no dice las horas que YA perdio. `estadoVela` devuelve «abierta, faltan null» y el CVD de
sesion la da por «completa». La misma parada, en la vela ya cerrada, si se dice («faltan 180/240»), y el perfil de la sesion en curso tambien."""

from __future__ import annotations

from datetime import timedelta

import pytest

import app.orderflow_lectura as lec
from tests.pag1_comun import MIN, mundo, pagina, t  # noqa: F401

V = "binance_usdm"
CUENTA = """
const velas = D.d.velas.map((v) => Object.assign({}, v, F.estadoVela(v, Date.parse(D.ahora), D.marco)));
const c = F.cvdSesion(velas, F.leeSesion('dia'), {});
return velas.map((v, i) => ({ ts: v.ts.slice(11, 16), vela: v.estado, faltan: v.faltan, cvd: c[i].valor, estado_cvd: c[i].estado,
  con_fila: v.cobertura.minutos_con_fila }));
"""


async def _corre(mundo, pagina, marco: str, ahora: str, monkeypatch):
    """El 24-12 escuchado salvo de 08:30 a 11:30 (tres horas de parada). `ahora`, la hora de la lectura."""
    a, fin = t("2026-12-24T00:00"), t(ahora)
    monkeypatch.setattr(lec, "_ahora", lambda: fin)
    m = a
    while m < fin:
        if not t("2026-12-24T08:30") <= m < t("2026-12-24T11:30"):
            await mundo.minuto(m, V, compra=1)
        m += MIN
    b = a + timedelta(hours=12) if marco == "4h" else a + timedelta(days=1)
    d = await lec.footprint(mundo.c, symbol="BTC", desde=lec.iso(a), hasta=lec.iso(b), marco=marco, paso="10", venues=V, unidad="base")
    s = await lec.sesiones(mundo.c, symbol="BTC", desde=lec.iso(a + timedelta(hours=1)), hasta=lec.iso(b), sesion="dia", paso="10", venues=V, unidad="base")
    ses = pagina("return F.estadoSesion(D.s);", s=s["sesiones"][-1])
    return pagina(CUENTA, d=d, marco=marco, ahora=ahora + ":00Z")[-1], ses


async def test_control_cerrada_la_vela_de_4h_dice_las_tres_horas_que_le_faltan(mundo, pagina, monkeypatch):
    v, _ = await _corre(mundo, pagina, "4h", "2026-12-24T12:10", monkeypatch)
    assert (v["vela"], v["faltan"], v["estado_cvd"]) == ("incompleta", 180, "incompleta")


async def test_control_el_perfil_de_la_sesion_en_curso_si_las_dice(mundo, pagina, monkeypatch):
    _, s = await _corre(mundo, pagina, "4h", "2026-12-24T11:58", monkeypatch)
    assert s["en_curso"] and s["estado"] == "incompleta" and s["faltan"] >= 180


@pytest.mark.parametrize("marco", ["4h", "1d"])
async def test_FALLO_en_curso_la_vela_y_su_cvd_no_pueden_callar_tres_horas_perdidas(mundo, pagina, monkeypatch, marco):
    v, _ = await _corre(mundo, pagina, marco, "2026-12-24T11:58", monkeypatch)
    assert v["estado_cvd"] != "completa", v
