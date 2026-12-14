"""python3 -I tools/ci/selecciona.py --base <sha> --head <sha>

El plan de lineas clave=valor sirve tanto para inspeccion como para GITHUB_OUTPUT.
Solo se estrecha la corrida si se reconoce TODO el diff y se resuelven los imports.
Una prueba entra por su cierre de imports o porque nombra como literal el fichero cambiado, su
carpeta o su modulo. Si la prueba (o su conftest o un ayudante de tests/) lee ficheros, importa
por cadena o lanza algo sin resolver, entra siempre. Se siguen tambien los programas que
ejecuta, sin correrlos. JavaScript se prueba en todos los planes.
  --censo  imprime cuantas pruebas son de texto/dinamicas y cuales entran siempre
"""

import argparse
import ast
import io
import re
import shlex
import subprocess
import sys
import tarfile
import tempfile
from fnmatch import fnmatchcase
from functools import cache
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
from cierre_imports import _importados  # noqa: E402

RAICES = ("app", "scripts", "tools", "tests")

# Llamada -> que argumento posicional (o palabra clave) es la ruta, el modulo o la orden.
LEE = {"open": 0, "read_text": None, "read_bytes": None, "glob": 0, "rglob": 0, "iglob": 0,
       "iterdir": None, "listdir": 0, "scandir": 0, "walk": 0, "exists": 0, "is_file": 0,
       "is_dir": 0, "stat": 0, "getsource": 0, "getsourcelines": 0, "getsourcefile": 0,
       "getfile": 0, "read_csv": 0}
CARGA = {"spec_from_file_location": (1, "location"), "SourceFileLoader": (1, "path"),
         "import_module": (0, "name"), "__import__": (0, "name"), "run_path": (0, "path_name"),
         "run_module": (0, "mod_name"), "exec": (0, "source")}
PROCESO = {"subprocess": {"run", "call", "check_call", "check_output", "Popen", "getoutput", "getstatusoutput"},
           "os": {"system", "popen", "execv", "execvp", "spawnv", "spawnl"},
           "asyncio": {"create_subprocess_exec", "create_subprocess_shell"},
           "shutil": {"copy", "copy2", "copyfile", "copytree"}}
SEPARA = re.compile(r"[\s'\"`=,;:()\[\]{}<>|&]+")
SUFIJO = re.compile(r"\.[A-Za-z0-9]{1,5}")
TEMPORAL = "\0"  # tmp_path y compania: resuelto, pero no nombra nada del repositorio
FIXTURAS_TEMPORALES = {"tmp_path", "tmpdir", "tmp_path_factory", "tmpdir_factory"}


def git(*args):
    return subprocess.check_output(["git", *args])


def fichas(literales):
    """Las fichas con forma de ruta o de modulo de cada literal: «python3 tools/x.py» da tools/x.py."""
    for literal in literales:
        for ficha in SEPARA.split(literal):
            ficha = "/".join(p for p in ficha.split("/") if p not in ("", ".", "..")).rstrip(".")
            if re.search(r"\w", ficha) and not SUFIJO.fullmatch(ficha):
                yield ficha


@cache
def nombra(ficha, ruta):
    """La ficha es el fichero, una de sus carpetas o su nombre de modulo (se admite un patron glob)."""
    partes = ruta.split("/")
    formas = [partes]
    if ruta.endswith(".py"):
        formas.append(partes[:-1] + [partes[-1][:-3]])
    candidatas = [ficha.split("/")]
    if "/" not in ficha and "." in ficha:
        candidatas.append(ficha.split("."))
    for forma in formas:
        for cand in candidatas:
            n = len(cand)
            for i in range(len(forma) - n + 1):
                if all(fnmatchcase(f, c) for f, c in zip(forma[i:i + n], cand, strict=True)):
                    return True
            # Ruta absoluta o con prefijo: acaba en la ruta del fichero
            if n > len(forma) and all(fnmatchcase(f, c) for f, c in zip(forma, cand[-len(forma):], strict=True)):
                return True
    return False


