"""El libro por minuto y los muros contra casos hechos a mano, que un muro no mira adelante, y las reglas cerradas de confirma.py."""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import base as B  # noqa: E402
import comun as C  # noqa: E402
import confirma as K  # noqa: E402
import f as F  # noqa: E402
import hipotesis as H  # noqa: E402
import libro as L  # noqa: E402


def test_desequilibrio_a_mano():
    # precio medio 1.000, paso 1. Compras: [999, 1000) 2 monedas, [998, 999) 1. Ventas: [1000, 1001) 1, [1001, 1002) 5
    d = L.desequilibrio(999.5, 1000.5, 1.0, 999.0, np.array([2, 1.0]), 1000.0, np.array([1, 5.0]), 998.0, 1002.0)
    assert d["c01"] == pytest.approx(2 * 999.5) and d["v01"] == pytest.approx(1 * 1000.5)  # hasta 999 y 1.001
    assert d["I01"] == pytest.approx((1999 - 1000.5) / (1999 + 1000.5))
    assert np.isnan(d["I05"]) and np.isnan(d["I1"])  # lo guardado llega a 0,2 %: no se inventa el resto
    assert d["alc_c"] == pytest.approx(0.002) and d["alc_v"] == pytest.approx(0.002)


def test_muro_aparece_desaparece_y_se_pierde():
    azar = np.random.default_rng(1)
    #             nivel 0        nivel 1     nivel 2
    x = np.array([[10, 40, np.nan], [100, 90, 200], [100, 90, 200], [49, 90, 200], [100, 90, np.nan]], dtype=float)
    a = L.apariciones(x, 80, azar)
    m = a[a["muro"]].sort_values(["t", "k"])
    # nivel 0 salta de 10 a 100 y luego de 49 a 100; el nivel 1 venia de 40 (menos de la mitad de 90); el 2 no se conocia antes
    assert m[["t", "k"]].to_numpy().tolist() == [[1, 0], [1, 1], [4, 0]]
    nunca = np.zeros(10, bool)
    assert L.sigue(x, 1, 0, nunca) == (2, 99999, 99999)  # a las 2 fotos vale 49 < 100 / 2
    assert L.sigue(x, 1, 2, nunca) == (99999, 99999, 3)  # deja de verse: censurado, no desaparecido
    assert L.sigue(x, 1, 0, np.array([False, True]))[1] == 2


def test_los_muros_no_miran_adelante():
    a = np.random.default_rng(3)
    x = np.exp(a.normal(size=(3000, 30)) * 1.2)
    todo = L.apariciones(x, 6, np.random.default_rng(1)).query("muro")[["t", "k"]].to_numpy()
    for t in a.integers(100, 2900, 20):
        corto = L.apariciones(x[: t + 1], 6, np.random.default_rng(1)).query("muro")[["t", "k"]].to_numpy()
        assert (todo[todo[:, 0] <= t] == corto).all()


def test_la_foto_no_llega_del_futuro():
    d = pd.DataFrame({"t": [10.0, 60.0, 299.0, 300.0], "c1": [1, 2, 3, 4.0]})
    x = F.en_rejilla(d, np.array([0, 1, 5, 6, 8]), ["c1"])[:, 0]
    assert np.isnan(x[0]) and x[1:4].tolist() == [1, 3, 4] and np.isnan(x[4])  # a las 5:00 vale la de 4:59, y la de hace 3 min caduca


def test_confirma_no_se_puede_leer_antes_ni_dos_veces():
    assert "no toca" in K.puede("2027-09-24", "2027-09-23", [])
    assert "ya se hizo" in K.puede("2027-09-24", "2027-10-01", ["2027-09-24"])
    assert "no existe" in K.puede("2027-01-01", "2027-10-01", [])
    assert K.puede("2027-09-24", "2027-09-24", []) == ""


