"""DSYNC: un despliegue o una vuelta atras que aguanta un corte de luz en cualquier instante. El modelo, en dsync_banco.py.

DSYNC_TODOS=1 corta en todos los instantes (~600 cortes); sin ella, en uno de cada tres (mas de 200, los mismos siempre).
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
from pathlib import Path

import pytest
from dsync_banco import ESCENAS, Grabadora, banco, ensaya
from test_deploy_transicion import (
    HUMO,
    LI,
    MANIF,
    OF,
    PUESTO,
    A,
    B,
    C,
    _coherente,
    _con_b,
    _despliega,
    _estado,
    _instaladas,
    _orden,
    _parada,
    _sin_comprobar,
    _vuelve,
)
from test_deploy_wrapper import ROOT, _current, _log, _resultado, _x

TODOS = bool(os.environ.get("DSYNC_TODOS"))
TRANS, WIP, JSON = "transicion-en-curso.txt", "unidades-en-curso.txt", "deployment.json"
# En reposo no hay ni una linea de mas: lo que se anade al log y al desenlace es solo lo que se repara. («sin lista de lo que tiene»
# si sale en el banco: su release activo no lo puso este envoltorio. En produccion, una vez por release viejo.)
NUEVAS = re.compile(r"repuesta|PARADA, y su unidad|cortado o ilegible")


@pytest.fixture
def sitio(tmp_path):
    """En memoria si se puede: son cientos de copias del banco."""
    if not os.access("/dev/shm", os.W_OK):
        yield tmp_path
        return
    d = Path("/dev/shm") / f"dsync-{os.getpid()}-{tmp_path.name}"
    d.mkdir()
    yield d
    shutil.rmtree(d, ignore_errors=True)


# --- lo que decide: cortes ----------------------------------------------------------------------------------------------
PARTES = 1 if not TODOS else 3


@pytest.mark.parametrize("parte", range(PARTES))
@pytest.mark.parametrize("escena", ESCENAS)
def test_un_corte_en_cualquier_instante_acaba_en_un_release_entero_con_una_orden(sitio, escena, parte):
    instantes, operaciones, cortes = ensaya(sitio, escena, parte=parte, partes=3)
    assert operaciones > 1000 and len(cortes) >= instantes // 3 >= 25, (operaciones, instantes, len(cortes))
    mal = [(i, modo, orden, m, [r.returncode for r in rs], rs[-1].stderr[-1200:]) for i, modo, orden, m, rs in cortes if m]
    assert not mal, (len(mal), len(cortes), mal[:2])


# --- el orden: nada se renombra sin sincronizar, y nada se para antes de tener la vuelta ----------------------------------
@pytest.mark.parametrize("escena", ["completo", "falla-completo", "falla-parcial", "rollback", "rollback-falla"])
def test_nada_se_pone_sin_estar_en_el_disco_ni_se_para_sin_tener_a_donde_volver(sitio, escena):
    b = banco(sitio / "sb")
    efectos = len(_log(b, "efecto.log").splitlines())
    parada = []
    with Grabadora(b) as g:
        mira = g.foto

        def foto():
            mira()
            if not parada and len(_log(b, "efecto.log").splitlines()) > efectos:
                parada.append(len(g.fotos) - 1)

        g.foto = foto
        ESCENAS[escena](b)
    puestos = 0
    vivos = {n[1] for c in g.fotos[0][0].values() for n in c.values()}
    de_paso = re.compile(r"\.(nuevo|new|prev|copia)$|en-curso\.txt$|json\.\w{6}$|\.apartada$|^\.stage\.")
    for carpetas, _, ficheros, _, i in g.fotos:
        for d, nodos in carpetas.items():
            for nombre, (tipo, gen, dato) in nodos.items():
                if tipo == "f" and gen not in vivos and (nombre == TRANS or not de_paso.search(nombre)):
                    assert ficheros.get(gen) == dato, (i, d, nombre, "puesto sin sincronizar")
                    vivos.add(gen)
                    puestos += 1
    assert puestos >= 5
    # Al parar o reiniciar la primera: la transicion y el desenlace, enteros, y sus nombres tambien.
    carpetas, dirs, ficheros, _, _ = g.fotos[parada[0]]
    for nombre in (TRANS, "ultimo-despliegue.json"):
        tipo, gen, dato = carpetas["."][nombre]
        assert ficheros[gen] == dato, nombre
        assert g.fotos[dirs["."]][0]["."][nombre] == (tipo, gen, dato), (nombre, "su nombre no esta en el disco")
    assert b"candidato " in carpetas["."][TRANS][2] and b'"en-curso"' in carpetas["."]["ultimo-despliegue.json"][2]


def test_la_misma_funcion_en_los_dos_guiones_y_ningun_otro_modo_de_poner_un_fichero():
    guiones = {n: (ROOT / "deploy/140" / n).read_text(encoding="utf-8") for n in ("deploy-coinalyze", "coin-op")}
    pon = {re.search(r"^pon\(\)\{.*$", t, flags=re.M).group(0) for t in guiones.values()}
    assert pon == {'pon(){ sync -- "$1" && mv -fT -- "$1" "$2" && sync -- "${2%/*}"; }'}
    # Los mv que quedan mueven lo que ya esta en el disco: .prev, la lista de unidades, el volcado y current.
    otros = [x.strip() for x in guiones["deploy-coinalyze"].splitlines() if re.search(r"\bmv -", x) and not x.startswith("pon(){")]
    assert all(re.search(r"\.prev|\.retirada|UNITS_WIP|CURRENT\.new|mv -- ", x) for x in otros), otros
    assert not re.search(r"^\s*mv -f", guiones["coin-op"], flags=re.M)
    assert "sync\n" not in guiones["deploy-coinalyze"] and "sync -f" not in guiones["deploy-coinalyze"]


# --- decision 2: el release al que se volveria ---------------------------------------------------------------------------
def test_si_el_activo_no_esta_entero_no_se_para_nada_y_un_rollback_sale_de_ahi(tmp_path):
    b = _con_b(tmp_path / "sb", HUMO)
    r = _despliega(b, C)  # deja la lista de C, hecha por el envoltorio
    assert r.returncode == 0, r.stderr[-1500:]
    f = b["app"] / "releases" / C / "app/api.py"
    entero = f.read_bytes()
    f.write_bytes(entero[:-1])  # un byte de menos: el borde
    efectos = _log(b, "efecto.log")
    r = _despliega(b, B, completo=True)
    assert r.returncode == 11 and _log(b, "efecto.log") == efectos, r.stderr[-1500:]
    assert "nada se ha tocado" in r.stderr and "app/api.py" in r.stderr
    assert _current(b) == C and not (b["sb"] / TRANS).exists()
    f.write_bytes(entero)
    _vuelve(b, B)  # B se quedo entero en el disco: el despliegue que no llego a nada lo volvio a construir
    _coherente(b, B, C)


def test_un_release_a_medio_construir_no_es_destino_de_un_rollback(tmp_path):
    b = _con_b(tmp_path / "sb", HUMO)
    (b["app"] / "releases" / f".{A}.en-disco").write_text("a medias\n", encoding="utf-8")
    efectos = _log(b, "efecto.log")
    r = _orden(b, "rollback")
    assert r.returncode == 12 and "a medio construir; desplegarlo otra vez lo rehace; nada se ha tocado" in r.stderr
    assert _log(b, "efecto.log") == efectos
    _coherente(b, B, A)


def test_si_sync_falla_no_se_da_por_puesto(tmp_path):
    """El disco que no acepta la transicion: no se para nada. Y el release que entra, que no se deja sincronizar: se vuelve."""
    b = _con_b(tmp_path / "sb", HUMO)
    sano = (b["sb"] / "bin/sync").read_text(encoding="utf-8")
    for casa, rc in ((f"*/{TRANS}.nuevo", 12), (f"*/releases/{C}/app/api.py", 12)):
        _x(b["sb"] / "bin/sync", sano.replace("for f; do", f'for f; do case "$f" in {casa}) echo "sync: E/S" >&2; exit 1 ;; esac;', 1))
        efectos = _log(b, "efecto.log")
        r = _despliega(b, C, completo=True)
        assert r.returncode == rc, r.stderr[-1500:]
        if TRANS in casa:
            assert _log(b, "efecto.log") == efectos
            # El release que entraba ya esta construido, y la copia de la base, hecha: «nada» no seria verdad (DSYNC-R).
            assert f"construido el release {C}, sin poner, hecha la copia previa de la base" in r.stderr
            assert "nada se ha tocado" not in r.stderr
        else:
            assert "no se pudo poner en el disco" in r.stderr and _resultado(b)["resultado"] == "revertido"
        _coherente(b, B, A, fuera=(C,))


# --- decision 4: la unidad vacia o de otro release ------------------------------------------------------------------------
ROTAS = {"vacia": ("", "estaba vacia"), "cortada": (MANIF[B][LI][:4], "no era la de su release"), "falta": (None, "no estaba")}


@pytest.mark.parametrize("orden", ["deploy", "rollback"])
@pytest.mark.parametrize("como", ROTAS)
def test_una_unidad_que_no_es_la_de_su_release_se_ve_se_repone_y_se_nombra_la_parada(tmp_path, como, orden):
    b = _con_b(tmp_path / "sb", HUMO)
    texto, dice = ROTAS[como]
    f = b["sb"] / "units" / LI
    f.unlink()
    if texto is not None:
        f.write_text(texto, encoding="utf-8")
    (b["sb"] / "parado-coinalyze-libro").touch()  # systemd no la pudo arrancar al volver la luz
    (b["sb"] / "pid-coinalyze-libro").write_text("0\n", encoding="utf-8")
    r = _despliega(b, C) if orden == "deploy" else _orden(b, "rollback")
    assert r.returncode == 0, r.stderr[-2000:]
    assert f"units: {LI} {dice}: repuesta la del release {B}" in r.stderr
    assert f"coinalyze-libro estaba PARADA, y su unidad {LI} no valia" in r.stderr
    assert f"unidades repuestas: {LI} ({dice})" in _resultado(b)["motivo"]
    assert not _parada(b, LI)
    assert (f.with_name(f.name + ".apartada").exists()) == (como == "cortada"), "lo que habia dentro no se borra"
    _coherente(b, *((C, B) if orden == "deploy" else (A, B)))
    r = _orden(b, "rollback")  # repetida: ya no hay nada que decir
    assert r.returncode == 0 and not NUEVAS.search(r.stderr), r.stderr[-1500:]


def test_la_que_no_arranca_ni_repuesta_queda_nombrada(tmp_path):
    b = _con_b(tmp_path / "sb", HUMO)
    (b["sb"] / "units" / LI).write_text("", encoding="utf-8")
    (b["sb"] / "parado-coinalyze-libro").touch()
    (b["sb"] / "pid-coinalyze-libro").write_text("0\n", encoding="utf-8")  # no ha arrancado desde que volvio la luz
    r = _orden(b, "deploy", B, GH_MAIN=B, inyecta="falla casa systemctl restart coinalyze-libro")
    assert r.returncode == 17 and "coinalyze-libro sigue sin arrancar" in r.stderr and _instaladas(b) == PUESTO[B]


@pytest.mark.parametrize("orden", ["parcial", "completo", "rollback"])
def test_con_todo_en_su_sitio_no_se_dice_ni_se_hace_nada_de_mas(tmp_path, orden):
    b = _con_b(tmp_path / "sb", HUMO)
    r = _orden(b, "rollback") if orden == "rollback" else _despliega(b, C, completo=orden == "completo")
    assert r.returncode == 0 and not NUEVAS.search(r.stderr + _resultado(b)["motivo"]), r.stderr[-1500:]
    assert _resultado(b)["motivo"] == (f"manual rollback; smoke OK{_sin_comprobar(A)}" if orden == "rollback" else "smoke OK")


# --- decision 3: lo que no se puede saber no se supone ----------------------------------------------------------------------
def _sin_saber(b: dict) -> None:
    """Muerta con current en C y nada confirmado; y ni la transicion, ni deployment.json, ni el desenlace dicen quien era quien."""
    assert _despliega(b, C, inyecta="despues casa systemctl restart coinalyze-orderflow").returncode == -9
    for n in (TRANS, JSON):
        (b["sb"] / n).write_text("", encoding="utf-8")


@pytest.mark.parametrize("queda", [B, C])
def test_si_no_se_puede_saber_cual_estaba_activo_da_las_dos_ordenes_y_cualquiera_vale(tmp_path, queda):
    b = _con_b(tmp_path / "sb", HUMO)
    _sin_saber(b)
    antes = (_current(b), _instaladas(b), _log(b, "efecto.log"))
    for _ in range(2):  # repetida, lo mismo: no se inventa nada
        r = _orden(b, "rollback")
        assert r.returncode == 11 and "no se puede saber que release estaba activo" in r.stderr, r.stderr[-1500:]
        assert (_current(b), _instaladas(b), _log(b, "efecto.log")) == antes
        lineas = [x.split(" ", 1)[1] for x in r.stderr.splitlines() if " ln -sfn " in x]
        assert len(lineas) == 2, r.stderr[-2000:]
    linea, = (x for x in lineas if f"ln -sfn {b['app']}/releases/{queda} " in x)
    r = subprocess.run(["bash", "-c", linea], env=b["env"], text=True, capture_output=True, timeout=120, check=False)
    assert r.returncode == 0 and f"ROLLBACK_OK to {queda}" in r.stdout, r.stderr[-2500:]
    assert _current(b) == queda == _estado(b)["commit"] and _instaladas(b) == PUESTO[queda]
    assert not (b["sb"] / TRANS).exists() and not (b["sb"] / WIP).exists()


def test_deployment_json_vacio_y_current_sin_mover_si_se_sabe(tmp_path):
    b = _con_b(tmp_path / "sb", HUMO)
    assert _despliega(b, C, inyecta=f"despues casa mv *{OF}.new *").returncode == -9
    for n in (TRANS, JSON):
        (b["sb"] / n).write_text("", encoding="utf-8")
    r = _orden(b, "rollback")
    assert r.returncode == 0 and f"ROLLBACK_OK to {B}" in r.stdout, r.stderr[-2000:]
    assert (_estado(b)["commit"], _estado(b)["previous_commit"]) == (B, "none") and _instaladas(b) == PUESTO[B]
    r = _orden(b, "rollback")  # el anterior a B no se supo: no se inventa
    assert r.returncode == 12 and "no previous_commit recorded" in r.stderr and _current(b) == B


def test_el_documento_y_el_guion_dicen_lo_mismo():
    doc = (ROOT / "docs/ROLLBACK.md").read_text(encoding="utf-8")
    guion = (ROOT / "deploy/140/deploy-coinalyze").read_text(encoding="utf-8")
    trozo = doc.split("## Si se va la luz a mitad", 1)[1].split("\n## ", 1)[0]
    pasos = re.findall(r"^\d\. ", trozo, flags=re.M)
    assert len(pasos) == 5 and "deploy-coinalyze rollback" in trozo
    assert "no se puede saber que release estaba activo" in guion and "no se puede saber que release estaba activo" in doc
    assert "a-mano\\ncamino" not in doc, "la linea que rehacia el fichero ya no hace falta"
