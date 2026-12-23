"""Guarda de rep1/scripts/cinta.py: los lectores abren ficheros hasta el 2026-12-15 y la linea `y[ciego:] = np.nan` deja en blanco lo del 2026-11-13 en adelante.

Corre el cinta.py de verdad con lectores de juguete que traen dato hasta el final. La ultima prueba quita esa linea (y la del libro) en una copia y exige que esto se ponga rojo.
"""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

RAIZ = Path(__file__).resolve().parents[2]
CORRE = """
import sys
from pathlib import Path
import numpy as np, pandas as pd
sys.path.insert(0, sys.argv[1]); d = Path(sys.argv[2]); sys.argv = ["cinta.py"]
import cinta as X, rep
import base as B, comun as C
B.BASE, C.SALIDA = d / "base", d
lleno = lambda ks: {k: np.ones(C.N) for k in ks}
B.velas = lambda s: lleno("ohlc")
B.flujos = lambda con, s: lleno(["sc", "oi", "oi_bybit", *("d_" + m for m in C.MERCADOS), *("v_" + m for m in C.MERCADOS)])
B.metricas = lambda s, b: b.update(lleno(["rcta", "rcta_byb"]))
X.funding, X.oi_en_hueco = (lambda con, s: (np.ones(C.N), {})), (lambda con, s: 0)
B.profundidad = lambda: (pd.DataFrame({"t": np.arange(0, C.N * 60, 3600.0)}), {"ausentes": [], "filas": 0})
X.main()
ciego = C.a_minuto("2026-11-13")
assert ciego < C.N - 30 * 1440, "la rejilla ya no pasa del corte: esta prueba no probaria nada"
fs = sorted((d / "base").glob("*.npy"))
assert len(fs) == 3 * 22, len(fs)
for f in fs:
    v = np.isfinite(np.load(f))
    assert v[:ciego].all(), f"{f.name}: falta dato de antes del corte"
    assert not v[ciego:].any(), f"PASA DATO: {f.name} desde {C.a_fecha([ciego + np.argmax(v[ciego:])])[0]}"
t = pd.read_parquet(d / "base/prof_BTC.parquet")["t"]
assert t.max() < ciego * 60 and len(t) == ciego // 60, "PASA DATO: prof_BTC"
print("en blanco")
"""


def corre(raiz: Path, d: Path) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, "-c", CORRE, str(raiz / "rep1/scripts"), str(d)], capture_output=True, text=True, env={"PATH": "/usr/bin:/bin", "REP_DATOS": str(d), "PYTHONDONTWRITEBYTECODE": "1"})


def test_nada_del_2026_11_13_en_adelante_llega_a_la_base(tmp_path):
    r = corre(RAIZ, tmp_path)
    assert r.returncode == 0 and r.stdout.endswith("en blanco\n"), r.stderr[-1500:]


@pytest.mark.parametrize(("linea", "queda"), [("            y[ciego:] = np.nan\n", ""), ('p[p["t"] < ciego * 60].to_parquet', "p.to_parquet"), ("            y[ciego:] = np.nan\n", "            y[ciego + 1440:] = np.nan\n")])
def test_sin_esa_linea_se_pone_rojo(tmp_path, linea, queda):
    for x in ("rep1/scripts", "tfluc/scripts"):
        (tmp_path / x).mkdir(parents=True)
        for f in (RAIZ / x).glob("*.py"):
            (tmp_path / x / f.name).write_bytes(f.read_bytes())
    g = tmp_path / "rep1/scripts/cinta.py"
    t = g.read_text()
    assert t.count(linea) == 1
    g.write_text(t.replace(linea, queda))
    r = corre(tmp_path, tmp_path / "datos")
    assert r.returncode == 1 and "PASA DATO" in r.stderr, r.stderr[-1500:]
