"""Z5-01 (L52) · tools/archivo/restaura.sh comprueba fechas y recuento DENTRO de la transaccion: lo que no cuadra no se
confirma y la base destino queda identica (filas, particiones y secuencias). Lo mismo con --mes y sus versiones."""

from __future__ import annotations

import asyncio
import gzip
import os
from datetime import timedelta

import pytest

from tests.restaura_banco import HORA, MANIFIESTO, MES, abre, fila_man, fila_oi

pytestmark = pytest.mark.skipif(not os.getenv("TEST_DATABASE_URL"), reason="TEST_DATABASE_URL")
MICRO = timedelta(microseconds=1)
HORA_1 = timedelta(hours=1)


@pytest.fixture
async def banco(tmp_path):
    b, cierra = await abre(tmp_path, ("oi_bybit", "libro_honda", MANIFIESTO, "signal_observation", "signal_replay_frame"))
    try:
        await b.conn.execute(f"INSERT INTO {b.esquema}.oi_bybit VALUES ($1, 'YA', '5min', 1, 1, 1, 1)", HORA)
        yield b
    finally:
        await cierra()


async def test_z5_01_fallo_de_tramo_revierte_la_carga(banco):
    # El nombre apunta a octubre, pero los datos pertenecen a noviembre.
    f = banco.fichero(MANIFIESTO, MES, [fila_man(1, MES + timedelta(days=32))])
    r = banco.corre(f)
    assert r.returncode != 0, r.stderr
    assert await banco.cuantas(MANIFIESTO) == 0


@pytest.mark.parametrize("donde", [0, 3, 6])
@pytest.mark.parametrize("fuera", [HORA - MICRO, HORA + HORA_1], ids=["un-micro-antes", "el-fin-exacto"])
async def test_una_fila_de_otra_hora_no_deja_entrar_ninguna(banco, donde, fuera):
    filas = [fila_oi(n, HORA + n * timedelta(minutes=5)) for n in range(7)]
    filas[donde] = fila_oi(donde, fuera)
    antes = await banco.huella()
    r = banco.corre(banco.fichero("oi_bybit", HORA, filas))
    assert r.returncode == 1 and r.stdout == "", r.stdout
    assert "entraron 6 filas en el tramo y se esperaban 7" in r.stderr and "no se confirmo nada" in r.stderr, r.stderr
    assert await banco.huella() == antes


@pytest.mark.parametrize("donde", [0, 3, 6])
@pytest.mark.parametrize("fuera", [MES - MICRO, MES + timedelta(days=31)], ids=["un-micro-antes", "el-fin-exacto"])
async def test_mes_una_fila_de_otro_mes_no_deja_entrar_ninguna(banco, donde, fuera):
    filas = [fila_man(n + 1, MES + timedelta(days=n)) for n in range(7)]
    filas[donde] = fila_man(donde + 1, fuera)
    antes = await banco.huella()
    r = banco.corre(banco.fichero(MANIFIESTO, MES, filas), mes=True)
    assert r.returncode == 1 and r.stdout == "", r.stdout
    assert "v1: 6 de 7 filas son del tramo" in r.stderr, r.stderr
    assert await banco.huella() == antes


async def test_los_bordes_del_tramo_entran(banco):
    r = banco.corre(banco.fichero("oi_bybit", HORA, [fila_oi(1, HORA), fila_oi(2, HORA + HORA_1 - MICRO)]))
    assert r.returncode == 0, r.stderr
    assert r.stdout == ("restaurada oi_bybit 2026-10-05T07:00:00Z v1: 2 filas, 2 nuevas "
                        "(el tramo de 1 hour tenia 1 en la base y ahora 3)\n")
    filas = [fila_man(1, MES), fila_man(2, MES + timedelta(days=31) - MICRO)]
    r = banco.corre(banco.fichero(MANIFIESTO, MES, filas), mes=True)
    assert r.returncode == 0 and "2 filas, 2 nuevas (el tramo de 1 month tenia 0" in r.stdout, r.stdout + r.stderr


