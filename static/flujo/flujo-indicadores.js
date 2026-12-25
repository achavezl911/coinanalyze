'use strict';
/* LOS INDICADORES bajo el footprint (campana 146, OF-5a): delta por vela, CVD, interes abierto (Binance y Bybit) y su
 * cambio, funding y el predicho, largos/cortos y liquidaciones (las de 5 min y las sueltas); y las MARCAS de las
 * operaciones grandes sobre el footprint.
 * ---------------------------------------------------------------------------
 * EL MISMO EJE DE TIEMPO: los paneles se pintan en el MISMO fotograma que el footprint (flujo-dibujo.js llama aqui al
 * acabar), con su geometria: el mismo ancho, el mismo `fin` y las mismas `ver` velas. Un instante t cae en
 * x = x(0) - bs/2 + (t - t0) / marco * bs, como las capas de OF-3.
 *
 * DE DONDE SALE CADA PANEL Y LO QUE DICE (cada uno lo escribe en su cabecera):
 *   delta, CVD          las velas del footprint que ya se pidieron (su familia, su cobertura). El CVD empieza en la
 *                       PRIMERA vela de la ventana y, tras un HUECO, vuelve a empezar en 0: lo que no se escucho no se
 *                       suma ni se supone. Una vela incompleta suma lo que se escucho y lleva su marca.
 *   OI, funding, L/C,   /api/orderflow/indicadores: series de 5 min de Coinalyze (su BTCUSDT_PERP.A es BINANCE), en
 *   liquidaciones       cubos de max(5 min, marco): con velas de 1 min, un ESCALON de 5 velas. Un cubo sin dato es
 *                       HUECO (o pendiente, si aun no tocaba): nunca un cero. Las liquidaciones de 5 min sin fila
 *                       son cero solo si el barrido de la ingesta las certifica (lo dice el servidor).
 *   sueltas             las liquidaciones de binance y bybit una a una, desde su retencion (12 h en 140): puntos.
 *   grandes             /api/orderflow/grandes de la familia: un circulo en su vela, a su hora y a su precio.
 *
 * EL CONTRATO (lo lee K112): `window.FLUJO_INDICADORES`, apuntado donde se dibuja: por panel su clave, el TEXTO de su
 * cabecera tal como se paso a fillText, su caja, su escala, y por punto su instante, su x, su valor servido (o
 * recalculado: el CVD, en texto exacto), su y y su estado; los huecos y las marcas. Las grandes, en
 * `FLUJO_PINTADO.grandes`. Lo que no se pinta no se apunta. */

const IND_PANEL = { ALTO: 88, CABEZA: 16, PIE: 6 };
const IND_COLOR = {
  linea: '#e6e9ee', segunda: '#b48cff', ambar: '#e6b75a', mudo: '#5b6472', cero: 'rgba(255,255,255,0.18)',
  hueco: 'rgba(230,183,90,0.10)', pendiente: 'rgba(136,145,160,0.10)',
};
// Los paneles, en su orden de arriba a abajo, y lo que necesita cada uno de /api/orderflow/indicadores
const IND_PANELES = ['delta', 'cvd', 'oi', 'oib', 'funding', 'ls', 'liq'];
const IND_SERIE = { oi: ['oi_binance'], oib: ['oi_bybit'], funding: ['funding', 'funding_predicho'],
                    ls: ['largos_cortos'], liq: ['liquidaciones'] };
const RUTA_IND = '/api/orderflow/indicadores';
const RUTA_GRANDES = '/api/orderflow/grandes';
const IND = { datos: null, grandes: null, fallos: [], pide: 0, canvas: null, ctx: null, pr: 1, W: 0, H: 0, cuadros: 0,
              de: null, pedido: 0, leido: null };
// U-05: en vivo se vuelven a pedir cada IND_REFRESCO_S, no solo con la vela nueva (en 1d eso era un dia). La ruta,
// con la ventana de la pantalla, tarda 1-2 s en 4h y 1d (140, 2026-11-23, harness/bin/api)
const IND_REFRESCO_S = 60;

/* ------------------------------------------------------------- lo puro (node --test y K112 lo recalculan)
 * (deEntero, decimales y entero son de flujo-calculo.js) */
/* El CVD de las velas de la ventana, EXACTO (BigInt sobre el texto servido): desde la primera vela y, tras un hueco,
 * desde 0 otra vez. -> [{ts, valor (texto) | null, origen (ts de su primera vela) | null}] */
function cvdDe(velas) {
  let e = 0;
  velas.forEach((v) => { e = Math.max(e, decimales(v.delta)); });
  let acum = 0n;
  let origen = null;
  return velas.map((v) => {
    if (v.estado === 'hueco' || sinOir(v)) {
      origen = null;
      return { ts: v.ts, valor: null, origen: null };
    }
    if (origen === null) {
      origen = v.ts;
      acum = 0n;
    }
    acum += entero(v.delta, e);
    return { ts: v.ts, valor: deEntero(acum, e), origen };
  });
}

/* El ultimo precio a cada hora en que acaba una vela: ms -> cierre. Una vela abierta o sin cierre no acaba nada. */
function cierresDe(velas, marcoMs) {
  return new Map(velas.filter((v) => v.estado !== 'abierta' && Number(v.cierre) > 0)
    .map((v) => [Date.parse(v.ts) + marcoMs, Number(v.cierre)]));
}

/* PAN-2: el cambio del interes abierto de un cubo al siguiente, en MONEDAS: cada nivel (USD) entre el ultimo precio de SU cubo. En USD
 * la barra llevaba dentro el precio. Solo entre dos cubos COMPLETOS y seguidos con su precio; si falta algo, null y no se pinta barra. */
