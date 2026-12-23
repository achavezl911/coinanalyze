"""Borra carpetas de trabajo de este encargo, dichas por su nombre y solo dentro de TCONF_DATOS."""
from __future__ import annotations

import os
import shutil
import sys
from pathlib import Path

D = Path(os.environ.get("TCONF_DATOS", "/datos/investigacion/trading12/tconf")).resolve()
for x in sys.argv[1:]:
    q = (D / x).resolve()
    if D not in q.parents:
        raise SystemExit(f"fuera de {D}: {q}")
    shutil.rmtree(q, ignore_errors=True)
