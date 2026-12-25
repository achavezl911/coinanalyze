'use strict';
// LOS INDICADORES (campana 146, OF-5a) · lo que la pagina calcula para los paneles y la cinta: las claves nuevas del
// hash, el CVD EXACTO (y que tras un hueco vuelve a 0), el cambio de una serie de nivel, y el precio que escribe la
// cinta. Se llaman las funciones de verdad (static/flujo/flujo-calculo.js, flujo-indicadores.js, flujo-cinta.js).

const test = require('node:test');
const assert = require('node:assert');
const F = require('../../static/flujo/flujo-calculo.js');

Object.assign(globalThis, F); // flujo-indicadores.js usa decimales() y entero() de flujo-calculo.js, como en la pagina
const I = require('../../static/flujo/flujo-indicadores.js');
const C = require('../../static/flujo/flujo-cinta.js');

test('el hash de los indicadores: sin la clave, lo de por omision; ninguno; el orden es el de la pantalla', () => {
  const e = F.leeHash('#BTC/1m/perp');
  assert.deepStrictEqual([e.ind, e.cinta], [['delta', 'cvd', 'grandes', 'cinta'], null]);
  assert.strictEqual(F.escribeHash(e), '#BTC/1m/perp');
  const t = F.leeHash('#ETH/15m/perp/hasta=2026-10-18T13:00:00Z/ind=liq,oi,delta,nada/cinta=50000');
  assert.deepStrictEqual([t.ind, t.cinta], [['delta', 'oi', 'liq'], '50000']);
  assert.strictEqual(F.escribeHash(t), '#ETH/15m/perp/hasta=2026-10-18T13:00:00Z/ind=delta,oi,liq/cinta=50000');
  assert.deepStrictEqual(F.leeHash('#BTC/1m/perp/ind=ninguno').ind, []);
  assert.strictEqual(F.escribeHash(F.leeHash('#BTC/1m/perp/ind=ninguno')), '#BTC/1m/perp/ind=ninguno');
  // lo que no se entiende cae al defecto: una lista sin nada conocido, un filtro que no es un numero positivo
  const malo = F.leeHash('#BTC/1m/perp/ind=nada,otra/cinta=-5');
  assert.deepStrictEqual([malo.ind, malo.cinta], [F.INDICADORES_DEFECTO, null]);
  // las vistas de K109 (sin la clave) siguen siendo las mismas
  ['#BTC/1m/perp/5/hasta=2026-10-17T11:30:00Z/ver=20', '#BTC/5m/perp/hasta=2026-10-17T11:30:00Z/ver=60/capas=perfil,vwap']
    .forEach((h) => assert.strictEqual(F.escribeHash(F.leeHash(h)), h));
});

test('el CVD es exacto, empieza en la primera vela y tras un hueco vuelve a 0 (no se suma lo que no se escucho)', () => {
  const velas = [
    { ts: 'a', delta: '0.1', estado: 'completa' }, { ts: 'b', delta: '0.2', estado: 'incompleta' },
    { ts: 'c', delta: '0', estado: 'hueco' }, { ts: 'd', delta: '-1.25', estado: 'completa' },
    { ts: 'e', delta: '3', estado: 'abierta' }];
  assert.deepStrictEqual(I.cvdDe(velas), [
    { ts: 'a', valor: '0.1', origen: 'a' }, { ts: 'b', valor: '0.3', origen: 'a' }, // en float, 0.30000000000000004
    { ts: 'c', valor: null, origen: null }, { ts: 'd', valor: '-1.25', origen: 'd' }, { ts: 'e', valor: '1.75', origen: 'd' }]);
  assert.strictEqual(I.deEntero(-5n, 2), '-0.05');
  assert.strictEqual(I.deEntero(0n, 3), '0');
});

// PAN-2: el cambio va en monedas. Antes restaba los USD servidos y la barra llevaba dentro el precio.
test('el cambio del OI va en monedas y solo existe entre dos cubos completos, seguidos y con el precio de su final', () => {
  const T0 = Date.parse('2026-12-24T10:00:00Z');
  const ts = (min) => new Date(T0 + min * 60000).toISOString();
  // velas de 1 min y cubos de 5: el precio de un cubo es el cierre de la vela que acaba con el
  const cierre = { 4: '100', 9: '110', 14: '110', 19: '110', 24: '120', 29: '130' };
  const velas = Object.entries(cierre).map(([m, c]) => ({ ts: ts(Number(m)), cierre: c, estado: m === '29' ? 'abierta' : 'completa' }));
  velas.push({ ts: ts(8), cierre: '999', estado: 'completa' }); // una vela de en medio no da el precio del cubo
  const cierres = I.cierresDe(velas, 60000);
  const cubo = (min, oi, estado = 'completo') => ({ ts: ts(min), estado, valores: oi === null ? null : { oi } });
  const cubos = [cubo(0, '1000'), cubo(5, '1089'), cubo(10, null, 'hueco'), cubo(15, '1100'), cubo(20, '1320'), cubo(25, '1430')];
  // 10 monedas, 9,9 (en USD subia 89), hueco, 10, 11, y el ultimo sin cierre: su vela sigue abierta
  assert.deepStrictEqual(I.cambiosDe(cubos, cierres, 300000).map((x) => x.valor === null ? null : Number(x.valor.toFixed(9))),
    [null, -0.1, null, null, 1, null]);
  cubos[1].estado = 'en_curso'; // le faltan puntos: su ultimo nivel no es el del final del cubo
  assert.strictEqual(I.cambiosDe(cubos, cierres, 300000)[1].valor, null);
});

test('la cinta: el filtro por omision de P2 por activo, y el precio hasta donde llego la orden', () => {
  assert.deepStrictEqual(['BTC', 'ETH', 'SOL'].map((a) => C.filtroCinta({ activo: a, cinta: null })),
    ['200000', '200000', '50000']);
  assert.strictEqual(C.filtroCinta({ activo: 'BTC', cinta: '50000' }), '50000');
  assert.strictEqual(C.precioCinta({ agresor: 'compra', precio_min: '100', precio_max: '102' }), '102↑');
  assert.strictEqual(C.precioCinta({ agresor: 'venta', precio_min: '100', precio_max: '102' }), '100↓');
  assert.strictEqual(C.precioCinta({ agresor: 'venta', precio_min: '100', precio_max: '100' }), '100');
});
