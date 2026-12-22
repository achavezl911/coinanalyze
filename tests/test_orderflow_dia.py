"""L3 y L3b · La hija de la cinta y lo que falta del dia cerrado en UTC. La regla del volumen, sus limites y la espera
estan en test_orderflow_volumen.py."""

import asyncio
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest
from test_orderflow_tamano import (
    DIA,
    DOMINGO,
    HORA,
    LUNES,
    LUNES2,
    _cinta,
    _escucha,
    _otra_conexion,
    _Pool,
    _suma_celdas,
    _velas,
)
from test_orderflow_tamano import conn as conn

from app import orderflow as of

PASO = LUNES2 + timedelta(minutes=11)
SPOT = next(v for v in of.VENUES_CELDA if v in of.VENUES_SPOT)


async def _marca(conn, dia=DOMINGO):
    fila = await conn.fetchrow("SELECT filas, perdida FROM orderflow_tamano_hecha WHERE symbol='BTC' AND dia=$1",
                               dia.date())
    return tuple(fila) if fila else None


async def _hueco(conn, inicio, fin):
    for v in of.VENUES_CELDA:
        await of.declara_hueco(conn, v, "BTC", int(inicio.timestamp()), int(fin.timestamp()),
                               "collector_outage", "sin servicio")


async def test_n1_primera_operacion_a_los_tres_ms(conn):
    await _cinta(conn, [(DOMINGO + timedelta(milliseconds=3), SPOT, "BTC", "65536", True)])
    await _escucha(conn, DOMINGO, LUNES2)
    hechos = await of.suma_tamanos(_Pool(conn), None, 3, PASO)
    assert await _marca(conn) == (1, False)
    assert [(s, d, n) for s, d, _, n in hechos] == [("BTC", DOMINGO.date(), 1)]
    assert await conn.fetchval("SELECT sum(usd) FROM orderflow_tamano") == Decimal(65536)


async def test_no_calibrar_con_seis_dias_y_un_domingo_sin_cinta(conn):
    """Z2-16 · Seis marcas buenas y cinta a ambos lados del domingo sin servicio."""
    lunes = datetime(2026, 12, 14, tzinfo=UTC)
    domingo = lunes - DIA
    for i in range(2, 8):
        dia = lunes.date() - i * DIA
        await conn.execute(of.INSERTA_TAMANO_SQL, dia, "BTC", [SPOT], [True], [32], [1], [65536])
        await conn.execute(of.MARCA_TAMANO_SQL, "BTC", dia, 1)
    await conn.execute("SELECT ensure_temporal_partitions($1,1,1)", domingo)
    await _cinta(conn, [(t, SPOT, "BTC", "65536", True)
                        for t in (domingo - timedelta(minutes=1), lunes + timedelta(minutes=1))])
    await _hueco(conn, domingo, lunes)
    pool = _Pool(conn)
    ahora = lunes + timedelta(minutes=15)
    await of.suma_tamanos(pool, None, 3, ahora)
    await of.recalcula_umbrales(pool, None, ahora)
    marca = await _marca(conn, domingo)
    umbral = await conn.fetchrow("""SELECT dias,usd FROM orderflow_umbral WHERE symbol='BTC'
                               AND tipo='spot' AND nivel='grande' AND desde=$1 AND calibrada""", lunes)
    assert umbral is None, (marca, umbral)
    assert marca == (None, True)


async def test_dia_sin_filas_con_hueco_declarado(conn):
    await _hueco(conn, DOMINGO, LUNES2)
    assert await of.suma_tamanos(_Pool(conn), None, 3, PASO) == []
    assert await _marca(conn) == (None, True)
    assert not await conn.fetchval("SELECT EXISTS (SELECT FROM orderflow_tamano)")


async def test_la_operacion_de_medianoche_no_sustituye_a_la_cobertura(conn):
    await _cinta(conn, [(DOMINGO, SPOT, "BTC", "10", True)])
    await _suma_celdas(conn, DOMINGO, LUNES2)
    await _velas(conn, DOMINGO, LUNES2)
    assert not await conn.fetchval("SELECT EXISTS (SELECT FROM orderflow_cobertura)")
    await of.suma_tamanos(_Pool(conn), None, 3, PASO)
    assert await _marca(conn) == (None, True)
    assert not await conn.fetchval("SELECT EXISTS (SELECT FROM orderflow_tamano)")


