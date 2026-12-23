"""M2: el paseo con el que se fijo el margen y se midio la nota (scripts/toques_simula.py). Lo que tarda se corre a mano."""
import math
import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import toques_simula as S  # noqa: E402

G, N, T = S.G, S.N, S.T
LEY = {"media": -7.0, "desvio": 1.0, "semana": np.zeros(7), "perfil": np.full((400, 288), 1 / 288), "dia": np.arange(400), "w": np.array([-.6, .4, .4, .12])}


def _memoria(z, k):
    x = z - z.mean()
    return float((x[k:] * x[:-k]).mean() / x.var())


def test_los_errores_del_paseo_duran_meses_y_las_monedas_van_juntas():
    raiz = np.linalg.cholesky(np.array([[1, .8], [.8, 1]]))
    z = S.logs_que_duran([LEY, LEY | {"media": -5.0}], 40_000, np.random.default_rng(1), raiz)
    assert z.shape == (2, 40_000) and z.mean(1) == pytest.approx([-7, -5], abs=.25) and z.std(1) == pytest.approx([1, 1], abs=.12)
    esperado = {k: S.PARTE_LENTA * .5 ** (k / S.VIDA_LENTA) + S.PARTE_RAPIDA * .5 ** (k / S.VIDA_RAPIDA) for k in (1, 30, 60, 90)}
    assert {k: _memoria(z[0], k) for k in esperado} == pytest.approx(esperado, abs=.09) and esperado[60] > .4
    assert np.corrcoef(z)[0, 1] == pytest.approx(.8, abs=.06)
    semana = np.array([1, 0, 0, 0, 0, 0, -1.0])
    con, sin = (S.logs_que_duran([LEY | {"semana": x}], 21, np.random.default_rng(2), np.eye(1))[0] for x in (semana, np.zeros(7)))
    np.testing.assert_allclose(con - sin, np.tile(semana, 3), atol=1e-12)


@pytest.mark.parametrize("congelada", [False, True])
def test_la_sigma_del_paseo_solo_sabe_lo_que_lleva_visto(congelada):
    g = np.random.default_rng(4)
    cinta, antes = S.pasea_dura([LEY], 60, g, np.eye(1), np.eye(1), S.PREVIOS)[0]
    assert len(cinta["c"]) == 60 * G.DIA and len(antes) == S.PREVIOS * 288 and (cinta["h"] >= np.maximum(cinta["o"], cinta["c"])).all()
    todo, _ = S.prevista_ajustada(cinta["c"], antes, 0, congelada)
    assert todo.shape == (60, 3) and np.isfinite(todo[31:]).all()
    corta, _ = S.prevista_ajustada(cinta["c"][:45 * G.DIA + 300], antes, 0, congelada)
    np.testing.assert_array_equal(todo[:46], corta)
    otra, _ = S.prevista_ajustada(cinta["c"], antes * np.r_[np.ones(200 * 288), np.full((S.PREVIOS - 200) * 288, 3.0)], 0, congelada)
    assert (otra[31:] != todo[31:]).any()                                 # y los dias de antes si cuentan: de ellos sale el ajuste


def test_lo_que_anuncia_la_tabla_simulada_es_lo_que_diria_la_nota():
    g = np.random.default_rng(3)
    cuentas = np.sort(g.integers(0, 500, (len(G.PASOS), len(G.PASOS_STOP), 2)), axis=2)
    bloque, ejes = [{"n": 1000, "celdas": cuentas.tolist()}], {"objetivo": list(G.PASOS), "stop": list(G.PASOS_STOP)}
    d = np.exp(g.uniform(math.log(.09), math.log(9), (300, 2)))
    d[:4] = [[.1, .1], [8, 4], [1, 1], [8.001, 1]]
    sale = S.anuncia(cuentas / 1000, d[:, 0], d[:, 1])
    fuera = 0
    for (a, b), mia in zip(d, sale, strict=True):
        suya = N.pronostica(bloque, ejes, a, b)
        fuera += suya is None
        assert np.isnan(mia).all() if suya is None else mia == pytest.approx(suya, abs=1e-9), (a, b)
    assert 20 < fuera < 200


def _historias(error):
    """Margenes de media anchura 1,96 en torno a una cifra cuyo error de verdad es `error` veces el que ellos creen: 3.000 historias."""
    g = np.random.default_rng(6)
    valor = .5 + .01 * error * g.standard_normal((3000, 5, 5, 1, 1, 1)) * np.ones((1, 1, 1, 2, 4, 16))
    datos = np.stack([valor, valor - .0196, valor + .0196], axis=-2)
    n = np.tile([10_000, 2500, 10 ** 6], (3000, 5, 5, 1))                 # con un millon de meses el ensanche por meses es 1
    return {"datos": datos, "n": n, "moneda": np.full(3000, "BTC")}


