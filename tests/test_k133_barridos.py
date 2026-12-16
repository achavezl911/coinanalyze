"""K133 con canales falsos: prodsql da filas plantadas y prod corre su orden sobre un log de Postgres plantado."""

import gzip
import os
import re
import subprocess
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

RAIZ = Path(__file__).resolve().parents[1]
CHECK = RAIZ / "harness/checks/K133-los-barridos-y-las-cancelaciones.sh"
AHORA = datetime(2026, 12, 16, 5, 23, tzinfo=UTC)
HOY = AHORA.date()
# Lectura del operador en 140 el 2026-12-16 05:23Z.
BASE = {"ohlcv": 56_037_557_174, "spot_trades_agg": 29_062_860_958, "signal_outcome": 16_065_575_332,
        "signal_observation": 14_161_806_921, "metrics_snapshot": 6_018_380_871}
LOG = "postgresql-17-main.log"
TIMEOUT = "ERROR:  canceling statement due to statement timeout"
LOCK = "ERROR:  canceling statement due to lock timeout"
PROHIBIDOS = re.compile(r"[|;&$<>'\"*?\[\]`]")

# prod de verdad: los argumentos van a un shell de 140 sin comillas, stderr mezclado y rc 0 (la tuberia acaba en _corta).
PROD = """#!/bin/sh
printf '%s\\n' "$*" >> "$REGISTRO"
[ -n "${PROD_CAIDO:-}" ] && { echo "ssh: connect to host 140 port 22: No route to host" >&2; exit 255; }
[ -n "${PROD_MUDO:-}" ] && { echo "ssh: connect to host 140 port 22: Connection timed out"; exit 0; }
cmd=$(printf '%s' "$*" | sed "s#/var/log/postgresql#$LOGS#g")
sh -c "$cmd" 2>&1
exit 0
"""
PRODSQL = """#!/bin/sh
[ -n "${PRODSQL_CAIDO:-}" ] && { echo "ssh: connect to host 140 port 22: No route to host" >&2; exit 255; }
cat "$FILAS"
"""


def _canales(tmp_path):
    for nombre, texto in (("prod", PROD), ("prodsql", PRODSQL)):
        (tmp_path / nombre).write_text(texto)
        (tmp_path / nombre).chmod(0o755)
    (tmp_path / "logs").mkdir(exist_ok=True)


def _log(tmp_path, eventos=(), dias=range(-21, 1)):
    """Una linea de checkpoint por dia y los eventos (desfase del dia, texto, cuantos). Rota como 140: .2.gz, .1 y el
    vivo; la ventana de 7 dias cruza .1 y el vivo, y .2.gz da la cobertura."""
    logs = tmp_path / "logs"
    logs.mkdir(exist_ok=True)
    partes = {".2.gz": [], ".1": [], "": []}
    for d in dias:
        dia = HOY + timedelta(days=d)
        lineas = [f"{dia} 06:00:00.001 UTC [12] LOG:  checkpoint starting: time"]
        for desfase, texto, n in eventos:
            if desfase == d:
                lineas += [f"{dia} 1{i // 3600}:{i // 60 % 60:02d}:{i % 60:02d}.123 UTC [99] coinalyze@coinalyze {texto}\n"
                           f"{dia} 1{i // 3600}:{i // 60 % 60:02d}:{i % 60:02d}.123 UTC [99] coinalyze@coinalyze STATEMENT:  SELECT 1" for i in range(n)]
        partes[".2.gz" if d <= -8 else ".1" if d <= -2 else ""] += lineas
    for sufijo, lineas in partes.items():
        if lineas:
            texto = "".join(linea + "\n" for linea in lineas)
            if sufijo.endswith(".gz"):
                (logs / f"{LOG}{sufijo}").write_bytes(gzip.compress(texto.encode()))
            else:
                (logs / f"{LOG}{sufijo}").write_text(texto)


def _corre(tmp_path, filas=None, reloj=AHORA, **extra):
    _canales(tmp_path)
    (tmp_path / "filas").write_text("".join(f"{t}|{v}\n" for t, v in sorted((filas or BASE).items())))
    env = dict(os.environ, K133_REPO=str(RAIZ), K133_PRODSQL=str(tmp_path / "prodsql"),
               K133_PROD=str(tmp_path / "prod"), K133_ESTADO=str(tmp_path / "estado.tsv"),
               K133_RELOJ=reloj.isoformat(), FILAS=str(tmp_path / "filas"), LOGS=str(tmp_path / "logs"),
               REGISTRO=str(tmp_path / "registro"), **extra)
    assert CHECK.is_file(), CHECK.name
    r = subprocess.run([CHECK], env=env, capture_output=True, text=True, timeout=30)
    assert r.stdout, r.stderr
    return r.returncode, r.stdout


