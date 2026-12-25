"""OJO-7 · 02 · las copias diarias de 143 (coin-copia-dato.sh y coin-liq-evento.sh).

a) Solo copian AYER. Persistent=true lanza UNA vez el timer perdido: con 143 apagado tres dias, tres dias no se copian nunca y las
   corridas siguientes acaban con rc 0, que es lo unico que mira el vigia.
b) coin-copia-dato.sh dice «ok» y sale con rc 0 aunque el fichero no se haya escrito (disco lleno al comprimir).

Los guiones de verdad, con `date` a la hora que toca y un prodsql que contesta a sus consultas como la base."""

from __future__ import annotations

import os
import subprocess
from datetime import date, timedelta
from pathlib import Path

import pytest

DE143 = Path(__file__).resolve().parents[1] / "deploy/143"

# Un dia tiene 40 filas de cada cosa; las cuentas salen de la misma respuesta.
PRODSQL = r"""#!/bin/bash
q="$*"
d=$(grep -oE "'[0-9]{4}-[0-9]{2}-[0-9]{2} " <<< "$q" | head -1 | tr -d "' ")
case "$q" in
  *libro_foto*) if [[ $q == "SELECT count"* ]]; then echo 24; else echo "$d|binance|BTC"; fi ;;
  "SELECT count"*) echo "${FILAS:-40}" ;;
  *) if [ -n "${GRANDE:-}" ]; then head -c "$GRANDE" /dev/urandom | base64 -w 99; else for i in $(seq 40); do echo "$d|$i|x"; done; fi ;;
esac
"""


@pytest.fixture
def m(tmp_path):
    (tmp_path / "bin").mkdir()
    (tmp_path / "prodsql").write_text(PRODSQL)
    (tmp_path / "bin/date").write_text(
        '#!/bin/bash\nfor a; do [ "$a" != yesterday ] || exec /usr/bin/date -u -d "$HOY - 1 day" +%F; done\nexec /usr/bin/date "$@"\n')
    for f in ("prodsql", "bin/date"):
        (tmp_path / f).chmod(0o755)
    for nombre in ("coin-copia-dato.sh", "coin-liq-evento.sh"):
        texto = (DE143 / nombre).read_text()
        assert texto.count("/srv/coinanalyze/harness/bin/prodsql") == 1 and texto.count("=/mnt/k01b/") == 1
        (tmp_path / nombre).write_text(texto.replace("/srv/coinanalyze/harness/bin/prodsql", f"{tmp_path}/prodsql").replace("=/mnt/k01b/", f"={tmp_path}/k01b/"))
    return tmp_path


def _timer(m, hoy: date) -> list[int]:
    """Lo que lanzan los dos timers ese dia, con la orden de su unidad: sin argumentos o con `todo`."""
    env = {**os.environ, "PATH": f"{m}/bin:/usr/bin:/bin", "HOY": hoy.isoformat()}
    return [subprocess.run([sh, str(m / guion), *args], env=env, capture_output=True, text=True).returncode
            for sh, guion, args in (("bash", "coin-copia-dato.sh", ["todo"]), ("sh", "coin-liq-evento.sh", []))]


def _dias(m, carpeta: str) -> set[date]:
    return {date.fromisoformat(f.name.removesuffix(".psv.gz")[-10:]) for f in (m / "k01b" / carpeta).glob("*.psv.gz")}


CARPETAS = ("copia-dato/flujo-hora", "copia-dato/flujo-minuto", "copia-dato/velas4h", "copia-dato/libro-minuto", "liq-evento")
LUNES = date(2026, 12, 14)


@pytest.mark.parametrize("apagado", [
    pytest.param((), id="control_encendido_todos_los_dias"),
    pytest.param((2, 3, 4), id="tres_dias_apagado"),
])
def test_no_falta_ningun_dia(m, apagado):
    corridas = [_timer(m, LUNES + timedelta(days=i)) for i in range(8) if i not in apagado]
    assert corridas == [[0, 0]] * len(corridas)  # todas acaban bien: el vigia no tiene nada que decir
    todos = {LUNES + timedelta(days=i - 1) for i in range(8)}
    faltan = {c: sorted(d.isoformat() for d in todos - _dias(m, c)) for c in CARPETAS}
    assert faltan == {c: [] for c in CARPETAS}


@pytest.mark.parametrize("mb", [pytest.param(40, id="control_con_sitio"), pytest.param(5, id="disco_justo")])
def test_un_ok_es_un_fichero(m, mb):
    """Un disco (tmpfs) donde caben las filas sin comprimir y no, ademas, su compresion: el estado de un disco que se llena."""
    dentro = (f'mkdir -p {m}/k01b && mount -t tmpfs -o size={mb}m x {m}/k01b && FILAS=30000 GRANDE=3000000 '
              f'bash {m}/coin-copia-dato.sh flujo-hora 2026-12-14; echo "rc=$?"; ls {m}/k01b/copia-dato/flujo-hora')
    r = subprocess.run(["unshare", "-rm", "bash", "-c", dentro], capture_output=True, text=True, timeout=120,
                       env={**os.environ, "PATH": f"{m}/bin:/usr/bin:/bin", "HOY": "2026-12-15"})
    hay = "flujo-hora-2026-12-14.psv.gz\n" in r.stdout
    dice_ok = "flujo-hora 2026-12-14 ok" in r.stdout and "rc=0" in r.stdout
    assert dice_ok == hay, r.stdout + r.stderr
