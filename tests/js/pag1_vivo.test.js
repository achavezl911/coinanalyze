'use strict';
// PAG-1 · lo propio, ademas de las pruebas de la revision: barridos contra la cuenta a mano, y respuestas ausentes, tardias,
// repetidas, desordenadas y en el borde exacto. Las funciones de las paginas se sacan de su texto (pag1-ayuda.js).
const test = require('node:test');
const assert = require('node:assert');
const { lee, monta } = require('./pag1-ayuda.js');
const F = require('../../static/flujo/flujo-calculo.js');
Object.assign(global, F);
const Q = require('../../static/flujo/flujo-liq.js');
Object.assign(global, Q);
const C = require('../../static/libro/libro-calculo.js');
Object.assign(global, C);
const Mp = require('../../static/libro/libro-mapa.js');

const APP = lee('libro/libro-app.js');
const FAPP = lee('flujo/flujo-app.js');
const CINTA_SRC = lee('flujo/flujo-cinta.js');
const T = (h) => Date.parse('2026-12-24T' + h + 'Z');
function azar(semilla) {
  let s = semilla;
  return () => { s = (s * 1103515245 + 12345) % 2147483648; return s / 2147483648; };
}

/* ------------------------------------------------------------------ F1 */
function mundoLibro(r) {
  // un libro entero al paso guardado (10): cantidades en milesimas, exactas
  const kb = 9000 + Math.floor(r() * 200);
  const q = () => Math.floor(r() * 5000);
  const hondo = 60 + Math.floor(r() * 300);
  const compras = Array.from({ length: hondo }, q);
  const ventas = Array.from({ length: hondo }, q);
  const vivoC = 5 + Math.floor(r() * 50);
  const vivoV = 5 + Math.floor(r() * 50);
  const t = (n) => String(n / 1000);
  const lado = (qs, de, a, k0, sig) => (a > de ? { desde: String((k0 + sig * de) * 10), cantidades: qs.slice(de, a).map(t) } : null);
  // la honda se saca de otro instante: puede solapar con el vivo o dejar un trozo sin cubrir
  const salto = Math.floor(r() * 5) - 2;
  const foto = { venue: 'okx_swap', ts: isoZ(T('10:00:10')), compra: String(kb * 10 + 5), venta: String(kb * 10 + 10),
                 compras: lado(compras, 0, vivoC, kb, -1), ventas: lado(ventas, 0, vivoV, kb + 1, 1) };
  const honda = { venue: 'okx_swap', ts: isoZ(T('10:00:00')), compras: lado(compras, vivoC + salto, hondo, kb, -1),
                  ventas: lado(ventas, vivoV + salto, hondo, kb + 1, 1) };
  const sabe = new Map(); // k fino -> [compra, venta] conocidos
  for (let i = 0; i < vivoC; i++) sabe.set(kb - i, [compras[i], 0]);
  for (let i = 0; i < vivoV; i++) sabe.set(kb + 1 + i, [0, ventas[i]]);
  for (let i = vivoC + salto; i < hondo; i++) if (!sabe.has(kb - i)) sabe.set(kb - i, [compras[i], 0]);
  for (let i = vivoV + salto; i < hondo; i++) if (!sabe.has(kb + 1 + i)) sabe.set(kb + 1 + i, [0, ventas[i]]);
  return { foto, honda, sabe };
}

function aMano(sabe, m) { // k grueso -> [c, v] solo si se saben sus m pasos; y los que se saben a medias
  const g = new Map();
  sabe.forEach(([c, v], k) => {
    const K = Math.floor(k / m);
    const x = g.get(K) || [0, 0, 0];
    g.set(K, [x[0] + c, x[1] + v, x[2] + 1]);
  });
  const entero = new Map([...g].filter(([, x]) => x[2] === m));
  return { entero, medias: new Map([...g].filter(([, x]) => x[2] < m).map(([k, x]) => [k, x[2]])) };
}

function pintados(col) {
  const s = col.suma;
  const out = new Map();
  if (!s) return out;
  for (let k = s.lo; k <= s.hi; k++) if (s.n[k - s.lo]) out.set(k, [s.c[k - s.lo], s.v[k - s.lo], s.n[k - s.lo]]);
  return out;
}

