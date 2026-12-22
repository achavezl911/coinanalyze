'use strict';
// L76-A (K114, I-02) · el doble clic en el eje de precio de /libro, y despues la rueda sobre el eje: el centro no se mueve.
// El doble clic pide «recentra ya» (V.ya); si todo cabia en pantalla nadie lo gastaba, y el salto lo daba la rueda
// siguiente (4507.5 -> 4519.5 con los numeros de produccion). Se mueve V como lo hacen recentraYa() y escalaY().
const test = require('node:test');
const assert = require('node:assert');
const Mp = require('../../static/libro/libro-mapa.js');

const nueva = (x) => Object.assign({ modo: 'auto', recentra: 'ultimo', filas: null, ancla: null, c: null, visto: null,
                                     ya: false }, x);
const dobleClic = (V) => Object.assign(V, { modo: 'auto', filas: null, ancla: null, c: null, ya: V.recentra !== 'ninguno' });
const rueda = (V, [lo, hi], f) => Object.assign(V, { ancla: Math.round((lo + hi) / 2),
                                                     filas: Math.max(8, Math.round((hi - lo + 1) * f)) });
const centro = ([lo, hi]) => (lo + hi) / 2;
const quieto = (a, b, que) => assert.ok(Math.abs(centro(a) - centro(b)) <= 1, `${que}: centro ${centro(a)} -> ${centro(b)}`);

// [los niveles a la vista, las filas que caben, la referencia en cada cuadro]
const PASADO = [[4389, 4626], 260, [4530, 4530, 4530, 4530]];
const VIVO = [[4421, 4621], 260, [4530, 4532, 4531, 4533]];

for (const [nombre, [datos, cy, refs]] of [['pasado', PASADO], ['vivo', VIVO]]) {
  for (const f of [1 / 1.12, 1.12]) {
    test(`${nombre}: doble clic con todo a la vista y rueda ${f > 1 ? 'alejando' : 'acercando'}: el centro, quieto`, () => {
      const V = nueva({ filas: 40, ancla: 4450 });
      const en = (i) => Mp.encuadreDe(V, datos, datos, cy, 4500, refs[i]);
      en(0);
      dobleClic(V);
      const a = en(1);
      assert.deepStrictEqual(a, datos); // todo cabe: el doble clic lo ensena todo
      rueda(V, a, f);
      const b = en(2);
      quieto(a, b, 'primera rueda');
      if (f < 1) assert.ok(b[1] - b[0] < a[1] - a[0]); // y la rueda si escala
      rueda(V, b, 1 / 1.12); // acercando: con la vista entera alejar no la cambia
      quieto(b, en(3), 'segunda rueda');
    });
  }
}

test('el menu «recentra» con filas pedidas y todo dentro (la otra rama donde todo cabe) tampoco lo deja pendiente', () => {
  const V = nueva({ filas: 250, ancla: 4500, ya: true });
  const en = () => Mp.encuadreDe(V, [4400, 4600], [4300, 4700], 260, 4500, 4590);
  const a = en();
  rueda(V, a, 0.6);
  quieto(a, en(), 'rueda');
  assert.strictEqual(V.ya, false);
});

test('el borde: con una fila mas de las que caben el doble clic SI salta a la referencia, y una sola vez', () => {
  for (const [cy, sale] of [[202, [4400, 4600]], [201, [4400, 4600]], [200, [4401, 4600]]]) { // 201 niveles a la vista
    const V = dobleClic(nueva({}));
    assert.deepStrictEqual(Mp.encuadreDe(V, [4400, 4600], [4400, 4600], cy, 4450, 4599), sale, String(cy));
    assert.strictEqual(V.ya, false, String(cy));
  }
  // sin referencia (ninguna columna con libro a la vista) tampoco queda pendiente
  const V = dobleClic(nueva({}));
  Mp.encuadreDe(V, [4400, 4600], [4400, 4600], 300, 4450, null);
  assert.strictEqual(V.ya, false);
});
