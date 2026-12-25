'use strict';
/* TERMINAL · mapa de calor de ejecuciones grandes (grandes-capa, PR-3b)
 * ---------------------------------------------------------------------------
 * Lo EJECUTADO, no el libro en reposo: por vela (eje X) y nivel de precio (eje Y), USD de las
 * ordenes grandes (compra + venta, un solo color por intensidad). El aro marca celdas con alguna
 * orden «muy grande». Sin color de direccion; umbral SIN CALIBRAR tal como lo declara el backend.
 * Una sola peticion por vista (GET /api/orderflow/grandes-capa); el nivel se re-agrupa en pantalla.
 * Pensado para recibir despues la capa del libro (misma matriz tiempo x nivel).
 */
(function () {
  const VENTANAS = [
    { id: '1h', h: 1, marco: '1m', mm: 1, t: '1 h · 1 min' },
    { id: '3h', h: 3, marco: '1m', mm: 1, t: '3 h · 1 min' },
    { id: '6h', h: 6, marco: '1m', mm: 1, t: '6 h · 1 min' },
    { id: '24h', h: 24, marco: '5m', mm: 5, t: '24 h · 5 min' },
  ];
  const AGRUPA = [1, 2, 5, 10, 25, 50, 100];
  const TTL = 60;
  const E = { activo: 'BTC', ven: '3h', agr: null, cache: {}, cargando: false, cel: null };
  const el = (id) => document.getElementById(id);
  const esc = (x) => String(x == null ? '' : x).replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  const n = (x) => (x == null || x === '' ? NaN : Number(x));
  const num = (v, d = 2) => (v == null || !isFinite(v) ? '—' : v.toLocaleString('en-US', { maximumFractionDigits: d, minimumFractionDigits: d }));
  const short = (v) => (v == null || !isFinite(v) ? '—' : Math.abs(v) >= 1e9 ? num(v / 1e9) + 'B' : Math.abs(v) >= 1e6 ? num(v / 1e6) + 'M' : Math.abs(v) >= 1000 ? num(v / 1000, 1) + 'K' : num(v));
  const cdmx = (ms) => new Date(ms - 6 * 3600e3).toISOString();
  const hhmm = (ms) => cdmx(ms).slice(11, 16);
  const fecha = (ms) => cdmx(ms).slice(5, 16).replace('T', ' ');
  const ahoraS = () => Date.now() / 1000;

  function ruta() {
    const v = VENTANAS.find((x) => x.id === E.ven);
    const fin = Math.floor(Date.now() / (v.mm * 60000)) * v.mm * 60000; // el API exige borde de vela (UTC) en desde y hasta
    const ini = fin - v.h * 3600e3;
    const iso = (t) => new Date(t).toISOString().replace('.000Z', 'Z');
    const q = new URLSearchParams({ symbol: E.activo, desde: iso(ini), hasta: iso(fin), marco: v.marco });
    return '/api/orderflow/grandes-capa?' + q.toString();
  }

  async function cargar(forzar) {
    const k = E.activo + '|' + E.ven;
    const c = E.cache[k];
    if (!forzar && c && ahoraS() - c.t < TTL) return;
    if (E.cargando) return;
    E.cargando = true;
    const t0 = ahoraS();
    let r;
    try {
      const op = { headers: { Accept: 'application/json' }, cache: 'no-store' }, u = ruta();
      // un despliegue de la API corta las conexiones ~1-2 s: un solo reintento a los 2 s
      const x = await fetch(u, op).catch(() => new Promise((ok) => setTimeout(ok, 2000)).then(() => fetch(u, op)));
      if (!x.ok) {
        let det = '';
        try { det = (await x.json()).detail || ''; } catch (e) { /* no JSON */ }
        r = { datos: null, error: 'HTTP ' + x.status + (det ? ' · ' + (typeof det === 'string' ? det : JSON.stringify(det)) : ''), t: t0 };
      } else r = { datos: await x.json(), error: null, t: ahoraS() };
    } catch (e) {
      r = { datos: null, error: 'sin conexión con el API', t: t0 };
    }
    E.cargando = false;
    E.cache[k] = r.datos || !c ? r : Object.assign({}, c, { error: r.error });
    pintar();
  }

  // Re-agrupa los niveles del payload en bloques de `f` pasos y arma la matriz columna x fila. La fila es un indice ENTERO
  // (PAG-1 F9, como terminal-libro.js): con 190.02 / 0.01 en flotante la orden caia en la fila de al lado, y el raton,
  // que multiplica en vez de dividir, no la encontraba. `lo`, `hi` y `nv` son solo su precio, para escribirlo.
  function matriz(d, f) {
    const paso = n(d.paso), blk = paso * f;
    const velas = (d.velas || []).map((v) => ({ t: Date.parse(v.ts), ok: v.estado === 'HECHO', niv: v.niveles || [] }));
    const cel = new Map();
    let kLo = Infinity, kHi = -Infinity;
    velas.forEach((v, i) => v.niv.forEach((x) => {
      const fila = Math.floor(Math.round(n(x.nivel) / paso) / f);
      const k = i + '|' + fila;
      const c = cel.get(k) || { i, fila, nv: fila * blk, cu: 0, vu: 0, cn: 0, vn: 0, mg: 0 };
      c.cu += n(x.compra?.usd) || 0; c.vu += n(x.venta?.usd) || 0;
      c.cn += n(x.compra?.n) || 0; c.vn += n(x.venta?.n) || 0;
      c.mg += (n(x.compra?.muy_grande?.n) || 0) + (n(x.venta?.muy_grande?.n) || 0);
      cel.set(k, c);
      if (fila < kLo) kLo = fila;
      if (fila > kHi) kHi = fila;
    }));
    return { velas, cel, kLo, kHi, lo: kLo * blk, hi: kHi * blk, blk, paso };
  }

  function factorAuto(d) {
    // el menor agrupamiento que deja <= 140 filas
    const v = (d.velas || []).flatMap((x) => (x.niveles || []).map((y) => n(y.nivel)));
    if (!v.length) return 0;
    const rango = (Math.max(...v) - Math.min(...v)) / n(d.paso) + 1;
    const i = AGRUPA.findIndex((f) => rango / f <= 140);
    return i < 0 ? AGRUPA.length - 1 : i;
  }

  const RAMPA = [[26, 41, 75], [68, 87, 186], [39, 197, 204], [255, 234, 134]]; // la de la leyenda de la maqueta
  function color(u) {
    const p = Math.min(1, Math.max(0, u)) * (RAMPA.length - 1), i = Math.min(RAMPA.length - 2, Math.floor(p)), f = p - i;
    return 'rgb(' + [0, 1, 2].map((k) => Math.round(RAMPA[i][k] + (RAMPA[i + 1][k] - RAMPA[i][k]) * f)).join(',') + ')';
  }

  function dibujar(cv, d, f) {
    const M = matriz(d, AGRUPA[f]); // f es el indice en AGRUPA
    const ratio = window.devicePixelRatio || 1, W = cv.parentElement.clientWidth || 800, H = 420;
    cv.width = W * ratio; cv.height = H * ratio;
    cv.style.width = W + 'px'; cv.style.height = H + 'px';
    const g = cv.getContext('2d');
    g.setTransform(ratio, 0, 0, ratio, 0, 0);
    g.fillStyle = '#0b121c'; g.fillRect(0, 0, W, H);
    const L = 70, B = 24, T = 6, R = 8, pw = W - L - R, ph = H - B - T;
    E.geo = { L, T, pw, ph, M };
    if (!M.velas.length) return M;
    const filas = isFinite(M.kLo) ? M.kHi - M.kLo + 1 : 0;
    const cw = pw / M.velas.length, ch = filas ? ph / filas : ph;
    // velas sin dato: sombreadas (FALTA DATO), no se confunden con «cero ordenes»
    M.velas.forEach((v, i) => { if (!v.ok) { g.fillStyle = '#2a2f3a'; g.fillRect(L + i * cw, T, Math.max(1, cw), ph); } });
    const us = [...M.cel.values()].map((c) => c.cu + c.vu).filter((u) => u > 0);
    const mn = Math.min(...us), mx = Math.max(...us), lg = (u) => (mx > mn ? (Math.log(u) - Math.log(mn)) / (Math.log(mx) - Math.log(mn)) : 1);
    M.cel.forEach((c) => {
      const x = L + c.i * cw, y = T + (M.kHi - c.fila) * ch;
      g.fillStyle = color(lg(c.cu + c.vu));
      g.fillRect(x, y, Math.max(1.5, cw), Math.max(2, ch));
      if (c.mg > 0) { g.strokeStyle = '#ffffff'; g.lineWidth = 1; g.strokeRect(x - 1, y - 1, Math.max(1.5, cw) + 2, Math.max(2, ch) + 2); }
    });
    // ejes
    g.fillStyle = '#93a6be'; g.font = '11px Consolas,monospace'; g.textAlign = 'right';
    for (let k = 0; k <= 5 && filas; k++) {
      const baja = Math.round((filas - 1) * k / 5);
      const nv = (M.kHi - baja) * M.blk;
      const y = T + baja * ch + ch / 2;
      g.fillText(num(nv, M.blk < 1 ? 2 : 0), L - 6, y + 4);
      g.fillStyle = '#223042'; g.fillRect(L, y, pw, 1); g.fillStyle = '#93a6be';
    }
    g.textAlign = 'center';
    for (let k = 0; k <= 5; k++) {
      const i = Math.min(M.velas.length - 1, Math.round((M.velas.length - 1) * k / 5));
      g.fillText(hhmm(M.velas[i].t), L + i * cw + cw / 2, H - 7);
    }
    E.cel = M;
    return M;
  }

  function tip(e) {
    const t = el('capa-tip'), cv = el('capa-cv');
    if (!t || !E.geo || !E.geo.M.velas.length) return;
    const r = cv.getBoundingClientRect(), x = e.clientX - r.left, y = e.clientY - r.top, { L, T, pw, ph, M } = E.geo;
    if (x < L || x > L + pw || y < T || y > T + ph) { t.hidden = true; return; }
    const i = Math.min(M.velas.length - 1, Math.floor((x - L) / (pw / M.velas.length)));
    const filas = M.kHi - M.kLo + 1;
    const fila = M.kHi - Math.min(filas - 1, Math.floor((y - T) / (ph / filas))), nv = fila * M.blk;
    const v = M.velas[i], c = M.cel.get(i + '|' + fila);
    let h = '<b>' + fecha(v.t) + ' CDMX</b><br>' + num(nv, M.blk < 1 ? 2 : 0) + ' — ' + num(nv + M.blk, M.blk < 1 ? 2 : 0) + '<br>';
    if (!v.ok) h += '<span class="warn">FALTA DATO en esta vela</span>';
    else if (!c) h += '<span class="mut">sin órdenes grandes en este nivel</span>';
    else h += 'compra ' + c.cn + ' · ' + short(c.cu) + '<br>venta ' + c.vn + ' · ' + short(c.vu) + (c.mg ? '<br>muy grandes: ' + c.mg : '');
    t.innerHTML = h; t.hidden = false;
    t.style.left = Math.min(r.width - 190, x + 14) + 'px'; t.style.top = (y + 14) + 'px';
  }

  function pintar() {
    const c = E.cache[E.activo + '|' + E.ven];
    const bt = (arr, v, at, f) => '<div class="tools">' + arr.map((a) => '<button data-' + at + '="' + esc(a.k) + '" class="' + (a.k === v ? 'on' : '') + '">' + esc(a.t) + '</button>').join('') + '</div>';
    let cuerpo, pie = '', et;
    let f = E.agr;
    if (!c) { cuerpo = '<div class="empty">Cargando…</div>'; et = '<span class="mut">cargando</span>'; }
    else if (!c.datos) { cuerpo = '<div class="empty">FALTA DATO · ' + esc(c.error) + '</div>'; et = '<span class="warn"><b>FALTA DATO</b></span>'; }
    else {
      const d = c.datos;
      if (E.agr === null) f = factorAuto(d);
      cuerpo = '<div class="lienzo"><canvas id="capa-cv"></canvas><div id="capa-tip" class="tip" hidden></div></div>';
      const e = d.estado || {};
      const sin = (d.velas || []).filter((v) => v.estado !== 'HECHO').length;
      et = '<span class="mut">backend · edad ' + num(n(d.edad_s) + (ahoraS() - c.t), 0) + ' s</span>';
      pie = '<p class="mut sup">Conteos: <b>' + esc(e.conteos ?? 'FALTA DATO') + '</b> · umbral: <b>' + esc(e.umbral ?? 'FALTA DATO') + '</b>. ' + esc(d.celdas) + ' celdas de ' + esc(d.tope_celdas) + ' posibles; ' + (d.velas || []).length + ' velas, ' + sin + ' con FALTA DATO (sombreadas en gris). Dato desde ' + fecha(Date.parse(d.dato_desde)) + ' CDMX; antes es FALTA DATO. ' +
        'Color = USD de órdenes grandes (compra + venta) en escala logarítmica, de poco a mucho; un aro blanco marca una celda con alguna orden muy grande. Es lo ejecutado, no el libro en reposo, y no lleva color de dirección ni predice precio. ' +
        (c.error ? '<span class="warn"><b>Última actualización fallida:</b> ' + esc(c.error) + '; se muestra el dato anterior.</span>' : '') + '</p>';
    }
    const niv = c && c.datos ? n(c.datos.paso) * AGRUPA[f] : null;
    el('capa').innerHTML = '<article><div class="row"><h2>Mapa de calor · ejecuciones grandes · ' + E.activo + '</h2><small>' + et + '</small></div>' +
      '<div class="tools">' + VENTANAS.map((v) => '<button data-ven="' + v.id + '" class="' + (v.id === E.ven ? 'on' : '') + '">' + v.t + '</button>').join('') + '</div>' +
      '<div class="tools sup"><span class="mut">Nivel (USD por fila):</span>' + AGRUPA.map((a, i) => '<button data-agr="' + i + '" class="' + (i === f ? 'on' : '') + '">' + (c && c.datos ? num(n(c.datos.paso) * a, n(c.datos.paso) < 1 ? 2 : 0) : '×' + a) + '</button>').join('') + '</div>' +
      cuerpo + pie + '</article>';
    if (c && c.datos) {
      dibujar(el('capa-cv'), c.datos, f);
      el('capa-cv').addEventListener('mousemove', tip);
      el('capa-cv').addEventListener('mouseleave', () => { el('capa-tip').hidden = true; });
    }
    void niv;
  }

  document.addEventListener('click', (e) => {
    const b = e.target.closest('#capa button');
    if (!b) return;
    if (b.dataset.ven) { E.ven = b.dataset.ven; E.agr = null; pintar(); cargar(); }
    if (b.dataset.agr !== undefined) { E.agr = +b.dataset.agr; pintar(); }
  });
  document.addEventListener('terminal-activo', (e) => { E.activo = e.detail; E.agr = null; pintar(); cargar(); });
  window.addEventListener('resize', () => { const c = E.cache[E.activo + '|' + E.ven]; if (c && c.datos && el('capa-cv')) dibujar(el('capa-cv'), c.datos, E.agr === null ? factorAuto(c.datos) : E.agr); });
  setInterval(() => { if (!document.hidden) { cargar(); } }, 30000);
  pintar();
  cargar();
})();