test('F1: 300 libros al azar en cuatro pasos: cada nivel pintado es la suma a mano, y a medias no se pinta ninguno', () => {
  const r = azar(7);
  let medias = 0;
  let costura = 0;
  for (let i = 0; i < 300; i++) {
    const w = mundoLibro(r);
    for (const m of [1, 2, 5, 10]) {
      const paso = String(10 * m);
      const d = C.agrupaFotos({ paso: '10', fotos: [w.foto] }, paso);
      const [col] = C.columnasDeFotos(d, ['okx_swap'], [T('10:00:10')], T('12:00:00'));
      C.juntaHonda([col], { fotos: [w.honda] }, ['okx_swap'], paso, '10');
      if (!col.suma) continue; // el vivo no sabe ni un nivel entero a ese paso: la columna se queda DESCONOCIDA (como en la base)
      const mano = aMano(w.sabe, m);
      const ve = pintados(col);
      assert.deepStrictEqual([...ve.keys()].sort((a, b) => a - b), [...mano.entero.keys()].sort((a, b) => a - b), `libro ${i} paso ${paso}`);
      ve.forEach(([c, v, n], k) => {
        const x = mano.entero.get(k);
        assert.ok(Math.abs(c * 1000 - x[0]) < 1e-6 && Math.abs(v * 1000 - x[1]) < 1e-6 && n === 1, `libro ${i} paso ${paso} nivel ${k}`);
      });
      assert.deepStrictEqual(new Map(col.parcial.map((x) => [x[1], x[2]])).size, mano.medias.size);
      col.parcial.forEach(([, k, n]) => assert.strictEqual(n, mano.medias.get(k)));
      medias += mano.medias.size;
      costura += m > 1 && d.fotos[0].compras && ve.has(kDe(d.fotos[0].compras.desde, 10 * m) - d.fotos[0].compras.cantidades.length) ? 1 : 0;
      // el vivo (websocket) solo trae el paso de la vista: lo que pinta es entero tambien, y la costura se queda sin pintar
      const L = libroDe('okx_swap', w.foto.compra, w.foto.venta, d.fotos[0].compras, d.fotos[0].ventas, paso);
      const vivo = { ts: T('10:00:10'), estado: 'foto', origen: 'vivo', suma: C.sumaFamilia([L], 1), libros: [L] };
      if (!vivo.suma) continue;
      C.juntaHonda([vivo], { fotos: [w.honda] }, ['okx_swap'], paso, '10');
      pintados(vivo).forEach(([c, v], k) => {
        const x = mano.entero.get(k);
        assert.ok(x && Math.abs(c * 1000 - x[0]) < 1e-6 && Math.abs(v * 1000 - x[1]) < 1e-6, `vivo ${i} paso ${paso} nivel ${k}`);
      });
    }
  }
  assert.ok(medias > 500 && costura > 300, [medias, costura].join()); // el barrido pasa por lo que tiene que pasar
});

test('F1: la ficha de un nivel a medias dice PARCIAL y quien; el de fuera, DESCONOCIDO; el entero, su cifra', () => {
  const f = (venue, n) => ({ venue, ts: isoZ(T('10:00:10')), compra: '1005', venta: '1010', compras: { desde: '1000', cantidades: Array(n).fill('1') },
                             ventas: { desde: '1010', cantidades: Array(10).fill('2') } });
  const d = C.agrupaFotos({ paso: '10', fotos: [f('okx_swap', 21), f('bitget_usdt', 16)] }, '100');
  const columnas = C.columnasDeFotos(d, ['okx_swap', 'bitget_usdt'], [T('10:00:10')], T('12:00:00'));
  const m = { columnas, paso: '100', pasoFino: '10', cada: 10, unidad: 'base', N: 2 };
  const linea = (k, c) => Mp.fichaDe(m, 0, k, null).lineas.filter((x) => x[0] === c).map((x) => x[1]).join();
  assert.match(linea(8, 'compra'), /compra 10/); // solo okx lo sabe entero...
  assert.strictEqual(linea(8, 'parcial'), 'conocen solo una parte: bitget_usdt 5 de 10 pasos de 10 (no suman)');
  assert.strictEqual(linea(7, 'estado'), Mp.fichaDe(m, 0, 7, null).lineas[1][1]);
  assert.match(linea(7, 'estado'), /DESCONOCIDO/);
  columnas[0].parcial = [['okx_swap', 7, 3, 10]];
  assert.match(linea(7, 'estado'), /PARCIAL: .*okx_swap 3 de 10 pasos de 10\): no se pinta ni se suma/);
});

