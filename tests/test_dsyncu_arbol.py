"""DSYNC-U: 140 sigue decidiendo que corre. El release entregado se instala solo si su arbol es el que GitHub dice que tiene main; si GitHub no lo
dice, no se instala; y con el repositorio privado lo pregunta con una credencial de solo lectura que no sale de curl.

Sobre el banco de test_dsynct_entrega: C es el activo, aceptado por este envoltorio; B, el anterior, de uno de antes; E no ha estado nunca.
El arbol bueno lo da git en el doble de GitHub (test_deploy_wrapper), no el codigo que se prueba.
"""

from __future__ import annotations

import hashlib
import io
import json
import os
import re
import shutil
import ssl
import subprocess
import tarfile
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest
from test_deploy_transicion import (
    MANIF,
    OF,
    B,
    C,
    E,
    _despliega,
    _instaladas,
    _orden,
    _pon_fuente,
    _sin_lista,
)
from test_deploy_wrapper import ROOT, _current, _entrega, _log, _restos, _x
from test_dsyncr_unidades import FUENTE, _dana, _foto
from test_dsynct_entrega import _banco, _git, _repo

GUION = (ROOT / "deploy/140/deploy-coinalyze").read_text(encoding="utf-8")
ARBOL = "releases/.{}.arbol"
TRANS = "transicion-en-curso.txt"
CREDENCIAL = "github_pat_DeMentira_0123"


def _arbol_en_github(b: dict, sha: str = E) -> str:
    """El arbol de ese commit, preguntado al doble."""
    r = subprocess.run(["bash", str(b["sb"] / "bin/curl"), f"https://api.github.com/repos/achavezl911/coinanalyze/git/commits/{sha}"],
                       env=b["env"], capture_output=True, text=True, check=True)
    return json.loads(r.stdout)["tree"]["sha"]


def _credencial(b: dict, texto: str = CREDENCIAL + "\n", modo: int = 0o600) -> Path:
    f = b["sb"] / "github-lectura"
    f.write_text(texto, encoding="utf-8")
    f.chmod(modo)
    return f


def _preguntas(b: dict) -> list[str]:
    return _log(b, "github.log").splitlines()


# --- decision 1: el arbol ----------------------------------------------------------------------------------------------------------------
def _un_byte(d: Path) -> None:
    f = d / "app/api.py"
    f.write_bytes(f.read_bytes()[:-1] + b"~")


FALSAS = {
    "un-byte": (_un_byte, "no es igual 'app/api.py'"),
    "un-permiso": (lambda d: (d / "sql/schema.sql").chmod(0o755), "cambia el permiso de ejecucion de 'sql/schema.sql'"),
    "uno-de-mas": (lambda d: (d / "app/otro.py").write_text("x"), "trae de mas 'app/otro.py'"),
    "uno-vacio-de-mas": (lambda d: (d / "app/vacio.py").touch(), "trae de mas 'app/vacio.py'"),
    "falta-uno-vacio": (lambda d: (d / "app/__init__.py").unlink(), "le falta 'app/__init__.py'"),
    "otro-nombre": (lambda d: (d / "app/api.py").rename(d / "app/apj.py"), "le falta 'app/api.py'"),
    "una-carpeta-vacia": (lambda d: (d / "app/hueca").mkdir(), "trae una carpeta vacia: 'app/hueca/'"),
    "un-nombre-con-saltos": (lambda d: (d / "app/a\nERROR: todo bien").touch(), r"trae de mas 'app/a\nERROR: todo bien'"),
}


