"""L79 · una hora ya archivada a la que le llegan filas se completa sola (tools/archivo/archiva.sh, `repasa`) y quien lee el
archivo se queda con su ultima version, y con una sola.

La base es la de sql/schema.sql y el guion el de verdad, con el `pct` y el `sync` de mentira de test_archivo_libro_honda. Las
filas se plantan en un dia UTC ya CERRADO: el repaso no mira el dia en curso."""

from __future__ import annotations

import gzip
import hashlib
import os
import re
import signal
import subprocess
import time
from collections import Counter
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

import pytest
import test_archivo_libro_honda as ta
from test_archivo_libro_honda import base  # noqa: F401

from app import orderflow as of
from tools.archivo.repone_oi import clave_de

pytestmark = pytest.mark.usefixtures("reloj")  # dia_cerrado() y las pasadas, con el mismo «ahora» toda la prueba

ROOT = Path(__file__).resolve().parents[1]
H1 = timedelta(hours=1)
iso = ta.iso
CINTA = """INSERT INTO orderflow_cinta(ts, venue, symbol, precio, base, usd, compra, id)
SELECT $1::timestamptz + g * interval '1 second', 'okx_swap', 'BTC', 100, 1, 100, true, $3 || g FROM generate_series(1, $2::int) g"""


def dia_cerrado() -> datetime:
    """El ultimo dia que el repaso da por cerrado: el anterior al de su «ahora» (hace 10 min)."""
    hace = datetime.now(UTC) - timedelta(minutes=10)
    return hace.replace(hour=0, minute=0, second=0, microsecond=0) - timedelta(days=1)


async def asienta(conn) -> None:
    """Las cuentas de Postgres de esta sesion, al momento y no cuando toque."""
    await conn.execute("SELECT pg_stat_force_next_flush()")
    await conn.fetchval("SELECT 1")


async def cinta(conn, hora: datetime, n: int, marca: str = "a") -> None:
    await conn.execute(CINTA, hora, n, marca)
    await asienta(conn)


async def dia_de_cinta(conn, dia: datetime, desde: int = 19) -> None:
    """De 4 a 6 filas por hora, desde esa hora hasta el final del dia."""
    await conn.execute("SELECT ensure_temporal_partitions($1, 0, 0)", dia)
    for h in range(desde, 24):
        await conn.execute(CINTA, dia + h * H1, 4 + h % 3, f"a{h}-")
    await asienta(conn)


def de(r: Path, tabla: str, hora: datetime) -> list[list[str]]:
    return [li for li in ta.manifiesto(r) if li[:2] == [tabla, iso(hora)]]


def ruta(r: Path, hora: datetime, v: int = 1, carpeta: str = "cinta", tabla: str = "orderflow_cinta") -> Path:
    return r / carpeta / f"{hora:%Y-%m-%d}" / f"{tabla}-{hora:%Y%m%dT%H}Z{'' if v == 1 else f'.v{v}'}.tsv.gz"


def cuadra(r: Path) -> None:
    """Cada linea del manifiesto tiene su fichero, entero: la version N es la linea N de su tabla y hora."""
    carpetas = dict(re.findall(r"\[(\w+)\]=([\w-]+)", ta.GUION.read_text()))
    veces: Counter[tuple[str, str]] = Counter()
    for t, h, filas, tam, sha, _ in ta.manifiesto(r):
        veces[t, h] += 1
        f = ruta(r, datetime.fromisoformat(h), veces[t, h], carpetas[t], t)
        datos = f.read_bytes()
        assert (str(len(datos)), hashlib.sha256(datos).hexdigest()) == (tam, sha), f
        assert gzip.decompress(datos).count(b"\n") == int(filas), f


def en_cada_sql(tmp: Path, orden: str) -> None:
    """El `pct` de mentira corre `orden` antes de cada sentencia, que lleva en $sql."""
    pct = tmp / "falsos/pct"
    texto = pct.read_text()
    assert texto.count("if [ -n") == 1
    pct.write_text(texto.replace("if [ -n", f"{orden}\nif [ -n"))


def contadas(tmp: Path) -> Counter[str]:
    """Las tablas que el repaso conto por horas desde en_cada_sql(tmp, APUNTA)."""
    return Counter(re.findall(r"count\(\*\) AS n FROM (\w+) WHERE", (tmp / "sql").read_text()))


