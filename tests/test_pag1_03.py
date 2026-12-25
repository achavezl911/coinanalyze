# ruff: noqa: F811
"""PAG-1 · 03. /flujo, fila «CVD SESIÓN»: con velas de 1h, 4h o 1d y una sesion que no empieza en un borde de vela (EE.UU.: 14:30Z o
13:30Z, siempre; Europa en 4h), la vela que contiene la apertura queda fuera y la cuenta arranca en la siguiente con estado «completa».
La ayuda promete «desde su inicio, exacto». El delta de la misma sesion en /api/orderflow/sesiones es otro, y aqui cambia hasta de signo."""

from __future__ import annotations

from datetime import timedelta
from decimal import Decimal

import pytest

import app.orderflow_lectura as lec
from tests.pag1_comun import MIN, mundo, pagina, t  # noqa: F401

V = "binance_usdm"
CVD = """
const velas = D.d.velas.map((v) => Object.assign({}, v, F.estadoVela(v, Date.parse('2026-12-26T00:00:00Z'), D.marco)));
// lo que pide cargaPuntosCvd: la sesion hasta su cierre (el delta de la misma ruta); `sin`, si esa peticion no llego
const ses = F.leeSesion(D.sesion), A = {};
F.puntosCvd(velas, ses, F.FLUJO_MARCOS[D.marco], Date.parse('2026-12-26T00:00:00Z')).filter((x) => !D.sin && x.ini === Date.parse(D.s.inicio)
  && x.corte === Date.parse(D.s.corte)).forEach((x) => { A[x.ini] = { delta: null, estado: 'sin pedir', puntos: [Object.assign({ corte: x.corte, delta: D.s.delta }, F.estadoSesion(D.s))] }; });
return F.cvdSesion(velas, ses, A, F.FLUJO_MARCOS[D.marco]).map((c, i) => [velas[i].ts.slice(11, 16), c.valor, c.estado]).filter((x) => x[1] !== null);
"""


async def _mundo(mundo):
    """El 24-12 entero escuchado: +1,5 BTC/min de 14:30 a 15:00 (la apertura) y -0,1 BTC/min de 15:00 a 21:00; fuera, nada."""
    a = t("2026-12-24T00:00")
    for k in range(24 * 60):
        m = a + k * MIN
        abre = t("2026-12-24T14:30") <= m < t("2026-12-24T15:00")
        sigue = t("2026-12-24T15:00") <= m < t("2026-12-24T21:00")
        await mundo.minuto(m, V, compra=Decimal("1.5") if abre else 0, venta=Decimal("0.1") if sigue else 0)
    return a


async def _dos(mundo, pagina, marco, sesion, sin=False):
    a = await _mundo(mundo)
    b = a + timedelta(days=1)
    d = await lec.footprint(mundo.c, symbol="BTC", desde=lec.iso(a), hasta=lec.iso(b), marco=marco, paso="10", venues=V, unidad="base")
    s = await lec.sesiones(mundo.c, symbol="BTC", desde=lec.iso(a + timedelta(hours=1)), hasta=lec.iso(b), sesion=sesion, paso="10", venues=V,
                           unidad="base")
    s, = [x for x in s["sesiones"] if x["inicio"].startswith("2026-12-24")]
    return pagina(CVD, d=d, marco=marco, sesion=sesion, s=s, sin=sin), s


@pytest.mark.parametrize("marco", ["15m", "5m"])
async def test_control_en_un_marco_que_parte_en_la_apertura_las_dos_cuentas_dicen_lo_mismo(mundo, pagina, marco):
    c, s = await _dos(mundo, pagina, marco, "eeuu")
    assert s["cobertura"]["completa"] and Decimal(c[-1][1]) == Decimal(s["delta"]) == Decimal("9")


async def test_control_el_dia_utc_en_1h(mundo, pagina):
    c, s = await _dos(mundo, pagina, "1h", "dia")
    assert Decimal(c[-1][1]) == Decimal(s["delta"]) == Decimal("9")


@pytest.mark.parametrize("marco", ["1h", "4h"])
async def test_FALLO_el_cvd_de_la_sesion_de_nueva_york_es_el_de_su_ruta_o_se_dice_incompleto(mundo, pagina, marco):
    c, s = await _dos(mundo, pagina, marco, "eeuu")
    ultimo = c[-1]
    assert ultimo[2] != "completa" or Decimal(ultimo[1]) == Decimal(s["delta"]), (marco, c, s["delta"])


@pytest.mark.parametrize("marco", ["1h", "4h"])
async def test_sin_la_respuesta_de_la_ruta_no_hay_cifra(mundo, pagina, marco):
    """PAG-1 F2: ni la suma sin la apertura (-36) ni lo de despues del cierre."""
    c, _ = await _dos(mundo, pagina, marco, "eeuu", sin=True)
    assert c == []
