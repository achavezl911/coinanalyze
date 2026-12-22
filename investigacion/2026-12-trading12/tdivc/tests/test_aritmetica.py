"""La aritmetica de cada medida sobre casos hechos a mano (sin datos de mercado)."""
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import base as B  # noqa: E402
import familias as F  # noqa: E402
import lib as L  # noqa: E402
import perfil as P  # noqa: E402


def _minutos(precios, **mas):
    p = np.asarray(precios, float)
    b = {"o": p.copy(), "h": p.copy(), "l": p.copy(), "c": p.copy(), "v": np.ones(len(p)), "fund": np.zeros(len(p))}
    return {**b, **mas}


def test_velas_cierran_en_su_marco_y_el_hueco_no_se_rellena():
    b = _minutos(np.arange(1, 31))
    b["dperp"] = np.ones(30)
    v = L.velas(b, 15)
    assert list(v["o"]) == [1, 16] and list(v["c"]) == [15, 30] and list(v["h"]) == [15, 30] and list(v["v"]) == [15, 15]
    b["c"][15:18] = np.nan  # 3 de 15 minutos sin precio: menos del 90 %
    assert np.isnan(L.velas(b, 15)["c"][1])


def test_el_oi_publicado_a_cero_es_un_hueco():
    """SOL, 2024-08-12: 4935510, 0, 4948278. El 0 no es OI; a la vela le vale la lectura de 5 min antes, y si son diez minutos, ninguna."""
    x = B.sin_ceros(np.array([5.0, 0.0, np.nan, 7.0]))
    assert x[0] == 5 and np.isnan(x[1]) and np.isnan(x[2]) and x[3] == 7
    b = _minutos(np.ones(30))
    b["oi"] = np.full(30, np.nan)
    b["oi"][[9, 14, 19, 24, 29]] = [100, 0, 0, 0, 0]
    b["oi"] = B.sin_ceros(b["oi"])
    assert list(L.velas(b, 15)["oi"][:1]) == [100] and np.isnan(L.velas(b, 15)["oi"][1])


def test_pivote_y_su_hora():
    x = np.array([1, 2, 3, 9, 4, 5, 6, 7, 3, 2, 1.0])
    assert list(L.pivotes(x)) == [3, 7]
    meseta = np.array([1, 2, 3, 9, 9, 5, 4, 3, 2, 1.0])  # empate: cuenta el primero, una sola vez
    assert list(L.pivotes(meseta)) == [3]


def _con_dos_maximos(h1, h2):
    h = np.array([1, 2, 3, h1, 4, 3, 2, 3, 4, h2, 5, 4, 3, 2, 1.0])
    return {"h": h, "l": np.linspace(-1, -2, len(h)) * 0 + 0.5 - np.arange(len(h)) * 1e-9, "c": h, "ok": np.ones(len(h), bool)}


@pytest.mark.parametrize(("ind2", "tipo", "h2", "div"), [(1.0, "regular", 10, True), (9.0, "regular", 10, False), (9.0, "oculta", 7, True)])
def test_divergencia_bajista_se_avisa_tres_velas_despues(ind2, tipo, h2, div):
    v = _con_dos_maximos(8.0, h2)
    ind = np.full(15, 5.0)
    ind[9] = ind2
    d = L.divergencias(v, ind, tipo)
    d = d[d["lado"] == -1]
    assert list(d["j"]) == [12] and bool(d["div"].iloc[0]) is div
    assert d["dp"].iloc[0] == pytest.approx(abs(np.log(h2 / 8)))


def test_volumen_sin_signo_desmiente_con_menos_en_los_dos_lados():
    h = np.array([5, 4, 3, 2, 3, 4, 5, 4, 3, 1, 3, 4, 5, 6, 7.0])
    v = {"h": h + 0.0, "l": h, "c": h, "ok": np.ones(15, bool)}
    ind = np.full(15, 5.0)
    ind[9] = 1.0
    d = L.divergencias(v, ind, "regular", sin_signo=True)
    d = d[d["lado"] == 1]
    assert list(d["j"]) == [12] and bool(d["div"].iloc[0])


def test_rsi_de_wilder():
    c = np.array([10, 11, 10, 12, 13.0])
    r = L.rsi(c, 2)
    # variaciones +1 -1 +2 +1 : medias (0,5 ; 0,5) -> (1,25 ; 0,25) -> (1,125 ; 0,125)
    assert np.isnan(r[1]) and r[2] == pytest.approx(50) and r[3] == pytest.approx(100 - 100 / 6) and r[4] == pytest.approx(90)


def test_barreras_empate_es_stop_y_el_neto_lleva_funding():
    p = np.full(40, 100.0)
    b = _minutos(p)
    b["h"][5], b["l"][5] = 101.5, 98.5  # el minuto 5 toca las dos barreras de 1 %
    b["fund"][3] = 0.0001
    u = L.desenlaces(b, np.array([0]), 20, np.array([0.01]))
    assert u["L1_res"][0] == -1 and u["C1_res"][0] == -1 and u["L1_pb"][0] == pytest.approx(-100)
    assert u["L1_fund"][0] == pytest.approx(1) and u["C1_fund"][0] == pytest.approx(-1)
    d = L.con_lado(u, np.array([0]), np.array([1]))
    assert d["neto1"].iloc[0] == pytest.approx(-100 - 1 - 12.5) and d["rec"].iloc[0] == pytest.approx(1.5)


