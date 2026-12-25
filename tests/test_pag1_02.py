# ruff: noqa: F811
"""PAG-1 · 02. /libro: un minuto que NADIE escucho (sin fila de cobertura en ningun venue) sale en la ficha como «footprint 1m: compra 0 ·
venta 0», con la barra del volumen a cero. La ruta lo sirve con minutos_con_fila = 0 y /flujo lo llama HUECO; /libro no lo mira."""

from __future__ import annotations

import app.orderflow_lectura as lec
from tests.pag1_comun import MIN, RAIZ, mundo, pagina, t  # noqa: F401

VENUES = ["binance_usdm", "bybit_linear"]
# la ficha y lo negociado, con las funciones de static/libro/libro-mapa.js y la respuesta entera de la ruta
FICHA = """
const m = { paso: '10', unidad: 'base', N: 2, cada: 10, columnas: [], huella: { velas: D.d.velas } };
['10:00:10', '10:01:10', '10:02:10'].forEach((h) => m.columnas.push({ ts: Date.parse('2026-12-24T' + h + 'Z'), estado: 'foto', origen: 'bd',
  suma: sumaFamilia([libroDe('binance_usdm', '100000', '100010', { desde: '99990', cantidades: ['1', '2'] }, { desde: '100010', cantidades: ['3'] }, '10')], 2), libros: [] }));
const src = Ayuda.lee('libro/libro-mapa.js');
const e = Ayuda.monta(src, ['negociado'], { L: {}, isoZ: F.isoZ });
const Mp = require('%s/static/libro/libro-mapa.js');
return m.columnas.map((c, j) => { const a = Math.floor(c.ts / 60000) * 60000; const n = e.negociado(m, a, a + 60000);
  const f = Mp.fichaDe(m, j, 10000, n);
  return { huella: f.lineas.filter((x) => x[0] === 'huella')[0][1], barra: n.velas[0].slice(1, 3),
           flujo: F.estadoVela(D.d.velas[j], Date.parse('2026-12-24T12:00:00Z'), '1m').estado }; });
"""


async def _lee(mundo, pagina, vacia_oida: bool):
    a = t("2026-12-24T10:00")
    for v in VENUES:
        await mundo.minuto(a, v, compra=1.5, venta=0.5)
        if vacia_oida:  # escuchado entero y sin una operacion: ese cero si es un dato
            await mundo.minuto(a + MIN, v)
        await mundo.minuto(a + 2 * MIN, v, compra=0.7)
    d = await lec.footprint(mundo.c, symbol="BTC", desde=lec.iso(a), hasta=lec.iso(a + 3 * MIN), marco="1m", paso="10",
                            venues=",".join(VENUES), unidad="base")
    return d, pagina(FICHA % RAIZ, d=d)


async def test_control_el_minuto_oido_y_vacio_dice_cero_y_los_otros_su_volumen(mundo, pagina):
    _, r = await _lee(mundo, pagina, True)
    assert [x["flujo"] for x in r] == ["completa", "vacia", "completa"]
    assert r[0]["huella"].startswith("footprint 1m 10:00Z: compra 3") and r[1]["huella"] == "footprint 1m 10:01Z: compra 0 · venta 0"


async def test_control_la_ruta_y_flujo_dicen_que_ese_minuto_es_un_hueco(mundo, pagina):
    d, r = await _lee(mundo, pagina, False)
    assert d["velas"][1]["cobertura"]["minutos_con_fila"] == 0 and r[1]["flujo"] == "hueco"


async def test_FALLO_el_minuto_que_nadie_escucho_no_puede_decir_cero(mundo, pagina):
    _, r = await _lee(mundo, pagina, False)
    assert "compra 0 · venta 0" not in r[1]["huella"], r[1]
