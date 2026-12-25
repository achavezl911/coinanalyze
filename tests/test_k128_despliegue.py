"""K128 con el JSON y las filas de data_gap plantados. Los dos canales son locales."""

import json
import os
import subprocess
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

CHECK = Path(__file__).resolve().parents[1] / "harness/checks/K128-despliegue-sin-hueco.sh"


def _ts() -> datetime:
    """El despliegue de prueba, una hora antes de AHORA: se calcula en cada prueba, no al importar (T19 C4: con TS fijado
    al importar, doc4-ventana caia si la suite tardaba mas de una hora en llegar a ella)."""
    return datetime.now(UTC).replace(microsecond=0) - timedelta(hours=1)


def _parcial(ts: datetime) -> dict:
    return {"ts": ts.strftime("%Y-%m-%dT%H:%M:%SZ"), "camino": "parcial", "resultado": "ok",
            "reiniciadas": ["coinalyze-api"]}

# El doble ejecuta la consulta sobre las filas de prueba, todas con start_ts en UTC.
SQL = """import json, os, sqlite3, sys
db = sqlite3.connect(":memory:")
db.execute("CREATE TABLE data_gap(feed, feed_class, exchange, market, symbol, start_ts, end_ts, evidence_type, detection_reason)")
db.executemany("INSERT INTO data_gap VALUES (?,?,?,?,?,?,?,?,?)", json.loads(os.environ["FILAS"]))
for fila in db.execute(sys.argv[1]):
    print(*fila, sep="|")
"""


def _k128(tmp_path, filas=(), doc=None, caido="", reales=(), ts=None):
    ts = ts or _ts()
    doc = _parcial(ts) if doc is None else doc
    prod, sql = tmp_path / "prod", tmp_path / "prodsql"
    prod.write_text('#!/bin/sh\n[ "$*" = "cat /var/lib/coinalyze/ultimo-despliegue.json" ] || exit 3\necho "$DOC"\n')
    sql.write_text(f"#!{sys.executable}\n{SQL}")
    for canal in (prod, sql):
        if canal.name == caido:
            canal.write_text("#!/bin/sh\nexit 7\n")
        canal.chmod(0o755)
    datos = [(feed, "event_stream", venue, "perp", "SOL", (ts + timedelta(seconds=s)).isoformat(),
              None, tipo, None) for feed, tipo, s, venue in filas]
    datos.extend(reales)
    env = dict(os.environ, K128_PROD=str(prod), K128_PRODSQL=str(sql), DOC=json.dumps(doc), FILAS=json.dumps(datos))
    assert CHECK.is_file(), CHECK.name
    r = subprocess.run([CHECK], env=env, capture_output=True, text=True, timeout=15)
    assert r.stdout, r.stderr
    return r.returncode, r.stdout.splitlines()[0]


def test_verde_sin_huecos_de_los_dos_feeds_en_la_ventana(tmp_path):
    rc, linea = _k128(tmp_path, [("orderflow", "disconnect", -601, "a"), ("libro", "queue_full", 1801, "a"),
                                ("liquidations", "collector_outage", 0, "a")])
    assert rc == 0 and linea.startswith("VERDE") and "0 de fondo" in linea, linea


def _comun(feed):
    return [(feed, "disconnect", 0, venue) for venue in "abc"]


def test_rojo_con_hueco_comun_de_orderflow(tmp_path):
    rc, linea = _k128(tmp_path, [("orderflow", "collector_outage", 0, v) for v in "abc"])
    assert rc == 1 and linea.startswith("ROJO") and "orderflow|collector_outage|3" in linea, linea


@pytest.mark.parametrize("extremo", [-600, 300])
def test_incluye_los_extremos_y_agrupa_por_feed_y_evidencia(tmp_path, extremo):
    filas = [("libro", "queue_full", extremo, "a"), ("libro", "queue_full", extremo, "b"),
             ("libro", "disconnect", extremo, "c"), ("orderflow", "disconnect", extremo, "a")]
    rc, linea = _k128(tmp_path, filas)
    assert rc == 1 and all(x in linea for x in ("libro|queue_full|2", "libro|disconnect|1"))


def test_solo_excluye_el_feed_reiniciado(tmp_path):
    ts = _ts()
    doc = dict(_parcial(ts), reiniciadas=["coinalyze-api", "coinalyze-libro"])
    filas = _comun("libro")
    rc, linea = _k128(tmp_path, filas, doc, ts=ts)
    assert rc == 0 and "VERDE" in linea and "0 de fondo" in linea and "orderflow" in linea and "libro" not in linea
    rc, linea = _k128(tmp_path, filas + _comun("orderflow"), doc, ts=ts)
    assert rc == 1 and "orderflow|disconnect|3" in linea and "libro" not in linea, linea


def test_fondo_real_del_13_de_diciembre(tmp_path):
    # Despliegue 19:45:33Z. Trasladamos la fila con él para que no caduque a los siete días.
    ts = _ts()
    desfase = ts - datetime.fromisoformat("2026-12-13T19:45:33Z")
    fila = ("orderflow", "event_stream", "bitget_usdt", "perp", "SOL",
            (datetime.fromisoformat("2026-12-13T19:56:00Z") + desfase).isoformat(),
            (datetime.fromisoformat("2026-12-13T19:59:00Z") + desfase).isoformat(),
            "disconnect", "minuto con 56 s de 60 cubiertos")
    rc, linea = _k128(tmp_path, reales=[fila], ts=ts)
    assert rc == 0 and linea.startswith("VERDE") and "1 de fondo: bitget_usdt/orderflow" in linea
    assert "24 h" in linea and "orderflow=0" in linea


