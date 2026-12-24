"""L24 (Z5-05, Z5-06, Z5-29): enlace, unidades, .prev y deployment.json cuentan lo mismo pase lo que pase en un despliegue.

deploy/140/deploy-coinalyze corrido ENTERO sobre el banco R1 (systemctl, psql y curl dobles). Tres releases, A -> B -> C,
con juegos de unidades distintos; las ordenes de INYECTADAS pasan por un inyector que apunta
cada llamada DEL ENVOLTORIO y hace que la n-esima falle, o que un kill -9 caiga justo antes o justo despues de ella.
"""

from __future__ import annotations

import atexit
import json
import os
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

import pytest
from test_deploy_reinicio import PARTOF, SERVICIOS, _arbol, _banco_r1, _efectos
from test_deploy_wrapper import VIEJO, _current, _entrega, _log, _resultado, _tar, _x

A, B, C, E = VIEJO, "c" * 40, "d" * 40, "e" * 40
OF, LI, QU, EX = (f"coinalyze-{x}.service" for x in ("orderflow", "libro", "quitada", "extra"))
NT, DI = "coinalyze-nueva.timer", "nginx.service.d/10-restart.conf"
# Lo que dice el manifiesto de cada release. B estrena extra; C estrena un timer y un drop-in y ya no nombra «quitada».
MANIF = {
    A: {OF: "orderflow de A\n", LI: "libro de A\n", QU: "quitada\n"},
    B: {OF: "orderflow de B\n", LI: "libro de B\n", QU: "quitada\n", EX: "extra de B\n"},
    C: {OF: "orderflow de C\n", LI: "libro de B\n", EX: "extra de B\n", NT: "timer de C\n", DI: "drop-in de C\n"},
}
MANIF[E] = {**MANIF[A], LI: "libro de E\n"}  # sin extra, como A
# DSYNC-R: una unidad sin su seccion es, en un release sin lista, un fichero cortado. Estas la llevan, como las de verdad.
MANIF = {r: {d: ("[Timer]\n" if d == NT else "[Service]\n") + texto for d, texto in m.items()} for r, m in MANIF.items()}
# Lo instalado con cada release activo: lo que un manifiesto deja de nombrar se queda como estaba.
PUESTO = {A: MANIF[A], B: MANIF[B], E: MANIF[E], C: {QU: MANIF[B][QU], **MANIF[C]}}
NOMBRES = sorted({d for m in MANIF.values() for d in m})
INYECTADAS = ("cp", "mv", "ln", "rm", "cmp", "mkdir", "chmod", "systemctl", "psql", "awk", "readlink", "base64")

# Casi todas las llamadas no inyectan nada: esas no pagan el arranque de un bash.
PUERTA = """#!/bin/sh
[ -z "${INY_NO:-}" ] && [ -f "$SB/inyecta" ] && exec bash "$SB/bin/iny-NOMBRE" "$@"
exec REAL "$@"
"""
INYECTOR = """#!/usr/bin/env bash
real=REAL
[ -z "${INY_NO:-}" ] && [ -f "$SB/inyecta" ] && mapfile -d '' -t quien < "/proc/$PPID/cmdline"
if [[ "${quien[*]}" == *deploy-coinalyze* ]]; then
  export INY_NO=1
  read -r modo k patron < "$SB/inyecta"
  # Por numero se cuenta desde que se abre la transicion: antes no hay nada que deshacer. Por patron, desde el principio.
  case "$*" in *transicion-en-curso.txt.nuevo*) : > "$SB/cuenta" ;; esac
  if [ -f "$SB/cuenta" ] || [ "$k" = casa ]; then
    linea="NOMBRE $*"; echo "${linea//$'\n'/ }" >> "$SB/pasos.log"
    mapfile -t pasos < "$SB/pasos.log"; n=${#pasos[@]}
    if [ "$n" = "$k" ] || { [ "$k" = casa ] && [[ "NOMBRE $*" == $patron ]]; }; then
      case "$modo" in
        falla) echo "NOMBRE: fallo inyectado" >&2; [ NOMBRE != cmp ] || exit 2; exit 1 ;;
        mata) kill -9 $$ ;;
        nada) exit 0 ;;
        parte) head -c 3 "${@: -2:1}" > "${@: -1}"; echo "cp: No queda espacio en el dispositivo" >&2; exit 1 ;;
        trunca) head -c 3 "${@: -2:1}" > "${@: -1}"; exit 0 ;;
        antes) kill -9 0 ;;
        despues) "$real" "$@"; kill -9 0 ;;
      esac
    fi
  fi
fi
exec "$real" "$@"
"""


# En barridos y cortes el humo no es lo que se prueba y es casi todo el tiempo (unos 20 curl por humo): uno que mira lo mismo
# que decide aqui, que los servicios corran y la API sea la de current. Los demas casos usan el smoke_test.sh de verdad.
# VENENO es el release que no pasa.
HUMO = """#!/usr/bin/env bash
# smoke-contract: 2 (el de los barridos)
# smoke-captura: 1
if [ "$1" = --captura ]; then echo '{}' > "$2"; exit 0; fi
if [ "$SB/opt/current" -ef "$SB/opt/releases/${VENENO:-ninguno}" ]; then echo "$VENENO no pasa"; exit 86; fi
for u in $REQUIRED_SYSTEMD_SERVICES; do [ ! -e "$SB/parado-$u" ] || { echo "$u parada"; exit 86; }; done
read -r pid < "$SB/pid-coinalyze-api"
[ "$SB/proc/$pid/cwd/app" -ef "$SB/opt/current/app" ] || { echo "la API corre de otro release"; exit 86; }
"""


def _banco_abc(tmp_path: Path, *, smoke_max: int = 30) -> dict:
    b = _banco_r1(tmp_path, {}, smoke_max=smoke_max)
    sb = b["sb"]
    for dst, texto in PUESTO[A].items():
        (sb / "units" / dst).write_text(texto, encoding="utf-8")
    # enable/disable con memoria, «disable --now» para, como el de verdad, y una unidad es la misma con su .service o sin el.
    doble = sb / "bin/systemctl"
    texto = doble.read_text(encoding="utf-8")
    for viejo, nuevo in (
        ("cmd=$1; shift\n", """cmd=$1; shift
if [ "$cmd ${1:-}" = "disable --now" ]; then shift; touch "$SB/parado-${1%.service}"; echo 0 > "$SB/pid-${1%.service}"; fi
case "$cmd" in enable) rm -f "$SB/deshabilitada-${1%.service}" ;; disable) touch "$SB/deshabilitada-${1%.service}" ;; esac
"""),
        ('is-enabled) [ "${DISABLED_UNIT:-}" != "${1%.service}" ]',
         'is-enabled) [ "${DISABLED_UNIT:-}" != "${1%.service}" ] && [ ! -e "$SB/deshabilitada-${1%.service}" ]'),
        ('[ ! -e "$SB/parado-$1" ]', '[ ! -e "$SB/parado-${1%.service}" ]')):
        assert texto.count(viejo) == 1, viejo
        texto = texto.replace(viejo, nuevo)
    _x(doble, texto)
    for nombre in INYECTADAS:
        real = shutil.which(nombre)
        if (sb / "bin" / nombre).exists():
            real = sb / "bin" / f"doble-{nombre}"
            (sb / "bin" / nombre).rename(real)
        for destino, texto in ((nombre, PUERTA), (f"iny-{nombre}", INYECTOR)):
            _x(sb / "bin" / destino, texto.replace("REAL", str(real), 1).replace("NOMBRE", nombre))
    return b


