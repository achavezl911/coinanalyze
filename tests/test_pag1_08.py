# ruff: noqa: F811
"""PAG-1 · 08. /flujo, la cinta: dice «la hora anterior a 11:00Z» y ensena las 200 ultimas ordenes, que pueden ser unos minutos. La ruta avisa
(`truncada: true`) y la pagina no lo lee en ningun sitio."""

from __future__ import annotations

from datetime import timedelta
from decimal import Decimal

import app.orderflow_lectura as lec
from tests.pag1_comun import mundo, pagina, t  # noqa: F401

V = ["binance_usdm", "bybit_linear", "okx_swap", "bitget_usdt"]
# la cinta entera de la pagina: cargaCinta -> aplicaCinta -> pintaCinta, con la respuesta de la ruta
CINTA = """
const nodo = (tag) => ({ tag, hijos: [], dataset: {}, attrs: {}, hidden: false, textContent: '', appendChild(h) { this.hijos.push(h); return h; },
  setAttribute(k, v) { this.attrs[k] = v; } });
const texto = (x) => (x.textContent || '') + x.hijos.map(texto).join(' ');
const nodos = {}; const cuerpo = nodo('tbody');
const env = { CINTA: { pide: 0, filas: [], hasta: null, fallo: null, latido: null, vista: null, pidiendo: false, aplicadas: [] }, CINTA_FILAS: 200, CINTA_VIVO_S: 2,
  CINTA_FILTRO: { BTC: '200000' }, CINTA_VENUE: {}, RUTA_ORDENES: 'ordenes', window: {},
  document: { getElementById: (i) => (nodos[i] = nodos[i] || nodo(i)), querySelector: () => cuerpo, createTextNode: (s) => ({ textContent: s, hijos: [] }) },
  vaciar: (n) => { n.hijos = []; return n; }, el: (tag, c, s) => Object.assign(nodo(tag), { textContent: s === undefined ? '' : String(s) }) };
let pidio = null;
env.pedirFirme = (r, q) => { pidio = q; return { then: (f) => f({ ok: true, datos: D.d }) }; };
Ayuda.monta(Ayuda.lee('flujo/flujo-cinta.js'), ['filtroCinta', 'horaMs', 'precioCinta', 'pintaCinta', 'paraCinta', 'aplicaCinta'], env);
const e = { activo: 'BTC', familia: 'perp', marco: '1m', ind: ['cinta'], hasta: '2026-12-24T11:00:00.000Z', filas: null };
env.CINTA.vista = e;
env.aplicaCinta({ ok: true, datos: D.d });
return { filas: cuerpo.hijos.length, primera: env.CINTA.filas[env.CINTA.filas.length - 1].ts, dice: texto(nodos['cinta-fuente']) + ' | ' + texto(nodos['cinta-estado']) + ' | '
  + cuerpo.hijos.slice(-1).map(texto).join('') };
"""


async def _hora(mundo, pagina, por_minuto):
    """Una hora con `por_minuto` ordenes de 300 k USD por minuto (el filtro de BTC es 200 k: hasta 20 por minuto en un minuto mediano)."""
    a = t("2026-12-24T10:00")
    filas = [(a + timedelta(minutes=m, milliseconds=1000 * k + 1), V[k % 4], Decimal(100000), Decimal(3), Decimal(300000), True, f"{m}-{k}")
             for m in range(60) for k in range(por_minuto)]
    await mundo.c.executemany("INSERT INTO orderflow_cinta VALUES ($1,$2,'BTC',$3,$4,$5,$6,$7)", filas)
    d = await lec.ordenes(mundo.c, symbol="BTC", venues=",".join(V), min_usd="200000", desde=lec.iso(a), hasta=lec.iso(a + timedelta(hours=1)), limit=200)
    return d, pagina(CINTA, d=d)


async def test_control_con_tres_por_minuto_la_hora_cabe_entera(mundo, pagina):
    d, r = await _hora(mundo, pagina, 3)
    assert not d["truncada"] and r["filas"] == 180 and r["primera"][11:16] == "10:00" and "la hora anterior a 11:00Z" in r["dice"]


async def test_FALLO_con_quince_por_minuto_dice_la_hora_y_ensena_un_cuarto(mundo, pagina):
    d, r = await _hora(mundo, pagina, 15)
    assert d["truncada"] and r["filas"] == 200 and r["primera"][11:16] == "10:46"
    assert "la hora anterior a 11:00Z" not in r["dice"] or any(x in r["dice"] for x in ("últimas", "no caben", "trunca", "tope", "desde las")), r
