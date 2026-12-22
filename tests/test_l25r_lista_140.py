"""L25-R punto 4: una lista de 140 a medias no es una lista. _lista_140 (tools/copia_fuera.py) da None y K126 (a) sale
SIN JUZGAR. K126 se corre POR SU RUTA, con un prod de mentira que acaba con el rc que diga cada prueba.
"""
from __future__ import annotations

import importlib.util
import itertools
import os
import subprocess
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

RAIZ = Path(__file__).resolve().parents[1]
CHECK = RAIZ / "harness/checks/K126-la-copia-fuera-del-nodo.sh"
_spec = importlib.util.spec_from_file_location("copia_fuera_l25r", RAIZ / "tools/copia_fuera.py")
cf = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(cf)
T0 = datetime(2026, 12, 8, 9, 17, tzinfo=UTC)


def nombre(t: datetime) -> str:
    return f"coinalyze-full-{t:%Y%m%dT%H%M%SZ}.tar.gz.enc"


VIEJA, MEDIA, NUEVA = (nombre(T0 + timedelta(days=d)) for d in (0, 1, 4))


@pytest.fixture
def prod(tmp_path):
    def pon(lineas, rc: int = 0, cola: str = "") -> str:
        f = tmp_path / "prod"
        (tmp_path / "sale").write_text("".join(x + "\n" for x in lineas) + cola)
        f.write_text(f'#!/bin/sh\ncat "{tmp_path}/sale"\nexit {rc}\n')
        f.chmod(0o755)
        return str(f)
    return pon


@pytest.mark.parametrize("rc", [1, 6, 143, 255])
@pytest.mark.parametrize("lineas", [[VIEJA], [VIEJA, MEDIA, NUEVA], []])
def test_cortada_es_none(prod, rc, lineas):
    assert cf._lista_140(prod(lineas, rc)) is None


@pytest.mark.parametrize("lineas", [[], [""], ["ls: cannot access '/var/backups/coinalyze': No such file or directory"],
                                    [VIEJA + ".sha256"], [VIEJA + ".parcial"], [VIEJA[:-1]]])
def test_entera_pero_sin_ninguna_copia_es_none(prod, lineas):
    assert cf._lista_140(prod(lineas)) is None


def test_recortada_por_el_tope_de_prod_es_none(prod):
    """_corta deja los primeros 8000 bytes y rc 0: `ls` va por nombre, o sea que lo que falta es lo mas nuevo."""
    corte = "\n[CORTADO: 8000 bytes de 8001. Acota la consulta; no pongas TODO=1 por inercia]\n"
    assert cf._lista_140(prod([VIEJA], cola=MEDIA[:20] + corte)) is None


def test_no_se_pudo_ni_correr_es_none(tmp_path):
    assert cf._lista_140(str(tmp_path / "no-esta")) is None


def test_entera_da_lo_mismo_que_la_base(prod):
    """Diferencial: con rc 0 y al menos una copia, la lista de siempre, en cualquier orden y con repetidas y ajenas."""
    piezas = [VIEJA, MEDIA, NUEVA, NUEVA, MEDIA + ".sha256", "total 8", "  otra cosa  ", ""]
    casos = 0
    for k in (1, 2, 3):
        for ls in itertools.permutations(piezas, k):
            if not any(cf.es_copia(x) for x in ls):
                continue
            casos += 1
            if casos % 7 == 0:  # un proceso por caso: con uno de cada siete sobra
                assert cf._lista_140(prod(ls)) == [x.strip() for x in ls]
    assert casos > 200


# ---- K126 (a), por su ruta ----
def k126(tmp_path, orden: str, locales: list[str]) -> tuple[int, str]:
    conf, origen, reg = tmp_path / "conf", tmp_path / "copias", tmp_path / "reg.tsv"
    conf.mkdir(exist_ok=True)
    origen.mkdir(exist_ok=True)
    # el destino es un puerto cerrado: (c) sale SIN JUZGAR y (a) se juzga igual
    (conf / "destino.conf").write_text("HOST=127.0.0.1\nPUERTO=1\nHUELLA_SHA256=" + "ab" * 32 + "\n")
    (conf / "ftp.cred").write_text("usuario\n" + "de-mentira\n")
    for f in conf.iterdir():
        f.chmod(0o600)
    conf.chmod(0o700)
    for n in locales:
        (origen / n).write_bytes(b"c")
    ayer = datetime.now(UTC) - timedelta(days=1)
    reg.write_text("\t".join([f"{ayer:%Y-%m-%dT%H:%M:%SZ}", "OK", VIEJA, "a" * 64, "1", "1.0", "1.0", "borrados=0", "m"]) + "\n")
    env = {k: v for k, v in os.environ.items() if not k.startswith("COPIA_FUERA_")}
    env.update(COPIA_FUERA_CONF=str(conf), COPIA_FUERA_ORIGEN=str(origen), COPIA_FUERA_REG=str(reg), COPIA_FUERA_PROD=orden)
    r = subprocess.run([str(CHECK)], env=env, capture_output=True, text=True, timeout=120)
    return r.returncode, r.stdout + r.stderr


def test_k126_media_lista_no_convierte_un_rojo_en_bien(prod, tmp_path):
    """140 tiene una copia 4 dias por delante del archivo; la conexion se corta tras la primera linea."""
    rc, out = k126(tmp_path, prod([VIEJA, NUEVA]), [VIEJA])
    assert rc == 1 and out.startswith("(a) ROJO"), out
    rc, out = k126(tmp_path, prod([VIEJA], rc=255), [VIEJA])
    assert rc == 2 and "(a) SIN JUZGAR" in out and "(a) BIEN" not in out, out


def test_k126_lista_vacia_sin_juzgar_y_entera_bien(prod, tmp_path):
    rc, out = k126(tmp_path, prod([]), [VIEJA])
    assert rc == 2 and "(a) SIN JUZGAR" in out, out
    rc, out = k126(tmp_path, prod([VIEJA]), [VIEJA])
    assert rc == 2 and "(a) BIEN" in out and "(c) SIN JUZGAR" in out, out


@pytest.mark.parametrize("segundos,veredicto", [(0, "BIEN"), (1, "ROJO")])
def test_k126_borde_de_30_h_con_la_lista_entera(prod, tmp_path, segundos, veredicto):
    n = nombre(T0 + timedelta(hours=30, seconds=segundos))
    assert f"(a) {veredicto}" in k126(tmp_path, prod([n, VIEJA]), [VIEJA])[1]
    assert "(a) SIN JUZGAR" in k126(tmp_path, prod([n, VIEJA], rc=6), [VIEJA])[1]