def _orden(b: dict, *args: str, **env: str) -> subprocess.CompletedProcess:
    for f in ("inyecta", "cuenta", "pasos.log"):
        (b["sb"] / f).unlink(missing_ok=True)
    if "inyecta" in env:
        (b["sb"] / "inyecta").write_text(env.pop("inyecta") + "\n", encoding="utf-8")
    con_lector = env.pop("LECTOR", "")
    orden = {"args": ["bash", str(b["wrapper"]), *args], "env": {**b["env"], **env}, "timeout": 120, "check": False,
             "start_new_session": True}
    if not con_lector:
        return subprocess.run(text=True, capture_output=True, **orden)
    # Quien lee es un proceso al que se puede matar ($SB/lector), como la ssh que se corta; lo que le llego, en stdout y stderr.
    with (b["sb"] / "leido").open("wb") as leido:
        lector = subprocess.Popen(["cat"], stdin=subprocess.PIPE, stdout=leido)
        (b["sb"] / "lector").write_text(f"{lector.pid}\n", encoding="utf-8")
        r = subprocess.run(stdout=lector.stdin, stderr=lector.stdin, **orden)
        lector.stdin.close()
        lector.wait(timeout=60)
    texto = (b["sb"] / "leido").read_text(encoding="utf-8")
    return subprocess.CompletedProcess(r.args, r.returncode, texto, texto)


def _pon_fuente(b: dict, sha: str, *, completo: bool = False, repetida: str = "") -> None:
    """La fuente de <sha>, la que GitHub tiene de ese commit; siempre la misma."""
    fuente = b["sb"] / "fuente"
    shutil.rmtree(fuente)
    _arbol(fuente, {"app/api.py": f"# {sha}\n", **({"sql/schema.sql": f"SELECT '{sha}';\n"} if completo else {})})
    if "humo" in b:
        (fuente / "scripts/smoke_test.sh").write_text(b["humo"], encoding="utf-8")
    lineas = []
    for i, (dst, texto) in enumerate(MANIF[sha].items()):
        (fuente / "deploy/140").mkdir(parents=True, exist_ok=True)
        (fuente / f"deploy/140/u{i}").write_text(texto, encoding="utf-8")
        lineas.append(f"deploy/140/u{i} {dst}\n")
    (fuente / "deploy/140/unidades.txt").write_text("".join(lineas) + repetida, encoding="utf-8")
    _tar(fuente, b["sb"] / "github.tgz", "achavezl911-coinanalyze-aaaaaaa")


def _despliega(b: dict, sha: str, *, completo: bool = False, repetida: str = "", entrega: bool = False, **env: str):
    _pon_fuente(b, sha, completo=completo, repetida=repetida)
    # Con entrega, como el workflow: el paquete delante.
    args = [*_entrega(b, sha), sha] if entrega else [sha]
    return _orden(b, "deploy", *args, **{"GH_MAIN": sha, "NUEVO_SHA": sha, **env})


def _sin_lista(b: dict, *shas: str) -> None:
    """Como los puso un envoltorio de antes: ni lo que miden, ni el paquete del que salieron, ni su arbol."""
    for s in shas:
        for f in ("en-disco", "origen.tgz", "sin-comprobar", "arbol"):
            (b["app"] / "releases" / f".{s}.{f}").unlink(missing_ok=True)


def _sin_comprobar(sha: str) -> str:
    """Lo que el desenlace dice del que sigue puesto si lo puso un envoltorio de antes, como los del molde (DSYNC-T, decision 5)."""
    return f"; el release {sha} esta sin comprobar: no hay con que compararlo"


_MOLDE: dict = {}


def _molde() -> dict:
    """El banco con A -> B confirmado, hecho una vez por proceso y sin tocar: cada caso trabaja en su copia."""
    if not _MOLDE:
        raiz = Path(tempfile.mkdtemp(prefix="l24-molde-"))
        atexit.register(shutil.rmtree, raiz, ignore_errors=True)
        b = _banco_abc(raiz / "sb")
        r = _despliega(b, B)
        assert r.returncode == 0, r.stderr[-3000:]
        _coherente(b, B, A)
        _MOLDE.update(b)
    return _MOLDE


def _con_b(tmp_path: Path, humo: str = "", *, smoke_max: int = 30) -> dict:
    """A -> B confirmado: el punto de partida de casi todo. Copia del molde con sus rutas absolutas llevadas al sitio nuevo."""
    m = _molde()
    de, a = str(m["sb"]), str(tmp_path)
    shutil.copytree(de, a, symlinks=True, dirs_exist_ok=True)
    b = {"sb": tmp_path, "app": tmp_path / "opt", "wrapper": tmp_path / m["wrapper"].name,
         "env": {k: v.replace(de, a) for k, v in m["env"].items()}}
    for p in (b["wrapper"], *(tmp_path / "bin").iterdir(), *(tmp_path / "units").rglob("*")):
        if p.is_file() and de in (texto := p.read_text(encoding="utf-8")):
            p.write_text(texto.replace(de, a), encoding="utf-8")
    for p in (tmp_path / "opt/current", *tmp_path.glob("proc/*/cwd")):
        destino = os.readlink(p).replace(de, a)
        p.unlink()
        p.symlink_to(destino)
    texto = b["wrapper"].read_text(encoding="utf-8")
    assert texto.count("\nSMOKE_MAX_WAIT=30\n") == 1
    b["wrapper"].write_text(texto.replace("\nSMOKE_MAX_WAIT=30\n", f"\nSMOKE_MAX_WAIT={smoke_max}\n"), encoding="utf-8")
    if humo:
        b["humo"] = humo
        (tmp_path / "opt/releases" / B / "scripts/smoke_test.sh").write_text(humo, encoding="utf-8")
        # DSYNC: este mide menos que el que puso el envoltorio, y para el seria un release cortado.
        _sin_lista(b, B)
    _coherente(b, B, A)
    return b


def _instaladas(b: dict, sufijo: str = "") -> dict[str, str]:
    u = b["sb"] / "units"
    return {d: (u / (d + sufijo)).read_text(encoding="utf-8") for d in NOMBRES if (u / (d + sufijo)).exists()}


def _estado(b: dict) -> dict:
    return json.loads((b["sb"] / "deployment.json").read_text(encoding="utf-8"))