async def test_filas_en_otro_orden_dan_lo_mismo(banco):
    filas = [fila_oi(n, HORA + n * timedelta(minutes=5)) for n in (5, 0, 9, 2)]
    r = banco.corre(banco.fichero("oi_bybit", HORA, filas))
    assert r.returncode == 0 and "4 filas, 4 nuevas" in r.stdout, r.stderr
    assert await banco.cuantas("oi_bybit") == 5


async def test_particion_que_faltaba_no_queda_creada_si_la_carga_se_rechaza(banco):
    cols = ("ts", "venue", "symbol", "ts_libro", "fuente", "paso", "cubo", "precio", "vivo_compra", "vivo_venta",
            "compra_nivel", "compras", "venta_nivel", "ventas", "alcance_compra", "alcance_venta", "bytes_red")
    fijas = await banco.conn.fetch("""SELECT attname::text FROM pg_attribute WHERE attrelid = 'public.libro_honda'::regclass
                                      AND attnum > 0 AND NOT attisdropped ORDER BY attnum""")
    assert [r[0] for r in fijas] == list(cols)

    def fila(t):
        return f"{t:%Y-%m-%d %H:%M:%S}+00\tokx_swap\tBTC\t{t:%Y-%m-%d %H:%M:%S}+00\tf\t10\t0.1\t100\t90\t110\t89\t{{1}}\t111\t{{1}}\t50\t150\t9"

    antes = await banco.huella()
    # el mismo dia, otra hora: la particion que crea la carga la admite, y solo el recuento del tramo la rechaza
    r = banco.corre(banco.fichero("libro_honda", HORA, [fila(HORA), fila(HORA + HORA_1)]))
    assert r.returncode != 0 and "entraron 1 filas" in r.stderr, r.stderr
    assert await banco.huella() == antes and not [k for k in antes if k.startswith("libro_honda_p2")]
    r = banco.corre(banco.fichero("libro_honda", HORA, [fila(HORA), fila(HORA + timedelta(minutes=1))]))
    assert r.returncode == 0, r.stderr
    assert "libro_honda_p20261005" in await banco.huella()


# ---- ausente y repetido ----
async def test_fichero_ausente_vacio_o_cortado_no_cambia_nada(banco):
    antes = await banco.huella()
    falta = banco.tmp / "oi_bybit-20261005T07Z.tsv.gz"
    assert banco.corre(falta).returncode != 0
    bueno = banco.fichero("oi_bybit", HORA, [fila_oi(n, HORA) for n in range(50)])
    bueno.write_bytes(bueno.read_bytes()[:-9])
    assert banco.corre(bueno).returncode != 0
    r = banco.corre(banco.fichero("oi_bybit", HORA, []))  # una hora vacia es legitima: 0 filas, y lo dice
    assert r.returncode == 0 and "0 filas, 0 nuevas (el tramo de 1 hour tenia 1 en la base y ahora 1)" in r.stdout
    assert await banco.huella() == antes


async def test_repetida_la_hora_se_rechaza_entera_y_el_mes_no_anade_nada(banco):
    f = banco.fichero("oi_bybit", HORA, [fila_oi(n, HORA) for n in range(3)])
    assert banco.corre(f).returncode == 0
    g = banco.fichero(MANIFIESTO, MES, [fila_man(n, MES) for n in (1, 2)])
    assert banco.corre(g, mes=True).returncode == 0
    antes = await banco.huella()
    assert banco.corre(f).returncode != 0
    r = banco.corre(g, mes=True)
    assert r.returncode == 0 and "2 filas, 0 nuevas (el tramo de 1 month tenia 2 en la base y ahora 2)" in r.stdout, r.stderr
    assert await banco.huella() == antes


