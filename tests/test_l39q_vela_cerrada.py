"""L39-Q · una vela de 4hour o daily recien cerrada, a medias, en los tres sitios que faltaban (L39P-N1, N2 y N3).

El banco es el de test_l39p_vela_definitiva.py (los minutos llegan 5 s despues de cerrar), con la pasada de VERDAD
(daily_agg.cycle: solo se callan los calculos que no son velas) contra un proveedor de mentira:
  bien · callado (no contesta) · incoherente (la que acaba de cerrar, mal; las demas, bien) · tarde (una hora por detras) ·
  parado (`daily` cuatro dias sin correr, mas que la ventana de la diaria).
La verdad se construye con los minutos. Con L39Q_CADA_MINUTO=1 se mira cada minuto desde el cierre hasta tres horas despues;
sin ella, los que rodean a cada pasada.
"""

from __future__ import annotations

import logging
import os
from contextlib import asynccontextmanager
from datetime import datetime, timedelta
from functools import lru_cache

import pytest
import test_l39p_vela_definitiva as p39
from test_l39p_vela_definitiva import (  # noqa: F401
    BTC,
    CIERRE,
    DIA,
    DUR,
    MEDIANOCHE,
    PERPS,
    SPOT,
    D,
    H,
    M,
    S,
    _deshace,
    c,
)

from app import daily_agg, scalp_logic
from app.bot import sesgo as ses
from app.datos import ohlcv as datos
from app.entradas.insumos import barras

COLUMNAS = "open,high,low,close,volume,buy_volume"
CAMPOS = ("o", "h", "l", "c", "v", "bv")
IV = ("4hour", "daily")
DONDE = {"4hour": CIERRE, "daily": MEDIANOCHE}


