"""L24-R2: ninguna salida del envoltorio deja parada una unidad que corria sin arrancarla o sin decir cual es y que orden la arranca.

Sobre el banco de test_deploy_transicion.py: B confirmado y corriendo, y una orden (C por el camino parcial o el completo, o la
vuelta a A) a la que se le averian una o dos cosas a la vez.
"""

from __future__ import annotations

import os
import re
import subprocess
from itertools import combinations
from pathlib import Path

import pytest
from test_deploy_reinicio import PARTOF, SERVICIOS, _efectos
from test_deploy_transicion import (
    EX,
    HUMO,
    OF,
    A,
    B,
    C,
    _coherente,
    _con_b,
    _despliega,
    _habilitada,
    _instaladas,
    _orden,
    _parada,
    _parchea,
    _pon,
    _retiradas,
    _vuelve,
)
from test_deploy_wrapper import _current, _log, _resultado, _x

TODAS = (*SERVICIOS, *PARTOF)
DERIVADOS = "coinalyze-derivados"  # la unica del despliegue que la API no arrastra


def _paradas(b: dict) -> list[str]:
    return [u for u in TODAS if _log(b, f"pid-{u}").strip() == "0"]


def _release(b: dict, unidad: str) -> str:
    pid = _log(b, f"pid-{unidad.removesuffix('.service')}").strip()
    return Path(os.readlink(b["sb"] / "proc" / pid / "cwd")).name


def _doble(b: dict, codigo: str) -> None:
    """Codigo que corre antes que nada en el systemctl doble."""
    f = b["sb"] / "bin/doble-systemctl"
    _x(f, f.read_text(encoding="utf-8").replace("\n", f"\n{codigo}\n", 1))


def _psql(b: dict, codigo: str) -> None:
    _x(b["sb"] / "bin/doble-psql", f"#!/usr/bin/env bash\n{codigo}\n")


ESQUEMA = 'case "$*" in *" -f "*) exit 3 ;; esac; echo 0'


# --- punto 1: la guarda que no puede leer ------------------------------------------------------------------------------
@pytest.mark.parametrize("ilegible", ["lector-muerto", "transicion", "deployment.json"])
@pytest.mark.parametrize("que", ["quedan-sesiones", "falla-el-esquema"])
def test_antes_de_cambiar_current_lo_que_corria_se_arranca_se_pueda_leer_o_no(tmp_path, que, ilegible):
    b = _con_b(tmp_path / "sb", HUMO)
    f = b["sb"] / {"transicion": "transicion-en-curso.txt"}.get(ilegible, "deployment.json")
    _parchea(b, "\nDB_QUIET_TRIES=20\n", "\nDB_QUIET_TRIES=1\n")  # sin 20 s de espera por caso
    if ilegible == "lector-muerto":
        sano = _parchea(b, "\ntrans(){\n", '\ntrans(){\n  [ "$1" != candidato ] || kill -9 "$BASHPID"\n')
    ciega = "" if ilegible == "lector-muerto" else f'chmod 0 "{f}"; '
    _psql(b, ciega + ("echo 7" if que == "quedan-sesiones" else ESQUEMA))
    r = _despliega(b, C, completo=True)
    assert r.returncode == (15 if que == "quedan-sesiones" else 6), r.stderr[-1500:]
    assert _paradas(b) == [], _resultado(b)
    res = _resultado(b)
    assert res["resultado"] == "critico" and "la guarda no pudo leer" in res["motivo"], res
    assert res["motivo"].startswith("application DB" if que == "quedan-sesiones" else "schema apply failed")
    assert "PARADAS" not in res["motivo"]
    if f.exists():
        f.chmod(0o644)
    _coherente(b, B, A, fuera=(C,))  # cerrada: a la siguiente orden no le queda nada a medias, ni a mano
    if ilegible == "lector-muerto":
        _x(b["wrapper"], sano)
    _vuelve(b, A)
    _coherente(b, A, B, fuera=(C,))


