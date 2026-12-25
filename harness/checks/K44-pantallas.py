"""K44 · QUE RUTAS /api PIDE CADA PANTALLA, sacado de static/ y no de una lista escrita a mano (HAL-3).

    python3 -I K44-pantallas.py <arbol>             por pantalla: fichero, direcciones y rutas (TAB entre las tres)
    python3 -I K44-pantallas.py <arbol> sueltas     fichero:linea y codigo de lo que la mesa pide sin decir aqui que ruta

POR QUE. La lista a mano de K44 se quedo atras dos veces sin que nada lo dijera: el 2026-12-23 le cargo a la mesa 1 691
peticiones de la cinta que hacia el footprint (/flujo, abierto en ese navegador tres segundos despues que la mesa), porque
la cinta no estaba en la lista de lo que pide /flujo; y la terminal, que tambien la pide y se abre en
/static/terminal.html, ni siquiera contaba como pantalla. Aqui una pantalla es cada HTML de static/ que carga guiones,
sus rutas son las cadenas que empiezan por la raiz del API en el CODIGO de esos guiones (los comentarios no piden
nada), y sus direcciones, /static/<fichero> y las que le da app/rutas/paginas.py.

Una cadena que acaba en «-» o «/» y a la que el guion le pega el resto ('.../grandes-' + id) es un PREFIJO: se guarda con
un «*» al final y casa con lo que empiece asi.

LO QUE ESTO NO PUEDE LEER es una ruta que el guion compone ('/api' + '/x', `${R}/x`, una variable). En las otras pantallas
se queda sin duena y K44 se la carga a la mesa: ruidoso. En LA MESA es al reves -lo suyo se apuntaria a otra pantalla, en
VERDE-, asi que la mesa escribe la ruta entera en cada llamada y `sueltas` da las que no: con una sola, K44 no da VERDE.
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


# Con que se pide algo al servidor, y la llamada con su ruta entera: una sola cadena, y detras otro argumento, el cierre o
# lo que va tras el «?».
PIDE = re.compile(r"\b(?:pedir|pideRed|pideOtraVez|fetch|WebSocket|EventSource|XMLHttpRequest|sendBeacon|import)\b")
ENTERA = re.compile(r"\s*\(\s*(['\"`])" + re.escape(RAIZ_API) + r"[a-z0-9_/-]+(?:\1\s*[,)]|\?)")
# Las unicas peticiones de la mesa sin ruta escrita: las de su puerta, que piden la que les dan (desde CAB-1, `pideRed` pone el plazo
# y `pideOtraVez` reintenta). Letra a letra; si static/mesa/mesa-datos.js las cambia, salen como sueltas hasta que alguien las mire y
# las ponga aqui.
PUERTAS = ("""async function pideRed(url, opciones) {
  const plazo = typeof AbortSignal !== 'undefined' && AbortSignal.timeout ? { signal: AbortSignal.timeout(PLAZO_S * 1000) } : {};
  const r = await fetch(url, Object.assign({}, opciones, plazo));
""", """async function pideOtraVez(url, opciones) {
  try { return await pideRed(url, opciones); } catch (e) {
    if (e && e.name === 'TimeoutError') throw e;
    await new Promise((ok) => setTimeout(ok, 2000));
    return pideRed(url, opciones);
""", """async function pedir(ruta, params) {
  const url = new URL(ruta, window.location.origin);
  Object.keys(params || {}).forEach((k) => {
    if (params[k] !== undefined && params[k] !== null) url.searchParams.set(k, params[k]);
  });
  const t0 = (window.performance || Date).now();
  try {
    const r = await pideRed(url.toString(), { credentials: 'same-origin' });
""")


def cadenas(js, tapado=None):
    """Las cadenas del codigo de un guion, sin sus comentarios: pares (texto, sigue), con sigue = lo que la plantilla o el
    guion le pega detras empieza ahi mismo. En `tapado` deja los tramos (desde, hasta) que no son codigo."""
    tapado = [] if tapado is None else tapado
    salida, pila, i, previo, n = [], [], 0, "\n", len(js)
    while i < n:
        c = js[i]
        if js.startswith("//", i):
            fin = js.find("\n", i)
            tapado.append((i, n if fin < 0 else fin))
            i = tapado[-1][1]
            continue
        if js.startswith("/*", i):
            fin = js.find("*/", i + 2)
            tapado.append((i, n if fin < 0 else fin + 2))
            i = tapado[-1][1]
            continue
        if c in "'\"" and (m := CADENA.match(js, i)):
            tapado.append((i, m.end()))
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
            tapado.append((i, j))
            if hueco:
                pila.append(0)
            i, previo = j + (2 if hueco else 1), "(" if hueco else "`"
            continue
        if c == "/" and (previo in ANTES_DE_REGEX or re.search(r"\b(?:return|typeof|case)\s*$", js[max(0, i - 12):i])) \
                and (m := REGEX.match(js, i)):
            tapado.append(m.span())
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


def sueltas(js):
    """[(linea, codigo)] de cada sitio del guion que pide algo sin su ruta entera ahi mismo; tambien el que le pone otro
    nombre a `pedir` o a `fetch`, o se lo da a otra funcion."""
    for puerta in PUERTAS:
        js = js.replace(puerta, "\n" * puerta.count("\n"))
    tapado = []
    cadenas(js, tapado)
    codigo = list(js)
    for desde, hasta in tapado:
        codigo[desde:hasta] = " " * (hasta - desde)
    lineas = js.split("\n")
    return [(n, lineas[n - 1].strip()[:100]) for m in PIDE.finditer("".join(codigo)) if not ENTERA.match(js, m.end())
            for n in [js.count("\n", 0, m.start()) + 1]]


def sueltas_de_la_mesa(arbol):
    """Las de los guiones que carga mesa.html y las de todo static/mesa/, con su fichero; y la etiqueta <script> de mesa.html
    que GUION no sabe seguir, porque lo que pida ese guion tampoco se ve."""
    estatico = Path(arbol) / "static"
    html = re.sub(r"<!--.*?-->", lambda m: "\n" * m.group(0).count("\n"), (estatico / "mesa.html").read_text(encoding="utf-8"),
                  flags=re.S)
    salida = [f"static/mesa.html:{html.count(chr(10), 0, m.start()) + 1}\t{m.group(0)}"
              for m in re.finditer(r"<script\b[^>]*>", html) if not GUION.match(m.group(0))]
    for guion in sorted({estatico / g for g in GUION.findall(html)} | set((estatico / "mesa").rglob("*.js"))):
        salida += [f"static/{guion.relative_to(estatico)}:{n}\t{codigo}" for n, codigo in
                   sueltas(guion.read_text(encoding="utf-8"))]
    return salida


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
    if sys.argv[2:] == ["sueltas"]:
        print(*sueltas_de_la_mesa(sys.argv[1]), sep="\n")
        raise SystemExit(0)
    todas = pantallas(sys.argv[1])
    for nombre, datos in todas.items():
        print(nombre, " ".join(datos["urls"]), " ".join(datos["rutas"]), sep="\t")
    raise SystemExit(0 if todas else 2)
