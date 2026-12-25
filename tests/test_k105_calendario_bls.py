"""CAL-4 · K105 f pregunta a macro_event hasta donde hay BLS.

El fichero del reglamento declara hasta donde estan TODOS los eventos de importancia alta, y los de
BLS no van en el: salen de macro_event. Sin ellos la cobertura no es cierta y f sale NO MEDIDO (rc 2),
con las dos fechas; nunca VERDE. El tramo que se pide es [ahora, ahora + caducidad maxima], o hasta
cubre_hasta si llega antes. K105-control.bash planta lo mismo por el guion entero.
"""

from __future__ import annotations

import importlib.util
import json
import os
import shutil
import sys
import uuid
from datetime import timedelta
from pathlib import Path

import asyncpg
import pytest

from app.entradas import reglamento as R

ROOT = Path(__file__).resolve().parents[1]
FICHERO = ROOT / "harness" / "checks" / "K105-registro.py"
AHORA = "2027-01-04T12:00:00Z"  # con cal-4 vigente: el tramo acaba el 2027-01-07T12:00:00Z
CUBRE = "2027-03-31T23:59:59Z"
VERIFY = 70  # los caracteres de la primera linea que deja harness/bin/verify


@pytest.fixture
def k105():
    spec = importlib.util.spec_from_file_location("k105_registro", FICHERO)
    modulo = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modulo)
    return modulo


def _mas(texto: str, **plazo) -> str:
    return (R.instante(texto) + timedelta(**plazo)).strftime("%Y-%m-%dT%H:%M:%SZ")


def _corre(k105, tmp_path, monkeypatch, capsys, *, bls, ahora: str = AHORA, retencion: str = "90",
           disparadores: list | None = None) -> tuple[int, list[str]]:
    """main() con lo que el guion deja en su directorio: base bien puesta y ninguna fila."""
    doc = R.cargar()
    monkeypatch.setattr(k105, "bls_guardado", lambda sujeto: bls, raising=False)
    d = tmp_path / uuid.uuid4().hex
    d.mkdir()
    shutil.copy(ROOT / "config/entradas/reglamento.json", d / "reglamento.json")
    shutil.copy(ROOT / "config/entradas/codigo.json", d / "codigo.json")
    registradas = [{**f, "contenido": R.canonico(f["contenido"])} for f in R.registros_esperados(doc)]
    if disparadores is None:
        disparadores = []
        for tabla in k105.TABLAS:
            lanza = {"tabla": tabla, "nombre": "x", "activo": "O", "funcion": "f",
                     "fuente": "RAISE EXCEPTION append-only"}
            disparadores += [
                {**lanza, "tipo": k105.ANTES | k105.FILA | k105.UPDATE | k105.DELETE},
                {**lanza, "tipo": k105.ANTES | k105.TRUNCATE}]
        disparadores.append({"tabla": "entrada_registro", "nombre": "y", "activo": "O", "funcion": "g",
                             "tipo": k105.ANTES | k105.FILA | k105.INSERT,
                             "fuente": "clock_timestamp EN001 EN002"})
    for nombre, texto in {
        "sujeto": "local:prueba", "ventana_dias": "7", "ahora": ahora, "retencion": retencion,
        "registradas.json": json.dumps(registradas), "disparadores.json": json.dumps(disparadores),
        "velas.json": json.dumps(dict(comparadas=0, difieren=0)),  # el .sh la escribe siempre; sin ella no se sabe: NO MEDIDO (CTL1)
    }.items():
        (d / nombre).write_text(texto + "\n", encoding="utf-8")
    monkeypatch.setattr(sys, "argv", ["K105-registro.py", str(d), str(ROOT)])
    rc = k105.main()
    return rc, capsys.readouterr().out.splitlines()


def _de_f(lineas: list[str]) -> list[str]:
    """La linea del brazo f y las que cuelgan de ella."""
    i = next(n for n, x in enumerate(lineas) if x.startswith("  f "))
    fin = next(n for n in range(i + 1, len(lineas)) if not lineas[n].startswith("      "))
    return lineas[i:fin]


