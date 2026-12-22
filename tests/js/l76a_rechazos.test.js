'use strict';
// L76-A (K123) · cuando nginx rechaza (503): /flujo vuelve a pedir el dato a 1, 2 y 4 s y, si sigue, el grafico lo dice;
// /espacio abre sus marcos de uno en uno (con el nginx de antes los estaticos cuentan para el limite) y recarga el que se
// quedo sin una pieza. Las hojas de verdad en un contexto vm, con el reloj y la red de mentira.
const test = require('node:test');
const assert = require('node:assert');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const { creaDocumento } = require('./minidom.js');

const ESTATICO = path.join(__dirname, '..', '..', 'static');
const lee = (f) => fs.readFileSync(path.join(ESTATICO, f), 'utf8');
const DICE = 'sin dato: el servidor rechazó la petición';
const HASTA = '2026-12-20T10:00:00Z';

/* Un reloj de mentira: setTimeout y setInterval apuntan; `corre(ms)` los dispara en orden y deja pasar las promesas. */
function reloj(sb) {
  const R = { t: 0, n: 0, cola: new Map() };
  sb.setTimeout = (f, ms) => { R.cola.set(++R.n, { f, en: R.t + (ms || 0) }); return R.n; };
  sb.setInterval = (f, ms) => { R.cola.set(++R.n, { f, en: R.t + ms, cada: ms }); return R.n; };
  sb.clearTimeout = sb.clearInterval = (id) => R.cola.delete(id);
  R.suelta = async () => { for (let i = 0; i < 20; i++) await new Promise((r) => setImmediate(r)); };
  R.corre = async (ms) => {
    const fin = R.t + ms;
    await R.suelta();
    for (;;) {
      const [id, x] = [...R.cola].filter(([, y]) => y.en <= fin).sort((a, b) => a[1].en - b[1].en)[0] || [];
      if (!x) break;
      R.t = Math.max(R.t, x.en);
      if (x.cada) x.en += x.cada;
      else R.cola.delete(id);
      x.f();
      await R.suelta();
    }
    R.t = fin;
  };
  return R;
}

/* Un contexto 2D que solo apunta los textos; lo demas no hace nada. */
function pincel(textos) {
  const mide = () => ({ width: 10 });
  const nada = () => {};
  return new Proxy({}, {
    get: (o, k) => {
      if (k === 'fillText') return (t) => textos.push(String(t));
      if (k === 'measureText') return mide;
      return k in o ? o[k] : nada;
    },
    set: (o, k, v) => { o[k] = v; return true; },
  });
}

/* /flujo entero (sin trazos): `responde(ruta, k)` da el estado HTTP de la peticion k de esa ruta (0 = no llego). */
function flujo(hash, responde, cuerpo) {
  const doc = creaDocumento();
  const sb = { console, URL, document: doc, devicePixelRatio: 1, innerWidth: 1000, innerHeight: 700, textos: [],
               location: { hash, origin: 'http://x' }, history: { replaceState() {} }, addEventListener() {},
               ResizeObserver: class { observe() {} }, localStorage: { getItem: () => null, setItem() {} } };
  sb.window = sb.self = sb.top = sb;
  const R = reloj(sb);
  sb.performance = { now: () => R.t };
  sb.requestAnimationFrame = (f) => sb.setTimeout(f, 0);
  sb.PEDIDAS = [];
  sb.fetch = async (u) => {
    const ruta = new URL(u).pathname;
    const k = sb.PEDIDAS.filter((p) => p.ruta === ruta).length;
    sb.PEDIDAS.push({ ruta, t: R.t });
    const http = responde(ruta, k);
    if (http === 0) throw new Error('caida');
    const json = async () => {
      if (http !== 200) throw new Error('la pagina de error de nginx no es JSON');
      return cuerpo(ruta);
    };
    return { ok: http === 200, status: http, json };
  };
  vm.createContext(sb);
  const pon = (tag, id, padre) => {
    const n = doc.createElement(tag);
    n.id = id;
    n.parentElement = padre ? doc.getElementById(padre) : doc.body;
    return n.parentElement.appendChild(n);
  };
  ['estado', 'grafico', 'grafico-tpo', 'cinta', 'cinta-fuente', 'cinta-estado'].forEach((id) => pon('div', id));
  pon('table', 'cinta-tabla').innerHTML = '<tbody></tbody>';
  pon('canvas', 'lienzo', 'grafico').getContext = () => pincel(sb.textos);
  pon('canvas', 'lienzo-tpo', 'grafico-tpo').getContext = () => pincel(sb.textos);
  ['mesa/mesa-datos.js', 'flujo/flujo-calculo.js', 'flujo/flujo-dibujo.js', 'flujo/flujo-capas.js', 'flujo/flujo-tpo.js',
    'flujo/flujo-liq.js', 'flujo/flujo-indicadores.js', 'flujo/flujo-cinta.js', 'flujo/flujo-app.js']
    .forEach((f) => vm.runInContext(lee(f), sb, { filename: f }));
  // los mandos de la pagina no son de esta prueba; los lienzos, la linea de estado y las peticiones, los de verdad
  vm.runInContext(`pintaSelectores = () => {}; midePaneles = () => {}; pintaIndicadores = () => ({});
    LIENZO = creaLienzo(document.getElementById('lienzo'), {});
    LIENZO_TPO = creaLienzoTPO(document.getElementById('lienzo-tpo'));`, sb);
  return { sb, R, js: (c) => vm.runInContext(c, sb), estado: () => doc.getElementById('estado').textContent,
           de: (ruta) => sb.PEDIDAS.filter((p) => p.ruta === ruta).map((p) => p.t) };
}

