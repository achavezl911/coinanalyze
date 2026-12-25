"""L79 · lo que una reposicion REESCRIBE en una hora ya archivada sin que cambie la cuenta de filas: el minuto de orderflow_cobertura
pasa a sus 60 s y las celdas de ese minuto se borran y se ponen otra vez. tools/archivo/archiva.sh lo sabe por `escrito`.

En produccion (2026-12-23): 17 horas con la cobertura reescrita y las mismas filas, y en 7 de ellas tambien las mismas celdas."""

from __future__ import annotations

import gzip
import re
import subprocess
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest
import test_archivo_libro_honda as ta
import test_l79_archivo_tardio as t79
import test_l79_versiones as v79
from test_archivo_libro_honda import base  # noqa: F401
from test_l79_archivo_tardio import H1, de, iso, pasa, ruta

from app import orderflow as of

pytestmark = pytest.mark.usefixtures("reloj")  # t79.dia_cerrado() y las pasadas, con el mismo «ahora» toda la prueba

MINUTO = timedelta(minutes=1)


def reescritas(tablas: list[str]) -> dict[str, str]:
    """tabla -> donde lee archiva.sh cuando se reescribio, preguntado a su propia funcion."""
    funcion = re.search(r"^reescrita\(\) \{.*?^\}$", ta.GUION.read_text(), re.S | re.M)[0]
    p = subprocess.run(["bash", "-c", f'{funcion}\nfor t; do reescrita "$t"; echo "$t $escrito_en"; done', "-", *tablas], capture_output=True, text=True, check=True)
    return {x[0]: x[1] for x in (li.split() for li in p.stdout.splitlines()) if len(x) == 2}


async def hora_de(conn, hora: datetime, minutos: int = 60) -> None:
    """La hora como la deja el servicio: cada minuto con dos celdas y su cobertura, escrita 80 s despues de cerrarse; el 7, corto."""
    await conn.execute("SELECT ensure_temporal_partitions($1, 0, 0)", hora)
    await conn.execute("""INSERT INTO orderflow_celda SELECT $1::timestamptz + m * interval '1 minute', 'coinbase_spot', 'BTC', 100 + n, 1, 1, 100, 100, 1, 1
                          FROM generate_series(0, $2::int - 1) m, generate_series(0, 1) n""", hora, minutos)
    await conn.execute("""INSERT INTO orderflow_cobertura(ts, venue, symbol, segundos, operaciones, definitivo, escrito)
        SELECT $1::timestamptz + m * interval '1 minute', 'coinbase_spot', 'BTC', CASE m WHEN 7 THEN 41 ELSE 60 END, 4, true,
               $1::timestamptz + (m + 1) * interval '1 minute' + interval '80 seconds' FROM generate_series(0, $2::int - 1) m""", hora, minutos)
    await t79.asienta(conn)


async def repone(conn, minuto: datetime) -> None:
    """La reposicion de verdad de un minuto (mismos niveles, mas volumen) y la marca que deja en data_gap."""
    async with conn.transaction():
        await of.repone_minuto(conn, "BTC", minuto, "coinbase_spot", {Decimal(100): [2, 2, 200, 200, 2, 2], Decimal(101): [3, 3, 303, 303, 3, 3]}, 10, [])
        await conn.execute("""INSERT INTO data_gap(feed, feed_class, exchange, market, symbol, granularity, start_ts, end_ts, evidence_type, detection_reason,
              detection_source, status, resolved_at, recovered_at, last_recovery_attempt_at, resolution_reason, recovery_metadata)
            VALUES ('orderflow', 'event_stream', 'coinbase', 'spot', 'BTC', '1min', $1::timestamptz, $1::timestamptz + interval '1 minute', 'disconnect', 'x', 'x',
              'recovered', now(), now(), now(), 'x', '{"repone": 1}')""", minuto)
    await t79.asienta(conn)


def lineas(r, tabla: str, hora: datetime, v: int) -> list[list[str]]:
    f = ruta(r, hora, v, "celdas", tabla)
    return [x.split("\t") for x in gzip.decompress(f.read_bytes()).decode().splitlines()]