/* ------------------------------------------------------------------ F2 y F7 */
test('F2: el CVD de sesion en 1h, 4h y 1d es el de los minutos sumados a mano, con y sin perdidas; sin su punto, sin cifra', () => {
  const r = azar(11);
  let con = 0;
  let sin = 0;
  for (const nombre of ['eeuu', 'europa', 'dia', '13:30-20:00', '22:17-06:43', '09:30-09:30']) {
    const ses = F.leeSesion(nombre);
    if (!ses) continue;
    for (const marco of ['1h', '4h', '1d', '15m']) {
      for (let v = 0; v < 6; v++) {
        const m = F.FLUJO_MARCOS[marco];
        const n = marco === '1d' ? 6 : marco === '4h' ? 18 : 60;
        const t0 = Date.parse('2026-12-20T00:00:00Z');
        const min = Array.from({ length: n * m }, () => (r() < (v % 2 ? 0.002 : 0) ? null : Math.floor(r() * 200) - 100));
        const suma = (a, b) => min.slice((a - t0) / 60000, (b - t0) / 60000);
        const cob = (xs) => ({ minutos_esperados: xs.length, minutos_con_fila: xs.filter((x) => x !== null).length,
                               minutos_completos: xs.filter((x) => x !== null).length, completa: xs.every((x) => x !== null) });
        const velas = Array.from({ length: n }, (_, i) => {
          const xs = min.slice(i * m, i * m + m);
          const x = { ts: isoZ(t0 + i * m * 60000), delta: String(xs.reduce((a, b) => a + (b || 0), 0) / 10), niveles: [1], cobertura: cob(xs) };
          return Object.assign(x, F.estadoVela(x, t0 + 90 * 86400000, marco));
        });
        const A = {};
        const s0 = F.sesionDe(velas[0].ts, ses);
        const nunca = (s) => v === 4 && s % 2; // (una respuesta que no llega)
        const punto = (s, corte) => {
          const xs = suma(s, corte);
          const c = cob(xs);
          return { corte, delta: String(xs.reduce((a, b) => a + (b || 0), 0) / 10), estado: c.completa ? 'completa' : 'incompleta', faltan: xs.length - c.minutos_completos };
        };
        F.puntosCvd(velas, ses, m, t0 + 90 * 86400000).forEach((x) => {
          if (x.ini >= t0 && x.corte <= t0 + n * m * 60000 && !nunca(x.ini / 60000)) A[x.ini] = { delta: null, estado: 'sin pedir', puntos: [punto(x.ini, x.corte)] };
        });
        F.cvdSesion(velas, ses, A, m).forEach((c, i) => {
          if (c.sesion === null || c.sesion < t0) { // la que empezo antes de la ventana necesita su arranque, que aqui no hay
            if (c.sesion === s0 && c.sesion !== null) assert.strictEqual(c.valor, null);
            return;
          }
          const fin = Math.min(t0 + (i + 1) * m * 60000, c.sesion + ses.minutos * 60000);
          if (c.valor === null) {
            sin += 1;
            assert.notStrictEqual(c.estado, 'completa');
            return;
          }
          const xs = suma(c.sesion, fin);
          assert.ok(Math.abs(Number(c.valor) - xs.reduce((a, b) => a + (b || 0), 0) / 10) < 1e-9, [nombre, marco, v, i, c.valor].join());
          if (c.estado === 'completa') assert.ok(xs.every((x) => x !== null), [nombre, marco, v, i].join());
          else assert.ok(!xs.every((x) => x !== null) || v === 4);
          con += 1;
        });
      }
    }
  }
  assert.ok(con > 1500 && sin > 20, [con, sin].join());
});

test('F2: que se pide: la sesion acabada, su cierre; la que esta en curso, su vela de apertura cuando cierra; en borde, nada', () => {
  const velas = ['12:00', '13:00', '14:00', '15:00'].map((h) => ({ ts: '2026-12-24T' + h + ':00.000Z' }));
  const ses = F.leeSesion('13:30-20:00');
  const pide = (h) => F.puntosCvd(velas, ses, 60, T(h)).map((x) => isoZ(x.corte).slice(11, 16));
  assert.deepStrictEqual([pide('14:01:29'), pide('14:01:30'), pide('20:01:29'), pide('20:01:30')], [[], ['14:00'], ['14:00'], ['20:00']]);
  assert.deepStrictEqual(F.puntosCvd(velas, F.leeSesion('dia'), 60, T('23:00:00')), []);
});

test('F7: los minutos ya pasados de una vela en curso: a los 30 s de cerrarse se echan en falta, no antes; y sin parpadeo', () => {
  const v = (completos, con) => ({ ts: isoZ(T('08:00:00')), niveles: [], cobertura: { minutos_esperados: 960, minutos_con_fila: con === undefined ? completos : con, minutos_completos: completos, completa: false } });
  const e = (x, h, antes) => F.estadoVela(x, T(h), '4h', antes).faltan;
  // 60 minutos cerrados a las 09:00:00 por 4 venues: 240
  assert.deepStrictEqual([e(v(236), '09:00:29'), e(v(236), '09:00:30')], [null, 4]);
  assert.strictEqual(e(v(240), '09:00:30'), null); // en curso y entera: como siempre
  assert.strictEqual(e(v(235), '09:00:09'), 1); // las 08:59 aun no se esperan
  // un minuto-venue perdido a las 08:10: 235 -> (se escriben las 08:59) 239; en medio manda la cuenta de antes
  assert.deepStrictEqual([e(v(239), '09:00:15', 1), e(v(235), '09:00:15', 1), e(v(239), '09:00:15')], [1, 1, null]);
  assert.strictEqual(e(v(239), '09:00:30', 1), 1);
  assert.strictEqual(e(v(240), '09:00:30', 1), null); // lo que llego tarde deja de faltar
  assert.strictEqual(F.sinOir(Object.assign(v(0), F.estadoVela(v(0), T('09:00:30'), '4h'))), true);
  assert.strictEqual(F.resumenVela(Object.assign(v(0), { total: '0', delta: '0' }, F.estadoVela(v(0), T('09:00:30'), '4h')), null).vol, null);
  const rango = F.estadoRango(T('08:00:00'), T('12:00:00'), v(100).cobertura, T('09:00:30'));
  assert.strictEqual(F.marcaCapa(rango), 'en curso · faltan 140/960');
});

