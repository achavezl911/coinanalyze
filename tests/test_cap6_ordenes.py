"""CAP-6 · coin-op repone-cinta --ordenes: las horas que dicen sumadas y a las que les faltan las ordenes de los minutos repuestos quedan
perdidas, y las dos rutas que las leen las dicen sin dato. Contra un Postgres de verdad."""
from __future__ import annotations

from datetime import UTC, datetime, timedelta
from decimal import Decimal as D

import asyncpg
import pytest
from test_orderflow_grandes import _marcas, _ordenes, conn  # noqa: F401  (conn es la fixture)

from app import orderflow as of
from app import orderflow_lectura as lec
from scripts import orderflow_repone as r

MIN, HORA = timedelta(minutes=1), timedelta(hours=1)
H = datetime(2026, 12, 20, 19, tzinfo=UTC)
MARCA = H + 3 * HORA + timedelta(minutes=17, microseconds=123_457)
PERP = ("binance_usdm", "bybit_linear", "okx_swap", "bitget_usdt", "deribit_perp")
MARCAS = "SELECT row_to_json(h)::text FROM orderflow_orden_hecha h ORDER BY symbol, ts"


async def hora(c, *, h: datetime = H, activo: str = "BTC", usd: dict[str, float], repuestos: dict[str, range], ordenes=(), grandes=(),
               quien: str = "scripts.orderflow_repone", estado: str = "recovered") -> None:
    """Una hora con su volumen por minuto y venue, los minutos repuestos de cada uno (en un hueco) y sus ordenes y grandes ((minuto, venue, usd))."""
    await c.executemany("INSERT INTO orderflow_minuto SELECT $1::timestamptz + i * interval '1 minute',$2,$3,$4,0,1,0,1,0,0,0,0,0,NULL "
                        "FROM generate_series(0,59) i", [(h, v, activo, D(str(x))) for v, x in usd.items()])
    for v, ms in repuestos.items():
        await c.execute("INSERT INTO data_gap(feed,feed_class,exchange,market,symbol,granularity,start_ts,end_ts,evidence_type,detection_reason,"
                        "detection_source,status,resolved_at,recovered_at,recovered_by) VALUES('orderflow','event_stream',$1,'perp',$2,'trade',$3,$4,"
                        "'disconnect','x','app.orderflow',$6,now(),CASE WHEN $6='recovered' THEN now() END,CASE WHEN $6='recovered' THEN $5 END)",
                        v, activo, h + ms.start * MIN + timedelta(seconds=7), h + ms.stop * MIN - timedelta(seconds=3), quien, estado)
    await _ordenes(c, [(h + i * MIN + timedelta(milliseconds=40), v, x, True, "90000") for i, v, x in ordenes], activo)
    await c.executemany("INSERT INTO orderflow_grande(ts,venue,symbol,precio,base,usd,compra,id,umbral_usd) VALUES($1,$2,$3,90000,1,$4,true,$5,1)",
                        [(h + i * MIN + timedelta(milliseconds=40, microseconds=300), v, activo, D(x), f"{h}{i}{v}") for i, v, x in grandes])
    await c.execute("INSERT INTO orderflow_orden_hecha(ts,symbol,hecha,filas) VALUES($1,$2,$3,$4)", h, activo, MARCA, len(ordenes))


TODOS = dict.fromkeys(PERP, 1_000_000.0) | dict.fromkeys(sorted(of.VENUES_SPOT), 100_000.0)


async def mira(c, tmp_path, **k):
    dicho: list[str] = []
    return await r.ordenes(c, copias=tmp_path, log=dicho.append, **k), dicho


