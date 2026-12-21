'use strict';
// L8-R1 · la tarjeta de corto pinta la lectura de la tasa base que da la ruta, una frase por
// salida de `lectura_codigo` (Z4-13): sin dato y desventaja ya no se pintan como «Hay ventaja».

const test = require('node:test');
const assert = require('node:assert/strict');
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
