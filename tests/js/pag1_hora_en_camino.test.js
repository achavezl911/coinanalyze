'use strict';
// PAG-1 (auditoria): la hora que acaba de cerrar se suma a los ~11 min; hasta entonces no es FALTA DATO. Las respuestas, con la
// forma de produccion (2026-12-25 05:05Z: la hora de las 04:00Z, «sin marca»).
const test = require('node:test');
const assert = require('node:assert');
const { lee } = require('./pag1-ayuda.js');

const SRC = lee('terminal/terminal-og.js');
const T = new Function(SRC.slice(SRC.indexOf('const ACTIVOS'), SRC.indexOf('function pintar()')) + 'return { vZona, vSpot, nota };')();
const limpia = (x) => x.replace(/<[^>]*>/g, ' ').replace(/ +/g, ' ').trim();
const H = (n) => new Date(Date.parse('2026-12-24T05:00:00Z') + n * 3600e3).toISOString();
const zona = (asOf, sin, niveles) => ({ desde: H(0), hasta: H(24), dato_desde: H(-300), as_of: asOf, paso: '500', umbrales: [], estado: {},
  horas_sin_dato: sin, niveles: niveles || [{ nivel: '49000', compra: { n: 1, usd: '2000000' }, venta: { n: 0, usd: '0' } }] });
const spot = (asOf, sin) => ({ desde: H(0), hasta: H(24), as_of: asOf, venues: ['okx_spot'], umbrales: [], estado: {}, horas_sin_dato: sin,
  filas: [{ hora: H(22), venues: [{ venue: 'okx_spot', compra: { n: 1, usd: '40000' }, venta: { n: 0, usd: '0' } }] }] });
const ULTIMA = [{ hora: H(23), motivo: 'sin marca' }];

test('a los 5 min de cerrar la hora, ni la zona, ni spot, ni la nota dicen FALTA DATO, y dicen que aun no esta sumada', () => {
  const as = '2026-12-25T05:05:20Z';
  const z = zona(as, ULTIMA);
  assert.doesNotMatch(limpia(T.vZona(z)), /FALTA DATO/);
  assert.match(limpia(T.nota('zona', z)), /La hora de 12-24 22:00 CDMX acaba de cerrar y aún no está sumada/);
  assert.doesNotMatch(limpia(T.nota('zona', z)), /FALTA DATO en/);
  assert.match(limpia(T.vSpot(spot(as, ULTIMA))), /22:00 — aún sin sumar/);
  assert.match(limpia(T.vZona(zona(as, ULTIMA, []))), /^Sin órdenes grandes en las 23 horas sumadas\. La hora de 12-24 22:00/);
});

test('pasados 20 min sin marca, si la hora es vieja o si esta perdida, si es FALTA DATO', () => {
  for (const [as, sin] of [['2026-12-25T05:20:00Z', ULTIMA], ['2026-12-25T05:05:20Z', [{ hora: H(22), motivo: 'sin marca' }]],
    ['2026-12-25T05:05:20Z', [{ hora: H(23), motivo: 'perdida' }]], [undefined, ULTIMA]]) {
    assert.match(limpia(T.vZona(zona(as, sin))), /FALTA DATO en 1 de 24 horas .*: las cifras son de las otras 23\./);
    assert.match(limpia(T.vSpot(spot(as, sin))), /— FALTA DATO/);
  }
});

test('las dos a la vez: la cuenta de las que quedan descuenta las dos', () => {
  const z = zona('2026-12-25T05:05:20Z', [{ hora: H(3), motivo: 'perdida' }].concat(ULTIMA));
  assert.match(limpia(T.vZona(z)), /FALTA DATO en 1 de 24 horas \(12-24 02:00 CDMX\): las cifras son de las otras 22\./);
});
