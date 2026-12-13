'use strict';
// La escalera del libro vivo dentro de la terminal: los cuatro ficheros de producción que reusa y terminal-escalera.js,
// en un DOM mínimo (minidom.js, no es un navegador) y con fetch servido desde capturas reales del 13-12 recortadas
// (fixtures/terminal/escalera-*.json: libro/ultimo, perfil y las 100 operaciones más recientes de la cinta).

const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const { RAIZ } = require('./harness');
const { creaDocumento } = require('./minidom');

const REUSA = ['mesa/mesa-datos.js', 'flujo/flujo-calculo.js', 'libro/libro-calculo.js', 'libro/libro-escalera.js'];
const VENUES = {
  perp: 'binance_usdm,bybit_linear,okx_swap,bitget_usdt',
  spot: 'binance_spot,bybit_spot,okx_spot',
  coinbase: 'coinbase_spot',
  deribit: 'deribit_perp',
};
const PASO = { BTC: '10', ETH: '0.5', SOL: '0.02' };
const T0 = Date.parse('2026-12-13T18:09:50.000Z'); // después de cada captura y antes del minuto siguiente
const decimales = (p) => (String(p).split('.')[1] || '').length;

// Reagrupa niveles capturados a un paso múltiplo (borde inferior, como el API): lo que el API daría con ese paso.
function reagrupa(pares, paso) {
  const P = Number(paso);
  const suma = new Map();
  for (const [nivel, q] of pares) {
    const k = (Math.floor(Number(nivel) / P + 1e-9) * P).toFixed(decimales(paso));
    suma.set(k, (suma.get(k) || 0) + Number(q));
  }
  return [...suma].map(([k, q]) => [k, String(q)]);
}

function respuesta(url) {
  const q = url.searchParams;
  const ruta = { '/api/libro/ultimo': 'ultimo', '/api/orderflow/cinta': 'cinta', '/api/orderflow/perfil': 'perfil' }[url.pathname];
  const fam = Object.keys(VENUES).find((f) => VENUES[f] === q.get('venues'));
  if (ruta === 'perfil' && !/T\d\d:\d\d:00Z$/.test(q.get('hasta'))) {
    return { status: 422, cuerpo: { detail: 'hasta tiene que caer en un borde de vela (1 min, UTC)' } };
  }
  if (!ruta || !['perp', 'spot'].includes(fam)) return { status: 404, cuerpo: { detail: 'sin captura' } };
  const d = structuredClone(require('./fixtures/terminal/escalera-' + q.get('symbol') + '.json')[fam][ruta]);
  const paso = q.get('paso');
  if (ruta === 'ultimo' && paso !== d.paso) {
    d.paso = paso;
    for (const m of d.libros) Object.assign(m, { paso, compras: reagrupa(m.compras, paso), ventas: reagrupa(m.ventas, paso) });
  }
  if (ruta === 'perfil' && paso !== d.paso) {
    d.niveles = reagrupa(d.niveles.map((n) => [n.nivel, n.total]), paso).map(([nivel, total]) => ({ nivel, total }));
  }
  return { status: 200, cuerpo: d };
}

