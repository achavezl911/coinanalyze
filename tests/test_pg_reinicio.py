"""Arranque, puerta y observación en una raíz sin privilegios ni conexiones externas."""

import fcntl
import os
import subprocess
from pathlib import Path

import pytest
from test_coin_op import Maquina, foto
from test_pg_recarga import CHECK, FILAS

RAIZ = Path(__file__).resolve().parents[1]
GUION = RAIZ / "tools/arranque/reinicia_pg.sh"
CONF = RAIZ / "deploy/140/postgresql/20-coinalyze-reinicio.conf"
SQL = "CREATE EXTENSION IF NOT EXISTS pg_stat_statements"
SERVICIOS = "coinalyze-api.service coinalyze-libro.service coinalyze-ws.service"
TIMER = "coinalyze-backup.timer"
PG = "postgresql@17-prueba"
PARA = [f"stop {TIMER}", f"stop {SERVICIOS}"]
ARRANCA = [f"start {SERVICIOS}", f"start {TIMER}"]

DOBLE = r"""#!/bin/bash
set -eu
case ${0##*/} in
date)
    if [[ $* == '-u +%H%M' ]]; then echo "$HORA"; else exec /bin/date "$@"; fi ;;
runuser)
    [[ $1 == -u && $2 == postgres && $3 == -- ]]
    shift 3
    if [[ $1 == /usr/lib/postgresql/17/bin/postgres ]]; then
        [[ $* == *'-C shared_buffers' ]]
        echo parser >> "$TRAZA"
        [[ $FALLO != valor ]]
        exit
    fi
    exec "$@" ;;
systemctl)
    case $1 in
        show)
            if [[ $FALLO == copia && -f "$DESTINO" ]]; then echo activating; else echo "$BACKUP"; fi ;;
        list-units)
            echo inventario >> "$TRAZA"
            for u in $ACTIVAS; do echo "$u loaded active running detalle"; done ;;
        list-unit-files) echo "coinalyze-api.service enabled enabled" ;;
        start|stop|restart)
            echo "$*" >> "$TRAZA"
            if [[ $1 == restart ]]; then
                if [[ -f "$DESTINO" ]]; then echo con >> "$FOTOS"; else echo sin >> "$FOTOS"; fi
                if [[ $FALLO == reinicio && $(wc -l < "$FOTOS") == 1 ]]; then exit 4; fi
            fi ;;
        is-active) echo "mide $*" >> "$TRAZA" ;;
        *) exit 4 ;;
    esac ;;
pg_isready)
    [[ $* == *'-p 55432'* ]]
    if [[ $FALLO == espera && $(wc -l < "$FOTOS") == 1 ]]; then exit 1; fi
    echo listo >> "$TRAZA" ;;
psql)
    [[ $* == *'-p 55432'* && $* == *ON_ERROR_STOP* ]]
    case ${!#} in
        *pg_file_settings*)
            echo valida >> "$TRAZA"
            if [[ $FALLO == config ]]; then echo 'linea 8|error de sintaxis'; fi
            if [[ -f $DESTINO ]]; then
                echo "$DESTINO|shared_buffers|6|setting could not be applied"
            elif [[ ${RETIRADA-} == 1 ]]; then
                echo "/etc/postgresql/17/prueba/postgresql.conf|shared_buffers|129|setting could not be applied"
                for nombre in shared_preload_libraries pg_stat_statements.max; do
                    echo "|||parameter \"$nombre\" cannot be changed without restarting the server"
                done
            fi ;;
        'SHOW config_file') echo "$COINOP_RAIZ/etc/postgresql/17/prueba/postgresql.conf" ;;
        *)
            [[ $* == *'-d coinalyze'* ]]
            echo "${!#}" >> "$TRAZA"
            if [[ ${!#} == CREATE* && $FALLO == sql ]]; then exit 3; fi
            if [[ ${!#} == SELECT* && ! ( $FALLO == cinta && ${!#} == *orderflow_cinta* ) ]]; then echo t; fi ;;
    esac ;;
curl)
    echo "curl $*" >> "$TRAZA"
    if [[ $FALLO == salud ]]; then echo '{"status":"degraded"}'; else echo '{"status":"ok"}'; fi ;;
esac
"""


@pytest.fixture
def banco(tmp_path):
    m = Maquina(tmp_path)
    prueba = m.conf.parents[1] / "prueba"
    prueba.mkdir()
    m.conf = m.conf.rename(prueba / "conf.d")
    for cmd in ("systemctl", "runuser", "psql", "pg_isready", "date", "curl"):
        f = m.bin / cmd
        f.write_text(DOBLE)
        f.chmod(0o755)
    m.env = dict(PATH=f"{m.bin}:/usr/bin:/bin", TRAZA=str(m.traza), COINOP_RAIZ=str(m.raiz),
                 ACTIVAS=f"{SERVICIOS} {TIMER}", BACKUP="inactive", HORA="1100", FALLO="",
                 FOTOS=str(tmp_path / "fotos"), DESTINO=str(m.conf / CONF.name))
    m.traza.touch()
    return m


