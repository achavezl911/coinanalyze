"""L24-R3: entre la primera parada y la ultima linea de una orden, pase lo que pase, lo que corria vuelve a arrancar (o corre el
release nuevo) y ultimo-despliegue.json dice la verdad de ESA orden: que no corre y la orden exacta que lo arregla.

Sobre el banco de test_deploy_transicion.py. Las cinco primeras son las de la auditoria de L24-R2 (AUD-L24R2), con mas aserciones.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import time
from itertools import combinations
from pathlib import Path

import pytest
import test_deploy_transicion as transicion
from test_deploy_reinicio import PARTOF, SERVICIOS
from test_deploy_transicion import (
    EX,
    HUMO,
    OF,
    A,
    B,
    C,
    E,
    _coherente,
    _con_b,
    _despliega,
    _habilitada,
    _orden,
    _parchea,
    _vuelve,
)
from test_deploy_wrapper import _current, _log, _resultado, _x

TODAS = (*SERVICIOS, *PARTOF)
U = OF.removesuffix(".service")
DERIVADOS = "coinalyze-derivados"
ORDENES = ("parcial", "completo", "rollback")


def _paradas(b: dict) -> set[str]:
    return {u for u in TODAS if _log(b, f"pid-{u}").strip() == "0"}


def _nombradas(motivo: str) -> set[str]:
    """Las unidades que el desenlace manda arrancar (o mirar): la orden se expande como lo haria bash al pegarla."""
    salen = set()
    for grupo in re.findall(r"systemctl (?:start|restart|status) coinalyze-(\{[^}]*\}|[\w.-]+)", motivo):
        salen |= {f"coinalyze-{x}" for x in grupo.strip("{}").split(",")}
    return salen


def _verdad(b: dict, r: subprocess.CompletedProcess, candidato: str) -> dict:
    """La regla D sobre el desenlace: es el de esta orden, no es un «ok» si fallo, y nombra todo lo que no corre."""
    res = _resultado(b)
    assert res["candidato"] == candidato, (r.returncode, res)
    assert res["resultado"] in (("ok",) if r.returncode == 0 else ("revertido", "critico")), (r.returncode, res)
    paradas = _paradas(b)
    assert paradas <= _nombradas(res["motivo"]), (sorted(paradas), res["motivo"], r.stderr[-1500:])
    assert not paradas or res["resultado"] != "revertido", res
    return res


def _doble(b: dict, codigo: str) -> None:
    """Codigo que corre antes que nada en el systemctl doble."""
    f = b["sb"] / "bin/doble-systemctl"
    _x(f, f.read_text(encoding="utf-8").replace("\n", f"\n{codigo}\n", 1))


def _muere(b: dict, unidad: str = U) -> None:
    """Con $SB/muere-<unidad> puesto, systemctl la arranca con rc 0 (Type=simple) y el proceso muere acto seguido."""
    _doble(b, f"""
if [ -e "$SB/muere-{unidad}" ]; then case "$*" in start*{unidad}*|restart*{unidad}*)
  trap 'touch "$SB/parado-{unidad}"; echo 0 > "$SB/pid-{unidad}"' EXIT ;; esac; fi""")
    (b["sb"] / f"muere-{unidad}").touch()


def _pide(b: dict, orden: str, **env: str) -> subprocess.CompletedProcess:
    if orden == "rollback":
        return _orden(b, "rollback", **env)
    return _despliega(b, C, completo=orden == "completo", **env)


def _destino(orden: str) -> str:
    return A if orden == "rollback" else C


# --- las cinco de la auditoria -----------------------------------------------------------------------------------------
@pytest.mark.parametrize("ilegible", ["transicion-en-curso.txt", "deployment.json"])
def test_se_corta_la_ssh_con_todo_parado_y_no_se_lee_un_fichero(tmp_path, ilegible):
    """La salida del envoltorio es una tuberia sin lector: el mensaje que bash escribe el mismo al no poder abrir el fichero lo
    mataba con SIGPIPE dentro de la guarda, con las nueve paradas y el «ok» de la orden anterior."""
    b = _con_b(tmp_path / "sb", HUMO)
    f = b["sb"] / ilegible
    marca = '\n  log "application services stopped"\n'
    _parchea(b, marca, f'\n  chmod 0 "{f}"; exec > >(exec true) 2>&1; sleep 0.3{marca}')
    r = _despliega(b, C, completo=True)
    if f.exists():
        f.chmod(0o644)
    assert r.returncode != 0
    assert _paradas(b) == set(), _resultado(b)
    res = _verdad(b, r, C)
    assert res["resultado"] == "critico" and "la guarda no pudo leer" in res["motivo"]
    assert "Permission denied" in _log(b, "log/deploy.log"), "lo que dice bash queda en el log"
    _coherente(b, B, A, fuera=(C,))


@pytest.mark.parametrize("orden", ORDENES)
def test_un_colector_reiniciado_que_muere_consta_aunque_el_smoke_pase(tmp_path, orden):
    b = _con_b(tmp_path / "sb", HUMO)
    _muere(b)
    r = _pide(b, orden)
    assert r.returncode == 0, r.stderr[-1500:]
    res = _verdad(b, r, _destino(orden))
    assert _paradas(b) == {U} and f"smoke OK; quedan PARADAS; arrancarlas: systemctl start {U}" in res["motivo"], res


def test_un_ok_no_tapa_lo_que_la_orden_anterior_dejo_parado(tmp_path):
    b = _con_b(tmp_path / "sb", HUMO)
    _doble(b, f'case "$*" in start*{U}*|restart*{U}*) touch "$SB/parado-{U}"; echo 0 > "$SB/pid-{U}"; exit 1 ;; esac')
    r = _despliega(b, C)
    assert r.returncode != 0 and _nombradas(_verdad(b, r, C)["motivo"]) == {U}
    r = _despliega(b, C)
    assert r.returncode == 0, r.stderr[-1500:]
    assert _paradas(b) == {U} and _nombradas(_verdad(b, r, C)["motivo"]) == {U}


# --- punto 1: nadie lee, y el desenlace es siempre el de esta orden ------------------------------------------------------
@pytest.mark.parametrize("orden", ORDENES)
def test_con_la_ssh_cortada_en_la_guarda_la_vuelta_acaba_y_el_log_la_cuenta(tmp_path, orden):
    """Un lector de verdad que muere cuando la guarda ya esta volviendo."""
    b = _con_b(tmp_path / "sb", HUMO)
    _doble(b, f"""
