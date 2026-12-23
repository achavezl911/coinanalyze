"""LOG-1-R · coin-op log-bot-calla: el ajuste del rol del bot, contra un Postgres de verdad con los roles de produccion.

La puerta es la de verdad en una raiz temporal (la Maquina de test_coin_op); solo «runuser» es un doble, que en vez de cambiar
de usuario entra por el socket del cluster propio de test_log_sin_valores con su superusuario.
"""

from __future__ import annotations

import fcntl
import os
import subprocess

import pytest
from test_coin_op import DEPLOY, Maquina, foto
from test_log_sin_valores import ROL, ROLES, banco, k127  # noqa: F401 - son fixtures

TERSE = "log_error_verbosity=terse"
REINICIA = "systemctl restart coinalyze-bot"
# Sin «IN DATABASE» y sin el ajuste de log: lo que el verbo no puede cambiar de ningun rol.
FOTO_ROLES = """SELECT a.rolname, a.rolsuper, a.rolcanlogin, a.rolconnlimit, a.rolpassword, a.rolvaliduntil, s.setdatabase, s.setconfig
FROM pg_authid a LEFT JOIN pg_db_role_setting s ON s.setrole = a.oid ORDER BY 1, 7"""
PERMISOS = "SELECT relname, relacl FROM pg_class WHERE relacl IS NOT NULL ORDER BY 1"
RUNUSER = """#!/bin/bash
printf 'runuser %s\\n' "$*" >> "$TRAZA"
[[ $1 == -u && $2 == postgres && $3 == -- && $4 == psql ]] || exit 9
shift 4
if [[ $FALLO == mata && $* == *ALTER* ]]; then kill -9 $PPID; exit 1; fi
if [[ $FALLO == niega && $* == *ALTER* ]]; then echo 'ERROR: no' >&2; exit 3; fi
SITIO "$@" || exit
if [[ $FALLO == mata_despues && $* == *ALTER* ]]; then kill -9 $PPID; fi
"""


@pytest.fixture
def m(banco, tmp_path):  # noqa: F811
    m = Maquina(tmp_path)
    (m.raiz / "var/lib").mkdir(parents=True)
    (m.bin / "runuser").write_text(RUNUSER.replace("SITIO", f"'{banco.c.bin}/psql' -h '{banco.c.raiz}' -U banco"))
    m.guardado = m.raiz / "var/lib/coin-op/log-bot-calla.antes"
    banco.psql("-c", f'ALTER ROLE "{ROL}" RESET ALL')
    m.config = lambda: banco.psql("-c", f"SELECT rolconfig FROM pg_roles WHERE rolname = '{ROL}'")
    yield m
    banco.psql("-c", f'ALTER ROLE "{ROL}" RESET ALL', "-c", f'ALTER ROLE "{ROL}" PASSWORD NULL', "-f", str(ROLES))


def cambios(m):
    return [x for x in m.llamadas if "ALTER" in x]


def corta(m, *args, fallo):
    """La puerta muere de golpe (SIGKILL): ni su trap ni su registro corren."""
    env = dict(PATH=f"{m.bin}:/usr/bin:/bin", TRAZA=str(m.traza), COINOP_RAIZ=str(m.raiz), FALLO=fallo, RC_LIQ="0")
    r = subprocess.run([DEPLOY / "coin-op", "log-bot-calla", *args], env=env, capture_output=True, text=True, timeout=60)
    assert r.returncode == -9, (r.returncode, r.stdout, r.stderr)


def test_solo_mira_y_dice_lo_que_hay_y_lo_que_haria(m, banco):  # noqa: F811
    banco.psql("-c", f'ALTER ROLE "{ROL}" SET statement_timeout = 60000')
    antes = foto(m.raiz), m.config()
    texto = m.llama("log-bot-calla")
    assert texto.splitlines() == [
        f"rol {ROL}: log_error_verbosity=nada",
        "otros ajustes del rol, que no se tocan: statement_timeout=60000",
        "guardado de antes: no hay",
        f"guardaría «nada» en {m.guardado}",
        f"haría: ALTER ROLE \"{ROL}\" SET log_error_verbosity = 'terse'"]
    assert (foto(m.raiz), m.config()) == antes and cambios(m) == []