def test_sin_bls_despues_del_tramo_f_no_se_mide_y_dice_las_dos_fechas(k105, tmp_path, monkeypatch, capsys):
    """Lo que tenia produccion el 2026-12-22: nada de BLS despues del 12-15."""
    rc, lineas = _corre(k105, tmp_path, monkeypatch, capsys, bls={"hasta": "2026-12-15T13:30:00Z"})
    dice = f"BLS solo hasta 2026-12-15T13:30:00Z en macro_event, y el calendario manual dice cubrir hasta {CUBRE}"
    assert rc == 2
    assert lineas[0][:VERIFY] == "NO MEDIDO: K105 f (calendario): BLS solo hasta 2026-12-15T13:30:00Z en"
    assert lineas[0] == f"NO MEDIDO: K105 f (calendario): {dice} (juzgado: local:prueba)"
    assert _de_f(lineas) == ["  f calendario   NO MEDIDO · 0 fallo(s)", f"      {dice}"]


@pytest.mark.parametrize("sobra_s, medido", [(-1, False), (0, False), (1, True)])
def test_el_ultimo_bls_tiene_que_ser_posterior_a_ahora_mas_la_caducidad(
        k105, tmp_path, monkeypatch, capsys, sobra_s, medido):
    ultimo = _mas(AHORA, days=3, seconds=sobra_s)
    rc, lineas = _corre(k105, tmp_path, monkeypatch, capsys, bls={"hasta": ultimo})
    assert rc == 2  # sin DISPARADOS ni SOMBRAS no hay VERDE: el brazo f se ve en su linea
    assert lineas[0].startswith("NO MEDIDO: a b e f VERDE;" if medido else "NO MEDIDO: K105 f ")
    assert _de_f(lineas)[0] == f"  f calendario   {'VERDE' if medido else 'NO MEDIDO'} · 0 fallo(s)"


@pytest.mark.parametrize("sobra_s, medido", [(-1, False), (0, False), (1, True)])
def test_si_cubre_hasta_llega_antes_a_bls_solo_se_le_pide_llegar_ahi(
        k105, tmp_path, monkeypatch, capsys, sobra_s, medido):
    """El 2027-03-30 cal-4 ya no cubre tres dias: eso es ROJO, y lo sigue siendo; lo que falte de BLS
    se mira contra cubre_hasta, no contra un dia que el calendario ni siquiera dice cubrir."""
    rc, lineas = _corre(k105, tmp_path, monkeypatch, capsys, ahora="2027-03-30T00:00:00Z",
                        bls={"hasta": _mas(CUBRE, seconds=sobra_s)})
    de_f = _de_f(lineas)
    assert rc == 1 and lineas[0].startswith("ROJO  K105 f (calendario): el calendario vigente (cal-4)")
    assert de_f[0].startswith("  f calendario   ROJO · 1 fallo(s) · ")
    assert [x for x in de_f[1:] if "macro_event" in x] == ([] if medido else [
        f"      BLS solo hasta {_mas(CUBRE, seconds=sobra_s)} en macro_event, y el calendario manual dice "
        f"cubrir hasta {CUBRE}"])


@pytest.mark.parametrize("ahora, rojo", [("2027-03-28T23:59:59Z", False), ("2027-03-29T00:00:00Z", True)])
def test_con_cal4_la_cobertura_aguanta_hasta_el_28_de_marzo(k105, ahora, rojo):
    errores = k105.brazo_f(R, R.cargar(), [], R.instante(ahora), 90, [])
    assert bool(errores) is rojo, errores
    assert not rojo or "el calendario vigente (cal-4) cubre hasta 2027-03-31T23:59:59Z" in errores[0]


@pytest.mark.parametrize("bls, dice, se_ve", [
    ({"hasta": None}, f"BLS: ningun evento en macro_event, y el calendario manual dice cubrir hasta {CUBRE}",
     "BLS: ningun evento en macro_event"),
    (None, "BLS: no se pudo leer macro_event; no se sabe hasta donde llega", "BLS: no se pudo leer macro_event"),
])
def test_sin_ningun_bls_o_sin_poder_leerlo_no_hay_fecha_que_decir(
        k105, tmp_path, monkeypatch, capsys, bls, dice, se_ve):
    rc, lineas = _corre(k105, tmp_path, monkeypatch, capsys, bls=bls)
    assert rc == 2 and lineas[0] == f"NO MEDIDO: K105 f (calendario): {dice} (juzgado: local:prueba)"
    assert se_ve in lineas[0][:VERIFY]


def test_verify_corta_donde_dice_esta_prueba():
    assert f"head -1 | cut -c1-{VERIFY})" in (ROOT / "harness" / "bin" / "verify").read_text(encoding="utf-8")


