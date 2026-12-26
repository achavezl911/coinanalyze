"""VEL-3 · app/vela_contraste.py: cuando corrige una vela corta y, sobre todo, cuando no. Postgres de verdad y una bolsa falsa por HTTP."""

from __future__ import annotations

import asyncio
import json
import re
import subprocess
import time
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from email.utils import format_datetime
from pathlib import Path

import asyncpg
import pytest
import vel3_bolsa as B
from repara_diario_siembra import dsn, dsn_de, esquema
from test_vel3_ingesta import _sin_red, bolsa  # noqa: F401 · fixtures
from vel3_bolsa import BTC, ETH, MIN, SOL, TRES

from app import db
from app import vela_contraste as V
from app.config import Settings
from app.datos import ohlcv

RAIZ = Path(__file__).resolve().parents[1]
T0 = datetime(2000, 1, 1, tzinfo=UTC)  # lo pone _hoy: hace 20 h, en el minuto 17


@pytest.fixture(autouse=True)
def _hoy(monkeypatch):
    global T0
    T0 = (datetime.now(UTC) - timedelta(hours=20)).replace(minute=17, second=0, microsecond=0)
    monkeypatch.setattr(V, "PAUSA_S", 0.0)
    monkeypatch.setattr(V, "ENTRE_INTENTOS_S", 0.01)
    monkeypatch.setattr(V, "PESO_MAX", 100_000)  # la cuota de verdad, en sus pruebas: aqui esperaria cinco minutos
    monkeypatch.setattr(V.ratio_posiciones, "_pausa_hasta", 0.0)


class Mundo:
    def __init__(self, c, pool, bolsa_: B.Bolsa) -> None:
        self.c, self.pool, self.bolsa = c, pool, bolsa_
        self.v = self.otro()

    def otro(self, ownership=None) -> V.Contraste:
        """Otro proceso: sin nada en memoria."""
        return V.Contraste(self.pool, list(TRES), ownership)

    def suyas(self, symbol: str, t: datetime) -> list[dict]:
        return [x for x in self.bolsa.ordenes[B.PAR[symbol]] if B.ms(t) <= x["T"] < B.ms(t) + 60_000]

    async def tramo(self, symbol: str = ETH, *, t: datetime | None = None, n: int = 40, falta: float = 0.3, oido: dict | None = None,
                    alrededor: int = 5) -> tuple[tuple, tuple]:
        """Los diez minutos de alrededor, sanos y oidos, y el de `t` con esa parte de sus ordenes de menos. (la verdad, lo guardado)."""
        t = t or T0
        cinco = t.replace(minute=t.minute - t.minute % 5)
        minutos = {m: self.bolsa.opera(symbol, m, 2216.33 if m == t else 50.0, n=n if m == t else 20)
                   for m in (cinco + i * MIN for i in range(-alrededor, 5 + alrededor))}
        verdad = minutos[t]
        if falta:
            minutos[t] = B.de(B.pierde(self.suyas(symbol, t), falta))
        await B.guarda(self.c, symbol, minutos)
        for m in minutos:
            await B.oyen(self.c, symbol, m, self.suyas(symbol, m), **(oido or {} if m == t else {}))
        return verdad, minutos[t]

    async def vela(self, symbol: str = ETH, t: datetime | None = None, intervalo: str = "1min") -> tuple:
        return (await B.velas_de(self.c))[symbol, intervalo, t or T0]

    async def id_de(self, t: datetime) -> int:
        return await self.c.fetchval("SELECT id FROM data_gap WHERE feed = 'ohlcv_1min' AND start_ts = $1", t)

    async def pon(self, volumen: float, t: datetime | None = None, intervalo: str = "1min") -> tuple:
        """Otro escribe esa vela despues."""
        await self.c.execute("UPDATE ohlcv SET volume = $3::float8, buy_volume = $3::float8 / 2 WHERE interval = $1 AND ts = $2", intervalo, t or T0, volumen)
        return await self.vela(t=t, intervalo=intervalo)

    async def marcas(self) -> int:
        return await self.c.fetchval("SELECT count(*) FROM data_gap")

    def rutas(self) -> list[str]:
        return [r.rsplit("/", 1)[1] for r, _ in self.bolsa.pedidas]

    def ya(self, v: V.Contraste | None = None) -> None:
        """Pasa el rato que esperaba cada minuto."""
        for e in (v or self.v).esperas.values():
            e.hasta = datetime.now(UTC) - timedelta(seconds=1)


@asynccontextmanager
async def mundo_de(bolsa_: B.Bolsa):
    async with esquema() as c:
        pool = await asyncpg.create_pool(await dsn_de(c), min_size=1, max_size=4, server_settings={"timezone": "UTC"})
        try:
            yield Mundo(c, pool, bolsa_)
        finally:
            await pool.close()


@pytest.fixture
async def m(bolsa, monkeypatch):  # noqa: F811
    monkeypatch.setattr(V, "BOLSA", bolsa.url)
    async with mundo_de(bolsa) as mundo:
        yield mundo


def _fila(ordenes: list[dict]) -> list[V.Orden]:
    return [V._orden(x) for x in ordenes]


# ------------------------------------------------------------------------------------------------ una sola regla de los ocho campos
def test_la_cuenta_y_las_varas_son_las_de_repone_velas_y_k137():
    from scripts import orderflow_repone as R
    from tools.archivo import repone_velas as RV

    assert (V.FUENTE, V.SALTO, V.CAMPOS) == (RV.FUENTE, R.SALTO, RV.VELA) and (RV.abre, RV.suma, RV.cierra) == (V.abre, V.suma, V.cierra)
    k137 = (RAIZ / "harness/checks/K137-velas.py").read_text()
    assert float(re.search(r"^CAPTURAS\b.*?= ([\d.]+)|^.*\bCAPTURAS = ([\d.]+)", k137, re.M).group(1) or 0) == V.IGUALES
    assert V.CORTA > 1 - RV.VOLUMEN  # nada que K137 condene se queda fuera
    assert f"detection_source = '{V.FUENTE}'" in ohlcv.UPSERT_SQL


async def test_un_minuto_de_muchas_paginas_sale_igual_que_sumado_aparte(m, monkeypatch):
    """4.321 ordenes en cinco paginas o mas, y otra vez con paginas de 7: los ocho campos, y los numeros de los dos bordes."""
    verdad, _ = await m.tramo(n=4_321)
    todas = m.bolsa.ordenes["ETHUSDT"]
    dentro = [x["a"] for x in m.suyas(ETH, T0)]
    leido = await V.lee_minuto(m.v.bolsa, "ETHUSDT", B.ms(T0))
    assert leido == V.Lectura(verdad, dentro[0] - 1, dentro[-1] + 1) and len(m.bolsa.pedidas) == 5
    assert all(x["a"] in {y["a"] for y in todas} for x in ({"a": leido.antes}, {"a": leido.despues}))
    monkeypatch.setattr(V, "PAGINA", 200)
    assert await V.lee_minuto(m.v.bolsa, "ETHUSDT", B.ms(T0)) == leido


