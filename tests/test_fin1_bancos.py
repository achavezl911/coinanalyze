"""FIN1-N7 · el banco de K112 toma TODAS sus tablas de sql/schema.sql, y K122 llama a cada ruta del banco: con el nombre no basta."""
import importlib.util
import json
import os
import re
import subprocess
import sys
import uuid
from datetime import UTC, datetime, timedelta

import pytest
from ojo11_base import RAIZ, SOCKET, psql, tira

CHECKS = RAIZ / "harness/checks"
pytestmark = pytest.mark.skipif(not os.environ.get("TEST_DATABASE_URL"), reason="TEST_DATABASE_URL is not configured")


def modulo(nombre):
    spec = importlib.util.spec_from_file_location(nombre.replace("-", "_"), CHECKS / f"{nombre}.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


@pytest.fixture
def base():
    nombre = f"ojo11_{uuid.uuid4().hex[:10]}"
    subprocess.run(["createdb", "-h", SOCKET, nombre], check=True)
    try:
        yield nombre
    finally:
        tira(nombre)


def test_el_banco_no_escribe_ninguna_tabla_a_mano():
    b, k = modulo("K112-banco"), modulo("K122-esquema")
    assert not re.search(r"CREATE\s+TABLE", (CHECKS / "K112-banco.py").read_text(encoding="utf-8"))
    crea = {m.group(1) for m in k.CREA.finditer(b.ddl_banco())}
    assert crea == set(b.TABLAS_OF + b.TABLAS_SERIES) | {"market_assets", "symbols"}, "las suyas y las que nombran sus REFERENCES"


def test_sus_columnas_son_las_de_la_base_de_verdad(base):
    """Las del banco contra las que deja sql/schema.sql entero: nombre, tipo, si admite NULL y valor por omision."""
    b = modulo("K112-banco")
    otra = base + "_b"
    subprocess.run(["createdb", "-h", SOCKET, otra], check=True)
    try:
        assert psql(base, "-q", "-f", str(RAIZ / "sql/schema.sql")).returncode == 0
        r = psql(otra, "-q", "-c", b.ddl_banco())
        assert r.returncode == 0, r.stderr[-300:]
        tablas = ",".join(f"'{t}'" for t in b.TABLAS_OF + b.TABLAS_SERIES)
        sql = ("SELECT table_name, column_name, data_type, is_nullable, column_default, is_identity FROM information_schema.columns "
               f"WHERE table_schema='public' AND table_name IN ({tablas}) ORDER BY 1, 2")
        assert psql(otra, "-At", "-c", sql).stdout == psql(base, "-At", "-c", sql).stdout != ""
    finally:
        tira(otra)


def test_k122_ve_la_falta_de_cualquier_tabla_del_banco():
    """Lo que ven las llamadas por si solas: sin esa tabla, con su nombre en el DDL, alguna ruta no contesta."""
    b, k = modulo("K112-banco"), modulo("K122-esquema")
    bueno = b.ddl_banco()
    assert k.no_contestan(b) == (12, {})
    sin_ver = []
    for t in b.TABLAS_OF + b.TABLAS_SERIES:
        b.ddl_banco = lambda t=t: bueno + (f"ALTER TABLE {t} RENAME TO otra_cosa;" if t != "orderflow_paso" else "")
        if not k.no_contestan(b)[1]:
            sin_ver.append(t)
    assert sin_ver == ["orderflow_paso"], "la del paso no se quita: es la que lleva la unica fila"


def test_k122_no_da_verde_si_una_ruta_contesta_otra_cosa_que_200(monkeypatch, capsys):
    k = modulo("K122-esquema")
    b = modulo("K112-banco")
    sirve = b._sirve_ruta
    b._sirve_ruta = lambda dsn, ruta, q: (422, {"detail": "marco desconocido"}) if ruta.endswith("/tpo") else sirve(dsn, ruta, q)
    monkeypatch.setattr(k, "carga_banco", lambda _: b)
    assert k.juzga([CHECKS / "K112-banco.py"]) == 1
    assert capsys.readouterr().out.startswith("ROJO: K112-banco.py: /api/orderflow/tpo no contesta sobre las tablas de su banco: 422")


def test_con_el_sujeto_y_las_liquidaciones_sembradas_cada_ruta_contesta_con_dato(base):
    """`carga` con las 13 tablas de produccion y `siembra` de K120 encima: los CHECK de verdad los aceptan, y se lee lo sembrado."""
    dsn = f"postgresql:///{base}?host={SOCKET}"
    b = modulo("K112-banco")
    r = subprocess.run([sys.executable, str(CHECKS / "K112-banco.py"), "carga", dsn, "--mas", str(CHECKS / "K113-celdas.tsv.xz")], capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    hasta = re.search(r"K112_HASTA=(\S+)", r.stdout).group(1)
    s = subprocess.run([sys.executable, str(CHECKS / "K120-banco.py"), "siembra", dsn, hasta, "flujo"], capture_output=True, text=True)
    assert s.returncode == 0, s.stderr
    fin = datetime.fromisoformat(hasta.replace("Z", "+00:00")).astimezone(UTC)
    q = {"symbol": "BTC", "desde": f"{fin - timedelta(hours=1):%Y-%m-%dT%H:%M:%SZ}", "hasta": hasta, "marco": "5m", "sesion": "dia", "unidad": "usd"}
    d = {ruta: b._sirve_ruta(dsn, ruta, q) for ruta in b.RUTAS}
    assert {r: e for r, (e, _) in d.items() if e != 200} == {}
    ind = d["/api/orderflow/indicadores"][1]
    assert ind["sueltas"]["eventos"], "las liquidaciones sembradas"
    assert "unrecoverable" in json.dumps(ind) or ind["sueltas"].get("huecos"), "y su hueco irrecuperable"


def test_los_commits_que_planta_el_control_de_k122_estan_en_main():
    """Un commit de rama desaparece al fusionar aplastado y podar: el control no podria plantar nada. bfb8a8af es de main."""
    citados = set(re.findall(r"\b[0-9a-f]{7,40}(?=:harness)", (CHECKS / "K122-control.bash").read_text(encoding="utf-8")))
    assert len(citados) >= 2
    fuera = [c for c in citados if subprocess.run(["git", "-C", str(RAIZ), "merge-base", "--is-ancestor", c, "bfb8a8af"], capture_output=True).returncode]
    assert not fuera, f"no estan en la historia de main: {fuera}"


@pytest.fixture
def base_de_otro_k122():
    """La que tendria abierta otro K122 a la vez (en la CI los ficheros de prueba van en paralelo)."""
    nombre = f"k122_{uuid.uuid4().hex[:10]}"
    subprocess.run(["createdb", "-h", SOCKET, nombre], check=True)
    try:
        yield nombre
    finally:
        tira(nombre)


def test_el_control_de_k122_pasa(base_de_otro_k122):
    if subprocess.run(["git", "-C", str(RAIZ), "cat-file", "-e", "fdab736:harness/checks/K109-banco.py"], capture_output=True).returncode:
        pytest.fail("el clon no trae fdab736: el control no puede plantar los bancos de entonces")
    r = subprocess.run(["bash", str(CHECKS / "K122-control.bash")], capture_output=True, text=True, env={**os.environ, "K122_PY": sys.executable})
    assert r.returncode == 0 and "K122-control: 9 de 9" in r.stdout, r.stdout[-1500:]


def test_el_banco_del_libro_sigue_al_esquema_y_su_siembra_entra(base):
    """K111-banco.py aun escribe sus dos tablas a mano: con las columnas del esquema, y la ruta del libro contesta con ellas. Encima, `acerca` y
    `siembra libro` de K120, que crea lo que a esa base le falta."""
    import asyncio

    import asyncpg

    from app import libro_lectura

    b, k = modulo("K111-banco"), modulo("K122-esquema")
    columnas = "SELECT table_name, column_name, data_type, is_nullable FROM information_schema.columns WHERE table_name IN ('libro_foto', 'orderflow_paso') ORDER BY 1, 2"
    dsn = f"postgresql:///{base}?host={SOCKET}"
    assert psql(base, "-q", "-c", k.ddl(("orderflow_paso", "libro_foto"))).returncode == 0
    del_esquema = psql(base, "-At", "-c", columnas).stdout
    assert psql(base, "-q", "-c", "DROP TABLE libro_foto, orderflow_paso").returncode == 0
    assert b.carga(dsn) == 0
    assert psql(base, "-At", "-c", columnas).stdout == del_esquema != ""

    def k120(*args):  # en una sesion con hora de verano, que es donde «days» no son 24 h
        r = subprocess.run([sys.executable, str(CHECKS / "K120-banco.py"), *args], capture_output=True, text=True, env={**os.environ, "PGTZ": "America/Chicago"})
        assert r.returncode == 0, r.stderr
        return r.stdout.strip()

    hasta = k120("acerca", dsn, "2026-10-18T04:00:00Z")
    k120("siembra", dsn, hasta, "libro")

    async def lee():
        conn = await asyncpg.connect(dsn, server_settings={"timezone": "UTC"})
        try:
            fin = datetime.fromisoformat(hasta.replace("Z", "+00:00"))
            return await libro_lectura.fotos(conn, symbol="BTC", desde=f"{fin - timedelta(minutes=30):%Y-%m-%dT%H:%M:%SZ}", hasta=hasta, venues=None, paso=None, cada=None)
        finally:
            await conn.close()

    assert asyncio.run(lee())["fotos"]
    fin = datetime.fromisoformat(hasta.replace("Z", "+00:00"))
    estado, d = modulo("K112-banco")._sirve_ruta(dsn, "/api/orderflow/indicadores", {
        "symbol": "BTC", "desde": f"{fin - timedelta(hours=1):%Y-%m-%dT%H:%M:%SZ}", "hasta": hasta, "marco": "5m"})
    assert estado == 200 and d["sueltas"]["eventos"], "K120-banco libro sirve los indicadores sobre esta misma base"
