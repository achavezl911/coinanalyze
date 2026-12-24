"""L13 · libro_honda entra en el archivo del nodo (tools/archivo/archiva.sh) y vuelve con tools/archivo/restaura.sh.

  (a) una hora archivada y restaurada da las mismas filas: recuento y sha256 de las filas ordenadas;
  (b) una hora vacia no se publica como buena: su linea del manifiesto dice 0 filas (como en las demas tablas) y el
      fichero es un gzip valido sin ninguna fila;
  (c) un volcado que cae a mitad no deja fichero (ni el parcial ni el .tmp) ni linea; el pase siguiente la archiva entera;
  (d) las demas tablas: el pase entero da el mismo manifiesto y los mismos ficheros que el guion sin libro_honda;
  (e) K115 juzga libro_honda: VERDE archivada, ROJO (a) sin archivar (el estado de 140 hasta instalar el guion en el
      nodo) y ROJO (b) con las filas cambiadas.
La forma de las filas es la de la muestra de 140 (12-14): seis pares venue/activo, una foto cada 30 s (720 filas por
hora), escaleras de decenas de niveles y un lado a NULL cuando no deja nivel hondo.
"""
from __future__ import annotations

import hashlib
import importlib.util
import os
import re
import subprocess
import sys
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path

import asyncpg
import pytest
from doble_sync import DobleSync

ROOT = Path(__file__).resolve().parents[1]
GUION = ROOT / "tools/archivo/archiva.sh"
RESTAURA = ROOT / "tools/archivo/restaura.sh"
K115 = ROOT / "harness/checks"
CABECERA = "tabla\thora\tfilas\tbytes\tsha256\tescrito"


# Tres horas atras: dentro de las particiones que crea sql/schema.sql, y ella y la siguiente cerradas para el pase
# entero (now - 10 min) a cualquier minuto.
@pytest.fixture(autouse=True)
def _instante_de_la_prueba() -> None:
    """Al empezar cada prueba y no al importar: entre las dos cosas pueden pasar las 00:00Z (tests/test_reloj_al_importar.py)."""
    global HORA
    HORA = datetime.now(UTC).replace(minute=0, second=0, microsecond=0) - timedelta(hours=3)


PARES = (("okx_swap", "BTC"), ("okx_swap", "ETH"), ("okx_spot", "BTC"), ("okx_spot", "ETH"),
         ("bitget_usdt", "BTC"), ("bitget_usdt", "SOL"))


def iso(t: datetime) -> str:
    return t.strftime("%Y-%m-%dT%H:%M:%SZ")


async def planta(conn, hora: datetime) -> None:
    """Una hora entera de libro_honda: 120 fotos por par, compras de 30-35 niveles y las ventas a NULL una de cada 5."""
    await conn.execute("""
        INSERT INTO libro_honda(ts, venue, symbol, ts_libro, fuente, paso, cubo, precio, vivo_compra, vivo_venta,
                                compra_nivel, compras, venta_nivel, ventas, alcance_compra, alcance_venta, bytes_red)
        SELECT t, v, s, t + interval '91 milliseconds', 'v5/market/books-full?instId=' || s || '&sz=5000', 10, 0.1, pr,
               pr - 300, pr + 300, pr - 310,
               ARRAY(SELECT ((g * 7 + i * 13) % 1000) / 10.0 FROM generate_series(1, 30 + k) i),
               CASE WHEN (g + k) % 5 <> 0 THEN pr + 310 END,
               CASE WHEN (g + k) % 5 <> 0 THEN ARRAY(SELECT ((g * 11 + i * 3) % 997) / 10.0 FROM generate_series(1, 30) i) END,
               pr * 0.98, CASE WHEN (g + k) % 5 <> 0 THEN pr * 1.02 END, 40000 + g
        FROM generate_series(0, 119) g,
             unnest($2::text[], $3::text[], $4::int[]) p(v, s, k),
             LATERAL (SELECT $1::timestamptz + g * interval '30 seconds' + k * interval '37 milliseconds' AS t,
                             round(100000 + g * 0.37 + k, 4) AS pr) x
    """, hora, [v for v, _ in PARES], [s for _, s in PARES], list(range(len(PARES))))


async def foto(conn, hora: datetime) -> tuple[int, str]:
    filas = [r[0] for r in await conn.fetch(
        "SELECT x::text FROM libro_honda x WHERE ts >= $1 AND ts < $1 + interval '1 hour' ORDER BY 1", hora)]
    return len(filas), hashlib.sha256("\n".join(filas).encode()).hexdigest()


