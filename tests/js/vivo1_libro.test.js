'use strict';
// VIVO1 · /libro dice lo que sabe del websocket: que no abrio, que sigue por sondeo y las tres causas posibles (el navegador da
// 1006 por las tres), sin afirmar ninguna. Las funciones se sacan del texto de la pagina y corren contra un WebSocket, un
// reloj y una red falsos.
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');

const APP = fs.readFileSync(path.join(__dirname, '../../static/libro/libro-app.js'), 'utf8');
const funcion = nombre => new RegExp('^(?:async )?function ' + nombre + '\\([\\s\\S]*?^}', 'm').exec(APP)[0];
const TROZO = ['abreVivo', 'pierdeVivo', 'sondea', 'arrancaSondeo', 'paraSondeo', 'textoCanal'].map(funcion).join('\n');
const constante = n => Number(new RegExp('^const ' + n + ' = (\\d+);', 'm').exec(APP)[1]);
const CAUSAS = 'puede ser el límite de cuatro páginas a la vez, la contraseña o la red';

function pagina() {
  const P = { sockets: [], turnos: [], responde: async () => ({ ok: true, datos: { as_of: '2026-12-23T12:00:00Z', libros: [] } }) };
  const VIVO = { canal: 'ninguno', ws: null, motivoWs: null, sondeo: null, pidiendo: false, reintento: null, libros: {}, fallo: null, tic: 1 };
  class WebSocket { constructor(url) { this.url = url; P.sockets.push(this); } }
  const f = new Function('VIVO', 'WebSocket', 'window', 'document', 'setTimeout', 'setInterval', 'clearInterval', 'pedir', 'apuntar',
    'parametrosVivo', 'recibe', 'pintaEstado', 'RUTA_VIVO', 'RUTA_ULTIMO', 'SONDEO_S', 'REINTENTO_WS_S',
    'let DESFASE = 0; const CARGA = 1;\n' + TROZO + '\nreturn { abreVivo, sondea, arrancaSondeo, textoCanal };');
  const F = f(VIVO, WebSocket, { location: { href: 'https://x/libro' }, LIBRO_HITOS: { recibidos: { sondeo: 0, websocket: 0 } } },
    { hidden: false }, (fn, ms) => P.turnos.push({ fn, ms }), () => 7, () => {}, () => P.responde(), () => {}, () => ({}), () => {}, () => {},
    '/api/libro/vivo', '/api/libro/ultimo', constante('SONDEO_S'), constante('REINTENTO_WS_S'));
  return Object.assign(P, F, { VIVO });
}
const vuelta = () => new Promise(r => setImmediate(r));

test('el websocket no abre: dice que sigue por sondeo, cada cuanto y las tres causas posibles', async () => {
  const p = pagina();
  p.abreVivo();
  p.arrancaSondeo();
  p.sockets[0].onclose({ code: 1006 });
  await vuelta();
  assert.equal(p.textoCanal(), 'vivo por SONDEO cada 1 s de /api/libro/ultimo (el websocket no abre (código 1006): ' + CAUSAS
    + '; se reintenta cada 30 s) · todavía sin ningún libro');
  assert.doesNotMatch(p.textoCanal(), /no lo deja pasar/);
  assert.deepEqual(p.turnos.map(x => x.ms), [30000]);
});

test('con el websocket sin abrir y el sondeo fallando, el motivo no se queda detras de «conectando»', async () => {
  const p = pagina();
  p.responde = async () => ({ ok: false, http: 502 });
  p.abreVivo();
  p.arrancaSondeo();
  p.sockets[0].onclose({ code: 1006 });
  await vuelta();
  assert.ok(p.textoCanal().includes(CAUSAS), p.textoCanal());
  assert.equal(p.VIVO.fallo.http, 502);
});

test('se cierra y el sondeo falla: ya no dice WEBSOCKET; el reintento que no abre no dice que se cerro', async () => {
  const p = pagina();
  p.abreVivo();
  p.sockets[0].onopen();
  assert.match(p.textoCanal(), /^vivo por WEBSOCKET/);
  p.responde = async () => ({ ok: false, http: 502 });
  p.sockets[0].onclose({ code: 1012 });
  await vuelta();
  assert.match(p.textoCanal(), /^vivo por SONDEO .*el websocket se cerró \(código 1012\); se reintenta/);
  p.turnos.shift().fn();
  p.sockets[1].onclose({ code: 1006 });
  assert.ok(p.textoCanal().includes('no abre (código 1006): ' + CAUSAS), p.textoCanal());
});

test('cuando el websocket vuelve, el fallo del sondeo no se queda pintado', async () => {
  const p = pagina();
  p.responde = async () => ({ ok: false, http: 502 });
  p.abreVivo();
  p.arrancaSondeo();
  await vuelta();
  assert.equal(p.VIVO.fallo.http, 502);
  p.sockets[0].onopen();
  assert.equal(p.VIVO.fallo, null);
  assert.match(p.textoCanal(), /^vivo por WEBSOCKET/);
});
