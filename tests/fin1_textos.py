"""FIN1-N4 · Por pagina, el texto mas largo que su codigo puede escribir en cada sitio que el CSS corta. Cada guion usa los nodos de la pagina
de verdad; las frases son las de los ficheros que se citan, con las cifras mas anchas."""
import json

_PON = """const pon = (sel, t, clase) => { const n = document.querySelector(sel); n.hidden = false; n.replaceChildren();
  for (const x of [].concat(t)) { const p = document.createElement('p'); p.className = clase || ''; p.textContent = x; n.appendChild(p); } };
const escribe = (sel, t) => { const n = document.querySelector(sel); n.hidden = false; n.textContent = t; };"""


def _guion(cuerpo: str) -> str:
    return "(() => { " + _PON + cuerpo + " return 'ok'; })()"


# static/flujo/flujo-app.js, pintaEstado y estadoTPO
FLUJO = _guion("pon('#estado', " + json.dumps([
    "la última respuesta buena es de hace 86400 s (el latido pide cada 15 s)",
    "capa sesiones: se enseña lo último que llegó · HTTP 503 · la base no contesta: sin conexiones libres",
    "la ruta contestó sin una sola celda en toda la ventana: no hay operaciones que pintar",
    "BTC · 15m · Perpetuos (las cinco casas) · paso 100 auto · BTC · vivo · 288 velas · 12 incompletas · 3 huecos sin dato · indicadores leídos hace 59 s · capas",
], ensure_ascii=False) + ", 'estado-linea');")
# static/libro/libro-app.js, pintaEstado y pintaLeyenda; static/libro/libro-mapa.js, L.aviso; static/libro/libro-escalera.js, totales
LIBRO_MAPA = ("mapa: 1440 de 2880 columnas y 120 de 4000 niveles a la vista (cada celda, al menos 2×2 píxeles de pantalla) · en este ancho caben 180 "
              "columnas: no se aleja más; las demás, arrastrando · en este alto caben 120 niveles: los de la mejor compra de la última columna; con un paso "
              "mayor caben más · capa honda: 2880 de 2880 columnas · volumen: footprint 1m de 00:00 a 23:59Z, a la vista 11:00–12:00Z")
LIBRO_CORTES = ("p20 123.45M USD → p98 987.65M USD (de 172800 celdas a la vista) · gris: desconocido · rayado: sin datos · un nivel que conocen menos venues que "
                "la familia no se atenúa (lo dice «n de N» al leerlo): en perp solo okx_swap y bitget guardan la capa honda, así que n de N mide lo que "
                "guardamos, no la liquidez del mercado")
TOTALES = "visible: compra 12,345.678 · venta 12,345.678 · 100.0 % compra · spread 12.3"
AVISO_ESC = "la cinta no contesta (HTTP 503): @bid y @ask sin dato · FALTAN OPERACIONES: una página truncada no solapa con la anterior"
LIBRO = _guion(
    "pon('#estado', " + json.dumps([
        "historia: HTTP 503 · la base no contesta: sin conexiones libres",
        "BTC · Perpetuos (binance_usdm, bybit_linear, okx_swap, bitget_usdt, deribit_perp) · paso 10 · 24h a una foto cada 60 s · en USD · el vivo añade una "
        "columna cada 60 s · 12 instante(s) HUECO · 2 sin escribir aún",
        "cada venue aporta lo que conoce: más allá de su alcance no se sabe, y no es cero"], ensure_ascii=False) + ", 'estado-linea');"
    + f"escribe('#encaje', {json.dumps(LIBRO_MAPA)}); escribe('#mapa-cortes', {json.dumps(LIBRO_CORTES)});"
    + f"escribe('#esc-totales', {json.dumps(TOTALES)}); escribe('#esc-aviso', {json.dumps(AVISO_ESC)});")
TERMINAL = _guion(
    "document.querySelectorAll('main section, main > *').forEach(s => { s.hidden = false; s.classList.add('active', 'activa'); });"
    + "if (document.querySelector('#esc-totales')) {" + f"escribe('#esc-totales', {json.dumps(TOTALES)}); escribe('#esc-aviso', {json.dumps(AVISO_ESC)});" + "}"
    + "escribe('#estado', 'Solo lectura · rutas PR-3a · refresco 3600 s');")
ESPACIO = _guion("")
MESA = _guion("")
MANUAL = _guion("")
PAGINAS = {"flujo": FLUJO, "libro": LIBRO, "terminal": TERMINAL, "espacio": ESPACIO, "mesa": MESA, "manual": MANUAL}