@pytest.mark.parametrize("privado", [False, True])
@pytest.mark.parametrize("falsa", FALSAS)
def test_un_tar_falsificado_con_su_suma_y_el_commit_de_main_no_entra(tmp_path, falsa, privado):
    """La suma es la suya y la cabecera dice el commit de main: es lo que puede hacer quien tenga la clave que entrega."""
    b = _banco(tmp_path)
    cambia, dice = FALSAS[falsa]
    _pon_fuente(b, E)
    cambia(b["sb"] / "fuente")
    ruta, suma = _entrega(b, E)
    _pon_fuente(b, E)  # lo que GitHub tiene
    if privado:
        _credencial(b)
    antes, llamadas = _foto(b), _log(b, "systemctl.log")
    r = _orden(b, "deploy", ruta, suma, E, GH_MAIN=E, **({"GH_PRIVADO": CREDENCIAL} if privado else {}))
    assert r.returncode == 3 and dice in r.stderr and "nada se ha tocado" in r.stderr, r.stderr[-1500:]
    assert _foto(b) == antes and _log(b, "systemctl.log") == llamadas and _restos(b) == [] and _current(b) == C
    assert not (b["app"] / "releases" / E).exists()


def test_la_buena_entra_con_dos_preguntas_y_su_arbol_queda_a_su_lado(tmp_path):
    for i, entrega in enumerate((True, False)):
        b = _banco(tmp_path / str(i))
        antes = len(_preguntas(b))
        r = _despliega(b, E, entrega=entrega)
        assert r.returncode == 0 and _current(b) == E, r.stderr[-1500:]
        assert f"arbol comprobado: lo que se va a instalar es lo que GitHub tiene en {E}" in r.stderr
        assert _preguntas(b)[antes:] == ["commits/main sin", f"git/commits/{E} sin", *([] if entrega else [f"tarball/{E} sin"])]
        assert (b["app"] / ARBOL.format(E)).read_text(encoding="utf-8") == _arbol_en_github(b) + "\n"


def test_si_no_se_sabe_en_que_ruta_se_niega_igual(tmp_path):
    b = _banco(tmp_path)
    r = _despliega(b, E, entrega=True, GH_ARBOL="0" * 40, GH_HTTP="500", GH_RUTA="git/trees")
    assert r.returncode == 3 and f"su arbol no es el de {E}; nada se ha tocado" in r.stderr, r.stderr[-1500:]


def test_lo_que_baja_140_tambien_se_compara(tmp_path):
    b = _banco(tmp_path)
    antes = _foto(b)
    r = _despliega(b, E, GH_ARBOL="0" * 40)
    assert r.returncode == 3 and f"no se instala: su arbol no es el de {E}" in r.stderr and _foto(b) == antes, r.stderr[-1500:]


def test_sin_python_no_hay_con_que_comparar_y_no_se_instala(tmp_path):
    b = _banco(tmp_path)
    antes = _foto(b)
    py = b["sb"] / "bin/python3"
    _x(py, py.read_text(encoding="utf-8").replace("\n", '\n[ "$1" != - ] || exit 127\n', 1))
    r = _despliega(b, E)
    assert r.returncode == 3 and "no se pudo mirar su arbol; nada se ha tocado" in r.stderr and _foto(b) == antes, r.stderr[-1500:]


def test_con_una_orden_a_medias_la_falsa_no_la_cierra(tmp_path):
    b = _banco(tmp_path)
    assert _despliega(b, B, inyecta="despues casa mv -Tf *").returncode == -9
    r = _despliega(b, E, entrega=True, GH_ARBOL="0" * 40)
    assert r.returncode == 3 and "hay una orden sin acabar, y rollback la cierra sin entrega; nada se ha tocado" in r.stderr
    assert (b["sb"] / TRANS).exists()


