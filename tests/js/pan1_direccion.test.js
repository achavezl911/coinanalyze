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

// ------------------------------------------------------------------------------------------ 1 · la tarjeta «Largo plazo»
const NOTA = 'score = suma ponderada (-100..+100). LONG por encima de +15, SHORT por debajo de -15; entre los dos, NEUTRAL.';
const bajista = (extra = {}) => ({
  timeframe: '3d', state: 'LH_LL', close: 48000, bos_level: 45000, choch_level: 61394.4, invalidation_level: 61394.4,
  last_swing_high: { price: 61394.4 }, last_swing_low: { price: 45000 }, ...extra,
});
const alcista = (extra = {}) => ({
  timeframe: '3d', state: 'HH_HL', close: 70000, bos_level: 75000, choch_level: 61394.4, invalidation_level: 61394.4,
  last_swing_high: { price: 75000 }, last_swing_low: { price: 61394.4 }, ...extra,
});
function largo(bias, marco, precio, nota = NOTA, regla = undefined) {
  const dashboard = {
    scalp: { state: 'No Trade', reason: 'sin flanco', long_score: 51, book_status: 'ok', book_lag_seconds: 1 },
    barriers: { available: true, decision: 'ESPERAR: precio entre barreras', current_price: precio },
    cvd_swing: CVD.entera, market_memory: { phase: 'rango', analog_summary: {} },
  };
  const m = { structure: 'mixed', flow_state: 'conflicto', momentum_pct: 0.1, bias: 'neutral' };
  app.renderDecisionBoard(dashboard, { medium_term_alignment: 'mixto', timeframes: { '4h': m, '8h': m, '1d': m } },
    { bias, score: -25, conviction: 'media', components: [], note: nota }, { horizons: marco ? { '3d': marco } : {}, closed_bar_rule: regla },
    { rows: [{ status: 'ok' }] }, { regime: 'mixto', event_risk: { level: 'normal' }, alignment: { state: 'mixto' }, limitations: [] });
  const tarjeta = en('decision-horizons').children[2];
  const plan = tarjeta.walk().find(n => n.classList.contains('horizon-plan'));
  return Object.fromEntries(plan.children.map(f => [f.children[0].textContent, f.children[1].textContent]));
}

test('salida · un SHORT falla si el precio SUBE por encima del nivel; un LONG, si lo pierde', () => {
  assert.equal(largo('SHORT', bajista(), 48000)['Salir si'], 'Tesis inválida si el precio sube por encima de 61,394.4 (estructura 3D)');
  assert.equal(largo('LONG', alcista(), 70000)['Salir si'], 'Tesis inválida si el precio pierde 61,394.4 (estructura 3D)');
});

test('salida · con el nivel ya cruzado la tesis esta rota y no se ofrece como salida; en el nivel justo, no', () => {
  for (const [lado, marco, fuera] of [['SHORT', bajista, 0.1], ['LONG', alcista, -0.1]]) {
    const rota = largo(lado, marco(), 61394.4 + fuera)['Salir si'];
    assert.match(rota, /^Tesis ya rota: el precio, 61,39[34]\.[35], está por (encima|debajo) de 61,394\.4/);
    assert.doesNotMatch(rota, /inválida/);
    assert.match(largo(lado, marco(), 61394.4)['Salir si'], /^Tesis inválida si/);
    assert.match(largo(lado, marco(), 61394.4 - fuera)['Salir si'], /^Tesis inválida si/);
  }
  // el precio ha vuelto, pero el ultimo cierre lo paso: la ruta ya no sirve el nivel como invalidacion
  const cierre = largo('SHORT', bajista({ close: 62000, invalidation_level: undefined }), 48000)['Salir si'];
  assert.equal(cierre, 'Tesis ya rota: el último cierre, 62,000, está por encima de 61,394.4 (estructura 3D)');
});