def test_el_factor_fijo_es_el_menor_de_0_05_en_0_05_que_llega_al_94(monkeypatch):
    monkeypatch.setattr(G, "factor", lambda k: 1.0)
    for eje in ("CELDAS_I", "CELDAS_J"):                                   # solo las corrientes: lo demas es memoria
        monkeypatch.setattr(S, eje, tuple(G.PASOS.index(x) for x in G.USUALES))
    d = S.hace_falta(_historias(1.4))                                                   # hace falta 1,4 x 1,881 / 1,96 = 1,343
    extra = S.factor_fijo(d)
    assert set(extra) == set(G.HORIZONTES) and {x for v in extra.values() for x in v} <= {1.3, 1.35, 1.4}
    con, menos = (S.cubre(d, {h: tuple(round(x - quita, 2) for x in v) for h, v in extra.items()}) for quita in (0, .05))
    for h, v in extra.items():
        for c in range(len(v)):
            assert min(min(m[str(h)][G.CIFRAS[c]]) for m in con.values() if str(h) in m) >= 94 > min(min(m[str(h)][G.CIFRAS[c]]) for m in menos.values() if str(h) in m)
    assert {x for v in S.factor_fijo(S.hace_falta(_historias(1.0))).values() for x in v} <= {1.0, 1.05}


def test_cada_tramo_es_de_los_meses_de_un_bloque_y_cabe_en_la_historia():
    vistos = set()
    for h in G.HORIZONTES:
        t = S.tramos(h)
        assert [m for m, _, _ in t] == [*S.MESES_TABLA[h], S.MESES_TABLA[h][-1]] and all(b - a == m and 0 <= a < b <= S.MESES_LARGO for m, a, b in t)
        assert t[0][0] == max(S.MESES_TABLA[h]) and t[-2][2] == t[-1][1] and t[-1][2] == S.MESES_LARGO       # los cortos, seguidos y al final
        vistos |= {(str(m), str(h)) for m, _, _ in t}
    assert vistos == {(m, h) for m, x in G.COBERTURA["medidas"].items() for h in x}


def test_la_tabla_torcida_mueve_cinco_puntos_a_donde_dice_y_ni_uno_mas():
    p, moneda = np.array([[.4, .5, .1], [.02, .03, .95], [.4, .5, .1]]), np.array([0, 1, 2])
    mas, menos = np.array([[.05, -.05, 0], [.03, -.03, 0], [.05, -.05, 0]]), np.array([[-.05, .05, 0], [-.02, .02, 0], [-.05, .05, 0]])
    sol = np.array([[0], [0], [1]])
    for como, largo, corto in (("buena", 0 * mas, 0 * mas), ("opuesta", mas, menos), ("igual", mas, mas), ("solo_sol", mas * sol, menos * sol)):
        for lado, d in (("largo", largo), ("corto", corto)):
            np.testing.assert_allclose(S.tuerce(p, como, lado, moneda), p + d, atol=1e-12)
    np.testing.assert_allclose(S.tuerce(p, "ninguno", "largo", moneda), p + [[-.025, -.025, .05], [-.02, -.025, .045], [-.025, -.025, .05]], atol=1e-12)
    assert p[0, 0] == .4 and set(S.TORCIDAS) == {"opuesta", "solo_sol", "igual", "ninguno"}


def test_la_potencia_guardada_es_de_los_dos_paseos_en_cada_plazo_que_se_lee():
    """Lo pedido: una tabla que acierta pasa al menos el 80 % de las veces, y una equivocada en 5 puntos al reves en largos y cortos, el 2 %
    como mucho. A 72 h NO se cumple en el paseo duro, y aqui queda escrito cuanto falta en vez de darlo por bueno."""
    assert set(S.POTENCIA) == {(h, cual) for h in N.MINIMOS for cual in N.CUALES}
    for clave, x in S.POTENCIA.items():
        assert set(x) == set(S.PASEOS)
        for paseo, y in x.items():
            minimo, maximo = (70, 3) if (clave[0], paseo) == (72, "dura") else (80, 2)
            assert len(y) == 1 + len(S.TORCIDAS) and y[0] >= minimo and y[1] <= maximo, (clave, paseo)