# ---------------------------------------------------------------------------------------------------- corrige, y una sola vez
async def test_corrige_deja_la_fila_de_antes_y_no_vuelve_a_hacer_nada(m, caplog):
    caplog.set_level("INFO")
    verdad, corta = await m.tramo()
    antes, vieja_5m = await B.velas_de(m.c), await m.vela(t=T0.replace(minute=15), intervalo="5min")
    hecho = await m.v.pasada()
    assert (hecho.corregidas, hecho.pendientes, hecho.sin_probar, hecho.fallo) == (1, 0, 0, "") and m.rutas() == ["aggTrades"]
    ahora = await B.velas_de(m.c)
    assert ahora[ETH, "1min", T0] == verdad != corta
    assert {k[1] for k in antes if antes[k] != ahora[k]} == {"1min", "5min"} and set(antes) == set(ahora)
    f = await m.c.fetchrow("SELECT *, recovery_metadata->'repone' AS r FROM data_gap")
    assert (f["feed"], f["symbol"], f["start_ts"], f["end_ts"], f["status"], f["detection_source"], f["recovered_by"]) == (
        "ohlcv_1min", ETH, T0, T0 + MIN, "recovered", V.FUENTE, V.FUENTE) and f["resolution_reason"] == V.RAZON
    guardada = await m.c.fetchrow("""SELECT a.*, b.volume AS v5 FROM data_gap, jsonb_populate_record(NULL::ohlcv, recovery_metadata->'repone'->'antes'->'1min') a,
                                     jsonb_populate_record(NULL::ohlcv, recovery_metadata->'repone'->'antes'->'5min') b""")
    assert tuple(guardada[x] for x in B.CAMPOS) == corta and guardada["v5"] == vieja_5m[4] and guardada["ts"] == T0
    linea = [r.getMessage() for r in caplog.records if "vela_corregida" in r.getMessage()]
    assert len(linea) == 1 and f"symbol={ETH} minuto={T0:%Y-%m-%dT%H:%M}Z antes={V._texto(dict(zip(B.CAMPOS, corta, strict=True)))}" in linea[0]
    assert f"despues={V._texto(dict(zip(B.CAMPOS, verdad, strict=True)))}" in linea[0]
    for v in (m.v, m.otro()):  # otra vez, y despues de un reinicio
        assert (await v.pasada()).peticiones == 0
    assert await B.velas_de(m.c) == ahora and await m.marcas() == 1


async def test_el_proveedor_contesta_otra_vez_lo_corto_y_la_vela_se_queda(m):
    """La respuesta de los 40 minutos siguientes, por el camino vivo: ohlcv.upsert y rollup_5m. Tampoco una suya con algo mas de volumen."""
    verdad, corta = await m.tramo()
    await m.v.pasada()
    ahora = await B.velas_de(m.c)
    for fila in (corta, (*verdad[:4], verdad[4] + 0.001, *verdad[5:])):
        await ohlcv.upsert(m.c, [(T0, ETH, "1min", *fila)])
        await ohlcv.rollup_5m(m.c, [ETH], int(T0.timestamp()) - 1200, int(T0.timestamp()) + 1200, False)
        despues = await B.velas_de(m.c)
        assert {k: v for k, v in despues.items() if k in ahora and k[1] != "5min"} == {k: v for k, v in ahora.items() if k[1] != "5min"}
        assert despues[ETH, "5min", T0.replace(minute=15)] == pytest.approx(ahora[ETH, "5min", T0.replace(minute=15)], abs=1e-6)


async def test_lo_mas_nuevo_primero_y_pasado_el_plazo_el_resto_a_la_siguiente(m, monkeypatch):
    for s, t in ((ETH, T0), (BTC, T0 + 60 * MIN), (SOL, T0 + 30 * MIN)):
        await m.tramo(s, t=t)
    await m.v.pasada()
    assert [p["symbol"] for _, p in m.bolsa.pedidas] == ["BTCUSDT", "SOLUSDT", "ETHUSDT"]
    await m.c.execute("DELETE FROM data_gap")
    await m.c.execute("UPDATE ohlcv SET volume = volume / 2, buy_volume = buy_volume / 2 WHERE interval = '1min' AND ts = ANY($1)",
                      [T0, T0 + 60 * MIN, T0 + 30 * MIN])
    monkeypatch.setattr(V, "PASADA_S", -1.0)
    m.bolsa.pedidas.clear()
    hecho = await m.v.pasada()
    assert (hecho.corregidas, hecho.pendientes, m.bolsa.pedidas) == (0, 3, [])


# -------------------------------------------------------------------------------------------------------- quien es candidato
@pytest.mark.parametrize("parte,corrige", [(0.995, False), (0.99499, True), (1.0, False), (1.02, False)])
async def test_el_borde_del_medio_por_ciento(m, parte, corrige):
    verdad, _ = await m.tramo(falta=0)
    await m.c.execute("UPDATE ohlcv SET volume = $1::float8, buy_volume = buy_volume * $3 WHERE interval = '1min' AND ts = $2",
                      verdad[4] * parte, T0, parte)
    hecho = await m.v.pasada()
    assert hecho.corregidas == corrige and bool(m.bolsa.pedidas) == corrige


@pytest.mark.parametrize("edad,mira", [(timedelta(minutes=5, seconds=59), False), (timedelta(minutes=6, seconds=1), True),
                                       (timedelta(hours=47, minutes=59, seconds=30), True), (timedelta(hours=48, seconds=1), False)])
async def test_solo_los_minutos_cerrados_de_5_minutos_a_48_horas(m, monkeypatch, edad, mira):
    """El minuto empezo hace `edad`: cerrado hace menos de 5 min aun puede cambiar, y de lo de hace 48 h la bolsa no da ordenes."""
    verdad, corta = await m.tramo()

    class Reloj(datetime):
        @classmethod
        def now(cls, tz=None):
            return T0 + edad

    monkeypatch.setattr(V, "datetime", Reloj)
    await m.v.pasada()
    assert await m.vela() == (verdad if mira else corta)


async def test_un_minuto_que_falta_no_es_suyo(m):
    await m.tramo()
    await m.c.execute("DELETE FROM ohlcv WHERE interval = '1min' AND ts = $1", T0)
    hecho = await m.v.pasada()
    assert (hecho.corregidas, hecho.pendientes, m.bolsa.pedidas) == (0, 0, [])


@pytest.mark.parametrize("oido", [{"segundos": 59}, {"definitivo": False}, {"scalp_segundos": 59}, {"scalp": 0.9985}, {"en": "nada"}])
async def test_sin_las_dos_capturas_enteras_e_iguales_pregunta_a_la_vela_publica(m, oido):
    verdad, _ = await m.tramo(oido=oido)
    hecho = await m.v.pasada()
    assert hecho.corregidas == 1 and await m.vela() == verdad and m.rutas() == ["klines", "aggTrades"]
    assert (m.bolsa.pedidas[0][1]["startTime"], m.bolsa.pedidas[0][1]["limit"]) == (str(B.ms(T0)), "1")


async def test_las_dos_capturas_a_menos_del_uno_por_mil_bastan(m):
    await m.tramo(oido={"scalp": 0.9992})
    await m.v.pasada()
    assert m.rutas() == ["aggTrades"]


async def test_de_la_hora_que_orderflow_no_ha_sumado_valen_sus_celdas_si_estan_todas(m):
    verdad, _ = await m.tramo(oido={"en": "celda"})
    await m.tramo(BTC, oido={"en": "celda"})
    await m.c.execute("UPDATE orderflow_cobertura SET operaciones = operaciones + 1 WHERE symbol = 'BTC' AND ts = $1", T0)
    await m.v.pasada()
    assert await m.vela() == verdad and [(r, p["symbol"]) for r, p in m.bolsa.pedidas if "klines" in r] == [("/fapi/v1/klines", "BTCUSDT")]


async def test_lo_comparado_con_la_vela_publica_no_se_vuelve_a_pedir(m):
    """Tres horas sin oir en una moneda sana: una peticion para todas; la pasada siguiente, ninguna; tras un reinicio, otra vez una."""
    minutos = {T0 + i * MIN: m.bolsa.opera(SOL, T0 + i * MIN, 10.0 + i, n=5) for i in range(180)}
    await B.guarda(m.c, SOL, minutos)
    antes = await B.velas_de(m.c)
    for v, peticiones in ((m.v, 1), (m.v, 0), (m.otro(), 1)):
        hecho = await v.pasada()
        assert (hecho.peticiones, hecho.corregidas, hecho.pendientes) == (peticiones, 0, 0)
    assert hecho.peso == 2 and await B.velas_de(m.c) == antes and await m.marcas() == 0


async def test_un_minuto_sin_operaciones(m):
    """En calma: cero guardado y cero en la vela publica, no se pide nada mas. Y si la guardada dice algo y la bolsa no da ninguna orden, nada."""
    minutos = {T0 + i * MIN: m.bolsa.opera(SOL, T0 + i * MIN, 10.0, n=5) if i != 7 else m.bolsa.publica(SOL, T0 + i * MIN) for i in range(12)}
    await B.guarda(m.c, SOL, minutos)
    assert (await m.v.pasada()).pendientes == 0 and m.rutas() == ["klines"]
    vacio = T0 + 7 * MIN
    m.bolsa.velas["SOLUSDT"][B.ms(vacio)] = "3.5"
    antes = await B.velas_de(m.c)
    v = m.otro()
    hecho = await v.pasada()
    assert (hecho.corregidas, hecho.pendientes, hecho.sin_probar) == (0, 1, 1) and "ninguna orden en ese minuto" in v.esperas[SOL, vacio].por
    assert await B.velas_de(m.c) == antes and await m.marcas() == 0


