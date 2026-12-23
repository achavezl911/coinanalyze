"""DSYNC-R: antes de copiar una unidad de un release se mira si ese fichero es el que se puso. Uno danado no sustituye a ninguna; con las
instaladas bien, deploy y rollback siguen; y si no se puede seguir, no se toca nada y se dice como salir.

Sobre el banco de test_deploy_transicion: C es el activo y B el anterior. La lista de C (.en-disco) la hace el envoltorio.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
from pathlib import Path

import pytest
from test_deploy_reinicio import PARTOF, SERVICIOS
from test_deploy_transicion import (
    HUMO,
    LI,
    MANIF,
    NT,
    OF,
    B,
    C,
    E,
    _con_b,
    _despliega,
    _instaladas,
    _orden,
    _parada,
    _sin_lista,
)
from test_deploy_unidades import _banco_u
from test_deploy_wrapper import NUEVO, _current, _entrega, _log, _resultado, _x

LISTA, MARCA = "releases/.{}.en-disco", "releases/.{}.sin-comprobar"
FUENTE = {d: f"deploy/140/u{i}" for i, d in enumerate(MANIF[C])}  # donde tiene C la de cada destino
DANOS = {"vacia": lambda t: "", "falta": lambda t: None, "mitad": lambda t: t[:len(t) // 2], "un-byte": lambda t: t[:-1],
         "otra": lambda t: t.replace("orderflow", "0rderfl0w").replace("timer", "t1mer")}  # lo mismo de largo
SE_VE_SIN_LISTA = ("vacia", "falta")


def _banco(raiz: Path, lista: str = "con") -> dict:
    b = _con_b(raiz / "sb", HUMO)
    r = _despliega(b, C)
    assert r.returncode == 0, r.stderr[-2000:]
    if lista == "sin":
        _sin_lista(b, C)
    for viejo, nuevo in (
        ('  show) n=0;', '  show) case "$*" in *ActiveEnter*) [ -z "${SYSTEMD_MUDO:-}" ] || exit 1\n'
         '    [ ! -f "$SB/arranco-${!#}" ] || { cat "$SB/arranco-${!#}"; exit 0; } ;; esac; n=0;'),
    ):
        doble = b["sb"] / "bin/doble-systemctl"
        texto = doble.read_text(encoding="utf-8")
        assert texto.count(viejo) == 1
        _x(doble, texto.replace(viejo, nuevo))
    # Lo que GitHub da de un fichero de un commit: el del release como se construyo, que se guarda aqui.
    shutil.copytree(b["app"] / "releases", b["sb"] / "github", symlinks=True)
    curl = b["sb"] / "bin/curl"
    curl.rename(b["sb"] / "bin/doble-curl")
    _x(curl, """#!/bin/bash
