"""Censo de destinos SQL literales. No importa ni ejecuta el arbol medido.

La lista guarda claves sin lineas: (tabla, modulo) y (sin_resolver, fichero, funcion), cada una con su n.º de
sitios. Las lineas salen solo en los mensajes. `--escribe` regenera la lista (a mano, por el operador).
Cada tabla, UN modulo escritor (guiones incluidos): dos o mas son ROJO aunque la lista los recoja.
"""

import ast
import os
import re
import sys
from collections import defaultdict
from pathlib import Path

RAIZ = Path(os.environ.get("REPO", Path(__file__).resolve().parents[2]))
LISTA = RAIZ / "harness/checks/K130-escritores.tsv"
NOMBRE = r'(?:"[^"]+"|[\w$%{}:.-]+)'
TABLA = rf"(?:{NOMBRE}\s*\.\s*)?{NOMBRE}"
CREA = re.compile(rf"\bCREATE\s+(?:UNLOGGED\s+)?TABLE\s+(?:IF\s+NOT\s+EXISTS\s+)?({TABLA})", re.I)
ESCRIBE = re.compile(
    rf"""\b(?:
      (?:INSERT\s+INTO|DELETE\s+FROM|MERGE\s+INTO)\s+(?:ONLY\s+)?({TABLA})
    | UPDATE\s+(?:ONLY\s+)?({TABLA})\s+(?:\*\s+)?(?:(?:AS\s+)?\w+\s+)?SET\b
    | (?:TRUNCATE\s+(?:TABLE\s+)?|DROP\s+TABLE\s+(?:IF\s+EXISTS\s+)?)
      ((?:ONLY\s+)?{TABLA}(?:\s*,\s*(?:ONLY\s+)?{TABLA})*)
    | COPY\s+({TABLA})\s*(?:\([^)]*\)\s*)?FROM\b
    | ALTER\s+TABLE\s+(?:IF\s+EXISTS\s+)?(?:ONLY\s+)?({TABLA})\s+DETACH\s+PARTITION\b
    )""",
    re.I | re.X,
)
# Verbo al final del literal o seguido de hueco: la tabla llega por +=, join o concatenacion. Los verbos de
# una palabra solo en mayusculas: "update" es tambien un valor de los mensajes de los exchanges.
VERBO_SOLO = re.compile(
    r"""(?<!\bFOR\s)(?<!\bDO\s)(?<!\bKEY\s)\b(?:
      (?i:INSERT\s+INTO|DELETE\s+FROM|MERGE\s+INTO|TRUNCATE\s+TABLE|DROP\s+TABLE(?:\s+IF\s+EXISTS)?
        |ALTER\s+TABLE(?:\s+IF\s+EXISTS)?)
    | UPDATE|TRUNCATE|COPY
    )(?:\s+ONLY)?(?:\s*$|\s+\{\})""",
    re.X,
)
# Llamadas que escriben sin SQL literal: metodo -> posicion de la tabla (o del SQL en copy_expert).
COPIA = {"copy_records_to_table": 0, "copy_to_table": 0, "copy_from": 1}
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


def es_literal(nodo):
    return (
        isinstance(nodo, ast.JoinedStr)
        or (isinstance(nodo, ast.Constant) and isinstance(nodo.value, str))
        or (
            isinstance(nodo, ast.BinOp)
            and isinstance(nodo.op, ast.Add)
            and isinstance(nodo.left, (ast.Constant, ast.JoinedStr, ast.BinOp))
        )
    )


def destinos(texto, madres, python, shell=False):
    """(desplazamiento, tabla o None) de cada escritura del texto."""
    sql = texto if shell else limpia(texto)
    tramos = []
    for m in ESCRIBE.finditer(sql):
        tramos.append((m.start(), m.end()))
        for destino in m[m.lastindex].split(","):
            tabla = nombre(re.sub(r"^ONLY\s+", "", destino.strip(), flags=re.I))
            tabla = madres.get(tabla, re.sub(r"_p\d{8}$", "", tabla))
            yield sql.count("\n", 0, m.start()), tabla if re.fullmatch(r"[a-z_]\w*", tabla) else None
    if python:
        for m in VERBO_SOLO.finditer(sql):
            if not any(a <= m.start() < b for a, b in tramos):
                yield sql.count("\n", 0, m.start()), None