def _coherente(b: dict, activo: str, anterior: str, *, fuera: tuple[str, ...] = (), cerrada: bool = True) -> None:
    """Enlace, unidades, .prev y deployment.json dicen «activo, y antes, anterior»; no queda nada a medias, y ningun
    proceso corre de un release de `fuera`."""
    sb = b["sb"]
    log = _log(b, "log/deploy.log")[-2500:]
    assert _current(b) == activo, log
    assert _instaladas(b) == PUESTO[activo], log
    cambian = {d: t for d, t in PUESTO[anterior].items() if PUESTO[activo].get(d) != t}
    assert _instaladas(b, ".prev") == cambian, log
    assert (_estado(b)["commit"], _estado(b)["previous_commit"]) == (activo, anterior), log
    restos = [p.name for p in sb.iterdir() if re.search(r"en-curso|\.nuevo$", p.name)]
    restos += [str(p) for p in (sb / "units").rglob("*") if re.search(r"\.(new|prev-confirmada|swap)$", p.name)]
    restos += [p.name for p in (sb / "opt").iterdir() if p.name == "current.new"]
    assert restos == [] or not cerrada, log
    corren = {u: Path(os.readlink(sb / "proc" / (sb / f"pid-{u}").read_text().strip() / "cwd")).name
              for u in (*SERVICIOS, *PARTOF) if (sb / f"pid-{u}").read_text().strip() != "0"}
    # Tambien los colectores que el smoke no mira: uno parado tras un «OK» pierde datos que nadie puede volver a pedir.
    assert set(corren) == {*SERVICIOS, *PARTOF} and corren["coinalyze-api"] == activo, (corren, log)
    assert not set(corren.values()) & set(fuera), (corren, log)


def _vuelve(b: dict, a: str) -> None:
    r = _orden(b, "rollback")
    assert r.returncode == 0 and f"ROLLBACK_OK to {a}" in r.stdout, r.stderr[-3000:]


def _parada(b: dict, unidad: str) -> bool:
    return (b["sb"] / f"parado-{unidad.removesuffix('.service')}").exists()


def _habilitada(b: dict, unidad: str) -> bool:
    return not (b["sb"] / f"deshabilitada-{unidad.removesuffix('.service')}").exists()


def _pasos(b: dict) -> list[str]:
    return _log(b, "pasos.log").splitlines()


# --- cada paso, uno a uno -------------------------------------------------------------------------------------------
TODOS = bool(os.environ.get("L24_TODOS"))  # todos los pasos (50 + 65), y el kill tambien antes de cada uno
# Lo que el camino completo tiene de suyo, o en otro orden que el parcial (cambia el enlace ANTES que las unidades).
DEL_COMPLETO = re.compile(r"systemctl (stop|start|is-active|is-enabled|daemon-reload)|psql|mv -Tf|mv -fT -- U.new U$|mv .* deployment.json$")


def _clase(paso: str) -> str:
    """El paso sin rutas, sha ni nombre de unidad: lo que se hace, no sobre cual."""
    paso = re.sub(r"\S*/", "", re.sub(r"[bcd]{40}", "SHA", paso))
    paso = re.sub(r"(coinalyze-\w+(\.service|\.timer)?|10-restart\.conf)(?=\.new|\.prev|\s|$)", "U", paso)
    return re.sub(r"\bu\d\b", "uN", re.sub(r"(?<=json)\.\w{6}(?= |$)|\.\d+\.sql", "", paso))


def _elige(pasos: list[str], completo: bool) -> list[int]:
    """Los pasos a probar (n.º de llamada, desde 1): el ultimo de cada clase, con mas cosas ya cambiadas detras."""
    if TODOS:
        return list(range(1, len(pasos) + 1))
    clases = {_clase(p): i for i, p in enumerate(pasos, 1)}
    return sorted(i for c, i in clases.items() if not completo or DEL_COMPLETO.match(c))


_ENSAYO: dict[bool, list[str]] = {}  # los pasos de C por camino: se ensaya una vez por proceso


def _para_cada_paso(b: dict, copia: Path, completo: bool, parte: int):
    """Ensaya C entero para enumerar los pasos y devuelve el banco como estaba antes de cada uno."""
    shutil.copytree(b["sb"], copia, symlinks=True)

    def repon():
        shutil.rmtree(b["sb"])
        shutil.copytree(copia, b["sb"], symlinks=True)

    if completo not in _ENSAYO:
        r = _despliega(b, C, completo=completo, inyecta="falla 0")
        assert r.returncode == 0, r.stderr[-3000:]
        _coherente(b, C, B)
        _ENSAYO[completo] = _pasos(b)
    pasos = _ENSAYO[completo]
    texto = "\n".join(pasos)
    for hito in ("transicion-en-curso", f"{OF}.prev-confirmada", f"{OF}.new", "daemon-reload", "mv -Tf", "deployment.json",
                 "unidades-cambiadas.txt", *(("stop ", "psql", "systemctl start") if completo else ("systemctl restart",))):
        assert hito in texto, (hito, texto)
    for n in _elige(pasos, completo)[parte::PARTES[completo]]:
        repon()
        yield n, pasos[n - 1]


PARTES = {False: 6, True: 3}  # para repartirlos entre los obreros de xdist
CASOS = [pytest.param(c, p, id=f"{'completo' if c else 'parcial'}-{p}") for c, n in PARTES.items() for p in range(n)]


@pytest.mark.parametrize("completo,parte", CASOS)
def test_c_falla_en_cada_paso_y_despues_un_rollback(tmp_path, completo, parte):
    b = _con_b(tmp_path / "sb", HUMO)
    fallos = 0
    for n, paso in _para_cada_paso(b, tmp_path / "copia", completo, parte):
        r = _despliega(b, C, completo=completo, inyecta=f"falla {n}")
        assert len(_pasos(b)) >= n, (n, paso, r.stderr[-1500:])
        assert _resultado(b)["candidato"] == C, (n, paso, "el desenlace que se lee es el de otra orden")
        try:
            if r.returncode == 0:  # el paso no decide (limpieza, poda, base), o cayo ya confirmado y lo cierra la siguiente
                _coherente(b, C, B, cerrada="confirmada pero sin cerrar" not in r.stderr)
                _vuelve(b, B)
                _coherente(b, B, C)
                continue
            fallos += 1
            _coherente(b, B, A, fuera=(C,))
            assert _resultado(b)["resultado"] == "revertido"
            _vuelve(b, A)
            _coherente(b, A, B, fuera=(B, C))
            if TODOS:
                _vuelve(b, B)
                _coherente(b, B, A, fuera=(C,))
        except AssertionError as e:
            raise AssertionError(f"paso {n}: {paso}\n{e}") from e
    assert fallos >= 2


