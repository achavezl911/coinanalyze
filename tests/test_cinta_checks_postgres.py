"""F2 PR 6 R1 · K104, K108 y K115 juzgan la regla NUEVA de la cinta, y los dos textos servidos la dicen.

PR 6 quito ORDERFLOW_TAPE_RETENTION_HOURS y los tres checks lo leian: con el arbol de la rama daban NO MEDIDO, y en 140
con la variable a 48 en el entorno K108 (e) daba un ROJO falso por cada dia guardado sin archivar mas de 50 h. Ahora
el parametro sale de UN sitio de app/ (CINTA_VENCE, app/orderflow.py) y el entorno no lo pisa:
  (a) los tres MIDEN sobre este arbol y dan VERDE con un estado que cumple la regla;
  (b) K108 (e): ROJO con una hija sin archivar de hace 4 dias, VERDE con una de hace 2 (sin_archivar), ROJO con una
      archivada que sigue tras la pasada siguiente; y lo mismo leyendo un release con la variable a 48 en su entorno
      (un bin/prod de mentira que sirve este arbol, un coinalyze.env plantado y el manifiesto);
  (c) REGLA_APERTURA y el por_que de /zona: sin «48 h» y con el numero de CINTA_VENCE.
R2 (auditoria del 12-14):
  D1 la gracia de una hija archivada corre desde lo ULTIMO: su archivo o las 00:00Z en que pasa a ser anteayer (la poda
     pasa una vez por hora: entre 00:00Z y su primera pasada no hay ROJO);
  C2 un release con CINTA_VENCE en otra forma es NO MEDIDO con la linea, en K108 y K115, y nunca la regla por horas
     (que solo vale para un release SIN CINTA_VENCE);
  C3 una linea de la cinta del manifiesto con menos de 6 columnas es NO MEDIDO con fichero:linea, no ValueError.
"""

from __future__ import annotations

import asyncio
import hashlib
import importlib.util
import os
import re
import subprocess
import sys
import urllib.parse
import uuid
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import asyncpg
import pytest
from borra_base import borra_base
from reloj_fijo import RelojFijo

from app import orderflow as of
from app import orderflow_lectura as lec

ROOT = Path(__file__).resolve().parents[1]
CHECKS = ROOT / "harness" / "checks"
SCHEMA_SQL = (ROOT / "sql/schema.sql").read_text(encoding="utf-8")
AHORA = datetime(2026, 12, 14, 10, 0, tzinfo=UTC)
CABECERA = "tabla\thora\tfilas\tbytes\tsha256\tescrito\n"
LINEA_B = 'B=/srv/coinanalyze/harness; . "$B/env"'


def _dsn() -> str:
    dsn = os.environ.get("TEST_DATABASE_URL")
    if not dsn:
        pytest.skip("TEST_DATABASE_URL is not configured")
    return dsn


def _con_base(dsn: str, base: str) -> str:
    p = urllib.parse.urlsplit(dsn)
    return f"{p.scheme}://{p.netloc}/{base}" + (f"?{p.query}" if p.query else "")


async def _base_nueva(ddl: str) -> tuple[str, str]:
    """Una base aparte (los checks miran public y su catalogo): (nombre, dsn)."""
    dsn, nombre = _dsn(), f"cinta_chk_{uuid.uuid4().hex[:12]}"
    adm = await asyncpg.connect(dsn)
    try:
        await adm.execute(f'CREATE DATABASE "{nombre}"')
    except asyncpg.InsufficientPrivilegeError:
        pytest.skip("el rol de las pruebas no puede crear bases")
    finally:
        await adm.close()
    c = await asyncpg.connect(_con_base(dsn, nombre))
    try:
        await c.execute(ddl)
    finally:
        await c.close()
    return nombre, _con_base(dsn, nombre)


async def _borra(nombre: str) -> None:
    adm = await asyncpg.connect(_dsn())
    try:
        await borra_base(adm, nombre)
    finally:
        await adm.close()


@pytest.fixture(scope="module")
def base_esquema():
    """sql/schema.sql entero en public, UNA vez por proceso: crear y tirar una base espera a un checkpoint."""
    nombre, dsn = asyncio.run(_base_nueva(SCHEMA_SQL))
    try:
        yield dsn
    finally:
        asyncio.run(_borra(nombre))


