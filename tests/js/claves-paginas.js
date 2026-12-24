'use strict';
// PAN-4 · LAS CLAVES QUE LEE CADA PAGINA CONTRA LAS QUE DA SU RUTA.
//
// El panel LEARN de la mesa leia `rows` de una ruta que sirve `frames`: salia vacio con 188 filas delante y culpaba al
// dato. Esto arranca cada pagina de verdad con un `fetch` que contesta con la FORMA que la ruta sirve hoy
// (tests/formas_rutas.json, que la bateria de rutas compara con la respuesta real) y apunta cada clave que la pagina
// pide y la ruta no da. No busca cadenas en los ficheros: ejecuta las paginas.
//
// LO QUE NO VE: lo que solo se pinta tras un clic, o con un valor que la muestra no trae (ver `texto`), y /api/stream.

const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

const RAIZ = path.join(__dirname, '..', '..');
const FORMAS = JSON.parse(fs.readFileSync(path.join(RAIZ, 'tests', 'formas_rutas.json'), 'utf8'));
const AHORA = Date.parse('2026-12-16T12:00:30Z');

// ------------------------------------------------------------------------------- de la forma a un cuerpo de ejemplo
function texto(clave, ruta) {
  if (/session_date|fecha|observed_on/.test(clave)) return '2026-12-16';
  if (/(_at|_ts|^ts|as_of|since|until|desde|hasta|start|end|date|generated|bucket|timestamp|snapshot)$/.test(clave)) {
    return '2026-12-16T12:00:00Z';
  }
  if (/^(symbol|simbolo)s?$/.test(clave)) return 'BTCUSDT_PERP.A';
  if (/^(window|tf|interval|timeframe)$/.test(clave)) return '1m';
  if (/exchange|venue/.test(clave)) return 'binance';
  if (/status/.test(clave)) return 'ok';
  if (ruta === 'mesa/entradas' && /^(perfil|lado)$/.test(clave)) return clave === 'lado' ? 'largo' : 'intradia';
  if (/side|lado|direction|signal|bias/.test(clave)) return 'LONG';
  // el order-flow y el libro mandan sus cifras como texto, para no perder decimales
  return /^(orderflow|libro)\//.test(ruta) ? '1' : `texto ${clave}`;
}

function cuerpo(forma, clave, ruta) {
  if (typeof forma === 'string') {
    const t = forma.split('|');
    if (forma === '[]') return [];
    if (forma === '{}') return {};
    if (t.includes('num')) return 1.5;
    if (t.includes('texto')) return texto(clave, ruta);
    if (t.includes('bool')) return true;
    return null;
  }
  if (typeof forma !== 'object' || forma === null) return forma;
  if (forma['[]'] !== undefined) return [0, 1].map(() => cuerpo(forma['[]'], clave, ruta));
  const fuera = {};
  Object.entries(forma).forEach(([juntas, x]) => juntas.split(',').forEach((k) => {
    if (k === '(o)') return; // lo que el campo es cuando no es este objeto
    const corta = k.replace(/\?$/, '');
    fuera[corta === '*' ? '1' : corta] = cuerpo(x, corta, ruta);
  }));
  return fuera;
}

// ------------------------------------------------------------------------------------------- el que apunta las faltas
const DE_JS = new Set(['then', 'toJSON', 'constructor', 'valueOf', 'toString', 'hasOwnProperty', '__proto__']);
const DE_DONDE = new WeakMap();
function vigila(valor, donde, apunta) {
  if (valor === null || typeof valor !== 'object') return valor;
  const p = new Proxy(valor, {
    get(o, k) {
      const v = Reflect.get(o, k);
      // Number({8h, 24h, 7d}) es NaN y se pinta «—» para siempre: un objeto leido como una cifra tambien se apunta.
      if (k === Symbol.toPrimitive) apunta(`${donde} = objeto leido como cifra`);
      if (typeof k === 'symbol' || typeof v === 'function') return v;
      const lista = Array.isArray(o);
      // Pedirle `.rows` a una lista tambien es leer una clave que la ruta no da.
      if (!(k in o) && !DE_JS.has(k) && !/^-?\d+$/.test(k)) apunta(`${donde}.${k}`);
      return vigila(v, lista && /^\d+$/.test(k) ? `${donde}[]` : `${donde}.${k}`, apunta);
    },
  });
  DE_DONDE.set(p, donde);
  return p;
}