@pytest.mark.parametrize("cuando", ["antes", "despues"] if TODOS else ["despues"])
@pytest.mark.parametrize("completo,parte", CASOS)
def test_kill_9_en_cada_paso_y_despues_otro_despliegue(tmp_path, completo, cuando, parte):
    b = _con_b(tmp_path / "sb", HUMO)
    for n, paso in _para_cada_paso(b, tmp_path / "copia", completo, parte):
        r = _despliega(b, C, completo=completo, inyecta=f"{cuando} {n}")
        assert r.returncode == -9, (n, paso, r.returncode, r.stderr[-1500:])
        ya = _current(b) == C and _estado(b)["commit"] == C  # murio despues de confirmar
        if "transicion-en-curso.txt.nuevo" not in paso:  # ahi aun no se ha tocado nada
            dice = json.loads((b["sb"] / "ultimo-despliegue.json").read_text(encoding="utf-8"))
            assert dice["candidato"] == C and dice["resultado"] in ("en-curso", *(["ok"] if ya else [])), (n, paso, dice)
        r = _despliega(b, C, completo=completo)
        try:
            assert r.returncode == (17 if ya else 0), r.stderr[-3000:]
            _coherente(b, C, B)
            if TODOS:
                _vuelve(b, B)
                _coherente(b, B, C, fuera=(C,))
        except AssertionError as e:
            raise AssertionError(f"kill {cuando} del paso {n}: {paso}\n{e}") from e


def _orden_que_no_pasa(b: dict, orden: str, **env: str) -> subprocess.CompletedProcess:
    """C por el camino parcial o el completo, o la vuelta a A: el destino no pasa el humo y la guarda recupera B."""
    if orden == "rollback":
        return _orden(b, "rollback", VENENO=A, **env)
    return _despliega(b, C, completo=orden == "completo", VENENO=C, **env)


@pytest.mark.parametrize("orden,parte,partes", [("parcial", 0, 2), ("parcial", 1, 2), ("completo", 0, 1), ("rollback", 0, 2),
                                                ("rollback", 1, 2)])
def test_la_recuperacion_de_la_guarda_falla_en_cada_paso(tmp_path, orden, parte, partes):
    """El fallo cae cuando la guarda ya esta volviendo a B. O vuelve entera, o dice «critico» y la siguiente orden lo arregla."""
    b = _con_b(tmp_path / "sb", HUMO)
    shutil.copytree(b["sb"], tmp_path / "copia", symlinks=True)
    assert _orden_que_no_pasa(b, orden, inyecta="falla 0").returncode in (10, 13)
    _coherente(b, B, A)
    pasos = _pasos(b)
    desde = max(i for i, p in enumerate(pasos, 1) if re.match(rf"ln -sfn \S*/{B} ", p))
    assert any(p.startswith("awk ") for p in pasos[desde:]), pasos
    clases = {_clase(p): i for i, p in enumerate(pasos, 1)
              if i >= desde and (orden != "completo" or DEL_COMPLETO.match(_clase(p)) or p.startswith("awk "))}
    for n in (range(desde, len(pasos) + 1) if TODOS else sorted(clases.values()))[parte::partes]:
        shutil.rmtree(b["sb"])
        shutil.copytree(tmp_path / "copia", b["sb"], symlinks=True)
        r = _orden_que_no_pasa(b, orden, inyecta=f"falla {n}")
        try:
            assert len(_pasos(b)) >= n and r.returncode in (10, 13), r.stderr[-1500:]
            if "WARNING: could not write" not in r.stderr:
                if _resultado(b)["resultado"] == "revertido":
                    _coherente(b, B, A, fuera=(C,))
                    if not TODOS:
                        continue  # el estado de partida, entero: volver desde ahi ya lo prueban los demas
                else:
                    assert "CRITICAL: " in r.stderr and f"automatic recovery to {B} OK" not in r.stderr
            destino = _estado(b)["previous_commit"]
            _vuelve(b, destino)
            _coherente(b, *((A, B) if destino == A else (B, A)), fuera=(C,))
        except AssertionError as e:
            raise AssertionError(f"paso {n} de {len(pasos)}: {pasos[n - 1]}\n{e}") from e


def _sin_awk(b: dict) -> None:
    """awk no existe: un PATH con todo lo demas."""
    todo = b["sb"] / "sin-awk"
    todo.mkdir()
    for d in ("/usr/bin", "/bin", "/usr/sbin", "/sbin"):
        for p in Path(d).iterdir():
            if "awk" not in p.name and not (todo / p.name).is_symlink():
                (todo / p.name).symlink_to(p)
    (b["sb"] / "bin/awk").unlink()
    b["env"]["PATH"] = f"{b['sb'] / 'bin'}:{todo}"
    assert shutil.which("awk", path=b["env"]["PATH"]) is None and shutil.which("cp", path=str(todo))


@pytest.mark.parametrize("modo", ["falla", "mata", "ausente"])
@pytest.mark.parametrize("orden", ["parcial", "completo", "rollback", "siguiente"])
def test_awk_que_no_contesta_no_borra_la_unica_copia_buena(tmp_path, orden, modo):
    """rc 1, 137 y 127: «no se pudo mirar si estaba anotada» no es «no estaba»."""
    b = _con_b(tmp_path / "sb", HUMO)
    path = b["env"]["PATH"]
    if orden == "siguiente":  # la recuperacion la hace la orden que viene detras de un kill -9
        assert _despliega(b, C, inyecta="despues casa mv -Tf *").returncode == -9
    if modo == "ausente":
        _sin_awk(b)
    env = {} if modo == "ausente" else {"inyecta": f"{modo} casa awk *"}
    r = _orden(b, "rollback", **env) if orden == "siguiente" else _orden_que_no_pasa(b, orden, **env)
    ultima = EX if orden == "rollback" else OF
    assert MANIF[B][ultima] in (_instaladas(b).get(ultima), _instaladas(b, ".prev").get(ultima)), "la unidad de B, perdida"
    assert r.returncode == {"rollback": 13, "siguiente": 11}.get(orden, 10), r.stderr[-2000:]
    rc = {"falla": 1, "mata": 137, "ausente": 127}[modo]
    assert f"no se sabe si {ultima} llego a anotarse (awk rc={rc}): su .prev no se toca" in _resultado(b)["motivo"]
    assert _resultado(b)["resultado"] == "critico" and "automatic recovery" not in r.stderr
    assert _instaladas(b, ".prev")[ultima] == MANIF[B][ultima], "la unica copia buena de la unidad de B"
    # Con awk otra vez, la siguiente orden termina la vuelta.
    if modo == "ausente":
        b["env"]["PATH"] = path
    _vuelve(b, A)
    _coherente(b, A, B, fuera=(C,))


# --- «no se pudo preguntar» no es «no» ------------------------------------------------------------------------------
def _parchea(b: dict, antes: str, despues: str) -> str:
    texto = b["wrapper"].read_text(encoding="utf-8")
    assert texto.count(antes) == 1, (texto.count(antes), antes)
    _x(b["wrapper"], texto.replace(antes, despues))
    return texto