@pytest.fixture
async def base(base_esquema):
    """La base del modulo con la cinta sin ninguna hija."""
    c = await asyncpg.connect(base_esquema)
    await c.execute("SET TIME ZONE 'UTC'")
    await c.execute("""DO $$ DECLARE r record; BEGIN
        FOR r IN SELECT c.relname FROM pg_inherits i JOIN pg_class c ON c.oid = i.inhrelid
                  WHERE i.inhparent = 'orderflow_cinta'::regclass LOOP
          EXECUTE format('DROP TABLE %I', r.relname);
        END LOOP; END $$""")
    try:
        yield c, base_esquema
    finally:
        await c.close()


def _t(dia: date, horas: float = 0) -> datetime:
    return datetime(dia.year, dia.month, dia.day, tzinfo=UTC) + timedelta(hours=horas)


async def _hija(c, dia: date, filas: int = 6) -> None:
    await c.execute("SELECT ensure_temporal_partitions($1, 0, 0)", _t(dia))
    await c.executemany(
        "INSERT INTO orderflow_cinta(ts, venue, symbol, precio, base, usd, compra, id)"
        " VALUES ($1, 'binance_usdm', 'BTC', 100000, 0.01, 1000, true, $2)",
        [(_t(dia, 24 * k / filas + 0.5), f"{dia}-{k}") for k in range(filas)])


def _manifiesto(ruta: Path, archivadas: dict[date, datetime]) -> Path:
    """Las 24 horas de la cinta de cada dia, escritas a la hora dada; y las de celdas, que no archivan la cinta."""
    lineas = [f"{t}\t{d.isoformat()}T{h:02d}:00:00Z\t1\t1\t{'0' * 64}\t{e:%Y-%m-%dT%H:%M:%SZ}\n"
              for d, e in archivadas.items() for h in range(24) for t in ("orderflow_cinta", "orderflow_celda")]
    # la celda de un dia que la cinta no tiene archivado no lo archiva
    lineas += [f"orderflow_celda\t2026-12-10T{h:02d}:00:00Z\t1\t1\t{'0' * 64}\t2026-12-11T01:13:00Z\n" for h in range(24)]
    ruta.write_text(CABECERA + "".join(lineas), encoding="utf-8")
    return ruta


def _carga(nombre: str, fichero: str, monkeypatch, **env: str):
    """El ayudante del check, recien importado con su entorno (lo lee al importar)."""
    for k, v in env.items():
        monkeypatch.setenv(k, v)
    spec = importlib.util.spec_from_file_location(f"{nombre}_{uuid.uuid4().hex[:6]}", CHECKS / fichero)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def _prod_de_mentira(tmp: Path, manifiesto: Path, release: Path = ROOT, env48: bool = True) -> Path:
    """Un arnes cuyo bin/prod sirve ESTE arbol (o `release`) como release de 140, un coinalyze.env con la variable vieja
    a 48 (o sin ella) y el manifiesto plantado: lo que hoy leeria K108/K115 de un 140 desplegado con su entorno de antes."""
    env = tmp / "coinalyze.env"
    tmp.mkdir(exist_ok=True)
    env.write_text("ORDERFLOW_TAPE_RETENTION_HOURS=48\n" * env48 + "ORDERFLOW_CELL_RETENTION_DAYS=30\n", encoding="utf-8")
    (tmp / "bin").mkdir()
    prod = tmp / "bin" / "prod"
    prod.write_text("#!/bin/sh\n"
                    f"c=$(printf '%s' \"$1\" | sed -e 's#/opt/coinalyze/current#{release}#g' "
                    f"-e 's#/etc/coinalyze/coinalyze.env#{env}#g' "
                    f"-e 's#/var/lib/coinalyze/archivo/MANIFIESTO.tsv#{manifiesto}#g')\n"
                    'exec sh -c "$c"\n', encoding="utf-8")
    prod.chmod(0o755)
    return tmp


# --- K108 (e) -------------------------------------------------------------------------------------------------------