/* ------------------------------------------------------------------ F3 y F10 */
function mapa(velas, asOf) {
  const L = { V: { recentra: 'ultimo' } };
  const e = monta(lee('libro/libro-mapa.js'), ['negociado', 'referencia'], { L, isoZ, estadoVela: F.estadoVela });
  const m = { paso: '10', cada: 10, unidad: 'base', N: 2, columnas: [{ ts: T('10:00:10'), estado: 'hueco', suma: null }],
              huella: { velas: velas.map((x) => Object.assign({ asOfMs: asOf, niveles: [], compra: '0', venta: '0', cierre: null }, x)) } };
  return { m, neg: () => e.negociado(m, T('10:00:00'), T('10:01:00')), ref: (kb) => e.referencia(m, 0, 0, kb) };
}
const huella = (w) => Mp.fichaDe(w.m, 0, 1, w.neg()).lineas.find((x) => x[0] === 'huella')[1];

test('F3: el minuto que nadie escucho, el que esta sin escribir, el que se oyo a medias y el oido entero dicen cosas distintas', () => {
  const v = (con, comp) => [{ ts: isoZ(T('10:00:00')), cobertura: { minutos_esperados: 2, minutos_con_fila: con, minutos_completos: comp, completa: comp === 2 } }];
  const tarde = T('11:00:00');
  assert.match(huella(mapa(v(0, 0), tarde)), /SIN DATO, nadie escuchó/);
  assert.deepStrictEqual(mapa(v(0, 0), tarde).neg().velas[0].slice(1, 3), [null, null]);
  assert.strictEqual(huella(mapa(v(2, 1), tarde)), 'footprint 1m 10:00Z: compra 0 · venta 0 · INCOMPLETO: faltan 1 de 2 minutos-venue');
  assert.strictEqual(huella(mapa(v(2, 2), tarde)), 'footprint 1m 10:00Z: compra 0 · venta 0');
  assert.match(huella(mapa(v(0, 0), T('10:01:05'))), /en curso, aún sin escribir/);
  assert.match(huella(mapa(v(0, 0), T('10:01:30'))), /SIN DATO/); // a los 30 s del cierre ya tenia que estar
});

test('F10: la referencia es el ultimo cierre que hay; si ninguno lo tiene no hay referencia, y sin velas manda la mejor compra', () => {
  const x = (h, cierre) => ({ ts: isoZ(T(h)), cierre });
  assert.strictEqual(mapa([x('09:58:00', '1000'), x('09:59:00', null), x('10:00:00', null)], 1).ref(7), 100);
  assert.strictEqual(mapa([x('09:59:00', null)], 1).ref(7), null);
  assert.strictEqual(mapa([], 1).ref(7), 7);
});

/* ------------------------------------------------------------------ F4 */
function liquidaciones(guion) {
  const pedidos = [];
  const base = ['10:01:30', '10:03:10', '10:05:20'].map((h) => ({ ts: isoZ(T(h)), exchange: 'binance', lado: 'long', precio: '99000', usd: '250000', ejecucion: '99400', ejecucion_fuente: 'ap' }));
  const env = Object.assign({ window: { LIBRO_HITOS: { recibidos: { huella: 0 } } }, CARGA: 1, RUTA_HUELLA: 'h', RUTA_LIQ: 'l', EL_MAPA: { actualiza() {} }, apuntar() {}, isoZ }, Q);
  const s = (a, b, extra) => Object.assign({ desde_dato: isoZ(T('00:00:00')), truncada: false, retencion_h: 48, huecos: [], cascada: { n: 5, s: 60 },
    eventos: base.filter((e) => Date.parse(e.ts) >= a && Date.parse(e.ts) < b) }, extra);
  env.pedir = async (ruta, p) => {
    if (ruta !== 'l') return { ok: true, datos: { as_of: p.hasta, velas: [] } };
    pedidos.push(p);
    const g = guion(pedidos.length, p);
    if (g && g.espera) await g.espera;
    return g && g.falla ? { ok: false, http: 502 } : { ok: true, datos: { sueltas: s(Date.parse(p.desde), Date.parse(p.hasta), g && g.extra) } };
  };
  monta(APP, ['modeloLiq', 'lateLiq', 'lateHuella', 'ventanaLiq'], env);
  env.MODELO = { activo: 'BTC', venues: ['x'], paso: '10', huellaUltimo: T('10:01:00'), columnas: [], huella: null,
                 liq: env.modeloLiq(s(T('09:00:00'), T('10:01:00')), { desde: isoZ(T('09:00:00')), hasta: isoZ(T('10:02:00')) }) };
  env.ficha = (a, b) => Q.fichaLiq(env.MODELO.liq.eventos, env.MODELO.liq.sinDato, T(a), T(b), undefined, undefined, env.MODELO.liq.sinPrecio).join(' | ');
  env.pedidos = pedidos;
  return env;
}