// ------------------------------------------------------------------- un navegador que admite todo, para que arranquen
const cosa = new Proxy(function f() {}, {
  get: (o, k) => {
    if (k === Symbol.toPrimitive) return () => 0;
    if (k === Symbol.iterator) return function* nada() {};
    if (k === 'then') return undefined;
    return k === 'length' || k === 'size' ? 0 : cosa;
  },
  set: () => true,
  apply: () => cosa,
  construct: () => cosa,
});

function creaNodo(tag) {
  const hijos = [];
  return {
    tagName: String(tag).toUpperCase(), children: hijos, childNodes: hijos, dataset: {}, style: { setProperty() {} }, hidden: false,
    value: '', textContent: '', className: '', checked: false, clientWidth: 900, clientHeight: 500, width: 900, height: 500,
    offsetWidth: 900, offsetHeight: 500, options: [], firstChild: null, parentNode: null,
    get parentElement() { return creaNodo('div'); },
    get classList() {
      const yo = this;
      const hay = () => yo.className.split(/\s+/).filter(Boolean);
      return {
        add: (...c) => { yo.className = [...new Set([...hay(), ...c])].join(' '); },
        remove: (...c) => { yo.className = hay().filter((x) => !c.includes(x)).join(' '); },
        toggle: (c, on = !hay().includes(c)) => { yo.className = [...hay().filter((x) => x !== c), ...(on ? [c] : [])].join(' '); return on; },
        contains: (c) => hay().includes(c),
      };
    },
    append(...n) { hijos.push(...n); },
    appendChild(n) { hijos.push(n); return n; },
    insertBefore(n) { hijos.push(n); return n; },
    removeChild(n) { return n; },
    replaceChildren(...n) { hijos.length = 0; hijos.push(...n); },
    setAttribute() {}, getAttribute: () => null, removeAttribute() {}, hasAttribute: () => false,
    addEventListener() {}, removeEventListener() {}, remove() {}, focus() {},
    querySelector: () => creaNodo('div'), querySelectorAll: () => [], closest: () => null, contains: () => false,
    getBoundingClientRect: () => ({ left: 0, top: 0, right: 900, bottom: 500, width: 900, height: 500, x: 0, y: 0 }),
    getContext: () => new Proxy({}, {
      get: (o, k) => (k === 'measureText' ? () => ({ width: 10 }) : k in o ? o[k] : cosa),
      set: (o, k, v) => { o[k] = v; return true; },
    }),
  };
}

function creaDocumento() {
  const porId = new Map();
  const oyentes = {};
  return {
    oyentes, body: creaNodo('body'), documentElement: creaNodo('html'), hidden: false, visibilityState: 'visible',
    getElementById(id) { if (!porId.has(id)) porId.set(id, creaNodo('div')); return porId.get(id); },
    createElement: creaNodo, createElementNS: (ns, t) => creaNodo(t), createTextNode: (t) => Object.assign(creaNodo('#text'), { textContent: String(t) }),
    createDocumentFragment: () => creaNodo('#f'), querySelector: () => creaNodo('div'), querySelectorAll: () => [],
    addEventListener(t, f) { (oyentes[t] = oyentes[t] || []).push(f); }, removeEventListener() {},
  };
}