def recorre(arbol, madres):
    """Un solo recorrido: escrituras (linea, funcion, tabla o None), imports y nombres cargados."""
    hechas, imports, cargas = [], [], []
    pila = [(arbol, "<modulo>", False)]
    while pila:
        nodo, funcion, en_literal = pila.pop()
        tipo = type(nodo)
        if tipo is ast.FunctionDef or tipo is ast.AsyncFunctionDef:
            funcion = nodo.name
        elif tipo is ast.Name:
            if type(nodo.ctx) is ast.Load:
                cargas.append((nodo.lineno, funcion, nodo.id))
            continue
        elif tipo is ast.Attribute and type(nodo.ctx) is ast.Load and (ruta := dotted(nodo)):
            cargas.append((nodo.lineno, funcion, ruta))
            continue
        elif tipo is ast.Import or tipo is ast.ImportFrom:
            imports.append(nodo)
            continue
        elif not en_literal and es_literal(nodo):
            for salto, tabla in destinos(fragmento(nodo), madres, True):
                hechas.append((nodo.lineno + salto, funcion, tabla))
            en_literal = True
        elif tipo is ast.Call and type(nodo.func) is ast.Attribute:
            metodo = nodo.func.attr
            if metodo in COPIA:
                clave = "table" if metodo == "copy_from" else "table_name"
                arg = next((k.value for k in nodo.keywords if k.arg == clave), None)
                if arg is None and len(nodo.args) > COPIA[metodo]:
                    arg = nodo.args[COPIA[metodo]]
                tabla = None
                if isinstance(arg, ast.Constant) and isinstance(arg.value, str):
                    tabla = madres.get(nombre(arg.value), re.sub(r"_p\d{8}$", "", nombre(arg.value)))
                hechas.append((nodo.lineno, funcion, tabla if tabla and re.fullmatch(r"[a-z_]\w*", tabla) else None))
            elif metodo == "copy_expert" and not (nodo.args and es_literal(nodo.args[0])):
                hechas.append((nodo.lineno, funcion, None))
        pila.extend((hijo, funcion, en_literal) for hijo in ast.iter_child_nodes(nodo))
    return hechas, imports, cargas


def fuentes():
    for carpeta in ("app", "tools", "scripts", "deploy"):
        for ruta in sorted((RAIZ / carpeta).rglob("*")):
            fichero = str(ruta.relative_to(RAIZ))
            if carpeta != "deploy" and ruta.suffix == ".py":
                yield fichero, ast.parse(ruta.read_text(), fichero)
            elif carpeta != "app" and ruta.suffix in (".sh", ".sql"):
                yield fichero, re.sub(r"(?m)^[ \t]*#.*", "", ruta.read_text())


def dotted(nodo):
    partes = []
    while isinstance(nodo, ast.Attribute):
        partes.append(nodo.attr)
        nodo = nodo.value
    if isinstance(nodo, ast.Name):
        return ".".join([nodo.id, *reversed(partes)])
    return None


