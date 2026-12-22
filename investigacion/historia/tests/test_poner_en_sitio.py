"""poner_en_sitio.sh: cambia, deshace, y no empieza si algo no es lo que la lista dice o alguien lo tiene abierto."""

import os
import subprocess
import time
from pathlib import Path

import pytest

from investigacion.historia import lista_cambios

GUION = Path(__file__).resolve().parents[1] / 'poner_en_sitio.sh'


def _escena(tmp_path):
    viejo, nuevo = tmp_path / 'v2', tmp_path / 'v2-reparado'
    for i in range(3):
        for base, txt in ((viejo, 'antes'), (nuevo, 'nuevo')):
            p = base / f'velas_1m/mes=2024-0{i + 1}/datos.parquet'
            p.parent.mkdir(parents=True)
            p.write_text(f'{txt} {i}')
    (nuevo / 'velas_1m/mes=2024-03/datos.parquet').write_text('antes 2')  # identico: no se cambia
    (nuevo / '_control').mkdir()
    (nuevo / '_control/dias_no_validos.tsv').write_text('lista')  # no existe en viejo
    (nuevo / '_descargas').mkdir()
    (nuevo / '_descargas/x').write_text('no va')
    assert lista_cambios.main(['--nuevo', str(nuevo), '--viejo', str(viejo)]) == 0
    return viejo, nuevo


def _foto(d: Path):
    return {str(p.relative_to(d)): p.read_text() for p in sorted(d.rglob('*')) if p.is_file()}


def _corre(tmp_path, *args, camino=None):
    env = {**os.environ, 'NUEVO': str(tmp_path / 'v2-reparado'), 'VIEJO': str(tmp_path / 'v2'), 'ANTES': str(tmp_path / 'v2-antes')}
    if camino:
        env['PATH'] = f'{camino}:{env["PATH"]}'
    return subprocess.run(['bash', str(GUION), *args], env=env, capture_output=True, text=True, timeout=120, cwd='/')


@pytest.fixture(autouse=True)
def proc_propio(tmp_path_factory, monkeypatch):
    """Una vista de /proc con los procesos que se pueden mirar: los de otros usuarios piden sudo (su prueba, aparte)."""
    d = tmp_path_factory.mktemp('proc')
    for p in Path('/proc').glob('[0-9]*'):
        if os.access(p / 'fd', os.R_OK):
            (d / p.name).symlink_to(p)
    monkeypatch.setenv('PROC', str(d))
    return d


def test_poner_en_sitio_y_deshacer(tmp_path):
    viejo, _ = _escena(tmp_path)
    antes = _foto(viejo)
    r = _corre(tmp_path)
    assert r.returncode == 0, r.stderr
    assert _foto(viejo) == {**antes, 'velas_1m/mes=2024-01/datos.parquet': 'nuevo 0', 'velas_1m/mes=2024-02/datos.parquet': 'nuevo 1',
                            '_control/dias_no_validos.tsv': 'lista'}
    assert (tmp_path / 'v2-antes/velas_1m/mes=2024-01/datos.parquet').read_text() == 'antes 0'
    assert _corre(tmp_path).returncode == 3  # dos veces no: taparia lo guardado
    r = _corre(tmp_path, '--deshacer')
    assert r.returncode == 0 and _foto(viejo) == antes and not (tmp_path / 'v2-antes').exists()


def test_poner_en_sitio_no_empieza_si_un_sha_no_es(tmp_path):
    viejo, nuevo = _escena(tmp_path)
    for p in (viejo / 'velas_1m/mes=2024-02/datos.parquet', nuevo / 'velas_1m/mes=2024-02/datos.parquet'):
        bueno = p.read_text()
        p.write_text('otro')
        antes = _foto(viejo)
        r = _corre(tmp_path)
        assert r.returncode == 3 and 'mes=2024-02' in r.stderr and _foto(viejo) == antes
        p.write_text(bueno)


def test_poner_en_sitio_no_empieza_si_no_puede_mirar_un_proceso(tmp_path, proc_propio):
    viejo, _ = _escena(tmp_path)
    antes = _foto(viejo)
    (proc_propio / '999999').mkdir()  # de una persona (uid >= 1000) y sin poder leer lo que tiene abierto
    r = _corre(tmp_path)
    assert r.returncode == 3 and 'proceso 999999' in r.stderr and 'sudo' in r.stderr and _foto(viejo) == antes


def test_poner_en_sitio_no_empieza_con_ficheros_abiertos(tmp_path, proc_propio):
    viejo, _ = _escena(tmp_path)
    antes = _foto(viejo)
    p = subprocess.Popen(['tail', '-f', str(viejo / 'velas_1m/mes=2024-03/datos.parquet')], stdout=subprocess.DEVNULL)
    try:
        (proc_propio / str(p.pid)).symlink_to(f'/proc/{p.pid}')
        time.sleep(0.5)
        r = _corre(tmp_path)
    finally:
        p.kill()
        p.wait()
    assert r.returncode == 3 and f'proceso {p.pid}' in r.stderr and _foto(viejo) == antes


def test_poner_en_sitio_un_fallo_a_mitad_se_deshace(tmp_path):
    viejo, _ = _escena(tmp_path)
    antes = _foto(viejo)
    falso = tmp_path / 'bin'
    falso.mkdir()
    (falso / 'cp').write_text('#!/bin/bash\ncase "$*" in *v2-reparado/velas_1m/mes=2024-02*) exit 1;; esac\nexec /usr/bin/cp "$@"\n')
    os.chmod(falso / 'cp', 0o755)
    r = _corre(tmp_path, camino=falso)
    assert r.returncode == 4 and _foto(viejo) == antes, r.stderr
