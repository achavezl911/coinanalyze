import shutil
from pathlib import Path

import pytest

from tests import copia_banco as cb


def test_full_backup_is_encrypted_complete_and_excludes_its_key(tmp_path: Path) -> None:
    b = cb.Banco(tmp_path)
    cb.puebla(b.raiz)
    cb.pon_state_db(b.raiz).close()
    assert b.corre().returncode == 0
    [enc] = b.respaldos()
    assert enc.read_bytes()[:8] == b"Salted__"
    b.abre(enc, tmp_path / "abierto")
    dentro = [p for p in (tmp_path / "abierto").rglob("*") if p.is_file()]
    for arbol in ("opt/coinalyze", "opt/coinalyze-ai-bridge", "etc/coinalyze", "etc/coinalyze-ai-bridge", "var/lib/coinalyze-ai-bridge"):
        assert any(p.is_relative_to(tmp_path / "abierto/rootfs" / arbol) for p in dentro), arbol
    assert not [p for p in dentro if p.name == "backup.key" or b"LA-LLAVE-DEL-RESPALDO" in p.read_bytes()]
    assert "la llave, que se guarda aparte: a proposito, NO va dentro" in (tmp_path / "abierto/RESTORE.txt").read_text()


def test_backup_excludes_python_build_artifacts(tmp_path: Path) -> None:
    b = cb.Banco(tmp_path)
    cb.puebla(b.raiz)
    assert b.corre().returncode == 0
    nombres = b.abre(b.respaldos()[0], tmp_path / "abierto")
    assert not [n for n in nombres if {"build", ".venv", "__pycache__", ".pytest_cache", ".ruff_cache"} & set(n.split("/")) or n.endswith(".pyc")]


# ---------------------------------------------------------------------------------------------
# D-05 · EL RESPALDO SE VERIFICA ANTES DE PUBLICARSE CON NOMBRE BUENO. Hasta respaldo-r1 el
# guion hacia `mv "$FINAL_PATH.tmp" "$FINAL_PATH"` y DESPUES descifraba y pasaba `gzip -t`: si
# la verificacion fallaba, quedaba un `coinalyze-full-*.tar.gz.enc` sin `.sha256` que la poda
# contaba y la restauracion (K01b) cogia por ser el mas nuevo.
#
# CONDUCTA, no subcadenas: desde la NV-2 se corre el guion ENTERO (tests/copia_banco.py), y no solo el bloque del
# cifrado, con openssl de verdad y una llave temporal del test. Contra el backup.sh de antes de D-05 caen los que
# corrompen; el primero es el control.
# ---------------------------------------------------------------------------------------------

ANTES = "20261121T030000Z"


@pytest.fixture
def banco(tmp_path: Path) -> cb.Banco:
    return cb.Banco(tmp_path)


def _recorta(b: cb.Banco) -> None:
    """El cifrado sale, pero recortado: deja de ser multiplo del bloque y NO descifra."""
    real = shutil.which("openssl")
    b.shim("openssl", f'''#!/bin/bash
"{real}" "$@" || exit $?
if [[ " $* " == *" -salt "* ]]; then truncate -s -5 "{b.dir}"/*.enc.tmp; fi
''')


def test_d05_cifrado_bueno_publica_enc_y_sha256(banco: cb.Banco) -> None:
    r = banco.corre()
    assert r.returncode == 0, r.stderr
    [enc] = banco.respaldos()
    assert banco.quedan() == [enc.name, f"{enc.name}.sha256"] and banco.suma_cuadra(enc)


def test_d05_carga_que_no_es_gzip_no_deja_nada_con_nombre_de_respaldo(banco: cb.Banco) -> None:
    real = shutil.which("gzip")
    banco.shim("gzip", f"#!/bin/bash\n[[ $1 == -1 ]] && exec cat\nexec '{real}' \"$@\"\n")
    r = banco.corre()
    assert r.returncode != 0
    assert banco.quedan() == []


def test_d05_cifrado_que_no_descifra_no_deja_nada_con_nombre_de_respaldo(banco: cb.Banco) -> None:
    _recorta(banco)
    r = banco.corre()
    assert r.returncode != 0
    assert banco.quedan() == []


def test_d05_respaldo_corrupto_no_pisa_al_bueno_anterior(banco: cb.Banco) -> None:
    ayer = banco.viejo(ANTES, Path(__file__))
    _recorta(banco)
    r = banco.corre()
    assert r.returncode != 0
    # El mas nuevo con nombre de respaldo -el que cogeria K01b- sigue siendo el bueno de ayer.
    assert banco.quedan() == [ayer.name, f"{ayer.name}.sha256"]
    assert banco.suma_cuadra(ayer)