class Modulos:
    """Resuelve constantes de escritura a traves de import y from-import, sin importar nada."""

    def __init__(self, arboles, imports, madres):
        self.ficheros = {}
        for fichero in arboles:
            punto = fichero[:-3].replace("/", ".")
            self.ficheros[punto.removesuffix(".__init__")] = fichero
        self.constantes, self.enlaces = {}, {}
        for fichero, arbol in arboles.items():
            consts, enlaces = {}, {}
            for nodo in arbol.body:
                if isinstance(nodo, (ast.Assign, ast.AnnAssign)) and nodo.value is not None:
                    hechas = [t for _, _, t in recorre(nodo.value, madres)[0]]
                    objetivos = nodo.targets if isinstance(nodo, ast.Assign) else [nodo.target]
                    for objetivo in objetivos if hechas else ():
                        if isinstance(objetivo, ast.Name):
                            consts[objetivo.id] = hechas
            for nodo in imports[fichero]:
                if isinstance(nodo, ast.Import):
                    for a in nodo.names:
                        if a.asname:
                            enlaces[a.asname] = ("mod", self.resuelve(fichero, a.name, 0))
                        else:
                            raiz = a.name.split(".")[0]
                            enlaces[raiz] = ("mod", self.resuelve(fichero, raiz, 0) or raiz)
                    continue
                origen = self.resuelve(fichero, nodo.module or "", nodo.level)
                for a in nodo.names:
                    if a.name == "*":
                        enlaces.setdefault("*", []).append((origen, nodo.lineno))
                    elif origen and f"{origen}.{a.name}" in self.ficheros:
                        enlaces[a.asname or a.name] = ("mod", f"{origen}.{a.name}")
                    elif origen:
                        enlaces[a.asname or a.name] = ("nombre", origen, a.name)
            self.constantes[fichero], self.enlaces[fichero] = consts, enlaces

    def resuelve(self, fichero, modulo, nivel):
        if nivel:
            paquete = fichero.split("/")[:-nivel]
            candidato = ".".join(paquete + ([modulo] if modulo else []))
            return candidato if candidato in self.ficheros else None
        if modulo in self.ficheros:
            return modulo
        hermano = ".".join(fichero.split("/")[:-1] + [modulo])
        return hermano if hermano in self.ficheros else None

    def constante(self, modulo, nombre_, vistos=()):
        """Tablas (None si no se resuelve) de la constante modulo.nombre_, o [] si no escribe."""
        fichero = self.ficheros.get(modulo)
        if fichero is None or nombre_ == "*" or (modulo, nombre_) in vistos:
            return []
        if nombre_ in self.constantes[fichero]:
            return self.constantes[fichero][nombre_]
        vistos = (*vistos, (modulo, nombre_))
        enlace = self.enlaces[fichero].get(nombre_)
        if enlace and enlace[0] == "nombre":
            return self.constante(enlace[1], enlace[2], vistos)
        for origen, _ in self.enlaces[fichero].get("*", []):
            if hechas := self.constante(origen, nombre_, vistos):
                return hechas
        return []

    def usos(self, fichero, cargas):
        """(linea, funcion, tabla o None) por cada uso de una constante de escritura importada."""
        enlaces = self.enlaces[fichero]
        for origen, linea in enlaces.get("*", []):
            otro = self.ficheros.get(origen)
            if otro and any(self.constante(origen, n) for n in [*self.constantes[otro], *self.enlaces[otro]]):
                yield linea, "<modulo>", None
        for linea, funcion, ruta in cargas:
            partes = ruta.split(".")
            enlace = enlaces.get(partes[0])
            hechas = []
            if enlace and enlace[0] == "nombre":
                hechas = self.constante(enlace[1], enlace[2])
            elif enlace and enlace[1]:
                for corte in range(len(partes), 1, -1):
                    *modulo, nombre_ = [enlace[1], *partes[1:corte]]
                    if hechas := self.constante(".".join(modulo), nombre_):
                        break
            for tabla in hechas:
                yield linea, funcion, tabla


def censo(madres):
    pares = defaultdict(list)
    pendientes = defaultdict(list)
    guiones = set()
    arboles, hechas, imports, cargas = {}, {}, {}, {}
    for fichero, contenido in fuentes():
        if isinstance(contenido, ast.Module):
            arboles[fichero] = contenido
            hechas[fichero], imports[fichero], cargas[fichero] = recorre(contenido, madres)
            continue
        guiones.add(fichero)
        for salto, tabla in destinos(contenido, madres, False, fichero.endswith(".sh")):
            if tabla:
                pares[tabla, "guion " + fichero].append(1 + salto)
            else:
                pendientes[fichero, "guion"].append(1 + salto)
    modulos = Modulos(arboles, imports, madres)
    for fichero in arboles:
        for linea, funcion, tabla in [*hechas[fichero], *modulos.usos(fichero, cargas[fichero])]:
            if tabla:
                pares[tabla, fichero].append(linea)
            else:
                pendientes[fichero, funcion].append(linea)
    return pares, pendientes, guiones


