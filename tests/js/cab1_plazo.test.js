'use strict';
// CAB-1 · OJO9 N7: una peticion que se queda colgada no fallaba nunca. Su refresco no acababa, y «En línea» seguia verde con la
// salud de antes. Ahora tiene un plazo, se dice desde cuando no hay noticias, y el reloj la vuelve a pedir.
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const { cargarApp, Node } = require('./harness');

const RAIZ = path.join(__dirname, '..', '..', 'static');
const T0 = Date.parse('2026-12-25T12:00:00Z');
const cede = async () => { for (let i = 0; i < 8; i++) await new Promise(r => setImmediate(r)); };

/** Un reloj, y un AbortSignal.timeout y un fetch que van con el: `red.modo` 'ok' contesta, 'colgada' no contesta nunca. */
function mundo() {
  const M = { t: T0, cola: [], id: 0, red: { modo: 'ok', pedidas: [], sinPlazo: 0, vivas: 0 } };
  M.pon = (fn, ms, cada) => { M.cola.push({ id: ++M.id, a: M.t + Math.max(0, ms || 0), fn, cada }); return M.id; };
  M.quita = id => { M.cola = M.cola.filter(x => x.id !== id); };
  M.avanza = async ms => {
    const fin = M.t + ms;
    await cede();
    for (;;) {
      const x = M.cola.filter(y => y.a <= fin).sort((a, b) => a.a - b.a || a.id - b.id)[0];
      if (!x) break;
      M.t = Math.max(M.t, x.a);
      if (x.cada) x.a = M.t + x.cada; else M.quita(x.id);
      x.fn();
      await cede();
    }
    M.t = fin;
  };
  M.AbortSignal = { timeout: ms => {
    const s = { oyentes: [] };
    M.pon(() => s.oyentes.forEach(f => f()), ms);
    return s;
  } };
  M.cuerpo = () => ({ status: 'ok', services: [] });
  M.fetch = (url, op = {}) => new Promise((ok, mal) => {
    M.red.pedidas.push([(M.t - T0) / 1000, String(url)]);
    if (M.red.modo === 'cortada') { mal(new TypeError('Failed to fetch')); return; }
    if (M.red.modo === 'ok') { ok({ ok: true, status: 200, json: async () => M.cuerpo(url), text: async () => '' }); return; }
    M.red.vivas += 1;
    if (!op.signal) { M.red.sinPlazo += 1; return; }
    op.signal.oyentes.push(() => { M.red.vivas -= 1; mal(Object.assign(new Error('signal timed out'), { name: 'TimeoutError' })); });
  });
  return M;
}

async function panel(M) {
  const app = cargarApp({
    setTimeout: (fn, ms) => M.pon(fn, ms), clearTimeout: M.quita, setInterval: (fn, ms) => M.pon(fn, ms, ms), clearInterval: M.quita,
    fetch: M.fetch, AbortSignal: M.AbortSignal, __ahora: () => M.t, console: { ...console, error() {} },
    EventSource: class { constructor() { this.readyState = 1; M.pon(() => this.dice(), 0, 3000); } addEventListener() {} close() { this.readyState = 2; }
      dice() { if (this.onmessage && M.directo !== false) this.onmessage({ data: '{"rows":[],"scalp":[],"books":[]}' }); } },
  });
  vm.runInContext('Date.now = () => __ahora();', app);
  const nodos = new Map();
  app.document.getElementById = id => { if (!nodos.has(id)) { const n = new Node('div'); n.id = id; nodos.set(id, n); } return nodos.get(id); };
  app.document.hidden = false;
  for (const k of Object.keys(app)) if (/^(render|init)[A-Z]/.test(k) && k !== 'renderGlobalBar' && typeof app[k] === 'function') app[k] = () => {};
  M.cuerpo = url => (/symbols/.test(url) ? [{ symbol: 'BTCUSDT_PERP.A' }] : { status: 'ok', services: [], rows: [] });
  app.boot();
  await M.avanza(1000);
  const n = id => app.document.getElementById(id);
  return { app, texto: () => n('connection-text').textContent, punto: () => n('connection-dot').className, title: () => n('connection-text').title, error: () => n('live-error') };
}