# ---- --mes con versiones ----
async def test_mes_si_falla_la_version_vieja_tampoco_queda_la_nueva(banco):
    f = banco.fichero(MANIFIESTO, MES, [fila_man(1, MES), fila_man(3, MES + timedelta(days=40))])
    banco.fichero(MANIFIESTO, MES, [fila_man(2, MES)], version=2)
    antes = await banco.huella()
    r = banco.corre(f, mes=True)
    assert r.returncode != 0 and "v1: 1 de 2 filas son del tramo" in r.stderr and r.stdout == "", r.stdout + r.stderr
    assert await banco.huella() == antes


async def test_mes_una_fila_de_otro_mes_cuya_clave_ya_estaba_tambien_se_rechaza(banco):
    banco.fichero(MANIFIESTO, MES, [fila_man(1, MES), fila_man(2, MES)], version=2)
    f = banco.fichero(MANIFIESTO, MES, [fila_man(1, MES), fila_man(2, MES + timedelta(days=40))])
    r = banco.corre(f, mes=True)
    assert r.returncode != 0 and await banco.cuantas(MANIFIESTO) == 0, r.stdout


async def test_mes_con_dos_versiones_buenas_gana_la_nueva(banco):
    f = banco.fichero(MANIFIESTO, MES, [fila_man(1, MES), fila_man(2, MES)])
    banco.fichero(MANIFIESTO, MES, [fila_man(2, MES, "nuevo")], version=2)
    r = banco.corre(f, mes=True)
    assert r.returncode == 0, r.stderr
    assert r.stdout == (f"restaurada {MANIFIESTO} 2026-10-01T00:00:00Z v2: 1 filas, 1 nuevas (el tramo de 1 month tenia 0 en la base y ahora 1)\n"
                        f"restaurada {MANIFIESTO} 2026-10-01T00:00:00Z v1: 2 filas, 1 nuevas (el tramo de 1 month tenia 1 en la base y ahora 2)\n")
    assert await banco.conn.fetchval(f"SELECT manifest_name FROM {banco.esquema}.{MANIFIESTO} WHERE manifest_id = 2") == "nuevo"


async def test_hija_cuya_observacion_es_de_otro_mes_se_rechaza(banco):
    """La fecha de una hija de signal_* es la de su observacion, no una columna suya."""
    for oid, t in ((1, MES), (2, MES + timedelta(days=31))):
        await banco.conn.execute(f"""
            INSERT INTO {banco.esquema}.signal_observation OVERRIDING SYSTEM VALUE
            SELECT (jsonb_populate_record(NULL::public.signal_observation, jsonb_build_object(
                'observation_id', $1::bigint, 'observed_at', $2::timestamptz, 'observed_minute', $2::timestamptz,
                'symbol', 'BTCUSDT_PERP.A', 'signal_family', 'scalp', 'is_periodic', false, 'is_transition', true,
                'logic_version', 'v1', 'evidence_version', 1, 'sampling_version', 1, 'decision_status', 'not_evaluable',
                'direction', 'unavailable', 'actionable', false, 'state', 'test', 'confidence', 'media', 'reason', 'test',
                'long_score', 0, 'short_score', 0, 'evidence_coverage_pct', 0, 'collector_shard_index', 0,
                'collector_shard_count', 1, 'decision_fingerprint', repeat('a', 64), 'evidence', '{{}}'::jsonb,
                'created_at', $2::timestamptz))).*""", oid, t)

    def trama(n, oid):
        return f"{n}\t{oid}\t1\t2026-10-02 00:00:00+00\t{'a' * 64}\t{{}}\t2026-10-02 00:00:00+00"

    antes = await banco.huella()
    f = banco.fichero("signal_replay_frame", MES, [trama(1, 1), trama(2, 2)])
    for mes in (False, True):
        r = banco.corre(f, mes=mes)
        assert r.returncode != 0 and "no se confirmo nada" in r.stderr, r.stderr
        assert await banco.huella() == antes
    r = banco.corre(banco.fichero("signal_replay_frame", MES, [trama(1, 1)]), mes=True)
    assert r.returncode == 0 and "1 filas, 1 nuevas" in r.stdout, r.stderr