@pytest.mark.parametrize("orden", ["parcial", "completo", "rollback"])
def test_despues_de_cambiar_current_tampoco_se_queda_el_release_que_no_paso(tmp_path, orden):
    """Hasta que write_state escribe deployment.json, la orden sabe sin leer nada que no esta confirmada."""
    b = _con_b(tmp_path / "sb", HUMO)
    _parchea(b, "\ntrans(){\n", '\ntrans(){\n  [ "$1" != candidato ] || kill -9 "$BASHPID"\n')
    r = _orden(b, "rollback", VENENO=A) if orden == "rollback" else _despliega(b, C, completo=orden == "completo", VENENO=C)
    assert r.returncode == (13 if orden == "rollback" else 10), r.stderr[-1500:]
    assert _resultado(b)["resultado"] == "critico" and "la guarda no pudo leer" in _resultado(b)["motivo"]
    _coherente(b, B, A, fuera=(C,))


@pytest.mark.parametrize("lee", [True, False], ids=["se-lee", "no-se-lee"])
def test_una_senal_justo_tras_escribir_deployment_json_no_deshace_lo_confirmado(tmp_path, lee):
    """El borde: el rename ya esta hecho y la guarda entra sin que nadie se lo haya dicho."""
    b = _con_b(tmp_path / "sb", HUMO)
    mv = b["sb"] / "bin/mv"
    sano = mv.read_text(encoding="utf-8")
    ciega = "" if lee else 'chmod 0 "$SB/transicion-en-curso.txt"; '
    _x(mv, sano.replace("\n", f"""
case "$*" in *deployment.json.nuevo*) /usr/bin/mv "$@"; {ciega}kill -TERM $PPID; exit 0 ;; esac
""", 1))
    r = _despliega(b, C, completo=True)
    assert r.returncode in (-15, 143), (r.returncode, r.stderr[-1500:])
    _x(mv, sano)
    if not lee:
        res = _resultado(b)
        assert res["resultado"] == "critico" and f"no se pudo saber si llego a confirmarse; current en {C}" in res["motivo"]
        (b["sb"] / "transicion-en-curso.txt").chmod(0o644)
    _coherente(b, C, B, cerrada=lee)
    _vuelve(b, B)
    _coherente(b, B, C)


@pytest.mark.parametrize("orden", ["completo", "rollback"])
def test_si_no_arrancan_el_desenlace_las_nombra_y_la_siguiente_orden_las_arranca(tmp_path, orden):
    b = _con_b(tmp_path / "sb", HUMO)
    _doble(b, """
if [ -e "$SB/averia" ]; then case "$1 $*" in
  "start "*|"restart "*) for u in coinalyze-ws coinalyze-derivados; do touch "$SB/parado-$u"; echo 0 > "$SB/pid-$u"; done; exit 1 ;;
esac; fi""")
    _psql(b, ESQUEMA)
    (b["sb"] / "averia").touch()
    r = _orden(b, "rollback") if orden == "rollback" else _despliega(b, C, completo=True)
    assert r.returncode == (13 if orden == "rollback" else 6), r.stderr[-1500:]
    res = _resultado(b)
    assert res["resultado"] == "critico", res
    assert set(_paradas(b)) == ({"coinalyze-ws", DERIVADOS} if orden == "rollback" else set(TODAS))
    a_mano = re.match(r"quedan PARADAS; arrancarlas: (systemctl start coinalyze-\{[a-z,]+\}); ", res["motivo"]).group(1)
    assert len(a_mano) < 170, "cabe en los 200 caracteres del aviso"
    r = subprocess.run(["bash", "-c", f"printf '%s\\n' {a_mano}"], text=True, capture_output=True, check=True)
    assert set(r.stdout.split()[2:]) == set(_paradas(b)), "la orden que da nombra las que estan paradas, y ninguna mas"
    # Sigue rota: la siguiente lo reintenta, y no por eso se niega. Arreglada, quedan como estaban.
    assert "transicion sin cerrar" in _orden(b, "status").stdout
    (b["sb"] / "averia").unlink()
    assert _orden(b, "deploy", B, GH_MAIN=B).returncode == 17
    _coherente(b, B, A)


