'use strict';
// CAB-1 (OJO9 N2) · /terminal dice las horas que faltan: en la zona, en la tabla de spot y en las cuentas. Las de `horas_sin_dato` ya las
// decia desde PAG-1 (tests/js/pag1_vivo.test.js, pag1_hora_en_camino.test.js); las de `falta_dato`, no, y con 343 horas por moneda marcadas
// como perdidas tienen que verse como lo que son.
const test = require('node:test');
const assert = require('node:assert');
const { lee } = require('./pag1-ayuda.js');

const SRC = lee('terminal/terminal-og.js');
const T = new Function(SRC.slice(SRC.indexOf('const ACTIVOS'), SRC.indexOf('function pintar()')) + 'return { vZona, vSpot, nota };')();
const limpia = (x) => x.replace(/<[^>]*>/g, ' ').replace(/ +/g, ' ').trim();
const H = (n) => new Date(Date.parse('2026-12-24T05:00:00Z') + n * 3600e3).toISOString();
const NIVEL = [{ nivel: '49000', compra: { n: 1, usd: '2000000' }, venta: { n: 0, usd: '0' } }];
const zona = (x) => Object.assign({ desde: H(0), hasta: H(24), dato_desde: H(-300), as_of: H(30), paso: '500', umbrales: [], estado: {}, horas_sin_dato: [],
  falta_dato: [], niveles: NIVEL }, x);
const perdidas = (n, desde = 0) => Array.from({ length: n }, (_, k) => ({ hora: H(desde + k), motivo: 'perdida' }));
const antes = (n) => ({ dato_desde: H(n), falta_dato: [{ desde: H(0), hasta: H(n), estado: 'FALTA DATO', por_que: 'antes de la primera hora' }] });

test('la zona cuenta como faltantes las horas de antes del primer dato, y no como sumadas', () => {
  const z = zona(antes(10));
  assert.match(limpia(T.vZona(z)), /^FALTA DATO en 10 de 24 horas \(.*… CDMX\) ?: las cifras son de las otras 14\./);
  assert.match(limpia(T.nota('zona', z)), /FALTA DATO en 10 de 24 horas/);
});

test('las de antes y las perdidas se suman, y sin una sola hora no hay «sin ordenes»', () => {
  assert.match(limpia(T.vZona(zona(Object.assign(antes(4), { horas_sin_dato: perdidas(6, 4) })))), /FALTA DATO en 10 de 24 horas .*las otras 14\./);
  assert.equal(limpia(T.vZona(zona(Object.assign(antes(24), { niveles: [] })))), 'FALTA DATO: ninguna de las 24 horas está sumada');
  assert.match(limpia(T.vZona(zona(Object.assign(antes(3), { niveles: [] })))), /^Sin órdenes grandes en las 21 horas con dato\. FALTA DATO en 3 de 24/);
});

test('una hora empezada cuenta, y con 343 horas perdidas se dicen las 343', () => {
  assert.match(limpia(T.vZona(zona({ falta_dato: [{ desde: H(0), hasta: H(2.5) }] }))), /FALTA DATO en 3 de 24/);
  const z = zona({ desde: H(-376), horas_sin_dato: perdidas(343, -376) });
  assert.match(limpia(T.vZona(z)), /FALTA DATO en 343 de 400 horas .*las otras 57\./);
  const s = { desde: H(0), hasta: H(24), as_of: H(30), venues: ['okx_spot'], umbrales: [], estado: {}, horas_sin_dato: perdidas(23), filas: [{ hora: H(23), venues: [] }] };
  assert.equal((limpia(T.vSpot(s)).match(/FALTA DATO/g) || []).length, 23);
  assert.match(limpia(T.nota('spot', s)), /FALTA DATO en 23 de 24 horas/);
});

test('control: con todo sumado no se dice nada', () => {
  assert.doesNotMatch(limpia(T.vZona(zona({}))), /FALTA DATO/);
  assert.doesNotMatch(limpia(T.nota('zona', zona({ falta_dato: undefined }))), /FALTA DATO en/);
});
