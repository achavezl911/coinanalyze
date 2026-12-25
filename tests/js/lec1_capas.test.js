'use strict';
// LEC-1 · PAG1-N15: en /flujo la capa que falla se vuelve a pedir a los 30 s, a los 60 s y despues cada 5 min, sin esperar a la vela
// siguiente; y las marcas de operaciones grandes se piden desde la primera vela pintada. Con las tres hojas de verdad en un contexto vm.
const test = require('node:test');
const assert = require('node:assert');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

const FLUJO = path.join(__dirname, '..', '..', 'static', 'flujo');
const VELA = Date.parse('2026-11-23T10:00:00Z');
const RUTA = { sesiones: '/api/orderflow/sesiones', vwap: '/api/orderflow/vwap', perfil: '/api/orderflow/perfil', tpo: '/api/orderflow/tpo' };
const espera = async () => { for (let i = 0; i < 20; i++) await new Promise((r) => setImmediate(r)); };

/* La pagina con el reloj y `pedir` de mentira. `responde(ruta)` dice si va bien; `tic(s)` corre los setInterval de un segundo. */
function pagina(hash, responde) {
  const sb = { console, setImmediate, document: { hidden: false, getElementById: () => ({ classList: { toggle() {}, add() {}, remove() {} }, style: {}, dataset: {} }) }, T: 1e6, PEDIDAS: [], RELOJES: [] };
  sb.window = sb;
  sb.location = { hash };
  sb.performance = { now: () => sb.T };
  sb.requestAnimationFrame = (f) => f();
  sb.setInterval = (f, ms) => sb.RELOJES.push([f, ms]);
  sb.clearInterval = () => {};
  sb.RESPONDE = responde;
  vm.createContext(sb);
  ['flujo-calculo.js', 'flujo-indicadores.js', 'flujo-app.js'].forEach((f) =>
    vm.runInContext(fs.readFileSync(path.join(FLUJO, f), 'utf8'), sb, { filename: f }));
  vm.runInContext(`
    pedir = async (ruta, q) => { PEDIDAS.push({ ruta, q, t: T }); return RESPONDE(ruta, q)
      ? { ok: true, http: 200, ruta, ms: 1, datos: { as_of: '2026-11-23T10:00:00Z', velas: [], sesiones: [] } }
      : { ok: false, http: 503, ruta, ms: 1, error: 'x' }; };
    pedirFirme = pedir;
    pintaEstado = () => {}; apuntar = () => {}; escribeHash = () => ''; pintaSelectores = () => {}; paraCinta = midePaneles = () => {};
    cargaVistaCinta = () => {}; modeloSesiones = modeloVwap = modeloPerfil = modeloTPO = modeloCompuesto = (d) => d;
    rangoVisible = () => ({ desde: 'a', hasta: 'b' });
    LIENZO = { actualiza() {}, pide() {}, pon() {}, vivo() {} }; LIENZO_TPO = { pon() {} };
    MODELO = { velas: [{ ts: '2026-11-23T10:00:00Z' }], paso: '1' };
  `, sb);
  sb.corre = (js) => vm.runInContext(js, sb);
  sb.tic = async (s) => {
    for (let i = 0; i < s; i++) {
      sb.T += 1000;
      if (sb.corre("typeof repasaFallos === 'function'")) sb.corre('repasaFallos()');  // en la base no hay quien vuelva a pedir
      await espera();
    }
  };
  sb.cuando = (ruta) => sb.PEDIDAS.filter((p) => p.ruta === ruta).map((p) => (p.t - 1e6) / 1000);
  return sb;
}

for (const [hash, ruta, nombre] of [['perfil', 'sesiones', 'perfil'], ['vwap', 'vwap', 'VWAP'], ['dinamico', 'perfil', 'dinamico']]) {
  test(`${nombre}: 30 s, 60 s y despues cada 5 min, aunque no nazca otra vela`, async () => {
    const sb = pagina('#BTC/1d/perp', () => false);
    sb.corre(`VISTA.capas = ['${hash}']`);
    sb.corre('cargaCapas()');
    await espera();
    await sb.tic(1000);
    assert.deepStrictEqual(sb.cuando(RUTA[ruta]), [0, 30, 90, 390, 690, 990]);
  });
}

test('en cuanto llega se deja de pedir, y el aviso del fallo se va', async () => {
  let bien = false;
  const sb = pagina('#BTC/1d/perp', () => bien);
  sb.corre("VISTA.capas = ['vwap']; cargaCapas()");
  await espera();
  assert.strictEqual(sb.corre('CAPAS_FALLOS.length'), 1);
  await sb.tic(29);
  assert.deepStrictEqual(sb.cuando(RUTA.vwap), [0]); // el borde: a los 29 s aun no
  bien = true;
  await sb.tic(1000);
  assert.deepStrictEqual(sb.cuando(RUTA.vwap), [0, 30]);
  assert.strictEqual(sb.corre('CAPAS_FALLOS.length'), 0);
  assert.ok(sb.corre('MODELO.capas.vwap'));
});

