"""LEC-1 · REV2-N3: el mapa del libro dice de quien es su primer dato. PostgreSQL de verdad."""

from __future__ import annotations

from test_libro_mapa import CORTO, FOTO_SQL, LARGO, RUTA, _instante_de_la_prueba, foto, hora, mapa  # noqa: F401


async def test_el_mapa_dice_que_su_primer_dato_es_del_activo(mapa):  # noqa: F811
    c, cliente = mapa
    await c.executemany(FOTO_SQL, [foto(60, CORTO, 81000, [1], [1]), foto(0, LARGO, 81000, [1], [1])])
    d = (await cliente.get(RUTA, params={"symbol": "BTC", "desde": hora(0), "hasta": hora(120), "venues": CORTO})).json()
    assert d["dato_desde"] == hora(0)  # la de otra bolsa: la fecha no cambia, y ahora se dice de quien es
    assert d.get("dato_desde_de") == "del activo, en cualquier bolsa"