def lee_lista():
    claves, excusas = {}, {}
    for linea in LISTA.read_text().splitlines():
        if not linea or linea.startswith("#"):
            continue
        campos = linea.split("\t")
        if campos[1] == "excusa":
            excusas[campos[0]] = campos[2]
        else:
            claves[tuple(campos[:-1])] = int(campos[-1])
    return claves, excusas


def sitios(clave, lineas):
    fichero = clave[1].removeprefix("guion ")
    texto = f"{fichero}:{','.join(map(str, sorted(lineas)))}"
    if clave[0] == "sin_resolver":
        return f"sin_resolver {texto} {clave[2]}"
    return f"{clave[0]} {'guion ' if clave[1].startswith('guion ') else ''}{texto}"


def escribe(tablas, pares, pendientes):
    excusas = {}
    if LISTA.exists():
        for linea in LISTA.read_text().splitlines():
            campos = linea.split("\t")
            if len(campos) == 3 and campos[1] == "excusa":
                excusas[campos[0]] = campos[2]
    filas = ["# tabla\tmodulo\tsitios | sin_resolver\tfichero\tfuncion\tsitios | tabla\texcusa\tmotivo"]
    claves = {**{k: v for k, v in pares.items()}, **{("sin_resolver", *k): v for k, v in pendientes.items()}}
    filas += ["\t".join([*k, str(len(v))]) for k, v in sorted(claves.items())]
    con_dueno = {t for t, _ in pares}
    filas += [f"{t}\texcusa\t{m}" for t, m in excusas.items() if t in tablas - con_dueno]
    LISTA.write_text("\n".join(filas) + "\n")


def comprueba(regenera=False):
    tablas, madres = esquema()
    pares, pendientes, guiones = censo(madres)
    if regenera:
        escribe(tablas, pares, pendientes)
    ahora = {**pares, **{("sin_resolver", *k): v for k, v in pendientes.items()}}
    lista, excusas = lee_lista()
    sin_dueno = tablas - {t for t, _ in pares}
    errores = []
    for clave in sorted(set(ahora) | set(lista)):
        lineas = ahora.get(clave, [])
        antes = lista.get(clave)
        if antes is None:
            errores.append(f"fuera de lista: {sitios(clave, lineas)} ({len(lineas)} sitios)")
        elif len(lineas) > antes:
            errores.append(f"sitios de mas: {sitios(clave, lineas)} ({antes} -> {len(lineas)})")
        elif len(lineas) < antes:
            errores.append(
                f"actualiza la lista, solo encoge: {' '.join(clave)} ({antes} -> {len(lineas)})"
                + (f" en {sitios(clave, lineas)}" if lineas else "")
            )
    for tabla, motivo in excusas.items():
        if tabla in sin_dueno and motivo.strip():
            sin_dueno.remove(tabla)
        else:
            errores.append(f"actualiza la lista, solo encoge: {tabla} excusa")
    for tabla in sorted(sin_dueno):
        errores.append(f"{tabla} sin escritor ni excusa")
    duenos = defaultdict(list)
    for tabla, modulo in pares:
        duenos[tabla].append(modulo)
    for tabla, modulos in sorted(duenos.items()):
        if len(modulos) > 1:
            errores.append(f"dos duenos: {tabla} {', '.join(sorted(modulos))}")
    for error in errores:
        print("ROJO", error)
    print(
        f"tablas={len(tablas)} pares={len(pares)} sitios={sum(map(len, pares.values()))}"
        f" sin_resolver={sum(map(len, pendientes.values()))} guiones={len(guiones)}"
    )
    return int(bool(errores))


if __name__ == "__main__":
    try:
        raise SystemExit(comprueba("--escribe" in sys.argv[1:]))
    except (OSError, SyntaxError, ValueError) as error:
        print("NOMED", error)
        raise SystemExit(2) from error