def test_un_rojo_de_otro_brazo_manda_sobre_lo_que_falta_de_bls(k105, tmp_path, monkeypatch, capsys):
    rc, lineas = _corre(k105, tmp_path, monkeypatch, capsys, bls={"hasta": None}, disparadores=[])
    assert rc == 1 and lineas[0].startswith("ROJO  K105 b (append-only)")
    assert _de_f(lineas)[0] == "  f calendario   NO MEDIDO · 0 fallo(s)"


# ------------------------------------------------------------------- la consulta, en Postgres


def _dsn() -> str:
    dsn = os.environ.get("TEST_DATABASE_URL")
    if not dsn:
        pytest.skip("TEST_DATABASE_URL is not configured")
    return dsn


async def test_la_consulta_da_el_ultimo_de_bls_y_no_el_de_otra_fuente(k105, monkeypatch):
    """La lee por psql, como el guion. Vacia, solo con la Fed, con BLS en desorden y de sus dos fuentes, y
    con una fecha repetida; y una base que no contesta es «no se pudo leer», no «no hay»."""
    base = f"impl_k105_{uuid.uuid4().hex[:12]}"
    dsn = _dsn()
    admin = await asyncpg.connect(dsn)
    servidor, _, resto = dsn.partition("?")
    propio = servidor.rsplit("/", 1)[0] + "/" + base + ("?" + resto if resto else "")
    monkeypatch.setenv("K105_BASE", propio)
    monkeypatch.delenv("PGOPTIONS", raising=False)
    try:
        await admin.execute(f'CREATE DATABASE "{base}"')
        conn = await asyncpg.connect(propio)
        try:
            assert k105.bls_guardado("local:x") is None  # sin la tabla
            await conn.execute("SET TIME ZONE 'America/Mexico_City'")
            await conn.execute("CREATE TABLE macro_event (event_key text, event_at timestamptz, source text)")
            assert k105.bls_guardado("local:x") == {"hasta": None}

            async def mete(clave: str, hora: str, fuente: str) -> None:
                await conn.execute("INSERT INTO macro_event VALUES ($1, $2, $3)", clave, R.instante(hora), fuente)

            await mete("fomc-202712081900", "2027-12-08T19:00:00Z", "Federal Reserve")
            assert k105.bls_guardado("local:x") == {"hasta": None}  # la Fed no es BLS
            await mete("bls-jolts-202703301400", "2027-03-30T14:00:00Z", "BLS schedule")
            await mete("bls-cpi-202612101330", "2026-12-10T13:30:00Z", "BLS calendar")
            await mete("bls-nfp-202703301400", "2027-03-30T14:00:00Z", "BLS schedule")
            assert k105.bls_guardado("local:x") == {"hasta": "2027-03-30T14:00:00Z"}
        finally:
            await conn.close()
    finally:
        await admin.execute(f'DROP DATABASE IF EXISTS "{base}"')
        await admin.close()
    assert k105.bls_guardado("local:x") is None  # la base ya no esta


def test_en_produccion_pregunta_por_el_canal_de_solo_lectura_del_guion(k105, tmp_path, monkeypatch):
    """prodsql (el rol que solo tiene SELECT), en el arnes que diga K105_HARNESS y con su TODO=1."""
    (tmp_path / "bin").mkdir()
    for canal in ("prodsql", "espejosql"):
        guion = tmp_path / "bin" / canal
        guion.write_text(f"#!/bin/sh\nprintf '%s\\n' \"$TODO $#\" \"$1\" > '{tmp_path}/{canal}.visto'\n"
                         "echo '{\"hasta\" : \"2027-12-15T13:30:00Z\"}'\n", encoding="utf-8")
        guion.chmod(0o755)
    monkeypatch.setenv("K105_HARNESS", str(tmp_path))
    for sujeto, canal in (("produccion", "prodsql"), ("espejo", "espejosql")):
        assert k105.bls_guardado(sujeto) == {"hasta": "2027-12-15T13:30:00Z"}
        assert (tmp_path / f"{canal}.visto").read_text(encoding="utf-8") == f"1 1\n{k105.SQL_BLS}\n"
    assert k105.SQL_BLS.startswith("SELECT ") and ";" not in k105.SQL_BLS
    (tmp_path / "bin" / "prodsql").write_text("#!/bin/sh\necho 'sin acceso' >&2\nexit 5\n", encoding="utf-8")
    assert k105.bls_guardado("produccion") is None
