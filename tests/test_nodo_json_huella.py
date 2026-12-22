"""Z5-28 (L52) · deploy/nodo/nodo-json.sh recuerda una verificacion atada al nombre, tamano, inodo y fecha del .enc Y de su
.sha256: cualquier cambio de uno de los dos la anula. Disco, lvs y pct de mentira (los de test_vigia_nodo)."""

from __future__ import annotations

import hashlib
import os
import pathlib
import shutil

import pytest

from tests.test_vigia_nodo import ESQUEMA_V1, _corre, _cumple, _dobles, _enc

NOMBRE = "coinalyze-full-20261201T010000Z.tar.gz.enc"


@pytest.fixture
def nodo(tmp_path):
    """El .enc comprobado y recordado; un sha256sum que apunta cada vez que se usa."""
    env = _dobles(tmp_path)
    b = pathlib.Path(env["PATH"].split(":")[0])
    (b / "sha256sum").write_text(f"#!/bin/sh\necho x >> {tmp_path}/calculos\nexec {shutil.which('sha256sum')} \"$@\"\n")
    (b / "sha256sum").chmod(0o755)
    _enc(env["_copias"], NOMBRE, 6)
    assert _corre(env)["archivo"]["sha_ok"] is True
    return env, pathlib.Path(env["_copias"]) / NOMBRE, tmp_path / "calculos"


def _veces(f: pathlib.Path) -> int:
    return len(f.read_text().splitlines())


def _fecha(f: pathlib.Path, ns: int) -> None:
    os.utime(f, ns=(ns, ns))


def test_sin_cambios_no_se_recalcula(nodo):
    env, _, calculos = nodo
    for _ in range(3):
        doc = _corre(env)
        assert doc["archivo"]["sha_ok"] is True and _cumple(doc, ESQUEMA_V1) == []
    assert _veces(calculos) == 1


def test_z5_28_una_sustituta_corrupta_con_el_mismo_nombre_y_la_misma_fecha(nodo):
    env, enc, _ = nodo
    st = enc.stat()
    nueva = enc.with_name("sustituta")
    nueva.write_bytes(b"truncada")
    nueva.replace(enc)
    _fecha(enc, st.st_mtime_ns)
    assert _corre(env)["archivo"]["sha_ok"] is False
    assert _corre(env)["archivo"]["sha_ok"] is False  # y no se queda recordada


def test_cada_dato_por_separado_anula_lo_recordado(nodo):
    """Uno solo cambiado cada vez, en cualquiera de los dos ficheros; el contenido sigue siendo bueno."""
    env, enc, calculos = nodo
    suma = enc.with_name(enc.name + ".sha256")
    hechos = 1
    for f in (enc, suma):
        ns = f.stat().st_mtime_ns
        _fecha(f, ns - 1)  # la fecha, en un nanosegundo
        assert _corre(env)["archivo"]["sha_ok"] is True
        hechos += 1
        assert _veces(calculos) == hechos
        copia = f.with_name("copia")
        copia.write_bytes(f.read_bytes())
        _fecha(copia, ns - 1)
        copia.replace(f)  # solo el inodo
        assert _corre(env)["archivo"]["sha_ok"] is True
        hechos += 1
        assert _veces(calculos) == hechos
        assert _corre(env)["archivo"]["sha_ok"] is True and _veces(calculos) == hechos  # la nueva queda recordada
    ns = suma.stat().st_mtime_ns
    with open(suma, "a", encoding="ascii") as fh:  # solo el tamano
        fh.write("\n")
    _fecha(suma, ns)
    assert _corre(env)["archivo"]["sha_ok"] is True and _veces(calculos) == hechos + 1


def test_un_byte_de_mas_en_el_sitio_con_la_misma_fecha(nodo):
    env, enc, _ = nodo
    ns = enc.stat().st_mtime_ns
    with open(enc, "ab") as fh:
        fh.write(b"x")
    _fecha(enc, ns)
    assert _corre(env)["archivo"]["sha_ok"] is False


def test_si_desaparece_la_suma_no_se_sabe(nodo):
    env, enc, calculos = nodo
    enc.with_name(enc.name + ".sha256").unlink()
    assert _corre(env)["archivo"]["sha_ok"] is None and _veces(calculos) == 1


def test_sin_suma_y_sin_nada_recordado_tampoco_se_sabe(nodo):
    """Las dos lecturas vacias no son «lo mismo que la otra vez»."""
    env, enc, _ = nodo
    enc.with_name(enc.name + ".sha256").unlink()
    (pathlib.Path(env["ESTADO"]) / "sha-ok").unlink()
    assert _corre(env)["archivo"]["sha_ok"] is None


def test_sustituta_reciente_no_se_juzga_hasta_que_reposa(nodo):
    env, enc, _ = nodo
    enc.write_bytes(b"otra cosa")
    assert _corre(env)["archivo"]["sha_ok"] is None
    assert _corre(env | {"RECIENTE_S": "0"})["archivo"]["sha_ok"] is False


def test_otra_copia_mas_nueva_se_comprueba_y_volver_a_la_vieja_tambien(nodo):
    env, enc, calculos = nodo
    _enc(env["_copias"], "coinalyze-full-20261202T010000Z.tar.gz.enc", 2)
    assert _corre(env)["archivo"]["sha_ok"] is True and _veces(calculos) == 2
    (enc.parent / "coinalyze-full-20261202T010000Z.tar.gz.enc").unlink()
    doc = _corre(env)["archivo"]
    assert (doc["ultimo_enc"], doc["sha_ok"], _veces(calculos)) == (NOMBRE, True, 3)


def test_lo_recordado_por_el_guion_anterior_no_vale(nodo):
    """El fichero de estado de antes trae solo el nombre: tras instalar este guion se comprueba una vez."""
    env, enc, calculos = nodo
    estado = pathlib.Path(env["ESTADO"]) / "sha-ok"
    estado.write_text(NOMBRE)
    assert _corre(env)["archivo"]["sha_ok"] is True and _veces(calculos) == 2
    assert estado.read_text().startswith(NOMBRE + " ")
    suma = enc.with_name(enc.name + ".sha256")
    suma.write_text(hashlib.sha256(b"otra").hexdigest() + "\n")
    estado.write_text(NOMBRE)
    assert _corre(env)["archivo"]["sha_ok"] is False
