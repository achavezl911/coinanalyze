"""VIVO1 · una pagina con el directo muerto lo dice y vuelve sola. Los casos son de node (tests/js/vivo1_*.test.js); aqui se
corren para que docs/HALLAZGOS.tsv, que solo admite pruebas de pytest, tenga quien los guarde."""

import os
import re
import subprocess
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent


def _node(fichero, casos):
    entorno = {k: v for k, v in os.environ.items() if k != "NODE_TEST_CONTEXT"} | {"VENV_PY": sys.executable}
    r = subprocess.run(["node", "--test", "--test-reporter=tap", f"tests/js/{fichero}"], cwd=RAIZ, env=entorno, capture_output=True, text=True, timeout=300)
    assert r.returncode == 0, r.stdout[-6000:] + r.stderr[-2000:]
    assert int(re.search(r"(?m)^# pass (\d+)$", r.stdout)[1]) >= casos, r.stdout[-2000:]


def test_el_panel_dice_que_el_directo_no_llega_y_vuelve_solo():
    _node("vivo1_conexion.test.js", 17)


def test_el_libro_dice_las_tres_causas_y_no_una():
    _node("vivo1_libro.test.js", 4)


def test_el_libro_suelta_el_websocket_que_se_queda_callado():
    _node("vivo1_libro_mudo.test.js", 9)


def test_en_un_telefono_el_punto_rojo_lleva_su_texto_y_su_frase():
    """Por debajo de 700 px el texto de la conexion no se ve y el title no existe: con el punto rojo, los dos se leen, y sin
    sitio propio en la rejilla (absolute), asi que nada se mueve. Medido en Firefox a 320, 360, 390, 430 y 700 px."""
    css = (RAIZ / "static" / "app.css").read_text(encoding="utf-8")
    movil = next(b for b in re.findall(r"(?ms)^@media \(max-width: 700px\) \{\n(.*?)^\}", css) if "#connection-text" in b)
    reglas = dict(re.findall(r"(?s)(\.connection-status [^{}]*?) \{(.*?)\}", movil))
    assert reglas.pop(".connection-status #connection-text").strip() == "display: none;"
    rojo = reglas.pop(".connection-status .dot.bad + #connection-text")
    assert "display: block;" in rojo and "position: absolute;" in rojo
    assert "attr(title)" in reglas.pop('.connection-status .dot.bad + #connection-text:not([title=""])::after')
    assert not reglas, "en verde o en espera, el telefono se queda como estaba"
    html = (RAIZ / "static" / "index.html").read_text(encoding="utf-8")
    assert re.search(r'<span id="connection-dot" class="dot"></span>\s*<span id="connection-text">', html), "el «+» pide que vayan seguidos"
