'use strict';

const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const { RAIZ, Node } = require('./harness');
const libro = require('./fixtures/terminal/libro-sintetico.json');

const origen = 'https://terminal.test';
const inicio = Date.parse('2026-12-13T17:31:42.321Z');
const paneles = ['og', 'capa', 'libro'];

// Capturas del 13-12 recortadas por activo y ventana. El libro usa las mismas tres velas sintéticas.
function respuesta(url, datosLibro) {
  const { pathname, searchParams: q } = new URL(url, origen);
  const symbol = q.get('symbol');
  if (pathname === '/api/libro/mapa') {
    if (typeof datosLibro === 'function') return datosLibro(q);
    return { ...datosLibro, symbol, marco: q.get('marco'), estadistica: q.get('estadistica') };
  }
  let vista = pathname.split('grandes-')[1];
  if (vista === 'capa') {
    const horas = (Date.parse(q.get('hasta')) - Date.parse(q.get('desde'))) / 3600000;
    vista += '-' + horas + 'h';
  }
  return require('./fixtures/terminal/' + symbol + '.json')[vista];
}

function lienzo() {
  const cv = new Node('canvas');
  const g = {
    setTransform() { this.rects = []; this.aros = 0; },
    fillRect(x, y, w, h) { this.rects.push({ x, y, w, h, color: this.fillStyle }); },
    strokeRect() { this.aros++; },
    fillText() {},
  };
  cv.parentElement = { clientWidth: 900 };
  cv.getBoundingClientRect = () => ({ left: 0, top: 0, width: 900 });
  cv.getContext = () => g;
  return cv;
}

