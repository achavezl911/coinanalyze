'use strict';
// MOT-1 · la tarjeta «Volatilidad» distingue el cero medido de lo que no se puede medir, y de esto dice por que. Las
// cifras y los motivos salen de la respuesta.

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
const VO = {
  symbol: 'BTCUSDT_PERP.A',
  atr: { '1h': { atr: 0, atr_pct: 0 }, '1d': { atr: null, atr_pct: null } },
  realized_vol_annualized_pct: { '1h': 0, '24h': null },
  daily_range_percentile_1y: null, compression_score: null, range_expansion: null,
  null_reasons: { 'atr.1d': 'faltan barras', 'realized_vol.24h': '29 de 1440', compression: 'faltan horas' }, note: 'n',
};

function filas(vo) {
  app.__vo = vo;
  vm.runInContext('state.sobre = { volatility: __vo }; renderVolatilidad();', app);
  return Object.fromEntries(app.document.getElementById('volatilidad-body').children.map(f => [f.children[0].textContent, f.children[1].textContent]));
}

test('un cero medido se pinta como cifra', () => {
  const f = filas(VO);
  assert.equal(f['ATR · 1h'], `${app.number(0, 2)} · ${app.number(0, 3)}% del cierre`);
  assert.equal(f['Vol. realizada anualizada · 1h'], `${app.number(0, 1)}%`);
});

test('lo que falta dice por que y una expansion que no se sabe no es un no', () => {
  const f = filas(VO);
  assert.equal(f['ATR · 1d'], 'sin dato: faltan barras');
  assert.equal(f['Vol. realizada anualizada · 24h'], 'sin dato: 29 de 1440');
  assert.equal(f['Compresión ATR(5)/ATR(20) 1h'], 'sin dato: faltan horas');
  assert.equal(f['Expansión de rango'], 'sin dato: faltan horas');
  assert.equal(f['Percentil de rango diario · 1 año'], 'nulo'); // sin motivo del backend, lo de siempre
});

test('una respuesta anterior, sin motivos, se pinta como siempre', () => {
  const vieja = { ...VO };
  delete vieja.null_reasons;
  const f = filas(vieja);
  assert.equal(f['ATR · 1d'], 'nulo');
  assert.equal(f['Compresión ATR(5)/ATR(20) 1h'], 'nulo');
});
