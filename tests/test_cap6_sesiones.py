"""CAP-6 · el flujo de dos mercados de una sesion, sumado minuto a minuto con las dos capturas (app/minuto_entero.py suma_de_sesion y
app/daily_agg.py), y coin-op repone-sesiones --flujo, que lo aplica a lo ya guardado. Contra un Postgres de verdad."""
from __future__ import annotations

import asyncio
import inspect
import json
import math
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import asyncpg
import pytest
import ses1_mercado as m
from banco_checks import CHECKS, arnes, corre, esquema
from ses1_mercado import BTC, MIN, UN_DIA

from app import daily_agg
from app import minuto_entero as me
from app.metrics import session_bounds
from app.minuto_entero import CONTADO, CORTA, FUTUROS, HOLGURA
from scripts import sesiones_repone as T

S = date(2026, 11, 20)
S_INI = session_bounds(S)[0]
AHORA = datetime(2026, 12, 24, 18, 0, tzinfo=UTC)
OTONO, PRIMAVERA = date(2026, 11, 1), date(2026, 3, 8)           # 25 y 23 horas en Nueva York
TABLAS = ("daily_session_agg", *m.FUENTES, "futures_trades_realtime", "orderflow_minuto", "orderflow_minuto_hecha", "orderflow_cobertura",
          "orderflow_celda", "orderflow_cinta")
RAFAGA = range(200, 207)                                         # 7 minutos: el 0,49 % de los segundos y el 5 % del volumen
VIEJA_SQL = """SELECT sum(buy_vol_usd - sell_vol_usd) AS cvd, count(*)::int AS minutos, sum(covered_seconds)::int AS segundos,
                      sum(buy_vol_usd + sell_vol_usd) AS volumen
                 FROM futures_trades_agg WHERE exchange = 'combined' AND venue_count = 2 AND ts >= $1 AND ts < $2"""


def real(exchange: str, i: int) -> tuple[float, float]:
    """La compra y la venta de verdad del minuto i. En la rafaga, unas quince veces lo de un minuto normal y casi todo venta."""
    base = 1e6 if exchange == "binance" else 4e5
    if i in RAFAGA:
        return base * 1.25, base * (29.4 + i / 1000)
    return round(base * (1 + 0.3 * math.sin(i)), 4), round(base * (1 + 0.3 * math.cos(i * 1.7)), 4)