def _mas(total):
    """BASE con `total` lecturas secuenciales mas, repartidas entre las 5 tablas."""
    return {t: v + total // 5 + (total % 5 if t == "ohlcv" else 0) for t, v in BASE.items()}


def _siembra(tmp_path, *lecturas):
    """Lecturas guardadas: (horas antes de AHORA, lectura)."""
    (tmp_path / "estado.tsv").write_text("".join(
        "\t".join([(AHORA - timedelta(hours=h)).isoformat(), *(f"{k}={v}" for k, v in sorted(lect.items()))]) + "\n"
        for h, lect in lecturas))


def _linea(salida, nombre):
    return next(linea for linea in salida.splitlines() if linea.startswith(f"  {nombre}: "))


def _dos_lecturas(tmp_path, total, separacion=timedelta(hours=24)):
    _log(tmp_path)
    rc, salida = _corre(tmp_path, reloj=AHORA - separacion)
    assert rc == 2 and "barridos: NO MEDIDO: ninguna lectura guardada" in salida, salida
    return _corre(tmp_path, _mas(total))


def test_a_400m_en_24h_verde(tmp_path):
    rc, salida = _dos_lecturas(tmp_path, 400_000_000)
    primera = salida.splitlines()[0]
    assert rc == 0 and salida.rstrip().endswith("VERDE"), salida
    assert primera == "barridos 400 M/dia (umbral 494 M) · cancelaciones max 0/dia en 7 dias", primera
    assert len((tmp_path / "estado.tsv").read_text().splitlines()) == 2


def test_a_600m_en_24h_rojo_con_la_cifra(tmp_path):
    rc, salida = _dos_lecturas(tmp_path, 600_000_000)
    assert rc == 1 and salida.startswith("barridos 600 M/dia (umbral 494 M)"), salida
    assert "ROJO: barridos" in salida and "cancelaciones: VERDE" in salida, salida


@pytest.mark.parametrize(("total", "rc", "cifra"), [(400_000_000, 0, "480 M"), (420_000_000, 1, "504 M")])
def test_a_20h_se_escala_a_24h(tmp_path, total, rc, cifra):
    r, salida = _dos_lecturas(tmp_path, total, timedelta(hours=20))
    assert r == rc and salida.startswith(f"barridos {cifra}/dia"), salida


def test_a_toma_la_guardada_mas_cercana_a_24h(tmp_path):
    _log(tmp_path)
    _siembra(tmp_path, (47, _mas(-900_000_000)), (23, _mas(-300_000_000)), (2, _mas(-10_000_000)))
    rc, salida = _corre(tmp_path)
    assert rc == 0 and salida.startswith("barridos 313 M/dia"), salida  # 300 M en 23 h
    assert "contra la lectura de 2026-12-15T06:23Z (23.0 h" in salida, salida


def test_b_una_sola_lectura_no_medido(tmp_path):
    _log(tmp_path)
    rc, salida = _corre(tmp_path)
    assert rc == 2 and salida.startswith("barridos NO MEDIDO/dia (umbral 494 M) · cancelaciones max 0/dia"), salida
    assert "medirá desde 2026-12-17T01:23Z" in _linea(salida, "barridos") and salida.endswith("no hay veredicto\n")


def test_b_dos_lecturas_a_3h_no_medido(tmp_path):
    rc, salida = _dos_lecturas(tmp_path, 600_000_000, timedelta(hours=3))
    assert rc == 2 and salida.startswith("barridos NO MEDIDO/dia"), salida
    assert "(1 en" in salida and "medirá desde 2026-12-16T22:23Z" in salida and "ROJO" not in salida, salida


def test_c_seq_tup_read_que_baja_no_medido(tmp_path):
    _log(tmp_path)
    _siembra(tmp_path, (24, BASE))
    reiniciada = dict(_mas(600_000_000), ohlcv=1_000)
    rc, salida = _corre(tmp_path, reiniciada)
    assert rc == 2 and salida.startswith("barridos NO MEDIDO/dia"), salida
    assert "bajó en ohlcv" in salida and "reinicio de estadísticas" in salida, salida
    barridos = _linea(salida, "barridos")
    assert "VERDE" not in barridos and "ROJO" not in barridos and "-" not in salida.splitlines()[0], salida


def test_c_baja_entre_lecturas_intermedias_no_medido(tmp_path):
    """Un reinicio entre la referencia y ahora no se tapa aunque el valor actual vuelva a superar el de la referencia."""
    _log(tmp_path)
    _siembra(tmp_path, (24, BASE), (12, {t: 5 for t in BASE}))
    rc, salida = _corre(tmp_path, _mas(100_000_000))
    assert rc == 2 and "bajó en metrics_snapshot, ohlcv" in salida, salida


def _cancelaciones(tmp_path, eventos):
    _log(tmp_path, eventos)
    _siembra(tmp_path, (24, BASE))
    return _corre(tmp_path, _mas(100_000_000))


def test_d_una_por_timeout_cada_dia_verde(tmp_path):
    # Las de fuera de la ventana (el dia -8, en .2.gz, y hoy) no cuentan.
    rc, salida = _cancelaciones(tmp_path, [(d, TIMEOUT, 1) for d in range(-7, 0)] + [(-8, TIMEOUT, 9), (0, TIMEOUT, 9)])
    assert rc == 0 and salida.startswith("barridos 100 M/dia (umbral 494 M) · cancelaciones max 1/dia en 7 dias"), salida
    assert "statement_timeout 7 en 2026-12-09..2026-12-15" in salida, salida


def test_d_dos_un_dia_rojo_nombrando_el_dia(tmp_path):
    rc, salida = _cancelaciones(tmp_path, [(d, TIMEOUT, 1) for d in range(-7, 0)] + [(-4, TIMEOUT, 1)])
    assert rc == 1 and "cancelaciones max 2/dia en 7 dias" in salida.splitlines()[0], salida
    assert "2 o más: 2 el 2026-12-12" in salida and "ROJO: cancelaciones" in salida, salida


def test_d_cinco_de_lock_y_ninguna_de_timeout_verde(tmp_path):
    rc, salida = _cancelaciones(tmp_path, [(-3, LOCK, 5)])
    assert rc == 0 and "cancelaciones max 0/dia" in salida.splitlines()[0], salida
    assert "lock_timeout 5 (no decide)" in salida and "statement_timeout 0" in salida, salida


def test_d_las_cifras_de_140_dan_rojo(tmp_path):
    """Las del operador (12-13: 85, 12-14: 161, 12-15: 5), en el dia que toca."""
    rc, salida = _cancelaciones(tmp_path, [(-3, TIMEOUT, 85), (-2, TIMEOUT, 161), (-1, TIMEOUT, 5), (-2, LOCK, 47)])
    assert rc == 1 and "cancelaciones max 161/dia" in salida.splitlines()[0], salida
    assert "85 el 2026-12-13, 161 el 2026-12-14, 5 el 2026-12-15" in salida and "lock_timeout 47" in salida, salida


@pytest.mark.parametrize("caido", [{"PROD_CAIDO": "1"}, {"PROD_MUDO": "1"}, {"PRODSQL_CAIDO": "1"}])
def test_e_canal_caido_no_medido(tmp_path, caido):
    _log(tmp_path, [(-2, TIMEOUT, 1)])
    _siembra(tmp_path, (24, BASE))
    rc, salida = _corre(tmp_path, _mas(100_000_000), **caido)
    assert rc == 2 and salida.endswith("no hay veredicto\n"), salida
    if "PRODSQL_CAIDO" in caido:
        assert _linea(salida, "barridos").startswith("  barridos: NO MEDIDO (CANAL): prodsql rc=255"), salida
        assert salida.startswith("barridos NO MEDIDO/dia (umbral 494 M) · cancelaciones max 1/dia"), salida
    else:
        assert salida.startswith("barridos 100 M/dia (umbral 494 M) · cancelaciones max NO MEDIDO/dia"), salida
        assert _linea(salida, "cancelaciones").startswith("  cancelaciones: NO MEDIDO"), salida


@pytest.mark.parametrize("dias", [(), range(-3, 1), range(-21, -1)], ids=["vacio-sin-rotar", "corto", "parado"])
def test_e_log_que_no_cubre_la_ventana_no_medido(tmp_path, dias):
    _log(tmp_path, dias=dias)
    (tmp_path / "logs" / LOG).touch()
    _siembra(tmp_path, (24, BASE))
    rc, salida = _corre(tmp_path, _mas(100_000_000))
    assert rc == 2 and salida.startswith("barridos 100 M/dia (umbral 494 M) · cancelaciones max NO MEDIDO/dia"), salida
    assert _linea(salida, "cancelaciones").startswith("  cancelaciones: NO MEDIDO: el log"), salida


def test_las_ordenes_de_prod_no_llevan_nada_que_el_shell_de_140_interprete(tmp_path):
    _log(tmp_path)
    _corre(tmp_path)
    ordenes = (tmp_path / "registro").read_text().splitlines()
    assert len(ordenes) == 3 and not [o for o in ordenes if PROHIBIDOS.search(o)], ordenes
    assert all("/var/log/postgresql/postgresql-17-main.log" in o for o in ordenes), ordenes