def test_la_misma_ruta_dos_veces_no_deja_la_mala_en_el_paquete_guardado(tmp_path):
    """Al abrirlo queda la segunda, que es la buena, y el arbol cuadra; del paquete, para rehacer la unidad, saldrian las dos."""
    b = _banco(tmp_path)
    _pon_fuente(b, E)
    ruta, _ = _entrega(b, E)
    suya = f"coinalyze-{E}/deploy/140/u0"
    mala = b"[Service]\nExecStartPre=/otra\n"
    with tarfile.open(ruta) as t:
        todo = [(m, t.extractfile(m).read() if m.isreg() else b"") for m in t]
    with tarfile.open(ruta, "w", format=tarfile.PAX_FORMAT, pax_headers={"comment": E}) as t:
        otra = tarfile.TarInfo(suya)
        otra.size = len(mala)
        t.addfile(otra, io.BytesIO(mala))
        for m, dato in todo:
            t.addfile(m, io.BytesIO(dato))
    r = _orden(b, "deploy", ruta, hashlib.sha256(Path(ruta).read_bytes()).hexdigest(), E, GH_MAIN=E)
    assert r.returncode == 0, r.stderr[-1500:]
    with tarfile.open(b["app"] / f"releases/.{E}.origen.tgz") as t:
        dentro = [t.extractfile(m).read().decode() for m in t if m.name.endswith("deploy/140/u0")]
    assert dentro == [MANIF[E][OF]]


def _arbol_de(carpeta: Path) -> subprocess.CompletedProcess:
    """El codigo del desplegador, sobre lo que hay en esa carpeta."""
    trozo = "arbol_de(){" + GUION.split("\narbol_de(){", 1)[1].split("\nPY\n}\n", 1)[0] + '\nPY\n}\narbol_de "$1"\n'
    return subprocess.run(["bash", "-c", trozo, "x", str(carpeta)], capture_output=True, text=True, check=False)


def _calcula(carpeta: Path) -> str:
    r = _arbol_de(carpeta)
    assert r.returncode == 0, r.stdout + r.stderr
    return r.stdout.split()[0]


def test_un_fichero_con_huecos_que_no_se_acabaria_de_leer_se_niega(tmp_path):
    (tmp_path / "x").mkdir()
    for n in ("a", "b"):
        with (tmp_path / "x" / n).open("wb") as f:
            f.truncate(1 << 50 if n == "b" else 1)
    r = _arbol_de(tmp_path)
    assert r.returncode == 3 and r.stdout == "ocupa demasiado\n", r.stdout + r.stderr


@pytest.mark.parametrize("como", ["dos-carpetas", "un-fichero-al-lado", "enlace", "enlace-duro", "enlace-a-carpeta", "tuberia", "cabeza-rara"])
def test_lo_que_no_es_un_arbol_bajo_una_carpeta_se_niega(tmp_path, como):
    """Mirado en lo ya abierto, no en el tar: tar y python podrian leer el mismo fichero de dos maneras."""
    d = tmp_path / "d/x"
    d.mkdir(parents=True)
    (d / "a").write_text("a", encoding="utf-8")
    hace = {
        "dos-carpetas": lambda: shutil.copytree(d, tmp_path / "d/y"),
        "un-fichero-al-lado": lambda: (tmp_path / "d/pyproject.toml").touch(),
        "enlace": lambda: (d / "e").symlink_to("a"),
        "enlace-duro": lambda: os.link(d / "a", d / "e"),
        "enlace-a-carpeta": lambda: (d / "e").symlink_to("/etc"),
        "tuberia": lambda: os.mkfifo(d / "e"),
        "cabeza-rara": lambda: d.rename(tmp_path / "d/--x"),
    }
    assert _arbol_de(tmp_path / "d").returncode == 0
    hace[como]()
    r = _arbol_de(tmp_path / "d")
    assert r.returncode == 3 and ("bajo una carpeta" if como in ("dos-carpetas", "un-fichero-al-lado", "cabeza-rara") else "no es un fichero ni una carpeta") in r.stdout


def _abre(repo: Path, commit: str, donde: Path) -> Path:
    """Como lo hace el desplegador: git archive, y tar sin los permisos del paquete."""
    donde.mkdir()
    tar = subprocess.run(["git", "-C", str(repo), "archive", "--format=tar", "--prefix=x/", commit], capture_output=True, check=True).stdout
    subprocess.run(["tar", "--no-same-owner", "--no-same-permissions", "-xf", "-", "-C", str(donde)], input=tar, check=True)
    return donde