test('F4: tres fallos seguidos: el tramo sigue sin dato y se pide entero; la respuesta que lo cubre lo trae y borra la marca', async () => {
  const p = liquidaciones((n) => ({ falla: n <= 3 }));
  for (const h of ['10:02:00', '10:03:00', '10:04:00']) {
    await p.lateHuella(1, T(h));
    assert.match(p.ficha('10:01:00', '10:02:00'), /SIN DATO/);
  }
  assert.strictEqual(p.MODELO.liq.sinDato.length, 1);
  await p.lateHuella(1, T('10:20:00'));
  assert.ok(Date.parse(p.pedidos[3].desde) <= T('10:01:00'));
  assert.match(p.ficha('10:01:00', '10:02:00'), /250\.0 k USD/);
  assert.deepStrictEqual([p.MODELO.liq.eventos.length, p.MODELO.liq.sinDato], [3, []]);
});

test('F4: una respuesta vieja que llega despues de otra mas nueva no la pisa, y repetida no duplica', async () => {
  let suelta;
  const p = liquidaciones((n) => (n === 1 ? { espera: new Promise((r) => { suelta = r; }), extra: { eventos: [] } } : null));
  const lenta = p.lateHuella(1, T('10:05:00'));
  await p.lateHuella(1, T('10:06:00'));
  await p.lateHuella(1, T('10:06:00'));
  suelta();
  await lenta;
  assert.deepStrictEqual(p.MODELO.liq.eventos.map((e) => e.ts.slice(11, 19)), ['10:01:30', '10:03:10', '10:05:20']);
});

test('F4: la primera carga que fallo se pide entera; lo de antes de la retencion y lo que la ruta corto sigue dicho', async () => {
  const p = liquidaciones(() => null);
  p.MODELO.liq = p.modeloLiq(null, { desde: isoZ(T('09:00:00')), hasta: isoZ(T('10:02:00')) });
  await p.lateHuella(1, T('10:06:00'));
  assert.strictEqual(p.pedidos[0].desde, isoZ(T('09:00:00')));
  assert.match(p.ficha('10:01:00', '10:02:00'), /250\.0 k/);
  const q = liquidaciones(() => ({ extra: { truncada: true, desde_dato: isoZ(T('10:02:00')), eventos: [{ ts: isoZ(T('10:05:20')), exchange: 'x', lado: 'long', precio: '1', usd: '250000' }] } }));
  await q.lateHuella(1, T('10:06:00'));
  assert.match(q.ficha('10:02:00', '10:03:00'), /SIN DATO: la ruta cortó por su tope de eventos/);
  assert.match(q.ficha('10:01:00', '10:02:00'), /antes de la retención/);
  assert.match(q.ficha('09:59:00', '10:00:00'), /ninguna/); // lo que ya se sabia de antes no se toca
});

test('sospecha: tras mas de 25 h dormida, el footprint y las liquidaciones piden lo que cabe en la ruta y siguen vivos', async () => {
  const p = liquidaciones(() => null);
  const hu = [];
  const pedir = p.pedir;
  p.pedir = async (r, q) => {
    if (r === 'h') hu.push((Date.parse(q.hasta) - Date.parse(q.desde)) / 60000);
    return pedir(r, q);
  };
  await p.lateHuella(1, T('10:02:00') + 40 * 3600000);
  await p.lateHuella(1, T('10:03:00') + 40 * 3600000);
  assert.deepStrictEqual(hu, [1500, 4]);
  assert.strictEqual(p.pedidos[0].marco, '5m');
  assert.strictEqual(p.MODELO.liq.eventos.length, 3);
});

test('F5 (la pagina): con huecos_truncados la ficha no dice «ninguna»', () => {
  const s = { desde_dato: isoZ(T('00:00:00')), eventos: [], huecos: [{ exchange: 'bybit', desde: isoZ(T('01:00:00')), hasta: isoZ(T('01:01:00')), estado: 'detected', evidencia: 'x' }] };
  const di = (x) => Q.fichaLiq([], Q.sinDatoLiq(x, T('00:00:00'), T('12:00:00')), T('09:00:00'), T('09:01:00')).join();
  assert.match(di(s), /ninguna/);
  assert.match(di(Object.assign({ huecos_truncados: true }, s)), /SIN DATO: la ruta cortó su lista de huecos de bybit/);
});