@pytest.mark.parametrize("vez", [1, 2])
@pytest.mark.parametrize("orden", ["parcial", "rollback", "pasa"])
def test_un_lector_muerto_no_es_una_lista_vacia(tmp_path, orden, vez):
    """Muere quien lee el juego confirmado, la primera vez o la segunda: ni se pisa un .prev ni se dice que no habia nada."""
    b = _con_b(tmp_path / "sb", HUMO)
    sano = _parchea(b, "\nunits_confirmed(){\n", """
units_confirmed(){
  echo x >> "$SB/lecturas"; [ "$(grep -c x "$SB/lecturas")" != "$MUERE" ] || kill -9 "$BASHPID"
""")
    r = _despliega(b, C, MUERE=str(vez)) if orden == "pasa" else _orden_que_no_pasa(b, orden, MUERE=str(vez))
    ya = orden == "pasa" and vez == 2  # la segunda lectura es ya la de cerrar, con deployment.json escrito
    assert r.returncode in ((0,) if ya else (10, 13, 18)), r.stderr[-2000:]
    assert not ya or "confirmada pero sin cerrar" in r.stderr
    assert "no se pudo leer" in r.stderr and "unidades-cambiadas.txt" in r.stderr and "nothing to restore" not in r.stderr
    _x(b["wrapper"], sano)
    _vuelve(b, B if ya else A)
    _coherente(b, *((B, C) if ya else (A, B)), fuera=(C,))


def test_si_systemd_no_dice_de_que_release_corre_una_unidad_no_se_poda(tmp_path):
    b = _con_b(tmp_path / "sb", HUMO)
    _parchea(b, "\nKEEP_RELEASES=5\n", "\nKEEP_RELEASES=1\n")
    r = _despliega(b, C, inyecta="falla casa systemctl show *coinalyze-orderflow")
    assert r.returncode == 0, r.stderr[-2000:]
    assert "systemd no dice si coinalyze-orderflow corre -> stop all" in r.stderr, "sin saberlo, el plan es el completo"
    assert "prune skipped: cannot tell which release running coinalyze-orderflow executes" in r.stderr
    assert (b["app"] / "releases" / B).is_dir() and (b["app"] / "releases" / A).is_dir()


def test_medio_esquema_no_se_aplica(tmp_path):
    b = _con_b(tmp_path / "sb", HUMO)
    _x(b["sb"] / "bin/install", '#!/bin/sh\nfor d; do :; done\nprintf SEL > "$d"\necho "$d" > "$SB/copia"\nexit 1\n')
    r = _despliega(b, C, completo=True)
    assert r.returncode == 6 and "schema applied" not in r.stderr, r.stderr[-2000:]
    assert " -f " not in _log(b, "psql.log") and not Path(_log(b, "copia").strip()).exists()
    _coherente(b, B, A, fuera=(C,))


@pytest.mark.parametrize("siguiente", ["rollback", "deploy"])
def test_si_no_se_sabe_si_estaba_confirmada_no_se_deshace(tmp_path, siguiente):
    """Muere entre escribir deployment.json y cerrar; base64, que dice si ya decia lo mismo antes, no contesta."""
    b = _con_b(tmp_path / "sb", HUMO)
    assert _despliega(b, C, inyecta="despues casa mv *deployment.json").returncode == -9
    r = _orden(b, *((siguiente, B) if siguiente == "deploy" else (siguiente,)), inyecta="falla casa base64 *")
    assert r.returncode == 11 and "no se pudo saber si la transicion" in r.stderr, r.stderr[-2000:]
    assert _current(b) == C and _instaladas(b) == PUESTO[C] and _estado(b)["commit"] == C
    _vuelve(b, B)
    _coherente(b, B, C, fuera=(C,))


def test_si_no_se_lee_current_no_se_reconstruye_el_release_que_corre(tmp_path):
    b = _con_b(tmp_path / "sb", HUMO)
    r = _despliega(b, B, inyecta="falla casa readlink -f *current")
    assert r.returncode == 11 and "nada se ha tocado" in r.stderr
    _coherente(b, B, A)
    assert _despliega(b, B).returncode == 17


@pytest.mark.parametrize("respuesta,rc", [("rc 0", 0), ("rc 1", 1), ("rc 3", 1), ("rc 1 con error", 2), ("rc 4", 2), ("rc 137", 2),
                                          ("ausente", 2)])
def test_lo_que_contesta_systemd(tmp_path, respuesta, rc):
    texto = (Path(__file__).resolve().parents[1] / "deploy/140/deploy-coinalyze").read_text(encoding="utf-8")
    funcion = re.search(r"^unidad_esta\(\)\{\n.*?^\}$", texto, flags=re.M | re.S).group(0)
    error = "echo 'Failed to connect to bus: No such file or directory' >&2;" if "error" in respuesta else ""
    doble = "" if respuesta == "ausente" else f"systemctl(){{ {error} return {respuesta.split()[1]}; }}"
    r = subprocess.run(["/bin/bash", "-c", f"{doble}\n{funcion}\nunidad_esta is-active --quiet x"], check=False, capture_output=True,
                       env={"PATH": str(tmp_path)})
    assert r.returncode == rc, (r.returncode, r.stderr)


@pytest.mark.parametrize("patron,destino", [
    (f"cp * *{OF}.prev", A), ("mv -Tf *", A), (f"mv *{OF}.new *", A), ("systemctl restart*", A), ("mv *deployment.json", B),
])
def test_kill_9_y_despues_un_rollback_va_adonde_dice_deployment_json(tmp_path, patron, destino):
    b = _con_b(tmp_path, HUMO)
    assert _despliega(b, C, inyecta=f"despues casa {patron}").returncode == -9
    assert _estado(b)["previous_commit"] == destino
    _vuelve(b, destino)
    _coherente(b, *((A, B) if destino == A else (B, C)), fuera=(C,))


@pytest.mark.parametrize("patron", [f"cp * *{OF}.prev", f"mv *{OF}.new *", "mv -Tf *", "systemctl restart*", "rm *extra.service",
                                    "systemctl disable --now *"])
def test_kill_9_en_un_rollback_y_otro_rollback(tmp_path, patron):
    b = _con_b(tmp_path, HUMO)
    assert _orden(b, "rollback", inyecta=f"despues casa {patron}").returncode == -9
    assert _estado(b)["commit"] == B
    r = _orden(b, "status")
    assert f"transicion sin cerrar (la siguiente orden la cierra): de {B} a {A}" in r.stdout
    _vuelve(b, A)
    _coherente(b, A, B, fuera=(B,))
    assert _parada(b, EX) and _retiradas(b) == [f"{EX} retirada-habilitada-activa"]


def test_kill_9_mientras_la_guarda_recupera(tmp_path):
    """C no pasa el humo, la guarda empieza a volver y la matan a mitad de las unidades."""
    b = _con_b(tmp_path, smoke_max=1)
    r = _despliega(b, C, ESCENA="muerto", inyecta=f"despues casa mv -f *{OF}.prev *{OF}")
    assert r.returncode == -9 and "restoring previous release" in r.stderr
    r = _orden(b, "rollback")
    assert r.returncode == 0, r.stderr[-3000:]
    _coherente(b, A, B, fuera=(B, C))


@pytest.mark.parametrize("orden", ["deploy", "rollback"])
def test_kill_9_a_mitad_de_la_copia_previa(tmp_path, orden):
    """El .prev se queda con 3 bytes: si la unidad constara ya como cambiada, la vuelta pondria eso en su sitio."""
    b = _con_b(tmp_path, HUMO)
    cp = b["sb"] / "bin/cp"
    sano = cp.read_text(encoding="utf-8")
    _x(cp, f"""#!/usr/bin/env bash
case "$*" in "-a "*{OF}.prev) head -c 3 "$2" > "$3"; kill -9 0 ;; esac
exec {shutil.which("cp")} "$@"
""")
    r = _despliega(b, C) if orden == "deploy" else _orden(b, "rollback")
    assert r.returncode == -9
    _x(cp, sano)
    _vuelve(b, A)
    _coherente(b, A, B, fuera=(C,))


