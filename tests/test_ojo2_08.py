"""OJO2-13 · K01b: «restaurado y cuadrado contra 140» con una particion que no esta en la copia, con las tablas sin particiones vacias, o con
140 callado en todas menos una. pg_dump, pg_restore y PostgreSQL de verdad; solo el canal es de mentira."""

import os
import subprocess

import pytest
from banco_ojo2 import ADMIN, RAIZ, arnes, de_verdad, ejecutable, psql

SQL = """CREATE TABLE cinta_p20261220(ts timestamptz, x int); CREATE TABLE cinta_p20261221(ts timestamptz, x int);
CREATE TABLE plan_registry(id int, plan text);
INSERT INTO cinta_p20261220 SELECT '2026-12-20Z'::timestamptz + i * interval '1 min', i FROM generate_series(1,50) i;
INSERT INTO cinta_p20261221 SELECT '2026-12-21Z'::timestamptz + i * interval '1 min', i FROM generate_series(1,50) i;
INSERT INTO plan_registry SELECT i, 'plan' FROM generate_series(1,50) i;"""


def _corre(tmp, estropea="SELECT 1", calla=""):
    prod, copia, prueba = (f"ojo2_{os.getpid()}_{x}" for x in ("prod", "copia", "k01b"))
    dsn = {n: f"postgresql:///{n}?host=/var/run/postgresql" for n in (prod, copia)}
    try:
        for n in dsn:
            psql(ADMIN, f'CREATE DATABASE "{n}"')
            psql(dsn[n], SQL)
        psql(dsn[copia], estropea)
        subprocess.run(["pg_dump", "-Fc", "-f", str(tmp / "v.dump"), dsn[copia]], check=True)
        sql = de_verdad(dsn[prod])
        if calla:  # el mandato de 140 que pasa de los 10 s: error por stderr y rc 1
            sql = sql.replace("#!/bin/sh\n", f"#!/bin/sh\ncase \"$1\" in *'FROM {calla}'*) echo 'canceling statement due to statement timeout' >&2; exit 1;; esac\n")
        h = arnes(tmp, prodsql=sql)
        (h / "estado").mkdir()
        guion = (RAIZ / "harness/checks/K01b-respaldo-cifrado.sh").read_text(encoding="utf-8")
        g = ejecutable(tmp / "K01b.sh", guion.replace("/srv/coinanalyze/harness", str(h)).replace("/tmp/k01b", str(tmp / "k01b")))
        r = subprocess.run(["bash", str(g)], env={**os.environ, "PGHOST": "/var/run/postgresql", "K01B_RESTAURA": "1", "K01B_FECHA": "20261225",
                           "K01B_DUMP": str(tmp / "v.dump"), "K01B_REG": str(tmp / "k01b.tsv"), "K01B_BASE": prueba}, capture_output=True, text=True)
        return r.returncode, r.stdout
    finally:
        for n in (prod, copia, prueba):
            psql(ADMIN, f'DROP DATABASE IF EXISTS "{n}"')


def test_control_la_copia_entera_es_verde(tmp_path):
    rc, sale = _corre(tmp_path)
    assert rc == 0 and "OK: 2 particiones CON DATO cuadran" in sale, sale


def test_control_una_particion_con_una_fila_menos_es_roja(tmp_path):
    rc, sale = _corre(tmp_path, "DELETE FROM cinta_p20261221 WHERE x = 9")
    assert rc == 1 and "FALLO" in sale, sale


@pytest.mark.parametrize(("estropea", "que"), [
    ("DROP TABLE cinta_p20261221", "un dia entero no esta en la copia"),
    ("TRUNCATE plan_registry", "plan_registry esta vacia en la copia y tiene 50 filas en 140"),
    ("DROP TABLE plan_registry", "plan_registry no esta en la copia")])
def test_lo_que_falta_en_la_copia_no_es_un_respaldo_cuadrado(tmp_path, estropea, que):
    rc, sale = _corre(tmp_path, estropea)
    assert rc != 0, f"{que}, y K01b dice rc={rc}: {sale.splitlines()[0][:110]} ... {sale.splitlines()[-1][:90]}"


def test_140_callado_en_una_particion_no_es_un_respaldo_cuadrado(tmp_path):
    rc, sale = _corre(tmp_path, "UPDATE cinta_p20261221 SET x = 0", calla="cinta_p20261221")
    assert rc != 0, f"140 no contesto por el dia 21, que en la copia esta mal, y K01b dice rc={rc}: {sale.splitlines()[-1][:120]}"