case "${!#}" in */contents/*) ;; *) exec "$SB/bin/doble-curl" "$@" ;; esac
u=${!#}; u=${u#https://api.github.com/repos/achavezl911/coinanalyze/contents/}
while [ "$1" != -o ]; do shift; done
exec cp "$SB/github/${u#*\\?ref=}/${u%\\?ref=*}" "$2"
""")
    return b


def _pon(f: Path, texto: str | None) -> None:
    f.unlink(missing_ok=True)
    if texto is not None:
        f.write_text(texto, encoding="utf-8")


def _dana(b: dict, dst: str, como: str, donde: str) -> str | None:
    texto = DANOS[como](MANIF[C][dst])
    if donde != "instalada":
        _pon(b["app"] / "releases" / C / FUENTE[dst], texto)
    if donde != "activo":
        _pon(b["sb"] / "units" / dst, texto)
    return texto


def _para(b: dict, u: str, arranco: int) -> None:
    (b["sb"] / f"parado-{u}").touch()
    (b["sb"] / f"pid-{u}").write_text("0\n", encoding="utf-8")
    (b["sb"] / f"arranco-{u}").write_text(f"{arranco}\n", encoding="utf-8")


def _foto(b: dict, *menos: str) -> dict[str, tuple]:
    """Todo lo que hay, menos los registros, el candado y los apuntes de los dobles; con su fecha, por si se reescribe igual."""
    sb = b["sb"]
    fuera = re.compile(r"^(log/|fuente/|bin/|github|proc/|lock$|inyecta$|cuenta$|healthz|.*\.log$|curl\.argv$|deploy-coinalyze$|pid\.n$)")
    return {n: (os.readlink(p) if p.is_symlink() else (p.read_bytes(), p.stat().st_mode, p.stat().st_mtime_ns))
            for p in sb.rglob("*") if p.is_symlink() or p.is_file()
            for n in [str(p.relative_to(sb))] if not fuera.match(n) and n not in menos}


def _corren(b: dict) -> set[str]:
    return {u for u in (*SERVICIOS, *PARTOF) if not _parada(b, u)}


def _salida(r: subprocess.CompletedProcess) -> str:
    return re.search(r"y repetir la orden: (.*)$", r.stderr, flags=re.M).group(1)


def _ejecuta(b: dict, orden: str) -> None:
    if m := re.match(r"S=([0-9a-f]{40}); ", orden):  # para 143. Letra por letra, en test_dsynct_entrega; aqui, lo que hace en 140
        shutil.rmtree(b["sb"] / "fuente")
        shutil.copytree(b["sb"] / "github" / m[1], b["sb"] / "fuente", ignore=shutil.ignore_patterns(".venv"))
        r = _orden(b, "deploy", *_entrega(b, m[1]), m[1], GH_MAIN=E)
        assert r.returncode in (16, 17) and "rehecho con la entrega" in r.stderr, r.stderr[-1500:]
        return
    r = subprocess.run(["bash", "-c", orden], env=b["env"], text=True, capture_output=True, check=False)
    assert r.returncode == 0, (orden, r.stderr)


# --- decisiones 1, 2 y 3: la tabla -----------------------------------------------------------------------------------------------
TABLA = [(como, donde, orden, lista) for como in DANOS for donde in ("activo", "instalada", "ambas")
         for orden in ("deploy", "rollback") for lista in ("con", "sin")]


def caso(raiz: Path, como: str, donde: str, orden: str, lista: str):
    b = _banco(raiz, lista)
    danada = _dana(b, OF, como, donde)
    return b, danada, _despliega(b, B) if orden == "deploy" else _orden(b, "rollback")


@pytest.mark.parametrize("como,donde,orden,lista", TABLA)
def test_un_fichero_danado_en_el_activo_no_niega_ni_se_copia(tmp_path, como, donde, orden, lista):
    b, danada, r = caso(tmp_path, como, donde, orden, lista)
    assert r.returncode == 0, r.stderr[-2500:]
    assert _current(b) == B and _instaladas(b)[OF] == MANIF[B][OF] and _corren(b) == {*SERVICIOS, *PARTOF}
    assert not list((b["sb"] / "units").rglob("*.nuevo*")) and _resultado(b)["resultado"] == "ok"
    se_ve = lista == "con" or como in SE_VE_SIN_LISTA
    assert (f"{FUENTE[OF]}, en el release {C}, " in r.stderr) == (se_ve and donde != "instalada"), r.stderr[-2500:]
    prev, apartada = _instaladas(b, ".prev").get(OF), _instaladas(b, ".apartada").get(OF)
    if donde == "activo":
        # Lo que habia puesto al entrar B: la buena, sin que nada la sustituyera. Sin lista, la cortada que conserva su seccion no se
        # distingue de una buena: como hasta ahora, y la buena queda en .apartada.
        assert (prev, apartada) == ((MANIF[C][OF], None) if se_ve else (danada, MANIF[C][OF]))
    elif donde == "instalada":
        assert prev == MANIF[C][OF] and apartada == (danada or None)
        assert "unidades repuestas: " + OF in _resultado(b)["motivo"]
    else:
        assert (prev, apartada) == (danada, None)


@pytest.mark.parametrize("orden", ["deploy", "rollback"])
@pytest.mark.parametrize("como", ["vacia", "falta", "un-byte"])
def test_el_manifiesto_danado_no_deja_rastro_ni_niega(tmp_path, como, orden):
    b = _banco(tmp_path)
    f = b["app"] / "releases" / C / "deploy/140/unidades.txt"
    _pon(f, DANOS[como](f.read_text(encoding="utf-8")))
    (b["sb"] / "units" / LI).write_text("", encoding="utf-8")  # y aun asi se sabe cual es la suya: la lista lo dice
    r = _despliega(b, B) if orden == "deploy" else _orden(b, "rollback")
    assert r.returncode == 0 and f"deploy/140/unidades.txt, en el release {C}, " in r.stderr, r.stderr[-2000:]
    assert f"units: {LI} estaba vacia: repuesta la del release {C}" in r.stderr
    assert not list((b["sb"] / "units").rglob("*.nuevo*")) and _instaladas(b)[LI] == MANIF[B][LI]


@pytest.mark.parametrize("orden", ["deploy", "rollback"])
def test_el_manifiesto_vacio_sin_lista(tmp_path, orden):
    b = _banco(tmp_path, "sin")
    (b["app"] / "releases" / C / "deploy/140/unidades.txt").write_text("", encoding="utf-8")
    r = _despliega(b, B) if orden == "deploy" else _orden(b, "rollback")
    assert r.returncode == 0 and "unidades.txt, en el release" in r.stderr, r.stderr[-2000:]
    assert _current(b) == B and not list((b["sb"] / "units").rglob("*.nuevo*")) and "bad unit" not in r.stderr


def test_si_el_despliegue_falla_la_vuelta_tampoco_copia_la_danada(tmp_path):
    b = _banco(tmp_path)
    _dana(b, OF, "mitad", "activo")
    antes = _instaladas(b)
    r = _despliega(b, B, VENENO=B)
    assert r.returncode == 10 and _resultado(b)["resultado"] == "revertido", r.stderr[-2000:]
    assert _current(b) == C and _instaladas(b) == antes and not _instaladas(b, ".apartada")


def test_un_release_sin_lista_no_da_por_bueno_lo_vacio_al_hacerla(tmp_path):
    b = _banco(tmp_path, "sin")
    _dana(b, OF, "vacia", "activo")
    r = _despliega(b, B, VENENO=B)  # hace la lista de C con su unidad vacia, y vuelve
    assert r.returncode == 10 and (b["app"] / LISTA.format(C)).exists()
    r = _despliega(b, B)
    assert r.returncode == 0 and f"{FUENTE[OF]}, en el release {C}, esta vacio" in r.stderr, r.stderr[-2000:]
    r = _orden(b, "rollback")  # y volver a C pide rehacerla: con la orden que da, basta
    assert r.returncode == 12 and "esta vacio" in r.stderr
    _ejecuta(b, _salida(r))
    r = _orden(b, "rollback")
    assert r.returncode == 0 and _instaladas(b)[OF] == MANIF[C][OF], r.stderr[-2000:]


@pytest.mark.parametrize("queda,vale", [("[Unit]\nDescription=x\n[Servic", False), ("[Unit]\nDescription=x\n#[Service]\n", False),
                                        ("[Unit]\nDescription=x\n[Service]", True)])
def test_sin_lista_el_borde_es_que_este_su_seccion(tmp_path, queda, vale):
    """Un byte a cada lado: sin su seccion esta danada; con ella no se distingue de una buena, y es como hasta ahora."""
    b = _banco(tmp_path, "sin")
    (b["app"] / "releases" / C / FUENTE[OF]).write_text(queda, encoding="utf-8")
    r = _orden(b, "deploy", C, GH_MAIN=C)
    assert r.returncode == 17 and ("no tiene su seccion" in r.stderr) != vale, r.stderr
    assert _instaladas(b)[OF] == (queda if vale else MANIF[C][OF])


def test_las_unidades_del_repo_tienen_su_seccion(tmp_path):
    b = _banco_u(tmp_path, {"app/api.py": "# cambio\n"})
    assert _orden(b, "deploy", NUEVO).returncode == 0
    (b["app"] / LISTA.format(NUEVO)).unlink()
    r = _orden(b, "deploy", NUEVO)
    assert r.returncode == 17 and "units" not in r.stderr, r.stderr


# --- decisiones 2 y 5: negarse sin tocar nada, y como se sale -------------------------------------------------------------------
@pytest.mark.parametrize("lista", ["con", "sin"])
@pytest.mark.parametrize("como", ["vacia", "falta"])
def test_si_no_la_trae_nadie_se_niega_y_la_orden_que_da_basta(tmp_path, como, lista):
    b = _banco(tmp_path, lista)
    _dana(b, NT, como, "ambas")
    for vez in range(2):
        antes = _foto(b)
        r = _despliega(b, E)  # E no nombra el timer: se quedaria roto
        assert r.returncode == 18 and f"{NT}: no vale la instalada" in r.stderr, r.stderr[-2000:]
        if (lista, vez) == ("sin", 0):  # hacer la lista del release activo si es tocar algo, y se dice
            assert f"no se ha cambiado mas que esto: apuntado lo que mide el release {C}" in r.stderr
            assert _foto(b, f"opt/{LISTA.format(C)}", f"opt/{MARCA.format(C)}") == antes
        else:
            assert "nada se ha tocado" in r.stderr and _foto(b) == antes
    _ejecuta(b, _salida(r))
    r = _despliega(b, E)
    assert r.returncode == 0 and _instaladas(b)[NT] == MANIF[C][NT], r.stderr[-2000:]


def test_en_una_vuelta_la_que_el_anterior_no_tenia_se_retira_y_la_que_se_queda_se_niega(tmp_path):
    b = _banco(tmp_path)
    _dana(b, NT, "vacia", "ambas")
    copia = tmp_path / "copia"
    shutil.copytree(b["sb"], copia, symlinks=True)
    r = _orden(b, "rollback")
    assert r.returncode == 0 and NT not in _instaladas(b), r.stderr[-2000:]
    shutil.rmtree(b["sb"])
    shutil.copytree(copia, b["sb"], symlinks=True)
    cambiadas = b["sb"] / "unidades-cambiadas.txt"  # si no consta como nueva, B no la quita, y tampoco la trae
    cambiadas.write_text("".join(x for x in cambiadas.read_text(encoding="utf-8").splitlines(True) if NT not in x), encoding="utf-8")
    antes = _foto(b)
    r = _orden(b, "rollback")
    assert r.returncode == 18 and "nada se ha tocado" in r.stderr and _foto(b) == antes, r.stderr[-2000:]
    _ejecuta(b, _salida(r))
    r = _orden(b, "rollback")
    assert r.returncode == 0 and _instaladas(b)[NT] == MANIF[C][NT], r.stderr[-2000:]


def _sync_falla(b: dict, casa: str) -> None:
    f = b["sb"] / "bin/sync"
    f.write_text(f.read_text(encoding="utf-8").replace(
        "for f; do", f'for f; do case "$f" in {casa}) echo "sync: E/S" >&2; exit 1 ;; esac;', 1), encoding="utf-8")


def _api(b: dict, r: str) -> None:
    (b["app"] / "releases" / r / "app/api.py").write_text("", encoding="utf-8")


def _con_las_dos_listas(b: dict) -> None:
    r = _orden(b, "rollback")
    assert r.returncode == 0
    r = _orden(b, "rollback")
    assert r.returncode == 0 and _current(b) == C, r.stderr[-1500:]


NIEGAN = {  # nombre: (rc, si nada se ha tocado, lo que pasa antes, la orden)
    "activo-danado": (11, True, lambda b: _api(b, C), lambda b: _despliega(b, B)),
    "activo-danado-y-una-repuesta": (11, False, lambda b: (_api(b, C), _dana(b, LI, "vacia", "instalada")), lambda b: _despliega(b, B)),
    "activo-danado-y-otra-parada": (11, False, lambda b: (_api(b, C), _dana(b, LI, "vacia", "instalada"), _para(b, "coinalyze-libro", 0)),
                                    lambda b: _despliega(b, B)),
    "destino-danado": (12, True, lambda b: (_con_las_dos_listas(b), _api(b, B)), lambda b: _orden(b, "rollback")),
    "current-no-se-lee": (11, True, lambda b: None, lambda b: _despliega(b, B, inyecta="falla casa readlink -f *current")),
    "sin-sitio-en-releases": (12, True, lambda b: _sync_falla(b, f"*.{B}.en-disco.nuevo"), lambda b: _despliega(b, B)),
    "unidades-sin-sincronizar": (11, False, lambda b: _sync_falla(b, "*/units"), lambda b: _despliega(b, B)),
    "transicion-parcial": (12, False, lambda b: _sync_falla(b, "*/transicion-en-curso.txt.nuevo"), lambda b: _despliega(b, B)),
    "transicion-completo": (12, False, lambda b: _sync_falla(b, "*/transicion-en-curso.txt.nuevo"),
                            lambda b: _despliega(b, B, completo=True)),
    "transicion-rollback": (12, True, lambda b: (_con_las_dos_listas(b), _sync_falla(b, "*/transicion-en-curso.txt.nuevo")),
                            lambda b: _orden(b, "rollback")),
    "systemd-no-contesta": (18, False, lambda b: None,
                            lambda b: _despliega(b, B, completo=True, inyecta="falla casa systemctl is-active coinalyze-api")),
    "transicion-rota": (11, True, lambda b: _pon(b["sb"] / "transicion-en-curso.txt", ""), lambda b: _despliega(b, B)),
    "confirmada-sin-cerrar": (11, False, lambda b: _despliega(b, E, inyecta="despues casa mv *deployment.json"),
                              lambda b: _despliega(b, B, inyecta="falla casa mv *unidades-en-curso.txt *")),
}


