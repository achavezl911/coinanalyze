'use strict';
// VIVO1 · /libro con el websocket abierto y mudo: se suelta, se sondea y se vuelve a intentar, nunca con dos. Corre los guiones
// de verdad de la pagina, enteros, contra un reloj, un WebSocket y un servidor falsos: nada espera de verdad. El servidor, como
// app/libro_lectura.py: al abrir, un `inicio` y lo ultimo de cada venue; despues un libro cada segundo, o un latido cada 15 s.
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

const RAIZ = path.join(__dirname, '../..');
const lee = f => fs.readFileSync(path.join(RAIZ, f), 'utf8');
const GUIONES = [...lee('static/libro.html').matchAll(/<script src="\/(static\/[^"]+)"/g)].map(m => m[1]);
const T0 = Date.parse('2026-12-23T12:00:00Z');
const VENUES = ['binance_usdm', 'bybit_linear'];

function pagina() {
  const P = { t: T0, cola: [], id: 0, sockets: [], sondeos: 0, modo: 'ok', dormida: false, maxVivos: 0, oyentes: {}, aviso: T0 };
  const pon = (fn, ms, cada) => { P.cola.push({ id: ++P.id, a: P.t + Math.max(0, ms || 0), fn, cada }); return P.id; };
  const quita = id => { P.cola = P.cola.filter(x => x.id !== id); };
  const asienta = async () => { for (let i = 0; i < 5; i++) await new Promise(r => setImmediate(r)); };
  P.avanza = async (ms, mira) => {
    const fin = P.t + ms;
    await asienta();
    for (;;) {
      const x = P.cola.filter(y => y.a <= fin).sort((a, b) => a.a - b.a || a.id - b.id)[0];
      if (!x) break;
      P.t = Math.max(P.t, x.a);
      if (x.cada) x.a = P.t + x.cada; else quita(x.id);
      x.fn();
      await asienta();
      if (mira) mira();
    }
    P.t = fin;
  };
  const libro = v => ({ tipo: 'libro', venue: v, symbol: 'BTC', ts_libro_ms: P.aviso, emitido_ms: P.aviso, api_ms: P.aviso, compra: '100', venta: '101',
    paso: '10', compras: [], ventas: [] });
  class WebSocket {
    constructor(url) {
      Object.assign(this, { url, estado: 0 });
      P.sockets.push(this);
      P.maxVivos = Math.max(P.maxVivos, P.vivos());
      pon(() => this.abre(), 20);
    }
    da(m) { P.oido = P.t; this.onmessage({ data: JSON.stringify(m) }); }
    abre() {
      if (this.estado !== 0) return;
      if (P.modo === '503') { this.estado = 3; this.onclose({ code: 1006 }); return; }
      this.estado = 1;
      P.oido = P.t;
      this.onopen({});
      if (P.modo === 'mudo') return;
      this.da({ tipo: 'inicio', relevo: 'escuchando', as_of: new Date(P.t).toISOString() });
      VENUES.forEach(v => this.da(libro(v)));
      let n = 0;
      this.reloj = pon(() => {
        if (P.modo === 'ok') { P.aviso = P.t; VENUES.forEach(v => this.da(libro(v))); }
        if (P.modo === 'parados' && ++n % 15 === 0) this.da({ tipo: 'latido', relevo: 'escuchando', as_of: new Date(P.t).toISOString() });
      }, 1000, 1000);
    }
    close() { this.estado = 2; quita(this.reloj); }
  }
  P.vivos = () => P.sockets.filter(s => s.estado < 2).length;
  const document = { hidden: false, readyState: 'complete', getElementById: () => null, querySelectorAll: () => [], querySelector: () => null,
    addEventListener: (tipo, fn) => { (P.oyentes[tipo] = P.oyentes[tipo] || []).push(fn); } };
  const c = vm.createContext({ document, console, URL, URLSearchParams, WebSocket, performance: { now: () => P.t }, requestAnimationFrame: () => 1,
    addEventListener() {}, location: { href: 'https://x/libro', hash: '' }, history: { replaceState() {} }, __ahora: () => P.t,
    setTimeout: (fn, ms) => pon(fn, ms), clearTimeout: quita, setInterval: (fn, ms) => pon(fn, ms, ms), clearInterval: quita });
  c.window = c;
  vm.runInContext('Date.now = () => __ahora();', c);
  for (const g of GUIONES) vm.runInContext(lee(g), c, { filename: g });
  // lo que no es del vivo, fuera: dibujar, el mapa, la cinta, la historia
  for (const f of ['pintaEstado', 'programaColumna', 'programaHuella', 'programaHonda', 'lateCinta', 'lateSesion', 'montaIntensidad', 'montaGestos',
    'aplicaHash', 'repinta', 'creaMapa', 'apuntar']) c[f] = () => {};
  c.creaEscalera = () => ({});
  document.getElementById = () => ({ addEventListener() {} });
  c.pedir = async ruta => {
    assert.equal(ruta, '/api/libro/ultimo');
    P.sondeos += 1;
    return { ok: true, datos: { as_of: new Date(P.t).toISOString(), relevo: 'escuchando', libros: VENUES.map(v => ({ ...libro(v), edad_ms: P.t - P.aviso })) } };
  };
  const mira = js => vm.runInContext(js, c);
  P.dice = () => c.textoCanal();
  P.venue = v => mira(`estadoVenue(VIVO.libros['${v || VENUES[0]}'], ahora())`);
  P.turnos = () => P.cola.filter(x => x.cada === 1000 && String(x.fn).includes('VIVO.pidiendo')).length;
  P.ve = si => { document.hidden = !si; (P.oyentes.visibilitychange || []).forEach(fn => fn()); };
  P.duerme = ms => { P.sockets.forEach(s => quita(s.reloj)); P.t += ms; P.cola.forEach(x => { x.a += ms; }); }; // el equipo suspendido: nada corre
  P.c = c;
  c.arranca();
  c.arrancaVivo();
  return P;
}
const porWebsocket = (P, por) => assert.match(P.dice(), /^vivo por WEBSOCKET/, por);
const porSondeo = (P, por) => assert.match(P.dice(), /^vivo por SONDEO cada 1 s de \/api\/libro\/ultimo \(el websocket se quedó callado más de 30 s y se soltó; se reintenta cada 30 s\)/, por);
const cuenta = P => ({ sockets: P.sockets.length, vivos: P.vivos(), sondeando: P.turnos() });

