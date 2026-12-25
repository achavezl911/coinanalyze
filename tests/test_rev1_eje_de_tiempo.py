"""REV-1 · una fila atras no es un dia atras, y con una sola muestra no hay cambio.

Las once primeras parejas (el fallo y su control) son las de la revision externa del 2026-12-25, con los mismos datos: caen en la base por
su asercion. Detras van los bordes: un hueco al principio, en medio y al final, las dos bolsas paradas a destiempo, el cambio de mes sin su
medianoche, las sesiones de 23 y 25 horas y los hermanos de cada fallo. Todo contra PostgreSQL, con las tablas de sql/schema.sql.
"""

from __future__ import annotations

import math
from datetime import UTC, date, datetime

import pytest
from slc_base import CIERRE as T
from slc_base import DIA, HORA, MIN, SEG, S, mercado, vela

from app import interpretation, rango
from app import scalp_logic as sl
from app.datos import long_short_ratio, open_interest
from app.datos.spot_trades_agg import COMBINADA_SQL, MINUTO_SQL
from app.metrics import session_bounds

pytestmark = pytest.mark.asyncio
WS = sl.WS_SYMBOL_MAP[S]
INTRA = ("ohlcv", "spot_trades_agg", "daily_session_agg")


# --------------------------------------------------------------------------------------------------------- lo que se siembra
async def precio(c, t, px, intervalo="1min"):
    """Una vela que abre 10 por debajo de donde cierra: la apertura y el cierre no se confunden."""
    await c.execute(
        "INSERT INTO ohlcv(ts,symbol,interval,open,high,low,close,volume,buy_volume,tx,btx)"
        " VALUES ($1,$2,$4,$3::float8-10,$3+1,$3-11,$3,10,5,200,100)", t, S, px, intervalo)


async def contado(c, t, delta, oidos=60, bolsas=("binance", "bybit")):
    """Un minuto de contado: cada bolsa con la mitad del flujo, y el total que hace la sentencia del colector. `oidos`, los de Bybit."""
    compra, venta = 1000 + max(delta, 0) / 2, 1000 + max(-delta, 0) / 2
    for bolsa in bolsas:
        await c.execute(MINUTO_SQL, t, WS, bolsa, 1, "1min", compra, venta, 0, 0, 0, 0, compra, venta, 100,
                        oidos if bolsa == "bybit" else 60)
    await c.execute(COMBINADA_SQL, WS, t, [])


async def minutos(c, n=10, hace=6, primero=0, sin_contado=(), sin_vela=(), cortos=()):
    """n minutos seguidos que acaban `hace` minutos antes de ahora: el precio sube 10 en cada uno y se venden 100 netos."""
    ultimo = await c.fetchval("SELECT date_trunc('minute',now())") - hace * MIN
    for i in range(n):
        t = ultimo - (n - 1 - i) * MIN
        if i not in sin_vela:
            await precio(c, t, 80000 + 10 * i)
        if i not in sin_contado:
            await contado(c, t, primero if i == 0 else -100, dict(cortos).get(i, 60))
    return ultimo


async def intradia(c):
    return (await sl.divergence_scan(c, S))["intraday"]


async def diarias(c, dias, **otras):
    """Sesiones enteras: el cierre sube 800 cada una y el contado vende 5.000."""
    await c.executemany(
        """INSERT INTO daily_session_agg
        (symbol, session_date, price_open, price_close, price_low, price_high, cvd_fut_usd, cvd_spot_usd, inst_delta_usd, fr_avg,
         session_coverage_version, session_expected_minutes, futures_ohlcv_minutes, spot_2v_minutes, session_expected_5m_samples,
         funding_5m_samples, cvd_fut_2v_minutes, oi_5m_samples, volume_usd, tx_count)
        VALUES ($1,$2,$3-800::float8,$3,$3-900,$3+100,10000,-5000,-1000,0.01,2,1440,1440,1440,288,288,0,0,20000000,40000)""",
        [(S, T.date() - (20 - i) * DIA, 80000.0 + 800 * i) for i in dias])


def igual(valor):
    """El valor exacto: ni un 0 por un null ni un null por un 0."""
    return pytest.approx(valor, abs=1e-9) if isinstance(valor, float) else valor


# ------------------------------------------------------------------------------------ 1, 12, 3 y 4 · las ventanas de minutos
@pytest.mark.parametrize("primero", [2000, 0], ids=["el_ancla_compro_2000", "control_ancla_plana"])
async def test_el_flujo_es_el_de_los_minutos_de_despues_del_ancla(primero):
    async with mercado(*INTRA) as c:
        fin = await minutos(c, primero=primero)
        w = (await intradia(c))["windows"]["9m"]
        suma = await c.fetchval("SELECT sum(buy_vol_usd-sell_vol_usd) FROM spot_trades_agg WHERE exchange='combined' AND ts > $1 AND ts <= $2",
                                fin - 9 * MIN, fin)
        assert (w["window_seconds"], w["cvd_spot_change_usd"], suma) == (540, -900, -900)
        assert (w["seconds_heard"], w["seconds_expected"], w["bars"]) == (540, 540, 10)


@pytest.mark.parametrize("marco", ["16h", "9m"], ids=["diez_minutos_no_son_16_h", "control_9m"])
async def test_sin_la_vela_de_hace_la_ventana_no_hay_ventana(marco):
    async with mercado(*INTRA) as c:
        await minutos(c)
        w = (await intradia(c))["windows"][marco]
        if marco == "9m":
            assert w["available"] and "reason" not in w
        else:
            assert (w["available"], w["reason"], w["price_change_pct"], w["divergence"]) == (False, "missing_anchor_bar", None, None)


