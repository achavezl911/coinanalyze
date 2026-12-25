'use strict';
// PAN-4: lo que dicen la mesa y el panel cuando el dato va mal (colector parado, ruta caida, null, ventana a medias).
const test = require('node:test');
const assert = require('node:assert');
const { lee, ficherosDe, AHORA, dice } = require('./claves-paginas.js');

const paginas = {};
const abre = (html, hash = '') => (paginas[html] = paginas[html] || lee(ficherosDe(html), { hash }));
const mesa = () => abre('mesa.html', '#scalp/BTC');
const panel = () => abre('index.html');
const iso = (seg) => new Date(AHORA - seg * 1000).toISOString();
const ok = (datos) => ({ ok: true, http: 200, datos });
const puntos = (caja) => caja.children.map((f) => f.children[0].className);

// ------------------------------------------------------------------------------------------------ 8 · los servicios
test('8: un colector que no late sale en rojo con su edad y su limite, y uno sin latido tambien', async () => {
  const m = await mesa();
  const caja = m.nodo('div');
  m.evalua('pintarServicios')(ok({ collectors: {
    ingest: { status: 'ok', lag_seconds: 297, stale_after_seconds: 420 },
    ws: { status: 'stale', lag_seconds: 9000, stale_after_seconds: 90 },
    scalp: { status: null, lag_seconds: null, stale_after_seconds: 90 },
    daily: { status: 'degraded', lag_seconds: 5, stale_after_seconds: 3900 },
    api: { status: 'ok', lag_seconds: 80000, stale_after_seconds: 180 },
  } }), caja);
  assert.deepEqual(puntos(caja), ['punto ok', 'punto mal', 'punto mal', 'punto rancio', 'punto ok']);
  const [ingest, ws, scalp, , api] = caja.children.map(dice);
  assert.match(ingest, /hace 297 s · límite 420 s/);
  assert.match(ws, /sin latir hace 9,?000 s · límite 90 s/);
  assert.match(scalp, /sin latido$/);
  assert.match(api, /contesta$/);
});

test('8: ruta caida o sin colectores, ninguna luz verde; y las verdes se apagan si la ruta deja de contestar', async () => {
  const m = await mesa();
  for (const sobre of [{ ok: false, http: 503, datos: null }, ok({}), ok({ collectors: {} })]) {
    const caja = m.nodo('div');
    m.evalua('pintarServicios')(sobre, caja);
    assert.ok(!JSON.stringify(caja.children.map((n) => [n.className, ...n.children.map((x) => x.className)])).includes('punto ok'));
  }
  const caja = m.nodo('div');
  m.evalua('pintarServicios')(ok({ collectors: { ws: { status: 'ok', lag_seconds: 1 }, scalp: { status: 'stale', lag_seconds: 500 } } }), caja);
  m.evalua('apagarServicios')(caja);
  assert.deepEqual(puntos(caja), ['punto rancio', 'punto mal']);
});

test('8: healthz se pide y se pinta, con los nombres de lo que falla', async () => {
  const salud = (await mesa()).evalua('saludGeneral');
  assert.equal(salud(ok({ status: 'ok' })), 'salud general: ok');
  assert.equal(salud(ok({ status: 'degraded', missing_services: ['ws', 'scalp'], informative_services: [{ service: 'calendar', failing: true }] })),
    'salud general: degradada · sin latido: ws, scalp · fuentes calladas: calendar');
  assert.match(salud({ ok: false, http: 502, datos: null }), /sin dato \(healthz dio HTTP 502\)/);
  // el que dejo de latir no lo nombra healthz (su palabra sigue siendo «ok»): no se calla, ni se culpa a la fuente informativa
  const mudo = { status: 'degraded', services: [{ service: 'ws', status: 'ok' }, { service: 'libro', status: 'degraded' }],
    informative_services: [{ service: 'libro', failing: true }] };
  assert.equal(salud(ok(mudo)), 'salud general: degradada · healthz no dice cuál: la edad de cada proceso, abajo · fuentes calladas: libro');
  assert.equal(salud(ok({ ...mudo, services: [{ service: 'scalp', status: 'error' }] })),
    'salud general: degradada · con fallo: scalp · fuentes calladas: libro');
});

