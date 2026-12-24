"""K135 · El registro de hallazgos contra las pruebas del arbol.

Registro: docs/HALLAZGOS.tsv, una linea por hallazgo con COLUMNAS. Un hallazgo CERRADO lleva tarea, entrega (#PR, o el tren
que aun no tiene PR) y una prueba o mas, «fichero.py::funcion» separadas por espacio; uno ABIERTO o DESCARTADO, su motivo.

CURADO (CER-2) es el que tiene su codigo y su prueba pero nadie ha visto aun funcionar en produccion: lleva lo mismo que un cerrado
y ademas el motivo, que dice que falta por ver. Pasa a cerrado cuando se ve. No hace falta para lo que su prueba ya demuestra entero.

LIMITE es lo que el sistema o la fuente no pueden dar y no hay codigo que lo arregle: un hecho, no un fallo. No lleva severidad y
su motivo dice donde lo lee quien use ese dato, con la frase: «Escrito en docs/X.md «frase»» o «Escrito en sql/schema.sql::tabla
«frase»», en el comentario pegado a su CREATE TABLE. Si la frase desaparece de alli, ROJO. Un fallo que se puede reparar es abierto.

PRUEBAS DE NODE: «js/fichero.test.js::titulo_de_la_prueba», el titulo con «_» por cada tramo que no sea letra o numero. Tiene que
existir entre comillas (los titulos con ${...} no valen), el fichero no puede traer skip, todo ni only, y la CI tiene que correr
`node --test tests/js/` en un paso con la misma condicion que el de pytest y sin continue-on-error.

La prueba tiene que existir en tests/ con ese nombre y no saltarse. Se mira con el arbol de sintaxis (no se importa nada): marcas
skip, skipif y xfail en la funcion, su clase o su fichero, y llamadas a skip o xfail en ella, en el fichero y en lo que usa
de el o de conftest.py. Se admiten los saltos que la CI no da: el que dice TEST_DATABASE_URL, el skipif cuya unica condicion es
que esa variable falte (SIN_BASE) y el importorskip de un modulo del repo o de pyproject.toml. Si el arbol trae la lista de saltadas de la CI, una prueba del registro no puede estar ahi.

rc 0 VERDE, 1 ROJO. Sin registro es ROJO: el arbol que no lo trae no tiene quien lo guarde."""

import ast
import os
import re
import sys
from collections import Counter
from pathlib import Path

REGISTRO = "docs/HALLAZGOS.tsv"
SALTADAS = "tests/saltadas-permitidas.tsv"
COLUMNAS = ("id", "severidad", "estado", "tarea", "entrega", "prueba", "hallazgo", "motivo")
ESTADOS = ("cerrado", "curado", "abierto", "descartado", "limite")
SEVERIDADES = ("ALTA", "MEDIA", "BAJA", "-")
ZONAS = {"Z1": 21, "Z2": 24, "Z3": 27, "Z4": 25, "Z5": 30}  # las cinco zonas de la auditoria a ciegas: de NN = 01 a la cifra
ID = re.compile(r"[A-Za-z0-9]+(-[A-Za-z0-9]+)+")
ENTREGA = re.compile(r"(#\d+|tren\d+)(,(#\d+|tren\d+))*")
PRUEBA = re.compile(r"(test_\w+\.py)::((?:Test\w*::)?test\w*)")
PRUEBA_JS = re.compile(r"js/([\w.-]+\.test\.js)::(\w+)")
TITULO_JS = re.compile(r"""^\s*test\(\s*(['"])((?:(?!\1)[^\\\n]|\\.)+)\1""", re.M)
SALTO_JS = re.compile(r"\.(?:skip|todo|only)\b|\b(?:skip|todo|only)\s*:|process\.exit")
ESCRITO = re.compile(r"Escrito en (docs/[\w/.-]+\.md|sql/schema\.sql::(\w+)) «([^»]{20,})»")
MARCAS = {"skip", "skipif", "xfail"}
SALTOS = {"skip", "xfail", "skipTest", "importorskip"}
SIN_BASE = {"not os.getenv('TEST_DATABASE_URL')", "not os.environ.get('TEST_DATABASE_URL')"}