def test_una_que_no_arranca_nunca_no_bloquea_los_despliegues(tmp_path):
    b = _con_b(tmp_path / "sb", HUMO)
    _doble(b, 'case "$*" in *start*) [ -e "$SB/averia" ] && [ "$SB/opt/current" -ef "$SB/opt/releases/' + B + '" ] && exit 1 ;; esac')
    (b["sb"] / "averia").touch()
    r = _despliega(b, C, completo=True, VENENO=C)
    assert r.returncode == 10 and _resultado(b)["resultado"] == "critico"
    r = _despliega(b, C, completo=True)  # la vuelta a B falla otra vez, y C entra
    assert r.returncode == 0, r.stderr[-1500:]
    _coherente(b, C, B)


@pytest.mark.parametrize("sale", ["bien", "falla", "kill"])
@pytest.mark.parametrize("corria", [True, False], ids=["corria", "parada"])
def test_una_sin_habilitar_vuelve_si_corria_y_si_no_vuelve_consta(tmp_path, sale, corria):
    """El camino completo para todas y arranca las habilitadas. Al volver atras, ademas, las que corrian: ni una mas."""
    b = _con_b(tmp_path / "sb", HUMO)
    (b["sb"] / f"deshabilitada-{DERIVADOS}").touch()
    if not corria:
        (b["sb"] / f"parado-{DERIVADOS}").touch()
        (b["sb"] / f"pid-{DERIVADOS}").write_text("0\n", encoding="utf-8")
    if sale == "falla":
        _psql(b, ESQUEMA)
    env = {"inyecta": "despues casa psql* -f *"} if sale == "kill" else {}
    r = _despliega(b, C, completo=True, **env)
    assert r.returncode == {"bien": 0, "falla": 6, "kill": -9}[sale], r.stderr[-1500:]
    if sale == "kill":
        assert _paradas(b) == list(TODAS)
        assert _orden(b, "deploy", B, GH_MAIN=B).returncode == 17
    assert _paradas(b) == ([DERIVADOS] if sale == "bien" or not corria else [])
    res = _resultado(b)
    assert res["resultado"] == ("ok" if sale == "bien" else "revertido"), res
    assert (f"arrancarlas: systemctl start {DERIVADOS}" in res["motivo"]) == (sale == "bien" and corria), res
    assert ("PARADAS" in res["motivo"]) == (sale == "bien" and corria)


@pytest.mark.parametrize("unidad", ["coinalyze-ws", DERIVADOS])
def test_si_no_se_sabe_que_corre_no_se_para_nada(tmp_path, unidad):
    b = _con_b(tmp_path / "sb", HUMO)
    efectos = _efectos(b)
    r = _despliega(b, C, completo=True, inyecta=f"falla casa systemctl is-active {unidad}")
    assert r.returncode == 18 and f"systemd no dice si {unidad} corre" in r.stderr, r.stderr[-1500:]
    assert _efectos(b) == efectos, "nada se paro"
    _coherente(b, B, A)
    r = _orden(b, "rollback", inyecta=f"falla casa systemctl is-active {unidad}")  # la vuelta atras no se niega por esto
    assert r.returncode == 0, r.stderr[-1500:]
    _coherente(b, A, B)


def test_otra_senal_mientras_la_guarda_vuelve_no_deja_nada_parado(tmp_path):
    b = _con_b(tmp_path / "sb", HUMO)
    _psql(b, ESQUEMA)
    _doble(b, '[ "$1" != start ] || kill -TERM "$PPID"')
    r = _despliega(b, C, completo=True)
    assert r.returncode == 6 and _resultado(b)["resultado"] == "revertido", (r.returncode, r.stderr[-1500:])
    _coherente(b, B, A, fuera=(C,))


def test_ni_mientras_vuelve_la_orden_siguiente(tmp_path):
    b = _con_b(tmp_path / "sb", HUMO)
    assert _despliega(b, C, completo=True, inyecta="despues casa psql* -f *").returncode == -9
    _doble(b, '[ "$1" != start ] || kill -TERM "$PPID"')
    assert _orden(b, "deploy", B, GH_MAIN=B).returncode == 17
    _coherente(b, B, A, fuera=(C,))


