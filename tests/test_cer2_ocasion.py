"""CER-2 · K92 y K92b solo miden si ha habido paradas: cuando faltan, su primera linea (la unica que sale en la tabla de la
noche) lo dice, y no se confunde con un check averiado. Un minuto que miente sale ROJO haya las que haya."""
from __future__ import annotations

import pytest
from test_hal1_k92b import K92B, _corre, _lanza


@pytest.mark.parametrize(("ventanas", "rc_esperado"), [(1, 2), (6, 2), (7, 0), (8, 0)])
def test_k92_dice_sin_ocasion_en_su_primera_linea(tmp_path, ventanas, rc_esperado):
    rc, sale = _corre(tmp_path, K92B, 55, ventanas)
    primera = sale.splitlines()[0]
    assert rc == rc_esperado, sale
    assert primera.startswith(f"SIN OCASION: {ventanas} de las 7 paradas" if rc else "transporte: "), sale
    assert ("futures_trades_agg" in primera) == bool(rc)


def test_pocas_paradas_no_tapan_un_minuto_que_miente(tmp_path):
    rc, sale = _corre(tmp_path, K92B, 60, 2)
    assert rc == 1 and "SIN OCASION" not in sale, sale


def test_ninguna_parada_es_sin_ocasion_y_el_journal_ilegible_no(tmp_path):
    vacio = ["2026-12-20T00:00:00.000000+00:00 systemd[1]: Reloading otra cosa"]
    rc, sale = _lanza(tmp_path, K92B, vacio, ["2026-12-20T00:15|0|6|60"], "coinalyze-scalp.service", "futures_trades_agg")
    assert rc == 2 and sale.startswith("SIN OCASION: ninguna ventana Stopping->Started de coinalyze-scalp.service"), sale
    rc, sale = _lanza(tmp_path, K92B, vacio, [], "coinalyze-scalp.service", "futures_trades_agg", prodsql="#!/bin/sh\necho 'ERROR: x'\n")
    assert rc == 2 and not sale.startswith("SIN OCASION: 0"), sale
