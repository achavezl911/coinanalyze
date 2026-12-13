"""K128 con el JSON y las filas de data_gap plantados. Los dos canales son locales."""

import json
import os
import subprocess
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

CHECK = Path(__file__).resolve().parents[1] / "harness/checks/K128-despliegue-sin-hueco.sh"
TS = datetime.now(UTC).replace(microsecond=0) - timedelta(hours=1)
PARCIAL = {"ts": TS.strftime("%Y-%m-%dT%H:%M:%SZ"), "camino": "parcial", "resultado": "ok",
           "reiniciadas": ["coinalyze-api"]}

# El doble ejecuta la consulta sobre las filas de prueba, todas con start_ts en UTC.
SQL = """import json, os, sqlite3, sys
db = sqlite3.connect(":memory:")
db.execute("CREATE TABLE data_gap(feed, evidence_type, start_ts)")
db.executemany("INSERT INTO data_gap VALUES (?,?,?)", json.loads(os.environ["FILAS"]))
for fila in db.execute(sys.argv[1]):
    print(*fila, sep="|")
"""


def _k128(tmp_path, filas=(), doc=PARCIAL, caido=""):
    prod, sql = tmp_path / "prod", tmp_path / "prodsql"
    prod.write_text('#!/bin/sh\n[ "$*" = "cat /var/lib/coinalyze/ultimo-despliegue.json" ] || exit 3\necho "$DOC"\n')
    sql.write_text(f"#!{sys.executable}\n{SQL}")
    for canal in (prod, sql):
        if canal.name == caido:
            canal.write_text("#!/bin/sh\nexit 7\n")
        canal.chmod(0o755)
    datos = [(feed, tipo, (TS + timedelta(seconds=s)).isoformat()) for feed, tipo, s in filas]
    env = dict(os.environ, K128_PROD=str(prod), K128_PRODSQL=str(sql), DOC=json.dumps(doc), FILAS=json.dumps(datos))
    assert CHECK.is_file(), CHECK.name
    r = subprocess.run([CHECK], env=env, capture_output=True, text=True, timeout=15)
    assert r.stdout, r.stderr
    return r.returncode, r.stdout.splitlines()[0]


def test_verde_sin_huecos_de_los_dos_feeds_en_la_ventana(tmp_path):
    rc, linea = _k128(tmp_path, [("orderflow", "disconnect", -601), ("libro", "queue_full", 1801),
                                ("liquidations", "collector_outage", 0)])
    assert rc == 0 and linea.startswith("VERDE") and "0" in linea, linea


def test_rojo_con_una_fila_de_orderflow(tmp_path):
    rc, linea = _k128(tmp_path, [("orderflow", "collector_outage", 0)])
    assert rc == 1 and linea.startswith("ROJO") and "orderflow|collector_outage|1" in linea, linea


def test_incluye_los_extremos_y_agrupa_por_feed_y_evidencia(tmp_path):
    rc, linea = _k128(tmp_path, [("libro", "queue_full", -600), ("libro", "queue_full", 1800),
                                ("libro", "disconnect", 1), ("orderflow", "disconnect", 2)])
    assert rc == 1 and all(x in linea for x in ("libro|queue_full|2", "libro|disconnect|1", "orderflow|disconnect|1"))


def test_solo_excluye_el_feed_reiniciado(tmp_path):
    doc = dict(PARCIAL, reiniciadas=["coinalyze-api", "coinalyze-libro"])
    filas = [("libro", "collector_outage", 0)]
    rc, linea = _k128(tmp_path, filas, doc)
    assert rc == 0 and linea.startswith("VERDE") and "orderflow" in linea, linea
    rc, linea = _k128(tmp_path, [*filas, ("orderflow", "disconnect", 0)], doc)
    assert rc == 1 and "orderflow|disconnect|1" in linea and "libro|" not in linea, linea


@pytest.mark.parametrize("canal", ["prod", "prodsql"])
def test_sin_canal(tmp_path, canal):
    rc, linea = _k128(tmp_path, caido=canal)
    assert rc == 2 and linea.startswith("SIN JUZGAR") and canal in linea, linea


@pytest.mark.parametrize(("doc", "motivo"), [
    ({"ts": PARCIAL["ts"], "resultado": "ok"}, "camino"),
    (dict(PARCIAL, camino="completo"), "completo"),
    (dict(PARCIAL, resultado="revertido"), "revertido"),
    (dict(PARCIAL, ts=(TS - timedelta(days=7)).isoformat()), "7"),
    (dict(PARCIAL, ts=(TS + timedelta(minutes=45)).isoformat()), "ventana"),
    (dict(PARCIAL, reiniciadas=None), "reiniciadas"),
    (dict(PARCIAL, reiniciadas=["coinalyze-api", "coinalyze-libro", "coinalyze-orderflow"]), "ambos"),
])
def test_sin_despliegue_juzgable(tmp_path, doc, motivo):
    rc, linea = _k128(tmp_path, doc=doc)
    assert rc == 2 and linea.startswith("SIN JUZGAR") and motivo in linea, linea