async function terminal({ caida = false, datosLibro = libro } = {}) {
  const document = new Node();
  const els = {};
  const html = fs.readFileSync(path.join(RAIZ, 'static/terminal.html'), 'utf8');
  for (const [, id] of html.matchAll(/\bid="([^"]+)"/g)) els[id] = new Node();
  for (const id of ['capa', 'libro']) {
    // Cada repintado del artículo sustituye también el canvas y sus eventos.
    let contenido;
    Object.defineProperty(els[id], 'innerHTML', {
      get: () => contenido,
      set(valor) {
        contenido = valor;
        els[id + '-cv'] = valor.includes('id="' + id + '-cv"') ? lienzo() : null;
        els[id + '-tip'] = valor.includes('id="' + id + '-tip"') ? new Node() : null;
      },
    });
  }
  document.getElementById = id => els[id];
  document.dispatchEvent = e => document.dispatch(e.type, e);
  const llamadas = [];
  let ahora = inicio;
  const ctx = vm.createContext({
    document, window: new Node(), URLSearchParams, setInterval() {},
    CustomEvent: class { constructor(type, { detail }) { this.type = type; this.detail = detail; } },
    Date: class extends Date { static now() { return ahora; } },
    fetch: async url => {
      llamadas.push(url);
      if (caida) return { ok: false, status: 500, json: async () => ({ detail: 'sin servicio' }) };
      return { ok: true, json: async () => respuesta(url, datosLibro) };
    },
  });
  vm.runInContext(fs.readFileSync(path.join(RAIZ, 'static/mesa/mesa-datos.js'), 'utf8'), ctx, { filename: 'mesa-datos.js' }); // va antes en terminal.html
  for (const id of paneles) {
    const nombre = 'terminal-' + id + '.js';
    vm.runInContext(fs.readFileSync(path.join(RAIZ, 'static/terminal', nombre), 'utf8'), ctx, { filename: nombre });
  }
  async function comprobar() {
    await new Promise(setImmediate);
    // Fuera de fetch para que el manejo de errores de la página no capture un fallo del test.
    for (const url of llamadas) {
      assert.match(url, /^\/api\//);
      const u = new URL(url, origen);
      assert.equal(u.origin, origen);
      assert.match(u.pathname, /^\/api\//);
    }
    for (const el of Object.values(els)) {
      if (el) assert.doesNotMatch((el.innerHTML || '') + el.textContent, /NaN|undefined|null/);
    }
  }
  await comprobar();
  return {
    els, llamadas,
    avanzar(segundos) { ahora += segundos * 1000; },
    fallar() { caida = true; },
    async clic(id, clave, valor) {
      assert.ok(els[id].innerHTML.includes('data-' + clave + '="' + valor + '"'), clave + '=' + valor);
      const boton = { dataset: { [clave]: valor } };
      const closest = s => s === 'button' || s === '#' + id + ' button' ? boton : null;
      document.dispatch('click', { target: { closest } });
      await comprobar();
    },
  };
}

function peticion(url, ruta, parametros) {
  const u = new URL(url, origen);
  assert.equal(u.pathname, '/api/' + ruta);
  assert.deepEqual([...u.searchParams].sort(), Object.entries(parametros).sort());
}

// Bordes UTC anteriores a las 17:31:42.321, incluidos los marcos de segundos.
const ejecuciones = {
  '3h': ['14:31:00', '17:31:00', '1m'],
  '1h': ['16:31:00', '17:31:00', '1m'],
  '6h': ['11:31:00', '17:31:00', '1m'],
  '24h': ['17:30:00', '17:30:00', '5m'],
};
const reposo = {
  '1h': ['16:31:30', '17:31:30', '30s'],
  '15m': ['17:16:40', '17:31:40', '5s'],
  '3h': ['14:31:00', '17:31:00', '1m'],
  '6h': ['11:30:00', '17:30:00', '5m'],
};

for (const [symbol, paso] of Object.entries({ BTC: '500', ETH: '20', SOL: '1' })) {
  test(symbol + ' · pestañas, mapas y parámetros UTC de cada petición', async () => {
    const t = await terminal();
    if (symbol !== 'BTC') {
      t.llamadas.length = 0;
      await t.clic('activos', 'act', symbol);
    }
    assert.equal(t.llamadas.length, 3);
    const iniciales = t.llamadas.splice(0);
    for (const id of paneles) assert.match(t.els[id].innerHTML, new RegExp(symbol + '</h2>'));
    const zona = { desde: '2026-12-12T17:00:00Z', hasta: '2026-12-13T17:00:00Z', paso };
    for (const [sec, extra] of Object.entries({ ahora: {}, zona, spot: { horas: '24' } })) {
      if (sec !== 'ahora') await t.clic('og', 'sec', sec);
      peticion(sec === 'ahora' ? iniciales[0] : t.llamadas.shift(), 'orderflow/grandes-' + sec, { symbol, ...extra });
      assert.match(t.els.og.innerHTML, /<tbody><tr><td>/);
      assert.match(t.els.og.innerHTML, /SIN CALIBRAR/);
    }
    for (const [id, ventanas] of [['capa', ejecuciones], ['libro', reposo]]) {
      const esLibro = id === 'libro';
      let primera = iniciales[esLibro ? 2 : 1];
      for (const [ven, [ini, fin, marco]] of Object.entries(ventanas)) {
        if (!primera) await t.clic(id, esLibro ? 'lven' : 'ven', ven);
        const desde = (ven === '24h' ? '2026-12-12T' : '2026-12-13T') + ini + 'Z';
        const hasta = '2026-12-13T' + fin + 'Z';
        const q = { symbol, desde, hasta, marco };
        if (esLibro) q.estadistica = 'media';
        peticion(primera || t.llamadas.shift(), esLibro ? 'libro/mapa' : 'orderflow/grandes-capa', q);
        primera = null;
        const cv = t.els[id + '-cv'];
        const g = cv.getContext('2d');
        assert.ok(g.rects.some(r => r.color.startsWith('rgb(')));
        if (!esLibro) {
          assert.ok(g.aros > 0);
          cv.dispatch('mousemove', { clientX: 300, clientY: 200 });
          assert.match(t.els['capa-tip'].innerHTML, /CDMX/);
        }
      }
      for (const nivel of ['0', '6']) await t.clic(id, esLibro ? 'lagr' : 'agr', nivel);
    }
    assert.deepEqual(t.llamadas, []);
  });
}

test('libro · filtrar por venue y estadística conserva la ventana', async () => {
  const t = await terminal();
  const base = { symbol: 'BTC', desde: '2026-12-13T16:31:30Z', hasta: '2026-12-13T17:31:30Z', marco: '30s' };
  await t.clic('libro', 'venue', 'perp');
  for (const estadistica of ['media', 'maximo', 'ultimo']) {
    if (estadistica !== 'media') await t.clic('libro', 'lest', estadistica);
    peticion(t.llamadas.at(-1), 'libro/mapa', { ...base, venues: 'perp', estadistica });
    assert.ok(t.els.libro.innerHTML.includes('estadística por vela: ' + estadistica));
  }
  assert.equal(t.llamadas.length, 6);
});

test('volver al activo anterior recupera los tres paneles sin repetir peticiones', async () => {
  const t = await terminal();
  await t.clic('activos', 'act', 'ETH');
  t.avanzar(29);
  await t.clic('activos', 'act', 'BTC');
  assert.equal(t.llamadas.length, 6);
  for (const id of paneles) {
    assert.match(t.els[id].innerHTML, /BTC<\/h2>/);
    assert.match(t.els[id].innerHTML, /<table|<canvas/);
  }
});

test('HTTP 500 sin dato previo deja el panel vacío con aviso, nunca a cero', async () => {
  const t = await terminal({ caida: true });
  for (const sec of ['ahora', 'zona', 'spot']) {
    if (sec !== 'ahora') await t.clic('og', 'sec', sec);
    for (const id of paneles) {
      const html = t.els[id].innerHTML;
      assert.match(html, /<div class="empty">FALTA DATO · HTTP 500 · sin servicio<\/div>/);
      assert.doesNotMatch(html, /<table|<canvas|<td>|>0(?:[.,]0+)?</);
    }
  }
});

for (const [id, clave, vista, otra, plazo] of [
  ['og', 'sec', 'ahora', 'zona', 60],
  ['og', 'sec', 'zona', 'ahora', 300],
  ['og', 'sec', 'spot', 'ahora', 300],
  ['capa', 'ven', '3h', '1h', 60],
  ['libro', 'lven', '1h', '15m', 30],
]) {
  test(id + ' · ' + vista + ' reutiliza la caché y conserva el dato si al caducar recibe 500', async () => {
    const t = await terminal();
    const dato = () => id === 'og' ? t.els.og.innerHTML.match(/<tbody>.*<\/tbody>/)[0]
      : t.els[id + '-cv'].getContext('2d').rects.filter(r => r.color.startsWith('rgb('));
    await t.clic(id, clave, vista);
    const bueno = dato();
    assert.ok(bueno.length);
    await t.clic(id, clave, otra);
    const antes = t.llamadas.length;
    t.avanzar(plazo - 1);
    await t.clic(id, clave, vista);
    assert.equal(t.llamadas.length, antes);
    assert.deepEqual(dato(), bueno);
    t.avanzar(1);
    t.fallar();
    await t.clic(id, clave, vista);
    assert.equal(t.llamadas.length, antes + 1);
    assert.match(t.els[id].innerHTML, /Última actualización fallida:.*HTTP 500.*se muestra el dato anterior/);
    assert.deepEqual(dato(), bueno);
  });
}

// Centro de cada celda del recorte de tres velas y cinco niveles en el área de dibujo.
function celda(t, columna, nivel) {
  const cv = t.els['libro-cv'];
  const clientX = 70 + (columna + 0.5) * (cv.width - 78) / 3;
  const clientY = 6 + ((47920 - nivel) / 10 + 0.5) * (cv.height - 30) / 5;
  cv.dispatch('mousemove', { clientX, clientY });
  const tip = t.els['libro-tip'];
  assert.equal(tip.hidden, false);
  assert.doesNotMatch(tip.innerHTML, /NaN|undefined|null/);
  const fondo = cv.getContext('2d').rects.findLast(({ x, y, w, h }) =>
    x <= clientX && clientX < x + w && y <= clientY && clientY < y + h);
  return { texto: tip.innerHTML, color: fondo.color };
}

test('libro · nivel ausente dentro de cubre y justo fuera de ambos bordes', async () => {
  const t = await terminal();
  const dentro = celda(t, 0, 47900);
  assert.match(dentro.texto, /0 conocido/);
  assert.equal(dentro.color, '#0b121c');
  for (const nivel of [47920, 47880]) {
    const fuera = celda(t, 0, nivel);
    assert.match(fuera.texto, /FALTA DATO: ningún venue cubre este nivel/);
    assert.equal(fuera.color, '#2a2f3a');
  }
});

test('libro · un lado desconocido sigue ausente aunque el otro sea cero', async () => {
  const t = await terminal();
  assert.match(celda(t, 0, 47890).texto, /compra 1.2K · venta —/);
  assert.match(celda(t, 1, 47920).texto, /compra — · venta 500\.00/);
  assert.match(celda(t, 0, 47910).texto, /compra — · venta 0\.00/);
  assert.match(celda(t, 1, 47880).texto, /FALTA DATO/);
  assert.equal(celda(t, 0, 47910).color, '#2a2f3a');
  assert.equal(celda(t, 1, 47880).color, '#2a2f3a');
});

test('libro · una vela sin fotos queda marcada en gris y con aviso', async () => {
  const t = await terminal();
  assert.match(t.els.libro.innerHTML, /<b>1<\/b> FALTA DATO/);
  for (const nivel of [47880, 47900, 47920]) {
    const vela = celda(t, 2, nivel);
    assert.equal(vela.color, '#2a2f3a');
    assert.match(vela.texto, /FALTA DATO en esta vela/);
  }
});

test('libro · distingue lados desconocidos incluso sin importes positivos para la escala', async () => {
  const datosLibro = structuredClone(libro);
  for (const v of datosLibro.velas) {
    for (const n of v.niveles) {
      if (n.compra_usd !== null) n.compra_usd = '0';
      if (n.venta_usd !== null) n.venta_usd = '0';
    }
  }
  const t = await terminal({ datosLibro });
  assert.equal(celda(t, 0, 47890).color, '#2a2f3a');
  assert.equal(celda(t, 0, 47900).color, '#0b121c');
});

/* ------------------------------------------------------------------ PAN-3: cuántos venues llegan, y el máximo agrupado
 * Un mapa a medida: `alcances` es [[desde, hasta], ...] de cada venue; una celda de 1000 USD en cada nivel que alguien cubre. */
function mapaDe({ paso = 10, base = paso, alcances, velas = 3, falta = [], esperadas = 6 }) {
  const venues = alcances.map((_, i) => 'v' + (i + 1));
  const dec = (x) => String(Number(x.toPrecision(12)));
  const cubre = Object.fromEntries(venues.map((v, i) => [v, { desde: dec(alcances[i][0]), hasta: dec(alcances[i][1]) }]));
  const lo = Math.round(Math.min(...alcances.map((r) => r[0])) / paso), hi = Math.round(Math.max(...alcances.map((r) => r[1])) / paso);
  const niveles = [];
  for (let k = lo; k <= hi; k++) niveles.push({ nivel: dec(k * paso), compra_usd: '1000', venta_usd: null, n: 1 });
  return (q) => ({ ...libro, symbol: q.get('symbol'), estadistica: q.get('estadistica'), paso: dec(paso), paso_base: dec(base), venues,
    velas: Array.from({ length: velas }, (_, i) => ({ ts: new Date(inicio - (velas - i) * 30000).toISOString(),
      estado: falta.includes(i) ? 'FALTA DATO' : 'HECHO', fotos: {}, fotos_esperadas: esperadas,
      cubre: falta.includes(i) ? {} : cubre, niveles: falta.includes(i) ? [] : niveles })) });
}

// La franja que empieza en `nivel`, en una columna: su etiqueta, las rayas que la cruzan y el color de la celda.
function franja(t, { columna = 0, columnas = 3, nivel, blk, lo, hi }) {
  const cv = t.els['libro-cv'], ancho = (cv.width - 78) / columnas, filas = Math.round((hi - lo) / blk) + 1;
  const x0 = 70 + columna * ancho, clientY = 6 + ((hi - nivel) / blk + 0.5) * (cv.height - 30) / filas;
  cv.dispatch('mousemove', { clientX: x0 + ancho / 2, clientY });
  const suyos = cv.getContext('2d').rects.filter((r) => r.y <= clientY && clientY < r.y + r.h && r.x >= x0 - 0.01 && r.x + r.w <= x0 + ancho + 0.01);
  return { texto: t.els['libro-tip'].innerHTML, rayas: suyos.filter((r) => r.w === 1 && r.color.startsWith('rgba(')).length,
           color: suyos.findLast((r) => r.color.startsWith('rgb(')) };
}

test('libro · Suma: una franja a la que no llegan todos los venues va rayada y dice cuántos llegan', async () => {
  const t = await terminal({ datosLibro: mapaDe({ alcances: [[47800, 47990], [47850, 47940], [47880, 47910]], falta: [1] }) });
  const en = (nivel, columna = 0) => franja(t, { columna, nivel, blk: 10, lo: 47800, hi: 47990 });
  // el borde exacto de cada venue, un nivel a cada lado
  for (const [nivel, llegan, no] of [[47880, 3, null], [47870, 2, 'v3'], [47910, 3, null], [47920, 2, 'v3'], [47850, 2, 'v3'],
                                     [47840, 1, 'v2, v3'], [47940, 2, 'v3'], [47950, 1, 'v2, v3']]) {
    const f = en(nivel);
    assert.ok(f.texto.includes('llegan ' + llegan + ' de 3 venues' + (no ? ' · no llegan: ' + no + '<' : '<')), nivel + ': ' + f.texto);
    assert.equal(f.rayas > 0, llegan < 3, String(nivel));
    assert.ok(f.color, 'el color de la celda no se quita: ' + nivel);
  }
  assert.equal(en(47840).color.color, en(47890).color.color); // mismo importe, mismo color, con rayas y sin ellas
  assert.equal(en(47840, 1).rayas, 0); // una vela sin dato es gris, no rayada
  assert.match(en(47840, 1).texto, /FALTA DATO en esta vela/);
  assert.ok(t.els.libro.innerHTML.includes('En la última vela con dato, de 3 venues llegan 3 entre 47,880 y 47,920; 2 o más entre 47,850 y 47,950; '
    + '1 o más entre 47,800 y 48,000. '));
  assert.ok(t.els.libro.innerHTML.includes('no se estima lo que falta'));
});

test('libro · Suma: una franja gruesa que un venue cubre a medias no cuenta como cubierta por él', async () => {
  const t = await terminal({ datosLibro: mapaDe({ alcances: [[47800, 47990], [47860, 47940]] }) });
  await t.clic('libro', 'lagr', '3'); // franjas de 100
  await t.clic('libro', 'lagr', '2'); // y de 50
  const en = (nivel) => franja(t, { nivel, blk: 50, lo: 47800, hi: 47950 });
  assert.ok(en(47850).texto.includes('llegan 1 de 2 venues · solo a una parte: v2<') && en(47850).rayas > 0);
  assert.ok(en(47900).texto.includes('llegan 2 de 2 venues<') && en(47900).rayas === 0); // su ultimo nivel, 47.940, cierra la franja
  const corto = await terminal({ datosLibro: mapaDe({ alcances: [[47800, 47990], [47850, 47930]] }) }); // un nivel menos
  await corto.clic('libro', 'lagr', '2');
  const suya = (nivel) => franja(corto, { nivel, blk: 50, lo: 47800, hi: 47950 });
  assert.ok(suya(47850).texto.includes('llegan 2 de 2 venues<') && suya(47850).rayas === 0);
  assert.ok(suya(47900).texto.includes('llegan 1 de 2 venues · solo a una parte: v2<') && suya(47900).rayas > 0);
});

test('libro · un solo venue no habla de cuántos llegan ni se raya', async () => {
  const t = await terminal({ datosLibro: mapaDe({ alcances: [[47800, 47990]] }) });
  const f = franja(t, { nivel: 47800, blk: 10, lo: 47800, hi: 47990 });
  assert.equal(f.rayas, 0);
  assert.doesNotMatch(f.texto + t.els.libro.innerHTML, /llegan \d|Rayado/);
});

test('libro · el máximo de una franja lo pide agrupado: nunca suma máximos de niveles distintos', async () => {
  const fino = { alcances: [[100, 105]], paso: 0.02 };
  const t = await terminal({ datosLibro: (q) => {
    const paso = Number(q.get('paso') || 0.02);
    return mapaDe({ ...fino, paso, base: 0.02, alcances: [[100, 105]] })(q);
  } });
  const pasos = () => t.llamadas.filter((u) => u.includes('estadistica=maximo')).map((u) => new URL(u, origen).searchParams.get('paso'));
  await t.clic('libro', 'lest', 'maximo'); // 251 niveles de 0.02: el auto elige 2, y ya lo sabe por la media
  assert.deepEqual(pasos(), ['0.04']);
  assert.match(franja(t, { nivel: 100, blk: 0.04, lo: 100, hi: 105 }).texto, /en reposo 1\.0K/); // lo servido, sin sumar otra vez
  await t.clic('libro', 'lagr', '4');
  assert.deepEqual(pasos(), ['0.04', '0.5']);
  await t.clic('libro', 'lagr', '0');
  assert.deepEqual(pasos(), ['0.04', '0.5', null]);
  // y la media se sigue sumando aquí: ninguna petición suya lleva paso
  assert.ok(t.llamadas.filter((u) => u.includes('estadistica=media')).every((u) => !u.includes('paso=')));
});

test('libro · el máximo en una vista nueva pregunta primero el paso y luego la franja', async () => {
  const t = await terminal({ datosLibro: (q) => mapaDe({ paso: Number(q.get('paso') || 10), base: 10, alcances: [[40000, 50000]] })(q) });
  await t.clic('libro', 'lest', 'maximo');
  t.llamadas.length = 0;
  await t.clic('libro', 'lven', '3h');
  assert.deepEqual(t.llamadas.map((u) => new URL(u, origen).searchParams.get('paso')), [null, '100']);
  assert.match(t.els.libro.innerHTML, /estadística por vela: maximo/);
});

test('libro · con una sola foto por vela lo dice, y con varias dice qué es cada estadística', async () => {
  const una = await terminal({ datosLibro: mapaDe({ alcances: [[47800, 47990]], esperadas: 1 }) });
  assert.match(una.els.libro.innerHTML, /Con una sola foto por vela, la media es esa foto\./);
  const t = await terminal({ datosLibro: mapaDe({ alcances: [[47800, 47990], [47800, 47990]] }) });
  assert.match(t.els.libro.innerHTML, /Media = compra \+ venta de cada foto/);
  await t.clic('libro', 'lest', 'maximo');
  assert.match(t.els.libro.innerHTML, /la de cada venue puede ser de un momento distinto/);
});

test('libro · los niveles de SOL (paso 0.02) caen cada uno en su fila', async () => {
  const t = await terminal({ datosLibro: mapaDe({ paso: 0.02, alcances: [[123.4, 125.4]] }) });
  await t.clic('libro', 'lagr', '0');
  for (let k = 0; k <= 100; k++) {
    const nivel = Number((123.4 + k * 0.02).toFixed(2));
    assert.match(franja(t, { nivel, blk: 0.02, lo: 123.4, hi: 125.4 }).texto, /en reposo 1\.0K/, String(nivel));
  }
});

/* ------------------------------------------------------------------ REV-2: lo que ninguna foto vio no es un 0
 * Un mapa con `tramos`: `venues` es { nombre: { cubre, alguna, todas } } y `con` los niveles con 1000 USD; los demás no salen. */
function conTramos({ venues, con, paso = 10 }) {
  const texto = (r) => r && r.map(String), nombres = Object.keys(venues);
  const cubre = Object.fromEntries(nombres.map((v) => [v, { desde: String(venues[v].cubre[0]), hasta: String(venues[v].cubre[1]) }]));
  const tramos = Object.fromEntries(nombres.filter((v) => venues[v].alguna).map((v) => [v, { alguna: venues[v].alguna.map(texto), todas: texto(venues[v].todas) }]));
  return (q) => ({ ...libro, symbol: q.get('symbol'), estadistica: q.get('estadistica'), paso: String(paso), paso_base: String(paso), venues: nombres,
    velas: [0, 1, 2].map((i) => ({ ts: new Date(inicio - (3 - i) * 30000).toISOString(), estado: 'HECHO', fotos: {}, fotos_esperadas: 6, cubre, tramos,
      niveles: con.map((nivel) => ({ nivel: String(nivel), compra_usd: '1000', venta_usd: null, n: 1 })) })) });
}
// Lo que se ve en un precio de la primera vela: el color de fondo, si lleva rayas y la etiqueta.
function enPrecio(t, precio, { lo, hi, blk = 10 }) {
  const cv = t.els['libro-cv'], filas = Math.round((hi - lo) / blk) + 1;
  const clientX = 70 + (cv.width - 78) / 6, clientY = 6 + (hi + blk - precio) / blk * (cv.height - 30) / filas;
  cv.dispatch('mousemove', { clientX, clientY });
  const aqui = cv.getContext('2d').rects.filter((r) => r.y <= clientY && clientY < r.y + r.h);
  return { texto: t.els['libro-tip'].innerHTML, color: aqui.findLast((r) => r.w > 1 && r.x <= clientX && clientX < r.x + r.w).color,
           rayas: aqui.some((r) => r.w === 1 && r.color.startsWith('rgba(') && r.x < 70 + (cv.width - 78) / 3) };
}
const GRIS = '#2a2f3a', FONDO = '#0b121c';

test('libro · el hueco entre dos tramos de un venue es FALTA DATO, no un 0', async () => {
  const t = await terminal({ datosLibro: conTramos({ con: [47800, 47810, 47840, 47850],
    venues: { v1: { cubre: [47840, 47850], alguna: [[47800, 47810], [47840, 47850]], todas: null } } }) });
  const en = (p) => enPrecio(t, p, { lo: 47800, hi: 47850 });
  for (const p of [47821, 47829, 47831, 47839]) {
    assert.equal(en(p).color, GRIS, String(p));
    assert.match(en(p).texto, /FALTA DATO: ningún venue cubre este nivel/);
    assert.equal(en(p).rayas, false);
  }
  for (const p of [47801, 47819, 47841, 47859]) { // el último y el primer nivel de cada tramo, hasta su borde
    assert.match(en(p).color, /^rgb\(/, String(p));
    assert.match(en(p).texto, /en reposo 1\.0K/);
  }
});

test('libro · lo que vio otro venue tapa el hueco, y dos tramos que se tocan no dejan raya gris', async () => {
  const t = await terminal({ datosLibro: conTramos({ con: [47800, 47850], venues: {
    v1: { cubre: [47840, 47850], alguna: [[47800, 47810], [47840, 47850]], todas: null }, v2: { cubre: [47820, 47830] } } }) });
  const en = (p) => enPrecio(t, p, { lo: 47800, hi: 47850 });
  for (const p of [47815, 47825, 47835, 47845]) assert.equal(en(p).color, FONDO, String(p));
  assert.match(en(47825).texto, /0 conocido \(cubren v2\).*llegan 1 de 2 venues · no llegan: v1/);
  assert.ok(t.els.libro.innerHTML.includes('de 2 venues llegan 1 entre 47,800 y 47,860. '));
});

test('libro · un nivel sin importe que no vieron todas las fotos va rayado y no se llama 0 conocido', async () => {
  const t = await terminal({ datosLibro: conTramos({ con: [47800, 47850],
    venues: { v1: { cubre: [47800, 47850], alguna: [[47800, 47850]], todas: [47820, 47850] } } }) });
  const en = (p) => enPrecio(t, p, { lo: 47800, hi: 47850 });
  assert.match(en(47815).texto, /0 en lo que se vio, no un 0 conocido.*no llegan a toda la franja en todas las fotos de la vela: v1/);
  assert.deepEqual([en(47815).color, en(47815).rayas], [FONDO, true]);
  for (const p of [47825, 47845]) { // el borde exacto de lo que vieron todas
    assert.match(en(p).texto, /0 conocido \(cubren v1\)/);
    assert.deepEqual([en(p).color, en(p).rayas], [FONDO, false]);
  }
  assert.equal(en(47805).rayas, false); // con importe: la media ya divide por las fotos que llegan
  assert.match(t.els.libro.innerHTML, /si además tiene rayas, valía 0 en las fotos que llegan a él/);
});

test('libro · una franja gruesa sobre el hueco se cubre a medias, y el gris llega hasta el nivel exacto', async () => {
  const t = await terminal({ datosLibro: conTramos({ con: [47800, 47890],
    venues: { v1: { cubre: [47870, 47890], alguna: [[47800, 47820], [47870, 47890]], todas: null } } }) });
  await t.clic('libro', 'lagr', '2'); // franjas de 50
  const en = (p) => enPrecio(t, p, { lo: 47800, hi: 47850, blk: 50 });
  assert.match(en(47835).texto, /en reposo 1\.0K/); // la franja de 47.800 tiene importe y se pinta entera
  const cv = t.els['libro-cv'], grises = cv.getContext('2d').rects.filter((r) => r.color === GRIS && r.x === 70 && r.w < cv.width);
  const y = (p) => 6 + (47900 - p) / 50 * (cv.height - 30) / 2;
  assert.ok(grises.some((r) => Math.abs(r.y - y(47870)) < 1e-6 && Math.abs(r.y + r.h - y(47830)) < 1e-6), 'el hueco va de 47.830 a 47.870');
});

test('libro · un importe que solo se conoce por un lado sale, rayado y diciendo que está incompleto', async () => {
  const t = await terminal({ datosLibro: conTramos({ con: [47800, 47810], venues: { v1: { cubre: [47810, 47810] } } }) });
  const f = enPrecio(t, 47805, { lo: 47800, hi: 47810 });
  assert.match(f.texto, /incompleto: ningún venue llega a toda la franja por los dos lados.*en reposo 1\.0K/);
  assert.equal(f.rayas, true);
});

test('libro · el pie no une en un solo tramo lo que llega a dos', async () => {
  const t = await terminal({ datosLibro: conTramos({ con: [47800], venues: {
    v1: { cubre: [47840, 47850], alguna: [[47800, 47810], [47840, 47850]], todas: null }, v2: { cubre: [47800, 47850] } } }) });
  assert.ok(t.els.libro.innerHTML.includes('de 2 venues llegan 2 entre 47,800 y 47,820 y entre 47,840 y 47,860; 1 o más entre 47,800 y 47,860. '));
});

test('libro · al máximo y a paso grueso, el venue que solo conoce un lado va en el total y la etiqueta no dice que falta', async () => {
  // v2 tiene 1000 en la franja y no la conoce por los dos lados: el API no lo da por cubierto y su importe sí va sumado
  const fino = conTramos({ con: [47800], venues: { v1: { cubre: [47800, 47990] }, v2: { cubre: [47800, 47850] } } });
  const grueso = conTramos({ con: [47800], paso: 100, venues: { v1: { cubre: [47800, 47900] } } });
  const t = await terminal({ datosLibro: (q) => (q.get('paso') === '100' ? { ...grueso(q), paso_base: '10', venues: ['v1', 'v2'] } : fino(q)) });
  const en = () => enPrecio(t, 47850, { lo: 47800, hi: 47900, blk: 100 }).texto, solo = 'el total es solo el de los que llegan';
  await t.clic('libro', 'lagr', '3'); // la media se pide fina y se agrupa aquí: v2 llega a una parte
  assert.match(en(), /en reposo 1\.0K.*llegan 1 de 2 venues · solo a una parte: v2</);
  assert.ok(t.els.libro.innerHTML.includes(solo + ', no se estima'));
  await t.clic('libro', 'lest', 'maximo');
  assert.match(en(), /en reposo 1\.0K.*llegan 1 de 2 venues · no llegan por los dos lados \(si conocen uno, va en el total\): v2</);
  assert.ok(t.els.libro.innerHTML.includes(solo + ' y, a este paso, el lado que otro conozca, no se estima'));
});