@dataclass
class Mundo:
    """Lo que tiene cada captura de una sesion. `nuestro` y `suyo`: (exchange, minuto) -> (compra, venta, segundos), o None si no esta;
    lo que no se dice es entero en las dos. `ops`: cuantas dice la cobertura, si no son las del total."""

    nuestro: dict = field(default_factory=dict)
    suyo: dict = field(default_factory=dict)
    ops: dict = field(default_factory=dict)
    sin_fila: set = field(default_factory=set)                    # la cobertura que la poda ya se llevo
    sin_marca: set = field(default_factory=set)                   # horas (0, 1, ...) de orderflow sin sumar
    sin_definir: set = field(default_factory=set)
    despues: int | None = 60                                      # lo que dice orderflow del primer minuto de la sesion siguiente
    celdas: bool = False
    dsn: str = ""

    async def pon(self, c, sesion: date, mercado=FUTUROS) -> None:
        ini, fin = session_bounds(sesion)
        n, symbol = int((fin - ini) / MIN), BTC if mercado is FUTUROS else "BTC"
        filas, junto, minutos, cobertura, celdas = [], {}, [], [], []
        for x, venue in mercado.venues.items():
            for i in range(n):
                ts, lo = ini + i * MIN, self.nuestro.get((x, i), (*real(x, i), 60))
                if lo is not None:
                    filas.append((ts, symbol, x, 1, *lo))
                    junto.setdefault(i, []).append(lo)
                suyo = self.suyo.get((x, i), (*real(x, i), 60))
                if suyo is None:
                    continue
                k = int(suyo[0] > 0), int(suyo[1] > 0)
                if sum(k):
                    minutos.append((ts, venue, "BTC", suyo[0], suyo[1], k[0], k[1], *k))
                    if self.celdas:
                        celdas.append((ts, venue, "BTC", 81_000, *k, suyo[0], suyo[1], *k))
                if (x, i) not in self.sin_fila:
                    cobertura.append((ts, venue, "BTC", suyo[2], self.ops.get((x, i), sum(k)), (x, i) not in self.sin_definir))
            if self.despues is not None:
                cobertura.append((fin, venue, "BTC", self.despues, 1, True))
            cobertura += [(ini + i * MIN, venue, "ETH", 60, 1, True) for i in range(n)]  # a otra se la oye: el cero de BTC es suyo (CAP-8)
        filas += [(ini + i * MIN, symbol, "combined", 2, sum(z[0] for z in d), sum(z[1] for z in d), min(z[2] for z in d))
                  for i, d in junto.items() if len(d) == 2]
        cifra = "large_buy_usd,large_sell_usd" if mercado is FUTUROS else \
            "inst_buy_usd,inst_sell_usd,mid_buy_usd,mid_sell_usd,retail_buy_usd,retail_sell_usd"
        await c.executemany(f"INSERT INTO {mercado.tabla}(ts,symbol,exchange,venue_count,interval,buy_vol_usd,sell_vol_usd,covered_seconds,"
                            f"trade_count,{cifra}) VALUES($1,$2,$3,$4,'1min',$5,$6,$7,9,least(3,$5::float8),least(1,$6::float8)"
                            f"{'' if mercado is FUTUROS else ',0,0,0,0'})", filas)
        await c.executemany("INSERT INTO orderflow_minuto VALUES($1,$2,$3,$4,$5,$6,$7,$8,$9,0,0,0,0,NULL)", minutos)
        await c.executemany("INSERT INTO orderflow_cobertura(ts,venue,symbol,segundos,operaciones,definitivo) VALUES($1,$2,$3,$4,$5,$6)",
                            cobertura)
        await c.executemany("INSERT INTO orderflow_celda VALUES($1,$2,$3,$4,$5,$6,$7,$8,$9,$10)", celdas)
        hora = ini.replace(minute=0)
        await c.executemany("INSERT INTO orderflow_minuto_hecha(ts,symbol,filas) VALUES($1,'BTC',1) ON CONFLICT DO NOTHING",
                            [(hora + h * timedelta(hours=1),) for h in range(n // 60 + 1) if h not in self.sin_marca])


def verdad(n: int = 1440) -> float:
    return sum(a - b for x in FUTUROS.venues for a, b in (real(x, i) for i in range(n)))


def corta_en_binance(parte: float = 0.0, seg: int = 0) -> dict:
    """La rafaga como la dejo el colector: de Binance queda `parte` de cada minuto."""
    return {("binance", i): (real("binance", i)[0] * parte, real("binance", i)[1] * parte, seg) for i in RAFAGA}


async def pon_velas(c, sesion: date = S, symbol: str = BTC, *, peso: float | None = None, donde: tuple[int, ...] = (699, 700)) -> dict:
    """Las velas de Binance de la sesion, a un dolar la moneda. Con `peso`, las de `donde` llevan entre todas esa parte del volumen.
    Devuelve lo que la fila de la sesion saca de ellas."""
    ini, fin = session_bounds(sesion)
    v = {i: (sum(real("binance", i)), real("binance", i)[0]) for i in range(int((fin - ini) / MIN))}
    if peso is not None:
        uno = sum(x for i, (x, _) in v.items() if i not in donde) * peso / (1 - peso) / len(donde)
        v |= dict.fromkeys(donde, (uno, uno / 2))
    await c.executemany("INSERT INTO ohlcv(ts,symbol,interval,open,high,low,close,volume,buy_volume,tx,btx) VALUES($1,$2,'1min',1,1,1,1,$3,$4,1,1)",
                        [(ini + i * MIN, symbol, x, b) for i, (x, b) in v.items()])
    return dict.fromkeys(("price_open", "price_close", "price_high", "price_low"), 1.0) | {
        "volume_usd": sum(x for x, _ in v.values()), "cvd_fut_usd": sum(2 * b - x for x, b in v.values())}


@asynccontextmanager
async def mercado(mundo: Mundo, sesion: date = S, de=FUTUROS, *, fila: dict | None = None, velas: bool = True):
    async with esquema(*TABLAS) as (c, dsn):
        await mundo.pon(c, sesion, de)
        if fila is not None:
            await m.nueva(c, BTC, sesion, 2, **fila)
            if velas:
                await pon_velas(c, sesion)
        mundo.dsn = dsn
        yield c


async def lee(c, sesion: date = S) -> dict:
    await daily_agg.compute_session(c, BTC, "BTC", sesion)
    return dict(await c.fetchrow("SELECT * FROM daily_session_agg"))


# ----------------------------------------------------------------------------------------- de ahora en adelante
def test_la_rafaga_perdida_vuelve_a_la_cifra_aunque_los_segundos_pasaran_de_sobra():
    async def caso():
        async with mercado(Mundo(nuestro=corta_en_binance())) as c:
            vieja = await c.fetchrow(VIEJA_SQL, *session_bounds(S))
            total = sum(sum(real(x, i)) for x in FUTUROS.venues for i in range(1440))
            assert 0.994 < vieja["segundos"] / 86_400 < 0.996 and vieja["volumen"] / total == pytest.approx(0.95, abs=0.003)
            f = await lee(c)
            assert f["cvd_fut_2v_usd"] == pytest.approx(verdad(), abs=0.005) and f["cvd_fut_2v_minutes"] == 1440
            assert abs(vieja["cvd"] - verdad()) > 1.2e8                                       # lo que se guardaba
    asyncio.run(caso())


@pytest.mark.parametrize("con_orderflow", [True, False])
def test_una_sesion_limpia_da_la_misma_cifra(con_orderflow):
    async def caso():
        nada = {(x, i): None for x in FUTUROS.venues for i in range(1440)}
        async with mercado(Mundo(suyo={} if con_orderflow else nada)) as c:
            vieja, f = await c.fetchrow(VIEJA_SQL, *session_bounds(S)), await lee(c)
            assert f["cvd_fut_2v_usd"] == pytest.approx(vieja["cvd"], abs=0.005) and f["cvd_fut_2v_minutes"] == vieja["minutos"] == 1440
            assert f["cvd_diff_2v_usd"] is None and f["cvd_spot_usd"] is None
    asyncio.run(caso())


@pytest.mark.parametrize(("sesion", "minutos"), [(OTONO, 1500), (PRIMAVERA, 1380)])
def test_los_dias_de_23_y_25_horas(sesion, minutos):
    async def caso():
        async with mercado(Mundo(nuestro=corta_en_binance()), sesion) as c:
            f = await lee(c, sesion)
            assert (f["cvd_fut_2v_minutes"], f["session_expected_minutes"]) == (minutos, minutos)
            assert f["cvd_fut_2v_usd"] == pytest.approx(verdad(minutos), abs=0.005)
    asyncio.run(caso())


@pytest.mark.parametrize(("faltan", "hay"), [(72, True), (73, False)], ids=["el_95_justo", "un_minuto_menos"])
def test_cuentan_solo_los_segundos_que_no_oyo_ninguna_de_las_dos(faltan, hay):
    """Cien minutos sin nada nuestro; de ellos, a orderflow tambien le faltan `faltan`. Limite: el 5 % de 1.440, que son 72."""
    async def caso():
        mundo = Mundo(nuestro={("bybit", i): None for i in range(300, 400)}, suyo={("bybit", i): None for i in range(300, 300 + faltan)})
        async with mercado(mundo) as c:
            f = await lee(c)
            assert f["cvd_fut_2v_minutes"] == 1440 - faltan
            if hay:
                assert f["cvd_fut_2v_usd"] == pytest.approx(verdad() - sum(
                    real(x, i)[0] - real(x, i)[1] for x in FUTUROS.venues for i in range(300, 372)), abs=0.005)
            else:
                assert f["cvd_fut_2v_usd"] is None
    asyncio.run(caso())


@pytest.mark.parametrize("seguro", [True, False])
def test_una_bolsa_ausente_todo_el_dia(seguro):
    async def caso():
        mundo = Mundo(nuestro={("binance", i): None for i in range(1440)}, suyo={} if seguro else {("binance", i): None for i in range(1440)})
        async with mercado(mundo) as c:
            if seguro:
                f = await lee(c)
                assert (f["cvd_fut_2v_usd"], f["cvd_fut_2v_minutes"]) == (pytest.approx(verdad(), abs=0.005), 1440)
            else:                                                 # ni un minuto de las dos: no hay sesion que contar, como hoy
                assert not await daily_agg.compute_session(c, BTC, "BTC", S) and not await m.filas(c)
    asyncio.run(caso())


SUYO = real("binance", 200)
CASOS = {
    # lo que dejamos nosotros, lo de orderflow, y lo que tiene que valer de Binance ese minuto
    "orderflow_tambien_corto_y_oyo_mas": (Mundo(nuestro={("binance", 200): (10.0, 20.0, 5)}, suyo={("binance", 200): (30.0, 70.0, 50)}), (30.0, 70.0)),
    "orderflow_mas_corto_que_nosotros": (Mundo(nuestro={("binance", 200): (10.0, 20.0, 50)}, suyo={("binance", 200): (30.0, 70.0, 5)}), (10.0, 20.0)),
    "sin_cerrar": (Mundo(nuestro={("binance", 200): (10.0, 20.0, 50)}, sin_definir={("binance", 200)}), (10.0, 20.0)),
    "la_cuenta_no_es_la_del_total": (Mundo(nuestro={("binance", 200): (10.0, 20.0, 50)}, ops={("binance", 200): 3}), (10.0, 20.0)),
    "su_hora_sin_sumar": (Mundo(nuestro={("binance", 200): (10.0, 20.0, 50)}, sin_marca={3}), (10.0, 20.0)),
    "oimos_mas_que_orderflow": (Mundo(nuestro={("binance", 200): (SUYO[0] * HOLGURA * 1.00001, 1.0, 59)}), (SUYO[0] * HOLGURA * 1.00001, 1.0)),
    "oimos_mas_en_el_borde": (Mundo(nuestro={("binance", 200): (SUYO[0] * HOLGURA * 0.99999, 1.0, 59)}), SUYO),
    "dice_60_y_es_corto": (Mundo(nuestro={("binance", 200): (SUYO[0], SUYO[1] * 0.5, 60)}), SUYO),
    "dice_60_y_le_falta_menos_del_limite": (Mundo(nuestro={("binance", 200): (SUYO[0], SUYO[1] - sum(SUYO) * CORTA * 0.999, 60)}),
                                            (SUYO[0], SUYO[1] - sum(SUYO) * CORTA * 0.999)),
    "dice_60_y_le_falta_el_1_2_por_ciento": (Mundo(nuestro={("binance", 200): (SUYO[0], SUYO[1] - sum(SUYO) * 0.012, 60)}), SUYO),  # el limite, con cifras
    "dice_60_y_le_falta_el_0_8_por_ciento": (Mundo(nuestro={("binance", 200): (SUYO[0], SUYO[1] - sum(SUYO) * 0.008, 60)}),
                                              (SUYO[0], SUYO[1] - sum(SUYO) * 0.008)),
    "dice_60_y_le_sobra": (Mundo(nuestro={("binance", 200): (SUYO[0] * 2, SUYO[1], 60)}), (SUYO[0] * 2, SUYO[1])),
}


@pytest.mark.parametrize("cual", CASOS)
def test_que_vale_de_un_minuto(cual):
    async def caso():
        mundo, (compra, venta) = CASOS[cual]
        async with mercado(mundo) as c:
            f = await lee(c)
            assert f["cvd_fut_2v_usd"] == pytest.approx(verdad() - (SUYO[0] - SUYO[1]) + compra - venta, abs=0.005) and f["cvd_fut_2v_minutes"] == 1440
    asyncio.run(caso())


CORTADO = {("binance", 201): (1.0, 1.0, 59)}
MITAD_SUYA = {("binance", 200): (SUYO[0] * 0.4, SUYO[1] * 0.4, 60)}      # dice 60 y es falso: le falta mas de la mitad


@pytest.mark.parametrize(("nuestro", "suyo", "despues", "vale", "segundos"), [
    ((SUYO[0], SUYO[1], 55), MITAD_SUYA | CORTADO, 60, SUYO, 55),         # nuestra fila corta tiene mas que ese 60: no la baja
    ((SUYO[0], SUYO[1], 60), MITAD_SUYA | CORTADO, 60, SUYO, 60),
    ((SUYO[0] * 0.5, SUYO[1] * 0.5, 60), CORTADO, 60, (SUYO[0] * 0.5, SUYO[1] * 0.5), 60),    # un 60 sin probar no corrige al nuestro
    ((SUYO[0] * 0.1, SUYO[1] * 0.1, 20), MITAD_SUYA | CORTADO, 60, (SUYO[0] * 0.4, SUYO[1] * 0.4), 59),    # oyo mas: vale, y cuenta como corto
    (None, MITAD_SUYA | CORTADO, 60, (SUYO[0] * 0.4, SUYO[1] * 0.4), 59),
    ((SUYO[0] * 0.1, SUYO[1] * 0.1, 20), {}, 60, SUYO, 60)], ids=["corta_con_mas", "entera", "no_corrige", "oyo_mas", "sin_fila", "probado"])
def test_un_60_de_orderflow_con_el_minuto_siguiente_cortado_no_prueba_nada(nuestro, suyo, despues, vale, segundos):
    async def caso():
        async with mercado(Mundo(nuestro={("binance", 200): nuestro}, suyo=suyo, despues=despues)) as c:
            f = await daily_agg.flujo_de_sesion(c, BTC, S, S_INI)
            assert f["cvd"] == pytest.approx(verdad() - (SUYO[0] - SUYO[1]) + vale[0] - vale[1], abs=0.005)
            assert f["segundos"] == 86_400 - 60 + segundos and f["sin"] == ([] if segundos == 60 else [S_INI + 200 * MIN])
    asyncio.run(caso())


@pytest.mark.parametrize(("despues", "prueba"), [(60, True), (59, False), (None, False)])
def test_el_siguiente_del_ultimo_minuto_es_el_primero_de_la_otra_sesion(despues, prueba):
    async def caso():
        async with mercado(Mundo(nuestro={("bybit", 1439): None}, despues=despues)) as c:
            f = await daily_agg.flujo_de_sesion(c, BTC, S, S_INI)
            assert f["sin"] == ([] if prueba else [session_bounds(S)[1] - MIN]) and f["segundos"] == 86_400 - (not prueba)
    asyncio.run(caso())


def test_la_prueba_esta_en_un_solo_sitio():
    """`busca`, la suma de la sesion y K81 preguntan lo mismo: nadie mas escribe la condicion."""
    prueba = me.entero_sql("c", "d")
    assert prueba in inspect.getsource(me.busca).replace('{entero_sql("c", "d")}', prueba) and prueba in daily_agg.SESSION_QUERY and prueba in daily_agg.FLUJO_SQL
    assert daily_agg.SESSION_QUERY.count(prueba) == 2 and "segundos = 60" not in inspect.getsource(daily_agg) + inspect.getsource(T)
    k81 = (CHECKS / "K81-el-bloque-oscuro-de-la-sesion.sh").read_text(encoding="utf-8")
    assert "from app.minuto_entero import FUTUROS, oido_sql" in k81 and "orderflow_cobertura" not in k81


@pytest.mark.parametrize("otro", [-1, 1])
def test_una_operacion_a_caballo_de_dos_minutos_no_se_suma_dos_veces(otro):
    """Lo que le falta a un minuto de 60 s le sobra al de al lado: no se ha perdido nada, y tomar uno solo de orderflow la contaria dos veces."""
    async def caso():
        (a, b), (x, y) = real("binance", 300), real("binance", 300 + otro)
        async with mercado(Mundo(nuestro={("binance", 300): (a - 5e5, b, 60), ("binance", 300 + otro): (x + 5e5, y, 60)})) as c:
            assert (await lee(c))["cvd_fut_2v_usd"] == pytest.approx(verdad(), abs=0.005)
    asyncio.run(caso())


def test_los_segundos_de_un_minuto_son_los_de_la_bolsa_que_menos_oyo():
    async def caso():
        async with mercado(Mundo(nuestro={("binance", 200): (10.0, 20.0, 5)}, suyo={("binance", 200): (30.0, 70.0, 50)})) as c:
            f = await daily_agg.flujo_de_sesion(c, BTC, S, S_INI)
            assert (f["minutos"], f["segundos"], f["sin"]) == (1440, 86_390, [S_INI + 200 * MIN])
    asyncio.run(caso())


def test_el_minuto_en_que_una_bolsa_callo_cuenta_cero():
    async def caso():
        async with mercado(Mundo(nuestro={("bybit", 300): None}, suyo={("bybit", 300): (0.0, 0.0, 60)})) as c:
            a, b = real("bybit", 300)
            f = await lee(c)
            assert f["cvd_fut_2v_usd"] == pytest.approx(verdad() - (a - b), abs=0.005) and f["cvd_fut_2v_minutes"] == 1440
    asyncio.run(caso())


def test_el_cero_de_un_minuto_en_que_no_se_oyo_a_nadie_por_esa_bolsa_no_cuenta():
    """CAP-8: el 60 y cero de una conexion muda (Bybit, 2026-12-03 21:23Z) no es un cero de BTC. A ese minuto le falta una bolsa."""
    async def caso():
        async with mercado(Mundo(nuestro={("bybit", 300): None}, suyo={("bybit", 300): (0.0, 0.0, 60)})) as c:
            await c.execute("DELETE FROM orderflow_cobertura WHERE symbol = 'ETH' AND venue = 'bybit_linear' AND ts = $1", S_INI + 300 * MIN)
            f = await daily_agg.flujo_de_sesion(c, BTC, S, S_INI)
            assert (f["minutos"], f["segundos"], f["sin"]) == (1439, 86_340, [S_INI + 300 * MIN])
            assert (await lee(c))["cvd_fut_2v_minutes"] == 1439
    asyncio.run(caso())


def test_el_contado_igual_y_su_institucional_sale_solo_de_nuestras_filas():
    async def caso():
        async with mercado(Mundo(nuestro=corta_en_binance() | {("bybit", 900): None}), de=CONTADO) as c:
            f = await lee(c)
            assert f["cvd_spot_usd"] == pytest.approx(verdad(), abs=0.005) and f["spot_2v_minutes"] == 1440
            assert f["inst_delta_usd"] == 2.0 * 1439                                         # 3 - 1 en cada combinada nuestra
            await c.execute("DELETE FROM spot_trades_agg WHERE ts < $1", session_bounds(S)[0] + 40 * MIN)
            otra = await lee(c)                                                              # la retencion se lleva 40 de los nuestros
            assert (otra["cvd_spot_usd"], otra["inst_delta_usd"]) == (pytest.approx(verdad(), abs=0.005), 2.0 * 1439)
            await c.execute("UPDATE spot_trades_agg SET covered_seconds = 50")
            await c.execute("DELETE FROM daily_session_agg")
            assert (await lee(c))["inst_delta_usd"] is None                                  # sus segundos son solo los nuestros
    asyncio.run(caso())


HUECO = """INSERT INTO data_gap(feed,feed_class,exchange,market,symbol,granularity,start_ts,end_ts,evidence_type,detection_reason,
             detection_source,status,resolved_at,recovered_at) VALUES('orderflow','event_stream','binance_usdm','perp','BTC','trade',$1,$2,$3,'x','x',$4,
             CASE WHEN $4 <> 'unresolved' THEN now() END, CASE WHEN $4 = 'recovered' THEN now() END)"""


@pytest.mark.parametrize(("hueco", "podado", "prueba"), [
    (None, True, True), (None, False, False), (("disconnect", "unrecoverable"), True, False), (("disconnect", "recovered"), True, True),
    (("queue_full", "unrecoverable"), True, True), ("sin_total", True, False), ("en_el_siguiente", True, False), ("siguiente_cortado", True, False),
    ("siguiente_sin_nada", True, False), ("siguiente_en_cero", True, False)])
def test_un_minuto_sin_fila_de_cobertura_solo_vale_si_la_poda_se_la_llevo_y_no_queda_un_hueco(hueco, podado, prueba):
    """El siguiente prueba con su fila -60 s y alguna operacion- o, podado, con su total: sin nada no se sabe si callaba o no se oia (CAP-8)."""
    async def caso():
        t = session_bounds(S)[0] + 200 * MIN
        suyo = {"sin_total": {("binance", 200): None}, "siguiente_cortado": CORTADO, "siguiente_sin_nada": {("binance", 201): None},
                "siguiente_en_cero": {("binance", 201): (0.0, 0.0, 60)}}
        mundo = Mundo(nuestro={("binance", 200): None}, sin_fila={("binance", 200)} | ({("binance", 201)} if hueco == "en_el_siguiente" else set()),
                      suyo=suyo.get(hueco, {}) if isinstance(hueco, str) else {})
        async with mercado(mundo) as c:
            if isinstance(hueco, tuple):
                await c.execute(HUECO, t, t + MIN, *hueco)
            if hueco == "en_el_siguiente":
                await c.execute(HUECO, t + MIN, t + 2 * MIN, "disconnect", "unrecoverable")
            f = await daily_agg.flujo_de_sesion(c, BTC, S, t + (2 * MIN if podado else timedelta(0)))
            oido = prueba or isinstance(hueco, str) and "siguiente" in hueco                     # lo oyo, y no se sabe si entero
            assert f["sin"] == ([] if prueba else [t]) and f["minutos"] == 1439 + oido and f["segundos"] == 60 * 1439 + 60 * prueba + 59 * (oido - prueba)
            assert (await lee(c))["cvd_fut_2v_minutes"] == 1439                              # la pasada de cada hora no lo da por supuesto
    asyncio.run(caso())


# ----------------------------------------------------------------------------------------- lo guardado: --flujo
class Banco:
    def __init__(self, c, tmp: Path) -> None:
        self.c, self.copias, self.dicho = c, tmp / "copias", []
        self.copias.mkdir(exist_ok=True)

    async def corre(self, *, escribe: bool, conn=None, ahora=AHORA, desde=S, hasta=S + UN_DIA) -> int:
        self.dicho = []
        return await T.repone_flujo(conn or self.c, desde, hasta, escribe_=escribe, revisa=13, celdas_d=30, minutos_h=168, copias=self.copias,
                                    log=self.dicho.append, ahora=ahora)

    async def todo(self) -> list[str]:
        return [r[0] for t in ("daily_session_agg", "futures_trades_agg", "orderflow_minuto") for r in await self.c.fetch(
            f"SELECT row_to_json(x)::text FROM {t} x ORDER BY 1")]

    @property
    def lotes(self) -> list[Path]:
        return sorted(self.copias.glob("*.json.gz"))


CORTADA = {"cvd_fut_2v_usd": -1.5e7 / 7, "cvd_fut_2v_minutes": 1440}
# A esta no la vuelve a mirar la pasada de cada hora: tiene todo lo que mira para dejarla (app/daily_agg.py _por_rehacer).
COMPLETA = CORTADA | {k: 1.0 for k in ("cvd_spot_usd", "cvd_fut_usd", "price_open", "oi_open", "fr_avg", "long_liq_usd", "short_liq_usd")} | {
    "liquidation_coverage_version": 1, "liquidation_source_start_at": session_bounds(S)[0], "liquidation_source_cutoff_at": session_bounds(S)[1],
    "liquidation_observed_at": session_bounds(S)[1]}
DE_ANTES = f"""INSERT INTO futures_trades_agg(ts,symbol,exchange,venue_count,interval,buy_vol_usd,sell_vol_usd,covered_seconds,trade_count,
                large_buy_usd,large_sell_usd) VALUES($1,'{BTC}','combined',2,'1min',1,1,60,1,0,0)"""      # la retencion aun no llego a la sesion
SIN_TABLA = {(x, i): None for x in FUTUROS.venues for i in range(1440)}                     # futures_trades_agg ya se podo


def test_ensayo_escritura_segunda_vuelta_y_deshacer(tmp_path):
    async def caso():
        async with mercado(Mundo(nuestro=SIN_TABLA), fila=CORTADA) as c:
            b = Banco(c, tmp_path)
            antes, fila = await b.todo(), dict(await c.fetchrow("SELECT * FROM daily_session_agg"))
            assert await b.corre(escribe=False) == 0 and await b.todo() == antes and not b.lotes
            ensayo = b.dicho[0]
            assert ensayo.startswith(f"{S} BTC cvd_fut_2v_usd=-2142857.143/") and "cambiarian=1" in b.dicho[1]
            assert await b.corre(escribe=True) == 0 and b.dicho[0] == ensayo and "cambiadas=1" in b.dicho[1]
            hecha = dict(await c.fetchrow("SELECT * FROM daily_session_agg"))
            assert hecha["cvd_fut_2v_usd"] == pytest.approx(verdad(), abs=0.005)
            assert hecha["cvd_diff_2v_usd"] == hecha["cvd_spot_usd"] - hecha["cvd_fut_2v_usd"]
            assert {k for k in fila if fila[k] != hecha[k]} == {"cvd_fut_2v_usd", "cvd_diff_2v_usd", "updated_at"}
            assert await b.corre(escribe=True) == 0 and "iguales=1" in b.dicho[-2] and b.dicho[-1] == "total cambiadas=0" and len(b.lotes) == 1
            assert await T.deshace(c, b.lotes[0], escribe=False) == 1 and await b.todo() != antes
            assert await T.deshace(c, b.lotes[0], escribe=True) == 1 and await b.todo() == antes
            assert await T.deshace(c, b.lotes[0], escribe=True) == 0
    asyncio.run(caso())


@pytest.mark.parametrize(("lleva", "cambia"), [(0.00999, True), (0.01001, False), (None, False)])
def test_una_cifra_guardada_solo_se_cambia_si_lo_no_probado_no_llega_al_uno_por_ciento(tmp_path, lleva, cambia):
    async def caso():
        nadie = {("bybit", 700): None}                            # y el 699, que lo tiene detras
        async with mercado(Mundo(nuestro=SIN_TABLA, suyo=nadie), fila=CORTADA, velas=False) as c:
            ini, _ = session_bounds(S)
            if lleva is not None:
                await pon_velas(c, peso=lleva)
            b, antes = Banco(c, tmp_path), None
            antes = await b.todo()
            assert await b.corre(escribe=True) == (0 if cambia else 2)
            assert (await b.todo() != antes) is cambia and len(b.lotes) == cambia
            donde = f"({ini + 699 * MIN:%m-%dT%H:%M}-{ini + 700 * MIN:%H:%M})"
            assert donde in b.dicho[0] and ("sin probar" in b.dicho[0]) is not cambia
            if not cambia:                                        # sin cifra que perder, la regla es la de siempre
                await c.execute("UPDATE daily_session_agg SET cvd_fut_2v_usd = NULL")
                assert await b.corre(escribe=True) == 0 and (await c.fetchval("SELECT cvd_fut_2v_minutes FROM daily_session_agg")) == 1439
    asyncio.run(caso())


VERDAD = verdad()


@pytest.mark.parametrize(("guardada", "suyo", "velas", "queda"), [
    (VERDAD + 1e6, {("binance", 300): (0.0, 1e6, 60)}, True, True),       # orderflow se separa mas de la vela que lo guardado: la empeoraria
    (VERDAD + 3e6, {("binance", 300): (0.0, 1e6, 60)}, True, False),      # ahora acierta mas la nueva
    (VERDAD - 1e6, {}, True, True),                                       # a menos de lo que la vela sabe distinguir
    (VERDAD - 3e6, {}, True, False), (VERDAD - 3e6, {}, False, True)], ids=["empeora", "mejora", "no_se_distingue", "clara", "falta_una_vela"])
def test_una_cifra_guardada_solo_se_cambia_por_una_que_acierte_mas(tmp_path, guardada, suyo, velas, queda):
    async def caso():
        async with mercado(Mundo(nuestro=SIN_TABLA, suyo=suyo), fila=CORTADA | {"cvd_fut_2v_usd": guardada}) as c:
            if not velas:
                await c.execute("DELETE FROM ohlcv WHERE ts = $1", S_INI + 5 * MIN)
            b = Banco(c, tmp_path)
            antes = await b.todo()
            assert await b.corre(escribe=False) == 0 and await b.todo() == antes
            ensayo = b.dicho[0]
            assert await b.corre(escribe=True) == 0 and (await b.todo() == antes) is queda and len(b.lotes) == (not queda) and b.dicho[0] == ensayo
            assert ensayo.startswith(f"{S} BTC se queda: cvd_fut_2v_usd=") is queda and f"se_quedan={int(queda)} " in b.dicho[-2]
            assert ("faltan velas de Binance" in ensayo) is (not velas) and ("las velas de Binance y Bybit suman" in ensayo) is (queda and velas)
    asyncio.run(caso())


def test_lo_que_a_bybit_le_puede_faltar_cuenta_como_duda(tmp_path):
    """Nadie prueba dos minutos de Bybit, que no llegan al 1 %: la referencia sale del mismo orderflow, y podria fallar igual que el."""
    async def caso():
        for suyo, queda in (({("bybit", 700): (*real("bybit", 700), 59)}, True), ({}, False)):
            async with mercado(Mundo(nuestro=SIN_TABLA, suyo=suyo), fila=CORTADA | {"cvd_fut_2v_usd": VERDAD - 3e6}) as c:
                assert await Banco(c, tmp_path).corre(escribe=False) == 0
                b = Banco(c, tmp_path)
                await b.corre(escribe=False)
                assert ("se queda: " in b.dicho[0]) is queda
    asyncio.run(caso())


@pytest.mark.parametrize("podada", [True, False])
def test_con_sus_filas_podadas_la_pasada_de_cada_hora_no_cambia_una_cifra_guardada(tmp_path, podada):
    """La sesion sigue incompleta (sin liquidaciones) y se rehace, pero futures_trades_agg ya no la tiene: su cifra se hizo con las dos
    capturas. La cambia, si mejora, la orden; y donde no habia cifra entra la de orderflow."""
    async def caso():
        async with mercado(Mundo(nuestro=SIN_TABLA), fila=CORTADA | {"long_liq_usd": None}) as c:
            if not podada:
                await c.execute(DE_ANTES, S_INI - MIN)
            assert ((await lee(c))["cvd_fut_2v_usd"] == CORTADA["cvd_fut_2v_usd"]) is podada
            await c.execute("UPDATE daily_session_agg SET cvd_fut_2v_usd = $1", CORTADA["cvd_fut_2v_usd"])
            b = Banco(c, tmp_path)
            assert await b.corre(escribe=True, ahora=session_bounds(S)[1] + 8 * UN_DIA) == 0 and len(b.lotes) == podada
            assert ("la rehace la pasada de cada hora" in b.dicho[0]) is not podada
            await c.execute("UPDATE daily_session_agg SET cvd_fut_2v_usd = NULL")
            assert (await lee(c))["cvd_fut_2v_usd"] == pytest.approx(VERDAD, abs=0.005)
    asyncio.run(caso())


def test_lo_que_no_llega_a_la_cobertura_se_queda_y_se_dice(tmp_path):
    async def caso():
        async with mercado(Mundo(nuestro=SIN_TABLA, suyo={("bybit", i): None for i in range(100)}), fila=CORTADA) as c:
            b = Banco(c, tmp_path)
            antes = await b.todo()
            assert await b.corre(escribe=True) == 2 and await b.todo() == antes and not b.lotes
            assert "se queda; daria -: " in b.dicho[0] and "100 que ninguna captura prueba enteros" in b.dicho[0] and "sin_probar=1" in b.dicho[1]
    asyncio.run(caso())


@pytest.mark.parametrize("uno", ["entero", "corto", "ausente"])
def test_la_que_aun_rehace_la_pasada_no_se_escribe_aqui(tmp_path, uno):
    """Tampoco se dice «sin probar» de la que la pasada va a cambiar: ella no mira cuanto volumen llevan los minutos que faltan (aqui, el 5 %).
    Con un minuto menos que los guardados la pasada no la cambia, y entonces no se dice que lo hara."""
    suyo = {"entero": {}, "corto": {("bybit", 700): (*real("bybit", 700), 59)}, "ausente": {("bybit", 700): None}}[uno]

    async def caso():
        async with mercado(Mundo(nuestro=SIN_TABLA, suyo=suyo), fila=CORTADA | {"long_liq_usd": None}, velas=not suyo) as c:
            if suyo:
                await pon_velas(c, peso=0.05)
            b = Banco(c, tmp_path)
            _, fin = session_bounds(S)
            await c.execute(DE_ANTES, S_INI - MIN)
            antes = await b.todo()
            for dias, suya in ((0, True), (12, True), (13, False)):          # incompleta y dentro de las 13 que mira
                suya &= uno != "ausente"
                rc = await b.corre(escribe=suya, ahora=fin + dias * UN_DIA + MIN)
                assert b.dicho[0].startswith(f"{S} BTC la rehace la pasada de cada hora: cvd_fut_2v_usd=") is suya and await b.todo() == antes
                assert rc == (2 if suyo and not suya else 0) and ("sin probar: " in b.dicho[0]) is (rc == 2)
            await daily_agg.compute_session(c, BTC, "BTC", S)                # y la deja con la misma cuenta
            hecha = await c.fetchval("SELECT cvd_fut_2v_usd FROM daily_session_agg")
            assert await b.corre(escribe=False) == (2 if uno == "ausente" else 0) and ("iguales=1" in b.dicho[0]) is (uno != "ausente")
            assert (hecha == CORTADA["cvd_fut_2v_usd"]) is (uno == "ausente")
    asyncio.run(caso())


def test_los_minutos_de_la_ultima_semana_van_en_el_mismo_lote(tmp_path):
    async def caso():
        async with mercado(Mundo(nuestro=corta_en_binance(0.5, 30) | {("bybit", 900): None, ("binance", 1439): (1.0, 1.0, 1)}, celdas=True),
                           fila=COMPLETA) as c:
            b = Banco(c, tmp_path)
            ini, fin = session_bounds(S)
            antes = await b.todo()
            ahora = fin + 3 * UN_DIA
            assert await b.corre(escribe=False, ahora=ahora) == 0 and await b.todo() == antes and "minutos=9 ensayo" in b.dicho[-2]
            cifra = b.dicho[0]
            assert await b.corre(escribe=True, ahora=ahora) == 0 and b.dicho[0] == cifra and "minutos=9 filas=18 " in b.dicho[-2]    # con sus combinadas
            assert await c.fetchval("SELECT count(*) FROM futures_trades_agg WHERE covered_seconds < 60") == 0
            assert (await c.fetchrow(VIEJA_SQL, ini, fin))["cvd"] == pytest.approx(verdad(), abs=0.005)
            assert await c.fetchval("SELECT cvd_fut_2v_usd FROM daily_session_agg") == pytest.approx(verdad(), abs=0.005)
            hecho = await b.todo()
            assert await b.corre(escribe=True, ahora=ahora) == 0 and await b.todo() == hecho and len(b.lotes) == 1
            await c.execute("UPDATE futures_trades_agg SET trade_count = trade_count + 1 WHERE ts = $1 AND exchange = 'binance'", ini + 200 * MIN)
            with pytest.raises(T.R.NoDeshace, match="1 minutos de futuros ya no son"):
                await T.deshace(c, b.lotes[0], escribe=True, retencion_h=10**6)
            await c.execute("UPDATE futures_trades_agg SET trade_count = trade_count - 1 WHERE ts = $1 AND exchange = 'binance'", ini + 200 * MIN)
            assert await T.deshace(c, b.lotes[0], escribe=True, retencion_h=10**6) == 1 and await b.todo() == antes
            assert await T.deshace(c, b.lotes[0], escribe=True, retencion_h=10**6) == 0
    asyncio.run(caso())


@pytest.mark.parametrize(("a_los", "entra"), [(60, True), (59, False)])
def test_la_ultima_hora_es_del_colector_y_lo_que_se_esta_podando_no_se_toca(tmp_path, a_los, entra):
    async def caso():
        async with mercado(Mundo(nuestro=corta_en_binance(0.5, 30), celdas=True), fila=CORTADA) as c:
            t = session_bounds(S)[0] + 206 * MIN
            b = Banco(c, tmp_path)
            await b.corre(escribe=False, ahora=t + a_los * MIN)
            assert f"minutos={7 if entra else 6} " in b.dicho[-2]
            await b.corre(escribe=False, ahora=session_bounds(S)[0] + 200 * MIN + timedelta(hours=167) + (0 if entra else 1) * MIN)
            assert f"minutos={7 if entra else 6} " in b.dicho[-2]
    asyncio.run(caso())


def test_dos_ordenes_a_la_vez_y_la_fila_ocupada(tmp_path, monkeypatch):
    async def caso():
        mundo = Mundo(nuestro=SIN_TABLA)
        async with mercado(mundo, fila=CORTADA) as c:
            otra = await asyncpg.connect(mundo.dsn)
            await otra.execute("SET TIME ZONE 'UTC'")
            try:
                b = Banco(c, tmp_path)
                rc = await asyncio.gather(b.corre(escribe=True), b.corre(escribe=True, conn=otra))
                assert rc == [0, 0] and len(b.lotes) == 1
                assert await T.deshace(c, b.lotes[0], escribe=True) == 1
                antes, espera = await b.todo(), asyncio.sleep
                monkeypatch.setattr(asyncio, "sleep", lambda _s: espera(0))
                async with otra.transaction():
                    await otra.execute("SELECT 1 FROM daily_session_agg FOR UPDATE")
                    assert await b.corre(escribe=True) == 2 and "la tabla esta ocupada" in "\n".join(b.dicho)
                assert await b.todo() == antes and len(b.lotes) == 1
            finally:
                await otra.close()
    asyncio.run(caso())


@pytest.mark.parametrize("donde", ["pon_sesion", "_guarda"])
def test_un_corte_a_mitad_no_deja_nada_y_la_misma_orden_acaba(tmp_path, monkeypatch, donde):
    class Corte(BaseException):
        pass

    async def caso():
        async with mercado(Mundo(nuestro=corta_en_binance(0.5, 30), celdas=True), fila=COMPLETA) as c:
            b, ahora = Banco(c, tmp_path), session_bounds(S)[1] + 3 * UN_DIA
            antes = await b.todo()
            quien = daily_agg if donde == "pon_sesion" else T.S

            def corta(*_a, **_k):
                raise Corte

            with monkeypatch.context() as mp:
                mp.setattr(quien, donde, corta)
                with pytest.raises(Corte):
                    await b.corre(escribe=True, ahora=ahora)
            assert await b.todo() == antes and not b.lotes
            assert await b.corre(escribe=True, ahora=ahora) == 0 and len(b.lotes) == 1
            assert {json.loads(f).get("covered_seconds", 60) for f in await b.todo()} == {60}
    asyncio.run(caso())


# ----------------------------------------------------------------------------------------- K81: lo guardado contra la otra captura
@pytest.mark.parametrize(("hace", "peso", "lleva", "sin_marca", "rojo", "juzga"), [
    (2, 0.0101, None, (), True, True), (2, 0.0099, None, (), False, True),        # el 1 % de lo que negociaron las dos
    (1, 0.05, None, (), False, None), (8, 0.05, None, (), True, True), (9, 0.05, None, (), False, None),    # siete: las dos ultimas las rehace el ciclo
    (2, 0.05, 0.00999, (), True, True), (2, 0.05, 0.01001, (), False, False),     # lo que orderflow no prueba, por su volumen y no por sus segundos
    (2, 0.05, 0.0, (), False, False), (2, 0.05, None, (5,), False, False),        # sin velas que lo pesen, o con una hora sin sumar
    (2, None, None, (), False, False)])                                           # orderflow entero y ninguna cifra guardada
def test_k81_la_sesion_guardada_contra_los_minutos_de_orderflow(tmp_path, hace, peso, lleva, sin_marca, rojo, juzga):
    async def caso():
        sesion = daily_agg.latest_closed_session_date() - hace * UN_DIA
        n = int((session_bounds(sesion)[1] - session_bounds(sesion)[0]) / MIN)
        suyo = {} if lleva is None else {("binance", 700): (*real("binance", 700), 59)}            # el 699 dice 60, y tampoco vale
        total, vol = verdad(n), sum(sum(real(x, i)) for x in FUTUROS.venues for i in range(n))
        async with esquema(*TABLAS) as (c, dsn):
            await Mundo(suyo=suyo, sin_marca=set(sin_marca)).pon(c, sesion)
            suya = await pon_velas(c, sesion, peso=lleva) if lleva else {}
            await m.nueva(c, BTC, sesion, 2, cvd_fut_2v_usd=None if peso is None else total + peso * vol, cvd_fut_2v_minutes=n, **suya)
            arnes(tmp_path)
            return sesion, *await asyncio.to_thread(corre, tmp_path, "K81-el-bloque-oscuro-de-la-sesion.sh", dsn=dsn)
    sesion, rc, dice = asyncio.run(caso())
    assert (f"{sesion}/BTC:cvd_fut_2v_usd" in dice) is rojo and rc == (1 if rojo else 2), dice
    assert (f"SIN JUZGAR contra el order flow (no lo prueba entero, o no hay cifra guardada): {sesion}/BTC" in dice) is (juzga is False), dice
    assert ("/BTC:sin_cifra" in dice) is (peso is None)


def test_las_opciones():
    for args in (["--desde", "2026-11-11", "--flujo"], ["--desde", "2026-11-11", "--hasta", "2026-12-24", "--flujo", "--baja", "x"],
                 ["--deshace", "repone-sesiones-20261224T061500123456Z-2026-04-01", "--flujo"]):
        with pytest.raises(SystemExit):
            T.main(args)