function terminal({ caida = false } = {}) {
  const document = creaDocumento();
  const wrap = document.createElement('div');
  wrap.setAttribute('id', 'escalera-wrap');
  document.body.appendChild(wrap);
  const llamadas = [];
  const intervalos = [];
  const cuadros = [];
  let ahora = T0;
  let vista = null;
  const ctx = {
    console, URL, URLSearchParams, structuredClone, document,
    Date: class extends Date { static now() { return ahora; } },
    performance: { now: () => ahora },
    setInterval: (fn, ms) => intervalos.push({ fn, ms }),
    requestAnimationFrame: (fn) => cuadros.push(fn),
    getComputedStyle: () => ({ getPropertyValue: () => '' }),
    innerHeight: 800,
    localStorage: { getItem: () => null, setItem() {} },
    location: { origin: 'https://terminal.test' },
    CustomEvent: class { constructor(type, o) { this.type = type; this.detail = o && o.detail; } },
    IntersectionObserver: class {
      constructor(fn) { vista = fn; }
      observe(el) { assert.equal(el, wrap); }
    },
    fetch: async (u) => {
      const url = new URL(u);
      llamadas.push(url);
      const r = caida ? { status: 500, cuerpo: { detail: 'sin servicio' } } : respuesta(url);
      return { ok: r.status === 200, status: r.status, json: async () => r.cuerpo };
    },
  };
  ctx.window = ctx;
  vm.createContext(ctx);
  for (const f of [...REUSA.map((x) => 'static/' + x), 'static/terminal/terminal-escalera.js']) {
    vm.runInContext(fs.readFileSync(path.join(RAIZ, f), 'utf8'), ctx, { filename: f });
  }
  const el = (id) => document.getElementById(id);
  async function asienta() {
    for (let i = 0; i < 6; i++) {
      await new Promise(setImmediate);
      cuadros.splice(0).forEach((fn) => fn());
    }
    assert.doesNotMatch(wrap.textContent, /NaN|undefined|null/);
  }
  const t = {
    ctx, el, llamadas, asienta,
    fallar() { caida = true; },
    enVista(si) { vista([{ isIntersecting: si }]); },
    // pasa `s` segundos de reloj y despierta los temporizadores de cada segundo (y el del perfil si toca)
    async tic(s = 1, perfil = false) {
      ahora += s * 1000;
      for (const x of intervalos) if (x.ms === 1000 || (perfil && x.ms === 60000)) x.fn();
      await asienta();
    },
    async clic(clave, valor) {
      const boton = el('esc-ctl').querySelectorAll('button').find((b) => b.dataset[clave] === valor);
      assert.ok(boton, clave + '=' + valor);
      document.listeners.click.forEach((fn) => fn({ target: { closest: (s) => (s === '#escalera-wrap button' ? boton : null) } }));
      await asienta();
    },
    async activo(a) {
      document.dispatchEvent(new ctx.CustomEvent('terminal-activo', { detail: a }));
      await asienta();
    },
    venues: () => el('esc-venues').querySelector('tbody').children.map((tr) => ({
      venue: tr.dataset.venue, estado: tr.dataset.estado, texto: tr.children.map((c) => c.textContent) })),
    precios: () => el('esc-filas').querySelector('tbody').children.map((tr) => tr.children[3].textContent).filter(Boolean),
    cantidades: () => el('esc-filas').querySelector('tbody').children
      .flatMap((tr) => [tr.children[2].textContent, tr.children[4].textContent]).filter((x) => /\d/.test(x)),
  };
  return t;
}

function peticiones(t, symbol, fam, paso) {
  const por = (p) => t.llamadas.filter((u) => u.pathname === p).map((u) => Object.fromEntries(u.searchParams));
  assert.deepEqual(por('/api/libro/ultimo').at(-1), { symbol, venues: VENUES[fam], paso, niveles: '100' });
  assert.deepEqual(por('/api/orderflow/cinta').at(-1), { symbol, venues: VENUES[fam], minutos: '1', limit: '1000' });
  assert.deepEqual(por('/api/orderflow/perfil').at(-1), { symbol, desde: '2026-12-13T00:00:00Z', hasta: '2026-12-13T18:09:00Z',
    paso, venues: VENUES[fam], unidad: 'base' });
}

// máximo y mínimo de la sesión que tiene que decir la escalera: los del perfil, ampliados por la cinta
function sesionEsperada(symbol, fam, paso) {
  const d = require('./fixtures/terminal/escalera-' + symbol + '.json')[fam];
  const P = Number(paso);
  const ks = [...d.perfil.niveles.map((n) => n.nivel), ...d.cinta.operaciones.map((o) => o.precio)]
    .map((x) => Math.floor(Number(x) / P + 1e-9)); // borde inferior al paso de la vista
  const texto = (k) => (k * P).toFixed(decimales(paso)).replace(/(\.\d*?)0+$/, '$1').replace(/\.$/, '');
  return 'sesión UTC máx ' + texto(Math.max(...ks)) + ' · mín ' + texto(Math.min(...ks));
}

for (const symbol of ['BTC', 'ETH', 'SOL']) {
  test(symbol + ' · perpetuos y spot con capturas reales: libros vivos, peticiones y máximo/mínimo de la sesión', async () => {
    const t = terminal();
    await t.asienta();
    if (symbol !== 'BTC') await t.activo(symbol);
    for (const fam of ['perp', 'spot']) {
      if (fam === 'spot') await t.clic('efam', 'spot');
      await t.tic(); // la segunda página de la cinta ya cuenta @bid / @ask
      peticiones(t, symbol, fam, PASO[symbol]);
      const vs = t.venues();
      assert.deepEqual(vs.map((v) => v.venue).join(), VENUES[fam]);
      for (const v of vs) {
        assert.equal(v.estado, 'vivo', v.venue);
        assert.match(v.texto[2], /^\d\d:\d\d:\d\d\.\d{3}Z$/);
        assert.match(v.texto[3], /^c \d+ · v \d+$/);
      }
      assert.ok(t.cantidades().length > 0);
      const aviso = t.el('esc-aviso').textContent;
      assert.ok(aviso.includes(sesionEsperada(symbol, fam, PASO[symbol])), aviso);
      assert.doesNotMatch(aviso, /sin perfil|no contesta/);
      assert.match(t.el('esc-activo').textContent, new RegExp('^' + symbol + '$'));
    }
  });
}