# ---- a la vez que otro escribe, y muerto antes del COMMIT ----
@pytest.mark.parametrize("mala", [True, False])
async def test_lo_que_otro_escribe_a_la_vez_no_tapa_ni_estorba(banco, mala):
    """Con una fila de otra hora, la que otro mete a la vez en el tramo no la compensa; sin ella, no hace fallar la carga."""
    filas = [fila_oi(1, HORA), fila_oi(2, HORA + (HORA_1 if mala else MICRO))]
    p = await banco.lanza(banco.fichero("oi_bybit", HORA, filas), bytes_=20)
    await asyncio.wait_for(banco.conn.execute(
        f"INSERT INTO {banco.esquema}.oi_bybit VALUES ($1, 'OTRO', '5min', 1, 1, 1, 1)", HORA), 20)
    banco.sigue()
    rc, out, err = await banco.acaba(p)
    simbolos = [r[0] for r in await banco.conn.fetch(f"SELECT symbol FROM {banco.esquema}.oi_bybit ORDER BY 1")]
    if mala:
        assert rc != 0 and simbolos == ["OTRO", "YA"], out + err
    else:
        assert rc == 0 and simbolos == ["OTRO", "S001", "S002", "YA"] and "2 filas, 2 nuevas" in out, out + err


@pytest.mark.parametrize("quien", ["todo", "zcat"])
@pytest.mark.parametrize("mes", [False, True])
async def test_muerto_a_mitad_de_la_carga_no_deja_nada(banco, quien, mes):
    """Cortado a mitad de la ULTIMA fila: el recuento de lineas cuadraria y el valor quedaria a medias."""
    filas = [fila_man(n, MES) for n in range(1, 30)] if mes else [fila_oi(n, HORA) for n in range(30)]
    f = banco.fichero(MANIFIESTO if mes else "oi_bybit", MES if mes else HORA, filas)
    antes = await banco.huella()
    p = await banco.lanza(f, mes=mes, bytes_=len(gzip.decompress(f.read_bytes())) - 3)
    await banco.mata(p, quien)
    assert p.returncode != 0 and (banco.barrera / "out").read_text() == ""
    await banco.sin_psql()
    assert await banco.huella() == antes


async def test_si_se_corta_la_conexion_no_asegura_lo_que_no_sabe(banco):
    antes = await banco.huella()
    p = await banco.lanza(banco.fichero("oi_bybit", HORA, [fila_oi(n, HORA) for n in range(9)]), bytes_=40)
    await banco.conn.execute("SELECT pg_terminate_backend(pid) FROM pg_stat_activity "
                             "WHERE datname = current_database() AND application_name = 'psql'")
    banco.sigue()
    rc, out, err = await banco.acaba(p)
    assert (rc, out) == (1, "") and "se perdio la conexion" in err and "no se confirmo" not in err, err
    assert await banco.huella() == antes


async def test_muerto_con_todas_las_filas_dentro_y_sin_commit_no_deja_nada(banco):
    antes = await banco.huella()
    await banco.conn.execute(f"""
        CREATE FUNCTION {banco.esquema}.espera() RETURNS trigger LANGUAGE plpgsql AS
          'BEGIN PERFORM pg_advisory_xact_lock(5201); RETURN NULL; END';
        CREATE TRIGGER espera AFTER INSERT ON {banco.esquema}.oi_bybit FOR EACH STATEMENT EXECUTE FUNCTION {banco.esquema}.espera();
        SELECT pg_advisory_lock(5201)""")
    p = await banco.lanza(banco.fichero("oi_bybit", HORA, [fila_oi(n, HORA) for n in range(30)]))
    while not await banco.conn.fetchval("SELECT count(*) FROM pg_locks WHERE locktype = 'advisory' AND objid = 5201 AND NOT granted"):
        assert p.poll() is None, (banco.barrera / "err").read_text()
    await banco.mata(p, "todo")
    await banco.conn.execute("SELECT pg_advisory_unlock(5201)")
    await banco.sin_psql()
    assert await banco.huella() == antes