@pytest.mark.parametrize("caso", NIEGAN)
def test_nada_se_ha_tocado_solo_si_es_verdad(tmp_path, caso):
    rc, nada, antes_de, orden = NIEGAN[caso]
    b = _banco(tmp_path)
    antes_de(b)
    foto = _foto(b, "ultimo-despliegue.json")  # el desenlace es donde se cuenta; no es lo que se cuenta
    r = orden(b)
    motivo = _resultado(b)["motivo"] if caso.startswith(("transicion-rota", "confirmada")) else r.stderr
    assert r.returncode == rc, r.stderr[-2500:]
    ahora = _foto(b, "ultimo-despliegue.json")
    assert (ahora == foto) == nada, {k for k in {*foto, *ahora} if foto.get(k) != ahora.get(k)}
    assert ("nada se ha tocado" in motivo) == nada and ("no se ha cambiado mas que esto: " in motivo) != nada, motivo[-1500:]
    if caso == "activo-danado-y-una-repuesta":
        assert f"no se ha cambiado mas que esto: unidades repuestas: {LI} (estaba vacia)" in motivo
    if caso == "activo-danado-y-otra-parada":
        assert "arrancadas: coinalyze-libro" in motivo


# --- decision 6: lo que falta en los dos releases -------------------------------------------------------------------------------
def test_lo_que_falta_en_los_dos_releases_dice_como_se_sale(tmp_path):
    b = _banco(tmp_path)
    _con_las_dos_listas(b)
    for x in (B, C):
        (b["app"] / "releases" / x / "app/db.py").unlink(missing_ok=True)
        (b["app"] / "releases" / x / "app/comun.py").unlink()
    otra = tmp_path / "otra"
    shutil.copytree(b["sb"], otra, symlinks=True)
    r = _orden(b, "rollback")
    assert r.returncode == 12 and "app/comun.py" in r.stderr and "nada se ha tocado" in r.stderr
    assert _salida(r) == f"mv -- {b['app']}/{LISTA.format(B)} {b['app']}/{MARCA.format(B)}"
    _ejecuta(b, _salida(r))
    r = _orden(b, "rollback")
    assert r.returncode == 0 and _current(b) == B, r.stderr[-2000:]
    shutil.rmtree(b["sb"])
    shutil.copytree(otra, b["sb"], symlinks=True)
    r = _despliega(b, E)
    assert r.returncode == 11 and f"para salir, como root: {b['wrapper']} rollback\n" in r.stderr, r.stderr[-2000:]
    assert _salida(r) == f"mv -- {b['app']}/{LISTA.format(C)} {b['app']}/{MARCA.format(C)}"
    _ejecuta(b, _salida(r))
    assert _despliega(b, E).returncode == 0 and _current(b) == E


