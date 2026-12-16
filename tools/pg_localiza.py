"""T9 · fichero:linea de cada sentencia de pg_stat_statements, buscada POR SU TEXTO en app/, tools/ y scripts/.

Lee por stdin las filas «valor|llamadas|sentencia» de tools/pg_caras.sh y anade «|fichero:linea» (todas las
coincidencias, separadas por coma; «sin localizar» si no hay ninguna: nunca una adivinada). Espacios colapsados en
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
    texto = " ".join(sentencia.split())
    texto = re.sub(r"\$\d*$", "", texto).rstrip()  # un $n cortado por el left(..., 120)
    if not texto:
        return None
    partes = []
    for trozo in re.findall(r"\$\d+|[A-Za-z_][A-Za-z_0-9]*|[^$A-Za-z_]+|\$", texto):
        if trozo.startswith("$") and trozo != "$":
            partes.append(CONSTANTE[:-1] + "|" + HUECO + ")")
        elif trozo[0].isalpha() or trozo[0] == "_":
            partes.append(f"(?:{re.escape(trozo)}|{HUECO})")
        else:
            partes.append(re.escape(trozo))
    return re.compile("".join(partes))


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
    regla = patron(sentencia)
    if regla is None:
        return []
    return [f"{nombre}:{inicios[bisect.bisect_right(inicios, (m.start(), INF)) - 1][1]}"
            for nombre, texto, inicios in arbol for m in regla.finditer(texto)]


def main(raiz):
    arbol = list(fuentes(Path(raiz)))
    for fila in sys.stdin.read().splitlines():
        if not fila.strip():
            continue
        sentencia = fila.split("|", 2)[-1]
        sitios = localiza(sentencia, arbol)
        print(f"{fila}|{', '.join(sitios) if sitios else 'sin localizar'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1]))