function cambiosDe(cubos, cierres, cuboMs) {
  const monedas = cubos.map((c) => {
    const precio = cierres.get(Date.parse(c.ts) + cuboMs);
    return c.estado === 'completo' && c.valores && precio ? Number(c.valores.oi) / precio : null;
  });
  return cubos.map((c, i) => ({ ts: c.ts, valor: i && monedas[i] !== null && monedas[i - 1] !== null ? monedas[i] - monedas[i - 1] : null }));
}

/* La cabecera de un panel: su fuente y su alcance, tal como se escriben. */
function tituloPanel(clave, d, ctx) {
  const s = (k) => d.series[k];
  const esc = d ? 'escalon de ' + d.cubo_minutos + ' min' : ''; // delta y CVD no usan la ruta de las series
  switch (clave) {
    case 'delta':
      return 'delta por vela · ' + ctx.familia + ' (celdas de OF-1) · compra - venta del agresor, en ' + ctx.unidad;
    case 'cvd':
      return 'CVD · ' + ctx.familia + ' · desde ' + ctx.origen + ' (inicio de la ventana) · tras un hueco vuelve a 0';
    case 'oi':
    case 'oib':
      return s(IND_SERIE[clave][0]).fuente + ' · ' + esc + ' · nivel en USD · barras: su cambio en monedas';
    case 'funding':
      return s('funding').fuente + ' · y el predicho (discontinuo) · ' + esc + ' · ' + s('funding').unidad;
    case 'ls':
      return s('largos_cortos').fuente + ' · % de cuentas en largo · ' + esc;
    case 'liq':
      return s('liquidaciones').fuente + ' · largos abajo, cortos arriba · ' + esc + ' · puntos: ' + d.sueltas.fuente
        .replace('liquidaciones sueltas · ', 'sueltas de ') + ', desde ' + d.sueltas.desde_dato.slice(11, 16) + 'Z';
    default:
      return clave;
  }
}

/* ------------------------------------------------------------- pedir */
function indicadoresQuePide(e) {
  return (e.ind || []).filter((c) => IND_SERIE[c]);
}

/* Pide lo que la vista necesita de la ventana del footprint (`w`): las series (si algun panel las usa) y las grandes
 * (si sus marcas estan encendidas). La ultima peticion manda; lo que no llega se dice con su codigo. */
async function cargaIndicadores(e, w, alAcabar) {
  const mia = ++IND.pide;
  IND.pedido = reloj(); // la cadencia cuenta desde la PETICION: una ruta lenta no se pisa a si misma
  const de = e.activo + '/' + e.marco + '/' + e.familia;
  if (IND.de !== de) { // I1: lo pintado es de OTRO activo o marco: fuera antes de pedir, no al llegar
    Object.assign(IND, { de, datos: null, grandes: null, leido: null });
  }
  const pide = [];
  if (indicadoresQuePide(e).length || (e.ind || []).includes('liqp')) {
    pide.push(['indicadores', RUTA_IND, { symbol: e.activo, desde: w.desde, hasta: w.hasta, marco: e.marco }]);
  }
  if ((e.ind || []).includes('grandes')) {
    pide.push(['grandes', RUTA_GRANDES, { symbol: e.activo, desde: w.primera || w.desde, hasta: w.hasta,
                                          venues: FAMILIAS[e.familia].venues.join(','), limit: 5000 }]);
  }
  if (!pide.some(([n]) => n === 'indicadores')) IND.datos = null;
  if (!pide.some(([n]) => n === 'grandes')) IND.grandes = null;
  const sobres = await Promise.all(pide.map(([, ruta, q]) => pedirFirme(ruta, q, () => mia === IND.pide && IND.de === de)));
  if (mia !== IND.pide || IND.de !== de) return; // ni la de una peticion que ya no es la ultima, ni la de otra vista
  IND.leido = reloj(); // la edad se mide desde la LLEGADA; la escribe pintaEstado cada segundo
  IND.fallos = [];
  pide.forEach(([nombre], i) => {
    const s = sobres[i];
    if (alAcabar) alAcabar(s);
    if (!s.ok) {
      IND.fallos.push([nombre, s]);
      if (nombre === 'indicadores') IND.datos = null;
      else IND.grandes = null;
      return;
    }
    if (nombre === 'indicadores') IND.datos = s.datos;
    else IND.grandes = s.datos;
  });
}

/* ------------------------------------------------------------- el lienzo de los paneles */
function creaIndicadores(canvas) {
  IND.canvas = canvas;
  IND.ctx = canvas.getContext('2d');
  IND.pr = window.devicePixelRatio || 1;
  return IND;
}

/* El alto de la caja de los paneles: lo fija la VISTA (su hash), no el dato, para que el footprint no salte. */
function panelesDe(e) {
  return e.modo === 'tpo' ? [] : IND_PANELES.filter((c) => (e.ind || []).includes(c));
}

function midePaneles(e) {
  const caja = IND.canvas.parentElement;
  const n = panelesDe(e).length;
  caja.hidden = !n;
  caja.style.height = n * IND_PANEL.ALTO + 'px';
  document.body.classList.toggle('con-ind', !!n);
}

/* Pinta los paneles con la geometria del footprint que se acaba de pintar: g (ancho, bs, x), m (el modelo), i0..i1
 * (las velas visibles). Llamado desde flujo-dibujo.js, en el mismo fotograma. */