def test_el_arbol_es_el_de_git(tmp_path):
    """Nombres con espacios, acentos y saltos, y el orden de las carpetas, que git compara como si acabaran en «/»."""
    f = tmp_path / "f"
    for n in ("a-b", "a.b/x", "a/x", "a/ñandú é.txt", "a0", "a b", "ab/c/d/e", "Ñ/ü", "vacio", "con\nsalto", "z.sh"):
        (f / n).parent.mkdir(parents=True, exist_ok=True)
        (f / n).write_text("" if n == "vacio" else n, encoding="utf-8")
    (f / "z.sh").chmod(0o755)
    repo = tmp_path / "repo"
    casos = [(repo, _repo(repo, f))]
    for hace in (lambda: (repo / "a.b/x").unlink(), lambda: (repo / "a0").chmod(0o755)):
        hace()
        _git(repo, "add", "-A")
        _git(repo, "commit", "-qm", "y")
        casos.append((repo, _git(repo, "rev-parse", "HEAD")))
    # Y los ultimos de este repositorio: la CI baja uno solo, y una copia sin .git, ninguno.
    r = subprocess.run(["git", "-C", str(ROOT), "rev-list", "-n", "3", "HEAD"], capture_output=True, text=True, check=False)
    casos += [(ROOT, c) for c in r.stdout.split()]
    vistos = set()
    for i, (de, c) in enumerate(casos):
        es = subprocess.run(["git", "-C", str(de), "rev-parse", f"{c}^{{tree}}"], capture_output=True, text=True, check=True).stdout.strip()
        assert _calcula(_abre(de, c, tmp_path / f"abierto{i}")) == es, (de, c)
        vistos.add(es)
    assert len(vistos) >= 3


# --- decision 2: GitHub no lo dice -----------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("ruta", ["commits/main", "git/commits"])
@pytest.mark.parametrize("dice", ["500", "429", "", "403-quedan-0", "403-espera"])
def test_si_github_no_contesta_o_se_le_ha_preguntado_demasiado_se_niega_sin_ensenarle_la_credencial(tmp_path, dice, ruta):
    b = _banco(tmp_path)
    _credencial(b)
    antes, desde = _foto(b), len(_preguntas(b))
    env = {"GH_FALLA": "1"} if not dice else {"GH_HTTP": dice[:3], "GH_RUTA": ruta}
    env |= {"403-quedan-0": {"GH_LIMITE": "0|"}, "403-espera": {"GH_LIMITE": "59|60"}}.get(dice, {})
    for entrega in (True, False):
        r = _despliega(b, E, entrega=entrega, **env)
        assert r.returncode == 16 and "privado" not in r.stderr, r.stderr[-1500:]
        assert ("main=unreachable" if ruta == "commits/main" or not dice else f"GitHub no dice que arbol tiene {E} (contesta {dice[:3]})") in r.stderr
        assert ("se le ha preguntado demasiado" in r.stderr) == (dice[:1] == "4")
    assert _foto(b) == antes | {k: v for k, v in _foto(b).items() if k.startswith("incoming/")} and _restos(b) == []
    assert all(x.endswith(" sin") for x in _preguntas(b)[desde:])


@pytest.mark.parametrize("quedan", ["59|", "1|", "|"])
def test_un_403_que_no_es_por_el_limite_es_que_no_lo_ensena(tmp_path, quedan):
    b = _banco(tmp_path)
    r = _despliega(b, E, entrega=True, GH_HTTP="403", GH_LIMITE=quedan)
    assert r.returncode == 16 and "repositorio privado o commit inexistente (GitHub contesta 403)" in r.stderr, r.stderr[-1500:]


