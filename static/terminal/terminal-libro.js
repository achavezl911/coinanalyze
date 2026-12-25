'use strict';
/* TERMINAL · mapa de calor del libro en reposo (GET /api/libro/mapa, contrato del operador 13-12)
 * ---------------------------------------------------------------------------
 * Eje X = tiempo (velas), eje Y = precio, color = USD EN REPOSO (compra + venta) por celda, un solo color por
 * intensidad (escala logaritmica). Regla del contrato (REV-2): un nivel que no sale vale 0 conocido solo si lo vieron todas las
 * fotos del venue en la vela; el que no vio ninguna es FALTA DATO y se sombrea en gris, nunca se pinta como cero (tramosDe).
 * SUMA de venues (PAN-3): cada franja sabe cuántos venues la cubren entera; donde no son todos va RAYADA y la etiqueta dice
 * cuántos. El total es el de los que llegan: no se estima lo que falta.
 * MÁXIMO (PAN-3): se pide ya agrupado (`paso`). Sumar aquí el máximo de cada nivel juntaría momentos distintos; la media y
 * la última foto sí se pueden sumar por niveles.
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
  const TEXTO_EST = { // una: la vela tiene una sola foto por venue; varios: se suman venues
    media: (una) => (una ? 'Con una sola foto por vela, la media es esa foto. ' : 'Media = compra + venta de cada foto, entre todas las fotos de la vela que llegan al nivel. '),
    maximo: (una, varios) => (una ? 'Con una sola foto por vela, el máximo es esa foto. ' : 'Máximo = la foto de la vela con más compra + venta en la franja' + (varios ? '; la de cada venue puede ser de un momento distinto' : '') + '. '),
    ultimo: () => 'Último = la última foto de la vela. ',
  };
  const TTL = 30;
  const E = { activo: 'BTC', ven: '1h', est: 'media', venue: null, agr: null, cache: {}, cargando: false, geo: null, base: {}, auto: {} };
  const el = (id) => document.getElementById(id);
  const esc = (x) => String(x == null ? '' : x).replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  const n = (x) => (x == null || x === '' ? NaN : Number(x));
  const num = (v, d = 2) => (v == null || !isFinite(v) ? '—' : v.toLocaleString('en-US', { maximumFractionDigits: d, minimumFractionDigits: d }));
  const short = (v) => (v == null || !isFinite(v) ? '—' : Math.abs(v) >= 1e9 ? num(v / 1e9) + 'B' : Math.abs(v) >= 1e6 ? num(v / 1e6) + 'M' : Math.abs(v) >= 1000 ? num(v / 1000, 1) + 'K' : num(v));
  const cdmx = (ms) => new Date(ms - 6 * 3600e3).toISOString();
  const hhmm = (ms, s) => cdmx(ms).slice(11, s ? 19 : 16);
  const fecha = (ms) => cdmx(ms).slice(5, 16).replace('T', ' ');
  const ahoraS = () => Date.now() / 1000;
  const vista = () => [E.activo, E.ven, E.venue || 'suma'].join('|');
  const factor = () => (E.agr === null ? E.auto[vista()] : E.agr); // índice de AGRUPA, o undefined si aún no se sabe
  // El paso con que se pide el máximo: el de la franja que se va a pintar. null: el paso base (y lo demás, siempre).
  function pasoPedido() {
    const f = factor(), base = E.base[E.activo];
    return E.est !== 'maximo' || !f || !base ? null : String(Number((base * AGRUPA[f]).toPrecision(12)));
  }
  const key = () => [vista(), E.est, pasoPedido() || 'base'].join('|');

  function ruta() {
    const v = VENTANAS.find((x) => x.id === E.ven);
    const fin = Math.floor(Date.now() / (v.ms * 1000)) * v.ms * 1000; // el API exige borde de vela en desde y hasta
    const iso = (t) => new Date(t).toISOString().replace('.000Z', 'Z');
    const q = new URLSearchParams({ symbol: E.activo, desde: iso(fin - v.s * 1000), hasta: iso(fin), marco: v.marco, estadistica: E.est });
    if (E.venue) q.set('venues', E.venue);
    if (pasoPedido()) q.set('paso', pasoPedido());
    return '/api/libro/mapa?' + q.toString();
  }

  async function cargar() {
    const k = key(), c = E.cache[k];
    if (c && ahoraS() - c.t < TTL) return;
    if (E.cargando) return;
    E.cargando = true;
    const t0 = ahoraS(), v = vista(), activo = E.activo;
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
    if (r.datos) {
      E.base[activo] = n(r.datos.paso_base);
      if (n(r.datos.paso) === n(r.datos.paso_base)) E.auto[v] = factorAuto(r.datos);
    }
    pintar();
    if (key() !== k) cargar(); // cambió la vista mientras tanto, o el máximo ya sabe con qué paso pedirse
  }

  // Lo que vio cada venue en una vela, en precios: [{ venue, alguna: [[desde, hasta], ...], todas: [desde, hasta] | null }].
  // Un venue sin `tramos` tiene un solo tramo, el de `cubre`, y lo vieron todas. `alguna` va en varios tramos si las fotos no se
  // tocan; dentro de alguna y fuera de todas, lo que no trae importe va sin color y RAYADO.
  function tramosDe(v) {
    const suyos = new Map(Object.entries(v.tramos || {}));
    return Object.entries(v.cubre || {}).map(([venue, r]) => {
      const t = suyos.get(venue) || { alguna: [[r.desde, r.hasta]], todas: [r.desde, r.hasta] };
      return { venue, alguna: t.alguna.map((x) => x.map(n)), todas: t.todas && t.todas.map(n) };
    });
  }

  // Re-agrupa niveles en franjas de f pasos (suma). Un lado null (nadie lo conoce) sigue siendo null. Cada franja va por su
  // índice entero j: dividir precios en coma flotante deja niveles de SOL en la franja de abajo.
  function matriz(d, f) {
    const paso = n(d.paso), blk = paso * f, venues = d.venues || [];
    const indices = (r) => r.map((x) => Math.round(x / paso));
    const velas = (d.velas || []).map((v) => ({
      t: Date.parse(v.ts), ok: v.estado === 'HECHO', fotos: v.fotos || {}, esp: v.fotos_esperadas, niv: v.niveles || [],
      alcance: tramosDe(v).map((q) => ({ venue: q.venue, alguna: q.alguna.map(indices), todas: q.todas && indices(q.todas) })),
    }));
    const cel = new Map();
    let lo = Infinity, hi = -Infinity;
    const franja = (x) => Math.floor(Math.round(x / paso) / f);
    const ext = (x) => { if (isFinite(x)) { lo = Math.min(lo, franja(x)); hi = Math.max(hi, franja(x)); } };
    velas.forEach((v, i) => {
      v.niv.forEach((x) => {
        const j = franja(n(x.nivel)), k = i + '|' + j;
        const c = cel.get(k) || { i, nv: j * blk, cu: null, vu: null };
        const a = x.compra_usd == null ? null : n(x.compra_usd), b = x.venta_usd == null ? null : n(x.venta_usd);
        if (a != null) c.cu = (c.cu || 0) + a;
        if (b != null) c.vu = (c.vu || 0) + b;
        cel.set(k, c); ext(n(x.nivel));
      });
      v.alcance.forEach((q) => q.alguna.forEach(([a, b]) => { ext(a * paso); ext(b * paso); }));
    });
    // `grueso`: el API ya agrupó (máximo). Ahí un venue puede poner en el total un lado que conoce sin llegar a la franja entera.
    return { velas, cel, lo: lo * blk, hi: hi * blk, j0: lo, j1: hi, blk, paso, f, venues, grueso: paso > n(d.paso_base) };
  }

  // De una franja en una vela: los venues que la cubren entera, los que solo llegan a una parte y los que no llegan. `duda`:
  // los que llegan, pero no entera en todas las fotos de la vela; donde no hay importe, el suyo no es un 0 conocido.
  function llegada(M, v, j) {
    const a = j * M.f, b = a + M.f - 1, r = { enteros: [], parte: [], no: [], duda: [] };
    M.venues.forEach((venue) => {
      const q = v.alcance.find((x) => x.venue === venue), alguna = q ? q.alguna : [];
      const lista = alguna.some((t) => t[0] <= a && t[1] >= b) ? r.enteros : alguna.some((t) => t[0] <= b && t[1] >= a) ? r.parte : r.no;
      lista.push(venue);
      if (lista !== r.no && !(q.todas && q.todas[0] <= a && q.todas[1] >= b)) r.duda.push(venue);
    });
    return r;
  }
  const vacia = (c) => !c || (c.cu === 0 && c.vu === 0);

  // Los tramos [desde, hasta) de precio de una vela en los que hay dato y no de todos los venues, o en los que no hay importe y
  // tampoco es un 0 conocido.
  function rayado(M, v, i) {
    const tramos = [];
    if (!v.ok) return tramos;
    for (let j = M.j0; j <= M.j1; j++) {
      const r = llegada(M, v, j), c = M.cel.get(i + '|' + j), hay = r.enteros.length || r.parte.length;
      if (!hay && vacia(c)) continue;
      if (hay && (M.venues.length < 2 || r.enteros.length === M.venues.length) && !(r.duda.length && vacia(c))) continue;
      const u = tramos[tramos.length - 1];
      if (u && u[1] === j) u[1] = j + 1; else tramos.push([j, j + 1]);
    }
    return tramos.map((t) => t.map((j) => j * M.blk));
  }

  // Para el pie: entre qué precios llegan cuántos venues, en la última vela con dato.
  function textoAlcance(M) {
    const v = M.velas.filter((x) => x.ok).pop();
    if (!v || !isFinite(M.j0)) return '';
    const dd = M.blk < 1 ? 2 : 0, por = {};
    for (let j = M.j0; j <= M.j1; j++) {
      const c = llegada(M, v, j).enteros.length;
      for (let k = 1; k <= c; k++) {
        const us = por[k] || (por[k] = []), u = us[us.length - 1];
        if (u && u[1] === j) u[1] = j + 1; else us.push([j, j + 1]);
      }
    }
    const ks = Object.keys(por).map(Number).sort((x, y) => y - x).filter((k) => !por[k + 1] || String(por[k]) !== String(por[k + 1]));
    if (!ks.length) return 'En la última vela con dato ningún venue cubre entera una franja de este tamaño. ';
    return 'En la última vela con dato, de ' + M.venues.length + ' venues llegan ' +
      ks.map((k, i) => (i ? k + ' o más ' : k + ' ') + por[k].map((u) => 'entre ' + num(u[0] * M.blk, dd) + ' y ' + num(u[1] * M.blk, dd)).join(' y ')).join('; ') + '. ';
  }

  function factorAuto(d) {
    const ex = [];
    (d.velas || []).forEach((v) => tramosDe(v).forEach((q) => q.alguna.forEach((r) => ex.push(r[0], r[1]))));
    if (!ex.length) return 0;
    const rango = (Math.max(...ex) - Math.min(...ex)) / n(d.paso) + 1;
    const i = AGRUPA.findIndex((f) => rango / f <= 140);
    return i < 0 ? AGRUPA.length - 1 : i;
  }

  // El factor con que se pinta lo servido: lo que ya viene agrupado del servidor no se agrupa más.
  function relativo(d) {
    const f = E.agr !== null ? E.agr : n(d.paso) === n(d.paso_base) ? factorAuto(d) : factor() || 0;
    return { f, por: Math.max(1, Math.round(n(d.paso_base) * AGRUPA[f] / n(d.paso))) };
  }

  const RAMPA = [[22, 16, 44], [84, 40, 140], [200, 70, 120], [255, 214, 160]]; // distinta de la capa de ejecutadas
  function color(u) {
    const p = Math.min(1, Math.max(0, u)) * (RAMPA.length - 1), i = Math.min(RAMPA.length - 2, Math.floor(p)), f = p - i;
    return 'rgb(' + [0, 1, 2].map((k) => Math.round(RAMPA[i][k] + (RAMPA[i + 1][k] - RAMPA[i][k]) * f)).join(',') + ')';
  }
  const tot = (c) => (c.cu == null && c.vu == null ? NaN : (c.cu || 0) + (c.vu || 0));

  function dibujar(cv, d, M) {
    const ratio = window.devicePixelRatio || 1, W = cv.parentElement.clientWidth || 800, H = 420;
    cv.width = W * ratio; cv.height = H * ratio; cv.style.width = W + 'px'; cv.style.height = H + 'px';
    const g = cv.getContext('2d');
    g.setTransform(ratio, 0, 0, ratio, 0, 0);
    g.fillStyle = '#2a2f3a'; g.fillRect(0, 0, W, H);
    const L = 70, B = 24, T = 6, R = 8, pw = W - L - R, ph = H - B - T;
    E.geo = { L, T, pw, ph, M };
    if (!M.velas.length || !isFinite(M.lo)) return;
    const filas = Math.round((M.hi - M.lo) / M.blk) + 1, cw = pw / M.velas.length, ch = ph / filas;
    const yDe = (p) => T + (M.hi + M.blk - p) / M.blk * ch;
    g.fillStyle = '#0b121c'; g.fillRect(L, T, pw, ph);
    // FALTA DATO: todo lo que no cubre ningun venue en esa vela, y las velas completas sin dato
    M.velas.forEach((v, i) => {
      const x = L + i * cw, w = Math.max(1, cw);
      if (!v.ok) { g.fillStyle = '#2a2f3a'; g.fillRect(x, T, w, ph); return; }
      const iv = v.alcance.flatMap((q) => q.alguna).sort((a, b) => a[0] - b[0]), un = []; // la unión de todos, en niveles
      iv.forEach((r) => { if (un.length && r[0] <= un[un.length - 1][1] + 1) un[un.length - 1][1] = Math.max(un[un.length - 1][1], r[1]); else un.push(r.slice()); });
      g.fillStyle = '#2a2f3a';
      if (!un.length) { g.fillRect(x, T, w, ph); return; }
      const top = (un[un.length - 1][1] + 1) * M.paso, bot = un[0][0] * M.paso;
      g.fillRect(x, T, w, Math.max(0, yDe(top) - T));
      g.fillRect(x, yDe(bot), w, Math.max(0, T + ph - yDe(bot)));
      for (let k = 0; k + 1 < un.length; k++) g.fillRect(x, yDe(un[k + 1][0] * M.paso), w, yDe((un[k][1] + 1) * M.paso) - yDe(un[k + 1][0] * M.paso));
    });
    const us = [...M.cel.values()].map(tot).filter((u) => u > 0);
    if (M.cel.size) {
      const mn = Math.min(...us), mx = Math.max(...us), lg = (u) => (mx > mn ? (Math.log(u) - Math.log(mn)) / (Math.log(mx) - Math.log(mn)) : 1);
      M.cel.forEach((c) => {
        const u = tot(c);
        if (!M.velas[c.i].ok || vacia(c)) return;
        g.fillStyle = u > 0 ? color(lg(u)) : '#2a2f3a';
        g.fillRect(L + c.i * cw, yDe(c.nv + M.blk), Math.max(1.5, cw), Math.max(2, ch));
      });
    }
    // RAYADO: franjas que no cubren enteras todos los venues de la suma, o sin importe y sin ser un 0 conocido. Va encima del
    // color, que no cambia.
    const cortos = M.velas.map((v, i) => rayado(M, v, i));
    g.fillStyle = 'rgba(147,166,190,.4)';
    for (let x = L + 1; x < L + pw; x += 6) {
      cortos[Math.min(M.velas.length - 1, Math.floor((x - L) / cw))].forEach(([a, b]) => g.fillRect(x, yDe(b), 1, yDe(a) - yDe(b)));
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
  }

  function tip(e) {
    const t = el('libro-tip'), cv = el('libro-cv');
    if (!t || !E.geo || !E.geo.M.velas.length || !isFinite(E.geo.M.lo)) return;
    const r = cv.getBoundingClientRect(), x = e.clientX - r.left, y = e.clientY - r.top, { L, T, pw, ph, M } = E.geo;
    if (x < L || x > L + pw || y < T || y > T + ph) { t.hidden = true; return; }
    const i = Math.min(M.velas.length - 1, Math.floor((x - L) / (pw / M.velas.length)));
    const filas = Math.round((M.hi - M.lo) / M.blk) + 1;
    const j = M.j1 - Math.min(filas - 1, Math.floor((y - T) / (ph / filas))), nv = j * M.blk;
    const v = M.velas[i], c = M.cel.get(i + '|' + j), q = llegada(M, v, j);
    const dd = M.blk < 1 ? 2 : 0;
    let h = '<b>' + fecha(v.t) + ' CDMX</b><br>' + num(nv, dd) + ' — ' + num(nv + M.blk, dd) + '<br>';
    const cub = q.enteros.concat(q.parte), N = M.venues.length;
    const cuantos = N < 2 ? '' : '<br><span class="' + (q.enteros.length < N ? 'warn' : 'mut') + '">llegan ' + q.enteros.length + ' de ' + N + ' venues' +
      (q.parte.length ? ' · solo a una parte: ' + esc(q.parte.join(', ')) : '') + (q.no.length ? (M.grueso ? ' · no llegan por los dos lados (si conocen uno, va en el total): ' : ' · no llegan: ') + esc(q.no.join(', ')) : '') + '</span>';
    if (!v.ok) h += '<span class="warn">FALTA DATO en esta vela</span>';
    else if (!cub.length && vacia(c)) h += '<span class="warn">FALTA DATO: ningún venue cubre este nivel</span>';
    else if (vacia(c) && q.duda.length) h += '<span class="warn">0 en lo que se vio, no un 0 conocido</span><br><span class="mut">no llegan a toda la franja en todas las fotos de la vela: ' + esc(q.duda.join(', ')) + '</span>' + cuantos;
    else if (vacia(c)) h += '<span class="mut">0 conocido (cubren ' + esc(cub.join(', ')) + ')</span>' + cuantos;
    else if (!(tot(c) > 0)) h += '<span class="warn">FALTA DATO</span><br>compra ' + short(c.cu) + ' · venta ' + short(c.vu);
    else h += (cub.length ? '' : '<span class="warn">incompleto: ningún venue llega a toda la franja por los dos lados</span><br>') + 'en reposo ' + short(tot(c)) + '<br><span class="mut">compra ' + short(c.cu) + ' · venta ' + short(c.vu) + '</span>' + cuantos;
    t.innerHTML = h; t.hidden = false;
    t.style.left = Math.min(r.width - 220, x + 14) + 'px'; t.style.top = (y + 14) + 'px';
  }

  function pintar() {
    const c = E.cache[key()];
    let cuerpo, pie = '', et, f = factor(), M = null;
    const ult = Object.values(E.cache).find((q) => q.datos);
    const venues = (c && c.datos && c.datos.venues) || (ult && ult.datos.venues) || [];
    if (!c) { cuerpo = '<div class="empty">Cargando…</div>'; et = '<span class="mut">cargando</span>'; }
    else if (!c.datos) { cuerpo = '<div class="empty">FALTA DATO · ' + esc(c.error) + '</div>'; et = '<span class="warn"><b>FALTA DATO</b></span>'; }
    else {
      const d = c.datos;
      const rel = relativo(d);
      f = rel.f; M = matriz(d, rel.por);
      cuerpo = '<div class="lienzo"><canvas id="libro-cv"></canvas><div id="libro-tip" class="tip" hidden></div></div>';
      const e = d.estado || {}, inv = /INVENTAD/i.test(String(d.aviso || '') + String(d.que || ''));
      et = inv ? '<span class="warn"><b>DATOS INVENTADOS</b> · forma contratada, no del backend</span>' : '<span class="mut">backend · edad ' + num(n(d.edad_s) + (ahoraS() - c.t), 0) + ' s</span>';
      pie = '<p class="mut sup">Velas: <b>' + esc(e.velas_hecho ?? 'FALTA DATO') + '</b> HECHO · <b>' + esc(e.velas_falta_dato ?? 'FALTA DATO') + '</b> FALTA DATO. ' + esc(d.celdas) + ' celdas de ' + esc(d.tope_celdas) + ' posibles; estadística por vela: ' + esc(d.estadistica) + '; foto cada ' + esc(d.cada_s) + ' s. ' +
        'Color = USD en reposo (compra + venta), escala logarítmica, de poco a mucho. <b>Gris = FALTA DATO</b>: ahí no llega ningún venue; no es cero. Dentro de lo cubierto, un nivel sin color es 0 conocido; si además tiene rayas, valía 0 en las fotos que llegan a él y en las demás de la vela no se sabe. ' +
        (M.venues.length > 1 ? '<b>Rayado = no llegan todos los venues</b>: el total es solo el de los que llegan' + (M.grueso ? ' y, a este paso, el lado que otro conozca' : '') + ', no se estima lo que falta, y puede ser menor por eso y no por haber menos órdenes. ' + textoAlcance(M) : '') +
        TEXTO_EST[E.est](n((d.velas[0] || {}).fotos_esperadas) === 1, M.venues.length > 1) +
        'Es el libro en reposo, que se puede retirar antes de ejecutarse: no se afirma que prediga precio. Sin color de dirección. ' + (inv ? '<span class="warn"><b>Estos datos son inventados para probar la pantalla.</b></span> ' : '') +
        (c.error ? '<span class="warn"><b>Última actualización fallida:</b> ' + esc(c.error) + '; se muestra el dato anterior.</span>' : '') + '</p>';
    }
    const paso = E.base[E.activo] || NaN;
    const vbtn = [null, ...venues].map((v) => '<button data-venue="' + esc(v || '') + '" class="' + ((E.venue || null) === v ? 'on' : '') + '">' + esc(v ? v.replace('_', ' ') : 'Suma') + '</button>').join('');
    el('libro').innerHTML = '<article><div class="row"><h2>Mapa de calor · libro en reposo · ' + E.activo + '</h2><small>' + et + '</small></div>' +
      '<div class="tools">' + VENTANAS.map((v) => '<button data-lven="' + v.id + '" class="' + (v.id === E.ven ? 'on' : '') + '">' + v.t + '</button>').join('') + '</div>' +
      '<div class="tools sup"><span class="mut">Venue:</span>' + vbtn + '</div>' +
      '<div class="tools sup"><span class="mut">Por vela:</span>' + ESTAD.map((s) => '<button data-lest="' + s.k + '" class="' + (s.k === E.est ? 'on' : '') + '">' + s.t + '</button>').join('') +
      '<span class="mut">&nbsp; Nivel (USD por fila):</span>' + AGRUPA.map((a, i) => '<button data-lagr="' + i + '" class="' + (i === f ? 'on' : '') + '">' + (isFinite(paso) ? num(paso * a, paso < 1 ? 2 : 0) : '×' + a) + '</button>').join('') + '</div>' +
      cuerpo + pie + '</article>';
    if (c && c.datos) {
      dibujar(el('libro-cv'), c.datos, M);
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
    else if (D.lagr !== undefined) { E.agr = +D.lagr; pintar(); if (E.est === 'maximo') cargar(); return; }
    else return;
    pintar(); cargar();
  });
  document.addEventListener('terminal-activo', (e) => { E.activo = e.detail; E.agr = null; E.venue = null; pintar(); cargar(); });
  window.addEventListener('resize', () => { const c = E.cache[key()]; if (c && c.datos && el('libro-cv')) dibujar(el('libro-cv'), c.datos, matriz(c.datos, relativo(c.datos).por)); });
  setInterval(() => { if (!document.hidden) cargar(); }, 15000);
  pintar();
  cargar();
})();