if [ "$SB/opt/current" -ef "$SB/opt/releases/{_destino(orden)}" ]; then touch "$SB/llego"
elif [ -e "$SB/llego" ] && [ -e "$SB/lector" ]; then kill -9 "$(< "$SB/lector")"; rm "$SB/lector"; sleep 0.1; fi""")
    r = _pide(b, orden, VENENO=_destino(orden), LECTOR="1")
    assert not (b["sb"] / "lector").exists() and r.returncode == (13 if orden == "rollback" else 10), r.stderr[-1500:]
    assert _verdad(b, r, _destino(orden))["resultado"] == "revertido"
    assert f"automatic recovery to {B} OK" in _log(b, "log/deploy.log") and "automatic recovery" not in r.stderr
    _coherente(b, B, A, fuera=(C,))


@pytest.mark.parametrize("ilegible", ["transicion-en-curso.txt", "deployment.json"])
def test_tambien_la_orden_siguiente_vuelve_aunque_nadie_la_lea(tmp_path, ilegible):
    """Muerta con todo parado: la siguiente se queda sin lector antes de haber leido nada."""
    b = _con_b(tmp_path / "sb", HUMO)
    assert _despliega(b, C, completo=True, inyecta="despues casa psql* -f *").returncode == -9
    f = b["sb"] / ilegible
    _parchea(b, "\nrecover_interrupted(){\n", '\nrecover_interrupted(){\n  exec > >(exec true) 2>&1; sleep 0.3\n')
    f.chmod(0)
    r = _orden(b, "rollback")
    if f.exists():
        f.chmod(0o644)
    # Tambien sin poder leer la transicion (DSYNC): deployment.json y current dicen cual es el activo, y rollback la repara.
    if ilegible == "deployment.json":
        assert _verdad(b, r, C)["resultado"] == "revertido"
    else:  # reparar era lo pedido: rc 0, y el desenlace es el de la orden que se corto
        assert r.returncode == 0 and (_resultado(b)["candidato"], _resultado(b)["resultado"]) == (C, "revertido"), r.returncode
    assert _paradas(b) == set()
    _coherente(b, B, A, fuera=(C,))


CORTE = {  # justo tras confirmar, con el desenlace a medias, y con el desenlace escrito y la transicion sin cerrar
    "confirma": "mv *deployment.json", "desenlace": "chmod 644 *ultimo-despliegue.json.*", "cierra": "mv *.json.?????? *ultimo-despliegue.json"}


@pytest.mark.parametrize("como", ["kill", "TERM", "PIPE"])
@pytest.mark.parametrize("donde", CORTE)
@pytest.mark.parametrize("orden", ORDENES)
def test_cortada_ya_confirmada_el_desenlace_es_el_suyo(tmp_path, orden, donde, como):
    b = _con_b(tmp_path / "sb", HUMO)
    ca = _destino(orden)
    if como == "kill":
        assert _pide(b, orden, inyecta=f"despues casa {CORTE[donde]}").returncode == -9
        assert _estado_de(b)["commit"] == ca
        res = json.loads((b["sb"] / "ultimo-despliegue.json").read_text(encoding="utf-8"))
        assert res["candidato"] == ca and res["resultado"] == ("ok" if donde == "cierra" else "en-curso"), res
        assert _orden(b, "deploy", ca, GH_MAIN=ca).returncode == 17
    else:
        nombre, patron = CORTE[donde].split(" ", 1)
        cmd = b["sb"] / "bin" / nombre
        sano = cmd.read_text(encoding="utf-8")
        patron = patron.replace(" ", "\\ ")
        _x(cmd, sano.replace("\n", f"""