# ------------------------------------------------------------------------------------------------------- lo que no se prueba
async def _nada(m, veces: int = 1) -> V.Cuenta:
    antes = await B.velas_de(m.c)
    for _ in range(veces):
        hecho = await m.v.pasada()
        m.ya()
    assert hecho.corregidas == 0 and await B.velas_de(m.c) == antes and await m.marcas() == 0
    return hecho


async def test_una_pagina_corta_o_vacia_y_entera_a_la_segunda(m):
    """Primero vacia, luego sin sus ordenes del medio, luego a medias; pedidas otra vez, enteras."""
    verdad, _ = await m.tramo(n=2_600)
    cortes = {1: lambda f: [], 2: lambda f: f[:300] + f[310:], 4: lambda f: f[:5], 5: lambda f: []}

    def corta(ruta, params, n):
        filas = m.bolsa.contesta(ruta, params)
        return 200, {}, json.dumps(cortes.get(n, lambda f: f)(filas)).encode()

    m.bolsa.trampa = corta
    assert (await m.v.pasada()).corregidas == 1 and await m.vela() == verdad and len(m.bolsa.pedidas) >= 6


async def test_una_pagina_desordenada_y_con_ordenes_repetidas_dice_lo_mismo(m):
    verdad, _ = await m.tramo(n=1_500)

    def baraja(ruta, params, _n):
        filas = m.bolsa.contesta(ruta, params)
        return 200, {}, json.dumps(filas[::-2] + filas + filas[:9]).encode()

    m.bolsa.trampa = baraja
    assert (await m.v.pasada()).corregidas == 1 and await m.vela() == verdad


async def test_unos_numeros_que_saltan_no_prueban_nada_y_se_vuelve_a_pedir_cada_vez_mas_tarde(m):
    verdad, _ = await m.tramo()
    todas = m.bolsa.ordenes["ETHUSDT"]
    perdida = m.suyas(ETH, T0)[20]
    todas.remove(perdida)
    hecho = await _nada(m)
    assert (hecho.pendientes, hecho.sin_probar, m.rutas()) == (1, 1, ["aggTrades"] * 3)  # por hora, y dos veces por su numero
    assert m.bolsa.pedidas[1][1]["fromId"] == m.bolsa.pedidas[2][1]["fromId"] == str(perdida["a"])
    esperas = []
    for _ in range(7):
        await m.v.pasada()
        esperas.append(round((m.v.esperas[ETH, T0].hasta - datetime.now(UTC)).total_seconds() / 60) + 1)
        pedidas = len(m.bolsa.pedidas)
        await m.v.pasada()  # antes de su hora no se pide
        assert len(m.bolsa.pedidas) == pedidas
        m.ya()
    assert esperas == [20, 40, 80, 160, 320, 640, 1280]
    todas.append(perdida)
    todas.sort(key=lambda x: x["a"])
    assert (await m.v.pasada()).corregidas == 1 and await m.vela() == verdad and not m.v.esperas


@pytest.mark.parametrize("cual", ["antes", "despues"])
async def test_la_de_antes_y_la_de_despues_del_minuto_tambien_hacen_falta(m, cual):
    await m.tramo()
    todas, dentro = m.bolsa.ordenes["ETHUSDT"], m.suyas(ETH, T0)
    todas[:] = [x for x in todas if x["a"] != (dentro[0]["a"] - 1 if cual == "antes" else dentro[-1]["a"] + 1)]
    await _nada(m)


@pytest.mark.parametrize("sueltas,corrige", [(500, True), (501, False)])
async def test_un_agujero_de_la_propia_bolsa_entre_dos_numeros_seguidos(m, sueltas, corrige):
    """El 2026-10-27: los numeros de orden siguen, y entre dos faltan miles de operaciones sueltas."""
    await m.tramo()
    for x in m.bolsa.ordenes["ETHUSDT"]:
        if x["a"] >= m.suyas(ETH, T0)[10]["a"]:
            x["f"], x["l"] = x["f"] + sueltas, x["l"] + sueltas
    if corrige:
        assert (await m.v.pasada()).corregidas == 1
    else:
        await _nada(m)


async def test_cada_orden_va_al_minuto_de_su_hora_y_no_al_de_su_numero(m):
    """En cada borde, una orden con el numero de una del minuto y la hora del de al lado, y al reves. La fila es la de sus horas."""
    await m.tramo()
    todas, ini = m.bolsa.ordenes["ETHUSDT"], B.ms(T0)
    i = next(k for k, x in enumerate(todas) if x["T"] >= ini)
    j = next(k for k, x in enumerate(todas) if x["T"] >= ini + 60_000)
    todas[i]["T"], todas[i + 1]["T"], todas[i + 1]["p"] = ini + 1, ini - 1, "150.00"  # la segunda del minuto es del de antes
    todas[j]["T"], todas[j + 1]["T"] = ini + 60_001, ini + 59_999                      # y la segunda de despues, suya
    suyas = m.suyas(ETH, T0)
    assert todas[i + 1] not in suyas and todas[j + 1] in suyas
    leido = await V.lee_minuto(m.v.bolsa, "ETHUSDT", ini)
    assert leido.fila == B.de(suyas) and leido.fila[1] < 150


async def test_si_la_bolsa_no_da_la_de_antes_la_primera_del_minuto_no_se_pierde(m):
    """Nadie opera en los 2 s de antes y falta la orden anterior. La primera del minuto es tan pequena que el volumen no lo diria."""
    await m.tramo()
    todas, ini = m.bolsa.ordenes["ETHUSDT"], B.ms(T0)
    i = next(k for k, x in enumerate(todas) if x["T"] >= ini)
    for x in todas[:i]:
        x["T"] = min(x["T"], ini - 5_000)
    todas[i]["q"] = "0.001"
    todas.pop(i - 1)
    with pytest.raises(V.SinProbar, match="la orden de antes"):
        await V.lee_minuto(m.v.bolsa, "ETHUSDT", ini)


async def test_un_agujero_de_otro_minuto_de_la_misma_pagina_no_importa(m):
    await m.tramo()
    for x in m.bolsa.ordenes["ETHUSDT"]:
        if x["T"] >= B.ms(T0) + 90_000:
            x["f"], x["l"] = x["f"] + 9_000, x["l"] + 9_000
    assert (await m.v.pasada()).corregidas == 1


@pytest.mark.parametrize("de_mas,corrige", [(0.0004, True), (0.0006, False), (-0.0004, True), (-0.0006, False)])
async def test_la_vela_publica_y_las_ordenes_tienen_que_decir_lo_mismo(m, de_mas, corrige):
    verdad, _ = await m.tramo(oido={"segundos": 30})
    m.bolsa.velas["ETHUSDT"][B.ms(T0)] = str(round(verdad[4] / (1 + de_mas), 6))
    if corrige:
        assert (await m.v.pasada()).corregidas == 1 and await m.vela() == verdad  # la que se guarda es la de las ordenes
    else:
        assert "la vela publica dice" in m.v.esperas[ETH, T0].por if not (await _nada(m)).corregidas else False


@pytest.mark.parametrize("parte,buena", [(1.0, True), (0.995, True), (0.9949, False)])
async def test_una_orden_en_el_cambio_de_minuto_no_hace_corta_a_la_guardada(m, parte, buena):
    """La vela publica pone un 1 % mas en ese minuto: es de una orden que la bolsa reparte entre dos. Contra las ordenes la guardada esta bien: no
    se toca, y no se vuelve a preguntar. Si contra ellas tambien es corta, no hay prueba, y se queda esperando."""
    verdad, _ = await m.tramo(falta=0, oido={"segundos": 30})
    m.bolsa.velas["ETHUSDT"][B.ms(T0)] = str(round(verdad[4] * 1.01, 6))
    await m.c.execute("UPDATE ohlcv SET volume = $1::float8, buy_volume = buy_volume * $3 WHERE interval = '1min' AND ts = $2",
                      verdad[4] * parte, T0, parte)
    hecho = await _nada(m)
    assert hecho.sin_probar == (not buena) and ((ETH, T0) in m.v.vistos) == buena and m.rutas() == ["klines", "aggTrades"]
    assert (await m.v.pasada()).peticiones == (0 if buena else 2)


