"""PAN3-N9 · las ventanas de 15 s a 1 min del texto para la IA y de los perfiles acaban donde las de /api/scalp/delta-matrix: en el ultimo
tramo que han servido los dos mercados, y miden lo que dicen (app/ventana_corta.py)."""

from __future__ import annotations

import ast
from contextlib import asynccontextmanager
from pathlib import Path
from types import SimpleNamespace

import pytest
from test_pan3_ventana_corta import llena, mide

from app import scalp_logic
from app.rutas import contexto, estructura
from tests.sla_base import CORTE, SEG, S, mercado

APP = Path(scalp_logic.__file__).parent


class _Basta(Exception):
    pass


async def _matriz_de(conn, monkeypatch, modulo, ruta, lectura):
    """La matriz con que la ruta arma su perfil."""
    @asynccontextmanager
    async def acquire():
        yield conn

    async def reloj(_c, as_of=None):
        return as_of or lectura

    async def nada(*_a, **_k):
        return {}

    vista = []

    def perfil(_t, matriz, _p):
        vista.append({f["window"]: f for f in matriz})
        raise _Basta

    monkeypatch.setattr(modulo, "resolve_matrix_as_of", reloj)
    for n in ("trend_matrix", "scalp_context", "price_barriers", "structure_detail", "setup_confirmation_bundle", "execution_cost", "data_quality", "reference_levels"):
        if hasattr(modulo, n):
            monkeypatch.setattr(modulo, n, nada)
    monkeypatch.setattr(modulo, "compute_scalp_summary", lambda _c: {})
    monkeypatch.setattr(modulo, "profile_view", perfil)
    peticion = SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(pool=SimpleNamespace(acquire=acquire))))
    with pytest.raises(_Basta):
        await ruta(peticion, S)
    return vista[0]


RUTAS = [(estructura, "trading_profile"), (estructura, "hypothesis"), (contexto, "desk_state")]


@pytest.mark.asyncio
@pytest.mark.parametrize(("modulo", "ruta"), RUTAS, ids=[r for _, r in RUTAS])
@pytest.mark.parametrize("tarde", [0, 10, 25])
async def test_el_perfil_mide_30_segundos_y_un_minuto_enteros(monkeypatch, modulo, ruta, tarde):
    """Las filas de 5 s llegan tarde: la de 30 s que acababa en la lectura sumaba cuatro tramos, o uno, y se servia igual."""
    lectura = CORTE + 2 * SEG
    async with mercado() as c:
        await llena(c, CORTE - tarde * SEG)
        filas = await _matriz_de(c, monkeypatch, modulo, getattr(modulo, ruta), lectura)
        largas = await scalp_logic.delta_matrix(c, S, scalp_logic.PROFILE_WINDOWS[2:], lectura)
    assert list(filas) == [n for n, _ in scalp_logic.PROFILE_WINDOWS]
    for nombre, tramos in (("30s", 6), ("1m", 12)):
        mide(filas[nombre], tramos)
        assert filas[nombre]["as_of"] == lectura.isoformat() and filas[nombre]["coverage_status"] == "complete"
        assert filas[nombre]["futures_end_gap_seconds"] == tarde + 7
    assert [filas[n] for n in list(filas)[2:]] == largas  # las largas siguen acabando en la lectura


@pytest.mark.asyncio
async def test_con_un_mercado_parado_las_cortas_no_tienen_cifra(monkeypatch):
    async with mercado() as c:
        await llena(c, CORTE - 60 * SEG)
        filas = await _matriz_de(c, monkeypatch, estructura, estructura.trading_profile, CORTE)
    assert all(filas[n]["fut_delta"] is None and filas[n]["coverage_status"] != "complete" for n in ("30s", "1m"))


def test_nadie_pide_la_matriz_por_su_cuenta():
    """Las cinco lecturas (la ruta, los tres perfiles, la calidad y el texto para la IA) pasan por ventana_corta.matriz."""
    llaman = {"delta_matrix": set(), "matriz": set()}
    for f in sorted(APP.rglob("*.py")):
        for n in ast.walk(ast.parse(f.read_text(encoding="utf-8"))):
            if isinstance(n, ast.Call) and (nombre := getattr(n.func, "id", getattr(n.func, "attr", ""))) in llaman:
                llaman[nombre].add(f.relative_to(APP).as_posix())
    assert llaman["delta_matrix"] == {"ventana_corta.py"}
    assert llaman["matriz"] == {"ai_context.py", "rutas/contexto.py", "rutas/estructura.py", "rutas/scalp.py", "scalp_logic.py"}