@pytest.mark.parametrize("sale", ["bien", "falla"])
def test_el_recuperador_que_no_vuelve_a_arrancar_consta(tmp_path, sale):
    b = _con_b(tmp_path / "sb", HUMO)
    timer = "coinalyze-recupera.timer"
    (b["sb"] / "units" / timer).write_text("[Timer]\n", encoding="utf-8")
    if sale == "falla":
        _psql(b, ESQUEMA)
    r = _despliega(b, C, completo=True, inyecta=f"falla casa systemctl start {timer}")
    assert r.returncode == (0 if sale == "bien" else 6), r.stderr[-1500:]
    res = _resultado(b)
    assert res["resultado"] == ("ok" if sale == "bien" else "critico")
    assert f"quedan PARADAS; arrancarlas: systemctl start {timer}" in res["motivo"]


@pytest.mark.parametrize("siguiente", ["deploy", "rollback"])
def test_kill_con_todo_parado_y_deployment_json_ilegible_la_siguiente_orden_arranca(tmp_path, siguiente):
    b = _con_b(tmp_path / "sb", HUMO)
    assert _despliega(b, C, completo=True, inyecta="despues casa psql* -f *").returncode == -9
    assert _paradas(b) == list(TODAS)
    f = b["sb"] / "deployment.json"
    f.chmod(0)
    r = _despliega(b, C) if siguiente == "deploy" else _orden(b, "rollback")
    f.chmod(0o644)
    assert r.returncode == 12, (r.returncode, r.stderr[-1500:])  # la que se pidio no puede; la que quedo a medias, deshecha
    _coherente(b, B, A, fuera=(C,))


def test_kill_tras_cambiar_current_y_no_se_sabe_si_esta_confirmada_dice_que_esta_parado(tmp_path):
    b = _con_b(tmp_path / "sb", HUMO)
    assert _despliega(b, C, completo=True, inyecta="despues casa mv -Tf *").returncode == -9
    f = b["sb"] / "deployment.json"
    f.chmod(0)
    r = _orden(b, "deploy", C, GH_MAIN=C)
    f.chmod(0o644)
    assert r.returncode == 11 and _paradas(b) == list(TODAS), r.stderr[-1500:]
    res = _resultado(b)
    assert res["resultado"] == "critico" and res["motivo"].startswith("quedan PARADAS; arrancarlas: systemctl start coinalyze-{api,")
    assert f"a {C}, donde sigue current, llego a confirmarse; nada se ha tocado" in res["motivo"]
    _vuelve(b, A)
    _coherente(b, A, B, fuera=(C,))


# Dos averias a la vez. El golpe lo da el doble de la orden que las sufre, y dura hasta que ella acaba.
AVERIAS = {
    "transicion": 'chmod 0 "$SB/transicion-en-curso.txt"',
    "estado": 'chmod 0 "$SB/deployment.json"',
    "systemd": 'touch "$SB/systemd-mudo"',
    "disco": 'touch "$SB/disco-lleno"; mv "$SB/log/deploy.log" "$SB/log/sano"; ln -s /dev/full "$SB/log/deploy.log"\n'
             'for f in deployment.json transicion-en-curso.txt unidades-retiradas.txt; do ln -sfn /dev/full "$SB/$f.nuevo"; done',
    "senal": 'kill -TERM "$1"',
}
# (orden, donde cae el golpe): con todo parado y current en B; con todo parado y current en C; y corriendo ya el que no pasa.
MOMENTOS = [("completo", "antes"), ("completo", "cambiado"), ("parcial", "humo"), ("rollback", "humo")]