// ---------------------------------------------------------------------------------------------------- 9 · LEARN
test('9: LEARN pinta los `frames`: los 12 ultimos, el mas nuevo arriba, y dice de cuantos', async () => {
  const m = await mesa();
  const caja = m.nodo('div');
  const frames = Array.from({ length: 188 }, (_, i) => ({
    observed_at: iso((188 - i) * 60), logic_version: 'v7', evidence: { state: `estado ${i}`, confidence: 'media' } }));
  m.evalua('pintarLearn')(ok({ since: iso(12000), until: iso(0), count: 188, truncated: false, limit: 500, frames }), caja);
  const t = dice(caja);
  assert.match(t, /estado 187.*estado 176/);
  assert.ok(!t.includes('estado 175 '));
  assert.match(t, /las últimas 12 de 188 decisiones/);
  assert.match(t, /08:40 UTC a 12:00 UTC/);
});

test('9: ventana vacia, clave ausente y ruta caida son tres cosas distintas', async () => {
  const m = await mesa();
  const pinta = (s) => { const c = m.nodo('div'); m.evalua('pintarLearn')(s, c); return dice(c); };
  assert.match(pinta(ok({ since: iso(3600), until: iso(0), frames: [] })), /ninguna decisión guardada de 11:00 UTC a 12:00 UTC/);
  assert.match(pinta(ok({ rows: [{}] })), /no trae `frames`: sin dato/);
  assert.match(pinta({ ok: false, http: 500, datos: null }), /500/);
  assert.match(pinta(ok({ frames: [{ observed_at: null, evidence: null, logic_version: null }] })), /sin dato sin dato sin dato sin dato/);
});

// ------------------------------------------------------------------------------------------- 14 · Acum. spot reinicia
test('14: «Acum. spot» dice donde vuelve a empezar, con la fecha y los minutos que faltan', async () => {
  const p = await panel();
  const f = (d, cumulative_spot, spot_2v_minutes = 1440) => ({ session_date: `2026-12-${d}`, cumulative_spot, spot_2v_minutes, session_expected_minutes: 1440 });
  const rows = [f(20, 270e6), f(21, 280.8e6), f(22, null, 1310), f(23, 5.5e6), f(24, -29.2e6)];
  const r = p.evalua('reiniciosDelAcumulado')(rows);
  assert.deepEqual([...r.keys()].map((x) => x.session_date), ['2026-12-22', '2026-12-23']);
  assert.equal(r.get(rows[3]).corto, 'suma nueva');
  assert.match(r.get(rows[3]).frase, /desde cero en la sesión 2026-12-23, porque a la sesión 2026-12-22 le faltan 130 de 1,?440 minutos/);
  assert.equal(r.get(rows[2]).corto, 'se corta');
  // sin huecos, nada; sin minutos servidos, lo dice sin inventar cuantos
  assert.equal(p.evalua('reiniciosDelAcumulado')([rows[0], rows[1]]).size, 0);
  assert.match(p.evalua('reiniciosDelAcumulado')([f(21, 1), f(22, null, null)]).values().next().value.frase, /2026-12-22 no tiene CVD spot/);
});

test('14: la tabla y su nota lo ensenan, y con la serie entera quedan como antes', async () => {
  const p = await panel();
  const fila = (d, c, m = 1440) => ({ session_date: `2026-12-${d}`, cumulative_spot: c, spot_2v_minutes: m, session_expected_minutes: 1440 });
  const pinta = (rows) => { try { p.evalua('renderDaily')({ rows, streak: 1 }); } catch (e) { assert.fail(e.stack); } return p.id('daily-sources').textContent; };
  assert.match(pinta([fila(21, 280.8e6), fila(22, null, 1310), fila(23, 5.5e6)]), /Acum\. spot: vuelve a sumar desde cero en la sesión 2026-12-23/);
  assert.ok(!pinta([fila(20, 1e6), fila(21, 2e6)]).includes('Acum. spot:'));
});