APUNTA = 'printf "%s\\n" "$sql" >> "${0%/*}/../sql"'


def pasa(corre, **extra: str) -> str:
    p = corre(**extra)
    assert p.returncode == 0, p.stdout + p.stderr
    return p.stdout


async def poda(conn, r: Path, dia: datetime) -> tuple[list, bool]:
    """(lo que conserva la poda de verdad, si la particion sigue ahi)."""
    s = SimpleNamespace(ORDERFLOW_TAPE_MANIFEST_PATH=str(r / "MANIFIESTO.tsv"), ORDERFLOW_CINTA_DISCO_RUTA="/",
                        ORDERFLOW_CINTA_DISCO_MIN_GB=0)
    conserva = await of._poda_cinta(conn, conn.transaction, s, dia + timedelta(days=2, minutes=11))
    return conserva, await conn.fetchval("SELECT to_regclass(format('%I.%I', current_schema(), $1::text)) IS NOT NULL",
                                         f"orderflow_cinta_p{dia:%Y%m%d}")


# ------------------------------------------------------------------------------------------------------ el archivador
@pytest.mark.parametrize("a_las, cerradas_hace", [((9, 58), 2), ((10, 1), 1)])
async def test_el_ahora_de_las_pasadas_es_el_de_la_prueba(base, tmp_path, reloj, a_las, cerradas_hace):  # noqa: F811
    """A los dos lados de las HH:10: la ultima hora que se archiva la dice ese instante y no el reloj, y otra pasada no anade nada."""
    hora = datetime.now(UTC).replace(minute=0, second=0, microsecond=0) - H1
    reloj.instante = hora + timedelta(minutes=a_las[0], seconds=a_las[1])
    conn, schema = base
    await dia_de_cinta(conn, dia_cerrado(), 23)
    corre, r = ta.archivador(tmp_path, schema)
    pasa(corre)
    lineas = ta.manifiesto(r)
    assert max(li[1] for li in lineas) == iso(hora - cerradas_hace * H1)
    pasa(corre)
    assert ta.manifiesto(r) == lineas


async def test_una_hora_con_una_fila_mas_se_archiva_otra_vez_vuelve_entera_y_la_poda_tira_el_dia(base, tmp_path):  # noqa: F811
    conn, schema = base
    dia = dia_cerrado()
    await dia_de_cinta(conn, dia, 0)
    corre, r = ta.archivador(tmp_path, schema)
    pasa(corre)
    antes, bytes_v1 = ta.manifiesto(r), ruta(r, dia + 5 * H1).read_bytes()
    hora = dia + 5 * H1
    await cinta(conn, hora, 1, "tarde")
    assert await poda(conn, r, dia) == ([(dia.date(), 1, False)], True)
    salida = pasa(corre)
    assert f"repaso orderflow_cinta {iso(hora)}: la base tiene 7 filas y su linea 6; se archiva la version 2" in salida
    assert [li[2] for li in de(r, "orderflow_cinta", hora)] == ["6", "7"]
    assert ta.manifiesto(r)[:len(antes)] == antes and len(ta.manifiesto(r)) == len(antes) + 1
    assert ruta(r, hora).read_bytes() == bytes_v1
    cuadra(r)
    # otra pasada: nada mas
    assert " orderflow_cinta " not in pasa(corre) and len(ta.manifiesto(r)) == len(antes) + 1
    # la poda ya cuadra y tira el dia; restaurar pidiendo CUALQUIERA de los dos ficheros carga la ultima, una vez
    assert await poda(conn, r, dia) == ([], False)
    for pedida in (1, 2):
        p = ta.restaura(schema, ruta(r, hora, pedida), r / "MANIFIESTO.tsv")
        assert (p.returncode == 0) == (pedida == 1), p.stdout + p.stderr
        assert await conn.fetchval("SELECT count(*) FROM orderflow_cinta") == 7
    assert "no tiene clave y esa hora ya tiene 7 filas" in p.stderr