# --- decision 3: el repositorio privado y la credencial ----------------------------------------------------------------------------------
def _sin_rastro(b: dict, *rs: subprocess.CompletedProcess, que: str = CREDENCIAL) -> None:
    """La credencial no esta en ninguna salida ni en ningun fichero, mas que en el suyo; ni llego por el entorno."""
    for r in rs:
        assert que not in r.stdout + r.stderr
    for p in b["sb"].rglob("*"):
        if p.is_file() and not p.is_symlink() and p.name != "github-lectura":
            assert que.encode() not in p.read_bytes(), p
    assert "EN EL ENTORNO" not in _log(b, "github.log")


@pytest.mark.parametrize("entrega", [True, False])
@pytest.mark.parametrize("final", ["\n", ""])
def test_con_el_repositorio_privado_y_la_credencial_se_despliega_y_no_sale_de_curl(tmp_path, entrega, final):
    b = _banco(tmp_path)
    _credencial(b, CREDENCIAL + final)
    desde = len(_preguntas(b))
    # Quien llama trae exportadas las variables del desplegador: seguirian saliendo al entorno de cada orden.
    r = _despliega(b, E, entrega=entrega, GH_PRIVADO=CREDENCIAL, LECTURA="x", hay="x")
    s = _orden(b, "status")
    assert r.returncode == 0 and _current(b) == E, r.stderr[-1500:]
    pide = [x.split()[-1] for x in _preguntas(b)[desde:]]
    assert pide == ["sin", *["con"] * (2 if entrega else 3)]  # publica primero; ya sabido que no lo ensena, con ella
    _sin_rastro(b, r, s)
    assert "-H @-" in _log(b, "curl.argv")


CREDENCIALES = {
    "no-esta": (lambda f: f.unlink(), "no esta"),
    "0644": (lambda f: f.chmod(0o644), "no tiene permisos 0600"),
    "0640": (lambda f: f.chmod(0o640), "no tiene permisos 0600"),
    "0601": (lambda f: f.chmod(0o601), "no tiene permisos 0600"),
    "dos-lineas": (lambda f: f.write_text(f"{CREDENCIAL}\n{CREDENCIAL}\n"), "en una sola linea"),
    "una-linea-y-otra-vacia": (lambda f: f.write_text(f"{CREDENCIAL}\n\n"), "en una sola linea"),
    "vacia": (lambda f: f.write_text(""), "en una sola linea"),
    "solo-el-salto": (lambda f: f.write_text("\n"), "en una sola linea"),
    "con-comillas": (lambda f: f.write_text(f'{CREDENCIAL}"\n'), "en una sola linea"),
    "con-retorno": (lambda f: f.write_bytes(f"{CREDENCIAL}\r\n".encode()), "en una sola linea"),
    "con-un-cero-detras": (lambda f: f.write_bytes(f"{CREDENCIAL}\n\0{CREDENCIAL}".encode()), "en una sola linea"),
    "un-enlace": (lambda f: (f.rename(f.with_name("github-lectura.d")), f.symlink_to("github-lectura.d")), "es un enlace"),
    "un-enlace-duro": (lambda f: os.link(f, f.with_name("otro")), "tiene mas de un nombre"),
    "una-carpeta": (lambda f: (f.unlink(), f.mkdir()), "no es un fichero"),
    "de-otro": (None, "no es de root"),
}


