"""scripts/sql/operaciones.sql contra una base con el esquema y datos INVENTADOS: la tendencia y la sesion salen como en Python.
Pide TEST_DATABASE_URL (una base de pruebas con sql/schema.sql). Todo va en una transaccion que se deshace."""
from __future__ import annotations

import os
import subprocess
from pathlib import Path

import cambios as K
import comun as C
import numpy as np
import pandas as pd
import pytest

URL = os.environ.get("TEST_DATABASE_URL")
SQL = Path(__file__).resolve().parents[1] / "scripts" / "sql" / "operaciones.sql"
pytestmark = pytest.mark.skipif(not URL, reason="pide TEST_DATABASE_URL")


def corre(texto: str) -> str:
    r = subprocess.run(["psql", "-X", "-q", "-At", "-F", "\t", "-v", "ON_ERROR_STOP=1", URL], input=texto, capture_output=True, text=True, timeout=120)
    assert r.returncode == 0, r.stderr
    return r.stdout


def test_agregado_igual_que_en_python():
    rng = np.random.default_rng(7)
    n, e0 = 2400, C.a_minuto("2025-11-01")
    c = 50000 * np.exp(np.cumsum(rng.normal(0, 0.008, n)))
    o = np.r_[c[0], c[:-1]]
    h, lo = np.maximum(o, c) * (1 + rng.uniform(0, 0.004, n)), np.minimum(o, c) * (1 - rng.uniform(0, 0.004, n))
    ts = [str(C.a_fecha(e0 + 240 * i)) for i in range(n)]
    velas = ",".join(f"('{t}','BTCUSDT_PERP.A','4hour',{a!r},{b!r},{x!r},{d!r},1,0.5,1,1)" for t, a, b, x, d in
                     zip(ts, *(map(float, y) for y in (o, h, lo, c)), strict=True))
    m = 60
    e = np.sort(rng.choice(np.arange(e0 + 240 * 1500, e0 + 240 * (n - 10)), m, replace=False))
    lado, pb = rng.choice([-1, 1], m), rng.normal(5, 80, m)
    ms = [int((C.a_fecha(x) - pd.Timestamp(0, tz="UTC")).total_seconds() * 1000) for x in e]
    pos = [f"BTCUSDT:{'Buy' if s > 0 else 'Sell'}:{x}" for s, x in zip(lado, ms, strict=True)]
    # dos ordenes de cierre por vida, 0,5 + 0,5 a 1.000: nominal 1.000 USD, luego pnl = pb / 10
    ops = ",".join(f"('{i}{j}','BTCUSDT',0.5,1000,1000,0,to_timestamp({x / 1000 + 7200}))" for i, x in enumerate(ms) for j in "ab")
    cie = ",".join(f"('cierre','{p}','A FAVOR',{y / 10!r},'{{\"ordenes\": [\"{i}a\", \"{i}b\"]}}')" for i, (p, y) in enumerate(zip(pos, map(float, pb), strict=True)))
    prepara = ("BEGIN; SET LOCAL TimeZone='UTC';"
               f"INSERT INTO ohlcv (ts, symbol, interval, open, high, low, close, volume, buy_volume, tx, btx) VALUES {velas};"
               f"INSERT INTO bot_operacion (orden, symbol, cantidad, entrada, salida, pnl_usd, cerrada) VALUES {ops};"
               f"INSERT INTO bot_evaluacion (tipo, posicion, veredicto, pnl_usd, detalle) VALUES {cie};"
               "INSERT INTO bot_evaluacion (tipo, posicion, veredicto, pnl_usd, detalle) VALUES ('cierre','BTCUSDT:Buy:1700000000000','A FAVOR',NULL,'{\"ordenes\": []}');")
    cuerpo = SQL.read_text().replace("BEGIN TRANSACTION READ ONLY;", "")
    d = pd.DataFrame([x.split("\t") for x in corre(prepara + cuerpo).strip().splitlines()]).set_index([0, 1])

    v = {"h": h, "l": lo, "c": c, "ok": np.ones(n, dtype=bool)}
    est = K.confirma(K.patron(v), 2)[(e - e0) // 240 - 1]  # la ultima vela cerrada al entrar
    casos = {("tendencia", "a favor"): est * lado > 0, ("tendencia", "en contra"): est * lado < 0, ("lado", "largo"): lado > 0, ("TOTAL", "todo"): lado != 0,
             **{("sesion", x): C.sesion(e) == x for x in ("finde", "eeuu", "madrugada", "resto")}}
    rec = pd.Series(np.log(h / lo) ** 2).rolling(6, min_periods=1).sum().to_numpy()
    puesto = np.array([(rec[max(0, j - 2190): j] < rec[j]).mean() for j in (e - e0) // 240 - 1])
    casos |= {("volatilidad", "tranquilo"): puesto < 1 / 3, ("volatilidad", "movido"): puesto >= 2 / 3}
    for clave, si in casos.items():
        if si.sum() < 5:
            assert clave not in d.index
            continue
        f = d.loc[clave]
        assert int(f[2]) == si.sum(), clave
        assert float(f[5]) == pytest.approx(pb[si].mean(), abs=0.051), clave
        assert float(f[6]) == pytest.approx(pb[si].std(ddof=1), abs=0.051), clave
    assert int(d.loc[("TOTAL", "todo"), 3]) == 1  # la que no tiene cifra se cuenta aparte, no como un cero
    assert float(d.loc[("TOTAL", "todo"), 8]) == 2.0
