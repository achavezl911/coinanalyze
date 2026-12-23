"""DSYNC-S: tres estados de un release danado que acababan mal. Un «entero» sin mirar el release (F3), un colector parado tras un «OK»
porque se pregunto por el con su unidad todavia vacia (F4), y un despliegue con esquema que no entraba porque parar lo que no esta
cargado da 5 (F5). Sobre el banco de test_dsyncr_unidades: C es el activo y B el anterior.
"""

from __future__ import annotations

import os
import re

import pytest
from test_deploy_reinicio import PARTOF, SERVICIOS
from test_deploy_transicion import (
    LI,
    MANIF,
    NT,
    B,
    C,
    E,
    _despliega,
    _estado,
    _instaladas,
    _orden,
    _parada,
)
from test_deploy_wrapper import _current, _log, _resultado, _x
from test_dsyncr_unidades import FUENTE, LISTA, _banco, _corren, _ejecuta, _para, _pon

TRANS, WIP = "transicion-en-curso.txt", "unidades-en-curso.txt"
LIBRO = "coinalyze-libro"
TODAS = {*SERVICIOS, *PARTOF}
DANOS = {"vacia": lambda t: "", "falta": lambda t: None, "mitad": lambda t: t[:len(t) // 2], "corte": lambda t: t[:5],
         "un-byte": lambda t: t[:-1]}
ORDENES = {"parcial": lambda b, **e: _despliega(b, B, **e), "completo": lambda b, **e: _despliega(b, B, completo=True, **e),
           "rollback": lambda b, **e: _orden(b, "rollback", **e)}
SERVICIO = {"corre": None, "a-mano": 123456, "nunca": 0, "deshabilitado": 0}


def _dana(b: dict, como: str, donde: str) -> None:
    texto = DANOS[como](MANIF[C][LI])
    if donde != "instalada":
        _pon(b["app"] / "releases" / C / FUENTE[LI], texto)
    if donde != "activo":
        _pon(b["sb"] / "units" / LI, texto)


def _servicio(b: dict, como: str) -> None:
    if SERVICIO[como] is not None:
        _para(b, LIBRO, SERVICIO[como])
    if como == "deshabilitado":
        (b["sb"] / f"deshabilitada-{LIBRO}").touch()


def _tapa(b: dict, unidad: str) -> None:
    f = b["sb"] / "units" / f"{unidad}.service"
    f.unlink()
    f.symlink_to("/dev/null")
    _para(b, unidad, 0)


# --- F4 y F5, y la tabla entera ----------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("servicio", SERVICIO)
@pytest.mark.parametrize("orden", ORDENES)
@pytest.mark.parametrize("donde", ["activo", "instalada", "ambas"])
@pytest.mark.parametrize("como", DANOS)
def test_ningun_ok_deja_algo_danado_o_parado_sin_nombrarlo(tmp_path, como, donde, orden, servicio):
    b = _banco(tmp_path)
    _dana(b, como, donde)
    _servicio(b, servicio)
    r = ORDENES[orden](b)
    motivo = _resultado(b)["motivo"]
    assert r.returncode == 0 and _current(b) == B and _instaladas(b)[LI] == MANIF[B][LI], r.stderr[-2500:]
    assert _corren(b) >= TODAS - {LIBRO}
    if donde == "activo" and servicio != "corre" and orden == "parcial":
        assert _parada(b, LIBRO)  # su unidad estaba bien: esta parada por lo que sea, y es como antes
        return
    # El camino completo y el rollback arrancan todas las habilitadas, tambien la parada a mano: como siempre.
    queda = servicio == "deshabilitado" or (servicio == "a-mano" and orden == "parcial")
    assert _parada(b, LIBRO) == queda, r.stderr[-2500:]
    if queda and donde != "activo":
        assert f"siguen paradas: {LIBRO} (" in motivo and "systemctl start" not in motivo, motivo
        assert f"Para arrancarla: systemctl start {LIBRO}\n" in r.stderr
    else:
        assert "siguen paradas" not in motivo and "PARADAS" not in motivo, motivo


@pytest.mark.parametrize("dice,arranca", [("0", True), ("1", False), ("", False)])
def test_el_borde_de_si_llego_a_arrancar_con_los_dos_vacios(tmp_path, dice, arranca):
    b = _banco(tmp_path)
    _dana(b, "vacia", "ambas")
    _para(b, LIBRO, 0)
    (b["sb"] / f"arranco-{LIBRO}").write_text(dice + "\n", encoding="utf-8")
    r = _despliega(b, B)
    assert r.returncode == 0 and _parada(b, LIBRO) != arranca, r.stderr[-2000:]
    assert ("siguen paradas" in _resultado(b)["motivo"]) != arranca
    assert _despliega(b, E).returncode == 0 and _parada(b, LIBRO) != arranca, "la siguiente orden tampoco la arranca"


def test_mientras_no_entre_la_buena_no_se_dice_deshabilitada(tmp_path):
    b = _banco(tmp_path)
    _dana(b, "vacia", "ambas")
    _para(b, LIBRO, 0)
    r = _orden(b, "deploy", C, GH_MAIN=C)
    assert r.returncode == 17 and "deshabilitada" not in r.stderr and f"{LIBRO} esta parada; si tiene que correr" in r.stderr
    assert "is-enabled --quiet coinalyze-libro" not in _log(b, "systemctl.log").split("daemon-reload")[-1]


def test_la_vacia_que_un_rollback_retira_vuelve_como_estaba(tmp_path):
    b = _banco(tmp_path)
    (b["sb"] / "units/timers.target.wants").mkdir()
    (b["sb"] / "units/timers.target.wants" / NT).symlink_to(f"../{NT}")
    for f in (b["app"] / "releases" / C / FUENTE[NT], b["sb"] / "units" / NT):
        f.write_text("", encoding="utf-8")
    _para(b, NT, 0)
    assert _orden(b, "rollback").returncode == 0 and NT not in _instaladas(b)
    assert (b["sb"] / "unidades-retiradas.txt").read_text(encoding="utf-8").splitlines()[0] == f"{NT} retirada-habilitada-activa"


@pytest.mark.parametrize("como", ["falta", "corte"])
def test_si_corre_y_no_se_deja_parar_si_es_un_fallo(tmp_path, como):
    b = _banco(tmp_path)
    _dana(b, como, "ambas")
    doble = b["sb"] / "bin/doble-systemctl"
    texto = doble.read_text(encoding="utf-8")
    _x(doble, texto.replace('mal=0\nefecto(){', 'mal=0\n[ "$cmd" != stop ] || { echo "not loaded" >&2; exit 5; }\nefecto(){', 1))
    r = _despliega(b, B, completo=True)
    assert r.returncode == 1 and "service failed to stop: " in r.stderr and _current(b) == C, r.stderr[-2000:]
    assert "psql" not in _log(b, "psql.log") and _resultado(b)["resultado"] == "critico"


@pytest.mark.parametrize("rc", [1, 4, 6])
def test_cualquier_otro_rc_de_stop_sigue_siendo_un_fallo(tmp_path, rc):
    b = _banco(tmp_path)
    doble = b["sb"] / "bin/doble-systemctl"
    texto = doble.read_text(encoding="utf-8")
    _x(doble, texto.replace('    done; exit "$mal" ;;', f'    done; [ "$cmd" != stop ] || mal={rc}; exit "$mal" ;;', 1))
    r = _despliega(b, B, completo=True)
    assert r.returncode == rc and _current(b) == C and _corren(b) == TODAS, r.stderr[-2000:]


# --- enmascarada a mano -------------------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("orden", ORDENES)
@pytest.mark.parametrize("como", [None, *DANOS])
def test_la_enmascarada_a_mano_se_queda_y_se_nombra_con_su_orden(tmp_path, como, orden):
    b = _banco(tmp_path)
    _tapa(b, LIBRO)
    if como:
        _dana(b, como, "activo")
    r = ORDENES[orden](b)
    f = b["sb"] / "units" / LI
    assert r.returncode == 0 and _current(b) == B and _corren(b) == TODAS - {LIBRO}, r.stderr[-2500:]
    assert os.path.realpath(f) == "/dev/null" and f"siguen paradas: {LIBRO} (" in _resultado(b)["motivo"]
    r = _orden(b, "deploy", B, GH_MAIN=B)
    assert r.returncode == 17 and _parada(b, LIBRO)
    orden = re.search(rf"{LI} esta enmascarada a mano, y se deja asi\. Para que vuelva, como root: (.*)$", r.stderr, flags=re.M).group(1)
    f.unlink()  # el «unmask» del doble no lo hace
    _ejecuta(b, orden)
    assert _instaladas(b)[LI] == MANIF[B][LI] and not _parada(b, LIBRO)


# --- F3 ------------------------------------------------------------------------------------------------------------------------------
def _rota(b: dict) -> None:
    (b["sb"] / TRANS).write_text("", encoding="utf-8")


def _sin_cerrar(raiz, lista: str = "con") -> dict:
    """C confirmado y sin cerrar, con su transicion entera."""
    b = _banco(raiz, lista)
    assert _orden(b, "rollback").returncode == 0
    assert _despliega(b, C, inyecta="despues casa mv *deployment.json").returncode == -9
    assert (b["sb"] / TRANS).stat().st_size and _current(b) == C == _estado(b)["commit"]
    if lista == "sin":
        (b["app"] / LISTA.format(C)).unlink()
    return b


FICHEROS = ("app/api.py", "app/comun.py", "static/app.js", "scripts/smoke_test.sh")


@pytest.mark.parametrize("orden", ["rollback", "deploy"])
@pytest.mark.parametrize("lista", ["con", "sin"])
@pytest.mark.parametrize("cierre", ["rota", "entera"])
def test_nadie_dice_ok_sobre_un_release_danado_y_la_orden_que_da_saca(tmp_path, cierre, lista, orden):
    b = _sin_cerrar(tmp_path, lista)
    if cierre == "rota":
        _rota(b)
    for f in FICHEROS:
        (b["app"] / "releases" / C / f).write_text("", encoding="utf-8")
    r = _orden(b, "rollback") if orden == "rollback" else _despliega(b, E)
    assert r.returncode == 11 and "ROLLBACK_OK" not in r.stdout and ", entero" not in r.stderr, r.stderr[-2500:]
    if (cierre, orden) == ("rota", "deploy"):  # como hasta ahora: manda al rollback, que es quien mira
        assert "lo repara esta orden: " in r.stderr
        r = _orden(b, "rollback")
        assert r.returncode == 11
    for f in FICHEROS:
        assert re.search(rf"danado en {C}:.* {re.escape(f)}( |$)", r.stderr, flags=re.M), (f, r.stderr[-2500:])
    assert _resultado(b)["resultado"] == "critico" and FICHEROS[0] in _resultado(b)["motivo"]
    salida = re.search(r"para salir, como root: (.*)$", r.stderr, flags=re.M).group(1)
    _ejecuta(b, salida)
    assert _current(b) == B == _estado(b)["commit"] and _corren(b) == TODAS and _resultado(b)["resultado"] == "ok"
    assert not (b["sb"] / TRANS).exists() and not (b["sb"] / WIP).exists()


@pytest.mark.parametrize("quita,rc", [(1, 11), (0, 0)])
def test_un_byte_a_cada_lado(tmp_path, quita, rc):
    b = _banco(tmp_path)
    _rota(b)
    f = b["app"] / "releases" / C / "app/comun.py"
    f.write_bytes(f.read_bytes()[:-1] if quita else f.read_bytes())
    r = _orden(b, "rollback")
    assert r.returncode == rc and (f"el release activo es {C}, entero" in r.stderr) == (not quita), r.stderr[-2000:]
    assert ("smoke OK" in r.stderr) == (not quita)


@pytest.mark.parametrize("cierre", ["rota", "entera"])
def test_entero_pero_sin_pasar_su_smoke_tampoco_es_ok(tmp_path, cierre):
    b = _sin_cerrar(tmp_path)
    if cierre == "rota":
        _rota(b)
    r = _orden(b, "rollback", VENENO=C)
    if cierre == "rota":
        assert r.returncode == 13 and _resultado(b)["resultado"] == "critico" and "ROLLBACK_OK" not in r.stdout, r.stderr[-2000:]
    else:  # y sigue: volver a B es lo que se pidio
        assert r.returncode == 0 and _current(b) == B and "smoke FAILED" in r.stderr
    assert not (b["sb"] / TRANS).exists()


def test_sin_lista_se_cierra_sin_llamarlo_entero_y_repetido_vuelve_al_anterior(tmp_path):
    b = _banco(tmp_path, "sin")
    _rota(b)
    r = _orden(b, "rollback")
    assert r.returncode == 0 and "ROLLBACK_OK to " + C in r.stdout and ", entero" not in r.stderr, r.stderr[-2000:]
    assert "ningun fichero vaciado, y pasa su smoke" in r.stderr
    assert _orden(b, "rollback").returncode == 0 and _current(b) == B


def test_solo_un_fichero_de_unidad_danado_se_rehace_y_ya(tmp_path):
    b = _banco(tmp_path)
    _rota(b)
    _dana(b, "vacia", "activo")
    antes = _corren(b)
    r = _orden(b, "rollback")
    assert r.returncode == 11 and f"{FUENTE[LI]} (esta vacio)" in r.stderr, r.stderr[-2000:]
    _ejecuta(b, re.search(r"para salir, como root: (.*)$", r.stderr, flags=re.M).group(1))
    assert _current(b) == C and _corren(b) == antes and _orden(b, "deploy", C, GH_MAIN=C).returncode == 17


def test_si_el_anterior_no_consta_la_salida_nombra_otro(tmp_path):
    b = _banco(tmp_path)
    _rota(b)
    (b["app"] / "releases" / C / "app/api.py").write_text("", encoding="utf-8")
    f = b["sb"] / "deployment.json"
    f.write_text(f.read_text(encoding="utf-8").replace(B, "none"), encoding="utf-8")
    r = _orden(b, "rollback")
    linea = next(x.split(" ", 1)[1] for x in r.stderr.splitlines() if " ln -sfn " in x)
    assert r.returncode == 11
    _ejecuta(b, linea)
    assert _current(b) != C and _corren(b) == TODAS and _resultado(b)["resultado"] == "ok"


@pytest.mark.parametrize("parada,arranca", [(0, True), (123456, False)])
def test_rehecha_lo_que_el_corte_dejo_parado_arranca_y_lo_parado_a_mano_se_nombra(tmp_path, parada, arranca):
    b = _banco(tmp_path)
    _rota(b)
    _para(b, "coinalyze-derivados", parada)
    r = _orden(b, "rollback")
    assert r.returncode == 0 and _parada(b, "coinalyze-derivados") != arranca, r.stderr[-2000:]
    assert ("siguen paradas: coinalyze-derivados (" in _resultado(b)["motivo"]) != arranca


@pytest.mark.parametrize("danado", [False, True])
def test_perdida_la_transicion_y_no_la_lista_se_mira_antes_de_decir_ok(tmp_path, danado):
    """Un rollback de C a B cortado con current ya en B: sin transicion, solo queda la lista de unidades en curso."""
    b = _banco(tmp_path)
    assert _orden(b, "rollback", inyecta="despues casa systemctl restart*").returncode == -9
    (b["sb"] / TRANS).unlink()
    assert (b["sb"] / WIP).exists() and _current(b) == B
    if danado:
        (b["app"] / "releases" / B / "app/api.py").write_text("", encoding="utf-8")
    humos = r"smoke (OK|FAILED)"
    r = _orden(b, "rollback")
    assert r.returncode == (11 if danado else 0), r.stderr[-2000:]
    assert bool(re.search(humos, r.stderr)) != danado and ("ROLLBACK_OK" in r.stdout) != danado


def test_deshecha_en_un_release_danado_tambien_se_niega_y_da_la_salida(tmp_path):
    """Ni la transicion ni deployment.json, y current sin mover: se sabe que el activo es C; danado, no pasa su smoke, y sin anterior."""
    b = _banco(tmp_path)
    assert _despliega(b, E, inyecta="despues casa systemctl daemon-reload").returncode == -9
    for f in (TRANS, "deployment.json", f"opt/releases/{C}/app/api.py"):
        (b["sb"] / f).write_text("", encoding="utf-8")
    (b["app"] / LISTA.format(E)).write_text("a medias\n", encoding="utf-8")
    r = _orden(b, "rollback", VENENO=C)
    assert r.returncode == 11 and f"danado en {C}: app/api.py" in r.stderr, r.stderr[-2500:]
    _ejecuta(b, next(y.split(" ", 1)[1] for y in r.stderr.splitlines() if " ln -sfn " in y))
    assert _current(b) == B and _corren(b) == TODAS, "no al que se quedo a medio construir"


def test_rehecha_sobre_un_release_sin_manifiesto_la_que_no_vale_se_nombra(tmp_path):
    b = _banco(tmp_path, "sin")
    _rota(b)
    (b["app"] / "releases" / C / "deploy/140/unidades.txt").unlink()
    (b["sb"] / "units" / LI).write_text("", encoding="utf-8")
    _para(b, LIBRO, 0)
    r = _orden(b, "rollback")
    assert r.returncode == 0 and f"quedan PARADAS; arrancarlas: systemctl start {LIBRO}" in _resultado(b)["motivo"], r.stderr[-2000:]


@pytest.mark.parametrize("cierre", ["rota", "entera"])
def test_la_salida_saca_tambien_si_el_corte_se_llevo_las_copias_de_las_unidades(tmp_path, cierre):
    b = _sin_cerrar(tmp_path)
    if cierre == "rota":
        _rota(b)
    (b["app"] / "releases" / C / "app/api.py").write_text("", encoding="utf-8")
    for f in (b["sb"] / "units").glob("*.prev"):
        f.unlink()
    r = _orden(b, "rollback")
    assert r.returncode == 11, r.stderr[-2000:]
    _ejecuta(b, re.search(r"para salir, como root: (.*)$", r.stderr, flags=re.M).group(1))
    assert _current(b) == B and _instaladas(b) == {**MANIF[B]} and _corren(b) == TODAS


# --- decision 5 ----------------------------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("construyendo", ["", "vacia", "corte"])
def test_la_instalada_que_se_estropea_mientras_se_construye_se_ve_antes_de_parar(tmp_path, construyendo):
    """units_repara mira al empezar; construir el release tarda minutos, y vuelta_en_disco vuelve a mirar justo antes de parar."""
    b = _banco(tmp_path)
    _dana(b, "vacia", "activo")
    if construyendo:
        f = b["sb"] / "bin/runuser"
        texto = f.read_text(encoding="utf-8")
        _x(f, texto.replace("\n", f'\nprintf %s "{DANOS[construyendo](MANIF[C][LI])}" > "$SB/units/{LI}"\n', 1))
    efectos = _log(b, "efecto.log")
    r = _despliega(b, B)
    if construyendo:
        assert r.returncode == 11 and f"{LI} no es la suya" in r.stderr and _log(b, "efecto.log") == efectos, r.stderr[-2000:]
    else:
        assert r.returncode == 0


def test_sin_dano_nada_de_esto_se_nota(tmp_path):
    b = _banco(tmp_path)
    r = _despliega(b, B)
    assert r.returncode == 0 and _resultado(b)["motivo"] == "smoke OK" and "WARNING" not in r.stderr
