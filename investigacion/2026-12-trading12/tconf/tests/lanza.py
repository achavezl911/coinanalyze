"""Corre confirma.py o envoltorio.py, sin cambiar un byte de los dos, como si hoy fuera otro dia y con el futuro inventado. SOLO para las pruebas.

  lanza.py CAJA HOY confirma|envoltorio ARGUMENTOS...

CAJA = copia de investigacion/2026-12-trading12 (tfluc y tconf). Con BASE_HECHA, el paso base.py se cambia por enlaces a una base ya hecha;
con CRUDO, base.py corre de verdad sobre los ficheros inventados (los pone sitecustomize.py). El envoltorio no tiene ninguna puerta para esto.
"""
from __future__ import annotations

import os
import sys
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace

caja, hoy, cual, *argv = sys.argv[1:]
RELOJ = datetime.fromisoformat(hoy).replace(tzinfo=UTC)
BASE = os.environ.get("BASE_HECHA")
sys.path.insert(0, str(Path(caja) / ("tconf/scripts" if cual == "envoltorio" else "tfluc/scripts")))


def parchea(K):
    K.datetime = SimpleNamespace(now=lambda _z: RELOJ)
    corre = K.corre

    def con_base_hecha(guiones, entorno):
        for g in guiones:
            if g[0] == "base" and BASE:
                d = Path(entorno["TFLU_SALIDA"]) / "base"
                d.mkdir(parents=True, exist_ok=True)
                for f in Path(BASE).iterdir():
                    if not (d / f.name).exists():
                        (d / f.name).symlink_to(f.resolve())
            else:
                corre([g], entorno)
    K.corre = con_base_hecha
    return K


sys.argv = [cual + ".py", *argv]
if cual == "confirma":
    import confirma

    sys.exit(parchea(confirma).lee(argv[1]))
import envoltorio  # noqa: E402
import estudio  # noqa: E402

importa = estudio.importa
estudio.importa = lambda e, env: parchea(importa(e, env))
envoltorio.ahora = lambda: RELOJ
if BASE:
    envoltorio.Lectura.insumos = lambda x: [*sorted(Path(BASE).iterdir()), *(x.rejillas / f"s1_{k}_BTC_{m}.npz" for m in x.meses for k in ("futuros", "spot"))]
sys.exit(envoltorio.main(argv))
