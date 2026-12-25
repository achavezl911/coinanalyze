'use strict';
// Saca una funcion de un guion clasico de pagina (static/**) tal cual esta escrita y la evalua en un entorno dado.
const fs = require('fs');
const path = require('path');
const lee = (r) => fs.readFileSync(path.join(__dirname, '../../static', r), 'utf8');

function funcion(src, nombre) {
  const m = new RegExp('^ *(async )?function ' + nombre + '\\(', 'm').exec(src);
  if (!m) throw new Error('no esta la funcion ' + nombre);
  let hondo = 0;
  for (let i = src.indexOf('{', src.indexOf(')', m.index)); i < src.length; i++) {
    const ch = src[i];
    if (ch === '/' && src[i + 1] === '/') { i = src.indexOf('\n', i); continue; }
    if (ch === '/' && src[i + 1] === '*') { i = src.indexOf('*/', i) + 1; continue; }
    if (ch === "'" || ch === '"' || ch === '`') { for (i++; src[i] !== ch; i++) if (src[i] === '\\') i++; continue; }
    if (ch === '{') hondo++;
    if (ch === '}' && --hondo === 0) return src.slice(m.index, i + 1).trim();
  }
  throw new Error('sin cierre ' + nombre);
}

const entorno = (o) => new Proxy(o, { has: () => true, get: (t, k) => (k in t ? t[k] : globalThis[k]),
                                      set: (t, k, v) => { t[k] = v; return true; } });
// Las funciones `nombres` de `src`, vivas dentro de `env` (se ven unas a otras y comparten sus variables).
function monta(src, nombres, env) {
  const e = entorno(env);
  nombres.forEach((n) => { env[n] = new Function('__e', 'with (__e) { return (' + funcion(src, n) + '); }')(e); });
  return env;
}
module.exports = { lee, funcion, monta };