@pytest.mark.parametrize(("segundos", "rojo"), [
    ((0, 15, 59), True), ((0, 300, 600), False), ((0, 0), False),
    ((59, 120, 179), True), ((59, 120, 180), False),
])
def test_fondo_coincidencia(tmp_path, segundos, rojo):
    filas = [("orderflow", "disconnect", s, str(i)) for i, s in enumerate(segundos)]
    rc, linea = _k128(tmp_path, filas)
    if rojo:
        assert rc == 1 and linea.startswith("ROJO") and "orderflow" in linea
        assert all(f"{i}/orderflow" in linea for i in range(3))
    else:
        assert rc == 0 and linea.startswith("VERDE") and f"{len(filas)} de fondo" in linea


def test_fondo_no_mezcla_feeds_ni_repite_venue_y_cuenta_base(tmp_path):
    filas = _comun("orderflow")[:2] + [("orderflow", "disconnect", 1, "a"), ("libro", "disconnect", 0, "c")]
    filas += [("orderflow", "disconnect", s, "a") for s in (-87001, -87000, -601)]
    rc, linea = _k128(tmp_path, filas)
    assert rc == 0 and "4 de fondo" in linea and "orderflow=2" in linea and "libro=0" in linea


@pytest.mark.parametrize("canal", ["prod", "prodsql"])
def test_sin_canal(tmp_path, canal):
    rc, linea = _k128(tmp_path, caido=canal)
    assert rc == 2 and linea.startswith("SIN JUZGAR") and canal in linea, linea


# CER-2: antes salian como los demas, SIN JUZGAR. No es que algo fallara: no hay despliegue que juzgar, y se dice asi
CASOS_SIN_OCASION = [
    (lambda ts: dict(_parcial(ts), camino="completo"), "completo"),
    (lambda ts: dict(_parcial(ts), ts=(ts - timedelta(days=7)).isoformat()), "7"),
    (lambda ts: dict(_parcial(ts), reiniciadas=["coinalyze-api", "coinalyze-libro", "coinalyze-orderflow"]), "ambos"),
]
CASOS_SIN_JUZGAR = [  # el documento, en funcion del instante del despliegue de prueba
    (lambda ts: {"ts": _parcial(ts)["ts"], "resultado": "ok"}, "camino"),
    (lambda ts: dict(_parcial(ts), camino="completo", resultado="revertido"), "completo"),
    (lambda ts: dict(_parcial(ts), resultado="revertido"), "revertido"),
    (lambda ts: dict(_parcial(ts), ts=(ts + timedelta(minutes=45)).isoformat()), "ventana"),
    (lambda ts: dict(_parcial(ts), reiniciadas=None), "reiniciadas"),
]


@pytest.mark.parametrize(("doc", "motivo"), CASOS_SIN_JUZGAR,
                         ids=[f"doc{i}-{m}" for i, (_, m) in enumerate(CASOS_SIN_JUZGAR)])
def test_sin_despliegue_juzgable(tmp_path, doc, motivo):
    ts = _ts()
    rc, linea = _k128(tmp_path, doc=doc(ts), ts=ts)
    assert rc == 2 and linea.startswith("SIN JUZGAR") and motivo in linea, linea


@pytest.mark.parametrize(("doc", "motivo"), CASOS_SIN_OCASION, ids=[m for _, m in CASOS_SIN_OCASION])
def test_sin_despliegue_que_juzgar_dice_sin_ocasion(tmp_path, doc, motivo):
    ts = _ts()
    rc, linea = _k128(tmp_path, doc=doc(ts), ts=ts)
    assert rc == 2 and linea.startswith("SIN OCASION: ") and motivo in linea, linea


def _corte(minuto):
    return [("orderflow", "disconnect", minuto * 60 + s, str(v)) for s in (0, 10, 20) for v in range(9)]


@pytest.mark.parametrize(("n24", "color", "rc_esperado", "p"), [
    (0, "ROJO", 1, "0.00"), (12, "AMBAR", 0, "0.12"), (3, "ROJO", 1, "0.03"),
])
def test_agrupamiento_segun_base(tmp_path, n24, color, rc_esperado, p):
    base = [fila for i in range(n24) for fila in _corte(-60 * (i + 1))]
    rc, linea = _k128(tmp_path, base + _corte(2))
    assert rc == rc_esperado and linea.startswith(color), linea
    assert "9 venues" in linea and "27 filas" in linea, linea
    assert f"base 24 h {n24} (p={p})" in linea, linea
    if color == "AMBAR":
        assert "agrupamiento no atribuible" in linea


def test_agrupamiento_tardio_es_fondo(tmp_path):
    rc, linea = _k128(tmp_path, _corte(-60) + _corte(12))
    assert rc == 0 and linea.startswith("VERDE") and "27 de fondo" in linea, linea
    assert "agrupamientos 24 h: orderflow=1, libro=0" in linea, linea