class Fichero:
    """Lo que hace falta de un fichero de pruebas: sus nombres, sus marcas y a que llama cada uno."""

    def __init__(self, ruta):
        self.arbol = ast.parse(ruta.read_text(encoding="utf-8"))
        self.nombres = {}
        for n in self.arbol.body:
            if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)):
                self.nombres[n.name] = n
            elif isinstance(n, ast.ClassDef):
                self.nombres[n.name] = n
                for m in n.body:
                    if isinstance(m, (ast.FunctionDef, ast.AsyncFunctionDef)):
                        self.nombres[f"{n.name}::{m.name}"] = m

    def sueltas(self):
        """Lo que se ejecuta al importar: todo menos los cuerpos de funciones y clases."""
        return [n for n in self.arbol.body if not isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))]


def marcas(nodos):
    de_la_base = {n.func for nodo in nodos for n in ast.walk(nodo) if isinstance(n, ast.Call) and n.args
                  and getattr(n.func, "attr", None) == "skipif" and {ast.unparse(a) for a in n.args} <= SIN_BASE}
    return sorted({n.attr for nodo in nodos for n in ast.walk(nodo) if isinstance(n, ast.Attribute) and n.attr in MARCAS and n not in de_la_base
                   and isinstance(n.value, ast.Attribute) and n.value.attr == "mark"})


def pytestmark(cuerpo):
    return [n for n in cuerpo if isinstance(n, (ast.Assign, ast.AnnAssign))
            and any(isinstance(t, ast.Name) and t.id == "pytestmark" for t in getattr(n, "targets", None) or [n.target])]


def saltos(nodos, propios):
    """Las llamadas que saltan la prueba y no son de las admitidas, con su linea."""
    malos = []
    for n in (x for nodo in nodos for x in ast.walk(nodo) if isinstance(x, ast.Call)):
        nombre = n.func.attr if isinstance(n.func, ast.Attribute) else getattr(n.func, "id", None)
        if nombre not in SALTOS:
            continue
        texto = " ".join(c.value for a in [*n.args, *(k.value for k in n.keywords)] for c in ast.walk(a)
                         if isinstance(c, ast.Constant) and isinstance(c.value, str))
        if nombre == "importorskip" and texto.split(".")[0] in propios:
            continue
        if nombre == "skip" and "TEST_DATABASE_URL" in texto:
            continue
        malos.append((n.lineno, nombre))
    return malos


def alcance(nodo, fichero, conftest):
    """La prueba y las funciones y fixtures que usa, de su fichero o de conftest.py, hasta el final de la cadena."""
    vistos, cola = [], [nodo]
    while cola:
        n = cola.pop()
        if any(n is v for v in vistos):
            continue
        vistos.append(n)
        usados = {x.id for x in ast.walk(n) if isinstance(x, ast.Name)} | {x.arg for x in ast.walk(n) if isinstance(x, ast.arg)}
        usados |= {x.value for d in getattr(n, "decorator_list", []) for x in ast.walk(d)  # usefixtures("...")
                   if isinstance(x, ast.Constant) and isinstance(x.value, str)}
        for u in usados:
            cola += [f.nombres[u] for f in (fichero, conftest) if f and u in f.nombres][:1]
    return vistos


def paso_de_ci(texto, orden):
    """(condicion, texto) del paso de ci.yml que corre `orden`, o None. Sin YAML: el check va con python3 -I y nada mas."""
    for paso in re.split(r"^ {6}- ", texto, flags=re.M)[1:]:
        vivo = "\n".join(x for x in paso.splitlines() if not x.lstrip().startswith("#"))
        if re.search(rf"^ +(?:run: )?{re.escape(orden)}(?: |$)", vivo, re.M):
            si = re.search(r"^ {8}if: (.*)$", vivo, re.M)
            return (si[1].strip() if si else ""), vivo
    return None