def programa(orden, nombre, asignado, propio):
    """Ruta del programa en el arbol de Git. Un argumento literal no resuelve una orden dinamica."""
    def valor(expr, vistos=frozenset()):
        if isinstance(expr, ast.Name):
            if expr.id == "__file__":
                return propio
            valores = asignado.get(expr.id, [])
            if len(valores) == 1 and expr.id not in vistos:
                return valor(valores[0], vistos | {expr.id})
        if isinstance(expr, ast.Constant) and isinstance(expr.value, str):
            return expr.value
        if isinstance(expr, ast.Attribute) and expr.attr == "executable" and getattr(expr.value, "id", "") == "sys":
            return "python"
        if isinstance(expr, ast.Call) and not expr.keywords:
            funcion = getattr(expr.func, "id", None) or getattr(expr.func, "attr", None)
            if funcion in ("str", "Path") and len(expr.args) == 1:
                return valor(expr.args[0], vistos)
            if isinstance(expr.func, ast.Attribute) and expr.func.attr == "resolve" and not expr.args:
                return valor(expr.func.value, vistos)
        if isinstance(expr, ast.Attribute) and expr.attr == "parent":
            ruta = valor(expr.value, vistos)
            if ruta:
                return str(Path(ruta).parent)
        if isinstance(expr, ast.Subscript) and getattr(expr.value, "attr", "") == "parents":
            ruta = valor(expr.value.value, vistos)
            i = getattr(expr.slice, "value", None)
            if ruta and isinstance(i, int) and 0 <= i < len(Path(ruta).parents):
                return str(Path(ruta).parents[i])
        if isinstance(expr, ast.BinOp) and isinstance(expr.op, ast.Div):
            base, parte = valor(expr.left, vistos), valor(expr.right, vistos)
            if base and parte:
                return str(Path(base) / parte)
        return None

    modulo = nombre == "run_module"
    if nombre in ("run_path", "run_module"):
        ruta = valor(orden)
    else:
        if isinstance(orden, ast.Name) and len(asignado.get(orden.id, [])) == 1:
            orden = asignado[orden.id][0]
        if isinstance(orden, (ast.List, ast.Tuple)):
            args = [valor(a) for a in orden.elts]
        else:
            texto = valor(orden)
            if not texto or re.search(r"[;&|<>$`\n]", texto):
                return None
            try:
                args = shlex.split(texto)
            except ValueError:
                return None
        if not args or not args[0]:
            return None
        ruta = args.pop(0)
        if re.fullmatch(r"python[\d.]*", Path(ruta).name):
            while args and args[0] in ("-I", "-S", "-B", "-u", "-O", "-E", "-s"):
                args.pop(0)
            modulo = args[:1] == ["-m"]
            if modulo:
                args.pop(0)
            ruta = args[0] if args else None
    if not ruta:
        return None
    if modulo:
        ruta = ruta.replace(".", "/") + ".py"
    return Path(ruta)


