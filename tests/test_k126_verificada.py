"""L52-R · K126 (c): la copia que tiene que estar en el destino esta VERIFICADA con la definicion de la subida (su OK, sus bytes
y su .sha256 leido), y las pasadas contestan. El vigia de 143 lee el mismo registro y no repite el aviso."""

from __future__ import annotations

import ftplib
import importlib.util
import os
import subprocess
from datetime import timedelta
from pathlib import Path

import pytest

from tests.test_copia_fuera import AHORA, CLAVE, HOY, ROOT, Banco, _fila, cf, nombre, verificadas
from tests.test_copia_fuera_suma_de_hoy import DANOS, Danado, estropea

HORA = timedelta(hours=1)
SEG = timedelta(seconds=1)
AYER = nombre(AHORA - timedelta(days=1, hours=4))


@pytest.fixture
def banco(tmp_path):
    b = Banco(tmp_path)
    (tmp_path / "prod").write_text(f"#!/bin/sh\necho {HOY}\n")
    (tmp_path / "prod").chmod(0o755)
    b.reg.write_text("")
    return b


@pytest.fixture
def mira(banco, capsys):
    def corre(d, ahora=AHORA):
        capsys.readouterr()
        rc = cf.main(banco.argv("comprueba"), ahora, d.fabrica)
        out = capsys.readouterr().out
        assert CLAVE not in out and out.count("\n") == 1
        return rc, out
    return corre


def _registro(banco, *filas):
    """(hace cuanto, estado, nombre)"""
    banco.reg.write_text("".join(_fila(AHORA - hace, e, n, len(banco.contenido)) + "\n" for hace, e, n in filas))


@pytest.mark.parametrize("dano,por", DANOS.values(), ids=DANOS)
def test_el_sha256_del_destino_mal_es_rojo_y_no_baja_la_copia(banco, mira, dano, por):
    d = Danado(verificadas(2))
    assert banco.sube(d) == 0
    d.ordenes.clear()
    rc, out = mira(d)
    assert rc == 0 and f"(c) BIEN: el destino tiene {HOY} con {len(banco.contenido)} bytes y su .sha256" in out
    assert d.ordenes == ["CONNECT", "AUTH TLS", "USER", "PROT P", "MLSD", f"RETR {HOY}.sha256", "QUIT"]  # una sola conexion
    estropea(d, HOY + ".sha256", dano)
    rc, out = mira(d)
    assert rc == 1 and out.startswith(f"(c) ROJO: el destino tiene {HOY} sin verificar: {por}"), out
    assert not [o for o in d.ordenes if o in (f"RETR {HOY}", f"STOR {HOY}.sha256")]


def test_la_de_hoy_en_fallo_es_rojo_aunque_la_de_ayer_este_verificada(banco, mira):
    d = Danado(dano=DANOS["vacio"][0])
    banco.copia(AYER, b"ayer")
    (banco.origen / HOY).rename(banco.raiz / "guardada")
    d.dano = None
    assert banco.sube(d, AHORA - timedelta(days=1)) == 0
    (banco.raiz / "guardada").rename(banco.origen / HOY)
    d.dano = DANOS["vacio"][0]
    assert banco.sube(d) == 1
    rc, out = mira(d)
    assert rc == 1 and out.startswith(f"(c) ROJO: {HOY} no tiene una OK en el registro; su pasada de 2026-12-08T13:45:00Z, FALLO"), out
    d.caido = True  # y con el destino caido: lo dice el registro
    rc, out = mira(d)
    assert rc == 1 and "FALLO" in out
    d.caido, d.dano = False, None
    assert banco.sube(d, AHORA + 12 * HORA) == 0 and mira(d, AHORA + 13 * HORA)[0] == 0


def test_un_fallo_de_hoy_por_otra_causa_no_quita_lo_verificado(banco, mira):
    d = Danado()
    assert banco.sube(d) == 0
    (banco.origen / f"{HOY}.sha256").unlink()
    assert banco.sube(d, AHORA + 12 * HORA) == 1
    assert mira(d, AHORA + 13 * HORA)[0] == 0


@pytest.mark.parametrize("error", [ConnectionResetError(), ftplib.error_temp("421 adios")])
def test_si_se_corta_al_leer_el_sha256_es_sin_juzgar(banco, mira, error):
    d = Danado()
    assert banco.sube(d) == 0
    d.corta = (".sha256", error)
    rc, out = mira(d)
    assert rc == 2 and out.startswith(f"(c) SIN JUZGAR: destino: RETR {HOY}.sha256 fallo ({type(error).__name__})")


