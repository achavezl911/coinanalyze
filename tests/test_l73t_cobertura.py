"""L73-T (L73S-N5) · Un segundo con el libro mas de 10 s por detras de la bolsa no es un segundo cubierto. La foto se guarda igual, con su
hora; lo que baja es libro_cobertura, y el minuto se declara con su motivo.

Los mensajes entran por procesa(), como en el colector, y el minuto sale por vuelca() a la base."""

from __future__ import annotations

import json
import os
import re
import uuid
from datetime import UTC, datetime
from importlib.util import module_from_spec, spec_from_loader
from pathlib import Path

import asyncpg
import pytest

from app import libro as lb

ROOT = Path(__file__).resolve().parents[1]
SALUD = {"caidas": {}, "mal_formados": {}, "avisos": 0, "avisos_fallidos": 0}
PAR = {"BTC": "BTCUSDT", "ETH": "ETHUSDT", "SOL": "SOLUSDT"}


class Conn:
    """Lo que escribe_minuto manda a la base, y nada mas."""

    def __init__(self) -> None:
        self.fotos, self.cobertura, self.huecos = [], {}, []

    def acquire(self):
        return self

    transaction = acquire

    async def __aenter__(self):
        return self

    async def __aexit__(self, *_a):
        return False

    async def executemany(self, _sql, filas):
        self.fotos += filas

    async def fetchval(self, _sql, *_a):  # CAP-9: que transaccion es; aqui todas confirman
        return None

    async def execute(self, sql, *a):
        if "INSERT INTO libro_cobertura" in sql:
            for ts, venue, activo, *resto in zip(*a, strict=True):
                self.cobertura[venue, activo, int(ts.timestamp()) - M] = tuple(resto)
        elif "data_gap" in sql:
            self.huecos.append(a)


M = 1_798_000_020 // 60 * 60


