"""Z5-02 (L52) · tools/archivo/restaura.sh deja la secuencia de cada columna de identidad por encima del mayor id cargado:
nunca hacia atras, dentro de la transaccion y con los demas escritores de esa tabla fuera hasta el COMMIT."""

from __future__ import annotations

import asyncio
import os
from datetime import timedelta

import asyncpg
import pytest

from tests.restaura_banco import HORA, MANIFIESTO, MES, abre, fila_man, fila_oi

pytestmark = pytest.mark.skipif(not os.getenv("TEST_DATABASE_URL"), reason="TEST_DATABASE_URL")


@pytest.fixture
async def banco(tmp_path):
    b, cierra = await abre(tmp_path, (MANIFIESTO, "oi_bybit"))
    try:
        yield b
    finally:
        await cierra()


async def _pon(banco, valor: int, usado: bool) -> None:
    await banco.conn.execute(f"SELECT setval(pg_get_serial_sequence('{banco.esquema}.{MANIFIESTO}', 'manifest_id'), $1, $2)",
                             valor, usado)


@pytest.mark.parametrize("mes", [True, False])
async def test_z5_02_despues_de_restaurar_se_puede_crear_otro_manifiesto(banco, mes):
    f = banco.fichero(MANIFIESTO, MES, [fila_man(1, MES + timedelta(days=1), "uno")])
    r = banco.corre(f, mes=mes)
    assert r.returncode == 0, r.stderr
    assert await banco.cuantas(MANIFIESTO) == 1
    assert await banco.alta("dos") == 2


async def test_el_mayor_id_manda_aunque_venga_desordenado_o_en_otra_version(banco):
    f = banco.fichero(MANIFIESTO, MES, [fila_man(n, MES) for n in (4, 90, 7)])
    banco.fichero(MANIFIESTO, MES, [fila_man(n, MES) for n in (5, 3)], version=2)
    r = banco.corre(f, mes=True)
    assert r.returncode == 0, r.stderr
    assert await banco.alta("nuevo") == 91


@pytest.mark.parametrize("valor,usado,siguiente", [
    (1000, True, 1001),   # muy por delante: intacta
    (50, True, 51),       # ya daba el siguiente justo: intacta
    (51, False, 51),      # lo mismo sin estrenar: intacta
    (49, True, 51),       # daria el 50, que ya esta: avanza
    (50, False, 51),      # lo mismo sin estrenar: avanza
], ids=["delante", "justa", "justa-sin-usar", "una-menos", "una-menos-sin-usar"])
async def test_nunca_hacia_atras_y_el_borde_exacto(banco, valor, usado, siguiente):
    await _pon(banco, valor, usado)
    r = banco.corre(banco.fichero(MANIFIESTO, MES, [fila_man(50, MES)]), mes=True)
    assert r.returncode == 0, r.stderr
    if siguiente != 51 or (valor, usado) in ((50, True), (51, False)):
        assert await banco.secuencia(MANIFIESTO, "manifest_id") == (valor, usado)
    assert await banco.alta("nuevo") == siguiente


async def test_cuenta_el_mayor_id_de_la_tabla_y_no_solo_el_del_fichero(banco):
    assert banco.corre(banco.fichero(MANIFIESTO, MES, [fila_man(300, MES)]), mes=True).returncode == 0
    await _pon(banco, 1, False)
    assert banco.corre(banco.fichero(MANIFIESTO, MES, [fila_man(8, MES)]), mes=True).returncode == 0
    assert await banco.alta("nuevo") == 301


async def test_repetir_la_carga_no_mueve_la_secuencia(banco):
    f = banco.fichero(MANIFIESTO, MES, [fila_man(9, MES)])
    assert banco.corre(f, mes=True).returncode == 0
    antes = await banco.secuencia(MANIFIESTO, "manifest_id")
    assert banco.corre(f, mes=True).returncode == 0
    assert await banco.secuencia(MANIFIESTO, "manifest_id") == antes


async def test_mes_sin_filas_no_toca_la_secuencia(banco):
    antes = await banco.secuencia(MANIFIESTO, "manifest_id")
    r = banco.corre(banco.fichero(MANIFIESTO, MES, []), mes=True)
    assert r.returncode == 0 and "0 filas, 0 nuevas" in r.stdout, r.stderr
    assert await banco.secuencia(MANIFIESTO, "manifest_id") == antes and await banco.alta("primero") == 1