case "$*" in {patron}) if [ ! -e "$SB/ya" ]; then touch "$SB/ya"; /usr/bin/{nombre} "$@"; kill -{como} "$PPID"; exit 0; fi ;; esac
""", 1))
        r = _pide(b, orden)
        assert (b["sb"] / "ya").exists() and r.returncode < 0, (r.returncode, r.stderr[-1500:])
        _x(cmd, sano)
    res = _resultado(b)
    assert (res["candidato"], res["anterior"], res["resultado"]) == (ca, B, "ok"), res
    assert "smoke OK" in res["motivo"] and not _nombradas(res["motivo"])
    _coherente(b, ca, B)


def _estado_de(b: dict) -> dict:
    return json.loads((b["sb"] / "deployment.json").read_text(encoding="utf-8"))


@pytest.mark.parametrize("sin", ["disco", "python", "mktemp"])
@pytest.mark.parametrize("sale", ["ok", "revertido", "critico"])
def test_sin_poder_escribir_un_fichero_nuevo_el_desenlace_se_escribe_en_su_sitio(tmp_path, sin, sale):
    b = _con_b(tmp_path / "sb", HUMO)
    (b["sb"] / "ultimo-despliegue.json").write_text(json.dumps({"motivo": "x" * 9000}), encoding="utf-8")  # mas largo que el nuevo
    if sin == "disco":
        _x(b["sb"] / "bin/mktemp", '#!/bin/sh\nf="$(/usr/bin/mktemp "$@")"\ncase "$f" in *ultimo-*) ln -sfn /dev/full "$f" ;; esac\necho "$f"\n')
        (b["sb"] / "ultimo-despliegue.json.nuevo").symlink_to("/dev/full")  # lleno ya antes de empezar
    elif sin == "mktemp":
        _x(b["sb"] / "bin/mktemp", '#!/bin/sh\ncase "$*" in *ultimo-*) exit 1 ;; esac\nexec /usr/bin/mktemp "$@"\n')
    else:
        py = b["sb"] / "bin/python3"
        _x(py, py.read_text(encoding="utf-8").replace("\n", '\ncase "$1 ${2:-}" in "- "*ultimo-*) exit 127 ;; esac\n', 1))  # solo ahi: sin python no hay arbol
    if sale == "critico":
        _muere(b)
    r = _despliega(b, C, completo=True, **({} if sale == "ok" else {"VENENO": C}))
    res = _verdad(b, r, C)
    assert res["resultado"] == sale and "en el sitio del anterior" in r.stderr, res
    assert sorted(res["reiniciadas"]) == sorted(set(res["reiniciadas"])), res
    assert set(res) == {"ts", "candidato", "anterior", "resultado", "motivo", "tolerados", "camino", "reiniciadas"}
    assert re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ", res["ts"]) and res["camino"] == "completo" and res["tolerados"] == []


def test_si_no_se_puede_decir_que_la_orden_empieza_no_empieza(tmp_path):
    """El borde de arriba: ni nuevo ni en el sitio del de antes. Nada se para, y el «ok» de otra orden no se queda."""
    b = _con_b(tmp_path / "sb", HUMO)
    antes = _log(b, "efecto.log")
    (b["sb"] / "ultimo-despliegue.json").chmod(0o444)
    r = _despliega(b, C, completo=True, inyecta="falla casa mv *ultimo-despliegue.json")
    assert r.returncode == 12 and "no se pudo escribir" in r.stderr, r.stderr[-1500:]
    assert _log(b, "efecto.log") == antes
    assert not (b["sb"] / "ultimo-despliegue.json").exists() and "WARNING: could not write" in r.stderr
    _coherente(b, B, A)


def test_si_quien_cierra_la_anterior_muere_sin_decir_nada_se_dice(tmp_path):
    b = _con_b(tmp_path / "sb", HUMO)
    assert _despliega(b, C, completo=True, inyecta="despues casa psql* -f *").returncode == -9
    sano = _parchea(b, "\nrecover_interrupted(){\n", '\nrecover_interrupted(){\n  kill -9 "$BASHPID"\n')
    r = _orden(b, "rollback")
    assert r.returncode == 11, r.stderr[-1500:]
    res = _resultado(b)
    assert res["resultado"] == "critico" and "(rc=137)" in res["motivo"] and _nombradas(res["motivo"]) == set(TODAS), res
    _x(b["wrapper"], sano)
    _vuelve(b, A)
    _coherente(b, A, B, fuera=(C,))


# --- punto 2: la que muere al nacer y la que cae en bucle ----------------------------------------------------------------
def _reinicios(b: dict) -> None:
    """NRestarts de $SB/reinicios-<unidad>, y «activating» mientras exista $SB/bucle-<unidad>."""
    _doble(b, """
u=${!#}; u=${u%.service}
case "$*" in
  "show -p Id -p NRestarts "*) for u in "${@:6}"; do
    case "$u" in *.timer) printf 'Id=%s\\n\\n' "$u"; continue ;; esac
    n=0; [ ! -f "$SB/reinicios-$u" ] || read -r n < "$SB/reinicios-$u"; printf 'NRestarts=%s\\nId=%s.service\\n\\n' "$n" "$u"
    done; exit 0 ;;
  "is-active "*) if [ -e "$SB/bucle-$u" ]; then case "$*" in *--quiet*) ;; *) echo activating ;; esac; exit 3; fi ;;
esac""")


@pytest.mark.parametrize("antes,despues,nombra", [(0, 0, False), (7, 7, False), (0, 1, True), (7, 8, True), (7, 0, False)])
@pytest.mark.parametrize("orden", ORDENES)
def test_la_que_cae_y_systemd_vuelve_a_arrancar_no_corre(tmp_path, orden, antes, despues, nombra):
    """En pie al mirarla, pero con mas reinicios que al arrancarla esta orden. Los de antes no son de esta orden."""
    b = _con_b(tmp_path / "sb", HUMO)
    _reinicios(b)
    (b["sb"] / f"reinicios-{U}").write_text(f"{antes}\n", encoding="utf-8")
    b["humo"] = HUMO + f'echo {despues} > "$SB/reinicios-{U}"\n'
    (b["app"] / "releases" / B / "scripts/smoke_test.sh").write_text(b["humo"], encoding="utf-8")
    r = _pide(b, orden)
    assert r.returncode == 0, r.stderr[-1500:]
    res = _verdad(b, r, _destino(orden))
    assert _nombradas(res["motivo"]) == ({U} if nombra else set()), res
    assert not nombra or f"se CAEN y systemd las vuelve a arrancar; por que: systemctl status {U}; arreglado eso: systemctl restart {U}" \
        in res["motivo"]


@pytest.mark.parametrize("sale", ["ok", "critico"])
@pytest.mark.parametrize("orden", ORDENES)
def test_en_activating_al_acabar_no_corre(tmp_path, orden, sale):
    b = _con_b(tmp_path / "sb", HUMO)
    _reinicios(b)
    _doble(b, f'case "$*" in start*{U}*|restart*{U}*) touch "$SB/bucle-{U}" ;; esac')
    r = _pide(b, orden, **({} if sale == "ok" else {"VENENO": _destino(orden)}))
    res = _verdad(b, r, _destino(orden))
    assert res["resultado"] == sale and f"systemctl status {U};" in res["motivo"], res
    # Tampoco lo tapa la siguiente, que no la reinicia: sigue igual y se vuelve a decir.
    r = _orden(b, "rollback")
    assert r.returncode == 0 and _nombradas(_resultado(b)["motivo"]) == {U}, (r.stderr[-1500:], _resultado(b))


@pytest.mark.parametrize("tarda,nombra", [(1, True), (6, False)])
def test_la_que_tarda_un_momento_en_morir_consta(tmp_path, tarda, nombra):
    """El smoke acaba en el acto; se mira a los ASIENTO segundos del ultimo arranque, y no mas tarde."""
    b = _con_b(tmp_path / "sb", HUMO)
    _parchea(b, "\nASIENTO=0\n", "\nASIENTO=3\n")
    _doble(b, f"""case "$*" in restart*{U}*) (sleep {tarda}; touch "$SB/parado-{U}"; echo 0 > "$SB/pid-{U}") > /dev/null 2>&1 & ;; esac""")
    t = time.monotonic()
    r = _despliega(b, C)
    assert r.returncode == 0, r.stderr[-1500:]
    assert (U in _nombradas(_resultado(b)["motivo"])) == nombra, (time.monotonic() - t, _resultado(b))


def test_el_asiento_de_verdad_ni_falta_ni_alarga_una_orden_sana_mas_de_5_s():
    """El banco lo pone a 0 para no esperar: aqui se mira el del fichero. Con lo que tardan las preguntas a systemd, 5 ya se pasaba."""
    texto = (Path(__file__).parents[1] / "deploy/140/deploy-coinalyze").read_text(encoding="utf-8")
    assert re.findall(r"(?m)^ASIENTO=(.*)$", texto) == ["4"]


@pytest.mark.parametrize("orden", ["parcial", "completo"])
def test_systemd_que_no_da_la_cuenta_no_es_que_corra(tmp_path, orden):
    b = _con_b(tmp_path / "sb", HUMO)
    r = _pide(b, orden, inyecta="falla casa systemctl show -p Id -p NRestarts *")
    assert r.returncode == 0, r.stderr[-1500:]
    motivo = _verdad(b, r, C)["motivo"]
    assert "smoke OK; systemd no contesta y pueden estar PARADAS: systemctl start coinalyze-{api," in motivo and U in _nombradas(motivo)


def test_la_que_vuelve_y_muere_consta_en_el_parcial_que_la_trae(tmp_path):
    """No esta en el plan ni corria: la arranca units_start."""
    b = _con_b(tmp_path / "sb", HUMO)
    _vuelve(b, A)
    _muere(b, EX.removesuffix(".service"))
    r = _despliega(b, B)
    assert r.returncode == 0, r.stderr[-1500:]
    assert EX.removesuffix(".service") in _nombradas(_verdad(b, r, B)["motivo"])


# --- punto 3: lo que la anterior dejo parado -----------------------------------------------------------------------------
def _deja_parada(b: dict, como: str) -> None:
    """Una orden que acaba con U parada: «ok» y muerta, o deshecha y sin poder arrancarla (transicion abierta)."""
    _doble(b, f"""