test('salida · la estructura del otro lado, la mixta y la que falta no dan nivel', () => {
  const sinCifra = (...args) => { const t = largo(...args)['Salir si']; assert.doesNotMatch(t, /\d{2}|undefined|NaN|null/, t); return t; };
  assert.equal(sinCifra('SHORT', alcista(), 48000), 'La estructura 3D es alcista: no da nivel de salida para un SHORT');
  assert.equal(sinCifra('LONG', bajista(), 48000), 'La estructura 3D es bajista: no da nivel de salida para un LONG');
  assert.equal(sinCifra('SHORT', bajista({ state: 'mixed', invalidation_level: null }), 48000), 'Estructura 3D mixta: no da nivel de salida');
  assert.equal(sinCifra('SHORT', { timeframe: '3d' }, 48000), 'Sin dato: la estructura 3D no está medida');
  assert.equal(sinCifra('SHORT', null, 48000), 'Sin dato: la estructura 3D no está medida', 'la ruta caida');
  assert.equal(sinCifra('SHORT', bajista({ choch_level: null, invalidation_level: null }), 48000), 'Sin dato: la estructura 3D llega sin nivel');
  assert.equal(sinCifra('NEUTRAL', bajista(), 48000), 'Sin lado: no hay tesis que invalidar');
  assert.match(largo('SHORT', bajista(), null)['Salir si'], /precio actual sin dato/, 'sin precio no se sabe si ya se cruzo');
});

test('confirmar · cada lado rompe su extremo, tambien con la estructura mixta', () => {
  assert.match(largo('SHORT', bajista(), 48000).Confirmar, /^Cierre 3D bajo 45,000 /);
  assert.match(largo('LONG', alcista(), 70000).Confirmar, /^Cierre 3D sobre 75,000 /);
  const mixta = { timeframe: '3d', state: 'mixed', bos_level: 60000, choch_level: 45000, last_swing_high: { price: 60000 }, last_swing_low: { price: 45000 } };
  assert.match(largo('SHORT', mixta, 48000).Confirmar, /^Cierre 3D bajo 45,000 /);
  assert.match(largo('LONG', mixta, 48000).Confirmar, /^Cierre 3D sobre 60,000 /);
  assert.match(largo('LONG', { timeframe: '3d' }, 48000).Confirmar, /^Sin dato: /);
});

test('umbral · es el que sirve la ruta, y sin el no se escribe ninguna cifra', () => {
  assert.equal(largo('NEUTRAL', bajista(), 48000).Confirmar, 'Score swing fuera de ±15 y estructura diaria confirmada');
  assert.match(largo('NEUTRAL', bajista(), 48000, NOTA.replaceAll('15', '22.5')).Confirmar, /±22\.5 /);
  for (const nota of [undefined, '', 'otra nota']) {
    const t = largo('NEUTRAL', bajista(), 48000, nota === undefined ? null : nota).Confirmar;
    assert.match(t, /umbral sin dato/); assert.doesNotMatch(t, /\d/);
  }
});

test('reparto · si el estado 3D cambia con el dia en que empiezan las barras, la tarjeta lo dice, tambien sin lado', () => {
  const tesis = (bias, regla) => {
    largo(bias, bajista(), 48000, NOTA, regla);
    return en('decision-horizons').children[2].textContent;
  };
  const frase = r => `una barra intradia cuenta. Reparto de 3d segun la sesion en que empiecen sus barras: ${r}. Reparto de 9d segun la sesion en que empiecen sus barras: HH_HL 7 de 9, mixed 2 de 9.`;
  for (const lado of ['NEUTRAL', 'SHORT', 'LONG']) {
    assert.match(tesis(lado, frase('mixed 2 de 3, LH_LL 1 de 3')), /La estructura 3D cambia según la sesión en que empiecen sus barras: mixta en 2 de 3, bajista en 1 de 3\. Aquí cuenta como mixta\./);
  }
  assert.match(tesis('NEUTRAL', frase('sin dato 1 de 3, HH_HL 2 de 3')), /sin dato en 1 de 3, alcista en 2 de 3\. Aquí cuenta como sin dato\./);
  for (const regla of [frase('LH_LL 3 de 3'), undefined, '', 'otra regla']) assert.doesNotMatch(tesis('NEUTRAL', regla), /empiecen sus barras/);
});

