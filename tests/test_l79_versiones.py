"""L79 · una hora archivada mas de una vez: cada lector del archivo se queda con su ultima version, y con una sola."""

from __future__ import annotations

import gzip
import hashlib
import importlib.util
import os
import subprocess
import sys
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
import test_archivo_libro_honda as ta
from test_archivo_libro_honda import base  # noqa: F401

from app import orderflow as of

ROOT = Path(__file__).resolve().parents[1]
H1 = timedelta(hours=1)
iso = ta.iso
H = datetime(2026, 10, 21, 7, tzinfo=UTC)


def ruta(r: Path, hora: datetime, v: int = 1, carpeta: str = "cinta", tabla: str = "orderflow_cinta") -> Path:
    return r / carpeta / f"{hora:%Y-%m-%d}" / f"{tabla}-{hora:%Y%m%dT%H}Z{'' if v == 1 else f'.v{v}'}.tsv.gz"


def escribe(r: Path, hora: datetime, v: int, filas: int, lineas: list[str] | None = None) -> str:
    """Un fichero de cinta y su linea del manifiesto."""
    f = ruta(r, hora, v)
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_bytes(gzip.compress("".join(f"{x}\n" for x in lineas or [f"{v}"] * filas).encode()))
    return f"orderflow_cinta\t{iso(hora)}\t{filas}\t{f.stat().st_size}\t{hashlib.sha256(f.read_bytes()).hexdigest()}\t2026-10-2{v}T00:00:00Z"


def test_la_poda_y_k108_leen_la_ultima_version(tmp_path, monkeypatch):
    man = tmp_path / "M.tsv"
    lineas = [ta.CABECERA, escribe(tmp_path, H, 1, 3), escribe(tmp_path, H + H1, 1, 5), escribe(tmp_path, H, 2, 4)]
    man.write_text("\n".join(lineas) + "\n")
    assert of.horas_archivadas(str(man)) == {iso(H): 4, iso(H + H1): 5}
    man.write_text("\n".join([*lineas, "orderflow_cinta\t" + iso(H) + "\t9"]) + "\n")  # cortada: vale la anterior
    assert of.horas_archivadas(str(man))[iso(H)] == 4
    man.write_text("\n".join(lineas) + "\n")
    monkeypatch.setenv("K108_SUJETO", "local")
    monkeypatch.setenv("K108_MANIFIESTO", str(man))
    k108 = carga(ROOT / "harness/checks/K108-orderflow.py")
    assert k108.manifiesto_cinta("x") == {iso(H): "2026-10-22T00:00:00Z", iso(H + H1): "2026-10-21T00:00:00Z"}


def carga(f: Path):
    spec = importlib.util.spec_from_file_location(f"l79_{uuid.uuid4().hex[:8]}", f)
    m = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = m
    spec.loader.exec_module(m)
    return m


@pytest.mark.parametrize(("filas", "malas"), [((3, 4), False), ((3, 4, 5), False), ((3, 3), True), ((4, 3), True), ((3, 5, 4), True)])
def test_k115_acepta_otra_linea_solo_si_trae_mas_filas(filas, malas):
    k = carga(ROOT / "harness/checks/K115-archivo.py")
    texto = "\n".join([ta.CABECERA, *(f"libro_foto\t{iso(H)}\t{n}\t9\t{'a' * 64}\t2026-10-21T08:1{i}:00Z" for i, n in enumerate(filas))])
    m, mal = k.parsea(texto)
    assert m["libro_foto", iso(H)][0] == filas[-1]
    assert mal == ([f"libro_foto {iso(H)} esta {len(filas)} veces"] if malas else [])


def test_el_extractor_y_el_banco_de_carga_cogen_la_ultima_version(tmp_path):
    for v in (1, 2, 10):
        escribe(tmp_path, H, v, v)
    escribe(tmp_path, H + H1, 1, 1)
    X = carga(ROOT / "scripts/anatomia_extrae.py")
    B = carga(ROOT / "tools/banco_carga/banco.py")
    assert X.fichero(tmp_path, "cinta", "2026-10-21", 7) == ruta(tmp_path, H, 10)
    assert X.fichero(tmp_path, "cinta", "2026-10-21", 8) == ruta(tmp_path, H + H1)
    assert X.fichero(tmp_path, "cinta", "2026-10-21", 9) == ruta(tmp_path, H + 2 * H1)  # la que falta sigue faltando
    assert B.ultimas(ruta(tmp_path, H).parent) == [ruta(tmp_path, H, 10), ruta(tmp_path, H + H1)]


def test_recupera_honda_no_toca_una_hora_con_versiones(tmp_path):
    k = carga(ROOT / "tools/archivo/recupera_honda.py")
    raiz = tmp_path / "coinalyze"
    raiz.mkdir()
    (tmp_path / ".DISCO-ARCHIVO").touch()
    linea = f"libro_honda\t{iso(H)}\t%d\t9\t{'a' * 64}\t2026-10-21T08:12:00Z"
    (raiz / "MANIFIESTO.tsv").write_text("\n".join([ta.CABECERA, linea % 1, linea % 2]) + "\n")
    a = k.Archivo(tmp_path)
    assert a.listadas() == {iso(H)} and not a.fichero(H + H1)
    f = ruta(raiz, H + H1, 2, "libro-honda", "libro_honda")
    f.parent.mkdir(parents=True)
    f.touch()
    assert a.fichero(H + H1)


def test_k01b_no_lee_el_archivo_por_horas():
    assert "MANIFIESTO.tsv" not in (ROOT / "harness/checks/K01b-respaldo-cifrado.sh").read_text()


@pytest.mark.parametrize("con_manifiesto", [True, False])
async def test_restaura_carga_solo_la_ultima_version(base, tmp_path, con_manifiesto):  # noqa: F811
    conn, schema = base
    hora = datetime.now(UTC).replace(minute=0, second=0, microsecond=0) - 4 * H1
    await conn.execute("SELECT ensure_temporal_partitions($1, 0, 0)", hora)
    lineas = [ta.CABECERA]
    for v in (1, 2):
        lineas.append(escribe(tmp_path, hora, v, v, [f"{hora:%Y-%m-%d %H}:00:0{i}+00\tokx_swap\tBTC\t1\t1\t1\tt\t{i}" for i in range(v)]))
    # la 3 se quedo sin su linea: con el manifiesto no existe; sin el, es la mayor de la carpeta y esta entera
    escribe(tmp_path, hora, 3, 3, [f"{hora:%Y-%m-%d %H}:00:0{i}+00\tokx_swap\tBTC\t1\t1\t1\tt\t{i}" for i in range(3)])
    man = tmp_path / "M.tsv"
    man.write_text("\n".join(lineas) + "\n")
    p = subprocess.run(["bash", str(ta.RESTAURA), str(ruta(tmp_path, hora)), os.environ["TEST_DATABASE_URL"],
                        *([str(man)] if con_manifiesto else [])],
                       env={**os.environ, "PGOPTIONS": f"-c search_path={schema},public"}, capture_output=True, text=True, timeout=120)
    n = 2 if con_manifiesto else 3
    assert p.returncode == 0, p.stdout + p.stderr
    assert f"tiene {n} versiones; se carga la ultima, no la 1" in p.stderr
    assert await conn.fetchval("SELECT count(*) FROM orderflow_cinta") == n
    p = ta.restaura(schema, ruta(tmp_path, hora, 3), man)
    assert p.returncode == 1 and "(version 3) no esta en" in p.stderr