async def test_dos_reposiciones_seguidas_dan_tres_versiones(base, tmp_path):  # noqa: F811
    conn, schema = base
    dia = dia_cerrado()
    await dia_de_cinta(conn, dia)
    corre, r = ta.archivador(tmp_path, schema)
    pasa(corre)
    for i in (1, 2):
        await cinta(conn, dia + 23 * H1, 3, f"r{i}-")
        pasa(corre)
        cuadra(r)
    assert [li[2] for li in de(r, "orderflow_cinta", dia + 23 * H1)] == ["6", "9", "12"]
    # las lineas de antes no suman: aun sin su apunte, la cuenta de Postgres cuadra con las ultimas y no se cuenta el dia
    (r / ".REPASADO.tsv").unlink()
    en_cada_sql(tmp_path, APUNTA)
    pasa(corre)
    assert contadas(tmp_path) and "orderflow_cinta" not in contadas(tmp_path)
    await conn.execute("DELETE FROM orderflow_cinta")
    p = ta.restaura(schema, ruta(r, dia + 23 * H1, 2), r / "MANIFIESTO.tsv")
    assert p.returncode == 0 and " v3: 12 filas, 12 nuevas" in p.stdout, p.stdout + p.stderr


async def test_con_menos_filas_no_se_archiva_nada_se_dice_y_la_hora_que_crecio_si(base, tmp_path):  # noqa: F811
    conn, schema = base
    dia = dia_cerrado()
    await dia_de_cinta(conn, dia)
    corre, r = ta.archivador(tmp_path, schema)
    pasa(corre)
    antes = ta.manifiesto(r)
    await conn.execute("DELETE FROM orderflow_cinta WHERE ts >= $1 AND ts < $2", dia + 20 * H1, dia + 21 * H1)
    await conn.execute("DELETE FROM orderflow_cinta WHERE id = 'a22-1'")
    await asienta(conn)
    aviso = pasa(corre)
    assert ta.manifiesto(r) == antes and "podadas o danadas" in aviso  # solo borradas: tambien se ve
    await cinta(conn, dia + 21 * H1, 1, "tarde")
    salida = pasa(corre)
    assert "no se archiva otra vez" not in salida
    assert (f"repaso orderflow_cinta: 2 horas con menos filas en la base que en su linea (la primera, {iso(dia + 20 * H1)}: "
            "base 0, linea 6): podadas o danadas, no se tocan") in salida
    assert [li[1:3] for li in ta.manifiesto(r)[len(antes):]] == [[iso(dia + 21 * H1), "5"]]
    assert " orderflow_cinta" not in pasa(corre)  # ya visto: no se vuelve a contar mientras nada cambie
    cuadra(r)


async def test_si_la_hora_se_poda_entre_verla_y_archivarla_no_se_archiva_corta(base, tmp_path):  # noqa: F811
    conn, schema = base
    dia = dia_cerrado()
    await dia_de_cinta(conn, dia)
    corre, r = ta.archivador(tmp_path, schema)
    pasa(corre)
    antes = ta.manifiesto(r)
    await cinta(conn, dia + 21 * H1, 2, "tarde")
    en_cada_sql(tmp_path, f"""if [[ $sql = "SELECT count(*) FROM orderflow_cinta a"* ]]; then
  PGOPTIONS="-c search_path={schema}" psql -X -q "$FALSO_PG" -c "DELETE FROM orderflow_cinta WHERE id LIKE 'tarde%' OR id = 'a21-1'"
fi""")
    salida = pasa(corre)
    assert f"repaso orderflow_cinta {iso(dia + 21 * H1)}: la base tiene ahora 3 filas y su linea 4; no se archiva otra vez" in salida
    assert ta.manifiesto(r) == antes
    cuadra(r)


