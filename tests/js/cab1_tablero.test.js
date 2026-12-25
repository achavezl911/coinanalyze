'use strict';
// CAB-1 · el tablero: lo que no llega no es «mixto» ni «degradado» (N10), un nivel va entero (PAN1-N7) y con su lado en el
// grafico (PAN1-N4), y el precio lleva la hora de su vela (N21).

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

// ------------------------------------------------------------------------------------------------------------------ N10
const CVD = signal => ({
  available: true, signal, score: 40, thesis: 'tesis', invalidation: 'sale', warning: 'w', as_of: '2026-12-24', horizon: '2 sesiones', strength: 'media',
  reference_levels: { last_close: 1730, confirm_above: 1724.36, confirm_below: 1735.21 }, evidence: {}, backtest: {},
});
const marcos = { '4h': { structure: 'HH_HL' }, '8h': { structure: 'HH_HL' }, '1d': { structure: 'HH_HL' } };
const OK = { rows: [{ status: 'ok' }] };
function lectura(signal, trend, confidence = OK) {
  app.renderMarketReading({ ...CVD(signal) }, trend, { bias: 'NEUTRAL' }, {}, confidence, null);
  const [hero, , notas] = nodo('market-reading').children;
  return { dice: hero.children[0].textContent, clase: hero.children[0].className, nota: notas.children[0].textContent, notas: notas.children.map(x => x.textContent) };
}

for (const signal of ['LONG', 'SHORT']) {
  test(`${signal} sin tendencia medida no pasa a VIGILAR`, () => {
    for (const trend of [{}, { medium_term_alignment: null, timeframes: marcos }, { medium_term_alignment: 'mixto', timeframes: { ...marcos, '8h': {} } }]) {
      const r = lectura(signal, trend);
      assert.equal(r.dice, 'SIN DATO');
      assert.match(r.clase, /neutral/);
      assert.match(r.nota, /^Falta: la tendencia de /);
    }
    assert.match(lectura(signal, { medium_term_alignment: 'mixto', timeframes: { ...marcos, '8h': {} } }).nota, /tendencia de 8h /);
  });
}

test('la calidad que no llega no es datos degradados', () => {
  for (const confianza of [{}, { rows: [] }, { rows: [{}] }]) {
    const r = lectura('LONG', { medium_term_alignment: 'alcista', timeframes: marcos }, confianza);
    assert.equal(r.dice, 'SIN DATO');
    assert.match(r.nota, /^Falta: la calidad de los datos/);
    assert.ok(!r.notas.some(t => /degradados/.test(t)));
  }
});

test('CONTROL: con todo medido dice lo de siempre', () => {
  const alcista = { medium_term_alignment: 'alcista', timeframes: marcos };
  assert.equal(lectura('LONG', alcista).dice, 'LONG');
  assert.equal(lectura('LONG', { medium_term_alignment: 'mixto', timeframes: marcos }).dice, 'LONG');
  assert.equal(lectura('LONG', { medium_term_alignment: 'bajista', timeframes: marcos }).dice, 'ESPERAR');
  assert.equal(lectura('ESPERAR', {}).dice, 'ESPERAR'); // el CVD ya decide solo: no hay lado que confirmar
  const mala = lectura('LONG', alcista, { rows: [{ status: 'degraded' }] });
  assert.equal(mala.dice, 'NO TRADE');
  assert.match(mala.nota, /^Datos degradados/);
});

// -------------------------------------------------------------------------------------------------------------- PAN1-N7
test('un nivel va entero, con los decimales de la moneda', () => {
  for (const [n, dice] of [[1721.46, '$1,721.46'], [61394.4, '$61,394.40'], [57.445, '$57.45'], [0, '$0.00'], [null, '—'], ['', '—']]) assert.equal(app.nivel(n), dice);
  assert.match(lectura('LONG', { medium_term_alignment: 'alcista', timeframes: marcos }).notas.join(' '), /cierre sobre \$1,724\.36\./);
  assert.match(lectura('SHORT', { medium_term_alignment: 'bajista', timeframes: marcos }).notas.join(' '), /cierre bajo \$1,735\.21\./);
});