function pintaIndicadores(g, m, i0, i1) {
  const e = VISTA;
  const lista = panelesDe(e);
  const reg = { cuadro: ++IND.cuadros, paneles: [], ancho: 0, alto: 0 };
  if (!IND.canvas || !lista.length || !m || !m.velas.length) {
    window.FLUJO_INDICADORES = reg;
    return reg;
  }
  const r = IND.canvas.parentElement.getBoundingClientRect();
  const W = Math.max(200, Math.floor(r.width));
  const Hh = lista.length * IND_PANEL.ALTO;
  if (W !== IND.W || Hh !== IND.H) {
    IND.W = W;
    IND.H = Hh;
    IND.canvas.width = W * IND.pr;
    IND.canvas.height = Hh * IND.pr;
    IND.canvas.style.width = W + 'px';
    IND.canvas.style.height = Hh + 'px';
  }
  const ctx = IND.ctx;
  ctx.setTransform(IND.pr, 0, 0, IND.pr, 0, 0);
  ctx.fillStyle = COLOR.fondo;
  ctx.fillRect(0, 0, W, Hh);
  const mMs = FLUJO_MARCOS[m.marco] * 60000;
  const t0 = Date.parse(m.velas[0].ts);
  const xT = (ms) => g.x(0) - g.bs / 2 + ((ms - t0) / mMs) * g.bs;
  Object.assign(reg, { ancho: W, alto: Hh, pr: IND.pr,
                       eje: { ancho: g.ancho, bs: g.bs, x0: g.x(0), t0: m.velas[0].ts, marco: m.marco } });
  const ctxTit = { familia: FAMILIAS[m.familia].rotulo, unidad: m.unidad === 'usd' ? 'USD' : m.activo,
                   origen: m.velas[0].ts.slice(11, 16) + 'Z' };
  lista.forEach((clave, k) => {
    const y0 = k * IND_PANEL.ALTO;
    const caja = { clave, y0, y1: y0 + IND_PANEL.ALTO, arriba: y0 + IND_PANEL.CABEZA,
                   abajo: y0 + IND_PANEL.ALTO - IND_PANEL.PIE, puntos: [], huecos: [], marcas: [], cambios: [] };
    ctx.strokeStyle = COLOR.rejilla;
    ctx.beginPath();
    ctx.moveTo(0, y0 + 0.5);
    ctx.lineTo(W, y0 + 0.5);
    ctx.stroke();
    const necesita = IND_SERIE[clave];
    let titulo = null;
    if (necesita && !IND.datos) {
      const fallo = IND.fallos.find(([n]) => n === 'indicadores');
      titulo = clave + ' · ' + (fallo ? (fallo[1].http === 503 ? sinDato(fallo[1]) : 'ERROR HTTP ' + fallo[1].http) : 'pidiendo…');
      caja.sin_dato = true;
    } else {
      titulo = tituloPanel(clave, IND.datos, ctxTit);
    }
    ctx.font = '9px ui-monospace, monospace';
    ctx.textAlign = 'left';
    ctx.textBaseline = 'middle';
    ctx.fillStyle = caja.sin_dato ? IND_COLOR.ambar : COLOR.eje;
    ctx.fillText(titulo, 6, y0 + IND_PANEL.CABEZA / 2);
    caja.titulo = titulo;
    if (!caja.sin_dato) {
      ctx.save();
      ctx.beginPath();
      ctx.rect(0, caja.arriba, g.ancho, caja.abajo - caja.arriba);
      ctx.clip();
      if (necesita) sinPedir(ctx, caja, g, xT, IND.datos, m);
      if (clave === 'delta') pintaDelta(ctx, caja, g, m, i0, i1);
      else if (clave === 'cvd') pintaCvd(ctx, caja, g, m, i0, i1);
      else if (clave === 'liq') pintaLiq(ctx, caja, g, xT, IND.datos);
      else pintaSerie(ctx, caja, g, xT, IND.datos, clave, cierresDe(m.velas, mMs));
      ctx.restore();
      ejeDe(ctx, caja, g, clave === 'funding' ? 4 : clave === 'ls' ? 2 : 0);
    }
    reg.paneles.push(caja);
  });
  window.FLUJO_INDICADORES = reg;
  return reg;
}

function escalaDe(vals, centro) {
  const xs = vals.filter((v) => Number.isFinite(v));
  let lo = xs.length ? Math.min(...xs) : 0;
  let hi = xs.length ? Math.max(...xs) : 1;
  if (centro !== undefined) {
    const mx = Math.max(Math.abs(lo - centro), Math.abs(hi - centro)) || 1;
    lo = centro - mx;
    hi = centro + mx;
  } else if (hi === lo) {
    lo -= Math.abs(lo) * 0.001 || 1;
    hi += Math.abs(hi) * 0.001 || 1;
  }
  const margen = (hi - lo) * 0.06;
  return { lo: lo - margen, hi: hi + margen };
}

function yDe(caja, esc) {
  return (v) => caja.arriba + ((esc.hi - v) / (esc.hi - esc.lo)) * (caja.abajo - caja.arriba);
}