def test_el_documento_explica_el_rc_18():
    doc = (Path(__file__).parents[1] / "docs/ROLLBACK.md").read_text(encoding="utf-8")
    trozo = doc.split("### Cuando sale con rc 18", 1)[1].split("\n## ", 1)[0]
    guion = (Path(__file__).parents[1] / "deploy/140/deploy-coinalyze").read_text(encoding="utf-8")
    for texto in ("no vale la instalada, ni la del release activo", "no se pudieron reponer", "no se ha cambiado mas que esto"):
        assert texto in trozo and texto in guion, texto


# --- decision 4: el servicio parado ---------------------------------------------------------------------------------------------
PARADO = {"a-mano": (123456, True), "nunca": (0, True), "deshabilitado": (0, False)}


def caso_parado(raiz: Path, quien: str, unidad: str, orden: str):
    b = _banco(raiz)
    arranco, habilitado = PARADO[quien]
    _para(b, "coinalyze-libro", arranco)
    if not habilitado:
        (b["sb"] / "deshabilitada-coinalyze-libro").touch()
    if unidad == "editada":
        (b["sb"] / "units" / LI).write_text(MANIF[C][LI] + "Nice=5\n", encoding="utf-8")
    return b, _despliega(b, B) if orden == "deploy" else _orden(b, "rollback")