def ejecuta(m, *args, rc=0, **env):
    return invoca(m, "--conf", CONF, "--sql", SQL, *args, rc=rc, **env)


def invoca(m, *args, rc=0, **env):
    assert GUION.is_file()
    r = subprocess.run([GUION, "--cluster", "17/prueba", "--puerto", "55432", *args],
                       env=m.env | env, capture_output=True, text=True, timeout=60)
    assert r.returncode == rc, (r.stdout, r.stderr, m.traza.read_text())
    m.llamadas = m.traza.read_text().splitlines()
    return r.stdout + r.stderr


@pytest.fixture
def retirada(banco):
    destino = banco.conf / CONF.name
    destino.write_bytes(CONF.read_bytes())
    destino.chmod(0o640)
    banco.env["RETIRADA"] = "1"
    return banco


def test_revierte_feliz(retirada):
    m = retirada
    antes = foto(m.conf)
    texto = invoca(m, "--quita", CONF.name)
    orden = ["valida", "parser", "inventario", *PARA, f"restart {PG}", "listo", *ARRANCA]
    assert m.llamadas[:len(orden)] == orden
    # Las sondas de mide.sh corren en paralelo una vez arrancadas las unidades.
    sondas = m.llamadas[len(orden):]
    assert sorted(x.split()[-1] for x in sondas if x.startswith("mide ")) == sorted(m.env["ACTIVAS"].split())
    assert len(sondas) == len(m.env["ACTIVAS"].split()) + 4
    assert Path(m.env["FOTOS"]).read_text().splitlines() == ["sin"]
    assert foto(next(m.conf.parent.glob("conf.d.antes-*")) / "conf.d") == antes
    del antes[Path(CONF.name)]
    assert foto(m.conf) == antes
    assert texto.count("Aviso data_gap") == 2
    for colector in ("libro", "ws"):
        assert f"data_gap coinalyze-{colector}.service [" in texto


@pytest.mark.parametrize("fallo", ["reinicio", "espera", "config", "valor"])
def test_revierte_restaura(retirada, fallo):
    m = retirada
    antes = foto(m.conf)
    invoca(m, "--quita", CONF.name, "--tope", "1", FALLO=fallo, rc=1)
    assert foto(m.conf) == antes
    cambios = [x for x in m.llamadas if x.startswith(("start ", "stop ", "restart ", "listo", "mide "))]
    if fallo in ("reinicio", "espera"):
        assert cambios == [*PARA, f"restart {PG}", f"restart {PG}", "listo", *ARRANCA]
        assert Path(m.env["FOTOS"]).read_text().splitlines() == ["sin", "con"]
    else:
        assert not cambios


def test_revierte_rechazos(retirada):
    m = retirada
    (m.conf / "21-coinalyze-a..b.conf").touch()
    (m.conf / "22-coinalyze-enlace.conf").symlink_to(CONF.name)
    antes = foto(m.raiz)

    def rechaza(motivo, nombre=CONF.name, *args, **env):
        assert motivo in invoca(m, "--quita", nombre, *args, rc=2, **env)
        assert foto(m.raiz) == antes and not m.llamadas

    for nombre in ("./" + CONF.name, "21-coinalyze-a..b.conf", "local.conf"):
        rechaza("nombre inválido", nombre)
    for nombre in ("23-coinalyze-ausente.conf", "22-coinalyze-enlace.conf"):
        rechaza("configuración ausente o inválida", nombre)
    rechaza("incompatibles", CONF.name, "--conf", CONF)
    rechaza("repetido", "local.conf", "--quita", CONF.name)
    with m.cerrojo.open() as f:
        fcntl.flock(f, fcntl.LOCK_EX)
        rechaza("despliegue")
    rechaza("copia activa", BACKUP="activating")
    rechaza("franja protegida", HORA="0915")
    del m.env["COINOP_RAIZ"]
    rechaza("se requiere root")


def test_revierte_ensayo(retirada):
    m = retirada
    antes = foto(m.raiz)
    texto = invoca(m, "--ensayo", "--quita", CONF.name)
    assert foto(m.raiz) == antes and m.llamadas == ["valida", "parser", "inventario"]
    for paso in (f"Quitar {m.conf / CONF.name}", *PARA, f"restart {PG}", *ARRANCA, "mide.sh"):
        assert paso in texto


