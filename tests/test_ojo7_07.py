"""OJO-7 · 07 · dos despliegues seguidos que fallan se llevan el volcado de antes del esquema que corre.

backup.sh dice que «basta con el del release activo y el del ultimo intento», y deploy-coinalyze, que el que conserva «es la foto de la
base de antes del esquema que corre ahora». Los dos guardan los dos mas nuevos, sin mirar de que release son: cada intento con esquema deja
el suyo aunque se deshaga, y al segundo que falla el del release activo se borra. La poda, por su puerta (`--solo-podar`)."""

from __future__ import annotations

import os
import subprocess
import time
from pathlib import Path

import pytest

GUION = Path(__file__).resolve().parents[1] / "scripts/backup.sh"
ACTIVO, INTENTOS = "a" * 40, ["b" * 40, "c" * 40]


@pytest.mark.parametrize("fallidos", [pytest.param(1, id="control_un_intento"), pytest.param(2, id="dos_intentos")])
def test_queda_el_volcado_del_release_activo(tmp_path, fallidos):
    ahora = time.time()
    for i, sha in enumerate([ACTIVO, *INTENTOS[:fallidos]]):  # el del activo, de hace 20 dias; los intentos, de hoy
        f = tmp_path / f"predeploy-{sha}-2026121{i}000000.sql.gz"
        f.write_bytes(b"volcado")
        os.utime(f, (ahora - (20 * 86400 if i == 0 else 7200 - i * 600),) * 2)
    env = dict(os.environ, BACKUP_DIR=str(tmp_path), COINALYZE_ENV_FILE="/dev/null")
    env.pop("PREDEPLOY_KEEP", None)
    r = subprocess.run(["bash", str(GUION), "--solo-podar"], env=env, capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    assert [x for x in tmp_path.iterdir() if ACTIVO in x.name], r.stderr
