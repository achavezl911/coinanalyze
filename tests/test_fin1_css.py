"""FIN1-N4 y FIN1-N8 · en las siete paginas, a 360, 768, 1.440 y 1.920 px, el texto mas largo que su codigo escribe se lee entero, o se
alcanza desplazando. Con las paginas de verdad en un Firefox sin ventana: el texto de un nodo esta entero aunque en la pantalla no se vea."""
import asyncio
import json
import os
import shutil
from pathlib import Path

import fin1_textos
import ojo11_recorte as recorte
import pytest

ANCHOS = [360, 768, 1440, 1920]
PANEL = Path(__file__).with_name("ojo11_recorte_datos.js").read_text(encoding="utf-8")
# En un telefono la cinta de /flujo deja a la columna del grafico 52 px y su boton queda fuera: es el reparto de la pagina, no un texto cortado.
SABIDO = {("flujo", 360): {"PRESENTE ▸|"}}


@pytest.fixture(scope="module")
def trabajo(tmp_path_factory):
    if os.environ.get("GITHUB_ACTIONS") == "true" or not shutil.which("firefox"):
        pytest.skip("mide las paginas en un Firefox: se corre en el servidor de pruebas, no en la CI")
    return tmp_path_factory.mktemp("ff")


@pytest.mark.parametrize("pagina", ["panel", *fin1_textos.PAGINAS])
def test_ningun_texto_queda_cortado(trabajo, pagina):
    pintado = asyncio.run(recorte.mide(trabajo, fin1_textos.PAGINAS.get(pagina, PANEL), ANCHOS, pagina=pagina, sonda=recorte.CORTA))
    cortados = [f"a {a} px, {x['por']}: «{x['texto'].strip()}» se ve «{x['se_ve'].strip()}»" for a, f in pintado.items() for x in f
                if x["texto"].strip() not in SABIDO.get((pagina, a), set())]
    assert not cortados, "\n".join(cortados[:12])


def test_ningun_panel_cae_a_una_columna(trabajo):
    """Un panel de la rejilla de 12 sin su `grid-column` sale como una tira; y ninguno es mas estrecho que lo que lleva dentro."""
    destapa = "(() => { document.querySelectorAll('.market-section[hidden]').forEach(s => { s.hidden = false; }); return 'ok'; })()"
    mide = """JSON.stringify([...document.querySelectorAll('.context-grid > .panel, .flow-grid > .panel, .structure-grid > .panel, .liquidity-grid > .panel')]
      .filter(p => p.checkVisibility()).map(p => [p.className, p.getBoundingClientRect().width, p.parentElement.getBoundingClientRect().width, p.scrollWidth]))"""
    for ancho, paneles in asyncio.run(recorte.mide(trabajo, destapa, ANCHOS, sonda=mide)).items():
        assert len(paneles) > 30
        malos = [(c, round(w)) for c, w, rejilla, dentro in paneles if w < rejilla / 6 or dentro > w + 1]
        assert not malos, (ancho, malos)


def test_la_sonda_ve_un_texto_cortado_y_no_ve_el_que_se_alcanza(trabajo):
    """El control del medidor: recorte horizontal, vertical y puntos suspensivos se ven; lo que cabe y lo que se desplaza, no."""
    caja = "position:fixed;top:0;left:0;width:60px;height:14px;font:12px/14px monospace;"
    casos = {"puntos": "overflow:hidden;white-space:nowrap;text-overflow:ellipsis", "alto": "overflow:hidden", "recorte": "overflow:clip;white-space:nowrap",
             "desplaza": "overflow:auto", "entero": "overflow:hidden;width:900px"}
    pon = "".join(f"d = document.createElement('div'); d.id = {json.dumps(k)}; d.style.cssText = {json.dumps(caja + v)}; "
                  "d.textContent = 'una frase que no cabe ahi'; document.body.appendChild(d);" for k, v in casos.items())
    f = asyncio.run(recorte.mide(trabajo, "(() => { let d; " + pon + " return 'ok'; })()", [1440], pagina="manual", sonda=recorte.CORTA))[1440]
    assert {x["por"] for x in f} == {"#puntos", "#alto", "#recorte"} and all(x["se_ve"].startswith("una") for x in f), f
