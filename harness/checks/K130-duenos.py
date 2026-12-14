"""Censo de destinos SQL literales. No importa ni ejecuta el arbol medido."""

import ast
import os
import re
from collections import defaultdict
from pathlib import Path

RAIZ = Path(os.environ.get("REPO", Path(__file__).resolve().parents[2]))
LISTA = RAIZ / "harness/checks/K130-escritores.tsv"
NOMBRE = r'(?:"[^"]+"|[\w$%{}:.-]+)'
TABLA = rf"(?:{NOMBRE}\s*\.\s*)?{NOMBRE}"
CREA = re.compile(rf"\bCREATE\s+(?:UNLOGGED\s+)?TABLE\s+(?:IF\s+NOT\s+EXISTS\s+)?({TABLA})", re.I)
ESCRIBE = re.compile(
    rf"""\b(?:
      (?:INSERT\s+INTO|DELETE\s+FROM)\s+(?:ONLY\s+)?({TABLA})
    | UPDATE\s+(?:ONLY\s+)?({TABLA})\s+(?:\*\s+)?(?:(?:AS\s+)?\w+\s+)?SET\b
    | (?:TRUNCATE\s+(?:TABLE\s+)?|DROP\s+TABLE\s+(?:IF\s+EXISTS\s+)?)
      ((?:ONLY\s+)?{TABLA}(?:\s*,\s*(?:ONLY\s+)?{TABLA})*)
    | COPY\s+({TABLA})\s*(?:\([^)]*\)\s*)?FROM\b
    | ALTER\s+TABLE\s+(?:IF\s+EXISTS\s+)?(?:ONLY\s+)?({TABLA})\s+DETACH\s+PARTITION\b
    )""",
    re.I | re.X,
)
COMENTARIO = re.compile(r"--[^\n]*|/\*[\s\S]*?\*/")


def limpia(sql):
    return COMENTARIO.sub(lambda m: " " + "\n" * m[0].count("\n"), sql)


def nombre(texto):
    return texto.split(".")[-1].strip().strip('"').lower()


def esquema():
    sql = limpia((RAIZ / "sql/schema.sql").read_text())
    # Los CREATE dentro de cadenas de la migracion son nombres transitorios.
    sql = re.sub(r"'(?:''|[^'])*'", " ", sql)
    tablas, madres = set(), {}
    for m in CREA.finditer(sql):
        tabla = nombre(m[1])
        hija = re.match(rf"\s+PARTITION\s+OF\s+({TABLA})", sql[m.end() :], re.I)
        if hija:
            madres[tabla] = nombre(hija[1])
        else:
            tablas.add(tabla)
    if not tablas:
        raise ValueError("schema.sql sin tablas")
    return tablas, madres


def fragmento(nodo):
    if isinstance(nodo, ast.Constant) and isinstance(nodo.value, str):
        return nodo.value
    if isinstance(nodo, ast.JoinedStr):
        return "".join(map(fragmento, nodo.values))
    if isinstance(nodo, ast.BinOp) and isinstance(nodo.op, ast.Add):
        return fragmento(nodo.left) + fragmento(nodo.right)
    return "{}"


def literales(nodo, funcion="<modulo>"):
    if isinstance(nodo, (ast.FunctionDef, ast.AsyncFunctionDef)):
        funcion = nodo.name
    if (
        isinstance(nodo, ast.JoinedStr)
        or (isinstance(nodo, ast.Constant) and isinstance(nodo.value, str))
        or (
            isinstance(nodo, ast.BinOp)
            and isinstance(nodo.op, ast.Add)
            and isinstance(nodo.left, (ast.Constant, ast.JoinedStr, ast.BinOp))
        )
    ):
        yield nodo.lineno, funcion, fragmento(nodo)
    else:
        for hijo in ast.iter_child_nodes(nodo):
            yield from literales(hijo, funcion)


def fuentes():
    for carpeta in ("app", "tools", "deploy"):
        for ruta in sorted((RAIZ / carpeta).rglob("*")):
            fichero = str(ruta.relative_to(RAIZ))
            if carpeta != "deploy" and ruta.suffix == ".py":
                for linea, funcion, sql in literales(ast.parse(ruta.read_text(), fichero)):
                    yield fichero, linea, funcion, sql
            elif carpeta != "app" and ruta.suffix in (".sh", ".sql"):
                yield fichero, 1, "guion", re.sub(r"(?m)^[ \t]*#.*", "", ruta.read_text())


def censo(madres):
    pares = defaultdict(list)
    pendientes = []
    guiones = set()
    for fichero, inicio, funcion, texto in fuentes():
        sql = texto if fichero.endswith(".sh") else limpia(texto)
        for m in ESCRIBE.finditer(sql):
            linea = inicio + sql.count("\n", 0, m.start())
            modulo = fichero
            if not fichero.endswith(".py"):
                guiones.add(fichero)
                modulo = "guion " + fichero
            for destino in m[m.lastindex].split(","):
                tabla = nombre(re.sub(r"^ONLY\s+", "", destino.strip(), flags=re.I))
                tabla = madres.get(tabla, re.sub(r"_p\d{8}$", "", tabla))
                if re.fullmatch(r"[a-z_]\w*", tabla):
                    pares[tabla, modulo].append(str(linea))
                else:
                    pendientes.append(("sin_resolver", f"{fichero}:{linea}", funcion))
    return pares, pendientes, guiones


def comprueba():
    tablas, madres = esquema()
    pares, pendientes, guiones = censo(madres)
    filas = [(t, m, ",".join(s)) for (t, m), s in pares.items()] + pendientes
    sin_dueno = tablas - {t for t, _ in pares}
    errores = []
    for linea in LISTA.read_text().splitlines():
        if not linea or linea.startswith("#"):
            continue
        tabla, modulo, sitios = linea.split("\t")
        if modulo == "excusa" and tabla in sin_dueno and sitios.strip():
            sin_dueno.remove(tabla)
        elif (tabla, modulo, sitios) in filas:
            filas.remove((tabla, modulo, sitios))
        else:
            errores.append(f"borrar fila sobrante: {linea}")
    for tabla, modulo, sitios in sorted(filas):
        sep = " " if tabla == "sin_resolver" else ":"
        errores.append(f"fuera de lista: {tabla} {modulo}{sep}{sitios}")
    for tabla in sorted(sin_dueno):
        errores.append(f"{tabla} sin escritor ni excusa")
    for error in errores:
        print("ROJO", error)
    print(
        f"tablas={len(tablas)} pares={len(pares)} sin_resolver={len(pendientes)} guiones={len(guiones)}"
    )
    return int(bool(errores))


if __name__ == "__main__":
    try:
        raise SystemExit(comprueba())
    except (OSError, SyntaxError, ValueError) as error:
        print("NOMED", error)
        raise SystemExit(2) from error
