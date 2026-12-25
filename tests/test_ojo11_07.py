"""OJO11-07 · K122 da VERDE a un banco (K112-banco.py) cuya ruta de indicadores se cae: su data_gap a mano no tiene una columna que se lee."""
import importlib.util
import os
import re
import subprocess
import sys
import uuid
from datetime import UTC, datetime, timedelta

import pytest
from ojo11_base import RAIZ, SOCKET, psql, tira

CHECKS = RAIZ / "harness/checks"


def modulo(nombre):
    spec = importlib.util.spec_from_file_location(nombre.replace("-", "_"), CHECKS / f"{nombre}.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


@pytest.fixture
def vacia():
    if not os.environ.get("TEST_DATABASE_URL"):
        pytest.skip("TEST_DATABASE_URL is not configured")
    nombre = f"ojo11_{uuid.uuid4().hex[:10]}"
    subprocess.run(["createdb", "-h", SOCKET, nombre], check=True)
    try:
        yield nombre
    finally:
        tira(nombre)


@pytest.mark.parametrize("de", [pytest.param("banco", id="las_tablas_del_banco"),
                                pytest.param("esquema", id="control_data_gap_con_todas_sus_columnas")])
def test_si_k122_da_verde_el_banco_sirve_sus_rutas(de, vacia):
    b = modulo("K112-banco")
    r = psql(vacia, "-q", "-c", b.ddl_banco() + b.DDL_DESPUES + "INSERT INTO orderflow_paso(symbol, paso) VALUES ('BTC', 1);")
    assert r.returncode == 0, r.stderr[-300:]
    if de == "esquema":
        assert psql(vacia, "-q", "-c", "ALTER TABLE data_gap ADD COLUMN IF NOT EXISTS resolution_reason text").returncode == 0
    k122 = subprocess.run([sys.executable, str(CHECKS / "K122-esquema.py"), "juzga", str(CHECKS / "K112-banco.py")],
                          capture_output=True, text=True)
    fin = datetime.now(UTC).replace(minute=0, second=0, microsecond=0)
    q = {"symbol": "BTC", "desde": f"{fin - timedelta(hours=2):%Y-%m-%dT%H:%M:%SZ}", "hasta": f"{fin:%Y-%m-%dT%H:%M:%SZ}", "marco": "5m",
         "sesion": "dia", "unidad": "usd"}
    caidas = {}
    for ruta in b.RUTAS:
        try:
            b._sirve_ruta(f"postgresql:///{vacia}?host={SOCKET}", ruta, q)
        except Exception as e:  # noqa: BLE001 - el banco no la recoge: corta la conexion sin contestar
            caidas[ruta] = f"{type(e).__name__}: {e}"
    assert k122.returncode == 0
    assert not caidas, f"K122: «{re.split(chr(10), k122.stdout)[0]}» y el banco no sirve {caidas}"
