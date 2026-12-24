'use strict';
// L37-P · las tarjetas de horizonte: si falta una entrada que decide, SIN DATO, cual y desde cuando. «ESPERAR»
// queda para cuando se midio todo. Con las respuestas de cvd_swing_read de tests/test_l35m_cvd_que_falta.py.

const test = require('node:test');
const assert = require('node:assert/strict');
const { cargarApp, Node } = require('./harness');
const CVD = require('./fixtures/l35m_cvd_swing.json');

const app = cargarApp();
const nodos = new Map();
app.document.getElementById = id => {
  if (!nodos.has(id)) { const n = new Node('div'); n.id = id; nodos.set(id, n); }
  return nodos.get(id);
};

const marco = (extra = {}) => ({ structure: 'mixed', flow_state: 'conflicto', momentum_pct: 0.1, bias: 'neutral', ...extra });
const SIN_MEDIR = { structure: null, flow_state: 'sin_datos', momentum_pct: null, bias: 'neutral' };
// Todo medido y sin ventaja: es la unica situacion en que la tarjeta puede decir ESPERAR.
const entero = () => ({
  dashboard: {
    scalp: { state: 'No Trade', reason: 'sin flanco', long_score: 51, book_status: 'ok', book_lag_seconds: 1 },
    barriers: { available: true, decision: 'ESPERAR: precio entre barreras' },
    cvd_swing: CVD.entera,
    market_memory: { phase: 'rango', analog_summary: { median_return_20d_pct: 1.2 } },
  },
  trend: { medium_term_alignment: 'mixto', timeframes: { '4h': marco(), '8h': marco(), '1d': marco() } },
  swing: { bias: 'NEUTRAL', score: 4, conviction: 'baja', components: [] },
  estructura: { horizons: { '3d': { bos_level: 110, invalidation_level: 90 } } },
  confianza: { rows: [{ status: 'ok' }] },
  macro: { available: true, regime: 'mixto', event_risk: { level: 'normal' }, alignment: { state: 'mixto', reading: 'El filtro externo no confirma.' }, limitations: [] },
});

function pinta(cambia = () => {}) {
  const e = entero();
  cambia(e);
  app.renderDecisionBoard(e.dashboard, e.trend, e.swing, e.estructura, e.confianza, e.macro);
  const tarjetas = app.document.getElementById('decision-horizons').children.map(n => {
    const de = clase => n.walk().find(x => x.classList.contains(clase));
    const plan = Object.fromEntries(de('horizon-plan').children.map(f => [f.children[0].textContent, f.children[1].textContent]));
    return {
      nombre: de('horizon-name').textContent, accion: de('horizon-action').textContent, tesis: de('horizon-thesis').textContent,
      color: [n, de('horizon-action')].map(x => ['positive', 'negative', 'neutral'].find(c => x.classList.contains(c))).join('/'),
      ...plan,
    };
  });
  const resumen = app.document.getElementById('decision-alignment');
  return { corto: tarjetas[0], medio: tarjetas[1], largo: tarjetas[2], resumen: resumen.textContent, clase: resumen.className };
}

function esSinDato(tarjeta, ...textos) {
  assert.equal(tarjeta.accion, 'SIN DATO');
  assert.equal(tarjeta.color, 'neutral/neutral');
  for (const t of textos) assert.ok(tarjeta.tesis.includes(t), `«${t}» no esta en «${tarjeta.tesis}»`);
  assert.equal(tarjeta.Confirmar, 'Sin dato: no hay lectura que confirmar');
  assert.equal(tarjeta['Salir si'], 'Sin dato');
  assert.doesNotMatch(JSON.stringify(tarjeta), /ESPERAR|VIGILAR|SESGO|ventaja confirmada|undefined|NaN/);
}

test('todo medido y sin ventaja · ESPERAR y NEUTRAL, como siempre', () => {
  const p = pinta();
  assert.deepEqual([p.corto.accion, p.medio.accion, p.largo.accion], ['ESPERAR', 'ESPERAR', 'NEUTRAL']);
  assert.equal(p.medio.tesis, `${CVD.entera.thesis} El filtro externo no confirma.`);
  assert.equal(p.medio.Evidencia, 'CVD90 24.7/100 · tendencia 4h·8h·1D mixto (trend_matrix) · macro ext mixto');
  assert.equal(p.resumen, 'Sin ventaja operativa');
});

test('todo medido y con lado · la tarjeta y su color', () => {
  const largo = pinta(e => { e.dashboard.cvd_swing = CVD.largo; e.trend.medium_term_alignment = 'alcista'; });
  assert.deepEqual([largo.medio.accion, largo.medio.color], ['VIGILAR LONG', 'positive/positive']);
  assert.equal(largo.resumen, 'Sesgo parcial LONG · esperar');
  const corto = pinta(e => { e.dashboard.cvd_swing = CVD.corto; });
  assert.deepEqual([corto.medio.accion, corto.medio.color], ['VIGILAR SHORT', 'negative/negative']);
});

// ---------------- mediano plazo: cada entrada que decide, de una en una ----------------

