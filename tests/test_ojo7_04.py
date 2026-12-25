"""OJO-7 · 04 · lo que hace falta para rehacer 140 y ni va en el respaldo ni lo dice nadie.

backup.sh lleva las unidades (/etc/systemd/system/coinalyze-*) y no que estaban habilitadas (los enlaces de *.wants), ni el interruptor de
la reposicion diaria de la cinta (/var/lib/coinalyze-cinta/encendida.json). RESTORE.txt cuenta lo que no va y no nombra ninguna de las
dos: en la maquina rehecha nada arranca solo tras el siguiente corte de luz, y la cinta queda apagada, que los vigias leen como «quieta»."""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

import pytest

RAIZ = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(RAIZ), str(RAIZ / "tests")]
from app.bot import vigia  # noqa: E402
from scripts import orderflow_diaria as diaria  # noqa: E402
from tests import copia_banco as cb  # noqa: E402

UNIDADES = "/etc/systemd/system"
HABILITADA = "multi-user.target.wants/coinalyze-orderflow.service"


@pytest.fixture
def abierto(tmp_path):
    """El guion entero sobre una maquina con una unidad habilitada y la cinta encendida, abierto como dice RESTORE.txt."""
    b = cb.Banco(tmp_path)
    cb.puebla(b.raiz)
    unidades = b.raiz / UNIDADES.lstrip("/")
    (unidades / "coinalyze-orderflow.service").write_text("[Install]\nWantedBy=multi-user.target\n")
    (unidades / HABILITADA).parent.mkdir(parents=True)
    os.symlink(f"{UNIDADES}/coinalyze-orderflow.service", unidades / HABILITADA)
    cinta = b.raiz / "var/lib/coinalyze-cinta"
    cinta.mkdir(parents=True)
    (cinta / "encendida.json").write_text(json.dumps(dict(ts="2026-12-23T10:00:00+00:00", desde="2026-12-20T00:00:00+00:00")))
    r = b.corre()
    assert r.returncode == 0, r.stderr
    d = b.d / "abierto"
    b.abre(b.respaldos()[-1], d)
    return b.raiz, d


def _dice(d: Path) -> str:
    return (d / "RESTORE.txt").read_text() + (d / "metadata/piezas.txt").read_text()


def test_control_la_unidad_va(abierto):
    assert (abierto[1] / "rootfs/etc/systemd/system/coinalyze-orderflow.service").is_file()
    assert "/etc/coinalyze-bot" in _dice(abierto[1])  # lo del bot no va, y se dice


def test_que_la_unidad_estaba_habilitada_va_o_se_dice(abierto):
    d = abierto[1]
    assert (d / "rootfs/etc/systemd/system" / HABILITADA).is_symlink() or "systemctl enable" in _dice(d) or ".wants" in _dice(d)


def test_la_cinta_sigue_encendida_o_se_dice(abierto, monkeypatch):
    raiz, d = abierto
    monkeypatch.setattr(diaria, "CARPETA", raiz / "var/lib/coinalyze-cinta")
    assert diaria.encendida() is not None  # en la maquina de antes
    rehecha = d / "rootfs/var/lib/coinalyze-cinta"
    monkeypatch.setattr(diaria, "CARPETA", rehecha)
    assert diaria.encendida() is not None or "coinalyze-cinta" in _dice(d), \
        f"apagada en la maquina rehecha; lo que lee el vigia: {vigia.lee_cinta(rehecha)}"
