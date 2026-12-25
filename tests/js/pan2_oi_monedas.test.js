'use strict';
// PAN-2 · el cambio de interés abierto se pinta en monedas y dice de qué bolsa es. Se llaman los pintores de verdad.
// El caso malo: el precio sube un 5 % y se cierra un 1 % de los contratos. En USD sale +4 %; son posiciones que se cierran.

const test = require('node:test');
const assert = require('node:assert/strict');
const { cargarApp, Node } = require('./harness');

const app = cargarApp();
const nodos = new Map();
app.document.getElementById = id => {
  if (!nodos.has(id)) { const n = new Node('div'); n.id = id; nodos.set(id, n); }
  return nodos.get(id);
};
const nodo = id => app.document.getElementById(id);
app.setGappedLine = () => [];
app.__g = { timeScale: () => ({ fitContent() {} }) };
require('node:vm').runInContext("state.charts['daily-chart'] = __g", app);
app.renderGapNote = () => {};
const sesion = (d, oi, px, otros = {}) => ({ session_date: `2026-12-${d}`, symbol: 'BTCUSDT_PERP.A', oi_close: oi, price_close: px,
  oi_chg_usd: 1e9, price_chg_pct: 1, cvd_spot_usd: 1, cvd_fut_usd: 1, cumulative_spot: 1, fr_avg: 0.01, ...otros });

function celdas(rows) {
  app.renderDaily({ streak: 1, rows });
  return nodo('daily-body').children.map(f => f.children[7]).map(c => [c.textContent, c.className, c.title]);
}

test('la tabla diaria: monedas, con su signo, del cierre de la víspera al de la sesión', () => {
  const p = celdas([sesion(20, 100000 * 60000, 60000), sesion(21, 99000 * 63000, 63000), sesion(22, 99500 * 50000, 50000)]);
  assert.deepEqual(p[0].slice(0, 2), ['+500 BTC', 'positive']); // en USD caía un 20 %
  assert.deepEqual(p[1].slice(0, 2), ['-1,000 BTC', 'negative']); // en USD subía un 4 %
  assert.match(p[1][2], /^-1\.00% · del cierre de la sesión anterior/);
  assert.deepEqual(p[2].slice(0, 2), ['sin dato', 'neutral']); // la primera no tiene víspera
});

test('la tabla diaria: sin precio, sin interés abierto o sin la víspera exacta, sin dato y nunca el cambio en USD', () => {
  for (const mala of [{ price_close: null }, { oi_close: null }, { price_close: 0 }, { session_date: '2026-12-19' }]) {
    const p = celdas([sesion(20, 6e9, 60000, mala), sesion(21, 6e9, 60000)]);
    assert.deepEqual(p[0].slice(0, 2), ['sin dato', 'neutral'], JSON.stringify(mala));
  }
  assert.deepEqual(celdas([sesion(20, 6e9, 60000), sesion(21, 6e9, 60000)])[0].slice(0, 2), ['0 BTC', 'neutral']); // un cero medido
});

test('la lectura rápida usa la misma cuenta que la tabla', () => {
  const rows = [sesion(20, 100000 * 60000, 60000), sesion(21, 99000 * 63000, 63000)];
  const read = { available: true, as_of: '2026-12-21', metrics: { oi_chg_usd: 2.37e8 } };
  app.renderQuickRead({ rows, quick_read: read });
  const texto = [...nodos.values()].map(n => n.textContent).join(' ');
  assert.match(texto, /Cambio OI \(monedas\)-1,000 BTC/);
  app.renderQuickRead({ rows: rows.slice(1), quick_read: read });
  assert.match([...nodos.values()].map(n => n.textContent).join(' '), /Cambio OI \(monedas\)sin dato/);
});

test('la cabecera dice Binance en el interés abierto y en el Δ de 3 min', () => {
  app.renderSummary({ oi: 5.79e9, oi_chg_24h_pct: 0.17, price: 60000, delta_3min: -12.2e6 }, {});
  assert.match(nodo('summary').textContent, /Binance · \+0\.17% en monedas \/ 24 h/);
  assert.match(nodo('price-context').textContent, /Δ3m Binance -\$12\.2M/);
  app.renderSummary({ oi: 5.79e9, oi_chg_24h_pct: null }, {});
  assert.match(nodo('summary').textContent, /Binance · cambio sin dato \/ 24 h/);
});