async def test_si_las_capturas_no_casan_con_las_ordenes_decide_la_vela_publica(m):
    verdad, _ = await m.tramo()
    for t in ("orderflow_minuto", "futures_trades_agg"):  # las dos oyeron un 1 % de menos, las dos lo mismo
        a, b = ("compra_base", "venta_base") if t == "orderflow_minuto" else ("buy_vol_usd", "sell_vol_usd")
        await m.c.execute(f"UPDATE {t} SET {a} = {a} * 0.99, {b} = {b} * 0.99" + (
            ", compra_usd = compra_usd * 0.99, venta_usd = venta_usd * 0.99" if t == "orderflow_minuto" else ""))
    assert (await m.v.pasada()).corregidas == 1 and m.rutas() == ["aggTrades", "klines"] and await m.vela() == verdad
    assert "vela_publica" in await m.c.fetchval("SELECT recovery_metadata->'repone'->'prueba' FROM data_gap")


@pytest.mark.parametrize("sobra", ["high", "low", "tx", "btx", "ventas", "buy_volume", "sell_volume"])
async def test_nunca_baja_nada_de_lo_guardado(m, sobra):
    """A una vela a la que solo le faltan operaciones no le puede sobrar nada, ni por un escalon. Se cuenta, y no se toca."""
    v = dict(zip(B.CAMPOS, (await m.tramo())[0], strict=True))
    vende = v["volume"] - v["buy_volume"]
    otra = {"high": {"high": v["high"] + 0.01}, "low": {"low": v["low"] - 0.01}, "tx": {"tx": v["tx"] + 1},
            "btx": {"tx": v["tx"], "btx": v["btx"] + 1}, "ventas": {"tx": v["tx"], "btx": v["btx"] - 1},
            "buy_volume": {"volume": 0.99 * v["volume"], "buy_volume": v["buy_volume"] + 0.01},
            "sell_volume": {"volume": 0.99 * v["volume"], "buy_volume": 0.99 * v["volume"] - vende - 0.01}}[sobra]
    await m.c.execute(f"UPDATE ohlcv SET {', '.join(f'{k} = {x!r}' for k, x in otra.items())} WHERE interval = '1min' AND ts = $1", T0)
    hecho = await _nada(m)
    assert (hecho.contradicen, hecho.sin_probar) == (1, 1) and "no cabe" in m.v.esperas[ETH, T0].por


@pytest.mark.parametrize("campo,signo", [("high", 1), ("low", -1), ("tx", 1), ("btx", 1), ("buy_volume", 1), ("volume", 1)])
def test_cabe_por_un_solo_escalon(campo, signo):
    nueva = dict(zip(V.CAMPOS, (100.0, 110.0, 90.0, 105.0, 1000.0, 400.0, 50, 20), strict=True))
    assert V.cabe(nueva, nueva) and V.cabe(nueva | {campo: nueva[campo] - signo}, nueva) == (campo != "btx" and campo != "buy_volume")
    assert not V.cabe(nueva | {campo: nueva[campo] + signo}, nueva)


# --------------------------------------------------------------------------------------------------- la bolsa enferma, o que frena
@pytest.mark.parametrize("estado,cabeceras,espera", [
    (418, {}, 1800), (429, {"Retry-After": "7200"}, 7200), (429, {"Retry-After": "60"}, 1800), (403, {}, 1800),
    (429, {"Retry-After": "manana"}, 1800), (418, {"Retry-After": "FECHA"}, 10_800), (429, {"Retry-After": "nan"}, 1800),
    (429, {"Retry-After": "1e12"}, 7 * 86_400)])
async def test_un_403_418_o_429_lo_para_todo_y_un_reinicio_no_lo_despierta(m, estado, cabeceras, espera):
    await m.tramo()
    await m.tramo(BTC)
    if cabeceras.get("Retry-After") == "FECHA":
        cabeceras = {"Retry-After": format_datetime(datetime.now(UTC) + timedelta(hours=3), usegmt=True)}
    m.bolsa.trampa = lambda *_: (estado, cabeceras, b"{}")
    await _nada(m)
    assert len(m.bolsa.pedidas) == 1 and str(estado) in m.v.cuenta.fallo
    m.bolsa.trampa = None
    for v in (m.v, m.otro(), m.otro()):
        assert await v.quedan_parada() == pytest.approx(espera, abs=30)
        assert (await v.pasada()).corregidas == 0
    assert len(m.bolsa.pedidas) == 1 and not m.v.esperas  # la parada no es culpa del minuto
    await m.v.late()
    f = await m.c.fetchrow("SELECT status, detail FROM pipeline_heartbeat")
    assert f["status"] == "ok" and "parada hasta" in f["detail"] and "pendientes=2" in f["detail"]
    m.v.parada_hasta = 0.0  # y cuando acaba, sigue donde estaba
    await m.c.execute("UPDATE external_api_rate_event SET ts = ts - make_interval(secs => $1::float8)", espera + 1)
    assert await m.v.quedan_parada() == 0 and (await m.v.pasada()).corregidas == 2


async def test_la_parada_que_la_bolsa_le_pidio_a_ratio_posiciones_tambien_es_suya(m, monkeypatch):
    await m.tramo()
    monkeypatch.setattr(V.ratio_posiciones, "_pausa_hasta", time.monotonic() + 100)
    assert (await m.v.pasada()).pendientes == 1 and not m.bolsa.pedidas


def _cuelga(_wfile) -> None:
    time.sleep(1.2)


def _gotea(wfile) -> None:
    for _ in range(12):
        wfile.write(b" ")
        wfile.flush()
        time.sleep(0.1)


@pytest.mark.parametrize("respuesta,dice", [
    ((500, {}, b"x"), "HTTP 500"), ((200, {"X-Largo": "9999"}, b'[{"a":1'), "RemoteProtocolError"), ((200, {}, b'[{"a":1'), "no es JSON"),
    ((200, {}, b"<html><body>mantenimiento</body></html>"), "no es JSON"), ((200, {}, b'{"code":-1,"msg":"x"}'), "no es una lista"),
    ((200, {}, _cuelga), "TimeoutError"), ((200, {}, _gotea), "TimeoutError"), ((200, {}, lambda w: w.write(b"[" + b" " * 3_000_000)), "bytes"),
    ((200, {}, b"[" * 100_000), "no es JSON"), ((302, {"Location": "OTRA"}, b""), "HTTP 302"), ((200, {"Content-Encoding": "gzip"}, b"x"), "comprimido"),
    ((200, {}, b'[{"a":1,"p":"NaN","q":"1","f":1,"l":1,"T":1,"m":true}]'), "otra forma"), ((200, {}, b'[{"a":1}]'), "otra forma"),
    ((200, {}, b'[{"a":1,"p":"1","q":"0","f":1,"l":1,"T":1,"m":true}]'), "otra forma"), ((200, {}, b"[7]"), "otra forma")])
async def test_la_bolsa_enferma_no_escribe_nada_y_se_acaba_la_red_de_la_pasada(m, monkeypatch, respuesta, dice):
    """Dos minutos por corregir y una sola peticion. En la pasada siguiente le toca al otro, y con la bolsa sana entran los dos."""
    monkeypatch.setattr(V, "PLAZO_S", 0.5)
    otra = B.Bolsa()
    try:
        verdad, _ = await m.tramo()
        await m.tramo(BTC)
        respuesta = (respuesta[0], {k: otra.url if v == "OTRA" else v for k, v in respuesta[1].items()}, respuesta[2])
        m.bolsa.trampa = lambda *_: respuesta
        antes = await B.velas_de(m.c)
        hecho = await m.v.pasada()
        assert dice in hecho.fallo and hecho.corregidas == 0 and [p["symbol"] for _, p in m.bolsa.pedidas] == ["BTCUSDT"], hecho
        await m.v.pasada()
        assert [p["symbol"] for _, p in m.bolsa.pedidas] == ["BTCUSDT", "ETHUSDT"]
        assert await B.velas_de(m.c) == antes and await m.marcas() == 0 and await m.v.quedan_parada() == 0 and not otra.pedidas
        m.bolsa.trampa = None
        m.ya()
        assert (await m.v.pasada()).corregidas == 2 and await m.vela() == verdad
    finally:
        otra.cierra()