def test_escribe_dos_veces_y_deshace(m, banco, k127):  # noqa: F811
    rc, dice = k127()
    assert rc == 1 and "coin-op log-bot-calla --escribe" in dice, dice
    texto = m.llama("log-bot-calla", "--escribe")
    assert m.config() == f"{{{TERSE}}}" and m.guardado.read_text() == "nada\n"
    assert m.guardado.parent.stat().st_mode & 0o777 == 0o700
    assert len(cambios(m)) == 1 and texto.count("en vigor: ") == 1
    assert f"en vigor: rol {ROL} {TERSE}; una conexión nueva suya toma terse" in texto
    assert REINICIA in texto and not any(x.startswith("systemctl") for x in m.llamadas)  # lo dice y no lo hace
    assert k127() == (0, "AMBAR: 20-coinalyze-reinicio.conf sin instalar\n")
    antes = foto(m.raiz)
    texto = m.llama("log-bot-calla", "--escribe")  # la segunda: ni cambia el rol ni pisa lo guardado
    assert "nada que cambiar" in texto and "en vigor: " in texto and REINICIA in texto
    assert cambios(m) == [] and foto(m.raiz) == antes and m.config() == f"{{{TERSE}}}"
    texto = m.llama("log-bot-calla", "--deshace")  # sin --escribe solo mira
    assert f'haría: ALTER ROLE "{ROL}" RESET log_error_verbosity' in texto
    assert cambios(m) == [] and foto(m.raiz) == antes
    texto = m.llama("log-bot-calla", "--deshace", "--escribe")
    assert f"en vigor: rol {ROL} log_error_verbosity=nada; una conexión nueva suya toma default" in texto and REINICIA in texto
    assert m.config() == "" and not m.guardado.exists()


def test_deshacer_sin_haberlo_hecho(m, banco):  # noqa: F811
    """Tampoco si el ajuste lo puso roles.sql a mano: no lo cambio este verbo, y no sabe que habia antes."""
    for _ in range(2):
        for args in (("--deshace",), ("--deshace", "--escribe")):
            antes = foto(m.raiz), m.config()
            assert "no hay nada que deshacer" in m.llama("log-bot-calla", *args, rc=2)
            assert (foto(m.raiz), m.config()) == antes and cambios(m) == []
        banco.psql("-f", str(ROLES))
    assert "nada que cambiar" in m.llama("log-bot-calla", "--escribe") and not m.guardado.exists()


@pytest.mark.parametrize("args", [(), ("--escribe",), ("--deshace",), ("--deshace", "--escribe")])
def test_sin_el_rol_se_niega(m, banco, args):  # noqa: F811
    banco.psql("-c", f'ALTER ROLE "{ROL}" RENAME TO log1r_apartado')
    try:
        antes = foto(m.raiz), banco.psql("-c", FOTO_ROLES)
        assert f"no existe el rol {ROL}" in m.llama("log-bot-calla", *args, rc=2)
        assert (foto(m.raiz), banco.psql("-c", FOTO_ROLES)) == antes and cambios(m) == []
    finally:
        banco.psql("-c", f'ALTER ROLE log1r_apartado RENAME TO "{ROL}"')


@pytest.mark.parametrize("valor", ["verbose", "default", "TERSE"])
def test_un_rol_con_otro_valor_vuelve_a_el_y_nada_mas_cambia(m, banco, valor):  # noqa: F811
    banco.psql("-c", f"ALTER ROLE \"{ROL}\" SET log_error_verbosity = '{valor}'",
               "-c", f"ALTER ROLE \"{ROL}\" SET lock_timeout = '5s'", "-c", f"ALTER ROLE \"{ROL}\" PASSWORD 'inventada'",
               "-c", f'ALTER ROLE "{ROL}" IN DATABASE banco SET work_mem = 4096')
    roles, permisos, config = banco.psql("-c", FOTO_ROLES), banco.psql("-c", PERMISOS), m.config()
    try:
        assert "en la base banco: work_mem=4096" in m.llama("log-bot-calla", "--escribe")
        assert m.guardado.read_text() == f"{valor}\n"
        puesto = banco.psql("-c", FOTO_ROLES)
        assert puesto == roles.replace(f"log_error_verbosity={valor}", TERSE) and TERSE in puesto
        m.llama("log-bot-calla", "--deshace", "--escribe")
        assert m.config() == config
        assert (banco.psql("-c", FOTO_ROLES), banco.psql("-c", PERMISOS)) == (roles, permisos)
    finally:
        banco.psql("-c", f'ALTER ROLE "{ROL}" IN DATABASE banco RESET ALL')


