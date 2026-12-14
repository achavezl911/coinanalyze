"""F2 · la copia diaria con tope de 4 h y la vuelta horaria de orderflow a la hora en punto (12-14).

(a) deploy/140 trae el drop-in 20-tope.conf de la copia, byte a byte el que el operador pone a mano en 140, y el
    manifiesto lo instala (K125 compara lo instalado con el).
(b) poda() con reloj falso, sin dormir: la primera vuelta a los 60 s del arranque y las demas a la hora en punto +
    ORDERFLOW_VUELTA_MARGEN_S; lo que dura una vuelta no corre la siguiente. Con main (sleep 60 / vuelta / sleep 3540)
    la fase la pone el arranque: 11:18:33, 12:18:33...
"""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace

import pytest

from app import orderflow as of

ROOT = Path(__file__).resolve().parents[1]
TOPE = ("# 12-14: la copia murio por el tope de 1 h (volcado de 49,6 min); lo repone el repo en deploy/140\n"
        "[Service]\n"
        "TimeoutStartSec=4h\n")


def test_a_el_tope_de_4_h_de_la_copia_esta_en_deploy_140_y_en_el_manifiesto() -> None:
    assert (ROOT / "deploy/140/coinalyze-backup.service.d/20-tope.conf").read_bytes() == TOPE.encode()
    lineas = (ROOT / "deploy/140/unidades.txt").read_text(encoding="utf-8").splitlines()
    pares = [x.split() for x in lineas if x.startswith("deploy/")]
    assert ["deploy/140/coinalyze-backup.service.d/20-tope.conf", "coinalyze-backup.service.d/20-tope.conf"] in pares


class _Basta(Exception):
    pass


def _t(hhmmss: str) -> float:
    return datetime.fromisoformat(f"2026-12-14T{hhmmss}+00:00").timestamp()


def _hora(t: float) -> str:
    return datetime.fromtimestamp(round(t), UTC).strftime("%H:%M:%S")


async def _vueltas(monkeypatch: pytest.MonkeyPatch, margen: int, duraciones: list[float]) -> tuple[list[str], list[float]]:
    """Arranca poda() a las 10:17:33 con un reloj que solo avanza al dormir y al correr una vuelta; devuelve la hora de
    inicio de cada vuelta y cada espera."""
    reloj = [_t("10:17:33")]
    inicios: list[str] = []
    esperas: list[float] = []

    async def duerme(s: float) -> None:
        esperas.append(s)
        reloj[0] += s

    async def vuelta(_pool, _own, _avisados) -> None:
        inicios.append(_hora(reloj[0]))
        reloj[0] += duraciones[len(inicios) - 1]
        if len(inicios) == len(duraciones):
            raise _Basta

    monkeypatch.setattr(of, "time", SimpleNamespace(time=lambda: reloj[0]))
    monkeypatch.setattr(of, "asyncio", SimpleNamespace(sleep=duerme))
    monkeypatch.setattr(of, "get_settings", lambda: SimpleNamespace(ORDERFLOW_VUELTA_MARGEN_S=margen))
    monkeypatch.setattr(of, "vuelta_horaria", vuelta)
    with pytest.raises(_Basta):
        await of.poda(None, None)
    return inicios, esperas


async def test_b_la_vuelta_va_a_la_hora_en_punto_mas_el_margen(monkeypatch: pytest.MonkeyPatch) -> None:
    inicios, esperas = await _vueltas(monkeypatch, 120, [2.0, 2.0, 2.0, 2.0])
    assert inicios == ["10:18:33", "11:02:00", "12:02:00", "13:02:00"]
    assert all(s > 0 for s in esperas)


async def test_b_una_vuelta_de_4_min_no_mueve_la_siguiente(monkeypatch: pytest.MonkeyPatch) -> None:
    inicios, _ = await _vueltas(monkeypatch, 120, [240.0, 240.0, 240.0, 240.0])
    assert inicios == ["10:18:33", "11:02:00", "12:02:00", "13:02:00"]


async def test_b_una_vuelta_de_70_min_salta_a_la_hora_siguiente(monkeypatch: pytest.MonkeyPatch) -> None:
    # La de las 12:02 acaba a las 13:12, pasadas las 13:02: la siguiente es la de las 14:02, tras esperar.
    inicios, esperas = await _vueltas(monkeypatch, 120, [2.0, 2.0, 4200.0, 2.0])
    assert inicios == ["10:18:33", "11:02:00", "12:02:00", "14:02:00"]
    assert round(esperas[-1]) == 50 * 60


async def test_b_con_margen_300_la_vuelta_va_a_las_y_cinco(monkeypatch: pytest.MonkeyPatch) -> None:
    inicios, _ = await _vueltas(monkeypatch, 300, [2.0, 2.0, 2.0, 2.0])
    assert inicios == ["10:18:33", "11:05:00", "12:05:00", "13:05:00"]


def test_b_el_margen_por_omision_es_120_s() -> None:
    from app.config import Settings

    assert Settings.model_fields["ORDERFLOW_VUELTA_MARGEN_S"].default == 120
