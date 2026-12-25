'use strict';
// CAB-1 · OJO9 N9: la mesa a 360 px media 1.165 de ancho. Lo que se ve se midio en Firefox a 360, 768 y 1.440 px; aqui, que las
// reglas que lo hacen siguen donde estaban: solo en estrecho, y en ancho las de siempre.
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');

const css = fs.readFileSync(path.join(__dirname, '../../static/mesa/mesa.css'), 'utf8').replace(/\/\*[\s\S]*?\*\//g, '');
const MEDIA = /@media \(max-width: (\d+)px\) \{([\s\S]*?)\n\}/g;
const bloques = [...css.matchAll(MEDIA)].map(m => [Number(m[1]), m[2].replace(/\s+/g, ' ')]);
const ancho = css.replace(MEDIA, '').replace(/\s+/g, ' ');

test('en estrecho: una columna, la tabla se desliza en su caja y la cabecera parte linea', () => {
  const regla = (selector, dice, px = 768) => bloques.some(([hasta, b]) => hasta >= px && new RegExp(`${selector}[^{}]*\\{[^}]*${dice}`).test(b));
  assert.ok(regla('\\.grid-3', 'grid-template-columns: minmax\\(0, 1fr\\)'));
  assert.ok(regla('table\\.rejilla', 'overflow-x: auto'));
  assert.ok(regla('\\.cabecera', 'flex-wrap: wrap'));
  assert.ok(regla('#decide', 'minmax\\(0, 1fr\\)', 360));
  assert.ok(regla('\\.marca-instante', 'display: block; width: fit-content', 360));
  assert.ok(regla('\\.resumen-4', 'repeat\\(2, minmax\\(0, 1fr\\)\\)', 360));
});

test('CONTROL: a 1.440 px no entra ninguna de esas reglas y las de siempre siguen', () => {
  assert.ok(bloques.length && bloques.every(([hasta]) => hasta < 1440));
  assert.match(ancho, /\.grid-3 \{ display: grid; grid-template-columns: 1\.3fr 1fr 1fr;/);
  assert.match(ancho, /table\.rejilla td \{[^}]*white-space: nowrap;/);
});