// --------------------------------------------------------------------------------- 16 y 18 · la nota de la ballena
test('16 y 18: la nota de la ballena lee su umbral de la ruta y la hora es UTC de verdad', async () => {
  const p = await panel();
  const nota = (bars, sobre) => { p.evalua('renderWhaleActivity')(bars, sobre); return p.id('whale-note').textContent; };
  const vacia = nota([{ time: 1, value: 0 }], { tramo_no_medible: { umbral_usd: 5e6 } });
  assert.match(vacia, /por encima del umbral \(.*5\.?0*\s?M/);
  assert.ok(!/20[ .,]?118|nunca se alcanza/.test(vacia));
  assert.match(nota([{ time: 1, value: 0 }], {}), /umbral sin dato/);
  const antes = process.env.TZ;
  process.env.TZ = 'America/Mexico_City';
  try {
    assert.match(nota([{ time: Date.parse('2026-12-24T03:15:00Z') / 1000, value: 14.2e6 }], {}), /24\/12,? 03:15 UTC/);
  } finally { if (antes === undefined) delete process.env.TZ; else process.env.TZ = antes; }
});

test('CTR1-N2: con dos ventanas o mas el grafico sale y la nota sigue diciendo cuantas son y la ultima', async () => {
  const p = await panel();
  const cubos = (ultima) => [{ time: Date.parse('2026-12-23T03:15:00Z') / 1000, value: 6e6 }, { time: Date.parse('2026-12-23T03:30:00Z') / 1000, value: 0 },
    { time: Date.parse('2026-12-24T03:15:00Z') / 1000, value: ultima }];
  const pinta = (ultima) => { p.evalua('renderWhaleActivity')(cubos(ultima), {}); return p.id('whale-note'); };
  const nota = pinta(14.2e6);
  assert.equal(nota.hidden, false);
  assert.equal(p.id('whale-chart').hidden, false);
  assert.match(nota.textContent, /^2 de 3 ventanas de 15 min .*14[.,]2/);
  assert.notEqual(pinta(-7e6).textContent, '', 'la nota sigue ahi');
  assert.match(p.id('whale-note').textContent, /7[.,]0/);
});

// --------------------------------------------------------------------------------- 17 · las cifras que nunca salian
test('17: las tres medias del funding salen con su ventana, y la que falta dice «Sin dato»', async () => {
  const p = await panel();
  p.evalua('renderFunding')({ current_pct: 0.01, history_avg_pct: { '8h': 0.0123, '24h': -0.004, '7d': null },
    coverage: { '8h': { complete: true }, '24h': { complete: false } } });
  const t = dice(p.id('funding-list'));
  assert.match(t, /Media 8h \+?0\.0123\S* Media 24h -0\.004\d*\S* · parcial Media 7d Sin dato/);
});

// ------------------------------------------------------------------------------------------- 21 · los pequenos
test('21: un solo color para el signo del funding: positivo en rojo, tambien en el mapa por dia', async () => {
  const p = await panel();
  assert.deepEqual([0.01, -0.01, 0, null].map(p.evalua('claseFunding')), ['negative', 'positive', 'neutral', 'neutral']);
  const color = (v, coste) => p.evalua('celdaHeat')({ pct_8h: v }, 1, '%', 1, coste).style.background;
  assert.match(color(1, true), /255,105,120/);
  assert.match(color(-1, true), /47,213,138/);
  assert.match(color(1), /47,213,138/); // el interes abierto sigue como estaba
});

test('21: la columna «cobertura» dice la cobertura y de que pata falta', async () => {
  const c = (await mesa()).evalua('coberturaDe');
  assert.equal(c({ coverage_status: 'complete' }), 'completa');
  assert.equal(c({ coverage_status: 'partial', spot_coverage_status: 'partial', futures_coverage_status: 'complete' }), 'parcial: spot');
  assert.equal(c({ coverage_status: 'unavailable', spot_coverage_status: 'unavailable', futures_coverage_status: 'unavailable' }), 'sin filas: spot y futuros');
  assert.equal(c({ window: '1m' }), 'sin dato');
});

// ------------------------------------------------------------------------------------------- 22 · «Foto N s»
const FOTO = (mas = {}) => ({ generated_at: iso(5), snapshot: { ts: iso(20), price_cutoff_at: iso(60), metrics_cutoff_at: iso(80), ...mas },
  data_confidence: { combined_book_lag_seconds: 2 }, data_quality: { collectors: { ingest: { status: 'ok' }, ws: { status: 'ok' }, scalp: { status: 'ok' } } } });
test('22: la edad es la del dato mas viejo, no la de la respuesta', async () => {
  const f = (await panel()).evalua('datoMasViejo');
  assert.deepEqual([...f(FOTO(), AHORA)], ['el cierre de OI, funding y liquidaciones', 80]);
  assert.deepEqual([...f(FOTO({ ts: iso(4000) }), AHORA)], ['la foto de métricas', 4000]);
  assert.deepEqual([...f({ ...FOTO(), data_confidence: {} }, AHORA)], ['el libro combinado', null]);
  assert.equal(f({}, AHORA)[1], null);
});

test('22: con la ingesta parada la pildora se pone roja aunque la respuesta sea de hace 5 s', async () => {
  const p = await panel();
  const pinta = (sobre) => {
    p.id('foto-edad').textContent = '';
    p.evalua('(s) => { state.sobre = s; state.generatedAt = s.generated_at; pintarEdadFoto(); }')(sobre);
    return [p.id('foto-edad').textContent, p.id('foto-edad').className];
  };
  assert.deepEqual(pinta(FOTO()), ['Foto 80s', 'live-pill positive']);
  const parada = FOTO({ ts: iso(4000), metrics_cutoff_at: iso(4000) });
  parada.data_quality.collectors.ingest.status = 'stale';
  assert.deepEqual(pinta(parada), ['Foto 67min', 'live-pill negative']);
  assert.deepEqual(pinta(FOTO({ metrics_cutoff_at: null })), ['Foto sin dato', 'live-pill negative']);
});

test('una bolsa del libro sin fila (null) no revienta la seccion', async () => {
  const p = await panel();
  const r = p.evalua(`(() => { state.sobre = { orderbook: { binance: null, bybit: { exchange: 'bybit' }, freshness: {} } };
    return sobreOrderbook('no hay sobre'); })()`);
  assert.deepEqual(r.rows.map((x) => x.exchange), ['bybit']);
});

// ------------------------------------------------------------------------- PAN4-N2 · los latidos en las tablas del panel
const COLECTORES = { ws: { stale_after_seconds: 90 }, ingest: { stale_after_seconds: 420 }, daily: { stale_after_seconds: 3900 } };
const juzga = async (svc, salud = {}, collectors = COLECTORES) => {
  const p = await panel();
  p.evalua('(s) => { state.sobre = s; }')({ data_quality: { collectors } });
  return p.evalua('latidoDe')(svc, salud);
};
test('N2: la palabra de healthz se juzga con su edad y el limite servido, con el borde justo', async () => {
  const estado = async (...a) => (await juzga(...a)).estado;
  assert.deepEqual(await Promise.all([90, 90.1, 3600].map((s) => estado({ service: 'ws', status: 'ok', lag_seconds: s }))),
    ['ok', 'sin latir', 'sin latir']);
  // las partes de un colector llevan su limite; la pasada diaria, el suyo de una hora larga
  for (const [service, limite] of [['ws:0/1', 90], ['ws-binance:0/1', 90], ['ingest:metrics_5m', 420], ['daily', 3900]]) {
    const { limite: l, vive } = await juzga({ service, status: 'ok', lag_seconds: limite });
    assert.deepEqual([l, vive], [limite, true], service);
    assert.equal(await estado({ service, status: 'ok', lag_seconds: limite + 1 }), 'sin latir', service);
  }
  // un informativo, con el que sirve healthz
  assert.equal(await estado({ service: 'libro', status: 'ok', lag_seconds: 901 }, { informative_services: [{ service: 'libro', max_age_seconds: 900 }] }), 'sin latir');
  // ausente: ni palabra, ni edad, ni limite se dan por buenos; y un fallo escrito no se tapa
  assert.equal(await estado({ service: 'ws', status: null, lag_seconds: 1 }), 'sin latido');
  assert.equal(await estado({ service: 'ws', status: 'ok', lag_seconds: null }), 'sin juzgar');
  assert.equal(await estado({ service: 'ws', status: 'ok', lag_seconds: 1 }, {}, {}), 'sin juzgar');
  assert.equal(await estado({ service: 'ws', status: 'degraded', lag_seconds: 1 }), 'degraded');
});

test('N2: con un colector muerto hace una hora, ni la barra ni las dos tablas dicen ok', async () => {
  const p = await panel();
  const salud = { status: 'degraded', services: [
    { service: 'ws', status: 'ok', lag_seconds: 3600, updated_at: iso(3600) }, { service: 'daily', status: 'ok', lag_seconds: 3500, updated_at: iso(3500) }] };
  p.evalua('(s) => { state.sobre = s; }')({ data_quality: { collectors: COLECTORES } });
  p.evalua('renderGlobalBar')(salud);
  assert.deepEqual([p.id('live-sources').textContent, p.id('live-sources').className], ['Fuentes 1/2', 'live-pill estado-malo']);
  p.evalua('renderHealth')(salud);
  assert.deepEqual(p.id('health-services').children.map((x) => [dice(x), x.children[1].className]),
    [['ws sin latir · hace 3,600 s · límite 90 s', 'estado-malo'], ['daily ok · hace 3,500 s · límite 3,900 s', '']]);
  p.evalua('renderQuality')({ rows: [] }, salud);
  const filas = p.id('quality-body').children.map((f) => [f.children[1].textContent, f.children[1].className, f.children[3].className]);
  assert.deepEqual(filas, [['sin latir', 'estado-malo', 'estado-aviso'], ['ok', 'estado-ok', 'neutral']]);
  // sin edad, ni «ok» ni 0 s
  p.evalua('renderQuality')({ rows: [] }, { services: [{ service: 'ws', status: 'ok', lag_seconds: null }] });
  const mudo = p.id('quality-body').children[0].children;
  assert.deepEqual([mudo[1].textContent, mudo[1].className, mudo[3].className], ['sin juzgar', 'estado-malo', 'estado-aviso']);
  assert.match(mudo[3].textContent, /^N\/D/);
});

// ------------------------------------------------------------------------------- PAN4-N3 · de donde es la hora del panel
test('N3: el pie del panel dice de que zona son sus horas, con el desfase de verdad, y lo que es UTC lo dice', async () => {
  const antes = process.env.TZ;
  const bajo = async (zona) => {
    process.env.TZ = zona;
    const p = await lee(ficherosDe('index.html'));
    return [p.id('zona-horaria').textContent, p.evalua('dateTime')('2026-12-24T03:15:00Z').replace(/\s+/g, ' ')];
  };
  try {
    assert.deepEqual(await bajo('America/Mexico_City'), ['Horas de tu navegador, UTC-6, salvo donde dice UTC.', '23/12/2026, 21:15:00']);
    assert.deepEqual(await bajo('UTC'), ['Horas de tu navegador, UTC.', '24/12/2026, 03:15:00']);
    assert.match((await bajo('Asia/Kolkata'))[0], /UTC\+5:30,/);
  } finally { if (antes === undefined) delete process.env.TZ; else process.env.TZ = antes; }
  const utc = (await panel()).evalua('fechaUTC');
  assert.deepEqual(['2026-12-24T19:12:03.381462Z', '2026-12-24T19:12:00+00:00', null].map(utc), ['2026-12-24 19:12:03.381462 UTC', '2026-12-24 19:12:00 UTC', '—']);
  const p = await panel();
  p.evalua('renderPortada')({ ventana: { desde: '2026-12-17T19:11:00Z', hasta: '2026-12-24T19:12:03Z' }, veredicto: {}, pruebas: [], fin_abierto: true }, null);
  assert.equal(p.id('portada-ventana').textContent, '2026-12-17 19:11:00 UTC → 2026-12-24 19:12:03 UTC · fin abierto');
});
