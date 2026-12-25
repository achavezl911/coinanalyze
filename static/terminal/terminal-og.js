'use strict';
(function () {
/* TERMINAL · Órdenes grandes, cableada al backend (PR-3a)
 * ---------------------------------------------------------------------------
 * Misma pantalla que la maqueta (Ahora / Zona / Spot), pero los datos salen de
 *   GET /api/orderflow/grandes-ahora?symbol=
 *   GET /api/orderflow/grandes-zona?symbol&desde&hasta&paso
 *   GET /api/orderflow/grandes-spot?symbol&horas=24
 * Solo lectura. Una sola ruta por pestana activa; cache en memoria (ahora 60 s, el resto 300 s).
 * Reglas de pantalla: cada dato lleva su edad y su estado; un dato ausente es FALTA DATO,
 * nunca 0; sin color de direccion; umbral SIN CALIBRAR tal como lo declara el backend.
 */

const ACTIVOS = ['BTC', 'ETH', 'SOL'];
// Paso de precio de la zona por activo (eleccion de pantalla, para ~50-100 filas; el API acepta otros).
const PASO = { BTC: 500, ETH: 20, SOL: 1 };
const TTL = { ahora: 60, zona: 300, spot: 300 };
const SECCIONES = [
  { id: 'ahora', texto: 'Ahora', titulo: 'Ahora · 5, 15 y 60 min' },
  { id: 'zona', texto: 'Zona', titulo: 'Zona · por nivel de precio, 24 h' },
  { id: 'spot', texto: 'Spot', titulo: 'Spot · por hora y venue, 24 h' },
];
const VENUES = { binance_spot: 'Binance', bybit_spot: 'Bybit', okx_spot: 'OKX', coinbase_spot: 'Coinbase' };

const estado = { activo: 'BTC', seccion: 'ahora', cache: {}, cargando: {} };

const ahoraS = () => Date.now() / 1000;
const esc = (x) => String(x == null ? '' : x).replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const n = (x) => (x == null || x === '' ? NaN : Number(x));
const num = (v, d = 2) => (v == null || !isFinite(v) ? '—' : v.toLocaleString('en-US', { maximumFractionDigits: d, minimumFractionDigits: d }));
const short = (v) => (v == null || !isFinite(v) ? '—' : Math.abs(v) >= 1e9 ? num(v / 1e9) + 'B' : Math.abs(v) >= 1e6 ? num(v / 1e6) + 'M' : Math.abs(v) >= 1000 ? num(v / 1000, 1) + 'K' : num(v));
const plano = (v) => (v == null || !isFinite(v) ? '—' : (v > 0 ? '+' : v < 0 ? '−' : '') + short(Math.abs(v)));
const pc = (x) => (x == null ? '—' : num(n(x)) + ' %');
// ISO UTC -> 'MM-DD HH:MM' en CDMX (UTC-6, sin horario de verano)
const hh = (iso) => {
  const t = Date.parse(iso);
  return isFinite(t) ? new Date(t - 6 * 3600e3).toISOString().slice(5, 16).replace('T', ' ') : '—';
};
const edadTxt = (s) => (s == null || !isFinite(s) ? 'edad —' : s < 90 ? 'edad ' + Math.round(s) + ' s' : s < 5400 ? 'edad ' + Math.round(s / 60) + ' min' : 'edad ' + num(s / 3600, 1) + ' h');

// ---- capa de datos: el unico sitio que construye una URL --------------------------------
function ruta(id, activo) {
  const q = new URLSearchParams({ symbol: activo });
  if (id === 'zona') {
    const h = new Date(Math.floor(Date.now() / 3600e3) * 3600e3); // hora entera, zona explicita (Z)
    const d = new Date(h.getTime() - 24 * 3600e3);
    q.set('desde', d.toISOString().replace('.000Z', 'Z'));
    q.set('hasta', h.toISOString().replace('.000Z', 'Z'));
    q.set('paso', String(PASO[activo]));
  }
  if (id === 'spot') q.set('horas', '24');
  return '/api/orderflow/grandes-' + id + '?' + q.toString();
}

async function pedir(id, activo) {
  const t0 = ahoraS();
  try {
    const r = await pideOtraVez(ruta(id, activo), { headers: { Accept: 'application/json' }, cache: 'no-store' });
    if (!r.ok) {
      let det = '';
      try { det = (await r.json()).detail || ''; } catch (e) { /* cuerpo no JSON */ }
      return { estado: 'FALTA DATO', datos: null, error: 'HTTP ' + r.status + (det ? ' · ' + (typeof det === 'string' ? det : JSON.stringify(det)) : ''), t: t0 };
    }
    return { estado: 'HECHO', datos: await r.json(), error: null, t: ahoraS() };
  } catch (e) {
    return { estado: 'FALTA DATO', datos: null, error: motivoDeRed(e), t: t0 };
  }
}

async function cargar(id, forzar) {
  const k = estado.activo + '|' + id;
  const c = estado.cache[k];
  if (!forzar && c && ahoraS() - c.t < TTL[id]) return;
  if (estado.cargando[k]) return;
  estado.cargando[k] = true;
  const r = await pedir(id, estado.activo);
  estado.cargando[k] = false;
  // un fallo no borra el ultimo dato bueno: lo conserva y avisa
  estado.cache[k] = r.datos || !c ? r : Object.assign({}, c, { error: r.error, fallo_t: r.t });
  pintar();
}

// ---- pantalla ---------------------------------------------------------------------------
const tabla = (cab, filas) =>
  '<div class="scroll"><table class="sticky"><thead><tr>' + cab.map((x) => '<th>' + x + '</th>').join('') + '</tr></thead><tbody>' +
  filas.map((f) => '<tr>' + f.map((x) => '<td>' + x + '</td>').join('') + '</tr>').join('') + '</tbody></table></div>';
const vacio = (t) => '<div class="empty">' + esc(t) + '</div>';

function vAhora(a) {
  const V = a.ventanas;
  if (!Array.isArray(V) || !V.length || !a.umbrales) return vacio('FALTA DATO: la ruta no trajo ventanas.');
  const un = a.umbrales;
  const ut = (t) => short(n(un[t]?.grande?.usd));
  const um = (t) => short(n(un[t]?.muy_grande?.usd));
  // PAG-1 F6: se pinta el estado que da la ruta. Y una ventana que empieza despues de la ultima operacion que se tiene
  // (edad_s) no tiene un cero: no tiene dato
  const falta = (w, g) => (g?.estado && g.estado !== 'HECHO') || (n(a.edad_s) >= n(w.minutos) * 60 + (n(a.margen_s) || 0));
  const FALTA = '<span class="warn">FALTA DATO</span>';
  const cel = (w, t, k) => {
    const g = w[t]?.[k];
    if (!g || !g.total) return '—';
    if (falta(w, g)) return FALTA;
    return esc(g.total.n) + ' · ' + short(n(g.total.usd)) + ' <span class="mut">(compra ' + short(n(g.compra?.usd)) + ' · venta ' + short(n(g.venta?.usd)) + ')</span>';
  };
  const filas = ['perp', 'spot'].flatMap((t) => {
    const nom = t === 'perp' ? 'Derivados' : 'Spot';
    return [
      [nom + ' · grandes (≥ ' + ut(t) + ')', ...V.map((w) => cel(w, t, 'grande'))],
      [nom + ' · % del volumen', ...V.map((w) => (falta(w, w[t]?.grande) ? FALTA : pc(w[t]?.grande?.total?.pct_volumen)))],
      [nom + ' · muy grandes (≥ ' + um(t) + ')', ...V.map((w) => cel(w, t, 'muy_grande'))],
    ];
  });
  return tabla(['Última ventana', ...V.map((w) => esc(w.minutos) + ' min')], filas);
}

/* PAG-1 (auditoria): la hora que acaba de cerrar aun no lleva marca y no le falta nada: se suma a los ~11 min (medido en
 * 48 h: de 11,0 a 13,4). Hasta HORA_SUMA_S despues de cerrar es «aun sin sumar»; desde ahi, o si es «perdida», FALTA DATO. */
const HORA_SUMA_S = 1200;
const porSumar = (d, x) => x.motivo === 'sin marca' && Date.parse(d.as_of) < Date.parse(x.hora) + 3600e3 + HORA_SUMA_S * 1000;

/* PAG-1 F6: las horas de la ventana que no estan sumadas ({n, de, con, texto, aun}); lo que se ve es de las `con` otras.
 * CAB-1: tambien las de `falta_dato`, los tramos de antes de la primera hora con marca: no salian en la cuenta y pasaban por sumadas. */
function sinSumar(d) {
  const todas = (d.falta_dato || []).flatMap((x) => {
    const ini = Date.parse(x.desde), horas = Math.ceil((Date.parse(x.hasta) - ini) / 3600e3) || 0;
    return Array.from({ length: Math.max(0, horas) }, (_, k) => ({ hora: new Date(ini + k * 3600e3).toISOString(), motivo: 'antes del dato' }));
  }).concat(d.horas_sin_dato || []);
  const xs = todas.filter((x) => !porSumar(d, x));
  const pronto = todas.filter((x) => porSumar(d, x)).map((x) => hh(x.hora)).join(', ');
  const de = Math.max(todas.length, Math.round((Date.parse(d.hasta) - Date.parse(d.desde)) / 3600e3) || 0);
  const lista = xs.slice(0, 6).map((x) => hh(x.hora)).join(', ') + (xs.length > 6 ? '…' : '');
  return { n: xs.length, de, con: de - todas.length, aun: pronto ? 'La hora de ' + pronto + ' CDMX acaba de cerrar y aún no está sumada' : '', texto: xs.length ? 'FALTA DATO en ' + xs.length + ' de ' + de + ' horas (' + lista + ' CDMX)' : '' };
}

/* VEL-2 (CAB2-N6): de las horas que si estan sumadas, las que lo estan a medias ({de: hora -> cuanto le falta, texto}) y de cuantas nadie
 * ha medido si estan enteras. Una que ademas venga sin sumar no cuenta aqui. */
function aMedias(d) {
  const a = d.horas_a_medias || {};
  const fuera = new Set((d.horas_sin_dato || []).map((x) => Date.parse(x.hora)));
  const de = new Map((Array.isArray(a.horas) ? a.horas : []).filter((x) => !fuera.has(Date.parse(x.hora)))
    .map((x) => [Date.parse(x.hora), !(n(x.falta_pct) >= 0) ? 'una parte' : n(x.falta_pct) < 0.01 ? 'menos del 0.01 %' : 'el ' + pc(x.falta_pct)]));
  const xs = [...de].sort((p, q) => p[0] - q[0]);
  const lista = xs.slice(0, 6).map(([t, f]) => hh(new Date(t).toISOString()) + ' CDMX, ' + f).join('; ') + (xs.length > 6 ? '…' : '');
  const sin = n(a.sin_medir);
  return { de, texto: xs.length ? (xs.length === 1 ? '1 hora sumada está A MEDIAS' : xs.length + ' horas sumadas están A MEDIAS') + ', falta parte de su volumen (' + lista + ')' : '',
    sinMedir: sin > 0 ? (sin === 1 ? 'De 1 hora sumada' : 'De ' + sin + ' horas sumadas') + ' no se ha medido si está completa. ' : '' };
}

function vZona(z) {
  const L = z.niveles;
  if (!Array.isArray(L)) return vacio('FALTA DATO: la ruta no trajo niveles.');
  const T = L.map((x) => ({ lo: n(x.nivel), c: x.compra || {}, v: x.venta || {}, t: n(x.compra?.usd) + n(x.venta?.usd) })).sort((p, q) => q.lo - p.lo);
  const sin = sinSumar(z);
  const medias = aMedias(z).texto;
  if (!T.length && medias && !(sin.n && sin.n >= sin.de)) {
    return vacio('Sin órdenes grandes en lo que hay de las ' + sin.con + ' horas sumadas. ' + medias + '.' + (sin.texto ? ' ' + sin.texto + '.' : '') + (sin.aun ? ' ' + sin.aun + '.' : ''));
  }
  if (!T.length) {
    if (sin.n && sin.n >= sin.de) return vacio('FALTA DATO: ninguna de las ' + sin.de + ' horas está sumada');
    if (sin.n) return vacio('Sin órdenes grandes en las ' + sin.con + ' horas con dato. ' + sin.texto);
    if (sin.aun) return vacio('Sin órdenes grandes en las ' + sin.con + ' horas sumadas. ' + sin.aun);
    if (Date.parse(z.dato_desde) > Date.parse(z.desde)) return vacio('Sin órdenes grandes desde ' + hh(z.dato_desde) + ' CDMX; antes, FALTA DATO');
    return vacio('Sin órdenes grandes en las últimas 24 h');
  }
  const mx = Math.max(1, ...T.map((x) => x.t));
  const pa = n(z.paso);
  const cz = (o) => (o.n ? esc(o.n) + (o.n === 1 ? ' orden' : ' órdenes') + ' · ' + short(n(o.usd)) : '—');
  return (sin.n ? '<p class="warn">' + esc(sin.texto) + ': las cifras son de las otras ' + sin.con + '.</p>' : '')
    + (medias ? '<p class="warn">' + esc(medias) + ': las cifras son solo de lo que hay.</p>' : '') + tabla(['Rango de precio', 'Compra', 'Venta', 'Concentración'], T.map((x) => [num(x.lo) + ' — ' + num(x.lo + pa), cz(x.c), cz(x.v), '<div class="barra b' + Math.round(100 * x.t / mx) + '"></div>']));
}

function vSpot(s) {
  const V = s.venues, F = s.filas;
  if (!Array.isArray(V) || !Array.isArray(F)) return vacio('FALTA DATO: la ruta no trajo filas.');
  const sinHora = new Map((s.horas_sin_dato || []).map((x) => [Date.parse(x.hora), porSumar(s, x)]));
  const medias = aMedias(s).de;
  const estan = new Set(F.map((f) => Date.parse(f.hora)));
  const horas = F.concat((s.horas_sin_dato || []).filter((x) => !estan.has(Date.parse(x.hora))))
    .sort((p, q) => Date.parse(q.hora) - Date.parse(p.hora));
  return tabla(['Hora', ...V.map((v) => esc(VENUES[v] || v)), 'Total'], horas.map((f) => {
    if (sinHora.has(Date.parse(f.hora))) return [hh(f.hora), ...V.map(() => '—'), sinHora.get(Date.parse(f.hora)) ? '<span class="mut">aún sin sumar</span>' : '<span class="warn">FALTA DATO</span>'];
    let tc = 0, tv = 0;
    const cols = V.map((v) => {
      const q = (f.venues || []).find((x) => x.venue === v);
      if (!q) return '—';
      tc += n(q.compra?.usd); tv += n(q.venta?.usd);
      const k = n(q.compra?.n) + n(q.venta?.n);
      return k ? k + ' · c ' + short(n(q.compra?.usd)) + ' / v ' + short(n(q.venta?.usd)) : '—';
    });
    return [hh(f.hora), ...cols, short(tc + tv) + ' <span class="mut">(neto ' + plano(tc - tv) + ')</span>'
      + (medias.has(Date.parse(f.hora)) ? ' <span class="warn">A MEDIAS: falta ' + medias.get(Date.parse(f.hora)) + ' de su volumen</span>' : '')];
  }));
}

function nota(id, d) {
  const u = d.umbrales || {};
  // PAG-1 F6: «ahora» trae un objeto por tipo; la zona y spot, una LISTA de vigencias (la de spot, sin tipo): si el umbral
  // cambio dentro de la ventana, se dicen todos
  const de = (t) => (Array.isArray(u) ? [...new Set(u.filter((x) => (x.tipo || 'spot') === t && (x.nivel || 'grande') === 'grande')
    .map((x) => short(n(x.usd))))].join(' y ') : short(n(u[t]?.grande?.usd))) || '—';
  const umbrales = (id === 'spot' ? [] : ['derivados ≥ ' + de('perp')]).concat('spot ≥ ' + de('spot')).join(', ');
  const sin = sinSumar(d);
  const base = {
    ahora: 'Ventanas móviles que terminan en ' + hh(d.hasta) + ' CDMX. % del volumen = USD de ese lado entre el USD de toda la cinta del mismo tipo.',
    zona: 'Rango ' + hh(d.desde) + ' a ' + hh(d.hasta) + ' CDMX, paso ' + num(n(d.paso)) + '. Dato desde ' + hh(d.dato_desde) + '; antes es FALTA DATO. La ruta suma derivados y spot en cada nivel y no los separa.',
    spot: 'Etiqueta «fuerte»: ' + esc(d.etiqueta_fuerte?.estado ?? 'FALTA DATO') + ' (n ' + esc(d.etiqueta_fuerte?.n_dias ?? '—') + ' días). Se ven n, USD y umbral, sin color. Un 0 en una hora con marca no distingue un venue caído.',
  }[id];
  const e = d.estado || {};
  return 'Conteos: <b>' + esc(e.conteos ?? 'FALTA DATO') + '</b> · umbral: <b>' + esc(e.umbral ?? 'FALTA DATO') + '</b> (' + umbrales + '; orden grande = 10 % superior del volumen). ' + (sin.n ? '<b>' + esc(sin.texto) + '</b>. ' : '') + (sin.aun ? esc(sin.aun) + '. ' : '') + (id === 'ahora' ? '' : aMedias(d).sinMedir) + base + ' Sin color de dirección: no predice precio.';
}

function pintar() {
  const sec = SECCIONES.find((s) => s.id === estado.seccion);
  const c = estado.cache[estado.activo + '|' + sec.id];
  const botones = '<div class="tools">' + SECCIONES.map((s) => '<button data-sec="' + s.id + '" class="' + (s.id === estado.seccion ? 'on' : '') + '">' + s.texto + '</button>').join('') + '</div>';
  let cuerpo, pie = '', etiqueta;
  if (!c) {
    cuerpo = vacio('Cargando…');
    etiqueta = '<span class="mut">cargando</span>';
  } else if (!c.datos) {
    cuerpo = vacio('FALTA DATO · ' + c.error);
    etiqueta = '<span class="warn"><b>FALTA DATO</b></span>';
  } else {
    const d = c.datos;
    const edad = n(d.edad_s) + (ahoraS() - c.t); // edad del dato al pedirlo + lo que lleva en pantalla
    cuerpo = { ahora: vAhora, zona: vZona, spot: vSpot }[sec.id](d);
    pie = '<p class="mut sup">' + nota(sec.id, d) + (c.error ? ' <span class="warn"><b>Última actualización fallida:</b> ' + esc(c.error) + '; se muestra el dato anterior.</span>' : '') + '</p>';
    etiqueta = '<span class="mut">backend · ' + edadTxt(edad) + '</span>';
  }
  document.getElementById('og').innerHTML =
    '<article><div class="row"><h2>Órdenes grandes · ' + estado.activo + '</h2><small>' + etiqueta + '</small></div>' + botones +
    '<p class="sec"><b>' + sec.titulo + '</b></p>' + cuerpo + pie + '</article>';
  document.getElementById('activos').innerHTML = ACTIVOS.map((a) => '<button data-act="' + a + '" class="' + (a === estado.activo ? 'on' : '') + '">' + a + '</button>').join('');
  document.getElementById('estado').textContent = 'Solo lectura · rutas PR-3a · refresco ' + TTL[sec.id] + ' s';
}

document.addEventListener('click', (e) => {
  const b = e.target.closest('button');
  if (!b) return;
  if (b.dataset.act) { estado.activo = b.dataset.act; pintar(); cargar(estado.seccion); document.dispatchEvent(new CustomEvent('terminal-activo', { detail: estado.activo })); }
  if (b.dataset.sec) { estado.seccion = b.dataset.sec; pintar(); cargar(estado.seccion); }
});

function ciclo() {
  if (!document.hidden) cargar(estado.seccion);
  pintar(); // actualiza la edad en pantalla
}
setInterval(ciclo, 15000);
document.addEventListener('visibilitychange', () => { if (!document.hidden) ciclo(); });
pintar();
cargar(estado.seccion);

})();