test('cambio de paso: x2 y x10 piden el libro y el perfil a ese paso y la escalera se pinta en sus niveles', async () => {
  const t = terminal();
  await t.asienta();
  for (const paso of ['20', '100']) {
    await t.clic('epaso', paso);
    await t.tic();
    peticiones(t, 'BTC', 'perp', paso);
    assert.ok(t.el('esc-ctl').querySelectorAll('button').find((b) => b.dataset.epaso === paso).classList.contains('on'));
    const precios = t.precios();
    assert.ok(precios.length > 0);
    for (const p of precios) assert.equal(Number(p) % Number(paso), 0, p);
    assert.ok(t.venues().every((v) => v.estado === 'vivo'));
    const aviso = t.el('esc-aviso').textContent;
    assert.ok(aviso.includes(sesionEsperada('BTC', 'perp', paso)), aviso + ' <> ' + sesionEsperada('BTC', 'perp', paso));
  }
});

for (const fam of ['coinbase', 'deribit']) {
  test(fam + ' · la familia de un venue: lo pide solo a él y, sin respuesta, lo dice con su motivo', async () => {
    const t = terminal();
    await t.asienta();
    await t.clic('efam', fam);
    await t.tic();
    peticiones(t, 'BTC', fam, '10');
    assert.deepEqual(t.venues(), [{ venue: VENUES[fam], estado: 'sin_dato',
      texto: [VENUES[fam], 'sin dato: todavía no ha llegado ningún aviso de este venue', '—', '—'] }]);
    assert.deepEqual(t.cantidades(), []);
    assert.match(t.el('esc-aviso').textContent, /la cinta no contesta \(HTTP 404/);
  });
}

test('API caída desde el arranque: cada venue «sin dato» con su motivo y ninguna cantidad', async () => {
  const t = terminal({ caida: true });
  await t.asienta();
  await t.tic();
  const vs = t.venues();
  assert.equal(vs.length, 4);
  for (const v of vs) {
    assert.deepEqual(v.texto.slice(1), ['sin dato: todavía no ha llegado ningún aviso de este venue', '—', '—']);
  }
  assert.deepEqual(t.cantidades(), []);
  assert.match(t.el('esc-aviso').textContent, /la cinta no contesta \(HTTP 500/);
});

test('API que cae con libros pintados: pasado el umbral de rancio, ningún venue sigue vivo ni pone cantidades', async () => {
  const t = terminal();
  await t.asienta();
  const antes = t.venues().map((v) => v.texto[2]);
  assert.ok(t.cantidades().length > 0);
  t.fallar();
  await t.tic(11);
  const vs = t.venues();
  for (const v of vs) {
    assert.equal(v.estado, 'rancio', v.venue);
    assert.match(v.texto[1], /^rancio: su último aviso llegó hace 1\d s$/);
    assert.equal(v.texto[3], '—');
  }
  assert.deepEqual(vs.map((v) => v.texto[2]), antes); // la hora del libro es la suya, no la de ahora
  assert.deepEqual(t.cantidades(), []);
});

test('se para con la pestaña oculta y con la sección fuera de la vista; vuelve al volver', async () => {
  const t = terminal();
  await t.asienta();
  for (const [para, sigue] of [
    [() => { t.ctx.document.hidden = true; }, () => { t.ctx.document.hidden = false; }],
    [() => t.enVista(false), () => t.enVista(true)],
  ]) {
    para();
    t.llamadas.length = 0;
    for (let i = 0; i < 5; i++) await t.tic(1, true);
    assert.deepEqual(t.llamadas, []);
    sigue();
    await t.tic(1, true);
    assert.deepEqual(t.llamadas.map((u) => u.pathname).sort(),
      ['/api/libro/ultimo', '/api/orderflow/cinta', '/api/orderflow/perfil']);
  }
});