/* ------------------------------------------------------------------ F8 y la segunda sospecha */
test('F8: lo pendiente se vuelve a pedir si falla, en trozos que caben en el tope, y cada vez mas despacio', async () => {
  const cola = [];
  const pedidos = [];
  let reloj = T('12:00:00');
  const venues = C.libroVenues('perp');
  const env = { CARGA: 1, VIVO: {}, HONDA_EN_VIVO: false, LIBRO_ESCRITO_S: C.LIBRO_ESCRITO_S, RUTA_FOTOS: 'f', apuntar() {}, ahora: () => reloj, EL_MAPA: { actualiza() {} },
    setTimeout: (f, d) => cola.push([d, f]),
    pedir: async (r, q) => { pedidos.push(q); return pedidos.length <= 2 ? { ok: false, http: 503 } : { ok: true, datos: { as_of: isoZ(reloj), paso: '10', fotos: [] } }; },
    MODELO: { activo: 'BTC', venues, paso: '100', pasoFino: '10', cada: 10, columnas: Array.from({ length: 900 }, (_, i) => ({ ts: T('06:00:00') + i * 10000, estado: 'pendiente' })) } };
  monta(APP, ['recuperaPendientes'], env);
  env.recuperaPendientes(1);
  env.recuperaPendientes(1); // dos avisos, una vuelta
  assert.strictEqual(cola.length, 1);
  const esperas = [];
  while (cola.length && pedidos.length < 9) {
    const [d, f] = cola.shift();
    esperas.push(d / 1000);
    reloj += d;
    await f();
  }
  assert.deepStrictEqual(esperas.slice(0, 4), [1, 15, 30, 1]);
  pedidos.forEach((q) => assert.ok(venues.length * (Date.parse(q.hasta) - Date.parse(q.desde)) / 10000 <= C.LIBRO_TOPE_FOTOS && q.paso === '10'));
  assert.ok(env.MODELO.columnas.every((c) => c.estado === 'hueco')); // la base contesto: ahora si, nadie lo escucho
});

/* ------------------------------------------------------------------ F11 */
test('F11: la nota de la sesion, solo si falta algo; y el perfil de ayer no cuenta como de hoy', () => {
  const p = (x) => Object.assign({ dia: '2026-12-24', niveles: [{ nivel: '100' }, { nivel: '130' }] }, x);
  assert.deepStrictEqual(C.extremosSesion(p({}), null, '10'), { lo: 10, hi: 13, dia: '2026-12-24', de_perfil: true });
  assert.match(C.extremosSesion(p({ faltan: 1, esperados: 720 }), null, '10').nota, /faltan 1 de 720 minutos-venue/);
  const rec = Object.assign(C.recienteVacio(), { dia: '2026-12-25', kmin: 20, kmax: 21 });
  assert.deepStrictEqual(C.extremosSesion(p({ faltan: 5, esperados: 720 }), rec, '10'), { lo: 20, hi: 21, dia: '2026-12-25', de_perfil: false });
});

/* ------------------------------------------------------------------ F14 y F12 */
function cinta(contesta) {
  const env = { CINTA: { pide: 1, filas: [{ ts: 'vieja' }], hasta: isoZ(T('10:00:00')), fallo: null, latido: 7, vista: { activo: 'BTC', familia: 'perp' }, pidiendo: false, aplicadas: [], truncada: false },
    CINTA_FILAS: 3, CINTA_FILTRO: { BTC: '1' }, RUTA_ORDENES: 'o', document: { hidden: false }, pintaCinta() {}, pedidos: [] };
  env.pedir = async (r, q) => { env.pedidos.push(q.desde); return contesta(env.pedidos.length, q); };
  return monta(CINTA_SRC, ['filtroCinta', 'lateCinta', 'aplicaCinta'], env);
}
const buena = (n, truncada) => ({ ok: true, datos: { desde: 'a', hasta: isoZ(T('12:00:00')), truncada: !!truncada, ordenes: Array.from({ length: n }, (_, i) => ({ ts: 'o' + i })) } });