test('swing · el componente de una estructura rota lo dice a la vista, no solo en el title', () => {
  const nombre = why => {
    app.renderSwing({ components: [{ name: 'Estructura 1d/3d', contribution: 0, status: 'neutral', why }] });
    return en('swing-body').walk().find(n => n.classList.contains('swing-component-name')).textContent;
  };
  assert.equal(nombre('1d rota, no vota: la estructura alcista de 1d ya está rota'), 'Estructura 1d/3d · 1d rota');
  assert.equal(nombre('1d y 3d rotas, no votan: x'), 'Estructura 1d/3d · 1d y 3d rotas');
  for (const why of ['Maximos/minimos ascendentes', undefined, null]) assert.equal(nombre(why), 'Estructura 1d/3d');
});

// ------------------------------------------------------------------------------------------------ 5 · el grafico
function grafico(marco) {
  const lineas = []; let marcas = null;
  app.state.series.price = { createPriceLine: o => { lineas.push(o); return o; }, removePriceLine() {} };
  app.state.priceMarkers = { setMarkers: m => { marcas = m; } };
  app.state.priceMode = 'intraday';
  app.renderStructureLevels({ horizons: marco ? { '4h': marco } : {} }, {}, {});
  const bos = lineas.find(l => l.title === 'BOS 4h');
  const lista = Array.from(marcas || []);  // del contexto de la pagina al de la prueba
  return { textos: lista.map(m => m.text).filter(Boolean), marcas: lista, bos: bos && bos.color };
}
const p = (price, h) => ({ price, timestamp: `2026-12-2${h}T00:00:00+00:00` });
const C = app.COLORS || { green: '#39d98a', red: '#ff5f69', text: '#949ba4' };

test('pivotes · la letra sale de comparar con el anterior de su clase', () => {
  const sol = { state: 'mixed', bos_level: 59.87, previous_swing_high: p(62.51, 0), last_swing_high: p(59.87, 2), previous_swing_low: p(55, 1), last_swing_low: p(56, 3) };
  assert.deepEqual(grafico(sol).textos, ['LH', 'HL']);
  assert.deepEqual(grafico({ ...sol, last_swing_high: p(62.52, 2), last_swing_low: p(54.99, 3) }).textos, ['HH', 'LL']);
  assert.deepEqual(grafico({ ...sol, last_swing_high: p(62.51, 2) }).textos, ['igual', 'HL']);
  const primero = grafico({ ...sol, previous_swing_high: null, previous_swing_low: null });
  assert.deepEqual([primero.textos, primero.marcas.length], [[], 2], 'el primero se marca y va sin letra');
  assert.deepEqual(grafico(null).marcas, [], 'sin estructura no hay marcas');
});

test('BOS · el color es el de su lado', () => {
  const de = state => grafico({ state, bos_level: 60 }).bos;
  assert.deepEqual([de('HH_HL'), de('LH_LL')], [C.green, C.red]);
  assert.ok(![C.green, C.red].includes(de('mixed')), 'en una mixta es una referencia, sin lado');
});

// ------------------------------------------------------------------------------------------------ 3 · las barreras
const zona = extra => ({ low: 48035, high: 48862, score: 76, difficulty: 'fuerte', touches: 5, high_rejections: 5, low_rejections: 0, reaction_atr: 2, volume_multiple: 1.2, distance_pct: 1, ...extra });
const pinta = (z, clase = 'support') => app.renderBarrierZone('X', z, clase).textContent;

test('barreras · dice cuantos rechazos son de su lado, y FUERTE pide al menos uno propio', () => {
  const soporte = pinta(zona());
  assert.match(soporte, /5 rechazos: 0 como soporte, 5 como resistencia;/);
  assert.match(soporte, /SIN RECHAZO PROPIO 76\/100/); assert.doesNotMatch(soporte, /FUERTE/);
  assert.match(pinta(zona(), 'resistance'), /FUERTE 76\/100.*5 rechazos: 5 como resistencia, 0 como soporte;/);
  assert.match(pinta(zona({ touches: 4, high_rejections: 0, low_rejections: 4 }), 'resistance'), /SIN RECHAZO PROPIO.*0 como resistencia, 4 como soporte/);
  assert.match(pinta(zona({ high_rejections: 4, low_rejections: 1 })), /FUERTE 76/, 'con uno basta');
  for (const palabra of ['media', 'débil']) assert.match(pinta(zona({ difficulty: palabra })), new RegExp(`${palabra.toUpperCase()} 76`));
});

