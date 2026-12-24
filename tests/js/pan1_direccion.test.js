'use strict';
// PAN-1 · lo que las paginas dicen de salida, de pivotes, de barreras, del libro y de la confianza tiene que ser verdad
// tambien cuando la tarjeta es SHORT, cuando el nivel ya se cruzo y cuando el dato no llega.

const test = require('node:test');
const assert = require('node:assert/strict');
const { cargarApp, Node } = require('./harness');
const mesa = require('./harness-mesa');
const CVD = require('./fixtures/l35m_cvd_swing.json');

const app = cargarApp();
const nodos = new Map();
app.document.getElementById = id => {
  if (!nodos.has(id)) { const n = new Node('div'); n.id = id; nodos.set(id, n); }
  return nodos.get(id);
};
const en = id => app.document.getElementById(id);

// ------------------------------------------------------------------------------------------------ 2 · el panel de la Mesa
test('mesa · un nivel que el cierre ya cruzo dice «ya rota»; el que falta, N/D', () => {
  const m = mesa.cargaMesa().ctx;
  const horizons = {
    '9d': { state: 'HH_HL', bos_level: 87385.1, choch_level: 74909.4, invalidation_level: null },
    '3d': { state: 'mixed', bos_level: 3, choch_level: 2, invalidation_level: null },
    '1d': { state: 'LH_LL', bos_level: 1, choch_level: 5, invalidation_level: 5 },
    '8h': { state: null, bos_level: null, choch_level: null, invalidation_level: null },
  };
  const panel = m.panelEstructura({ ok: true, datos: { horizons } });
  const todos = n => [n, ...n.children.flatMap(todos)];
  const filas = todos(panel).filter(n => String(n.tagName).toUpperCase() === 'TR').slice(1).map(tr => tr.children.map(c => c.textContent));
  const inval = Object.fromEntries(filas.map(f => [f[0], f[4]]));
  assert.deepEqual([inval['9d'], inval['3d'], inval['8h']], ['ya rota', 'N/D', 'N/D']);
  assert.match(inval['1d'], /^5/);
});