function ejeDe(ctx, caja, g, dec) {
  if (!caja.escala) return;
  ctx.font = '9px ui-monospace, monospace';
  ctx.textAlign = 'left';
  ctx.fillStyle = COLOR.eje;
  const y = yDe(caja, caja.escala);
  [caja.escala.hi, caja.escala.lo].forEach((v, k) => {
    const yy = k ? caja.abajo - 4 : caja.arriba + 4;
    ctx.fillText(dec ? v.toFixed(dec) : cifraE04(String(v), 2), g.ancho + 6, yy); // E-04 (OF-6a)
  });
  if (caja.escala.lo < 0 && caja.escala.hi > 0) {
    ctx.strokeStyle = IND_COLOR.cero;
    ctx.beginPath();
    ctx.moveTo(0, Math.round(y(0)) + 0.5);
    ctx.lineTo(g.ancho, Math.round(y(0)) + 0.5);
    ctx.stroke();
  }
}

/* Un hueco (o un pendiente) es una banda rayada de su ancho: nunca una barra ni un punto a cero. */
function pintaHueco(ctx, caja, x0, x1, estado) {
  ctx.fillStyle = estado === 'pendiente' ? IND_COLOR.pendiente : IND_COLOR.hueco;
  ctx.fillRect(x0, caja.arriba, Math.max(1, x1 - x0), caja.abajo - caja.arriba);
  caja.huecos.push({ x0: Math.round(x0 * 10) / 10, x1: Math.round(x1 * 10) / 10, estado });
}

function pintaDelta(ctx, caja, g, m, i0, i1) {
  const vis = [];
  for (let i = i0; i <= i1; i++) vis.push(m.velas[i]);
  caja.escala = escalaDe(vis.filter((v) => v.estado !== 'hueco').map((v) => Number(v.delta)), 0);
  const y = yDe(caja, caja.escala);
  for (let i = i0; i <= i1; i++) {
    const v = m.velas[i];
    const w = Math.max(1, Math.floor(g.bs * 0.86));
    const x0 = Math.round(g.x(i) - w / 2);
    if (v.estado === 'hueco' || sinOir(v)) {
      pintaHueco(ctx, caja, x0, x0 + w, 'hueco');
      caja.huecos[caja.huecos.length - 1].ts = v.ts;
      continue;
    }
    const d = Number(v.delta);
    const ya = Math.round(y(Math.max(0, d)));
    const yb = Math.round(y(Math.min(0, d)));
    ctx.fillStyle = rgba(d > 0 ? COLOR.compra : d < 0 ? COLOR.venta : COLOR.neutro, 0.75);
    ctx.fillRect(x0, ya, w, Math.max(1, yb - ya));
    if (v.estado === 'incompleta' || v.estado === 'abierta') {
      ctx.setLineDash(v.estado === 'abierta' ? [2, 2] : []);
      ctx.strokeStyle = v.estado === 'abierta' && !(v.faltan > 0) ? COLOR.eje : IND_COLOR.ambar;
      ctx.strokeRect(x0 - 0.5, ya - 0.5, w + 1, Math.max(1, yb - ya) + 1);
      ctx.setLineDash([]);
    }
    caja.puntos.push({ ts: v.ts, x0, ancho: w, valor: v.delta, y0: ya, y1: Math.max(ya + 1, yb), estado: v.estado });
  }
}

function pintaCvd(ctx, caja, g, m, i0, i1) {
  const todos = cvdDe(m.velas);
  const vis = todos.slice(i0, i1 + 1);
  caja.escala = escalaDe(vis.filter((p) => p.valor !== null).map((p) => Number(p.valor)));
  const y = yDe(caja, caja.escala);
  ctx.strokeStyle = IND_COLOR.linea;
  ctx.lineWidth = 1.5;
  let abierto = false;
  ctx.beginPath();
  for (let i = i0; i <= i1; i++) {
    const p = todos[i];
    const v = m.velas[i];
    if (p.valor === null) {
      const w = Math.max(1, Math.floor(g.bs * 0.86));
      pintaHueco(ctx, caja, Math.round(g.x(i) - w / 2), Math.round(g.x(i) - w / 2) + w, 'hueco');
      caja.huecos[caja.huecos.length - 1].ts = v.ts;
      abierto = false;
      continue;
    }
    const x = Math.round(g.x(i) * 10) / 10;
    const yy = Math.round(y(Number(p.valor)) * 10) / 10;
    if (!abierto || p.origen === p.ts) ctx.moveTo(x, yy);
    else ctx.lineTo(x, yy);
    abierto = true;
    caja.puntos.push({ ts: v.ts, x, valor: p.valor, y: yy, estado: v.estado, origen: p.origen, falta: v.faltan > 0 });
  }
  ctx.stroke();
  ctx.lineWidth = 1;
  caja.puntos.forEach((p) => {
    if (p.estado !== 'incompleta' && p.estado !== 'abierta') return;
    ctx.fillStyle = p.estado === 'abierta' && !p.falta ? COLOR.eje : IND_COLOR.ambar;
    ctx.fillRect(p.x - 2, p.y - 2, 4, 4);
    caja.marcas.push({ ts: p.ts, que: p.estado });
  });
}

/* (PAG-1 F14) lo que la pagina no pidio (mas atras del tope de la ruta): rayado, como cualquier tramo sin dato. */
function sinPedir(ctx, caja, g, xT, d, m) {
  const x = Math.min(g.ancho, xT(Date.parse(d.desde)));
  const x0 = Math.max(0, xT(Date.parse(m.velas[0].ts)));
  if (x > x0) {
    pintaHueco(ctx, caja, x0, x, 'sin pedir');
    caja.huecos[caja.huecos.length - 1].ts = 'antes de ' + d.desde;
  }
}

