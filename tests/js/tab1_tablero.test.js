'use strict';
// TAB-1 · el tablero dice lo que se midio: de cuando a cuando va el esfuerzo, que ventana de liquidaciones no se escucho y de que hora es el funding.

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

const VIVO = {
  window_start: '2026-09-02T15:42:00+00:00', window_end: '2026-09-02T15:57:00+00:00', reason: null, volume_15m_usd: 1500000,
  volume_multiple_15m: 1.02, delta_ratio_15m: 0.2, breakout_up_score: 50, breakdown_score: 40, absorption_15m: 'ninguna',
};
function esfuerzo(vivo) {
  app.renderBarriers({
    available: true, decision: 'ESPERAR', live_pressure: { ...VIVO, ...vivo }, long_case: {}, short_case: {}, resistances: [], supports: [],
    method: {}, warning: 'x', current_price: 100,
  });
  return nodo('barrier-map').children[1].children[1].textContent;
}

test('el esfuerzo dice su tramo y sin cifra dice el motivo', () => {
  assert.match(esfuerzo({}), /^Esfuerzo 15m normal de 15:42 a 15:57 UTC: .*1[.,]02x normal\)/);
  const reason = 'sin dato: de los 15 minutos de 15:42 a 15:57 UTC falta 1 minuto';
  const t = esfuerzo({ reason, volume_15m_usd: null, volume_multiple_15m: null, absorption_15m: null });
  assert.ok(t.startsWith(`Esfuerzo 15m ${reason}. `), t);
  assert.ok(t.endsWith('Absorción: sin dato.'), t);
  assert.ok(!/bajo|x normal|null|undefined|NaN/.test(t.split('Presión')[0]), t);
});

test('la fila de liquidaciones distingue la calma de lo que no se escucho', () => {
  const calma = { window: '1h', long_liq: 0, short_liq: 0, events: 0, venues: ['binance', 'bybit'], reason: 'calma: se escucho entera y no hubo ninguna' };
  const sorda = { window: '4h', long_liq: null, short_liq: null, events: null, venues: ['binance'], reason: 'sin dato: no se escucho 3 min (solo bybit)' };
  app.renderLiquidations({ matrix: [calma, sorda, { ...sorda, venues: [] }], recent: [] });
  const [a, b, c] = nodo('liq-matrix').children;
  assert.equal(a.children[1].textContent, app.money(0));
  assert.equal(a.title, 'calma: se escucho entera y no hubo ninguna · Cubre binance + bybit');
  assert.equal(b.children[1].textContent, 'Sin dato');
  assert.equal(b.title, `${sorda.reason} · Cubre binance`);
  assert.equal(c.title, sorda.reason);
});

test('el funding lleva la hora de su barra y el parado no se pinta como actual', () => {
  const filas = r => {
    app.renderFunding(r);
    const h = nodo('funding-list').children.flatMap(x => (x.children.length ? x.children : [x])).map(x => x.textContent);
    return Object.fromEntries(h.flatMap((x, i) => (i % 2 ? [] : [[x, h[i + 1]]])));
  };
  const f = filas({ current_pct: 0.01, current_ts: '2026-09-02T15:55:00+00:00', predicted_pct: null, predicted_ts: '2026-08-31T10:05:00+00:00' });
  assert.ok(f['Funding actual'].endsWith(' · 15:55 UTC'), f['Funding actual']);
  assert.equal(f.Predicho, 'Sin dato · la última es del 2026-08-31 10:05 UTC');
  assert.equal(filas({ current_pct: null, current_ts: null })['Funding actual'], 'Sin dato');
});

test('la tarjeta de un setup no da por cumplido lo que no se pudo mirar', () => {
  const pinta = cambios => {
    app.renderSetups({ setups: [{ id: 'A', name: 'Distribución', bias: 'SHORT', horizon: 'corto', reading: 'El spot vende.', invalidation: 'x',
      confidence: 85, state: 'activo', matched: ['a'], missing: [], sin_dato: [], ...cambios }] });
    const n = nodo('setups').children[0];
    const de = c => (n.children.find(x => x.className === c) || {}).textContent;
    return { cifra: n.children[0].children[1].textContent, sesgo: de('setup-bias'), lectura: de('setup-reading'), falta: de('setup-falta') };
  };
  assert.deepEqual(pinta({}), { cifra: '85/100', sesgo: 'ACTIVO · SHORT', lectura: 'El spot vende.', falta: 'Le falta: nada, cumple todo lo suyo.' });
  assert.equal(pinta({ sin_dato: ['Funding'] }).falta, 'Sin dato: Funding');
  assert.equal(pinta({ missing: ['OI'], sin_dato: ['Funding'] }).falta, 'Le falta: OI. Sin dato: Funding');
  assert.deepEqual(pinta({ confidence: null, state: null, matched: [], sin_dato: ['Funding', 'OI'] }),
    { cifra: 'Sin dato', sesgo: 'SIN EVALUAR · SHORT', lectura: undefined, falta: 'Sin dato: Funding · OI' });
});
