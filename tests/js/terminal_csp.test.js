'use strict';

const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { RAIZ } = require('./harness');

test('CSP de la terminal: solo hojas y scripts externos de /static/; los de producción se reusan sin copiar', () => {
  const base = '/static/terminal/';
  const hojas = ['terminal.css', 'terminal-escalera.css'].map(f => base + f);
  // La escalera reusa estos cuatro ficheros de producción: se cargan de su sitio, delante de los de la terminal.
  const reusados = ['mesa/mesa-datos.js', 'flujo/flujo-calculo.js', 'libro/libro-calculo.js', 'libro/libro-escalera.js']
    .map(f => '/static/' + f);
  const scripts = ['og', 'capa', 'libro', 'escalera'].map(id => base + 'terminal-' + id + '.js');
  const pagina = '/static/terminal.html';
  for (const fichero of reusados) assert.ok(fs.statSync(path.join(RAIZ, fichero)).isFile(), fichero);
  for (const fichero of [pagina, ...hojas, ...scripts]) {
    let fuente = fs.readFileSync(path.join(RAIZ, fichero), 'utf8');
    // Los comentarios de la página y de la hoja explican la CSP con ejemplos de etiquetas.
    if (fichero === pagina) {
      fuente = fuente.replace(/<!--[\s\S]*?-->/g, '');
      const enlaces = [...fuente.matchAll(/<link\b[^>]*rel="stylesheet"[^>]*>/gi)];
      assert.deepEqual(enlaces.map(m => m[0].match(/href="([^"]+)"/)?.[1]), hojas);
      const externos = /<script\s+src="([^"]+)"\s*>\s*<\/script>/gi;
      assert.deepEqual([...fuente.matchAll(externos)].map(m => m[1]), [...reusados, ...scripts]);
      fuente = fuente.replace(externos, '');
    }
    if (hojas.includes(fichero)) fuente = fuente.replace(/\/\*[\s\S]*?\*\//g, '');
    assert.doesNotMatch(fuente, /<(?:script|style)\b|\s(?:on\w+|style)\s*=/i, fichero);
  }
});
