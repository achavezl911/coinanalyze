'use strict';
// PAG-1 (auditoria): /libro con el reloj del ordenador movido a mano, y dos guardas sin prueba (una respuesta del footprint
// que llega tarde y la ventana de 3 dias). Reloj virtual: `real` es la hora del servidor; ahora() lleva ademas el salto.
const test = require('node:test');
const assert = require('node:assert');
const { lee, monta } = require('./pag1-ayuda.js');
const F = require('../../static/flujo/flujo-calculo.js');
Object.assign(global, F, require('../../static/flujo/flujo-liq.js'));
const C = require('../../static/libro/libro-calculo.js');
Object.assign(global, C);

const APP = lee('libro/libro-app.js');
const T = (x) => Date.parse('2026-12-24T' + x + 'Z');
const VENUES = ['binance_usdm', 'okx_swap'];
const LADO = { compras: { desde: '100000', cantidades: ['1'] }, ventas: { desde: '100000', cantidades: ['2'] } };

/* Una hora de /libro en vivo; a los 10 min el reloj del ordenador salta `salto` ms. -> peticiones por minuto y columnas. */
async function hora(salto) {
  let real = T('10:00:03');
  let off = 0;
  const [t0, cola, pet] = [real, [], []];
  const fotos = (q) => {
    const out = [];
    for (let t = Math.ceil(Date.parse(q.desde) / (q.cada * 1000)) * q.cada * 1000; t < Date.parse(q.hasta); t += q.cada * 1000) {
      if (Math.floor(t / 60000) * 60000 + 62000 > real) continue; // la base no lo ha escrito
      VENUES.forEach((venue) => out.push(Object.assign({ venue, ts: F.isoZ(t), compra: '100000', venta: '100001' }, LADO)));
    }
    return { as_of: F.isoZ(real), paso: '10', fotos: out };
  };
  const env = { window: { LIBRO_HITOS: {} }, HONDA_EN_VIVO: false, CARGA: 1, VISTA: { activo: 'BTC', familia: 'perp', ventana: '1h' }, VIVO: {},
    LIBRO_ESCRITO_S: C.LIBRO_ESCRITO_S, EL_MAPA: { actualiza() {} }, RUTA_FOTOS: 'fotos', apuntar() {}, ahora: () => real + off,
    estadoVenue: () => ({ estado: 'vivo' }), setTimeout: (f, d) => cola.push([real + Math.max(0, d), f]),
    pedir: async (r, q) => { pet.push(Math.floor((real - t0) / 60000)); return { ok: true, datos: fotos(q) }; } };
  const w = C.ventanaLibro(Object.assign({ paso: '10' }, env.VISTA), real);
  env.MODELO = { activo: 'BTC', venues: VENUES, N: 2, paso: '10', cada: w.cada,
                 columnas: C.columnasDeFotos(fotos(w), VENUES, w.columnas, real) };
  env.VIVO.libros = Object.fromEntries(VENUES.map((v) => [v, { m: Object.assign({ venue: v, compra: '100000', venta: '100001' }, LADO) }]));
  monta(APP, ['programaColumna', 'recuperaPendientes'], env);
  env.programaColumna();
  env.recuperaPendientes(1);
  while (real < t0 + 3600000) {
    if (!off && real >= t0 + 600000) off = salto;
    cola.sort((a, b) => a[0] - b[0]);
    const [t, f] = cola.shift();
    real = Math.max(real, t);
    await f();
  }
  const max = Math.max(...pet.map((m) => pet.filter((x) => x === m).length));
  return { n: pet.length, max, estados: new Set(env.MODELO.columnas.map((c) => c.estado)) };
}

test('el reloj adelantado 30 min a mano: lo que la base aun no ha escrito se pide cada vez mas despacio, no cada segundo', async () => {
  const r = await hora(1800000);
  assert.ok(r.max <= 3 && r.n <= 20, r.n + ' peticiones en una hora, ' + r.max + ' en un minuto');
  assert.deepStrictEqual([...r.estados], ['foto']); // y al alcanzarlo la hora de verdad, estan todas
});

test('control: con el reloj en hora o atrasado, una sola peticion', async () => {
  for (const salto of [0, 5000, -1800000]) assert.strictEqual((await hora(salto)).n, 1, String(salto));
});

test('el footprint de un minuto que llega despues del siguiente no pisa lo nuevo', async () => {
  const sueltas = [];
  const vela = (x) => ({ ts: F.isoZ(T(x)), compra: '1', venta: '1', cierre: '100000', niveles: [] });
  const env = { window: { LIBRO_HITOS: { recibidos: { huella: 0 } } }, CARGA: 1, RUTA_HUELLA: 'h', apuntar() {}, EL_MAPA: { actualiza() {} },
    MODELO: { activo: 'BTC', venues: VENUES, paso: '10', columnas: [{ ts: T('09:00:00') }], huellaUltimo: T('10:00:00'),
              huella: { desde: F.isoZ(T('09:00:00')), hasta: F.isoZ(T('10:01:00')), velas: [] } },
    pedir: () => new Promise((ok) => sueltas.push(ok)) };
  monta(APP, ['lateHuella'], env);
  const [a, b] = [env.lateHuella(1, T('10:01:00')), env.lateHuella(1, T('10:02:00'))];
  sueltas[1]({ ok: true, datos: { as_of: F.isoZ(T('10:02:10')), velas: [vela('10:01:00'), vela('10:02:00')] } });
  await b;
  sueltas[0]({ ok: true, datos: { as_of: F.isoZ(T('10:01:10')), velas: [vela('10:01:00')] } });
  await a;
  assert.deepStrictEqual([env.MODELO.huella.velas.map((v) => v.ts.slice(11, 16)), env.MODELO.huellaUltimo],
                         [['10:01', '10:02'], T('10:02:00')]);
});

test('la ventana de 3 dias pide el footprint sin pasar de las 1500 velas de la ruta', async () => {
  const pet = [];
  const para = new Error('basta');
  const env = { window: { LIBRO_HITOS: {} }, CARGA: 0, VISTA: { activo: 'BTC', familia: 'perp', ventana: '3d', paso: '10' }, ahora: () => T('10:00:03'),
    HUELLA_TOPE: 1500, RUTA_HUELLA: 'h', RUTA_FOTOS: 'f', RUTA_HONDA: 'o', MODELO: null, FALLO: null,
    HONDA_RANCIA_S: 75, paraVivo() {}, pintaSelectores() {}, pintaEstado() {}, venuesVista: () => VENUES, pedir: (r, q) => { pet.push([r, q]); return Promise.reject(para); } };
  monta(APP, ['carga'], env);
  await env.carga().catch((e) => assert.strictEqual(e, para));
  const q = pet.find((x) => x[0] === 'h')[1];
  assert.strictEqual((Date.parse(q.hasta) - Date.parse(q.desde)) / 60000, 1500);
});
