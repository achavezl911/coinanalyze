"""L23 (Z5-09): la poda del despliegue no borra nunca el volcado de vuelta atras.

deploy/140/deploy-coinalyze corrido ENTERO sobre el banco de test_deploy_wrapper.py, con un pg_dump doble y ficheros
plantados: se quedan los dos predeploy mas nuevos, tengan la edad que tengan. Antes, una segunda poda por edad (14 dias)
borraba el anterior segundos despues de que la poda por cuenta lo conservara.
"""

from __future__ import annotations

import os
import subprocess
import time
from pathlib import Path

import pytest
from test_deploy_wrapper import A_MEDIAS, NUEVO, ROOT, VIEJO, _banco, _current, _despliega, _x

DIA = 86400


def _planta(carpeta: Path, nombre: str, dias: float, *, sha: bool = True) -> Path:
    """Un volcado de hace `dias` dias, con su .sha256 de la misma fecha."""
    carpeta.mkdir(exist_ok=True)
    f = carpeta / nombre
    cuando = time.time() - dias * DIA
    for g in [f, *([Path(f"{f}.sha256")] if sha else [])]:
        g.write_text("entero", encoding="utf-8")
        os.utime(g, (cuando, cuando))
    return f


def _nombres(carpeta: Path) -> set[str]:
    return {p.name for p in carpeta.iterdir()}


def _con_sha(f: Path) -> set[str]:
    return {f.name, f"{f.name}.sha256"}


def _despliega_y_nuevo(b: dict) -> str:
    """Despliega con esquema y devuelve el nombre del volcado nuevo, que tiene que estar y ser uno."""
    r = _despliega(b)
    assert r.returncode == 0, r.stderr[-2000:]
    nuevos = [n for n in _nombres(b["sb"] / "backups") if n.startswith(f"predeploy-{NUEVO}-")]
    assert len(nuevos) == 1, nuevos
    return nuevos[0]


@pytest.mark.parametrize("dias", [13, 15, 20, 400])
def test_el_volcado_anterior_sobrevive_tenga_la_edad_que_tenga(tmp_path, dias):
    b = _banco(tmp_path, smoke_max=30)
    bk = b["sb"] / "backups"
    anterior = _planta(bk, "predeploy-bbbb-1.sql.gz", dias)
    _planta(bk, "predeploy-cccc-1.sql.gz", dias + 1)  # el tercero mas nuevo: se va con su .sha256
    nuevo = _despliega_y_nuevo(b)
    assert _nombres(bk) == {nuevo} | _con_sha(anterior)


def test_el_tercero_se_va_aunque_sea_de_hoy(tmp_path):
    """La cuenta manda en los dos sentidos: ser reciente tampoco salva (el disco de 140 se llena por numero)."""
    b = _banco(tmp_path, smoke_max=30)
    bk = b["sb"] / "backups"
    anterior = _planta(bk, "predeploy-bbbb-1.sql.gz", 0.1)
    _planta(bk, "predeploy-cccc-1.sql.gz", 0.2)
    nuevo = _despliega_y_nuevo(b)
    assert _nombres(bk) == {nuevo} | _con_sha(anterior)


def test_el_primer_volcado_de_todos_se_queda_solo(tmp_path):
    b = _banco(tmp_path, smoke_max=30)
    assert not (b["sb"] / "backups").exists()
    nuevo = _despliega_y_nuevo(b)
    assert _nombres(b["sb"] / "backups") == {nuevo}


def test_dos_anteriores_con_el_mismo_mtime_dejan_uno_entero(tmp_path):
    b = _banco(tmp_path, smoke_max=30)
    bk = b["sb"] / "backups"
    iguales = [_planta(bk, f"predeploy-{x}-1.sql.gz", 20) for x in ("bbbb", "cccc")]
    cuando = time.time() - 20 * DIA
    for f in iguales:
        os.utime(f, (cuando, cuando))
    assert iguales[0].stat().st_mtime_ns == iguales[1].stat().st_mtime_ns
    nuevo = _despliega_y_nuevo(b)
    # Con la misma fecha desempata el nombre, de mayor a menor: siempre el mismo, y con su .sha256.
    assert _nombres(bk) == {nuevo} | _con_sha(iguales[1])