test('F14: tras el 422, cinco latidos de pausa y UNA recarga de la ventana; si tambien da 422, no insiste mas', async () => {
  const p = cinta((n) => (n === 1 ? { ok: false, http: 422 } : buena(2)));
  for (let i = 0; i < 6; i++) await p.lateCinta(1);
  assert.strictEqual(p.pedidos.length, 1);
  await p.lateCinta(1);
  assert.deepStrictEqual([p.pedidos[1], p.CINTA.filas.map((o) => o.ts), p.CINTA.fallo], [null, ['o0', 'o1'], null]);
  const malo = cinta(() => ({ ok: false, http: 422 }));
  for (let i = 0; i < 60; i++) await malo.lateCinta(1);
  assert.deepStrictEqual([malo.pedidos.length, malo.CINTA.fallo.http], [2, 422]);
  const cae = cinta((n) => (n === 1 ? { ok: false, http: 422 } : n < 4 ? { ok: false, http: 503 } : buena(1)));
  for (let i = 0; i < 12; i++) await cae.lateCinta(1);
  assert.strictEqual(cae.CINTA.fallo, null); // un 503 en medio de la recarga no la gasta
});

test('F12: en vivo tambien se sabe cuando la tabla deja ordenes fuera', async () => {
  const p = cinta((n) => buena(n === 1 ? 2 : 1));
  await p.lateCinta(1);
  assert.strictEqual(p.CINTA.truncada, false); // 2 + 1 = 3 filas: caben
  await p.lateCinta(1);
  assert.strictEqual(p.CINTA.truncada, true);
});

