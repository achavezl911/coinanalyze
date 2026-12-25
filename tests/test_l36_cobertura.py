"""L36 (Z4-16) · la cobertura del libro solo admite ventanas en minutos enteros, con el mismo 422 que la de ordenes."""

from __future__ import annotations

import os
from contextlib import nullcontext
from datetime import UTC, datetime, timedelta, timezone
from types import SimpleNamespace

import asyncpg
import httpx
import pytest

import app.api as api
from app.libro import VENUES
from app.libro_lectura import iso


@pytest.fixture(autouse=True)
def _instante_de_la_prueba() -> None:
    """Al empezar cada prueba y no al importar: entre las dos cosas pueden pasar las 00:00Z (tests/test_reloj_al_importar.py)."""
    global M
    M = datetime.now(UTC).replace(hour=0, minute=10, second=0, microsecond=0)


LIBRO, ORDENES = ("/api/" + x + "/cobertura" for x in ("libro", "orderflow"))
VENUE = list(VENUES)[0]


@pytest.fixture
async def pide(monkeypatch):
    dsn = os.environ.get("TEST_DATABASE_URL")
    if not dsn:
        pytest.skip("falta TEST_DATABASE_URL")
    conn = await asyncpg.connect(dsn)
    try:
        for tabla in ("libro_cobertura", "orderflow_cobertura", "data_gap"):
            await conn.execute(f"CREATE TEMP TABLE {tabla} (LIKE public.{tabla} INCLUDING ALL)")
        # tres minutos: completo, parcial y completo, en ese orden de reloj y metidos al reves
        await conn.executemany(
            "INSERT INTO libro_cobertura(ts,venue,symbol,segundos,fotos,saltos,resincronizaciones,reconexiones) "
            "VALUES ($1,$2,'BTC',$3,$4,0,0,0)",
            [(M + timedelta(minutes=k), VENUE, s, f) for k, s, f in ((2, 60, 12), (1, 30, 6), (0, 60, 12))])
        monkeypatch.setattr(api.app.state, "pool", SimpleNamespace(acquire=lambda: nullcontext(conn)), raising=False)
        monkeypatch.setattr(api, "SETTINGS",
                            SimpleNamespace(API_INTERNAL_TOKEN="t", API_INTERNAL_ALLOWED_CIDRS=("127.0.0.1/32",)))
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=api.app), base_url="http://localhost",
                                     headers={"X-Internal-Token": "t"}) as cliente:
            async def _pide(desde, hasta, ruta=LIBRO):
                q = {k: v if isinstance(v, str) else v.isoformat() for k, v in (("desde", desde), ("hasta", hasta))
                     if v is not None}
                venues = {"venues": VENUE} if ruta == LIBRO else {}
                return await cliente.get(ruta, params={"symbol": "BTC", **venues, **q})
            yield _pide
    finally:
        await conn.close()


def cifras(r):
    assert r.status_code == 200, r.text
    v, = r.json()["venues"]
    return tuple(v[k] for k in ("minutos_esperados", "filas", "completos", "segundos", "fotos"))


UN_MIN, UN_S, UN_US = timedelta(minutes=1), timedelta(seconds=1), timedelta(microseconds=1)


@pytest.mark.parametrize(("d", "h", "nombre"), [
    (timedelta(0), timedelta(seconds=10), "hasta"),  # la peticion del hallazgo
    (UN_S, UN_MIN, "desde"), (-UN_S, UN_MIN, "desde"), (UN_US, UN_MIN, "desde"), (-UN_US, UN_MIN, "desde"),
    (timedelta(0), UN_MIN + UN_S, "hasta"), (timedelta(0), UN_MIN - UN_S, "hasta"),
    (timedelta(0), UN_MIN + UN_US, "hasta"), (timedelta(0), UN_MIN - UN_US, "hasta"),
    (UN_S, UN_MIN + UN_S, "desde"),  # un minuto de largo, pero corrido un segundo
])
async def test_un_extremo_fuera_del_minuto_es_el_mismo_422_que_en_la_cobertura_de_ordenes(pide, d, h, nombre):
    r, o = await pide(M + d, M + h), await pide(M + d, M + h, ORDENES)
    assert r.status_code == o.status_code == 422, r.text
    assert r.json() == o.json() == {"detail": f"{nombre} tiene que caer en un borde de vela (1 min, UTC)"}


async def test_minutos_enteros_dan_lo_que_daban(pide):
    assert cifras(await pide(M, M + UN_MIN)) == (1, 1, 1, 60, 12)
    assert cifras(await pide(M, M + 2 * UN_MIN)) == (2, 2, 1, 90, 18)
    assert cifras(await pide(M, M + 3 * UN_MIN)) == cifras(await pide(M, M + 3 * UN_MIN)) == (3, 3, 2, 150, 30)
    assert cifras(await pide(M - UN_MIN, M)) == (0, 0, 0, 0, 0)  # CAP-10: la serie nace en M; antes ese minuto se esperaba
    assert cifras(await pide(M, M + 4 * UN_MIN)) == (4, 3, 2, 150, 30)  # el minuto sin fila se espera y no se cuenta
    cinco_y_media = timezone(timedelta(hours=5, minutes=30))
    assert cifras(await pide(M.astimezone(cinco_y_media), M + UN_MIN)) == (1, 1, 1, 60, 12)


async def test_los_demas_rechazos_y_la_ventana_por_omision_no_cambian(pide):
    semana = timedelta(days=7)
    assert cifras(await pide(M, M + semana))[0] == 7 * 1440
    for desde, hasta, frase in ((M, M + semana + UN_MIN, "la ventana maxima es 7 dias"),
                                (M, M, "hasta tiene que ser posterior a desde"),
                                (M + UN_MIN, M, "hasta tiene que ser posterior a desde"),
                                (M, None, "falta hasta (ISO-8601 con zona)"),
                                (None, M, "falta desde (ISO-8601 con zona)"),
                                (iso(M).rstrip("Z"), M, "desde necesita zona horaria explicita")):
        r = await pide(desde, hasta)
        assert (r.status_code, r.json()) == (422, {"detail": frase})
    assert cifras(await pide(None, None))[0] == 60
