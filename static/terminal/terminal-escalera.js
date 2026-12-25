'use strict';
/* TERMINAL · la escalera del libro vivo (la del libro de producción, dentro de la terminal)
 * ---------------------------------------------------------------------------
 * REUSA, sin copiarlos, los ficheros de producción: static/mesa/mesa-datos.js (pedir), static/flujo/flujo-calculo.js
 * (FAMILIAS, isoZ), static/libro/libro-calculo.js (suma de la familia, acumuladas, n/N) y static/libro/libro-escalera.js
 * (la tabla). Lo único propio es este alimentador, que hace lo que hace libro-app.js para la escalera y nada más:
 *   /api/libro/ultimo      cada 1 s   los libros vivos por venue (sondeo; la terminal no abre el websocket)
 *   /api/orderflow/cinta   cada 1 s   lo reciente @bid / @ask
 *   /api/orderflow/perfil  cada 60 s  máximo y mínimo de la sesión UTC (hasta en borde de minuto: el API lo exige)
 * Reglas del componente (no se tocan): un venue sin libro válido se dice con su motivo y NUNCA se pinta con su último libro;
 * un nivel que no conoce ningún venue es DESCONOCIDO, no cero; una acumulada con «≥» es un mínimo.
 */
(function () {
  const SONDEO_S = 1, PERFIL_S = 60, NIVELES = 100;
  const FAM = [['perp', 'Perpetuos USDT'], ['spot', 'Spot USDT'], ['coinbase', 'Coinbase'], ['deribit', 'Deribit']];
  const MULT = [1, 2, 5, 10];
  const V = { activo: 'BTC', familia: 'perp', paso: LIBRO_PASO.BTC, unidad: 'base', hasta: null };
  const S = { libros: {}, canal: 'ninguno', desfase: 0, fallo: null, pidiendo: false, pendiente: false, t: null, tp: null, esc: null,
              cinta: { rec: recienteVacio(), estado: 'pendiente', fallo: null, pidiendo: false }, perfil: null, perfilFallo: null, pidiendoPerfil: false };
  const ahora = () => Date.now() + S.desfase;
  let enVista = true; // la sección en pantalla (IntersectionObserver); con la pestaña oculta o fuera de vista no se sondea
  const quieta = () => document.hidden || !enVista;
  const venues = () => libroVenues(V.familia);
  const el = (id) => document.getElementById(id);
  const esc = (x) => String(x == null ? '' : x).replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  const pasos = () => {
    const b = LIBRO_PASO[V.activo], d = (b.split('.')[1] || '').length;
    return MULT.map((m) => (Number(b) * m).toFixed(m === 1 ? d : Math.max(d, 2)).replace(/(\.\d*?)0+$/, '$1').replace(/\.$/, ''));
  };

  const ARMAZON = '<aside class="escalera" id="escalera" aria-label="La escalera: el libro vivo por nivel">' +
    '<div class="esc-cabeza" id="esc-cabeza"></div>' +
    '<div class="esc-mandos" id="esc-mandos"><button type="button" id="esc-acum" aria-pressed="false" title="Enseña u oculta las acumuladas">ACUM</button>' +
    '<button type="button" id="esc-centrar" title="Lleva el precio al centro (tecla C)">Centrar</button>' +
    '<button type="button" id="esc-limpiar" title="Vacía el volumen reciente @bid / @ask">Limpiar</button>' +
    '<span class="esc-aviso" id="esc-aviso" role="status"></span></div>' +
    '<div class="esc-marco"><div class="esc-tabla"><table id="esc-filas"><thead><tr><th class="acum">acum.</th><th class="rec">@bid</th><th class="q">compra</th><th class="nivel">precio</th>' +
    '<th class="q">venta</th><th class="rec">@ask</th><th class="acum">acum.</th><th class="n">n/N</th></tr></thead><tbody></tbody></table></div><div class="esc-centro" aria-hidden="true"></div></div>' +
    '<div class="esc-totales" id="esc-totales"></div>' +
    '<table class="esc-venues" id="esc-venues"><thead><tr><th>venue</th><th>estado</th><th>hora del libro</th><th>conoce (niveles)</th></tr></thead><tbody></tbody></table></aside>';

  function controles() {
    const c = el('esc-ctl');
    c.innerHTML = '<div class="tools fam">' + FAM.map(([k, t]) => '<button data-efam="' + k + '" class="' + (k === V.familia ? 'on' : '') + '">' + t + '</button>').join('') +
      '<span class="mut">&nbsp; Paso:</span>' + pasos().map((p) => '<button data-epaso="' + esc(p) + '" class="' + (p === V.paso ? 'on' : '') + '">' + esc(p) + '</button>').join('') + '</div>';
  }

  function pinta() {
    S.pendiente = false;
    if (!S.esc) return;
    // (PAG-1) el fallo del sondeo y el del perfil se guardaban y no los decia nadie
    const f = el('esc-fallo');
    if (f) {
      const dice = [S.fallo ? 'FALTA DATO: el libro respondió HTTP ' + (S.fallo.http || '—') + (S.fallo.motivo ? ' · ' + S.fallo.motivo : '') : null,
        S.perfilFallo ? 'máximo y mínimo de la sesión: el perfil respondió ' + S.perfilFallo + (S.perfil ? ' (se ve el de antes)' : '') : null].filter(Boolean);
      f.hidden = !dice.length;
      f.textContent = dice.join(' · ');
    }
    S.esc.pinta(V, venues(), S.libros, S.canal, ahora(), { rec: S.cinta.rec, cinta: S.cinta.estado, motivo: S.cinta.fallo, perfil: S.perfil });
  }
  const pide = () => { if (S.pendiente) return; S.pendiente = true; requestAnimationFrame(pinta); };

  async function sondea() {
    if (S.pidiendo || quieta()) return;
    S.pidiendo = true;
    const mia = S.t;
    const sobre = await pedir('/api/libro/ultimo', { symbol: V.activo, venues: venues().join(','), paso: V.paso, niveles: NIVELES });
    S.pidiendo = false;
    if (mia !== S.t) return; // cambió la vista mientras tanto
    if (!sobre.ok) { S.fallo = sobre; S.canal = 'ninguno'; }
    else {
      S.fallo = null; S.canal = 'sondeo';
      S.desfase = Date.parse(sobre.datos.as_of) - Date.now();
      sobre.datos.libros.forEach((m) => { S.libros[m.venue] = { m, llegadaMs: ahora() - (m.edad_ms || 0) }; });
    }
    pide();
  }

  async function late() {
    if (S.cinta.pidiendo || quieta()) return;
    S.cinta.pidiendo = true;
    const mia = S.t;
    const sobre = await pedir('/api/orderflow/cinta', { symbol: V.activo, venues: venues().join(','), minutos: 1, limit: 1000 });
    S.cinta.pidiendo = false;
    if (mia !== S.t) return;
    if (sobre.ok) { S.cinta.rec = sumaReciente(S.cinta.rec, sobre.datos, V.paso); S.cinta.estado = 'ok'; S.cinta.fallo = null; }
    else { S.cinta.estado = 'caida'; S.cinta.fallo = 'HTTP ' + sobre.http + (sobre.motivo ? ': ' + sobre.motivo : ''); }
    pide();
  }

  async function sesion() {
    if (S.pidiendoPerfil || quieta()) return;
    S.pidiendoPerfil = true;
    const mia = S.t, t = Math.floor(ahora() / 60000) * 60000; // borde de minuto: el API rechaza otro (422)
    const sobre = await pedir('/api/orderflow/perfil', { symbol: V.activo, desde: isoZ(t).slice(0, 10) + 'T00:00:00Z', hasta: isoZ(t),
      paso: V.paso, venues: venues().join(','), unidad: 'base' });
    S.pidiendoPerfil = false;
    if (mia !== S.t) return;
    if (sobre.ok) {
      // (PAG-1 F11) lo que le falta al dia, como en /libro
      const dia = isoZ(t).slice(0, 10), c = sobre.datos.cobertura;
      const faltan = minutosPerdidos(c, Date.parse(dia + 'T00:00:00Z'), t, Date.parse(sobre.datos.as_of) || ahora());
      S.perfil = Object.assign({ dia, niveles: sobre.datos.niveles || [] }, faltan ? { faltan, esperados: c.minutos_esperados } : {});
      S.perfilFallo = null;
    }
    else { S.perfilFallo = 'HTTP ' + sobre.http; }
    pide();
  }

  function arranca() {
    S.t = (S.t || 0) + 1; // cada cambio de vista invalida lo que viene en vuelo
    S.libros = {}; S.canal = 'ninguno'; S.cinta = { rec: recienteVacio(), estado: 'pendiente', fallo: null, pidiendo: false };
    S.perfil = null; S.perfilFallo = null; S.pidiendo = false; S.pidiendoPerfil = false;
    controles(); pide(); sondea(); late(); sesion();
  }

  function montaDOM() {
    el('escalera-wrap').innerHTML = '<article><div class="row"><h2>Libro vivo · escalera · <span id="esc-activo"></span></h2><small class="mut">sondeo cada ' + SONDEO_S + ' s · el dato lleva su edad en la tabla de venues</small></div>' +
      '<div id="esc-ctl"></div><p id="esc-fallo" class="warn" hidden></p>' + ARMAZON +
      '<p class="mut sup">Es la escalera del libro de producción, con sus mismas reglas: un venue sin libro válido se dice con su motivo y nunca se pinta con su último libro; un nivel que ningún venue conoce está vacío (DESCONOCIDO, no cero); una acumulada con «≥» es un mínimo. @bid y @ask son lo ya ejecutado en la cinta reciente. No lleva veredicto ni predice precio.</p></article>';
    S.esc = creaEscalera(el('escalera'), { pide, limpia: () => { S.cinta.rec = limpiaReciente(S.cinta.rec); pide(); } });
  }

  document.addEventListener('click', (e) => {
    const b = e.target.closest('#escalera-wrap button');
    if (!b) return;
    if (b.dataset.efam) { V.familia = b.dataset.efam; arranca(); }
    else if (b.dataset.epaso) { V.paso = b.dataset.epaso; arranca(); }
  });
  document.addEventListener('terminal-activo', (e) => { V.activo = e.detail; V.paso = LIBRO_PASO[V.activo]; el('esc-activo').textContent = V.activo; arranca(); });

  montaDOM();
  el('esc-activo').textContent = V.activo;
  arranca();
  if (typeof IntersectionObserver === 'function') {
    new IntersectionObserver((es) => { enVista = es[es.length - 1].isIntersecting; }).observe(el('escalera-wrap'));
  }
  setInterval(sondea, SONDEO_S * 1000);
  setInterval(late, SONDEO_S * 1000);
  setInterval(sesion, PERFIL_S * 1000);
  setInterval(pide, 1000); // la edad de cada venue sigue corriendo aunque no llegue nada
})();