async def _k108_estado(c, tmp: Path, *, cuatro_dias: bool = False, archivada: datetime | None = None) -> Path:
    """Hoy, manana y ayer; anteayer (12-12) sin archivar o archivada a la hora dada; y, si se pide, 12-10 sin archivar."""
    hoy = AHORA.date()
    await c.execute("SELECT ensure_temporal_partitions($1, 0, 1)", AHORA)
    for d in (hoy, hoy - timedelta(days=1), hoy - timedelta(days=2)) + ((hoy - timedelta(days=4),) if cuatro_dias else ()):
        await _hija(c, d)
    return _manifiesto(tmp / "MANIFIESTO.tsv", {hoy - timedelta(days=2): archivada} if archivada else {})


def _k108_juzga(monkeypatch, tmp: Path, dsn: str, manifiesto: Path, *, prod: bool,
                ahora: datetime = AHORA) -> tuple[list[str], str]:
    if prod:
        k = _carga("k108", "K108-orderflow.py", monkeypatch, K108_SUJETO="produccion",
                   K108_HARNESS=str(_prod_de_mentira(tmp / "h", manifiesto)), ORDERFLOW_TAPE_RETENTION_HOURS="48")
    else:
        k = _carga("k108", "K108-orderflow.py", monkeypatch, K108_SUJETO="local", K108_REPO=str(ROOT),
                   K108_BASE=dsn, K108_MANIFIESTO=str(manifiesto), ORDERFLOW_TAPE_RETENTION_HOURS="48")
    ret = k.retencion()  # con el arbol de PR 6 v2 esto era Canal: «no se pudo leer la retencion ...» -> NO MEDIDO
    assert ret["cinta_h"] is None, f"la cinta sigue juzgandose por horas: {ret}"
    assert ret["cinta_vence_h"] == of.CINTA_VENCE // timedelta(hours=1)
    return k.juzga_retencion(dsn, ahora)


@pytest.mark.parametrize("prod", [False, True], ids=["arbol", "release_con_env_48"])
async def test_a_b_k108_mide_y_da_verde_con_una_sin_archivar_de_2_dias(base, tmp_path, monkeypatch, prod) -> None:
    c, dsn = base
    m = await _k108_estado(c, tmp_path)
    rojos, info = _k108_juzga(monkeypatch, tmp_path, dsn, m, prod=prod)
    assert rojos == [], rojos
    assert "3 hijas anteriores" not in info and "1 hijas anteriores; sin_archivar: 20261212:24h" in info, info


@pytest.mark.parametrize("prod", [False, True], ids=["arbol", "release_con_env_48"])
async def test_b_k108_rojo_con_una_sin_archivar_de_4_dias(base, tmp_path, monkeypatch, prod) -> None:
    c, dsn = base
    m = await _k108_estado(c, tmp_path, cuatro_dias=True)
    rojos, _ = _k108_juzga(monkeypatch, tmp_path, dsn, m, prod=prod)
    assert rojos == ["(e) orderflow_cinta_p20261210 vencida sin archivar: su dia acabo hace 82 h (> 72 h) y el manifiesto "
                     f"no tiene 24 de sus 24 horas: {','.join(f'{h:02d}' for h in range(24))}"], rojos


@pytest.mark.parametrize("prod", [False, True], ids=["arbol", "release_con_env_48"])
async def test_b_k108_rojo_con_una_archivada_que_sigue_tras_la_pasada(base, tmp_path, monkeypatch, prod) -> None:
    c, dsn = base
    m = await _k108_estado(c, tmp_path, archivada=datetime(2026, 12, 13, 1, 13, tzinfo=UTC))
    rojos, _ = _k108_juzga(monkeypatch, tmp_path, dsn, m, prod=prod)
    assert rojos == ["(e) orderflow_cinta_p20261212 sigue: el manifiesto lista sus 24 horas desde 2026-12-13T01:13:00Z, "
                     "es anteayer desde 2026-12-14T00:00:00Z y la pasada siguiente a lo ultimo la tenia que tirar "
                     "(+ 2:00:00)"], rojos


async def test_b_k108_archivada_hace_30_min_aun_espera_a_la_pasada(base, tmp_path, monkeypatch) -> None:
    c, dsn = base
    m = await _k108_estado(c, tmp_path, archivada=AHORA - timedelta(minutes=30))
    rojos, info = _k108_juzga(monkeypatch, tmp_path, dsn, m, prod=False)
    assert rojos == [] and "1 hijas anteriores; sin_archivar: -" in info, (rojos, info)


