'use strict';
// L6-OC-F · la linea «Reparto» del interes abierto escribe TODO mercado que la respuesta nombra. Uno sin
// cifra desaparecia y lo que quedaba se leia como el reparto entero.

const test = require('node:test');
const assert = require('node:assert/strict');
const { cargarApp, Node } = require('./harness');

const app = cargarApp();
const nodos = new Map();
app.document.getElementById = id => {
  if (!nodos.has(id)) { const n = new Node('div'); n.id = id; nodos.set(id, n); }
  return nodos.get(id);
};
const NOTA = 'Solo se cubren esos dos venues; OKX, Gate y demas no estan aqui.';
const ENTERO = {
  binance_oi_usd: 8.1e9, bybit_oi_usd: 4.2e9, two_venue_total_usd: 12.3e9, bybit_share_of_two_venues_pct: 34.1, note: NOTA,
};
const SIN_RESUMEN = { two_venue_total_usd: null, bybit_share_of_two_venues_pct: null };
function linea(byVenue) {
  app.renderOiVenue({ data_gaps: { exchanges: ['binance'] } }, { by_venue: byVenue });
  return app.document.getElementById('oi-venue-reparto').textContent;
}

test('con todo medido, la linea es la de siempre', () => {
  assert.equal(linea(ENTERO),
    `Reparto: binance $8.1B · bybit $4.2B · total $12.3B · bybit 34.1 % de los dos — ${NOTA}`);
});

// Lo que da /api/oi-context con la pata vieja: su cifra, el total y la cuota a null.
for (const [mercado, esperado] of [
  ['bybit', 'binance $8.1B · bybit sin dato'], ['binance', 'binance sin dato · bybit $4.2B'],
]) {
  test(`${mercado} sin cifra · se nombra con «sin dato», sin total ni cuota`, () => {
    for (const nulo of [null, undefined, '', NaN]) {
      assert.equal(linea({ ...ENTERO, ...SIN_RESUMEN, [`${mercado}_oi_usd`]: nulo }), `Reparto: ${esperado} — ${NOTA}`);
    }
  });
  test(`${mercado} sin cifra · un total o una cuota que aun lleguen no se pintan`, () => {
    assert.equal(linea({ ...ENTERO, [`${mercado}_oi_usd`]: null }), `Reparto: ${esperado} — ${NOTA}`);
  });
}

test('los dos sin cifra · los dos se nombran', () => {
  assert.equal(linea({ ...SIN_RESUMEN, binance_oi_usd: null, bybit_oi_usd: null, note: NOTA }),
    `Reparto: binance sin dato · bybit sin dato — ${NOTA}`);
});

test('borde · un cero medido es una cifra, y el total que llega null con todo medido se dice', () => {
  assert.equal(linea({ ...ENTERO, ...SIN_RESUMEN, bybit_oi_usd: 0 }),
    `Reparto: binance $8.1B · bybit $0.0 · total sin dato · cuota de bybit sin dato — ${NOTA}`);
});

test('desorden, repetido y tarde · manda el orden de la respuesta y cada pintada sustituye a la anterior', () => {
  const alReves = { note: NOTA, bybit_oi_usd: null, binance_oi_usd: 8.1e9 };
  for (let i = 0; i < 2; i += 1) assert.equal(linea(alReves), `Reparto: bybit sin dato · binance $8.1B — ${NOTA}`);
  assert.match(linea(ENTERO), /total \$12\.3B/);
});

test('un tercer mercado que la respuesta nombre tambien se escribe', () => {
  assert.match(linea({ ...ENTERO, okx_oi_usd: null }), /· okx sin dato — /);
});

test('sin reparto · lo que ya decia', () => {
  assert.equal(linea(undefined), 'Reparto por venue: no servido.');
  assert.equal(linea({ note: NOTA }), `Reparto: sin desglose por venue — ${NOTA}`);
});
