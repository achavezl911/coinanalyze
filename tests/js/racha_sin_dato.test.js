'use strict';
// LR7-R · /api/daily sin CVD spot en la ultima sesion, o sin respuesta: la racha no se sabe. 0 es una sesion plana medida.

const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { cargarApp, Node } = require('./harness');

const app = cargarApp();
const nodos = new Map();
app.document.getElementById = id => {
  if (!nodos.has(id)) { const n = new Node('div'); n.id = id; nodos.set(id, n); }
  return nodos.get(id);
};

const pie = streak => {
  app.renderDaily({ rows: [], streak });
  return app.document.getElementById('daily-context').textContent;
};

test('la racha null dice sin dato, y no 0 ni null', () => {
  assert.equal(pie(null), 'Racha spot sin dato · 0 registros');
  assert.equal(pie(undefined), 'Racha spot sin dato · 0 registros');
});

test('la racha medida se pinta como siempre, tambien el 0', () => {
  assert.equal(pie(0), 'Racha spot 0 sesiones · 0 registros');
  assert.equal(pie(3), 'Racha spot +3 sesiones · 0 registros');
  assert.equal(pie(-2), 'Racha spot -2 sesiones · 0 registros');
});

test('si la peticion de /api/daily falla, el respaldo no es racha 0', () => {
  const fuente = fs.readFileSync(path.join(__dirname, '../../static/js/07-decision-y-ciclos.js'), 'utf8');
  const respaldos = [...fuente.matchAll(/maybe\(`\/api\/daily\?[^`]*`, (\{[^}]*\})\)/g)].map(m => m[1]);
  assert.deepEqual(respaldos, ['{ rows: [] }', '{ rows: [], streak: null }', '{ rows: [], streak: null }']);
});