# R2 D1: la hija del 12-12 pasa a ser anteayer el 12-14 00:00Z; en 140 su hora 23 se archiva a las 00:13Z y la poda
# pasa una vez por hora. La gracia corre desde lo ultimo: el archivo o el paso a anteayer. Las de 00:13 son las de 140
# (R1 daba ROJO a las 00:05 y 00:45: 23 h desde el archivo); las de 23:13, las del encargo.
@pytest.mark.parametrize(("archivada", "reloj", "rojo"), [
    (datetime(2026, 12, 13, 0, 13, tzinfo=UTC), datetime(2026, 12, 14, 0, 5, tzinfo=UTC), False),
    (datetime(2026, 12, 13, 0, 13, tzinfo=UTC), datetime(2026, 12, 14, 0, 45, tzinfo=UTC), False),
    (datetime(2026, 12, 13, 0, 13, tzinfo=UTC), datetime(2026, 12, 14, 2, 30, tzinfo=UTC), True),
    (datetime(2026, 12, 13, 23, 13, tzinfo=UTC), datetime(2026, 12, 14, 0, 5, tzinfo=UTC), False),
    (datetime(2026, 12, 13, 23, 13, tzinfo=UTC), datetime(2026, 12, 14, 0, 45, tzinfo=UTC), False),
    (datetime(2026, 12, 13, 23, 13, tzinfo=UTC), datetime(2026, 12, 14, 2, 30, tzinfo=UTC), True),
    (datetime(2026, 12, 14, 1, 30, tzinfo=UTC), datetime(2026, 12, 14, 3, 0, tzinfo=UTC), False),
    (datetime(2026, 12, 14, 1, 30, tzinfo=UTC), datetime(2026, 12, 14, 3, 45, tzinfo=UTC), True),
], ids=["140-0005", "140-0045", "140-0230", "antes-0005", "antes-0045", "antes-0230", "tarde-0300", "tarde-0345"])
async def test_d1_k108_la_gracia_corre_desde_que_es_anteayer(base, tmp_path, monkeypatch, archivada, reloj, rojo) -> None:
    c, dsn = base
    m = await _k108_estado(c, tmp_path, archivada=archivada)
    rojos, info = _k108_juzga(monkeypatch, tmp_path, dsn, m, prod=False, ahora=reloj)
    if rojo:
        assert rojos == [f"(e) orderflow_cinta_p20261212 sigue: el manifiesto lista sus 24 horas desde "
                         f"{archivada:%Y-%m-%dT%H:%M:%SZ}, es anteayer desde 2026-12-14T00:00:00Z y la pasada siguiente "
                         "a lo ultimo la tenia que tirar (+ 2:00:00)"], rojos
    else:
        assert rojos == [] and "1 hijas anteriores; sin_archivar: -" in info, (rojos, info)


# R2 C2: CINTA_VENCE en otra forma -> NO MEDIDO con su linea; la regla por horas solo para un release sin CINTA_VENCE.
FORMAS = {"days": "CINTA_VENCE = timedelta(days=3)", "anotada": "CINTA_VENCE: timedelta = timedelta(hours=72)"}


def _release(tmp: Path, linea: str | None) -> tuple[Path, int]:
    """Un release plantado: este config.py y este orderflow.py con la linea de CINTA_VENCE cambiada (None: quitada)."""
    lineas = (ROOT / "app/orderflow.py").read_text(encoding="utf-8").split("\n")
    n = next(i for i, x in enumerate(lineas, 1) if x.startswith("CINTA_VENCE = timedelta(hours="))
    if linea is None:
        del lineas[n - 1]
    else:
        lineas[n - 1] = linea
    (tmp / "app").mkdir(parents=True)
    (tmp / "app/config.py").write_text((ROOT / "app/config.py").read_text(encoding="utf-8"), encoding="utf-8")
    (tmp / "app/orderflow.py").write_text("\n".join(lineas), encoding="utf-8")
    return tmp, n


