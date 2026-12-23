"""K44 · QUE RUTAS /api PIDE CADA PANTALLA, sacado de static/ y no de una lista escrita a mano (HAL-3).

    python3 -I K44-pantallas.py <arbol>     por pantalla: fichero, direcciones y rutas (TAB entre las tres)

POR QUE. La lista a mano de K44 se quedo atras dos veces sin que nada lo dijera: el 2026-12-23 le cargo a la mesa 1 691
peticiones de la cinta que hacia OTRA pantalla, porque la cinta no estaba en la lista y la terminal, que se abre en
/static/terminal.html, ni siquiera contaba como pantalla. Aqui una pantalla es cada HTML de static/ que carga guiones,
sus rutas son las cadenas que empiezan por la raiz del API en el CODIGO de esos guiones (los comentarios no piden
nada), y sus direcciones, /static/<fichero> y las que le da app/rutas/paginas.py.

Una cadena que acaba en «-» o «/» y a la que el guion le pega el resto ('.../grandes-' + id) es un PREFIJO: se guarda con
un «*» al final y casa con lo que empiece asi.
"""

import re
import sys
from pathlib import Path

RAIZ_API = "/api" + "/"
GUION = re.compile(r'<script\b[^>]*\bsrc="/static/([^"?]+\.js)')
PAGINA = re.compile(r'@(?:app|router)\.get\("([^"]+)"\)(?:(?!@(?:app|router)\.).)*?FileResponse\([^)]*?"([a-z_]+\.html)"', re.S)
RUTA = re.compile(re.escape(RAIZ_API) + r"[a-z0-9_/-]+")
# Lo que puede ir delante de una expresion regular de JavaScript; detras de otra cosa, «/» es una division.
ANTES_DE_REGEX = set("(,=:[!&|?{};+-*%<>~^\n")
REGEX = re.compile(r"/(?![/*])(?:\\.|\[(?:\\.|[^\]\\\n])*\]|[^/\\\n\[])+/[a-z]*")
CADENA = re.compile(r"'(?:\\.|[^'\\\n])*'|\"(?:\\.|[^\"\\\n])*\"", re.S)


def cadenas(js):
    """Las cadenas del codigo de un guion, sin sus comentarios: pares (texto, sigue), con sigue = lo que la plantilla o el
    guion le pega detras empieza ahi mismo."""
    salida, pila, i, previo, n = [], [], 0, "\n", len(js)
    while i < n:
        c = js[i]
        if js.startswith("//", i):
            i = js.find("\n", i)
            if i < 0:
                break
            continue
        if js.startswith("/*", i):
            fin = js.find("*/", i + 2)
            i = n if fin < 0 else fin + 2
            continue
        if c in "'\"" and (m := CADENA.match(js, i)):
            i = m.end()
            salida.append((m.group(0)[1:-1], bool(re.match(r"\s*\+", js[i:i + 40]))))
            previo = c
            continue
        if c == "`" or (c == "}" and pila and pila[-1] == 0):
            # una plantilla: hasta su cierre o hasta el siguiente ${, cuyo codigo se lee como lo demas
            if c == "}":
                pila.pop()
            j = i + 1
            while j < n and js[j] != "`" and not js.startswith("${", j):
                j += 2 if js[j] == "\\" else 1
            hueco = js.startswith("${", j)
            salida.append((js[i + 1:j], hueco) if c == "`" else ("", False))
            if hueco:
                pila.append(0)
            i, previo = j + (2 if hueco else 1), "(" if hueco else "`"
            continue
        if c == "/" and (previo in ANTES_DE_REGEX or re.search(r"\b(?:return|typeof|case)\s*$", js[max(0, i - 12):i])) \
                and (m := REGEX.match(js, i)):
            i, previo = m.end(), "/"
            continue
        if pila and c in "{}":
            pila[-1] += 1 if c == "{" else -1
        if not c.isspace():
            previo = c
        i += 1
    return salida


def rutas(js):
    pide = set()
    for texto, sigue in cadenas(js):
        m = RUTA.match(texto)
        if m:
            entera = m.end() == len(texto)
            pide.add(m.group(0) + ("*" if entera and sigue and m.group(0)[-1] in "-/" else ""))
    return pide


def pantallas(arbol):
    """{fichero html: {"urls": [...], "rutas": [...]}} de cada pantalla de static/ que pide algo al API."""
    estatico = Path(arbol) / "static"
    urls = {}
    for fuente in [Path(arbol) / "app" / "api.py", *sorted((Path(arbol) / "app" / "rutas").glob("*.py"))]:
        if fuente.is_file():
            for url, html in PAGINA.findall(fuente.read_text(encoding="utf-8")):
                urls.setdefault(html, set()).add(url)
    salida = {}
    for html in sorted(estatico.glob("*.html")):
        pide = set()
        for guion in GUION.findall(html.read_text(encoding="utf-8")):
            pide |= rutas((estatico / guion).read_text(encoding="utf-8"))
        if pide:
            salida[html.name] = {"urls": sorted({f"/static/{html.name}"} | urls.get(html.name, set())), "rutas": sorted(pide)}
    return salida


if __name__ == "__main__":
    todas = pantallas(sys.argv[1])
    for nombre, datos in todas.items():
        print(nombre, " ".join(datos["urls"]), " ".join(datos["rutas"]), sep="\t")
    raise SystemExit(0 if todas else 2)
