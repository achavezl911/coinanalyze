"""T9 · fichero:linea de cada sentencia de pg_stat_statements, buscada POR SU TEXTO en app/, tools/ y scripts/.

Lee por stdin las filas «valor|llamadas|sentencia» de tools/pg_caras.sh y anade «|fichero:linea» (todas las
coincidencias, separadas por coma; «sin localizar» si no hay ninguna: nunca una adivinada; «sin localizar (generica)»
y «ambigua (K sitios)» segun MINIMO y AMBIGUA, abajo). Espacios colapsados en
los dos lados; la sentencia llega cortada (left(..., 120)), asi que se busca como prefijo. pg_stat_statements cambia
cada constante por $n: un $n casa con un $n, una cadena entre comillas, un numero, true, false o null del fuente; un
$n o un nombre casan tambien con el hueco {nombre} de un f-string (la plantilla es el texto que vive en el fuente).
"""

import bisect
import re
import sys
from pathlib import Path

CARPETAS = ("app", "tools", "scripts")
CONSTANTE = r"(?:\$\d+|'(?:[^']|'')*'|-?\d+(?:\.\d+)?|true|false|null)"
INF = float("inf")
HUECO =r"\{[A-Za-z_][A-Za-z_0-9]*\}"  # el hueco de un f-string donde va un nombre o una constante
# Una coincidencia cuenta solo si casa TAL CUAL un tramo seguido de texto PROPIO de la sentencia (ni $n ni palabra
# cubierta por un hueco) de al menos MINIMO caracteres. Un hueco casa con cualquier palabra: sin esta regla «COMMIT»
# casaba con los 1.968 huecos del arbol. 24 queda por encima de lo generico que casa por casualidad (21 como mucho en
# 1.035 sentencias plantadas, p. ej. «SELECT count(*) FROM » contra un f-string de tools/) y por debajo de lo real
# localizado de 140 mas corto (39) y de «SELECT podar_temporal_tramo(» (28, app/partitioning.py; con 30 salia generica).
# Una sentencia cuyo texto propio no llega a MINIMO ni sin huecos (COMMIT, BEGIN, «SELECT $1», «SELECT 1») es
# generica: no se localiza. Mas de AMBIGUA sitios: se da la cuenta, no la lista.
MINIMO = 24
AMBIGUA = 5


def normaliza(texto):
    """Texto con los espacios colapsados y, por cada linea no vacia, (posicion en ese texto, numero de linea)."""
    trozos, inicios, posicion = [], [], 0
    for numero, linea in enumerate(texto.split("\n"), 1):
        limpia = " ".join(linea.split())
        if limpia:
            posicion += 1 if trozos else 0
            inicios.append((posicion, numero))
            trozos.append(limpia)
            posicion += len(limpia)
    return " ".join(trozos), inicios


def patron(sentencia):
    """(regla, trozos): trozos es la sentencia partida; None en un $n, la palabra o el resto (texto propio)."""
    texto = " ".join(sentencia.split())
    texto = re.sub(r"\$\d*$", "", texto).rstrip()  # un $n cortado por el left(..., 120)
    if not texto:
        return None
    partes, trozos = [], []
    for trozo in re.findall(r"\$\d+|[A-Za-z_][A-Za-z_0-9]*|[^$A-Za-z_]+|\$", texto):
        if trozo.startswith("$") and trozo != "$":
            partes.append(CONSTANTE[:-1] + "|" + HUECO + ")")
            trozos.append(None)
        elif trozo[0].isalpha() or trozo[0] == "_":
            partes.append(f"(?:({re.escape(trozo)})|{HUECO})")  # grupo: None si la palabra la cubrio un hueco
            trozos.append(trozo)
        else:
            partes.append(re.escape(trozo))
            trozos.append(trozo)
    return re.compile("".join(partes)), trozos


def tramo_propio(trozos, literal):
    """Caracteres del tramo mas largo de texto propio casado tal cual (literal(i): la palabra i no la cubrio un hueco)."""
    mejor = actual = palabra = 0
    for trozo in trozos:
        if trozo is not None and (trozo[0].isalpha() or trozo[0] == "_"):
            palabra += 1
            propio = literal(palabra)
        else:
            propio = trozo is not None
        actual = actual + len(trozo) if propio else 0
        mejor = max(mejor, actual)
    return mejor


def fuentes(raiz):
    for carpeta in CARPETAS:
        for ruta in sorted((raiz / carpeta).rglob("*")):
            if not ruta.is_file() or "__pycache__" in ruta.parts:
                continue
            try:
                texto = ruta.read_text(encoding="utf-8")
            except (UnicodeDecodeError, OSError):
                continue
            yield ruta.relative_to(raiz).as_posix(), *normaliza(texto)


def localiza(sentencia, arbol):
    """Los fichero:linea donde casa con al menos MINIMO caracteres de texto propio seguidos; None si es generica."""
    hecho = patron(sentencia)
    if hecho is None:
        return []
    regla, trozos = hecho
    if tramo_propio(trozos, lambda _: True) < MINIMO:
        return None
    return [f"{nombre}:{inicios[bisect.bisect_right(inicios, (m.start(), INF)) - 1][1]}"
            for nombre, texto, inicios in arbol for m in regla.finditer(texto)
            if tramo_propio(trozos, lambda k, m=m: m.group(k) is not None) >= MINIMO]


def veredicto(sitios):
    if sitios is None:
        return "sin localizar (generica)"
    if not sitios:
        return "sin localizar"
    if len(sitios) > AMBIGUA:
        return f"ambigua ({len(sitios)} sitios)"
    return ", ".join(sitios)


def main(raiz):
    arbol = list(fuentes(Path(raiz)))
    for fila in sys.stdin.read().splitlines():
        if not fila.strip():
            continue
        print(f"{fila}|{veredicto(localiza(fila.split('|', 2)[-1], arbol))}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1]))
