"""L73T-N5 · La moneda que llega tarde ella sola no estaba callada: las otras de su conexion, a su hora, no lo prueban."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

import app.escucha as oido

M = 1_798_000_020 // 60 * 60


@pytest.fixture
def reloj(monkeypatch):
    t = [float(M)]
    monkeypatch.setattr(oido, "time", SimpleNamespace(time=lambda: t[0], monotonic=lambda: t[0] - M))
    return t


def _callada(e, desde: float) -> bool:
    return oido.se_oyo_entero(M + desde, M + desde + 5, e.dudas("ETH"))


@pytest.mark.parametrize(("tarda", "callada"), [(0.1, True), (10.0, True), (10.001, False), (60.0, False), (110.0, False), (130.0, False)])
def test_con_las_otras_a_su_hora_la_tardia_no_esta_callada(tarda, callada, reloj):
    e = oido.Escucha("binance")
    e.corte()
    for s in range(200):  # BTC a su hora, ETH cada segundo y `tarda` s tarde
        reloj[0] = M + s
        e.oye("BTC", (M + s) * 1000)
        ms = round((M + s - tarda) * 1000)
        if s % 20:
            pass
        elif oido.a_tiempo(ms, (M + s) * 1000):
            e.oye("ETH", ms)
        else:
            e.tira("ETH", "100", "1", ms)
    assert _callada(e, 185) == callada  # detras de la ultima suya, la leida en M+180
    reloj[0] = M + 200
    e.oye("ETH", (M + 200) * 1000)
    e.oye("BTC", (M + 202) * 1000)
    assert "ETH" not in e._lentas