@pytest.mark.parametrize("a_destiempo", [True, False], ids=["vuelven_a_destiempo", "control_acaban_juntas"])
async def test_el_retraso_va_del_ultimo_minuto_que_tienen_las_dos(a_destiempo):
    async with mercado(*INTRA) as c, c.transaction():
        fin = await minutos(c, hace=60)
        if a_destiempo:
            await precio(c, fin + 55 * MIN, 80200)
            await contado(c, fin + 54 * MIN, 200)
        lectura = await intradia(c)
        edad = round((await c.fetchval("SELECT now()") - fin).total_seconds(), 1)
        w = lectura["windows"]["1h"]
        assert (lectura["anchored_at"], lectura["lag_seconds"]) == (fin.isoformat(), edad)
        assert (w["lag_seconds"], w["freshness"]) == (edad, "stale")


@pytest.mark.parametrize("oidos", [20, 60], ids=["bybit_20_s", "control_entero"])
async def test_un_minuto_a_medias_no_da_el_flujo_de_nueve(oidos):
    async with mercado(*INTRA) as c:
        await minutos(c, cortos={4: oidos}.items())
        lectura = await intradia(c)
        w = lectura["windows"]["9m"]
        assert w["seconds_heard"] == 480 + oidos
        if oidos == 60:
            assert (w["available"], w["cvd_spot_change_usd"]) == (True, -900)
        else:
            assert (w["available"], w["cvd_spot_change_usd"], w["reason"]) == (False, None, "agg_minutes_short")
            assert (lectura["summary"], lectura["windows_confirming"]) == (None, 0)  # ninguna leida: ni la hay ni deja de haberla


@pytest.mark.parametrize(("oidos", "vale"), [(49, True), (48, False)], ids=["98_%_justo", "un_segundo_menos"])
async def test_borde_la_regla_del_98_es_la_de_todos(oidos, vale):
    """540 s piden 529,2: con 11 s de menos no llega y con 10 si. Es cobertura_suficiente, la de V-12."""
    async with mercado(*INTRA) as c:
        await minutos(c, cortos={3: oidos + 1}.items())
        w = (await intradia(c))["windows"]["9m"]
        assert (w["available"], w["seconds_heard"]) == (vale, 481 + oidos)


@pytest.mark.parametrize("hueco", [1, 5, 9], ids=["al_principio", "en_medio", "al_final"])
async def test_un_minuto_de_contado_que_falta_no_se_salta(hueco):
    """Al final, la ultima comun es la de antes y su ventana empieza un minuto antes: sin esa vela tampoco hay ventana."""
    async with mercado(*INTRA) as c:
        fin = await minutos(c, sin_contado=(hueco,))
        lectura = await intradia(c)
        w = lectura["windows"]["9m"]
        assert (w["available"], w["cvd_spot_change_usd"]) == (False, None)
        assert w["reason"] == ("missing_anchor_bar" if hueco == 9 else "agg_minutes_short")
        assert lectura["anchored_at"] == (fin - (hueco == 9) * MIN).isoformat()


async def test_el_minuto_del_ancla_sin_contado_no_quita_la_ventana():
    async with mercado(*INTRA) as c:
        await minutos(c, sin_contado=(0,))
        w = (await intradia(c))["windows"]["9m"]
        assert (w["available"], w["cvd_spot_change_usd"], w["seconds_heard"]) == (True, -900, 540)


async def test_en_una_hora_cabe_un_minuto_de_menos_y_lo_dice_y_dos_no():
    async with mercado(*INTRA) as c:
        fin = await minutos(c, n=61, hace=1, sin_contado=(30,))
        w = (await intradia(c))["windows"]["1h"]
        assert (w["available"], w["cvd_spot_change_usd"], w["seconds_heard"], w["seconds_expected"]) == (True, -5900, 3540, 3600)
        assert w["divergence"] == "bajista"
        await c.execute("DELETE FROM spot_trades_agg WHERE ts=$1", fin - 10 * MIN)
        w = (await intradia(c))["windows"]["1h"]
        assert (w["available"], w["seconds_heard"], w["reason"]) == (False, 3480, "agg_minutes_short")


async def test_las_dos_bolsas_paradas_a_destiempo():
    """Binance calla en los tres ultimos minutos y Bybit no: esos no son un minuto de las dos, y el ancla es el ultimo que si."""
    async with mercado(*INTRA) as c:
        fin = await minutos(c, n=13, sin_contado=(10, 11, 12))
        for i in range(3):
            await contado(c, fin - i * MIN, 9000, bolsas=("bybit",))
        lectura = await intradia(c)
        assert lectura["anchored_at"] == (fin - 3 * MIN).isoformat()
        assert lectura["windows"]["9m"]["cvd_spot_change_usd"] == -900


