'use strict';
// L75 · cada panel que lee una clave que ya puede venir null: «sin dato», en gris, sin flecha ni palabra de direccion;
// con una parte medida, cuantas; y con el dato entero, lo mismo que antes.

const test = require('node:test');
const assert = require('node:assert/strict');
const { cargarApp, Node } = require('./harness');

const app = cargarApp();
const nodos = new Map();
app.document.getElementById = id => {
  if (!nodos.has(id)) { const n = new Node('div'); n.id = id; nodos.set(id, n); }
  return nodos.get(id);
};
const crea = app.document.createElement;
app.document.createElement = tag => {
  const n = crea.call(app.document, tag);
  n.style.setProperty = (k, v) => { n.style[k] = v; };
  return n;
};
const en = id => app.document.getElementById(id);
const con = (raiz, clase) => raiz.walk().filter(n => n.classList.contains(clase));
const DIRECCION = /alcista|bajista|long|short|neutral|mixt|▲|▼|↑|↓|undefined|null|NaN|favorable|restrictivo/i;

function gris(nodo) {
  for (const n of nodo.walk()) {
    for (const c of ['positive', 'negative', 'long', 'short', 'alcista', 'bajista']) {
      assert.ok(!n.classList.contains(c), `«${n.textContent}» sale con la clase ${c}`);
    }
  }
}
const filas = id => en(id).children.map(tr => tr.children.map(c => c.textContent));

// ---------------------------------------------------------------------------------------------- marcos y estructura
const marco = bias => ({ bias, structure: bias ? 'mixed' : null, flow_state: 'sin_datos', oi_change_pct: null, momentum_pct: null });

test('marcos · sin nada medido: sin dato, gris y cuantos', () => {
  const tf = Object.fromEntries(['15m', '4h', '8h', '1d'].map(t => [t, marco(null)]));
  app.renderTrend({ timeframes: tf, medium_term_alignment: null });
  for (const f of filas('trend-body')) assert.equal(f.at(-1), 'sin dato');
  gris(en('trend-body'));
  assert.equal(en('trend-sub').textContent, 'Mediano (4h·8h·1D): sin dato · medidos 0 de 3 marcos');
});

test('marcos · dos de tres dice cuantos; tres de tres, el texto de siempre', () => {
  const tf = { '4h': marco('alcista'), '8h': marco('alcista'), '1d': marco(null) };
  app.renderTrend({ timeframes: tf, medium_term_alignment: null });
  assert.equal(en('trend-sub').textContent, 'Mediano (4h·8h·1D): sin dato · medidos 2 de 3 marcos');
  tf['1d'] = marco('alcista');
  app.renderTrend({ timeframes: tf, medium_term_alignment: 'alcista' });
  assert.equal(en('trend-sub').textContent, 'Mediano (4h·8h·1D): ALCISTA');
  assert.ok(filas('trend-body').every(f => f.at(-1) === 'ALCISTA'));
});

const capa = (layer, bias) => ({ layer, bias, votes_up: bias ? 1 : 0, votes_total: bias ? 2 : 0, components: {}, price_structure: null });
test('estructura · la capa sin lecturas y la alineacion', () => {
  app.renderStructure({ layers: ['micro', 'mid', 'macro'].map(l => capa(l, null)), alignment: null });
  for (const f of filas('structure-body')) assert.equal(f[1], 'sin dato');
  gris(en('structure-body'));
  assert.equal(en('structure-align').textContent, 'sin dato');
  app.renderStructure({ layers: [capa('micro', 'neutral'), capa('mid', null), capa('macro', 'alcista')], alignment: 'mixto' });
  assert.deepEqual(filas('structure-body').map(f => f[1]), ['neutral 1/2', 'sin dato', 'alcista 1/2']);
  assert.equal(en('structure-align').textContent, 'mixto · medidas 2 de 3 capas');
  app.renderStructure({ layers: ['micro', 'mid', 'macro'].map(l => capa(l, 'bajista')), alignment: 'todo_bajista' });
  assert.equal(en('structure-align').textContent, 'todo bajista');
});

// ------------------------------------------------------------------------------------------------ balance de fondo
const COMPONENTE = { name: 'Estructura', weight: 20, direction: null, contribution: null, status: 'unavailable', why: 'x' };
test('balance de fondo · sin ninguna componente no hay NEUTRAL, ni 50/50, ni aro de color', () => {
  app.renderSwing({ bias: 'SIN_DATOS', score: null, conviction: 'sin_datos', long_share_pct: null, short_share_pct: null,
    neutral_share_pct: null, evidence_coverage_pct: 0, components: [COMPONENTE] });
  const aro = con(en('swing-body'), 'swing-gauge')[0];
  assert.equal(aro.textContent, 'SIN DATOscore sin dato');
  assert.equal(aro.style.background, 'var(--border)');
  assert.equal(aro.style['--long-share'], undefined);
  gris(aro);
  assert.equal(con(en('swing-body'), 'swing-balance')[0].textContent, 'sin dato');
  assert.match(con(en('swing-body'), 'swing-conviction')[0].textContent, /^Convicción: sin dato/);
  const fila = con(en('swing-body'), 'swing-component')[0];
  gris(fila);
  assert.equal(con(fila, 'swing-component-value')[0].textContent, '—');
});

