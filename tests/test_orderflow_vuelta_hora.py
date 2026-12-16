"""F2 · la copia diaria con tope de 4 h y la vuelta horaria de orderflow a la hora en punto (12-14; R1 el mismo dia).

(a) deploy/140 trae el drop-in 20-tope.conf de la copia, byte a byte el que el operador pone a mano en 140, y el
    manifiesto lo instala (K125 compara lo instalado con el).
(b) poda() con reloj falso, sin dormir: la primera vuelta a los 60 s del arranque y las demas a la hora en punto +
    ORDERFLOW_VUELTA_MARGEN_S; lo que dura una vuelta no corre la siguiente. Con main (sleep 60 / vuelta / sleep 3540)
    la fase la pone el arranque: 11:18:33, 12:18:33...
(R1) La vuelta solo suma y marca las horas cerradas hace mas de HORA_MARGEN (10 min): con el margen de 120 s la hora
    que cerro a HH:00 se marcaba en la vuelta siguiente, a los 62 min. El margen por omision es HORA_MARGEN + 60 s y
    Settings rechaza uno <= HORA_MARGEN. La marca se mide con poda() y suma_horas/suma_minutos reales en Postgres.
"""

from __future__ import annotations

import os
import time
import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace

import asyncpg
import pytest
from pydantic import ValidationError

from app import orderflow as of
from app.config import ORDERFLOW_HORA_MARGEN_S, Settings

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


def _reloj_falso(monkeypatch: pytest.MonkeyPatch, reloj: list[float], esperas: list[float], ajustes: object,
                 vuelta) -> None:
    """Un reloj que solo avanza al dormir (y en lo que la vuelta le sume); perf_counter sigue siendo el real."""

    async def duerme(s: float) -> None:
        esperas.append(s)
        reloj[0] += s

    monkeypatch.setattr(of, "time", SimpleNamespace(time=lambda: reloj[0], perf_counter=time.perf_counter))
    monkeypatch.setattr(of, "asyncio", SimpleNamespace(sleep=duerme))
    monkeypatch.setattr(of, "get_settings", lambda: ajustes)
    monkeypatch.setattr(of, "vuelta_horaria", vuelta)


async def _vueltas(monkeypatch: pytest.MonkeyPatch, margen: int, duraciones: list[float]) -> tuple[list[str], list[float]]:
    """Arranca poda() a las 10:17:33; devuelve la hora de inicio de cada vuelta y cada espera."""
    reloj = [_t("10:17:33")]
    inicios: list[str] = []
    esperas: list[float] = []

    async def vuelta(_pool, _own, _avisados, _salud=None) -> None:  # _salud: PR 6b (lote 3)
        inicios.append(_hora(reloj[0]))
        reloj[0] += duraciones[len(inicios) - 1]
        if len(inicios) == len(duraciones):
            raise _Basta

    _reloj_falso(monkeypatch, reloj, esperas, SimpleNamespace(ORDERFLOW_VUELTA_MARGEN_S=margen), vuelta)
    with pytest.raises(_Basta):
        await of.poda(None, None)
    return inicios, esperas


MARGEN = Settings().ORDERFLOW_VUELTA_MARGEN_S


async def test_b_la_vuelta_va_a_la_hora_en_punto_mas_el_margen(monkeypatch: pytest.MonkeyPatch) -> None:
    inicios, esperas = await _vueltas(monkeypatch, MARGEN, [2.0, 2.0, 2.0, 2.0])
    assert inicios == ["10:18:33", "11:11:00", "12:11:00", "13:11:00"]
    assert all(s > 0 for s in esperas)


async def test_b_una_vuelta_de_4_min_no_mueve_la_siguiente(monkeypatch: pytest.MonkeyPatch) -> None:
    inicios, _ = await _vueltas(monkeypatch, MARGEN, [240.0, 240.0, 240.0, 240.0])
    assert inicios == ["10:18:33", "11:11:00", "12:11:00", "13:11:00"]