@pytest.mark.parametrize("env48", [False, True], ids=["sin_env", "env_48"])
@pytest.mark.parametrize("forma", sorted(FORMAS))
def test_c2_k108_cinta_vence_no_leible_es_no_medido(tmp_path, monkeypatch, forma, env48) -> None:
    rel, n = _release(tmp_path / "rel", FORMAS[forma])
    motivo = rf"^CINTA_VENCE con forma no leible en app/orderflow\.py:{n} "
    prod = _carga("k108", "K108-orderflow.py", monkeypatch, K108_SUJETO="produccion", K108_HARNESS=str(
        _prod_de_mentira(tmp_path / "h", tmp_path / "M.tsv", release=rel, env48=env48)))
    local = _carga("k108", "K108-orderflow.py", monkeypatch, K108_SUJETO="local", K108_REPO=str(rel),
                   **({"ORDERFLOW_TAPE_RETENTION_HOURS": "48"} if env48 else {}))
    for k in (prod, local):
        with pytest.raises(Exception, match=motivo) as exc:  # R1: la regla vieja (cinta_h 48) o Canal
            k.retencion()
        assert type(exc.value).__name__ == "NoMedido", exc.value


@pytest.mark.parametrize("env48", [False, True], ids=["sin_env", "env_48"])
@pytest.mark.parametrize("forma", sorted(FORMAS))
def test_c2_k115_cinta_vence_no_leible_es_no_medido(tmp_path, monkeypatch, capsys, forma, env48) -> None:
    rel, n = _release(tmp_path / "rel", FORMAS[forma])
    man = _manifiesto(tmp_path / "M.tsv", {})
    motivo = f"NO MEDIDO: K115 CINTA_VENCE con forma no leible en app/orderflow.py:{n}: "
    k = _carga("k115", "K115-archivo.py", monkeypatch, K115_SUJETO="produccion", K115_HARNESS=str(
        _prod_de_mentira(tmp_path / "h", man, release=rel, env48=env48)))
    assert k.juzga() == 2
    assert capsys.readouterr().out.startswith(motivo)
    k = _carga("k115", "K115-archivo.py", monkeypatch, K115_SUJETO="local", K115_REPO=str(rel),
               K115_MANIFIESTO=str(man), **({"ORDERFLOW_TAPE_RETENTION_HOURS": "48"} if env48 else {}))
    assert k.juzga() == 2
    assert capsys.readouterr().out.startswith(motivo)


def test_c2_release_sin_cinta_vence_con_env_48_sigue_la_regla_vieja(tmp_path, monkeypatch) -> None:
    rel, _ = _release(tmp_path / "rel", None)
    h = _prod_de_mentira(tmp_path / "h", tmp_path / "M.tsv", release=rel)
    k = _carga("k108", "K108-orderflow.py", monkeypatch, K108_SUJETO="produccion", K108_HARNESS=str(h))
    ret = k.retencion()
    assert ret["cinta_vence_h"] is None and ret["cinta_h"] == 48, ret
    k = _carga("k115", "K115-archivo.py", monkeypatch, K115_SUJETO="produccion", K115_HARNESS=str(h))
    assert k.Sujeto().retencion()["orderflow_cinta"] == 48


# R2 C3: una linea de la cinta del manifiesto con 5 columnas -> NO MEDIDO con fichero:linea (antes, ValueError).
@pytest.mark.parametrize("prod", [False, True], ids=["arbol", "release_con_env_48"])
async def test_c3_k108_linea_de_5_columnas_es_no_medido(base, tmp_path, monkeypatch, prod) -> None:
    c, dsn = base
    m = await _k108_estado(c, tmp_path, archivada=datetime(2026, 12, 13, 1, 13, tzinfo=UTC))
    texto = m.read_text(encoding="utf-8")
    m.write_text(texto.replace("orderflow_cinta\t2026-12-12T05:00:00Z\t1\t1\t", "orderflow_cinta\t2026-12-12T05:00:00Z\t1\t"),
                 encoding="utf-8")
    n = next(i for i, x in enumerate(texto.split("\n"), 1) if x.startswith("orderflow_cinta\t2026-12-12T05:"))
    fichero = "/var/lib/coinalyze/archivo/MANIFIESTO.tsv" if prod else str(m)
    with pytest.raises(Exception, match=re.escape(f"{fichero}:{n} (5 columnas)")) as exc:
        _k108_juzga(monkeypatch, tmp_path, dsn, m, prod=prod)
    assert type(exc.value).__name__ == "NoMedido", exc.value  # la clase del modulo recien cargado


# --- K104 -----------------------------------------------------------------------------------------------------------