test('balance de fondo · un NEUTRAL medido con score 0 sigue siendo NEUTRAL', () => {
  app.renderSwing({ bias: 'NEUTRAL', score: 0, conviction: 'baja', long_share_pct: 0, short_share_pct: 0, neutral_share_pct: 100,
    evidence_coverage_pct: 100, components: [{ ...COMPONENTE, direction: 'neutral', contribution: 0, status: 'measured' }] });
  const aro = con(en('swing-body'), 'swing-gauge')[0];
  assert.equal(aro.textContent, 'NEUTRALscore 0');
  assert.equal(aro.style['--long-share'], '0deg');
  assert.equal(con(en('swing-body'), 'swing-balance')[0].textContent, '0% long · 0% short · 100% sin señal');
  assert.match(con(en('swing-body'), 'swing-conviction')[0].textContent, /^Convicción: baja/);
});

// ------------------------------------------------------------------------------------------------- perfil e hipotesis
test('perfil · sin dato en la pastilla, en cada capa y en cada marco, y no se niegan contradicciones', () => {
  const tf = { timeframe: '4h', bias: 'sin_datos' };
  app.renderTfProfile({ bias: 'sin_datos', coverage_pct: 0, net_score: null, contradictions: [],
    layers: { contexto: { bias: 'sin_datos', weight: 30, effective_weight: 0, contribution: null, measurable_timeframes: 0,
      expected_timeframes: 1, timeframes: [tf] } } });
  assert.equal(en('tfprofile-bias').textContent, 'sin dato');
  gris(en('tfprofile-bias'));
  gris(en('tfprofile-layers'));
  assert.match(en('tfprofile-layers').textContent, /peso 30 · sin dato · aporta N\/D .*4hsin dato/);
  const texto = ['tfprofile-bias', 'tfprofile-layers', 'tfprofile-contradictions'].map(i => en(i).textContent).join('|');
  assert.doesNotMatch(texto, /sin_datos|Sin contradicciones/);
  app.renderTfProfile({ bias: 'neutral', layers: {}, contradictions: [] });
  assert.equal(en('tfprofile-bias').textContent, 'neutral');
  assert.equal(en('tfprofile-contradictions').textContent, 'Sin contradicciones entre capas.');
});

const CUENTA = { a_favor: 0, en_contra: 0, neutral: 0, pendiente: 0, no_evaluable: 13 };
test('hipotesis · la pastilla de la Mesa: nada evaluado es sin dato; un neutral medido es una cuenta', () => {
  const pinta = (counts, extra = {}) => app.renderHypothesis({ label: 'x', counts, evidence: {}, context: 'sin_datos', timing: 'sin_datos',
    data_coverage_pct: 0, profile_coverage_pct: 0, ...extra });
  pinta(CUENTA);
  assert.equal(en('hyp-verdict').textContent, 'sin dato');
  assert.ok(en('hyp-verdict').classList.contains('neutral'));
  assert.doesNotMatch(en('hyp-summary').textContent, /sin_datos/);
  assert.match(en('hyp-summary').textContent, /Contextosin dato.*Timingsin dato/);
  pinta({ ...CUENTA, neutral: 1, no_evaluable: 12 });
  assert.equal(en('hyp-verdict').textContent, '0 a favor · 0 en contra');
  pinta({ ...CUENTA, en_contra: 2, no_evaluable: 11 }, { context: 'bajista' });
  assert.equal(en('hyp-verdict').textContent, '0 a favor · 2 en contra');
  assert.ok(en('hyp-verdict').classList.contains('negative'));
  assert.match(en('hyp-summary').textContent, /Contextobajista/);
});

// ------------------------------------------------------------------------------------------------------ flujo pasivo
const ventana = reading => ({ reading, absorption: reading && 'ninguna', confidence: reading && 'baja', flow_state: 'sin_datos', price_move_pct: null });
test('flujo pasivo · la ventana sin medir no sale undefined ni con raya de neutral', () => {
  app.renderPassive({ horizons: { '1h': ventana(null), '4h': ventana(null) }, summary: null, location: 'sin_datos' });
  assert.deepEqual(filas('passive-body').map(f => f.slice(1, 3)), [['sin dato', 'sin dato'], ['sin dato', 'sin dato']]);
  gris(en('passive-body'));
  assert.equal(en('passive-sub').textContent, 'sin dato');
  app.renderPassive({ horizons: { '1h': ventana('neutral'), '4h': ventana(null) }, summary: 'neutral', location: 'en_valor' });
  assert.deepEqual(filas('passive-body').map(f => f[1]), ['—', 'sin dato']);
  assert.equal(en('passive-sub').textContent, 'neutral · en_valor · medidas 1 de 2 ventanas');
  app.renderPassive({ horizons: { '1h': ventana('neutral'), '4h': ventana('neutral') }, summary: 'neutral', location: 'en_valor' });
  assert.equal(en('passive-sub').textContent, 'neutral · en_valor');
});

