'use strict';
// PAG-1 · 06. /libro: si la carga cruza un borde de la rejilla (cada 10 s en la vista por omision), el instante que queda entre lo pedido y el
// primer latido entra como HUECO y no se vuelve a pedir: «ningún venue de la familia tenía libro válido», con su foto en la base.
const test = require('node:test');
const assert = require('node:assert');
const { lee, monta } = require('./pag1-ayuda.js');
Object.assign(global, require('../../static/flujo/flujo-calculo.js'));
const C = require('../../static/libro/libro-calculo.js');
Object.assign(global, C);
const Mp = require('../../static/libro/libro-mapa.js');
const APP = lee('libro/libro-app.js');
const T = (h) => Date.parse('2026-12-24T' + h + 'Z');
const VENUES = C.libroVenues('perp');

// la respuesta de /api/libro/fotos: los nueve venues tienen foto en CADA instante escrito (minutos cerrados hace mas de 2 s)
function fotos(q, ahora) {
  const out = [];
  const c = q.cada * 1000;
  for (let t = Math.ceil(Date.parse(q.desde) / c) * c; t < Date.parse(q.hasta); t += c) {
    if (Math.floor(t / 60000) * 60000 + 62000 > ahora) continue;
    q.venues.split(',').forEach((venue) => out.push({ venue, ts: isoZ(t), compra: '100000', venta: '100001',
      compras: { desde: '100000', cantidades: ['1'] }, ventas: { desde: '100000', cantidades: ['2'] } }));
  }
  return { as_of: isoZ(ahora), fotos: out };
}

/* Abre /libro a las `abre`; la historia contesta `ms` despues; corre los relojes hasta tres minutos mas tarde. */
async function pagina(abre, ms) {
  let reloj = T(abre);
  const cola = [];
  const env = { window: { LIBRO_HITOS: {} }, HONDA_EN_VIVO: false, CARGA: 1, VISTA: { activo: 'BTC', familia: 'perp', ventana: '1h' }, MODELO: null, VIVO: {},
    LIBRO_ESCRITO_S: C.LIBRO_ESCRITO_S, EL_MAPA: { actualiza() {} }, RUTA_FOTOS: 'fotos', apuntar() {}, ahora: () => reloj,
    estadoVenue: () => ({ estado: 'vivo' }), setTimeout: (f, d) => cola.push([reloj + d, f]),
    pedir: async (r, q) => ({ ok: true, datos: fotos(q, reloj) }) };
  const w = C.ventanaLibro(Object.assign({ paso: '10' }, env.VISTA), reloj);
  reloj += ms;
  const d = fotos({ venues: VENUES.join(','), desde: w.desde, hasta: w.hasta, cada: w.cada }, reloj);
  env.MODELO = { activo: 'BTC', venues: VENUES, N: VENUES.length, paso: '10', cada: w.cada, columnas: C.columnasDeFotos(d, VENUES, w.columnas, reloj) };
  env.VIVO.libros = Object.fromEntries(VENUES.map((v) => [v, { m: { venue: v, compra: '100000', venta: '100001',
    compras: { desde: '100000', cantidades: ['1'] }, ventas: { desde: '100000', cantidades: ['2'] } } }]));
  monta(APP, ['programaColumna', 'recuperaPendientes'], env);
  env.programaColumna();
  env.recuperaPendientes(1);
  const fin = reloj + 180000;
  for (;;) {
    cola.sort((a, b) => a[0] - b[0]);
    if (!cola.length || cola[0][0] > fin) break;
    const [t, f] = cola.shift();
    reloj = Math.max(reloj, t);
    await f();
  }
  // lo que daria una recarga: los mismos instantes, de la base
  const inst = env.MODELO.columnas.map((c) => c.ts);
  const r = fotos({ venues: VENUES.join(','), desde: isoZ(inst[0]), hasta: isoZ(inst[inst.length - 1] + 1), cada: w.cada }, reloj + 70000);
  const recarga = C.columnasDeFotos(r, VENUES, inst, reloj + 70000);
  const m = env.MODELO;
  const huecos = m.columnas.map((c, j) => [c, j]).filter(([c]) => c.estado === 'hueco').map(([c, j]) => ({ ts: isoZ(c.ts).slice(11, 19),
    recarga: recarga[j].estado, ficha: Mp.fichaDe(m, j, 10000, null).lineas[1][1] }));
  return { cada: w.cada, huecos };
}

test('control: la historia contesta en 1,5 s sin cruzar el borde: ningun hueco', async () => {
  const p = await pagina('10:00:01', 1500);
  assert.deepStrictEqual(p, { cada: 10, huecos: [] });
});

test('FALLO: la misma respuesta de 1,5 s, pedida 1 s antes del borde, no puede dejar un HUECO de un instante que esta en la base', async () => {
  const p = await pagina('10:00:09', 1500);
  assert.deepStrictEqual(p.huecos, [], JSON.stringify(p));
});