def lectura(arbol, f, fuentes):
    """Lecturas, lineas sin resolver, literales y programas que hay que analizar a su vez."""
    raiz = ast.parse(f.read_bytes(), filename=str(f))
    propio = str(f.relative_to(arbol))
    modulos, desde, alias = {}, {}, {}
    asignado, llamadas = {}, {}
    nodos = list(ast.walk(raiz))
    for n in nodos:
        if isinstance(n, ast.Call) and isinstance(n.func, ast.Name):
            llamadas.setdefault(n.func.id, []).append(n)
    for n in nodos:
        if isinstance(n, ast.Import):
            for a in n.names:
                modulos[a.asname or a.name.split(".")[0]] = a.name if a.asname else a.name.split(".")[0]
        elif isinstance(n, ast.ImportFrom):
            for a in n.names:
                desde[a.asname or a.name] = n.module or ""
                alias[a.asname or a.name] = a.name
        elif isinstance(n, (ast.Assign, ast.AnnAssign, ast.AugAssign, ast.NamedExpr)) and n.value:
            for t in n.targets if isinstance(n, ast.Assign) else [n.target]:
                for nombre in ast.walk(t):
                    if isinstance(nombre, ast.Name):
                        asignado.setdefault(nombre.id, []).append(n.value)
        elif isinstance(n, (ast.For, ast.AsyncFor, ast.comprehension)):
            for nombre in ast.walk(n.target):
                if isinstance(nombre, ast.Name):
                    asignado.setdefault(nombre.id, []).append(n.iter)
        elif isinstance(n, ast.withitem) and n.optional_vars is not None:
            for nombre in ast.walk(n.optional_vars):
                if isinstance(nombre, ast.Name):
                    asignado.setdefault(nombre.id, []).append(n.context_expr)
        elif isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)):
            # Un parametro vale lo que le dan: defectos, parametrize y las llamadas de este fichero.
            args = n.args.posonlyargs + n.args.args
            for a, defecto in zip(args[::-1], n.args.defaults[::-1], strict=False):
                asignado.setdefault(a.arg, []).append(defecto)
            for deco in n.decorator_list:
                if isinstance(deco, ast.Call) and getattr(deco.func, "attr", "") == "parametrize":
                    for a in args:
                        asignado.setdefault(a.arg, []).extend(deco.args[1:2])
            for llamada in llamadas.get(n.name, []):
                for a, valor in zip(args, llamada.args, strict=False):
                    asignado.setdefault(a.arg, []).append(valor)
                for kw in llamada.keywords:
                    asignado.setdefault(kw.arg, []).append(kw.value)

    por_nombre = {}

    def literales(expr):
        if isinstance(expr, ast.Constant):
            return {expr.value} if isinstance(expr.value, str) else set()
        if isinstance(expr, ast.Name):
            if expr.id == "__file__":
                return {propio}
            if expr.id in FIXTURAS_TEMPORALES:
                return {TEMPORAL}
            if expr.id not in por_nombre:
                por_nombre[expr.id] = set()  # un ciclo se corta aqui
                por_nombre[expr.id] = set().union(*(literales(v) for v in asignado.get(expr.id, [])))
            return por_nombre[expr.id]
        # Subir de carpeta pierde el nombre del fichero: RAIZ.rglob("*") no se resuelve.
        if isinstance(expr, ast.Attribute) and expr.attr in ("parent", "parents"):
            return set()
        # modulo.__file__ de un modulo importado: su fuente ya la sigue el cierre de imports
        if isinstance(expr, ast.Attribute) and expr.attr == "__file__" and isinstance(expr.value, ast.Name):
            if expr.value.id in modulos:
                return {modulos[expr.value.id]}
            if expr.value.id in desde:
                return {f"{desde[expr.value.id]}.{expr.value.id}".lstrip(".")}
        if isinstance(expr, ast.Call) and getattr(expr.func, "attr", "") in ("mkdtemp", "TemporaryDirectory"):
            return {TEMPORAL}
        if isinstance(expr, ast.Call) and getattr(expr.func, "attr", "") == "dirname":
            return set()
        return set().union(*(literales(h) for h in ast.iter_child_nodes(expr)))

    def argumento(llamada, pos, clave=None):
        if pos is not None and len(llamada.args) > pos:
            return [llamada.args[pos]]
        return [kw.value for kw in llamada.keywords if kw.arg == clave]

    dinamica, siempre, programas = False, [], set()
    for n in nodos:
        if not isinstance(n, ast.Call):
            continue
        func = n.func
        if isinstance(func, ast.Name):
            nombre, dueno = alias.get(func.id, func.id), desde.get(func.id, "").split(".")[0] or None
        elif isinstance(func, ast.Attribute):
            # os.path.exists es una funcion de modulo; RAIZ.glob y Path(x).read_text, un metodo
            nombre, dueno = func.attr, func.value
            while isinstance(dueno, ast.Attribute):
                dueno = dueno.value
            dueno = dueno.id if isinstance(dueno, ast.Name) else None
            if dueno not in modulos and dueno not in desde:
                dueno = None
            dueno = modulos.get(dueno, dueno)
        else:
            continue
        modulo = dueno is not None
        objetivos = None
        proceso = nombre in PROCESO.get(dueno, ())
        if proceso:
            objetivos = argumento(n, 0, "command" if dueno == "os" else "args")
            if dueno == "asyncio" and nombre == "create_subprocess_exec":
                objetivos = [ast.List(elts=n.args)]
        elif nombre in CARGA:
            objetivos = argumento(n, *CARGA[nombre])
        elif nombre in LEE and not (nombre == "walk" and dueno == "ast"):
            if nombre in ("getsource", "getsourcelines", "getsourcefile", "getfile"):
                raiz_obj = n.args[0] if n.args else None
                while isinstance(raiz_obj, ast.Attribute):
                    raiz_obj = raiz_obj.value
                if isinstance(raiz_obj, ast.Name) and (raiz_obj.id in modulos or raiz_obj.id in desde):
                    dinamica = True  # lo cubre el cierre de imports
                    continue
            if isinstance(func, ast.Attribute) and not modulo:
                objetivos = [func.value] + (list(n.args[:1]) if nombre in ("glob", "rglob") else [])
            else:
                objetivos = argumento(n, LEE[nombre])
        if objetivos is None:
            continue
        dinamica = True
        if nombre in ("run_path", "run_module") or (proceso and dueno != "shutil"):
            ruta = programa(objetivos[0], nombre, asignado, propio) if objetivos else None
            if ruta in fuentes:
                programas.add(arbol / ruta)
            else:
                siempre.append(f"{propio}:{n.lineno}")
            continue
        valores = set().union(*(literales(o) for o in objetivos))
        barrido = nombre in ("walk", "glob", "rglob", "iglob", "listdir")
        if TEMPORAL not in valores and (barrido or not any(True for _ in fichas(valores))):
            siempre.append(f"{propio}:{n.lineno}")
    # Los docstrings y las cadenas sueltas son prosa: nadie los usa como valor.
    sueltas = {id(n.value) for n in nodos if isinstance(n, ast.Expr)}
    todos = {n.value for n in nodos
             if isinstance(n, ast.Constant) and isinstance(n.value, str) and id(n) not in sueltas}
    return dinamica, tuple(siempre), frozenset(fichas(todos)), programas


