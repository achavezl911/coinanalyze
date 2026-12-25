'use strict';
// FIN1-N2 · el pie de «CVD spot vs futuros» dice que mercado dejo de llegar y desde cuando: en lo dibujado no se ve.
const test = require('node:test');
const assert = require('node:assert/strict');
const { cargarApp, Node } = require('./harness');

const pata = (leg, edad, tope) => ({ leg, age_seconds: edad, max_age_seconds: tope,
  as_of: edad === null ? null : new Date(Date.UTC(2026, 11, 25, 12) - edad * 1000).toISOString() });
function pie(fut, spot, rows) {
  const app = cargarApp();
  const nodo = Object.assign(new Node('p'), { id: 'cvd-gaps' });
  app.__dom.porId.set(nodo.id, nodo);
  const serie = () => ({ setData() {} });
  const chart = { addSeries: serie, timeScale: () => ({ fitContent() {} }), resize() {} };
  Object.assign(app.state, { charts: { 'cvd-chart': chart, 'whale-chart': chart }, series: { whale: serie() }, seriesMeta: {}, seriesPool: {} });
  for (const k of ['cvdSpot', 'cvdFut', 'cvdDiff']) {
    app.state.seriesMeta[k] = { chartId: 'cvd-chart', options: {} };
    app.state.seriesPool[k] = [serie()];
  }
  rows ||= [0, 1, 2].map(i => ({ bucket: new Date(Date.UTC(2026, 11, 25, 5, 5 * i)).toISOString(), cvd_fut: i, cvd_spot: i, cvd_diff: 0, tramo: 0 }));
  const legs = fut === undefined ? undefined : [pata('fut', fut, 120), pata('spot', spot, 300)];
  app.renderFlowCharts({ rows, tramos: [], ...(legs && { data_gaps: { legs } }) }, null, []);
  return { texto: nodo.textContent, clase: nodo.className };
}

test('las dos al dia: el pie es el de antes', () => {
  assert.deepEqual(pie(120, 300), pie());
  assert.doesNotMatch(pie(0, 0).texto, /sin datos/);
});
test('futuros parados hace 6 h', () => {
  const { texto, clase } = pie(21600, 40);
  assert.match(texto, / · Futuros: sin datos desde 2026-12-25 06:00 UTC \(hace 6 h\)\. Las tres líneas acaban ahí; Spot sigue llegando y sus horas de después no se dibujan\.$/);
  assert.equal(clase, 'source-note has-gaps');
});
test('contado parado: un segundo pasado su limite', () => {
  assert.match(pie(0, 301).texto, / · Spot: sin datos desde 2026-12-25 11:54 UTC \(hace 5 min\)\. .*; Futuros sigue llegando/);
});
test('las dos paradas, cada una con su hora', () => {
  assert.match(pie(259200, 5400).texto,
    / · Futuros: sin datos desde 2026-12-22 12:00 UTC \(hace 3 días\); Spot: sin datos desde 2026-12-25 10:30 UTC \(hace 1\.5 h\)\. Las tres líneas acaban ahí\.$/);
});
test('una que no tiene ni un dato no es cero ni una fecha', () => {
  const { texto } = pie(null, 0, []);
  assert.match(texto, / · Futuros: ningún dato guardado\. /);
  assert.doesNotMatch(texto, /1970|NaN|null|Invalid/);
});
test('un sobre sin el bloque (la API de antes) no afirma nada', () => {
  assert.doesNotMatch(pie().texto, /sin datos desde|ningún dato/);
});
test('el pie del refresco siguiente, con la pata de vuelta, no lo arrastra', () => {
  assert.equal(pie(0, 0).clase, 'source-note');
});
