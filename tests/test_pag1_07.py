# ruff: noqa: F811
"""PAG-1 · 07. /libro: si en el minuto en curso el venue de referencia aun no opero, la ruta da `cierre: null` y el mapa lo lee como PRECIO 0:
el encuadre (recentrado «al último precio», el de por omision) salta al fondo del libro y la linea del ultimo precio se va de la pantalla."""

from __future__ import annotations

from datetime import timedelta
from decimal import Decimal

import app.orderflow_lectura as lec
from tests.pag1_comun import MIN, RAIZ, mundo, pagina, t  # noqa: F401

V = "deribit_perp"
# el libro de SOL de 180.00 a 200.00 al paso 0.05 (400 niveles), 120 filas en pantalla, mejor compra 190.00; dos cuadros seguidos
VISTA = """
const Mp = require('%s/static/libro/libro-mapa.js');
const P = 0.05, k = (p) => Math.floor(p / P + 1e-9);
const L = { V: { modo: 'auto', recentra: 'ultimo', filas: null, ancla: null, c: null, visto: null, ya: false } };
const e = Ayuda.monta(Ayuda.lee('libro/libro-mapa.js'), ['referencia'], { L, isoZ: F.isoZ });
const cuadro = (d) => { const m = { paso: '0.05', cada: 10, columnas: [{ ts: Date.parse(D.ahora) - 3000, suma: null }], huella: { velas: d.velas } };
  const ref = e.referencia(m, 0, 0, k(190));
  const datos = [k(180), k(200)];
  const b = Mp.encuadreDe(L.V, datos, datos, 120, k(190), ref);
  return { ref: ref === null ? null : ref * P, de: +(b[0] * P).toFixed(2), a: +(b[1] * P).toFixed(2) }; };
return [cuadro(D.antes), cuadro(D.d)];
"""


async def _corre(mundo, pagina, ultima_op):
    a, ahora = t("2026-12-24T10:03"), t("2026-12-24T10:05:10")
    await mundo.c.execute("INSERT INTO orderflow_cinta VALUES ($1,$2,'SOL',190.5,1,190.5,true,'0')", t("2026-12-24T09:00"), V)
    for i, s in enumerate([60, 100, 119, ultima_op]):  # segundos desde las 10:03; la vela de las 10:05 empieza en el 120
        if s is not None:
            await mundo.c.execute("INSERT INTO orderflow_cinta VALUES ($1,$2,'SOL',$3,1,$3,true,$4)", a + timedelta(seconds=s), V, Decimal("190.02"), str(i + 1))
    q = dict(symbol="SOL", desde=lec.iso(a), marco="1m", paso="0.05", venues=V, unidad="base")
    antes = await lec.footprint(mundo.c, hasta=lec.iso(a + 2 * MIN), **q)
    d = await lec.footprint(mundo.c, hasta=lec.iso(a + 3 * MIN), **q)
    return d["velas"][-1]["cierre"], pagina(VISTA % RAIZ, antes=antes, d=d, ahora=lec.iso(ahora))


async def test_control_con_una_operacion_en_el_minuto_en_curso_el_encuadre_no_se_mueve(mundo, pagina):
    cierre, (uno, dos) = await _corre(mundo, pagina, 121)
    assert cierre == "190.02" and uno == dos and uno["de"] < 190.02 < uno["a"]


async def test_FALLO_un_minuto_que_aun_no_tiene_operaciones_no_es_precio_cero(mundo, pagina):
    cierre, (uno, dos) = await _corre(mundo, pagina, None)
    assert cierre is None and uno["de"] < 190.02 < uno["a"]
    assert dos["de"] < 190.02 < dos["a"], dos
