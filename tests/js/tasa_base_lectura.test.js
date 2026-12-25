'use strict';
// L8-R1 · la tarjeta de corto pinta la lectura de la tasa base que da la ruta, una frase por
// salida de `lectura_codigo` (Z4-13): sin dato y desventaja ya no se pintan como «Hay ventaja».

const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { cargarApp, Node } = require('./harness');

// El panel con cada id del DOM resuelto a un nodo (el tablero pinta en #decision-horizons).
const app = cargarApp();
const nodos = new Map();
app.document.getElementById = id => {
  if (!nodos.has(id)) { const n = new Node('div'); n.id = id; nodos.set(id, n); }
  return nodos.get(id);
};

// La tasa base de /api/dashboard/state con la salida pedida (las frases son las de la ruta).
function tasa(codigo, extra = {}) {
  const frases = {
    sin_dato: 'sin dato: sin t_neta o sin coste de entrada que comparar',
    se_come: 'el coste de entrada se come la ventaja',
    ventaja: 'hay ventaja direccional medible ademas del coste de entrada',
    desventaja: 'hay desventaja direccional medible ademas del coste de entrada',
  };
  return {
    available: true, coste_entrada_pct: 0.05, ventaja_neta_pct: 0.001, t_neta: 0.1,
    observaciones: 300, n_efectiva: 150, horizonte_min: 60, dias_de_arco: 27,
    supervivencia_1min_pct: 20, supervivencia_n: 400, supervivencia_definicion: 'misma direccion',
    lectura: frases[codigo], lectura_codigo: codigo, alcance: { available: false }, ...extra,
  };
}

// La fila «Tasa base» que renderDecisionBoard entrega a la tarjeta de corto.
function filaTasaBase(tasaBase) {
  const tarjetas = [];
  const original = app.horizonCard;
  app.horizonCard = (t) => { tarjetas.push(t); return original(t); };
  try {
    app.renderDecisionBoard({ signal_base_rate: tasaBase }, {}, {}, {}, {}, {});
  } finally {
    app.horizonCard = original;
  }
  const conTasa = tarjetas.filter(t => t.baseRate);
  assert.equal(conTasa.length, 1);
  return conTasa[0].baseRate;
}

test('sin_dato · «Sin dato» con su motivo, y nada de ventaja', () => {
  const f = filaTasaBase(tasa('sin_dato', { t_neta: null }));
  assert.match(f, /Sin dato \(sin t_neta o sin coste de entrada que comparar\): esta cifra no dice si hay ventaja\./);
  assert.doesNotMatch(f, /Hay ventaja|se lleva la ventaja|EN CONTRA/);
});

test('se_come · la frase de siempre, con y sin supervivencia medida', () => {
  assert.match(filaTasaBase(tasa('se_come')), /El coste de entrada se lleva la ventaja, y NO se arregla .* 80 % de los casos/);
  assert.match(filaTasaBase(tasa('se_come', { supervivencia_1min_pct: null })),
    /El coste de entrada se lleva la ventaja\. No se pudo medir cuánto dura la señal/);
  assert.doesNotMatch(filaTasaBase(tasa('se_come')), /Hay ventaja|Sin dato|EN CONTRA/);
});

test('ventaja · la unica salida que dice «Hay ventaja»', () => {
  const f = filaTasaBase(tasa('ventaja', { t_neta: 2 }));
  assert.match(f, /Hay ventaja direccional medible además del coste de entrada\./);
  assert.doesNotMatch(f, /Sin dato|se lleva la ventaja|EN CONTRA/);
});

test('desventaja · dice que la medida va EN CONTRA', () => {
  const f = filaTasaBase(tasa('desventaja', { t_neta: -2 }));
  assert.match(f, /La medida va EN CONTRA: hay desventaja direccional medible además del coste de entrada\./);
  assert.doesNotMatch(f, /Hay ventaja|Sin dato|se lleva la ventaja/);
});

test('sin codigo (ruta anterior) o codigo desconocido · «Sin dato», nunca ventaja', () => {
  for (const extra of [{ lectura_codigo: undefined }, { lectura_codigo: 'otro' }]) {
    const f = filaTasaBase(tasa('ventaja', extra));
    assert.match(f, /Sin dato: esta cifra no dice si hay ventaja\./);
    assert.doesNotMatch(f, /Hay ventaja/);
  }
});

// L56-E · de que precio parte la medida y cuantas señales quedan fuera: el recuento sale de `lectura`.
const detras = n => ` · resultado version 2, desde el punto medio de Binance: 43180 filas, 100 guardadas y 43080 calculadas sobre filas de la version 1; ${n} sin libro valido de Binance, no evaluables`;
const conVersion = (codigo, n) => tasa(codigo, { lectura: tasa(codigo).lectura + detras(n) });

