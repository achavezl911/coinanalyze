"""HAL-2 · L5B3-N2: con alarma= y sin corta= el detalle tampoco cabe en 500, y se cortaba por el final: perdia rejected= y
liquidations_history=. El ciclo entero contra Postgres, como en tests/test_l5b_latido_parcial.py."""

from __future__ import annotations

import re
from datetime import UTC, datetime, timedelta

import pytest
from test_l5b_latido_parcial import (  # noqa: F401 (pool: accesorio)
    ETIQUETAS,
    FILAS,
    Proveedor,
    SerieDelLatido,
    T,
    cobertura,
    corta,
    fila,
    pasada,
    pool,
    rejilla,
)

from app.ingest import _coverage_heartbeat_detail

CAMPOS = ["feed", "source_cutoff", "alarma", "coverage", "missing", "sources", "rejected", "liquidations_history"]


def _campos(detalle: str) -> dict[str, str]:
    campos = re.findall(r"(?:^|,)([a-z_]+)=(.*?)(?=,[a-z_]+=|$)", detalle)
    assert ",".join(f"{k}={v}" for k, v in campos) == detalle
    return dict(campos)


@pytest.mark.parametrize("ausentes", [3, 12, 28])
async def test_el_oi_sin_sus_ultimos_cubos_conserva_todos_los_campos(pool, ausentes):  # noqa: F811
    """El 11-16: al OI de los dos venues le faltan de 15 min a 2 h 20, y vino mas del 90 %: alarma= y no corta=."""
    ahora = datetime(2026, 12, 18, 6, 0, 15, tzinfo=UTC)
    await pasada(pool, Proveedor(), ahora - timedelta(minutes=5 * ausentes))
    calla = Proveedor(lambda ruta, _s, marcas, corte: [t for t in marcas if t < corte - 300 * ausentes]
                      if ruta == "open-interest-history" else marcas)
    estado, detalle = await pasada(pool, calla, ahora)
    assert estado == "degraded" and len(detalle) <= 500 and await corta(pool) is None
    campos = _campos(detalle)
    assert [k for k in campos if k != "fin_cal"] == CAMPOS, detalle  # fin_cal=: aqui no hay calendario, y cabe
    assert campos["rejected"] == "0" and campos["liquidations_history"] == "ok"
    assert campos["alarma"].count(f"faltan los {ausentes} ultimos") == 3 and campos["alarma"].endswith("|y 3 mas")
    assert (await fila(pool, "ingest:metrics_5m"))[1] == detalle


def _detalle(ausentes: int, rejected=7, extra="liquidations_history=degraded") -> str:
    r = rejilla()
    series = [SerieDelLatido(f"{e}:response24h", cobertura(r[: 288 - ausentes] if e.startswith("open") else r), a)
              for e in ETIQUETAS for a in ("BTC", "ETH", "SOL")]
    return _coverage_heartbeat_detail(feed="metrics_5m", cutoff=T, rows=FILAS, coverages=series, rejected=rejected, extra=extra)[1]


def test_lo_que_cabe_va_como_siempre_y_lo_que_no_pierde_campos_enteros():
    for ausentes in range(29):
        d = _detalle(ausentes)
        campos = _campos(d)
        assert len(d) <= 500 and d.endswith(",rejected=7,liquidations_history=degraded"), d
        assert ("rows" in campos) is (ausentes < 3) and ("alarma" in campos) is (ausentes >= 3)  # rows= es lo primero que se va


@pytest.mark.parametrize("de_mas", [0, 1])
def test_el_borde_de_los_500(de_mas):
    """Justo 500: byte a byte el de siempre. Con uno mas, se va rows= y lo demas queda entero."""
    base = _detalle(0, extra="liquidations_history=")
    cola = "x" * (500 - len(base) + de_mas)
    d = _detalle(0, extra=f"liquidations_history={cola}")
    assert d.endswith(f",rejected=7,liquidations_history={cola}")
    assert (d == base + cola) is (de_mas == 0) and ("rows=" in d) is (de_mas == 0)