@pytest.mark.parametrize("orden,donde", MOMENTOS, ids=["-".join(m) for m in MOMENTOS])
@pytest.mark.parametrize("dos", [pytest.param(d, id="+".join(d)) for d in combinations(AVERIAS, 2)])
def test_dos_averias_a_la_vez(tmp_path, dos, orden, donde):
    b = _con_b(tmp_path / "sb", HUMO)
    sb = b["sb"]
    _x(sb / "golpe", '#!/usr/bin/env bash\n[ ! -e "$SB/dado" ] || exit 0\ntouch "$SB/dado"\nexport INY_NO=1\n'
       + "\n".join(AVERIAS[a] for a in dos) + "\n")
    _doble(b, """
if [ -e "$SB/systemd-mudo" ]; then echo 'Failed to connect to bus: Connection refused' >&2; exit 1; fi""")
    _x(sb / "bin/mktemp", """#!/usr/bin/env bash
f="$(/usr/bin/mktemp "$@")" || exit 1
[ ! -e "$SB/disco-lleno" ] || [ -d "$f" ] || ln -sfn /dev/full "$f"
echo "$f"
""")
    if donde == "antes":
        _psql(b, 'case "$*" in *" -f "*) bash "$SB/golpe" "$PPID"; exit 3 ;; esac; echo 0')
    elif donde == "cambiado":
        _doble(b, '[ "$1" != daemon-reload ] || bash "$SB/golpe" "$PPID"')
    else:  # el humo es hijo de un $(...) del envoltorio: la senal, al envoltorio
        _doble(b, 'case "$*" in restart*coinalyze-api*) bash "$SB/golpe" "$PPID" ;; esac')
    r = _orden(b, "rollback", VENENO=A) if orden == "rollback" else _despliega(b, C, completo=orden == "completo", VENENO=C)
    assert (sb / "dado").exists() and r.returncode != 0, r.stderr[-1500:]
    cola = r.stderr[-3000:]
    paradas = _paradas(b)
    # Se levantan las averias.
    for f in ("transicion-en-curso.txt", "deployment.json"):
        if (sb / f).exists():
            (sb / f).chmod(0o644)
    (sb / "systemd-mudo").unlink(missing_ok=True)
    if "disco" in dos:
        (sb / "disco-lleno").unlink()
        (sb / "log/sano").rename(sb / "log/deploy.log")
        for f in ("deployment.json", "transicion-en-curso.txt", "unidades-retiradas.txt"):
            (sb / f"{f}.nuevo").unlink(missing_ok=True)
    abierta = (sb / "transicion-en-curso.txt").exists()
    if "systemd" not in dos:
        assert paradas == [], cola
        _coherente(b, B, A, fuera=(C,))
        assert not abierta
    else:
        # Con systemd mudo nadie puede arrancar nada: se dice cuales, con su orden, y queda abierta para la siguiente.
        assert abierta and "transicion sin cerrar" in _orden(b, "status").stdout, cola
        if paradas:
            nombres = ",".join(u.removeprefix("coinalyze-") for u in paradas)
            assert f"systemd no contesta y pueden estar PARADAS: systemctl start coinalyze-{{{nombres}}}" in cola
        if "disco" not in dos:
            res = _resultado(b)
            assert res["resultado"] == "critico" and res["motivo"].startswith("systemd no contesta y pueden estar PARADAS: "), res
    if "disco" not in dos and {"transicion", "estado"} & set(dos):
        assert _resultado(b)["resultado"] == "critico", _resultado(b)
    _psql(b, "echo 0")
    if orden == "rollback":
        _vuelve(b, A)
        _coherente(b, A, B, fuera=(C,))
    else:
        r = _despliega(b, C, completo=orden == "completo")
        assert r.returncode == 0, r.stderr[-2000:]
        _coherente(b, C, B)


# --- punto 2: los mutantes que nadie cazaba ----------------------------------------------------------------------------
def test_si_no_se_lee_current_el_release_que_corre_no_se_toca(tmp_path):
    b = _con_b(tmp_path / "sb", HUMO)
    d = b["app"] / "releases" / B
    antes = d.stat().st_ino, (d / "app/api.py").stat().st_ino
    r = _despliega(b, B, inyecta="falla casa readlink -f *current")
    assert r.returncode == 11
    assert (d.stat().st_ino, (d / "app/api.py").stat().st_ino) == antes, "se reconstruyo encima del que corre"
    _coherente(b, B, A)