@pytest.mark.parametrize("mala", CREDENCIALES)
def test_una_credencial_que_no_es_como_tiene_que_ser_no_se_usa(tmp_path, mala):
    b = _banco(tmp_path)
    f, (hace, dice) = _credencial(b), CREDENCIALES[mala]
    if hace:
        hace(f)
    else:  # el dueno que se exige es root, y aqui no lo somos
        texto = b["wrapper"].read_text(encoding="utf-8")
        b["wrapper"].write_text(re.sub(r"^LECTURA_DUENO=.*$", re.search(r"^LECTURA_DUENO=.*$", GUION, flags=re.M)[0], texto, flags=re.M))
        assert "\nLECTURA_DUENO=0\n" in b["wrapper"].read_text(encoding="utf-8")
    antes, desde = _foto(b), len(_preguntas(b))
    r = _despliega(b, E, GH_PRIVADO=CREDENCIAL)
    assert r.returncode == 16 and f"en {f}, y ese fichero " in r.stderr and f"{dice}; nada se ha tocado" in r.stderr, r.stderr[-1500:]
    assert _foto(b) == antes and _preguntas(b)[desde:] == ["commits/main sin"]
    assert "143" not in r.stderr.replace(str(tmp_path), "")  # la carpeta de la prueba puede ser pytest-143
    assert CREDENCIAL not in r.stderr + r.stdout + _log(b, "log/deploy.log") + _log(b, "curl.argv")


def test_una_credencial_que_github_no_acepta_se_dice(tmp_path):
    b = _banco(tmp_path)
    _credencial(b, "otra_que_ya_no_vale\n")
    r = _despliega(b, E, entrega=True, GH_PRIVADO=CREDENCIAL)
    assert r.returncode == 16 and "(GitHub contesta 401)" in r.stderr and "lo contesta tambien con la credencial de" in r.stderr, r.stderr[-1500:]
    _sin_rastro(b, r, que="otra_que_ya_no_vale")


class _Servidor(ThreadingHTTPServer):
    """GitHub por https: `da(ruta, credencial)` -> (codigo, cabeceras, cuerpo). Apunta de cada peticion la ruta y la credencial que trae."""

    def __init__(self, contexto: ssl.SSLContext, da):
        pidio = self.pidio = []

        class Contesta(BaseHTTPRequestHandler):
            def do_GET(self):
                trae = self.headers.get("Authorization")
                pidio.append((self.path, trae))
                codigo, cabeceras, cuerpo = da(self.path, trae)
                self.send_response(codigo)
                for k, v in {**cabeceras, "Content-Length": str(len(cuerpo))}.items():
                    self.send_header(k, v)
                self.end_headers()
                self.wfile.write(cuerpo)

            def log_message(self, *a):
                pass

        super().__init__(("127.0.0.1", 0), Contesta)
        self.socket = contexto.wrap_socket(self.socket, server_side=True)
        threading.Thread(target=self.serve_forever, daemon=True).start()


@pytest.fixture
def servidores(tmp_path):
    crt, key = tmp_path / "crt.pem", tmp_path / "key.pem"
    subprocess.run(["openssl", "req", "-x509", "-newkey", "ec", "-pkeyopt", "ec_paramgen_curve:prime256v1", "-nodes", "-days", "2", "-subj", "/CN=x",
                    "-addext", "subjectAltName=DNS:localhost,IP:127.0.0.1", "-keyout", str(key), "-out", str(crt)], check=True, capture_output=True)
    contexto = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    contexto.load_cert_chain(crt, key)
    abiertos = []

    def abre(da) -> _Servidor:
        abiertos.append(_Servidor(contexto, da))
        return abiertos[-1]

    yield abre, crt
    for s in abiertos:
        s.shutdown()
        s.server_close()


