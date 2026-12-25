"""AUS1-N5 · el tope de gasto de la corrida ciega cuenta tambien la llamada que no dijo su coste."""

from __future__ import annotations

import json
import subprocess

import pytest
from test_diario_ciego import T0, _banco

from app.diario import ciego as cg
from app.diario import proponente as pr


def test_una_llamada_que_no_dice_su_coste_gasta_su_tope(tmp_path, monkeypatch):
    topes = []

    def pide(texto, modelo, effort, tope_usd):
        topes.append(tope_usd)
        return {"error": "no corrio: TimeoutExpired", "texto": None}
    ins = [{"iid": f"BTC-{T0 + k * 14400}", "activo": "BTC", "t": T0 + k * 14400} for k in (1, 7, 13)]
    monkeypatch.setattr(cg, "plan", lambda semilla=cg.SEMILLA: ins)
    monkeypatch.setattr(pr, "pide", pide)
    e = cg.corre(str(tmp_path / "ciego"), tope_usd=3.0, banco=_banco(tmp_path))
    # 2 USD la primera y el resto (1) la segunda: con 0 las hacia todas y el tope de 3 no paraba nada
    assert topes == [2.0, 1.0] and e["llamadas"] == 2 and "tope de 3 USD alcanzado (3.0000)" in e["parada"] and e["gasto_usd"] == 3.0
    assert cg.gastado(str(tmp_path / "ciego")) == 3.0, "y la corrida siguiente lo lee igual de los ficheros"


def test_un_coste_dicho_se_suma_tal_cual_y_un_error_viejo_sin_tope_cuenta_por_el_mayor(tmp_path):
    regs = [("respuestas", {"coste_usd": 0.25, "tope_usd": 2.0}), ("errores", {"coste_usd": 0.0, "tope_usd": 2.0}),
            ("errores", {"coste_usd": None, "tope_usd": 0.05}), ("errores", {"error": "de antes"})]
    for n, (sub, reg) in enumerate(regs):
        (tmp_path / sub).mkdir(exist_ok=True)
        (tmp_path / sub / f"{n}.json").write_text(json.dumps(reg))
    assert cg.gastado(str(tmp_path)) == pytest.approx(0.25 + 0.0 + 0.05 + 2.0)


def test_lo_que_no_llego_a_arrancar_no_gasto_y_lo_que_se_corto_no_se_sabe(monkeypatch):
    assert pr.pide("foto", binario="/no/existe/claude").get("coste_usd") == 0.0

    def corta(*a, **k):
        raise subprocess.TimeoutExpired("claude", 1)
    monkeypatch.setattr(pr.subprocess, "run", corta)
    reg = pr.pide("foto")
    assert reg.get("coste_usd") is None and "TimeoutExpired" in reg["error"]