/* Una o dos series de 5 min como ESCALONES: cada cubo, una linea horizontal de su inicio a su fin; un cubo sin dato,
 * un hueco rayado. (PAG-1 F13) Un cubo INCOMPLETO lleva el marco ambar del de liquidaciones, y su linea (y la del que
 * esta en curso) solo llega hasta la parte de sus puntos que hay: no sigue por donde no hay dato. OI y OI de Bybit llevan ademas su CAMBIO de cubo a cubo en barras (abajo, escala propia). */
function pintaSerie(ctx, caja, g, xT, d, clave, cierres) {
  const cMs = d.cubo_minutos * 60000;
  const series = IND_SERIE[clave].map((k) => d.series[k]);
  const campo = { oi: 'oi', oib: 'oi', funding: 'funding', ls: 'largos' }[clave];
  const visibles = (s) => s.cubos.filter((c) => xT(Date.parse(c.ts) + cMs) > 0 && xT(Date.parse(c.ts)) < g.ancho);
  const vals = [];
  series.forEach((s) => visibles(s).forEach((c) => { if (c.valores) vals.push(Number(c.valores[campo])); }));
  caja.escala = escalaDe(vals);
  const y = yDe(caja, caja.escala);
  series.forEach((s, k) => {
    const segunda = k === 1;
    ctx.strokeStyle = segunda ? IND_COLOR.segunda : IND_COLOR.linea;
    ctx.setLineDash(segunda ? [4, 3] : []);
    let ant = null;
    visibles(s).forEach((c) => {
      const x0 = xT(Date.parse(c.ts));
      const x1 = xT(Date.parse(c.ts) + cMs);
      if (!c.valores) {
        if (!segunda) {
          pintaHueco(ctx, caja, x0, x1, c.estado);
          caja.huecos[caja.huecos.length - 1].ts = c.ts;
        }
        ant = null;
        return;
      }
      const yy = Math.round(y(Number(c.valores[campo])) * 10) / 10;
      const parte = parteCubo(c);
      const xf = x0 + (x1 - x0) * parte;
      if (c.estado === 'incompleto' && !segunda) {
        ctx.save();
        ctx.setLineDash([]);
        ctx.strokeStyle = IND_COLOR.ambar;
        ctx.strokeRect(x0 + 0.5, caja.arriba + 0.5, Math.max(1, x1 - x0 - 1), caja.abajo - caja.arriba - 1);
        ctx.restore();
      }
      ctx.beginPath();
      if (ant !== null) {
        ctx.moveTo(x0, ant);
        ctx.lineTo(x0, yy);
      }
      ctx.moveTo(x0, yy);
      ctx.lineTo(xf, yy);
      ctx.stroke();
      ant = parte === 1 ? yy : null;
      caja.puntos.push({ serie: IND_SERIE[clave][k], ts: c.ts, x0: Math.round(x0 * 10) / 10,
                         x1: Math.round(xf * 10) / 10, valor: c.valores[campo], y: yy, estado: c.estado });
    });
    ctx.setLineDash([]);
  });
  if (clave === 'oi' || clave === 'oib') {
    const s = series[0];
    const cambios = cambiosDe(s.cubos, cierres, cMs);
    const vis = cambios.filter((c) => xT(Date.parse(c.ts) + cMs) > 0 && xT(Date.parse(c.ts)) < g.ancho);
    const mx = Math.max(0, ...vis.map((c) => Math.abs(c.valor || 0))) || 1; // monedas: un cambio de menos de 1 tambien llena su escala
    caja.escala_cambio = { max: mx, base: caja.abajo, alto: Math.round((caja.abajo - caja.arriba) * 0.35) };
    vis.forEach((c) => {
      if (c.valor === null) return;
      const h = Math.max(1, Math.round((Math.abs(Number(c.valor)) / mx) * caja.escala_cambio.alto));
      const x0 = xT(Date.parse(c.ts));
      const x1 = xT(Date.parse(c.ts) + cMs);
      ctx.fillStyle = rgba(Number(c.valor) >= 0 ? COLOR.compra : COLOR.venta, 0.45);
      ctx.fillRect(x0 + 1, caja.abajo - h, Math.max(1, x1 - x0 - 2), h);
      caja.cambios.push({ ts: c.ts, x0: Math.round(x0 * 10) / 10, x1: Math.round(x1 * 10) / 10, valor: c.valor, alto: h });
    });
  }
}

/* Liquidaciones: las de 5 min, barras (largos liquidados hacia abajo, cortos hacia arriba); las sueltas, puntos a su
 * hora (arriba los cortos, abajo los largos), con un radio por su tamano. Antes de su retencion no hay sueltas. */