async def test_un_400_es_de_ese_minuto_y_los_demas_siguen(m):
    await m.tramo()
    await m.tramo(BTC)
    m.bolsa.trampa = lambda ruta, p, n: (400, {}, b'{"code":-1130}') if p["symbol"] == "BTCUSDT" else None
    hecho = await m.v.pasada()
    assert (hecho.corregidas, hecho.sin_probar, hecho.fallo) == (1, 1, "") and m.v.esperas[BTC, T0].por == "HTTP 400"


async def test_velas_publicas_con_otra_forma_o_sin_ese_minuto(m):
    await m.tramo(oido={"segundos": 1})
    for cuerpo in (b'[[1,"1","1","1","1","5"]]', b'[["a"]]', b'[[0,"1","1","1","1",5.0]]', b'[[0,"1","1","1","1","-5"]]'):
        m.bolsa.trampa = lambda *_, cuerpo=cuerpo: (200, {}, cuerpo)
        assert "otra forma" in (await _nada(m)).fallo
    m.bolsa.trampa = lambda *_: (200, {}, b"[]")
    assert (await _nada(m)).sin_probar == 1 and "no da su vela" in m.v.esperas[ETH, T0].por


# ------------------------------------------------------------------------------------------------------------------ la cuota
async def test_de_una_en_una_con_su_pausa_y_sin_pasar_del_peso(m, monkeypatch):
    """Con la pausa a 0,1 s, el peso a 60 y la ventana a 1,5 s: nunca dos a la vez, ni mas de 3 peticiones de 20 en ninguna ventana, con dos
    procesos que comparten la cuenta."""
    monkeypatch.setattr(V, "PAUSA_S", 0.1)
    monkeypatch.setattr(V, "PESO_MAX", 60)
    monkeypatch.setattr(V, "VENTANA_S", 1.5)
    await m.tramo(n=7_500)
    hecho = await m.otro().pasada()
    horas = m.bolsa.horas
    assert hecho.corregidas == 1 and hecho.peso == 20 * len(horas) == 160
    assert all(b[0] >= a[1] and b[0] - a[0] >= 0.1 for a, b in zip(horas, horas[1:], strict=False))
    assert all(horas[i + 3][0] - horas[i][0] >= 1.4 for i in range(len(horas) - 3))
    assert (V.peso_velas(99), V.peso_velas(100), V.peso_velas(499), V.peso_velas(500), V.peso_velas(1000), V.peso_velas(1001)) == (1, 2, 2, 5, 5, 10)


def test_la_cuota_que_se_acordo():
    fuente = (RAIZ / "app/vela_contraste.py").read_text()
    assert re.search(r"^PESO_MAX, VENTANA_S = 300, 300\.0$", fuente, re.M) and re.search(r"^PAUSA_S = 2\.0$", fuente, re.M)
    assert re.search(r"^PLAZO_S = 10\.0$", fuente, re.M) and re.search(r"^PARADA_S, .* = 1800\.0,", fuente, re.M) and V.PESO_ORDENES == 20
    assert re.search(r'^BOLSA = "https://fapi\.binance\.com"$', fuente, re.M) and V.TOPE_BYTES == 2 * 1024 * 1024


async def test_dos_dias_de_atraso(m):
    """48 h con las capturas paradas: 2.880 minutos por moneda que nadie oyo, 4 de ellos cortos en las tres. Las peticiones y el peso, y cada
    vela sana, byte a byte."""
    ahora = datetime.now(UTC).replace(second=0, microsecond=0)
    primero, cortos = ahora - timedelta(hours=48) + 2 * MIN, {}
    for s in TRES:
        minutos = {}
        for i in range(2_872):
            t = primero + i * MIN
            minutos[t] = (100.0, 101.0, 99.0, 100.0, 7.0, 3.0, 9, 4)
            m.bolsa.velas.setdefault(B.PAR[s], {})[B.ms(t)] = "7.0"
        for t in (primero + k * MIN for k in (100, 900, 1700, 2500)):
            for d in (-1, 0, 1):
                minutos[t + d * MIN] = m.bolsa.opera(s, t + d * MIN, 400.0, n=300)
            cortos[s, t] = minutos[t]
            minutos[t] = B.de(B.pierde(m.suyas(s, t), 0.2))
        await m.c.executemany(B.VELA_SQL, [(t, s, "1min", *v) for t, v in minutos.items()])
    antes = await B.velas_de(m.c)
    hecho = await m.v.pasada()
    ya = await B.velas_de(m.c)
    assert hecho.corregidas == 12 and {k: ya[k[0], "1min", k[1]] for k in cortos} == cortos
    assert {k for k in antes if antes[k] != ya[k]} == {(s, "1min", t) for s, t in cortos}
    assert (hecho.peticiones, hecho.peso) == (6 + 12, 6 * 10 + 12 * 20) and hecho.peso == 300  # 18 peticiones: 36 s y una sola ventana


# -------------------------------------------------------------------------------------------------- otros escriben, o se para
async def _al_leer(monkeypatch, hace):
    """`hace()` justo despues de leer las ordenes y antes de escribir."""
    de_verdad = V.lee_minuto

    async def lee(*a):
        leido = await de_verdad(*a)
        await hace()
        return leido
    monkeypatch.setattr(V, "lee_minuto", lee)


async def test_el_proveedor_la_corrige_antes(m, monkeypatch):
    verdad, _ = await m.tramo()
    suya = (*verdad[:4], verdad[4] * 0.996, verdad[5], verdad[6] - 1, verdad[7])  # la suya, entera segun la vara: se queda la suya

    async def llega():
        await ohlcv.upsert(m.c, [(T0, ETH, "1min", *suya)])
    await _al_leer(monkeypatch, llega)
    assert (await m.v.pasada()).corregidas == 0 and await m.vela() == suya and await m.marcas() == 0
    assert (await m.v.pasada()).pendientes == 0 and not m.v.esperas


async def test_la_quitan_mientras_se_lee(m, monkeypatch):
    await m.tramo()
    await _al_leer(monkeypatch, lambda: m.c.execute("DELETE FROM ohlcv WHERE interval = '1min' AND ts = $1", T0))
    assert (await m.v.pasada()).corregidas == 0 and await m.marcas() == 0
    assert (ETH, "1min", T0) not in await B.velas_de(m.c)


async def test_dos_pasadas_a_la_vez(m):
    verdad, _ = await m.tramo()
    hechos = await asyncio.gather(m.v.pasada(), m.otro().pasada())
    assert sorted(h.corregidas for h in hechos) == [0, 1] and await m.vela() == verdad and await m.marcas() == 1


async def test_lo_que_puso_repone_velas_no_se_mira(m):
    _, corta = await m.tramo()
    await m.c.execute("INSERT INTO data_gap(feed,feed_class,exchange,market,symbol,granularity,start_ts,end_ts,evidence_type,detection_reason,"
                      "detection_source,status,resolved_at,recovered_at,resolution_reason) VALUES ('ohlcv_1min','event_stream','binance',"
                      "'perpetual',$1,'1min',$2,$3,'source_failure','x',$4,'recovered',now(),now(),'x')", ETH, T0 - 3 * MIN, T0 + MIN, V.FUENTE)
    assert (await m.v.pasada()).pendientes == 0 and await m.vela() == corta and not m.bolsa.pedidas