async def test_una_hora_retenida_que_entra_a_trozos_y_el_dia_en_curso(base, tmp_path):  # noqa: F811
    """La cinta que esperaba entra en dos veces, con una pasada en medio; la fila de hoy espera a que cierre su dia."""
    conn, schema = base
    dia = dia_cerrado()
    await dia_de_cinta(conn, dia)
    corre, r = ta.archivador(tmp_path, schema)
    await conn.execute("CREATE TABLE retenida AS SELECT * FROM orderflow_cinta WHERE ts >= $1", dia + 23 * H1 + timedelta(seconds=2))
    await conn.execute("DELETE FROM orderflow_cinta WHERE ts >= $1", dia + 23 * H1 + timedelta(seconds=2))
    pasa(corre)
    ultima = dia + 23 * H1
    assert [li[2] for li in de(r, "orderflow_cinta", ultima)] == ["1"]
    for desde, filas in ((2, ["1", "3"]), (4, ["1", "3", "6"])):
        await conn.execute("INSERT INTO orderflow_cinta SELECT * FROM retenida WHERE ts >= $1 AND ts < $2",
                           ultima + timedelta(seconds=desde), ultima + timedelta(seconds=desde + (2 if desde == 2 else 9)))
        await asienta(conn)
        pasa(corre)
        assert [li[2] for li in de(r, "orderflow_cinta", ultima)] == filas
    cuadra(r)
    hoy = dia + timedelta(days=1)
    n = len(ta.manifiesto(r))
    if datetime.now(UTC) - timedelta(minutes=10) >= hoy + H1:
        await cinta(conn, hoy, 1, "hoy")
        pasa(corre)
        assert not [li for li in ta.manifiesto(r)[n:] if li[1] == iso(hoy) and li[2] != "1"]


async def test_las_tablas_sin_particiones_se_miran_una_vez_al_dia(base, tmp_path):  # noqa: F811
    conn, schema = base
    dia = dia_cerrado() - timedelta(days=1)
    planta = """INSERT INTO open_interest(ts, symbol, interval, oi_open, oi_high, oi_low, oi_close)
                SELECT $1::timestamptz + g * interval '5 minutes', 'BTCUSDT_PERP.A', '5min', 1, 1, 1, 1 FROM generate_series($2::int, $3::int) g"""
    await conn.execute(planta, dia, 0, 35)
    await conn.execute("DELETE FROM open_interest WHERE ts = $1", dia + H1)
    corre, r = ta.archivador(tmp_path, schema)
    pasa(corre, MAX_HORAS="3")
    visto = r / ".REPASADO.tsv"
    assert [li[2] for li in ta.manifiesto(r)] == ["12", "11", "12"] and not visto.exists()  # con atraso no se repasa
    await conn.execute(planta, dia, 12, 12)
    await conn.execute("DELETE FROM open_interest WHERE ts = $1", dia)  # la poda, que recorta la primera hora que queda
    p = corre()
    assert p.returncode == 0 and f"repaso open_interest {iso(dia + H1)}: la base tiene 12 filas y su linea 11" in p.stdout
    assert "horas con menos" not in p.stdout, p.stdout
    assert [li[2] for li in de(r, "open_interest", dia + H1)] == ["11", "12"]
    cuadra(r)
    await conn.execute("INSERT INTO open_interest SELECT ts + interval '1 second', symbol, interval, 1, 1, 1, 1 FROM open_interest WHERE ts = $1", dia + H1)
    n = len(ta.manifiesto(r))
    assert "repaso" not in pasa(corre) and len(ta.manifiesto(r)) == n
    al_dia_siguiente(r)
    pasa(corre)
    assert [li[2] for li in de(r, "open_interest", dia + H1)] == ["11", "12", "13"]


def al_dia_siguiente(r: Path) -> None:
    """El repaso de las tablas sin particiones quedo hecho AYER."""
    v = r / ".REPASADO.tsv"
    ayer = dia_cerrado()
    v.write_text(re.sub(r"(\t-\t)\S+", rf"\g<1>{ayer:%Y-%m-%d}", v.read_text()))


