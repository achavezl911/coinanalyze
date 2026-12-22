"""L9-C. Un resultado que no se conoce no es 0: el informe cuenta las operaciones con cifra y las que no la tienen."""

import json

import pytest

from app.bot import calidad

DIA = 1440


def _informe(pnl: list, vidas: list | None = None) -> tuple[dict, str]:
    r = calidad.resumen([], {}, [], [{"pnl_usd": x} for x in pnl], [], [], 0, 7 * DIA, vidas)
    return r, calidad.texto(r)


def _linea(texto: str, empieza: str) -> str:
    [linea] = [x for x in texto.splitlines() if x.strip().startswith(empieza)]
    return linea


@pytest.mark.parametrize("pnl, espera", [
    # ninguna conocida
    ([None], "operaciones cerradas en Bybit 1, ganadoras sin dato, pnl sin dato (1 operaciones)"),
    ([None] * 3, "operaciones cerradas en Bybit 3, ganadoras sin dato, pnl sin dato (3 operaciones)"),
    # una sin cifra: la primera, en medio y la ultima dicen lo mismo
    ([None, 4.0, -1.5], "operaciones cerradas en Bybit 3, ganadoras 1 de 2 con pnl, pnl +2.50 USD (de 2 de 3; faltan 1)"),
    ([4.0, None, -1.5], "operaciones cerradas en Bybit 3, ganadoras 1 de 2 con pnl, pnl +2.50 USD (de 2 de 3; faltan 1)"),
    ([4.0, -1.5, None], "operaciones cerradas en Bybit 3, ganadoras 1 de 2 con pnl, pnl +2.50 USD (de 2 de 3; faltan 1)"),
    # una sola conocida, y un 0 exacto de Bybit es una cifra conocida (no gana)
    ([None, -2.0, None], "operaciones cerradas en Bybit 3, ganadoras 0 de 1 con pnl, pnl -2.00 USD (de 1 de 3; faltan 2)"),
    ([0.0, None], "operaciones cerradas en Bybit 2, ganadoras 0 de 1 con pnl, pnl +0.00 USD (de 1 de 2; faltan 1)"),
    # todas conocidas, o ninguna operacion: como siempre
    ([4.0, -1.5, 0.01], "operaciones cerradas en Bybit 3, ganadoras 2, pnl +2.51 USD"),
    ([0.0], "operaciones cerradas en Bybit 1, ganadoras 0, pnl +0.00 USD"),
    ([0.0, 0.0], "operaciones cerradas en Bybit 2, ganadoras 0, pnl +0.00 USD"),
    ([], "operaciones cerradas en Bybit 0, ganadoras 0, pnl +0.00 USD"),
])
def test_el_informe_dice_cuantas_operaciones_tienen_cifra(pnl, espera):
    assert _linea(_informe(pnl)[1], "operaciones cerradas") == espera


def test_las_cifras_que_lee_la_redaccion_semanal_no_dan_un_cero_inventado():
    """tools/bot/semanal.py manda este objeto en JSON a quien redacta: las claves de siempre, None si no se sabe."""
    assert _informe([None, None])[0]["operaciones"] == {"cerradas": 2, "ganadoras": None, "pnl_usd": None, "sin_pnl": 2}
    assert _informe([1.0, None])[0]["operaciones"] == {"cerradas": 2, "ganadoras": 1, "pnl_usd": 1.0, "sin_pnl": 1}
    for pnl in ([], [0.0], [1.0, -3.0]):  # sin faltas, el objeto de siempre
        assert json.dumps(_informe(pnl)[0]["operaciones"]) == json.dumps(
            {"cerradas": len(pnl), "ganadoras": sum(x > 0 for x in pnl), "pnl_usd": round(sum(pnl), 2)})


def _vida(coste, opus="A FAVOR", pnl=1.0, llamada="u-1") -> dict:
    m = calidad.mide({"opus": opus, "decide": "A FAVOR", "llamada": llamada}, pnl)
    return calidad.vida({"medicion": m, "coste_usd": coste})


@pytest.mark.parametrize("vidas, espera, cifras", [
    ([_vida(0.1), _vida(0.3)], "  coste de Opus: 0.40 USD, 2 vidas evaluadas -> 0.20 USD por vida evaluada",
     {"usd": 0.4, "vidas_evaluadas": 2, "por_vida_evaluada": 0.2}),
    # un coste 0 apuntado es un coste
    ([_vida(0.0)], "  coste de Opus: 0.00 USD, 1 vidas evaluadas -> 0.00 USD por vida evaluada",
     {"usd": 0.0, "vidas_evaluadas": 1, "por_vida_evaluada": 0.0}),
    # la que falta, primera y ultima
    ([_vida(None), _vida(0.3)], "  coste de Opus: 0.30 USD (de 1 de 2; faltan 1), 2 vidas evaluadas -> 0.30 USD por vida evaluada con coste",
     {"usd": 0.3, "vidas_evaluadas": 2, "por_vida_evaluada": 0.3, "con_coste": 1, "sin_coste": 1}),
    ([_vida(0.3), _vida(None, llamada=None)],  # Opus contesto y la base no apunto la llamada
     "  coste de Opus: 0.30 USD (de 1 de 2; faltan 1), 2 vidas evaluadas -> 0.30 USD por vida evaluada con coste",
     {"usd": 0.3, "vidas_evaluadas": 2, "por_vida_evaluada": 0.3, "con_coste": 1, "sin_coste": 1}),
    ([_vida(None), _vida(None)], "  coste de Opus: sin dato (2 vidas con llamada), 2 vidas evaluadas",
     {"usd": None, "vidas_evaluadas": 2, "por_vida_evaluada": None, "con_coste": 0, "sin_coste": 2}),
    # la unica con coste no se pudo puntuar
    ([_vida(0.3, pnl=None), _vida(None)],
     "  coste de Opus: 0.30 USD (de 1 de 2; faltan 1), 1 vidas evaluadas -> sin coste por vida evaluada",
     {"usd": 0.3, "vidas_evaluadas": 1, "por_vida_evaluada": None, "con_coste": 1, "sin_coste": 1}),
    # sin llamada no hay coste que falte: a esa vida no se le pregunto a Opus
    ([_vida(None, opus="NO EVALUABLE", llamada=None)], "  coste de Opus: 0.00 USD, 0 vidas evaluadas -> sin vidas evaluadas",
     {"usd": 0.0, "vidas_evaluadas": 0, "por_vida_evaluada": None}),
    ([], "  coste de Opus: 0.00 USD, 0 vidas evaluadas -> sin vidas evaluadas",
     {"usd": 0.0, "vidas_evaluadas": 0, "por_vida_evaluada": None}),
])
def test_el_coste_de_opus_dice_cuantas_llamadas_no_tienen_cifra(vidas, espera, cifras):
    r, texto = _informe([], vidas)
    assert r["medicion"]["coste_opus"] == cifras
    assert _linea(texto, "coste de Opus") == espera
