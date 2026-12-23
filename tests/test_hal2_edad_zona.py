"""HAL-2 · SLCR-N3: si ninguna hora de la ventana tiene marca, la barra «Zona» dice la edad de la ultima que hubo, y crece.

La pantalla (static/terminal/terminal-og.js) solo lee `edad_s`: con null pintaba «edad —», igual que recien instalado."""

from __future__ import annotations

from datetime import timedelta

from test_orderflow_l41 import conn, esquema  # noqa: F401 (accesorios)
from test_slcr_grandes import HORA, LUNES, lec, marca, zona


def _reloj(monkeypatch, t) -> None:
    monkeypatch.setattr(lec, "_ahora", lambda: t)


async def test_el_escritor_parado_se_ve_y_su_edad_crece(conn, monkeypatch):  # noqa: F811
    """La pantalla pide las ultimas 24 h cada poco; el escritor de horas marco hasta las 08:00 del lunes y se paro."""
    ultima = LUNES + 7 * HORA
    await marca(conn, ultima, ultima - HORA)
    edades = []
    for h in (10, 31, 32, 33, 60, 100):  # la marca sale de la ventana de 24 h entre la 31 y la 32
        b = LUNES + h * HORA
        _reloj(monkeypatch, b + timedelta(minutes=17))
        d = await zona(conn, b - 24 * HORA, b)
        dentro = ultima >= b - 24 * HORA
        assert dentro is (h <= 31) and d["ultima_hora"] == (lec.iso(ultima) if dentro else None)
        assert d["edad_s"] == (b + timedelta(minutes=17) - ultima - HORA).total_seconds(), h
        edades.append(d["edad_s"])
    assert edades == sorted(set(edades))


async def test_solo_cuentan_las_marcas_buenas_que_acaban_en_el_corte(conn, monkeypatch):  # noqa: F811
    b = LUNES + 40 * HORA
    _reloj(monkeypatch, b)
    a = b - 2 * HORA
    assert (await zona(conn, a, b))["edad_s"] is None  # nunca hubo ninguna: sin dato, no cero
    await marca(conn, LUNES + HORA, perdida=True)
    assert (await zona(conn, a, b))["edad_s"] is None  # una hora perdida no es una marca
    await marca(conn, LUNES + 3 * HORA, LUNES)  # fuera de orden
    d = await zona(conn, a, b)
    assert (d["ultima_hora"], d["edad_s"]) == (None, 36 * 3600)
    await marca(conn, b, b + HORA)  # tarde, y de despues del corte
    assert await zona(conn, a, b) == d
    await marca(conn, b - HORA)  # la que acaba justo en el corte
    d = await zona(conn, a, b)
    assert (d["ultima_hora"], d["edad_s"]) == (lec.iso(b - HORA), 0)
