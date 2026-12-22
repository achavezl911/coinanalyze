"""L25 punto 3 (Z5-26): un enlace roto en checks/ se nombra y no se lleva a los checks de detras."""
from __future__ import annotations

import os
import subprocess
from pathlib import Path

import pytest

VERIFY = Path(__file__).resolve().parents[1] / "harness/bin/verify"


def monta(base: Path, **checks) -> Path:
    """nombre=rc hace un check; nombre="destino" hace un enlace."""
    (base / "checks").mkdir(parents=True)
    (base / "estado").mkdir()
    for nombre, que in checks.items():
        ruta = base / "checks" / (nombre + ".sh")
        if isinstance(que, int):
            ruta.write_text(f"#!/bin/sh\necho {nombre} dice {que}\nexit {que}\n")
            ruta.chmod(0o700)
        else:
            ruta.symlink_to(que)
    return base


def corre(base: Path) -> tuple[int, dict[str, str], str]:
    r = subprocess.run(["sh", str(VERIFY)], env={**os.environ, "LC_ALL": "C", "VERIFY_HARNESS": str(base)},
                       capture_output=True, text=True, timeout=60)
    filas = {ln.split()[0]: ln for ln in r.stdout.splitlines() if ln.startswith("K")}
    cuenta = next(ln for ln in r.stdout.splitlines() if " VERDE " in ln and "medido como" in ln)
    return r.returncode, filas, " ".join(cuenta.split()[:6])


def test_original_z5_26_se_ejecutan_los_controles_posteriores_a_un_enlace_roto(tmp_path):
    rc, filas, cuenta = corre(monta(tmp_path / "h", K01=0, K02="ausente", K03=1))
    assert list(filas) == ["K01", "K02", "K03"]
    assert rc != 0 and cuenta == "1 VERDE 1 ROJO 1 NOMED"


def test_dos_enlaces_rotos_y_un_check_que_falla(tmp_path):
    rc, filas, cuenta = corre(monta(tmp_path / "h", K01="ausente", K02=0, K03="/no/existe", K04=1, K05=0))
    assert list(filas) == ["K01", "K02", "K03", "K04", "K05"] and rc != 0
    assert "NOMED enlace roto (apunta a ausente)" in filas["K01"] and "apunta a /no/existe" in filas["K03"]
    assert "ROJO" in filas["K04"] and "VERDE" in filas["K02"] and "VERDE" in filas["K05"]
    assert cuenta == "2 VERDE 1 ROJO 2 NOMED"


@pytest.mark.parametrize("roto", [None, "K00", "K99"])
def test_borde_cero_o_un_enlace_roto_con_todo_verde(tmp_path, roto):
    """Un solo enlace roto, delante o detras de todo, basta para que no sea verde; sin ninguno, rc 0."""
    rc, _, cuenta = corre(monta(tmp_path / "h", K01=0, K02=0, **({roto: "ausente"} if roto else {})))
    assert (rc, cuenta) == ((1, "2 VERDE 0 ROJO 1 NOMED") if roto else (0, "2 VERDE 0 ROJO 0 NOMED"))


def test_solo_enlaces_rotos_en_bucle_y_enlaces_sanos(tmp_path):
    h = monta(tmp_path / "h", K01="K02.sh", K02="K01.sh")
    rc, filas, cuenta = corre(h)
    assert rc == 1 and len(filas) == 2 and cuenta == "0 VERDE 0 ROJO 2 NOMED"
    sano = tmp_path / "fuera.sh"
    sano.write_text("#!/bin/sh\nexit 0\n")
    sano.chmod(0o700)
    assert corre(monta(tmp_path / "h2", K01=str(sano)))[::2] == (0, "1 VERDE 0 ROJO 0 NOMED")


def test_enlaces_rotos_con_otro_nombre_tambien_se_nombran(tmp_path):
    """Los dos brazos de los nombres que el glob no ve tenian el mismo `-e`/`-f`: un enlace roto desaparecia."""
    h = monta(tmp_path / "h", K01=0)
    (h / "checks/K02.sh.bak").symlink_to("ausente")
    (h / "checks/K03-algo").symlink_to("ausente")
    rc, filas, cuenta = corre(h)
    assert rc == 1 and list(filas) == ["K01", "K02.sh.bak", "K03-algo"] and cuenta == "1 VERDE 0 ROJO 2 NOMED"


def test_sin_ningun_check_sigue_diciendolo(tmp_path):
    h = monta(tmp_path / "h")
    r = subprocess.run(["sh", str(VERIFY)], env={**os.environ, "VERIFY_HARNESS": str(h)}, capture_output=True, text=True)
    assert r.returncode == 1 and "no hay ningun .sh" in r.stdout and "enlace roto" not in r.stdout
