"""FIN1-N4 y FIN1-N8 sin navegador (test_fin1_css.py lo mide pintado y no corre en la CI): lo que cada regla no puede volver a decir."""
import re
from html.parser import HTMLParser
from pathlib import Path

import pytest

STATIC = Path(__file__).resolve().parents[1] / "static"


def reglas(fichero):
    """[(selector, declaraciones, dentro de que @media)] de una hoja; basta con un nivel de anidado."""
    css = re.sub(r"/\*.*?\*/", "", (STATIC / fichero).read_text(encoding="utf-8"), flags=re.S)
    fuera, sitio = [], 0
    for m in re.finditer(r"@media([^{]*)\{((?:[^{}]*\{[^{}]*\})*)[^{}]*\}", css):
        fuera += [("", css[sitio:m.start()]), (m.group(1).strip(), m.group(2))]
        sitio = m.end()
    fuera.append(("", css[sitio:]))
    return [(s.strip(), d, media) for media, trozo in fuera for bloque, d in re.findall(r"([^{}]+)\{([^{}]*)\}", trozo) for s in bloque.split(",")]


@pytest.mark.parametrize("fichero,selector", [
    ("app.css", ".summary-card .sub"), ("app.css", ".swing-component-name"), ("app.css", ".session-map-track-head span"),
    ("flujo/flujo.css", ".pagina-flujo .estado"), ("libro/libro.css", ".encaje"), ("espacio/espacio.css", ".ayuda")])
def test_la_regla_no_corta_su_texto(fichero, selector):
    suyas = [d for s, d, _ in reglas(fichero) if s == selector or s.endswith(" " + selector)]
    assert suyas, f"{fichero} no tiene ninguna regla de {selector}: si cambio de nombre, esta guarda lo sigue"
    for d in suyas:
        assert not re.search(r"text-overflow|line-clamp|white-space:\s*nowrap", d), (selector, d)


def test_la_fila_del_mapa_se_desplaza_y_no_recorta():
    """De alto fijo (149 rC r1): lo que no cabe se alcanza desplazandola; con `hidden` en vertical la leyenda volveria a perder su final."""
    suyas = [d for s, d, _ in reglas("libro/libro.css") if s == ".encaje-fila" and "overflow" in d]
    assert suyas and all(re.search(r"overflow:\s*hidden\s+auto", d) for d in suyas), suyas


class Rejillas(HTMLParser):
    """Las clases de cada `.panel` que es hijo directo de una `.context-grid`."""

    def __init__(self):
        super().__init__()
        self.pila, self.paneles = [], []

    def handle_starttag(self, tag, attrs):
        clases = (dict(attrs).get("class") or "").split()
        if "panel" in clases and self.pila and "context-grid" in self.pila[-1][1]:
            self.paneles.append(" ".join(c for c in clases if c != "panel"))
        if tag not in ("input", "img", "br", "meta", "link", "hr", "col"):
            self.pila.append((tag, clases))

    def handle_endtag(self, tag):
        while self.pila and self.pila.pop()[0] != tag:
            pass


def test_cada_panel_de_una_rejilla_de_12_dice_sus_columnas():
    html = (STATIC / "index.html").read_text(encoding="utf-8")
    con = {s for s, d, media in reglas("app.css") if not media and "grid-column" in d}
    lee = Rejillas()
    lee.feed(html)
    paneles = lee.paneles
    assert len(paneles) > 10
    faltan = [c for c in paneles if not any(f".{x}" in con for x in c.split())]
    assert not faltan, f"sin grid-column caen a una columna de doce: {faltan}"