if [ -e "$SB/averia" ]; then case "$*" in start*{U}*|restart*{U}*) touch "$SB/parado-{U}"; echo 0 > "$SB/pid-{U}"; exit 1 ;; esac; fi""")
    if como == "ok":
        _muere(b)
        assert _despliega(b, C).returncode == 0
        (b["sb"] / f"muere-{U}").unlink()
    else:
        (b["sb"] / "averia").touch()
        assert _despliega(b, C, VENENO=C).returncode == 1
        assert (b["sb"] / "transicion-en-curso.txt").exists()
    assert _paradas(b) == {U} == _nombradas(_resultado(b)["motivo"]), _resultado(b)


@pytest.mark.parametrize("siguiente", ["parcial", "completo", "rollback", "refusada"])
@pytest.mark.parametrize("como", ["ok", "critico"])
def test_la_siguiente_orden_arranca_lo_que_la_anterior_dejo_parado(tmp_path, como, siguiente):
    b = _con_b(tmp_path / "sb", HUMO)
    _deja_parada(b, como)
    (b["sb"] / "averia").unlink(missing_ok=True)
    act, ant = _estado_de(b)["commit"], _estado_de(b)["previous_commit"]
    if siguiente == "rollback":
        r = _orden(b, "rollback")
        act, ant = ant, act
    elif siguiente == "refusada":  # ni despliega: el release ya es ese
        r = _orden(b, "deploy", act, GH_MAIN=act)
        assert r.returncode == 17
    else:
        r = _despliega(b, E, completo=siguiente == "completo")
        act, ant = E, act
    assert r.returncode in (0, 17) and _paradas(b) == set(), r.stderr[-1500:]
    assert "arrancada: una orden anterior la dejo parada" in r.stderr or como == "critico"
    if r.returncode == 0:
        res = _verdad(b, r, act)
        assert res["resultado"] == "ok" and not _nombradas(res["motivo"]), res
    if siguiente != "parcial" or E not in (act,):
        assert _current(b) == act


@pytest.mark.parametrize("como", ["ok", "critico"])
@pytest.mark.parametrize("siguiente", ["despliega", "despliega-completo", "falla", "falla-completo", "rollback"])
def test_si_no_arranca_la_vuelve_a_nombrar_despliegue_o_falle_y_otra_vez(tmp_path, siguiente, como):
    b = _con_b(tmp_path / "sb", HUMO)
    _deja_parada(b, como)
    (b["sb"] / "averia").touch()
    for _ in range(2):  # y la de despues de esa tambien
        act = _estado_de(b)["commit"]
        nuevo = {A: B, B: E, C: E, E: C}[act]
        if siguiente == "rollback":
            nuevo = _estado_de(b)["previous_commit"]
            r = _orden(b, "rollback")
        else:
            falla = siguiente.startswith("falla")
            r = _despliega(b, nuevo, completo=siguiente.endswith("completo"), **({"VENENO": nuevo} if falla else {}))
        assert (r.returncode != 0) == siguiente.startswith("falla"), (r.returncode, r.stderr[-1500:])
        res = _verdad(b, r, nuevo)
        assert _paradas(b) == {U} == _nombradas(res["motivo"]), res
    (b["sb"] / "averia").unlink()
    r = _orden(b, "deploy", _estado_de(b)["commit"], GH_MAIN=_estado_de(b)["commit"])
    assert r.returncode == 17 and _paradas(b) == set()


def test_la_que_arregla_el_candidato_corre_del_candidato_y_si_no_pasa_vuelve_al_de_antes(tmp_path):
    """Con B no arranca nunca; con C si. Si C pasa, corre de C. Si no pasa, no se queda corriendo el codigo de C."""
    b = _con_b(tmp_path / "sb", HUMO)
    _muere(b, DERIVADOS)
    assert _despliega(b, C, completo=True).returncode == 0 and _paradas(b) == {DERIVADOS}
    _vuelve(b, B)
    assert _paradas(b) == {DERIVADOS} == _nombradas(_resultado(b)["motivo"])
    (b["sb"] / f"muere-{DERIVADOS}").unlink()
    _doble(b, f"""