def _k104(tmp: Path, dsn: str, env_viejo: bool, reloj: RelojFijo) -> subprocess.CompletedProcess:
    """K104 con sujeto local y las retenciones de ESTE arbol: las del config.py (como su lectura de 140 cuando el
    coinalyze.env no las pone), y con env_viejo ademas la variable quitada a 48."""
    (tmp / "h").mkdir(exist_ok=True)
    (tmp / "h" / "env").write_text("")
    chk = tmp / "K104.sh"
    texto = (CHECKS / "K104-el-dia-cerrado-que-encoge.sh").read_text()
    assert LINEA_B in texto, "la linea B del check cambio: el banco no muerde"
    chk.write_text(texto.replace(LINEA_B, f'B={tmp / "h"}; . "$B/env"'))
    decl = CHECKS / "K104-tablas.tsv"
    cfg = (ROOT / "app/config.py").read_text()
    vars_ = {re.sub(r"@.*", "", x) for x in re.findall(r"^\S+\t\S+\t(?:horas|dias):([A-Z][A-Z_@0-9-]*)", decl.read_text(), re.M)}
    ret = [f"{v}={m[1]}" for v in sorted(vars_) if (m := re.search(rf"^ *{v} *:.*default=(\d+)", cfg, re.M))]
    if env_viejo:
        ret.append("ORDERFLOW_TAPE_RETENTION_HOURS=48")
    (tmp / "ret.env").write_text("\n".join(ret) + "\n")
    return subprocess.run(["bash", str(chk)], capture_output=True, text=True, timeout=600,
                          env={**os.environ, "PATH": reloj.date_de(tmp / "falsos"), "K104_SUJETO": "local", "K104_BASE": dsn, "K104_TABLAS": str(decl),
                               "K104_RETENCIONES": str(tmp / "ret.env"), "K104_CENSO": str(tmp / "censo.tsv")})


@pytest.mark.parametrize("env_viejo", [False, True], ids=["arbol", "con_env_48"])
async def test_a_k104_mide_ayer_y_no_juzga_el_drop_de_antes(base, tmp_path, reloj, env_viejo) -> None:
    c, dsn = base
    hoy = reloj.instante.date()  # el HOY de K104 es date -u: el de `reloj`
    for d in (hoy, hoy - timedelta(days=1), hoy - timedelta(days=2)):
        await _hija(c, d)
    r = _k104(tmp_path, dsn, env_viejo, reloj)
    assert r.returncode == 2 and "solo ha podido SEMBRAR" in r.stdout, r.stdout[:400]
    ayer = f"orderflow_cinta\t{hoy - timedelta(days=1)}\t6"
    assert ayer in (tmp_path / "censo.tsv").read_text(), "K104 no juzga el ayer de la cinta"
    await c.execute(f"DROP TABLE orderflow_cinta_p{hoy - timedelta(days=2):%Y%m%d}")  # el DROP de la regla
    r = _k104(tmp_path, dsn, env_viejo, reloj)
    assert r.returncode == 0 and r.stdout.startswith("ningun dia cerrado encogio"), r.stdout[:400]
    await c.execute(f"DELETE FROM orderflow_cinta_p{hoy - timedelta(days=1):%Y%m%d} WHERE id LIKE '%-0'")
    r = _k104(tmp_path, dsn, env_viejo, reloj)
    assert r.returncode == 1 and re.search(rf"orderflow_cinta +{hoy - timedelta(days=1)} +antes 6 +ahora 5", r.stdout), \
        r.stdout[:400]


# --- K115 -----------------------------------------------------------------------------------------------------------

def test_a_k115_lee_la_regla_nueva_tambien_con_env_48(tmp_path, monkeypatch) -> None:
    n = of.CINTA_VENCE // timedelta(hours=1)
    k = _carga("k115", "K115-archivo.py", monkeypatch, K115_SUJETO="local", K115_REPO=str(ROOT),
               ORDERFLOW_TAPE_RETENTION_HOURS="48")
    assert k.Sujeto().retencion()["orderflow_cinta"] == n + 24
    h = _prod_de_mentira(tmp_path, _manifiesto(tmp_path / "M.tsv", {}))
    k = _carga("k115", "K115-archivo.py", monkeypatch, K115_SUJETO="produccion", K115_HARNESS=str(h))
    assert k.Sujeto().retencion()["orderflow_cinta"] == n + 24