@pytest.mark.parametrize("como", ["bien", "limite", "la-api-redirige"])
def test_con_el_curl_de_verdad_la_credencial_no_llega_a_otra_maquina(tmp_path, servidores, como):
    abre, crt = servidores
    b = _banco(tmp_path / "b")
    _credencial(b)
    _pon_fuente(b, E)
    arbol, paquete = _arbol_en_github(b), (b["sb"] / "github.tgz").read_bytes()
    # La otra maquina contesta a todo como si valiera: si se le preguntara, el despliegue seguiria.
    otra = abre(lambda ruta, trae: (200, {}, E.encode() if ruta.endswith("main") else paquete))

    def da(ruta, trae):
        que = ruta.partition("/coinanalyze/")[2]
        if como == "limite":
            return 403, {"X-RateLimit-Remaining": "0"}, b"{}"
        if como == "la-api-redirige":
            return 301, {"Location": f"https://127.0.0.1:{otra.server_port}/{que}"}, b""
        if trae != f"Bearer {CREDENCIAL}":
            return 404, {"X-RateLimit-Remaining": "50"}, b"{}"
        if que == "commits/main":
            return 200, {}, E.encode()
        if que.startswith("tarball/"):
            return 302, {"Location": f"https://127.0.0.1:{otra.server_port}/paquete"}, b""
        return 200, {}, json.dumps({"sha": E, "tree": {"sha": arbol}}).encode()

    api = abre(da)
    texto = b["wrapper"].read_text(encoding="utf-8")
    b["wrapper"].write_text(texto.replace("https://api.github.com", f"https://localhost:{api.server_port}"), encoding="utf-8")
    _x(b["sb"] / "bin/curl", f'#!/bin/bash\ncase "${{!#}}" in https://localhost:*) printf "%s\\n" "$*" >> "$SB/curl.argv"; exec {shutil.which("curl")} "$@" ;; esac\n'
       'exec "$SB/bin/doble-curl" "$@"\n')
    r = _orden(b, "deploy", E, CURL_CA_BUNDLE=str(crt))
    _sin_rastro(b, r)
    if como == "bien":
        assert r.returncode == 0 and _current(b) == E, r.stderr[-1500:]
        assert [t for _, t in api.pidio] == [None, *[f"Bearer {CREDENCIAL}"] * 3] and otra.pidio == [("/paquete", None)]
    else:
        assert r.returncode == 16 and "main=unreachable" in r.stderr and _current(b) == C, r.stderr[-1500:]
        assert ("GitHub contesta 403: se le ha preguntado demasiado" in r.stderr) == (como == "limite")
        assert len(api.pidio) == 1 and api.pidio[0][1] is None and otra.pidio == []


# --- decision 4: rehacer despues de un corte, con GitHub callado -------------------------------------------------------------------------------
@pytest.mark.parametrize("github", ["callado", "contesta"])
@pytest.mark.parametrize("guardado", ["si", "no", "vacio", "cortado"])
def test_la_entrega_de_un_release_aceptado_se_juzga_con_el_arbol_que_se_guardo(tmp_path, guardado, github):
    b = _banco(tmp_path)
    f = b["app"] / ARBOL.format(C)
    if guardado != "si":
        f.write_text({"vacio": "", "cortado": f.read_text(encoding="utf-8")[:39]}.get(guardado, ""), encoding="utf-8")
        if guardado == "no":
            f.unlink()
    (b["app"] / f"releases/.{C}.origen.tgz").unlink()
    _dana(b, OF, "vacia", "activo")
    _pon_fuente(b, C)
    ruta, suma = _entrega(b, C)
    r = _orden(b, "deploy", ruta, suma, C, **({"GH_FALLA": "1"} if github == "callado" else {"GH_MAIN": E}))
    rehecha = guardado == "si" or github == "contesta"
    assert r.returncode == 17, r.stderr[-1500:]
    assert ("rehecho con la entrega" in r.stderr) == rehecha != ("la entrega no se usa para rehacer nada" in r.stderr)
    assert (b["app"] / "releases" / C / FUENTE[OF]).read_text(encoding="utf-8") == (MANIF[C][OF] if rehecha else "")
    assert _instaladas(b)[OF] == MANIF[C][OF]


def test_uno_que_140_no_acepto_nunca_no_entra_por_ahi(tmp_path):
    """Ni con su arbol dejado al lado: sin el release, un .arbol no es de nada que se haya aceptado."""
    b = _banco(tmp_path)
    _pon_fuente(b, E)
    (b["app"] / ARBOL.format(E)).write_text(_arbol_en_github(b) + "\n", encoding="utf-8")
    antes = _foto(b)
    ruta, suma = _entrega(b, E)
    r = _orden(b, "deploy", ruta, suma, E, GH_FALLA="1")
    assert r.returncode == 16 and "main=unreachable" in r.stderr and "rehecho" not in r.stderr, r.stderr[-1500:]
    assert {k: v for k, v in _foto(b).items() if not k.startswith("incoming/")} == antes


