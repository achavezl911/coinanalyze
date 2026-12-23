'use strict';
// VIVO1 · /panel con el directo (/api/stream) muerto lo dice, aunque la salud este bien, y vuelve solo. Corre el boot() y el
// refreshOverview() de verdad contra un reloj, un EventSource y un servidor falsos: nada espera de verdad. El EventSource hace
// lo que el del navegador: sin red, readyState 0 y lo reintenta el a los 5 s; con una respuesta que no es 200, readyState 2 y
// no lo intenta mas. El servidor admite cuatro conexiones, como nginx, y manda un mensaje cada 3 s, como stream_generator.
const test = require('node:test');
const assert = require('node:assert/strict');
const vm = require('node:vm');
const { cargarApp, Node } = require('./harness');

const T0 = Date.parse('2026-12-23T12:00:00Z');
const FRASE = 'Las cifras de la pantalla se refrescan por sondeo; las del directo (precio, delta y libro) no llegan.';
const TODO = { rows: [{ symbol: 'BTC', last_px: 100, delta_5s: 1 }, { symbol: 'ETH', last_px: 7, delta_5s: -1 }],
  scalp: [{ symbol: 'BTCUSDT_PERP.A', fut_delta_5s: 5 }], books: [{ symbol: 'BTCUSDT_PERP.A', imbalance_l5: 0.6, spread_bps: 1 }] };

function mundo() {
  const M = { t: T0, cola: [], id: 0, fuentes: [], modo: 'ok', payload: TODO, plazas: 4, maxVivas: 0, abiertas: [] };
  M.pon = (fn, ms, cada) => { M.cola.push({ id: ++M.id, a: M.t + Math.max(0, ms), fn, cada }); return M.id; };
  M.quita = id => { M.cola = M.cola.filter(x => x.id !== id); };
  const asienta = async () => { for (let i = 0; i < 6; i++) await new Promise(r => setImmediate(r)); };
  M.avanza = async ms => {
    const fin = M.t + ms;
    await asienta();
    for (;;) {
      const x = M.cola.filter(y => y.a <= fin).sort((a, b) => a.a - b.a || a.id - b.id)[0];
      if (!x) break;
      M.t = Math.max(M.t, x.a);
      if (x.cada) x.a = M.t + x.cada; else M.quita(x.id);
      x.fn();
      await asienta();
    }
    M.t = fin;
  };
  M.conectadas = () => M.fuentes.filter(f => f.readyState === 1).length;
  // la red se corta (reinicio de la API): el navegador se entera y lo reintenta el
  M.corta = () => { for (const f of M.fuentes) if (f.readyState === 1) f.corta(); };
  return M;
}

function fuenteDe(M, pestaña) {
  return class {
    constructor(url) {
      assert.equal(url, '/api/stream');
      Object.assign(this, { readyState: 0, oyentes: {}, pestaña });
      M.fuentes.push(this);
      M.abiertas.push([pestaña, M.t]);
      M.maxVivas = Math.max(M.maxVivas, M.fuentes.filter(f => f.pestaña === pestaña && f.readyState !== 2).length);
      M.pon(() => this.pide(), 10);
    }
    addEventListener(tipo, fn) { this.oyentes[tipo] = fn; }
    close() { this.readyState = 2; M.quita(this.latido); M.quita(this.vuelve); }
    corta() {
      M.quita(this.latido);
      this.readyState = 0;
      this.vuelve = M.pon(() => this.pide(), 5000);
      this.onerror({});
    }
    pide() {
      if (this.readyState !== 0) return;
      if (M.modo === 'sin red') { this.corta(); return; }
      if (M.modo === '503' || M.conectadas() >= M.plazas) { this.readyState = 2; this.onerror({}); return; }
      this.readyState = 1;
      this.onopen({});
      const manda = () => {
        if (M.modo === 'mudo') return;
        if (M.modo === 'degradado') { if (this.oyentes.status) this.oyentes.status({ data: '{"status":"degraded"}' }); return; }
        this.onmessage({ data: JSON.stringify(M.payload) });
      };
      this.latido = M.pon(manda, 3000, 3000);
      manda();
    }
  };
}