async def test_la_hora_repuesta_sin_sus_ordenes_queda_perdida_y_las_rutas_lo_dicen(conn, tmp_path):  # noqa: F811
    await hora(conn, usd=TODOS, repuestos=dict.fromkeys(TODOS, range(60)), grandes=[(3, "binance_usdm", 2_000_000)])
    await _marcas(conn, [H - HORA, H + HORA])
    antes = await conn.fetch(MARCAS)
    ensayo, dice = await mira(conn, tmp_path, escribe=False)
    assert ensayo == {"horas": 1, "a_medias": 0, "perdidas": 1, "marcadas": 0} and await conn.fetch(MARCAS) == antes and not list(tmp_path.iterdir())
    assert dice == ["BTC 2026-12-20T19Z: 0 ordenes; 540 minutos repuestos sin las suyas (binance_spot binance_usdm bitget_usdt bybit_linear bybit_spot "
                    "coinbase_spot deribit_perp okx_spot okx_swap), el 100.0 % del volumen de la hora; 1 grandes fuera de toda orden: se daria por perdida"]
    a, b = lec.iso(H - HORA), lec.iso(H + 2 * HORA)
    zona = await lec.grandes_zona(conn, symbol="BTC", desde=a, hasta=b, paso="10")
    assert zona["horas_sin_dato"] == []                                        # «no hubo ordenes grandes»
    hecho, dice2 = await mira(conn, tmp_path, escribe=True)
    assert hecho == ensayo | {"marcadas": 1} and dice2[0] == dice[0].replace("se daria", "se da")
    sin = [{"hora": lec.iso(H), "motivo": "perdida"}]
    assert (await lec.grandes_zona(conn, symbol="BTC", desde=a, hasta=b, paso="10"))["horas_sin_dato"] == sin
    spot = await lec.grandes_spot(conn, symbol="BTC", horas=48)
    assert sin[0] in spot["horas_sin_dato"] and lec.iso(H) not in {f["hora"] for f in spot["filas"]}
    capa = await lec.grandes_capa(conn, symbol="BTC", desde=a, hasta=b, marco="1h", paso=None, venues=None)
    assert [v["estado"] for v in capa["velas"]] == ["HECHO", "FALTA DATO", "HECHO"]
    assert [(t["desde"], t["hasta"], t["motivo"]) for t in capa["tramos_sin_dato"]] == [(lec.iso(H), lec.iso(H + HORA), lec.PERDIDA)]
    assert await mira(conn, tmp_path, escribe=True) == ({"horas": 0, "a_medias": 0, "perdidas": 0, "marcadas": 0}, [])      # la segunda vuelta
    copia, = tmp_path.glob("*.jsonl.gz")
    assert await r.deshace(conn, copia, escribe=False, log=dice.append) == (1, 0) and await conn.fetch(MARCAS) != antes
    assert await r.deshace(conn, copia, escribe=True, log=dice.append) == (1, 0) and await conn.fetch(MARCAS) == antes
    assert await r.deshace(conn, copia, escribe=True, log=dice.append) == (0, 0)


BIEN = [(i, "binance_usdm", 300_000) for i in range(60)]


@pytest.mark.parametrize(("k", "horas"), [
    ({"usd": {"binance_usdm": 5e6}, "repuestos": {}}, 0),                                                     # nada repuesto: no hubo y ya esta
    ({"usd": {"binance_usdm": 5e6}, "repuestos": {"binance_usdm": range(60)}, "ordenes": BIEN}, 0),           # repuesta con las suyas
    ({"usd": {"binance_usdm": 5e6}, "repuestos": {"binance_usdm": range(60)}, "estado": "unrecoverable"}, 0),
    ({"usd": {"binance_usdm": 5e6}, "repuestos": {"binance_usdm": range(60)}, "quien": "otro"}, 0),
    ({"usd": {"binance_usdm": 416_666.66}, "repuestos": {"binance_usdm": range(60)}}, 0),                     # 100 suelos de 250.000, menos un pelo
    ({"usd": {"binance_usdm": 416_666.67}, "repuestos": {"binance_usdm": range(60)}}, 1),
    ({"usd": {"binance_usdm": 1000}, "repuestos": {"binance_usdm": range(60)}, "grandes": [(5, "binance_usdm", 1_000_000)]}, 1),   # la prueba una grande
    ({"usd": {"binance_usdm": 1000}, "repuestos": {"binance_usdm": range(60)}, "grandes": [(5, "binance_usdm", 249_999)]}, 0),     # no llega al suelo
    ({"usd": {"binance_usdm": 1000}, "repuestos": {"binance_usdm": range(60)}, "grandes": [(5, "binance_usdm", 1_000_000)],
      "ordenes": [(5, "binance_usdm", 1_000_000)]}, 0),                                                       # esta en su orden
    ({"usd": {"binance_usdm": 1000}, "repuestos": {"binance_usdm": range(60)}, "grandes": [(5, "binance_usdm", 1_000_000)],
      "ordenes": [(5, "bybit_linear", 1_000_000)]}, 1)])                                                      # la de otra bolsa no la prueba