@pytest.fixture
async def base():
    if not os.getenv("TEST_DATABASE_URL"):
        pytest.skip("TEST_DATABASE_URL")
    conn = await asyncpg.connect(os.environ["TEST_DATABASE_URL"])
    schema = "l13_" + uuid.uuid4().hex[:12]
    try:
        await conn.execute(f"CREATE SCHEMA {schema}; SET search_path={schema}, public")
        await conn.execute((ROOT / "sql/schema.sql").read_text())
        await conn.execute("SET TIME ZONE 'UTC'")
        yield conn, schema
    finally:
        if conn.is_in_transaction():
            await conn.execute("ROLLBACK")
        await conn.execute(f"DROP SCHEMA {schema} CASCADE")
        await conn.close()


PCT = r"""#!/bin/bash
# pct de mentira: el sh -c de sql140 contra la base de prueba; FALLA_COPY=n corta el COPY tras n filas y sale con 1
[ "$1" = exec ] && [ "$4" = sh ] || exit 0
sql=$(printf %s "$6" | grep -oP "printf %s '\K[^']*" | base64 -d)
if [ -n "${FALLA_COPY:-}" ] && [[ $sql == COPY* ]]; then
  printf '%s' "$sql" | psql -X -A -t -q -v ON_ERROR_STOP=1 "$FALSO_PG" -f - | head -n "$FALLA_COPY"; exit 1
fi
printf '%s' "$sql" | psql -X -A -t -q -v ON_ERROR_STOP=1 "$FALSO_PG" -f -
"""


# «Hace 10 min» se cuenta desde INSTANTE en todas las pasadas de la prueba: si no, entre dos que caen a los lados de las HH:10 se
# cierra una hora mas y sobran lineas. El resto de la hora corre: la de cada linea se compara con la de lo que se escribe.
DATE = r"""#!/bin/bash
a=("$@")
for i in "${!a[@]}"; do [[ ${a[i]} == -d && ${a[i+1]} =~ ^[-+][0-9] ]] && a[i+1]+=' INSTANTE'; done
exec /usr/bin/date "${a[@]}"
"""


def archivador(tmp: Path, schema: str, texto: str | None = None):
    """archiva.sh (o `texto`) contra un disco de prueba y la base de prueba por un pct de mentira."""
    raiz = tmp / "disco"
    (raiz / "coinalyze").mkdir(parents=True)
    (raiz / ".DISCO-ARCHIVO").touch()
    copia = tmp / "archiva.sh"
    copia.write_text((texto or GUION.read_text()).replace("D=/mnt/archivo;", f"D={raiz};", 1))
    falsos = tmp / "falsos"
    falsos.mkdir()
    (falsos / "pct").write_text(PCT)
    (falsos / "pct").chmod(0o755)
    (falsos / "date").write_text(DATE.replace("INSTANTE", f"{datetime.now(UTC):%Y-%m-%d %H:%M:%S}Z"))
    (falsos / "date").chmod(0o755)
    sync = DobleSync(falsos, raiz / "coinalyze" / "MANIFIESTO.tsv")
    env = {**os.environ, **sync.env, "PATH": f"{falsos}:{os.environ['PATH']}", "FALSO_PG": os.environ["TEST_DATABASE_URL"],
           # las opciones que sql140 pone dentro de 140 (el sh -c no corre aqui): la sesion en UTC, como alli
           "PGOPTIONS": f"-c search_path={schema},public -c default_transaction_read_only=on -c timezone=UTC"}

    def corre(*args: str, **extra: str) -> subprocess.CompletedProcess:
        p = subprocess.run(["bash", str(copia), *args], env={**env, **extra}, capture_output=True, text=True,
                           timeout=600)
        if "SYNC_RC" not in extra:
            sync.revisa(p.stdout)
        return p
    return corre, raiz / "coinalyze"


def manifiesto(r: Path) -> list[list[str]]:
    lineas = (r / "MANIFIESTO.tsv").read_text().splitlines()
    assert lineas[0] == CABECERA
    return [li.split("\t") for li in lineas[1:]]


def nombre(hora: datetime) -> str:
    return f"libro-honda/{hora:%Y-%m-%d}/libro_honda-{hora:%Y%m%dT%H}Z.tsv.gz"


def restaura(schema: str, fichero: Path, man: Path) -> subprocess.CompletedProcess:
    return subprocess.run(["bash", str(RESTAURA), str(fichero), os.environ["TEST_DATABASE_URL"], str(man)],
                          env={**os.environ, "PGOPTIONS": f"-c search_path={schema},public"},
                          capture_output=True, text=True, timeout=120)


