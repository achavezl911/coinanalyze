'use strict';
// PAG-1 · 01. /libro: una peticion de liquidaciones que falla deja su minuto sin dato; la siguiente que contesta BORRA esa marca y no
// vuelve a pedir el minuto. La ficha pasa de «SIN DATO» a «ninguna» con una liquidacion de 250 k USD guardada en la base.
const test = require('node:test');
const assert = require('node:assert');
const { lee, monta } = require('./pag1-ayuda.js');
const Q = require('../../static/flujo/flujo-liq.js');
const F = require('../../static/flujo/flujo-calculo.js');

const APP = lee('libro/libro-app.js');
const T = (h) => Date.parse('2026-12-25T' + h + 'Z');
// lo que hay en liquidations_realtime, con la forma de sueltas.eventos
const BASE = [{ ts: '2026-12-25T10:01:30.000Z', exchange: 'binance', lado: 'long', precio: '99000', usd: '250000', ejecucion: '99400',
                ejecucion_fuente: 'ap' }];

function pagina(falla) {
  const pedidos = [];
  const vacias = () => ({ desde_dato: '2026-12-25T00:00:00.000Z', truncada: false, retencion_h: 48, huecos: [], cascada: { n: 5, s: 60 }, eventos: [] });
  const env = Object.assign({ window: { LIBRO_HITOS: { recibidos: { huella: 0 } } }, CARGA: 1, RUTA_HUELLA: '/api/orderflow/footprint',
    RUTA_LIQ: '/api/orderflow/indicadores', EL_MAPA: { actualiza() {} }, apuntar() {}, isoZ: F.isoZ }, Q);
  env.pedir = async (ruta, p) => {
    if (ruta !== env.RUTA_LIQ) return { ok: true, datos: { velas: [] } };
    pedidos.push([p.desde.slice(11, 16), p.hasta.slice(11, 16)]);
    if (falla(pedidos.length)) return { ok: false, http: 502 };
    const s = vacias();
    // el servidor solo sabe lo que ya paso: la hora de la lectura es el borde + 3 s, y el borde es hasta - 60 s
    s.eventos = BASE.filter((e) => Date.parse(e.ts) >= Date.parse(p.desde) && Date.parse(e.ts) < Date.parse(p.hasta) - 57000);
    return { ok: true, datos: { sueltas: s } };
  };
  monta(APP, ['modeloLiq', 'lateLiq', 'lateHuella'], env);
  env.MODELO = { activo: 'BTC', venues: ['binance_usdm'], paso: '10', huellaUltimo: T('10:01:00'), columnas: [], huella: null,
    liq: env.modeloLiq(vacias(), { desde: '2026-12-25T09:00:00.000Z', hasta: '2026-12-25T10:02:00.000Z' }) };
  env.ficha = () => Q.fichaLiq(env.MODELO.liq.eventos, env.MODELO.liq.sinDato, T('10:01:00'), T('10:02:00'), undefined, undefined, env.MODELO.liq.sinPrecio);
  env.pedidos = pedidos;
  return env;
}

test('control: con todas las respuestas, la ficha del minuto 10:01 trae la liquidacion de 250 k', async () => {
  const p = pagina(() => false);
  await p.lateHuella(1, T('10:02:00'));
  await p.lateHuella(1, T('10:03:00'));
  assert.match(p.ficha().join(' | '), /largo liquidado.*250\.0 k USD/);
});

test('control: justo despues del fallo, la ficha dice SIN DATO', async () => {
  const p = pagina((n) => n === 1);
  await p.lateHuella(1, T('10:02:00'));
  assert.match(p.ficha().join(' | '), /SIN DATO: la ruta no trajo/);
});

test('FALLO: un minuto despues del fallo la ficha no puede decir «ninguna»: o la trae, o sigue sin dato', async () => {
  const p = pagina((n) => n === 1);
  await p.lateHuella(1, T('10:02:00')); // 502 en las liquidaciones; el footprint contesta y la ventana avanza
  await p.lateHuella(1, T('10:03:00'));
  await p.lateHuella(1, T('10:04:00'));
  // lo pedido hoy: [10:01, 10:03) falla, [10:02, 10:04), [10:03, 10:05): el minuto 10:01 no se vuelve a pedir
  assert.doesNotMatch(p.ficha().join(' | '), /ninguna/);
});