test('barreras · sin las cuentas por lado no se dice FUERTE ni un cero', () => {
  const t = pinta(zona({ high_rejections: null, low_rejections: undefined }));
  assert.match(t, /LADO SIN DATO 76\/100.*5 rechazos, de qué lado sin dato/); assert.doesNotMatch(t, /FUERTE|0 como|null|undefined/);
  assert.match(pinta(null), /SIN NIVEL/);
});

// ------------------------------------------------------------------------------------------------ 6 · los diez niveles
test('libro · el mayor de diez niveles: a menos de dos ticks no hay nada que ver', () => {
  const fila = (symbol, mid, ticks, tick) => ({ symbol, mid_px: mid, d: ticks * tick / mid * 100 });
  const di = f => app.mayorDeDiez(f, f.d);
  for (const [s, mid, tick] of [['BTCUSDT_PERP.A', 48000.05, 0.1], ['ETHUSDT_PERP.A', 1485.995, 0.01], ['SOLUSDT_PERP.A', 57.445, 0.01]]) {
    for (const t of [0.5, 1.5]) assert.equal(di(fila(s, mid, t, tick)), 'pegado al precio: nada que ver', `${s} ${t}`);
    for (const t of [2, 2.5, 9.5]) assert.match(di(fila(s, mid, t, tick)), new RegExp(`^a [\\d.]+% \\(${String(t).replace('.', '\\.')} ticks\\)$`), `${s} ${t}`);
    // la foto redondea a seis decimales: el borde no se mueve
    assert.match(app.mayorDeDiez({ symbol: s, mid_px: mid }, Math.round(2 * tick / mid * 1e8) / 1e6), /\(2 ticks\)/);
  }
  assert.equal(app.mayorDeDiez({ symbol: 'BTCUSDT_PERP.A', mid_px: 48000 }, null), 'sin dato');
  assert.equal(app.mayorDeDiez({ symbol: 'BTCUSDT_PERP.A' }, 0.05), 'a 0.05%', 'sin precio medio no se cuenta en ticks');
  assert.equal(app.mayorDeDiez({ symbol: 'XRPUSDT_PERP.A', mid_px: 2 }, 0.05), 'a 0.05%');
});

test('libro · la tabla lo pinta en sus dos columnas', () => {
  app.renderOrderbook({ rows: [{ exchange: 'binance', symbol: 'SOLUSDT_PERP.A', mid_px: 57.445, spread_bps: 1.7, imbalance_l1: 0.5, imbalance_l5: 0.5, imbalance_l10: 0.5, wall_up_pct: 0.0008704, wall_down_pct: 0.0783358 }], freshness: { status: 'fresh', age_seconds: 1 } });
  const celdas = en('orderbook-body').children[0].children.map(c => c.textContent);
  assert.deepEqual(celdas.slice(-2), ['pegado al precio: nada que ver', 'a 0.0783% (4.5 ticks)']);
});

// ------------------------------------------------------------------------------------------------ 7 · la confianza
test('confianza · ninguna tasa de acierto escrita a mano', () => {
  for (const e of ['alta', 'media', 'baja', 'ALTA']) {
    const dl = new Node('dl');
    app.confianzaRow(dl, e);
    assert.match(dl.textContent, new RegExp(e.toLowerCase()));
    assert.doesNotMatch(dl.textContent, /\d|acertado|observaciones/, 'una cifra sin fecha ni moneda');
    assert.match(dl.textContent, e === 'baja' ? /SIN dirección/ : /sin dato/);
  }
  const dl = new Node('dl');
  app.confianzaRow(dl, null);
  assert.match(dl.textContent, /N\/D/);
});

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