@pytest.mark.parametrize(("segundos", "esperada"), [(60, (1, False)), (59, (None, True))])
async def test_un_venue_con_8640_u_8641_segundos_perdidos(conn, segundos, esperada):
    """Con todos los minutos iguales, 144 de los 1440 son el 10 % justo de ese venue; un segundo mas ya no vale."""
    await _cinta(conn, [(DOMINGO, SPOT, "BTC", "10", True)])
    await _escucha(conn, DOMINGO, LUNES2)
    borde = DOMINGO + timedelta(minutes=144)
    venue = of.VENUES_CELDA[-1]
    await conn.execute("DELETE FROM orderflow_cobertura WHERE venue=$1 AND ts < $2", venue, borde)
    await conn.execute("UPDATE orderflow_cobertura SET segundos=$3 WHERE venue=$1 AND ts=$2", venue, borde, segundos)
    await _escucha(conn, LUNES2, PASO)  # El lunes no compensa ese segundo.
    await of.suma_tamanos(_Pool(conn), None, 3, PASO)
    assert await _marca(conn) == esperada
    assert await conn.fetchval("SELECT count(*) FROM orderflow_tamano") == (1 if segundos == 60 else 0)


async def test_arranque_a_media_manana(conn):
    """Las diez primeras horas no las sumara nadie: el dia espera su plazo y acaba perdido."""
    inicio = DOMINGO + 10 * HORA
    await _cinta(conn, [(inicio, SPOT, "BTC", "10", True)])
    await _escucha(conn, inicio, LUNES2)
    assert await of.suma_tamanos(_Pool(conn), None, 3, PASO) == []
    assert await _marca(conn) is None
    assert await of.suma_tamanos(_Pool(conn), None, 3, LUNES2 + 2 * DIA) == []
    assert await _marca(conn) == (None, True)


@pytest.mark.parametrize("ajuste", ["ORDERFLOW_DIA_FALTA_TIPO_MAX", "ORDERFLOW_DIA_FALTA_VENUE_MAX"])
async def test_limites_configurables_sin_redondear_un_segundo(conn, monkeypatch, ajuste):
    await _cinta(conn, [(DOMINGO, SPOT, "BTC", "10", True)])
    await _escucha(conn, DOMINGO, LUNES2)
    await conn.execute("UPDATE orderflow_cobertura SET segundos=59 WHERE ts=$1 AND venue=$2", DOMINGO, SPOT)
    ajustes = of.get_settings().model_copy(update={ajuste: Decimal("0.00001")})
    monkeypatch.setattr(of, "get_settings", lambda: ajustes)
    # 1 segundo de 86.400 son 1,157 cienmilesimas.
    assert await of.suma_tamanos(_Pool(conn), None, 3, PASO) == []
    assert await _marca(conn) == (None, True)


async def test_fuera_de_retencion_no_interpreta_minutos_podados_como_corte(conn, caplog):
    await _cinta(conn, [(DOMINGO, SPOT, "BTC", "10", True)])
    await _escucha(conn, DOMINGO, LUNES2)
    ahora = DOMINGO + of.get_settings().ORDERFLOW_CELL_RETENTION_DAYS * DIA + HORA
    await conn.execute("DELETE FROM orderflow_cobertura WHERE ts < $1 AND segundos=60", DOMINGO + HORA)
    assert await of.suma_tamanos(_Pool(conn), None, 3, ahora) == []
    assert await _marca(conn) is None
    assert "orderflow_tamano_fuera_retencion symbol=BTC dia=2026-12-20" in caplog.text


async def test_falta_un_venue_entero(conn):
    await _cinta(conn, [(DOMINGO, SPOT, "BTC", "10", True)])
    await _escucha(conn, DOMINGO, LUNES2)
    await conn.execute("DELETE FROM orderflow_cobertura WHERE venue=$1", of.VENUES_CELDA[-1])
    assert await of.suma_tamanos(_Pool(conn), None, 3, PASO) == []
    assert await _marca(conn) == (None, True)


async def test_hija_podada_entre_dos_dias_con_cinta(conn):
    sabado = DOMINGO - DIA
    await _cinta(conn, [(d, SPOT, "BTC", "10", True) for d in (sabado, DOMINGO, LUNES2)])
    await _escucha(conn, sabado, LUNES2)
    await of.tira_hija(conn, "orderflow_cinta", DOMINGO.date())
    await of.suma_tamanos(_Pool(conn), None, 3, PASO)
    assert await _marca(conn, sabado) == (1, False)
    assert await _marca(conn) == (None, True)


async def test_cambio_de_hija_entre_la_seleccion_y_la_marca(conn, monkeypatch):
    await _cinta(conn, [(DOMINGO, SPOT, "BTC", "10", True)])
    await _escucha(conn, DOMINGO, LUNES2)
    suma = of._tamano_dia

    async def reemplaza(*args):
        await of.tira_hija(conn, "orderflow_cinta", DOMINGO.date())
        await conn.execute("SELECT ensure_temporal_partitions($1,0,0)", DOMINGO)
        await _cinta(conn, [(DOMINGO, SPOT, "BTC", "20", True)])
        return await suma(*args)

    with monkeypatch.context() as poda:
        poda.setattr(of, "_tamano_dia", reemplaza)
        assert await of.suma_tamanos(_Pool(conn), None, 3, PASO) == []
    assert await _marca(conn) is None
    assert not await conn.fetchval("SELECT EXISTS (SELECT FROM orderflow_tamano)")
    assert len(await of.suma_tamanos(_Pool(conn), None, 3, PASO)) == 1
    assert await conn.fetchval("SELECT sum(usd) FROM orderflow_tamano") == 20


