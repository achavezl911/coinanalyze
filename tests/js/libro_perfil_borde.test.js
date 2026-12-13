'use strict';
// /libro pedía el perfil de la sesión con `hasta` = ahora() con segundos y el API lo rechazaba (422 «hasta tiene que caer
// en un borde de vela (1 min, UTC)»): la escalera decía «solo la cinta: sin perfil». lateSesion se saca del texto de la
// página (libro-app.js no es un módulo), como en libro_hueco_vivo.test.js, y corre contra un `pedir` que valida como el API.
const test = require('node:test');
const assert = require('node:assert');
const fs = require('fs');
const path = require('path');

Object.assign(global, require('../../static/flujo/flujo-calculo.js'));
const APP = fs.readFileSync(path.join(__dirname, '../../static/libro/libro-app.js'), 'utf8');

function funcion(src, nombre) { // `function nombre(...) {...}` hasta su llave de cierre (salta comentarios y cadenas)
  const m = new RegExp('^(async )?function ' + nombre + '\\(', 'm').exec(src);
  let hondo = 0;
  for (let i = src.indexOf('{', src.indexOf(')', m.index)); i < src.length; i++) {
    const ch = src[i];
    if (ch === '/' && src[i + 1] === '/') { i = src.indexOf('\n', i); continue; }
    if (ch === "'" || ch === '"' || ch === '`') { for (i++; src[i] !== ch; i++) if (src[i] === '\\') i++; continue; }
    if (ch === '{') hondo++;
    if (ch === '}' && --hondo === 0) return src.slice(m.index, i + 1);
  }
  throw new Error('sin cierre: ' + nombre);
}
const entorno = (o) => new Proxy(o, { has: () => true, get: (t, k) => (k in t ? t[k] : globalThis[k]) });
const evalua = (src, env) => new Function('__e', 'with (__e) { return (' + src + '); }')(entorno(env));

for (const [ahora, hasta] of [
  ['2026-12-13T18:09:44.174Z', '2026-12-13T18:09:00Z'],
  ['2026-12-13T18:09:00.000Z', '2026-12-13T18:09:00Z'],
  ['2026-12-13T23:59:59.999Z', '2026-12-13T23:59:00Z'],
]) {
  test('lateSesion a las ' + ahora + ' pide el perfil hasta ' + hasta + ' (borde de minuto UTC) y lo recibe', async () => {
    const pedidas = [];
    const e = { CINTA: { pidiendoPerfil: false, perfil: null, perfilFallo: null }, CARGA: 1, isoZ,
      document: { hidden: false }, VISTA: { hasta: null, activo: 'BTC', paso: '10' }, RUTA_PERFIL: '/api/orderflow/perfil',
      window: { LIBRO_HITOS: { congelado: false, recibidos: { perfil: 0 } } }, ahora: () => Date.parse(ahora),
      venuesVista: () => ['binance_usdm', 'bybit_linear'], pideEscalera() {},
      pedir: async (ruta, q) => {
        pedidas.push({ ruta, ...q });
        return /T\d\d:\d\d:00Z$/.test(q.hasta) ? { ok: true, http: 200, datos: { niveles: [{ nivel: '47900' }] } }
          : { ok: false, http: 422, motivo: 'hasta tiene que caer en un borde de vela (1 min, UTC)' };
      } };
    await evalua(funcion(APP, 'lateSesion'), e)(1);
    assert.deepStrictEqual(pedidas, [{ ruta: '/api/orderflow/perfil', symbol: 'BTC', desde: '2026-12-13T00:00:00Z', hasta,
      paso: '10', venues: 'binance_usdm,bybit_linear', unidad: 'base' }]);
    assert.strictEqual(e.CINTA.perfilFallo, null);
    assert.deepStrictEqual(e.CINTA.perfil, { dia: '2026-12-13', niveles: [{ nivel: '47900' }] });
  });
}
