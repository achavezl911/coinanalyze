"""L44 (Z2-17): una interrupcion de mas de HUECO_S que empieza y acaba entre dos cortes tambien es un hueco.

El corte de cada 5 s solo mira la edad de la muestra que hay: 22 s sin leer que acaban justo antes de un corte no
dejaban fila en data_gap. Ahora se mide la distancia entre RECEPCIONES cuando la muestra nueva sustituye a la anterior.
"""

from __future__ import annotations

import os
from contextlib import asynccontextmanager
from datetime import UTC, datetime

import asyncpg
import pytest

from app import derivados as d

T = 1_790_000_000.0
V, A = "binance_usdm", "BTC"


class Banco:
    """Un colector con una respuesta plantada por llamada: el reloj del exchange y el de recepcion por separado."""

    def __init__(self, inicio: float = T) -> None:
        self.col = d.Colector(None, inicio)  # type: ignore[arg-type]
        self.ts = 0.0
        self.falla = False
        self.col._json = self._json  # type: ignore[method-assign]

    async def _json(self, url, params):
        if self.falla:
            raise ValueError("sin datos")
        return {"symbol": "BTCUSDT", "time": int(self.ts * 1000), "openInterest": "1", "markPrice": "100",
                "indexPrice": "100", "lastFundingRate": "0.0001", "nextFundingTime": int((T + 3600) * 1000)}

    async def llega(self, *instantes: float, ts: float | None = None) -> None:
        for t in instantes:
            self.ts, self.falla = (t if ts is None else ts), False
            await self.col._uno(V, A, lambda t=t: t)

    async def fallo(self, t: float) -> None:
        self.falla = True
        await self.col._uno(V, A, lambda: t)

    def btc(self) -> dict[float, float]:
        """{desde: hasta} de los huecos de la serie."""
        return {k[2]: h[0] for k, h in self.col.huecos.items() if k[:2] == (V, A)}


async def test_regresion_z2_17_veintidos_segundos_entre_dos_cortes():
    b = Banco()
    for s in range(23):
        if s % d.SONDEO_S[V] == 0:
            await (b.fallo(T + s) if 0 < s < 22 else b.llega(T + s))
        if s % d.FILA_S == 2:
            b.col.corte(T + s + 0.5)
    assert b.col.series[V, A].fallos == 10
    assert b.btc() == {T: T + 22}
    assert b.col.huecos[(V, A, T)][1:] == ("source_failure",
                                           "derivados: binance_usdm BTC sin muestra nueva (ValueError: sin datos)")


@pytest.mark.parametrize(("segundos", "hueco"), [(2.0, False), (19.9, False), (20.0, False), (20.1, True)])
async def test_umbral_entre_recepciones(segundos, hueco):
    b = Banco()
    await b.llega(T, T + segundos)
    assert b.btc() == ({T: T + segundos} if hueco else {})


async def test_dos_huecos_entre_dos_cortes():
    b = Banco()
    await b.llega(T, T + 21, T + 23, T + 48)
    b.col.corte(T + 48.5)
    assert b.btc() == {T: T + 21, T + 23: T + 48}


async def test_hueco_abierto_por_un_corte_y_otro_antes_del_siguiente():
    b = Banco()
    await b.llega(T)
    b.col.corte(T + 22.5)
    assert b.btc() == {T: T + 22.5}
    await b.llega(T + 24, T + 50)
    b.col.corte(T + 52.5)
    assert b.btc() == {T: T + 24, T + 24: T + 50}


async def test_una_respuesta_mas_vieja_rechazada_no_es_una_recepcion():
    b = Banco()
    await b.llega(T)
    await b.llega(T + 11, ts=T - 5)  # mas vieja que la que ya hay: no entra
    assert b.col.series[V, A].muestra.recibido == T
    await b.llega(T + 22)
    assert b.btc() == {T: T + 22}  # con la rechazada contada serian dos tramos de 11 s y ningun hueco


async def test_la_primera_muestra_se_mide_desde_el_arranque_como_en_el_corte():
    pronto, tarde = Banco(), Banco()
    await pronto.llega(T + 2)
    await tarde.llega(T + 22)
    assert pronto.btc() == {} and tarde.btc() == {T: T + 22}


# --------------------------------------------------------------------------------------------- con base
class Pool:
    def __init__(self, conn) -> None:
        self.conn = conn

    @asynccontextmanager
    async def acquire(self, timeout=None):
        yield self.conn


@pytest.fixture
async def base():
    if not os.environ.get("TEST_DATABASE_URL"):
        pytest.skip("TEST_DATABASE_URL is not configured")
    conn = await asyncpg.connect(os.environ["TEST_DATABASE_URL"])
    tx = conn.transaction()
    await tx.start()
    try:
        yield conn
    finally:
        await tx.rollback()
        await conn.close()


async def _filas(conn, t0: float) -> list[tuple]:
    filas = await conn.fetch(
        "SELECT evidence_type, start_ts, end_ts FROM data_gap WHERE feed = 'derivados' AND exchange = $1 AND symbol = $2"
        " ORDER BY start_ts, id", V, A)
    return [(f["evidence_type"], f["start_ts"].timestamp() - t0, f["end_ts"].timestamp() - t0) for f in filas]


def _hace(segundos: int) -> float:
    return float(int(datetime.now(UTC).timestamp()) - segundos)


async def test_empieza_antes_de_un_corte_y_acaba_despues_una_fila_con_sus_bordes(base):
    t0 = _hace(300)
    b = Banco(t0)
    await b.llega(t0)
    b.col.corte(t0 + 22.5)
    await d.escribe(Pool(base), None, b.col)
    assert await _filas(base, t0) == [("source_failure", 0, 22.5)]
    # Vuelve en 24; antes del corte siguiente llega otra muestra, que ya no es del hueco.
    await b.llega(t0 + 24, t0 + 26)
    b.col.corte(t0 + 27.5)
    await d.escribe(Pool(base), None, b.col)
    b.col.corte(t0 + 32.5)
    await d.escribe(Pool(base), None, b.col)
    assert await _filas(base, t0) == [("source_failure", 0, 24)]


async def test_reinicio_ni_repite_el_hueco_ni_lo_mezcla_con_la_parada(base):
    t0 = _hace(300)
    b = Banco(t0)
    await b.llega(t0, t0 + 22)
    b.col.corte(t0 + 22.5)
    await d.escribe(Pool(base), None, b.col)
    # Arranca otro colector 60 s despues: la parada la declara el arranque, no la primera muestra.
    inicio = t0 + 82
    assert await d.declara_parada_anterior(Pool(base), None, inicio) == 1
    nuevo = Banco(inicio)
    await nuevo.llega(inicio + 2, inicio + 4)
    nuevo.col.corte(inicio + 4.5)
    await d.escribe(Pool(base), None, nuevo.col)
    assert await _filas(base, t0) == [("source_failure", 0, 22), ("collector_outage", 22, 82)]
