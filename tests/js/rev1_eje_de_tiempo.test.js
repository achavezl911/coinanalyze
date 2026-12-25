'use strict';
// REV-1 · una ventana de divergencia sin cifra y un cambio de 24 h sin su muestra dicen por que; ni 0, ni «sin divergencia».

const test = require('node:test');
const assert = require('node:assert/strict');
const { cargarApp, Node } = require('./harness');

const app = cargarApp();
const nodos = new Map();
app.document.getElementById = id => {
  if (!nodos.has(id)) { const n = new Node('div'); n.id = id; nodos.set(id, n); }
  return nodos.get(id);
};
const texto = id => app.document.getElementById(id).textContent;

const nula = {
  available: false, required: 10, bars: 10, price_change_pct: null, cvd_spot_change_usd: null, divergence: null, reading: null,
  above_noise: null, freshness: 'fresh', seconds_heard: 500, seconds_expected: 540,
};
const pinta = (ventana, resumen, sesion) => {
  app.renderDivergences({
    available: true, summary: null, windows: sesion ? { '6d': sesion } : {},
    intraday: { available: true, lag_seconds: 240, summary: resumen, windows: { '9m': ventana } },
  });
  return texto('divergence-body');
};

test('cada motivo dice lo suyo y la ventana no pinta ninguna cifra', () => {
  const casos = {
    agg_minutes_short: 'sin dato: contado oído 500 de 540 s',
    missing_anchor_bar: 'sin dato: no está la vela con la que empieza',
    missing_price_bars: 'faltan velas (10/10)',
  };
  for (const [reason, dice] of Object.entries(casos)) {
    const t = pinta({ ...nula, reason }, null);
    assert.ok(t.includes(dice), `${reason}: ${t}`);
    assert.ok(!/null|NaN|undefined|Sin divergencia|0,00|0\.00/.test(t), t);
  }
});

test('la ventana de sesiones con una fecha de menos no habla de cuantas hay', () => {
  const t = pinta({ ...nula, reason: 'missing_anchor_bar' }, null, { available: false, sessions: 60, required: 7, reason: 'missing_daily_evidence' });
  assert.ok(t.includes('sin dato: falta una sesión, o su cifra, dentro de la ventana'), t);
  assert.ok(pinta(nula, null, { available: false, sessions: 3, required: 7 }).includes('faltan sesiones (3/7)'));
});

test('sin ninguna ventana leida el resumen dice que no hay dato', () => {
  pinta({ ...nula, reason: 'agg_minutes_short' }, null);
  assert.equal(texto('divergence-sub'), 'intradía sin dato · sesiones sin dato');
  pinta({ ...nula, reason: 'agg_minutes_short' }, 'sin_divergencia');
  assert.equal(texto('divergence-sub'), 'intradía sin divergencia · sesiones sin dato');
});

const posiciones = mas => {
  app.renderPositioning({
    status: 'VALID', ratio: 1.5, long_pct: 60, short_pct: 40, ts: '2026-12-25T12:00:00Z', ratio_change_24h: 0.5, ratio_24h_ago: 1,
    ratio_24h_ago_ts: '2026-12-24T12:00:00Z', median_sample: 1.2, percentile_sample: 50, sample_count: 9, sample_days: 3, ...mas,
  });
  return texto('positioning-list');
};

test('el cambio de 24 h dice contra que muestra es y sin ella lo dice', () => {
  assert.ok(!posiciones({}).includes('min antes'));
  assert.ok(posiciones({ ratio_24h_ago_ts: '2026-12-24T11:50:00Z' }).includes('(contra la de 10 min antes)'));
  const t = posiciones({ ratio_change_24h: null, ratio_24h_ago: null, ratio_24h_ago_ts: null });
  assert.ok(t.includes('sin dato: no hay lectura de hace 24 h') && !t.includes('NaN'), t);
});
