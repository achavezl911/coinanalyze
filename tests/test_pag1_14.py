# ruff: noqa: F811
"""PAG-1 · 14. Terminal, «Órdenes grandes»: lo que falta no se dice, contra su propia regla («un dato ausente es FALTA DATO, nunca 0»).
(a) Zona y Spot: la ruta sirve `horas_sin_dato` y ningun fichero de static/ lo lee: un dia al que le faltan ocho horas se escribe igual que uno entero, y
con las 24 sin sumar sale «Sin órdenes grandes en las últimas 24 h». (b) Ahora: con la cinta parada hace 45 min, los ultimos 1, 3, 5 y 15 min son «0 · 0»
y la ruta los da por HECHO."""

from __future__ import annotations

from datetime import timedelta
from decimal import Decimal

import app.orderflow_lectura as lec
from tests.pag1_comun import mundo, pagina, t  # noqa: F401

AHORA = t("2026-12-24T12:00:08")
HTML = """
const src = Ayuda.lee('terminal/terminal-og.js');
const T = new Function(src.slice(src.indexOf('const ACTIVOS'), src.indexOf('function pintar()')) + 'return { vAhora, vZona, vSpot, nota };')();
const limpia = (x) => x.replace(/<[^>]*>/g, ' ').replace(/ +/g, ' ').trim();
return { cuerpo: limpia(T[D.vista](D.d)), nota: limpia(T.nota(D.id, D.d)) };
"""


async def _base(mundo, monkeypatch):
    monkeypatch.setattr(lec, "_ahora", lambda: AHORA)
    await mundo.c.execute("INSERT INTO pg_temp.orderflow_umbral SELECT * FROM public.orderflow_umbral")


async def _horas(mundo, monkeypatch, sin: range, con_orden: range):
    """Las 24 horas hasta las 12:00Z y dos de antes: marca en todas menos en `sin`; una compra de 2 M USD en cada una de `con_orden`."""
    await _base(mundo, monkeypatch)
    a = t("2026-12-23T12:00")
    for h in range(-2, 24):
        ts = a + timedelta(hours=h)
        if h not in sin:
            await mundo.c.execute("INSERT INTO orderflow_orden_hecha(ts,symbol,filas) VALUES ($1,'BTC',$2)", ts, int(h in con_orden))
        if h in con_orden and h not in sin:
            await mundo.c.execute("INSERT INTO orderflow_orden VALUES ($1,'binance_usdm','BTC',true,'perp',2000000,20,1,100000,$1,100000)", ts)
    return await lec.grandes_zona(mundo.c, symbol="BTC", desde=lec.iso(a), hasta=lec.iso(a + timedelta(days=1)), paso="500")


async def test_control_la_ruta_dice_las_horas_y_el_dia_entero_sale_bien(mundo, pagina, monkeypatch):
    d = await _horas(mundo, monkeypatch, range(0), range(0, 12))
    r = pagina(HTML, vista="vZona", id="zona", d=d)
    assert d["horas_sin_dato"] == [] and "12 órdenes · 24.00M" in r["cuerpo"]


async def test_FALLO_a_ocho_horas_sin_sumar_no_pueden_dar_la_misma_pantalla_que_un_dia_entero(mundo, pagina, monkeypatch):
    d = await _horas(mundo, monkeypatch, range(14, 22), range(0, 12))
    assert len(d["horas_sin_dato"]) == 8
    r = pagina(HTML, vista="vZona", id="zona", d=d)
    entero = pagina(HTML, vista="vZona", id="zona", d={**d, "horas_sin_dato": []})
    assert r != entero, r["nota"]


async def test_FALLO_a_un_dia_sin_ninguna_hora_sumada_no_es_un_dia_sin_ordenes(mundo, pagina, monkeypatch):
    d = await _horas(mundo, monkeypatch, range(0, 24), range(0, 24))
    assert len(d["horas_sin_dato"]) == 24
    r = pagina(HTML, vista="vZona", id="zona", d=d)
    assert "Sin órdenes grandes en las últimas 24 h" not in r["cuerpo"], r


async def test_FALLO_c_la_zona_sirve_su_umbral_y_la_nota_escribe_una_raya(mundo, pagina, monkeypatch):
    """(c) `umbrales` es una LISTA en zona y en spot; la nota la lee como el objeto {tipo: {nivel}} de «ahora»."""
    d = await _horas(mundo, monkeypatch, range(0), range(0, 12))
    assert {u["tipo"]: float(u["usd"]) for u in d["umbrales"]} == {"perp": 1482910.0, "spot": 131072.0}
    r = pagina(HTML, vista="vZona", id="zona", d=d)
    assert "derivados ≥ 1.48M" in r["nota"], r["nota"][:110]


async def test_control_c_la_nota_de_ahora_si_lo_escribe(mundo, pagina, monkeypatch):
    d = await _ahora(mundo, monkeypatch, 0)
    assert "derivados ≥ 1.48M" in pagina(HTML, vista="vAhora", id="ahora", d=d)["nota"]


async def _ahora(mundo, monkeypatch, hace_min: int):
    await _base(mundo, monkeypatch)
    fin = AHORA - timedelta(seconds=8) - timedelta(minutes=hace_min)
    for k in range(20):  # una orden de 3 M cada 30 s hasta `fin`
        await mundo.c.execute("INSERT INTO orderflow_cinta VALUES ($1,'binance_usdm','BTC',100000,30,$2,true,$3)", fin - timedelta(seconds=30 * k), Decimal(3000000), str(k))
    return await lec.grandes_ahora(mundo.c, symbol="BTC")


async def test_control_con_la_cinta_viva_los_ultimos_cinco_minutos_traen_sus_ordenes(mundo, pagina, monkeypatch):
    d = await _ahora(mundo, monkeypatch, 0)
    assert d["ventanas"][2]["perp"]["grande"]["total"]["n"] == 10 and "10 · 30.00M" in pagina(HTML, vista="vAhora", id="ahora", d=d)["cuerpo"]


async def test_FALLO_b_con_la_cinta_parada_hace_45_min_el_ultimo_minuto_no_es_un_cero_hecho(mundo, pagina, monkeypatch):
    d = await _ahora(mundo, monkeypatch, 45)
    assert d["edad_s"] == 45 * 60 + 8
    r = pagina(HTML, vista="vAhora", id="ahora", d=d)
    # que la ruta deje de decir HECHO es de la otra mitad (app/orderflow_lectura.py, en su tarea); la pagina no lo pinta como un cero
    fila = r["cuerpo"][r["cuerpo"].index("Derivados · grandes"):][:200]
    assert "0 · 0.00" not in fila and "FALTA DATO" in fila and "60.00M" in fila, fila