async def test_pierde_el_testigo_a_medias(m, monkeypatch):
    """Otro proceso toma la ingesta mientras se leen las ordenes: no escribe, ni la vela ni la marca, y la tarea se acaba."""
    _, corta = await m.tramo()
    monkeypatch.setattr(Settings, "pg_dsn", property(lambda _s: dsn_))
    dsn_ = await dsn_de(m.c)
    ajustes = Settings(API_KEY="x")
    mio = await db.acquire_service_lock(ajustes, "ingest", 0, 1)
    try:
        await _al_leer(monkeypatch, lambda: m.c.execute("UPDATE service_ownership SET generation = generation + 1"))
        v = m.otro(mio)
        with pytest.raises(db.ServiceOwnershipLost):
            await v.pasada_segura()
        assert await m.vela() == corta and await m.marcas() == 0
        with pytest.raises(db.ServiceOwnershipLost):
            await v.late()
        await V.despide(m.pool, mio)  # y no quita el latido del que manda ahora
        with pytest.raises(db.ServiceOwnershipLost):
            await v.limite.frena(10)
    finally:
        await mio.connection.close()


@pytest.mark.parametrize("donde", ["bajando", "escribiendo"])
async def test_se_para_a_medias(m, monkeypatch, donde):
    verdad, _ = await m.tramo()
    antes, llego = await B.velas_de(m.c), asyncio.Event()

    async def para(*_a, **_k):
        llego.set()
        await asyncio.sleep(60)
    with monkeypatch.context() as p:
        p.setattr(*(V, "lee_minuto", para) if donde == "bajando" else (V.ohlcv, "rollup_5m", para))
        tarea = asyncio.create_task(m.v.pasada())
        await asyncio.wait_for(llego.wait(), 10)
        tarea.cancel()
        with pytest.raises(asyncio.CancelledError):
            await tarea
    assert await B.velas_de(m.c) == antes and await m.marcas() == 0  # ni la marca sola ni la vela sin su marca
    assert (await m.otro().pasada()).corregidas == 1 and await m.vela() == verdad


async def test_con_la_tabla_ocupada_no_espera_y_vuelve_mas_tarde(m, monkeypatch):
    verdad, _ = await m.tramo()
    monkeypatch.setattr(V, "INTENTOS_ESCRIBE", 1)
    async with m.pool.acquire() as otra:
        async with otra.transaction():
            await otra.execute("LOCK TABLE ohlcv IN ROW EXCLUSIVE MODE")
            empieza = time.monotonic()
            assert (await m.v.pasada()).corregidas == 0 and time.monotonic() - empieza < 3
    assert "ocupada" in m.v.esperas[ETH, T0].por
    m.ya()
    assert (await m.v.pasada()).corregidas == 1 and await m.vela() == verdad


async def test_una_base_que_falla_no_sale_de_la_pasada_y_la_siguiente_corrige(m, monkeypatch):
    verdad, _ = await m.tramo()
    with monkeypatch.context() as p:
        p.setattr(V, "MIRAR_SQL", "SELECT 1/0")
        await m.v.pasada_segura()
        p.setattr(V, "CORREGIDAS_SQL", "SELECT 1/0")
        await m.v.late()
    assert m.v.cuenta.fallo == "InterfaceError"
    await m.v.pasada_segura()
    assert await m.vela() == verdad


# --------------------------------------------------------------------------------------------------------- la vela de 5 minutos
async def test_sin_sus_cinco_minutos_la_de_cinco_se_queda_como_estaba(m):
    verdad, _ = await m.tramo()
    cinco = T0.replace(minute=15)
    await m.c.execute("DELETE FROM ohlcv WHERE interval = '1min' AND ts = $1", cinco)
    antes = await m.vela(t=cinco, intervalo="5min")
    assert (await m.v.pasada()).corregidas == 1 and await m.vela() == verdad and await m.vela(t=cinco, intervalo="5min") == antes


async def test_la_de_cinco_que_ya_dice_mas_no_baja(m):
    """La puso repone_velas del fichero, con otro de sus minutos aun corto."""
    verdad, corta = await m.tramo()
    cinco = T0.replace(minute=15)
    await m.c.execute("UPDATE ohlcv SET volume = 9e6 WHERE interval = '5min' AND ts = $1", cinco)
    antes = await m.vela(t=cinco, intervalo="5min")
    assert (await m.v.pasada()).corregidas == 1 and await m.vela() == verdad and await m.vela(t=cinco, intervalo="5min") == antes
    assert await _deshace(m, await m.id_de(T0)) == "1|0|1"  # VEL3-N10: tampoco al deshacer, que la volvia a sumar con el minuto corto
    assert await m.vela() == corta and await m.vela(t=cinco, intervalo="5min") == antes


async def test_dos_minutos_del_mismo_tramo_y_las_de_4_horas_y_del_dia_quietas(m):
    await m.tramo()
    t = T0 + MIN
    await m.c.execute("UPDATE ohlcv SET volume = 1, buy_volume = 0, tx = 1, btx = 0 WHERE interval = '1min' AND ts = $1", t)
    grandes = {k: v for k, v in (await B.velas_de(m.c)).items() if k[1] in ("4hour", "daily")}
    assert grandes and (await m.v.pasada()).corregidas == 2
    ya = await B.velas_de(m.c)
    cinco = T0.replace(minute=15)
    assert ya[ETH, "5min", cinco] == pytest.approx(B.junta([ya[ETH, "1min", cinco + i * MIN] for i in range(5)]), abs=1e-6)
    assert {k: v for k, v in ya.items() if k[1] in ("4hour", "daily")} == grandes


# ------------------------------------------------------------------------------------------- deshacer, con lo que dice el manual
async def _marca_de_cinco(m, ini: datetime, fin: datetime) -> None:
    await m.c.execute("INSERT INTO data_gap(feed,feed_class,exchange,market,symbol,granularity,start_ts,end_ts,evidence_type,detection_reason,"
                      "detection_source,status,resolved_at,recovered_at,resolution_reason) VALUES ('ohlcv_5min','event_stream','binance',"
                      "'perpetual',$1,'5min',$2,$3,'source_failure','x',$4,'recovered',now(),now(),'x')", ETH, ini, fin, V.FUENTE)


async def test_la_de_cinco_que_puso_repone_velas_no_se_toca_ni_al_deshacer(m):
    """Ya esta entera. Sumada otra vez cambiaria en el ultimo decimal, y al deshacer el minuto se quedaria corta; con cualquiera de las dos,
    `coin-op repone-velas --deshace` de su lote se niega."""
    verdad, corta = await m.tramo()
    cinco = T0.replace(minute=15)
    await _marca_de_cinco(m, cinco - 10 * MIN, cinco + 5 * MIN)
    await m.c.execute("UPDATE ohlcv SET volume = volume * 0.9, buy_volume = buy_volume * 0.5 WHERE interval = '5min' AND ts = $1", cinco)  # que se note
    antes = await m.vela(t=cinco, intervalo="5min")
    assert (await m.v.pasada()).corregidas == 1 and await m.vela() == verdad and await m.vela(t=cinco, intervalo="5min") == antes
    deshace = next(b for b in re.findall(r"```sql\n(.*?)```", _manual(), re.S) if b.startswith("BEGIN"))
    await _psql(m.c, deshace, "-v", f"id={await m.c.fetchval('SELECT max(id) FROM data_gap')}")
    assert await m.vela() == corta and await m.vela(t=cinco, intervalo="5min") == antes


def _manual() -> str:
    return (RAIZ / "docs/OPERATIONS.md").read_text(encoding="utf-8").split("(VEL-3)\n", 1)[1].split("\n### ", 1)[0]


async def _deshace(m, uno: int, zona: str = "UTC") -> str:
    """La orden del manual, tal cual. Lo que contesta: velas de 1 minuto, velas de 5 y marcas que ha cambiado."""
    orden = next(b for b in re.findall(r"```sql\n(.*?)```", _manual(), re.S) if b.startswith("BEGIN"))
    return next((x for x in (await _psql(m.c, orden, "-v", f"id={uno}", zona=zona)).splitlines() if "|" in x), "")


async def _psql(c, orden: str, *mas: str, zona: str = "UTC") -> str:
    p = await asyncio.to_thread(subprocess.run, ["psql", "-X", "-At", "-v", "ON_ERROR_STOP=1", *mas, "-d", dsn()], input=orden, text=True,
                                capture_output=True, timeout=60, env={"PATH": "/usr/bin:/bin", "PGOPTIONS":
                                f"-c search_path={await c.fetchval('SELECT current_schema()')},public -c timezone={zona}"})
    assert p.returncode == 0, p.stderr
    return p.stdout