async def test_un_minuto_repuesto_con_las_mismas_filas_da_otra_version_de_la_cobertura_y_de_las_celdas(base, tmp_path):  # noqa: F811
    conn, schema = base
    vieja = t79.dia_cerrado() - timedelta(days=3) + 15 * H1
    for h in (vieja, vieja + H1):
        await hora_de(conn, h)
    corre, r = ta.archivador(tmp_path, schema)
    assert "repaso" not in pasa(corre)
    v1 = {t: ruta(r, vieja, 1, "celdas", t).read_bytes() for t in ("orderflow_cobertura", "orderflow_celda")}
    n = len(ta.manifiesto(r))
    await repone(conn, vieja + 7 * MINUTO)
    t79.al_dia_siguiente(r)
    salida = pasa(corre)
    for t, filas in (("orderflow_cobertura", 60), ("orderflow_celda", 120)):
        assert f"repaso {t} {iso(vieja)}: sus {filas} filas se reescribieron despues de su linea; se archiva la version 2" in salida
        assert [li[2] for li in de(r, t, vieja)] == [str(filas)] * 2
        assert ruta(r, vieja, 1, "celdas", t).read_bytes() == v1[t]
    assert len(ta.manifiesto(r)) == n + 2  # y ninguna otra hora ni tabla
    t79.cuadra(r)
    assert {li[3] for li in lineas(r, "orderflow_cobertura", vieja, 1)} == {"41", "60"}
    assert {li[3] for li in lineas(r, "orderflow_cobertura", vieja, 2)} == {"60"}
    assert sum(int(li[8]) for li in lineas(r, "orderflow_celda", vieja, 2)) == 120 + 3
    # K115 las da por buenas y la restauracion trae las reescritas, una vez
    k = v79.carga(ta.K115 / "K115-archivo.py")
    m, malas = k.parsea((r / "MANIFIESTO.tsv").read_text())
    assert malas == [] and m["orderflow_celda", iso(vieja)][0] == 120
    await conn.execute("DELETE FROM orderflow_cobertura")
    p = ta.restaura(schema, ruta(r, vieja, 1, "celdas", "orderflow_cobertura"), r / "MANIFIESTO.tsv")
    assert p.returncode == 0, p.stdout + p.stderr
    assert await conn.fetchrow("SELECT count(*), min(segundos) FROM orderflow_cobertura") == (60, 60)


async def test_el_margen_es_de_un_minuto_y_no_se_repite(base, tmp_path):  # noqa: F811
    conn, schema = base
    hora = t79.dia_cerrado() + 20 * H1
    await hora_de(conn, hora)
    corre, r = ta.archivador(tmp_path, schema)
    pasa(corre)
    sellada = datetime.fromisoformat(de(r, "orderflow_cobertura", hora)[0][5])
    for antes, versiones in ((60, 1), (59, 2)):
        await conn.execute("UPDATE orderflow_cobertura SET escrito = $2 WHERE ts = $1", hora, sellada - timedelta(seconds=antes))
        t79.al_dia_siguiente(r)
        pasa(corre)
        assert len(de(r, "orderflow_cobertura", hora)) == versiones, antes
    # ya archivada despues de esa escritura: nada mas, por muchos dias que pasen (la linea nueva se atrasa aqui: es de ahora mismo)
    m = r / "MANIFIESTO.tsv"
    ultima = de(r, "orderflow_cobertura", hora)[1]
    m.write_text(m.read_text().replace(ultima[4] + "\t" + ultima[5], ultima[4] + "\t" + iso(sellada + timedelta(hours=1))))
    t79.al_dia_siguiente(r)
    assert "repaso" not in pasa(corre)


async def test_otra_hora_del_mismo_dia_no_repite_la_que_ya_tiene_su_version(base, tmp_path):  # noqa: F811
    """El dia se vuelve a contar entero: cada hora se compara con su ULTIMA linea."""
    conn, schema = base
    dia = t79.dia_cerrado()
    await t79.dia_de_cinta(conn, dia, 21)
    corre, r = ta.archivador(tmp_path, schema)
    pasa(corre)
    for h in (21, 22):
        await t79.cinta(conn, dia + h * H1, 1, f"tarde{h}-")
        pasa(corre)
    assert [len(de(r, "orderflow_cinta", dia + h * H1)) for h in (21, 22, 23)] == [2, 2, 1]