/* ------------------------------------------------------------------ F6 */
const og = () => {
  const src = lee('terminal/terminal-og.js');
  return new Function(src.slice(src.indexOf('const ACTIVOS'), src.indexOf('function pintar()')) + 'return { vAhora, vZona, vSpot, nota };')();
};
test('F6: horas sin sumar en la zona y en spot, umbral que cambio en la ventana, y el estado de cada ventana tal cual', () => {
  const V = og();
  const horas = (n) => Array.from({ length: n }, (_, i) => ({ hora: isoZ(T('00:00:00') + i * 3600000), motivo: 'perdida' }));
  const z = (n, extra) => Object.assign({ desde: isoZ(T('00:00:00')), hasta: isoZ(T('00:00:00') + 86400000), dato_desde: isoZ(T('00:00:00')), paso: '500', niveles: [], horas_sin_dato: horas(n) }, extra);
  assert.match(V.vZona(z(0)), /Sin órdenes grandes en las últimas 24 h/);
  assert.match(V.vZona(z(1)), /en las 23 horas con dato\. FALTA DATO en 1 de 24/);
  assert.match(V.vZona(z(23)), /en las 1 horas con dato/);
  assert.match(V.vZona(z(24)), /^<div class="empty">FALTA DATO: ninguna de las 24/);
  const u = (tipo, usd) => ({ tipo, usd, desde: 'x' });
  assert.match(V.nota('zona', z(0, { umbrales: [u('perp', '1000000'), u('perp', '2000000'), u('spot', '300000')] })), /derivados ≥ 1\.00M y 2\.00M, spot ≥ 300\.0K/);
  const s = { venues: ['okx_spot'], filas: [{ hora: horas(2)[1].hora, venues: [] }], horas_sin_dato: horas(1), umbrales: [{ usd: '5000000' }], desde: z(0).desde, hasta: z(0).hasta };
  assert.strictEqual((V.vSpot(s).match(/FALTA DATO/g) || []).length, 1);
  assert.match(V.nota('spot', s), /\(spot ≥ 5\.00M;.*FALTA DATO en 1 de 24 horas/s);
  const g = (estado) => ({ grande: { estado, total: { n: 0, usd: '0', pct_volumen: '0' } }, muy_grande: { estado, total: { n: 0, usd: '0' } } });
  const a = (estado, edad) => V.vAhora({ umbrales: {}, edad_s: edad, margen_s: 8, ventanas: [{ minutos: 1, perp: g(estado), spot: g(estado) }] });
  assert.match(a('HECHO', 67), /0 · 0\.00/);
  assert.doesNotMatch(a('HECHO', 68), /0 · 0\.00/); // el minuto entero queda despues de la ultima operacion
  assert.doesNotMatch(a('FALTA DATO', 1), /0 · 0\.00/);
});

/* ------------------------------------------------------------------ las otras sospechas */
test('sospecha: al volver a la pestana, el TPO tambien se refresca ya', () => {
  const i = FAPP.indexOf("document.addEventListener('visibilitychange'");
  const cuerpo = FAPP.slice(FAPP.indexOf('{', i) + 1, FAPP.indexOf('\n  });', i));
  const corre = (o) => { const pide = []; new Function('document', 'LATIDO', 'LATIDO_TPO', 'late', 'lateTPO', cuerpo)({ hidden: o.oculta }, o.l, o.t, () => pide.push('fp'), () => pide.push('tpo')); return pide; };
  assert.deepStrictEqual([corre({ l: 1, t: null }), corre({ l: null, t: 2 }), corre({ oculta: true, l: 1, t: 2 })], [['fp'], ['tpo'], []]);
});

test('sospecha: con el reloj del ordenador cinco minutos atrasado, el latido pide tambien las velas de en medio', async () => {
  const pedidos = [];
  const vela = (t) => ({ ts: isoZ(t), estado: 'completa', cobertura: {}, niveles: [] });
  const env = { MODELO: { paso: '10', velas: [vela(T('09:54:00')), vela(T('09:55:00'))] }, VISTA: { marco: '1m' }, CARGA: 1, PIDIENDO: false, document: { hidden: false }, RUTA: 'fp',
    ahora: () => T('10:01:00'), reloj: () => 0, parametros: (e, desde, hasta) => ({ desde, hasta }), apuntar() {}, apunta() {}, pintaEstado() {}, repasaCvd() {}, refrescaCapas() {},
    cargaVistaIndicadores() {}, LIENZO: { actualiza() {} }, IND: { pedido: 0 }, IND_REFRESCO_S: 60, ULTIMA: null, FALLO: null, prepara: (v) => v,
    pedir: async (r, q) => { pedidos.push(q); const velas = []; for (let t = Date.parse(q.desde); t < Date.parse(q.hasta); t += 60000) velas.push(vela(t)); return { ok: true, datos: { as_of: isoZ(T('10:01:00')), velas } }; } };
  monta(FAPP, ['late'], env);
  await env.late();
  assert.strictEqual(pedidos[0].desde, isoZ(T('09:56:00')));
  const ts = env.MODELO.velas.map((v) => Date.parse(v.ts));
  assert.ok(ts.every((t, i) => !i || t - ts[i - 1] === 60000), 'sin agujeros en la serie');
});

test('sospecha: el fallo del sondeo y el del perfil se escriben en la escalera del terminal, y se quitan al volver', () => {
  const caja = { hidden: true, textContent: '' };
  const env = { S: { esc: { pinta() {} }, fallo: { http: 503, motivo: 'x' }, perfilFallo: 'HTTP 422', perfil: null, cinta: {} }, V: {}, venues: () => [], ahora: () => 0, el: () => caja };
  monta(lee('terminal/terminal-escalera.js'), ['pinta'], env);
  env.pinta();
  assert.match(caja.textContent, /FALTA DATO: el libro respondió HTTP 503 · x · máximo y mínimo.*HTTP 422/);
  Object.assign(env.S, { fallo: null, perfilFallo: null });
  env.pinta();
  assert.strictEqual(caja.hidden, true);
});

test('F4: un hueco de antes, fuera del tramo que contesta, sigue sin dato', async () => {
  const p = liquidaciones(() => null);
  p.MODELO.liq.sinDato = [{ desde: T('09:10:00'), hasta: T('10:01:30'), motivo: 'hueco de bybit (detected): sin dato' }];
  await p.lateHuella(1, T('10:06:00'));
  assert.match(p.ficha('09:15:00', '09:16:00'), /hueco de bybit/);
  assert.doesNotMatch(p.ficha('10:01:00', '10:02:00'), /SIN DATO/); // dentro manda la respuesta nueva
});

test('F13: la linea de un cubo incompleto o en curso llega hasta su parte con dato, y no se une al siguiente', () => {
  const lineas = [];
  const ctx = new Proxy({}, { get: (o, k) => (k in o ? o[k] : (...a) => { if (k === 'lineTo' || k === 'moveTo') lineas.push([k, ...a]); }),
                              set: (o, k, v) => { o[k] = v; return true; } });
  const env = monta(lee('flujo/flujo-indicadores.js'), ['escalaDe', 'yDe', 'pintaHueco', 'pintaSerie'],
    { COLOR: {}, rgba: (c) => c, IND_SERIE: { ls: ['s'] }, IND_COLOR: { ambar: 'ambar' } });
  const cubo = (ts, estado, puntos, faltan, pendientes, v) => ({ ts: isoZ(T(ts)), estado, puntos, faltan, pendientes, valores: { largos: v } });
  const caja = { arriba: 0, abajo: 80, puntos: [], huecos: [] };
  const d = { cubo_minutos: 60, series: { s: { cubos: [cubo('10:00:00', 'completo', 12, 0, 0, '5'), cubo('11:00:00', 'incompleto', 3, 9, 0, '6'),
                                                       cubo('12:00:00', 'en_curso', 6, 0, 6, '7')] } } };
  env.pintaSerie(ctx, caja, { ancho: 400 }, (t) => (t - T('10:00:00')) / 36000, d, 'ls', new Map());
  assert.deepStrictEqual(caja.puntos.map((p) => [p.x0, p.x1]), [[0, 100], [100, 125], [200, 250]]);
  // el escalon vertical (x = 100) une el completo con el siguiente; el del incompleto no se une al que viene detras
  assert.deepStrictEqual(lineas.filter((l) => l[0] === 'lineTo').map((l) => l[1]), [100, 100, 125, 250]);
});