const FOOT = '/api/orderflow/footprint';
const VIVA = '#BTC/5m/perp/ind=ninguno/filas=';
const SOLO = VIVA + '/hasta=' + HASTA;
const pie = () => ({ symbol: 'BTC', marco: '5m', venues: [], paso: '10', paso_base: '10', unidad: 'base', as_of: HASTA,
                     grandes: [], ordenes: [], operaciones: [], series: {}, velas: [{ ts: '2026-12-20T09:55:00Z', cobertura: [], niveles: [], delta: '0', total: '0', compra: '0',
                               venta: '0', operaciones: 0 }] });

test('rechazado siempre: 4 peticiones (0, 1, 3 y 7 s) y el grafico lo dice; nunca en blanco', async () => {
  const p = flujo(SOLO, () => 503, pie);
  p.js('carga()');
  await p.R.corre(500);
  assert.match(p.estado(), /el servidor rechazó la petición: se vuelve a pedir en 1 s/);
  await p.R.corre(60000);
  assert.deepStrictEqual(p.de(FOOT), [0, 1000, 3000, 7000]);
  assert.ok(p.sb.textos.includes(DICE), 'el lienzo: ' + JSON.stringify(p.sb.textos.slice(-3)));
  assert.strictEqual(p.sb.FLUJO_PINTADO.sin_dato, DICE);
  assert.ok(p.estado().includes(DICE) && p.estado().includes('HTTP 503'), p.estado());
  assert.strictEqual(p.js('FLUJO_HITOS.listo'), true);
});

test('el dato que llega tarde: al primer, segundo o tercer reintento se pinta; al cuarto ya no hay', async () => {
  for (const [malas, veces] of [[0, 1], [1, 2], [2, 3], [3, 4], [4, 4]]) {
    const p = flujo(SOLO, (r, k) => (r === FOOT && k < malas ? 503 : 200), pie);
    p.js('carga()');
    await p.R.corre(60000);
    assert.strictEqual(p.de(FOOT).length, veces, `${malas} rechazos`);
    assert.strictEqual(p.js('!!MODELO'), malas <= 3, `${malas} rechazos`);
    assert.strictEqual(p.sb.textos.includes(DICE), malas > 3, `${malas} rechazos`);
  }
});

test('otro fallo no se vuelve a pedir, y tambien se dice en el grafico', async () => {
  for (const [http, dice] of [[500, 'sin dato: HTTP 500'], [404, 'sin dato: HTTP 404'], [502, 'sin dato: HTTP 502'],
    [504, 'sin dato: HTTP 504'], [0, 'sin dato: la petición no llegó']]) {
    const p = flujo(SOLO, () => http, pie);
    p.js('carga()');
    await p.R.corre(60000);
    assert.deepStrictEqual(p.de(FOOT), [0], String(http));
    assert.ok(p.sb.textos.includes(dice), http + ' ' + JSON.stringify(p.sb.textos));
  }
});