def test_confirma_exige_signo_holm_y_pareja():
    x = pd.DataFrame([("F1", "a", 1, 0.1, 1e-4), ("R1", "a", 1, 0.1, 1e-4), ("F1", "b", 1, 0.1, 1e-4), ("R1", "b", 1, 0.1, 0.2), ("E1", "c", 1, -5, 1e-4), ("E4", "d", -1, -1, 0.02), ("E5", "e", 1, 1, np.nan)],
                     columns=["familia", "celda", "signo", "efecto", "p"])
    v = K.veredicto(x)["veredicto"].tolist()
    # b cae porque falla su R1; c por el signo; d porque 0,02 x 3 no pasa Holm; e por falta de dato
    assert v == ["CONFIRMADA", "CONFIRMADA", "NO CONFIRMADA", "NO CONFIRMADA", "NO CONFIRMADA", "NO CONFIRMADA", "NO CONFIRMADA"]


def test_lo_congelado_es_lo_que_paso():
    q = C.congelado()
    h = pd.read_csv(C.AQUI / "HIPOTESIS.tsv", sep="\t")
    futuro = q[q["lectura"] != "usado"]
    clase = h.drop_duplicates(K.CLAVE).set_index(K.CLAVE)["clase"]
    assert len(futuro) == 34 and set(futuro["lectura"]) == set(K.FIN_DATO)
    assert {clase[tuple(r)] for r in futuro[K.CLAVE].itertuples(index=False)} == {"DESCRIPTOR"}
    pasan = h[(h["clase"] == "DESCRIPTOR")].drop_duplicates(K.CLAVE)
    # C11 y C12 pasaron con la cinta de antes y salieron al repetirse con la reparada (../../rep1/preregistro/ENMIENDA-1.md); por su nombre: si falta otra, o vuelve una de estas, se ve
    salieron = {("E1", "parte de futuros menos 50", f"ETH {m} precio=medio") for m in ("4h", "1d")}
    pasan, futuro = (list(x[K.CLAVE].itertuples(index=False, name=None)) for x in (pasan, futuro))
    assert set(pasan) - set(futuro) == salieron and len(pasan) == len(futuro) + len(salieron)


def test_un_oi_de_cero_o_a_medias_no_es_un_dato():
    x = np.full(C.N, 26_000.0)
    a = C.a_minuto("2021-05-22 05:19")
    x[a - 50: a] = 0
    x[a: a + 21] = [2772] * 5 + [4413] * 5 + [10390] * 5 + [17850] * 5 + [25848]
    x[7] = -1
    y = B.limpia_oi("BTC", x)
    assert np.isnan(y[a - 50: a + 21]).all() and np.isnan(y[7]) and y[a + 21] == 26_000 and np.isfinite(y).sum() == C.N - 72
    assert np.isfinite(B.limpia_oi("ETH", x)[a: a + 21]).all()  # solo BTC, y solo ese dia


def test_la_base_no_guarda_ningun_oi_de_cero():
    for s in C.ACTIVOS:
        assert not (C.carga(s, ["oi"])["oi"] <= 0).any()


def _caso(**k):
    return {"n": 500, "n_ef": 200, "p_holm": 0.01, "efecto": 5.0, "neto_li": 1.0} | k


def test_la_regla_de_clase_puede_dar_candidata_y_no_la_regala():
    bien = _caso()
    assert H.clase_de(bien, bien) == "CANDIDATA"
    for falla, clase in (({"neto_li": -0.1}, "DESCRIPTOR"), ({"neto_li": np.nan}, "DESCRIPTOR"), ({"p_holm": 0.2}, "RUIDO"), ({"efecto": -5.0}, "RUIDO"), ({"n": 29}, "SIN CALIBRAR"), ({"n_ef": 29}, "SIN CALIBRAR"),
                         ({"p_holm": np.nan}, "RUIDO")):
        for a, s in ((_caso(**falla), bien), (bien, _caso(**falla))):
            assert H.clase_de(a, s) == clase, falla
    peor = _caso(efecto=-5.0)
    assert H.clase_de(peor, peor) == "DESCRIPTOR"  # el mismo signo en los dos, pero en contra: no es ventaja
    assert H.clase_de(None, bien) == H.clase_de(bien, None) == "SIN CALIBRAR"


def test_confirma_se_niega_si_cambia_un_guion(tmp_path):
    for f in (*K.CODIGO, "PREREGISTROS.tsv"):
        (tmp_path / f).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / f).write_bytes((C.AQUI / f).read_bytes())
    assert K.cambiados(tmp_path) == []
    with (tmp_path / "scripts/base.py").open("a") as g:
        g.write("# otra cosa")
    assert K.cambiados(tmp_path) == ["scripts/base.py"]