@pytest.mark.parametrize(("quita", "versiones"), [(0, 2), (1, 1)])
async def test_reescrita_y_podada_no_se_archiva(base, tmp_path, quita, versiones):  # noqa: F811
    """La poda de verdad (los minutos de 60 s de antes de su corte), que acaba en el borde de la hora o un minuto dentro. Antes
    quitaba solo el primer minuto y dejaba los de la hora de antes, que es lo que ahora se lee como deshecho (OPE1-N8)."""
    conn, schema = base
    hora = t79.dia_cerrado() + 20 * H1
    await hora_de(conn, hora - H1)
    await hora_de(conn, hora)
    corre, r = ta.archivador(tmp_path, schema)
    pasa(corre)
    await conn.execute("UPDATE orderflow_cobertura SET segundos = 60, escrito = now() WHERE ts = $1", hora + 7 * MINUTO)
    await conn.execute("DELETE FROM orderflow_cobertura WHERE segundos = 60 AND ts < $1::timestamptz + $2::int * interval '1 minute'", hora, quita)
    t79.al_dia_siguiente(r)
    salida = pasa(corre)
    assert len(de(r, "orderflow_cobertura", hora)) == versiones
    assert ("podadas o danadas" in salida) == bool(quita)


async def test_la_linea_dice_la_hora_de_antes_de_copiar(base, tmp_path):  # noqa: F811
    """Lo que se reescriba durante la copia tiene que quedar DESPUES de su linea."""
    conn, schema = base
    hora = t79.dia_cerrado() + 20 * H1
    await hora_de(conn, hora)
    corre, r = ta.archivador(tmp_path, schema)
    t79.en_cada_sql(tmp_path, f"""if [[ $sql = "COPY (SELECT a.* FROM orderflow_c"*"{iso(hora)}"* ]]; then date -u +%FT%TZ >> {tmp_path}/copias; sleep 1.1; fi""")
    pasa(corre)
    copias = (tmp_path / "copias").read_text().split()
    lineas_ = [li[5] for t in ("orderflow_celda", "orderflow_cobertura") for li in de(r, t, hora)]
    assert len(copias) == len(lineas_) == 2 and all(a <= b for a, b in zip(lineas_, copias, strict=True))


async def test_toda_tabla_con_la_hora_de_su_escritura_esta_en_la_lista(base):  # noqa: F811
    conn, _ = base
    tablas = re.search(r"^TABLAS=\((.*?)\)", ta.GUION.read_text(), re.S | re.M)[1].split()
    con = {x[0] for x in await conn.fetch("""SELECT table_name FROM information_schema.columns
        WHERE table_schema = current_schema() AND column_name ~ '^(escrit|actualizad|updated)' AND table_name = ANY($1)""", tablas)}
    lista = reescritas(tablas)
    assert con and lista == {t: t for t in con} | {"orderflow_celda": "orderflow_cobertura"}
    assert set(lista) == v79.carga(ta.K115 / "K115-archivo.py").REESCRITAS


@pytest.mark.parametrize(("tabla", "filas", "minutos", "malas"), [
    ("orderflow_cobertura", (3, 3), (1, 2), False), ("orderflow_celda", (3, 3, 5), (1, 2, 3), False), ("libro_cobertura", (3, 3), (1, 1), True),
    ("orderflow_cinta", (3, 3), (1, 2), True),
    # con menos (OPE1-N8): una reposicion deshecha, solo en el order-flow y solo escrita despues
    ("orderflow_celda", (3, 2), (1, 2), False), ("orderflow_cobertura", (3, 2), (1, 2), False), ("orderflow_celda", (3, 2), (1, 1), True),
    ("libro_cobertura", (3, 2), (1, 2), True), ("orderflow_cinta", (3, 2), (1, 2), True)])
def test_k115_acepta_las_mismas_filas_o_menos_solo_en_las_que_se_reescriben_y_mas_tarde(tabla, filas, minutos, malas):
    h = iso(datetime(2026, 12, 19, 15, tzinfo=UTC))
    texto = "\n".join([ta.CABECERA, *(f"{tabla}\t{h}\t{n}\t9\t{'a' * 64}\t2026-12-20T00:1{m}:00Z" for n, m in zip(filas, minutos, strict=True))])
    m, mal = v79.carga(ta.K115 / "K115-archivo.py").parsea(texto)
    assert m[tabla, h][0] == filas[-1]
    assert mal == ([f"{tabla} {h} esta {len(filas)} veces"] if malas else [])
