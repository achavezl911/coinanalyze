# ruff: noqa: F811
"""PAG-1 · 12. /flujo, paneles de OI, funding y largos/cortos: un cubo «incompleto» (faltan puntos que ya tocaban) se pinta como uno entero. Con velas
de 1d, si la ingesta paro a las 03:00, la linea del OI de las 03:00 llega hasta las 24:00 sin una marca. El panel de liquidaciones si lo encuadra."""

from __future__ import annotations

from datetime import timedelta

import app.orderflow_lectura as lec
from tests.pag1_comun import mundo, pagina, t  # noqa: F401

PINTA = """
const pinta = (d) => { const llamadas = []; const ctx = new Proxy({}, { get: (o, k) => (k in o ? o[k] : (...a) => llamadas.push([String(k), ...a])),
    set: (o, k, v) => { o[k] = v; llamadas.push([String(k) + '=', v]); return true; } });
  const g = { ancho: 800, bs: 400, x: (i) => 200 + 400 * i }; const caja = { arriba: 0, abajo: 80, puntos: [], huecos: [], marcas: [], cambios: [] };
  const COLOR = { compra: '#00f', venta: '#f00' };
  const env = Ayuda.monta(Ayuda.lee('flujo/flujo-indicadores.js'), ['escalaDe', 'yDe', 'pintaHueco', 'cambiosDe', 'pintaSerie'], { COLOR, rgba: (c) => c,
    IND_SERIE: { oi: ['oi_binance'] }, IND_COLOR: { linea: 'linea', segunda: 's', hueco: 'hueco', pendiente: 'p', ambar: 'ambar' } });
  const t0 = Date.parse(d.desde);
  env.pintaSerie(ctx, caja, g, (ms) => ((ms - t0) / 86400000) * 400, d, 'oi', new Map());
  return { trazos: llamadas.filter((x) => ['moveTo', 'lineTo', 'strokeRect', 'fillRect', 'strokeStyle=', 'fillStyle='].includes(x[0])),
           estados: d.series.oi_binance.cubos.map((c) => c.estado), huecos: caja.huecos.length }; };
return { entero: pinta(D.entero), roto: pinta(D.roto) };
"""


async def _dos_dias(mundo, faltan_desde: str | None, monkeypatch):
    monkeypatch.setattr(lec, "_ahora", lambda: t("2026-12-25T00:00") + timedelta(hours=1))
    await mundo.c.execute("DROP TABLE IF EXISTS pg_temp.open_interest")
    await mundo.c.execute("CREATE TEMP TABLE open_interest (LIKE public.open_interest INCLUDING DEFAULTS)")
    a, corta = t("2026-12-23T00:00"), t(faltan_desde) if faltan_desde else None
    for k in range(576):
        m = a + timedelta(minutes=5 * k)
        if corta is None or m < corta:
            await mundo.c.execute("INSERT INTO open_interest(ts,symbol,interval,oi_open,oi_high,oi_low,oi_close) VALUES ($1,'BTCUSDT_PERP.A','5min',7e9,7e9,7e9,7e9)", m)
    return await lec.indicadores(mundo.c, symbol="BTC", desde=lec.iso(a), hasta=lec.iso(a + timedelta(days=2)), marco="1d")


async def test_control_un_dia_sin_ningun_punto_si_va_rayado(mundo, pagina, monkeypatch):
    entero = await _dos_dias(mundo, None, monkeypatch)
    r = pagina(PINTA, entero=entero, roto=await _dos_dias(mundo, "2026-12-24T00:00", monkeypatch))
    assert r["entero"]["estados"] == ["completo", "completo"] and r["roto"]["estados"] == ["completo", "hueco"]
    assert r["roto"]["huecos"] == 1 and r["roto"]["trazos"] != r["entero"]["trazos"]


async def test_FALLO_un_dia_con_tres_horas_de_veinticuatro_no_puede_pintarse_igual_que_uno_entero(mundo, pagina, monkeypatch):
    entero = await _dos_dias(mundo, None, monkeypatch)
    roto = await _dos_dias(mundo, "2026-12-24T03:00", monkeypatch)
    assert roto["series"]["oi_binance"]["cubos"][1]["faltan"] == 252
    r = pagina(PINTA, entero=entero, roto=roto)
    assert r["roto"]["estados"] == ["completo", "incompleto"]
    assert r["roto"]["trazos"] != r["entero"]["trazos"], r["roto"]["trazos"][-3:]
