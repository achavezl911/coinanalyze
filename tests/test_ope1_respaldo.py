"""OPE1-N4 · el respaldo lleva que unidades arrancan solas y el interruptor de la cinta, y los pasos para devolverlos.

El guion entero sobre una maquina de mentira (tests/copia_banco.py), abierto con openssl y tar; los pasos 5 y 6 se corren como estan escritos."""

from __future__ import annotations

import os
import re
import subprocess
from pathlib import Path

import pytest

from tests import copia_banco as cb

OPERACIONES = cb.RAIZ / "docs/OPERATIONS.md"
SISTEMA = "etc/systemd/system"


@pytest.fixture
def banco(tmp_path: Path) -> cb.Banco:
    b = cb.Banco(tmp_path)
    cb.puebla(b.raiz)
    return b


def habilita(b: cb.Banco, *unidades: str, tipo: str = "multi-user.target.wants") -> None:
    (b.raiz / SISTEMA / tipo).mkdir(parents=True, exist_ok=True)
    for u in unidades:
        (b.raiz / SISTEMA / tipo / u).symlink_to(f"/{SISTEMA}/{u}")


def abre(b: cb.Banco) -> tuple[Path, str]:
    r = b.corre()
    assert r.returncode == 0, r.stderr
    b.abre(b.respaldos()[-1], b.d / "abierto")  # comprueba el manifiesto entero
    return b.d / "abierto", r.stderr


def pasos(texto: str) -> str:
    m = re.search(r"^# 5\. .*?^install -o [^\n]*$", texto, re.M | re.S)
    assert m, "faltan los pasos 5 y 6"
    return m.group(0)


def test_las_habilitadas_van_por_su_nombre(banco):
    habilita(banco, "coinalyze-api.service", "coinalyze-raro\\x2duno.service", "nginx.service")
    habilita(banco, "coinalyze-daily.timer", "coin-otra.timer", tipo="timers.target.wants")
    habilita(banco, "coinalyze-api.service", tipo="coinalyze-ws.service.requires")  # dos veces la misma: una linea
    (banco.raiz / SISTEMA / "multi-user.target.wants/coinalyze-fichero.service").write_text("no es un enlace")
    d, err = abre(banco)
    assert (d / "metadata/habilitadas.txt").read_text().splitlines() == [
        "coin-otra.timer", "coinalyze-api.service", "coinalyze-daily.timer", "coinalyze-raro\\x2duno.service"]
    assert "4 unidades coin* habilitadas" in err


def test_ninguna_habilitada_y_la_cinta_apagada_se_dicen(banco):
    d, err = abre(banco)
    assert (d / "metadata/habilitadas.txt").read_bytes() == b""
    assert "respaldo: 0 unidades coin* habilitadas" in err and "la reposicion diaria de la cinta esta apagada" in err
    assert not (d / "rootfs/var/lib/coinalyze-cinta").exists()


def test_del_bot_van_los_nombres_y_nada_mas(banco):
    """Que coinalyze-bot arrancaba solo no es una clave. /etc/coinalyze-bot y /var/lib/coinalyze-bot siguen fuera."""
    habilita(banco, "coinalyze-bot.service")
    d, _ = abre(banco)
    dentro = b"".join(p.read_bytes() for p in d.rglob("*") if p.is_file() and not p.is_symlink())
    assert (d / "metadata/habilitadas.txt").read_text() == "coinalyze-bot.service\n"
    assert b"CLAVE-DEL-BOT" not in dentro and b"DATO-DEL-BOT" not in dentro


@pytest.mark.parametrize("cinta", ["encendida", "ilegible", "apagada"])
def test_los_pasos_5_y_6_como_estan_escritos(banco, tmp_path, cinta):
    """Con un systemctl y un install que apuntan. Los nombres raros llegan enteros, y una lista vacia no llama a systemctl enable. De una
    en una: systemctl no habilita ninguna de la orden si le falta el fichero de una sola."""
    unidades = ["coinalyze-api.service", "coinalyze-raro\\x2duno.service"] if cinta != "apagada" else []
    habilita(banco, *unidades)
    f = banco.raiz / "var/lib/coinalyze-cinta/encendida.json"
    if cinta != "apagada":
        f.parent.mkdir()
        f.write_text('{"desde": "2026-12-20T00:00:00+00:00"}\n')
        (f.parent / "detalle.log").write_text("no va")
    if cinta == "ilegible":
        f.unlink()
        f.symlink_to(f)  # un bucle: no se deja leer, y no tumba el respaldo
    d, err = abre(banco)
    if cinta == "ilegible":
        assert "metadata/habilitadas.txt" in err
        return
    assert not list(d.rglob("detalle.log"))
    d.rename(tmp_path / "recuperado")
    cajon = tmp_path / "cajon"
    cajon.mkdir()
    for n, cuerpo in (("systemctl", 'printf "%s\\n" "$*" >> systemctl.txt'),
                      ("install", 'a=(); while [ $# -gt 0 ]; do case $1 in -o|-g) shift 2 ;; *) a+=("${1/#\\/var/$PWD/var}"); shift ;; esac; done; exec /usr/bin/install "${a[@]}"')):
        (cajon / n).write_text(f"#!/bin/bash\n{cuerpo}\n")
        (cajon / n).chmod(0o755)
    r = subprocess.run(["bash", "-c", pasos(OPERACIONES.read_text())], cwd=tmp_path, capture_output=True, text=True,
                       env={**os.environ, "PATH": f"{cajon}:{os.environ['PATH']}"})
    llamadas = (tmp_path / "systemctl.txt").read_text().splitlines()
    assert llamadas == ["daemon-reload", *(f"enable {u}" for u in sorted(unidades))]
    puesto = tmp_path / "var/lib/coinalyze-cinta/encendida.json"
    assert puesto.exists() == (cinta == "encendida") == (r.returncode == 0)
    if cinta == "encendida":
        assert puesto.read_bytes() == f.read_bytes() and puesto.stat().st_mode & 0o777 == 0o640


def test_los_pasos_son_los_mismos_en_los_dos_sitios_y_lo_que_no_va_se_nombra():
    guion, doc = cb.BACKUP.read_text(encoding="utf-8"), OPERACIONES.read_text(encoding="utf-8")
    assert pasos(guion) == pasos(doc)
    for falta in ("coinalyze-ai", "coinalyze_ro", "paquetes", "/etc/nginx/nginx.conf", "/etc/coinalyze-bot", "/var/lib/coinalyze-bot", "ssh"):
        tabla = doc[doc.index("**Qué copia tiene cada cosa**"):]
        assert falta in guion[guion.index("NO VAN DENTRO"):] and falta in tabla[:tabla.index("**Reponer minutos")], falta