function pestaña(M, nombre = 'A', azar = 0) {
  const app = cargarApp({
    setTimeout: (fn, ms) => M.pon(fn, ms || 0), clearTimeout: id => M.quita(id),
    setInterval: (fn, ms) => M.pon(fn, ms, ms), clearInterval: id => M.quita(id),
    EventSource: fuenteDe(M, nombre), __ahora: () => M.t, __azar: () => azar, console: { ...console, error() {} },
  });
  vm.runInContext('Date.now = () => __ahora(); Math.random = () => __azar();', app);
  const nodos = new Map();
  app.document.getElementById = id => {
    if (!nodos.has(id)) { const n = new Node('div'); n.id = id; nodos.set(id, n); }
    return nodos.get(id);
  };
  app.document.hidden = false;
  for (const k of Object.keys(app)) if (/^(render|init)[A-Z]/.test(k) && typeof app[k] === 'function') app[k] = () => {};
  app.salud = 'ok';
  app.api = async () => [{ symbol: 'BTCUSDT_PERP.A' }, { symbol: 'ETHUSDT_PERP.A' }];
  app.maybe = async (ruta, relleno) => (ruta === '/api/healthz' ? { status: app.salud, services: [] } : relleno);
  const n = id => nodos.get(id) || new Node('div');
  return {
    app, nombre,
    texto: () => n('connection-text').textContent,
    verde: () => n('connection-dot').classList.contains('ok'),
    frase: () => n('connection-text').title || '',
    punto: () => n('connection-dot').className,
    pastilla: id => n(id).textContent,
    clase: id => n(id).className,
    ve: si => { app.document.hidden = !si; for (const fn of app.document.listeners.visibilitychange || []) fn(); },
    abiertas: () => M.fuentes.filter(f => f.pestaña === nombre).length,
    vivas: () => M.fuentes.filter(f => f.pestaña === nombre && f.readyState !== 2).length,
  };
}
async function arranca(M, ...a) { const p = pestaña(M, ...a); p.app.boot(); await M.avanza(100); return p; }

const muerto = (p, por) => {
  assert.equal(p.verde(), false, `el punto esta verde con el directo muerto (${por})`);
  assert.equal(p.texto(), 'Por sondeo, sin directo', por);
  assert.equal(p.frase(), FRASE);
  assert.equal(p.punto(), 'dot bad');
};
const sano = p => assert.deepEqual([p.texto(), p.punto(), p.frase()], ['En línea', 'dot ok', '']);

test('503 al arrancar con la salud bien: lo dice, ninguna vuelta del sondeo lo tapa, y vuelve solo cuando hay plaza', async () => {
  const M = mundo();
  M.modo = '503';
  const p = await arranca(M);
  muerto(p, 'al arrancar');
  await M.avanza(16000);
  muerto(p, 'tras un refresco');
  assert.equal(p.abiertas(), 1, 'no se intenta antes de tiempo');
  await M.avanza(8000);
  assert.equal(p.pastilla('live-price'), '', 'no se escribe nada que no llego');
  M.modo = 'ok';
  await M.avanza(10000);
  sano(p);
  assert.deepEqual([p.abiertas(), p.vivas(), M.maxVivas], [2, 1, 1]);
  assert.match(p.pastilla('live-price'), /^Px /);
});

test('muere a mitad: el navegador reintenta (0), le dan 503 (2) y la pagina abre otro; las pastillas cuentan su edad', async () => {
  const M = mundo();
  const p = await arranca(M);
  await M.avanza(20000);
  sano(p);
  const px = p.pastilla('live-price');
  M.corta();
  muerto(p, 'recien cortado');
  M.modo = '503';
  await M.avanza(28000);
  assert.equal(p.pastilla('live-price'), px);
  await M.avanza(5000);
  assert.match(p.pastilla('live-price'), /^Px [^·]* · hace 35 s$/);
  assert.equal(p.clase('live-price'), 'live-pill neutral');
  const s = Number(/hace (\d+) s/.exec(p.pastilla('live-book'))[1]);
  await M.avanza(1000);
  assert.ok(p.pastilla('live-book').endsWith(` · hace ${s + 1} s`), 'la edad corre sola: ' + p.pastilla('live-book'));
  muerto(p, 'a los 35 s');
  M.modo = 'ok';
  await M.avanza(70000);
  sano(p);
  assert.equal(p.pastilla('live-price'), px, 'con el mensaje se va la edad');
  assert.deepEqual([p.vivas(), M.maxVivas], [1, 1]);
});

test('reinicio de la API con cuatro pestañas: vuelven las cuatro, no a la vez, y nunca hay dos por pestaña', async () => {
  const M = mundo();
  const ps = [];
  for (const [k, azar] of [['A', 0], ['B', 0.3], ['C', 0.6], ['D', 0.999]]) ps.push(await arranca(M, k, azar));
  const quinta = await arranca(M, 'E', 0.5);
  ps.forEach(sano);
  muerto(quinta, 'la quinta');
  M.modo = '503';
  M.corta();
  const desde = M.t;
  await M.avanza(12000);
  ps.forEach(p => muerto(p, 'reiniciando ' + p.nombre));
  M.modo = 'ok';
  M.plazas = 5;
  await M.avanza(60000);
  [...ps, quinta].forEach(sano);
  const segundas = M.abiertas.filter(([k, t]) => k !== 'E' && t > desde).map(x => x[1]);
  assert.equal(segundas.length, 4);
  assert.ok(new Set(segundas).size === 4 && Math.max(...segundas) - Math.min(...segundas) > 5000, 'las cuatro a la vez');
  assert.deepEqual([M.conectadas(), M.maxVivas], [5, 1]);
});