test('un fallo despues de haber ido bien vuelve a empezar en 30 s', async () => {
  let n = 0;
  const sb = pagina('#BTC/1d/perp', () => ++n === 3);
  sb.corre("VISTA.capas = ['vwap']; cargaCapas()");
  await espera();
  await sb.tic(95); // 0 falla, 30 falla, 90 bien
  sb.corre("cargaCapas(['vwap'])"); // nace una vela, y falla
  await espera();
  await sb.tic(40);
  assert.deepStrictEqual(sb.cuando(RUTA.vwap), [0, 30, 90, 95, 125]);
});

test('solo se pide la que fallo, y la que ya no se quiere no', async () => {
  const sb = pagina('#BTC/1d/perp', (r) => r !== RUTA.vwap);
  sb.corre("VISTA.capas = ['vwap', 'perfil']; cargaCapas()");
  await espera();
  await sb.tic(31);
  assert.deepStrictEqual([sb.cuando(RUTA.vwap), sb.cuando(RUTA.sesiones)], [[0, 30], [0]]);
  sb.corre("VISTA.capas = ['perfil']");
  await sb.tic(600);
  assert.deepStrictEqual([sb.cuando(RUTA.vwap), sb.cuando(RUTA.sesiones)], [[0, 30], [0]]);
});

test('con la pestana escondida no se pide; al volver, una vez', async () => {
  const sb = pagina('#BTC/1d/perp', () => false);
  sb.corre("VISTA.capas = ['vwap']; cargaCapas()");
  await espera();
  sb.document.hidden = true;
  await sb.tic(500);
  sb.document.hidden = false;
  await sb.tic(5);
  assert.deepStrictEqual(sb.cuando(RUTA.vwap), [0, 501]);
});

test('la que esta en camino no se pide dos veces', async () => {
  const sb = pagina('#BTC/1d/perp', () => false);
  sb.corre("VISTA.capas = ['vwap']; cargaCapas()");
  await espera();
  sb.corre('var SUELTA; const deAntes = pedir; pedirFirme = (r, q) => new Promise((si) => { PEDIDAS.push({ ruta: r, q, t: T });'
    + " SUELTA = () => si({ ok: false, http: 503, ruta: r, ms: 1, error: 'x' }); })");
  await sb.tic(400);
  assert.deepStrictEqual(sb.cuando(RUTA.vwap), [0, 30]);
  sb.corre('SUELTA()'); // contesta a los 400 s, mal: la siguiente, 60 s despues de contestar
  await espera();
  await sb.tic(61);
  assert.deepStrictEqual(sb.cuando(RUTA.vwap), [0, 30, 460]);
});

test('la que ya pidio la vela nueva no se pide otra vez mientras no conteste', async () => {
  const sb = pagina('#BTC/1d/perp', () => false);
  sb.corre("VISTA.capas = ['vwap']; cargaCapas()");
  await espera();
  await sb.tic(29);
  sb.corre('contesta = null; pedirFirme = (ruta, q) => { PEDIDAS.push({ ruta, q, t: T }); return new Promise((r) => { contesta = r; }); }');
  sb.corre("cargaCapas(['vwap'])"); // nace una vela un segundo antes del reintento, y la ruta tarda
  await espera();
  await sb.tic(20);
  assert.deepStrictEqual(sb.cuando(RUTA.vwap), [0, 29]);
  sb.corre("contesta({ ok: false, http: 503, ruta: 'x', ms: 1, error: 'x' })");
  await espera();
  await sb.tic(61);
  assert.deepStrictEqual(sb.cuando(RUTA.vwap), [0, 29, 109]); // y desde que contesta, los 60 s del segundo fallo
});

test('el TPO que fallo al entrar se pide otra vez y arranca su latido', async () => {
  let bien = false;
  const sb = pagina('#BTC/1d/perp', () => bien);
  sb.corre("VISTA.modo = 'tpo'; cargaTPO()");
  await espera();
  await sb.tic(35);
  assert.deepStrictEqual(sb.cuando(RUTA.tpo), [0, 30]);
  assert.strictEqual(sb.RELOJES.length, 0);
  bien = true;
  await sb.tic(60);
  assert.deepStrictEqual(sb.cuando(RUTA.tpo), [0, 30, 90]);
  assert.ok(sb.corre('MODELO_TPO !== null && FALLO_TPO === null'));
  assert.deepStrictEqual(sb.RELOJES.map(([, ms]) => ms), [30000]);
});

test('a las 26 h de abierta las grandes se piden desde la primera vela pintada; los indicadores, sin pasar de su tope', async () => {
  const sb = pagina('#BTC/1m/perp', () => true);
  sb.VELAS = Array.from({ length: 1560 }, (_, i) => ({ ts: new Date(VELA + i * 60000).toISOString().replace('.000Z', 'Z') }));
  sb.corre("MODELO.velas = VELAS; VISTA.ind = ['grandes', 'oi']; cargaVistaIndicadores(CARGA)");
  await espera();
  const de = (r) => sb.PEDIDAS.find((p) => p.ruta.endsWith(r)).q;
  assert.strictEqual(Date.parse(de('/indicadores').desde), VELA + 60 * 60000);
  assert.strictEqual(Date.parse(de('/grandes').desde), VELA);
  assert.strictEqual(de('/grandes').hasta, de('/indicadores').hasta);
});