async def test_b_una_vuelta_de_70_min_salta_a_la_hora_siguiente(monkeypatch: pytest.MonkeyPatch) -> None:
    # La de las 12:11 acaba a las 13:21, pasadas las 13:11: la siguiente es la de las 14:11, tras esperar.
    inicios, esperas = await _vueltas(monkeypatch, MARGEN, [2.0, 2.0, 4200.0, 2.0])
    assert inicios == ["10:18:33", "11:11:00", "12:11:00", "14:11:00"]
    assert round(esperas[-1]) == 50 * 60


async def test_b_con_margen_900_la_vuelta_va_a_las_y_cuarto(monkeypatch: pytest.MonkeyPatch) -> None:
    margen = Settings(ORDERFLOW_VUELTA_MARGEN_S=900).ORDERFLOW_VUELTA_MARGEN_S
    inicios, _ = await _vueltas(monkeypatch, margen, [2.0, 2.0, 2.0, 2.0])
    assert inicios == ["10:18:33", "11:15:00", "12:15:00", "13:15:00"]


def test_b_el_margen_por_omision_es_hora_margen_mas_60_s() -> None:
    assert of.HORA_MARGEN == timedelta(seconds=ORDERFLOW_HORA_MARGEN_S) == timedelta(minutes=10)
    assert Settings().ORDERFLOW_VUELTA_MARGEN_S == ORDERFLOW_HORA_MARGEN_S + 60 == 660


@pytest.mark.parametrize("margen", [0, 120, 599, 600])
def test_b_settings_rechaza_un_margen_que_no_pasa_de_hora_margen(margen: int) -> None:
    with pytest.raises(ValidationError, match="must be > HORA_MARGEN"):
        Settings(ORDERFLOW_VUELTA_MARGEN_S=margen)


# ------------------------------------------------------------------------------------ la marca, con base


@pytest.fixture
async def conn():
    dsn = os.environ.get("TEST_DATABASE_URL")
    if not dsn:
        pytest.skip("TEST_DATABASE_URL is not configured")
    esquema = f"vuelta_{uuid.uuid4().hex}"
    conexion = await asyncpg.connect(dsn)
    await conexion.execute(f'CREATE SCHEMA "{esquema}"')
    await conexion.execute(f'SET search_path TO "{esquema}", public')
    await conexion.execute("SET TIME ZONE 'UTC'")
    await conexion.execute((ROOT / "sql/schema.sql").read_text(encoding="utf-8"))
    try:
        yield conexion, esquema
    finally:
        await conexion.execute("SET search_path TO public")
        await conexion.execute(f'DROP SCHEMA IF EXISTS "{esquema}" CASCADE')
        await conexion.close()


class _Pool:
    def __init__(self, conexion) -> None:
        self._conexion = conexion

    def acquire(self):
        conexion = self._conexion

        class _A:
            async def __aenter__(self):
                return conexion

            async def __aexit__(self, *_exc) -> bool:
                return False

        return _A()


# La forma de la muestra de 140 (orderflow_celda, 6 h del 12-14): cada minuto de BTC trae los nueve venues con una
# mediana de 37 niveles de paso 1 (~20 mil filas por hora).
NIVELES_POR_MINUTO = 37


async def _cuatro_horas_de_btc(conexion, esquema: str, h0: datetime) -> None:
    filas = []
    for minuto in range(4 * 60):
        ts = h0 + timedelta(minutes=minuto)
        for j, venue in enumerate(of.VENUES_CELDA):
            for k in range(NIVELES_POR_MINUTO):
                nivel = Decimal(46600 + (minuto * 7 + j * 3) % 400 + k)
                cb, vb = Decimal(f"0.{(minuto + k) % 97 + 1:03d}"), Decimal(f"0.{(minuto + j + k) % 89 + 1:03d}")
                filas.append((ts, venue, "BTC", nivel, cb, vb, cb * nivel, vb * nivel, 1 + k % 9, 1 + j))
    await conexion.copy_records_to_table(
        "orderflow_celda", schema_name=esquema, records=filas,
        columns=["ts", "venue", "symbol", "nivel", "compra_base", "venta_base", "compra_usd", "venta_usd", "compras",
                 "ventas"])