def test_unidades_retiradas_que_no_se_deja_leer_no_es_ninguna(tmp_path):
    b = _con_b(tmp_path / "sb", HUMO)
    _vuelve(b, A)
    f = b["sb"] / "unidades-retiradas.txt"
    f.chmod(0)
    r = _despliega(b, B)
    f.chmod(0o644)
    assert r.returncode == 18 and "no se pudo leer" in _resultado(b)["motivo"], r.stderr[-800:]
    _coherente(b, A, B)
    assert _despliega(b, B).returncode == 0
    _coherente(b, B, A)
    assert _habilitada(b, EX) and not _parada(b, EX)


def test_si_systemd_no_dice_si_corre_una_cuya_unidad_cambia_no_hay_ok(tmp_path):
    b = _con_b(tmp_path / "sb", HUMO)
    r = _despliega(b, C, inyecta="falla casa systemctl is-active --quiet coinalyze-orderflow")
    assert r.returncode == 18 and "systemd no dice si coinalyze-orderflow corre" in _resultado(b)["motivo"], r.stderr[-800:]
    _coherente(b, B, A, fuera=(C,))


def test_el_primer_reinicio_que_falla_no_corta_los_demas(tmp_path):
    """C no pasa; al volver a B, la API (la primera del plan) no se deja reiniciar: orderflow vuelve a B igual."""
    b = _con_b(tmp_path / "sb", HUMO)
    _doble(b, f"""
if [ -e "$SB/averia" ] && [ "$SB/opt/current" -ef "$SB/opt/releases/{B}" ]; then case "$*" in restart*-api) exit 1 ;; esac; fi""")
    (b["sb"] / "averia").touch()
    r = _despliega(b, C, VENENO=C)
    assert r.returncode == 10 and "systemctl no pudo reiniciar coinalyze-api" in r.stderr, r.stderr[-1500:]
    assert f"restart plan: {OF.removesuffix('.service')} restart" in r.stderr
    assert (_release(b, "coinalyze-api"), _release(b, OF)) == (C, B)
    assert _resultado(b)["resultado"] == "critico"
    (b["sb"] / "averia").unlink()
    _vuelve(b, A)
    _coherente(b, A, B, fuera=(C,))


def test_si_no_se_anota_lo_que_era_la_retirada_no_se_cierra(tmp_path):
    """unidades-retiradas.txt no se deja escribir: el rollback vale, pero queda abierto y la siguiente orden lo anota."""
    b = _con_b(tmp_path / "sb", HUMO)
    estorbo = b["sb"] / "unidades-retiradas.txt.nuevo"
    estorbo.mkdir()
    r = _orden(b, "rollback")
    assert r.returncode == 0 and "confirmada pero sin cerrar" in r.stderr, r.stderr[-1500:]
    assert _retiradas(b) == [] and (b["sb"] / "transicion-en-curso.txt").exists()
    estorbo.rmdir()
    r = _despliega(b, B)
    assert r.returncode == 0, r.stderr[-1500:]
    _coherente(b, B, A)
    assert _habilitada(b, EX) and not _parada(b, EX) and f"{EX} vuelve como estaba" in r.stderr


# --- punto 3: rc 18 tambien en el camino completo ------------------------------------------------------------------------
@pytest.mark.parametrize("cae", [EX.removesuffix(".service"), "coinalyze-ingest"], ids=["la-que-vuelve", "otra"])
def test_la_que_vuelve_y_no_arranca_da_18_y_su_nombre_en_el_camino_completo(tmp_path, cae):
    b = _con_b(tmp_path / "sb", HUMO)
    _pon(b, True, True, del_despliegue=True)
    _vuelve(b, A)
    _doble(b, f"""
if [ -e "$SB/averia" ] && [ "$SB/opt/current" -ef "$SB/opt/releases/{B}" ]; then case "$*" in *start*{cae}*) exit 1 ;; esac; fi""")
    (b["sb"] / "averia").touch()
    r = _despliega(b, B, completo=True)
    res = _resultado(b)
    if cae == "coinalyze-ingest":
        assert (r.returncode, res["motivo"]) == (1, "rc=1"), "el de siempre: no es la que vuelve"
    else:
        assert r.returncode == 18, (r.returncode, res)
        assert res["motivo"] == f"unidades: {EX} corria antes del rollback que la retiro y no se pudo arrancar"
    assert res["resultado"] == "revertido"
    _coherente(b, A, B, fuera=(B,))
    assert _retiradas(b) == [f"{EX} retirada-habilitada-activa"], "el siguiente aun sabe como estaba"
    (b["sb"] / "averia").unlink()
    r = _despliega(b, B, completo=True)
    assert r.returncode == 0, r.stderr[-1500:]
    _coherente(b, B, A)
    assert _habilitada(b, EX) and not _parada(b, EX)