def test_barreras_objetivo_antes_y_vencimiento():
    p = np.r_[np.full(5, 100.0), np.full(35, 101.2)]
    u = L.desenlaces(_minutos(p), np.array([0]), 20, np.array([0.01]))
    assert u["L1_res"][0] == 1 and u["L1_pb"][0] == pytest.approx(100)
    assert u["L2_res"][0] == 0 and u["L2_pb"][0] == pytest.approx(120)  # no llega a 2 %: vence
    assert u["C1_res"][0] == -1 and u["C1_pb"][0] == pytest.approx(-120)  # salta el stop: sale a la apertura
    assert np.isnan(L.desenlaces(_minutos(p), np.array([30]), 20, np.array([0.01]))["ret"][0])  # no caben 20 minutos


def test_tendencia_y_giro():
    e = np.array([-9, 0, 1, 1, 0, 1, -1, 0, -1, 1], dtype=np.int8)
    g = F.giros(e)
    assert list(g["j"]) == [6, 9] and list(g["lado"]) == [-1, 1]


def test_estructura_alcista_y_su_perdida():
    h = np.array([1, 2, 3, 10, 5, 4, 3, 4, 6, 12, 8, 7, 6.5, 9, 9.5, 9.6, 4.2, 2], float)
    lo = h - 1
    v = {"h": h, "l": lo, "c": h - 0.5, "ok": np.ones(len(h), bool)}
    e = F.tendencia_estructura(v)
    # maximos 10 (vela 3) y 12 (vela 9); minimos 2 (vela 6) y 5,5 (vela 12, confirmado en la 15)
    assert e[14] == -9 and e[15] == 1 and e[16] == 0


def test_primer_cierre():
    c = np.array([1, 2, 3, 2, 5, 1.0])
    assert list(F.primer_cierre(c, np.array([0, 0, 2]), np.array([2.5, 9, 1.5]), np.array([1, 1, -1]), 4)) == [2, -1, 5]


def test_perfil_poc_y_area_de_valor():
    x = np.zeros(50)
    x[[10, 11, 12, 13]] = [10, 50, 30, 10]
    n = P.niveles_de(x)
    assert (n["poc"], n["val"], n["vah"]) == (11, 11, 12)
    x = np.zeros(50)
    x[10:20] = [50, 20, 15, 1, 1, 1, 15, 20, 30, 40]
    assert P.niveles_de(x)["lvn"] == 14


def test_toque_de_arriba_y_de_abajo():
    b = _minutos([100, 100, 101, 103, 99, 97, 100])
    assert list(P.toques(b, np.array([1, 1, 1]), np.array([102, 98, 110.0]), 6)) == [3, 5, -1]


def test_holm_y_n_efectivo():
    assert list(L.holm(np.array([0.01, 0.04, 0.03, np.nan]))) == pytest.approx([0.03, 0.06, 0.06, np.nan], nan_ok=True)
    assert L.n_efectivo(np.array([0, 5, 10, 12, 30]), 10) == 3


def test_control_por_estratos():
    y, b, e = np.array([1.0, 3.0]), np.array([1, 2]), np.array([0, 1])
    yc, bc, ec = np.array([0.0, 2.0, 5.0, 9.0]), np.array([1, 2, 1, 1]), np.array([0, 0, 1, 7])
    r = L.contra_estratos(y, b, e, yc, bc, ec, np.array([1, 2]))
    assert r["x"] == pytest.approx(((1 - 1) + (3 - 5)) / 2) and r["n"] == 2 and r["nc"] == 3


def test_sigma_m1_es_la_de_la_revision():
    """El HAR de aqui da lo mismo que `modelo` de la revision de diciembre, dia a dia."""
    rng = np.random.default_rng(1)
    dias = 460
    s = np.exp(np.cumsum(rng.normal(0, 0.05, dias)) * 0.3 - 4)
    r = rng.normal(size=dias * 1440) * np.repeat(s, 1440) / np.sqrt(1440)
    c = 100 * np.exp(np.cumsum(r))
    sig = L.sigma_m1(c)
    rv = pd.Series(L.rv_diaria(c))
    z = np.log(rv)
    x = np.stack([np.ones(dias), *[z.shift().rolling(k).mean() for k in (1, 7, 30)]], 1)
    fechas = L.ORIGEN + pd.to_timedelta(np.arange(dias), unit="D")
    i = 440
    ini = next(k for k in range(i, -1, -1) if fechas[k].day == 1 or k == 0)
    j = [k for k in range(ini) if np.isfinite(x[k]).all() and np.isfinite(z[k])]
    w = np.linalg.lstsq(x[j], z.iloc[j], rcond=None)[0]
    assert sig[i] == pytest.approx(np.sqrt(np.exp(x[i] @ w)))
    assert np.isnan(sig[:396]).all() and np.isfinite(sig[len(rv)])  # tambien el dia siguiente al ultimo cerrado
