'use strict';
// LR3 · la tarjeta «liquidaciones» no pinta como cero lo que no se escucho, y la lista de veredictos dice con que
// regla se dio cada uno. Las cifras y el motivo salen de la respuesta; aqui no se calcula ninguno.

const test = require('node:test');
const assert = require('node:assert/strict');
const vm = require('node:vm');
const { cargarApp, Node } = require('./harness');

const app = cargarApp();
const nodos = new Map();
app.document.getElementById = id => {
  if (!nodos.has(id)) { const n = new Node('div'); n.id = id; nodos.set(id, n); }
  return nodos.get(id);
};
const nodo = id => app.document.getElementById(id);
const dinero = v => app.money(v, 2);

const MOTIVO = 'sin dato: el canal de liquidaciones no se escucho 8 min (binance y bybit)';
const ESCUCHADA = { window: '5m', available: true, reason: null, long_liq: 3000, short_liq: 0, total: 3000, events: 2, baseline_5m: 1000 };
const SORDA = { window: '5m', available: false, reason: MOTIVO, long_liq: null, short_liq: null, total: null, events: null, baseline_5m: null };

function rafaga(lb) {
  app.__lb = lb;
  vm.runInContext('state.sobre = { liq_burst: __lb }; renderLiqBurst();', app);
  const filas = Object.fromEntries(nodo('liq-burst-body').children.map(f => [f.children[0].textContent, f.children[1].textContent]));
  return { filas, sub: nodo('liq-burst-sub').textContent };
}

test('escuchada · las cifras de siempre, y el cero medido es un cero', () => {
  const p = rafaga(ESCUCHADA);
  assert.equal(p.sub, 'ventana 5m');
  assert.equal(p.filas['Cortos liquidados'], dinero(0));
  assert.equal(p.filas.Total, dinero(3000));
  assert.match(p.filas['Ráfaga vs mediana'], /^3(\D0+)?× la mediana$/);
});

test('sin escuchar · ninguna cifra, y el motivo que manda el backend', () => {
  const p = rafaga(SORDA);
  assert.equal(p.sub, `ventana 5m · ${MOTIVO}`);
  for (const f of ['Largos liquidados', 'Cortos liquidados', 'Total', 'Eventos', 'Mediana por 5 min en 3 h']) assert.equal(p.filas[f], 'sin dato', f);
  assert.equal(p.filas['Ráfaga vs mediana'], 'no calculable');
});

test('escuchada en parte · lo oido va como minimo y el total sigue sin dato', () => {
  const p = rafaga({ ...SORDA, long_liq: 2500, events: 1, baseline_5m: 1000 });
  assert.equal(p.filas['Largos liquidados'], `al menos ${dinero(2500)}`);
  assert.equal(p.filas.Eventos, 'al menos 1');
  assert.deepEqual([p.filas['Cortos liquidados'], p.filas.Total], ['sin dato', 'sin dato']);
  assert.equal(p.filas['Mediana por 5 min en 3 h'], dinero(1000), 'la mediana es una medida, no un minimo');
  assert.equal(rafaga(ESCUCHADA).sub, 'ventana 5m', 'no queda rastro del motivo anterior');
});

test('una respuesta sin `available` se pinta como hasta ahora', () => {
  const vieja = { ...ESCUCHADA };
  delete vieja.available; delete vieja.reason;
  assert.deepEqual(rafaga(vieja), rafaga(ESCUCHADA));
  assert.equal(rafaga({ ...vieja, total: null }).filas.Total, 'nulo');
});

const veredicto = (session_date, logic_version) => ({ session_date, logic_version, swing_bias: 'LONG', swing_score: 40, fwd_return_7s_pct: null, fwd_return_14s_pct: null });
const sesiones = rows => {
  app.renderReplay({ rows });
  return nodo('replay-body').children.map(tr => tr.children[0].textContent);
};

test('la lista de veredictos dice la regla de cada fila, y sale de esa fila', () => {
  assert.deepEqual(
    sesiones([veredicto('2026-12-22', 'daily-verdict-v5'), veredicto('2026-12-21', 'daily-verdict-v4'), veredicto('2026-12-20', 'daily-verdict-v4')]),
    ['2026-12-22 · regla v5', '2026-12-21 · regla v4', '2026-12-20 · regla v4']);
  // la misma sesion con las dos reglas, en el orden que llegue; y una regla que aun no existe
  assert.deepEqual(
    sesiones([veredicto('2026-12-21', 'daily-verdict-v4'), veredicto('2026-12-21', 'daily-verdict-v5'), veredicto('2027-03-01', 'daily-verdict-v12')]),
    ['2026-12-21 · regla v4', '2026-12-21 · regla v5', '2027-03-01 · regla v12']);
  assert.deepEqual(sesiones([veredicto('2026-12-21', null), veredicto('2026-12-20', 'otra-regla')]),
    ['2026-12-21 · regla no declarada', '2026-12-20 · regla otra-regla']);
  assert.deepEqual(sesiones([]), []);
});