@pytest.mark.parametrize("orden", ["deploy", "rollback"])
@pytest.mark.parametrize("unidad", ["igual", "editada"])
@pytest.mark.parametrize("quien", PARADO)
def test_el_que_se_paro_a_mano_se_nombra_y_se_deja(tmp_path, quien, unidad, orden):
    b, r = caso_parado(tmp_path, quien, unidad, orden)
    assert r.returncode == 0, r.stderr[-2000:]
    nombra = "coinalyze-libro esta parada, y no por su unidad: ya habia arrancado" in r.stderr
    assert nombra == (quien == "a-mano" and unidad == "editada")
    assert not nombra or "Para arrancarla: systemctl start coinalyze-libro\n" in r.stderr
    assert ("coinalyze-libro estaba PARADA, y su unidad" in r.stderr) == (quien == "nunca" and unidad == "editada")
    # Un rollback arranca todas las habilitadas, como siempre; un deploy sin cambio de esquema, solo la que paro su unidad.
    arranca = quien != "deshabilitado" if orden == "rollback" else (quien, unidad) == ("nunca", "editada")
    assert _parada(b, "coinalyze-libro") != arranca
    if orden == "deploy" and quien == "a-mano":
        # DSYNC-S: el desenlace tambien la nombra, si su unidad estaba danada, y sin la orden: con ella la arrancaria la siguiente.
        assert ("siguen paradas: coinalyze-libro (" in _resultado(b)["motivo"]) == (unidad == "editada")
        assert "systemctl start" not in _resultado(b)["motivo"]
        assert _despliega(b, E).returncode == 0 and _parada(b, "coinalyze-libro"), "la siguiente orden tampoco"