async def test_una_hora_de_verdad_sin_ordenes_se_queda_como_esta(conn, tmp_path, k, horas):  # noqa: F811
    await hora(conn, **k)
    antes = await conn.fetch(MARCAS)
    cuenta, _ = await mira(conn, tmp_path, escribe=True)
    assert cuenta["horas"] == horas and (await conn.fetch(MARCAS) == antes) is (horas == 0)


@pytest.mark.parametrize(("repuestos", "perdida"), [(29, False), (30, True)])
async def test_la_que_le_falta_menos_de_la_mitad_se_dice_y_se_queda(conn, tmp_path, repuestos, perdida):  # noqa: F811
    await hora(conn, usd={"bybit_linear": 2e6}, repuestos={"bybit_linear": range(repuestos)})
    await hora(conn, activo="SOL", h=H + HORA, usd={"okx_spot": 1000}, repuestos={"okx_spot": range(60)})
    cuenta, dice = await mira(conn, tmp_path, escribe=True)
    assert cuenta == {"horas": 1, "a_medias": 1 - perdida, "perdidas": int(perdida), "marcadas": int(perdida)}
    assert dice[0].endswith("se da por perdida" if perdida else "a medias, se queda como esta")
    assert await conn.fetchval("SELECT count(*) FROM orderflow_orden_hecha WHERE perdida") == perdida


async def test_un_corte_no_deja_ninguna_y_una_marca_que_cambia_tampoco(conn, tmp_path, monkeypatch):  # noqa: F811
    for k in range(3):
        await hora(conn, h=H + k * HORA, usd=TODOS, repuestos=dict.fromkeys(TODOS, range(60)))
    antes, hace, n = await conn.fetch(MARCAS), asyncpg.Connection.execute, [0]

    async def corta(self, sql, *args, **k):
        if sql == of.CAMBIA_MARCA_ORDEN_SQL:
            n[0] += 1
            if n[0] == 3:
                raise ConnectionResetError("corte")
        return await hace(self, sql, *args, **k)

    with monkeypatch.context() as mp:
        mp.setattr(asyncpg.Connection, "execute", corta)
        with pytest.raises(ConnectionResetError):
            await mira(conn, tmp_path, escribe=True)
    assert await conn.fetch(MARCAS) == antes
    sin_cerrar, = tmp_path.glob("*.jsonl.gz")
    assert await r.deshace(conn, sin_cerrar, escribe=True, log=str) == (0, r.SIN_CIERRE)      # nada que devolver, y dice que se corto
    assert (await mira(conn, tmp_path, escribe=True))[0]["marcadas"] == 3
    copia = max(tmp_path.glob("*.jsonl.gz"))
    await conn.execute("UPDATE orderflow_orden_hecha SET hecha = hecha + interval '1 microsecond' WHERE ts = $1", H + HORA)
    hay = await conn.fetch(MARCAS)
    with pytest.raises(r.NoDeshace, match="ya no es la que esa corrida dejo"):
        await r.deshace(conn, copia, escribe=True, log=str)
    assert await conn.fetch(MARCAS) == hay


@pytest.mark.parametrize("cambio", ["hecha = hecha + interval '1 microsecond'", "filas = 7"])
async def test_si_la_captura_vuelve_a_sumar_una_hora_entre_mirar_y_escribir_no_se_toca_ninguna(conn, tmp_path, monkeypatch, cambio):  # noqa: F811
    for k in range(3):
        await hora(conn, h=H + k * HORA, usd=TODOS, repuestos=dict.fromkeys(TODOS, range(60)))
    antes, hace = await conn.fetch(MARCAS), asyncpg.Connection.execute

    async def se_adelanta(self, sql, *args, **k):
        if sql == of.ORDEN_CERROJO:
            await hace(self, f"UPDATE orderflow_orden_hecha SET {cambio} WHERE ts = $1", H + 2 * HORA)
        return await hace(self, sql, *args, **k)

    with monkeypatch.context() as mp:
        mp.setattr(asyncpg.Connection, "execute", se_adelanta)
        with pytest.raises(r.SinCopia, match="su marca cambio entre mirar y escribir"):
            await mira(conn, tmp_path, escribe=True)
    assert await conn.fetch(MARCAS) == antes


def test_sola():
    for otra in (["--desde", "2026-12-19"], ["--venue", "bybit_spot"], ["--grandes"], ["--parte"], ["--deshace", "x"], ["--contraste", "0"]):
        with pytest.MonkeyPatch.context() as mp, pytest.raises(SystemExit):
            mp.setattr("sys.argv", ["orderflow_repone.py", "--ordenes", *otra])
            r.main()