async def test_se_deshace_con_la_orden_del_manual_y_nadie_la_vuelve_a_cambiar(m):
    verdad, corta = await m.tramo()
    t = T0 + MIN
    await m.c.execute("UPDATE ohlcv SET volume = 1, buy_volume = 0, tx = 1, btx = 0 WHERE interval = '1min' AND ts = $1", t)
    await m.v.pasada()
    buena = await m.vela(t=t)
    lista, deshace, *_ = re.findall(r"```sql\n(.*?)```", _manual(), re.S)
    filas = [x.split("|") for x in (await _psql(m.c, lista)).splitlines()]
    assert [float(f[4]) for f in filas] == [buena[4], verdad[4]] and [float(f[3]) for f in filas] == [1.0, corta[4]]
    uno = await m.c.fetchval("SELECT id FROM data_gap WHERE start_ts = $1", T0)
    for _ in range(2):  # la segunda no hace nada
        await _psql(m.c, deshace, "-v", f"id={uno}")
        ya = await B.velas_de(m.c)
        cinco = T0.replace(minute=15)
        assert ya[ETH, "1min", T0] == corta and ya[ETH, "1min", t] == buena  # la otra del mismo tramo, no
        assert ya[ETH, "5min", cinco] == pytest.approx(B.junta([ya[ETH, "1min", cinco + i * MIN] for i in range(5)]), abs=1e-6)
    await ohlcv.upsert(m.c, [(T0, ETH, "1min", *verdad)])
    assert (await m.otro().pasada()).pendientes == 0 and await m.vela() == corta and await m.marcas() == 2
    await m.v.late()
    assert "corregidas_24h=1 " in await m.c.fetchval("SELECT detail FROM pipeline_heartbeat")


# VEL3-N10: deshacer solo toca lo que sigue siendo lo que puso la correccion
def _tramo() -> datetime:
    return T0.replace(minute=15)


@pytest.mark.parametrize("zona", ["UTC", "America/Mexico_City", "Asia/Kolkata"])
async def test_deshacer_dos_veces_no_pisa_lo_que_se_escribio_despues(m, zona):
    _, corta = await m.tramo()
    antes = await m.vela(t=_tramo(), intervalo="5min")
    await m.v.pasada()
    uno = await m.id_de(T0)
    assert await m.vela(t=_tramo(), intervalo="5min") != antes
    assert await _deshace(m, uno, zona) == "1|1|1"
    assert await m.vela() == corta and await m.vela(t=_tramo(), intervalo="5min") == antes  # las dos, byte a byte
    una, cinco = await m.pon(900.0), await m.pon(9000.0, _tramo(), "5min")
    assert await _deshace(m, uno, zona) == "0|0|0"
    assert await m.vela() == una and await m.vela(t=_tramo(), intervalo="5min") == cinco


async def test_si_otro_escribio_el_minuto_despues_no_se_deshace_nada(m):
    await m.tramo()
    await m.v.pasada()
    una, cinco = await m.pon(900.0), await m.vela(t=_tramo(), intervalo="5min")
    assert await _deshace(m, await m.id_de(T0)) == "0|0|0"
    assert await m.vela() == una and await m.vela(t=_tramo(), intervalo="5min") == cinco
    assert not await m.c.fetchval("SELECT recovery_metadata->'repone' ? 'deshecha' FROM data_gap WHERE id = $1", await m.id_de(T0))


@pytest.mark.parametrize("parte", [3.0, 1.001, 1.000001])
async def test_si_otro_escribio_la_de_cinco_despues_vuelve_el_minuto_y_ella_se_queda(m, parte):
    _, corta = await m.tramo()
    await m.v.pasada()
    await m.c.execute("UPDATE ohlcv SET volume = volume * $1 WHERE interval = '5min' AND ts = $2", parte, _tramo())
    cinco = await m.vela(t=_tramo(), intervalo="5min")
    assert await _deshace(m, await m.id_de(T0)) == "1|0|1"
    assert await m.vela() == corta and await m.vela(t=_tramo(), intervalo="5min") == cinco


async def _dos(m) -> tuple[datetime, dict]:
    """El segundo minuto corto del mismo tramo, y como estaba todo antes de corregir los dos."""
    await m.tramo()
    t = T0 + MIN
    await m.c.execute("UPDATE ohlcv SET volume = 1, buy_volume = 0, tx = 1, btx = 0 WHERE interval = '1min' AND ts = $1", t)
    await m.c.execute("DELETE FROM ohlcv WHERE interval = '5min' AND ts = $1", _tramo())
    await ohlcv.rollup_5m(m.c, [ETH], int(_tramo().timestamp()), int(_tramo().timestamp()) + 299, False)
    return t, await B.velas_de(m.c)


def _sumada(velas: dict) -> tuple:
    return pytest.approx(B.junta([velas[ETH, "1min", _tramo() + i * MIN] for i in range(5)]), abs=1e-6)


@pytest.mark.parametrize("orden", [(0, 1), (1, 0)])
async def test_dos_correcciones_del_mismo_tramo_se_deshacen_en_cualquier_orden(m, orden):
    t, antes = await _dos(m)
    assert (await m.v.pasada()).corregidas == 2
    con_las_dos, minutos = await B.velas_de(m.c), (T0, t)
    una, otra = (minutos[i] for i in orden)
    assert await _deshace(m, await m.id_de(una)) == "1|1|1"
    ya = await B.velas_de(m.c)
    assert ya[ETH, "1min", una] == antes[ETH, "1min", una] and ya[ETH, "1min", otra] == con_las_dos[ETH, "1min", otra]
    assert ya[ETH, "5min", _tramo()] == _sumada(ya) and antes[ETH, "5min", _tramo()][4] < ya[ETH, "5min", _tramo()][4] < con_las_dos[ETH, "5min", _tramo()][4]
    assert await _deshace(m, await m.id_de(una)) == "0|0|0" and await B.velas_de(m.c) == ya
    assert await _deshace(m, await m.id_de(otra)) == "1|1|1"
    assert await B.velas_de(m.c) == {**antes, (ETH, "5min", _tramo()): pytest.approx(antes[ETH, "5min", _tramo()], rel=1e-12)}


