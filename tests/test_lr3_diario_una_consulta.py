"""LR3 · /api/daily pregunta por los huecos de sus filas UNA vez (eran nueve) y contesta lo mismo.

Desde REV-3 hay otra, para toda la historia: que sesiones no entran en el orden de los percentiles.

La referencia es el camino de antes, escrito aqui con las funciones de la casa: enmascarar feed a feed con
mask_gapped_series_rows y declarar feed a feed con declared_gap_windows.
"""

from __future__ import annotations

import json
import random
from datetime import timedelta

import pytest
import test_l35_diario_mascara as l35
from fastapi.encoders import jsonable_encoder

from app import data_gaps
from app.config import WS_SYMBOL_MAP
from app.data_gaps import declared_gap_windows
from app.metrics import session_bounds
from app.rutas import comun, estructura

US = timedelta(microseconds=1)


async def feed_a_feed(conn, days: int) -> tuple[dict, list]:
    """(respuesta, declarados) como los daba L35-M: una mascara y una lista por feed."""
    def de(en_spot):
        return WS_SYMBOL_MAP[l35.SIMBOLO] if en_spot else l35.SIMBOLO

    async def enmascara(filas):
        for feed, bolsas, mercado, en_spot in data_gaps.HUECOS_DIARIO:
            campos = [c for c, fuentes in data_gaps.FUENTES_DIARIO.items() if feed in fuentes]
            await comun.mask_gapped_series_rows(
                conn, filas, bucket=timedelta(days=1), row_window=estructura._session_window, feed=feed, exchanges=bolsas,
                market=mercado, symbol=de(en_spot),
                value_keys=tuple(c for c in campos if c not in data_gaps.ACUMULADOS_DIARIO),
                cumulative_keys=tuple(c for c in campos if c in data_gaps.ACUMULADOS_DIARIO))

    r = await comun.daily_data(conn, l35.SIMBOLO, days, None, enmascara)
    ventanas = [estructura._session_window(f) for f in r["rows"]]
    declarados = []
    for feed, bolsas, mercado, en_spot in data_gaps.HUECOS_DIARIO:
        declarados += await declared_gap_windows(
            conn, feed=feed, exchanges=bolsas, market=mercado, symbol=de(en_spot),
            start=min(v[0] for v in ventanas), end=max(v[1] for v in ventanas))
    return r, declarados


def cuerpo(x) -> str:
    return json.dumps(jsonable_encoder(x), ensure_ascii=False)


class Cuenta:
    """La conexion, apuntando las consultas que tocan data_gap."""

    def __init__(self, conn):
        self.conn, self.vistas = conn, []

    def __getattr__(self, nombre):
        return getattr(self.conn, nombre)

    async def fetch(self, sql, *args):
        if "data_gap" in sql:
            self.vistas.append(sql)
        return await self.conn.fetch(sql, *args)


@pytest.mark.parametrize("semilla", range(12))
async def test_las_mismas_filas_y_los_mismos_huecos_byte_a_byte(semilla) -> None:
    """Bordes exactos, anidados, empates entre bolsas, recuperados, de otro feed o de otro simbolo, en desorden."""
    azar = random.Random(semilla)
    async with l35.base() as conn:
        await l35.siembra(conn)
        puestos = set()
        for _ in range(azar.randrange(1, 14)):
            a, z = session_bounds(azar.choice(l35.SESIONES))
            i = a + timedelta(minutes=azar.randrange(1400))
            tramo = azar.choice([(a - l35.MINUTO, a), (a - l35.MINUTO, a + US), (z, z + l35.MINUTO), (z - US, z),
                                 (i, i + timedelta(minutes=azar.choice([1, 60, 3000])))])
            feed, _, mercado, en_spot = azar.choice(data_gaps.HUECOS_DIARIO)
            estado = azar.choice(["unresolved", "unrecoverable", "recovered"])
            for bolsa in azar.sample(["binance", "bybit", "combined"], azar.choice([1, 3])):
                de = azar.choice([feed, feed, "liquidations"])
                simbolo = "BTC" if en_spot else azar.choice([l35.SIMBOLO, l35.SIMBOLO, "ETHUSDT_PERP.A"])
                if (tramo, de, bolsa, mercado, simbolo) not in puestos:  # data_gap no guarda dos veces el mismo
                    puestos.add((tramo, de, bolsa, mercado, simbolo))
                    await l35.hueco(conn, *tramo, feed=de, exchange=bolsa, market=mercado, symbol=simbolo, status=estado)
        for dias in (2, 4, 60):
            r = await l35.pide(conn, dias)
            esperado, declarados = await feed_a_feed(conn, dias)
            huecos = r.pop("data_gaps")
            assert cuerpo(huecos["declared"]) == cuerpo(declarados)
            assert huecos["status"] == ("declared" if declarados else "clean")
            # la nota lleva detras que sesiones no cuentan en la lectura de 90 (LR7-R); lo de antes no se mueve
            nota, _, falta = r["coverage_note"].partition(" De las ")
            assert not falta or "en la lectura de 90 sesiones no cuentan todas" in falta
            assert cuerpo({**r, "coverage_note": nota}) == cuerpo(esperado)


async def test_una_consulta_por_las_filas_otra_por_la_historia_y_ninguna_sin_sesiones() -> None:
    async with l35.base() as conn:
        cuenta = Cuenta(conn)
        r = await l35.pide(cuenta, 60)
        assert (r["rows"], r["data_gaps"]["status"], r["data_gaps"]["declared"]) == ([], "no_data", [])
        assert not cuenta.vistas
        await l35.siembra(conn)
        await l35.hueco(conn, *l35.dentro(l35.ULTIMA))
        r = await l35.pide(cuenta, 60)
        assert r["data_gaps"]["status"] == "declared" and l35.fila(r, l35.ULTIMA)["price_close"] is None
        assert len(cuenta.vistas) == 2  # la de las filas servidas y la de los percentiles (REV-3), sea cual sea `days`


async def test_repetida_y_con_el_hueco_que_se_cierra_entre_dos_peticiones() -> None:
    async with l35.base() as conn:
        await l35.siembra(conn)
        limpia = await l35.pide(conn)
        await l35.hueco(conn, *l35.dentro(l35.ULTIMA), feed="funding_rate")
        for _ in range(2):
            r = await l35.pide(conn)
            assert l35.fila(r, l35.ULTIMA)["fr_avg"] is None
            assert [h["feed"] for h in r["data_gaps"]["declared"]] == ["funding_rate"]
        await conn.execute("UPDATE data_gap SET status='recovered', resolved_at=now(), recovered_at=now()")
        assert cuerpo(await l35.pide(conn)) == cuerpo(limpia)
