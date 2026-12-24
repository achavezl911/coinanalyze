"""T9 · K127 con filas plantadas y con el pg_settings de la base de pruebas."""

import os
import runpy
import subprocess
from pathlib import Path

import pytest

RAIZ = Path(__file__).resolve().parents[1]
CHECK = RAIZ / "harness/checks/K127-la-configuracion-de-postgres-que-deriva.sh"
CONF = RAIZ / "deploy/140/postgresql/10-coinalyze-recarga.conf"
AJUSTES = "\npg_stat_statements.max|5000||f\npg_stat_statements.track|top||f"
PREFIJO = "%m [%p] %q%u@%d/%a "
FILAS = f"""log_min_duration_statement|1000|ms|f
log_temp_files|16384|kB|f
log_lock_waits|on||f
track_io_timing|on||f
log_line_prefix|{PREFIJO}||f
work_mem|32768|kB|f
temp_file_limit|8388608|kB|f
effective_cache_size|655360|8kB|f
max_wal_size|4096|MB|f
random_page_cost|1.1||f
log_parameter_max_length|0|B|f
log_parameter_max_length_on_error|0|B|f
wal_compression|lz4||f
checkpoint_timeout|600|s|f
rol coinalyze-ai|log_error_verbosity=terse||f"""


def _k127(tmp_path, filas=FILAS, canal='echo "$FILAS"', *, presencia="instalado"):
    doble = tmp_path / "canal"
    doble.write_text("#!/bin/sh\n" + canal + "\n")
    doble.chmod(0o755)
    prod = tmp_path / "prod"
    prod.write_text(f"#!/bin/sh\necho {presencia}\n")
    prod.chmod(0o755)
    env = dict(os.environ, K127_PRODSQL=str(doble), K127_PROD=str(prod), FILAS=filas)
    r = subprocess.run([CHECK], env=env, capture_output=True, text=True, timeout=15)
    return r.returncode, r.stdout + r.stderr


def test_verde_con_las_catorce_en_unidades_de_pg_settings(tmp_path):
    rc, out = _k127(tmp_path, FILAS + "\nshared_buffers|262144|8kB|f\nshared_preload_libraries|pg_stat_statements||f"
                    + AJUSTES)
    assert rc == 0 and out.startswith("VERDE: 14 ajustes"), out


def test_rojo_por_un_solo_valor(tmp_path):
    rc, out = _k127(tmp_path, FILAS.replace("32768", "4096"), presencia="ausente")
    assert rc == 1 and "work_mem esperado 32MB, servido 4096 kB" in out.splitlines()[0], out


def test_rojo_con_cada_deriva_literal_incluso_el_espacio_final(tmp_path):
    filas = FILAS.replace("32768", "4096").replace(PREFIJO, PREFIJO.rstrip())
    rc, out = _k127(tmp_path, filas, presencia="ausente")
    assert rc == 1 and out.startswith("ROJO"), out
    assert "work_mem" in out and "32MB" in out and "4096 kB" in out
    assert f"'{PREFIJO}'" in out and f"'{PREFIJO.rstrip()}'" in out


def test_rojo_por_reinicio_ajeno_a_las_catorce(tmp_path):
    rc, out = _k127(tmp_path, FILAS + "\nmax_connections|100||t", presencia="ausente")
    assert rc == 1 and "pending_restart" in out.splitlines()[0] and "max_connections" in out, out


@pytest.mark.parametrize("canal", ['echo "$FILAS"; exit 3', "exit 0", "echo ilegible", 'echo "$FILAS" | head -9', 'echo "$FILAS" | grep -v ^rol'])
def test_sin_juzgar_si_falla_el_canal_o_no_hay_medida(tmp_path, canal):
    rc, out = _k127(tmp_path, canal=canal)
    assert rc == 2 and out.startswith("SIN JUZGAR"), out