async def test_con_el_ultimo_minuto_viejo_la_ventana_larga_tiene_su_ancla():
    """Tres horas sin contado: la de 16 h empieza hace 19, fuera de las 17 que se leian, y no es que falte su vela."""
    async with mercado(*INTRA) as c:
        fin = await c.fetchval("SELECT date_trunc('minute',now())") - 180 * MIN
        await c.execute(
            "INSERT INTO ohlcv(ts,symbol,interval,open,high,low,close,volume,buy_volume,tx,btx) SELECT $1::timestamptz-i*interval '1 minute',"
            "$2,'1min',80000-i,80001-i,79999-i,80000-i,10,5,1,1 FROM generate_series(0,960) i", fin, S)
        await c.execute(
            "INSERT INTO spot_trades_agg(ts,symbol,exchange,venue_count,interval,buy_vol_usd,sell_vol_usd,trade_count,covered_seconds,"
            "inst_buy_usd,inst_sell_usd,mid_buy_usd,mid_sell_usd,retail_buy_usd,retail_sell_usd)"
            " SELECT $1::timestamptz-i*interval '1 minute',$2,'combined',2,'1min',100,200,1,60,0,0,0,0,0,0 FROM generate_series(0,960) i", fin, WS)
        w = (await intradia(c))["windows"]["16h"]
        assert (w["available"], w["bars"], w["cvd_spot_change_usd"], w["freshness"]) == (True, 961, -96000, "degraded")


async def test_sin_medir_cuantos_segundos_se_oyo_no_hay_cifra():
    async with mercado(*INTRA) as c:
        await minutos(c)
        await c.execute("UPDATE spot_trades_agg SET covered_seconds=NULL WHERE exchange='combined'")
        w = (await intradia(c))["windows"]["9m"]
        assert (w["available"], w["seconds_heard"], w["reason"]) == (False, 0, "agg_minutes_short")


async def test_una_vela_que_falta_no_acerca_a_sus_vecinas():
    """El precio va recto y le falta una vela: su pendiente es la misma, y el salto de dos minutos no entra en el ruido de uno."""
    from app import divergencias

    xs = [0, 1, 2, 3, 5, 6, 7, 8, 9]
    recta = [100.0 + x for x in xs]
    assert divergencias.slope_pct(recta, xs) == igual(100 / 109)
    assert divergencias.slope_pct([100.0 + x if x != 4 else None for x in range(10)]) == igual(100 / 109)
    geometrica = [100 * 1.001**x for x in xs]
    assert divergencias.return_stdev_pct(geometrica, xs) == pytest.approx(0, abs=1e-9)
    assert divergencias.return_stdev_pct([1.0, 2.0, 3.0, 4.0], [0, 1, 2, 4]) is None  # solo dos pares seguidos
    async with mercado(*INTRA) as c:
        await minutos(c, sin_vela=(4,))
        w = (await intradia(c))["windows"]["9m"]
        assert (w["available"], w["bars"], w["price_change_pct"], w["cvd_spot_change_usd"]) == (True, 9, 0.113, -900)


async def test_sin_velas_para_medir_el_ruido_no_se_dice_que_no_hay_divergencia():
    async with mercado(*INTRA) as c:
        await minutos(c, sin_vela=(1, 2, 3, 5, 6, 8))
        w = (await intradia(c))["windows"]["9m"]
        assert (w["available"], w["divergence"], w["reason"]) == (False, None, "missing_price_bars")


# de la auditoria: cuatro reglas de las ventanas de minutos que se podian quitar sin que cayera ninguna prueba
def _recta(puntos):
    """La pendiente por minimos cuadrados contra la hora, en % de la mayor cifra: la cuenta de aqui, no la de la casa."""
    n, sx, sy = len(puntos), sum(x for x, _ in puntos), sum(y for _, y in puntos)
    pend = (n * sum(x * y for x, y in puntos) - sx * sy) / (n * sum(x * x for x, _ in puntos) - sx * sx)
    return round(pend / max(abs(y) for _, y in puntos) * 100, 3)


async def test_las_dos_pendientes_de_la_ventana_van_contra_la_hora():
    """Sin la vela 20 y sin el contado del minuto 30: por posicion, las dos pendientes son otras."""
    async with mercado(*INTRA) as c:
        fin = await minutos(c, n=61, hace=1, sin_vela=(20,), sin_contado=(30,))
        await c.execute("UPDATE ohlcv SET close=80000+10*power(extract(epoch FROM $1::timestamptz-ts)/60-45,2),high=200000,low=1", fin)
        await c.execute("UPDATE spot_trades_agg SET sell_vol_usd=buy_vol_usd+300 WHERE ts > $1", fin - 20 * MIN)
        w = (await intradia(c))["windows"]["1h"]
        velas = [(k, 80000 + 10 * (15 - k) ** 2) for k in range(61) if k != 20]
        flujo, suma = [(0, 0)], 0
        for k in range(1, 61):
            if k != 30:
                suma -= 300 if k > 40 else 100
                flujo.append((k, suma))
        assert (w["available"], w["bars"], w["cvd_spot_change_usd"]) == (True, 60, suma)
        assert (w["price_slope"], w["cvd_slope"]) == (_recta(velas), _recta(flujo))
        assert _recta(velas) != _recta(list(enumerate(y for _, y in velas))) and _recta(flujo) != _recta(list(enumerate(y for _, y in flujo)))


async def test_un_minuto_no_vale_mas_de_60_segundos():
    """Con 90 s apuntados en los demas, el que se oyo a medias no se compensa."""
    async with mercado(*INTRA) as c:
        fin = await minutos(c)
        await c.execute("UPDATE spot_trades_agg SET covered_seconds=CASE WHEN ts=$1 THEN 30 ELSE 90 END WHERE exchange='combined'", fin - 4 * MIN)
        w = (await intradia(c))["windows"]["9m"]
        assert (w["available"], w["seconds_heard"], w["reason"]) == (False, 510, "agg_minutes_short")


