"""L76B-N3: el minuto de una parada se mira en futures_trades_agg igual que en spot_trades_agg.

Los dos canales de K92 son dobles que contestan SEGUN lo que se les pide: el journal de una unidad solo sale si se pide esa
unidad, y las filas de una tabla solo si la consulta la nombra."""
from __future__ import annotations

import os
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
CHECKS = ROOT / "harness/checks"
K92B = CHECKS / "K92b-el-minuto-que-miente-en-futuros.sh"
PROD = """#!/bin/sh
case "$1" in *"-u $UNIDAD_DOBLE "*) cat "$DOBLES/journal" ;; esac
tope=$(printf '%s' "$1" | sed -n 's/.* -n \\([0-9]*\\) .*/\\1/p')
n=${LINEAS:-3270}; [ "$n" -gt "$tope" ] && n=$tope
echo "K92TOTAL $n"
"""
PRODSQL = """#!/bin/sh
case "$1" in *"LEFT JOIN $TABLA_DOBLE a "*) cat "$DOBLES/filas" ;; *) echo "ERROR: otra tabla" ;; esac
"""


def _corre(tmp: Path, check: Path, cov: int, ventanas: int = 8, unidad="coinalyze-scalp.service",
           tabla="futures_trades_agg", **env) -> tuple[int, str]:
    """`ventanas` paradas de hh:16:55 a hh:17:14, y el minuto 16 de cada una con `cov` segundos (caben 55)."""
    for nombre, texto in (("prod", PROD), ("prodsql", PRODSQL)):
        (tmp / nombre).write_text(texto)
        (tmp / nombre).chmod(0o755)
    journal, filas = [], []
    for h in range(ventanas):
        d = f"2026-12-20T{h:02d}"
        journal += [f"{d}:16:55+00:00 systemd[1]: Stopping {unidad}...", f"{d}:17:14+00:00 systemd[1]: Started {unidad}."]
        filas += [f"{d}:15|0|6|60", f"{d}:16|5|6|{cov if h == ventanas - 1 else 55}", f"{d}:17|14|6|46"]
    (tmp / "journal").write_text("\n".join(journal) + "\n")
    (tmp / "filas").write_text("\n".join(filas) + "\n")
    limpio = {k: v for k, v in os.environ.items() if not k.startswith("K92")}
    r = subprocess.run(["bash", str(check)], capture_output=True, text=True, timeout=120, check=False, env={
        **limpio, "REPO": str(ROOT), "K92_PROD": str(tmp / "prod"), "K92_PRODSQL": str(tmp / "prodsql"),
        "DOBLES": str(tmp), "UNIDAD_DOBLE": unidad, "TABLA_DOBLE": tabla, **env})
    return r.returncode, r.stdout + r.stderr


@pytest.mark.parametrize(("cov", "rc_esperado"), [(55, 0), (56, 1), (60, 1)])
def test_el_minuto_de_la_parada_en_futuros(tmp_path, cov, rc_esperado):
    """El borde exacto: 5 s parado dejan 55; 56 ya es mentira."""
    rc, sale = _corre(tmp_path, K92B, cov)
    assert rc == rc_esperado, sale
    if rc:
        assert "1 minuto(s) de futures_trades_agg declaran MAS cobertura" in sale and f"07:16 caido=5s permite<=55 dice={cov}" in sale


def test_k92_sigue_mirando_el_contado(tmp_path):
    k92 = CHECKS / "K92-el-minuto-que-miente.sh"
    rc, sale = _corre(tmp_path, k92, 60, unidad="coinalyze-ws.service", tabla="spot_trades_agg", LINEAS="236")
    assert rc == 1 and "1 minuto(s) de spot_trades_agg" in sale, sale


def test_el_tope_del_journal_cabe_en_el_de_futuros_y_si_muerde_se_dice(tmp_path):
    rc, sale = _corre(tmp_path, K92B, 55)
    assert rc == 0 and "3270 lineas de journal con -n 20000" in sale, sale
    rc, sale = _corre(tmp_path, K92B, 55, LINEAS="30000")
    assert rc == 2 and "EL TOPE MORDIO" in sale, sale


def test_sin_paradas_del_colector_de_futuros_es_no_medido(tmp_path):
    rc, sale = _corre(tmp_path, K92B, 60, ventanas=1, UNIDAD_DOBLE="coinalyze-ws.service")
    assert rc == 2 and "ninguna ventana Stopping->Started de coinalyze-scalp.service" in sale, sale


def test_la_unidad_y_la_tabla_son_las_del_colector_y_el_arnes_lo_corre():
    unidad = (ROOT / "deploy/systemd/coinalyze-scalp.service").read_text()
    assert "app.scalp_collector" in unidad
    assert "INSERT INTO futures_trades_agg" in (ROOT / "app/scalp_collector.py").read_text()
    assert os.access(K92B, os.X_OK) and K92B.suffix == ".sh"  # bin/verify corre checks/*.sh
