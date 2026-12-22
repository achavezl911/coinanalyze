"""L75 · Z1-18: el instante del simulador ciego esta sellado con los SEIS ids de su rejilla, no con una fila cualquiera.
Z2-10: `umbral_vigente` no da un umbral que en ese instante aun no se habia calculado (`creada`).

Los dos originales de la auditoria (hallazgos/Z1/pruebas/test_Z1_18.py y hallazgos/Z2/pruebas/test_Z2_10.py) y sus bordes.
"""

from __future__ import annotations

import json
import os
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import asyncpg
import pytest

from app import orderflow as o
from app.diario import ciego, libro

T = 100 * 86400
CASO = {"activo": "SOL", "t": T, "iid": "i1"}
RAIZ = Path(__file__).resolve().parents[1]


# ------------------------------------------------------------------------------------------------------------ Z1-18
@pytest.fixture
def ciega(monkeypatch, tmp_path):
    barras = {T - k * 14400: (100, 101, 99, 100) for k in range(1, 7)}
    monkeypatch.setattr(ciego, "plan", lambda *_: [CASO])
    monkeypatch.setattr(ciego, "foto", lambda *_: ("prueba", CASO))
    monkeypatch.setattr(ciego, "velas4", lambda *_: barras)
    monkeypatch.setattr(ciego, "velas5", lambda *_: {T - 300: (100, 101, 99, 100)})
    respuesta = Mock(return_value={"texto": "ninguna", "error": None, "coste_usd": 0.10})
    monkeypatch.setattr(ciego.pr, "pide", respuesta)
    monkeypatch.setattr(ciego, "resuelve_y_marca", lambda *_: {})

    def corre(corta_en: int | None = None) -> dict:
        """Una corrida; con `corta_en`, muere al ir a escribir esa fila de la carpeta."""
        original = libro.Libro.anade

        def anade(self, *a, **k):
            if corta_en is not None and len(self.lee()) >= corta_en:
                raise OSError("corte")
            return original(self, *a, **k)

        with monkeypatch.context() as parche:
            parche.setattr(libro.Libro, "anade", anade)
            return ciego.corre(str(tmp_path), 1, banco=str(tmp_path))

    def filas() -> list[dict]:
        return libro.Libro(str(tmp_path / "diario-ciego.jsonl"), monotono=False).lee()

    return SimpleNamespace(corre=corre, filas=filas, respuesta=respuesta, carpeta=tmp_path)


def _sin_reloj(filas: list[dict]) -> list[str]:
    """Las filas sin lo que depende de la hora o de la cadena de huellas."""
    fuera = {"ts", "escrito", "prev", "sha", "hash", "huella", "anterior", "seq"}
    return [json.dumps({k: v for k, v in f.items() if k not in fuera}, sort_keys=True, default=str) for f in filas]


def test_z1_18_original_reanudar_despues_de_una_sola_fila_de_la_rejilla(ciega):
    with pytest.raises(OSError, match="corte"):
        ciega.corre(corta_en=1)
    estado = ciega.corre()
    ids = {f["id"] for f in ciega.filas() if f["fuente"] == "rejilla" and f["tipo"] == "propuesta"}
    assert ciega.respuesta.call_count == 1  # la respuesta pagada no se vuelve a pedir
    assert (estado["pendientes_del_plan"], len(ids)) == (0, 6)


def test_z1_18_cortado_en_cualquier_fila_acaba_igual_que_sin_cortar(ciega):
    ciega.corre()
    entero = ciega.filas()
    propuestas = [f["id"] for f in entero if f["tipo"] == "propuesta"]
    assert len({i for i in propuestas if "@" in i}) == 6
    for corte in range(1, len(entero)):
        (ciega.carpeta / "diario-ciego.jsonl").unlink()
        with pytest.raises(OSError, match="corte"):
            ciega.corre(corta_en=corte)
        assert len(ciega.filas()) == corte
        estado = ciega.corre()
        assert estado["pendientes_del_plan"] == 0, corte
        assert _sin_reloj(ciega.filas()) == _sin_reloj(entero), corte  # ninguna falta, ninguna repetida, mismo orden


def test_z1_18_un_instante_entero_no_se_vuelve_a_sellar(ciega):
    ciega.corre()
    antes = ciega.filas()
    estado = ciega.corre()
    assert (estado["ya_sellados"], estado["sellados"], estado["llamadas"]) == (1, 0, 0)
    assert ciega.filas() == antes


@pytest.mark.parametrize("faltan", [0, 1, 6])
def test_z1_18_con_cinco_de_seis_no_esta_entero(ciega, faltan):
    ids = [p["id"] for p in ciego._rejilla("", "SOL", T, "i1")]
    assert len(ids) == 6
    vistos = set(ids[faltan:]) | {"proponente:i1", f"{ids[0]}2"}  # y dos de otro sitio, que no cuentan
    assert ciego._entero("", CASO, vistos) is (faltan == 0)


def test_z1_18_sin_dia_cerrado_el_rechazo_lo_da_por_sellado(ciega, monkeypatch):
    monkeypatch.setattr(ciego, "velas4", lambda *_: {})
    assert ciego._rejilla("", "SOL", T, "i1") == []
    assert ciego._entero("", CASO, set()) is False  # sin rejilla y sin rechazo: no se sello
    assert ciego._entero("", CASO, {"rejilla:SOL@i1"}) is True