@pytest.mark.parametrize(("hace", "resumen"), [(6, (None, 0)), (2, ("bajista_en_1_ventanas", 1))], ids=["rancia", "control_a_tiempo"])
async def test_una_ventana_rancia_no_cuenta_en_el_resumen(hace, resumen):
    async with mercado(*INTRA) as c:
        await minutos(c, hace=hace)
        lectura = await intradia(c)
        w = lectura["windows"]["9m"]
        assert (w["available"], w["divergence"], w["freshness"] == "stale") == (True, "bajista", hace == 6)
        assert (lectura["summary"], lectura["windows_confirming"]) == resumen


# ------------------------------------------------------------------------------------------------------- 6 · las sesiones
@pytest.mark.parametrize("falta", [17, 13], ids=["falta_una_de_dentro", "control_falta_la_de_antes"])
async def test_la_ventana_de_sesiones_pide_fechas_seguidas(falta):
    async with mercado("daily_session_agg") as c:
        await diarias(c, [i for i in range(13, 21) if i != falta])
        lectura = await sl.divergence_scan(c, S, include_intraday=False)
        w = lectura["windows"]["6d"]
        if falta == 13:
            assert (w["available"], w["price_change_pct"], w["cvd_spot_change_usd"], lectura["windows_confirming"]) == (True, 5.26, -30000, 1)
        else:
            assert (w["available"], w["reason"], lectura["summary"]) == (False, "missing_daily_evidence", None)
            assert lectura["windows"]["2d"]["available"]  # y las que no llegan al hueco siguen


@pytest.mark.parametrize(("falta", "hay"), [(14, False), (19, False), (20, True)], ids=["el_ancla", "la_penultima", "la_ultima"])
async def test_el_hueco_al_principio_y_al_final_de_la_ventana(falta, hay):
    """Sin la ultima sesion la ventana acaba en la de antes: son otras seis, y seguidas."""
    async with mercado("daily_session_agg") as c:
        await diarias(c, [i for i in range(13, 21) if i != falta])
        assert (await sl.divergence_scan(c, S, include_intraday=False))["windows"]["6d"]["available"] is hay


@pytest.mark.parametrize(("dia", "horas"), [(date(2026, 3, 8), 23), (date(2026, 11, 1), 25)], ids=["23_h", "25_h"])
async def test_la_sesion_de_23_y_la_de_25_horas_son_un_dia(dia, horas):
    """El cambio de hora no parte la serie: las sesiones van por su fecha y no por sus horas."""
    a, b = session_bounds(dia)
    assert (b - a) == horas * HORA
    filas = [{"session_date": dia + k * DIA, "price_close": 100.0 + k} for k in range(-3, 4)]
    assert sl._complete_tail_values(filas, "price_close", 7) == [97.0, 98.0, 99.0, 100.0, 101.0, 102.0, 103.0]
    dias, cierres = [f["session_date"] for f in filas], [f["price_close"] for f in filas]
    assert sl._forward_returns(dias, cierres, 6)[0] == igual((103 / 97 - 1) * 100)


# ------------------------------------------------------------------------------------------- 7 · lo que paso siete sesiones despues
@pytest.mark.parametrize("falta", [7, 0], ids=["falta_una_de_dentro", "control_seguidas"])
async def test_el_resultado_a_7_sesiones_es_el_de_esa_fecha(falta):
    async with mercado("daily_session_agg") as c:
        await diarias(c, [i for i in range(21) if i != falta])
        lectura = await sl.macro_context(c, S, as_of=T)
        h7 = next(m for m in lectura["metrics"] if m["key"] == "fr_avg")["conditional"]["h7"]
        n, media = await c.fetchrow(
            "SELECT count(*),avg(100*(b.price_close/a.price_close-1)) FROM daily_session_agg a JOIN daily_session_agg b"
            " ON b.session_date=a.session_date+7 AND b.symbol=a.symbol")
        assert (h7["n"], h7["mean_pct"]) == (n, round(media, 2))
        assert n == (12 if falta == 7 else 13)


async def test_los_dos_horizontes_van_por_fecha():
    dias = [date(2026, 5, 1) + k * DIA for k in range(20) if k != 9]
    cierres = [100.0 + (d - date(2026, 5, 1)).days for d in dias]
    for h in sl.CONDITIONAL_HORIZONS:
        for d, r in zip(dias, sl._forward_returns(dias, cierres, h), strict=True):
            k = (d - date(2026, 5, 1)).days
            assert r == (None if k + h == 9 or k + h > 19 else igual((100.0 + k + h) / (100.0 + k) * 100 - 100)), (h, d)


# --------------------------------------------------------------------------------------------------- 2 · la memoria de dos años
async def _diarias_de_memoria(c, falta, n=122):
    hoy = await c.fetchval("SELECT date_trunc('day',now())")
    for i in range(n):
        if i not in falta:
            await vela(c, hoy - i * DIA, {0: 90000, 1: 80000, 6: 81600, 7: 78400}.get(i, 80000), 100, "daily")
    return hoy


@pytest.mark.parametrize("falta", [3, 121], ids=["falta_un_dia", "control_seguidos"])
async def test_el_retorno_de_5_dias_es_el_de_5_dias(falta):
    async with mercado("ohlcv") as c:
        hoy = await _diarias_de_memoria(c, (falta,))
        lectura = await sl.market_memory(c, S)
        assert lectura["coverage"]["to"] == str((hoy - DIA).date())
        assert lectura["current"]["return_5d_pct"] == round((80000 / 81600 - 1) * 100, 2) == -1.96
        assert ("Falta la vela diaria del" in lectura["warning"]) is (falta == 3)