const ZONA = (low, high, abajo, arriba) => ({
  low, high, center: (low + high) / 2, score: 82, difficulty: 'fuerte', touches: abajo + arriba, low_rejections: abajo, high_rejections: arriba,
  distance_pct: 0.4, reaction_atr: 1, volume_multiple: 1, volume_reference_usd: {},
});
const BARRERAS = {
  available: true, decision: 'ESPERAR', live_pressure: {}, long_case: {}, short_case: {}, current_price: 1728.13,
  nearest_support: ZONA(1716.11, 1721.46, 0, 5), nearest_resistance: ZONA(1733.02, 1738.77, 1, 4),
  warning: 'no basta una mecha. Precio: cierre de la vela de 1 min de las 06:59 UTC.',
};
const texto = n => n.textContent + (n.children || []).map(texto).join(' ');

test('las barreras y su precio, enteros; y el precio, con la hora de su vela', () => {
  app.renderBarriers(BARRERAS);
  const dice = texto(nodo('barrier-map'));
  for (const x of ['$1,716.11 – $1,721.46', '$1,733.02 – $1,738.77']) assert.ok(dice.includes(x), dice);
  assert.match(nodo('barrier-sub').textContent, /^Precio \$1,728\.13 \(06:59 UTC\) · /);
  app.renderBarriers({ ...BARRERAS, warning: 'no basta una mecha.' });
  assert.match(nodo('barrier-sub').textContent, /^Precio \$1,728\.13 · /);
});

test('las tarjetas de corto y medio plazo dan el nivel entero', () => {
  const pinta = (scalp, cvd) => {
    app.renderDecisionBoard({
      market_memory: {}, scalp: { state: scalp, book_status: 'ok', long_score: 60 }, barriers: BARRERAS, cvd_swing: CVD(cvd),
    }, { medium_term_alignment: 'alcista', timeframes: marcos }, { bias: 'NEUTRAL', components: [], note: '' }, { horizons: {} }, OK,
    { regime: 'mixto', event_risk: { level: 'normal' }, alignment: { state: 'mixto' }, limitations: [] });
    return texto(nodo('decision-horizons'));
  };
  const largo = pinta('Long intradía', 'LONG');
  assert.ok(largo.includes('$1,716.11') && largo.includes('$1,724.36'), largo);
  const corto = pinta('Short intradía', 'SHORT');
  assert.ok(corto.includes('$1,738.77') && corto.includes('$1,735.21'), corto);
});

test('dos niveles distintos no se pintan iguales', () => {
  // los de ETH a 1.57K: 1.566,10, 1.570,76 y 1.574,71 salian los tres «$1.57K»
  app.state.sobre = { volume_profile: { available: true, session: { poc: 1570.76, vah: 1574.71, val: 1566.1, hvn: [1571.2, 1573.4], lvn: [1568.05] },
    vwap: { utc_day: 1570.31, weekly: 1572.88, bands: { plus_1sigma: 1574.02, minus_1sigma: 1567.44, plus_2sigma: 1577.7, minus_2sigma: 1563.15 } } } };
  app.renderPerfilVolumen();
  const perfil = texto(nodo('perfil-vol-body'));
  for (const v of ['1,570.76', '1,574.71', '1,566.10', '1,571.20', '1,573.40', '1,568.05', '1,570.31', '1,572.88', '1,574.02', '1,567.44', '1,577.70', '1,563.15']) assert.ok(perfil.includes(`$${v}`), `${v}: ${perfil}`);
  app.renderExecutionLevels({ session_vwap: 1570.31, basis_bps: 1 });
  assert.ok(texto(nodo('levels')).includes('$1,570.31'), texto(nodo('levels')));
  const fuente = ['06-perfiles-y-niveles', '08-arranque', '11-rango-wyckoff-y-sesion'].map(f => require('node:fs').readFileSync(`${__dirname}/../../static/js/${f}.js`, 'utf8')).join('');
  for (const v of ['nivel(vaLow)', 'nivel(vaHigh)', 'nivel(row.last_px)', 'nivel(range.mid)']) assert.ok(fuente.includes(v), v);
});

// -------------------------------------------------------------------------------------------------------------- PAN1-N4
test('las lineas S y R del grafico dicen cuantos rechazos son de su lado', () => {
  const lineas = [];
  app.state.priceMode = 'intraday';
  app.state.series.price = { createPriceLine: o => { lineas.push(o.title); return o; }, removePriceLine() {} };
  app.renderStructureLevels({ horizons: {} }, BARRERAS, {});
  assert.deepEqual(lineas, ['S 82 · 0 de 5 de su lado', 'R 82 · 4 de 5 de su lado']);
  lineas.length = 0;
  app.renderStructureLevels({ horizons: {} }, { nearest_support: { ...ZONA(1, 2, 1, 1), low_rejections: undefined } }, {});
  assert.deepEqual(lineas, ['S 82 · lado sin dato']);
});
