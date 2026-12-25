'use strict';
// como se piden los datos: api/maybe/pedir y el SOBRE
// Trozo 2 de 11 del panel. Sale de static/app.js SIN TOCAR UNA LINEA DE LOGICA
// (FASE 2, 2026-09-13): lineas 161-235 del fichero original.
// El orden de los <script defer> de index.html ES el orden de este fichero: no se
// reordena nada, porque en scripts clasicos un `const` de primer nivel solo existe a
// partir del script que lo declara.
// UNA PETICION TIENE UN PLAZO (CAB-1). Sin el, la que se queda colgada -la red de un telefono que cambia de antena- no falla nunca:
// su refresco no acaba y lo de antes sigue en pantalla. nginx corta a los 30 s, asi que a los 35 ya no va a llegar nada. Vencido es
// un fallo como los demas: se apunta, se dice, y el refresco siguiente la vuelve a pedir.
const PLAZO_S = 35;
function conPlazo(opciones) {
  return typeof AbortSignal !== 'undefined' && AbortSignal.timeout ? { ...opciones, signal: AbortSignal.timeout(PLAZO_S * 1000) } : opciones;
}
async function api(path) {
  const response = await fetch(path, conPlazo({ headers: { Accept: 'application/json' }, cache: 'no-store' }));
  if (!response.ok) { const text = await response.text(); console.error('API_ERROR', path, response.status, text.slice(0, 500)); throw new Error(`${response.status} ${path}`); }
  return response.json();
}
// Un endpoint caido y un endpoint sin datos NO son lo mismo. Antes ambos devolvian el
// fallback vacio y el operador leia "sin datos" ante un 500 de la API o un Postgres caido.
// Ahora el error se conserva en state.errors y la barra global lo muestra.
// Una ruta que se pide «desde hace un dia» lleva otra hora en cada URL: su fallo es el mismo, y al contestar se va. Devuelve desde cuando.
function sueltaError(path) {
  const ruta = p => p.replace(/&(?:desde|hasta)=[^&]*/g, '');
  const suyos = Object.keys(state.errors || {}).filter(k => ruta(k) === ruta(path));
  const desde = suyos.length ? Math.min(...suyos.map(k => state.errors[k].desde || Infinity)) : null;
  for (const k of suyos) delete state.errors[k];
  return Number.isFinite(desde) ? desde : null;
}
async function maybe(path, fallback) {
  try {
    const result = await api(path);
    sueltaError(path);
    return result;
  } catch (error) {
    if (state.errors) {
      const at = Date.now();
      const message = error && error.name === 'TimeoutError' ? `sin respuesta en ${PLAZO_S} s` : String(error && error.message || error);
      const desde = sueltaError(path) || at; // el primero de los seguidos
      state.errors[path] = { message, at, desde };
    }
    console.error('endpoint fallo', path, error);
    return fallback;
  }
}
// EL SOBRE, UNA VEZ POR REFRESCO. Se comparte entre refreshOverview y loadView: si dos
// pestanas lo piden a la vez, la segunda espera a la promesa de la primera en vez de abrir
// otra peticion. Sin esto, "una vez por refresco" seria "una vez por pestana".
async function pedirSobre(q, force = false) {
  if (state.sobreDe !== q) {
    state.sobreDe = q; // otro activo: ni la foto ni la peticion en vuelo del anterior valen
    state.sobre = null;
    state.sobrePendiente = null;
  }
  if (!force && state.sobre && Date.now() - state.sobreAt < 15000) return state.sobre;
  if (state.sobrePendiente) return state.sobrePendiente;
  state.sobrePendiente = maybe(`/api/ai/context?symbol=${q}`, null).then(res => {
    if (state.sobreDe !== q) return null; // llego tarde, de otro activo
    if (res) { state.sobre = res; state.sobreAt = Date.now(); }
    state.sobrePendiente = null;
    pintarEdadFoto();
    return state.sobre;
  });
  return state.sobrePendiente;
}
// LA EDAD, UNA, Y LA DEL DATO MAS VIEJO DE LOS IMPRESCINDIBLES: la foto de metricas, sus dos cierres (precio y OI, funding
// y liquidaciones) y el libro combinado. Era la edad de la RESPUESTA: con la ingesta parada seguia en verde a 5 s.
// Devuelve [nombre, segundos o null] del peor; uno que falta gana a cualquiera, porque no se sabe cuanto tiene.
function datoMasViejo(sobre, ahora) {
  const hace = v => { const t = Date.parse(v || ''); return Number.isFinite(t) ? Math.max(0, Math.round((ahora - t) / 1000)) : null; };
  const foto = sobre.snapshot || {};
  const respuesta = hace(sobre.generated_at);
  const libro = asNumber((sobre.data_confidence || {}).combined_book_lag_seconds);
  const piezas = [
    ['la foto de métricas', hace(foto.ts)],
    ['el cierre de precio', hace(foto.price_cutoff_at)],
    ['el cierre de OI, funding y liquidaciones', hace(foto.metrics_cutoff_at)],
    ['el libro combinado', libro === null || respuesta === null ? null : Math.round(libro) + respuesta],
  ];
  return piezas.find(p => p[1] === null) || piezas.reduce((a, b) => (b[1] > a[1] ? b : a));
}
function pintarEdadFoto() {
  const pill = $('foto-edad');
  if (!pill) return;
  const gen = state.sobre && state.sobre.generated_at;
  if (!gen) { pill.textContent = 'Foto —'; pill.className = 'live-pill'; pill.title = 'No se pudo leer /api/ai/context'; return; }
  const seg = Math.max(0, Math.round((Date.now() - Date.parse(gen)) / 1000));
  const [cual, edad] = datoMasViejo(state.sobre, Date.now());
  // Si cada dato esta en su limite lo juzga el servidor (data_quality, la regla de healthz): aqui no hay otra tabla.
  const colectores = (state.sobre.data_quality || {}).collectors || {};
  const parados = ['ingest', 'ws', 'scalp'].filter(c => (colectores[c] || {}).status !== 'ok');
  pill.textContent = edad === null ? 'Foto sin dato' : `Foto ${edad < 90 ? `${edad}s` : `${Math.round(edad / 60)}min`}`;
  pill.className = `live-pill ${edad === null || parados.length || seg > 300 ? 'negative' : seg <= 90 ? 'positive' : 'neutral'}`;
  pill.title = `${edad === null ? `Falta ${cual}` : `Lo más viejo: ${cual}, hace ${edad} s`}. `
    + (parados.length ? `Colectores que no laten bien: ${parados.join(', ')}. ` : '')
    + `La respuesta es de hace ${seg} s (${gen}). UNA edad para todas las tarjetas FOTO.`;
}
// Lee una seccion del sobre. `fallback` es el MISMO que usaba la llamada suelta que
// sustituye, para que la tarjeta no distinga entre "no hubo sobre" y "no hubo ruta".
function delSobre(clave, fallback) {
  const s = state.sobreDe === encodeURIComponent(state.symbol) ? state.sobre : null;
  if (!s || s[clave] === undefined || s[clave] === null) return fallback;
  return s[clave];
}
// LOS DOS ADAPTADORES, y solo dos. El sobre trae el MISMO dato con otro envase; el envase
// se traduce aqui y NINGUNA funcion de pintado cambia, que es lo que garantiza que no se
// pierde un campo. Medido campo a campo el 2026-09-11 contra las rutas servidas.
function sobreConfianza(fallback) {
  const d = delSobre('data_confidence', null);
  return d ? { rows: [d] } : fallback;   // la ruta envuelve en rows[]; el sobre da la fila
}
function sobreOrderbook(fallback) {
  const ob = delSobre('orderbook', null);
  if (!ob) return fallback;
  // la ruta da rows[] por exchange; el sobre da una clave por exchange + freshness
  const rows = Object.keys(ob).filter(k => k !== 'freshness').map(k => ob[k]);
  // una bolsa sin fila viene en null: pintarla reventaba la seccion entera del libro
  return { rows: rows.filter(Boolean), freshness: ob.freshness, symbol: state.symbol };
}
function lastEndpointError() {
  const entries = Object.entries(state.errors || {});
  if (!entries.length) return null;
  entries.sort((a, b) => b[1].at - a[1].at);
  return { path: entries[0][0], ...entries[0][1], count: entries.length };
}