def test_un_nombre_con_espacio_se_conserva_y_se_poda_igual(tmp_path):
    b = _banco(tmp_path, smoke_max=30)
    bk = b["sb"] / "backups"
    anterior = _planta(bk, "predeploy-a mano 1.sql.gz", 20)
    _planta(bk, "predeploy-a mano 2.sql.gz", 30)
    nuevo = _despliega_y_nuevo(b)
    assert _nombres(bk) == {nuevo} | _con_sha(anterior)


def test_ni_subdirectorios_ni_ficheros_ajenos_se_tocan(tmp_path):
    b = _banco(tmp_path, smoke_max=30)
    bk = b["sb"] / "backups"
    anterior = _planta(bk, "predeploy-bbbb-1.sql.gz", 20)
    _planta(bk, "predeploy-cccc-1.sql.gz", 30)
    hondo = _planta(bk / "apartado", "predeploy-dddd-1.sql.gz", 400)
    ajenos = [
        _planta(bk, nombre, 400, sha=False)
        for nombre in ("mi-predeploy-bbbb.sql.gz", "predeploy-notas.txt", "predeploy-bbbb.sql", "predeploy-bbbb.sql.gz.bak",
                       "coinalyze-full-20250101T000000Z.tar.gz.enc")
    ]
    enlace = bk / "predeploy-enlace.sql.gz"
    enlace.symlink_to(hondo)
    os.utime(enlace, (time.time() - 400 * DIA,) * 2, follow_symlinks=False)
    nuevo = _despliega_y_nuevo(b)
    assert _nombres(bk) == {nuevo, "apartado", enlace.name} | _con_sha(anterior) | {f.name for f in ajenos}
    assert _nombres(bk / "apartado") == _con_sha(hondo)


@pytest.mark.parametrize("doble", sorted(A_MEDIAS))
def test_un_volcado_a_medias_no_poda_ni_los_viejos(tmp_path, doble):
    b = _banco(tmp_path)
    _x(b["sb"] / "bin" / "pg_dump", A_MEDIAS[doble])
    bk = b["sb"] / "backups"
    for i, dias in enumerate((20, 30, 400)):
        _planta(bk, f"predeploy-{i}.sql.gz", dias)
    antes = _nombres(bk)
    r = _despliega(b)
    assert r.returncode == 5, r.stderr[-2000:]
    assert _nombres(bk) == antes and len(antes) == 6
    assert "pruned pre-deploy backup:" not in r.stderr and _current(b) == VIEJO


def test_el_respaldo_diario_despues_del_despliegue_deja_los_mismos_dos(tmp_path):
    """scripts/backup.sh poda el mismo patron con PREDEPLOY_KEEP: con su valor del repo, no quita el de vuelta atras."""
    b = _banco(tmp_path, smoke_max=30)
    bk = b["sb"] / "backups"
    anterior = _planta(bk, "predeploy-bbbb-1.sql.gz", 400)
    _planta(bk, "predeploy-cccc-1.sql.gz", 401)
    nuevo = _despliega_y_nuevo(b)
    env = {k: v for k, v in os.environ.items() if k not in ("PREDEPLOY_KEEP", "BACKUP_RETENTION_DAYS")}
    r = subprocess.run(["bash", str(ROOT / "scripts" / "backup.sh"), "--solo-podar"], env={**env, "BACKUP_DIR": str(bk)},
                       text=True, capture_output=True, timeout=60, check=False)
    assert r.returncode == 0, r.stderr
    assert _nombres(bk) == {nuevo} | _con_sha(anterior)