async def test_a_k115_mide_y_da_verde_con_la_cinta_de_la_regla(tmp_path, monkeypatch) -> None:
    """El escenario bueno de K115-control (solo symbol y ts; reloj a 2026-10-19T21:40Z), con la cinta desde lo que la
    regla deja: CINTA_VENCE + 24 h."""
    k = _carga("k115", "K115-archivo.py", monkeypatch, K115_SUJETO="local", K115_REPO=str(ROOT))
    ret = k.Sujeto().retencion()
    ahora = k.lee("2026-10-19T21:40:00Z")
    pase, h1 = ahora.replace(minute=13), timedelta(hours=1)
    sql = [f"CREATE TABLE {t} (symbol text NOT NULL, {k.TIEMPO.get(t, 'ts')} timestamptz NOT NULL);" for t in k.TABLAS]
    man = [CABECERA.strip()]
    for t in k.TABLAS:
        h, vals = (k.lee(k.NACE[t]) if k.NACE[t] else k.techo(ahora - timedelta(hours=min(ret[t], 72)))), []  # las de 400 dias, nacidas hace 3
        while h < ahora:
            n = 1 + (int(h.timestamp()) // 3600 + len(t)) % 4
            vals += [f"('{('BTC', 'ETH', 'SOL')[i % 3]}', '{k.iso(h + timedelta(seconds=(i + 0.5) * 3600 / n))}')"
                     for i in range(n) if ahora - timedelta(hours=ret[t]) <= h + timedelta(seconds=(i + 0.5) * 3600 / n)]
            if h + h1 + timedelta(minutes=10) <= pase:
                man.append(f"{t}\t{k.iso(h)}\t{n}\t{100 * n}\t{hashlib.sha256(f'{t}{h}'.encode()).hexdigest()}\t"
                           f"{k.iso(h + h1 + timedelta(minutes=13))}")
            h += h1
        sql.append(f"INSERT INTO {t} VALUES {', '.join(vals)};")
    nombre, dsn = await _base_nueva("\n".join(sql))
    try:
        (tmp_path / "M.tsv").write_text("\n".join(man) + "\n")
        r = subprocess.run(["bash", str(CHECKS / "K115-el-archivo.sh")], capture_output=True, text=True, timeout=600,
                           env={**os.environ, "K115_SUJETO": "local", "K115_BASE": dsn, "K115_AHORA": k.iso(ahora),
                                "K115_MANIFIESTO": str(tmp_path / "M.tsv"), "K115_REPO": str(ROOT),
                                "K115_PY": sys.executable, "ORDERFLOW_TAPE_RETENTION_HOURS": "48"})
    finally:
        await _borra(nombre)
    assert r.returncode == 0 and r.stdout.startswith("VERDE  K115"), r.stdout[:400]
    assert re.search(rf"orderflow_cinta: \d+ lineas desde .*, \d+ horas contadas contra la base \(retencion "
                     rf"{of.CINTA_VENCE // timedelta(hours=1) + 24} h,", r.stdout), r.stdout[:800]


# --- los textos -----------------------------------------------------------------------------------------------------

def test_c_los_textos_dicen_la_regla_con_el_numero_de_la_poda() -> None:
    n = of.CINTA_VENCE // timedelta(hours=1)
    for nombre in ("REGLA_APERTURA", "POR_QUE_SIN_ORDEN"):
        texto = getattr(lec, nombre, "")
        assert "48 h" not in texto, texto
        assert f"hoy y ayer (UTC); los dias anteriores, hasta que esten archivados y como mucho {n} h tras su fin" \
            in texto, texto
    assert "48 h" not in (ROOT / "app/orderflow_lectura.py").read_text(encoding="utf-8")
    # y siguen al parametro: con otro CINTA_VENCE antes de importar la lectura, otro numero
    r = subprocess.run([sys.executable, "-c", (
        "from datetime import timedelta; import app, app.orderflow as o; o.CINTA_VENCE = timedelta(hours=61); "
        "import app.orderflow_lectura as l; print(app.__file__); print(l.REGLA_APERTURA); print(l.POR_QUE_SIN_ORDEN)")],
        capture_output=True, text=True, cwd=ROOT, timeout=120)
    lineas = r.stdout.splitlines()
    assert r.returncode == 0 and lineas[0].startswith(str(ROOT)), (r.returncode, r.stderr[-400:])
    assert all("como mucho 61 h tras su fin" in x for x in lineas[1:3]), lineas
