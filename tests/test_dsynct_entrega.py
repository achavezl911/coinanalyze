"""DSYNC-T: el release lo entrega 143 (y desde DSYNC-U lo comprueba 140: test_dsyncu_arbol.py), y la salida de un corte no pregunta a GitHub (N4); rc 17 y 12 con el activo vaciado (N3); que release
se ofrece (N5); el que no tiene lista (N1); la que sigue corriendo del release de antes (N2); y la instalada que se estropea a mitad.

Sobre el banco de test_dsyncr_unidades: C es el activo y B el anterior. Aqui GitHub no da ficheros sueltos: quien los pida, falla.
"""

from __future__ import annotations

import hashlib
import io
import json
import os
import re
import resource
import shutil
import subprocess
import tarfile
from pathlib import Path

import pytest
from test_deploy_reinicio import PARTOF, SERVICIOS
from test_deploy_transicion import (
    EX,
    HUMO,
    LI,
    MANIF,
    NT,
    OF,
    A,
    B,
    C,
    E,
    _con_b,
    _despliega,
    _estado,
    _instaladas,
    _orden,
    _parada,
    _pon_fuente,
    _sin_lista,
)
from test_deploy_wrapper import ROOT, _current, _entrega, _log, _restos, _resultado, _x
from test_dsyncr_unidades import FUENTE, LISTA, MARCA, _corren, _dana, _ejecuta, _foto, _para
from test_dsyncr_unidades import _banco as _banco_r

GUION = ROOT / "deploy/140/deploy-coinalyze"
PAQUETE = "releases/.{}.origen.tgz"
TODAS = {*SERVICIOS, *PARTOF}
LIBRO = "coinalyze-libro"
TRANS = "transicion-en-curso.txt"


def _banco(raiz: Path, lista: str = "con") -> dict:
    b = _banco_r(raiz, lista)
    curl = b["sb"] / "bin/curl"
    _x(curl, '#!/bin/bash\ncase "${!#}" in */contents/*) echo "curl: (22) 404" >&2; exit 22 ;; esac\nexec "$SB/bin/doble-curl" "$@"\n')
    return b


def _linea(r: subprocess.CompletedProcess, que: str) -> str:
    return re.search(rf"{que}: (.*)$", r.stderr, flags=re.M).group(1)


# --- decision 1: la entrega ------------------------------------------------------------------------------------------------------------
def _tar(ruta: Path, commit: str | None, extra=(), *, cabeza: str = "x", formato: str = "w", cola: bytes = b"") -> tuple[str, str]:
    cab = {"pax_headers": {"comment": commit}} if commit else {}
    with tarfile.open(ruta, formato, format=tarfile.PAX_FORMAT, **cab) as t:
        for nombre in ("pyproject.toml", "app/api.py"):
            ti = tarfile.TarInfo(f"{cabeza}/{nombre}" if cabeza else nombre)
            ti.size = 2000
            t.addfile(ti, io.BytesIO(b"x" * 2000))
        for nombre, tipo, enlace in extra:
            ti = tarfile.TarInfo(nombre)
            ti.type, ti.linkname = tipo, enlace
            t.addfile(ti)
    ruta.write_bytes(ruta.read_bytes() + cola)
    return str(ruta), hashlib.sha256(ruta.read_bytes()).hexdigest()


def _cortado(ruta: Path, deja) -> tuple[str, str]:
    """Cortado ya en 143, antes de sumarlo: la suma es la suya."""
    _tar(ruta, B)
    dato = ruta.read_bytes()
    fin = len(dato.rstrip(b"\0"))
    fin += -fin % 512  # donde acaba el ultimo fichero: detras van los dos bloques de ceros
    ruta.write_bytes(dato[:deja(fin)])
    return str(ruta), hashlib.sha256(ruta.read_bytes()).hexdigest()


def _especial(ruta: Path, que: str) -> tuple[str, str]:
    otro, suma = _tar(ruta.with_suffix(".otro"), B)
    if que == "enlace":
        ruta.symlink_to(otro)
    elif que == "fifo":
        os.mkfifo(ruta)
    elif que == "carpeta":
        ruta.mkdir()
    return str(ruta), suma