class Mundo:
    """Los tres libros de bybit_linear leyendo lo que se le diga, y el fotografo y el escritor de cada minuto."""

    def __init__(self, inicio: float | None = None) -> None:
        self.libros = {a: lb.Libro("bybit_linear", a) for a in lb.ACTIVOS}
        self.inicio = M - 120.0 if inicio is None else inicio
        self.alm = lb.Almacen(self.inicio)
        self.alm.proximo = M
        self.salud = {**SALUD, "reconexiones": {}, "recibido": {}}
        self.u = dict.fromkeys(lb.ACTIVOS, 1)
        self.conn = Conn()

    def llega(self, activo: str, hora: float, rx: float, tipo: str = "delta", salta: int = 0) -> None:
        """El cambio de la hora `hora` de la bolsa, leido en `rx`."""
        self.u[activo] += 1 + salta
        ms, n = round(hora * 1000), self.u[activo]
        lb.procesa(lb.VENUES["bybit_linear"], self.libros, json.dumps({
            "topic": f"orderbook.1000.{PAR[activo]}", "type": tipo, "ts": ms,
            "data": {"s": PAR[activo], "u": n, "b": [["80000", str(1 + n % 7)], ["79000", "1"]], "a": [["80000.5", "2"], ["81000", "1"]]}}),
            rx, {"seq": None})
        self.salud["recibido"]["bybit_linear"] = rx

    async def corre(self, retraso, hasta: float = 130, cada: float = 0.5, pool=None) -> Conn:
        """De M-30 a M+hasta: un cambio por activo cada `cada` s, leido `retraso(t, activo)` s tarde (None: no hay cambio), una foto
        cada 5 s y cada minuto escrito al cerrarse."""
        cambios, ultimo = [], dict.fromkeys(lb.ACTIVOS, 0.0)
        for i in range(int((hasta + 30) / cada)):
            for a in lb.ACTIVOS:
                t = M - 30 + i * cada
                if (r := retraso(t - M, a)) is not None:
                    ultimo[a] = max(ultimo[a], t + r)
                    cambios.append((ultimo[a], 0, a, t))
        cambios += [(float(g), 1, "", 0.0) for g in range(M, M + int(hasta), lb.FOTO_S)]
        cambios += [(M + 60.0 * k + 62.5, 2, "", 0.0) for k in range(int(hasta - 63) // 60 + 1)]
        for rx, que, a, t in sorted(cambios):
            if que == 0:
                self.llega(a, t, rx, "delta" if self.libros[a].valido else "snapshot")
            elif que == 1:
                lb.fotografia(list(self.libros.values()), self.alm, int(rx))
            else:
                await lb.vuelca(pool or self.conn, None, self.alm, list(self.libros.values()), rx, self.inicio, self.salud)
        return self.conn

    def dice(self, activo: str, minuto: int = 0) -> int:
        return self.conn.cobertura["bybit_linear", activo, minuto][0]


@pytest.mark.parametrize(("tarda", "segundos"), [(0.05, 60), (5, 60), (9.9, 60), (10.0, 60), (10.002, 0), (10.1, 0), (25, 0), (70, 0)])
@pytest.mark.parametrize("cada", [0.1, 1.0, 5.0])
async def test_el_borde_de_los_diez_segundos(tarda, segundos, cada):
    """Siempre igual de tarde: a 10 s justos cuenta y nada mas pasarlos no (la recepcion se guarda en milisegundos, truncada), vengan los cambios a la frecuencia que vengan."""
    m = Mundo()
    c = await m.corre(lambda t, _a: tarda if t > -20 else 0.05, hasta=190, cada=cada)
    assert [m.dice(a, 60) for a in lb.ACTIVOS] == [segundos] * 3
    assert c.cobertura["bybit_linear", "BTC", 60][1] == 12  # las fotos, todas
    assert len([f for f in c.fotos if f[2] == "BTC" and 60 <= f[0].timestamp() - M < 120]) == 12


async def test_un_rato_tarde_quita_sus_segundos_y_ni_una_foto():
    """De M+20 a M+40 se deja de leer; en M+40 llega todo de golpe. Falta algo de hace mas de 10 s desde M+30: 10 s menos."""
    m = Mundo()
    c = await m.corre(lambda t, a: 40 - t if a == "BTC" and 20 <= t < 40 else 0.0)
    assert (m.dice("BTC"), m.dice("ETH"), m.dice("SOL"), m.dice("BTC", 60)) == (50, 60, 60, 60)
    fotos = [f for f in c.fotos if f[2] == "BTC" and 0 <= f[0].timestamp() - M < 60]
    assert len(fotos) == 12 and max(f[0] - f[3] for f in fotos).total_seconds() == pytest.approx(15.5, abs=1)
    (h,) = c.huecos
    assert h[2] == "BTC" and h[3] == "source_failure" and (h[4].timestamp() - M, h[5].timestamp() - M) == (0, 60)
    assert h[6] == ("libro: minuto con 50 s de 60 con libro valido de bybit_linear "
                    "(hasta 20.0 s por detras de la bolsa; a mas de 10 no cuenta)")


async def test_en_hora_todo_sale_igual():
    m = Mundo()
    c = await m.corre(lambda *_a: 0.08, hasta=310)
    assert len(c.cobertura) == 15 and all(x == (60, 12, 0, 0, 0) for x in c.cobertura.values()) and not c.huecos


async def test_un_activo_que_calla_con_la_conexion_viva_sigue_contando():
    """Sin cambios de ETH de M+10 a M+90 y el siguiente leido a tiempo: nada prueba que le faltara algo. Es la regla de siempre (L67)."""
    m = Mundo()
    c = await m.corre(lambda t, a: None if a == "ETH" and 10 < t < 90 else 0.0, hasta=190)
    assert [m.dice("ETH", x) for x in (0, 60, 120)] == [60, 60, 60] and not c.huecos


@pytest.mark.parametrize(("tarda", "segundos"), [(9.5, 60), (10.0, 60), (12.0, 58), (25.0, 45)])
async def test_calla_y_lo_siguiente_llega_tarde(tarda, segundos):
    """Nada despues de M+10 y el cambio siguiente, de M+20, leido `tarda` s tarde: falta desde M+30, no desde que callo."""
    m = Mundo()
    await m.corre(lambda t, _a: None if 10 < t < 20 else (max(0.0, 20 + tarda - t) if t >= 20 else 0.0))
    assert m.dice("SOL") == segundos


async def test_el_libro_que_se_abre_ya_tarde_no_cuenta_hasta_que_se_lee_a_tiempo():
    m = Mundo()
    m.llega("BTC", M - 20, M + 5, "snapshot")
    m.llega("BTC", M + 10, M + 30)
    for s in range(31, 63):
        m.llega("BTC", M + s, M + s + 0.5)
    await lb.vuelca(m.conn, None, m.alm, [m.libros["BTC"]], M + 62.5, m.inicio, m.salud)
    assert m.dice("BTC") == 28


async def test_volver_con_una_foto_tarde_no_quita_lo_que_se_leyo_a_tiempo():
    m = Mundo()
    for i in range(41):
        m.llega("BTC", M + i / 2, M + i / 2, "delta" if i else "snapshot")
    m.llega("BTC", M + 20.5, M + 20.5, salta=3)
    m.llega("BTC", M + 5, M + 22, "snapshot")  # de hace 17 s
    for s in range(40, 63):
        m.llega("BTC", M + s, M + s)
    await lb.vuelca(m.conn, None, m.alm, [m.libros["BTC"]], M + 62.5, m.inicio, m.salud)
    assert m.dice("BTC") == 40  # hasta M+20,5 y desde M+40


async def test_un_salto_y_una_vuelta_leyendo_tarde():
    """El salto invalida el libro en su momento, con sus 25 s de retraso ya descontados; la foto de la vuelta, tambien tarde, no abre."""
    m = Mundo()
    for a in lb.ACTIVOS:
        m.llega(a, M - 5, M - 5, "snapshot")
    for i in range(20):
        m.llega("BTC", M + i / 2, M + i / 2)
    m.llega("BTC", M + 10, M + 35, salta=3)  # lo que no casa tambien dice su hora: falta desde M+20
    assert not m.libros["BTC"].valido
    m.llega("BTC", M + 12, M + 37, "snapshot")
    for s in range(40, 58):
        m.llega("BTC", M + s, M + s + 5)  # estas ya van a 5 s
    await lb.vuelca(m.conn, None, m.alm, [m.libros["BTC"]], M + 62.5, m.inicio, m.salud)
    assert m.dice("BTC") == 35  # 20 + de M+45 al final
    assert m.conn.huecos[0][3] == "sequence_discontinuity" and "por detras de la bolsa" in m.conn.huecos[0][6]


SALTOS = {
    "binance_usdm": lambda ms: {"stream": "x", "data": {"e": "depthUpdate", "E": ms, "s": "BTCUSDT", "U": 90, "u": 91, "pu": 89, "b": [], "a": []}},
    "binance_spot": lambda ms: {"stream": "x", "data": {"e": "depthUpdate", "E": ms, "s": "BTCUSDT", "U": 90, "u": 91, "b": [], "a": []}},
    "bybit_linear": lambda ms: {"topic": "orderbook.1000.BTCUSDT", "type": "delta", "ts": ms, "data": {"s": "BTCUSDT", "u": 90, "b": [], "a": []}},
    "okx_spot": lambda ms: {"arg": {"channel": "books", "instId": "BTC-USDT"}, "action": "update",
                            "data": [{"bids": [], "asks": [], "seqId": 91, "prevSeqId": 90, "ts": str(ms)}]},
    "deribit_perp": lambda ms: {"method": "subscription", "params": {"channel": "book.BTC-PERPETUAL.100ms", "data": {
        "type": "change", "timestamp": ms, "instrument_name": lb.VENUES["deribit_perp"].instrumentos["BTC"], "change_id": 91, "prev_change_id": 90,
        "bids": [], "asks": []}}},
}


@pytest.mark.parametrize("venue", SALTOS)
@pytest.mark.parametrize(("tarda", "segundos"), [(25.0, 20), (10.0, 20), (0.1, 20)])
def test_el_cambio_que_no_casa_dice_lo_tarde_que_iba_el_libro_que_tira(venue, tarda, segundos):
    """Lo ultimo a tiempo, de M+5; el salto es de M+10 y se lee `tarda` s despues. Cuenta hasta M+20, o hasta que se vio."""
    libros = {a: lb.Libro(venue, a) for a in lb.ACTIVOS}
    lib = libros["BTC"]
    lib.carga({lb._d("80000"): lb._d("1")}, {lb._d("80001"): lb._d("1")}, 7, M * 1000 + 5000, M * 1000 + 5000)
    lib.valida(float(M))
    lib.comprueba(M + 5.0)
    hora = M + 10 if tarda > 10 else M + 20 - tarda
    lb.procesa(lb.VENUES[venue], libros, json.dumps(SALTOS[venue](round(hora * 1000))), hora + tarda, {"seq": None})
    assert not lib.valido and lib.saltos[M] == 1
    assert lb._segundos(lib, M, M + 62.0) == (segundos, 25.0 if tarda > 10 else 0.0)


async def test_repetido_y_desordenado():
    """El mismo cambio dos veces no mueve nada; una hora de antes en un cambio suelto quita lo que va desde el anterior, no una hora."""
    m = Mundo()
    for i in range(131):
        for a in ("BTC", "ETH", "SOL"):
            for _ in range(2 if a == "ETH" else 1):
                m.llega(a, M - 5 + i / 2 - (3600 if a == "SOL" and i == 40 else 0), M - 5 + i / 2, "delta" if i else "snapshot")
    for lib in m.libros.values():
        m.alm.n_fotos[lib.venue, lib.activo, M] = 12  # CAP-10: aqui no corre el fotografo, y sin fotos no hay 60 s
    await lb.vuelca(m.conn, None, m.alm, list(m.libros.values()), M + 62.5, m.inicio, m.salud)
    assert (m.dice("BTC"), m.dice("ETH")) == (60, 60) and 58 <= m.dice("SOL") <= 59


async def test_la_reposicion_del_libro_dice_los_mismos_segundos():
    """libro_reposicion (L67) lleva la cuenta del minuto con los segundos de su cobertura."""
    m = Mundo()
    await m.corre(lambda t, a: 40 - t if a == "BTC" and 20 <= t < 40 else 0.0, hasta=70)
    seg = {f[2]: f[3] for f in m.alm.reposicion if f[0].timestamp() == M}
    assert seg["BTC"] == m.dice("BTC") == 50 and seg["ETH"] >= 59


async def test_lo_que_se_recuerda_no_crece():
    m = Mundo()
    await m.corre(lambda t, _a: 10.2 if int(t * 2) % 2 else 9.8, hasta=610)
    assert all(len(x.retraso.ratos) < 400 for x in m.libros.values())


# ------------------------------------------------------------------------------------------- en la base, con sus lectores
@pytest.fixture
async def base():
    dsn = os.environ.get("TEST_DATABASE_URL")
    if not dsn:
        pytest.skip("TEST_DATABASE_URL is not configured")
    schema, c = f"l73t_{uuid.uuid4().hex}", await asyncpg.connect(dsn)
    await c.execute(f'CREATE SCHEMA "{schema}"')
    await c.execute(f'SET search_path TO "{schema}", public')
    await c.execute("SET TIME ZONE 'UTC'")
    await c.execute((ROOT / "sql/schema.sql").read_text(encoding="utf-8"))
    try:
        yield c
    finally:
        await c.execute("SET search_path TO public")
        await c.execute(f'DROP SCHEMA IF EXISTS "{schema}" CASCADE')
        await c.close()


class _Pool:
    def __init__(self, c) -> None:
        self.c = c

    def acquire(self):
        return self

    async def __aenter__(self):
        return self.c

    async def __aexit__(self, *_a):
        return False


async def test_en_la_base_y_lo_que_leen_de_ella(base, monkeypatch):
    """La fila, el hueco que admite la tabla, la ruta de cobertura y de quien dice puerta72 que es."""
    from app import libro_lectura as lec
    ahora = int(datetime.now(UTC).replace(second=0, microsecond=0).timestamp()) - 3600
    monkeypatch.setitem(globals(), "M", ahora)
    m = Mundo()
    await m.corre(lambda t, a: 25.0 if a == "BTC" and t > 60 else 0.05, hasta=250, pool=_Pool(base))
    filas = {(r["symbol"], int(r["ts"].timestamp()) - ahora): (r["segundos"], r["fotos"])
             for r in await base.fetch("SELECT * FROM libro_cobertura")}
    assert [filas["BTC", x] for x in (0, 60, 120, 180)] == [(60, 12), (10, 12), (0, 12), (0, 12)]
    assert [filas["ETH", x] for x in (0, 60, 120, 180)] == [(60, 12)] * 4
    assert await base.fetchval("SELECT count(*) FROM libro_foto WHERE symbol = 'BTC' AND ts - ts_libro > interval '10 seconds'") > 30
    h = await base.fetchrow("SELECT * FROM data_gap WHERE feed = 'libro'")
    assert (h["evidence_type"], h["status"]) == ("source_failure", "unrecoverable")
    assert (h["start_ts"].timestamp() - ahora, h["end_ts"].timestamp() - ahora) == (60, 240)
    dicho = await lec.cobertura(base, symbol="BTC", desde=lec.iso(lb._ts(ahora)), hasta=lec.iso(lb._ts(ahora + 240)), venues="bybit_linear")
    v = dicho["venues"][0]
    assert (v["completos"], v["segundos"], v["fotos"], len(v["huecos_declarados"])) == (1, 70, 48, 1)
    p72 = _puerta72()
    assert p72.SEGUNDOS.search(h["detection_reason"])[1] == "10"
    corte = p72.Corte(feed="libro", venue="bybit_linear", activo="BTC", t=ahora + 60, s=50)
    x = p72.Contexto(huecos={("libro", "bybit_linear", "BTC"): [p72.Hueco(ahora + 60, ahora + 240, h["evidence_type"], h["detection_reason"],
                                                                          False, False)]})
    assert p72.de_quien(corte, x) == (p72.NUESTRO, "libro invalido con su conexion viva")


def _puerta72():
    import sys
    from importlib.machinery import SourceFileLoader
    carga = SourceFileLoader("puerta72_l73t", str(ROOT / "harness/bin/puerta72"))
    mod = module_from_spec(spec_from_loader("puerta72_l73t", carga))
    sys.modules["puerta72_l73t"] = mod
    carga.exec_module(mod)
    return mod


def test_el_tope_es_el_del_scalp():
    """Los dos libros de la casa dejan de valer a la misma edad."""
    from app.config import Settings
    assert lb.LIBRO_TARDE_S == Settings.model_fields["BINANCE_BOOK_MAX_EVENT_LAG_SECONDS"].default == 10
    assert re.search(r"BINANCE_BOOK_MAX_EVENT_LAG_SECONDS=10\b", (ROOT / "scripts/configure_secrets.sh").read_text(encoding="utf-8"))