test('una vista nueva deja de insistir en la vieja, y su dato no lo pisa el rechazo de la otra', async () => {
  let rechaza = true;
  const p = flujo(SOLO, () => (rechaza ? 503 : 200), pie);
  p.js('carga()');
  await p.R.corre(1500); // dos rechazos
  rechaza = false;
  p.js('carga()');
  await p.R.corre(60000);
  assert.deepStrictEqual(p.de(FOOT), [0, 1000, 1500]);
  assert.strictEqual(p.js('!!MODELO && FALLO === null'), true);
  assert.ok(!p.sb.textos.includes(DICE));
});

test('el TPO, las capas, los indicadores y la cinta: lo mismo', async () => {
  const p = flujo('#BTC/5m/perp/modo=tpo/hasta=' + HASTA, () => 503, pie);
  p.js('cargaVistaCinta = () => {}; cargaTPO()');
  await p.R.corre(60000);
  assert.deepStrictEqual(p.de('/api/orderflow/tpo'), [0, 1000, 3000, 7000]);
  assert.ok(p.sb.textos.includes(DICE) && p.estado().includes(DICE));

  const q = flujo('#BTC/5m/perp/ind=oi,grandes,cinta/filas=/capas=vwap/hasta=' + HASTA, (r) => (r === FOOT ? 200 : 503), pie);
  q.js('carga()');
  await q.R.corre(60000);
  for (const r of ['vwap', 'indicadores', 'grandes', 'ordenes']) assert.strictEqual(q.de('/api/orderflow/' + r).length, 4, r);
  assert.ok(q.estado().includes('capa vwap: ' + DICE), q.estado());
  assert.ok(q.sb.document.getElementById('cinta-estado').textContent.includes(DICE));
  assert.strictEqual(q.js('IND.datos'), null); // lo que no llego sigue siendo nada, no un cero
});

test('el latido del vivo no se multiplica: un 503 suyo se dice y se espera a la vuelta siguiente', async () => {
  const p = flujo(VIVA, (r, k) => (r === FOOT && k ? 503 : 200), pie);
  p.js('cargaVistaCinta = () => {}; carga()');
  await p.R.corre(16000);
  assert.deepStrictEqual(p.de(FOOT), [0, 5000, 10000, 15000]);
  assert.ok(p.estado().includes('el servidor rechazó la petición · HTTP 503'), p.estado());
  assert.ok(p.estado().includes('se enseña lo último que llegó'), p.estado());
  assert.ok(!p.estado().includes(DICE), p.estado()); // hay dato: el ultimo que llego
});

/* ------------------------------------------------------------ /espacio */
function espacio(hash) {
  const doc = creaDocumento();
  const sb = { document: doc, location: { hash, pathname: '/espacio' }, history: { replaceState() {} }, addEventListener() {} };
  sb.window = sb;
  const R = reloj(sb);
  const marcos = []; // cada iframe con lo que le paso: [ms, 'src' o 'recarga']
  const crea = doc.createElement;
  const iframe = () => {
    const f = crea('iframe');
    f.pasos = [];
    f.estados = [];
    Object.defineProperty(f, 'src', { set(v) { f.url = v; f.pasos.push([R.t, 'src']); } });
    f.contentWindow = {
      location: { pathname: 'blank', hash: '', reload: () => f.pasos.push([R.t, 'recarga']) },
      addEventListener() {}, focus() {},
      performance: { getEntriesByType: () => f.estados.map(([initiatorType, responseStatus]) => ({ initiatorType, responseStatus })) },
    };
    f.contentDocument = { body: { textContent: '' } };
    f.llega = (hitos, estados) => {
      f.contentWindow.FLUJO_HITOS = hitos;
      f.estados = estados;
      f.listeners.load.forEach((g) => g());
    };
    marcos.push(f);
    return f;
  };
  doc.createElement = (t) => (t === 'iframe' ? iframe() : crea(t));
  for (const id of ['marcos', 'sel-disp']) doc.body.appendChild(Object.assign(crea('div'), { id }));
  vm.createContext(sb);
  vm.runInContext(lee('espacio/espacio.js'), sb);
  vm.runInContext('arrancaEspacio()', sb);
  return { sb, R, marcos, js: (c) => vm.runInContext(c, sb) };
}
const BIEN = [['link', 200], ['script', 200], ['script', 304], ['fetch', 503]]; // el dato rechazado lo lleva la pagina
const CUATRO = '#d=4&v=BTC/1m/perp&v=BTC/5m/perp&v=ETH/5m/perp&v=BTC/1h/perp';