// ------------------------------------------------------------------------------------------------------------- macro
test('macro · sin percentiles la tension no es 0; un 0 medido si', () => {
  const m = { label: 'OI', value: 1, percentile: null, regime: 'sin_datos' };
  app.renderMacro({ metrics: [m], sessions: 5, tension: null });
  assert.equal(en('macro-sub').textContent, 'percentil vs 5 sesiones · tensión sin dato');
  app.renderMacro({ metrics: [m], sessions: 60, tension: 0 });
  assert.equal(en('macro-sub').textContent, 'percentil vs 60 sesiones · tensión 0');
});

test('macro externo · pilar, metrica y alineacion sin medir', () => {
  const pilar = { label: 'Tasas', state: null, narrative: 'Sin dato: ninguna de sus series tiene un cambio medido.',
    metrics: [{ key: 'dxy', label: 'Dólar', state: null, vote: null, value: null, change: null }] };
  app.renderExternalMacro({ available: true, as_of: '2026-12-16', regime: 'sin_datos', regime_label: 'Datos insuficientes',
    alignment: { state: null, internal_bias: 'SIN_DATOS', reading: 'Sin dato en el sesgo interno: no se sabe si están alineados.' },
    pillars: { tasas: pilar }, event_risk: { events: [] }, limitations: [], sources: [] });
  const pilarNodo = con(en('external-macro-body'), 'external-pillar')[0];
  assert.equal(pilarNodo.children[0].textContent, 'sin dato');
  gris(pilarNodo);
  const alineacion = con(en('external-macro-body'), 'external-alignment')[0];
  assert.equal(alineacion.children[0].textContent, 'Sin dato');
  gris(alineacion);
  assert.match(alineacion.textContent, /Sesgo interno sin dato/);
  assert.doesNotMatch(alineacion.textContent, DIRECCION);
});

// ------------------------------------------------------------------------------------- lo que cambia en otras tarjetas
test('tramo · sin ninguna prueba medida el titular es Sin dato y gris, no «NINGUNA de las que...»', () => {
  const prueba = { prueba: 'precio', vota: null, no_vota_porque: 'sin velas' };
  app.renderTramo({ veredicto: { estructura: null, porque: 'sin dato: ninguna de las 6 pruebas se pudo medir en la ventana.' }, pruebas: [prueba] });
  assert.equal(en('tramo-body').children[0].children[0].textContent, 'Sin dato');
  gris(en('tramo-body'));
  app.renderTramo({ veredicto: { estructura: 'ninguna' }, pruebas: [prueba] });
  assert.equal(en('tramo-body').children[0].children[0].textContent, 'NINGUNA de las que la casa sabe nombrar');
});

test('veredictos guardados · un dia sin balance de fondo; un 0 guardado con sesgo es un 0', () => {
  app.renderReplay({ rows: [{ session_date: '2026-12-15', swing_bias: null, swing_score: null, swing_conviction: null },
    { session_date: '2026-12-14', swing_bias: 'NEUTRAL', swing_score: 0, swing_conviction: 'baja' }] });
  const [sin, cero] = filas('replay-body');
  assert.deepEqual(sin.slice(1, 4), ['sin dato', 'sin dato', 'sin dato']);
  assert.equal(cero[1], 'NEUTRAL');
  assert.match(cero[2], /^0/);
});

test('tablero de decision · un balance de fondo sin medir es SIN DATO, no NEUTRAL', () => {
  app.renderDecisionBoard({}, { timeframes: {}, medium_term_alignment: null },
    { bias: 'SIN_DATOS', score: null, components: [COMPONENTE] }, { horizons: {} }, { rows: [{ status: 'ok' }] },
    { available: true, alignment: { state: null }, event_risk: { level: 'normal' }, limitations: [] });
  const largo = en('decision-horizons').children[2];
  assert.equal(con(largo, 'horizon-action')[0].textContent, 'SIN DATO');
  gris(largo);
});

test('las fuentes del panel no pintan una clave null con un literal de direccion', () => {
  const fuente = Object.values(app).filter(f => typeof f === 'function').map(String).join('\n');
  assert.doesNotMatch(fuente, /swing\.bias \|\| 'NEUTRAL'|result\.tension \|\| 0|long_share_pct\) \?\? 50/);
});
