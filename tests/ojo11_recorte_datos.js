(() => {
  // Los nombres, los estados y los «why» son los de swing_score (app/scalp_logic.py:6326-6385).
  document.querySelectorAll('.market-section[hidden]').forEach(s => { s.hidden = false; });
  renderSummary({ price: 97234.5, price_dir_1h: 1, cvd_spot_24h: -123456789, oi: 8123456789, oi_chg_24h_pct: -12.34, fr_avg: -0.0123 },
    { spread_bps: 12.34, book_status: 'missing', delta_3min: -1234567 });
  const c = (name, contribution, status, why = 'x') => ({ name, contribution, status, why, weight: 10 });
  renderSwing({ bias: 'LONG', score: 30, conviction: 'media', long_share_pct: 40, short_share_pct: 10, neutral_share_pct: 50,
    evidence_coverage_pct: 80, conflicts: ['Alineacion 4h/8h/1d'], horizon: 'largo plazo (dias-semanas)', components: [
      c('Estructura 1d/3d', 12.5, 'signal', '1d rota, no vota: la estructura alcista de 1d ya está rota'),
      c('CVD spot de fondo', 20, 'partial'),
      c('Alineacion 4h/8h/1d', 0, 'conflict'),
      c('Funding (posicionamiento)', null, 'unavailable'),
      c('Manos silenciosas', 0, 'neutral'),
      c('CVD spot vs 1 anio', 10, 'signal'),
      c('Fuerza relativa vs BTC', null, 'unavailable'),
    ] });
  return 'ok';
})()