def pruebas(head, cambios, arbol, todos=(), censo=False):
    # El modo seco admite un head historico. No depende del checkout ni de ficheros sin versionar.
    datos = git("archive", "--format=tar", head, "--", "*.py")
    fuentes = set()  # Un programa puede estar fuera de los paquetes de imports.
    with tarfile.open(fileobj=io.BytesIO(datos)) as archivo:
        for miembro in archivo:
            ruta = Path(miembro.name)
            if miembro.isdir():
                continue
            if not miembro.isfile() or not re.fullmatch(r"(?:[\w-]+/)*[\w-]+\.py", miembro.name):
                if ruta.parts[0] not in RAICES:
                    continue
                raise ValueError(f"ruta no resuelta: {ruta!r}")
            fuentes.add(ruta)
            destino = arbol / ruta
            destino.parent.mkdir(parents=True, exist_ok=True)
            destino.write_bytes(archivo.extractfile(miembro).read())

    # Hay pruebas que añaden scripts/ a sys.path (p. ej. import anatomia_comun).
    # Un nombre corto puede referirse a más de un fichero. Incluimos todos los candidatos.
    cortos = {}
    for raiz in ("tests", "scripts", "tools"):
        for ruta in (arbol / raiz).glob("*.py"):
            cortos.setdefault(ruta.stem, set()).add(ruta)

    @cache
    def dependencias(f):
        deps = set()
        for nombre in _importados(arbol, f):
            partes = nombre.split(".")
            if partes[0] not in RAICES:
                deps.update(cortos.get(partes[0], ()))
                continue
            for i in range(1, len(partes) + 1):
                ruta = arbol.joinpath(*partes[:i])
                modulo = ruta.with_suffix(".py")
                if modulo.is_file():
                    deps.add(modulo)
                    break  # from app.db import funcion incluye tambien app.db.funcion
                if not ruta.is_dir():
                    raise ValueError(f"import no resuelto: {nombre}")
                inicio = ruta / "__init__.py"
                if inicio.is_file():
                    deps.add(inicio)
        return deps

    tocados = {arbol / ruta for ruta in cambios}
    for f in tocados:
        if not f.is_file():
            raise ValueError(f"falta {f.relative_to(arbol)} en head")
        dependencias(f)

    tests = arbol / "tests"
    lee = cache(lambda f: lectura(arbol, f, fuentes))
    elegidas, nombrados = [], set()
    cuenta = {"pruebas": 0, "dinamicas": 0, "sin_conftest": 0, "siempre": []}
    for prueba in sorted(tests.rglob("*.py")):
        if not (prueba.name.startswith("test_") or prueba.name.endswith("_test.py")):
            continue
        conftests = {d / "conftest.py" for d in prueba.parents if d == tests or tests in d.parents}
        pendientes = {prueba} | {f for f in conftests if f.is_file()}
        vistos, suyos = set(), set()
        while pendientes:
            f = pendientes.pop()
            vistos.add(f)
            pendientes.update(dependencias(f) - vistos)
            if tests in f.parents or f in suyos:
                suyos.add(f)
                # Un import ya visto puede reaparecer como programa: faltan sus lecturas.
                nuevos = lee(f)[3] - suyos
                pendientes.update(nuevos)
                suyos.update(nuevos)
        propios = suyos - conftests
        literales = set().union(*(lee(f)[2] for f in suyos))
        por_literal = {r for r in todos if any(nombra(t, r) for t in literales)}
        nombrados |= por_literal
        siempre = sorted(set().union(*(lee(f)[1] for f in suyos)))
        nombre = str(prueba.relative_to(arbol))
        cuenta["pruebas"] += 1
        cuenta["dinamicas"] += any(lee(f)[0] for f in suyos)
        cuenta["sin_conftest"] += any(lee(f)[0] for f in propios)
        if siempre:
            cuenta["siempre"].append(f"{nombre} por {' '.join(siempre)}")
        if vistos & tocados or por_literal or siempre:
            elegidas.append(nombre)
    for ruta in todos:
        if ruta.startswith("tests/") and not ruta.startswith("tests/js/") and not ruta.endswith(".py") \
                and ruta not in nombrados:
            raise ValueError(f"ninguna prueba nombra {ruta!r}")
    return cuenta if censo else sorted(elegidas)