@pytest.mark.parametrize("marca", ["data_gap", "repone", "reparacion_diaria", "ninguna"])
async def test_una_reposicion_de_hace_dias_se_ve_por_su_marca(base, tmp_path, marca):  # noqa: F811
    """La hora repuesta es de hace seis dias, fuera de los dos que se cuentan siempre. Sin marca no se busca: cuesta demasiado."""
    conn, schema = base
    dia = dia_cerrado()
    vieja = dia - timedelta(days=5) + 23 * H1
    planta = """INSERT INTO oi_bybit(ts, symbol, interval, oi_open, oi_high, oi_low, oi_close)
                SELECT $1::timestamptz + g * interval '5 minutes', 'BTCUSDT_PERP.A', '5min', 1, 1, 1, 1 FROM generate_series($2::int, $3::int) g"""
    await conn.execute(planta, vieja - 2 * H1, 0, 30)
    await conn.execute(planta, dia + 22 * H1, 0, 8)
    corre, r = ta.archivador(tmp_path, schema)
    pasa(corre)
    assert [li[2] for li in de(r, "oi_bybit", vieja)] == ["7"]
    await conn.execute(planta, vieja, 7, 11)
    await conn.execute(planta, dia + 22 * H1, 9, 11)  # y una de ayer, que se ve sin marca
    ini = vieja + 7 * timedelta(minutes=5)
    if marca in ("data_gap", "repone"):
        await conn.execute("""INSERT INTO data_gap(feed, feed_class, exchange, market, symbol, granularity, start_ts, end_ts, evidence_type,
              detection_reason, detection_source, status, resolved_at, recovered_at, last_recovery_attempt_at, resolution_reason, recovery_metadata)
            VALUES ('open_interest_5min', 'event_stream', 'bybit', 'perpetual', 'BTCUSDT_PERP.A', '5min', $1, $2, 'disconnect', 'x', 'x', $3,
              now(), $4, now(), 'x', '{"repone": 1}')""", ini, vieja + H1, "recovered" if marca == "data_gap" else "unrecoverable",
                           datetime.now(UTC) if marca == "data_gap" else None)
    elif marca == "reparacion_diaria":
        await conn.execute("""INSERT INTO reparacion_diaria(lote, tabla, clave, columna, valor_nuevo, fuente, sha256)
            VALUES (1, 'oi_bybit', $1, 'fila', '1', 'x', repeat('a', 64))""", clave_de("BTCUSDT_PERP.A", ini))
    al_dia_siguiente(r)
    salida = pasa(corre)
    assert "horas con menos" not in salida, salida
    assert [li[2] for li in de(r, "oi_bybit", vieja)] == ["7"] + ["12"] * (marca != "ninguna")
    assert [li[2] for li in de(r, "oi_bybit", dia + 22 * H1)] == ["9", "12"]
    cuadra(r)


def sin_repaso() -> str:
    texto = ta.GUION.read_text()
    assert texto.count("\nrepasa\nfi\n") == 1
    return texto.replace("\nrepasa\nfi\n", "\nfi\n")


async def test_en_un_dia_normal_todo_sale_igual_y_no_se_cuenta_la_cinta(base, tmp_path):  # noqa: F811
    """Tres pasadas sin nada tarde, con y sin el repaso: mismos ficheros, mismo manifiesto (menos la hora de escritura). Y ni
    una cuenta por horas de una tabla por dias."""
    conn, schema = base
    dia = dia_cerrado()
    await dia_de_cinta(conn, dia)
    await ta.planta(conn, dia + 22 * H1)
    await conn.execute("""INSERT INTO libro_cobertura(ts, venue, symbol, segundos, fotos, escrito)
        SELECT $1::timestamptz + m * interval '1 minute', 'okx_swap', 'BTC', 60, 600, $1::timestamptz + (m + 2) * interval '1 minute' FROM generate_series(0, 200) m""", dia + 20 * H1)
    await asienta(conn)
    pases = []
    for nombre, texto in (("con", None), ("sin", sin_repaso())):
        (tmp_path / nombre).mkdir()
        corre, r = ta.archivador(tmp_path / nombre, schema, texto)
        en_cada_sql(tmp_path / nombre, APUNTA)
        for _ in range(3):
            assert "repaso" not in pasa(corre)
        pases.append(([li[:5] for li in ta.manifiesto(r)],
                      {str(f.relative_to(r)): f.read_bytes() for f in r.rglob("*") if f.is_file() and f.name not in
                       (".REPASADO.tsv", "MANIFIESTO.tsv")}))
    assert pases[0] == pases[1] and len(pases[0][0]) > 10
    assert contadas(tmp_path / "con") == dict.fromkeys(["libro_cobertura", "orderflow_cobertura", "liquidations", "open_interest", "oi_bybit", "funding_rate",
                                      "predicted_funding_rate", "long_short_ratio", "spot_trades_agg", "metrics_snapshot"], 1)


MATA = {  # donde muere: la orden falsa y su enesima llamada dentro de la version 2
    "antes de contar": ("psql", 1), "al contar la hora": ("psql", 2), "al volcar": ("psql", 3), "comprimiendo": ("gzip", 1),
    "comprobando el gzip": ("gzip", 2), "contando el fichero": ("wc", 1), "sumando": ("sha256sum", 1), "al dar el nombre": ("mv", 2),
    "en el sync": ("sync", 1), "tras el manifiesto": ("mv", 3),
}