def test_kill_9_mientras_la_guarda_repone_los_prev(tmp_path):
    """El primer .prev del juego confirmado ya esta en su sitio: repetir la vuelta no puede tomarlo por uno del candidato."""
    b = _con_b(tmp_path, smoke_max=1)
    r = _despliega(b, C, ESCENA="muerto", inyecta="despues casa mv -f *.prev-confirmada *.prev")
    assert r.returncode == -9
    _vuelve(b, A)
    _coherente(b, A, B, fuera=(B, C))


def test_dos_rollbacks_seguidos_van_y_vuelven(tmp_path):
    b = _con_b(tmp_path, HUMO)
    assert _despliega(b, C).returncode == 0
    for activo, anterior in ((B, C), (C, B), (B, C)):
        _vuelve(b, activo)
        _coherente(b, activo, anterior, fuera=(anterior,))


# --- Z5-29: la copia previa -----------------------------------------------------------------------------------------
@pytest.mark.parametrize("modo", ["parte", "trunca", "falla"])
@pytest.mark.parametrize("unidad,sha", [(OF, C), (LI, B)], ids=["primera", "segunda"])
def test_sin_copia_previa_no_se_cambia_nada_y_se_dice_por_que(tmp_path, unidad, sha, modo):
    """Disco lleno al respaldar: cp deja medio fichero (con rc 1, o con rc 0 y lo caza cmp)."""
    b = _con_b(tmp_path, HUMO) if sha == C else _banco_abc(tmp_path)
    antes, prev, efectos = _instaladas(b), _instaladas(b, ".prev"), _efectos(b)
    r = _despliega(b, sha, inyecta=f"{modo} casa cp * *{unidad}.prev")
    assert r.returncode == 18, r.stderr[-3000:]
    assert (_instaladas(b), _instaladas(b, ".prev")) == (antes, prev)
    assert _efectos(b) == efectos, "nada se reinicia: ningun proceso llego a cambiar"
    res = _resultado(b)
    assert res["resultado"] == "revertido"
    assert res["motivo"] == f"unidades: no se pudo respaldar {unidad}: la instalada sigue como estaba" + _sin_comprobar(_current(b))
    if sha == C:
        _coherente(b, B, A, fuera=(C,))


def test_disco_lleno_tambien_para_el_registro_no_pierde_el_motivo(tmp_path):
    b = _con_b(tmp_path)
    _x(b["sb"] / "bin" / "tee", '#!/bin/sh\ncat\n[ ! -f "$SB/cuenta" ]\n')
    r = _despliega(b, C, inyecta=f"parte casa cp * *{OF}.prev")
    assert r.returncode == 18
    assert _resultado(b)["motivo"].startswith(f"unidades: no se pudo respaldar {OF}")
    _coherente(b, B, A, fuera=(C,))


def test_una_unidad_que_no_existia_no_es_una_que_no_se_pudo_copiar(tmp_path):
    b = _con_b(tmp_path)
    r = _despliega(b, C)
    assert r.returncode == 0, r.stderr[-2000:]
    lista = (b["sb"] / "unidades-cambiadas.txt").read_text(encoding="utf-8").splitlines()
    assert lista == [f"{OF} prev", f"{NT} nueva", f"{DI} nueva"]
    # Si la copia de una que SI existia desaparece, el rollback no la toma por nueva ni la retira: se niega.
    (b["sb"] / "units" / f"{OF}.prev").unlink()
    efectos = _efectos(b)
    r = _orden(b, "rollback")
    assert r.returncode == 13 and "ROLLBACK_OK" not in r.stdout
    assert f"falta {OF}.prev" in _resultado(b)["motivo"]
    assert _instaladas(b) == PUESTO[C] and _current(b) == C and _estado(b)["commit"] == C and _efectos(b) == efectos


def test_un_destino_repetido_en_el_manifiesto_se_niega_antes_de_tocar_nada(tmp_path):
    b = _con_b(tmp_path)
    r = _despliega(b, C, repetida=f"deploy/140/u1 {OF}\n")
    assert r.returncode == 4 and f"repite {OF}" in r.stderr
    _coherente(b, B, A)


# --- Z5-05: el juego confirmado -------------------------------------------------------------------------------------
@pytest.mark.parametrize("completo", [False, True], ids=["parcial", "completo"])
@pytest.mark.parametrize("veces", [1, 2])
def test_c_no_pasa_el_humo_y_el_rollback_manual_deja_las_unidades_de_a(tmp_path, completo, veces):
    b = _con_b(tmp_path, smoke_max=1)
    for _ in range(veces):  # repetido: el segundo fallo tampoco pisa el juego de A
        r = _despliega(b, C, completo=completo, ESCENA="muerto")
        assert r.returncode == 10, r.stderr[-2000:]
        _coherente(b, B, A, fuera=(C,))
    # La que estrenaba C: fuera de systemd, declarada y sin borrar.
    assert f"disable --now {NT}" in _log(b, "systemctl.log").splitlines() and _parada(b, NT)
    assert f"units: {NT} no existia antes -> parada, deshabilitada" in _log(b, "log/deploy.log")
    assert _instaladas(b, ".retirada") == {NT: MANIF[C][NT], DI: MANIF[C][DI]}
    _vuelve(b, A)
    _coherente(b, A, B, fuera=(B, C))


def _retiradas(b: dict) -> list[str]:
    return _log(b, "unidades-retiradas.txt").splitlines()


def _pon(b: dict, habilitada: bool, activa: bool, *, del_despliegue: bool = False) -> None:
    """Deja EX (la que estreno B) en uno de sus cuatro estados; con del_despliegue, es de las que el envoltorio arranca."""
    sb, u = b["sb"], EX.removesuffix(".service")
    for nombre, puesto in ((f"deshabilitada-{u}", not habilitada), (f"parado-{u}", not activa)):
        (sb / nombre).touch() if puesto else (sb / nombre).unlink(missing_ok=True)
    if del_despliegue:
        _parchea(b, "coinalyze-bot coinalyze-derivados)\n", f"coinalyze-bot coinalyze-derivados {u})\n")
        _parchea(b, "=app.derivados\n", f"=app.derivados [{u}]=app.derivados\n")


ESTADOS = [pytest.param(h, a, id=f"{'habilitada' if h else 'sin-habilitar'}-{'corre' if a else 'parada'}")
           for h in (True, False) for a in (True, False)]