test('el panel con la red colgada deja de decir «En línea», dice desde cuando y vuelve solo', async () => {
  const M = mundo();
  const p = await panel(M);
  assert.deepEqual([p.texto(), p.punto()], ['En línea', 'dot ok']);
  await M.avanza(14000 + 500); // el refresco de los 15 s, bien
  const ultima = M.red.pedidas.at(-1)[0];
  M.red.modo = 'colgada';
  await M.avanza(59000);
  assert.equal(M.red.sinPlazo, 0, 'todas las peticiones llevan plazo');
  await M.avanza(3000);
  const hora = new Date(T0 + ultima * 1000).toISOString().slice(11, 19);
  assert.equal(p.texto(), `Sin noticias desde las ${hora} UTC`);
  assert.equal(p.punto(), 'dot bad');
  assert.match(p.title(), /se vuelve a pedir cada 15 s; el directo \(precio, delta y libro\) sí llega/i);
  await M.avanza(60000); // sigue diciendo la misma hora: es la de la ultima, no la del ultimo intento
  assert.equal(p.texto(), `Sin noticias desde las ${hora} UTC`);
  assert.match(p.error().textContent, /^Error: \/api\//);
  assert.match(p.error().title, /sin respuesta en 35 s, desde las 12:01:\d\d UTC$/);
  assert.ok(M.red.pedidas.filter(([, u]) => u === '/api/healthz').length >= 3, 'se vuelve a pedir');
  M.red.modo = 'ok';
  await M.avanza(80000); // el contexto se pide cada 60 s
  assert.deepEqual([p.texto(), p.punto(), p.error().textContent], ['En línea', 'dot ok', 'Sin errores']);
});

test('CONTROL: un minuto normal, y hasta con una respuesta de 20 s, no dice que falten noticias', async () => {
  const M = mundo();
  const p = await panel(M);
  for (let k = 0; k < 120; k++) { await M.avanza(1000); assert.equal(p.texto(), 'En línea'); }
  const deVerdad = M.fetch;
  p.app.fetch = (u, op) => new Promise(ok => M.pon(() => ok(deVerdad(u, op)), 20000));
  for (let k = 0; k < 120; k++) { await M.avanza(1000); assert.equal(p.texto(), 'En línea', `a los ${k} s`); }
});

function datos(M) {
  const ctx = vm.createContext({ console, URL, fetch: M.fetch, AbortSignal: M.AbortSignal, setTimeout: (f, ms) => M.pon(f, ms), __ahora: () => M.t });
  ctx.window = { location: { origin: 'http://x' } };
  vm.runInContext('Date.now = () => __ahora();', ctx);
  vm.runInContext(fs.readFileSync(path.join(RAIZ, 'mesa/mesa-datos.js'), 'utf8'), ctx);
  return ctx;
}

test('mesa, flujo, libro y terminal: la colgada vuelve a los 35 s con su motivo y la hora de la ultima respuesta', async () => {
  const M = mundo();
  const d = datos(M);
  M.red.modo = 'colgada';
  let r = null;
  d.pedir('/api/x', {}).then(x => { r = x; });
  await M.avanza(34900);
  assert.equal(r, null);
  await M.avanza(200);
  assert.deepEqual([r.ok, r.http, r.motivo], [false, 0, 'sin respuesta en 35 s']); // nunca contesto: no hay hora que dar
  M.red.modo = 'ok';
  assert.equal((await d.pedir('/api/x', {})).ok, true);
  const hora = new Date(M.t).toISOString().slice(11, 19);
  M.red.modo = 'colgada';
  d.pedir('/api/x', {}).then(x => { r = x; });
  await M.avanza(36000);
  assert.equal(r.motivo, `sin respuesta en 35 s · sin noticias de la API desde las ${hora} UTC`);
});

test('el reintento de los 2 s es para la conexion cortada, no para la que agoto el plazo', async () => {
  for (const [modo, cuantas] of [['cortada', 2], ['colgada', 1]]) {
    const M = mundo();
    M.red.modo = modo;
    let fallo = null;
    datos(M).pideOtraVez('/api/x', {}).catch(e => { fallo = e; });
    await M.avanza(80000);
    assert.ok(fallo);
    assert.equal(M.red.pedidas.length, cuantas, modo);
  }
});

test('ninguna pagina pide nada por fuera del plazo', () => {
  const ficheros = ['js', 'mesa', 'flujo', 'libro', 'terminal', 'espacio'].flatMap(c => fs.readdirSync(path.join(RAIZ, c)).filter(f => f.endsWith('.js')).map(f => path.join(c, f)));
  const usos = ficheros.flatMap(f => [...fs.readFileSync(path.join(RAIZ, f), 'utf8').matchAll(/\bfetch\(.*/g)].map(m => `${f}: ${m[0]}`));
  assert.equal(usos.length, 2, usos.join('\n'));
  assert.ok(usos.some(u => /^js\/02-canal\.js: fetch\(path, conPlazo\(/.test(u)) && usos.some(u => /^mesa\/mesa-datos\.js: fetch\(url, Object\.assign\(\{\}, opciones, plazo\)\)/.test(u)), usos.join('\n'));
});
