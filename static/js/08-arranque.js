'use strict';
// stream, navegacion, analizador y boot
// Trozo 8 de 11 del panel. Sale de static/app.js SIN TOCAR UNA LINEA DE LOGICA
// (FASE 2, 2026-09-13): lineas 1860-2028 del fichero original.
// El orden de los <script defer> de index.html ES el orden de este fichero: no se
// reordena nada, porque en scripts clasicos un `const` de primer nivel solo existe a
// partir del script que lo declara.
// EL DIRECTO (/api/stream). El servidor manda un mensaje cada 3 s aunque no haya nada nuevo: vivo es que LLEGO un mensaje,
// no que la conexion abriera, y DIRECTO_MUDO_S son diez seguidos sin llegar (el mismo limite que la edad de las pastillas).
// Un EventSource cuya respuesta no es 200 se queda en readyState 2 y el navegador no lo intenta mas: se abre otro aqui tras
// una espera de 30 s que se dobla hasta 5 min, con hasta un cuarto mas al azar para que cuatro pestañas no vayan a la vez.
const DIRECTO_MUDO_S = 30;
const DIRECTO_ESPERA_S = 30;
const DIRECTO_ESPERA_TOPE_S = 240; // con el cuarto al azar, 300
// oidoAt: ultimo mensaje (o desde cuando se espera el primero); senalAt: ultima señal de ESTA conexion, sea o no un mensaje
state.directo = { oidoAt: null, senalAt: null, fallos: 0, reintento: null };
const segundosDesde = t => Math.round((Date.now() - t) / 1000);
function sueltaDirecto() {
  if (state.directo.reintento !== null) clearTimeout(state.directo.reintento);
  state.directo.reintento = null;
  if (state.source) state.source.close();
  state.source = null;
}
function connectStream() {
  sueltaDirecto();
  const d = state.directo;
  const source = new EventSource('/api/stream');
  state.source = source;
  d.senalAt = Date.now();
  if (d.oidoAt === null) d.oidoAt = d.senalAt;
  const señal = () => { if (state.source === source) d.senalAt = Date.now(); };
  source.onopen = señal;
  // El servidor sigue ahi pero no pudo leer la base: no hay cifras (no cuenta como vivo) y abrir otra no lo arregla.
  source.addEventListener?.('status', señal);
  source.onerror = () => {
    if (state.source !== source) return;
    setConnection({ directo: 'muerto' });
    if (source.readyState === 2) reintentaDirecto(); // en 0 lo reintenta el navegador
  };
  source.onmessage = event => {
    if (state.source !== source) return;
    señal();
    try {
      const payload = JSON.parse(event.data);
      d.oidoAt = Date.now();
      d.fallos = 0;
      setConnection({ directo: 'vivo' });
      pintaDirecto(payload);
    } catch (error) { console.error(error); }
  };
}
function reintentaDirecto() {
  sueltaDirecto();
  const d = state.directo;
  const espera = Math.min(DIRECTO_ESPERA_S * 2 ** d.fallos, DIRECTO_ESPERA_TOPE_S) * (1 + Math.random() / 4);
  d.fallos += 1;
  d.reintento = setTimeout(() => {
    d.reintento = null;
    if (!document.hidden) connectStream(); // oculta no lo intenta: lo hara al volver a verse
  }, espera * 1000);
}
// Cada segundo, con el reloj y no con los mensajes: la edad de las pastillas y si el directo se ha callado.
function vigilaDirecto() {
  pintaEdades();
  const d = state.directo;
  if (segundosDesde(d.oidoAt) > DIRECTO_MUDO_S) setConnection({ directo: 'muerto' });
  // Abierta y muda: puede ser una conexion cortada de la que el navegador no se entera. Se cambia por otra.
  if (state.source && state.source.readyState === 1 && segundosDesde(d.senalAt) > DIRECTO_MUDO_S) reintentaDirecto();
}
// Y si el sondeo ha dejado de traer noticias: un refresco cada 15 s y 35 s de plazo son 50 sin que nada vaya mal.
const SONDEO_MUDO_S = 60;
function vigilaSondeo() {
  if (segundosDesde(state.saludAt) > SONDEO_MUDO_S) setConnection({ muda: state.saludAt });
}
function arrancaDirecto() {
  state.saludAt = Date.now();
  connectStream();
  setInterval(vigilaDirecto, 1000);
  setInterval(vigilaSondeo, 1000);
  document.addEventListener('visibilitychange', () => {
    if (document.hidden) return;
    vigilaDirecto();
    if (!state.source) connectStream();
  });
}
function pintaDirecto(payload) {
  const asset = state.symbol.split('USDT')[0];
  const full = state.symbol;
  const row = (payload.rows || []).find(item => item.symbol === asset);
  const scalp = (payload.scalp || []).find(item => item.symbol === full);
  const book = (payload.books || []).find(item => item.symbol === full);
  if (row && row.last_px) { $('live-price').textContent = `Px ${money(row.last_px, 2)}`; }
  if (scalp) {
    $('live-delta').textContent = `Fut Δ5s ${money(scalp.fut_delta_5s)}`;
    $('live-delta').className = `live-pill ${signClass(scalp.fut_delta_5s)}`;
  } else if (row) {
    $('live-delta').textContent = `Spot Δ5s ${money(row.delta_5s)}`;
    $('live-delta').className = `live-pill ${signClass(row.delta_5s)}`;
  }
  if (book) {
    $('live-book').textContent = `Book ${number(book.imbalance_l5, 2)} · ${number(book.spread_bps, 2)}bps`;
    $('live-book').className = `live-pill ${signClass((asNumber(book.imbalance_l5) || .5) - .5)}`;
  }
  state.streamAt = state.streamAt || {};
  for (const [id, hay] of [['live-price', row && row.last_px], ['live-delta', scalp || row], ['live-book', book]]) {
    if (hay) state.streamAt[id] = Date.now();
  }
  pintaEdades();
}
// Una cifra que nunca llego no tiene hora: se queda en «—», sin edad.
function pintaEdades() {
  for (const [id, at] of Object.entries(state.streamAt || {})) {
    const s = segundosDesde(at);
    const n = $(id);
    if (s <= 30 || n.textContent === '—') continue;
    n.textContent = n.textContent.replace(/ · hace \d+ s$/, '') + ` · hace ${s} s`;
    n.className = 'live-pill neutral';
  }
}
async function selectSymbol(symbol) {
  if (symbol === state.symbol) return;
  state.symbol = symbol;
  state.viewLoadedAt = {};
  state.lastContextAt = 0;
  // Los veredictos de zona y rango son de unos precios concretos: al cambiar de activo dejan
  // de significar nada y mantenerlos en pantalla los atribuiria al simbolo equivocado.
  clearZone();
  clearRange();
  clearBreakout();
  releaseAnalyzerInputs();
  state.trend = {};
  state.tfProfile = {};
  state.swing = {};
  state.structureDetail = {};
  state.wyckoff = {};
  state.externalMacro = {};
  state.daily = { rows: [] };
  state.priceBars = [];
  setPriceMode('intraday');
  renderTabs();
  clearSymbolView();
  await refreshOverview(true);
  await loadSection(state.activeSection, true);
}
// Seccion a la que cae cualquier destino desconocido. Es la PRIMERA de la navegacion real
// del HTML, no un id heredado: 'overview' no existe desde la reorganizacion en 8 pestanas,
// asi que un hash invalido dejaba las 8 secciones ocultas y la pagina en blanco.
const FALLBACK_SECTION = 'mesa';
function initSectionNav() {
  const links = [...document.querySelectorAll('.section-links a')];
  const sections = links.map(link => $(link.hash.slice(1))).filter(Boolean);
  const valid = new Set(sections.map(section => section.id));
  // Si por lo que sea 'mesa' no existiera, se usa la primera seccion realmente presente:
  // el fallback nunca puede ser un id que no este en el documento.
  const fallback = valid.has(FALLBACK_SECTION) ? FALLBACK_SECTION : (sections[0] || {}).id;
  const initial = location.hash.slice(1);
  state.activeSection = valid.has(initial) ? initial : fallback;
  const show = async (id, updateHash = true) => {
    if (!valid.has(id)) id = fallback;
    state.activeSection = id;
    for (const section of sections) section.hidden = section.id !== id;
    for (const link of links) {
      const active = link.hash === `#${id}`;
      link.classList.toggle('active', active);
      if (active) link.setAttribute('aria-current', 'page');
      else link.removeAttribute('aria-current');
    }
    if (updateHash && location.hash !== `#${id}`) history.pushState(null, '', `#${id}`);
    window.scrollTo({ top: 0, behavior: 'auto' });
    await loadSection(id);
  };
  for (const link of links) link.addEventListener('click', event => {
    event.preventDefault();
    show(link.hash.slice(1));
  });
  document.addEventListener('click', event => {
    const link = event.target.closest && event.target.closest('.horizon-link');
    if (!link) return;
    event.preventDefault();
    show(link.hash.slice(1));
  });
  window.addEventListener('popstate', () => {
    show(location.hash.slice(1), false);
  });
  for (const section of sections) section.hidden = section.id !== state.activeSection;
  for (const link of links) {
    const active = link.hash === `#${state.activeSection}`;
    link.classList.toggle('active', active);
    if (active) link.setAttribute('aria-current', 'page');
    else link.removeAttribute('aria-current');
  }
  state.showSection = show;
}
// Los tres analizadores comparten panel: eran tres tarjetas casi vacias apiladas.
const ANALYZER_TABS = [['zone', 'analyzer-tab-zone', 'analyzer-zone'], ['range', 'analyzer-tab-range', 'analyzer-range'], ['breakout', 'analyzer-tab-breakout', 'analyzer-breakout'], ['tramo', 'analyzer-tab-tramo', 'analyzer-tramo']];
const ANALYZER_INPUTS = ['zone-low', 'zone-high', 'range-low', 'range-high', 'range-start', 'range-end', 'breakout-level', 'tramo-desde', 'tramo-hasta'];
function showAnalyzer(key) {
  for (const [name, tabId, paneId] of ANALYZER_TABS) {
    const tab = $(tabId);
    const pane = $(paneId);
    const active = name === key;
    if (tab) { tab.classList.toggle('active', active); tab.setAttribute('aria-selected', active ? 'true' : 'false'); }
    if (pane) pane.hidden = !active;
  }
}
function initAnalyzer() {
  for (const [name, tabId] of ANALYZER_TABS) {
    const tab = $(tabId);
    if (tab) tab.addEventListener('click', () => showAnalyzer(name));
  }
  // Un valor escrito a mano deja de ser recargable: solo se repone lo que puso el panel.
  for (const id of ANALYZER_INPUTS) {
    const input = $(id);
    if (input) input.addEventListener('input', () => { delete input.dataset.auto; });
  }
}
// Un precio de BTC escrito a mano no significa nada en SOL: al cambiar de activo todo
// vuelve a ser recargable y la siguiente precarga lo sustituye.
function releaseAnalyzerInputs() {
  for (const id of ANALYZER_INPUTS) {
    const input = $(id);
    if (input) input.dataset.auto = '1';
  }
}
function presetInput(id, value) {
  const input = $(id);
  if (!input || value === null || value === undefined || value === '') return;
  if (input.value !== '' && input.dataset.auto !== '1') return;
  input.value = typeof value === 'number' ? String(Number(value.toFixed(value >= 1000 ? 2 : 4))) : value;
  input.dataset.auto = '1';
}
// Precarga con lo que el propio dashboard ya detecto: zona activa o soporte mas cercano,
// rango de Wyckoff con sus fechas y la resistencia como nivel de ruptura.
function presetAnalyzer(barriers, wyckoff) {
  const zone = (barriers || {}).active_zone || (barriers || {}).nearest_support;
  if (zone) { presetInput('zone-low', asNumber(zone.low)); presetInput('zone-high', asNumber(zone.high)); }
  const range = (wyckoff || {}).range;
  if (range && range.available !== false) {
    presetInput('range-low', asNumber(range.low));
    presetInput('range-high', asNumber(range.high));
    presetInput('range-start', range.from);
    presetInput('range-end', range.to);
  }
  const resistance = (barriers || {}).nearest_resistance;
  if (resistance) presetInput('breakout-level', asNumber(resistance.low));
}
async function boot() {
  try {
    const zona = zonaDelNavegador();
    $('zona-horaria').textContent = `Horas de tu navegador, ${zona}${zona === 'UTC' ? '' : ', salvo donde dice UTC'}.`;
    initCharts();
    initSectionNav();
    const zoneForm = $('zone-form');
    if (zoneForm) zoneForm.addEventListener('submit', event => { submitZone(event).catch(error => console.error(error)); });
    const rangeForm = $('range-form');
    if (rangeForm) rangeForm.addEventListener('submit', event => { submitRange(event).catch(error => console.error(error)); });
    const tramoForm = $('tramo-form');
    if (tramoForm) tramoForm.addEventListener('submit', event => { submitTramo(event).catch(error => console.error(error)); });
    const breakoutForm = $('breakout-form');
    if (breakoutForm) breakoutForm.addEventListener('submit', event => { submitBreakout(event).catch(error => console.error(error)); });
    initAnalyzer();
    initDeltaProfile();
    const intradayMode = $('price-mode-intraday');
    if (intradayMode) intradayMode.addEventListener('click', () => setPriceMode('intraday'));
    const wyckoffMode = $('price-mode-wyckoff');
    if (wyckoffMode) {
      wyckoffMode.disabled = true;
      wyckoffMode.addEventListener('click', () => setPriceMode('wyckoff'));
    }
    initTradingProfile();
    initHypothesis();
    initDiffToggle();
    state.symbols = await api('/api/symbols');
    if (state.symbols.length && !state.symbols.some(s => s.symbol === state.symbol)) state.symbol = state.symbols[0].symbol;
    renderTabs();
    arrancaDirecto();
    await refreshOverview(true);
    await loadSection(state.activeSection, true);
    state.refreshTimer = window.setInterval(() => {
      refreshOverview().catch(error => console.error(error));
      loadSection(state.activeSection).catch(error => console.error(error));
    }, 15000);
  } catch (error) {
    console.error(error);
    setConnection({ fallo: 'Error de inicialización' });
  };
}
document.addEventListener('DOMContentLoaded', boot);

