"""L39-R · /api/level/breakout: el corte de la respuesta viaja hasta la lectura. Una peticion que cruza un limite de 4 h
lee sus velas con un corte y antes contaba los cierres seguidos con el reloj de despues."""

from __future__ import annotations

import asyncio
import math
from datetime import UTC, datetime, timedelta

import pytest
from slc_base import mercado, vela

from app import breakout, scalp_logic
from app.breakout import breakout_read
from app.config import WS_SYMBOL_MAP

LIMITE = datetime(2026, 9, 2, 16, 0, tzinfo=UTC)  # cierra la vela de las 12:00Z y abre la de las 16:00Z
VELA, US = timedelta(hours=4), timedelta(microseconds=1)
NIVEL = 104.0


def _reloj(monkeypatch, corte: datetime, despues: datetime) -> None:
    """La peticion toma su corte en `corte` y calcula en `despues`."""
    for modulo, instante in ((scalp_logic, corte), (breakout, despues)):
        class Reloj(datetime):
            _instante = instante

            @classmethod
            def now(cls, tz=None):
                return cls._instante

        monkeypatch.setattr(modulo, "datetime", Reloj)


def _pregunta(monkeypatch, corte: datetime, despues: datetime, faltan: int = 0, al_reves: bool = False) -> dict:
    """La respuesta con las velas de 4 h de los tres activos hasta `LIMITE + 4 h`, menos las `faltan` ultimas de antes de
    LIMITE. Las dos ultimas que cierran antes de LIMITE van fuera del nivel."""
    async def caso():
        async with mercado("ohlcv") as c:
            for s in WS_SYMBOL_MAP:
                pasos = [k for k in range(-160, 1) if not -faltan <= k < 0]
                for k in reversed(pasos) if al_reves else pasos:
                    await vela(c, LIMITE + k * VELA, 106 if k >= -2 else 100 + 3 * math.sin(k / 5), 10, "4hour", simbolo=s)
            _reloj(monkeypatch, corte, despues)
            return await scalp_logic.level_breakout(c, "BTCUSDT_PERP.A", NIVEL, True)

    try:
        return asyncio.run(caso())
    finally:
        monkeypatch.undo()


def _cierres(r: dict) -> dict:
    return next(x for x in r["confirmation"]["checks"] if x["key"] == "sostenimiento")


@pytest.mark.parametrize("despues", [LIMITE, LIMITE + US, LIMITE + timedelta(seconds=1), LIMITE + 9 * VELA])
def test_una_peticion_que_cruza_el_limite_se_queda_en_su_corte(monkeypatch, despues):
    corte = LIMITE - US
    quieta = _pregunta(monkeypatch, corte, corte)
    assert quieta["available"] and "cierres fuera del nivel" in _cierres(quieta)["detail"]
    assert _pregunta(monkeypatch, corte, despues) == quieta


@pytest.mark.parametrize("corte, ultima", [(LIMITE - US, "08:00"), (LIMITE, "12:00"), (LIMITE + US, "12:00")])
def test_a_cada_lado_del_limite_la_ultima_cerrada_es_la_del_corte(monkeypatch, corte, ultima):
    """Con la que toca ausente, el motivo la nombra: es la ultima cerrada en el corte, no la del reloj."""
    faltan = 1 if ultima == "12:00" else 2
    r = _pregunta(monkeypatch, corte, corte + 5 * VELA, faltan=faltan)
    assert _cierres(r)["met"] is False
    assert f"{ultima}Z" in _cierres(r)["detail"]
    assert r == _pregunta(monkeypatch, corte, corte, faltan=faltan, al_reves=True)


def test_el_corte_que_llega_a_la_lectura_es_el_de_las_velas(monkeypatch):
    visto = {}

    def espia(*a, **k):
        visto.update(k, velas=a[1])
        return breakout_read(*a, **k)

    monkeypatch.setattr(scalp_logic, "breakout_read", espia)
    for corte in (LIMITE - US, LIMITE, LIMITE + US):
        with monkeypatch.context() as m:
            async def caso(corte=corte, m=m):
                async with mercado("ohlcv") as c:
                    for k in range(-3, 1):
                        await vela(c, LIMITE + k * VELA, 100, 10, "4hour")
                    _reloj(m, corte, corte + VELA)
                    await scalp_logic.level_breakout(c, "BTCUSDT_PERP.A", NIVEL, True)
            asyncio.run(caso())
        assert visto.get("as_of") == corte
        assert visto["velas"][-1]["ts"] == (LIMITE - VELA if corte >= LIMITE else LIMITE - 2 * VELA)