@pytest.mark.parametrize("fallo", ["", "reinicio"])
def test_revierte_conserva_tres_copias(banco, fallo):
    m = banco
    marca = m.conf / "local.conf"
    for i in range(5):
        marca.write_text(str(i))
        Path(m.env["FOTOS"]).unlink(missing_ok=True)
        ejecuta(m, FALLO=fallo, rc=1 if fallo else 0)
    copias = list(m.conf.parent.glob("conf.d.antes-*"))
    assert sorted((c / "conf.d" / marca.name).read_text() for c in copias) == ["2", "3", "4"]


def test_feliz(banco):
    m = banco
    antes = foto(m.conf)
    texto = ejecuta(m, "--sql", "SELECT 2")
    orden = ["valida", "parser", "inventario", *PARA, f"restart {PG}", "listo", SQL, "SELECT 2", *ARRANCA]
    assert m.llamadas[0].startswith("install -m 0644 -T ")
    assert m.llamadas[1] == "dueño postgres:postgres"
    assert m.llamadas[2].startswith("mv -fT ")
    assert m.llamadas[3:3 + len(orden)] == orden
    assert sorted(x.split()[-1] for x in m.llamadas if x.startswith("mide ")) == sorted(m.env["ACTIVAS"].split())
    assert foto(m.conf) == antes | {Path(CONF.name): (0o100644, CONF.read_bytes())}
    for colector in ("libro", "ws"):
        assert f"data_gap coinalyze-{colector}.service [" in texto
    assert "data_gap coinalyze-api" not in texto
    for nombre in ("Postgres", "healthz", "cinta", "libro", "velas", "UTC", "segundos"):
        assert nombre in texto
    for tabla in ("orderflow_cinta", "libro_foto", "ohlcv"):
        assert any(f"FROM {tabla}" in x and "ts >" in x for x in m.llamadas)
    assert "interval = '1min'" in m.traza.read_text()
    assert "/api/healthz" in m.traza.read_text()


@pytest.mark.parametrize("fallo", ["config", "valor", "reinicio", "espera", "sql"])
def test_vuelta_atras(banco, fallo):
    m = banco
    if fallo == "config":
        (m.conf / CONF.name).write_bytes(b"anterior")
        (m.conf / CONF.name).chmod(0o600)
    antes = foto(m.conf)
    texto = ejecuta(m, "--tope", "1", FALLO=fallo, rc=1)
    assert foto(m.conf) == antes and "Restaur" in texto
    cambios = [x for x in m.llamadas if x.startswith(("start ", "stop ", "restart "))]
    if fallo == "config":
        assert not cambios and "error de sintaxis" in texto
    elif fallo == "valor":
        assert not cambios and "parser" in m.llamadas
    else:
        assert cambios == [*PARA, f"restart {PG}", f"restart {PG}", *ARRANCA]
        assert Path(m.env["FOTOS"]).read_text().splitlines() == ["con", "sin"]
        assert (SQL in m.llamadas) == (fallo == "sql")
        assert "data_gap coinalyze-libro" in texto


def test_copia_que_empieza_mientras_se_valida(banco):
    antes = foto(banco.conf)
    ejecuta(banco, FALLO="copia", rc=1)
    assert foto(banco.conf) == antes
    assert [x for x in banco.llamadas if x.startswith(("start ", "stop ", "restart "))] == [
        f"stop {TIMER}", f"start {TIMER}",
    ]


def test_ensayo(banco):
    antes = foto(banco.raiz)
    texto = ejecuta(banco, "--ensayo")
    assert foto(banco.raiz) == antes and banco.llamadas == ["valida", "inventario"]
    for paso in (CONF.name, "pg_file_settings", *PARA, f"restart {PG}", SQL, *ARRANCA, "mide.sh"):
        assert paso in texto


@pytest.mark.parametrize("caso", ["root", "lock", "active", "activating", "0915", "0959", "2300", "2349",
                                  "0140", "0239", "1340", "1439"])
def test_rechazos(banco, caso):
    m = banco
    antes = foto(m.raiz)
    with m.cerrojo.open() as f:
        if caso == "root":
            del m.env["COINOP_RAIZ"]
        elif caso == "lock":
            fcntl.flock(f, fcntl.LOCK_EX)
        elif caso.isdigit():
            m.env["HORA"] = caso
        else:
            m.env["BACKUP"] = caso
        ejecuta(m, rc=2)
    assert foto(m.raiz) == antes and not m.llamadas


@pytest.mark.parametrize("fallo", ["salud", "cinta"])
def test_mide_agota_solo_el_horizonte_que_falta(banco, fallo):
    mide = GUION.with_name("mide.sh")
    assert mide.is_file()
    r = subprocess.run([mide, "2026-12-13T07:00:00Z", "--puerto", "55432", "--tope", "1"],
                       env=banco.env | {"FALLO": fallo}, capture_output=True, text=True, timeout=60)
    assert r.returncode == 1 and r.stdout.count("TOPE") == 1, (r.stdout, r.stderr)
    assert ("healthz" if fallo == "salud" else "cinta") in next(x for x in r.stdout.splitlines() if "TOPE" in x)
    assert "1797145200" in banco.traza.read_text()