def _dias(n=400, falta=(), fin=date(2026, 12, 20)):
    """n velas diarias que acaban en `fin`; cada cierre es distinto."""
    filas = []
    for i in range(n):
        d = fin - (n - 1 - i) * DIA
        px = 100 + 10 * math.sin(i / 9) + (i % 7) * 0.3 + i * 0.01
        if (fin - d).days not in falta:
            filas.append({"date": d, "high": px * 1.01, "low": px * 0.99, "close": px, "volume_usd": 1e6 + (i % 17) * 2e4})
    return filas


async def test_un_dia_ausente_apaga_dos_lecturas_y_no_sesenta():
    """Se va quitando el dia de hace k: solo sin el de hace 5 o el de hace 20 se queda sin lectura, y dice cual falta."""
    apagadas = [k for k in range(1, 60) if not interpretation.market_memory_read(_dias(falta=(k,)))["available"]]
    assert apagadas == [5, 20]
    assert interpretation.market_memory_read(_dias(falta=(5,)))["reason"] == (
        "Falta la vela diaria del 2026-12-15, contra la que se mide el retorno de 5 días.")


async def test_borde_en_60_dias_cabe_que_falte_uno_y_dos_no():
    assert interpretation.market_memory_read(_dias(falta=(33,)))["available"]
    lectura = interpretation.market_memory_read(_dias(falta=(33, 41)))
    assert (lectura["available"], lectura["reason"]) == (
        False, "Historia diaria incompleta: hay 58 velas de los últimos 60 días y se admite que falte una.")
    assert interpretation.market_memory_read(_dias(falta=(33, 60)))["available"]  # el de hace 60 ya no es de los 60


async def test_la_volatilidad_sale_de_pares_de_dias_seguidos():
    """Un escalon del 50 % justo donde falta el dia: no es el retorno de un dia y no entra."""
    fin = date(2026, 12, 20)
    filas = [{"date": fin - k * DIA, "high": 151.0, "low": 99.0, "close": 150.0 if k < 10 else 100.0, "volume_usd": 1e6}
             for k in range(200) if k != 10]
    dias = interpretation._memory_days(filas)
    assert interpretation._memory_features(dias, fin)["volatility_20d_pct"] == 0
    assert interpretation._memory_features(dias, fin)["return_20d_pct"] == igual(50.0)


async def test_lo_que_paso_despues_de_un_analogo_va_por_fecha():
    """Con un dia de menos hace medio año, ningun analogo servido tiene un «despues» que lo cruce, y cada cifra es la de su fecha."""
    filas = _dias(falta=(180,))
    cierre = {f["date"]: f["close"] for f in filas}
    lectura = interpretation.market_memory_read(filas)
    assert lectura["available"] and lectura["analogs"]
    for a in lectura["analogs"]:
        d = date.fromisoformat(a["date"])
        for n in (5, 10, 20):
            assert a["forward"][f"return_{n}d_pct"] == round((cierre[d + n * DIA] / cierre[d] - 1) * 100, 2)
        despues = [cierre[d + n * DIA] / cierre[d] * 100 - 100 for n in range(1, 21)]
        assert (a["forward"]["best_20d_pct"], a["forward"]["worst_20d_pct"]) == (
            pytest.approx(max(despues), abs=0.006), pytest.approx(min(despues), abs=0.006))
        assert a["state"]["return_5d_pct"] == round((cierre[d] / cierre[d - 5 * DIA] - 1) * 100, 2)


async def test_cada_vela_de_la_memoria_se_pasa_a_numero_una_vez(monkeypatch):
    """De la auditoria: 650 regimenes de 60 dias convertian cada vela unas 200 veces, en el hilo que atiende a todas las rutas."""
    veces, de_verdad = [], interpretation.number
    monkeypatch.setattr(interpretation, "number", lambda *a: veces.append(1) or de_verdad(*a))
    assert interpretation.market_memory_read(_dias(n=730))["available"]
    assert len(veces) <= 5 * 730


@pytest.mark.parametrize(("escalon", "entra"), [(19, True), (20, False)], ids=["el_primero_de_los_20", "el_de_antes"])
async def test_la_volatilidad_de_20_dias_son_20_retornos(escalon, entra):
    """De la auditoria: el salto de hace 19 dias es el mas viejo de los 20 retornos; el de hace 20 ya no es de ellos."""
    fin = date(2026, 12, 20)
    filas = [{"date": fin - k * DIA, "high": 151.0, "low": 99.0, "close": 150.0 if k <= escalon else 100.0, "volume_usd": 1e6} for k in range(90)]
    esperada = math.sqrt(50.0**2 / 20 - (50.0 / 20) ** 2) if entra else 0
    assert interpretation._memory_features(interpretation._memory_days(filas), fin)["volatility_20d_pct"] == pytest.approx(esperada, abs=1e-9)


