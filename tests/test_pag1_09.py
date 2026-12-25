# ruff: noqa: F811
"""PAG-1 · 09. /flujo abierta mucho rato: la cinta y los paneles se quedan rotos hasta recargar.
(a) La cinta pide desde lo ultimo servido; tras mas de 60 min sin pedir (pestana oculta, portatil suspendido) la ruta la rechaza, y el latido repite
la MISMA peticion para siempre. (b) Los paneles piden desde la primera vela cargada: en 1m, a las 21 h de tenerla abierta son mas de 1.500 velas."""

from __future__ import annotations

from datetime import timedelta

import pytest

import app.orderflow_lectura as lec
from tests.pag1_comun import mundo, pagina, t  # noqa: F401

LATE = """
let ahora = Date.parse('2026-12-24T10:00:00Z');
const env = { CINTA: { pide: 1, filas: [], hasta: null, fallo: null, latido: 7, vista: { activo: 'BTC', familia: 'perp' }, pidiendo: false, aplicadas: [] },
  CINTA_FILAS: 200, CINTA_FILTRO: { BTC: '200000' }, RUTA_ORDENES: 'ordenes', document: { hidden: false }, pintaCinta() {} };
const ordenes = (q) => { const b = ahora - 8000; const a = q.desde ? Date.parse(q.desde) : b - 3600000;   // la regla de app/orderflow_lectura.py ordenes()
  return b - a > 3600000 ? { ok: false, http: 422 } : { ok: true, datos: { desde: F.isoZ(a), hasta: F.isoZ(b), ordenes: [] } }; };
const pedidos = [];
env.pedir = (r, q) => { pedidos.push(q.desde); return { then: (f) => f(ordenes(q)) }; };
// lateCinta sin su `await` (la respuesta falsa es inmediata), para que el guion sea sincrono: el resto, tal cual
const src = Ayuda.lee('flujo/flujo-cinta.js').replace('async function lateCinta', 'function lateCinta')
  .replace('const sobre = await pedir(RUTA_ORDENES, { symbol: e.activo', 'let sobre; pedir(RUTA_ORDENES, { symbol: e.activo')
  .replace('desde: CINTA.hasta, limit: CINTA_FILAS });', 'desde: CINTA.hasta, limit: CINTA_FILAS }).then((x) => { sobre = x; });');
Ayuda.monta(src, ['filtroCinta', 'aplicaCinta', 'lateCinta'], env);
env.aplicaCinta(ordenes({}));
ahora += D.oculta * 60000;
for (let i = 0; i < 300; i++) { ahora += 2000; env.lateCinta(1); }  // diez minutos de latidos, ya a la vista
return { fallo: env.CINTA.fallo, distintos: new Set(pedidos).size, servido: env.CINTA.hasta.slice(11, 19), son: F.isoZ(ahora).slice(11, 19) };
"""
VENTANA = """
const env = { MODELO: { velas: [] }, CARGA: 1, VISTA: { marco: '1m' }, window: { FLUJO_HITOS: {} }, FLUJO_MARCOS: { '1m': 1 }, isoZ: F.isoZ, w: null, LIENZO: { pide() {} },
  requestAnimationFrame() {}, cargaIndicadores(v, w) { env.w = w; } };
Ayuda.monta(Ayuda.lee('flujo/flujo-app.js'), ['cargaVistaIndicadores'], env);
const w0 = F.ventana({ marco: '1m' }, Date.parse('2026-12-23T10:00:30Z'));
for (let t = Date.parse(w0.desde); t < Date.parse(w0.hasta) + D.horas * 3600000; t += 60000) env.MODELO.velas.push({ ts: F.isoZ(t) }); // late() las va anadiendo y no quita ninguna
env.cargaVistaIndicadores(1);
return env.w;
"""


async def test_control_la_ruta_de_ordenes_rechaza_mas_de_60_min_y_la_de_indicadores_mas_de_1500_velas(mundo, monkeypatch):
    monkeypatch.setattr(lec, "_ahora", lambda: t("2026-12-24T12:00:08"))
    d = await lec.ordenes(mundo.c, symbol="BTC", venues=None, min_usd="200000", desde="2026-12-24T11:00:00Z", hasta=None, limit=200)
    assert d["ordenes"] == []
    with pytest.raises(lec.Peticion, match="60 min como mucho"):
        await lec.ordenes(mundo.c, symbol="BTC", venues=None, min_usd="200000", desde="2026-12-24T10:59:59Z", hasta=None, limit=200)
    with pytest.raises(lec.Peticion, match="pasan el tope de 1500"):
        await lec.indicadores(mundo.c, symbol="BTC", desde="2026-12-23T10:59:00Z", hasta="2026-12-24T12:00:00Z", marco="1m")


def test_control_oculta_50_min_la_cinta_se_pone_al_dia(pagina):
    r = pagina(LATE, oculta=50)
    assert r["fallo"] is None and r["servido"] == "10:59:52" and r["son"] == "11:00:00"


def test_FALLO_oculta_70_min_la_cinta_no_puede_quedarse_muerta(pagina):
    r = pagina(LATE, oculta=70)
    assert r["fallo"] is None, r


async def _paneles(mundo, pagina, horas):
    w = pagina(VENTANA, horas=horas)
    # PAG-1 F14: la ventana entera mientras cabe (1500 velas de 1m, 25 h) y, si no, recortada a eso por detras
    assert t(w["hasta"][:16]) - t(w["desde"][:16]) == min(timedelta(hours=4 + horas), timedelta(minutes=1500))
    return await lec.indicadores(mundo.c, symbol="BTC", desde=w["desde"], hasta=w["hasta"], marco="1m")


async def test_control_a_las_20_h_los_paneles_siguen(mundo, pagina):
    assert (await _paneles(mundo, pagina, 20))["series"]


async def test_FALLO_a_las_22_h_la_ruta_rechaza_lo_que_pide_la_pagina(mundo, pagina):
    assert (await _paneles(mundo, pagina, 22))["series"]