test('el limite sale del servidor: dos latidos sin llegar', () => {
  const latido = Number(/^LATIDO_S = ([\d.]+)/m.exec(lee('app/libro_lectura.py'))[1]);
  assert.equal(Number((/^const WS_MUDO_S = (\d+);/m.exec(lee('static/libro/libro-app.js')) || [])[1]), 2 * latido);
});

test('abierto y mudo: a los 30 s aun vale; pasados, lo dice, sondea ya, lo suelta, y a los 30 s abre otro', async () => {
  const P = pagina();
  await P.avanza(10500);
  porWebsocket(P);
  P.modo = 'mudo'; // lo ultimo llego en T0 + 10,02 s; la pagina mira cada segundo, en punto
  await P.avanza(T0 + 40000 - P.t);
  porWebsocket(P, 'a los 29,98 s');
  assert.deepEqual(cuenta(P), { sockets: 1, vivos: 1, sondeando: 0 });
  const antes = P.sondeos;
  await P.avanza(1000);
  porSondeo(P, 'a los 30,98 s');
  assert.equal(P.sondeos, antes + 1, 'el primer sondeo no espera');
  assert.deepEqual(cuenta(P), { sockets: 1, vivos: 0, sondeando: 1 });
  assert.equal(P.venue().motivo, 'su último aviso llegó hace 31 s');
  P.modo = 'ok';
  await P.avanza(29900);
  assert.equal(P.sockets.length, 1, 'antes de sus 30 s no');
  await P.avanza(1200);
  porWebsocket(P, 'el nuevo');
  assert.deepEqual(cuenta(P), { sockets: 2, vivos: 1, sondeando: 0 });
  assert.equal(P.venue().estado, 'vivo');
  assert.equal(P.maxVivos, 1);
});

test('borde exacto: 30,000 s de silencio no; un milisegundo mas, si', () => {
  const P = pagina();
  P.modo = 'mudo';
  P.sockets[0].abre();
  P.t = T0 + 30000;
  P.ve(true);
  porWebsocket(P, '30,000 s');
  P.t += 1;
  P.ve(true);
  assert.doesNotMatch(P.dice(), /WEBSOCKET/, '30,001 s');
});

test('los venues parados y el websocket con sus latidos: el canal no cambia, y cada venue dice su edad', async () => {
  const P = pagina();
  await P.avanza(5500);
  P.modo = 'parados';
  await P.avanza(600000);
  porWebsocket(P);
  assert.deepEqual(cuenta(P), { sockets: 1, vivos: 1, sondeando: 0 });
  assert.equal(P.venue().estado, 'rancio');
  assert.match(P.venue().motivo, /hace 60\d s$/);
});