async def test_el_volumen_de_5_dias_es_el_de_esos_5_dias():
    """De la auditoria: falta el de hace 2 dias y el de hace 5 (el sexto) movio nueve veces mas; no entra a ocupar su sitio."""
    fin, volumen = date(2026, 12, 20), {0: 1e6, 1: 2e6, 3: 3e6, 4: 4e6, 5: 9e6}
    filas = [{"date": fin - k * DIA, "high": 101.0, "low": 99.0, "close": 100.0, "volume_usd": volumen.get(k, 1e6)} for k in range(90) if k != 2]
    assert interpretation._memory_features(interpretation._memory_days(filas), fin)["volume_ratio_5d"] == igual(2.5)


@pytest.mark.parametrize("como", ["en_desorden", "repetida", "sin_precio"])
async def test_filas_en_desorden_repetidas_o_sin_precio(como):
    entera, filas = interpretation.market_memory_read(_dias()), _dias()
    if como == "en_desorden":
        assert interpretation.market_memory_read(filas[::-1]) == entera
        return
    if como == "repetida":
        filas.append(filas[-34] | {"high": 9e9})  # dos velas de un dia no dicen cual es: es un dia que falta
    else:
        filas[-34]["high"] = float("nan")
    lectura = interpretation.market_memory_read(filas)
    assert lectura["available"] and lectura["current"]["two_year_high"] < 1000
    assert "Falta la vela diaria del 2026-11-17" in lectura["warning"]


# ------------------------------------------------------------------------------------------------- 8 · la muestra de hace 24 h
@pytest.mark.parametrize(("de_mas", "hay"), [(24 * HORA, False), (0 * MIN, True), (15 * MIN, True), (20 * MIN, False), (-5 * MIN, False)],
                         ids=["48_h", "control_24_h", "borde_15_min", "20_min", "23_h_55"])
async def test_el_cambio_de_24_h_es_contra_la_de_hace_24_h(de_mas, hay):
    async with mercado("long_short_ratio") as c:
        t = await c.fetchval("SELECT date_bin('5 min',now(),'2000-01-01'::timestamptz)-interval '10 minutes'")
        antes = t - 24 * HORA - de_mas
        await long_short_ratio.upsert(c, [(antes, S, "5min", 50, 50, 1), (t, S, "5min", 60, 40, 1.5)])
        d = await sl.positioning_context(c, S)
        assert d["status"] == "VALID"
        assert (d["ratio_change_24h"], d["ratio_24h_ago"], d["ratio_24h_ago_ts"]) == ((0.5, 1, antes) if hay else (None, None, None))


# ------------------------------------------------------------------------------------------------ 9 · las aperturas de su periodo
def _a_la_hora(monkeypatch, hora):
    class Reloj(datetime):
        @classmethod
        def now(cls, tz=None):
            return hora.astimezone(tz)

    monkeypatch.setattr(sl, "datetime", Reloj)


@pytest.mark.parametrize("con_medianoche", [False, True], ids=["una_vela_de_la_tarde", "control_con_medianoches"])
async def test_la_apertura_es_la_de_su_medianoche(monkeypatch, con_medianoche):
    _a_la_hora(monkeypatch, T)
    async with mercado("ohlcv") as c:
        await precio(c, T - MIN, 80010)
        if con_medianoche:
            for i in range(3):
                await precio(c, T.replace(hour=0) - i * DIA, 81010 + i * 1000)
        d = await sl.reference_levels(c, S)
        assert tuple(d["opens"].values()) == ((81000, 83000, 82000) if con_medianoche else (None, None, None))
        assert d["current_day"]["open"] == d["opens"]["daily"]


@pytest.mark.parametrize(("marco", "abre"), [("5min", 70000), ("4hour", 70000), ("daily", 70000), (None, None)])
async def test_cambio_de_mes_sin_la_vela_de_medianoche(monkeypatch, marco, abre):
    """El 1 de octubre es jueves. Falta su 00:00 de 1 min: vale la vela mayor que empieza a la vez; la de las 00:01, no."""
    _a_la_hora(monkeypatch, datetime(2026, 10, 1, 9, 30, tzinfo=UTC))
    mes = datetime(2026, 10, 1, tzinfo=UTC)
    async with mercado("ohlcv") as c:
        await precio(c, mes + MIN, 60010)
        await precio(c, mes + 5 * MIN, 60010, "5min")
        if marco:
            await precio(c, mes, 70010, marco)
        d = await sl.reference_levels(c, S)
        assert (d["opens"]["monthly"], d["opens"]["daily"], d["opens"]["weekly"]) == (abre, abre, None)


@pytest.mark.parametrize(("velas", "cierre"), [([("1min", 1, 70010), ("5min", 5, 60000)], 70010), ([("5min", 5, 70010), ("1min", 2, 60000)], 70010),
                                               ([("1min", 2, 60000), ("5min", 10, 60000)], None)], ids=["la_ultima", "la_de_5_min", "ninguna"])
async def test_el_cierre_de_ayer_es_el_de_la_vela_que_acaba_a_medianoche(monkeypatch, velas, cierre):
    _a_la_hora(monkeypatch, T)
    async with mercado("ohlcv") as c:
        for marco, antes, px in velas:
            await precio(c, T.replace(hour=0) - antes * MIN, px, marco)
        assert (await sl.reference_levels(c, S))["previous_day"]["close"] == cierre