async def test_domingo_tardio_el_lunes_sin_mirar_adelante(conn):
    pool = _Pool(conn)
    for i in range(6):
        dia = (LUNES + i * DIA).date()
        await conn.execute(of.INSERTA_TAMANO_SQL, dia, "BTC", [SPOT], [True], [32], [1], [65536])
        await conn.execute(of.MARCA_TAMANO_SQL, "BTC", dia, 1)
    await _escucha(conn, DOMINGO, LUNES2)
    await _cinta(conn, [(LUNES2, SPOT, "BTC", "1000000", True),
                        (LUNES2 - timedelta(microseconds=1), SPOT, "BTC", "65536", True),
                        (DOMINGO + timedelta(milliseconds=3), SPOT, "BTC", "65536", True)])
    antes = LUNES2 + of.HORA_MARGEN - timedelta(seconds=1)
    assert await of.suma_tamanos(pool, None, 3, antes) == []
    assert await _marca(conn) is None
    assert ("BTC", "-", "-", "pocos_dias", None, 6) in await of.recalcula_umbrales(pool, None, antes)
    tarde = LUNES2 + 8 * HORA
    await of.suma_tamanos(pool, None, 3, tarde)
    assert await _marca(conn) == (1, False)
    assert await _marca(conn, LUNES2) is None
    assert await conn.fetchval("SELECT sum(usd) FROM orderflow_tamano WHERE dia=$1", DOMINGO.date()) == 131072
    assert ("BTC", "spot", "grande", "nuevo", 32, 7) in await of.recalcula_umbrales(pool, None, tarde)


async def test_dos_vueltas_una_sola_suma(conn):
    await _cinta(conn, [(DOMINGO, SPOT, "BTC", "20", True)])
    await _escucha(conn, DOMINGO, LUNES2)
    otra = await _otra_conexion(conn)
    try:
        vueltas = await asyncio.gather(*(of.suma_tamanos(_Pool(c), None, 3, PASO) for c in (conn, otra)))
    finally:
        await otra.close()
    assert sum(map(len, vueltas)) == 1
    assert await _marca(conn) == (1, False)
    assert await conn.fetchval("SELECT sum(usd) FROM orderflow_tamano") == 20


async def test_fallo_al_marcar_revierte_el_histograma_y_reintenta(conn, monkeypatch):
    await _cinta(conn, [(DOMINGO, SPOT, "BTC", "20", True)])
    await _escucha(conn, DOMINGO, LUNES2)
    pool = _Pool(conn)
    with monkeypatch.context() as fallo:
        fallo.setattr(of, "MARCA_TAMANO_SQL", of.MARCA_TAMANO_SQL + " RETURNING 1 / (filas - filas)")
        assert await of.suma_tamanos(pool, None, 3, PASO) == []
    assert await _marca(conn) is None
    assert not await conn.fetchval("SELECT EXISTS (SELECT FROM orderflow_tamano)")
    assert len(await of.suma_tamanos(pool, None, 3, PASO)) == 1
    assert await _marca(conn) == (1, False)
    assert await conn.fetchval("SELECT sum(usd) FROM orderflow_tamano") == 20


async def test_semana_con_tres_horas_de_corte_no_escribe_umbral(conn):
    pool = _Pool(conn)
    antes = await conn.fetch("SELECT * FROM orderflow_umbral ORDER BY symbol, tipo, nivel, desde")
    await _cinta(conn, [(LUNES + i * DIA, SPOT, "BTC", "65536", True) for i in range(7)])
    await _escucha(conn, LUNES, LUNES2)
    sabado = DOMINGO - DIA
    inicio, fin = sabado + 8 * HORA, sabado + 11 * HORA
    await conn.execute("DELETE FROM orderflow_cobertura WHERE ts >= $1 AND ts < $2", inicio, fin)
    await _hueco(conn, inicio, fin)
    assert await conn.fetchval("SELECT count(*) FROM orderflow_cobertura WHERE ts >= $1 AND ts < $2",
                               sabado, DOMINGO) == 11340
    hechos = await of.suma_tamanos(pool, None, 7, PASO)
    out = await of.recalcula_umbrales(pool, None, PASO)
    assert ("BTC", "-", "-", "pocos_dias", None, 6) in out
    assert len(hechos) == 6
    assert await _marca(conn, sabado) == (None, True)
    assert not await conn.fetchval("SELECT EXISTS (SELECT FROM orderflow_tamano WHERE dia=$1)", sabado.date())
    assert await conn.fetch("SELECT * FROM orderflow_umbral ORDER BY symbol, tipo, nivel, desde") == antes