def fallo_de_node(arbol, prueba, fichero, titulo):
    ruta = arbol / "tests/js" / fichero
    if not ruta.is_file():
        return f"{prueba}: no existe tests/js/{fichero}"
    texto = re.sub(r"^\s*//[^\n]*|/\*[\s\S]*?\*/", "", ruta.read_text(encoding="utf-8"), flags=re.M)
    if titulo not in {re.sub(r"\W+", "_", t[1]).strip("_") for t in TITULO_JS.findall(texto)}:
        return f"{prueba}: el fichero no tiene esa prueba"
    if m := SALTO_JS.search(texto):
        return f"{prueba}: puede saltarse ({m[0]})"
    ci = arbol / ".github/workflows/ci.yml"
    ci = ci.read_text(encoding="utf-8") if ci.is_file() else ""
    node, pytest_ = paso_de_ci(ci, "node --test tests/js/"), paso_de_ci(ci, "pytest")
    if not node or "continue-on-error" in node[1] or not pytest_ or node[0] != pytest_[0]:
        return f"{prueba}: la CI no corre `node --test tests/js/` siempre que corre pytest, o no falla con ella"
    return None


def plano(texto):
    return " ".join(texto.split())


def fallo_de_limite(arbol, motivo):
    """Un limite tiene que estar escrito donde lo lee quien use el dato."""
    m = ESCRITO.search(motivo)
    if not m:
        return "limite sin su sitio: el motivo dice «Escrito en docs/X.md «frase»» o «Escrito en sql/schema.sql::tabla «frase»»"
    ruta = arbol / m[1].split("::")[0]
    texto = ruta.read_text(encoding="utf-8") if ruta.is_file() else ""
    if m[2]:  # solo el comentario pegado a la tabla: en otra parte del fichero no lo ve quien la lee
        crea = re.search(rf"((?:^--.*\n)+)CREATE TABLE IF NOT EXISTS {m[2]} \(", texto, re.M)
        texto = re.sub(r"^--", "", crea[1], flags=re.M) if crea else ""
    return None if plano(m[3]) in plano(texto) else f"limite que no esta escrito en {m[1]}: «{m[3]}»"


def fallo_de_prueba(arbol, prueba, cache, propios):
    if js := PRUEBA_JS.fullmatch(prueba):
        return fallo_de_node(arbol, prueba, js[1], js[2])
    m = PRUEBA.fullmatch(prueba)
    if not m:
        return f"«{prueba}» no es fichero.py::funcion"
    ruta = arbol / "tests" / m[1]
    if not ruta.is_file():
        return f"{prueba}: no existe tests/{m[1]}"
    f = cache.setdefault(m[1], None) or Fichero(ruta)
    cache[m[1]] = f
    nodo = f.nombres.get(m[2])
    if nodo is None:
        return f"{prueba}: el fichero no tiene esa prueba"
    clase = f.nombres.get(m[2].split("::")[0]) if "::" in m[2] else None
    con_marca = [*nodo.decorator_list, *pytestmark(f.arbol.body)]
    con_marca += [*clase.decorator_list, *pytestmark(clase.body)] if clase else []
    if puestas := marcas(con_marca):
        return f"{prueba}: lleva la marca {', '.join(puestas)}"
    if malos := saltos([*f.sueltas(), *alcance(nodo, f, cache["conftest.py"])], propios):
        return f"{prueba}: puede saltarse ({malos[0][1]} en la linea {malos[0][0]})"
    return None


def modulos_propios(arbol):
    """Lo que importorskip encuentra siempre: los modulos del repo y las dependencias declaradas."""
    declarados = re.findall(r'^\s*"([A-Za-z0-9_-]+)', (arbol / "pyproject.toml").read_text(encoding="utf-8"), re.M) \
        if (arbol / "pyproject.toml").is_file() else []
    del_repo = [p.stem for d in ("app", "scripts", "tools") for p in (arbol / d).rglob("*.py")]
    return {x.replace("-", "_") for x in declarados} | set(del_repo) | {"app"}