# ----------------------------------------------------------------------------------------- 5 · la zona pide dos sesiones distintas
@pytest.mark.parametrize("dos", [False, True], ids=["una_sesion_con_oi", "control_dos_iguales"])
async def test_un_cambio_de_interes_abierto_pide_dos_sesiones(dos):
    async with mercado("daily_session_agg", "ohlcv") as c:
        fin = T.replace(hour=0)
        for i in range(13):
            await vela(c, fin + (i - 12) * 4 * HORA, 94400 + (i // 6) * 800, 50, "4hour", compra=30)
        await diarias(c, [18, 19])
        await c.execute(
            "UPDATE daily_session_agg SET oi_open=10000*price_close, oi_close=10000*price_close, oi_low=10000*price_close,"
            " oi_high=10000*price_close, oi_5m_samples=288 WHERE session_date=$1 OR $2::boolean", fin.date() - DIA, dos)
        visita = (await sl.zone_analysis(c, S, 79000, 97000, hasta=fin))["visits"][0]
        oi = next(x for x in visita["components"] if x["key"] == "open_interest")
        assert visita["available"] and visita["sessions"] == 2
        assert (visita["measurements"]["oi_cambio_pct"], oi["status"], visita["evidence_coverage_pct"]) == (
            (0, "measured", 85) if dos else (None, "unavailable", 70))


# ------------------------------------------------------------------------------------------------ 10 · el rango pide dos muestras
@pytest.mark.parametrize("segundos", [599, 600], ids=["un_segundo_antes", "control_dos_cierres"])
async def test_el_rango_con_una_muestra_no_dice_cero(segundos):
    async with mercado("ohlcv", "spot_trades_agg", "open_interest", "funding_rate", "liquidations") as c:
        for t, px in [(T, 80000), (T + 5 * MIN, 80400)]:
            await vela(c, t, px, 100, "5min")
            await c.execute(open_interest.UPSERT_SQL, t, S, "5min", *[px * 10000] * 4)
        d = await rango.estructura_de_rango(c, S, WS, T, T + segundos * SEG)
        prueba = next(p for p in d["pruebas"] if p["prueba"] == "interes_abierto")
        if segundos == 600:
            assert (d["ventana"]["muestras_oi"], d["ventana"]["oi_pct"]) == (2, 0) and prueba["cifra"] != "N/D"
        else:
            assert (d["ventana"]["muestras_oi"], d["ventana"]["oi_pct"], prueba["cifra"]) == (1, None, "N/D")
            assert prueba["dice"] == "una sola muestra de OI" and "hay una" in prueba["no_vota_porque"]


# --------------------------------------------------------------------------------------------------------------- los hermanos
@pytest.mark.parametrize("falta", [16, 8], ids=["falta_una_de_las_tres", "control_falta_una_vieja"])
async def test_tendencia_de_3_dias_contra_la_sesion_de_hace_3_dias(falta):
    """Sin la sesion de hace 3 dias no hay momentum ni cambio del interes abierto de 3 dias: antes salian de la de hace 4."""
    async with mercado("daily_session_agg", "ohlcv", "spot_trades_realtime", "futures_trades_realtime", "spot_trades_agg",
                       "futures_trades_agg", "open_interest") as c:
        await diarias(c, [i for i in range(21) if i != falta + 1])
        await c.execute("UPDATE daily_session_agg SET oi_open=1e9,oi_close=1e9,oi_low=1e9,oi_high=1e9,oi_5m_samples=288")
        m = (await sl.trend_matrix(c, S, as_of=T))["timeframes"]
        assert m["1d"]["momentum_pct"] == round((96000 / 95200 - 1) * 100, 3)
        if falta == 16:
            assert (m["3d"]["momentum_pct"], m["3d"]["oi_change_pct"]) == (None, None)
        else:
            assert m["3d"]["momentum_pct"] == round((96000 / 93600 - 1) * 100, 3)
            assert m["3d"]["oi_change_pct"] == round((93600 / 96000 - 1) * 100, 2)


@pytest.mark.parametrize(("antes", "hay"), [(61, True), (63, True), (64, False), (90, False)])
async def test_el_precio_al_empezar_no_es_el_de_otra_ventana(antes, hay):
    """La vela de antes del principio puede llevar el retraso que se le perdona a la ultima, 3 minutos; mas, ya es otra ventana."""
    async with mercado("ohlcv") as c:
        for m in (1, 2, antes):
            await precio(c, T - m * MIN, 80000)
        assert (await sl._precio_al_empezar(c, S, 3600, T) is not None) is hay


@pytest.mark.parametrize("hueco", [None, 16, 5], ids=["enteras", "sin_la_de_hace_15", "falta_una_de_dentro"])
async def test_estructura_los_15_minutos_son_15_minutos(hueco):
    """El precio cayo hace 17 minutos y desde hace 15 sube: contando filas, un hueco dentro lo comparaba con el de antes de caer."""
    async with mercado("ohlcv", "liquidations_realtime", "futures_trades_realtime", "futures_trades_agg", "open_interest", "liquidations",
                       "daily_session_agg") as c:
        for m in range(1, 41):
            if m != hueco:
                await precio(c, T - m * MIN, 90000 if m > 16 else 80000 - m)
        capa = (await sl.market_structure(c, S, as_of=T))["layers"][0]
        assert capa["components"]["px15m"] == (None if hueco == 16 else True if "up" not in capa else "up")


@pytest.mark.parametrize("marcas", [(0, 48), (47, 48), (3, 48), (2, 50)], ids=["dos_a_4_h", "dos_vecinas", "falta_la_primera", "llega_tarde"])
async def test_estructura_el_interes_abierto_de_4_h_pide_dos_muestras_a_4_h(marcas):
    """La ultima muestra es la de T-5 min menos lo que llegue tarde; su pareja, la de 4 h antes."""
    async with mercado("ohlcv", "liquidations_realtime", "futures_trades_realtime", "futures_trades_agg", "open_interest", "liquidations",
                       "daily_session_agg") as c:
        for m in range(1, 300):
            await precio(c, T - m * MIN, 80000 - m)
        primera, ultima = marcas
        a, b = (T - 250 * MIN, T - 10 * MIN) if marcas == (0, 48) else (T - 255 * MIN, T - 15 * MIN) if marcas == (2, 50) else (
            T - 5 * MIN - (ultima - primera) * 5 * MIN, T - 5 * MIN)
        for t, monedas in ((a, 100), (b, 200)):
            await vela(c, t, 80000, 10, "5min")
            await c.execute(open_interest.UPSERT_SQL, t, S, "5min", *[monedas * 80000] * 4)
        capa = (await sl.market_structure(c, S, as_of=T))["layers"][1]
        assert (capa["components"]["oi"] is not None) is (marcas in ((0, 48), (2, 50)))


async def test_el_precio_de_15_minutos_de_las_barreras_no_sale_de_una_vela():
    async with mercado("ohlcv", "spot_trades_agg", "futures_trades_agg", "orderbook_snapshot", "daily_session_agg") as c:
        ahora = await c.fetchval("SELECT date_trunc('minute',now())")
        base = 80000.0
        for i in range(130):
            await vela(c, ahora.replace(hour=0, minute=0) - (i + 1) * DIA, base + 100 * (i % 5), 100, "daily")
        await vela(c, ahora - MIN, base)
        # TAB-1: el tramo es el de los 15 ultimos minutos que ya estan escritos; sus extremos, justos
        fin = datetime.fromisoformat((await sl.price_barriers(c, S))["live_pressure"]["window_end"])
        await vela(c, fin - MIN, base)
        movio = (await sl.price_barriers(c, S))["live_pressure"]["price_move_15m_pct"]
        assert movio is None
        for m in (16, 15):  # el de 15 y el de 0, por si el minuto cambia entre las dos preguntas
            await vela(c, fin - m * MIN, base / 1.01)
        await vela(c, fin, base)
        assert (await sl.price_barriers(c, S))["live_pressure"]["price_move_15m_pct"] == igual(1.0)


@pytest.mark.parametrize("parado", [True, False], ids=["parado_un_minuto_antes", "control_hasta_el_final"])
async def test_el_precio_de_15_minutos_de_las_barreras_acaba_donde_acaba_su_tramo(parado):
    """De la auditoria: con el precio parado, el cambio de «los ultimos 15 minutos» acababa donde se paro. Desde TAB-1 el tramo son los 15
    ultimos minutos ya escritos, y sin el cierre de su ultimo minuto no hay cambio aunque haya precio de ahora."""
    async with mercado("ohlcv", "spot_trades_agg", "futures_trades_agg", "orderbook_snapshot", "daily_session_agg") as c:
        ahora = await c.fetchval("SELECT date_trunc('minute',now())")
        for i in range(130):
            await vela(c, ahora.replace(hour=0, minute=0) - (i + 1) * DIA, 80000.0 + 100 * (i % 5), 100, "daily")
        await vela(c, ahora - MIN, 80800.0)
        fin = datetime.fromisoformat((await sl.price_barriers(c, S))["live_pressure"]["window_end"])
        for m in (16, 15):  # el de 15 y el de 0, por si el minuto cambia entre las dos preguntas
            await vela(c, fin - m * MIN, 80000.0)
        for m in (2,) if parado else (2, 1, 0):
            await vela(c, fin - m * MIN, 80800.0)
        assert (await sl.price_barriers(c, S))["live_pressure"]["price_move_15m_pct"] == (None if parado else igual(1.0))


async def test_sin_la_vela_del_principio_se_pierde_el_momentum_y_no_la_estructura():
    """De la auditoria: los pivotes salen de 60 barras y no de esa vela. Sin una sola vela en la ventana, ninguno de los dos."""
    async with mercado("daily_session_agg", "ohlcv", "spot_trades_realtime", "futures_trades_realtime", "spot_trades_agg",
                       "futures_trades_agg", "open_interest") as c:
        corte = T + 7 * MIN
        await c.executemany("INSERT INTO ohlcv(ts,symbol,interval,open,high,low,close,volume,buy_volume,tx,btx) VALUES($1,$2,'1min',$3::float8,$3::float8+5,$3::float8-5,$3::float8,10,5,1,1)",
                            [(corte - m * MIN, S, 80000 - 2.0 * m + 900 * math.sin(m / 45)) for m in range(1, 1200)])
        entera = (await sl.trend_matrix(c, S, as_of=corte))["timeframes"]["1h"]
        assert entera["structure"] == "HH_HL" and entera["momentum_pct"] is not None
        await c.execute("DELETE FROM ohlcv WHERE ts BETWEEN $1 AND $2", corte - 65 * MIN, corte - 60 * MIN)
        sin_principio = (await sl.trend_matrix(c, S, as_of=corte))["timeframes"]["1h"]
        assert (sin_principio["structure"], sin_principio["momentum_pct"]) == ("HH_HL", None)
        await c.execute("DELETE FROM ohlcv WHERE ts > $1", corte - 60 * MIN)
        parada = (await sl.trend_matrix(c, S, as_of=corte))["timeframes"]["1h"]
        assert (parada["structure"], parada["momentum_pct"]) == (None, None)