def test_otras_unidades_y_booleanos():
    coincide = runpy.run_path(str(CHECK.with_name("K127-recarga.py")))["coincide"]
    for valor, servido, unidad in [
        ("1TB", "1048576", "MB"), ("16kB", "2", "8kB"), ("1d", "86400", "s"),
        ("1h", "3600", "s"), ("1min", "60000", "ms"), ("1s", "1000", "ms"),
        ("1000ms", "1", "s"), ("true", "on", ""), ("false", "off", ""),
    ]:
        assert coincide(valor, servido, unidad), valor
    assert not coincide("on", "off", "")


def test_consulta_real_y_contextos_recargables(tmp_path):
    dsn = os.environ["TEST_DATABASE_URL"]
    nombres = {fila.split("|")[0] for fila in FILAS.splitlines()} - {"rol coinalyze-ai"}
    lineas = CONF.read_text().splitlines()
    assert {ln.split("=")[0].strip() for ln in lineas if ln and not ln.startswith("#")} == nombres
    consulta = "SELECT name FROM pg_settings WHERE context <> 'postmaster'"
    salida = subprocess.check_output(["psql", dsn, "-XAt", "-c", consulta], text=True)
    assert nombres <= set(salida.splitlines())
    # Fijar solo esta sesion garantiza una deriva incluso si el banco ya trae la configuracion.
    canal = 'PGOPTIONS="-c work_mem=4096kB" exec psql "$TEST_DATABASE_URL" -XAtq -v ON_ERROR_STOP=1 -c "$1"'
    rc, out = _k127(tmp_path, canal=canal, presencia="ausente")
    assert rc == 1 and "work_mem" in out and "4096 kB" in out, out


SIN_PRECARGA = """echo 'ERROR:  pg_stat_statements must be loaded via "shared_preload_libraries"' >&2; exit 1"""
SIN_COMILLAS = SIN_PRECARGA.replace('"', '')


@pytest.mark.parametrize(("sonda", "pendiente", "codigo", "mensaje"), [
    ("echo 1", False, 0, "VERDE"),
    (SIN_PRECARGA, False, 1, "ROJO: shared_preload_libraries no servido (pg_stat_statements sin precargar)"),
    ("echo 'ERROR: permission denied' >&2; exit 1", False, 2, "SIN JUZGAR"),
    ("echo 'connection failed' >&2; exit 2", False, 2, "SIN JUZGAR"),
    ("echo 0", False, 2, "SIN JUZGAR"),
    (SIN_PRECARGA, True, 0, "AMBAR: 20-coinalyze-reinicio.conf pendiente de reinicio"),
    (SIN_COMILLAS, False, 1, "ROJO: shared_preload_libraries no servido (pg_stat_statements sin precargar)"),
    (SIN_COMILLAS, True, 0, "AMBAR: 20-coinalyze-reinicio.conf pendiente de reinicio"),
], ids=["cargada", "sin_precargar", "permiso", "conexion", "inesperada", "pendiente",
        "sin_precargar_sin_comillas", "pendiente_sin_comillas"])
def test_precarga_oculta(tmp_path, sonda, pendiente, codigo, mensaje):
    filas = FILAS + ("\nshared_buffers|16384|8kB|t" if pendiente else "\nshared_buffers|262144|8kB|f" + AJUSTES)
    canal = f"""case "$1" in
        *"FROM pg_settings"*) echo "$FILAS" ;;
        "SELECT 1 FROM pg_stat_statements LIMIT 1") {sonda} ;;
        *) exit 3 ;;
    esac"""
    rc, out = _k127(tmp_path, filas, canal)
    assert rc == codigo and out.startswith(mensaje), out


def test_precarga_visible_distinta(tmp_path):
    filas = FILAS + "\nshared_buffers|262144|8kB|f\nshared_preload_libraries|||f" + AJUSTES
    rc, out = _k127(tmp_path, filas)
    assert rc == 1 and out.startswith("ROJO: shared_preload_libraries esperado"), out