async def test_a_una_hora_archivada_y_restaurada_da_las_mismas_filas(base, tmp_path):
    conn, schema = base
    await planta(conn, HORA)
    await planta(conn, HORA + timedelta(hours=1))  # la vecina no entra en el fichero de HORA
    antes = await foto(conn, HORA)
    assert antes[0] == 720
    assert await conn.fetchval("SELECT count(*) FROM libro_honda WHERE ventas IS NULL AND ts < $1",
                               HORA + timedelta(hours=1)) == 144
    corre, r = archivador(tmp_path, schema)
    p = corre("libro_honda", iso(HORA))
    assert p.returncode == 0 and f"ok libro_honda {iso(HORA)} 720 filas" in p.stdout, p.stdout + p.stderr
    f = r / nombre(HORA)
    (linea,) = manifiesto(r)
    assert linea[:4] == ["libro_honda", iso(HORA), "720", str(f.stat().st_size)]
    assert linea[4] == hashlib.sha256(f.read_bytes()).hexdigest()
    # 140 poda la hora; restaura.sh la devuelve igual, fila a fila
    await conn.execute("DELETE FROM libro_honda WHERE ts >= $1 AND ts < $1 + interval '1 hour'", HORA)
    assert (await foto(conn, HORA))[0] == 0
    p = restaura(schema, f, r / "MANIFIESTO.tsv")
    assert p.returncode == 0, p.stdout + p.stderr
    assert f"restaurada libro_honda {iso(HORA)} v1: 720 filas, 720 nuevas (el tramo de 1 hour tenia 0" in p.stdout
    assert await foto(conn, HORA) == antes
    # restaurar dos veces no duplica: la clave primaria rechaza la carga entera
    p = restaura(schema, f, r / "MANIFIESTO.tsv")
    assert p.returncode != 0 and await foto(conn, HORA) == antes
    # idempotente: la hora ya listada no se vuelve a escribir
    p = corre("libro_honda", iso(HORA))
    assert p.returncode == 0 and p.stdout == "" and len(manifiesto(r)) == 1, p.stdout


async def test_b_una_hora_vacia_queda_con_0_filas_y_no_parece_buena(base, tmp_path):
    conn, schema = base
    corre, r = archivador(tmp_path, schema)
    p = corre("libro_honda", iso(HORA))
    assert p.returncode == 0 and f"ok libro_honda {iso(HORA)} 0 filas" in p.stdout, p.stdout + p.stderr
    (linea,) = manifiesto(r)
    assert linea[:3] == ["libro_honda", iso(HORA), "0"]
    f = r / nombre(HORA)
    assert subprocess.run(["gzip", "-t", str(f)]).returncode == 0
    assert subprocess.run(["zcat", str(f)], capture_output=True).stdout == b""
    # restaurarla no inventa nada
    p = restaura(schema, f, r / "MANIFIESTO.tsv")
    assert p.returncode == 0 and "0 filas, 0 nuevas" in p.stdout, p.stdout + p.stderr


@pytest.mark.parametrize("corte", [0, 1, 719])
async def test_c_un_volcado_que_cae_a_mitad_no_publica_nada(base, tmp_path, corte):
    conn, schema = base
    await planta(conn, HORA)
    corre, r = archivador(tmp_path, schema)
    p = corre("libro_honda", iso(HORA), FALLA_COPY=str(corte))
    assert p.returncode == 1 and f"FALLO copy libro_honda {iso(HORA)}" in p.stdout, p.stdout + p.stderr
    carpeta = r / "libro-honda" / f"{HORA:%Y-%m-%d}"
    assert list(carpeta.iterdir()) == [], list(carpeta.iterdir())
    assert manifiesto(r) == []
    p = corre("libro_honda", iso(HORA))
    assert p.returncode == 0 and f"ok libro_honda {iso(HORA)} 720 filas" in p.stdout, p.stdout + p.stderr
    assert [x.name for x in carpeta.iterdir()] == [Path(nombre(HORA)).name]
    assert [li[:3] for li in manifiesto(r)] == [["libro_honda", iso(HORA), "720"]]


async def test_c_si_el_sync_falla_la_hora_no_se_da_por_archivada(base, tmp_path):
    """Sin el sync en verde no hay linea en el manifiesto, y la pasada siguiente la vuelve a escribir."""
    conn, schema = base
    await planta(conn, HORA)
    corre, r = archivador(tmp_path, schema)
    p = corre("libro_honda", iso(HORA), SYNC_RC="1")
    assert p.returncode == 1 and "ok libro_honda" not in p.stdout and manifiesto(r) == [], p.stdout + p.stderr
    assert (tmp_path / "sync.apuntes").read_text() == f"2|-f {r / nombre(HORA)}|entero|1\n"


