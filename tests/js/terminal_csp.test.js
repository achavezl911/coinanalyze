'use strict';

const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { RAIZ } = require('./harness');

test('CSP de la terminal: solo hojas y scripts externos de /static/terminal/', () => {
  const base = '/static/terminal/';
  const css = base + 'terminal.css';
  const scripts = ['og', 'capa', 'libro'].map(id => base + 'terminal-' + id + '.js');
  const pagina = '/static/terminal.html';
  for (const fichero of [pagina, css, ...scripts]) {
    let fuente = fs.readFileSync(path.join(RAIZ, fichero), 'utf8');
    // Los comentarios de la página y de la hoja explican la CSP con ejemplos de etiquetas.
    if (fichero === pagina) {
      fuente = fuente.replace(/<!--[\s\S]*?-->/g, '');
      const enlaces = [...fuente.matchAll(/<link\b[^>]*rel="stylesheet"[^>]*>/gi)];
      assert.deepEqual(enlaces.map(m => m[0].match(/href="([^"]+)"/)?.[1]), [css]);
      const externos = /<script\s+src="([^"]+)"\s*>\s*<\/script>/gi;
      assert.deepEqual([...fuente.matchAll(externos)].map(m => m[1]), scripts);
      fuente = fuente.replace(externos, '');
    }
    if (fichero === css) fuente = fuente.replace(/\/\*[\s\S]*?\*\//g, '');
    assert.doesNotMatch(fuente, /<(?:script|style)\b|\s(?:on\w+|style)\s*=/i, fichero);
  }
});