@pytest.mark.parametrize("orden", [(0, 1), (1, 0)])
async def test_la_de_cinco_que_ya_estaba_entera_no_baja_se_deshaga_cual_se_deshaga(m, orden):
    """Con los dos minutos corregidos la suma da justo lo que ya decia: la correccion la reescribe igual, y deshacer una no la puede dejar corta."""
    verdad, _ = await m.tramo()
    t = T0 + MIN
    buena = await m.vela(t=t)
    await ohlcv.repone(m.c, [(T0, ETH, "1min", *verdad)])
    await ohlcv.rollup_5m(m.c, [ETH], int(_tramo().timestamp()), int(_tramo().timestamp()) + 299, False)
    entera = await m.vela(t=_tramo(), intervalo="5min")
    for x, v in ((T0, verdad), (t, buena)):
        await ohlcv.repone(m.c, [(x, ETH, "1min", v[0], v[1], v[2], v[3], v[4] / 10, v[5] / 10, v[6] // 10, v[7] // 10)])
    assert (await m.v.pasada()).corregidas == 2 and await m.vela(t=_tramo(), intervalo="5min") == pytest.approx(entera, rel=1e-12)
    for i in orden:
        assert (await _deshace(m, await m.id_de((T0, t)[i]))).startswith("1|")
        assert await m.vela(t=_tramo(), intervalo="5min") == pytest.approx(entera, rel=1e-12)


async def test_otro_minuto_del_tramo_que_mejoro_el_proveedor_no_se_pierde_al_deshacer(m):
    _, corta = await m.tramo()
    await m.v.pasada()
    otro = _tramo() if _tramo() != T0 else _tramo() + MIN
    mejor = await m.pon((await m.vela(t=otro))[4] * 2, otro)
    await ohlcv.rollup_5m(m.c, [ETH], int(_tramo().timestamp()), int(_tramo().timestamp()) + 299, False)  # como cada pasada de la ingesta
    assert await _deshace(m, await m.id_de(T0)) == "1|1|1"
    ya = await B.velas_de(m.c)
    assert ya[ETH, "1min", T0] == corta and ya[ETH, "1min", otro] == mejor and ya[ETH, "5min", _tramo()] == _sumada(ya)


async def test_sin_vela_de_cinco_antes_se_queda_la_suma_con_el_minuto_de_antes(m):
    _, corta = await m.tramo()
    await m.c.execute("DELETE FROM ohlcv WHERE interval = '5min' AND ts = $1", _tramo())
    await m.v.pasada()
    assert await _deshace(m, await m.id_de(T0)) == "1|1|1"
    ya = await B.velas_de(m.c)
    assert ya[ETH, "1min", T0] == corta and ya[ETH, "5min", _tramo()] == _sumada(ya)


async def test_si_despues_de_deshacer_alguien_puso_lo_mismo_la_segunda_vez_no_lo_quita(m):
    """Lo que puso la correccion es lo que dice la bolsa: `coin-op repone-velas` puede escribir justo eso despues, y ya no es de la correccion."""
    await m.tramo()
    await m.v.pasada()
    puesta = await m.vela()
    uno = await m.id_de(T0)
    assert await _deshace(m, uno) == "1|1|1"
    await ohlcv.repone(m.c, [(T0, ETH, "1min", *puesta)])
    assert await _deshace(m, uno) == "0|0|0" and await m.vela() == puesta


async def test_la_de_cinco_vuelve_a_ser_la_de_antes_aunque_no_fuera_la_suma(m):
    """La de 5 podia ser mas vieja que sus minutos: se devuelve la que habia, no la suma."""
    await m.tramo()
    vieja = await m.pon((await m.vela(t=_tramo(), intervalo="5min"))[4] / 2, _tramo(), "5min")
    await m.v.pasada()
    assert (await m.vela(t=_tramo(), intervalo="5min"))[4] > vieja[4]
    assert await _deshace(m, await m.id_de(T0)) == "1|1|1" and await m.vela(t=_tramo(), intervalo="5min") == vieja


async def test_sumada_otra_vez_despues_no_baja_de_como_estaba_antes_de_corregir(m):
    """La de 5 estaba entera y su minuto no. Despues mejoro otro minuto y se volvio a sumar: sin el minuto corregido, la suma dice menos que al empezar."""
    verdad, corta = await m.tramo()
    entera = await m.pon((await m.vela(t=_tramo(), intervalo="5min"))[4] - corta[4] + verdad[4], _tramo(), "5min")
    await m.v.pasada()
    otro = _tramo() if _tramo() != T0 else _tramo() + MIN
    await m.pon((await m.vela(t=otro))[4] * 1.01, otro)
    await ohlcv.rollup_5m(m.c, [ETH], int(_tramo().timestamp()), int(_tramo().timestamp()) + 299, False)
    assert (await m.vela(t=_tramo(), intervalo="5min"))[4] > entera[4]
    assert await _deshace(m, await m.id_de(T0)) == "1|1|1"
    assert await m.vela() == corta and await m.vela(t=_tramo(), intervalo="5min") == entera


async def test_deshacer_no_vuelve_a_subir_la_de_cinco_que_otra_suma_ya_bajo(m):
    """VEL3-N11: decia 9.000.000 y la correccion la respeto; despues la ingesta la volvio a sumar. Deshacer la devolvia a 9.000.000."""
    _, corta = await m.tramo()
    await m.pon(9e6, _tramo(), "5min")
    await m.v.pasada()
    await ohlcv.rollup_5m(m.c, [ETH], int(_tramo().timestamp()), int(_tramo().timestamp()) + 299, False)
    assert await _deshace(m, await m.id_de(T0)) == "1|1|1"
    ya = await B.velas_de(m.c)
    assert ya[ETH, "1min", T0] == corta and ya[ETH, "5min", _tramo()] == _sumada(ya)


async def test_deshacer_una_no_se_lleva_de_la_de_cinco_lo_que_puso_la_otra(m):
    """VEL3-N12: la de 5 ya tenia entero uno de los dos minutos. Al deshacer ese volvia a la de antes de los dos, sin lo del otro, que sigue corregido.
    Ni la de antes ni la suma lo tienen todo: se queda, y lo dice."""
    t, _ = await _dos(m)
    corto = await m.vela(t=t)
    await ohlcv.repone(m.c, [(t, ETH, "1min", *B.de(m.suyas(ETH, t)))])
    await ohlcv.rollup_5m(m.c, [ETH], int(_tramo().timestamp()), int(_tramo().timestamp()) + 299, False)
    await ohlcv.repone(m.c, [(t, ETH, "1min", *corto)])
    assert (await m.v.pasada()).corregidas == 2
    con_las_dos = await m.vela(t=_tramo(), intervalo="5min")
    assert await _deshace(m, await m.id_de(t)) == "1|0|1"
    assert await m.vela(t=t) == corto and await m.vela(t=_tramo(), intervalo="5min") == con_las_dos


async def test_la_de_cinco_que_puso_repone_velas_despues_se_queda_aunque_diga_lo_mismo(m):
    await m.tramo()
    await m.v.pasada()
    cinco = await m.vela(t=_tramo(), intervalo="5min")
    await _marca_de_cinco(m, _tramo(), _tramo() + 5 * MIN)
    assert await _deshace(m, await m.id_de(T0)) == "1|0|1" and await m.vela(t=_tramo(), intervalo="5min") == cinco


async def test_se_apaga_y_se_enciende_con_las_ordenes_del_manual(m, monkeypatch):
    await m.tramo()
    monkeypatch.setattr(V, "PESO_MAX", 300)
    m.v = m.otro()
    *_, senales, cuota = re.findall(r"```sql\n(.*?)```", _manual(), re.S)
    assert (await _psql(m.c, senales)).strip() == "0"
    apaga, enciende = cuota.strip().splitlines()
    await _psql(m.c, apaga)
    assert (await m.v.pasada()).pendientes == 1 and not m.bolsa.pedidas and await m.v.quedan_parada() > 29 * 86_400
    await _psql(m.c, enciende)
    assert (await m.v.pasada()).corregidas == 1


async def test_apagarla_con_una_pasada_esperando_su_cuota_no_la_duerme_hasta_que_caduque(m, monkeypatch):
    """La espera de la cuota se media contra la fila que caduca: con la de apagar, 30 dias, y quitarla no despertaba a nadie hasta reiniciar."""
    monkeypatch.setattr(V, "PESO_MAX", 20)
    monkeypatch.setattr(V, "VENTANA_S", 0.5)
    v = m.otro()
    *_, cuota = re.findall(r"```sql\n(.*?)```", _manual(), re.S)
    apaga, enciende = cuota.strip().splitlines()
    await v.limite.acquire(20)
    espera = asyncio.create_task(v.limite.acquire(20))
    await asyncio.sleep(0.1)
    await _psql(m.c, apaga)
    await asyncio.sleep(1.2)
    assert not espera.done()
    await _psql(m.c, enciende)
    await asyncio.wait_for(espera, 5)


# -------------------------------------------------------------------------------------------------------------- el latido
async def test_el_latido_cuenta_las_de_24_horas_y_se_quita_al_parar(m):
    await m.tramo()
    await m.v.late()
    f = await m.c.fetchrow("SELECT service, status, detail FROM pipeline_heartbeat")
    assert tuple(f) == ("ingest:velas", "ok", "corregidas_24h=0 pendientes=0 sin_probar=0 contradicen=0 ultima_pasada=ninguna")
    await m.v.pasada()
    await m.v.late()
    assert re.fullmatch(r"corregidas_24h=1 pendientes=0 sin_probar=0 contradicen=0 ultima_pasada=\d\d:\d\dZ peticiones=1 peso=20",
                        await m.c.fetchval("SELECT detail FROM pipeline_heartbeat"))
    await m.c.execute("UPDATE data_gap SET detected_at = now() - interval '24 hours 1 second'")
    await m.v.late()
    assert "corregidas_24h=0" in await m.c.fetchval("SELECT detail FROM pipeline_heartbeat")
    assert db.heartbeat_max_age(V.LATIDO, db.healthz_required_max_ages()) > 2 * V.LATIDO_CADA_S + 60 and V.LATIDO not in db.healthz_required_max_ages()
    await V.despide(m.pool, None)
    assert await m.c.fetchval("SELECT count(*) FROM pipeline_heartbeat") == 0
