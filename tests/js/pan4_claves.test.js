'use strict';
// PAN-4 (hallazgos 9 y 17): cada pagina, arrancada de verdad, contra la forma que hoy sirve cada ruta. La lista de abajo
// es EXACTA: una clave de mas es un panel que lee lo que nadie da, y una de menos, un permiso que ya sobra.
const test = require('node:test');
const assert = require('node:assert');
const { lee, ficherosDe, FORMAS } = require('./claves-paginas.js');

const OPCIONALES = [
  // DECIDE solo pone `venue` y `rotulo_instante` en los campos que los tienen; la mesa pregunta por los dos en todos.
  [/^mesa\/decide\.decide\..+\.(venue|rotulo_instante)$/, 'campo opcional del sobre de DECIDE'],
  [/^mesa\/decide\.lectura_scalp$/, 'solo viene con el perfil scalp y lectura guardada'],
  [/^mesa\/entradas\..+\.disparados\[\]\.resultado\.(a_favor|bps_netos|excursion|precio_salida|r_neto|t2|t3)$/,
    'el resultado de una entrada abierta no los trae todavia'],
  [/^mesa\/entradas\.marco\.cuentas\[\]\.resueltos_motivo$/, 'solo cuando la cuenta no se puede dar'],
  [/^signals\/replay\.frames\[\]\.evidence\.(state|confidence)$/, 'el marco es un JSON guardado; el banco siembra uno de juguete'],
  [/^carry\/matriz\.oi_por_dia\[\]\.valores\..+\.pct_8h$/, 'la celda sirve a OI y a funding y mira las dos claves'],
  [/^dashboard\/state\.(market_memory|signal_base_rate)\./, 'el banco no tiene historia para esos dos bloques'],
  [/^desk\/state\.components\.profile\.layers\.(ejecucion|entrada)$/, 'capas que dependen del perfil'],
  [/^desk\/state\.components\.reference_levels\.previous_day\.duracion_min$/, 'solo en los niveles que son una sesion corta'],
  [/^scalp\/signals\.since$/, 'la ruta no lo sirve y la nota se pinta sin el'],
  [/^orderflow\/footprint\.paso_auto$/, 'solo viene cuando la ruta elige el paso'],
  [/^orderflow\/grandes-ahora\.(dato_desde|desde|etiqueta_fuerte|falta_dato|horas_sin_dato|paso)$/, 'cabeceras de otras rutas en la misma plantilla (PAN-3)'],
];
const SECCIONES = ['coste', 'flujo', 'liquidez', 'estructura', 'derivados', 'calidad', 'replay', 'contexto'];
const todas = async (evalua, cala) => {
  for (const s of SECCIONES) { await evalua(`loadSection('${s}', true).catch((e) => console.error(e))`); await cala(); }
};
const PAGINAS = [
  ...['#scalp/BTC', '#swing/BTC', '#largo/BTC', '#scalp/BTC/status', '#scalp/BTC/entradas'].map((h) => ['mesa.html', h]),
  ['index.html', '', todas], ['flujo.html', ''], ['libro.html', ''], ['terminal.html', ''], ['espacio.html', ''],
];
const usadas = new Set();

for (const [html, hash, tras] of PAGINAS) {
  test(`${html}${hash}: ninguna clave que su ruta no de`, async () => {
    const r = await lee(ficherosDe(html), { hash, tras });
    // espacio.html solo pide tras elegir; si un dia pide al abrir, entra en la cuenta
    assert.equal(r.rutas.length > 0, html !== 'espacio.html', 'una pagina que no pide nada no prueba nada');
    const sin = r.faltan.filter((k) => {
      const regla = OPCIONALES.find(([re]) => re.test(k));
      if (regla) usadas.add(regla);
      return !regla;
    });
    assert.deepEqual(sin, []);
  });
}

test('ningun permiso de la lista sobra', () => {
  assert.deepEqual(OPCIONALES.filter((x) => !usadas.has(x)).map(([re, por]) => `${re} ${por}`), []);
});

test('CONTROL: si la ruta deja de dar una clave que la pagina lee, se ve', async () => {
  const formas = structuredClone(FORMAS);
  const forma = formas['signals/replay'].con_dato;
  const clave = Object.keys(forma).find((k) => /(^|,)frames\??(,|$)/.test(k));
  forma[clave.replace('frames', 'rows')] = forma[clave];
  delete forma[clave];
  const r = await lee(ficherosDe('mesa.html'), { hash: '#scalp/BTC', formas });
  assert.ok(r.faltan.includes('signals/replay.frames'), r.faltan.join(' '));
});
