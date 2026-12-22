"""El protocolo futuro esta cerrado, el registro cuadra con las tablas y los planes no cambiaron."""

import csv
import sys
from pathlib import Path

import confirma
import hipotesis
import lib
import numpy as np
import pytest
from conftest import con_datos


def test_confirma_se_niega_antes_de_tiempo(monkeypatch, capsys):
    escrito = []
    monkeypatch.setattr(confirma, "escribe_tsv", lambda *a, **k: escrito.append(a))
    monkeypatch.setattr(confirma, "intacto", lambda: None)
    monkeypatch.setattr(sys, "argv", ["confirma.py", "futuro"])
    confirma.main()
    assert capsys.readouterr().out.count("todavia no") == 3 and not escrito


def test_confirma_no_corre_con_otro_codigo(monkeypatch):
    monkeypatch.setattr(confirma, "sha256", lambda p: "otro")
    with pytest.raises(SystemExit, match="codigo distinto"):
        confirma.intacto()


def publicado(fichero: str, **filtro: str) -> float:
    with open(lib.AQUI / fichero, encoding="utf-8") as f:
        x = [x for x in csv.DictReader(f, delimiter="\t") if all(x[k] == v for k, v in filtro.items())]
    assert len(x) == 1
    return float(x[0].get("efecto") or x[0]["efecto_L"])


@con_datos
def test_lo_congelado_es_lo_que_se_midio(monkeypatch):
    """Ensayo del protocolo futuro sobre un tramo YA visto: las funciones congeladas devuelven las cifras publicadas de seleccion,
    y ninguna abre el OI."""
    abiertos, load = [], np.load
    monkeypatch.setattr(np, "load", lambda f, *a, **k: (abiertos.append(Path(f).name), load(f, *a, **k))[1])
    if not (lib.DATOS / "d1_hist.npz").exists():
        pytest.skip("sin histogramas (d1_umbral.py)")
    for x in confirma.f1("seleccion"):
        assert x["efecto"] == pytest.approx(publicado("D1_CONTRASTES.tsv", tramo="seleccion", tipo=x["tipo"], contraste="V3-V1"), rel=1e-4)
    for x in confirma.f2("seleccion"):
        assert x["efecto"] == pytest.approx(publicado("A_CONTRASTES.tsv", tramo="seleccion", tipo=x["tipo"], contraste="A4m"), rel=1e-4)
    # F3 sortea sus bandas en otro orden que t39.py: el mismo efecto, no la misma cifra
    assert confirma.f3("seleccion")[0]["efecto"] == pytest.approx(publicado("T39_RANGOS.tsv", tramo="seleccion", contraste="B9"), abs=0.03)
    assert "BTC_binance_perpetuo_cierre.npy" in abiertos and not [x for x in abiertos if "oi_" in x]


def test_planes_intactos_y_antes_de_medir():
    with open(lib.AQUI / "PREREGISTROS.tsv", encoding="utf-8") as f:
        filas = list(csv.DictReader(f, delimiter="\t"))
    assert [x["fichero"] for x in filas] == [f"preregistro/{p}.md" for p in ("D", "A", "C", "B", "CONGELADO", "E", "CONGELADO")]  # el ultimo: vuelto a congelar sin los OI a 0
    for x in filas:
        lib.exige_preregistro(x["fichero"].split("/")[1])


def test_registro_completo():
    f = hipotesis.filas()
    with open(lib.AQUI / "HIPOTESIS.tsv", encoding="utf-8") as g:
        assert len(list(csv.DictReader(g, delimiter="\t"))) == len(f)
    assert all(x["clase"] for x in f)
    assert not [x for x in f if x["clase"] == "CANDIDATA"]


BUENA = {"n": "500", "efecto": "0.2", "p_holm": "0.001", "neto_pb": "20", "neto_lo": "5"}


@pytest.mark.parametrize(("cambio", "clase"), [
    ({}, "CANDIDATA"),
    ({"neto_lo": "-1"}, "DESCRIPTOR"),  # el neto de un tramo no se separa de 0
    ({"neto_pb": "-3", "neto_lo": "-9"}, "DESCRIPTOR"),  # o se pierde dinero
    ({"efecto": "-0.2"}, "RUIDO"),  # el signo cambia entre tramos
    ({"p_holm": "0.2"}, "RUIDO"),
    ({"n": "29"}, "SIN CALIBRAR"),
])
def test_una_fila_plantada_sale_con_su_clase(monkeypatch, cambio, clase):
    """E1 con cifras plantadas: buenas en ajuste, y en seleccion buenas salvo `cambio`. El resto del registro no se mueve."""
    lee = hipotesis.lee

    def plantada(nombre):
        return [x | BUENA | (cambio if x["tramo"] == "seleccion" else {}) if nombre == "E_CONTRASTES.tsv" and x["contraste"] == "E1" else x
                for x in lee(nombre)]

    antes = hipotesis.filas()
    monkeypatch.setattr(hipotesis, "lee", plantada)
    f = hipotesis.filas()
    assert [x["clase"] for x in f if x["id"] == "E1"] == [clase, clase]
    assert [x["clase"] for x in f if x["id"] != "E1"] == [x["clase"] for x in antes if x["id"] != "E1"]


def test_sin_ventaja_sobre_el_control_o_sin_neto_no_es_candidata():
    assert hipotesis.clase([BUENA] * 2) == "CANDIDATA"
    assert hipotesis.clase([BUENA | {"efecto": "-0.2"}] * 2) == "DESCRIPTOR"  # peor que el control en los dos tramos
    assert hipotesis.clase([BUENA | {"neto_pb": "", "neto_lo": ""}] * 2) == "DESCRIPTOR"  # nadie midio el dinero