# --- punto 4: una transicion vacia o cortada ---------------------------------------------------------------------------
def _que_hacer(r: subprocess.CompletedProcess) -> str:
    """La orden que el envoltorio da para rehacer el fichero: la linea entera, sin su fecha."""
    lineas = [x.split(" ", 1)[1] for x in r.stderr.splitlines() if " printf 'candidato " in x]
    assert len(lineas) == 1, r.stderr[-2500:]
    return lineas[0]


CORTES = {"vacia": lambda t: "", "basura": lambda t: "\0\0\0 basura", "media-linea": lambda t: t[:25],
          "dos-lineas": lambda t: "".join(t.splitlines(True)[:2]), "sin-el-ultimo-fin-de-linea": lambda t: t[:-1]}
MURIO = {  # donde murio: hay unidades de C y current en B; todo parado; current en C; confirmada y sin cerrar
    "unidades": (False, f"despues casa mv *{OF}.new *", B), "parado": (True, "despues casa psql* -f *", B),
    "cambiado": (True, "despues casa systemctl daemon-reload", C), "confirmada": (False, "despues casa mv *deployment.json", C)}


@pytest.mark.parametrize("murio", MURIO)
@pytest.mark.parametrize("corte", CORTES)
def test_una_transicion_vacia_o_cortada_dice_la_orden_exacta_y_esa_orden_vale(tmp_path, corte, murio):
    completo, inyecta, enlace = MURIO[murio]
    b = _con_b(tmp_path / "sb", HUMO)
    assert _despliega(b, C, completo=completo, inyecta=inyecta).returncode == -9
    f = b["sb"] / "transicion-en-curso.txt"
    entero = f.read_text(encoding="utf-8")
    entero = entero[:entero.index("conmuta")] if "conmuta" in entero else entero  # estado, la ultima de las que hacen falta
    fecha = f.stat().st_mtime_ns
    f.write_text(CORTES[corte](entero), encoding="utf-8")
    os.utime(f, ns=(fecha, fecha))
    roto, unidades, paradas = f.read_bytes(), _instaladas(b), _paradas(b)
    for args in (("rollback",), ("deploy", C)):  # las dos se niegan, y repetidas: no se borra solo
        r = _orden(b, *args, GH_MAIN=C)
        assert r.returncode == 11, (r.returncode, r.stderr[-1500:])
        assert (f.read_bytes(), _current(b), _instaladas(b), _paradas(b)) == (roto, enlace, unidades, paradas)
    assert f"{f} tiene {len(roto)} bytes: " in r.stderr and "le falta:" in r.stderr
    assert (corte == "vacia") == ("''; le falta: candidato anterior origen camino estado" in r.stderr)
    assert f"cortada o ilegible: toda orden sale con rc 11 hasta rehacer {f}" in _orden(b, "status").stdout
    res = _resultado(b)
    assert res["resultado"] == "critico" and "docs/ROLLBACK.md" in res["motivo"], res
    assert res["motivo"].startswith("quedan PARADAS; arrancarlas: systemctl start coinalyze-{api,") == bool(paradas)
    orden = _que_hacer(r)
    assert orden.endswith(f" > {f}")
    subprocess.run(["bash", "-c", orden], check=True)
    if murio == "confirmada":  # C estaba confirmado: se cierra, no se deshace
        assert _orden(b, "deploy", C, GH_MAIN=C).returncode == 17
        _coherente(b, C, B)
        _vuelve(b, B)
        _coherente(b, B, C)
    else:
        assert _orden(b, "deploy", B, GH_MAIN=B).returncode == 17
        _coherente(b, B, A, fuera=(C,))
        _vuelve(b, A)
        _coherente(b, A, B, fuera=(C,))