SIN_SYNC = (' && sync -f "$f" || return 1', " || return 1")


@pytest.mark.parametrize("cambios", [
    pytest.param([SIN_SYNC], id="sin sync"),
    pytest.param([('sync -f "$f"', 'sync "$f"')], id="el fichero y no su sistema de ficheros"),
    pytest.param([('mv -f "$tmp" "$f" && sync -f "$f"', 'sync -f "$tmp" && mv -f "$tmp" "$f"')], id="antes de darle su nombre"),
    pytest.param([SIN_SYNC, ('  echo "ok $t $h', '  sync -f "$f"; echo "ok $t $h')], id="despues del manifiesto"),
    pytest.param([('sync -f "$f"', 'sync -f "$f" && sync -f "$f"')], id="dos veces"),
])
async def test_c_el_doble_de_sync_nota_si_la_llamada_cambia(base, tmp_path, cambios):
    conn, schema = base
    await planta(conn, HORA)
    texto = GUION.read_text()
    for viejo, nuevo in cambios:
        assert texto.count(viejo) == 1
        texto = texto.replace(viejo, nuevo)
    corre, _ = archivador(tmp_path, schema, texto)
    with pytest.raises(AssertionError):
        corre("libro_honda", iso(HORA))


def sin_libro_honda(texto: str) -> str:
    """El guion de antes de L13: sin libro_honda en DIR ni en TABLAS."""
    a, b = " [libro_honda]=libro-honda", " libro_honda libro_minuto"
    assert texto.count(a) == 1 and texto.count(b) == 1
    return texto.replace(a, "").replace(b, " libro_minuto")


async def test_d_las_demas_tablas_dan_el_mismo_archivo(base, tmp_path):
    conn, schema = base
    await planta(conn, HORA)
    await conn.execute("""INSERT INTO libro_cobertura(ts, venue, symbol, segundos, fotos)
        SELECT $1::timestamptz + m * interval '1 minute', 'okx_swap', 'BTC', 60, 600 FROM generate_series(0, 89) m""",
                       HORA)
    pases = {}
    for nombre_pase, texto in (("nuevo", None), ("viejo", sin_libro_honda(GUION.read_text()))):
        (tmp_path / nombre_pase).mkdir()
        corre, r = archivador(tmp_path / nombre_pase, schema, texto)
        p = corre()
        assert p.returncode == 0, p.stdout + p.stderr
        ficheros = {str(f.relative_to(r)): hashlib.sha256(f.read_bytes()).hexdigest() for f in r.rglob("*.tsv.gz")}
        pases[nombre_pase] = ([li[:5] for li in manifiesto(r)], ficheros)
    (m_nuevo, f_nuevo), (m_viejo, f_viejo) = pases["nuevo"], pases["viejo"]
    assert [li for li in m_nuevo if li[0] != "libro_honda"] == m_viejo
    assert {k: v for k, v in f_nuevo.items() if not k.startswith("libro-honda/")} == f_viejo
    assert [li[2] for li in m_viejo if li[0] == "libro_cobertura"][:2] == ["60", "30"]
    honda = [li for li in m_nuevo if li[0] == "libro_honda"]
    assert honda[0][1:3] == [iso(HORA), "720"] and all(li[2] == "0" for li in honda[1:]), honda
    assert len(honda) == len([k for k in f_nuevo if k.startswith("libro-honda/")]) >= 1


# --- (e) K115 ------------------------------------------------------------------------------------------------------

AHORA = "2026-10-19T21:40:00Z"


def _k115(monkeypatch):
    monkeypatch.setenv("K115_SUJETO", "local")
    monkeypatch.setenv("K115_REPO", str(ROOT))
    spec = importlib.util.spec_from_file_location(f"k115_{uuid.uuid4().hex[:6]}", K115 / "K115-archivo.py")
    k = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(k)
    return k