function pintaLiq(ctx, caja, g, xT, d) {
  const s = d.series.liquidaciones;
  const cMs = d.cubo_minutos * 60000;
  const vis = s.cubos.filter((c) => xT(Date.parse(c.ts) + cMs) > 0 && xT(Date.parse(c.ts)) < g.ancho);
  const mx = Math.max(...vis.filter((c) => c.valores).map((c) => Math.max(Number(c.valores.largos),
                                                                         Number(c.valores.cortos))), 0);
  caja.escala = { lo: -(mx || 1) * 1.06, hi: (mx || 1) * 1.06 };
  const y = yDe(caja, caja.escala);
  const y0 = Math.round(y(0));
  vis.forEach((c) => {
    const x0 = xT(Date.parse(c.ts));
    const x1 = xT(Date.parse(c.ts) + cMs);
    if (!c.valores) {
      pintaHueco(ctx, caja, x0, x1, c.estado);
      caja.huecos[caja.huecos.length - 1].ts = c.ts;
      return;
    }
    const yc = Math.round(y(Number(c.valores.cortos)));
    const yl = Math.round(y(-Number(c.valores.largos)));
    ctx.fillStyle = rgba(COLOR.compra, 0.7);
    if (yc < y0) ctx.fillRect(x0 + 1, yc, Math.max(1, x1 - x0 - 2), y0 - yc);
    ctx.fillStyle = rgba(COLOR.venta, 0.7);
    if (yl > y0) ctx.fillRect(x0 + 1, y0, Math.max(1, x1 - x0 - 2), yl - y0);
    if (c.estado !== 'completo') {
      ctx.strokeStyle = IND_COLOR.ambar;
      ctx.strokeRect(x0 + 0.5, caja.arriba + 0.5, Math.max(1, x1 - x0 - 1), caja.abajo - caja.arriba - 1);
    }
    caja.puntos.push({ ts: c.ts, x0: Math.round(x0 * 10) / 10, x1: Math.round(x1 * 10) / 10, largos: c.valores.largos,
                       cortos: c.valores.cortos, y_cortos: yc, y_largos: yl, estado: c.estado });
  });
  // antes de la retencion de las sueltas no hay dato: se raya (no es «ninguna»)
  caja.sin_sueltas = sinDatoLiq(d.sueltas, Date.parse(d.desde), Date.parse(d.hasta)).map((s) => (
    { x0: Math.max(0, xT(s.desde)), x1: Math.min(g.ancho, xT(s.hasta)), motivo: s.motivo }))
    .filter((s) => s.x1 > s.x0);
  ctx.fillStyle = IND_COLOR.pendiente;
  caja.sin_sueltas.forEach((s) => ctx.fillRect(s.x0, caja.arriba, s.x1 - s.x0, 6));
  const mxs = Math.max(1, ...d.sueltas.eventos.map((ev) => Number(ev.usd)));
  d.sueltas.eventos.forEach((ev) => {
    const x = xT(Date.parse(ev.ts));
    if (x < 0 || x > g.ancho) return;
    const r = 1.5 + 3.5 * Math.sqrt(Number(ev.usd) / mxs);
    const yy = ev.lado === 'short' ? caja.arriba + 6 : caja.abajo - 6;
    ctx.fillStyle = ev.lado === 'short' ? COLOR.fuerte_compra : COLOR.fuerte_venta;
    ctx.beginPath();
    ctx.arc(x, yy, r, 0, 2 * Math.PI);
    ctx.fill();
    caja.marcas.push({ ts: ev.ts, exchange: ev.exchange, lado: ev.lado, usd: ev.usd, x: Math.round(x * 10) / 10, y: yy,
                       r: Math.round(r * 10) / 10 });
  });
}

/* ------------------------------------------------------------- las grandes sobre el footprint */
/* Un circulo por operacion grande, en SU vela (a su hora dentro de la vela) y a su precio. Llamado desde
 * flujo-dibujo.js con el contexto del footprint, ya recortado a su ancho. */
/* REMATE 4 (148): donde caeran las grandes, por vela ({ i: [[y, r]] }), con la geometria de pintaGrandes: el
 * footprint solo le quita el carril a la cifra de venta de la fila que una grande puede tapar. */
function grandesPorVela(g, y, m, i0, i1) {
  const d = IND.grandes;
  const out = {};
  if (!d || !(VISTA.ind || []).includes('grandes') || i1 < i0) return out;
  const mMs = FLUJO_MARCOS[m.marco] * 60000;
  const t0 = Date.parse(m.velas[0].ts);
  const usdMax = Math.max(0, ...d.operaciones.map((o) => Number(o.usd) || 0)) || 1;
  d.operaciones.forEach((o) => {
    const i = Math.floor((Date.parse(o.ts) - t0) / mMs);
    if (i < i0 || i > i1) return;
    (out[i] = out[i] || []).push([y(Number(o.precio)), 2 + 4 * Math.sqrt(Math.min(1, Math.max(0, Number(o.usd) / usdMax)))]);
  });
  return out;
}

function pintaGrandes(ctx, g, y, m, i0, i1) {
  const d = IND.grandes;
  if (!d || !(VISTA.ind || []).includes('grandes') || i1 < i0) return null;
  const mMs = FLUJO_MARCOS[m.marco] * 60000;
  const t0 = Date.parse(m.velas[0].ts);
  const out = [];
  // REMATE 3 (148): radio de 2 a 6 px por la raiz del USD sobre la MAYOR servida, en un carril de 8 px dentro del borde
  // izquierdo de su vela (LZ.CARRIL deja ese carril sin cifras): ninguna grande tapa una cifra
  const usdMax = Math.max(0, ...d.operaciones.map((o) => Number(o.usd) || 0)) || 1;
  ctx.save();
  ctx.beginPath();
  ctx.rect(0, g.arriba, g.ancho, g.abajo - g.arriba);
  ctx.clip();
  d.operaciones.forEach((o) => {
    const t = Date.parse(o.ts);
    const i = Math.floor((t - t0) / mMs);
    if (i < i0 || i > i1) return;
    const w = Math.max(1, Math.floor(g.bs * 0.86));
    const x0 = Math.round(g.x(i) - w / 2);
    const x = x0 + 4;
    const yy = y(Number(o.precio));
    const r = 2 + 4 * Math.sqrt(Math.min(1, Math.max(0, Number(o.usd) / usdMax)));
    ctx.beginPath();
    ctx.arc(x, yy, r, 0, 2 * Math.PI);
    ctx.fillStyle = rgba(o.agresor === 'compra' ? COLOR.compra : COLOR.venta, 0.35); // E-02 (OF-6a): los tokens
    ctx.fill();
    ctx.strokeStyle = '#ffffff';
    ctx.lineWidth = 1;
    ctx.stroke();
    out.push({ ts: o.ts, venue: o.venue, id: o.id, agresor: o.agresor, usd: o.usd, precio: o.precio, vela: m.velas[i].ts,
               x: Math.round(x * 10) / 10, y: Math.round(yy * 10) / 10, r: Math.round(r * 10) / 10,
               fuera: yy < g.arriba || yy > g.abajo });
  });
  let sin = null; // I4: si la ruta corto, lo anterior a su operacion mas vieja se raya
  const viejo = d.truncada ? Math.min(...d.operaciones.map((o) => Date.parse(o.ts))) : NaN;
  const iv = Math.floor((viejo - t0) / mMs);
  if (iv > i0) {
    ctx.fillStyle = IND_COLOR.pendiente;
    ctx.fillRect(g.x(i0) - g.bs / 2, g.arriba, g.x(Math.min(iv, i1)) - g.x(i0), 6);
    sin = { hasta: new Date(viejo).toISOString(), motivo: 'la ruta cortó por su tope: lo de antes no está' };
  }
  ctx.restore();
  return { umbral_usd: d.umbral_usd_vigente, truncada: d.truncada, sin_dato: sin, marcas: out };
}

