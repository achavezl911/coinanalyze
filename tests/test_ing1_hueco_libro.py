"""ING1-N8 · declarar dos veces el mismo hueco del libro no abre otra fila.

El volcado repite el minuto entero si se pierde la respuesta de su COMMIT (app/libro.py, vuelca), y el arranque repite su parada si el
servicio vuelve a caer antes de escribir un minuto. La primera vez la fila anterior se alarga; la segunda ya no acababa donde empieza el
hueco y se insertaba otra encima."""
from __future__ import annotations

import random
from datetime import UTC, datetime

import pytest
from slc_base import mercado

from app import libro

V, S = "binance_usdm", int(datetime(2026, 12, 20, 10, tzinfo=UTC).timestamp())


async def _declara(conn, desde: int, hasta: int, evidencia: str = "disconnect") -> None:
    async with conn.transaction():  # confirma: lo que se pierde es la respuesta
        await libro.declara_hueco(conn, V, "BTC", S + 60 * desde, S + 60 * hasta, evidencia, "libro: prueba")


async def _filas(conn) -> list[tuple[int, int, str]]:
    return [tuple(f) for f in await conn.fetch(
        "SELECT ((extract(epoch FROM start_ts) - $1) / 60)::int, ((extract(epoch FROM end_ts) - $1) / 60)::int, evidence_type"
        " FROM data_gap WHERE feed='libro' ORDER BY 1, 2, 3", S)]


async def test_el_minuto_repetido_no_abre_otra_fila() -> None:
    async with mercado("data_gap") as conn:
        await _declara(conn, 0, 1)
        for _ in range(3):  # la segunda y la tercera, con el COMMIT de la primera ya hecho
            await _declara(conn, 1, 2)
            assert await _filas(conn) == [(0, 2, "disconnect")]


async def test_el_arranque_que_se_repite_alarga_la_misma_parada() -> None:
    async with mercado("data_gap") as conn:
        for hasta in (5, 5, 9):
            await _declara(conn, 0, hasta, "collector_outage")
        assert await _filas(conn) == [(0, 9, "collector_outage")]


@pytest.mark.parametrize(("desde", "hasta", "evidencia", "quedan"), [
    (2, 3, "disconnect", [(0, 3, "disconnect")]),  # se toca: la alarga
    (3, 4, "disconnect", [(0, 2, "disconnect"), (3, 4, "disconnect")]),  # un minuto en medio: otra
    (1, 2, "source_failure", [(0, 2, "disconnect"), (1, 2, "source_failure")]),  # otra evidencia: otra
    (1, 2, "disconnect", [(0, 2, "disconnect")]),  # dentro: nada
], ids=["se_toca", "un_minuto_en_medio", "otra_evidencia", "dentro"])
async def test_bordes(desde, hasta, evidencia, quedan) -> None:
    async with mercado("data_gap") as conn:
        await _declara(conn, 0, 2)
        await _declara(conn, desde, hasta, evidencia)
        assert await _filas(conn) == quedan


async def test_al_azar_repetir_no_cambia_nada() -> None:
    """300 corridas de minutos en orden, una vez sin repetir y otra repitiendo hasta tres veces: las mismas filas y ninguna pisada."""
    async with mercado("data_gap") as conn:
        for semilla in range(300):
            azar = random.Random(semilla)
            minutos = [(m, azar.choice(["disconnect", "source_failure"])) for m in range(12) if azar.random() < 0.6]
            vistas = []
            for repite in (False, True):
                await conn.execute("DELETE FROM data_gap")
                for m, ev in minutos:
                    for _ in range(azar.randint(1, 3) if repite else 1):
                        await _declara(conn, m, m + 1, ev)
                vistas.append(await _filas(conn))
            assert vistas[0] == vistas[1], semilla
            assert sum(b - a for a, b, _ in vistas[0]) == len(minutos), semilla
