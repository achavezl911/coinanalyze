"""OJO11-04 · en el balance de fondo, «sin dato», «parcial», «conflicto» y «rota» quedan detras de los puntos suspensivos a cualquier
ancho. Con el panel de verdad (index.html, app.css y su js) en un Firefox sin ventana."""
import asyncio
import os
import re
import shutil
from pathlib import Path

import ojo11_recorte as recorte
import pytest

MARCA = re.compile(r" · (sin dato|parcial|conflicto|1d rota)$")


@pytest.fixture(scope="module")
def pintado(tmp_path_factory):
    if os.environ.get("GITHUB_ACTIONS") == "true" or not shutil.which("firefox"):
        pytest.skip("mide las paginas en un Firefox: se corre en el servidor de pruebas, no en la CI")
    guion = Path(__file__).with_name("ojo11_recorte_datos.js").read_text()
    return asyncio.run(recorte.mide(tmp_path_factory.mktemp("ff"), guion, [360, 768, 1440, 1920]))


@pytest.mark.parametrize("ancho", [360, 768, 1440, 1920])
def test_la_marca_de_un_componente_se_ve(pintado, ancho):
    marcados = [x for x in pintado[ancho] if MARCA.search(x["texto"])]
    assert len(marcados) == 5
    tapados = [f"«{x['texto']}» se ve «{x['se_ve']}…»" for x in marcados if x["corta"]]
    assert not tapados, f"a {ancho} px, {len(tapados)} de 5 marcas tapadas: " + "; ".join(tapados)


@pytest.mark.parametrize("ancho", [360, 768])
def test_la_unidad_del_cambio_del_interes_abierto_se_ve(pintado, ancho):
    x, = [x for x in pintado[ancho] if x["texto"].startswith("Binance · ")]  # «en monedas» lo dice ademas una nota de otro panel
    assert not x["corta"], f"a {ancho} px se ve «{x['se_ve']}…», sin title: {x['title']!r}"


def test_control_lo_que_no_lleva_marca_cabe(pintado):
    for ancho in (768, 1440, 1920):
        for x in pintado[ancho]:
            if x["texto"] in ("Manos silenciosas", "CVD spot vs 1 anio", "Binance + Bybit"):
                assert not x["corta"], x
    assert not [x for x in pintado[1440] if x["texto"].startswith("Binance · ") and x["corta"]]
