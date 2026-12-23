'use strict';
// WYC-1 · las dos pantallas pintan el aviso que sirve el backend JUNTO a la lectura de Wyckoff, no al pie,
// y a 360 px se lee entero. Si la respuesta no lo trae, no se inventa.

const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { cargarApp, Node } = require('./harness');
const { cargaMesa } = require('./harness-mesa.js');

const RAIZ = path.join(__dirname, '..', '..');
const lee = (...p) => fs.readFileSync(path.join(RAIZ, ...p), 'utf8');
// El texto es el del backend, no una copia: aqui se lee de donde se sirve.
const servida = lee('app', 'wyckoff.py').match(/^AVISO_LECTURA = "([^"]+)"$/m);
const FRASE = servida ? servida[1] : 'app/wyckoff.py no sirve ninguna frase';

const respuesta = (bias) => ({
  available: true,
  range: { available: true, low: 60968.3, high: 84937.46, mid: 72952.88, bars: 270, from: '2026-03-01', to: '2026-12-01' },
  phase: { code: 'B', state: 'construccion_de_causa', explanation: 'El precio sigue rotando dentro del rango.' },
  bias: { score: -12.3, bias: 'neutral', reading: 'equilibrio_sin_ventaja', aviso: FRASE, components: [], ...bias },
  events: [], current: { position_pct: 40 }, trade_map: {},
});
const sinAviso = () => { const r = respuesta(); delete r.bias.aviso; return r; };

// ------------------------------------------------------------------------------------------------------------- mesa
const { ctx } = cargaMesa();
const mesa = (d) => ctx.panelWyckoff({ ok: true, datos: d });
const tabla = (p) => p.children.find((n) => n.tagName === 'TABLE');
const filas = (p) => tabla(p).children.map((tr) => tr.children.map((td) => td.textContent));

test('mesa · el aviso es la fila siguiente a la lectura', () => {
  const f = filas(mesa(respuesta()));
  const i = f.findIndex((x) => x[0] === 'lectura');
  assert.equal(f[i][1], 'equilibrio_sin_ventaja');
  assert.deepEqual([...f[i + 1]], [FRASE]);
  assert.equal(f[i + 2][0], 'score');
  assert.equal(f.filter((x) => x.includes(FRASE)).length, 1);
});

test('mesa · sin aviso, o sin lectura, la tabla es la de siempre', () => {
  const claves = ['fase', 'explicacion', 'sesgo', 'lectura', 'score', 'evidencia', 'rango', 'barras'];
  for (const d of [sinAviso(), respuesta({ aviso: null }), respuesta({ aviso: '' }), respuesta({ reading: null })]) {
    assert.deepEqual(filas(mesa(d)).map((x) => x[0]), claves);
  }
  assert.ok(!mesa({ available: false }).textContent.includes(FRASE));
});

test('mesa · a 360 px la frase parte linea y cabe entera', () => {
  const t = tabla(mesa(respuesta()));
  const celda = t.children.map((tr) => tr.children[0]).find((td) => td.textContent === FRASE);
  assert.ok(celda, 'la tabla no trae la frase');
  assert.equal(celda.getAttribute('colspan'), '2');
  const { whiteSpace, maxWidth } = celda.children[0].style;
  assert.equal(whiteSpace, 'normal'); // table.rejilla td lleva nowrap
  // El borde izquierdo de la frase, medido en la hoja: el margen de main + borde y relleno de la tarjeta + el de la celda.
  const css = lee('static', 'mesa', 'mesa.css');
  const px = (re) => Number(css.match(re)[1]);
  const izquierda = px(/\nmain \{[^}]*padding: \d+px (\d+)px/) + px(/\n\.tarjeta \{[^}]*border: (\d+)px/)
    + px(/\n\.tarjeta \{[^}]*padding: (\d+)px/) + px(/\ntable\.rejilla td \{[^}]*padding: \d+px (\d+)px/);
  assert.match(maxWidth, /^\d+px$/);
  assert.ok(izquierda + parseInt(maxWidth, 10) <= 360, `${izquierda} + ${maxWidth}`);
});

// ------------------------------------------------------------------------------------------------------------ panel
const app = cargarApp();
const nodos = new Map();
app.document.getElementById = (id) => {
  if (!nodos.has(id)) nodos.set(id, new Node('div'));
  return nodos.get(id);
};
const veredicto = (d) => {
  app.renderWyckoff(d);
  const cuerpo = app.document.getElementById('wyckoff-body');
  return { cuerpo, hijos: cuerpo.children[0].children[0] ? cuerpo.children[0].children[0].children : [] };
};

test('panel · el aviso va entre la lectura y la fase', () => {
  const { cuerpo, hijos } = veredicto(respuesta());
  assert.match(hijos[0].textContent, /^Equilibrio sin ventaja · /);
  assert.equal(hijos[1].textContent, FRASE);
  assert.match(hijos[2].textContent, /^Fase B · /);
  assert.equal(cuerpo.walk().filter((n) => !n.children.length && n.textContent === FRASE).length, 1);
});

test('panel · sin aviso, la cabecera es la de siempre', () => {
  for (const d of [sinAviso(), respuesta({ aviso: null }), respuesta({ aviso: '' })]) {
    assert.deepEqual([...veredicto(d).hijos].map((n) => n.className), ['wyckoff-verdict neutral', 'wyckoff-phase']);
  }
  assert.ok(!veredicto({ available: false, reason: 'sin rango' }).cuerpo.textContent.includes(FRASE));
});

test('panel · a 360 px la frase parte linea: ni ella ni lo que la contiene lo impide', () => {
  const css = lee('static', 'app.css');
  const { hijos } = veredicto(respuesta());
  assert.equal(hijos[1].className, 'reading-warning');
  for (const clase of ['reading-warning', 'wyckoff-head', 'wyckoff-body', 'wyckoff-panel', 'panel']) {
    const reglas = [...css.matchAll(new RegExp(`(?:^|[,}\\s])\\.${clase}\\s*(?:,[^{}]*)?\\{([^}]*)\\}`, 'g'))].map((m) => m[1]);
    assert.ok(reglas.length, clase);
    // .panel recorta lo que se sale; con la frase partida en lineas no hay nada que recortar.
    for (const r of reglas) assert.doesNotMatch(r, clase === 'panel' ? /nowrap/ : /nowrap|overflow:/, clase);
  }
  assert.match(css, /@media \(max-width: 700px\)[\s\S]*?\.wyckoff-head, \.wyckoff-plan \{ grid-template-columns: 1fr; \}/);
});

test('ninguna de las dos pantallas mete la frase con innerHTML', () => {
  for (const f of [['static', 'mesa', 'mesa-paneles.js'], ['static', 'js', '11-rango-wyckoff-y-sesion.js']]) {
    assert.doesNotMatch(lee(...f), /innerHTML|insertAdjacentHTML|outerHTML/, f.at(-1));
  }
});
