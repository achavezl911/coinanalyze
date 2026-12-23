"""Lo que rep1 anade al estudio, contado a mano: meses a medias, OI de la fila que cierra, pago en un minuto sin dato, hueco que no es 0 y reparto de Shapley."""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import rep  # noqa: E402

# isort: split
import base as B  # noqa: E402
import cinta  # noqa: E402
import compara  # noqa: E402
import comun as C  # noqa: E402
import empuje as E  # noqa: E402
import eq  # noqa: E402
import f as F  # noqa: E402
import repro  # noqa: E402
import tablas_dueno  # noqa: E402


def test_mes_con_menos_del_90_por_ciento_sale_y_con_90_justo_se_queda():
    ok = np.ones(300, bool)
    mes = np.repeat([24276, 24277, 24278], 100)
    ok[100:111] = False  # 89 %
    ok[200:210] = False  # 90 % justo
    assert rep.meses_flojos(ok, mes) == {24277: 0.89}
    ok[:50] = False
    assert set(rep.meses_flojos(ok, mes, desde=100)) == {24277}  # lo anterior a `desde` no se juzga


def test_mes_de_minuto():
    m = rep._mes_de_minuto(60 * 1440)
    assert m[31 * 1440 - 1] == 2020 * 12 and m[31 * 1440] == 2020 * 12 + 1 and len(m) == 60 * 1440


def test_el_oi_se_lee_en_la_fila_que_cierra(monkeypatch):
    monkeypatch.setattr(C, "carga", lambda s, k, hasta=None: {"oi": np.arange(200.0), "c": np.ones(200)})
    monkeypatch.setattr(rep, "BRAZO", "nuevo")
    viejas = eq.carga, F.carga
    try:
        rep.instala()
        for m in (eq, F):
            b = m.carga("BTC", ["c", "oi"])
            assert b["oi"][100] == 95 and np.isnan(b["oi"][:5]).all() and len(b["oi"]) == 200 and (b["c"] == 1).all()
    finally:
        eq.carga, F.carga = viejas


@pytest.fixture
def cinta_de_juguete(tmp_path, monkeypatch):
    """Diez horas de BTC: pagos a las 00:00 y 08:00; el minuto del segundo no tiene operaciones (cobertura 0)."""
    n = 600
    t = pd.date_range("2020-01-01", periods=n, freq="1min", tz="UTC").tz_localize(None)
    d = pd.DataFrame({"ts": t, "cobertura": 1, "funding_tasa": np.nan, "funding_ts": pd.NaT, "oi_base": np.nan})
    d["funding_ts"] = d["funding_ts"].astype("datetime64[us]")
    for i, r in ((0, 0.0001), (479, 0.0003)):
        d.loc[i, "funding_tasa"], d.loc[i, "funding_ts"] = r, pd.Timestamp("2020-01-01") + pd.Timedelta(minutes=0 if i == 0 else 480)
    d.loc[479, "cobertura"], d.loc[479, "oi_base"] = 0, 5.0
    f = tmp_path / "velas_1m/bolsa=binance/mercado=perpetuo/simbolo=BTC/mes=2020-01"
    f.mkdir(parents=True)
    d.to_parquet(f / "datos.parquet")
    monkeypatch.setattr(B, "V2", tmp_path)


def test_el_pago_en_un_minuto_sin_dato_cuenta(cinta_de_juguete):
    import duckdb

    fu, x = cinta.funding(duckdb.connect(), "BTC")
    assert fu[0] == 0.0001 and fu[480] == 0.0003 and fu[1:480].sum() == 0
    assert np.isnan(fu[480 + 480:]).all() and np.isfinite(fu[480 + 479])
    assert x["pagos"] == 2 and x["pagos en minuto sin dato"] == ["2020-01-01 08:00:00+00:00"]
    assert cinta.oi_en_hueco(duckdb.connect(), "BTC") == 1


