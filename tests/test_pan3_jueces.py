"""PAN3-N7 · los jueces de /flujo (K108, K109, K113) ponen cada sesion donde manda la ley de su plaza, y las que van en UTC, donde siempre.

Los tres llevaban copiadas las horas de verano: preguntados por Europa o por EE.UU. en invierno habrian dado por mala una pagina buena. A que
hora y con que reloj abre cada una lo toman de la tabla del servidor; aqui se compara lo que cuentan ellos con el fichero escrito a mano."""

from __future__ import annotations

import importlib.util
from datetime import UTC, datetime, timedelta

import pytest
from banco_checks import CHECKS, arnes

import app.orderflow_lectura as lec
from tests.test_pan3_sesiones import escritas

DIA_S = 86400


@pytest.fixture
def juez(tmp_path, monkeypatch):
    monkeypatch.setenv("K109_HARNESS", str(arnes(tmp_path)))

    def carga(fichero):
        spec = importlib.util.spec_from_file_location("pan3_" + fichero[:4].lower(), CHECKS / fichero)
        m = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(m)
        assert m.PLANTILLAS is lec.SESIONES
        return m

    return carga


@pytest.mark.parametrize("nombre", ["eeuu", "europa"])
def test_los_tres_ponen_las_sesiones_de_una_plaza_donde_manda_su_ley(juez, nombre):
    todas = escritas(nombre)
    a, b = datetime(2026, 1, 1, tzinfo=UTC), datetime(2028, 1, 1, tzinfo=UTC)
    assert juez("K108-orderflow.py").sesiones_aqui(nombre, a, b) == todas
    k109, k113 = juez("K109-footprint.py"), juez("K113-raton.py")
    ses = k113.sesion(nombre)
    for i, (s, e) in enumerate(todas[8:], 8):
        s0, e0 = int(s.timestamp()), int(e.timestamp())
        assert [k109.inicio_n(s0 + 1, nombre, n) for n in (1, 2, 7)] == [int(todas[i + 1 - n][0].timestamp()) for n in (1, 2, 7)], s
        assert k109.inicio_n(s0, nombre, 1) == int(todas[i - 1][0].timestamp()), s  # a su hora justa aun no ha empezado ANTES
        assert [k113.sesion_de(ms, ses) for ms in (s0 * 1000 - 1, s0 * 1000, e0 * 1000 - 1, e0 * 1000)] == [None, s0 * 1000, s0 * 1000, None], s


@pytest.mark.parametrize(("nombre", "ini", "largo"), [("dia", 0, 1440), ("asia", 0, 480), ("22:00-06:00", 1320, 480), ("13:30-20:00", 810, 390)])
def test_las_que_van_en_utc_siguen_donde_estaban(juez, nombre, ini, largo):
    """La cuenta de antes, escrita aqui: divisiones enteras sobre el dia UTC. En la semana en que cambia la hora y en una cualquiera."""
    k108, k109, k113 = juez("K108-orderflow.py"), juez("K109-footprint.py"), juez("K113-raton.py")
    ses = k113.sesion(nombre)
    for dia in (datetime(2026, 11, 1, tzinfo=UTC), datetime(2027, 3, 28, tzinfo=UTC), datetime(2026, 12, 24, tzinfo=UTC)):
        for minuto in range(0, 1440, 30):
            for seg in (-1, 0, 1):
                t = int(dia.timestamp()) + minuto * 60 + seg
                for n in (1, 3):
                    assert k109.inicio_n(t, nombre, n) == (t - 1 - ini * 60) // DIA_S * DIA_S + ini * 60 - (n - 1) * DIA_S
                s = (t - ini * 60) // DIA_S * DIA_S + ini * 60
                assert k113.sesion_de(t * 1000, ses) == (s * 1000 if t < s + largo * 60 else None)
        primera = dia - timedelta(days=1) + timedelta(minutes=ini)
        espera = [(s, s + timedelta(minutes=largo)) for k in range(4) if (s := primera + timedelta(days=k)) < dia + timedelta(days=2) and s + timedelta(minutes=largo) > dia]
        assert k108.sesiones_aqui(nombre, dia, dia + timedelta(days=2)) == espera
