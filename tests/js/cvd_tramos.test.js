'use strict';
// L34-R1 y L34-C · la grafica de CVD spot contra futuros dibuja cada TRAMO aparte, y su pie dice que hace cada linea.
const test = require('node:test');
const assert = require('node:assert/strict');
const { cargarApp, Node } = require('./harness');

const T0 = Date.UTC(2026, 11, 10, 12) / 1000;
const iso = t => new Date(t * 1000).toISOString();
// Una letra por cubo de 5 min: . entero, s sin un minuto de contado, f sin uno de futuros, d sin uno de cada pata.
// Las cifras son las de la API: cada linea vuelve a 0 tras un hueco de su pata, y Diferencia tras uno de cualquiera.
function sobre(cubos, conTramo = true) {
  const suma = { spot: null, fut: null, ds: null, df: null };
  const tramos = [];
  const rows = [...cubos].map((c, i) => {
    const t = T0 + i * 300;
    const falta = { spot: c === 's' || c === 'd', fut: c === 'f' || c === 'd' };
    const corte = falta.spot || falta.fut;
    if (!tramos.length || (corte && tramos.at(-1).bars)) {
      tramos.push({ start: null, end: null, bars: 0, missing_minutes: [] });
      suma.ds = suma.df = null;
    }
    const tramo = tramos.at(-1);
    suma.spot = falta.spot ? null : suma.spot + 3;
    suma.fut = falta.fut ? null : suma.fut + 1;
    if (!corte) { suma.ds += 3; suma.df += 1; tramo.bars += 1; tramo.start ||= iso(t); tramo.end = iso(t + 300); }
    // el minuto que falta: el segundo del cubo en contado, el tercero en futuros
    for (const [leg, k] of [['fut', 2], ['spot', 1]]) {
      if (falta[leg]) tramo.missing_minutes.push({ leg, start: iso(t + 60 * k), end: iso(t + 60 * k + 60), minutes: 1 });
    }
    const f = { bucket: iso(t), cvd_fut: suma.fut, cvd_spot: suma.spot, cvd_diff: corte ? null : suma.ds - suma.df };
    return conTramo ? { ...f, tramo: tramos.length - 1 } : f;
  });
  return conTramo ? { rows, tramos } : { rows };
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
// lo que el pie dice de la suma: desde «Hay»
const nota = cubos => pinta(sobre(cubos).rows).pie.replace(/^.* · (?=Hay )/, '');
const NO_RESTA = ' Después de un hueco de un solo mercado, Diferencia ya no es Spot menos Futuros.';

test('cada tramo es una serie aparte: ninguna linea une dos sumas', () => {
  const { lineas } = pinta(sobre('..s.ss..').rows);
  assert.deepEqual(plano(lineas('cvdDiff')), [[2, 4], [2], [2, 4]]);
  assert.deepEqual(plano(lineas('cvdSpot')), [[3, 6], [3], [3, 6]]);
  assert.deepEqual(plano(lineas('cvdFut')), [[1, 2, 3, 4, 5, 6, 7, 8]], 'la pata sana sigue entera');
});

test('con huecos de una sola pata, la otra sigue y el pie lo dice', () => {
  assert.equal(nota('..s.ss..'),
    `Hay 2 huecos en la ventana: Spot y Diferencia vuelven a empezar en 0 después de cada hueco; Futuros sigue.${NO_RESTA}`);
  assert.equal(nota('..f..'),
    `Hay 1 hueco en la ventana: Futuros y Diferencia vuelven a empezar en 0 después de cada hueco; Spot sigue.${NO_RESTA}`);
});

test('con huecos de las dos patas, cada linea por lo suyo', () => {
  assert.equal(nota('..f..s..'),
    'Hay 2 huecos en la ventana: Spot y Futuros vuelven a empezar en 0 solo después de un hueco de su mercado,'
    + ` y Diferencia después de uno de cualquiera de los dos.${NO_RESTA}`);
  assert.equal(nota('..d..d.'), 'Hay 2 huecos en la ventana: las tres líneas vuelven a empezar en 0 después de cada hueco.',
    'cortadas a la vez, la diferencia sigue siendo la resta');
  // dos cubos seguidos, uno por pata: para la diferencia es un hueco, y las sumas no empiezan a la vez
  assert.match(nota('..sf..'), /^Hay 1 hueco en la ventana: Spot y Futuros vuelven .* ya no es Spot menos Futuros\.$/);
});

test('un hueco al principio o al final no reinicia ninguna linea', () => {
  assert.equal(nota('s...'), `Hay 1 hueco en la ventana.${NO_RESTA}`, 'los futuros empezaron un cubo antes');
  assert.equal(nota('...s'), 'Hay 1 hueco en la ventana.');
  assert.equal(nota('d...'), 'Hay 1 hueco en la ventana.');
  // el hueco de futuros es el del final: detras no hay linea que vuelva a empezar
  assert.equal(nota('..s..f'), 'Hay 2 huecos en la ventana: Spot vuelve a empezar en 0 solo después de un hueco de su mercado,'
    + ` y Diferencia después de uno de cualquiera de los dos.${NO_RESTA}`);
});

test('la resta es la que dice el pie: lo que afirma se cumple en las cifras servidas', () => {
  for (const cubos of ['....', '..s.ss..', '..f..s..', '..d..d.', '..sf..', 's...', '...s', 'd...', '..s..f', 'f.d..', 's.d.']) {
    const filas = sobre(cubos).rows.filter(f => f.cvd_diff !== null);
    const esLaResta = filas.every(f => f.cvd_diff === f.cvd_spot - f.cvd_fut);
    assert.equal(/ya no es Spot menos Futuros/.test(nota(cubos)), !esLaResta, cubos);
  }
});

test('una linea con demasiados tramos no se dibuja, y de ella no se dice nada', () => {
  assert.equal(nota('.s'.repeat(45)), 'Hay 45 huecos en la ventana.');
  // 24 cortes de cada pata: Spot y Futuros se dibujan (25 tramos), Diferencia no (48)
  assert.equal(nota('.s.f'.repeat(24)),
    'Hay 48 huecos en la ventana: Spot y Futuros vuelven a empezar en 0 solo después de un hueco de su mercado.');
});

test('sin huecos, o con una API que no trae tramo, no se dice que la suma empieza de nuevo', () => {
  assert.equal(pinta(sobre('....').rows).pie, '4 muestras · sin huecos');
  const viejo = pinta(sobre('..ss', false).rows).pie;
  assert.match(viejo, /1 hueco\(s\)/);
  assert.doesNotMatch(viejo, /empezar|Hay/);
});

// --- los minutos del pie son los de `tramos` ---------------------------------------------------------------------------
const hora = (app, m) => app.dateTime((T0 + m * 60) * 1000);
const primera = pie => pie.split(' · Hay ')[0];

test('un minuto ausente es un minuto, no los diez que hay del cubo bueno al siguiente', () => {
  const app = cargarApp();
  assert.equal(primera(pinta(sobre('..s..')).pie), `1 hueco(s) · 1 muestras ausentes · 1 min sin datos · ${hora(app, 11)}→${hora(app, 12)}`);
  // en los dos extremos tambien se sabe: antes, «inicio→» y sin minutos
  assert.equal(primera(pinta(sobre('s...')).pie), `1 hueco(s) · 1 muestras ausentes · 1 min sin datos · ${hora(app, 1)}→${hora(app, 2)}`);
  assert.equal(primera(pinta(sobre('...f')).pie), `1 hueco(s) · 1 muestras ausentes · 1 min sin datos · ${hora(app, 17)}→${hora(app, 18)}`);
});

test('dos cubos seguidos son un hueco, y cuatro huecos se cuentan enteros aunque se detallen tres', () => {
  const app = cargarApp();
  assert.equal(primera(pinta(sobre('.sf.')).pie), `1 hueco(s) · 2 muestras ausentes · 2 min sin datos · ${hora(app, 6)}→${hora(app, 13)}`);
  assert.match(primera(pinta(sobre('.s.d.s.f.')).pie), /^4 hueco\(s\) · 4 muestras ausentes · 5 min sin datos · .* \(\+1 más\)$/);
});

test('el minuto que falta en las dos patas se cuenta una vez', () => {
  const s = sobre('..d..');
  const [fut, spot] = s.tramos[1].missing_minutes;
  Object.assign(fut, { start: iso(T0 + 600), end: iso(T0 + 780), minutes: 3 });
  Object.assign(spot, { start: iso(T0 + 660), end: iso(T0 + 840), minutes: 3 });
  assert.match(pinta(s).pie, /· 4 min sin datos ·/);
});

test('sin `tramos`, el pie de las demas rutas queda igual', () => {
  const app = cargarApp();
  const viejo = primera(pinta(sobre('..s..').rows).pie);
  assert.equal(viejo, `1 hueco(s) · 1 muestras ausentes · 10 min sin datos · ${hora(app, 5)}→${hora(app, 15)}`);
});
