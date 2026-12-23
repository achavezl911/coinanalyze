"""El envoltorio de verdad con datos y medidas de juguete, para probar en segundos su orden, su sello, su cerrojo y sus cortes. SOLO para las pruebas.

  juguete.py CAJA HOY ORDEN FECHA    por el entorno: DATO (contenido de la base), CORTAS (ids sin casos), COB, DUERME (s), MUERE, HUECO
"""
from __future__ import annotations

import os
import signal
import sys
import time
from datetime import UTC, datetime
from pathlib import Path

import pandas as pd

caja, hoy, *argv = sys.argv[1:]
sys.path.insert(0, str(Path(caja) / "tconf/scripts"))
import envoltorio as E  # noqa: E402

J = os.environ.get


def prepara(x):
    (x.con / "base").mkdir(parents=True, exist_ok=True)
    (x.con / "s1").mkdir(exist_ok=True)
    (x.con / "base/dato.npy").write_text(J("DATO", "uno"))
    x.quitado = pd.DataFrame([(1, "BTC_c", 1, "juego")] if J("HUECO") else [], columns=["dia", "serie", "quitados", "motivo"])


def cuenta(x):
    c, cortas = x.celdas, J("CORTAS", "").split(",")
    n = [29 if i in cortas else 500 for i in c["id"]]
    return pd.DataFrame({"id": c["id"], "celda": c["celda"], "n": n, "n_ef": n, "minimo_n": c["minimo_n"], "minimo_n_ef": c["minimo_n_ef"], "llega": [k >= m for k, m in zip(n, c["minimo_n"], strict=True)]})


def mide(x, salida, tablas, con_marca):
    print("midiendo", flush=True)
    assert (x.sello / "APERTURA.json").exists() and x.fecha in x.leidas(), "mide sin haber sellado"
    time.sleep(float(J("DUERME", "0")))
    if J("MUERE"):
        os.kill(os.getpid(), signal.SIGKILL)
    c = x.K.congelado()
    c = c[c["lectura"] == x.fecha].assign(n=500, efecto=1.0 if con_marca else 2.0, li=0.5, ls=1.5, p=0.0001)
    (x.datos / "entorno.txt").write_text(" ".join(f"{k}={v}" for k, v in sorted(os.environ.items()) if k.startswith("TFLU_")))
    return x.K.veredicto(c)


L = E.Lectura
L.insumos, L.prepara, L.cuenta, L.mide = lambda x: [], prepara, cuenta, mide
L.cobertura = lambda x: {"BTC_c": 1.0, "SOL_oi": float(J("COB", "1"))}
E.ahora = lambda: datetime.fromisoformat(hoy).replace(tzinfo=UTC)
sys.exit(E.main(argv))
