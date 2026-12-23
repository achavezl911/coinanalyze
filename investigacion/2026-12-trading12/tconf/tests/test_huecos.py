"""Los cuatro puntos con casos hechos a mano, la lista, y R1: quitar un OI solo mira hacia atras."""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import huecos as H  # noqa: E402

DIA = H.DIA
CAB = "\t".join(H.COLUMNAS) + "\n"


def oi(valores, ini=4):
    """Una lectura cada 5 minutos; None = no llego."""
    x = np.full(len(valores) * 5, np.nan)
    x[ini::5] = [np.nan if v is None else v for v in valores]
    return x


def quedan(x):
    return [None if np.isnan(v) else v for v in x[4::5]]


# ------------------------------------------------------------------ (b)
def test_b_la_media_lectura_tras_los_ceros_se_quita():
    # el caso de la auditoria: 100, 0, 0, 50. base.py deja 100, nada, nada, 50
    y, fuera = H.regla_oi(oi([100, 100, None, None, 50, 101]), 0)
    assert quedan(y) == [100, 100, None, None, None, 101] and fuera == [24]


def test_b_borde_de_los_30_minutos_y_del_10_por_ciento():
    # la ultima falta es la posicion 2: sospechosas las seis siguientes (30 minutos, incluido el ultimo); la septima ya vale
    y, _ = H.regla_oi(oi([100, 100, None, 50, 50, 50, 50, 50, 50, 50, 50]), 0)
    assert quedan(y) == [100, 100, None, None, None, None, None, None, None, 50, 50]
    # contra la ultima buena de ANTES de la racha (100), aunque ya haya vuelto otra; un 10 % justo se queda
    assert quedan(H.regla_oi(oi([100, None, 90, 110, 111, 89, 100]), 0)[0]) == [100, None, 90, 110, None, None, 100]


def test_b_sin_racha_no_se_toca_y_otra_falta_reabre_la_sospecha():
    x = oi([100, 100, 50, 49, 100])
    assert quedan(H.regla_oi(x, 0)[0]) == quedan(x)  # un salto sin falta antes es dato
    v = [100, None, 50, 50, 50, 50, 50, None, 50, 100]
    assert quedan(H.regla_oi(oi(v), 0)[0]) == [100, None, None, None, None, None, None, None, None, 100]


def test_b_antes_de_la_mirada_atras_no_se_toca_pero_su_ultima_lectura_sirve():
    x = oi([100, None, 50, 60, 100, None, 50, 100])
    y, _ = H.regla_oi(x, 25)
    assert quedan(y) == [100, None, 50, 60, 100, None, None, 100]


def test_r1_quitar_un_oi_no_mira_adelante():
    azar = np.random.default_rng(32052)
    v = 100 * np.exp(np.cumsum(azar.normal(0, 0.01, 6000)))
    v[azar.random(6000) < 0.05] = np.nan
    v = np.where(azar.random(6000) < 0.05, v * 0.5, v)
    todo, _ = H.regla_oi(oi(v), 0)
    for t in azar.integers(200, 29_000, 20):
        corto, _ = H.regla_oi(oi(v)[:t], 0)
        assert np.array_equal(corto, todo[:t], equal_nan=True)


# ------------------------------------------------------------------ la lista
def escribe(tmp_path, *filas):
    f = tmp_path / "l.tsv"
    f.write_text(CAB + "".join("\t".join(x) + "\n" for x in filas))
    return f


def test_una_fila_mal_escrita_para(tmp_path):
    bien = ("hueco", "cinta", "BTC", "bin_perp", "2027-02-10", "2027-02-11", "ids que saltan")
    d = H.lista(escribe(tmp_path, bien), ["BTC", "ETH", "SOL"])
    assert (d.loc[0, "z"] - d.loc[0, "a"]) == DIA and H.fecha(d.loc[0, "a"]) == "2027-02-10T00:00Z"
    for campo, malo, dice in ((6, "", "fuente"), (3, "bin_perpe", "no se usa"), (2, "XRP", "no se usa"), (5, "2027-02-10", "acaba antes"), (4, "2027-02-10T00:00:30", "minuto justo"), (1, "volumen", "no existe"),
                              (0, "agujero", "no existe")):
        x = list(bien)
        x[campo] = malo
        with pytest.raises(ValueError, match=dice):
            H.lista(escribe(tmp_path, bien, x), ["BTC", "ETH", "SOL"])


def test_lo_revisado_tiene_que_ser_seguido(tmp_path):
    f = escribe(tmp_path, ("revisado", "oi", "*", "*", "2027-01-01", "2027-02-01", "a"), ("revisado", "oi", "*", "*", "2027-02-01", "2027-03-01", "b"), ("revisado", "oi", "*", "*", "2027-03-02", "2027-04-01", "c"))
    d = H.lista(f, ["BTC"])
    assert H.fecha(H.revisado_hasta(d, "oi", H.minuto("2027-01-05"))) == "2027-03-01T00:00Z"
    assert H.revisado_hasta(d, "cinta", 7) == 7  # de ese tipo no dice nada


