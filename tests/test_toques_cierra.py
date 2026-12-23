"""M2: la orden que rehace la tabla, pone su huella y la sella (scripts/toques_cierra.py), en un repositorio de mentira.

Los programas son los del arbol salvo dos cosas: la tabla no se cuenta desde la cinta (se copia de la «cinta» de prueba, porque
contarla son minutos y duckdb) y el reloj de `--sella` es fijo. La orden entera, con la cinta de verdad, se corre a mano."""
import hashlib
import json
import os
import shutil
import signal
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path

import pytest

RAIZ = Path(__file__).resolve().parents[1]
PESOS = hashlib.sha256((RAIZ / "config/volatilidad/har-1.json").read_bytes()).hexdigest()
PROPIOS = ("config/volatilidad/toques-3.json", "app/toques.py", "investigacion/2027-toques/sello.json", "investigacion/2027-toques/ficheros-cinta.tsv")
SIN_CONTAR = '''

def main(argv=None):
    p = argparse.ArgumentParser()
    p.add_argument("--comprueba", action="store_true")
    for x in ("--cinta", "--salida", "--ficheros"):
        p.add_argument(x, type=Path)
    a = p.parse_args(argv)
    if (a.cinta / "cambia").exists():
        return 2
    tabla, lista = ((a.cinta / x).read_text(encoding="utf-8") for x in ("tabla.json", "lista.tsv"))
    if a.comprueba:
        return 0 if T.RUTA.read_text(encoding="utf-8") == tabla else 1
    escribe_fichero(a.ficheros, lista)
    escribe_fichero(a.salida, tabla)
    return 0
'''


def _git(repo, *a):
    r = subprocess.run(["git", "-c", "user.name=x", "-c", "user.email=x@x", *a], cwd=repo, capture_output=True, text=True, check=True)
    return r.stdout