def comprueba(arbol):
    registro = arbol / REGISTRO
    if not registro.is_file():
        return [f"no existe {REGISTRO}"], Counter()
    lineas = [(n, x) for n, x in enumerate(registro.read_text(encoding="utf-8").splitlines(), 1) if x.strip() and x[0] != "#"]
    if not lineas or tuple(lineas[0][1].split("\t")) != COLUMNAS:
        return [f"{REGISTRO}: la cabecera no es {' '.join(COLUMNAS)}"], Counter()
    conftest = arbol / "tests/conftest.py"
    cache = {"conftest.py": Fichero(conftest) if conftest.is_file() else None}
    propios = modulos_propios(arbol)
    permitidas = (arbol / SALTADAS).read_text(encoding="utf-8") if (arbol / SALTADAS).is_file() else ""
    en_lista = set(re.findall(r"tests/(test_\w+\.py(?:::\w+)*)", permitidas))
    rojos, cuenta, ids = [], Counter(), Counter()
    for n, linea in lineas[1:]:
        campos = linea.split("\t")
        if len(campos) != len(COLUMNAS):
            rojos.append(f"{REGISTRO}:{n}: {len(campos)} columnas, se esperan {len(COLUMNAS)}")
            continue
        d = dict(zip(COLUMNAS, (c.strip() for c in campos), strict=True))
        quien, pruebas = d["id"], d["prueba"].split() if d["prueba"] != "-" else []
        ids[quien] += 1
        cuenta[d["estado"]] += 1
        if not ID.fullmatch(quien):
            rojos.append(f"{REGISTRO}:{n}: «{quien}» no es un id")
        if d["severidad"] not in SEVERIDADES or (d["severidad"] == "-" and quien[:2] in ZONAS):
            rojos.append(f"{quien}: severidad «{d['severidad']}»")
        if not d["hallazgo"] or d["hallazgo"] == "-":
            rojos.append(f"{quien}: no dice cual es el hallazgo")
        sin_motivo = d["motivo"] in ("", "-")
        if d["estado"] in ("cerrado", "curado"):
            if d["tarea"] in ("", "-"):
                rojos.append(f"{quien}: {d['estado']} sin tarea")
            if not ENTREGA.fullmatch(d["entrega"]):
                rojos.append(f"{quien}: {d['estado']} sin PR ni tren («{d['entrega']}»)")
            if not pruebas:
                rojos.append(f"{quien}: {d['estado']} sin prueba")
            if d["estado"] == "curado" and sin_motivo:
                rojos.append(f"{quien}: curado sin motivo: que falta por ver en produccion")
        elif d["estado"] in ESTADOS:
            if sin_motivo:
                rojos.append(f"{quien}: {d['estado']} sin motivo")
            elif d["estado"] == "limite":
                if d["severidad"] != "-":
                    rojos.append(f"{quien}: limite con severidad «{d['severidad']}»: si es un fallo, es abierto")
                if fallo := fallo_de_limite(arbol, d["motivo"]):
                    rojos.append(f"{quien}: {fallo}")
        else:
            rojos.append(f"{quien}: estado «{d['estado']}», se espera {', '.join(ESTADOS)}")
        for p in pruebas:
            if fallo := fallo_de_prueba(arbol, p, cache, propios):
                rojos.append(f"{quien}: {fallo}")
            elif p in en_lista or p.split("::")[0] in en_lista:
                rojos.append(f"{quien}: {p}: esta en {SALTADAS}")
    rojos += [f"{i}: repetido ({v} lineas)" for i, v in ids.items() if v > 1]
    faltan = [i for z, k in ZONAS.items() for i in (f"{z}-{x:02d}" for x in range(1, k + 1)) if i not in ids]
    if faltan:
        rojos.append(f"sin linea en el registro: {', '.join(faltan)}")
    return rojos, cuenta


def main():
    arbol = Path(os.environ.get("K135_REPO") or os.environ.get("REPO") or Path(__file__).resolve().parents[2])
    rojos, cuenta = comprueba(arbol)
    resumen = " · ".join(f"{cuenta[e]} {e}s" for e in ESTADOS)
    if rojos:
        print(f"ROJO: {len(rojos)} fallos en el registro de hallazgos ({resumen})")
        print("\n".join(f"  {r}" for r in rojos))
        return 1
    print(f"VERDE: {sum(cuenta.values())} hallazgos ({resumen}); cada cerrado o curado nombra una prueba que existe y no se salta")
    return 0


if __name__ == "__main__":
    sys.exit(main())