def test_un_mercado_sin_dato_deja_la_vela_fuera_y_no_vale_cero(monkeypatch):
    n = 20
    b = {"c": np.exp(np.arange(n) / 100), "sc": np.exp(np.arange(n) / 100)} | {f"d_{m}": np.full(n, 1e6) for m in C.MERCADOS}
    b["d_byb_spot"][12] = np.nan
    monkeypatch.setattr(E, "carga", lambda s, k, hasta=None: b)
    v = E.velas(E.series("BTC"), 5)
    assert v["ok"].tolist() == [False, True, False, True]  # la primera no tiene cierre anterior; la tercera lleva el hueco
    assert np.isnan(v["S"][2]) and v["S"][1] == 15 and v["F"][3] == 15


def test_reparto_a_mano():
    """r = 2F + S con F y S independientes y de varianza 1: R2 solo F 0,8; solo S 0,2; juntos 1; parte de futuros 80 %."""
    f, s = np.array([1.0, 1, -1, -1]), np.array([1.0, -1, 1, -1])
    q = E.reparto(E.productos(2 * f + s, f, s).sum(0))
    assert q["parte"] == pytest.approx(80) and q["r2"] == pytest.approx(1) and q["lf"] == pytest.approx(2) and q["ls"] == pytest.approx(1)


def test_comparar_ve_una_cifra_distinta_y_una_fila_que_falta():
    a = pd.DataFrame({"k": [1, 2, 3], "x": [1.0, np.nan, 5.0]})
    b = pd.DataFrame({"k": [1, 2], "x": [1.0001, np.nan]})
    assert repro.distintas(a, b, ["k"], ["x"])["k"].tolist() == [1, 3]


def test_que_se_repite():
    d = pd.DataFrame({"familia": ["E1", "E2", "T55-Q", "T55-Q", "R4", "R1", "E5"], "hipotesis": ["", "", "Q1 x", "Q2 x", "", "", ""],
                      "estado": ["preregistrado"] * 6 + ["descartada sin medir"]})
    assert compara.se_repite(d).tolist() == [True, False, True, False, True, False, False]


def test_congelar_quita_solo_lo_que_deja_de_ser_descriptor(tmp_path, monkeypatch):
    (tmp_path / "preregistro").mkdir()
    f = tmp_path / "preregistro/CONGELADO.tsv"
    f.write_text("id\tfamilia\thipotesis\tcelda\tsigno\tlectura\tguion\nC1\tE1\th\ta\t1\tL\te\nC2\tE1\th\tb\t1\tL\te\nC3\tF1\th\tc\t1\tL\tf\n")
    monkeypatch.setattr(rep, "ESTUDIO", tmp_path)
    d = pd.DataFrame([{"familia": "E1", "hipotesis": "h", "celda": c, "estado": "preregistrado", "tramo": t, "clase_ahora": k, "efecto_ahora": 3.0}
                      for c, k in (("a", "DESCRIPTOR"), ("b", "RUIDO")) for t in ("ajuste", "seleccion")])
    compara.congela(d)
    assert f.read_text().splitlines()[1:] == ["C1\tE1\th\ta\t1\tL\te", "C3\tF1\th\tc\t1\tL\tf"]


def test_las_tablas_del_dueno_salen_de_la_tabla_publicada():
    texto = (rep.REP / "RESPUESTAS.md").read_text()
    for nombre, lineas in tablas_dueno.tablas().items():
        assert "\n".join(lineas) in texto, nombre


def test_sin_cifra_se_dice_y_no_se_pinta_un_cero():
    r = pd.Series({"n_ahora": 164, "valor_ahora": np.nan, "li_ahora": np.nan, "ls_ahora": np.nan})
    assert tablas_dueno.parte(r, "ahora") == "sin dato"
    assert tablas_dueno.parte(pd.Series({"n_ahora": np.nan}), "ahora") == "sin leer"
    assert tablas_dueno.parte(None, "ahora") == "sin leer"