test('abierta y muda: a los 30 s aun esta viva, a los 31 no; se cambia por otra y nunca hay dos', async () => {
  const M = mundo();
  const p = await arranca(M);
  M.modo = 'mudo'; // el ultimo mensaje llego en T0 + 10 ms
  await M.avanza(T0 + 30000 - M.t);
  sano(p);
  assert.doesNotMatch(p.pastilla('live-price'), /hace/);
  await M.avanza(1100);
  muerto(p, 'a los 31 s');
  assert.match(p.pastilla('live-price'), / · hace 31 s$/);
  assert.equal(p.vivas(), 0, 'la muda se suelta');
  M.modo = 'ok';
  await M.avanza(30100);
  sano(p);
  assert.deepEqual([p.abiertas(), p.vivas(), M.maxVivas], [2, 1, 1]);
});

test('muda desde el principio: espera, no verde, y a los 31 s muerta', async () => {
  const M = mundo();
  M.modo = 'mudo';
  const p = await arranca(M);
  assert.deepEqual([p.texto(), p.punto()], ['Esperando el directo', 'dot']);
  await M.avanza(T0 + 30000 - M.t);
  assert.equal(p.texto(), 'Esperando el directo');
  await M.avanza(1000);
  muerto(p, 'a los 31 s');
});

test('el servidor contesta «degraded»: no llegan cifras y se dice, pero la conexion sirve y no se cambia', async () => {
  const M = mundo();
  const p = await arranca(M);
  M.modo = 'degradado';
  await M.avanza(120000);
  muerto(p, 'degradado');
  assert.deepEqual([p.abiertas(), p.vivas()], [1, 1]);
  M.modo = 'ok';
  await M.avanza(3000);
  sano(p);
});

test('oculta no lo intenta; al verse, enseguida, y un solo intento', async () => {
  const M = mundo();
  const p = await arranca(M);
  p.ve(false);
  M.modo = '503';
  M.corta();
  await M.avanza(3600000);
  assert.equal(p.abiertas(), 1, 'una pestaña oculta gasta plazas');
  M.modo = 'ok';
  p.ve(true);
  assert.equal(p.abiertas(), 2);
  await M.avanza(100);
  sano(p);
  // vista antes de que venza la espera: el intento de ahora sustituye al que estaba en turno
  M.modo = '503';
  M.corta();
  await M.avanza(6000);
  const n = p.abiertas();
  p.ve(false);
  M.modo = 'ok';
  p.ve(true);
  await M.avanza(120000);
  assert.equal(p.abiertas(), n + 1);
  assert.deepEqual([p.vivas(), M.maxVivas], [1, 1]);
  p.ve(false); p.ve(true); // viva: verse no abre otra
  assert.equal(p.abiertas(), n + 1);
});

test('mientras lo reintenta el navegador (readyState 0) no se toca, tampoco al volver a verse', async () => {
  const M = mundo();
  const p = await arranca(M);
  M.modo = 'sin red';
  M.corta();
  await M.avanza(600000);
  p.ve(false); p.ve(true);
  muerto(p, 'sin red');
  assert.deepEqual([p.abiertas(), p.vivas()], [1, 1]);
  M.modo = 'ok';
  await M.avanza(6000);
  sano(p);
});

test('diez fallos seguidos: 30 s, el doble cada vez, 5 min como mucho; tras un mensaje bueno, otra vez 30', async () => {
  for (const [azar, esperas] of [[0, [30, 60, 120, 240, 240]], [0.999999, [37.5, 75, 150, 300, 300]]]) {
    const M = mundo();
    M.modo = '503';
    const p = await arranca(M, 'A', azar);
    await M.avanza(2400000);
    const saltos = M.abiertas.slice(1).map((x, i) => (x[1] - M.abiertas[i][1] - 10) / 1000);
    assert.ok(saltos.length >= 9, `${saltos.length} intentos`);
    saltos.forEach((s, i) => assert.ok(Math.abs(s - esperas[Math.min(i, 4)]) < 0.01 && s <= 300, `espera ${i + 1}: ${s}`));
    M.modo = 'ok';
    await M.avanza(301000);
    sano(p);
    M.modo = '503';
    const antes = M.t;
    M.corta();
    await M.avanza(60000);
    assert.ok(Math.abs((M.abiertas.at(-1)[1] - antes) / 1000 - 5 - esperas[0]) < 0.01, 'tras un mensaje bueno, 30 s');
    assert.equal(M.maxVivas, 1);
  }
});

