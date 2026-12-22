'use strict';
// L34-R1 · la grafica de CVD spot contra futuros dibuja cada TRAMO aparte y su pie dice que la suma vuelve a empezar.
const test = require('node:test');
const assert = require('node:assert/strict');
const { cargarApp, Node } = require('./harness');

const T0 = Date.UTC(2026, 11, 10, 12) / 1000;
// valores de cvd_diff por cubo de 5 min; null es el cubo cortado. `tramo` es el que sirve la API.
function filas(diffs, conTramo = true) {
  let tramo = 0;
  let abiertos = 0;
  return diffs.map((v, i) => {
    if (v === null && abiertos) { tramo += 1; abiertos = 0; }
    if (v !== null) abiertos += 1;
    const f = { bucket: new Date((T0 + i * 300) * 1000).toISOString(), cvd_fut: i, cvd_spot: v, cvd_diff: v };
    return conTramo ? { ...f, tramo } : f;
  });
}
function pinta(cvd) {
  const app = cargarApp();
  const pie = Object.assign(new Node('p'), { id: 'cvd-gaps' });
  app.__dom.porId.set(pie.id, pie);
  const serie = () => ({ datos: [], setData(d) { this.datos = d; } });
  const chart = { addSeries: serie, timeScale: () => ({ fitContent() {} }), resize() {} };
  app.state.charts = { 'cvd-chart': chart, 'whale-chart': chart };
  app.state.series = { whale: serie() };
  app.state.seriesMeta = {};
  app.state.seriesPool = {};
  for (const k of ['cvdSpot', 'cvdFut', 'cvdDiff']) {
    app.state.seriesMeta[k] = { chartId: 'cvd-chart', options: {} };
    app.state.seriesPool[k] = [serie()];
  }
  app.renderFlowCharts(cvd, null, []);
  const lineas = k => app.state.seriesPool[k].map(s => s.datos.filter(p => 'value' in p).map(p => p.value));
  return { lineas, pie: pie.textContent };
}
const plano = v => JSON.parse(JSON.stringify(v));

test('cada tramo es una serie aparte: ninguna linea une dos sumas', () => {
  const { lineas, pie } = pinta(filas([10, 20, null, 5, null, null, 7, 8]));
  assert.deepEqual(plano(lineas('cvdDiff')), [[10, 20], [5], [7, 8]]);
  assert.deepEqual(plano(lineas('cvdSpot')), [[10, 20], [5], [7, 8]]);
  assert.deepEqual(plano(lineas('cvdFut')), [[0, 1, 2, 3, 4, 5, 6, 7]], 'la pata sana sigue entera');
  assert.match(pie, /Hay 2 huecos en la ventana y la suma vuelve a empezar en 0 después de cada hueco/);
  assert.match(pie, /los valores de dos tramos no se comparan entre sí/);
});

test('un hueco se dice en singular, y tambien al principio o al final', () => {
  for (const d of [[1, null, 2], [null, 1, 2], [1, 2, null]]) {
    assert.match(pinta(filas(d)).pie, /Hay 1 hueco en la ventana/);
  }
});

test('sin huecos, o con una API que no trae tramo, no se dice que la suma empieza de nuevo', () => {
  assert.equal(pinta(filas([1, 2, 0, 3])).pie, '4 muestras · sin huecos');
  const viejo = pinta(filas([1, 2, null, null], false)).pie;
  assert.match(viejo, /1 hueco\(s\)/);
  assert.doesNotMatch(viejo, /vuelve a empezar/);
});
