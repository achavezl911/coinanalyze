"""SL-C-R · zone_analysis lee las referencias de todas sus visitas de una vez y no una consulta por visita, y cada visita
recibe EXACTAMENTE lo que le daba su propia consulta (la de SL-C, copiada aqui como vara)."""

from __future__ import annotations

import ast
import asyncio
import inspect
import random
import textwrap
from datetime import UTC, date, datetime, timedelta

import asyncpg
import pytest
from slc_base import DIA, S, de_la_definicion_de_hoy, mercado

from app import scalp_logic
from app.metrics import current_nyse_start

VELA = timedelta(hours=4)
INICIO = datetime(2026, 1, 5, tzinfo=UTC)
# las columnas de daily_session_agg que lee zone_analysis y admiten NULL: una a una y todas a la vez
ANULABLES = ("cvd_spot_usd", "fr_avg", "oi_close")
NULAS = [pytest.param((x,), id=x) for x in ANULABLES] + [pytest.param(ANULABLES, id="todas")]

# app/scalp_logic.py de 419d6148, por visita: $2 el cierre de su ultima vela, $3 su ultima sesion cerrada
MEDIANAS = """
SELECT
  (SELECT percentile_cont(0.5) WITHIN GROUP (ORDER BY abs(cvd_spot_usd))
     FROM daily_session_agg WHERE symbol=$1 AND session_date <= $3) AS median_abs_cvd_spot,
  (SELECT percentile_cont(0.5) WITHIN GROUP (ORDER BY volume*close)
     FROM ohlcv WHERE symbol=$1 AND interval='4hour' AND ts >= $2::timestamptz - interval '90 days'
       AND ts + interval '4 hours' <= $2) AS median_bar_volume_usd,
  (SELECT percentile_cont(0.5) WITHIN GROUP (ORDER BY abs(2*buy_volume - volume) / volume)
     FROM ohlcv WHERE symbol=$1 AND interval='4hour' AND volume > 0 AND ts + interval '4 hours' <= $2) AS effort_scale
"""
FUNDING = ("SELECT fr_avg FROM daily_session_agg WHERE symbol=$1 AND fr_avg IS NOT NULL AND session_date <= $2 "
           "ORDER BY session_date DESC LIMIT 365")
SESIONES = """
SELECT count(*)::int AS count, CASE WHEN COUNT(cvd_spot_usd)=COUNT(*) THEN SUM(cvd_spot_usd) END AS cvd_spot_usd,
       -- REV-1: con una sola sesion medida no hay primera de la que partir
       CASE WHEN count(oi_close) > 1 THEN
         (array_agg(oi_close / price_close ORDER BY session_date) FILTER (WHERE oi_close IS NOT NULL))[1] END AS oi_first,
       (array_agg(oi_close / price_close ORDER BY session_date DESC) FILTER (WHERE oi_close IS NOT NULL))[1] AS oi_last,
       AVG(fr_avg) AS funding_avg
  FROM daily_session_agg WHERE symbol=$1 AND session_date BETWEEN $2 AND $3
"""


class Cuenta:
    """La conexion, contando lo que se le pregunta."""

    def __init__(self, conn) -> None:
        self.conn, self.n = conn, 0

    def __getattr__(self, nombre):
        async def llama(*a):
            self.n += 1
            return await getattr(self.conn, nombre)(*a)

        return llama