/* LAS LIQUIDACIONES SOBRE EL PRECIO (campana 150, flujo-liq.js): las sueltas de la ventana por encima de LIQ_UMBRAL_USD,
 * un circulo en (su ts, su EJECUCION) con el AREA proporcional a sus USD, encima del footprint (remate 1: no en la p de
 * la orden forzada). window.LIQ_PINTADAS lleva TODAS las de la ventana por encima del umbral con ejecucion (las de fuera
 * de la vista con dibujada=false), window.LIQ_SIN_PRECIO las que no la tienen (no se pintan) y LIQ_REGLA la regla. */
function pintaLiqPrecio(ctx, g, y, m, i0, i1) {
  const d = IND.datos;
  const on = (VISTA.ind || []).includes('liqp') && VISTA.modo !== 'tpo';
  IND.liq = null;
  window.LIQ_REGLA = { umbral_usd: LIQ_UMBRAL_USD, radio: LIQ_RADIO };
  if (!on || !d || !m.velas.length) {
    window.LIQ_PINTADAS = on ? null : [];
    window.LIQ_SIN_DATO = on ? [{ motivo: d ? 'sin velas' : 'la ruta de los indicadores no contestó' }] : [];
    window.LIQ_CASCADAS = on ? null : [];
    window.LIQ_SIN_PRECIO = on ? null : [];
    return null;
  }
  const mMs = FLUJO_MARCOS[m.marco] * 60000;
  const t0 = Date.parse(m.velas[0].ts);
  const sinDato = sinDatoLiq(d.sueltas, Date.parse(d.desde), Date.parse(d.hasta));
  const out = [];
  ctx.save();
  ctx.beginPath();
  ctx.rect(0, g.arriba, g.ancho, g.abajo - g.arriba);
  ctx.clip();
  const [conPrecio, sinPrecio] = parteLiq(sobreUmbralLiq(eventosLiq(d.sueltas)));
  conPrecio.forEach((e) => {
    const i = Math.floor((e.t - t0) / mMs);
    const x = g.x(i) - g.bs / 2 + ((e.t - t0 - i * mMs) / mMs) * g.bs;
    const yy = y(e.ejecucion);
    const r = radioLiq(e.usd);
    const dibujada = i >= i0 && i <= i1 && yy >= g.arriba && yy <= g.abajo;
    const c = e.lado === 'long' ? COLOR.venta : COLOR.compra;
    if (dibujada) {
      ctx.beginPath();
      ctx.arc(x, yy, r, 0, 2 * Math.PI);
      ctx.fillStyle = rgba(c, 0.45);
      ctx.fill();
      ctx.strokeStyle = rgba(c, 0.95);
      ctx.lineWidth = 1.5;
      ctx.stroke();
    }
    out.push({ ts: e.ts, t: e.t, exchange: e.exchange, lado: e.lado, ejecucion: e.ejecucion, fuente: e.fuente,
               venue: e.venue, p: e.precio, usd: e.usd,
               vela: i >= 0 && i < m.velas.length ? m.velas[i].ts : null,
               x: Math.round(x * 10) / 10, y: Math.round(yy * 10) / 10, r: Math.round(r * 100) / 100, dibujada,
               color: c });
  });
  // LA CASCADA M8 (sueltas.cascada, la regla del estudio): una barra sobre el eje de tiempo, de la primera a la ultima
  // liquidacion del episodio, con su cuenta y sus USD. Sobre TODAS las sueltas, no solo las de encima del umbral.
  const xDe = (t) => { const i = Math.floor((t - t0) / mMs); return g.x(i) - g.bs / 2 + ((t - t0 - i * mMs) / mMs) * g.bs; };
  const cas = cascadasLiq(eventosLiq(d.sueltas), d.sueltas && d.sueltas.cascada);
  const casOut = cas === null ? null : cas.map((c) => {
    const x0 = xDe(c.desde);
    const x1 = Math.max(xDe(c.hasta), x0 + 2);
    const col = c.lado === 'long' ? COLOR.venta : COLOR.compra;
    const yb = g.abajo - (c.lado === 'long' ? 5 : 10);
    if (x1 >= 0 && x0 <= g.ancho) {
      ctx.fillStyle = rgba(col, 0.9);
      ctx.fillRect(x0, yb, x1 - x0, 4);
      ctx.font = '9px monospace';
      ctx.fillText(c.n + ' · ' + usdLiq(c.usd), Math.max(0, x0), yb - 1);
    }
    return { lado: c.lado, desde: new Date(c.desde).toISOString(), hasta: new Date(c.hasta).toISOString(), n: c.n,
             usd: c.usd, x0: Math.round(x0 * 10) / 10, x1: Math.round(x1 * 10) / 10 };
  });
  ctx.restore();
  const sinOut = sinPrecio.map((e) => ({ ts: e.ts, t: e.t, exchange: e.exchange, lado: e.lado, ejecucion: null,
                                         fuente: e.fuente, p: e.precio, usd: e.usd }));
  IND.liq = { pintadas: out, sinDato, mMs, cascadas: cas, sinPrecio: sinOut };
  window.LIQ_PINTADAS = out;
  window.LIQ_SIN_PRECIO = sinOut;
  window.LIQ_SIN_DATO = sinDato;
  window.LIQ_CASCADAS = casOut;
  return { n: out.length, dibujadas: out.filter((x) => x.dibujada).length, sin_dato: sinDato.length,
           sin_precio: sinOut.length,
           cascadas: casOut === null ? null : casOut.length };
}