@pytest.mark.parametrize("dice,arranca", [("0", True), ("1", False), ("", False)])
def test_el_borde_y_lo_que_no_se_sabe(tmp_path, dice, arranca):
    b = _banco(tmp_path)
    _para(b, "coinalyze-libro", 0)
    (b["sb"] / "arranco-coinalyze-libro").write_text(dice + "\n", encoding="utf-8")
    (b["sb"] / "units" / LI).write_text("", encoding="utf-8")
    r = _orden(b, "deploy", C, GH_MAIN=C, **({} if dice else {"SYSTEMD_MUDO": "1"}))
    assert r.returncode == 17 and _parada(b, "coinalyze-libro") != arranca, r.stderr
    assert ("systemd no dice si llego a arrancar" in r.stderr) == (dice == "")


def test_la_que_no_vale_ni_instalada_no_se_arranca_hasta_que_la_trae_el_que_entra(tmp_path):
    b = _banco(tmp_path)
    _dana(b, LI, "un-byte", "ambas")
    _para(b, "coinalyze-libro", 0)
    antes = len(_log(b, "efecto.log").splitlines())
    r = _orden(b, "deploy", C, GH_MAIN=C)
    assert r.returncode == 17 and len(_log(b, "efecto.log").splitlines()) == antes, r.stderr
    r = _despliega(b, B)
    assert r.returncode == 0 and not _parada(b, "coinalyze-libro") and _instaladas(b)[LI] == MANIF[B][LI], r.stderr[-2000:]
