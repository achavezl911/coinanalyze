"""HUE-1, decision 3 (L1-M2): una sesion sin total de liquidaciones dice por que, y la reparacion mira si la captura oia.

(a) antes del primer dia con captura de cada simbolo, que sale de la tabla, «sin captura»: ni 0 ni un hueco; (b) despues de el y con
nueve dias o mas, «faltan sucesos»; (c) prepara_reparacion no confunde una moneda callada con la captura sorda."""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta

import pytest
from repara_diario_siembra import BTC, dsn, rd  # noqa: F401
from test_l37_fecha_ausente import D1, SIMBOLO, conn  # noqa: F401
from test_prepara_reparacion import (  # noqa: F401
    CINCO,
    PROD,
    _por_fila,
    _todo,
    cambia,
    cubos,
    entradas,
    firma,
    liq_de,
    modelo,
    pr,
    t,
)

from app import daily_agg as d
from app.ai_context import daily_history
from app.rutas import comun

FIN = d.session_bounds(D1 + timedelta(days=4))[1]                             # el cierre de la ultima sesion sin total


async def _siembra(c, con: tuple, sin: tuple, symbol: str = SIMBOLO) -> list[dict]:  # noqa: F811
    for i in (*con, *sin):
        await c.execute("INSERT INTO daily_session_agg(symbol,session_date,long_liq_usd,short_liq_usd) VALUES ($1,$2,$3,$3)",
                        symbol, D1 + timedelta(days=i), 5.0 if i in con else None)
    return [dict(f) for f in await c.fetch("SELECT * FROM daily_session_agg WHERE symbol=$1 ORDER BY session_date DESC", symbol)]


async def _serie(c, calla: timedelta, *, symbol: str = "ETHUSDT_PERP.A", desde: datetime | None = None) -> None:
    """La serie de 5 min desde la vispera hasta el dia siguiente de la sesion D1 + 4, callada `calla` en medio de ella. Temporal, como
    la otra tabla de esta conexion: la de verdad no se toca."""
    a, b = d.session_bounds(D1 + timedelta(days=4))
    await c.execute("CREATE TEMP TABLE liquidations(ts timestamptz, symbol text, interval text, long_liq float8, short_liq float8)")
    await c.execute("INSERT INTO liquidations(ts,symbol,interval,long_liq,short_liq) SELECT t, $1, '5min', 1, 1 FROM generate_series("
                    "$2::timestamptz, $3, interval '5 minutes') t WHERE t <= $4 OR t >= $4 + $5::interval",
                    symbol, desde or a - timedelta(days=1), b + timedelta(days=1), a + timedelta(hours=6), calla)


async def test_antes_de_la_captura_perdidas_y_por_certificar(conn):  # noqa: F811
    filas = await _siembra(conn, (2, 3, 5), (0, 1, 4))
    await _serie(conn, d.SORDA_LIQ + timedelta(minutes=5))
    antes = f" Liquidaciones: sin captura antes del {D1 + timedelta(days=2)} (2 de las sesiones servidas)."
    perdida = f" Liquidaciones: faltan sucesos en {D1 + timedelta(days=4)}; sin total, porque el que habria se queda corto."
    assert await d.liquidaciones_que_faltan(conn, SIMBOLO, filas, FIN + timedelta(days=9, microseconds=1)) == antes + perdida
    assert await d.liquidaciones_que_faltan(conn, SIMBOLO, filas, FIN + timedelta(days=9)) == antes          # aun puede certificarse
    # cada simbolo, su primer dia: el de otro no cuenta
    otro = await _siembra(conn, (4,), (3,), "ETHUSDT_PERP.A")
    assert f"antes del {D1 + timedelta(days=4)} (1 de" in await d.liquidaciones_que_faltan(conn, "ETHUSDT_PERP.A", otro)
    nada = await _siembra(conn, (), (0, 1), "SOLUSDT_PERP.A")
    assert await d.liquidaciones_que_faltan(conn, "SOLUSDT_PERP.A", nada) == " Liquidaciones: sin captura en ninguna sesion guardada."


@pytest.mark.parametrize(("serie", "faltan"), [
    pytest.param({"calla": d.SORDA_LIQ + timedelta(minutes=5)}, True, id="todas calladas mas de dos horas: la captura"),
    pytest.param({"calla": d.SORDA_LIQ}, False, id="dos horas justas"),
    pytest.param({"calla": timedelta(minutes=5)}, False, id="la captura oia: solo espera a rehacerse"),
    pytest.param({"calla": timedelta(days=9)}, True, id="ni un cubo en toda la sesion"),
    pytest.param({"calla": timedelta(minutes=5), "desde": d.session_bounds(D1 + timedelta(days=4))[0] + timedelta(hours=5)}, False,
                 id="la tabla empieza dentro de la sesion: no se puede saber"),
    pytest.param({"calla": timedelta(minutes=5), "desde": FIN + timedelta(days=9)}, False, id="la tabla no llega a esos dias"),
])
async def test_faltan_sucesos_solo_si_consta_que_no_se_oia(conn, serie, faltan):  # noqa: F811
    """HUE1-S: ETH 08-16 y SOL 08-17 no perdieron nada, esperan a rehacerse; 08-28 y 08-29, si. Se mira la serie de todas las monedas."""
    filas, dia = await _siembra(conn, (2,), (4,)), D1 + timedelta(days=4)
    await _serie(conn, **serie)
    nota = await d.liquidaciones_que_faltan(conn, SIMBOLO, filas, FIN + timedelta(days=10))
    assert nota == (f" Liquidaciones: faltan sucesos en {dia}; sin total, porque el que habria se queda corto." if faltan else
                    f" Liquidaciones: sin total todavia en {dia}; no consta que se perdiera ninguna.")


