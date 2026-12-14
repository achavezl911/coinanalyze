"""python3 -I tools/ci/selecciona.py --base <sha> --head <sha>

El plan de lineas clave=valor sirve tanto para inspeccion como para GITHUB_OUTPUT.
Solo se estrecha la corrida si se reconoce TODO el diff y se resuelven los imports.
"""

import argparse
import io
import re
import subprocess
import sys
import tarfile
import tempfile
from functools import cache
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
from cierre_imports import _importados  # noqa: E402

RAICES = ("app", "scripts", "tools", "tests")


def git(*args):
    return subprocess.check_output(["git", *args])


def pruebas(head, cambios, arbol):
    # El modo seco admite un head historico. No depende del checkout ni de ficheros sin versionar.
    datos = git("archive", "--format=tar", head, "--", "*.py")
    with tarfile.open(fileobj=io.BytesIO(datos)) as archivo:
        for miembro in archivo:
            ruta = Path(miembro.name)
            if ruta.parts[0] not in RAICES or miembro.isdir():
                continue
            if not miembro.isfile() or not re.fullmatch(r"(?:[\w-]+/)+[\w-]+\.py", miembro.name):
                raise ValueError(f"ruta no resuelta: {ruta!r}")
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

    elegidas = []
    for prueba in (arbol / "tests").rglob("*.py"):
        if not (prueba.name.startswith("test_") or prueba.name.endswith("_test.py")):
            continue
        vistos = set()
        pendientes = {prueba}
        while pendientes:
            f = pendientes.pop()
            vistos.add(f)
            pendientes.update(dependencias(f) - vistos)
        if vistos & tocados:
            elegidas.append(str(prueba.relative_to(arbol)))
    return sorted(elegidas)


def seleccionar(base, head):
    base, head = (
        git("rev-parse", "--verify", "--end-of-options", rev + "^{tree}").decode().strip()
        for rev in (base, head)
    )
    cambios = git("diff", "--no-renames", "--name-only", "-z", base, head, "--").decode().split("\0")[:-1]
    if not cambios:
        raise ValueError("diff vacio")
    python = []
    js = False
    for ruta in cambios:
        p = Path(ruta)
        if (
            p.name == "conftest.py"
            or p.name.startswith("requirements")
            or ruta.startswith("tools/ci/")
            or ruta == "scripts/cierre_imports.py"
        ):
            raise ValueError(f"cambio global: {ruta!r}")
        if ruta == "README.md" or ruta.startswith(("docs/", "entregas/", "ARQUITECTURA/")):
            continue
        if ruta.startswith(("static/", "tests/js/")):
            js = True
        elif p.parts[0] in RAICES and p.suffix == ".py":
            python.append(ruta)
        else:  # sql/, deploy/, harness/, .github/, config/, pyproject.toml y lo desconocido
            raise ValueError(f"fuera del alcance rapido: {ruta!r}")

    if not python:
        return ("solo documentacion" if not js else "cambio de interfaz"), [], js, not js
    with tempfile.TemporaryDirectory() as tmp:
        return "cierre de imports", pruebas(head, python, Path(tmp)), js, False


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base", required=True)
    parser.add_argument("--head", required=True)
    args = parser.parse_args()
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