@pytest.mark.parametrize("vuelta", ["parcial", "completo", "rollback"])
@pytest.mark.parametrize("del_despliegue", [False, True], ids=["aparte", "del-despliegue"])
@pytest.mark.parametrize("habilitada,activa", ESTADOS)
def test_la_que_un_rollback_retira_se_para_y_vuelve_como_estaba(tmp_path, habilitada, activa, del_despliegue, vuelta):
    b = _con_b(tmp_path / "sb", HUMO)
    u = EX.removesuffix(".service")
    log = _log(b, "systemctl.log").splitlines()
    assert not [x for x in log if x in (f"enable {EX}", f"start {EX}", f"restart {EX}")], "la que nadie tenia: como siempre"
    _pon(b, habilitada, activa, del_despliegue=del_despliegue)
    estado = "retirada" + "-habilitada" * habilitada + "-activa" * activa
    r = _orden(b, "rollback")
    assert r.returncode == 0, r.stderr[-2000:]
    _coherente(b, A, B)
    assert f"disable --now {EX}" in _log(b, "systemctl.log").splitlines() and _parada(b, EX) and not _habilitada(b, EX)
    assert f"units: {EX} no existe en el release anterior -> parada, deshabilitada" in r.stderr
    assert f"queda en {EX}.prev" in r.stderr and "sigue corriendo" not in r.stderr
    assert _retiradas(b) == [f"{EX} {estado}"]
    antes = A
    if vuelta == "parcial":  # entre medias, un release que tampoco la trae: su estado no se pierde
        r = _despliega(b, E)
        assert r.returncode == 0 and not (b["sb"] / "units" / f"{EX}.prev").exists(), r.stderr[-2000:]
        assert _retiradas(b) == [f"{EX} {estado}"]
        antes = E
    r = _orden(b, "rollback") if vuelta == "rollback" else _despliega(b, B, completo=vuelta == "completo")
    assert r.returncode == 0, r.stderr[-2000:]
    _coherente(b, B, antes)
    assert (_habilitada(b, EX), not _parada(b, EX)) == (habilitada, activa)
    dice = f"{'habilitada' if habilitada else 'sin habilitar'} y {'en marcha' if activa else 'parada'}"
    assert 0 < r.stderr.find(f"units: {EX} vuelve como estaba al retirarla un rollback: {dice}") < r.stderr.find("smoke OK")
    if activa:  # con el codigo del release que vuelve, no con el de antes de cambiar current
        pid = _log(b, f"pid-{u}").strip()
        assert Path(os.readlink(b["sb"] / "proc" / pid / "cwd")).name == B
    assert (u in _resultado(b)["reiniciadas"]) == activa
    assert _retiradas(b) == []
    if vuelta != "rollback" and habilitada and activa:  # y otra vez: el estado es el de ahora
        _pon(b, False, True)
        _vuelve(b, antes)
        assert _retiradas(b) == [f"{EX} retirada-activa"]


@pytest.mark.parametrize("como", ["humo", "enable", "restart", "kill"])
def test_si_el_despliegue_que_la_trae_no_llega_a_ok_el_siguiente_aun_sabe_como_estaba(tmp_path, como):
    b = _con_b(tmp_path / "sb", HUMO)
    _vuelve(b, A)
    env = {"humo": {"VENENO": B}, "enable": {"inyecta": f"falla casa systemctl enable {EX}"},
           "restart": {"inyecta": f"falla casa systemctl restart {EX}"},
           "kill": {"inyecta": f"despues casa systemctl restart {EX}"}}[como]
    r = _despliega(b, B, **env)
    assert r.returncode == {"humo": 10, "kill": -9}.get(como, 18), r.stderr[-2000:]
    if como != "kill":
        _coherente(b, A, B)
        assert _parada(b, EX) and _resultado(b)["resultado"] == "revertido"
        if como != "humo":
            assert f"{EX} " in _resultado(b)["motivo"] and "del rollback que la retiro" in _resultado(b)["motivo"]
    assert _retiradas(b) == [f"{EX} retirada-habilitada-activa"]
    r = _despliega(b, B)
    assert r.returncode == 0, r.stderr[-2000:]
    _coherente(b, B, A)
    assert _habilitada(b, EX) and not _parada(b, EX) and _retiradas(b) == []


@pytest.mark.parametrize("pregunta", ["is-enabled", "is-active"])
def test_si_no_se_sabe_como_esta_no_se_retira(tmp_path, pregunta):
    b = _con_b(tmp_path / "sb", HUMO)
    r = _orden(b, "rollback", inyecta=f"falla casa systemctl {pregunta}*{EX}")
    assert r.returncode == 13 and f"systemd no dice si {EX}" in _resultado(b)["motivo"], r.stderr[-2000:]
    _coherente(b, B, A)
    assert _habilitada(b, EX) and not _parada(b, EX) and _retiradas(b) == []


@pytest.mark.parametrize("tipo,cuenta", [("simple", True), ("oneshot", False)])
def test_una_que_esta_entre_dos_reintentos_cuenta_como_en_marcha(tmp_path, tipo, cuenta):
    b = _con_b(tmp_path / "sb", HUMO)
    doble = b["sb"] / "bin/doble-systemctl"
    _x(doble, doble.read_text(encoding="utf-8").replace("\n", f"""
[ "$*" != "is-active {EX}" ] || {{ echo activating; exit 3; }}
""", 1))
    # DSYNC: instalada y en su release (extra es la cuarta de B); solo instalada, la orden la repondria antes de nada.
    for f in (b["sb"] / "units" / EX, b["app"] / "releases" / B / "deploy/140/u3"):
        f.write_text(f"[Service]\nType={tipo}\n", encoding="utf-8")
    assert _orden(b, "rollback").returncode == 0
    assert _retiradas(b) == [f"{EX} retirada-habilitada" + "-activa" * cuenta]


def test_una_que_no_se_deja_parar_consta_en_el_desenlace(tmp_path):
    b = _con_b(tmp_path / "sb", HUMO)
    r = _orden(b, "rollback", inyecta=f"falla casa systemctl disable --now {EX}")
    assert r.returncode == 0, r.stderr[-2000:]
    assert f"{EX} puede seguir corriendo" in _resultado(b)["motivo"] and _resultado(b)["resultado"] == "ok"
    _coherente(b, A, B)


def test_una_unidad_que_tapaba_a_la_del_sistema_se_aparta_sin_deshabilitarla(tmp_path):
    b = _con_b(tmp_path)
    (b["sb"] / "so").mkdir()
    (b["sb"] / "so" / EX).write_text("la del sistema\n", encoding="utf-8")
    texto = b["wrapper"].read_text(encoding="utf-8")
    assert texto.count("\nUNIT_DIR_SO=/usr/lib/systemd/system ") == 1
    _x(b["wrapper"], texto.replace("\nUNIT_DIR_SO=/usr/lib/systemd/system ", f"\nUNIT_DIR_SO={b['sb'] / 'so'} "))
    _vuelve(b, A)
    _coherente(b, A, B)
    assert not [x for x in _log(b, "systemctl.log").splitlines() if x.startswith("disable")]
    assert not _parada(b, EX) and f"{EX} sigue corriendo: es la del sistema operativo" in _log(b, "log/deploy.log")
    assert "sigue corriendo" not in _resultado(b)["motivo"]