test('origen · la frase del dueño con el recuento de la ruta, en las cuatro salidas', () => {
  for (const codigo of ['se_come', 'ventaja', 'desventaja', 'sin_dato']) {
    const f = filaTasaBase(conVersion(codigo, 80));
    assert.match(f, /27 días de arco, medido desde el precio medio de Binance; 80 minutos sin precio válido quedan fuera\. /);
    assert.doesNotMatch(f, /version|calculadas|libro valido|43180/);
  }
  assert.match(filaTasaBase(conVersion('sin_dato', 80)),
    /Sin dato \(sin t_neta o sin coste de entrada que comparar\): esta cifra/);
});

test('origen · 0, 1 y miles', () => {
  assert.match(filaTasaBase(conVersion('ventaja', 0)), /; 0 minutos sin precio válido quedan fuera\./);
  assert.match(filaTasaBase(conVersion('ventaja', 1)), /; 1 minuto sin precio válido queda fuera\./);
  assert.match(filaTasaBase(conVersion('ventaja', 1234)), /; 1,234 minutos sin precio válido quedan fuera\./);
});

test('origen · sin el recuento (ruta anterior) o con otra cosa en su sitio no se dice nada', () => {
  const limpia = filaTasaBase(tasa('ventaja'));
  assert.match(limpia, /27 días de arco\. Hay ventaja/);
  for (const lectura of [undefined, null, 7, 'NaN sin libro valido de Binance', '<b>x</b> sin libro valido de Binance']) {
    assert.equal(filaTasaBase(tasa('ventaja', { lectura })), limpia);
  }
});

// SEN-1 (OJO6-09) · la tarjeta nombra la UNICA regla de la señal con que se midio y desde cuando rige.
const conRegla = (codigo, regla) => tasa(codigo, { lectura: `${tasa(codigo).lectura} · ${regla}${detras(80)}` });

test('regla · se nombra y se dice desde cuando, en las cuatro salidas', () => {
  for (const codigo of ['se_come', 'ventaja', 'desventaja', 'sin_dato']) {
    assert.match(filaTasaBase(conRegla(codigo, 'regla scalp-summary-v3 desde el 2026-12-24 20:05 UTC')),
      /sobre 300 observaciones de la regla scalp-summary-v3 \(en vigor desde el 2026-12-24 20:05 UTC\) en 150 bloques/);
    assert.match(filaTasaBase(conRegla(codigo, 'regla scalp-summary-v3 desde el 2026-11-25 03:00 UTC o antes')),
      /\(en vigor desde el 2026-11-25 03:00 UTC o antes\) en 150 bloques/);
  }
  assert.match(filaTasaBase(conRegla('sin_dato', 'regla scalp-summary-v3 desde el 2026-12-24 20:05 UTC')),
    /Sin dato \(sin t_neta o sin coste de entrada que comparar\): esta cifra/);
});

test('regla · con pocos casos se dice cuantos y no se pinta ninguna cifra', () => {
  const motivo = 'pocos casos: 10 bloques de 60 min con señal y base a la vez y hacen falta 30 · regla scalp-summary-v3 desde el 2026-12-24 20:05 UTC';
  const f = filaTasaBase(tasa('se_come', { available: false, lectura_codigo: 'pocos_casos', motivo, lectura: motivo }));
  assert.equal(f, `Sin medida (${motivo})`);
});

test('regla · una respuesta sin ella, o con otra cosa en su sitio, no nombra ninguna', () => {
  for (const regla of ['regla <b>x</b> desde el 2026-12-24 20:05 UTC', 'regla scalp-summary-v3, aun sin observaciones']) {
    assert.match(filaTasaBase(conRegla('ventaja', regla)), /sobre 300 observaciones en 150 bloques/);
  }
});

test('regla · la ruta la escribe con las palabras que el panel busca', () => {
  const escribe = fs.readFileSync(path.join(__dirname, '../../app/signal_replay.py'), 'utf8');
  assert.match(escribe, /f"regla \{SCALP_SIGNAL_LOGIC_VERSION\} desde el \{self\.desde\.astimezone\(UTC\):%Y-%m-%d %H:%M\} UTC"/);
  assert.match(escribe, /" o antes" if self\.cubre_la_ventana else ""/);
});

test('origen · la ruta sigue escribiendo el recuento con las palabras que el panel busca', () => {
  const ruta = fs.readFileSync(path.join(__dirname, '../../app/rutas/contexto.py'), 'utf8');
  assert.match(ruta, /filas_sin_libro'\]\} sin libro valido de Binance, no evaluables"/);
  assert.match(ruta, / · \{_version_de_la_tasa_base\(fila\)\}"/);
  assert.match(ruta, /f"resultado version \{BASE_RATE_OUTCOME_VERSION\}, /);
});