test('mediano · una sesion sin medir en el CVD acumulado', () => {
  const p = pinta(e => { e.dashboard.cvd_swing = CVD.sin_una_sesion; });
  esSinDato(p.medio, 'el CVD de 90 sesiones', 'falta el CVD spot de la sesión 2026-12-09');
  assert.match(p.medio.Evidencia, /^CVD90 sin dato · tendencia 4h·8h·1D mixto/);
  assert.equal(p.largo.accion, 'NEUTRAL', 'el CVD de 90 sesiones no decide la tarjeta larga');
  assert.equal(p.resumen, 'Sin dato en mediano plazo');
});

const FALTAS_MEDIO = {
  'historia corta': [e => { e.dashboard.cvd_swing = CVD.historia_corta; }, 'hay 20, desde la 2026-11-22'],
  'CVD null (sin snapshot)': [e => { e.dashboard.cvd_swing = null; }, 'el CVD de 90 sesiones (no servido, no consta desde cuándo)'],
  'CVD ausente (cayo la ruta)': [e => { delete e.dashboard.cvd_swing; }, 'el CVD de 90 sesiones (no servido'],
  'tendencia ausente': [e => { e.trend = { timeframes: {} }; }, 'la tendencia de 4h, 8h, 1d (sin medir'],
  'un marco sin medir': [e => { e.trend.timeframes['8h'] = SIN_MEDIR; }, 'la tendencia de 8h (sin medir'],
  'calendario macro ausente': [e => { delete e.macro.event_risk; }, 'el calendario macro (no servido'],
  'macro ausente': [e => { e.macro = { available: false }; }, 'el régimen macro externo (no servido'],
  'macro con series viejas': [e => {
    Object.assign(e.macro, { available: false, regime: 'sin_datos', limitations: ['Flujos ETF requieren COINGLASS_API_KEY.', 'Series núcleo viejas, sin voto ni cobertura: vix (9 d > 7).'] });
  }, 'el régimen macro externo (Series núcleo viejas, sin voto ni cobertura: vix (9 d > 7))'],
  'calidad ausente': [e => { e.confianza = { rows: [] }; }, 'la calidad de los datos (no servida'],
};
for (const [caso, [cambia, texto]] of Object.entries(FALTAS_MEDIO)) {
  test(`mediano · ${caso}`, () => {
    esSinDato(pinta(cambia).medio, texto);
    // y con un CVD medido que apunta a un lado, tampoco se pinta ese lado
    const conLado = pinta(e => { e.dashboard.cvd_swing = CVD.largo; e.trend.medium_term_alignment = 'mixto'; cambia(e); });
    esSinDato(conLado.medio, texto);
    assert.doesNotMatch(conLado.resumen, /LONG/);
  });
}

test('mediano · con varias que faltan se nombran todas', () => {
  const p = pinta(e => { e.dashboard.cvd_swing = null; e.trend = {}; e.macro = {}; });
  esSinDato(p.medio, 'el CVD de 90 sesiones', 'la tendencia de 4h, 8h, 1d', 'el calendario macro', 'el régimen macro externo');
  assert.equal(p.medio.Evidencia, 'CVD90 sin dato · tendencia 4h·8h·1D sin dato (trend_matrix) · macro ext sin dato');
});

test('borde · un marco medido solo por una de sus tres cosas esta medido; por ninguna, no', () => {
  for (const uno of [{ structure: 'mixed' }, { flow_state: 'cvd_spot_plano' }, { momentum_pct: 0 }]) {
    assert.equal(pinta(e => { e.trend.timeframes['1d'] = { ...SIN_MEDIR, ...uno }; }).medio.accion, 'ESPERAR', JSON.stringify(uno));
  }
  esSinDato(pinta(e => { e.trend.timeframes['1d'] = SIN_MEDIR; }).medio, 'la tendencia de 1d');
});

test('una medida que decide sola se queda: datos degradados y evento a la vista', () => {
  const degradado = pinta(e => { e.confianza.rows[0].status = 'degraded'; e.dashboard.cvd_swing = CVD.sin_una_sesion; });
  assert.equal(degradado.medio.accion, 'NO OPERAR');
  assert.match(degradado.medio.tesis, /^Falta: el CVD de 90 sesiones .*2026-12-09\. Vuelve con la sesión 2026-12-13 .*\)\.$/);
  assert.equal(degradado.resumen, 'Datos degradados · no operar');
  const evento = pinta(e => { e.macro.event_risk.level = 'alto'; e.dashboard.cvd_swing = CVD.sin_una_sesion; });
  assert.equal(evento.medio.accion, 'ESPERAR EVENTO');
  assert.match(evento.medio.tesis, /2026-12-09/);
  assert.equal(evento.resumen, 'Evento macro próximo · esperar');
});

