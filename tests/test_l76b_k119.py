"""MED-6 item 12 · K119: una candidata RETIRADA con el cursor anterior a la cinta no se juzga, y se dice; una ACTIVA y
parada sigue siendo ROJO, que es la falta que escaparia. Solo el brazo de produccion, con su SQL contra Postgres."""

from __future__ import annotations

import importlib.util
import uuid
from datetime import UTC, datetime, timedelta

import pytest
from banco_checks import CHECKS, ROOT, SQL_DE_VERDAD, arnes, ejecutable, esquema

TABLAS = ("bot_sombra", "bot_sombra_candidata", "orderflow_cinta")
CURSOR = datetime(2026, 11, 15, 12, 23, tzinfo=UTC)
CINTA = datetime(2026, 12, 21, 0, 0, 3, tzinfo=UTC)


@pytest.fixture
def k119(tmp_path, monkeypatch):
    for k, v in (("K119_REPO", str(ROOT)), ("K119_HARNESS", str(arnes(tmp_path))), ("K119_DB", "")):
        monkeypatch.setenv(k, v)
    spec = importlib.util.spec_from_file_location(f"k119_{uuid.uuid4().hex[:6]}", CHECKS / "K119-sombra.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    monkeypatch.setattr(m, "permisos", lambda: None)  # los GRANT son otro brazo
    m.tmp = tmp_path
    return m


async def _planta(con, c, minutos: list[datetime], cursor: datetime | None, cinta: datetime | None) -> None:
    if cursor:
        await con.execute("INSERT INTO bot_sombra_candidata VALUES ($1, $2, '{}', $3, $4)", c.sha, c.indice,
                          datetime(2026, 11, 3, tzinfo=UTC), cursor)
    for t in minutos:
        await con.execute("INSERT INTO bot_sombra(candidata, indice, minuto, simbolo, lado, valor, umbral, estado) "
                          "VALUES ($1, $2, $3, $4, 'long', 1, 1, 'sin_dato')", c.sha, c.indice, t, c.simbolo)
    if cinta:
        for k in range(3):
            await con.execute("INSERT INTO orderflow_cinta VALUES ($1, 'binance_usdm', $2, 100, 1, 100, true, $3)",
                              cinta + timedelta(seconds=k), c.simbolo, str(k))


async def _juzga(m, monkeypatch, minutos, cursor=CURSOR, cinta=CINTA, retirada=True):
    c = m.sb.carga()[0]
    assert c.retirada and c.retirada[0] == "2026-11-14"  # la candidata de verdad, tal como esta en el fichero
    if not retirada:
        c.retirada = None
    monkeypatch.setattr(m.sb, "carga", lambda: [c])
    async with esquema(*TABLAS) as (con, dsn):
        await _planta(con, c, minutos, cursor, cinta)
        monkeypatch.setenv("BANCO_DSN", dsn)
        m.produccion()
    return m.condenas, m.faltas, m.dichos


async def test_la_retirada_de_noviembre_no_se_juzga_y_se_dice(k119, monkeypatch):
    condenas, faltas, dichos = await _juzga(k119, monkeypatch, [datetime(2026, 11, 14, 14, 14, tzinfo=UTC)])
    assert not condenas and not faltas, (condenas, faltas)
    assert dichos == ["produccion: candidata retirada el 2026-11-14, no juzgada (cursor 11-15 12:23Z, la cinta empieza "
                      "12-21 00:00Z); ninguna fila despues del cursor"]


async def test_activa_y_parada_es_rojo(k119, monkeypatch):
    condenas, faltas, _ = await _juzga(k119, monkeypatch, [], retirada=False)
    assert condenas == ["produccion: candidata ACTIVA y parada: su cursor quedo en 11-15 12:23Z y la cinta de "
                        f"{k119.sb.carga()[0].simbolo} empieza en 12-21 00:00Z"] and not faltas


@pytest.mark.parametrize(("mas", "rojo"), [(0, False), (1, True)])
async def test_una_fila_despues_del_cursor_de_la_retirada_es_rojo(k119, monkeypatch, mas, rojo):
    """El borde: la fila del minuto del cursor vale; la de un minuto despues la escribio alguien que no debia."""
    condenas, _, _ = await _juzga(k119, monkeypatch, [CURSOR + timedelta(minutes=mas)])
    assert bool(condenas) is rojo, condenas
    if rojo:
        assert "1 fila(s) de bot_sombra despues del cursor (11-15 12:23Z), la primera 11-15 12:24Z" in condenas[0]


@pytest.mark.parametrize(("cursor", "recalcula"), [(CINTA - timedelta(seconds=4), False), (CINTA.replace(second=0), False),
                                                   (CINTA + timedelta(minutes=1), True)])
async def test_con_el_cursor_dentro_de_la_cinta_se_recalcula_como_siempre(k119, monkeypatch, cursor, recalcula):
    llamadas = []
    monkeypatch.setattr(k119, "recalcula", lambda *a: llamadas.append(a) or [])
    await _juzga(k119, monkeypatch, [], cursor=cursor)
    assert bool(llamadas) is recalcula


async def test_sin_cinta_o_sin_canal_es_no_medido(k119, monkeypatch):
    _, faltas, dichos = await _juzga(k119, monkeypatch, [], cinta=None)
    assert faltas and "no tiene ni una fila" in faltas[0] and not dichos
    roto = SQL_DE_VERDAD.replace('exec psql', "case \"$1\" in *'min(ts)'*orderflow_cinta*) exit 0 ;; esac\nexec psql")
    ejecutable(k119.tmp / "harness/bin/prodsql", roto)
    k119.faltas.clear()
    _, faltas, _ = await _juzga(k119, monkeypatch, [])
    assert faltas and "no dio la primera hora de la cinta" in faltas[0]