async def _retraso_de_las_marcas(monkeypatch: pytest.MonkeyPatch, conexion, esquema: str, margen: int) -> dict:
    """poda() real con reloj falso; cada vuelta corre suma_horas y suma_minutos reales a la hora del reloj. Devuelve,
    por hora plantada, los minutos desde su cierre hasta la vuelta que dejo marcadas la hora (los nueve venues) y la
    del minuto."""
    h0 = datetime.now(UTC).replace(minute=0, second=0, microsecond=0) - timedelta(hours=2)  # particiones de ayer a +2
    horas = [h0 + timedelta(hours=k) for k in range(4)]
    await _cuatro_horas_de_btc(conexion, esquema, h0)
    reloj = [h0.timestamp() + 17 * 60 + 33]  # el arranque a las HH:17:33 de la primera hora
    retraso: dict[datetime, float] = {}
    vueltas: list[str] = []
    pool = _Pool(conexion)

    async def vuelta(_pool, own, _avisados, _salud=None) -> None:  # _salud: PR 6b (lote 3)
        vueltas.append(_hora(reloj[0]))
        ahora = datetime.fromtimestamp(reloj[0], UTC)
        await of.suma_horas(pool, own, of.HORAS_POR_VUELTA, ahora=ahora)
        await of.suma_minutos(pool, own, of.MINUTOS_POR_VUELTA, ahora=ahora)
        reloj[0] += 2.0
        for h in horas:
            hora = await conexion.fetchval("SELECT count(*) FROM orderflow_hora_hecha WHERE symbol='BTC' AND ts=$1", h)
            minuto = await conexion.fetchval(
                "SELECT count(*) FROM orderflow_minuto_hecha WHERE symbol='BTC' AND ts=$1 AND filas > 0", h)
            if h not in retraso and hora == len(of.VENUES_CELDA) and minuto == 1:
                retraso[h] = (reloj[0] - (h + timedelta(hours=1)).timestamp()) / 60
        if len(retraso) == len(horas) or len(vueltas) == 7:
            raise _Basta

    # Retenciones de 1 dia: la vuelta no rellena los 23-30 dias vacios que el esquema de prueba no tiene.
    ajustes = Settings().model_copy(update={
        "ORDERFLOW_VUELTA_MARGEN_S": margen, "ORDERFLOW_CELL_RETENTION_DAYS": 1, "ORDERFLOW_CELL_HOUR_RETENTION_DAYS": 1})
    _reloj_falso(monkeypatch, reloj, [], ajustes, vuelta)
    with pytest.raises(_Basta):
        await of.poda(None, None)
    return {h.strftime("%H:%M"): round(m, 1) for h, m in sorted(retraso.items())}


async def test_a_cada_hora_queda_marcada_a_12_min_de_su_cierre(conn, monkeypatch: pytest.MonkeyPatch) -> None:
    retraso = await _retraso_de_las_marcas(monkeypatch, *conn, MARGEN)
    assert len(retraso) == 4, retraso
    assert all(m <= 12 for m in retraso.values()), retraso
    assert set(retraso.values()) == {11.0}, retraso  # la vuelta de HH:11:00 + los 2 s del reloj falso


async def test_a_con_el_margen_de_120_s_la_marca_llega_a_los_62_min(conn, monkeypatch: pytest.MonkeyPatch) -> None:
    # Lo que la prueba de arriba tumba: 120 s es menor que HORA_MARGEN y cada hora espera a la vuelta siguiente.
    retraso = await _retraso_de_las_marcas(monkeypatch, *conn, 120)
    assert set(retraso.values()) == {62.0}, retraso