// las lineas de la ficha para la vela que empieza en `ts`: lo PINTADO en ella y lo sin precio (no se pide nada)
const conP = (e) => Object.assign({}, e, { precio: e.p });
function fichaLiqVela(ts) {
  if (!(VISTA.ind || []).includes('liqp')) return [];
  if (!IND.liq) return ['liq: SIN DATO (la ruta de los indicadores no contestó)'];
  const t = Date.parse(ts);
  const t1 = t + IND.liq.mMs;
  const cas = IND.liq.cascadas === null ? ['liq: cascada SIN REGLA (la ruta no trajo sueltas.cascada)']
    : IND.liq.cascadas.filter((c) => c.desde < t1 && c.hasta >= t).map(textoCascada);
  return fichaLiq(IND.liq.pintadas.map(conP), IND.liq.sinDato, t, t1, undefined, undefined,
                  IND.liq.sinPrecio.map(conP)).concat(cas);
}

/* E-05 (OF-6a, campana 148): la CRUZ sobre un panel. La vertical la pinta flujo-dibujo.js (la de la vela); aqui, la
 * horizontal del panel bajo el cursor y su valor en el eje del panel, con la escala que el panel acaba de pintar. */
function cruzPanel(ctx, r, dx) {
  const reg = window.FLUJO_INDICADORES;
  if (!reg || !reg.paneles || !IND.canvas) return {};
  const off = IND.canvas.getBoundingClientRect().top - ctx.canvas.getBoundingClientRect().top;
  const caja = reg.paneles.find((p) => r.panelY >= p.y0 && r.panelY < p.y1);
  if (!caja || !caja.escala || caja.sin_dato || r.panelY < caja.arriba || r.panelY > caja.abajo) {
    return { panel: caja ? caja.clave : null };
  }
  const e = caja.escala;
  const v = e.hi - ((r.panelY - caja.arriba) / (caja.abajo - caja.arriba)) * (e.hi - e.lo);
  const t = caja.clave === 'funding' ? v.toFixed(4) : caja.clave === 'ls' ? v.toFixed(2) : cifraE04(String(v), 2);
  const yy = Math.round(off + r.panelY) + 0.5;
  ctx.strokeStyle = COLOR.cruz;
  ctx.setLineDash([3, 3]);
  ctx.beginPath();
  ctx.moveTo(dx, yy);
  ctx.lineTo(dx + reg.eje.ancho, yy);
  ctx.stroke();
  ctx.setLineDash([]);
  ctx.fillStyle = COLOR.etiqueta;
  ctx.fillRect(dx + reg.eje.ancho + 1, yy - 7, LZ.EJE_P - 2, 14);
  ctx.fillStyle = COLOR.texto;
  ctx.font = '10px ui-monospace, monospace';
  ctx.textAlign = 'left';
  ctx.textBaseline = 'middle';
  ctx.fillText(t, dx + reg.eje.ancho + 6, yy);
  return { panel: caja.clave, valor: v, texto_valor: t, y_panel: r.panelY };
}

/* ------------------------------------------------------------- los mandos (una fila de la cabecera) */
function pintaMandosIndicadores() {
  document.querySelectorAll('#mandos-ind input[data-ind]').forEach((c) => {
    c.checked = (VISTA.ind || []).includes(c.dataset.ind);
  });
  document.getElementById('sel-cinta').value = filtroCinta(VISTA);
}

function atiendeMandosIndicadores() {
  const cajas = () => [...document.querySelectorAll('#mandos-ind input[data-ind]')];
  cajas().forEach((c) => c.addEventListener('change', () => {
    const encendidos = cajas().filter((x) => x.checked).map((x) => x.dataset.ind);
    cambia({ ind: INDICADORES.filter((x) => encendidos.includes(x)) });
  }));
  document.getElementById('sel-cinta').addEventListener('change', (ev) => {
    const v = ev.target.value;
    cambia({ cinta: /^\d+(\.\d+)?$/.test(v) && Number(v) > 0 && v !== CINTA_FILTRO[VISTA.activo] ? v : null });
  });
}

if (typeof module !== 'undefined' && module.exports) {
  module.exports = { IND_PANELES, IND_SERIE, deEntero, cvdDe, cierresDe, cambiosDe, tituloPanel, panelesDe };
}