# ------------------------------------------------------------------ (a), (d) y (c) sobre una base de juguete
@pytest.fixture
def base(tmp_path, monkeypatch):
    monkeypatch.setattr(H, "ORIGEN", pd.Timestamp("2027-02-01", tz="UTC"))
    n = 28 * DIA
    e, s1 = tmp_path / "entera/base", tmp_path / "rejillas"
    e.mkdir(parents=True)
    s1.mkdir()
    for k in ["o", "h", "l", "c", "sc", "d_bin_perp", "v_bin_perp", "d_bin_spot", "d_okx_perp"]:
        np.save(e / f"BTC_{k}.npy", np.ones(n))
    np.save(e / "BTC_oi.npy", oi([100.0] * (n // 5)))
    pd.DataFrame({"t": np.arange(n * 2) * 30.0, "c1": 1.0}).to_parquet(e / "prof_BTC.parquet")
    for k in ("futuros", "spot"):
        np.savez(s1 / f"s1_{k}_BTC_2027-02.npz", p=np.ones(28 * 86400, "f4"), d=np.ones(28 * 86400, "f4"))

    def pon(*huecos):
        d = H.lista(escribe(tmp_path, *[("hueco", *h, "prueba") for h in huecos]), ["BTC"])
        q = H.pon(e, tmp_path / "con", d, ["BTC"], 0, ["2027-02"], s1)
        return q, lambda k: np.load(tmp_path / "con/base" / f"BTC_{k}.npy"), lambda k, c="d": np.load(tmp_path / f"con/s1/s1_{k}_BTC_2027-02.npz")[c]
    pon.entera, pon.con = e, tmp_path / "con"
    return pon


def test_a_el_hueco_es_nan_en_lo_suyo_y_la_base_entera_no_se_toca(base):
    q, lee, _ = base(("cinta", "BTC", "bin_perp", "2027-02-03 10:00", "2027-02-04 02:00"))
    for k in ("d_bin_perp", "v_bin_perp"):
        x = lee(k)
        assert np.flatnonzero(np.isnan(x)).tolist() == list(range(2 * DIA + 600, 3 * DIA + 120))
        assert np.isfinite(np.load(base.entera / f"BTC_{k}.npy")).all()
    for k in ("c", "sc", "d_okx_perp", "d_bin_spot"):
        assert np.isfinite(lee(k)).all()
    r = q[q["serie"] == "BTC_d_bin_perp"]
    assert r["quitados"].tolist() == [840, 120] and "prueba" in r["motivo"].iloc[0]


def test_a_la_cinta_del_contado_se_lleva_su_precio_y_el_precio_no_se_lleva_la_cinta(base):
    _, lee, _ = base(("cinta", "BTC", "bin_spot", "2027-02-03", "2027-02-04"), ("precio", "*", "bin_perp", "2027-02-05", "2027-02-06"))
    assert np.isnan(lee("sc")).sum() == DIA and np.isfinite(lee("d_bin_perp")).all()
    assert all(np.flatnonzero(np.isnan(lee(k))).tolist() == list(range(4 * DIA, 5 * DIA)) for k in "ohlc")


def test_a_quitar_una_fila_de_la_lista_devuelve_el_dato(base):
    base(("cinta", "BTC", "bin_perp", "2027-02-03", "2027-02-04"))
    q, lee, _ = base()
    assert np.isfinite(lee("d_bin_perp")).all() and not len(q)


def test_a_el_hueco_del_libro_quita_sus_fotos(base):
    base(("libro", "BTC", "bin_perp", "2027-02-02", "2027-02-03"))
    t = pd.read_parquet(base.con / "base/prof_BTC.parquet")["t"]
    assert len(t) == 27 * DIA * 2 and not ((t >= 86400) & (t < 2 * 86400)).any()


def test_d_un_minuto_malo_quita_el_dia_entero_de_segundos_en_los_dos_mercados(base):
    q, _, seg = base(("cinta", "BTC", "bin_perp", "2027-02-03 10:00", "2027-02-03 10:01"))
    for k in ("futuros", "spot"):
        for c in "pd":
            assert np.flatnonzero(np.isnan(seg(k, c))).tolist() == list(range(2 * 86400, 3 * 86400))
    assert (q["serie"].str.startswith("s1_")).sum() == 2


def test_d_un_minuto_que_ya_falta_en_la_base_tambien(base):
    x = np.ones(28 * DIA)
    x[5 * DIA + 7] = np.nan
    np.save(base.entera / "BTC_d_bin_spot.npy", x)
    _, _, seg = base()
    assert np.isnan(seg("futuros")).sum() == 86400 and np.isnan(seg("futuros")[5 * 86400: 6 * 86400]).all()


def test_c_ventana_fija_y_la_misma_para_zona_y_placebo(base):
    base(("precio", "BTC", "bin_perp", "2027-02-10 00:00", "2027-02-10 00:01"))  # el minuto 9 * DIA
    x, b = 9 * DIA, base.con / "base"
    e = [x - 4380 - 240, x - 4380, x - 4379, x, x + 1, x + 2, x + 10_080, x + 10_081]
    d = pd.DataFrame([{"s": "BTC", "e": i, "juego": j, "t1": i + 5} for i in e for j in (0, 3)] + [{"s": "BTC", "e": x, "juego": 0, "t1": -1}])
    y, n = H.marca(d, b, 0)
    fuera = [False, False, True, True, True, False, False, False]  # de T - 1 min a T + 3 dias + 60 min, sin importar cuando toco
    assert (y["t1"] == -2).tolist() == [v for v in fuera for _ in (0, 1)] + [True] and n == 4
    y, _ = H.marca(d, b, 0, H.VISITA)  # R2 mira 7 dias atras
    assert (y["t1"] == -2).tolist()[:16:2] == [False, False, True, True, True, True, True, False]
    assert (H.marca(d, b, x + 2)[0]["t1"] != -2).all()  # lo de antes de la ventana futura (los cortes del ajuste) no se toca
