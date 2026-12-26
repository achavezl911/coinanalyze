"""CTR1-N8: el umbral de «orden grande» no cambia solo. Lo calibra una de las dos reglas cuando el operador la enciende, y ninguna antes.

Con la regla de la semana natural siempre en marcha, el primer lunes con siete dias enteros (el 2027-01-04 como pronto) movia lo que se
pinta como grande o muy grande entre -70 % y +281 % sin que nadie lo hubiera decidido.
"""
import pytest

from app import orderflow as of
from app import orderflow_juicio as juicio

SEMANA, MOVIL = "ORDERFLOW_UMBRAL_SEMANA", "ORDERFLOW_UMBRAL_7_DIAS"


async def _vuelta(monkeypatch, entorno: dict[str, str]) -> list[str]:
    for nombre in (SEMANA, MOVIL):
        monkeypatch.delenv(nombre, raising=False)
    for nombre, valor in entorno.items():
        monkeypatch.setenv(nombre, valor)
    corridas: list[str] = []

    def anota(nombre):
        async def f(*_a, **_k):
            corridas.append(nombre)
            return []
        return f

    for nombre in ("_poda_vuelta", "suma_horas", "suma_minutos", "suma_tamanos", "recalcula_umbrales", "suma_ordenes"):
        monkeypatch.setattr(of, nombre, anota(nombre))
    await of.vuelta_horaria(None, None, set())
    return corridas


@pytest.mark.parametrize("entorno", [{}, {SEMANA: ""}, {SEMANA: "0"}, {SEMANA: "si"}, {MOVIL: "0"}, {SEMANA: "0", MOVIL: "true"}])
async def test_sin_encenderlo_la_vuelta_de_la_hora_no_calibra(monkeypatch, entorno):
    corridas = await _vuelta(monkeypatch, entorno)
    assert "recalcula_umbrales" not in corridas
    assert corridas[-1] == "suma_ordenes"  # lo de despues sigue


@pytest.mark.parametrize("entorno", [{SEMANA: "1"}, {MOVIL: "1"}, {SEMANA: "1", MOVIL: "1"}])
async def test_cualquiera_de_las_dos_reglas_lo_enciende_y_va_antes_que_las_ordenes(monkeypatch, entorno):
    corridas = await _vuelta(monkeypatch, entorno)
    assert corridas[-2:] == ["recalcula_umbrales", "suma_ordenes"]


def test_la_regla_de_los_siete_dias_sigue_teniendo_su_interruptor(monkeypatch):
    monkeypatch.delenv(MOVIL, raising=False)
    monkeypatch.setenv(SEMANA, "1")
    assert juicio.umbral_calibra() and not juicio.umbral_movil()