async def siembra(c, visitas: int, semilla: int, dias: int = 330, sin_volumen: float = 0.0, faltan: float = 0.0,
                  sin_sesiones: bool = False, nulas: tuple[str, ...] = (), p_nula: float = 0.0) -> datetime:
    """Una serie de 4 h que entra `visitas` veces en 99-101 y sus sesiones; con velas sin volumen, sesiones ausentes y
    fr_avg u oi_close sin medir. En una fraccion `p_nula` de las sesiones, las columnas `nulas` van a NULL (la misma sesion
    en todas), como deja daily_agg la que no tiene cobertura. Las filas entran revueltas."""
    r = random.Random(semilla)
    n, velas = dias * 6, []
    for i in range(n):
        p = (100 if visitas and i % -(-n // visitas) < 14 else 130) + r.uniform(-0.5, 0.5)
        v = 0.0 if r.random() < sin_volumen else r.uniform(10, 9000)
        velas.append((INICIO + i * VELA, S, "4hour", p, p + 1.1, p - 1.1, p + r.uniform(-0.5, 0.5), v, v * r.uniform(0.2, 0.8), 3, 1))
    ses = [((INICIO + d * DIA).date(), S, r.gauss(0, 3e8), None if r.random() < faltan else r.gauss(0.004, 0.006),
            None if r.random() < faltan else 5e9 + r.gauss(0, 3e8)) for d in range(-80, dias + 2) if r.random() >= faltan]
    n_r = random.Random(semilla + 1000)
    ses = [(f, s, *(None if tapa and k in nulas else x for k, x in zip(ANULABLES, resto, strict=True)))
           for f, s, *resto in ses for tapa in [n_r.random() < p_nula]]
    r.shuffle(velas)
    r.shuffle(ses)
    await c.copy_records_to_table("ohlcv", records=velas, columns=[
        "ts", "symbol", "interval", "open", "high", "low", "close", "volume", "buy_volume", "tx", "btx"])
    if not sin_sesiones:
        # PAN-2: cada sesion con su precio de cierre, distinto cada dia, que el OI se compara en monedas
        ses = [(*fila, 100.0 + fila[0].toordinal() % 7) for fila in ses]
        await c.copy_records_to_table("daily_session_agg", records=ses, columns=[
            "session_date", "symbol", "cvd_spot_usd", "fr_avg", "oi_close", "price_close"])
        await de_la_definicion_de_hoy(c)
    return INICIO + n * VELA


@pytest.mark.parametrize("visitas", [0, 1, 4, 12])
def test_las_consultas_no_crecen_con_las_visitas(visitas):
    async def caso():
        async with mercado("ohlcv", "daily_session_agg") as c:
            fin = await siembra(c, visitas, 1)
            cuenta = Cuenta(c)
            r = await scalp_logic.zone_analysis(cuenta, S, 99, 101, 365, None, fin)
            return r["visit_count"], cuenta.n

    vistas, consultas = asyncio.run(caso())
    assert vistas == visitas
    assert consultas <= 3, f"{consultas} consultas con {visitas} visitas"


@pytest.fixture
def recibido(monkeypatch) -> list[tuple[dict, dict]]:
    """Lo que recibe la lectura de cada visita: (visita, referencias)."""
    lista = []
    monkeypatch.setattr(scalp_logic, "zone_character_read", lambda v, b: lista.append((v, b)) or {"available": False})
    return lista


async def igual_que_su_consulta(c, recibido) -> None:
    """Bit a bit: medianas, muestra de funding (y su orden) y sesiones, contra la consulta por visita."""
    for v, b in recibido:
        fin = v["bars"][-1]["ts"] + VELA
        cerrada = current_nyse_start(fin).date()
        esperado = dict(await c.fetchrow(MEDIANAS, S, fin, cerrada))
        esperado["funding_sample"] = [f["fr_avg"] for f in await c.fetch(FUNDING, S, cerrada)]
        assert b == esperado
        assert v["sessions"] == dict(await c.fetchrow(SESIONES, S, v["from"], min(v["to"], cerrada)))


async def anula(c, columnas: tuple[str, ...], *dias: date) -> None:
    hecho = await c.execute(f"UPDATE daily_session_agg SET {', '.join(f'{x} = NULL' for x in columnas)}"
                            " WHERE symbol = $1 AND session_date = ANY($2::date[])", S, list(dias))
    assert hecho == f"UPDATE {len(dias)}"


@pytest.mark.parametrize("visitas, semilla, mas", [
    (1, 2, {}), (3, 3, {"sin_volumen": 0.2, "faltan": 0.3}), (7, 4, {"faltan": 0.9}), (12, 5, {"sin_volumen": 0.5}),
    (4, 6, {"sin_volumen": 1.0}), (5, 7, {"sin_sesiones": True})])
def test_cada_visita_recibe_lo_que_le_daba_su_consulta(recibido, visitas, semilla, mas):
    async def caso():
        async with mercado("ohlcv", "daily_session_agg") as c:
            fin_serie = await siembra(c, visitas, semilla, **mas)
            await scalp_logic.zone_analysis(c, S, 99, 101, 365, None, fin_serie)
            assert len(recibido) == visitas
            await igual_que_su_consulta(c, recibido)
            for v, b in recibido:
                if mas.get("sin_sesiones"):  # ausente no es 0
                    assert b["median_abs_cvd_spot"] is None and b["funding_sample"] == []
                    assert v["sessions"]["count"] == 0 and v["sessions"]["cvd_spot_usd"] is None
                if mas.get("sin_volumen") == 1.0:
                    assert b["effort_scale"] is None

    asyncio.run(caso())


@pytest.mark.parametrize("p_nula", [15 / 531, 0.5, 1.0])  # 15 de 531: lo que hay en produccion
@pytest.mark.parametrize("nulas", NULAS)
def test_una_sesion_sin_medir_se_salta_como_en_la_consulta(recibido, nulas, p_nula):
    async def caso():
        async with mercado("ohlcv", "daily_session_agg") as c:
            fin = await siembra(c, 6, 11, nulas=nulas, p_nula=p_nula)
            assert await c.fetchval(f"SELECT count(*) FROM daily_session_agg WHERE {nulas[0]} IS NULL") > 0
            for corte in (fin, fin - 100 * DIA):
                await scalp_logic.zone_analysis(c, S, 99, 101, 365, None, corte)
            assert len(recibido) > 6
            await igual_que_su_consulta(c, recibido)
            for v, b in recibido:
                if p_nula == 1.0:  # sin nada medido no hay mediana ni muestra; las sesiones se cuentan
                    assert v["sessions"]["count"] > 0
                    assert (b["median_abs_cvd_spot"] is None) is ("cvd_spot_usd" in nulas)
                    assert (b["funding_sample"] == []) is ("fr_avg" in nulas)
                    assert (v["sessions"]["oi_last"] is None) is ("oi_close" in nulas)

    asyncio.run(caso())


@pytest.mark.parametrize("nulas", NULAS)
@pytest.mark.parametrize("cual", ["primera", "ultima", "unica"])
def test_la_sesion_sin_medir_es_la_primera_la_ultima_o_la_unica_de_la_visita(recibido, nulas, cual):
    """La primera visita va del 5 al 7 de enero y cierra el 7 a las 08:00Z: sus sesiones cerradas son la del 5 y la del 6."""
    primera, ultima = date(2026, 1, 5), date(2026, 1, 6)

    async def caso():
        async with mercado("ohlcv", "daily_session_agg") as c:
            fin = await siembra(c, 1, 12)
            if cual == "unica":
                await c.execute("DELETE FROM daily_session_agg WHERE session_date = $1", ultima)
            await anula(c, nulas, ultima if cual == "ultima" else primera)
            await scalp_logic.zone_analysis(c, S, 99, 101, 365, None, fin)
            [(v, _)] = recibido
            assert (v["from"], v["sessions"]["count"]) == (primera, 1 if cual == "unica" else 2)
            if "cvd_spot_usd" in nulas:  # una suma a la que le falta una sesion no se da, y no es 0
                assert v["sessions"]["cvd_spot_usd"] is None
            if "oi_close" in nulas:  # REV-1: con una sola medida hay ultima y no primera, y el cambio no es 0
                assert v["sessions"]["oi_first"] is None
                assert (v["sessions"]["oi_last"] is None) is (cual == "unica")
            await igual_que_su_consulta(c, recibido)

    asyncio.run(caso())


@pytest.mark.parametrize("nulas", NULAS)
def test_dos_visitas_que_comparten_la_sesion_sin_medir(recibido, nulas):
    """Dos visitas distan mas de VISIT_GAP_DAYS dias: lo que comparten son las sesiones de sus referencias. La sin medir es de
    la primera, y esta tambien en la mediana y la muestra de la segunda; otra, entre las dos, solo en las de la segunda."""
    async def caso():
        async with mercado("ohlcv", "daily_session_agg") as c:
            fin = await siembra(c, 2, 13)
            await anula(c, nulas, date(2026, 1, 6), date(2026, 3, 1))
            await scalp_logic.zone_analysis(c, S, 99, 101, 365, None, fin)
            [(una, _), (otra, _)] = recibido
            assert una["to"] < date(2026, 3, 1) < otra["from"]
            await igual_que_su_consulta(c, recibido)

    asyncio.run(caso())


@pytest.mark.parametrize("nulas", NULAS)
@pytest.mark.parametrize("borde, antes, despues", [
    (datetime(2026, 1, 6, 14, 30, tzinfo=UTC), 1, 1),   # cierra la sesion del 6 y la vela de 4 h sigue abierta: aun no entra
    (datetime(2026, 1, 6, 16, 0, tzinfo=UTC), 1, 2)])   # cierra la vela de las 12:00Z: con ella entra la sesion del 6
def test_hasta_un_segundo_a_cada_lado_de_la_sesion_sin_medir(recibido, nulas, borde, antes, despues):
    async def caso():
        async with mercado("ohlcv", "daily_session_agg") as c:
            await siembra(c, 1, 14)
            await anula(c, nulas, date(2026, 1, 6))
            for s in (-1, 0, 1):
                await scalp_logic.zone_analysis(c, S, 99, 101, 365, None, borde + timedelta(seconds=s))
            assert [v["sessions"]["count"] for v, _ in recibido] == [antes, despues, despues]
            await igual_que_su_consulta(c, recibido)

    asyncio.run(caso())


def test_un_activo_sin_ninguna_sesion_no_toma_las_de_otro(recibido):
    async def caso():
        async with mercado("ohlcv", "daily_session_agg") as c:
            fin = await siembra(c, 3, 15)
            await c.execute("UPDATE daily_session_agg SET symbol = 'ETHUSDT_PERP.A'")
            await scalp_logic.zone_analysis(c, S, 99, 101, 365, None, fin)
            assert len(recibido) == 3
            for v, b in recibido:
                assert v["sessions"] == {"count": 0, "cvd_spot_usd": None, "oi_first": None, "oi_last": None, "funding_avg": None}
                assert b["median_abs_cvd_spot"] is None and b["funding_sample"] == []
            await igual_que_su_consulta(c, recibido)

    asyncio.run(caso())


@pytest.mark.parametrize("columna", ANULABLES)
def test_un_valor_no_finito_o_una_sesion_repetida_no_se_pueden_guardar(columna):
    """NULL es la unica ausencia posible: Infinity y NaN los rechaza finite_float8, y (symbol, session_date) es la clave."""
    mete = f"INSERT INTO daily_session_agg (session_date, symbol, {columna}) VALUES ('2026-01-06', $1, $2)"

    async def caso():
        async with mercado("daily_session_agg") as c:
            for x in ("inf", "-inf", "nan"):
                with pytest.raises(asyncpg.CheckViolationError) as no:
                    await c.execute(mete, S, float(x))
                assert no.value.constraint_name == f"daily_session_agg_{columna}_check"
            await c.execute(mete, S, None)
            with pytest.raises(asyncpg.UniqueViolationError):
                await c.execute(mete, S, 1.0)

    asyncio.run(caso())


def test_sin_visitas_la_serie_vacia_tiene_todos_los_campos_que_se_leen():
    arbol = ast.parse(textwrap.dedent(inspect.getsource(scalp_logic.zone_analysis)))
    leidos = {n.slice.value for n in ast.walk(arbol)
              if isinstance(n, ast.Subscript) and isinstance(n.value, ast.Name) and n.value.id == "serie"}
    [vacia] = [ast.literal_eval(n.value.orelse) for n in ast.walk(arbol)
               if isinstance(n, ast.Assign) and isinstance(n.targets[0], ast.Name) and n.targets[0].id == "serie"]
    assert leidos and set(vacia) == leidos
    assert all(v == [] for v in vacia.values())


def test_el_borde_de_los_90_dias_entra_y_un_microsegundo_antes_no(monkeypatch):
    recibido = []
    monkeypatch.setattr(scalp_logic, "zone_character_read", lambda v, b: recibido.append(b) or {"available": False})
    ultima = datetime(2026, 9, 1, 8, tzinfo=UTC)
    borde = ultima + VELA - timedelta(days=90)

    async def caso(ts: datetime):
        async with mercado("ohlcv", "daily_session_agg") as c:
            # la tercera, en curso: sin ella la ultima guardada no es definitiva (L39-P)
            for t, p, v in ((ultima, 100, 1.0), (ts, 130, 7.0), (ultima + VELA, 130, 1.0)):
                await c.execute("INSERT INTO ohlcv (ts, symbol, interval, open, high, low, close, volume, buy_volume, tx, btx)"
                                " VALUES ($1, $2, '4hour', $3, $3, $3, $3, $4, 0, 1, 0)", t, S, p, v)
            await scalp_logic.zone_analysis(c, S, 99, 101, 365, None, ultima + VELA)

    for ts in (borde, borde - timedelta(microseconds=1)):
        asyncio.run(caso(ts))
    assert [b["median_bar_volume_usd"] for b in recibido] == [(100 + 910) / 2, 100]


def test_la_mediana_es_la_de_postgres():
    r = random.Random(9)
    listas = [[r.uniform(-1, 1) * 10 ** r.randint(-9, 9) for _ in range(n)] for n in (0, 1, 2, 3, 4, 7, 50, 51) for _ in range(20)]

    async def caso():
        async with mercado() as c:
            return [await c.fetchval("SELECT percentile_cont(0.5) WITHIN GROUP (ORDER BY x) FROM unnest($1::float8[]) x", v)
                    for v in listas]

    # los NULL delante, detras, revueltos y solos: percentile_cont los salta
    listas += [[None] * n for n in (1, 2, 5)] + [[None, *v] for v in listas[20:80]] + [[*v, None, None] for v in listas[20:80]]
    listas += [[x if r.random() < 0.7 else None for x in v] for v in listas[80:160]]
    assert [scalp_logic._mediana_sql(v) for v in listas] == asyncio.run(caso())


@pytest.mark.parametrize("medidas, muestra", [(364, 364), (365, 365), (366, 365)])
def test_la_sesion_sin_funding_se_salta_antes_de_cortar_a_365(recibido, medidas, muestra):
    """LR5 (AUD-SLCR2, N1): con mas de 365 sesiones cerradas y tres sin medir, la muestra son las 365 ultimas MEDIDAS.
    Cortando primero, las sin medir gastaban sitio y la muestra se quedaba en 362."""
    async def caso():
        async with mercado("ohlcv", "daily_session_agg") as c:
            fin = await siembra(c, 12, 21)
            await scalp_logic.zone_analysis(c, S, 99, 101, 365, None, fin)
            cerrada = current_nyse_start(recibido[-1][0]["bars"][-1]["ts"] + VELA).date()
            recibido.clear()
            await c.execute("DELETE FROM daily_session_agg WHERE session_date <= $1", cerrada - (medidas + 3) * DIA)
            await anula(c, ("fr_avg",), cerrada, cerrada - 7 * DIA, cerrada - 200 * DIA)
            assert await c.fetchval("SELECT count(*) FROM daily_session_agg WHERE session_date <= $1", cerrada) == medidas + 3
            await scalp_logic.zone_analysis(c, S, 99, 101, 365, None, fin)
            assert len(recibido[-1][1]["funding_sample"]) == muestra
            await igual_que_su_consulta(c, recibido)

    asyncio.run(caso())