# ------------------------------------------------------------------------------------------------------------ Z2-10
LUNES = datetime(2026, 12, 14, tzinfo=UTC)
US = timedelta(microseconds=1)
VIGENTE = "SELECT usd,creada,origen FROM umbral_vigente('BTC','spot','grande',$1)"
# el cuerpo de la base (c8d03912, sql/schema.sql:3522): el control de que con filas de arranque no cambia nada
DE_ANTES = ("SELECT * FROM orderflow_umbral WHERE symbol=$1 AND tipo=$2 AND nivel=$3 AND desde <= $4 AND (hasta IS NULL OR $4 < hasta)")


@pytest.fixture
async def conn():
    dsn = os.environ.get("TEST_DATABASE_URL")
    if not dsn:
        pytest.skip("TEST_DATABASE_URL is not configured")
    c = await asyncpg.connect(dsn)
    t = c.transaction()
    await t.start()
    try:
        await c.execute("SET LOCAL TIME ZONE 'UTC'")
        await c.execute("DELETE FROM orderflow_umbral WHERE origen <> 'arranque'")
        await c.execute("UPDATE orderflow_umbral SET hasta = NULL")
        yield c
    finally:
        await t.rollback()
        await c.close()


async def _semanal(c, desde: datetime, creada: datetime, usd: int = 65536, escalon: int = 32) -> None:
    await c.execute("UPDATE orderflow_umbral SET hasta=$1 WHERE symbol='BTC' AND tipo='spot' AND nivel='grande' AND hasta IS NULL", desde)
    await c.execute("INSERT INTO orderflow_umbral(symbol,tipo,nivel,usd,escalon,desde,origen,dias,calibrada,creada) "
                    "VALUES('BTC','spot','grande',$1,$2,$3,'semanal',7,true,$4)", usd, escalon, desde, creada)


async def test_z2_10_original_el_umbral_consultado_no_cambia_despues(conn):
    corte = LUNES + timedelta(minutes=2)
    await conn.execute("UPDATE orderflow_umbral SET creada=desde WHERE origen='arranque'")
    anterior = await conn.fetchrow(VIGENTE, corte)
    for i in range(1, 8):
        dia = LUNES.date() - timedelta(days=i)
        await conn.execute(o.INSERTA_TAMANO_SQL, dia, "BTC", ["binance_spot"], [True], [32], [1], [65536])
        await conn.execute(o.MARCA_TAMANO_SQL, "BTC", dia, 1)

    @asynccontextmanager
    async def adquirir():
        yield conn

    await o.recalcula_umbrales(SimpleNamespace(acquire=adquirir), None, ahora=LUNES + timedelta(minutes=15))
    assert await conn.fetchval("SELECT count(*) FROM orderflow_umbral WHERE symbol='BTC' AND tipo='spot' AND origen='semanal'") > 0
    assert (await conn.fetchrow(VIGENTE, corte))["usd"] == anterior["usd"]


async def test_z2_10_el_borde_es_creada_y_nunca_hay_dos_ni_ninguno(conn):
    arranque = (await conn.fetchrow(VIGENTE, LUNES - US))["usd"]
    creada = LUNES + timedelta(minutes=15, seconds=3)
    await _semanal(conn, LUNES, creada)
    for corte, usd in ((LUNES - US, arranque), (LUNES, arranque), (creada - US, arranque), (creada, 65536), (creada + US, 65536)):
        filas = await conn.fetch(VIGENTE, corte)
        assert [f["usd"] for f in filas] == [usd], corte


async def test_z2_10_dos_relevos_con_el_segundo_tarde(conn):
    """El de la semana 2 se calcula dos dias tarde: hasta entonces sigue el de la semana 1, no el de arranque ni ninguno."""
    segundo = LUNES + timedelta(days=7)
    await _semanal(conn, LUNES, LUNES + timedelta(minutes=15))
    await _semanal(conn, segundo, segundo + timedelta(days=2), usd=131072, escalon=34)
    for corte, usd in ((segundo - US, 65536), (segundo, 65536), (segundo + timedelta(days=2) - US, 65536), (segundo + timedelta(days=2), 131072)):
        assert [f["usd"] for f in await conn.fetch(VIGENTE, corte)] == [usd], corte


async def test_z2_10_con_solo_filas_de_arranque_todo_igual_que_antes(conn):
    """Produccion hoy: solo `arranque`. La fila se creo el dia del despliegue, despues de su `desde`, y sigue rigiendo desde el."""
    filas = await conn.fetch("SELECT DISTINCT symbol,tipo,nivel,desde FROM orderflow_umbral")
    assert len(filas) == 12 and {f["desde"] for f in filas} == {datetime(2026, 12, 11, tzinfo=UTC)}
    for creada in ("desde", "desde + interval '3 days'", "now()"):
        await conn.execute(f"UPDATE orderflow_umbral SET creada = {creada}")  # noqa: S608 - tres literales de esta prueba
        for f in filas:
            clave = (f["symbol"], f["tipo"], f["nivel"])
            for corte in (f["desde"] - US, f["desde"], f["desde"] + US, LUNES, LUNES + timedelta(days=30)):
                assert await conn.fetch("SELECT * FROM umbral_vigente($1,$2,$3,$4)", *clave, corte) == await conn.fetch(DE_ANTES, *clave, corte)


async def test_z2_10_un_semanal_conocido_desde_su_lunes_da_lo_mismo_que_antes(conn):
    await _semanal(conn, LUNES, LUNES)
    for corte in (LUNES - US, LUNES, LUNES + timedelta(days=5)):
        assert await conn.fetch("SELECT * FROM umbral_vigente('BTC','spot','grande',$1)", corte) == await conn.fetch(
            DE_ANTES, "BTC", "spot", "grande", corte)
