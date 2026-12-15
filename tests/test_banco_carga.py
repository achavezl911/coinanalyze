"""Fase 2 PR 13 (T8a) · tools/banco_carga/banco.py reinyecta una hora de cinta por Almacen.anade -> vuelca.

Con una hora PLANTADA pequena (no la cinta real) y el ritmo acelerado x360 (una hora en 10 s):
(a) a x1 escribe exactamente las filas de la hora (cuenta, ids y suma de usd);
(b) x2 tarda la mitad que x1 (+-10 %);
(c) el banco borra su cluster y no deja procesos.
"""

from __future__ import annotations

import gzip
import json
import os
import shutil
import subprocess
import sys
import tempfile
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path

import pytest

RAIZ = Path(__file__).resolve().parents[1]
BANCO = RAIZ / "tools" / "banco_carga" / "banco.py"
VENUES = ("binance_spot", "binance_usdm", "bybit_spot", "bybit_linear", "okx_spot", "okx_swap",
          "coinbase_spot", "bitget_usdt", "deribit_perp")
N = 1800  # una cada 2 s de la hora
H0 = datetime(2026, 12, 4, 20, tzinfo=UTC)


def _hay_pg() -> bool:
    return bool(os.environ.get("BANCO_PG_BIN")) or any(Path("/usr/lib/postgresql").glob("*/bin/initdb"))


pytestmark = pytest.mark.skipif(not _hay_pg(), reason="sin binarios de postgres para el cluster del banco")


def _planta(f: Path) -> Decimal:
    """Como la escribe archiva.sh (COPY en UTC, ORDER BY ts): fracciones de 0, 2, 3 y 6 cifras."""
    usd = Decimal(0)
    with gzip.open(f, "wt", encoding="ascii") as g:
        for i in range(N):
            ts = H0 + timedelta(seconds=2 * i, microseconds=(0, 10_000, 123_000, 456_789)[i % 4])
            texto = ts.strftime("%Y-%m-%d %H:%M:%S.%f").rstrip("0").rstrip(".") + "+00"
            activo, precio = [("BTC", "48783.66"), ("ETH", "3612.5"), ("SOL", "211.37")][i % 3]
            base = "1000" if i % 50 == 0 else "0.001"  # una de cada 50, grande (config/orderflow.json)
            u = Decimal(precio) * Decimal(base)
            usd += u
            g.write(f"{texto}\t{VENUES[i % 9]}\t{activo}\t{precio}\t{base}\t{u}\t{'tf'[i % 2]}\t{1000 + i}\n")
    return usd


def _procesos_de(raiz: str) -> list[str]:
    vivos = []
    for p in Path("/proc").iterdir():
        if not p.name.isdigit():
            continue
        try:
            cmd = (p / "cmdline").read_bytes().replace(b"\0", b" ").decode(errors="replace")
            cwd = os.readlink(p / "cwd")
        except OSError:
            continue
        if raiz in cmd or cwd.startswith(raiz):
            vivos.append(f"{p.name}: {cmd[:120]} (cwd {cwd})")
    return vivos


@pytest.fixture(scope="module")
def corridas():
    # postgres (si el banco corre como root, sus binarios van como postgres) tiene que poder entrar en la carpeta.
    padre = Path(tempfile.mkdtemp(prefix="banco-carga-test-"))
    padre.chmod(0o755)
    try:
        hora = padre / "orderflow_cinta-20261204T20Z.tsv.gz"
        usd = _planta(hora)
        res = {}
        for ritmo in (1, 2):
            salida = padre / f"x{ritmo}.json"
            r = subprocess.run([sys.executable, str(BANCO), "celda", "--hora", str(hora), "--ritmo", str(ritmo),
                                "--acelera", "360", "--dir", str(padre), "--salida", str(salida)],
                               capture_output=True, text=True, timeout=600, cwd=RAIZ)
            assert r.returncode == 0, r.stderr[-3000:]
            res[ritmo] = json.loads(salida.read_text())
        yield res, usd, padre
    finally:
        shutil.rmtree(padre, ignore_errors=True)


def test_a_x1_escribe_exactamente_las_filas_de_la_hora(corridas):
    res, usd, _ = corridas
    r = res[1]
    assert r["app"].startswith(str(RAIZ))
    assert r["inyectadas"] == N
    assert r["filas_base"]["orderflow_cinta"] == N
    assert r["cinta_ids"] == N
    assert Decimal(r["cinta_usd"]) == usd
    assert r["filas_base"]["orderflow_grande"] == N // 50
    assert r["perdidas_cinta"] == r["descartadas"] == r["duplicadas"] == r["fuera_o_sin_escribir"] == 0
    assert r["rompe"] == ["no rompe"]
    assert r["rss_pico_mb"] > r["rss_base_mb"] * 0.9 > 0
    assert r["wal_mb"] > 0 and r["base_mb"] > 0


def test_b_x2_tarda_la_mitad_que_x1(corridas):
    res, _, _ = corridas
    # La hora plantada va de 20:00:00 a 20:59:58: a x1 acelerado x360 son 9,99 s.
    assert 9.0 <= res[1]["duracion_s"] <= 11.0, res[1]["duracion_s"]
    assert res[2]["filas_base"]["orderflow_cinta"] == N
    cociente = res[2]["duracion_s"] / res[1]["duracion_s"]
    assert 0.45 <= cociente <= 0.55, cociente


def test_c_limpia_su_cluster_y_no_deja_procesos(corridas):
    res, _, padre = corridas
    for r in res.values():
        assert r["raiz"].startswith(str(padre))
        assert not Path(r["raiz"]).exists()
        assert _procesos_de(r["raiz"]) == []
    assert sorted(p.name for p in padre.iterdir() if p.name.startswith("banco-carga-")) == []