def seleccionar(base, head):
    base, head = (
        git("rev-parse", "--verify", "--end-of-options", rev + "^{tree}").decode().strip()
        for rev in (base, head)
    )
    cambios = git("diff", "--no-renames", "--name-only", "-z", base, head, "--").decode().split("\0")[:-1]
    if not cambios:
        raise ValueError("diff vacio")
    python = []
    codigo = False
    for ruta in cambios:
        p = Path(ruta)
        if (
            p.name == "conftest.py"
            or p.name.startswith("requirements")
            or ruta.startswith("tools/ci/")
            or ruta == "scripts/cierre_imports.py"
        ):
            raise ValueError(f"cambio global: {ruta!r}")
        if p.parts[0] in ("tools", "scripts") and p.suffix == ".py":
            # Las pruebas y la CI los cargan por ruta y los ejecutan: no se estrechan.
            raise ValueError(f"guion de {p.parts[0]}/: {ruta!r}")
        if ruta == "README.md" or ruta.startswith(("docs/", "entregas/", "ARQUITECTURA/")):
            continue
        codigo = True
        if ruta.startswith(("static/", "tests/js/")):
            continue
        if p.parts[0] in RAICES and p.suffix == ".py":
            python.append(ruta)
        elif p.parts[0] != "tests":  # sql/, deploy/, harness/, .github/, config/, pyproject.toml y lo desconocido
            raise ValueError(f"fuera del alcance rapido: {ruta!r}")
        # Lo de tests/ que no es .py entra por las pruebas que lo nombran; si ninguna, completo.

    motivo = "cierre de imports y literales"
    if not codigo:
        motivo = "solo documentacion y literales"
    with tempfile.TemporaryDirectory() as tmp:
        return motivo, pruebas(head, python, Path(tmp), cambios), True, not codigo


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base")
    parser.add_argument("--head", required=True)
    parser.add_argument("--censo", action="store_true")
    args = parser.parse_args()
    if args.censo:
        with tempfile.TemporaryDirectory() as tmp:
            cuenta = pruebas(args.head, [], Path(tmp), censo=True)
        siempre = cuenta.pop("siempre")
        print(" ".join(f"{k}={v}" for k, v in cuenta.items()) + f" siempre={len(siempre)}")
        print("\n".join(siempre))
        return
    if not args.base:
        parser.error("falta --base")
    try:
        motivo, tests, js, docs = seleccionar(args.base, args.head)
        carril = "rapido"
    except (
        ValueError,
        OSError,
        SyntaxError,
        subprocess.CalledProcessError,
        tarfile.TarError,
    ) as exc:
        carril, motivo, tests, js, docs = "completo", str(exc), [], True, False
    print(f"carril={carril}")
    print("motivo=" + " ".join(motivo.splitlines()))
    print("tests=" + " ".join(tests))
    print("js=" + ("si" if js else "no"))
    print("docs=" + ("si" if docs else "no"))


if __name__ == "__main__":
    main()
