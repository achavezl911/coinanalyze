'use strict';
// PAG-1 · 05. Terminal, «Mapa de calor · ejecuciones grandes»: con ETH (paso 0,1) y SOL (paso 0,01) las cuentas en coma flotante de terminal-capa.js
// ponen ordenes en la fila de abajo y, con el raton encima de una celda PINTADA, la etiqueta dice «sin órdenes grandes en este nivel».
// PAN3-N4 curo esto mismo en terminal-libro.js; su vecina terminal-capa.js se quedo con la cuenta vieja.
const test = require('node:test');
const assert = require('node:assert');
const { lee, monta } = require('./pag1-ayuda.js');
const SRC = lee('terminal/terminal-capa.js');

// una vela por nivel, con la forma de GET /api/orderflow/grandes-capa: `cuantos` niveles seguidos desde `desde`, una compra de 200 k en cada uno
function respuesta(paso, dec, desde, cuantos) {
  const cero = { n: 0, usd: '0', muy_grande: { n: 0, usd: '0' } };
  return { paso, velas: Array.from({ length: cuantos }, (_, i) => ({ ts: new Date(Date.UTC(2026, 11, 24, 10, i)).toISOString(), estado: 'HECHO',
    niveles: [{ nivel: ((desde + i) / 10 ** dec).toFixed(dec), compra: { n: 1, usd: '200000', muy_grande: { n: 0, usd: '0' } }, venta: cero }] })) };
}

function mapa(d, f) {
  const caja = { hidden: true, innerHTML: '', style: {} };
  const ctx = new Proxy({}, { get: () => () => {}, set: () => true });
  const cv = { style: {}, parentElement: { clientWidth: 1000 }, getContext: () => ctx, getBoundingClientRect: () => ({ left: 0, top: 0, width: 1000 }) };
  const num = (v, dd = 2) => v.toLocaleString('en-US', { maximumFractionDigits: dd, minimumFractionDigits: dd });
  const env = { E: {}, window: { devicePixelRatio: 1 }, n: (x) => (x == null || x === '' ? NaN : Number(x)), num, short: (v) => String(v), hhmm: () => '',
    fecha: () => '', el: (id) => (id === 'capa-cv' ? cv : caja), AGRUPA: [1, 2, 5, 10, 25, 50, 100], RAMPA: [[0, 0, 0], [1, 1, 1], [2, 2, 2], [3, 3, 3]] };
  monta(SRC, ['matriz', 'color', 'dibujar', 'tip'], env);
  const M = env.dibujar(cv, d, f);
  const { L, T, pw, ph } = env.E.geo;
  const filas = Math.round((M.hi - M.lo) / M.blk) + 1;
  let calla = 0;
  M.cel.forEach((c) => { // el raton, en el centro de la celda tal como la pinta dibujar()
    env.tip({ clientX: L + (c.i + 0.5) * (pw / M.velas.length), clientY: T + ((M.hi - c.nv) / M.blk + 0.5) * (ph / filas) });
    if (/sin órdenes grandes/.test(caja.innerHTML)) calla += 1;
  });
  // el nivel que la pagina da a cada orden, contra la cuenta entera
  let mal = 0;
  const paso = Number(d.paso);
  const por = env.AGRUPA[f];
  d.velas.forEach((v, i) => {
    const k = Math.round(Number(v.niveles[0].nivel) / paso);
    const c = [...M.cel.values()].find((x) => x.i === i);
    if (Math.round(c.nv / paso) !== Math.floor(k / por) * por) mal += 1;
  });
  return { celdas: M.cel.size, calla, mal };
}

test('control: BTC (paso 1): cada celda pintada dice lo suyo y cada orden cae en su fila', () => {
  assert.deepStrictEqual(mapa(respuesta('1', 0, 99000, 120), 0), { celdas: 120, calla: 0, mal: 0 });
  assert.deepStrictEqual(mapa(respuesta('1', 0, 99000, 120), 2), { celdas: 120, calla: 0, mal: 0 });
});

test('FALLO: SOL (paso 0.01), 120 niveles desde 190.00: ninguna celda pintada puede decir «sin órdenes grandes»', () => {
  const r = [0, 1, 2].map((f) => mapa(respuesta('0.01', 2, 19000, 120), f));
  assert.deepStrictEqual(r.map((x) => x.calla), [0, 0, 0], JSON.stringify(r));
});

test('FALLO: SOL, cada orden en la fila de su precio', () => {
  const r = [0, 1, 2].map((f) => mapa(respuesta('0.01', 2, 19000, 120), f));
  assert.deepStrictEqual(r.map((x) => x.mal), [0, 0, 0], JSON.stringify(r));
});

test('FALLO: ETH (paso 0.1), 120 niveles desde 3400.0', () => {
  const r = [0, 1, 2].map((f) => mapa(respuesta('0.1', 1, 34000, 120), f));
  assert.deepStrictEqual(r.map((x) => [x.calla, x.mal]), [[0, 0], [0, 0], [0, 0]], JSON.stringify(r));
});