# ---- pasadas sin respuesta ----
@pytest.mark.parametrize("caido", [True, False])
@pytest.mark.parametrize("hace,rojo", [(47 * HORA, False), (48 * HORA, False), (48 * HORA + SEG, True), (49 * HORA, True)])
def test_47_48_y_49_horas_sin_respuesta(banco, mira, hace, rojo, caido):
    """La cuenta empieza en la primera pasada sin respuesta, no en la ultima OK (que es de 12 h antes)."""
    d = Danado()
    assert banco.sube(d) == 0
    ok = banco.reg.read_text().replace("2026-12-08T13:45:00Z", f"{AHORA - hace - 12 * HORA:%Y-%m-%dT%H:%M:%SZ}")
    n = -(-hace // (12 * HORA))
    _registro(banco, *[(hace - i * 12 * HORA, "SIN JUZGAR", HOY) for i in range(n)])
    banco.reg.write_text(banco.reg.read_text() + ok)  # desordenado: manda la fecha
    d.caido = caido
    rc, out = mira(d)
    if rojo:
        assert rc == 1 and out.startswith(f"(c) ROJO: {n} pasada(s) seguidas SIN JUZGAR desde {AHORA - hace:%Y-%m-%dT%H:%M:%SZ}"), out
    else:
        assert rc == (2 if caido else 0) and "ROJO" not in out, out


def test_trece_pasadas_seguidas_y_una_respuesta_en_medio(banco, mira):
    d = Danado()
    d.caido = True
    mudas = [(i * 12 * HORA, "SIN JUZGAR", HOY) for i in range(13)]
    _registro(banco, (13 * 12 * HORA, "OK", HOY), *mudas)
    rc, out = mira(d)
    assert rc == 1 and "13 pasada(s) seguidas SIN JUZGAR" in out
    for estado in ("OK", "NADA"):  # contesto hace 36 h: las tres de despues no llegan a 48
        _registro(banco, (13 * 12 * HORA, "OK", HOY), *mudas[:3], (36 * HORA, estado, HOY), *mudas[4:])
        assert "seguidas SIN JUZGAR" not in mira(d)[1]


def test_una_sola_pasada_sin_respuesta_y_ninguna_mas_tambien_cuenta(banco, mira):
    _registro(banco, (60 * HORA, "OK", HOY), (49 * HORA, "SIN JUZGAR", "-"))
    d = Danado()
    d.caido = True
    assert mira(d)[0] == 1


@pytest.mark.parametrize("hace,rc", [(48 * HORA, 2), (48 * HORA + SEG, 1)])
def test_sin_destino_conf_el_mismo_tope(banco, mira, hace, rc):
    (banco.conf / "destino.conf").unlink()
    _registro(banco, (hace, "SIN JUZGAR", "-"), (HORA, "SIN JUZGAR", "-"))
    r, out = mira(Danado())
    assert r == rc and "destino.conf" in out and ("(c) ROJO: 2 pasada(s)" in out) == (rc == 1)


@pytest.mark.parametrize("hace,rojo", [(48 * HORA, False), (48 * HORA + SEG, True)])
def test_una_copia_del_archivo_que_ninguna_pasada_ha_mirado(banco, mira, hace, rojo):
    vieja, nueva = nombre(AHORA - 90 * HORA), nombre(AHORA - hace)
    for f in list(banco.origen.iterdir()):
        f.unlink()
    banco.copia(vieja, b"v")
    d = Danado()
    assert banco.sube(d, AHORA - 80 * HORA) == 0
    banco.copia(nueva, b"n")
    (banco.raiz / "prod").write_text(f"#!/bin/sh\necho {nueva}\n")
    rc, out = mira(d)
    assert (rc == 1 and f"(c) ROJO: ninguna pasada ha mirado {nueva}" in out) if rojo else rc == 0, out


def test_una_copia_vieja_ya_mirada_no_es_rojo_por_su_edad(banco, mira):
    d = Danado()
    assert banco.sube(d) == 0
    rc, out = mira(d, AHORA + 80 * HORA)
    assert rc == 0 and "ninguna pasada" not in out, out


@pytest.mark.parametrize("filas", [[], [(HORA, "NADA", HOY)], [(HORA, "FALLO", "-")]], ids=["vacio", "nada-sin-ok", "sin-nombre"])
def test_registro_ausente_o_a_medias_no_revienta(banco, mira, filas):
    _registro(banco, *filas)
    rc, out = mira(Danado(verificadas(1)))
    assert rc == 1 and "(b) ROJO" in out


# ---- el mismo hecho, un solo aviso ----
def test_el_vigia_de_143_lee_lo_mismo_y_solo_avisa_a_los_cuatro_dias(banco, mira):
    s = importlib.util.spec_from_file_location("vigia143", ROOT / "tools/vigia143.py")
    v = importlib.util.module_from_spec(s)
    s.loader.exec_module(v)
    d = Danado()
    d.caido = True
    for dias, vigia in ((3, False), (5, True)):  # sin respuesta desde entonces
        _registro(banco, (timedelta(days=dias), "OK", HOY), *[(timedelta(days=dias) - i * 12 * HORA, "SIN JUZGAR", HOY) for i in range(1, 2 * dias)])
        rc, out = mira(d)
        problemas, _ = v.fuera_nodo(AHORA, banco.reg.read_text().splitlines(), cf)
        assert rc == 1 and "seguidas SIN JUZGAR" in out and ("(b) ROJO" in out) == vigia == (list(problemas) == ["fuera_nodo"])


def test_el_control_de_k126_corre_por_su_ruta(tmp_path):
    env = {k: v for k, v in os.environ.items() if not k.startswith("COPIA_FUERA_")}
    r = subprocess.run(["bash", str(ROOT / "harness/checks/K126-control.bash")], capture_output=True, text=True, timeout=180,
                       env={**env, "REPO": str(ROOT), "TMPDIR": str(tmp_path)})
    assert r.returncode == 0 and "K126-control: 8 de 8" in r.stdout, r.stdout + r.stderr
    assert list(Path(tmp_path).iterdir()) == []
