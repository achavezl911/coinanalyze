"""OPE1-N6 · el volcado del release activo no se poda nunca, y no quedan mas de tres. Las dos podas: scripts/backup.sh --solo-podar y la
de deploy-coinalyze al volcar."""

from __future__ import annotations

import json
import os
import subprocess
import time
from pathlib import Path

import pytest
from test_deploy_poda import DIA, NUEVO, VIEJO, _banco, _nombres, _planta
from test_deploy_wrapper import _despliega

GUION = Path(__file__).resolve().parents[1] / "scripts/backup.sh"
SHA = ["a" * 40, "b" * 40, "c" * 40, "d" * 40]


def pon(d: Path, sha: str, edad_h: float, n: int = 0) -> str:
    f = d / f"predeploy-{sha}-2026121{n}000000.sql.gz"
    f.write_bytes(b"volcado")
    os.utime(f, (time.time() - edad_h * 3600,) * 2)
    return f.name


def poda(tmp: Path, copias: Path, current: str | None = None, estado: str | None = None, **env) -> str:
    if current is not None:
        (tmp / "releases" / current).mkdir(parents=True)
        (tmp / "current").symlink_to(tmp / "releases" / current)
    if estado is not None:
        (tmp / "deployment.json").write_text(estado)
    e = {k: v for k, v in os.environ.items() if k not in ("PREDEPLOY_KEEP", "BACKUP_RETENTION_DAYS")}
    r = subprocess.run(["bash", str(GUION), "--solo-podar"], capture_output=True, text=True, timeout=60,
                       env={**e, "BACKUP_DIR": str(copias), "RELEASE_ACTUAL": str(tmp / "current"), "ESTADO_DEPLOY": str(tmp / "deployment.json"), **env})
    assert r.returncode == 0, r.stderr
    return r.stderr


@pytest.fixture
def copias(tmp_path):
    (tmp_path / "copias").mkdir()
    return tmp_path / "copias"


def estado(sha: str) -> str:
    return json.dumps(dict(commit=sha, branch="main", previous_commit=SHA[3]), indent=2) + "\n"


@pytest.mark.parametrize("dice", ["current", "estado", "los_dos_y_manda_current"])
@pytest.mark.parametrize("puesto", [0, 1, 2, 3])
def test_el_del_activo_se_queda_este_donde_este(tmp_path, copias, dice, puesto):
    """Cuatro volcados, el del activo en cada puesto: los dos mas nuevos y el suyo, nunca mas de tres."""
    orden = SHA[1:]
    orden.insert(puesto, SHA[0])
    nombres = [pon(copias, s, 1000 * (i + 1), i) for i, s in enumerate(orden)]
    otro = {"current": (SHA[0], None), "estado": (None, estado(SHA[0])), "los_dos_y_manda_current": (SHA[0], estado(SHA[2]))}[dice]
    err = poda(tmp_path, copias, *otro)
    assert _nombres(copias) == {*nombres[:2], nombres[puesto]} and err.count("borro") == 4 - len({0, 1, puesto})
    assert ("es el del release activo" in err) == (puesto > 1)


def test_del_activo_solo_el_mas_nuevo(tmp_path, copias):
    """Un release desplegado tres veces no guarda tres: el tope son tres volcados en total."""
    nuevos = [pon(copias, s, i + 1, i) for i, s in enumerate(SHA[1:3])]
    suyos = [pon(copias, SHA[0], 100 + i, i) for i in range(3)]
    poda(tmp_path, copias, SHA[0])
    assert _nombres(copias) == {*nuevos, suyos[0]}


@pytest.mark.parametrize("roto", [None, "", "{", '{"commit": "deadbeef"}'])
def test_sin_saber_cual_es_el_activo_no_se_borra_ninguno_con_nombre_de_release(tmp_path, copias, roto):
    nombres = [pon(copias, s, i + 1, i) for i, s in enumerate(SHA)]
    _planta(copias, "predeploy-a-mano.sql.gz", 30)
    err = poda(tmp_path, copias, None, roto)
    assert _nombres(copias) == set(nombres) and err.count("NO borro") == 2 and "a-mano" in err


def test_con_un_solo_predeploy_de_cupo(tmp_path, copias):
    nombres = [pon(copias, s, i + 1, i) for i, s in enumerate(SHA)]
    poda(tmp_path, copias, SHA[3], PREDEPLOY_KEEP="1")
    assert _nombres(copias) == {nombres[0], nombres[3]}


@pytest.mark.parametrize("con_el_del_activo", [True, False])
def test_el_despliegue_tampoco_lo_borra(tmp_path, con_el_del_activo):
    """El volcado de antes de VIEJO, que corre, y dos intentos que fallaron despues. El despliegue que vuelca otra vez lo conserva."""
    b = _banco(tmp_path, smoke_max=30)
    bk = b["sb"] / "backups"
    bk.mkdir()
    activo = pon(bk, VIEJO if con_el_del_activo else "e" * 40, 480, 0)
    fallidos = [pon(bk, s, 5 - i, i + 1) for i, s in enumerate(("1" * 40, "2" * 40))]
    r = _despliega(b)
    assert r.returncode == 0, r.stderr[-2000:]
    nuevo = [n for n in _nombres(bk) if NUEVO in n]
    assert len(nuevo) == 1 and _nombres(bk) == {*nuevo, fallidos[1], *([activo] if con_el_del_activo else [])}
    assert ("kept pre-deploy backup of the active release" in r.stderr) == con_el_del_activo and DIA == 86400