/** Arranca la pagina y dice que claves pidio que su ruta no da. `tras(evalua, cala)`: lo que hay que hacer despues. */
async function lee(ficheros, { hash = '', que = 'con_dato', tras = async () => {}, formas = FORMAS } = {}) {
  const faltan = new Set();
  const rutas = new Set();
  const sinForma = new Set();
  const errores = [];
  const pendientes = [];
  const doc = creaDocumento();
  class Fecha extends Date {
    constructor(...a) { super(...(a.length ? a : [AHORA])); }
    static now() { return AHORA; }
  }
  const responde = async (u) => {
    const ruta = new URL(String(u), 'http://p.local').pathname.replace(/^\/api\//, '');
    if (!formas[ruta]) { sinForma.add(ruta); return { ok: false, status: 404, json: async () => ({}), text: async () => '' }; }
    rutas.add(ruta);
    const datos = vigila(cuerpo(formas[ruta][que], '', ruta), ruta, (k) => faltan.add(k));
    return { ok: true, status: 200, headers: { get: () => null }, json: async () => datos, text: async () => '' };
  };
  const nada = () => {};
  const almacen = { getItem: () => null, setItem: nada, removeItem: nada };
  const ctx = {
    console: { log: nada, warn: nada, info: nada, debug: nada, error: (...e) => errores.push(e[e.length - 1]) },
    document: doc, Date: Fecha, URL, URLSearchParams, AbortController, TextDecoder, fetch: responde, structuredClone,
    performance: { now: () => 1000, mark: nada }, devicePixelRatio: 1, innerWidth: 1200, innerHeight: 800,
    location: { hash, pathname: '/', search: '', origin: 'http://p.local', host: 'p.local', protocol: 'http:', href: 'http://p.local/' },
    history: { pushState: nada, replaceState: nada }, navigator: { userAgent: 'node' }, localStorage: almacen, sessionStorage: almacen,
    setTimeout: (f) => pendientes.push(f), clearTimeout: nada, setInterval: () => 1, clearInterval: nada,
    requestAnimationFrame: (f) => pendientes.push(() => f(1000)), cancelAnimationFrame: nada,
    EventSource: cosa, WebSocket: cosa, ResizeObserver: cosa, IntersectionObserver: cosa, MutationObserver: cosa, Path2D: cosa,
    LightweightCharts: cosa, matchMedia: () => ({ matches: false, addEventListener: nada }), getComputedStyle: () => cosa,
    addEventListener: doc.addEventListener, removeEventListener: nada, scrollTo: nada,
  };
  // Y una palabra leida como cifra (number('media')) igual: los textos de ejemplo llevan el nombre de su clave.
  ctx.Number = new Proxy(Number, {
    apply(f, yo, a) {
      if (typeof a[0] === 'string' && a[0].startsWith('texto ')) faltan.add(`${a[0].slice(6)} = palabra leida como cifra`);
      return f(...a);
    },
  });
  ctx.window = ctx;
  ctx.self = ctx;
  vm.createContext(ctx);
  const cala = async () => {
    for (let i = 0; i < 40; i += 1) await new Promise((r) => { setImmediate(r); });
    for (const f of pendientes.splice(0)) await aSalvo(f);
    for (let i = 0; i < 40; i += 1) await new Promise((r) => { setImmediate(r); });
  };
  const aSalvo = async (f) => { try { await f(); } catch (e) { errores.push(e); } };
  const caza = (e) => errores.push(e);
  process.on('unhandledRejection', caza);
  try {
    vm.runInContext(ficheros.map((f) => fs.readFileSync(path.join(RAIZ, f), 'utf8')).join('\n;\n'), ctx, { filename: ficheros[0] });
    // asNumber (el panel) devuelve null con un objeto, sin convertirlo: se apunta al entrar.
    const deLaPagina = ctx.asNumber;
    if (deLaPagina) {
      ctx.asNumber = (v) => {
        if (DE_DONDE.has(v)) faltan.add(`${DE_DONDE.get(v)} = objeto leido como cifra`);
        return deLaPagina(v);
      };
    }
    for (const f of [...(doc.oyentes.DOMContentLoaded || []), ...(doc.oyentes.load || [])]) await aSalvo(f);
    for (let i = 0; i < 6; i += 1) await cala();
    await aSalvo(() => tras((expr) => vm.runInContext(expr, ctx), cala));
    await cala();
  } finally {
    process.off('unhandledRejection', caza);
  }
  return {
    faltan: [...faltan].sort(), rutas: [...rutas].sort(), sinForma: [...sinForma].sort(), errores,
    evalua: (expr) => vm.runInContext(expr, ctx), nodo: creaNodo, id: (i) => doc.getElementById(i),
  };
}

/** Los ficheros de una pagina, en su orden, sacados de su HTML y no de una lista escrita aqui. */
function ficherosDe(html) {
  const t = fs.readFileSync(path.join(RAIZ, 'static', html), 'utf8');
  return [...t.matchAll(/<script[^>]*src="\/(static\/[^"]+)"/g)].map((m) => m[1]).filter((f) => !f.includes('/vendor/'));
}

/** Todo lo que se lee en un nodo, hijos incluidos. */
function dice(n) { return [n.textContent, ...n.children.map(dice)].filter((x) => x !== '' && x !== undefined).join(' '); }

module.exports = { lee, ficherosDe, FORMAS, AHORA, dice };
