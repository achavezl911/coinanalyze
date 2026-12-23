"""T51 · lo comun de las pruebas del registro de operaciones: una base con el mercado plantado y un bot de mentira que solo
ensena lo que el escritor lee (pos, libro y la conexion). TODO ES INVENTADO."""

from __future__ import annotations

import json
import os
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

import asyncpg
import pytest

from app.registro import cierre, contexto, escritor

MIN, SEG = timedelta(minutes=1), timedelta(seconds=1)
T = datetime(2026, 12, 15, 10, 37, 5, tzinfo=UTC)  # la apertura de casi todas las pruebas (martes)
SIM = {"BTCUSDT": "BTCUSDT_PERP.A", "ETHUSDT": "ETHUSDT_PERP.A", "SOLUSDT": "SOLUSDT_PERP.A"}
PRECIO = {"BTCUSDT": 50000.0, "ETHUSDT": 2000.0, "SOLUSDT": 100.0}
VIDAS = Path(__file__).parent / "fixtures" / "t51_vidas.tsv"


def ms(t: datetime) -> int:
    return round(t.timestamp() * 1000)


def ident(t: datetime = T, par: str = "BTCUSDT", lado: str = "Buy") -> str:
    return f"{par}:{lado}:{ms(t)}"


def lectura(t: datetime = T, tras: float = 15, **kw) -> dict:
    """La primera lectura de una posicion, como la deja el bot en pos: `visto` es su reloj, en ms."""
    return {"clave": "BTCUSDT:Buy", "symbol": "BTCUSDT", "lado": 1, "entrada": 50000.0, "cantidad": 0.01, "stop": 49000.0,
            "objetivo": 52000.0, "visto": ms(t + tras * SEG)} | kw


@pytest.fixture
async def c(monkeypatch):
    dsn = os.environ.get("TEST_DATABASE_URL")
    if not dsn:
        pytest.skip("TEST_DATABASE_URL is not configured")
    # con la maquina cargada una consulta sana pasa de 2 s: el registro la corta y la repite en la pasada siguiente, y la prueba, que
    # da las justas, lo veria rojo. Lo que hacen los limites se prueba donde se fijan aposta.
    for limite, holgado in (("CONSULTA_MS", 60_000), ("VIDA_S", 200), ("TOPE_S", 300)):
        monkeypatch.setattr(escritor, limite, holgado)
    conn = await asyncpg.connect(dsn, server_settings={"timezone": "UTC"})
    tr = conn.transaction()
    await tr.start()
    try:
        for par, s in SIM.items():
            await conn.execute("INSERT INTO symbols(symbol, base_asset) VALUES ($1, $2) ON CONFLICT DO NOTHING", s, par[:3])
        for tabla in ("orderflow_celda", "orderflow_minuto", "derivados_vivo", "libro_minuto"):  # una sola para los 30 dias: 500 por dia y tabla cuestan 30 s
            await conn.execute(f"CREATE TABLE {tabla}_t51 PARTITION OF {tabla} DEFAULT")
        yield conn
    finally:
        await tr.rollback()
        await conn.close()


class _Claves(dict):
    """Las claves del libro de vidas: cada vida que el bot tiene o tuvo delante, con una lectura buena sin ella 60 s antes."""

    def __init__(self, bot):
        super().__init__({"BTCUSDT:Buy": {"pasadas": []}})
        self.bot = bot

    def get(self, clave, nada=None):
        suyas = [] if self.bot.ciego else sorted({i for i in (*self.bot.pos, *EVALUADAS) if i.rpartition(":")[0] == clave})
        runs = [[u + 15_000, u + 15_000, 1.0, 1.0, u, u, i, [u - 45_000, 1, None, u - 45_000], None]
                for i in suyas for u in [int(i.rpartition(":")[2])]]
        return {"runs": runs, "pasadas": []} if runs else nada


EVALUADAS: set[str] = set()  # las que planta cerrada()


class Bot:
    """Lo que el escritor usa del bot, y lo que dice de el. `ciego`: no vio abrirse ninguna; `bybit`, a quien pregunta entonces."""

    def __init__(self, db, pos=None, pasadas=(), ciego=False, bybit=None):
        self.db, self.pos, self.dicho, self.bueno, self.ciego, self.bybit = db, pos or {}, [], 0, ciego, bybit
        self.libro = SimpleNamespace(claves=_Claves(self), previas=[])
        self.libro.claves["BTCUSDT:Buy"]["pasadas"] = [list(p) for p in pasadas]
        self.registro = escritor.Registro(self)

    def anota(self, nombre, texto, op=None, **_):
        self.dicho.append((nombre, texto, op))

    def bien(self, *ops):
        self.bueno += 1