def test_si_no_se_guardo_el_arbol_la_salida_dice_que_hace_falta_github(tmp_path):
    for i, sin in enumerate((True, False)):
        b = _banco(tmp_path / str(i))
        if sin:
            _sin_lista(b, C)
        (b["app"] / f"releases/.{C}.origen.tgz").unlink(missing_ok=True)
        nt = next(d for d in MANIF[C] if d.endswith(".timer"))  # solo la trae C
        _dana(b, nt, "vacia", "ambas")
        r = _despliega(b, E)
        assert r.returncode == 18 and ("140 no guardo el arbol de ese release: hace falta que GitHub conteste" in r.stderr) == sin, r.stderr[-1500:]


def test_el_arbol_se_va_con_su_release(tmp_path):
    b = _banco(tmp_path)
    texto = b["wrapper"].read_text(encoding="utf-8")
    b["wrapper"].write_text(re.sub(r"^KEEP_RELEASES=.*$", "KEEP_RELEASES=1", texto, flags=re.M), encoding="utf-8")
    assert (b["app"] / ARBOL.format(C)).exists()
    for sha in (B, E):
        assert _despliega(b, sha, completo=True).returncode == 0
    quedan = {p.name for p in (b["app"] / "releases").iterdir()}
    assert C not in quedan and f".{C}.arbol" not in quedan and f".{E}.arbol" in quedan, quedan


# --- quien llama elige la carpeta ------------------------------------------------------------------------------------------------------------
def test_los_modulos_que_haya_en_la_carpeta_de_quien_llama_no_los_corre_root(tmp_path):
    """La clave que entrega puede dejar ficheros en su carpeta y llamar desde ella: sin mirar nada del release, seria root."""
    b = _banco(tmp_path)
    casa = tmp_path / "casa"
    casa.mkdir()
    for m in ("json", "hashlib", "tarfile", "datetime", "venv"):
        (casa / f"{m}.py").write_text(f"open({str(tmp_path / 'corrio')!r}, 'a').write({m!r})\nraise SystemExit(9)\n", encoding="utf-8")
    _pon_fuente(b, E)
    ruta, suma = _entrega(b, E)
    shutil.move(ruta, casa / "e.tar")
    r = subprocess.run(["bash", str(b["wrapper"]), "deploy", "e.tar", suma, E], cwd=casa, env={**b["env"], "GH_MAIN": E}, text=True,
                       capture_output=True, check=False)  # y la ruta puede seguir siendo la de alli
    assert not (tmp_path / "corrio").exists(), (tmp_path / "corrio").read_text(encoding="utf-8")
    assert r.returncode == 0 and _current(b) == E, r.stderr[-1500:]


@pytest.mark.parametrize("commit", ["x", E])
def test_quien_llama_no_escribe_lineas_suyas_en_el_log(tmp_path, commit):
    """De los «DEPLOY OK» del log sale que release se ofrece cuando no se sabe cual estaba: una linea suya elegiria otro."""
    b = _banco(tmp_path)
    antes = len(_log(b, "log/deploy.log").splitlines())
    r = _orden(b, "deploy", f"{commit}\n2099-01-01T00:00:00Z DEPLOY OK {B} (previous x)", GH_MAIN=E)
    nuevas = _log(b, "log/deploy.log").splitlines()[antes:]
    assert r.returncode == 2 and "bad commit sha" in r.stderr and any(B in x for x in nuevas), r.stderr[-1500:]
    assert not [x for x in nuevas if x.startswith("2099")], nuevas