async def test_las_columnas_salen_del_catalogo_con_su_paso(banco):
    """Una segunda columna con secuencia, que este guion no nombra en ningun sitio, y con paso 10."""
    await banco.conn.execute(f"ALTER TABLE {banco.esquema}.{MANIFIESTO} ADD COLUMN \"Otra id\" bigserial")
    s = await banco.conn.fetchval("SELECT pg_get_serial_sequence($1, 'Otra id')", f"{banco.esquema}.{MANIFIESTO}")
    await banco.conn.execute(f"ALTER SEQUENCE {s} INCREMENT BY 10")
    f = banco.fichero(MANIFIESTO, MES, [fila_man(5, MES) + "\t77"])
    assert banco.corre(f, mes=True).returncode == 0
    assert await banco.alta("nuevo") == 6
    assert await banco.conn.fetchval(f"SELECT \"Otra id\" FROM {banco.esquema}.{MANIFIESTO} WHERE manifest_id = 6") == 78
    # la siguiente seria la 88: una fila con la 80 no la adelanta ni la atrasa
    f = banco.fichero(MANIFIESTO, MES, [fila_man(3, MES) + "\t80"])
    assert banco.corre(f, mes=True).returncode == 0
    assert await banco.secuencia(MANIFIESTO, "Otra id") == (78, True)


async def test_una_carga_rechazada_no_mueve_la_secuencia(banco):
    await _pon(banco, 3, True)
    antes = await banco.huella()
    r = banco.corre(banco.fichero(MANIFIESTO, MES, [fila_man(500, MES), fila_man(501, MES + timedelta(days=40))]), mes=True)
    assert r.returncode != 0
    assert await banco.huella() == antes and await banco.alta("nuevo") == 4


async def test_si_el_commit_no_llega_la_secuencia_vuelve(banco):
    """La orden que la adelanta se deshace con la transaccion (setval no lo haria): el ultimo paso falla tras ella."""
    antes = await banco.secuencia(MANIFIESTO, "manifest_id")
    await banco.conn.execute(f"""
        CREATE FUNCTION {banco.esquema}.no() RETURNS trigger LANGUAGE plpgsql AS 'BEGIN RAISE EXCEPTION ''plantado''; END';
        CREATE CONSTRAINT TRIGGER al_confirmar AFTER INSERT ON {banco.esquema}.{MANIFIESTO} DEFERRABLE INITIALLY DEFERRED
          FOR EACH ROW EXECUTE FUNCTION {banco.esquema}.no()""")
    r = banco.corre(banco.fichero(MANIFIESTO, MES, [fila_man(70, MES)]), mes=True)
    assert r.returncode != 0 and "plantado" in r.stderr and r.stdout == "", r.stdout + r.stderr
    assert await banco.cuantas(MANIFIESTO) == 0 and await banco.secuencia(MANIFIESTO, "manifest_id") == antes


async def test_un_escritor_a_la_vez_espera_y_no_choca(banco):
    otro = await asyncpg.connect(os.environ["TEST_DATABASE_URL"])
    try:
        p = await banco.lanza(banco.fichero(MANIFIESTO, MES, [fila_man(n, MES) for n in (1, 2, 3)]), mes=True, bytes_=30)
        alta = asyncio.create_task(banco.alta("a-la-vez", otro))
        await asyncio.sleep(0.5)
        assert not alta.done() and await banco.cuantas(MANIFIESTO) == 0  # escribir espera; leer, no
        banco.sigue()
        rc, out, err = await banco.acaba(p)
        assert rc == 0, err
        assert await asyncio.wait_for(alta, 30) == 4
    finally:
        await otro.close()


async def test_una_tabla_sin_identidad_no_cierra_el_paso_a_nadie(banco):
    p = await banco.lanza(banco.fichero("oi_bybit", HORA, [fila_oi(n, HORA) for n in range(3)]), bytes_=30)
    await asyncio.wait_for(banco.conn.execute(
        f"INSERT INTO {banco.esquema}.oi_bybit VALUES ($1, 'OTRO', '5min', 1, 1, 1, 1)", HORA), 10)
    banco.sigue()
    assert (await banco.acaba(p))[0] == 0 and await banco.cuantas("oi_bybit") == 4