def escenario(k) -> tuple[str, list[str]]:
    """El escenario bueno de K115-control: solo symbol y ts, la base con lo que la poda le deja y el manifiesto hasta el
    pase de las 21:13Z; libro_honda sin NACE, desde el borde de su retencion."""
    ret = k.Sujeto().retencion()
    ahora = k.lee(AHORA)
    pase, h1 = ahora.replace(minute=13), timedelta(hours=1)
    sql, man = [], [CABECERA]
    for t in k.TABLAS:
        sql.append(f"CREATE TABLE {t} (symbol text NOT NULL, {k.TIEMPO.get(t, 'ts')} timestamptz NOT NULL);")
        h, vals = (k.lee(k.NACE[t]) if k.NACE[t] else k.techo(ahora - timedelta(hours=min(ret[t], 72)))), []  # las de 400 dias, nacidas hace 3
        while h < ahora:
            n = 1 + (int(h.timestamp()) // 3600 + len(t)) % 4
            for i in range(n):
                ts = h + timedelta(seconds=(i + 0.5) * 3600 / n)
                if ahora - timedelta(hours=ret[t]) <= ts:
                    vals.append(f"('{('BTC', 'ETH', 'SOL')[i % 3]}', '{k.iso(ts)}')")
            if h + h1 + timedelta(minutes=10) <= pase:
                man.append(f"{t}\t{k.iso(h)}\t{n}\t{100 * n}\t{hashlib.sha256(f'{t}{h}'.encode()).hexdigest()}\t"
                           f"{k.iso(h + h1 + timedelta(minutes=13))}")
            h += h1
        sql.append(f"INSERT INTO {t} VALUES {', '.join(vals)};")
    return "\n".join(sql), man


@pytest.fixture
async def base_k115(monkeypatch):
    if not os.getenv("TEST_DATABASE_URL"):
        pytest.skip("TEST_DATABASE_URL")
    k = _k115(monkeypatch)
    sql, man = escenario(k)
    conn = await asyncpg.connect(os.environ["TEST_DATABASE_URL"])
    schema = "l13k_" + uuid.uuid4().hex[:12]
    try:
        await conn.execute(f"CREATE SCHEMA {schema}; SET search_path={schema}")
        await conn.execute(sql)
        yield k, schema, man
    finally:
        await conn.execute(f"DROP SCHEMA {schema} CASCADE")
        await conn.close()


def juzga(tmp: Path, schema: str, lineas: list[str]) -> subprocess.CompletedProcess:
    (tmp / "M.tsv").write_text("\n".join(lineas) + "\n")
    return subprocess.run(["bash", str(K115 / "K115-el-archivo.sh")], capture_output=True, text=True, timeout=600,
                          env={**os.environ, "K115_SUJETO": "local", "K115_BASE": os.environ["TEST_DATABASE_URL"],
                               "K115_AHORA": AHORA, "K115_MANIFIESTO": str(tmp / "M.tsv"), "K115_REPO": str(ROOT),
                               "K115_PY": sys.executable, "PGOPTIONS": f"-c search_path={schema}"})


async def test_e_k115_cuenta_libro_honda(base_k115, tmp_path):
    k, schema, man = base_k115
    assert k.NACE["libro_honda"] is None and k.TABLAS["libro_honda"] == ("LIBRO_RETENTION_DAYS", 24, False)
    honda = [li for li in man if li.startswith("libro_honda\t")]
    assert len(honda) == 71  # 72 h de retencion menos la hora de las 21:00Z, que aun no ha cerrado
    r = juzga(tmp_path, schema, man)
    assert r.returncode == 0 and r.stdout.startswith("VERDE  K115 · el archivo: 11 tablas"), r.stdout[:600]
    m = re.search(r"libro_honda: 71 lineas desde 2026-10-16T22:00:00Z \(sin NACE\), (\d+) horas contadas contra la "
                  r"base \(retencion 72 h, borde 2026-10-16T22:00:00Z\)", r.stdout)
    assert m and int(m[1]) == 70, r.stdout  # de 10-16T23:00Z (tras el borde) a 10-19T20:00Z
    assert "no juzga" not in r.stdout

    # hoy en 140: el manifiesto sin libro_honda y la base con sus 72 h: (a), hora a hora
    r = juzga(tmp_path, schema, [li for li in man if not li.startswith("libro_honda\t")])
    assert r.returncode == 1 and r.stdout.startswith(
        "ROJO  K115 (a) libro_honda 2026-10-16T22:00:00Z: cerro hace 4240 min y no esta en el manifiesto; la base aun "
        "la tiene ("), r.stdout[:600]
    assert r.stdout.count("(a) libro_honda") == 30 and "y 40 mas" in r.stdout, r.stdout  # 70 horas exigibles

    # (b) una linea de libro_honda con una fila de mas
    malo = [re.sub(r"^(libro_honda\t2026-10-18T12:00:00Z\t)(\d+)", lambda x: f"{x[1]}{int(x[2]) + 1}", li)
            for li in man]
    assert malo != man
    r = juzga(tmp_path, schema, malo)
    assert r.returncode == 1 and re.match(r"ROJO  K115 \(b\) libro_honda 2026-10-18T12:00:00Z: el manifiesto dice "
                                          r"(\d+) filas y la base tiene (\d+)\n", r.stdout), r.stdout[:600]