@pytest.mark.parametrize("verbo", ["pg-ensayo", "pg-reinicia", "pg-revierte"])
def test_puerta(tmp_path, verbo):
    m = Maquina(tmp_path)
    guion = m.release.parents[1] / "tools/arranque" / GUION.name
    guion.parent.mkdir(parents=True)
    guion.write_text('#!/bin/bash\nprintf "%s\\n" "$0" "$@" >> "$TRAZA"\n')
    guion.chmod(0o640)  # deploy-coinalyze quita el permiso de ejecución
    fuente = m.release / "postgresql" / CONF.name
    fuente.write_text("solo reinicio")
    for extra in ("/tmp/otro", "--ensayo", "--conf", "--sql"):
        m.rechaza(verbo, extra)
    assert f"{CONF.name} difiere" in m.llama("estado")
    m.llama(verbo)
    if verbo == "pg-revierte":
        assert m.llamadas == [str(guion), "--quita", CONF.name]
    else:
        assert m.llamadas == [str(guion), *(["--ensayo"] if verbo == "pg-ensayo" else []),
                              "--conf", str(fuente), "--sql", SQL]
    m.llama("pg-conf-instala")
    assert not (m.conf / CONF.name).exists()


@pytest.mark.parametrize(("caso", "rc", "esperado"), [
    ("ausente", 0, "sin instalar"), ("retirado", 0, "sin instalar"),
    ("pendiente", 0, "pendiente de reinicio"),
    ("deriva", 1, "shared_buffers esperado"), ("ok", 0, "VERDE"),
    ("ambos", 1, "work_mem esperado"), ("max", 1, "pg_stat_statements.max esperado"),
])
def test_k127(tmp_path, caso, rc, esperado):
    prod = tmp_path / "prod"
    prod.write_text('#!/bin/sh\ncase "$1" in *20-coinalyze-reinicio.conf*) echo "$PRESENCIA" ;; esac\n')
    prod.chmod(0o755)
    filas = FILAS + "\nshared_buffers|262144|8kB|f\nshared_preload_libraries|pg_stat_statements||f"
    filas += "\npg_stat_statements.max|5000||f\npg_stat_statements.track|top||f"
    if caso in ("ausente", "retirado", "pendiente", "ambos"):
        marca = "f" if caso == "ausente" else "t"
        filas = FILAS + f"\nshared_buffers|16384|8kB|{marca}\nshared_preload_libraries|||{marca}"
    if caso == "ambos":
        filas = filas.replace("32768", "4096")
    if caso == "deriva":
        filas = filas.replace("262144", "16384")
    if caso == "max":
        filas = filas.replace("5000", "4000")
    sql = tmp_path / "sql"
    sql.write_text('#!/bin/sh\ncase "$1" in *pg_stat_statements.max*) echo "$FILAS" ;; *) exit 1 ;; esac\n')
    sql.chmod(0o755)
    env = dict(os.environ, K127_PROD=str(prod), K127_PRODSQL=str(sql), FILAS=filas,
               PRESENCIA="ausente" if caso in ("ausente", "retirado") else "instalado")
    r = subprocess.run([CHECK], capture_output=True, env=env, text=True, timeout=60)
    color = "ROJO" if rc else "VERDE" if caso == "ok" else "AMBAR"
    assert r.returncode == rc and r.stdout.startswith(color) and esperado in r.stdout, r.stdout


@pytest.mark.parametrize("extension", ["t", "f"])
def test_caras(tmp_path, extension):
    canal = tmp_path / "prodsql"
    canal.write_text("""#!/bin/bash
echo "$1" >> "$TRAZA"
if [[ $1 == *pg_extension* ]]; then echo "$EXT"; else echo "1|2|SELECT 42 FROM tabla_sin_fuente"; fi
""")
    canal.chmod(0o755)
    traza = tmp_path / "traza"
    guion = RAIZ / "tools/pg_caras.sh"
    assert guion.is_file()
    r = subprocess.run([guion], env=dict(os.environ, PRODSQL=str(canal), EXT=extension, TRAZA=str(traza)),
                       capture_output=True, text=True, timeout=60)
    consultas = traza.read_text()
    if extension == "f":
        assert r.returncode == 3 and "pg_stat_statements" in r.stdout + r.stderr
        assert "FROM pg_stat_statements" not in consultas
    else:
        assert r.returncode == 0 and r.stdout.splitlines().count("1|2|SELECT 42 FROM tabla_sin_fuente|sin localizar") == 3
        for campo in ("total_exec_time", "temp_blks_written", "shared_blks_read"):
            assert f"ORDER BY {campo} DESC" in consultas
        assert consultas.count("LIMIT 10") == consultas.count("120") == 3
