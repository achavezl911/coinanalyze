'use strict';
/* TERMINAL · mapa de calor del libro en reposo (GET /api/libro/mapa, contrato del operador 13-12)
 * ---------------------------------------------------------------------------
 * Eje X = tiempo (velas), eje Y = precio, color = USD EN REPOSO (compra + venta) por celda, un solo color por
 * intensidad (escala logaritmica). Regla del contrato: dentro de `cubre` de un venue, un nivel que no sale vale
 * 0 conocido; FUERA de `cubre` es FALTA DATO y se sombrea en gris, nunca se pinta como cero.
 * El libro en reposo se puede retirar antes de ejecutarse: no se afirma que prediga precio. Sin color de direccion.
 * AVISO: construido contra la FORMA contratada; hasta tener capturas reales se prueba con datos INVENTADOS.
 */
(function () {
  const VENTANAS = [
    { id: '15m', s: 900, marco: '5s', ms: 5, t: '15 min · 5 s' },
    { id: '1h', s: 3600, marco: '30s', ms: 30, t: '1 h · 30 s' },
    { id: '3h', s: 10800, marco: '1m', ms: 60, t: '3 h · 1 min' },
    { id: '6h', s: 21600, marco: '5m', ms: 300, t: '6 h · 5 min' },
  ];
  const ESTAD = [{ k: 'media', t: 'Media' }, { k: 'maximo', t: 'Máximo' }, { k: 'ultimo', t: 'Último' }];
  const AGRUPA = [1, 2, 5, 10, 25, 50, 100];
  const TTL = 30;
  const E = { activo: 'BTC', ven: '1h', est: 'media', venue: null, agr: null, cache: {}, cargando: false, geo: null };
  const el = (id) => document.getElementById(id);
  const esc = (x) => String(x == null ? '' : x).replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  const n = (x) => (x == null || x === '' ? NaN : Number(x));
  const num = (v, d = 2) => (v == null || !isFinite(v) ? '—' : v.toLocaleString('en-US', { maximumFractionDigits: d, minimumFractionDigits: d }));
  const short = (v) => (v == null || !isFinite(v) ? '—' : Math.abs(v) >= 1e9 ? num(v / 1e9) + 'B' : Math.abs(v) >= 1e6 ? num(v / 1e6) + 'M' : Math.abs(v) >= 1000 ? num(v / 1000, 1) + 'K' : num(v));
  const cdmx = (ms) => new Date(ms - 6 * 3600e3).toISOString();
  const hhmm = (ms, s) => cdmx(ms).slice(11, s ? 19 : 16);
  const fecha = (ms) => cdmx(ms).slice(5, 16).replace('T', ' ');
  const ahoraS = () => Date.now() / 1000;
  const key = () => [E.activo, E.ven, E.est, E.venue || 'suma'].join('|');

  function ruta() {
    const v = VENTANAS.find((x) => x.id === E.ven);
    const fin = Math.floor(Date.now() / (v.ms * 1000)) * v.ms * 1000; // el API exige borde de vela en desde y hasta
    const iso = (t) => new Date(t).toISOString().replace('.000Z', 'Z');
    const q = new URLSearchParams({ symbol: E.activo, desde: iso(fin - v.s * 1000), hasta: iso(fin), marco: v.marco, estadistica: E.est });
    if (E.venue) q.set('venues', E.venue);
    return '/api/libro/mapa?' + q.toString();
  }

  async function cargar() {
    const k = key(), c = E.cache[k];
    if (c && ahoraS() - c.t < TTL) return;
    if (E.cargando) return;
    E.cargando = true;
    const t0 = ahoraS();
    let r;
    try {
      const op = { headers: { Accept: 'application/json' }, cache: 'no-store' }, u = ruta();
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

  // Re-agrupa niveles en bloques de f pasos (suma). Un lado null (nadie lo conoce) sigue siendo null.
  function matriz(d, f) {
    const paso = n(d.paso), blk = paso * f;
    const velas = (d.velas || []).map((v) => ({
      t: Date.parse(v.ts), ok: v.estado === 'HECHO', fotos: v.fotos || {}, esp: v.fotos_esperadas, cubre: v.cubre || {}, niv: v.niveles || [],
    }));
    const cel = new Map();
    let lo = Infinity, hi = -Infinity;
    const ext = (x) => { if (isFinite(x)) { lo = Math.min(lo, Math.floor(x / blk) * blk); hi = Math.max(hi, Math.floor(x / blk) * blk); } };
    velas.forEach((v, i) => {
      v.niv.forEach((x) => {
        const nv = Math.floor(n(x.nivel) / blk) * blk, k = i + '|' + nv;
        const c = cel.get(k) || { i, nv, cu: null, vu: null, nn: 0 };
        const a = x.compra_usd == null ? null : n(x.compra_usd), b = x.venta_usd == null ? null : n(x.venta_usd);
        if (a != null) c.cu = (c.cu || 0) + a;
        if (b != null) c.vu = (c.vu || 0) + b;
        c.nn = Math.max(c.nn, n(x.n) || 0);
        cel.set(k, c); ext(n(x.nivel));
      });
      if (E.venue ? true : true) Object.values(v.cubre).forEach((r) => { ext(n(r.desde)); ext(n(r.hasta)); });
    });
    return { velas, cel, lo, hi, blk, paso };
  }

  function factorAuto(d) {
    const ex = [];
    (d.velas || []).forEach((v) => Object.values(v.cubre || {}).forEach((r) => ex.push(n(r.desde), n(r.hasta))));
    if (!ex.length) return 0;
    const rango = (Math.max(...ex) - Math.min(...ex)) / n(d.paso) + 1;
    const i = AGRUPA.findIndex((f) => rango / f <= 140);
    return i < 0 ? AGRUPA.length - 1 : i;
  }

  const RAMPA = [[22, 16, 44], [84, 40, 140], [200, 70, 120], [255, 214, 160]]; // distinta de la capa de ejecutadas
  function color(u) {
    const p = Math.min(1, Math.max(0, u)) * (RAMPA.length - 1), i = Math.min(RAMPA.length - 2, Math.floor(p)), f = p - i;
    return 'rgb(' + [0, 1, 2].map((k) => Math.round(RAMPA[i][k] + (RAMPA[i + 1][k] - RAMPA[i][k]) * f)).join(',') + ')';
  }
  const tot = (c) => (c.cu == null && c.vu == null ? NaN : (c.cu || 0) + (c.vu || 0));

  function dibujar(cv, d, f) {
    const M = matriz(d, AGRUPA[f]);
    const ratio = window.devicePixelRatio || 1, W = cv.parentElement.clientWidth || 800, H = 420;
    cv.width = W * ratio; cv.height = H * ratio; cv.style.width = W + 'px'; cv.style.height = H + 'px';
    const g = cv.getContext('2d');
    g.setTransform(ratio, 0, 0, ratio, 0, 0);
    g.fillStyle = '#2a2f3a'; g.fillRect(0, 0, W, H);
    const L = 70, B = 24, T = 6, R = 8, pw = W - L - R, ph = H - B - T;
    E.geo = { L, T, pw, ph, M };
    if (!M.velas.length || !isFinite(M.lo)) return M;
    const filas = Math.round((M.hi - M.lo) / M.blk) + 1, cw = pw / M.velas.length, ch = ph / filas;
    const yDe = (p) => T + (M.hi + M.blk - p) / M.blk * ch;
    g.fillStyle = '#0b121c'; g.fillRect(L, T, pw, ph);
    // FALTA DATO: todo lo que no cubre ningun venue en esa vela, y las velas completas sin dato
    M.velas.forEach((v, i) => {
      const x = L + i * cw, w = Math.max(1, cw);
      if (!v.ok) { g.fillStyle = '#2a2f3a'; g.fillRect(x, T, w, ph); return; }
      const iv = Object.values(v.cubre).map((r) => [n(r.desde), n(r.hasta) + M.blk * 0]).filter((r) => isFinite(r[0]) && isFinite(r[1])).sort((a, b) => a[0] - b[0]);
      let cur = M.hi + M.blk; // borde superior; pintamos gris lo no cubierto de arriba abajo
      const un = [];
      iv.forEach((r) => { if (un.length && r[0] <= un[un.length - 1][1]) un[un.length - 1][1] = Math.max(un[un.length - 1][1], r[1]); else un.push(r.slice()); });
      g.fillStyle = '#2a2f3a';
      if (!un.length) { g.fillRect(x, T, w, ph); return; }
      const top = un[un.length - 1][1] + M.blk, bot = un[0][0];
      g.fillRect(x, T, w, Math.max(0, yDe(top) - T));
      g.fillRect(x, yDe(bot), w, Math.max(0, T + ph - yDe(bot)));
      for (let k = 0; k + 1 < un.length; k++) g.fillRect(x, yDe(un[k + 1][0]), w, Math.max(0, yDe(un[k][1] + M.blk) - yDe(un[k + 1][0])));
      void cur;
    });
    const us = [...M.cel.values()].map(tot).filter((u) => u > 0);
    if (M.cel.size) {
      const mn = Math.min(...us), mx = Math.max(...us), lg = (u) => (mx > mn ? (Math.log(u) - Math.log(mn)) / (Math.log(mx) - Math.log(mn)) : 1);
      M.cel.forEach((c) => {
        const u = tot(c);
        if (!M.velas[c.i].ok || (c.cu === 0 && c.vu === 0)) return;
        g.fillStyle = u > 0 ? color(lg(u)) : '#2a2f3a';
        g.fillRect(L + c.i * cw, yDe(c.nv + M.blk), Math.max(1.5, cw), Math.max(2, ch));
      });
    }
    g.fillStyle = '#93a6be'; g.font = '11px Consolas,monospace'; g.textAlign = 'right';
    for (let k = 0; k <= 5; k++) {
      const nv = M.hi - Math.round((filas - 1) * k / 5) * M.blk, y = yDe(nv + M.blk) + ch / 2;
      g.fillText(num(nv, M.blk < 1 ? 2 : 0), L - 6, y + 4);
    }
    g.textAlign = 'center';
    const seg = n(d.cada_s) < 60 && (M.velas[1] ? M.velas[1].t - M.velas[0].t < 60000 : false);
    for (let k = 0; k <= 5; k++) {
      const i = Math.min(M.velas.length - 1, Math.round((M.velas.length - 1) * k / 5));
      g.fillText(hhmm(M.velas[i].t, seg), L + i * cw + cw / 2, H - 7);
    }
    return M;
  }

  function tip(e) {
    const t = el('libro-tip'), cv = el('libro-cv');
    if (!t || !E.geo || !E.geo.M.velas.length || !isFinite(E.geo.M.lo)) return;
    const r = cv.getBoundingClientRect(), x = e.clientX - r.left, y = e.clientY - r.top, { L, T, pw, ph, M } = E.geo;
    if (x < L || x > L + pw || y < T || y > T + ph) { t.hidden = true; return; }
    const i = Math.min(M.velas.length - 1, Math.floor((x - L) / (pw / M.velas.length)));
    const filas = Math.round((M.hi - M.lo) / M.blk) + 1;
    const nv = M.hi - Math.min(filas - 1, Math.floor((y - T) / (ph / filas))) * M.blk;
    const v = M.velas[i], c = M.cel.get(i + '|' + nv);
    const dd = M.blk < 1 ? 2 : 0;
    let h = '<b>' + fecha(v.t) + ' CDMX</b><br>' + num(nv, dd) + ' — ' + num(nv + M.blk, dd) + '<br>';
    const cub = Object.entries(v.cubre).filter(([, q]) => n(q.desde) < nv + M.blk && n(q.hasta) >= nv).map(([k]) => k);
    if (!v.ok) h += '<span class="warn">FALTA DATO en esta vela</span>';
    else if (!cub.length) h += '<span class="warn">FALTA DATO: ningún venue cubre este nivel</span>';
    else if (!c || (c.cu === 0 && c.vu === 0)) h += '<span class="mut">0 conocido (cubren ' + esc(cub.join(', ')) + ')</span>';
    else if (!(tot(c) > 0)) h += '<span class="warn">FALTA DATO</span><br>compra ' + short(c.cu) + ' · venta ' + short(c.vu);
    else h += 'en reposo ' + short(tot(c)) + '<br><span class="mut">compra ' + short(c.cu) + ' · venta ' + short(c.vu) + ' · ' + c.nn + ' venue' + (c.nn === 1 ? '' : 's') + '</span>';
    t.innerHTML = h; t.hidden = false;
    t.style.left = Math.min(r.width - 220, x + 14) + 'px'; t.style.top = (y + 14) + 'px';
  }

  function pintar() {
    const c = E.cache[key()];
    let cuerpo, pie = '', et, f = E.agr;
    const ult = Object.values(E.cache).find((q) => q.datos);
    const venues = (c && c.datos && c.datos.venues) || (ult && ult.datos.venues) || [];
    if (!c) { cuerpo = '<div class="empty">Cargando…</div>'; et = '<span class="mut">cargando</span>'; }
    else if (!c.datos) { cuerpo = '<div class="empty">FALTA DATO · ' + esc(c.error) + '</div>'; et = '<span class="warn"><b>FALTA DATO</b></span>'; }
    else {
      const d = c.datos;
      if (E.agr === null) f = factorAuto(d);
      cuerpo = '<div class="lienzo"><canvas id="libro-cv"></canvas><div id="libro-tip" class="tip" hidden></div></div>';
      const e = d.estado || {}, inv = /INVENTAD/i.test(String(d.aviso || '') + String(d.que || ''));
      et = inv ? '<span class="warn"><b>DATOS INVENTADOS</b> · forma contratada, no del backend</span>' : '<span class="mut">backend · edad ' + num(n(d.edad_s) + (ahoraS() - c.t), 0) + ' s</span>';
      pie = '<p class="mut sup">Velas: <b>' + esc(e.velas_hecho ?? 'FALTA DATO') + '</b> HECHO · <b>' + esc(e.velas_falta_dato ?? 'FALTA DATO') + '</b> FALTA DATO. ' + esc(d.celdas) + ' celdas de ' + esc(d.tope_celdas) + ' posibles; estadística por vela: ' + esc(d.estadistica) + '; foto cada ' + esc(d.cada_s) + ' s. ' +
        'Color = USD en reposo (compra + venta), escala logarítmica, de poco a mucho. <b>Gris = FALTA DATO</b>: el nivel queda fuera de lo que cubre cada venue (p. ej. Binance perp BTC solo llega a ±0,15 %); no es cero. Dentro de lo cubierto, un nivel sin color es 0 conocido. ' +
        'Es el libro en reposo, que se puede retirar antes de ejecutarse: no se afirma que prediga precio. Sin color de dirección. ' + (inv ? '<span class="warn"><b>Estos datos son inventados para probar la pantalla.</b></span> ' : '') +
        (c.error ? '<span class="warn"><b>Última actualización fallida:</b> ' + esc(c.error) + '; se muestra el dato anterior.</span>' : '') + '</p>';
    }
    const paso = c && c.datos ? n(c.datos.paso) : NaN;
    const vbtn = [null, ...venues].map((v) => '<button data-venue="' + esc(v || '') + '" class="' + ((E.venue || null) === v ? 'on' : '') + '">' + esc(v ? v.replace('_', ' ') : 'Suma') + '</button>').join('');
    el('libro').innerHTML = '<article><div class="row"><h2>Mapa de calor · libro en reposo · ' + E.activo + '</h2><small>' + et + '</small></div>' +
      '<div class="tools">' + VENTANAS.map((v) => '<button data-lven="' + v.id + '" class="' + (v.id === E.ven ? 'on' : '') + '">' + v.t + '</button>').join('') + '</div>' +
      '<div class="tools sup"><span class="mut">Venue:</span>' + vbtn + '</div>' +
      '<div class="tools sup"><span class="mut">Por vela:</span>' + ESTAD.map((s) => '<button data-lest="' + s.k + '" class="' + (s.k === E.est ? 'on' : '') + '">' + s.t + '</button>').join('') +
      '<span class="mut">&nbsp; Nivel (USD por fila):</span>' + AGRUPA.map((a, i) => '<button data-lagr="' + i + '" class="' + (i === f ? 'on' : '') + '">' + (isFinite(paso) ? num(paso * a, paso < 1 ? 2 : 0) : '×' + a) + '</button>').join('') + '</div>' +
      cuerpo + pie + '</article>';
    if (c && c.datos) {
      dibujar(el('libro-cv'), c.datos, f);
      el('libro-cv').addEventListener('mousemove', tip);
      el('libro-cv').addEventListener('mouseleave', () => { el('libro-tip').hidden = true; });
    }
  }

  document.addEventListener('click', (e) => {
    const b = e.target.closest('#libro button');
    if (!b) return;
    const D = b.dataset;
    if (D.lven) { E.ven = D.lven; E.agr = null; }
    else if (D.lest) E.est = D.lest;
    else if (D.venue !== undefined) { E.venue = D.venue || null; E.agr = null; }
    else if (D.lagr !== undefined) { E.agr = +D.lagr; pintar(); return; }
    else return;
    pintar(); cargar();
  });
  document.addEventListener('terminal-activo', (e) => { E.activo = e.detail; E.agr = null; E.venue = null; pintar(); cargar(); });
  window.addEventListener('resize', () => { const c = E.cache[key()]; if (c && c.datos && el('libro-cv')) dibujar(el('libro-cv'), c.datos, E.agr === null ? factorAuto(c.datos) : E.agr); });
  setInterval(() => { if (!document.hidden) cargar(); }, 15000);
  pintar();
  cargar();
})();