if [ "$SB/opt/current" -ef "$SB/opt/releases/{B}" ]; then case "$*" in start*{DERIVADOS}*|restart*{DERIVADOS}*)
  touch "$SB/parado-{DERIVADOS}"; echo 0 > "$SB/pid-{DERIVADOS}"; exit 1 ;; esac; fi""")
    r = _despliega(b, E, VENENO=E)
    assert r.returncode == 10 and _paradas(b) == {DERIVADOS}, "la de E no se queda corriendo sobre B"
    assert _verdad(b, r, E)["resultado"] == "critico"
    r = _despliega(b, E)
    assert r.returncode == 0 and _paradas(b) == set() and not _nombradas(_verdad(b, r, E)["motivo"]), r.stderr[-1500:]
    pid = _log(b, f"pid-{DERIVADOS}").strip()
    assert os.path.basename(os.readlink(b["sb"] / "proc" / pid / "cwd")) == E


def test_arrancada_a_mano_no_se_toca_mas(tmp_path):
    b = _con_b(tmp_path / "sb", HUMO)
    _deja_parada(b, "ok")
    subprocess.run(["bash", "-c", re.search(r"systemctl start \S+", _resultado(b)["motivo"]).group(0)], env=b["env"], check=True)
    pid = _log(b, f"pid-{U}")
    r = _orden(b, "deploy", C, GH_MAIN=C)
    assert r.returncode == 17 and _log(b, f"pid-{U}") == pid and "arrancada" not in r.stderr


def test_una_parada_que_el_rollback_retira_vuelve_en_marcha(tmp_path):
    """«extra» corria y una orden la dejo parada; el rollback la retira y anota lo que era, no como estaba en ese momento."""
    b = _con_b(tmp_path / "sb", HUMO)
    ex = EX.removesuffix(".service")
    _vuelve(b, A)
    _muere(b, ex)
    assert _despliega(b, B).returncode == 0 and ex in _nombradas(_resultado(b)["motivo"])
    r = _orden(b, "rollback")
    assert r.returncode == 0 and ex not in _nombradas(_resultado(b)["motivo"]), "A no la tiene: no falta"
    (b["sb"] / f"muere-{ex}").unlink()
    r = _despliega(b, B)
    assert r.returncode == 0 and _habilitada(b, EX) and not (b["sb"] / f"parado-{ex}").exists(), r.stderr[-1500:]


# --- punto 4: una senal mientras se juzga la vuelta ----------------------------------------------------------------------
# Sube hasta el envoltorio DE ESTE BANCO desde cualquier hijo (en el juicio el humo cuelga de timeout); por la ruta entera, para no
# dar con otro proceso de mas arriba que lo nombre.
RAIZ = r"""
raiz=; p=$PPID
while [ "$p" -gt 1 ]; do
  mapfile -d '' -t c < "/proc/$p/cmdline"; [[ "${c[*]}" != *"$SB/deploy-coinalyze"* ]] || raiz=$p
  read -r s < "/proc/$p/stat"; s=${s##*) }; s=${s#* }; p=${s%% *}
done
"""
AL_JUZGAR = f"""
if [ -e "$SB/en-el-juicio" ] && [ "$1" != --captura ] && [ "$SB/opt/current" -ef "$SB/opt/releases/{B}" ]; then
  {RAIZ}
  . "$SB/en-el-juicio"
fi
"""
HUMO_J = HUMO.replace("# smoke-captura: 1\n", "# smoke-captura: 1\n" + AL_JUZGAR)


@pytest.mark.parametrize("senal", ["TERM", "HUP", "INT", "KILL"])
@pytest.mark.parametrize("orden", ORDENES)
def test_una_senal_mientras_se_juzga_la_vuelta_deja_el_desenlace_escrito(tmp_path, orden, senal):
    """U no arranca al volver y llega la senal con el smoke en marcha: la orden acaba en el acto, y lo dice."""
    b = _con_b(tmp_path / "sb", HUMO_J)
    (b["sb"] / "en-el-juicio").write_text(f'date +%s > "$SB/a-las"; kill -{senal} "$raiz"; sleep 90\n', encoding="utf-8")
    _muere(b)
    r = _pide(b, orden, VENENO=_destino(orden))
    assert time.time() - int(_log(b, "a-las")) < 60, "no espera a que el smoke acabe"
    if senal == "KILL":  # nadie puede escribir ya: lo que se lee no es un «ok» de otra orden, y la siguiente lo completa
        assert r.returncode == -9 and _resultado(b)["resultado"] == "en-curso" and _resultado(b)["candidato"] == _destino(orden)
        assert U in _nombradas(_resultado(b)["motivo"])
        assert _orden(b, "deploy", B, GH_MAIN=B).returncode == 17
    else:
        assert r.returncode == (13 if orden == "rollback" else 10), r.stderr[-1500:]
        assert "una senal corto el smoke: sin juzgar" in _resultado(b)["motivo"]
    res = _resultado(b)
    assert res["resultado"] == "critico" and res["candidato"] == _destino(orden), res
    assert _paradas(b) <= _nombradas(res["motivo"]) and _current(b) == B, res
    assert not (b["sb"] / "transicion-en-curso.txt").exists()


def test_la_vuelta_apunta_lo_que_arranca_aunque_la_transicion_no_lo_nombre(tmp_path):
    """Se pierde la linea «conmuta» y la siguiente orden lo reinicia todo, tambien lo que la cortada no iba a tocar. Una de esas no
    arranca y a la orden la matan juzgando la vuelta: solo queda el desenlace en curso para que la tercera la levante."""
    b = _con_b(tmp_path / "sb", HUMO_J)
    sb, otra = b["sb"], "coinalyze-libro"
    assert _despliega(b, C, inyecta="despues casa mv -Tf *").returncode == -9
    f = sb / "transicion-en-curso.txt"
    texto = f.read_text(encoding="utf-8")
    assert otra not in texto and otra not in _nombradas(_resultado(b)["motivo"])
    f.write_text(re.sub(r"(?m)^conmuta.*\n", "", texto), encoding="utf-8")
    _muere(b, otra)
    (sb / "en-el-juicio").write_text('kill -KILL "$raiz" $(pgrep -P "$raiz"); sleep 5\n', encoding="utf-8")  # a ella y a quien cierra
    assert _orden(b, "rollback").returncode == -9 and _paradas(b) == {otra}
    assert _resultado(b)["resultado"] == "en-curso" and otra in _nombradas(_resultado(b)["motivo"]), _resultado(b)
    (sb / "en-el-juicio").unlink()
    (sb / f"muere-{otra}").unlink()
    r = _orden(b, "rollback")
    assert r.returncode == 0 and _paradas(b) == set(), r.stderr[-1500:]


@pytest.mark.parametrize("quien", ["la-orden", "quien-cierra"])
def test_ni_mientras_la_siguiente_juzga_la_vuelta(tmp_path, quien):
    b = _con_b(tmp_path / "sb", HUMO_J)
    assert _despliega(b, C, completo=True, inyecta="despues casa psql* -f *").returncode == -9
    hijo = "" if quien == "la-orden" else 'raiz="$(pgrep -P "$raiz" | head -n 1)"; '
    (b["sb"] / "en-el-juicio").write_text(f'{hijo}kill -TERM "$raiz"; rm "$SB/en-el-juicio"; sleep 1\n', encoding="utf-8")
    r = _orden(b, "rollback")
    res = _resultado(b)
    if quien == "la-orden":  # acaba de juzgar, y lo que se pidio no se empieza
        assert r.returncode == 143 and "nada nuevo se toca" in r.stderr, r.stderr[-1500:]
        assert (res["candidato"], res["resultado"]) == (C, "revertido"), res
        _coherente(b, B, A, fuera=(C,))
    else:  # quien cierra deja su desenlace, y el rollback sigue
        assert "sin juzgar" in r.stderr and r.returncode == 0, r.stderr[-1500:]
        _coherente(b, A, B, fuera=(C,))


@pytest.mark.parametrize("suelto", ["", '(trap "" TERM; echo "$BASHPID" > "$SB/suelto"; exec sleep 60) &\n'], ids=["", "suelto"])
@pytest.mark.parametrize("senal", ["", "TERM"])
def test_un_smoke_que_no_contesta_no_cuelga_la_orden(tmp_path, senal, suelto):
    """La API acepta la conexion y no dice nada: ni smoke_test.sh ni su curl tienen tope. Y un curl que se escapa del corte sigue
    con la salida del smoke abierta: no se le espera, y no se queda."""
    b = _con_b(tmp_path / "sb", HUMO + suelto + "sleep 60\n", smoke_max=1)
    _parchea(b, "\nSMOKE_ATTEMPT_MAX=600\n", "\nSMOKE_ATTEMPT_MAX=2\n")
    if senal:
        _doble(b, 'case "$*" in restart*coinalyze-api*) (sleep 1; kill -TERM "$PPID") > /dev/null 2>&1 & ;; esac')
    t = time.monotonic()
    r = _despliega(b, C)
    assert time.monotonic() - t < 50 and r.returncode in ((10,) if not senal else (-15, 10)), r.stderr[-1500:]
    res = _verdad(b, r, C)
    assert res["resultado"] == "critico" and _paradas(b) == set() and _current(b) == B, res
    assert ("el smoke no acabo en 2 s" in res["motivo"]) or senal
    assert not suelto or not Path(f"/proc/{_log(b, 'suelto').strip()}").exists()


def test_un_smoke_que_contesta_justo_a_tiempo_pasa(tmp_path):
    b = _con_b(tmp_path / "sb", HUMO + "echo bien; sleep 1\n")
    _parchea(b, "\nSMOKE_ATTEMPT_MAX=600\n", "\nSMOKE_ATTEMPT_MAX=15\n")
    r = _despliega(b, C)
    assert r.returncode == 0 and _resultado(b)["motivo"] == "smoke OK", r.stderr[-1500:]


# --- punto 5: el mutante 22 ----------------------------------------------------------------------------------------------
def test_una_que_no_se_deja_reiniciar_no_deja_a_las_demas_en_el_release_rechazado(tmp_path):
    """E cambia dos colectores y no pasa. Al volver a B el primero no se deja reiniciar: el segundo vuelve a B igual."""
    b = _con_b(tmp_path / "sb", HUMO)
    _doble(b, f"""
if [ "$SB/opt/current" -ef "$SB/opt/releases/{B}" ] && [ -e "$SB/averia" ]; then case "$*" in "restart {U}") exit 1 ;; esac; fi""")
    (b["sb"] / "averia").touch()
    r = _despliega(b, E, VENENO=E)
    plan = re.findall(r"restart plan: (\S+) restart", r.stderr)
    assert r.returncode == 10 and plan == ["coinalyze-api", U, "coinalyze-libro"], (plan, r.stderr[-1500:])

    def corre(u: str) -> str:
        return os.path.basename(os.readlink(b["sb"] / "proc" / _log(b, f"pid-{u}").strip() / "cwd"))

    assert (corre("coinalyze-api"), corre(U), corre("coinalyze-libro")) == (B, E, B)
    assert _resultado(b)["resultado"] == "critico" and E in _resultado(b)["motivo"]
    (b["sb"] / "averia").unlink()
    assert _orden(b, "deploy", B, GH_MAIN=B).returncode == 17
    assert {corre(u) for u in ("coinalyze-api", U, "coinalyze-libro")} == {B}


# --- punto 6: las ordenes para pegar -------------------------------------------------------------------------------------
@pytest.mark.parametrize("nombre", ["x;touch F", "$(touch F)", "a b", "a'b", "-n", "%s", "legacy-20260808163014", B])
def test_un_nombre_raro_no_es_otra_orden_al_pegarla(tmp_path, nombre):
    b = _con_b(tmp_path / "sb", HUMO)
    # DSYNC: sin saber cual estaba activo, da una orden por release; el de nombre raro es el anterior.
    raro = nombre if nombre != B else A
    if raro != A:
        (b["app"] / "releases" / A).rename(b["app"] / "releases" / raro)
    fin = b["sb"] / "ultimo-despliegue.json"
    texto = fin.read_text(encoding="utf-8")
    fin.write_text(texto.replace(f'"anterior": "{A}"', f'"anterior": "{raro}"').replace('"ok"', '"en-curso"'), encoding="utf-8")
    for n in ("transicion-en-curso.txt", "deployment.json"):
        (b["sb"] / n).write_text("", encoding="utf-8")
    r = _orden(b, "rollback")
    linea = [x.split(" ", 1)[1] for x in r.stderr.splitlines() if " ln -sfn " in x]
    assert r.returncode == 11 and len(linea) == 2, r.stderr[-1500:]
    donde = tmp_path / "pega"
    donde.mkdir()
    pega, repara = linea[1].rsplit(" && ", 1)
    assert repara == f"{b['wrapper']} rollback"
    subprocess.run(["bash", "-c", pega], check=True, cwd=donde)
    assert list(donde.iterdir()) == [] and os.readlink(b["app"] / "current") == str(b["app"] / "releases" / raro)
    assert json.loads((b["sb"] / "deployment.json").read_text(encoding="utf-8"))["commit"] == raro


def test_tampoco_si_el_raro_es_el_release_activo(tmp_path):
    b = _con_b(tmp_path / "sb", HUMO)
    raro = b["app"] / "releases" / "x;touch F"
    (b["app"] / "releases" / B).rename(raro)
    (b["app"] / "current").unlink()
    (b["app"] / "current").symlink_to(raro)
    f = b["sb"] / "transicion-en-curso.txt"
    f.write_text("", encoding="utf-8")
    r = _orden(b, "rollback")
    linea = [x.split(" ", 1)[1] for x in r.stderr.splitlines() if " ln -sfn " in x]
    assert r.returncode == 11 and len(linea) == 2, r.stderr[-1500:]
    donde = tmp_path / "pega"
    donde.mkdir()
    subprocess.run(["bash", "-c", linea[0].rsplit(" && ", 1)[0]], check=True, cwd=donde)
    assert list(donde.iterdir()) == [] and os.readlink(b["app"] / "current") == str(raro)


def test_tampoco_un_nombre_de_unidad_raro(tmp_path):
    b = _con_b(tmp_path / "sb", HUMO)
    assert _despliega(b, C, completo=True, inyecta="despues casa mv -Tf *").returncode == -9
    f = b["sb"] / "transicion-en-curso.txt"
    f.write_text(re.sub(r"(?m)^corrian .*$", "corrian coinalyze-api;touch${IFS}F coinalyze-ws coinalyze-scalp;touch${IFS}G", f.read_text()), encoding="utf-8")
    for raro in ("api;touch${IFS}F", "scalp;touch${IFS}G"):
        (b["sb"] / f"parado-coinalyze-{raro}").touch()  # si no, el doble de systemd la da por viva y no se nombra
    estado = b["sb"] / "deployment.json"
    estado.chmod(0)
    r = _orden(b, "rollback")
    estado.chmod(0o644)
    assert r.returncode == 11 and _resultado(b)["motivo"].count("touch") == 2, r.stderr[-1500:]
    orden = re.search(r"systemctl start (\S+)", _resultado(b)["motivo"]).group(0)
    donde = tmp_path / "pega"
    donde.mkdir()
    subprocess.run(["bash", "-c", orden.rstrip(";")], cwd=donde, env={**b["env"], "INY_NO": "1"}, check=False)
    assert list(donde.iterdir()) == []


# --- tres salidas que nada de lo anterior recorre ------------------------------------------------------------------------
@pytest.mark.parametrize("completo", [False, True], ids=["parcial", "completo"])
def test_sin_manifiesto_y_sin_poder_abrir_el_cambio_de_unidades(tmp_path, monkeypatch, completo):
    b = _con_b(tmp_path / "sb", HUMO)
    juego, aparte = b["sb"] / "unidades-cambiadas.txt", b["sb"] / "aparte"
    juego.rename(aparte)
    juego.mkdir()
    de_verdad = transicion._tar

    def sin_manifiesto(fuente, *a):
        (fuente / "deploy/140/unidades.txt").unlink()
        de_verdad(fuente, *a)

    with monkeypatch.context() as m:
        m.setattr(transicion, "_tar", sin_manifiesto)
        r = _despliega(b, C, completo=completo)
    assert r.returncode == 18 and "no es un fichero" in r.stderr, r.stderr[-1500:]
    assert _verdad(b, r, C)["resultado"] == "revertido" and _paradas(b) == set() and _current(b) == B
    juego.rmdir()
    aparte.rename(juego)
    r = _despliega(b, C, completo=completo)
    assert r.returncode == 0, r.stderr[-1500:]
    _coherente(b, C, B)


@pytest.mark.parametrize("orden", ORDENES)
def test_confirmada_y_que_la_siguiente_no_puede_cerrar(tmp_path, orden):
    b = _con_b(tmp_path / "sb", HUMO)
    ca = _destino(orden)
    assert _pide(b, orden, inyecta="despues casa mv *deployment.json").returncode == -9
    r = _orden(b, "deploy", ca, GH_MAIN=ca, inyecta="falla casa mv *unidades-en-curso.txt *unidades-cambiadas.txt")
    assert r.returncode == 11, r.stderr[-1500:]
    res = _verdad(b, r, ca)
    assert res["resultado"] == "critico" and "esta confirmada y no se pudo cerrar" in res["motivo"], res
    assert _paradas(b) == set() and _current(b) == ca
    assert _orden(b, "deploy", ca, GH_MAIN=ca).returncode == 17
    assert _resultado(b)["resultado"] == "ok" and _resultado(b)["candidato"] == ca, _resultado(b)
    _coherente(b, ca, B)


def test_el_release_al_que_volver_ya_no_esta(tmp_path):
    b = _con_b(tmp_path / "sb", HUMO)
    a = b["app"] / "releases" / A
    a.rename(b["sb"] / "guardado")
    antes = _log(b, "efecto.log")
    r = _orden(b, "rollback")
    assert r.returncode == 13 and "no valid rollback target" in r.stderr, r.stderr[-1500:]
    assert _verdad(b, r, A)["resultado"] == "revertido" and _log(b, "efecto.log") == antes, "nada se reinicia"
    (b["sb"] / "guardado").rename(a)
    _vuelve(b, A)
    _coherente(b, A, B, fuera=(C,))


# --- averias de dos en dos -----------------------------------------------------------------------------------------------
AVERIAS = {
    "transicion": '[ ! -e "$SB/transicion-en-curso.txt" ] || chmod 0 "$SB/transicion-en-curso.txt"',
    "estado": 'chmod 0 "$SB/deployment.json"',
    "systemd": 'touch "$SB/systemd-mudo"',
    "disco": 'touch "$SB/disco-lleno"; mv "$SB/log/deploy.log" "$SB/log/sano"; ln -s /dev/full "$SB/log/deploy.log"\n'
             'for f in deployment.json transicion-en-curso.txt unidades-retiradas.txt ultimo-despliegue.json; do\n'
             '  ln -sfn /dev/full "$SB/$f.nuevo"; done',
    "colector": f'touch "$SB/muere-{U}" "$SB/parado-{U}"; echo 0 > "$SB/pid-{U}"',
    "ssh": 'kill -9 "$(< "$SB/lector")"; sleep 0.1',
    "senal": 'kill -TERM "$raiz"',  # la ultima: lo demas ya esta averiado cuando llega
}
MOMENTOS = [(o, m) for o in ORDENES for m in ("antes", "despues", "juicio")]  # del cambio de current, y juzgando la vuelta


@pytest.mark.parametrize("orden,momento", MOMENTOS, ids=["-".join(m) for m in MOMENTOS])
@pytest.mark.parametrize("dos", [pytest.param(d, id="+".join(d)) for d in combinations(AVERIAS, 2)])
def test_dos_averias_a_la_vez(tmp_path, dos, orden, momento):
    b = _con_b(tmp_path / "sb", HUMO_J)
    sb = b["sb"]
    _x(sb / "golpe", '#!/usr/bin/env bash\n[ ! -e "$SB/dado" ] || exit 0\ntouch "$SB/dado"\nexport INY_NO=1\n' + RAIZ
       + "\n".join(AVERIAS[a] for a in dos) + "\n")
    _doble(b, """