@pytest.fixture
def repo(tmp_path):
    """Un repositorio con lo que la orden toca, confirmado, y una «cinta» cuya tabla no es la de ahora."""
    r, cinta = tmp_path / "repo", tmp_path / "cinta"
    for x in ("app/__init__.py", "app/toques.py", "app/volatilidad.py", "scripts/toques_tabla.py", "scripts/toques_nota.py", "scripts/toques_cierra.py",
              "config/volatilidad/har-1.json", "config/volatilidad/toques-3.json", *PROPIOS[2:]):
        (r / x).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(RAIZ / x, r / x)
    tabla = r / "scripts/toques_tabla.py"
    crudo = tabla.read_text(encoding="utf-8")
    corte = crudo.index('\n\ndef main(')
    tabla.write_text(crudo[:corte] + SIN_CONTAR + '\n\nif __name__ == "__main__":\n    raise SystemExit(main())\n', encoding="utf-8")
    nota = r / "scripts/toques_nota.py"
    crudo = nota.read_text(encoding="utf-8")
    assert crudo.count("ahora = ahora or datetime.now(UTC)") == 1
    nota.write_text(crudo.replace("ahora = ahora or datetime.now(UTC)", "ahora = ahora or datetime(2026, 12, 30, tzinfo=UTC)"), encoding="utf-8")
    (r / ".gitignore").write_text("__pycache__/\n", encoding="utf-8")
    _git(r, "init", "-q")
    _git(r, "add", "-A")
    _git(r, "commit", "-q", "-m", "x")
    cinta.mkdir()
    lista = b"velas\t1\tabc\n"
    nueva = json.loads((RAIZ / PROPIOS[0]).read_bytes())
    nueva["fuente"]["ficheros"] = {"n": 1, "sha256": hashlib.sha256(lista).hexdigest()}
    (cinta / "tabla.json").write_text(json.dumps(nueva, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    (cinta / "lista.tsv").write_bytes(lista)
    return r


ANTES = datetime(2026, 12, 31, 23, 59, 59, 999999, tzinfo=UTC)


def _cierra(repo, antes_de="", pesos=PESOS, ahora=ANTES):
    """La orden en su proceso. `antes_de`: el nombre de la funcion, o el paso, en que el proceso muere de golpe."""
    mata = "" if not antes_de else (
        f"de = C.corre\nC.corre = lambda paso, *a, **k: os.kill(os.getpid(), 9) if paso.startswith({antes_de!r}) else de(paso, *a, **k)\n"
        if antes_de[0].isdigit() else f"C.{antes_de} = lambda *a: os.kill(os.getpid(), 9)\n")
    guion = (f"import os, sys\nfrom datetime import UTC, datetime\nsys.path.insert(0, 'scripts')\nimport toques_cierra as C\n{mata}"
             f"sys.exit(C.main(['--pesos', {pesos!r}, '--cinta', '../cinta'], ahora=datetime.fromisoformat({ahora.isoformat()!r})))\n")
    return subprocess.run([sys.executable, "-c", guion], cwd=repo, capture_output=True, text=True, env=os.environ | {"PYTHONDONTWRITEBYTECODE": "1"})


def _bytes(repo):
    return {x: (repo / x).read_bytes() for x in PROPIOS}


def test_de_una_vez_deja_la_tabla_su_huella_y_su_sello_y_dice_las_huellas(repo):
    antes = _bytes(repo)
    r = _cierra(repo)
    assert r.returncode == 0, r.stdout + r.stderr
    ahora = _bytes(repo)
    es = {k: hashlib.sha256(x).hexdigest() for k, x in ahora.items()}
    assert all(antes[k] != ahora[k] for k in PROPIOS) and ahora[PROPIOS[0]] == (repo.parent / "cinta/tabla.json").read_bytes()
    assert ahora["app/toques.py"].decode() == antes["app/toques.py"].decode().replace(hashlib.sha256(antes[PROPIOS[0]]).hexdigest(), es[PROPIOS[0]])
    sello = json.loads(ahora[PROPIOS[2]])
    assert sello["tabla"]["sha256"] == es[PROPIOS[0]] and sello["sigma"]["coeficientes_sha256"] == PESOS and sello["cinta_de_la_tabla"] == {"n": 1, "sha256": es[PROPIOS[3]]}
    assert "TODO CASA" in r.stdout and all(x in r.stdout for x in (*es.values(), PESOS, sello["regla_sha256"], *sello["codigo"].values(), "'retornos_min': 276, 'dias_min': 27"))
    assert sorted(x[3:] for x in _git(repo, "status", "--porcelain").splitlines()) == sorted(PROPIOS)
    assert _cierra(repo).returncode == 0 and _bytes(repo) == ahora         # y otra vez, lo mismo


@pytest.mark.parametrize("donde", ["pon_huella", "3.", "5."])
def test_parada_en_cualquier_punto_se_vuelve_a_correr_y_da_los_mismos_bytes(repo, tmp_path, donde):
    otro = tmp_path / "otro" / "repo"
    shutil.copytree(repo, otro)
    shutil.copytree(repo.parent / "cinta", otro.parent / "cinta")
    assert _cierra(otro).returncode == 0
    antes = _bytes(repo)
    r = _cierra(repo, antes_de=donde)
    assert r.returncode == -signal.SIGKILL and "TODO CASA" not in r.stdout and _bytes(repo) != antes
    (repo / (PROPIOS[0] + ".a-medias")).write_bytes(b"{")                 # y a medio escribir otro
    r = _cierra(repo)
    assert r.returncode == 0, r.stdout + r.stderr
    assert _bytes(repo) == _bytes(otro) and not list(repo.rglob("*.a-medias"))


def _toca(repo, ruta, que):
    x = repo / ruta
    x.write_text((x.read_text(encoding="utf-8") if x.exists() else "") + que, encoding="utf-8")


@pytest.mark.parametrize("caso,dice", [
    ("2027", "SE NIEGA: desde el 2027-01-01"), ("otros pesos", "no son los dichos"), ("pesos cambiados", "no son los dichos"), ("sin pesos", "no está, y --pesos"),
    ("pesos rotos", "no se puede usar la σ har-1"), ("programa tocado", "scripts/toques_nota.py"), ("fichero nuevo", "app/nuevo.py"),
    ("lector tocado", "app/toques.py (algo mas que su huella)"), ("cinta que cambia", "la cinta ha cambiado mientras se leía")])
def test_se_niega_y_no_toca_nada(repo, caso, dice):
    pesos, ahora = PESOS, ANTES
    if caso == "2027":
        ahora = datetime(2027, 1, 1, tzinfo=UTC)
    elif caso == "otros pesos":
        pesos = "0" * 64
    elif caso in ("pesos cambiados", "pesos rotos"):
        _toca(repo, "config/volatilidad/har-1.json", " " if caso == "pesos cambiados" else "}")
        if caso == "pesos rotos":                                         # dichos bien, y confirmados, pero no se pueden leer
            pesos = hashlib.sha256((repo / "config/volatilidad/har-1.json").read_bytes()).hexdigest()
            _git(repo, "commit", "-qam", "y")
    elif caso == "sin pesos":
        (repo / "config/volatilidad/har-1.json").unlink()
    elif caso == "cinta que cambia":
        (repo.parent / "cinta/cambia").touch()
    else:
        _toca(repo, {"programa tocado": "scripts/toques_nota.py", "fichero nuevo": "app/nuevo.py", "lector tocado": "app/toques.py"}[caso], "\n# x\n")
    antes = _bytes(repo)
    r = _cierra(repo, pesos=pesos, ahora=ahora)
    assert r.returncode == 2 and "SE NIEGA: " in r.stdout and dice in r.stdout, r.stdout + r.stderr
    assert _bytes(repo) == antes


def test_si_la_segunda_cuenta_no_da_lo_mismo_no_dice_que_casa(repo):
    """La cinta cambia despues de contar: el paso 5 lo ve."""
    nota = repo / "scripts/toques_nota.py"
    nota.write_text(nota.read_text(encoding="utf-8").replace("def comprueba_sello(", "import pathlib\nx = pathlib.Path('../cinta/tabla.json')\n"
                    "if '--comprueba-sello' in sys.argv:\n    x.write_text(x.read_text(encoding='utf-8') + ' ', encoding='utf-8')\n\n\ndef comprueba_sello(", 1), encoding="utf-8")
    _git(repo, "commit", "-qam", "y")
    r = _cierra(repo)
    assert r.returncode == 1 and "NO HA ACABADO: 5. rehecha otra vez" in r.stdout and "TODO CASA" not in r.stdout