test('/espacio: los cuatro marcos estan desde el principio y se abren de uno en uno, en orden y con su vista', async () => {
  const e = espacio(CUATRO);
  assert.strictEqual(e.marcos.length, 4);
  await e.R.corre(10000);
  assert.deepStrictEqual(e.marcos.map((f) => f.pasos), [[[0, 'src']], [[750, 'src']], [[1500, 'src']], [[2250, 'src']]]);
  assert.deepStrictEqual(e.marcos.map((f) => f.url), ['BTC/1m', 'BTC/5m', 'ETH/5m', 'BTC/1h'].map((v) => `/flujo#${v}/perp`));
});

test('/espacio: un marco sin una pieza se recarga a 1, 2 y 4 s y luego lo dice; el entero no se toca', async () => {
  for (const rotos of [[['script', 503]], [['link', 503]], [['script', 500]]]) {
    const e = espacio('#d=1&v=BTC/5m/perp');
    const f = e.marcos[0];
    for (const ms of [1000, 2000, 4000]) {
      f.llega({}, rotos);
      await e.R.corre(ms);
      assert.strictEqual(f.contentDocument.body.textContent, '');
    }
    assert.deepStrictEqual(f.pasos, [[0, 'src'], [1000, 'recarga'], [3000, 'recarga'], [7000, 'recarga']]);
    f.llega({}, rotos);
    await e.R.corre(60000);
    assert.strictEqual(f.pasos.length, 4);
    assert.strictEqual(f.contentDocument.body.textContent, DICE);
  }
  const e = espacio('#d=1&v=BTC/5m/perp');
  e.marcos[0].llega(undefined, []); // la pagina de error de nginx: sin FLUJO_HITOS
  await e.R.corre(1000);
  e.marcos[0].llega({}, BIEN);
  await e.R.corre(60000);
  assert.deepStrictEqual(e.marcos[0].pasos, [[0, 'src'], [1000, 'recarga']]);
  assert.strictEqual(e.marcos[0].contentDocument.body.textContent, '');
});

test('/espacio: el marco que se quita mientras espera ni se abre ni se recarga', async () => {
  const e = espacio(CUATRO);
  await e.R.corre(800); // abiertos dos
  e.marcos[1].llega(undefined, []);
  e.js("ESP.e.disp = '1'; montaMarcos()");
  await e.R.corre(10000);
  assert.deepStrictEqual(e.marcos.map((f) => f.pasos.length), [1, 1, 0, 0]);
});

/* El cubo de nginx (limit_req rate=30r/s burst=30 nodelay): cada peticion suma 1, el tiempo resta 30 por segundo, y lo que
 * pasa de 30 se rechaza. Los estaticos de un marco se cuentan en flujo.html; los datos, ocho de golpe y los del vivo. */
function rechazadas(aperturas) {
  const html = lee('flujo.html');
  const estaticas = 1 + (html.match(/(src|href)="\/static\//g) || []).length;
  assert.ok(estaticas >= 12, String(estaticas));
  const llegan = [0, 0, 0]; // /espacio, su hoja y su guion
  aperturas.forEach((t) => {
    for (let i = 0; i < estaticas; i++) llegan.push(t + 40);
    for (let i = 0; i < 8; i++) llegan.push(t + 120);
    for (let s = 1; s < 5; s += 0.5) llegan.push(t + 120 + s * 1000); // el precio y la cinta en vivo
  });
  let exceso = 0;
  let antes = 0;
  let no = 0;
  llegan.sort((a, b) => a - b).forEach((t) => {
    const x = Math.max(0, exceso - ((t - antes) * 30) / 1000) + (exceso || antes ? 1 : 0.001);
    if (x > 30) {
      no += 1;
      return;
    }
    exceso = x;
    antes = t;
  });
  return no;
}

test('/espacio con el nginx de ANTES: de uno en uno caben los cuatro marcos enteros; de golpe, no', async () => {
  assert.ok(rechazadas([0, 0, 0, 0]) >= 8, String(rechazadas([0, 0, 0, 0])));
  const e = espacio(CUATRO);
  await e.R.corre(10000);
  assert.strictEqual(rechazadas(e.marcos.map((f) => f.pasos[0][0])), 0);
});