test('un libro viejo no se vuelve nuevo porque se abra otro websocket', async () => {
  const P = pagina();
  await P.avanza(5500);
  P.modo = 'parados';
  await P.avanza(300000);
  P.sockets[0].close();
  P.sockets[0].onclose({ code: 1012 });
  await P.avanza(30100);
  porWebsocket(P);
  assert.deepEqual([P.venue().estado, P.venue().motivo], ['rancio', 'su último aviso llegó hace 331 s']);
});

test('lo que diga el que se solto no cuenta: ni abre, ni sondea dos veces, ni cambia el texto', async () => {
  const P = pagina();
  await P.avanza(5500);
  P.modo = 'mudo';
  await P.avanza(32000);
  const [viejo] = P.sockets;
  viejo.onopen({});
  viejo.da({ tipo: 'latido', relevo: 'escuchando' });
  viejo.onclose({ code: 1006 });
  porSondeo(P);
  assert.deepEqual(cuenta(P), { sockets: 1, vivos: 0, sondeando: 1 });
  await P.avanza(30000);
  assert.equal(P.sockets.length, 2, 'un solo intento en turno');
});

test('oculta: suelta el mudo y no intenta; al verse, enseguida y uno solo, y el que esta en turno se quita', async () => {
  const P = pagina();
  await P.avanza(5500);
  P.ve(false);
  P.modo = 'mudo';
  await P.avanza(3600000);
  assert.deepEqual([P.sockets.length, P.vivos()], [1, 0]);
  P.modo = '503';
  P.ve(true);
  assert.equal(P.sockets.length, 2, 'al verse');
  await P.avanza(10000);
  P.modo = 'ok';
  P.ve(false);
  P.ve(true);
  await P.avanza(60000);
  assert.deepEqual(cuenta(P), { sockets: 3, vivos: 1, sondeando: 0 });
  P.ve(false);
  P.ve(true);
  assert.equal(P.sockets.length, 3, 'con el vivo, verse no abre otro');
  assert.equal(P.maxVivos, 1);
});

test('el equipo suspendido una hora: al despertar no dice WEBSOCKET, y vuelve', async () => {
  for (const oculta of [false, true]) {
    const P = pagina();
    await P.avanza(5500);
    if (oculta) P.ve(false);
    P.duerme(3600000);
    if (oculta) P.ve(true);
    await P.avanza(1000);
    if (!oculta) porSondeo(P, 'recien despierto');
    await P.avanza(31000);
    porWebsocket(P);
    assert.deepEqual([cuenta(P), P.maxVivos], [{ sockets: 2, vivos: 1, sondeando: 0 }, 1]);
  }
});

test('congelada (K111) o parada, no se toca; y sucesos al azar: nunca dos websockets, ni dos sondeos, ni WEBSOCKET sin nada', async () => {
  const Q = pagina();
  await Q.avanza(5500);
  Q.modo = 'mudo';
  Q.c.congela();
  await Q.avanza(120000);
  Q.ve(true);
  porWebsocket(Q);
  assert.equal(Q.sockets.length, 1);
  for (let semilla = 1; semilla <= 25; semilla++) {
    let s = semilla * 48271;
    const azar = n => { s = (s * 48271) % 2147483647; return s % n; };
    const P = pagina();
    const mira = () => {
      assert.ok(P.vivos() <= 1 && P.turnos() <= 1, `semilla ${semilla}: ${JSON.stringify(cuenta(P))}`);
      if (/WEBSOCKET/.test(P.dice())) assert.ok(P.t - P.oido <= 31000, `semilla ${semilla}: WEBSOCKET sin nada`);
      else assert.equal(P.turnos(), 1, `semilla ${semilla}: ni websocket ni sondeo`);
    };
    for (let k = 0; k < 25; k++) {
      const que = azar(5);
      if (que < 2) P.modo = ['ok', 'mudo', '503', 'parados'][azar(4)];
      else if (que === 2) P.ve(P.c.document.hidden);
      else if (que === 3) P.sockets.filter(x => x.estado === 1).forEach(x => { x.close(); x.onclose({ code: 1006 }); });
      else { P.c.paraVivo(); P.c.arrancaVivo(); }
      await P.avanza(1000 + azar(50000), mira);
    }
    P.modo = 'ok';
    P.ve(true);
    await P.avanza(62000, mira);
    porWebsocket(P, `semilla ${semilla}: no vuelve`);
  }
});