class Proveedor:
    """`sabe` va `retraso` por detras del reloj. `mal`: marcas que da incoherentes."""

    def __init__(self) -> None:
        self.ahora = DIA
        self.modo, self.retraso = "bien", timedelta(0)
        self.mal: set[datetime] = set()

    async def history(self, _ruta, simbolos, *, interval, start_ts, end_ts):
        if self.modo == "callado":
            raise RuntimeError("el proveedor no contesta")
        sabe, dur = self.ahora - self.retraso, DUR[interval]
        ts = DIA + -(-(datetime.fromtimestamp(start_ts, DIA.tzinfo) - DIA) // dur) * dur
        sale = {s: [_historia()[s, interval, DIA - i * dur] for i in range((DIA - ts) // dur, 0, -1)] for s in simbolos}
        ts = max(ts, DIA)
        while ts <= sabe:
            for s in simbolos:
                v = dict(p39._agrega(s, ts, min(sabe, ts + dur)))
                if ts in self.mal:
                    v["h"] = v["l"] / 2
                sale[s].append(v)
            ts += dur
        return sale


@lru_cache(None)
def _historia() -> dict:
    return {(s, iv, ts): dict(zip(("o", "h", "l", "c", "v", "bv", "tx", "btx"), v, strict=True), t=ts.timestamp())
            for ts, s, iv, *v in p39._historia()}


class Banco:
    def __init__(self, conn, monkeypatch) -> None:
        self.c, self.mp, self.prov, self.hasta, self.ahora = conn, monkeypatch, Proveedor(), DIA, DIA

        async def nada(*_a, **_k):
            return 0

        async def barrido(*_a, **_k):
            return dict.fromkeys(("ventanas", "omitidas", "recuperadas"), 0)

        for f in ("backfill", "persist_verdicts", "fotos_distintas_del_cierre", "materialize_daily_verdict_outcomes",
                  "refresh_baselines", "rollup_open_interest_daily", "rollup_ohlcv_5m", "heartbeat"):
            monkeypatch.setattr(daily_agg, f, nada)
        monkeypatch.setattr(daily_agg, "barrido_cadencia_persistido", barrido)
        monkeypatch.setattr(daily_agg.asyncio, "sleep", nada)

    async def reloj(self, ahora: datetime, minutos: bool = True) -> None:
        """El reloj, y los minutos que ya han llegado (con sus de 5min)."""
        self.ahora = self.prov.ahora = ahora
        p39._reloj(self.mp, ahora)
        self.mp.setattr(daily_agg, "datetime", scalp_logic.datetime)
        llega = DIA + (ahora - 5 * S - DIA) // M * M
        if minutos and llega > self.hasta:
            n, k = int((self.hasta - DIA) // M), int((llega - DIA) // M)
            await datos.upsert(self.c, [_fila(s, "1min", DIA + i * M, p39._minuto(s, DIA + i * M)) for i in range(n, k) for s in PERPS])
            await datos.rollup_5m(self.c, list(PERPS), int((self.hasta - 5 * M).timestamp()), int(ahora.timestamp()), False)
            self.hasta = llega

    async def pasada(self) -> None:
        conn = self.c

        class Pool:
            @asynccontextmanager
            async def acquire(self):
                yield conn

        await daily_agg.cycle(Pool(), self.prov, None, aplicar_retencion=False)

    async def hasta_el(self, cuando: datetime) -> None:
        """El tiempo pasa: las pasadas de hh:00:45 hasta entonces, cada una con sus minutos."""
        desde, h = self.ahora, DIA + (self.ahora - DIA) // H * H
        while h + 45 * S <= cuando:
            if h + 45 * S > desde:
                await self.reloj(h + 45 * S)
                await self.pasada()
            h += H
        await self.reloj(cuando)

    async def guardada(self, simbolo: str, intervalo: str, ts: datetime):
        f = await self.c.fetchrow(f"SELECT {COLUMNAS} FROM ohlcv WHERE symbol=$1 AND interval=$2 AND ts=$3", simbolo, intervalo, ts)
        return tuple(f) if f else None

    async def servidas(self, simbolo: str, intervalo: str, n: int = 6) -> dict:
        """{marca: vela} de las n ultimas que las lectoras dan por cerradas ahora."""
        fs = await self.c.fetch(f"SELECT ts,{COLUMNAS} FROM {datos.tabla_finales('$1', intervalo, '$2')}"
                                " WHERE ts + $3::interval <= $2 ORDER BY ts DESC LIMIT $4", simbolo, self.ahora, DUR[intervalo], n)
        assert len({f["ts"] for f in fs}) == len(fs)
        return {f["ts"]: tuple(f)[1:] for f in fs}


def _fila(simbolo: str, intervalo: str, ts: datetime, v: dict) -> tuple:
    return (ts, simbolo, intervalo, *(v[k] for k in CAMPOS), 10, 5)


def _verdad(simbolo: str, intervalo: str, ts: datetime) -> tuple:
    v = p39._verdad(simbolo, intervalo, ts)
    return tuple(v[k] for k in CAMPOS)


def _ultima_cerrada(intervalo: str, ahora: datetime) -> datetime:
    return DIA + (ahora - DIA) // DUR[intervalo] * DUR[intervalo] - DUR[intervalo]


@pytest.fixture
async def b(c, monkeypatch):  # noqa: F811
    await c.execute("DELETE FROM ohlcv")
    await datos.upsert(c, list(p39._historia()))
    return Banco(c, monkeypatch)


async def _dice_el_sesgo(b: Banco, latido: datetime, corto: bool = False) -> str:
    """Lo que hace Bot.texto_sesgo, con el reloj del banco."""
    ahora = int(b.ahora.timestamp())
    sql = ses.SQL.replace("now()", f"'{b.ahora.isoformat()}'::timestamptz")
    filas = await b.c.fetch(sql, list(PERPS), ahora - 90 * 86400, ahora - 3 * 86400)
    return ses.texto([tuple(f) for f in filas], int(latido.timestamp()), ahora, corto=corto)


# ------------------------------------------------------------------------------- el cierre simulado, con las cinco lectoras
CASOS = ("bien", "callado", "incoherente", "tarde", "parado")
MINUTOS = range(181) if os.environ.get("L39Q_CADA_MINUTO") else (0, 1, 14, 15, 60, 61, 121, 180)


async def _responde(b: Banco):
    return (await scalp_logic.level_breakout(b.c, BTC, 45500, True), await scalp_logic.zone_analysis(b.c, BTC, 45000, 46000, 60),
            await scalp_logic.market_memory(b.c, BTC))


@pytest.mark.parametrize("caso", CASOS)
@pytest.mark.parametrize("intervalo", IV)
async def test_el_cierre_visto_por_todas(b, intervalo, caso):
    cierre = DONDE[intervalo]
    if caso == "parado":
        await b.hasta_el(cierre - H + 45 * S)  # la ultima antes de pararse
        latido, cierre = b.ahora, cierre + 4 * D
        await b.reloj(cierre - S)
    else:
        await b.hasta_el(cierre - S)
        latido = cierre - H + 45 * S
    b.prov.modo = "callado" if caso == "callado" else "bien"
    b.prov.mal = {cierre - DUR[iv] for iv in IV} if caso == "incoherente" else set()
    b.prov.retraso = H if caso == "tarde" else timedelta(0)
    for m in MINUTOS:
        ahora = cierre + m * M + 31 * S
        await b.hasta_el(ahora)
        if ahora >= cierre + 45 * S:
            latido = cierre + (ahora - 45 * S - cierre) // H * H + 45 * S  # siempre ok, tambien con el proveedor callado
        for iv in IV:
            corte = DIA + (ahora - DIA) // (15 * M) * 15 * M  # el de las entradas: la ultima vela de 15 min cerrada
            for s in PERPS:
                e = (await barras(b.c, s, iv, int(DUR[iv] / M), corte, 3))[-1]
                assert (e["high"], e["low"], e["close"], e["volume"]) == _verdad(s, iv, _ultima_cerrada(iv, corte))[1:5], (iv, s, m)
                servidas = await b.servidas(s, iv)
                assert _ultima_cerrada(iv, ahora) in servidas, (iv, s, m)
                for ts, vela in servidas.items():
                    assert ts < DIA or vela == _verdad(s, iv, ts), (iv, s, m, ts)
        # ruptura, zona y memoria: lo mismo que con todas las velas de verdad guardadas
        responde = await _responde(b)
        async with _deshace(b.c):
            for iv in IV:
                n = (ahora - DIA) // DUR[iv]
                await datos.upsert(b.c, [_fila(s, iv, DIA + i * DUR[iv], p39._agrega(s, DIA + i * DUR[iv], min(ahora, DIA + (i + 1) * DUR[iv])))
                                         for i in range(n + 1) for s in PERPS])
            assert responde == await _responde(b), m
        for corto in (False, True):  # /entrada y el parte diario
            for s, ln in zip(PERPS, (await _dice_el_sesgo(b, latido, corto)).splitlines()[1:], strict=True):
                _mira_el_sesgo(s, ln, ahora, latido, corto, caso)


def _mira_el_sesgo(s: str, ln: str, ahora: datetime, latido: datetime, corto: bool, caso: str) -> None:
    """La cifra que dice es siempre la de la vela que nombra, entera; con el proveedor bien, ni una palabra mas."""
    def z(t):
        return ses.hm(int(t.timestamp()))

    for iv in IV[1:] if corto else IV:
        toca = _ultima_cerrada(iv, ahora)
        nombrada = None
        for ts in (toca - i * DUR[iv] for i in range(12)):
            pre = f": diario del {z(ts)[:5]} (cerro {z(ts + DUR[iv])}) " if iv == "daily" else f"4 h: ultima cerrada {z(ts + DUR[iv])}, "
            if pre in ln:
                nombrada = ts
                assert ts < DIA or f"{pre}{p39._verdad(s, iv, ts)['c']:.6g}" in ln, ln
                break
        ya = min(ahora, latido - timedelta(seconds=ses.MARGEN_S)) >= toca + DUR[iv]
        falta = f" · falta la vela {'diaria' if iv == 'daily' else 'de 4 h'} desde el "
        if caso == "parado" and nombrada is None:
            assert "sin dato desde" in ln or "4 h: sin vela cerrada" in ln or falta in ln, ln
        elif caso in ("bien", "incoherente"):
            assert nombrada == (toca if ya else toca - DUR[iv]) and falta not in ln, ln
        elif caso != "parado":
            assert nombrada in (toca, toca - DUR[iv]), ln
            assert (falta in ln) is (ya and nombrada != toca), ln
            assert falta not in ln or f"{falta}{z(toca + DUR[iv])}: aun no hay una completa" in ln, ln
    assert not corto or "4 h" not in ln


# ------------------------------------------------------------------------------------- N3, una a una: que queda GUARDADO
@pytest.mark.parametrize("intervalo", IV)
async def test_n3_la_que_cierra_llega_incoherente_y_la_siguiente_bien(b, caplog, intervalo):
    cierre = DONDE[intervalo]
    ts = cierre - DUR[intervalo]
    await b.hasta_el(cierre - S)
    b.prov.mal = {ts}
    assert (await b.guardada(BTC, intervalo, ts))[4] < _verdad(BTC, intervalo, ts)[4]
    with caplog.at_level(logging.WARNING, logger="app.daily_agg"):
        await b.hasta_el(cierre + 2 * M)
    for s in PERPS + SPOT:
        assert await b.guardada(s, intervalo, cierre) is not None  # la siguiente si entro
        # del spot no tenemos minutos: ausente, que es verdad; a medias, no
        assert await b.guardada(s, intervalo, ts) == (_verdad(s, intervalo, ts) if s in PERPS else None)
        aviso = "vela_rehecha_con_nuestros_minutos" if s in PERPS else "vela_a_medias_quitada_sin_nuestros_minutos"
        assert f"{aviso} interval={intervalo} symbol={s} ts={ts.isoformat()}" in caplog.text
    b.prov.mal = set()  # y cuando el proveedor la da bien, manda la suya
    await b.hasta_el(cierre + H + 2 * M)
    for s in PERPS + SPOT:
        assert await b.guardada(s, intervalo, ts) == _verdad(s, intervalo, ts)


@pytest.mark.parametrize(("intervalo", "minutos"), [
    ("daily", "todos"), ("daily", "falta_uno_de_5min"), ("daily", "falta_el_ultimo"), ("daily", "falta_uno_de_en_medio"),
    ("4hour", "todos"), ("4hour", "falta_el_ultimo")])
async def test_n3_daily_parado_mas_que_su_ventana(b, intervalo, minutos):
    """5 dias la diaria (su ventana es de 3) y 9 la de 4 h (7). Con nuestros minutos no queda ni a medias ni hueco."""
    await b.hasta_el(MEDIANOCHE + 3 * H - S)  # la ultima pasada, a las 02:00:45: la de MEDIANOCHE en curso en los dos
    ts, fin = MEDIANOCHE, MEDIANOCHE + DUR[intervalo]
    vuelve = MEDIANOCHE + (5 if intervalo == "daily" else 9) * D + 13 * M
    await b.reloj(vuelve)
    if minutos != "todos":
        cual = ts + H if minutos == "falta_uno_de_en_medio" else fin - 5 * M
        await b.c.execute("DELETE FROM ohlcv WHERE interval = ANY($2::text[]) AND ts=$1", cual,
                          ["5min"] if minutos == "falta_uno_de_5min" else ["5min", "1min"])
    completa = minutos in ("todos", "falta_uno_de_5min")
    antes = await b.servidas(BTC, intervalo, 60)
    await b.pasada()
    assert await b.guardada(BTC, intervalo, ts) == (_verdad(BTC, intervalo, ts) if completa else None)
    despues = await b.servidas(BTC, intervalo, 60)
    assert antes == despues  # volver no cambia lo que se servia mientras estaba parado
    esperadas = [DIA + i * DUR[intervalo] for i in range((vuelve - DIA) // DUR[intervalo])]
    assert sorted(t for t in despues if t >= DIA) == [t for t in esperadas if completa or t != ts]
    assert all(despues[t] == _verdad(BTC, intervalo, t) for t in despues if t >= DIA)
    assert await b.guardada(SPOT[0], intervalo, ts) is None  # del spot no hay minutos


@pytest.mark.parametrize("intervalo", IV)
@pytest.mark.parametrize("le_falta", [M, 5 * M, 59 * M])
async def test_n3_un_relleno_a_mano_pedido_antes_del_cierre_y_escrito_despues(b, intervalo, le_falta):
    """VEL-1: el upsert ya no cambia una vela por otra con menos volumen; la mala se planta con repone(), como quedo guardada entonces."""
    cierre = DONDE[intervalo]
    ts = cierre - DUR[intervalo]
    await b.hasta_el(cierre + 2 * M)
    mala = p39._agrega(BTC, ts, cierre - le_falta)
    assert mala["c"] != _verdad(BTC, intervalo, ts)[3]
    await datos.repone(b.c, [_fila(BTC, intervalo, ts, mala)])
    assert await b.guardada(BTC, intervalo, cierre) is not None  # detras ya hay otra
    assert (await b.servidas(BTC, intervalo))[ts] == _verdad(BTC, intervalo, ts)
    async with _deshace(b.c):  # con el minuto y sin su tramo de 5min se prueba igual; sin ninguno, vale si lo demas nuestro cabe
        await b.c.execute("DELETE FROM ohlcv WHERE interval='5min' AND ts = $1", cierre - 5 * M)
        assert (await b.servidas(BTC, intervalo))[ts] == _verdad(BTC, intervalo, ts)
        await datos.upsert(b.c, [_fila(BTC, intervalo, ts, p39._verdad(BTC, intervalo, ts))])
        assert (await b.servidas(BTC, intervalo))[ts] == _verdad(BTC, intervalo, ts)
        await b.c.execute("DELETE FROM ohlcv WHERE interval='1min' AND ts = $1", cierre - M)
        assert (await b.servidas(BTC, intervalo))[ts] == _verdad(BTC, intervalo, ts)  # la buena no falta porque nos falte a nosotros
        if intervalo == "4hour" and le_falta == 59 * M:  # a la de a medias le falta volumen: ni se sirve ni hay con que rehacerla
            await datos.repone(b.c, [_fila(BTC, intervalo, ts, mala)])
            assert ts not in await b.servidas(BTC, intervalo)
    b.prov.modo = "callado"  # el proveedor callado: la pasada la arregla con nuestros minutos
    await b.hasta_el(cierre + H + 2 * M)
    assert await b.guardada(BTC, intervalo, ts) == _verdad(BTC, intervalo, ts)


@pytest.mark.parametrize("intervalo", IV)
async def test_n3_a_medias_con_el_mismo_cierre_la_caza_la_pasada(b, intervalo):
    """La lectora mira un tramo de 5 min: si el precio volvio justo al mismo sitio no ve que falta volumen. La pasada, si."""
    cierre = DONDE[intervalo]
    ts = cierre - DUR[intervalo]
    await b.hasta_el(cierre + 2 * M)
    entera = o, h, lo, cl, v, bv = _verdad(BTC, intervalo, ts)
    b.prov.modo = "callado"
    # si el maximo o el minimo del ultimo tramo no caben en ella, tambien lo ve la lectora
    alto, bajo = await b.c.fetchrow("SELECT high, low FROM ohlcv WHERE symbol=$1 AND interval='5min' AND ts=$2", BTC, cierre - 5 * M)
    for rara in ((cl, alto - 0.1, lo, cl, v, bv), (cl, h, bajo + 0.1, cl, v, bv)):
        await datos.repone(b.c, [(ts, BTC, intervalo, *rara, 10, 5)])
        assert (await b.servidas(BTC, intervalo))[ts] == entera
    # el volumen del proveedor se aparta del nuestro hasta un 4,2 %: hasta el 5 % es suyo
    for parte, la_rehace in ((0.96, False), (0.9501, False), (0.9499, True)):
        rara = (o, h, lo, cl, v * parte, bv * parte)
        await datos.repone(b.c, [(ts, BTC, intervalo, *rara, 10, 5)])
        await b.pasada()
        assert await b.guardada(BTC, intervalo, ts) == (entera if la_rehace else rara), parte
    for rara in ((o, h - 1, lo, cl, v, bv), (o, h, lo + 1, cl, v, bv)):
        await datos.repone(b.c, [(ts, BTC, intervalo, *rara, 10, 5)])
        await b.pasada()
        assert await b.guardada(BTC, intervalo, ts) == entera


async def test_n3_con_el_proveedor_bien_la_pasada_no_asienta_nada(b, caplog):
    await b.hasta_el(CIERRE + 5 * H)
    await b.pasada()
    antes = await b.c.fetch("SELECT * FROM ohlcv ORDER BY symbol, interval, ts")
    await b.pasada()  # repetida: lo mismo
    assert antes == await b.c.fetch("SELECT * FROM ohlcv ORDER BY symbol, interval, ts")
    assert "vela_" not in caplog.text


async def test_n3_callado_no_escribe_y_con_los_minutos_tarde_se_asienta_en_cuanto_llegan(b):
    ts = CIERRE - 4 * H
    await b.hasta_el(CIERRE - 10 * M)
    a_medias = await b.guardada(BTC, "4hour", ts)
    b.prov.modo = "callado"
    await b.reloj(CIERRE + 45 * S, minutos=False)
    await b.pasada()
    assert await b.guardada(BTC, "4hour", ts) == a_medias  # nada detras: la regla de la ultima la calla
    assert ts not in await b.servidas(BTC, "4hour")
    b.prov.modo, b.prov.mal = "bien", {ts}
    await b.pasada()
    assert await b.guardada(BTC, "4hour", ts) is None and ts not in await b.servidas(BTC, "4hour")
    await b.reloj(CIERRE + 30 * M)
    assert (await b.servidas(BTC, "4hour"))[ts] == _verdad(BTC, "4hour", ts)
    await b.hasta_el(CIERRE + H + 2 * M)
    assert await b.guardada(BTC, "4hour", ts) == _verdad(BTC, "4hour", ts)


async def test_n3_todo_o_nada_si_la_pasada_se_corta_en_medio(b, monkeypatch):
    """Reinicio en medio: nada queda escrito y la siguiente pasada deja lo mismo que si no se hubiera cortado."""
    ts = CIERRE - 4 * H
    await b.hasta_el(CIERRE - S)
    b.prov.mal = {ts}
    await b.reloj(CIERRE + 45 * S)
    antes = await b.c.fetch("SELECT * FROM ohlcv ORDER BY symbol, interval, ts")

    async def se_cae(*_a, **_k):
        raise ConnectionResetError("reinicio")

    with monkeypatch.context() as m:
        m.setattr(daily_agg, "asienta", se_cae)
        with pytest.raises(ConnectionResetError):
            await b.pasada()
    assert antes == await b.c.fetch("SELECT * FROM ohlcv ORDER BY symbol, interval, ts")
    assert (await b.servidas(BTC, "4hour"))[ts] == _verdad(BTC, "4hour", ts)
    await b.pasada()
    assert await b.guardada(BTC, "4hour", ts) == _verdad(BTC, "4hour", ts)


@pytest.mark.parametrize("intervalo", IV)
async def test_con_todo_entero_la_regla_sirve_lo_guardado_tal_cual(b, intervalo):
    await b.hasta_el(CIERRE + 2 * M)
    columnas = "symbol,interval,ts,open,high,low,close,volume,buy_volume,delta"
    for s in PERPS + SPOT:
        todas = await b.c.fetch(f"SELECT {columnas} FROM ohlcv WHERE symbol=$1 AND interval=$2 ORDER BY ts", s, intervalo)
        for corte in (CIERRE + 2 * M, CIERRE, CIERRE - S, MEDIANOCHE, MEDIANOCHE - 9 * D):
            assert todas == await b.c.fetch(
                f"SELECT {columnas} FROM {datos.tabla_finales('$1', intervalo, '$2')} ORDER BY ts", s, corte)


# ------------------------------------------------------------------------------------------------------------- N2 y N1
async def test_n2_dos_pasadas_fallidas_con_el_latido_diciendo_ok(b):
    """El caso del informe: a la hora y pico del cierre daba la vela a medias por cerrada."""
    await b.hasta_el(MEDIANOCHE - S)
    b.prov.modo = "callado"
    await b.hasta_el(MEDIANOCHE + H + 2 * M)
    latido = MEDIANOCHE + H + 60 * S  # ok, y posterior al cierre en mas de MARGEN_S
    assert (await b.guardada(BTC, "daily", DIA))[3] != _verdad(BTC, "daily", DIA)[3]
    for corto in (False, True):
        ln = (await _dice_el_sesgo(b, latido, corto)).splitlines()[1]
        assert ln.startswith("BTC: diario del 12-20 (cerro 12-21 00:00Z) ")
        assert ln.count(" · falta la vela diaria desde el 12-22 00:00Z: aun no hay una completa") == 1
    b.prov.modo = "bien"  # y en cuanto el proveedor vuelve, la nombra y calla
    await b.hasta_el(MEDIANOCHE + 2 * H + 2 * M)
    ln = (await _dice_el_sesgo(b, MEDIANOCHE + 2 * H + 60 * S)).splitlines()[1]
    assert ln.startswith(f"BTC: diario del 12-21 (cerro 12-22 00:00Z) {_verdad(BTC, 'daily', DIA)[3]:.6g} ") and "falta la vela" not in ln


@pytest.mark.parametrize(("latido", "ahora", "dice"), [
    (3660, 3720, True), (900, 3600, True), (899, 3600, False),  # la segunda pasada, y el borde de MARGEN_S
    (None, 7199, False), (None, 7200, True), (-3540, 7199, False), (-3540, 7200, True)])  # sin latido: a las dos horas
def test_n2_el_borde_de_cuando_se_dice(latido, ahora, dice):
    t0 = int(MEDIANOCHE.timestamp())
    velas = [(t0 - 2 * 86400, 1.0, 1.0, 1.0)]  # cerro un dia antes de t0; la que falta cerro en t0
    assert bool(ses.falta(velas, "daily", None if latido is None else t0 + latido, t0 + ahora)) is dice
    assert ses.falta([], "daily", t0, t0) == ""


@pytest.mark.parametrize("intervalo", IV)
@pytest.mark.parametrize("pasada", ["sin_hacer", "fallida", "hecha"])
async def test_n1_las_entradas_leen_la_entera_o_ninguna(b, intervalo, pasada):
    cierre, dura = DONDE[intervalo], int(DUR[intervalo] / M)
    await b.hasta_el(cierre - S)
    b.prov.modo = "callado" if pasada == "fallida" else "bien"
    await (b.reloj if pasada == "sin_hacer" else b.hasta_el)(cierre + 15 * M + 20 * S)
    e = (await barras(b.c, BTC, intervalo, dura, cierre, 5))[-1]
    assert (e["high"], e["low"], e["close"], e["volume"]) == _verdad(BTC, intervalo, cierre - DUR[intervalo])[1:5]
    # sin nuestro ultimo minuto: la del proveedor si la dio despues del cierre; si no, falta, y las demas son las mismas
    await b.c.execute("DELETE FROM ohlcv WHERE interval IN ('5min','1min') AND ts=$1", cierre - 5 * M)
    await b.c.execute("DELETE FROM ohlcv WHERE interval='1min' AND ts=$1", cierre - M)
    sin = await barras(b.c, BTC, intervalo, dura, cierre, 5)
    assert sin[-1] == e if pasada == "hecha" else sin == await barras(b.c, BTC, intervalo, dura, cierre - S, 5)


def test_n1_codigo_json_guarda_todas_las_versiones():
    """Una version que se pierde deja las entradas en `sin_reglamento`."""
    from app.entradas import codigo as C
    from app.entradas import motor as E
    v = C.registradas()
    assert list(v) == [f"entradas-motor-{i}" for i in range(1, 8)] and E.CODIGO_VERSION == "entradas-motor-7"
    assert v["entradas-motor-6"] == "16536324be5b81e351aa97cf29befea6b45a4d056bcdd87d6d92c1bae8e2e188"
