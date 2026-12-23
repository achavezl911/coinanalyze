"""La enmienda 1 del estudio en casos hechos a mano: el OI de su propia fila, y el mes con menos de la mitad de sus velas."""
from __future__ import annotations

import os
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

R = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(R / "tfluc/scripts"), str(R / "tconf/scripts")]
sys.argv = ["e.py"]  # e.py lee sus tramos de la consola al importarse

import base as B  # noqa: E402
import comun as C  # noqa: E402
import cuentas  # noqa: E402
import e as EE  # noqa: E402
import empuje as E  # noqa: E402

DIA = 1440


# ------------------------------------------------------------------ la regla del OI
@pytest.fixture
def cinta(tmp_path, monkeypatch):
    """Diez minutos de BTC desde el 2020-01-01: el 4 no tiene operaciones (cobertura 0) pero si OI y pago; el 9 no tiene OI."""
    ts = pd.date_range("2020-01-01", periods=10, freq="min", tz="UTC")
    for bolsa in ("binance", "bybit", "okx"):
        for merc in ("perpetuo", "spot"):
            d = pd.DataFrame({"ts": ts, "cobertura": 1.0, "cierre": 100.0, "compra_usd": 7.0, "venta_usd": 3.0, "volumen_usd": 10.0})
            d.loc[4, ["cobertura", "compra_usd", "venta_usd", "volumen_usd"]] = 0.0
            d["oi_base"] = np.nan
            d.loc[4, "oi_base"] = 500.0
            d["funding_tasa"], d["funding_ts"] = np.nan, pd.Series(pd.NaT, index=d.index, dtype=ts.dtype)
            d.loc[[2, 4], "funding_tasa"] = 0.0001
            d.loc[[2, 4], "funding_ts"] = ts[[2, 4]]
            f = tmp_path / f"v2/velas_1m/bolsa={bolsa}/mercado={merc}/simbolo=BTC/anio=2020/x.parquet"
            f.parent.mkdir(parents=True)
            d.to_parquet(f)
    monkeypatch.setattr(B, "V2", tmp_path / "v2")
    monkeypatch.setattr(B, "VISION", tmp_path)
    monkeypatch.setattr(C, "SALIDA", tmp_path / "sale")
    return B.flujos(C.conexion(), "BTC")


def test_el_oi_y_el_pago_salen_de_su_fila_aunque_el_minuto_no_tenga_operaciones(cinta):
    for k in ("oi", "oi_bybit"):
        assert cinta[k][4] == 500 and np.isfinite(cinta[k]).sum() == 1  # el del minuto 9 falta: no hay dato, no un 0
    assert cinta["fund"][2] == cinta["fund"][4] == 0.0001 and cinta["fund"][3] == 0


def test_lo_demas_sigue_saliendo_solo_de_los_minutos_con_cobertura(cinta):
    for k in ["sc", *("d_" + m for m in C.MERCADOS), *("v_" + m for m in C.MERCADOS)]:
        assert np.flatnonzero(np.isfinite(cinta[k])).tolist() == [0, 1, 2, 3, 5, 6, 7, 8, 9], k
    assert cinta["_fin_v2"] == 10


# ------------------------------------------------------------------ la regla del mes
def velas_de_dia(malos: dict[str, int], desde="2027-01-01", dias=365) -> dict:
    """Una vela al dia; en cada mes de `malos` fallan sus primeros tantos dias."""
    e = C.a_minuto(desde) + np.arange(dias) * DIA
    t = C.a_fecha(e)
    ok = np.ones(dias, bool)
    for mes, k in malos.items():
        ok[(t.strftime("%Y-%m") == mes) & (t.day <= k)] = False
    x = np.random.default_rng(1).normal(size=(3, dias))
    return {"e": e, "ok": ok, **{k: np.where(ok, y, np.nan) for k, y in zip("rFS", x, strict=True)}}


def mes(x: str) -> int:
    return int(x[:4]) * 12 + int(x[5:]) - 1


def test_sale_el_mes_con_menos_de_la_mitad_y_la_mitad_justa_se_queda():
    v = velas_de_dia({"2027-02": 14, "2027-04": 15, "2027-06": 16, "2027-07": 16, "2027-08": 15})
    # quedan 14 de 28, 15 de 30, 14 de 30, 15 de 31 y 16 de 31
    assert E.meses_sin_dato(v, DIA, C.a_minuto("2027-01-01"), C.a_minuto("2028-01-01")) == [mes("2027-06"), mes("2027-07")]