def test_una_muerte_entre_guardar_y_escribir(m, banco):  # noqa: F811
    banco.psql("-c", f'ALTER ROLE "{ROL}" SET log_error_verbosity = verbose')
    corta(m, "--escribe", fallo="mata")
    assert m.guardado.read_text() == "verbose\n" and m.config() == "{log_error_verbosity=verbose}"
    # deshacer ahi no cambia nada: ya esta como estaba
    assert "nada, el rol ya está así" in m.llama("log-bot-calla", "--deshace")
    # y si entre medias alguien lo cambio, lo de antes es eso y no lo de la corrida muerta
    banco.psql("-c", f'ALTER ROLE "{ROL}" RESET log_error_verbosity')
    m.llama("log-bot-calla", "--escribe")
    assert m.guardado.read_text() == "nada\n" and m.config() == f"{{{TERSE}}}"
    m.llama("log-bot-calla", "--deshace", "--escribe")
    assert m.config() == ""


def test_una_muerte_despues_de_escribir_y_otra_al_deshacer(m):
    corta(m, "--escribe", fallo="mata_despues")
    assert m.guardado.read_text() == "nada\n" and m.config() == f"{{{TERSE}}}"
    m.llama("log-bot-calla", "--escribe")
    assert m.guardado.read_text() == "nada\n"
    corta(m, "--deshace", "--escribe", fallo="mata_despues")
    assert m.config() == "" and m.guardado.exists()
    assert "nada que cambiar" in m.llama("log-bot-calla", "--deshace", "--escribe")
    assert not m.guardado.exists() and cambios(m) == []


def test_si_postgres_se_niega_no_dice_que_esta_hecho(m):
    texto = m.llama("log-bot-calla", "--escribe", fallo="niega", rc=3)
    assert "hecho" not in texto and "en vigor" not in texto and m.config() == ""


def test_no_deshace_lo_que_puso_otro(m, banco):  # noqa: F811
    m.llama("log-bot-calla", "--escribe")
    banco.psql("-c", f'ALTER ROLE "{ROL}" SET log_error_verbosity = verbose')
    assert "no lo puso este verbo" in m.llama("log-bot-calla", "--deshace", "--escribe", rc=2)
    assert m.config() == "{log_error_verbosity=verbose}" and m.guardado.read_text() == "nada\n"


def test_dice_si_otro_ajuste_manda_sobre_el(m, banco):  # noqa: F811
    banco.psql("-c", "CREATE DATABASE coinalyze")
    try:
        banco.psql("-c", f'ALTER ROLE "{ROL}" IN DATABASE coinalyze SET log_error_verbosity = verbose')
        texto = m.llama("log-bot-calla", "--escribe", rc=1)
        assert "una conexión nueva suya toma verbose" in texto and "otro ajuste del rol manda" in texto
        assert "en la base coinalyze: log_error_verbosity=verbose" in texto and m.config() == f"{{{TERSE}}}"
    finally:
        banco.psql("-c", "DROP DATABASE coinalyze")


@pytest.mark.parametrize("dentro", [b"", b"nada; DROP ROLE x\n", b"'\n", b"otra\n"])
def test_no_se_fia_de_lo_guardado(m, dentro):
    m.llama("log-bot-calla", "--escribe")
    m.guardado.write_bytes(dentro)
    assert "no se entiende lo guardado" in m.llama("log-bot-calla", "--deshace", "--escribe", rc=2)
    m.guardado.unlink()
    m.guardado.symlink_to(m.raiz / "var/log/coin-op.log")
    assert "no es un fichero regular" in m.llama("log-bot-calla", "--deshace", "--escribe", rc=2)
    assert cambios(m) == [] and m.config() == f"{{{TERSE}}}"


def test_dos_a_la_vez_la_segunda_se_niega(m):
    d = os.open(m.sbin, os.O_RDONLY)
    try:
        fcntl.flock(d, fcntl.LOCK_EX)
        assert "Otra operación en curso" in m.llama("log-bot-calla", "--escribe", rc=1)
    finally:
        os.close(d)
    assert m.llamadas == [] and m.config() == ""


@pytest.mark.parametrize("args", [
    ("",), ("otra",), ("--escribe", "--deshace"), ("--escribe", "--escribe"), ("--deshace --escribe",), ("", "--escribe"),
    ("--deshace", "nada"), ("--deshace", "--escribe", "--escribe"), ("--rol", "coinalyze"), ("--escribe\n",),
])
def test_rechaza_sin_efectos(m, args):
    m.rechaza("log-bot-calla", *args)