def test_la_sordera_es_la_de_la_reparacion():
    assert d.SORDA_LIQ == pr.HUECO_MAXIMO


async def test_un_cero_medido_es_un_total(conn):  # noqa: F811
    """Un dia sin ninguna liquidacion tiene total, y es 0: ni «sin captura» ni «faltan»."""
    await _siembra(conn, (1,), ())
    await conn.execute("UPDATE daily_session_agg SET long_liq_usd=0, short_liq_usd=0")
    assert await d.liquidaciones_que_faltan(conn, SIMBOLO, [dict(f) for f in await conn.fetch("SELECT * FROM daily_session_agg")]) == ""


async def test_con_todo_medido_ni_una_consulta_mas():
    """Diferencial: con las sesiones completas no se pregunta nada y el texto es el de antes."""
    class Nada:
        async def fetch(self, *_a):
            raise AssertionError("no hace falta preguntar")
    assert await d.liquidaciones_que_faltan(Nada(), SIMBOLO, [{"session_date": D1, "long_liq_usd": 0.0, "short_liq_usd": 0.0}]) == ""


async def test_lo_dicen_las_dos_lecturas_y_la_cifra_sigue_en_null(conn, monkeypatch):  # noqa: F811
    async def ninguna(*_a):
        return {k: [] for k in ("a", "b", "c")}
    filas = await _siembra(conn, (2,), (0, 1))
    dice = f"Liquidaciones: sin captura antes del {D1 + timedelta(days=2)} (2 de las sesiones servidas)."
    r = await daily_history(conn, SIMBOLO, 30)
    assert r["note"].endswith(dice) and [s["long_liq_usd"] for s in r["series"]] == [None, None, 5.0]

    class Diario:
        """daily_data lee columnas que esta tabla de prueba no tiene: la consulta de las sesiones va doblada; la otra, de verdad."""
        async def fetch(self, sql, *a):
            if "data_gap" in sql:  # REV-3: que sesiones calla un hueco; aqui, ninguna
                return []
            return await conn.fetch(sql, *a) if sql is d.PRIMERA_LIQ_SQL else filas[::-1]
    r = await comun.daily_data(Diario(), SIMBOLO, 30)
    assert r["coverage_note"].endswith(" " + dice) and [x["long_liq_usd"] for x in r["rows"]] == [None, None, 5.0]
    filas = filas[:1]
    assert "Liquidaciones:" not in (await comun.daily_data(Diario(), SIMBOLO, 30))["coverage_note"]
    assert json.dumps(r["rows"], default=str).count("null") >= 4


@pytest.mark.parametrize(("faltan", "otra", "sale"), [
    pytest.param(24, True, True, id="una moneda callada 2 h 5 min y otra con cubos"),
    pytest.param(24, False, False, id="todas calladas 2 h 5 min: la captura"),
    pytest.param(23, False, True, id="todas calladas 2 h justas"),
    pytest.param(100, True, True, id="una moneda callada medio dia"),
])
async def test_la_reparacion_mira_la_captura_y_no_el_silencio(entradas, faltan, otra, sale):  # noqa: F811
    p, corte = entradas / PROD, t("2026-11-01T14:30")
    todos = cubos("2026-08-18T00:30", "2026-08-19T00:00") + cubos("2026-10-31T00:00", "2026-11-02T00:00")
    suyos = [x for x in todos if not corte - faltan * CINCO <= x < corte]
    de_otra = [(x, rd.SIMBOLOS[1], "5min", 1, 1) for x in todos] if otra else []
    cambia(p / "liquidations-viva.csv.gz", liq_de(suyos) + de_otra, pr.COL_LIQ, ",")
    firma(entradas)
    prep, contenido = await _todo(entradas)
    clave = ("daily_session_agg", f"{BTC}/2026-11-01")
    assert (clave in _por_fila(contenido)) is sale
    assert ("en la serie de 5 min" in prep.informe.fuera.get((*clave, "liquidaciones"), "")) is not sale
    assert any("con la captura oyendo" in n and clave[1] in n for n in prep.informe.notas) is (sale and otra)


def test_la_espera_es_la_de_los_huecos():
    import scripts.recupera_huecos as rh
    assert d.ESPERA_LIQ == rh.ESPERA_SUCESOS and datetime.now(UTC) > FIN - timedelta(days=9999)