def test_de_un_mes_cuentan_solo_las_velas_que_caben_en_la_ventana():
    v = velas_de_dia({"2027-03": 25})  # del 26 al 31 hay seis buenas
    a, z = C.a_minuto("2027-01-01"), C.a_minuto("2027-06-01")
    assert E.meses_sin_dato(v, DIA, a, z) == [mes("2027-03")]
    assert E.meses_sin_dato(v, DIA, C.a_minuto("2027-03-20"), z) == []  # 6 de 12
    assert E.meses_sin_dato(v, DIA, C.a_minuto("2027-03-19"), z) == [mes("2027-03")]  # 6 de 13
    assert E.meses_sin_dato(v, DIA, z + DIA * 400, z + DIA * 500) == []
    w = velas_de_dia({"2027-04": 1})
    assert E.meses_sin_dato(w, DIA, a, C.a_minuto("2027-04-02")) == [mes("2027-04")]  # 0 de 1
    assert E.meses_sin_dato(w, DIA, a, C.a_minuto("2027-04-02") - 1) == []  # esa vela ya no cabe: abril no existe


@pytest.fixture
def futuro(monkeypatch):
    t = {**C.TRAMOS, "futuro": ("2027-01-01", "2027-10-01")}
    monkeypatch.setattr(C, "TRAMOS", t)
    monkeypatch.setattr(EE, "TRAMOS", t)


def test_la_lectura_futura_quita_el_mes_y_el_envoltorio_cuenta_lo_mismo(futuro, monkeypatch):
    v = velas_de_dia({"2027-05": 30, "2027-08": 5})  # mayo se queda con UN dia: antes de la enmienda, la celda entera sin cifra
    x = EE.por_semana(v, DIA, "futuro")
    assert int(x[:, 0].sum()) == 273 - 31 - 5 and np.isfinite(E.reparto(x.sum(0))["parte"])
    monkeypatch.setattr(cuentas, "_serie", lambda s: None)
    monkeypatch.setattr(E, "velas", lambda z, m: v)
    assert cuentas._velas("BTC", DIA) == (237, int((x[:, 0] > 0).sum()))
    # los tramos ya publicados no cambian: ahi el mes con una sola vela sigue dejando la celda sin cifra
    monkeypatch.setitem(EE.TRAMOS, "seleccion", ("2027-01-01", "2027-10-01"))
    y = EE.por_semana(v, DIA, "seleccion")
    assert np.isnan(E.reparto(y.sum(0))["parte"])


def test_con_menos_de_30_semanas_la_celda_no_se_lee(futuro):
    v = velas_de_dia({f"2027-0{k}": 28 for k in (2, 3, 5)})
    fila = {"valor": 60.0, "control": 50, "efecto": 10.0, "li": 1.0, "ls": 2.0, "p": 0.01, "n": 180, "n_ef": 29, "nota": "R2"}
    y = EE.enmienda(dict(fila), v, DIA, "futuro", 29)
    assert all(np.isnan(y[k]) for k in ("valor", "control", "efecto", "li", "ls", "p")) and y["n"] == 180
    assert y["nota"] == "no se lee: 29 semanas; meses sin dato: 2027-02, 2027-03, 2027-05"
    y = EE.enmienda(dict(fila), v, DIA, "futuro", 30)
    assert y["efecto"] == 10.0 and y["nota"] == "R2; meses sin dato: 2027-02, 2027-03, 2027-05"
    assert EE.enmienda(dict(fila), v, DIA, "seleccion", 3) == fila


def test_sin_una_sola_vela_la_fila_sale_sin_cifra_y_no_se_cae(futuro, monkeypatch, tmp_path):
    sys.path.insert(0, str(R / "tfluc/scripts"))
    n = C.a_minuto("2027-10-01")
    monkeypatch.setattr(EE, "ACTIVOS", ["BTC"])
    monkeypatch.setattr(EE, "MARCOS", {"1d": DIA})
    monkeypatch.setattr(EE, "T", ["futuro"])
    monkeypatch.setattr(EE, "SUF", "_futuro")
    monkeypatch.setattr(C, "TABLAS", tmp_path)
    vacia = np.full(n, np.nan)
    monkeypatch.setattr(EE, "series", lambda s, precio="medio": {"p": vacia, "r": vacia, "F": vacia, "S": vacia, "ok": np.zeros(n, bool)})
    EE.e1()
    EE.e4()
    d = pd.concat([pd.read_csv(tmp_path / f"{t}_futuro.tsv", sep="\t") for t in ("E1", "E4")])
    assert d["celda"].tolist() == ["BTC 1d precio=medio", "BTC 5m"] and d["efecto"].isna().all() and d["p"].isna().all() and (d["n_ef"] == 0).all()
    assert d["nota"].str.startswith("no se lee: 0 semanas").all()


def test_ninguna_variable_suelta():
    assert not [k for k in os.environ if k.startswith("TFLU_FUTURO")], "estas pruebas ponen ellas su tramo futuro"