if [ -e "$SB/systemd-mudo" ]; then echo 'Failed to connect to bus: Connection refused' >&2; exit 1; fi""")
    _muere(b)
    (sb / f"muere-{U}").unlink()
    _x(sb / "bin/mktemp", """#!/usr/bin/env bash
f="$(/usr/bin/mktemp "$@")" || exit 1
[ ! -e "$SB/disco-lleno" ] || [ -d "$f" ] || ln -sfn /dev/full "$f"
echo "$f"
""")
    if momento == "juicio":
        # con la senal, el smoke sigue en marcha cuando llega: si ya acababa bien, el juicio es suyo y no hay nada que cortar
        (sb / "en-el-juicio").write_text('bash "$SB/golpe"\n' + ("sleep 20\n" if "senal" in dos else ""), encoding="utf-8")
    elif orden == "completo" and momento == "antes":  # con todo parado y el esquema a medias
        _x(sb / "bin/doble-psql", '#!/usr/bin/env bash\ncase "$*" in *" -f "*) bash "$SB/golpe"; exit 3 ;; esac; echo 0\n')
    elif orden == "completo":  # todo parado, current ya en C
        _doble(b, '[ "$1" != daemon-reload ] || bash "$SB/golpe"')
    elif momento == "antes":
        mv = sb / "bin/mv"
        _x(mv, mv.read_text(encoding="utf-8").replace("\n", '\ncase "$1" in -Tf) bash "$SB/golpe" ;; esac\n', 1))
    else:
        _doble(b, 'case "$*" in restart*coinalyze-api*) bash "$SB/golpe" ;; esac')
    r = _pide(b, orden, VENENO=_destino(orden), LECTOR="1")
    assert (sb / "dado").exists() and r.returncode != 0, r.stderr[-1500:]
    (sb / "ultimo-despliegue.json.nuevo").unlink(missing_ok=True)  # el enlace a /dev/full lo puso el golpe, no la orden
    # La regla D, con las averias puestas.
    res = _verdad(b, r, _destino(orden))
    paradas = _paradas(b)
    if "systemd" not in dos:
        assert paradas == ({U} if "colector" in dos else set()), (res, r.stderr[-1500:])
        assert _current(b) == B and _nombradas(res["motivo"]) == paradas, res
    else:  # nadie puede arrancar nada ni saber que corre: se dice de todas las que esta orden toco
        assert res["resultado"] == "critico" and "systemd no contesta y pueden estar PARADAS: systemctl start " in res["motivo"], res
    if "colector" in dos or (momento == "juicio" and "senal" in dos):
        assert res["resultado"] == "critico", res
    # Se levantan, y la misma orden otra vez, ahora sana: entra, y no queda nada parado.
    for f in ("transicion-en-curso.txt", "deployment.json"):
        if (sb / f).exists():
            (sb / f).chmod(0o644)
    for f in ("systemd-mudo", "disco-lleno", f"muere-{U}", "en-el-juicio"):
        (sb / f).unlink(missing_ok=True)
    if "disco" in dos:
        (sb / "log/sano").rename(sb / "log/deploy.log")
        for f in ("deployment.json", "transicion-en-curso.txt", "unidades-retiradas.txt", "ultimo-despliegue.json"):
            (sb / f"{f}.nuevo").unlink(missing_ok=True)
    _x(sb / "bin/doble-psql", "#!/bin/sh\necho 0\n")
    r = _pide(b, orden)
    assert r.returncode == 0, r.stderr[-2000:]
    res = _verdad(b, r, _destino(orden))
    assert res["resultado"] == "ok" and not _nombradas(res["motivo"]), res
    _coherente(b, _destino(orden), B, fuera=(C,) if orden == "rollback" else ())
