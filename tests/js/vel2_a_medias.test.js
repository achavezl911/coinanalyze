'use strict';
// VEL-2 (CAB2-N6): la terminal dice las horas sumadas a medias donde se ve su cantidad. Las respuestas, con la forma de las rutas
// (app/orderflow_lectura.py _a_medias): {regla, sin_medir, horas: [{hora, falta_pct}]}.
const test = require('node:test');
const assert = require('node:assert');
const { lee } = require('./pag1-ayuda.js');

const SRC = lee('terminal/terminal-og.js');
const T = new Function(SRC.slice(SRC.indexOf('const ACTIVOS'), SRC.indexOf('function pintar()')) + 'return { vZona, vSpot, nota };')();
const limpia = (x) => x.replace(/<[^>]*>/g, ' ').replace(/ +/g, ' ').trim();
const H = (n) => new Date(Date.parse('2026-12-24T05:00:00Z') + n * 3600e3).toISOString().replace('.000Z', 'Z');
const medias = (horas, sin = 0) => ({ regla: 'x', sin_medir: sin, horas: horas.map(([k, f]) => ({ hora: H(k), falta_pct: f })) });
const zona = (m, mas = {}) => ({ desde: H(0), hasta: H(24), dato_desde: H(-300), as_of: H(24), paso: '500', umbrales: [], estado: {}, horas_sin_dato: [],
  horas_a_medias: m, niveles: [{ nivel: '49000', compra: { n: 1, usd: '2000000' }, venta: { n: 0, usd: '0' } }], ...mas });
const fila = (k) => ({ hora: H(k), venues: [{ venue: 'okx_spot', compra: { n: 1, usd: '40000' }, venta: { n: 0, usd: '0' } }] });
const spot = (m, mas = {}) => ({ desde: H(0), hasta: H(24), as_of: H(24), venues: ['okx_spot'], umbrales: [], estado: {}, horas_sin_dato: [],
  horas_a_medias: m, filas: [fila(22), fila(21)], ...mas });
const filas = (html) => html.split('<tr>').slice(2).map(limpia);

test('la zona dice que horas de su suma estan a medias, y cuanto les falta', () => {
  const x = limpia(T.vZona(zona(medias([[3, '21.67'], [1, '4.00']]))));
  assert.match(x, /^2 horas sumadas están A MEDIAS, falta parte de su volumen \(12-24 00:00 CDMX, el 4\.00 %; 12-24 02:00 CDMX, el 21\.67 %\): las cifras son solo de lo que hay\./);
  assert.match(limpia(T.vZona(zona(medias([[3, '21.67']])))), /^1 hora sumada está A MEDIAS/);
  assert.match(limpia(T.vZona(zona(medias([0, 1, 2, 3, 4, 5, 6].map((k) => [k, '1.00']))))), /^7 horas .*el 1\.00 %…\)/);
});

test('la zona sin ninguna orden no pasa por buena si alguna hora esta a medias', () => {
  const x = limpia(T.vZona(zona(medias([[3, '21.67']]), { niveles: [] })));
  assert.match(x, /^Sin órdenes grandes en lo que hay de las 24 horas sumadas\. 1 hora sumada está A MEDIAS/);
  const y = limpia(T.vZona(zona(medias([[3, '21.67']]), { niveles: [], horas_sin_dato: [{ hora: H(5), motivo: 'perdida' }] })));
  assert.match(y, /lo que hay de las 23 horas sumadas\. .*A MEDIAS.* FALTA DATO en 1 de 24 horas/);
});

test('en spot lo dice la fila de esa hora, junto a su total, y ninguna otra', () => {
  const [a, b] = filas(T.vSpot(spot(medias([[22, '21.67']]))));
  assert.match(a, /^12-24 21:00 .* 40\.0K \(neto \+40\.0K\) A MEDIAS: falta el 21\.67 % de su volumen/);
  assert.doesNotMatch(b, /A MEDIAS/);
});

test('sin_medir se dice una vez, en la nota y sin alarma', () => {
  for (const [id, d, v] of [['zona', zona(medias([], 23)), T.vZona], ['spot', spot(medias([], 23)), T.vSpot]]) {
    const todo = v(d) + T.nota(id, d);
    assert.strictEqual(todo.match(/no se ha medido/g).length, 1);
    assert.match(limpia(todo), /De 23 horas sumadas no se ha medido si está completa\./);
    assert.doesNotMatch(todo, /warn|A MEDIAS/);
  }
  assert.match(T.nota('zona', zona(medias([], 1))), /De 1 hora sumada no se ha medido/);
});

test('borde: lo que falta es menos de lo que cabe en dos decimales, o no trae cifra', () => {
  assert.match(filas(T.vSpot(spot(medias([[22, '0.00']]))))[0], /A MEDIAS: falta menos del 0\.01 % de su volumen/);
  assert.match(filas(T.vSpot(spot(medias([[22, '0.01']]))))[0], /A MEDIAS: falta el 0\.01 % de su volumen/);
  assert.match(filas(T.vSpot(spot(medias([[22, null]]))))[0], /A MEDIAS: falta una parte de su volumen/);
  assert.match(filas(T.vSpot(spot(medias([[22, '100.00']]))))[0], /A MEDIAS: falta el 100\.00 %/);
});

test('repetida cuenta una vez, y la que ademas no esta sumada es FALTA DATO y no a medias', () => {
  assert.match(limpia(T.vZona(zona(medias([[3, '5.00'], [3, '5.00']])))), /^1 hora sumada/);
  const d = { horas_sin_dato: [{ hora: H(3), motivo: 'perdida' }] };
  assert.doesNotMatch(T.vZona(zona(medias([[3, '5.00']]), d)), /A MEDIAS/);
});

test('con todo entero y medido, o sin la clave (un release de antes), sale lo mismo', () => {
  const sin = (d) => { const { horas_a_medias, ...x } = d; return x; };
  for (const d of [zona(medias([])), zona(medias([]), { niveles: [] })]) {
    assert.strictEqual(T.vZona(d), T.vZona(sin(d)));
    assert.strictEqual(T.nota('zona', d), T.nota('zona', sin(d)));
    assert.doesNotMatch(T.vZona(d) + T.nota('zona', d), /MEDIAS|no se ha medido/);
  }
  assert.strictEqual(T.vSpot(spot(medias([]))), T.vSpot(sin(spot(medias([])))));
});