def test_entera_por_los_pelos_no_es_cortada(tmp_path):
    """El borde de arriba por el otro lado: con el ultimo fin de linea puesto, la cierra ella sola."""
    b = _con_b(tmp_path / "sb", HUMO)
    assert _despliega(b, C, inyecta=f"despues casa mv *{OF}.new *").returncode == -9
    assert _log(b, "transicion-en-curso.txt").splitlines()[-1].startswith("estado ")
    _vuelve(b, A)
    _coherente(b, A, B, fuera=(C,))


def test_sin_deployment_json_legible_no_se_inventa_la_orden(tmp_path):
    b = _con_b(tmp_path / "sb", HUMO)
    assert _despliega(b, C, inyecta=f"despues casa mv *{OF}.new *").returncode == -9
    (b["sb"] / "transicion-en-curso.txt").write_text("", encoding="utf-8")
    f = b["sb"] / "deployment.json"
    f.chmod(0)
    r = _despliega(b, C)
    f.chmod(0o644)
    assert r.returncode == 11 and "printf 'candidato" not in r.stderr and "deployment.json: no se lee" in r.stderr
    assert "no se puede decir como rehacerlo" in r.stderr


def test_un_lector_que_muere_no_es_una_transicion_rota(tmp_path):
    b = _con_b(tmp_path / "sb", HUMO)
    assert _despliega(b, C, inyecta=f"despues casa mv *{OF}.new *").returncode == -9
    sano = _parchea(b, "\ntrans(){\n", '\ntrans(){\n  [ "$BASHPID" = "$PADRE" ] || kill -9 "$BASHPID"\n')
    _parchea(b, "\nrecover_interrupted(){\n", '\nrecover_interrupted(){\n  PADRE=$BASHPID\n')
    r = _orden(b, "rollback")
    assert r.returncode == 11 and "que esta entero: repetir la orden" in r.stderr, r.stderr[-1500:]
    assert "printf 'candidato" not in r.stderr
    _x(b["wrapper"], sano)
    _vuelve(b, A)
    _coherente(b, A, B, fuera=(C,))


@pytest.mark.parametrize("completo", [False, True], ids=["parcial", "completo"])
def test_si_se_perdio_que_current_ya_habia_cambiado_no_se_queda_nadie_en_el_candidato(tmp_path, completo):
    """El corte se lleva solo la ultima linea, «conmuta»: el enlace dice que si cambio."""
    b = _con_b(tmp_path / "sb", HUMO)
    r = _despliega(b, C, completo=completo, inyecta="despues casa systemctl *start*coinalyze-daily*" if completo
                   else "despues casa systemctl restart coinalyze-orderflow")
    assert r.returncode == -9 and _release(b, OF) == C
    f = b["sb"] / "transicion-en-curso.txt"
    f.write_text(re.sub(r"(?m)^conmuta.*\n", "", f.read_text(encoding="utf-8")), encoding="utf-8")
    assert _orden(b, "deploy", B, GH_MAIN=B).returncode == 17
    _coherente(b, B, A, fuera=(C,))
    assert _resultado(b)["resultado"] == "revertido"


def test_el_documento_da_la_misma_orden_que_el_envoltorio():
    raiz = Path(__file__).resolve().parents[1]
    texto = (raiz / "deploy/140/deploy-coinalyze").read_text(encoding="utf-8")
    forma = re.search(r"printf 'candidato [^']+ a-mano[^']+'", texto).group(0)
    doc = (raiz / "docs/ROLLBACK.md").read_text(encoding="utf-8")
    assert forma in doc and "/var/lib/coinalyze/transicion-en-curso.txt" in doc