// LR3 · los dos que faltaban de la auditoria de L35-M: la corta y la larga tienen su propia linea para esto.
test('corto y largo · con los datos degradados y algo sin medir siguen en NO OPERAR, y dicen que falta', () => {
  const p = pinta(e => {
    e.confianza.rows[0].status = 'degraded'; e.dashboard.barriers = { available: false, reason: 'sin precio' }; e.swing = {};
  });
  assert.deepEqual([p.corto.accion, p.largo.accion], ['NO OPERAR', 'NO OPERAR']);
  assert.match(p.corto.tesis, /Falta: .*las barreras/);
  assert.match(p.largo.tesis, /Falta: .*el balance de fondo/);
  assert.equal(p.resumen, 'Datos degradados · no operar');
});

test('largo · con un evento cerca y algo sin medir sigue en ESPERAR EVENTO; la corta no mira el evento', () => {
  for (const level of ['alto', 'elevado']) {
    const p = pinta(e => { e.macro.event_risk.level = level; e.swing = {}; e.dashboard.barriers = { available: false }; });
    assert.equal(p.largo.accion, 'ESPERAR EVENTO');
    assert.match(p.largo.tesis, /Falta: .*el balance de fondo/);
    assert.equal(p.corto.accion, 'SIN DATO');
  }
});

test('tarde, repetido y en desorden · la pintada siguiente manda y no queda rastro de la anterior', () => {
  const quita = e => { e.dashboard.cvd_swing = CVD.sin_una_sesion; };
  const primera = pinta(quita);
  assert.deepEqual(pinta(quita), primera);
  const llega = pinta();
  assert.equal(llega.medio.accion, 'ESPERAR');
  assert.deepEqual(pinta(quita), primera);
  assert.deepEqual(pinta(e => { e.trend.timeframes = { '1d': marco(), '4h': marco(), '8h': marco() }; }), llega);
});

// ---------------- las otras dos tarjetas de la misma funcion ----------------

const FALTAS_CORTO = {
  'sin lectura': [e => { e.dashboard.scalp = {}; }, 'la lectura intradía (no servida'],
  'sin evidencia': [e => {
    e.dashboard.scalp = { state: 'Sin datos suficientes', reason: 'pata de futuros caida, evidencia 35%', long_score: 80, book_status: 'ok' };
  }, 'la lectura intradía (pata de futuros caida, evidencia 35%; no consta desde cuándo)'],
  'libro viejo': [e => {
    Object.assign(e.dashboard.scalp, { book_status: 'stale', book_lag_seconds: 95 });
  }, 'último libro hace 95 s'],
  'sin barreras': [e => { e.dashboard.barriers = { available: false, reason: 'Precio actual no disponible.' }; }, 'las barreras (Precio actual no disponible, no consta'],
  'sin calidad': [e => { e.confianza = { rows: [] }; }, 'la calidad de los datos'],
};
for (const [caso, [cambia, texto]] of Object.entries(FALTAS_CORTO)) {
  test(`corto · ${caso}`, () => {
    const p = pinta(cambia);
    // la decision de las barreras lleva la palabra ESPERAR y es una medida: se mira todo lo demas
    const { Evidencia, ...resto } = p.corto;
    esSinDato(resto, texto);
    if (/lectura intradía/.test(texto) || caso === 'libro viejo') assert.match(Evidencia, /^Sesgo scalp sin dato · /);
    assert.match(p.resumen, /^Sin dato en corto plazo/);
  });
}

const FALTAS_LARGO = {
  'sin balance': [e => { e.swing = {}; }, 'el balance de fondo (no servido'],
  'nada medido': [e => { e.swing = { bias: 'SIN_DATOS', score: 0, conviction: 'sin datos', components: [] }; }, 'el balance de fondo (ningún componente medido'],
  'sin macro': [e => { e.macro = {}; }, 'el régimen macro externo'],
  'sin calidad': [e => { e.confianza = {}; }, 'la calidad de los datos'],
};
for (const [caso, [cambia, texto]] of Object.entries(FALTAS_LARGO)) {
  test(`largo · ${caso}`, () => {
    const p = pinta(cambia);
    esSinDato(p.largo, texto);
    assert.doesNotMatch(p.largo.tesis, /equilibrada/);
    if (/balance/.test(texto)) assert.match(p.largo.Evidencia, /^balance de fondo sin dato · /);
  });
}

test('el resumen no cuenta como «sin ventaja» un horizonte que no se midio', () => {
  const p = pinta(e => { e.swing = { bias: 'LONG', score: 30, conviction: 'media', components: [] }; e.dashboard.cvd_swing = null; });
  assert.equal(p.resumen, 'Sesgo parcial LONG · esperar · sin dato en mediano plazo');
  assert.equal(pinta(e => { e.confianza = null; }).resumen, 'Sin dato en corto plazo, mediano plazo, largo plazo');
});

test('una tarjeta a la que no llega tesis dice que no hay dato, no que no hay ventaja', () => {
  const n = app.horizonCard({ name: 'X', time: 'Y', action: 'Z', side: 'WAIT', link: '#a', linkText: 'b' });
  assert.match(n.textContent, /Sin dato: la lectura de este horizonte no llegó\./);
  assert.doesNotMatch(n.textContent, /ventaja/);
});