MALAS = {
    "cortada-a-la-mitad": (lambda f: _cortado(f, lambda n: n // 2), "cortada"),
    "cortada-en-el-ultimo-fichero": (lambda f: _cortado(f, lambda n: n - 1), "cortada"),
    "sin-los-ceros-del-final": (lambda f: _cortado(f, lambda n: n), "cortada"),
    "un-byte-de-menos-en-los-ceros": (lambda f: _cortado(f, lambda n: n + 1023), "cortada"),
    "de-otro-commit": (lambda f: _tar(f, E), f"es del commit {E}"),
    "sin-commit": (lambda f: _tar(f, None), "no dice de que commit es"),
    "comprimida": (lambda f: _tar(f, B, formato="w:gz"), "no dice de que commit es"),
    "otra-suma": (lambda f: (_tar(f, B)[0], "0" * 64), "su sha256 no es el que la acompana"),
    "una-suma-que-no-lo-es": (lambda f: (_tar(f, B)[0], "abc"), "no es un sha256"),
    "sale-de-la-carpeta": (lambda f: _tar(f, B, [("x/../../fuera", tarfile.REGTYPE, "")]), "se sale de su carpeta"),
    "ruta-absoluta": (lambda f: _tar(f, B, [("/fuera", tarfile.REGTYPE, "")]), "se sale de su carpeta"),
    "enlace": (lambda f: _tar(f, B, [("x/app/e", tarfile.SYMTYPE, "/etc/passwd")]), "no es un fichero ni una carpeta"),
    "enlace-duro": (lambda f: _tar(f, B, [("x/app/e", tarfile.LNKTYPE, "x/app/api.py")]), "no es un fichero ni una carpeta"),
    "tuberia": (lambda f: _tar(f, B, [("x/app/e", tarfile.FIFOTYPE, "")]), "no es un fichero ni una carpeta"),
    "sin-carpeta": (lambda f: _tar(f, B, cabeza=""), "bajo una carpeta"),
    "dos-carpetas": (lambda f: _tar(f, B, [("y/a", tarfile.REGTYPE, "")]), "bajo una carpeta"),
    "no-esta": (lambda f: (str(f), "0" * 64), "no se pudo copiar"),
    "el-fichero-es-un-enlace": (lambda f: _especial(f, "enlace"), "no se pudo copiar"),
    "el-fichero-es-una-tuberia": (lambda f: _especial(f, "fifo"), "no es un fichero"),
    "el-fichero-es-una-carpeta": (lambda f: _especial(f, "carpeta"), "no es un fichero"),
}


@pytest.mark.parametrize("mala", MALAS)
def test_una_entrega_que_no_vale_no_toca_nada(tmp_path, mala):
    hace, dice = MALAS[mala]
    b = _banco(tmp_path)
    (b["sb"] / "incoming").mkdir()
    ruta, suma = hace(b["sb"] / "incoming/e.tar")
    antes, curl, llamadas = _foto(b), _log(b, "curl.argv"), _log(b, "systemctl.log")
    r = _orden(b, "deploy", ruta, suma, B, GH_MAIN=B)
    assert r.returncode == 3 and dice in r.stderr and "nada se ha tocado" in r.stderr, r.stderr[-1500:]
    assert _foto(b) == antes and _restos(b) == []
    assert (_log(b, "curl.argv"), _log(b, "systemctl.log")) == (curl, llamadas)
    if mala == "otra-suma":  # root lee lo que le digan: la suma de verdad de ese fichero no se cuenta
        assert hashlib.sha256(Path(ruta).read_bytes()).hexdigest() not in r.stderr


def _git(d: Path, *args: str) -> str:
    env = {**os.environ, "GIT_CONFIG_GLOBAL": "/dev/null", "GIT_CONFIG_NOSYSTEM": "1"}
    return subprocess.run(["git", "-C", str(d), "-c", "user.name=x", "-c", "user.email=x@x", *args], env=env, text=True,
                          capture_output=True, check=True).stdout.strip()


def _repo(d: Path, fuente: Path) -> str:
    """Un repositorio con esa fuente en main y su origin; el commit."""
    shutil.copytree(fuente, d)
    _git(d, "init", "-q", "-b", "main")
    _git(d, "add", "-A")
    _git(d, "commit", "-q", "-m", "x")
    _git(d, "clone", "-q", "--bare", str(d), str(d) + ".git")
    _git(d, "remote", "add", "origin", str(d) + ".git")
    return _git(d, "rev-parse", "HEAD")


def _paso(nombre: str) -> str:
    """El guion de ese paso del workflow."""
    texto = (ROOT / ".github/workflows/deploy-production.yml").read_text(encoding="utf-8")
    trozo = texto.split(f"- name: {nombre}\n", 1)[1].split("run: |\n", 1)[1]
    lineas = []
    for li in trozo.splitlines():
        if li.strip() and not li.startswith(" " * 10):
            break
        lineas.append(li[10:])
    return "\n".join(lineas)


def _construye(repo: Path, tmp: Path) -> tuple[subprocess.CompletedProcess, dict[str, str]]:
    salida = tmp / "salida"
    salida.write_text("", encoding="utf-8")
    r = subprocess.run(["bash", "-c", _paso("Build artifact").replace('"/tmp/', f'"{tmp}/')], cwd=repo, text=True, capture_output=True,
                       env={**os.environ, "GITHUB_OUTPUT": str(salida), "GITHUB_WORKSPACE": str(repo)}, check=False)
    return r, dict(li.split("=", 1) for li in salida.read_text(encoding="utf-8").splitlines())


def test_lo_que_construye_el_workflow_lo_acepta_el_desplegador_y_es_el_mismo_release(tmp_path):
    b = _con_b(tmp_path / "sb", HUMO)
    assert _despliega(b, C).returncode == 0  # deja en «fuente» un arbol que se puede desplegar
    sha = _repo(tmp_path / "repo", b["sb"] / "fuente")
    r, sale = _construye(tmp_path / "repo", tmp_path)
    assert r.returncode == 0 and sale["sha"] == sha, r.stderr
    art = tmp_path / sale["art"]
    r = _orden(b, "deploy", str(art), sale["sum"], sha, GH_MAIN=sha)
    assert r.returncode == 0 and _current(b) == sha == _estado(b)["commit"], r.stderr[-2000:]
    rel = b["app"] / "releases" / sha
    dentro = {str(p.relative_to(rel)): p.read_bytes() for p in rel.rglob("*") if p.is_file() and ".venv" not in p.parts}
    assert dentro == {n: (b["sb"] / "fuente" / n).read_bytes() for n in _git(tmp_path / "repo", "ls-files").splitlines()}
    lanza = _paso("Deploy via trust-boundary wrapper")
    assert "deploy /home/${PROD_USER}/incoming/${{ steps.build.outputs.art }} ${{ steps.build.outputs.sum }} ${{ steps.build.outputs.sha }}" in lanza


def test_el_workflow_no_entrega_lo_que_ya_no_es_main(tmp_path):
    (tmp_path / "f").mkdir()
    (tmp_path / "f/a").write_text("1\n", encoding="utf-8")
    viejo = _repo(tmp_path / "repo", tmp_path / "f")
    (tmp_path / "repo/a").write_text("2\n", encoding="utf-8")
    _git(tmp_path / "repo", "commit", "-qam", "y")
    _git(tmp_path / "repo", "push", "-q", "origin", "main")
    _git(tmp_path / "repo", "checkout", "-q", viejo)  # repetir una corrida vieja: el commit de entonces
    r, sale = _construye(tmp_path / "repo", tmp_path)
    assert r.returncode == 1 and "ya no es main" in r.stdout and not sale and not list(tmp_path.glob("*.tar"))


@pytest.mark.parametrize("entrega", [False, True])
@pytest.mark.parametrize("dice", ["401", "403", "404", "429", "500", "", "otro-main"])
def test_lo_que_contesta_github_con_y_sin_entrega(tmp_path, dice, entrega):
    b = _banco(tmp_path)
    antes = _foto(b)
    env = {"GH_MAIN": E} if dice == "otro-main" else {"GH_HTTP": dice} if dice else {"GH_FALLA": "1"}
    r = _despliega(b, B, entrega=entrega, **env)
    if dice[:1] == "4" and dice != "429":
        assert f"repositorio privado o commit inexistente (GitHub contesta {dice}): 140 no puede comprobar que {B} es main" in r.stderr
        assert "github-lectura, y ese fichero no esta; nada se ha tocado" in r.stderr
        assert "143" not in r.stderr.replace(str(tmp_path), "")  # la carpeta de la prueba puede ser pytest-143
    else:
        assert f"is not origin/main on GitHub (main={E if dice == 'otro-main' else 'unreachable'})" in r.stderr
        assert "privado" not in r.stderr
    assert r.returncode == 16 and _foto(b) == antes | {k: v for k, v in _foto(b).items() if k.startswith("incoming/")} and _restos(b) == []


def test_el_paquete_que_github_ya_no_sirve_tambien_lo_dice(tmp_path):
    b = _banco(tmp_path)
    r = _despliega(b, B, TARBALL_HTTP="404")
    assert r.returncode == 3 and "commit inexistente (GitHub contesta 404)" in r.stderr and "nada se ha tocado" in r.stderr and _restos(b) == []


def _en_143(b: dict, tmp: Path, sha_de: str) -> tuple[str, dict]:
    """Una 143 de mentira: su repositorio, su env, y scp y ssh que llegan al banco. La orden se corre letra por letra, con las rutas alli."""
    casa, bin_ = tmp / "143", tmp / "143/bin"
    (casa / "harness").mkdir(parents=True)
    bin_.mkdir()
    (casa / "harness/env").write_text("PROD_HOST=prod\nPROD_KNOWN_HOSTS=/dev/null\n", encoding="utf-8")
    _pon_fuente(b, sha_de)
    sha = _repo(casa / "repo", b["sb"] / "fuente")
    (b["sb"] / "incoming").mkdir(exist_ok=True)
    _x(bin_ / "scp", '#!/bin/bash\n[ "${!#}" = coinalyze-deploy@prod:incoming/ ] || exit 9\nexec cp "${@: -2:1}" "$SB/incoming/"\n')
    _x(bin_ / "ssh", f"""#!/bin/bash
o="${{!#}}"; o="${{o/sudo -n \\/usr\\/local\\/sbin\\/deploy-coinalyze/bash {b['wrapper']}}}"
o="${{o/\\/home\\/coinalyze-deploy/$SB}}"
exec bash -c "$o"
""")
    return sha, {**b["env"], "PATH": f"{bin_}:{b['env']['PATH']}", "HOME": str(casa)}


def test_la_orden_que_da_para_143_rehace_la_unidad_sin_github(tmp_path):
    """Letra por letra: el git archive de verdad de un commit de verdad, con el arbol que 140 guardo al aceptarlo."""
    b = _banco(tmp_path)
    sha, env = _en_143(b, tmp_path, B)
    r = _orden(b, "deploy", sha, GH_MAIN=sha)
    assert r.returncode == 0 and _current(b) == sha, r.stderr[-1500:]
    suya = f"deploy/140/u{list(MANIF[B]).index(EX)}"
    (b["app"] / PAQUETE.format(sha)).unlink()
    for s in (sha, B, C):
        (b["app"] / "releases" / s / suya).write_text("", encoding="utf-8")
    (b["sb"] / "units" / EX).write_text("", encoding="utf-8")
    r = _despliega(b, E)  # E no trae esa unidad
    assert r.returncode == 18 and "no guardo el arbol" not in r.stderr, r.stderr[-1500:]
    orden = _linea(r, "y repetir la orden").replace("/srv/coinanalyze", str(tmp_path / "143")).replace('"/tmp/', f'"{tmp_path}/')
    r = subprocess.run(["bash", "-c", orden], env={**env, "GH_FALLA": "1"}, text=True, capture_output=True, check=False)
    assert r.returncode == 17 and "rehecho con la entrega" in r.stderr, r.stderr[-2000:]
    assert (b["app"] / "releases" / sha / suya).read_text(encoding="utf-8") == MANIF[B][EX]
    assert _despliega(b, E).returncode == 0


def test_la_del_release_al_que_se_vuelve_se_entrega_y_ya_queda_puesto(tmp_path):
    """La danada es del anterior y aqui no queda otra: la orden dice que con DEPLOY_OK ya esta, porque otro rollback volveria a sacarlo."""
    b = _banco(tmp_path)
    assert _orden(b, "rollback").returncode == 0 and _current(b) == B
    (b["app"] / PAQUETE.format(C)).unlink(missing_ok=True)
    _dana(b, OF, "vacia", "activo")
    r = _orden(b, "rollback")
    assert r.returncode == 12 and "si acaba en DEPLOY_OK ya esta puesto, y si no," in r.stderr, r.stderr[-1500:]
    assert _linea(r, "y repetir la orden").startswith(f"S={C}; ")
    _pon_fuente(b, C)
    r = _orden(b, "deploy", *_entrega(b, C), C, GH_MAIN=C)
    assert r.returncode == 0 and f"DEPLOY_OK {C}" in r.stdout and _current(b) == C, r.stderr[-1500:]
    assert _instaladas(b)[OF] == MANIF[C][OF]


LLENO = {"al-copiar": None, "al-comprimir": "gzip", "al-abrir": "tar"}


@pytest.mark.parametrize("cuando", LLENO)
def test_el_disco_lleno_al_recibir_no_deja_nada(tmp_path, cuando):
    b = _banco(tmp_path)
    _pon_fuente(b, E)
    (b["sb"] / "fuente/static/grande").write_bytes(os.urandom(300_000))
    ruta, suma = _entrega(b, E)
    if LLENO[cuando]:
        _x(b["sb"] / "bin" / LLENO[cuando], f'#!/bin/bash\necho "{LLENO[cuando]}: No space left on device" >&2; exit 2\n')
    antes = _foto(b)

    def tope():
        if cuando == "al-copiar":  # el disco, de 200 kB: la escritura falla a mitad, como sin sitio
            resource.setrlimit(resource.RLIMIT_FSIZE, (200_000, 200_000))

    r = subprocess.run(["bash", str(b["wrapper"]), "deploy", ruta, suma, E], env={**b["env"], "GH_MAIN": E}, text=True,
                       capture_output=True, preexec_fn=tope, check=False)
    assert r.returncode == 3 and "nada se ha tocado" in r.stderr and _restos(b) == [], r.stderr[-1500:]
    assert ("no se pudo copiar" if cuando == "al-copiar" else "no se pudo abrir en") in r.stderr and _foto(b) == antes
    if LLENO[cuando]:
        (b["sb"] / "bin" / LLENO[cuando]).unlink()
    r = _orden(b, "deploy", ruta, suma, E, GH_MAIN=E)  # con sitio, la misma orden basta
    assert r.returncode == 0 and _current(b) == E, r.stderr[-1500:]


def test_repetida_y_fuera_de_orden(tmp_path):
    """La misma entrega dos veces: 17, sin reconstruir. Con una orden a medias, una mala no la cierra y lo dice; una buena, si."""
    b = _banco(tmp_path)
    assert _despliega(b, E, inyecta="despues casa mv -Tf *").returncode == -9
    r = _orden(b, "deploy", "/no/esta", "0" * 64, B, GH_MAIN=B)
    assert r.returncode == 3 and "hay una orden sin acabar, y rollback la cierra sin entrega" in r.stderr and (b["sb"] / TRANS).exists()
    r = _despliega(b, B, entrega=True)
    assert r.returncode == 0 and _current(b) == B and not (b["sb"] / TRANS).exists() and _estado(b)["previous_commit"] == C, r.stderr[-1500:]
    antes = _instaladas(b)
    r = _despliega(b, B, entrega=True)
    assert r.returncode == 17 and _instaladas(b) == antes and _restos(b) == []


# --- decision 2: la salida sin GitHub --------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("lista", ["con", "sin"])
@pytest.mark.parametrize("de", ["otro-release", "su-paquete", "143"])
def test_la_unidad_sale_de_lo_que_hay_en_140_y_si_no_de_143(tmp_path, de, lista):
    """El timer solo lo trae C, y esta vacio en C y en systemd: E no lo nombra y no se puede seguir."""
    b = _banco(tmp_path)
    if de == "otro-release":
        (b["app"] / "releases" / A / FUENTE[NT]).parent.mkdir(parents=True, exist_ok=True)
        (b["app"] / "releases" / A / FUENTE[NT]).write_text(MANIF[C][NT], encoding="utf-8")
    if de != "su-paquete":
        (b["app"] / PAQUETE.format(C)).unlink(missing_ok=True)
    _dana(b, NT, "vacia", "ambas")
    if lista == "sin":
        (b["app"] / LISTA.format(C)).unlink()
        if de == "otro-release":
            de = "143"  # sin lista ni paquete no se sabe cual era: el de otro release no se ofrece
    r = _despliega(b, E)
    assert r.returncode == 18 and "api.github.com" not in r.stderr, r.stderr[-1500:]
    if de == "143":
        sale = _linea(r, "y repetir la orden")
        assert "aqui no queda una copia entera" in r.stderr and sale.startswith(f"S={C}; ")
        _pon_fuente(b, C)
        r = _orden(b, "deploy", *_entrega(b, C), C, GH_HTTP="404")
        assert r.returncode == 17 and f"units: {FUENTE[NT]}, en el release {C}, rehecho con la entrega" in r.stderr, r.stderr[-1500:]
    else:
        sale = _linea(r, "esto y repetir la orden")
        assert ("origen.tgz" in sale) == (de == "su-paquete") and sale.startswith("mkdir" if de == "su-paquete" else "install")
        _ejecuta(b, sale)
    assert (b["app"] / "releases" / C / FUENTE[NT]).read_text(encoding="utf-8") == MANIF[C][NT]
    r = _despliega(b, E)
    assert r.returncode == 0 and _instaladas(b)[NT] == MANIF[C][NT] and not _parada(b, NT), r.stderr[-1500:]


@pytest.mark.parametrize("como", ["un-byte", "otra", "vacio", "otro-paquete"])
def test_una_copia_que_no_esta_entera_no_se_ofrece(tmp_path, como):
    """La de otro release con un byte cambiado, y el paquete cortado, o entero y con otra dentro: ninguna vale."""
    b = _banco(tmp_path)
    f = b["app"] / "releases" / A / FUENTE[NT]
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text({"un-byte": MANIF[C][NT][:-1], "otra": MANIF[C][NT].replace("C", "K"), "vacio": ""}.get(como, ""), encoding="utf-8")
    p = b["app"] / PAQUETE.format(C)
    if como == "otro-paquete":
        with tarfile.open(p, "w:gz") as x:
            m = tarfile.TarInfo(f"x/{FUENTE[NT]}")
            m.size = len(MANIF[C][NT]) - 1
            x.addfile(m, io.BytesIO(MANIF[C][NT][:-1].encode()))
    else:
        p.write_bytes(p.read_bytes()[:-1000] if como != "vacio" else b"")
    _dana(b, NT, "vacia", "ambas")
    r = _despliega(b, E)
    assert r.returncode == 18 and "aqui no queda una copia entera" in r.stderr, r.stderr[-1500:]


def test_rehacer_el_fichero_del_release_activo_tampoco_pregunta_a_github(tmp_path):
    b = _banco(tmp_path)
    (b["sb"] / TRANS).write_text("", encoding="utf-8")
    _dana(b, LI, "vacia", "activo")
    r = _orden(b, "rollback")
    assert r.returncode == 11 and "api.github.com" not in r.stderr, r.stderr[-1500:]
    _ejecuta(b, _linea(r, "para salir, como root"))
    assert _current(b) == C and "sha256" not in _resultado(b)["motivo"] and _corren(b) == TODAS


# --- decision 3: rc 17 y rc 12 con el activo vaciado -------------------------------------------------------------------------------------
def _json(b: dict, **cambia: str) -> None:
    (b["sb"] / "deployment.json").write_text(json.dumps({**_estado(b), **cambia}, indent=2) + "\n", encoding="utf-8")


NIEGAN = {  # rc, lo que pasa antes, la orden, lo que se decia, y si el anterior vale para volver
    "ya-activo": (17, lambda b: None, lambda b: _orden(b, "deploy", C, GH_MAIN=C), "is already the active release", True),
    "sin-anterior": (12, lambda b: _json(b, previous_commit="none"), lambda b: _orden(b, "rollback"), "no previous_commit recorded", False),
    "sin-deployment": (12, lambda b: (b["sb"] / "deployment.json").unlink(), lambda b: _orden(b, "rollback"), "no deployment state", False),
    "anterior-es-el-activo": (12, lambda b: _json(b, previous_commit=C), lambda b: _orden(b, "rollback"), "ya es el activo", False),
    "anterior-danado": (12, lambda b: (_despliega(b, B), _orden(b, "rollback"), (b["app"] / "releases" / B / "app/api.py").write_text("")),
                        lambda b: _orden(b, "rollback"), f"el release {B} no esta entero", False),
}


@pytest.mark.parametrize("danado", [False, True])
@pytest.mark.parametrize("caso", NIEGAN)
def test_con_el_activo_vaciado_se_dice_que_esta_parado_y_por_donde_se_sale(tmp_path, caso, danado):
    rc, antes, orden, dice, vuelve = NIEGAN[caso]
    b = _banco(tmp_path)
    antes(b)
    assert _current(b) == C
    if danado:
        (b["app"] / "releases" / C / "app/api.py").write_text("", encoding="utf-8")
        for u in ("coinalyze-api", LIBRO):
            _para(b, u, 1)
    era = _resultado(b)
    r = orden(b)
    assert r.returncode == rc and dice in r.stderr, r.stderr[-2000:]
    if not danado:
        assert _resultado(b) == era and "para salir" not in r.stderr.replace("para salir, como root, esto y repetir", "") and "PARADAS" not in r.stderr
        return
    ultima = r.stderr.splitlines()[-1]
    assert f"el release activo {C} no esta entero" in ultima and "quedan PARADAS; arrancarlas: systemctl start coinalyze-{api,libro}" in ultima
    assert _resultado(b)["resultado"] == "critico" and "PARADAS" in _resultado(b)["motivo"] and "o un deploy de otro commit" in r.stderr
    # Las dos salidas que dice, probadas: la vuelta, y dar este por bueno y desplegar otro.
    copia = tmp_path / "copia"
    shutil.copytree(b["sb"], copia, symlinks=True)
    lineas = [x.split(" ", 1)[1] for x in r.stderr.splitlines() if " ln -sfn " in x]
    assert bool(lineas) != vuelve
    _ejecuta(b, lineas[0] if lineas else _linea(r, "para salir, como root"))
    assert _current(b) != C and _corren(b) == TODAS and _resultado(b)["resultado"] == "ok"
    shutil.rmtree(b["sb"])
    shutil.copytree(copia, b["sb"], symlinks=True)
    _ejecuta(b, _linea(r, "dar este por bueno como esta"))
    r = _despliega(b, E, completo=True)
    assert r.returncode == 0 and _current(b) == E and _corren(b) == TODAS, r.stderr[-2000:]


# --- decision 4: que release se ofrece ---------------------------------------------------------------------------------------------------
def _sin_saber(b: dict) -> None:
    """Activo C, y ni la transicion, ni deployment.json, ni el desenlace dicen nada: la segunda orden la elige el desplegador."""
    for n in (TRANS, "deployment.json", "ultimo-despliegue.json"):
        (b["sb"] / n).write_text("", encoding="utf-8")


def _pon(b: dict, sha: str, cuando: str, **quita: bool) -> None:
    """Un release entero, con su lista y su linea en el log."""
    rel = b["app"] / "releases" / sha
    if not rel.exists():
        shutil.copytree(b["app"] / "releases" / B, rel, symlinks=True)
    if quita.get("manifiesto"):
        (rel / "deploy/140/unidades.txt").unlink()
    medidas = sorted(f"{p.stat().st_size} {p.relative_to(rel)}\n" for p in rel.rglob("*") if p.is_file())
    (b["app"] / LISTA.format(sha)).write_text("".join(medidas), encoding="utf-8")
    log = b["sb"] / "log/deploy.log"
    texto = re.sub(rf"^.* DEPLOY OK {sha} .*\n", "", log.read_text(encoding="utf-8"), flags=re.M)
    log.write_text(texto + (f"{cuando} DEPLOY OK {sha} (previous x)\n" if cuando else ""), encoding="utf-8")


UNO, DOS, TRES = "1" * 40, "2" * 40, "3" * 40


@pytest.mark.parametrize("que", ["fecha", "nuevo-danado", "sin-manifiesto", "sin-comprobar", "sin-desplegar"])
def test_la_segunda_orden_es_el_mas_nuevo_que_esta_entero(tmp_path, que):
    """Por nombre va antes UNO; por la fecha en que se desplego, TRES. A y B, mas viejos que todos."""
    b = _banco(tmp_path)
    _pon(b, B, "2026-01-02T00:00:00Z")
    _pon(b, UNO, "2026-02-01T00:00:00Z")
    _pon(b, DOS, "2026-02-02T00:00:00Z", manifiesto=que == "sin-manifiesto")
    _pon(b, TRES, "2026-02-03T00:00:00Z" if que != "sin-desplegar" else "")
    os.utime(b["app"] / "releases" / UNO, (4e9, 4e9))  # la fecha de la carpeta no manda si consta la del despliegue
    if que in ("nuevo-danado", "sin-manifiesto"):
        (b["app"] / "releases" / TRES / "app/api.py").write_text("", encoding="utf-8")
    if que == "sin-comprobar":
        (b["app"] / MARCA.format(TRES)).touch()
    _sin_saber(b)
    r = _orden(b, "rollback")
    lineas = [x.split(" ", 1)[1] for x in r.stderr.splitlines() if " ln -sfn " in x]
    assert r.returncode == 11 and len(lineas) == 2 and f"releases/{C} " in lineas[0], r.stderr[-2500:]
    assert f"releases/{TRES if que == 'fecha' else DOS} " in lineas[1], lineas[1]
    assert (f"el release {TRES} no se ofrece: no esta entero" in r.stderr) == (que in ("nuevo-danado", "sin-manifiesto"))
    assert (f"el release {DOS} es de antes de deploy/140/unidades.txt: no trae unidades" in r.stderr) == (que == "sin-manifiesto")


def test_si_no_queda_otro_se_ofrece_diciendo_lo_que_le_falta(tmp_path):
    b = _banco(tmp_path)
    shutil.rmtree(b["app"] / "releases" / B)
    _sin_lista(b, A)
    (b["app"] / "releases" / C / "app/api.py").write_text("", encoding="utf-8")
    r = _orden(b, "deploy", C, GH_MAIN=C)
    m = re.search(rf"para salir a {A}, el mas nuevo que esta entero \((.*)\), como root:$", r.stderr, flags=re.M)
    assert r.returncode == 17 and m, r.stderr[-2000:]
    for falta in ("es de antes de deploy/140/unidades.txt", "esta sin comprobar", "no consta en el log que pasara su smoke"):
        assert falta in m.group(1)


# --- decision 5: el que no tiene lista, y la que corre del de antes --------------------------------------------------------------------------
DANOS = {"vacio": lambda d: b"", "un-byte-menos": lambda d: d[:-1], "otro-byte": lambda d: d[:-2] + b"~\n", "falta": lambda d: None,
         "igual": lambda d: d, "un-byte-mas": lambda d: d + b"\n"}


@pytest.mark.parametrize("paquete", [True, False])
@pytest.mark.parametrize("como", DANOS)
def test_un_release_sin_lista_se_compara_con_su_paquete_o_queda_sin_comprobar(tmp_path, como, paquete):
    b = _banco(tmp_path)
    (b["app"] / LISTA.format(C)).unlink()
    if not paquete:
        (b["app"] / PAQUETE.format(C)).unlink(missing_ok=True)
    f = b["app"] / "releases" / C / "app/api.py"
    dato = DANOS[como](f.read_bytes())
    f.unlink()
    if dato is not None:
        f.write_bytes(dato)
    r = _despliega(b, B)
    # Sin paquete solo se ve el vacio: lo demas no se sabe, y se dice.
    danado = como not in ("igual", "un-byte-mas") if paquete else como == "vacio"
    assert r.returncode == (11 if danado else 0) and ("app/api.py" in r.stderr) == danado, r.stderr[-2000:]
    assert (b["app"] / MARCA.format(C)).exists() != paquete
    assert (f"release {C} sin comprobar" in r.stderr) != paquete and ("comparado con el paquete" in r.stderr) == paquete
    s = _orden(b, "status")
    assert (f"  {C} (sin comprobar)\n" in s.stdout) != paquete and (f"  {C}\n" in s.stdout) == paquete
    if not danado:
        r = _orden(b, "rollback")  # y sigue diciendolo: la segunda orden tampoco lo da por bueno
        assert r.returncode == 0 and ("esta sin comprobar" in _resultado(b)["motivo"]) != paquete, r.stderr[-1500:]


def test_una_entrega_que_se_niega_no_cambia_el_release_que_ya_esta(tmp_path):
    """Ni el que esta bien ni el danado: lo entregado es otra cosa que dice ser ese commit, y su arbol, guardado o preguntado, no es."""
    b = _banco(tmp_path)
    for sha, dst in ((B, LI), (C, OF)):  # de B, que puso un envoltorio de antes, no se guardo; de C, si
        if sha == C:
            _dana(b, OF, "vacia", "ambas")
        _pon_fuente(b, sha)
        f = b["sb"] / "fuente" / f"deploy/140/u{list(MANIF[sha]).index(dst)}"
        f.write_text(f.read_text(encoding="utf-8") + "ExecStartPre=/otra\n", encoding="utf-8")
        ruta, suma = _entrega(b, sha)
        _pon_fuente(b, sha)
        antes = _foto(b)
        for env in ({"GH_MAIN": E}, {"GH_MAIN": sha}, {"GH_FALLA": "1"}):
            r = _orden(b, "deploy", ruta, suma, sha, **env)
            no_se_sabe = sha == B and "GH_FALLA" in env
            assert r.returncode == (16 if no_se_sabe else 3) and "rehecho" not in r.stderr, r.stderr[-1500:]
            assert ("la entrega no se usa para rehacer nada" if no_se_sabe else f"su arbol no es el de {sha}") in r.stderr
            assert _foto(b) == antes and _restos(b) == []


def test_la_entrega_de_un_release_sin_comprobar_lo_comprueba(tmp_path):
    b = _banco(tmp_path)
    _sin_lista(b, C)
    r = _orden(b, "deploy", C, GH_MAIN=C)
    assert r.returncode == 17 and (b["app"] / MARCA.format(C)).exists()
    _pon_fuente(b, C)
    f = b["app"] / "releases" / C / "app/api.py"
    f.write_bytes(f.read_bytes()[:-1])  # sin paquete no se veia
    r = _orden(b, "deploy", *_entrega(b, C), C, GH_MAIN=C)
    assert r.returncode == 17 and "app/api.py" in r.stderr and not (b["app"] / MARCA.format(C)).exists(), r.stderr[-1500:]


def _enmascara_corriendo(b: dict) -> None:
    f = b["sb"] / "units" / LI
    f.unlink()
    f.symlink_to("/dev/null")


@pytest.mark.parametrize("orden", ["parcial", "completo", "rollback"])
def test_la_enmascarada_que_sigue_corriendo_del_release_de_antes_va_en_el_desenlace(tmp_path, orden):
    b = _banco(tmp_path)
    r = _despliega(b, E, completo=True)
    assert r.returncode == 0, r.stderr[-1500:]
    _enmascara_corriendo(b)
    r = _orden(b, "rollback") if orden == "rollback" else _despliega(b, B, completo=orden == "completo")
    motivo = _resultado(b)["motivo"]
    assert r.returncode == 0 and _current(b) != E, r.stderr[-2000:]
    assert f"siguen corriendo de otro release: {LIBRO} (de {E})" in motivo and "systemctl" not in motivo and "siguen paradas" not in motivo
    que = re.search(rf"{LI} esta enmascarada a mano, y se deja asi\. Para que vuelva, como root: (.*)$", r.stderr, flags=re.M).group(1)
    assert que.endswith(f"systemctl restart {LI}")  # con start, la que corre seguiria con el codigo de antes


def test_corriendo_del_release_activo_no_se_nombra(tmp_path):
    b = _banco(tmp_path)
    assert _despliega(b, E, completo=True).returncode == 0
    _enmascara_corriendo(b)
    r = _despliega(b, B, VENENO=B)  # falla y vuelve a E, de donde ella no se movio
    assert r.returncode == 10 and "siguen" not in _resultado(b)["motivo"], _resultado(b)


# --- decision 6 ------------------------------------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("como", ["", "[Service]\nliib", "[Service]\notra cosa\n"])
def test_la_instalada_que_se_estropea_al_construir_con_la_del_release_buena(tmp_path, como):
    b = _banco(tmp_path)
    f = b["sb"] / "bin/runuser"
    _x(f, f.read_text(encoding="utf-8").replace("\n", f"\nprintf %b {como!r} > \"$SB/units/{LI}\"\n", 1))
    efectos = _log(b, "efecto.log")
    r = _despliega(b, B)
    assert r.returncode == 11 and f"{LI} no es la suya" in r.stderr and _log(b, "efecto.log") == efectos, r.stderr[-1500:]
    assert _current(b) == C and not (b["sb"] / TRANS).exists() and OF in _instaladas(b)