test('borde exacto del reintento: a los 29,999 s no, a los 30 si', async () => {
  const M = mundo();
  M.modo = '503';
  const p = await arranca(M); // el 503 llega a los 10 ms
  await M.avanza(T0 + 10 + 29999 - M.t);
  assert.equal(p.abiertas(), 1);
  await M.avanza(1);
  assert.equal(p.abiertas(), 2);
});

test('cambio de activo a mitad: la del nuevo que no ha llegado es «—» sin edad, y la edad de una no es la de la otra', async () => {
  const M = mundo();
  const p = await arranca(M);
  M.modo = '503';
  M.corta();
  await M.avanza(40000);
  assert.match(p.pastilla('live-price'), /hace \d+ s$/);
  p.app.selectSymbol('ETHUSDT_PERP.A');
  await M.avanza(20000);
  for (const id of ['live-price', 'live-delta', 'live-book']) assert.equal(p.pastilla(id), '—');
  M.modo = 'ok';
  await M.avanza(60000);
  sano(p);
  assert.match(p.pastilla('live-price'), /^Px [^·]*7[^·]*$/);
  assert.equal(p.pastilla('live-book'), '—', 'de ETH no llego ningun libro');
  assert.equal(p.vivas(), 1);
});

test('un activo que falta en los mensajes: el directo esta vivo y solo envejece esa pastilla', async () => {
  const M = mundo();
  const p = await arranca(M);
  M.payload = { ...TODO, books: [] };
  await M.avanza(T0 + 30010 - M.t);
  assert.doesNotMatch(p.pastilla('live-book'), /hace/);
  await M.avanza(1000);
  assert.match(p.pastilla('live-book'), / · hace 31 s$/);
  assert.doesNotMatch(p.pastilla('live-price'), /hace/);
  sano(p);
});

test('la salud mala se dice como hoy, y el directo muerto tambien; ninguno tapa al otro', async () => {
  const M = mundo();
  const p = pestaña(M);
  p.app.salud = 'degraded';
  p.app.boot();
  await M.avanza(100);
  assert.deepEqual([p.texto(), p.punto()], ['Pipeline degradado', 'dot bad']);
  M.modo = '503';
  M.corta();
  await M.avanza(16000);
  assert.deepEqual([p.texto(), p.punto(), p.frase()], ['Pipeline degradado, sin directo', 'dot bad', FRASE]);
  p.app.salud = 'ok';
  await M.avanza(15000);
  muerto(p, 'la salud vuelve y el directo no');
});

test('sin la salud todavia, manda el directo; y el fallo del arranque no lo tapa nadie', async () => {
  const M = mundo();
  const p = pestaña(M);
  p.app.maybe = () => new Promise(() => {});
  p.app.boot();
  await M.avanza(100);
  assert.deepEqual([p.texto(), p.punto()], ['Streaming activo', 'dot ok']);
  M.modo = '503';
  M.corta();
  assert.deepEqual([p.texto(), p.punto(), p.frase()], ['Sin directo', 'dot bad', '']);
  const N = mundo();
  const q = pestaña(N);
  q.app.refreshOverview = async () => { throw new Error('a mitad'); };
  q.app.boot();
  await N.avanza(10000);
  assert.deepEqual([q.texto(), q.punto()], ['Error de inicialización', 'dot bad']);
});

test('un mensaje roto no es un mensaje', async () => {
  const M = mundo();
  const p = await arranca(M);
  M.corta();
  const f = M.fuentes[0];
  f.onmessage({ data: '{roto' });
  muerto(p, 'mensaje roto');
});

test('un aviso tardio de una conexion ya soltada no cuenta ni abre otra', async () => {
  const M = mundo();
  M.modo = '503';
  const p = await arranca(M);
  const vieja = M.fuentes[0];
  vieja.onmessage({ data: JSON.stringify(TODO) });
  vieja.onerror({});
  muerto(p, 'aviso tardio');
  await M.avanza(31000);
  assert.equal(p.abiertas(), 2);
});

test('nadie mas escribe el punto ni el texto de la conexion', () => {
  const { fuentePanel } = require('./harness');
  const fuente = fuentePanel();
  const i = fuente.indexOf('function setConnection(');
  assert.ok(i > 0);
  assert.doesNotMatch(fuente.slice(0, i) + fuente.slice(fuente.indexOf('\n}\n', i)), /connection-(dot|text)/);
});
