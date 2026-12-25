'use strict';
// PAN-3 · la nota de debajo de la matriz de delta dice a que hora acaban las ventanas de 15 s, 30 s y 1 min, y cuanto antes de la lectura.
// Los dos `*_end_gap_seconds` van de la lectura al INICIO del ultimo tramo de 5 s: el fin es as_of - end_gap + 5.

const test = require('node:test');
const assert = require('node:assert/strict');
const { cargarApp, Node, INDEX_HTML } = require('./harness');

const app = cargarApp();
const nodos = new Map();
app.document.getElementById = id => {
  if (!nodos.has(id)) { const n = new Node('div'); n.id = id; nodos.set(id, n); }
  return nodos.get(id);
};
const fila = (window, spot, fut, extra = {}) => ({
  window, as_of: '2026-12-24T16:00:07.400000+00:00', coverage_status: 'complete', spot_delta: 1, fut_delta: 2, spot_volume: 4, fut_volume: 8,
  spot_source: 'realtime', spot_end_gap_seconds: spot, futures_end_gap_seconds: fut, ...extra });
const cortas = (spot, fut, extra) => ['15s', '30s', '1m'].map(w => fila(w, spot, fut, extra));
function nota(rows) {
  app.renderDeltaMatrix(rows);
  return app.document.getElementById('delta-fin-note').textContent;
}

test('dice a qué hora acaban las ventanas cortas y cuánto antes de la lectura', () => {
  assert.equal(nota([...cortas(12.4, 12.4), fila('3m', 7.4, 2.4)]),
    '15 s, 30 s y 1 min acaban a las 16:00:00Z, 7 s antes de la lectura: en el último tramo de 5 s que ya tienen spot y futuros.');
  assert.match(nota(cortas(35, 35)), /acaban a las 15:59:37Z, 30 s antes de la lectura/); // el borde: aun anclada
});

test('con el colector parado no dice que acaban: dice que les falta el final', () => {
  for (const [s, f] of [[35.1, 35.1], [605, 605], [605, 7], [12, 7]]) {
    const t = nota(cortas(s, f, { coverage_status: 'partial', spot_delta: null, fut_delta: null }));
    assert.match(t, /les falta el final: .*últimos 30 s \(lectura de las 16:00:07Z\)/);
    assert.doesNotMatch(t, /acaban a las/);
  }
});

test('sin hueco medido o sin hora, sin dato; nunca «0 s»', () => {
  for (const rows of [cortas(null, 7), cortas(7, null), cortas(undefined, undefined), cortas(7, 7, { as_of: null })]) {
    assert.equal(nota(rows), '15 s, 30 s y 1 min: sin dato reciente de spot, de futuros o de los dos.');
  }
});

test('con la ruta caída lo dice, y no deja la nota de la lectura anterior', () => {
  nota(cortas(12.4, 12.4));
  for (const rows of [[], null, { detail: 'error' }]) assert.equal(nota(rows), 'Sin dato: la matriz no ha contestado.');
});

test('una corta parcial dice en qué mercado le falta un tramo, y una completa no', () => {
  const titulo = extra => {
    app.renderDeltaMatrix([fila('15s', 7, 7, extra)]);
    return app.document.getElementById('delta-matrix').children[0].children[1].title;
  };
  assert.match(titulo({ coverage_status: 'partial', spot_coverage_reason: 'internal_gap' }), /falta algún tramo de 5 s en spot, y no consta que fuera silencio: no se da cifra$/);
  assert.match(titulo({ coverage_status: 'partial', spot_coverage_reason: 'internal_gap', futures_coverage_reason: 'internal_gap' }), /en spot y futuros, y no consta/);
  assert.equal(titulo({}), 'Spot: realtime · lag 7 s');
  assert.equal(titulo({ coverage_status: 'partial', futures_coverage_reason: 'data_gap' }), 'Spot: realtime · lag 7 s');
});

test('una completa a la que se le perdonan segundos lo dice, y una parcial no habla de perdón', () => {
  const titulo = extra => {
    app.renderDeltaMatrix([fila('1m', 7, 7, extra)]);
    return app.document.getElementById('delta-matrix').children[0].children[1].title;
  };
  assert.equal(titulo({ futures_coverage_reason: 'agg_minutes_short' }), 'Spot: realtime · lag 7 s · le faltan segundos en futuros: el 2 % de la ventana, como mucho');
  assert.equal(titulo({ coverage_status: 'partial', futures_coverage_reason: 'agg_minutes_short' }), 'Spot: realtime · lag 7 s');
});

test('la nota existe en la página, debajo de la matriz', () => {
  const html = require('node:fs').readFileSync(INDEX_HTML, 'utf8');
  assert.match(html, /<tbody id="delta-matrix"><\/tbody><\/table><\/div>\s*(?:<p class="source-note"[^>]*>[^<]*<\/p>\s*)?<p class="source-note" id="delta-fin-note"><\/p>/);
});