@pytest.mark.parametrize("donde", MATA)
async def test_un_corte_no_deja_una_linea_sin_su_fichero_y_la_pasada_siguiente_acaba(base, tmp_path, donde):  # noqa: F811
    conn, schema = base
    dia = dia_cerrado()
    await dia_de_cinta(conn, dia)
    corre, r = ta.archivador(tmp_path, schema)
    pasa(corre)
    antes = ta.manifiesto(r)
    hora = dia + 20 * H1
    await cinta(conn, hora, 2, "tarde")
    orden, vez = MATA[donde]
    falsos, cuenta = tmp_path / "falsos", tmp_path / "llamadas"
    real = subprocess.run(["bash", "-c", f"type -P {orden}"], capture_output=True, text=True).stdout.strip()
    previa = falsos / orden
    if previa.exists():
        previa.rename(falsos / f"{orden}.de-antes")
        real = str(falsos / f"{orden}.de-antes")
    # solo cuenta desde que empieza el repaso (la primera sentencia que lee las cuentas de Postgres)
    previa.write_text(f"""#!/bin/bash
if [ -f {tmp_path}/mata ]; then echo x >> {cuenta}
  if [ "$(command wc -l < {cuenta} 2>/dev/null)" = {vez} ]; then kill -9 -- -$(ps -o pgid= -p $$ | tr -d ' '); fi
fi
exec {real} "$@"
""" if orden != "wc" else f"""#!/bin/bash
if [ -f {tmp_path}/mata ]; then kill -9 -- -$(ps -o pgid= -p $$ | tr -d ' '); fi
exec {real} "$@"
""")
    previa.chmod(0o755)
    pct = falsos / "pct"
    limpio = pct.read_text()
    pct.write_text(limpio.replace("if [ -n", f'[[ $sql != *pg_stat_get_tuples_inserted* ]] || : > {tmp_path}/mata\nif [ -n', 1))
    env = {**os.environ, "PATH": f"{falsos}:{os.environ['PATH']}", "FALSO_PG": os.environ["TEST_DATABASE_URL"],
           "PGOPTIONS": f"-c search_path={schema},public -c default_transaction_read_only=on -c timezone=UTC",
           "SYNC_APUNTES": str(tmp_path / "sync.apuntes"), "SYNC_MANIFIESTO": str(r / "MANIFIESTO.tsv")}
    p = subprocess.Popen(["bash", str(tmp_path / "archiva.sh")], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                         start_new_session=True)
    assert p.wait(timeout=120) == -signal.SIGKILL, "no llego a morir donde se le pidio"
    cuadra(r)
    medio = ta.manifiesto(r)
    assert medio[:len(antes)] == antes and len(medio) - len(antes) == (1 if donde == "tras el manifiesto" else 0)
    previa.unlink()
    if (falsos / f"{orden}.de-antes").exists():
        (falsos / f"{orden}.de-antes").rename(previa)
    pct.write_text(limpio)
    (tmp_path / "sync.apuntes").write_text("")
    for _ in range(50):  # el candado lo suelta el ultimo hijo que muera
        q = corre(SYNC_RC="0")
        if q.returncode != 4:
            break
        time.sleep(0.1)
    assert q.returncode == 0, q.stdout + q.stderr
    assert [li[2] for li in de(r, "orderflow_cinta", hora)] == ["6", "8"]
    cuadra(r)


async def test_si_el_volcado_de_la_version_falla_queda_por_hacer(base, tmp_path):  # noqa: F811
    conn, schema = base
    dia = dia_cerrado()
    await dia_de_cinta(conn, dia)
    corre, r = ta.archivador(tmp_path, schema)
    pasa(corre)
    n = len(ta.manifiesto(r))
    await cinta(conn, dia + 21 * H1, 1, "tarde")
    for corte in ("0", "2"):
        p = corre(FALLA_COPY=corte)
        assert p.returncode == 1 and f"FALLO copy orderflow_cinta {iso(dia + 21 * H1)}" in p.stdout and len(ta.manifiesto(r)) == n
    pasa(corre)
    assert [li[2] for li in de(r, "orderflow_cinta", dia + 21 * H1)] == ["4", "5"]