def test_un_rollback_cuyo_destino_no_pasa_el_humo_vuelve_entero(tmp_path):
    b = _con_b(tmp_path, smoke_max=1)
    estado = (b["sb"] / "deployment.json").read_bytes()
    for _ in range(2):
        r = _orden(b, "rollback", ESCENA="muerto")
        assert r.returncode == 13 and "ROLLBACK_OK" not in r.stdout
        _coherente(b, B, A, fuera=(A,))
        assert (b["sb"] / "deployment.json").read_bytes() == estado
        assert _resultado(b)["motivo"].startswith(f"rollback target {A} failed smoke: ")
        assert _habilitada(b, EX) and not _parada(b, EX) and _retiradas(b) == []
    orden = _log(b, "systemctl.log").splitlines()
    assert (orden.count(f"enable {EX}"), orden.count(f"start {EX}")) == (2, 2), "la que se habia parado y deshabilitado para A"
    _vuelve(b, A)
    _coherente(b, A, B, fuera=(B,))


def test_un_juego_escrito_por_el_envoltorio_anterior_se_entiende(tmp_path):
    """El primer rollback tras reinstalar: la lista de 140 trae solo nombres, sin estado."""
    b = _con_b(tmp_path)
    f = b["sb"] / "unidades-cambiadas.txt"
    f.write_text("".join(x.split()[0] + "\n" for x in f.read_text(encoding="utf-8").splitlines()), encoding="utf-8")
    _vuelve(b, A)
    _coherente(b, A, B)
    f.write_text("".join(x.split()[0] + "\n" for x in f.read_text(encoding="utf-8").splitlines()), encoding="utf-8")
    _vuelve(b, B)
    _coherente(b, B, A)


# --- Z5-06 y deployment.json ----------------------------------------------------------------------------------------
@pytest.mark.parametrize("modo", ["falla", "nada"])  # nada: mv dice 0 y no cambia el enlace
def test_un_rollback_que_no_cambia_el_enlace_no_dice_exito(tmp_path, modo):
    b = _con_b(tmp_path)
    estado, efectos = (b["sb"] / "deployment.json").read_bytes(), _efectos(b)
    r = _orden(b, "rollback", inyecta=f"{modo} casa mv -Tf *")
    assert r.returncode == 13 and "ROLLBACK_OK" not in r.stdout, r.stderr[-2000:]
    assert (b["sb"] / "deployment.json").read_bytes() == estado
    assert _efectos(b) == efectos, "si current no se movio no hay nada que reiniciar"
    res = _resultado(b)
    assert (res["resultado"], res["motivo"]) == ("revertido", f"rollback: current no se pudo poner en {A}")
    if modo == "falla":
        _coherente(b, B, A)


def test_deployment_json_que_no_se_puede_escribir_revierte_y_queda_entero(tmp_path):
    b = _con_b(tmp_path)
    estado = (b["sb"] / "deployment.json").read_bytes()
    for args, rc in ((None, 12), (("rollback",), 13)):
        inyecta = "falla casa mv *deployment.json"
        r = _orden(b, *args, inyecta=inyecta) if args else _despliega(b, C, inyecta=inyecta)
        assert r.returncode == rc, r.stderr[-2000:]
        assert (b["sb"] / "deployment.json").read_bytes() == estado
        assert _resultado(b)["motivo"] == "deployment.json no se pudo escribir"
        _coherente(b, B, A, fuera=(C,))


def test_si_current_ya_no_esta_en_el_candidato_no_se_confirma(tmp_path):
    """Algo mueve current entre el cambio y la confirmacion: deployment.json no dice C, y se vuelve a B."""
    b = _con_b(tmp_path)
    estado = (b["sb"] / "deployment.json").read_bytes()
    mueve = """
if [ "$*" = "restart coinalyze-orderflow" ] && [ ! -e "$SB/movido" ]; then
  touch "$SB/movido"; ln -sfn "$SB/opt/releases/OTRO" "$SB/opt/current"
fi
"""
    doble = b["sb"] / "bin" / "doble-systemctl"
    _x(doble, doble.read_text(encoding="utf-8").replace("\n", mueve.replace("OTRO", A), 1))
    r = _despliega(b, C)
    assert r.returncode == 12 and "DEPLOY_OK" not in r.stdout, r.stderr[-2000:]
    assert f"iba a decir {C} y current esta en {A}" in r.stderr
    assert (b["sb"] / "deployment.json").read_bytes() == estado
    _coherente(b, B, A, fuera=(C,))


def test_current_clavado_en_el_candidato_deployment_json_lo_dice_y_la_siguiente_orden_lo_arregla(tmp_path):
    """C no pasa y current no se deja devolver: enlace y unidades siguen en C, el estado no dice B, y es critico."""
    b = _con_b(tmp_path, smoke_max=1)
    estado = (b["sb"] / "deployment.json").read_bytes()
    r = _despliega(b, C, ESCENA="muerto", inyecta=f"falla casa mv -Tf * && releases/{C}")
    assert r.returncode == 10
    _coherente(b, B, A, fuera=(C,))  # control: ese patron no casa con nada y la vuelta funciona
    _x(b["sb"] / "bin" / "ln", '#!/bin/sh\ncase "$*" in *releases/' + B + "*) exit 1 ;; esac\nexec "
       + str(shutil.which("ln")) + ' "$@"\n')
    r = _despliega(b, C, ESCENA="muerto")
    assert r.returncode == 10
    assert _current(b) == C and _instaladas(b) == PUESTO[C]
    assert (_estado(b)["commit"], _estado(b)["previous_commit"]) == (C, B)
    res = _resultado(b)
    assert res["resultado"] == "critico" and f"current sigue en {C}" in res["motivo"]
    # Sin arreglar la causa, la siguiente orden no toca nada nuevo; arreglada, vuelve a B con el estado de entonces.
    assert _despliega(b, C).returncode == 11 and _current(b) == C
    (b["sb"] / "bin" / "ln").unlink()
    _vuelve(b, B)
    _coherente(b, B, A, fuera=(C,))
    assert (b["sb"] / "deployment.json").read_bytes() == estado
    _vuelve(b, A)
    _coherente(b, A, B, fuera=(B, C))


def test_un_rollback_al_release_que_ya_corre_se_niega_sin_tocar_nada(tmp_path):
    """Lo que dejaba Z5-06: deployment.json dice A con current en B."""
    b = _con_b(tmp_path)
    f = b["sb"] / "deployment.json"
    f.write_text(json.dumps({"commit": A, "previous_commit": B}), encoding="utf-8")
    efectos = _efectos(b)
    r = _orden(b, "rollback")
    assert r.returncode == 12 and "ya es el activo" in r.stderr
    assert _current(b) == B and _instaladas(b) == PUESTO[B] and _efectos(b) == efectos


def test_un_fallo_despues_de_confirmar_ya_no_revierte(tmp_path):
    b = _con_b(tmp_path)
    r = _despliega(b, C, inyecta="falla casa mv *ultimo-despliegue.json")
    assert r.returncode == 0 and f"DEPLOY_OK {C}" in r.stdout
    _coherente(b, C, B)