async def velas_1m(c, simbolo: str, desde: datetime, n: int, precio: float) -> None:
    await c.execute(
        "INSERT INTO ohlcv(ts, symbol, interval, open, high, low, close, volume, buy_volume, tx, btx)"
        " SELECT $1::timestamptz + k * interval '1 minute', $2, '1min', $4, $4, $4, $4, 1, 0.5, 2, 1 FROM generate_series(0, $3::int - 1) k",
        desde, simbolo, n, precio)


async def velas_5m(c, simbolo: str, hasta: datetime, dias: float = 8, sigma_pct: float = 2.0) -> None:
    """Un precio que sube y baja lo mismo cada 5 min: la varianza de un dia da exactamente sigma_pct."""
    fin = hasta.replace(minute=hasta.minute // 5 * 5, second=0, microsecond=0)
    await c.execute(
        "INSERT INTO ohlcv(ts, symbol, interval, open, high, low, close, volume, buy_volume, tx, btx)"
        " SELECT $1::timestamptz - k * interval '5 minutes', $2, '5min', p, p, p, p, 1, 0.5, 2, 1"
        " FROM (SELECT k, 100 * exp((k % 2) * $4::float8 / 100 / sqrt(288)) AS p FROM generate_series(1, $3::int) k) x",
        fin, simbolo, round(dias * 288), sigma_pct)


async def cinta(c, ts: datetime, compra: float = 70.0, venta: float = 30.0) -> None:
    await c.execute("INSERT INTO spot_trades_agg(ts, symbol, exchange, interval, buy_vol_usd, sell_vol_usd, inst_buy_usd,"
                    " inst_sell_usd, mid_buy_usd, mid_sell_usd, retail_buy_usd, retail_sell_usd, trade_count, venue_count)"
                    " VALUES ($1, 'BTC', 'combined', '1min', $2, $3, 0, 0, 0, 0, 0, 0, 9, 2)", ts, compra, venta)
    await c.execute("INSERT INTO futures_trades_agg(ts, symbol, exchange, interval, buy_vol_usd, sell_vol_usd, large_buy_usd,"
                    " large_sell_usd, trade_count, venue_count) VALUES ($1, 'BTCUSDT_PERP.A', 'combined', '1min', $2, $3, 0, 0, 9, 2)",
                    ts, compra, venta)


async def derivados(c, ts: datetime, recibido: datetime | None = None, oi: float = 1000.0, previsto: float = 0.0001,
                    proximo: datetime | None = None, venues=("binance_usdm", "bybit_linear")) -> None:
    for v in venues:
        await c.execute("INSERT INTO derivados_vivo(ts, recibido, venue, symbol, oi_base, oi_usd, marca, indice, funding_previsto,"
                        " funding_proximo) VALUES ($1, $2, $3, 'BTC', $4, 1, 50000, 50000, $5, $6)",
                        ts, recibido or ts, v, oi, previsto, proximo or T.replace(hour=16, minute=0, second=0))


async def flujo(c, minuto: datetime, segundos: int = 60, escrito: datetime | None = None, definitivo: bool = True,
                salvo: dict | None = None) -> None:
    for v in contexto.BOLSAS:
        await c.execute("INSERT INTO orderflow_cobertura(ts, venue, symbol, segundos, operaciones, definitivo, escrito)"
                        " VALUES ($1, $2, 'BTC', $3, 5, $4, $5)",
                        minuto, v, (salvo or {}).get(v, segundos), definitivo, escrito or minuto + 131 * SEG)
        await c.execute("INSERT INTO orderflow_celda(ts, venue, symbol, nivel, compra_base, venta_base, compra_usd, venta_usd, compras,"
                        " ventas) VALUES ($1, $2, 'BTC', 50000, 1, 1, 30, 10, 3, 2)", minuto, v)


async def libro(c, minuto: datetime, segundos: int = 60, salvo: dict | None = None) -> None:
    for v in contexto.BOLSAS:
        await c.execute("INSERT INTO libro_cobertura(ts, venue, symbol, segundos, fotos, escrito) VALUES ($1, $2, 'BTC', $3, 12, $4)",
                        minuto, v, (salvo or {}).get(v, segundos), minuto + 63 * SEG)
    await c.execute("INSERT INTO libro_minuto(ts, venue, symbol, ts_libro, compra, venta, paso, compra_nivel, compras, venta_nivel, ventas,"
                    " alcance_compra, alcance_venta, minuto) VALUES ($1, 'bybit_linear', 'BTC', $1, 49995, 50005, 1, 49995, '{1}', 50005,"
                    " '{1}', 1, 1, $2)", minuto + 55 * SEG, minuto)


async def empuje(c, abierta: datetime, horas: int = 420, hecha: datetime | None = None) -> None:
    """Contado que compra mucho mas de lo suyo en las 4 ultimas horas cerradas; futuros, lo de siempre."""
    fin = abierta.replace(minute=0, second=0, microsecond=0)
    await c.execute(
        "INSERT INTO orderflow_minuto(ts, venue, symbol, compra_usd, venta_usd, compra_base, venta_base, compras, ventas,"
        " compra_grande_usd, venta_grande_usd, compras_grandes, ventas_grandes)"
        " SELECT $1::timestamptz - k * interval '1 minute', v, 'BTC',"
        " CASE WHEN v = 'binance_spot' AND k <= 240 THEN 900 ELSE 100 + ((k - 1) / 60) % 7 END, 103, 1, 1, 1, 1, 0, 0, 0, 0"
        " FROM generate_series(1, $2::int * 60) k, unnest(ARRAY['binance_spot', 'binance_usdm']) v", fin, horas)
    await c.execute("INSERT INTO orderflow_minuto_hecha(ts, symbol, hecha, filas) SELECT $1::timestamptz - k * interval '1 hour', 'BTC',"
                    " least($1::timestamptz - k * interval '1 hour' + interval '100 minutes', $3::timestamptz), 540"
                    " FROM generate_series(1, $2::int) k", fin, horas, hecha or abierta)


async def mercado(c, abierta: datetime = T) -> None:
    """Todo lo que el contexto de BTC mira, al dia de `abierta`."""
    m = abierta.replace(second=0, microsecond=0)
    await velas_1m(c, SIM["BTCUSDT"], m - 120 * MIN, 120, 50000.0)
    await velas_5m(c, SIM["BTCUSDT"], abierta)
    await cinta(c, m - MIN)
    await derivados(c, m)
    await flujo(c, contexto.ultimo_minuto(abierta, contexto.MARGEN_FLUJO))
    await libro(c, contexto.ultimo_minuto(abierta, contexto.MARGEN_LIBRO))
    await empuje(c, abierta)
    await c.execute("INSERT INTO bot_evento(ts, tipo, symbol, minuto, lado, enviada) VALUES ($1, 'rafaga', 'BTCUSDT', $2, -1, true)",
                    abierta - 60 * MIN, m - 61 * MIN)


async def cerrada(c, i: str, ordenes: list[tuple], pnl: float | None, *, primera: dict | None = None, nota: str | None = None,
                  tipo: str = "Trade") -> None:
    """Lo que el bot deja de una vida evaluada y cerrada: su veredicto, sus filas de closed-pnl y su cierre.
    ordenes: [(orden, cantidad, entrada, salida, pnl, cerrada)]."""
    par = i.split(":")[0]
    EVALUADAS.add(i)
    await c.execute("INSERT INTO bot_evaluacion(tipo, posicion, veredicto, detalle) VALUES ('veredicto', $1, 'NO EVALUABLE', $2::jsonb)",
                    i, json.dumps({"motivo": "posicion nueva", "posicion": primera}))
    for o, q, e, x, p, t in ordenes:
        await c.execute("INSERT INTO bot_operacion(orden, symbol, cantidad, entrada, salida, pnl_usd, cerrada, detalle)"
                        " VALUES ($1, $2, $3, $4, $5, $6, $7, $8::jsonb)", o, par, q, e, x, p, t, json.dumps({"execType": tipo}))
    await c.execute("INSERT INTO bot_evaluacion(tipo, posicion, veredicto, pnl_usd, detalle) VALUES ('cierre', $1, 'NO EVALUABLE', $2, $3::jsonb)",
                    i, pnl, json.dumps({"ordenes": [o[0] for o in ordenes], "nota": nota}))


async def ctx(c, i: str) -> dict:
    return json.loads(await c.fetchval("SELECT contexto FROM operacion_contexto WHERE posicion = $1", i))


async def cierre_de(c, i: str) -> dict | None:
    f = await c.fetchrow("SELECT * FROM operacion_cierre WHERE posicion = $1", i)
    return dict(f) | {"detalle": json.loads(f["detalle"])} if f else None


def las_40() -> list[dict]:
    lineas = [x for x in VIDAS.read_text(encoding="utf-8").splitlines() if not x.startswith("#")]
    return [dict(zip(lineas[0].split("\t"), x.split("\t"), strict=True)) for x in lineas[1:]]


async def planta_las_40(c) -> list[dict]:
    """Las 40 vidas de t51_vidas.tsv, con sus velas: 3 dias planos por moneda y, dentro de cada vida, una vela con su maximo
    y su minimo; las que faltan se borran del principio."""
    vidas, t0 = las_40(), datetime(2026, 12, 13, tzinfo=UTC)
    for par, precio in PRECIO.items():
        await velas_1m(c, SIM[par], t0, 3 * 1440 + 600, precio)
        await velas_5m(c, SIM[par], T + 24 * 60 * MIN, dias=12)
    for v in vidas:
        a = datetime.fromisoformat(v["abierta"].replace("Z", "+00:00"))
        fin, lado, num = a + int(v["dura_s"]) * SEG, int(v["lado"]), lambda k, v=v: float(v[k]) if v[k] else None
        v["id"] = ident(a, v["par"], "Buy" if lado > 0 else "Sell")
        sal = [[float(x) for x in s.split("@")] for s in v["salidas"].split(";")]
        ordenes = [(f"inventada-{v['n']}-{k}", q, e, x, p, fin - (len(sal) - 1 - k) * 5 * MIN) for k, (q, e, x, p) in enumerate(sal)]
        await cerrada(c, v["id"], ordenes, sum(s[3] for s in sal), tipo=v["tipo"], primera=lectura(
            a, par=v["par"], lado=lado, entrada=num("entrada"), cantidad=num("cantidad"), stop=num("stop"), objetivo=num("objetivo")))
        if enteros := int(v["minutos_enteros"]):
            i0 = a.replace(second=0) + (MIN if a.second else 0 * MIN)
            alto, bajo = float(v["alto"]), float(v["bajo"])
            if not bajo <= PRECIO[v["par"]] <= alto:  # esa vida va a otro precio que el resto del dia
                await c.execute("UPDATE ohlcv SET open = $4, high = $4, low = $4, close = $4 WHERE symbol = $1 AND interval = '1min'"
                                " AND ts >= $2 AND ts < $3", SIM[v["par"]], i0, i0 + enteros * MIN, num("entrada"))
            await c.execute("UPDATE ohlcv SET high = $3, low = $4 WHERE symbol = $1 AND interval = '1min' AND ts = $2",
                            SIM[v["par"]], i0 + (enteros - 1) * MIN, alto, bajo)
            await c.execute("DELETE FROM ohlcv WHERE symbol = $1 AND interval = '1min' AND ts >= $2 AND ts < $3",
                            SIM[v["par"]], i0, i0 + int(v["faltan"]) * MIN)
    return vidas



async def una_apuntada(c, abierta: datetime) -> None:
    """Para el banco de rutas (tests/rutas_banco.py): una operacion INVENTADA ya escrita, con la misma forma cualquier dia."""
    i, h = ident(abierta), contexto.iso(abierta)
    datos = {k: contexto.sin_calcular("inventado") for k in contexto.CAMPOS} | {
        "precio": {"valor": 50000.0, "hora": h, "fuente": "inventada", "estado": "ok", "edad_s": 0.0, "limite_s": 120},
        "sesion": {"valor": "resto", "hora": h, "fuente": "inventada", "estado": "ok"}}
    detalle = {"ordenes": 1, "sin": {}, "fuente": "inventada", "nominal_usd": 500.0, "entrada_media": 50000.0, "parciales": 0,
               "ampliada": False, "perdida_stop_usd": 10.0, "minutos_enteros": 59, "mae_pb": 100.0, "mfe_pb": 200.0, "al_menos": False,
               "sigma_d_pct": 2.0, "sigma_clase": contexto.SIGMA_CLASE, "control": {"fuente": "inventada", "hora": h, "n": 12, "minutos": 60, "neto_pb": -11.0}}
    await c.execute(escritor.CONTEXTO_SQL, i, "BTCUSDT", 1, abierta, abierta, contexto.VERSION, json.dumps(datos), True, "lecturas")
    await c.execute(escritor.CIERRE_SQL, i, abierta + 60 * MIN, 90.0, 0.4, 0.5, 1.0, 60.0, "otro", 0, abierta + 90 * MIN,
                    cierre.VERSION, json.dumps(detalle))
