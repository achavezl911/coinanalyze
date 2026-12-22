"""LREP-R punto 4 · tools/archivo/publico_spot.py: los ficheros publicos diarios hechos minutos con el Bucket del colector.

Los ficheros son plantados, con las columnas y los nombres de los de verdad. La prueba que decide (nuestros 94.000 minutos
contra los publicos) se corre con `publico_spot.py contrasta`: su resultado va en la entrega.
"""
from __future__ import annotations

import asyncio
import gzip
import hashlib
import importlib.util
import math
import random
import sys
import zipfile
from dataclasses import fields
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import pytest
from repara_diario_siembra import esquema

from app import ws_collector as ws
from app.daily_agg import session_bounds
from app.datos import spot_trades_agg

GUION = Path(__file__).resolve().parents[1] / "tools/archivo/publico_spot.py"
_spec = importlib.util.spec_from_file_location("publico_spot", GUION)
ps = importlib.util.module_from_spec(_spec)
sys.modules["publico_spot"] = ps
_spec.loader.exec_module(ps)

DIA = date(2026, 8, 28)
T0 = int(datetime(2026, 8, 28, tzinfo=UTC).timestamp()) * 1000
FIN = T0 + ps.DIA_MS


def ops_de(n: int = 400, semilla: int = 7) -> list[tuple[int, float, float, bool]]:
    """(ms, precio, cantidad, compra), por orden, de punta a punta del dia y con los tres tamanos."""
    azar = random.Random(semilla)
    ms = sorted(azar.randrange(T0, FIN) for _ in range(n - 2))
    return [(t, 60000 + azar.random() * 50, azar.choice((0.001, 0.2, 120.0)) * (1 + azar.random()), azar.random() < .5)
            for t in (T0, *ms, FIN - 1)]


def pon_binance(carpeta: Path, ops, dia: date = DIA, *, us: bool = True, primero: int = 1000, filas=None) -> Path:
    f = ps.ruta(carpeta, "binance", "BTC", dia)
    filas = filas or [f"{primero + i},{p!r},{q!r},1,1,{t * 1000 + 7 if us else t},{not compra},True" for i, (t, p, q, compra) in enumerate(ops)]
    with zipfile.ZipFile(f, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr(f.stem + ".csv", "\n".join(filas) + "\n")
    sella(f)
    return f


def sella(f: Path) -> None:
    f.with_name(f.name + ".CHECKSUM").write_text(f"{hashlib.sha256(f.read_bytes()).hexdigest()}  {f.name}")


def pon_bybit(carpeta: Path, ops, dia: date = DIA, *, rpi: bool = True, filas=None) -> Path:
    f = ps.ruta(carpeta, "bybit", "BTC", dia)
    cola = ",0" if rpi else ""
    filas = filas or [f"{i},{t},{p!r},{q!r},{'buy' if compra else 'sell'}{cola}" for i, (t, p, q, compra) in enumerate(ops, 1)]
    f.write_bytes(gzip.compress(("id,timestamp,price,volume,side" + (",rpi" if rpi else "") + "\n" + "\n".join(filas) + "\n").encode()))
    return f


async def del_colector(ops, venue: str) -> dict:
    """Las mismas operaciones por BucketStore.add, que es por donde entran en vivo."""
    almacen = ws.BucketStore(max_bucket_minutes=10**9, max_buckets_per_key=10**9)
    for t, p, q, compra in ops:
        await almacen.add("BTC", venue, t, p, q, compra)
    return {(venue, ts): b for (_, _, ts), b in almacen.minute.items()}


def igual(a, b) -> bool:
    return all(getattr(a, f.name) == getattr(b, f.name) for f in fields(ws.Bucket) if f.name != "revision")


# ----------------------------------------------------------------- el minuto es el del colector


@pytest.mark.parametrize("us", [True, False])
def test_el_minuto_es_el_que_hace_el_colector_bit_a_bit(tmp_path, us) -> None:
    binance, bybit = ops_de(semilla=1), ops_de(semilla=2)
    pon_binance(tmp_path, binance, us=us)
    pon_bybit(tmp_path, bybit, rpi=us)
    hechos = ps.minutos_publicos(tmp_path, "BTC", [DIA])
    vivos = asyncio.run(del_colector(binance, "binance")) | asyncio.run(del_colector(bybit, "bybit"))
    assert set(hechos) == set(vivos) and all(igual(hechos[k].cubo, vivos[k]) for k in vivos)
    assert {m.cubiertos for m in hechos.values()} == {60}
    # los tres tamanos, y ni un umbral escrito en el guion
    assert all(sum(getattr(m.cubo, c) for m in hechos.values()) > 0 for c in ps.IMPORTES)
    assert ps.WHALE_TRADE_THRESHOLD is ws.WHALE_TRADE_THRESHOLD
    guion = GUION.read_text(encoding="utf-8")
    assert "10_000" not in guion and "100_000" not in guion and "250_000" not in guion


@pytest.mark.parametrize("paso", [-1, 0])
def test_el_borde_del_tamano_grande_y_el_del_minuto(tmp_path, paso) -> None:
    umbral = ws.WHALE_TRADE_THRESHOLD["BTC"]
    precio = math.nextafter(float(umbral), 0) if paso else float(umbral)
    pon_binance(tmp_path, [(T0 + 59_999, precio, 1.0, True), (T0 + 60_000, precio, 1.0, False)])
    pon_bybit(tmp_path, ops_de(5))
    hechos = ps.minutos_publicos(tmp_path, "BTC", [DIA])
    a, b = hechos["binance", T0 // 1000].cubo, hechos["binance", T0 // 1000 + 60].cubo
    assert (a.inst_buy_usd, a.mid_buy_usd) == ((0.0, precio) if paso else (precio, 0.0))
    assert (b.inst_sell_usd > 0, a.trade_count, b.trade_count) == (not paso, 1, 1)


async def test_la_combinada_es_la_de_la_base(tmp_path) -> None:
    """combina() contra COMBINADA_SQL, con las filas por mercado en la base: tambien los minutos de un solo mercado."""
    pon_binance(tmp_path, ops_de(900, 1))
    pon_bybit(tmp_path, ops_de(900, 2))
    hechos = ps.minutos_publicos(tmp_path, "BTC", [DIA])
    for i, k in enumerate(sorted(hechos)):
        hechos[k].cubiertos = (60, 41, None)[i % 3]
    async with esquema() as c:
        await c.execute("INSERT INTO market_assets(base_asset) VALUES('BTC') ON CONFLICT DO NOTHING") if not await c.fetchval(
            "SELECT count(*) FROM market_assets WHERE base_asset='BTC'") else None
        registros = [(datetime.fromtimestamp(ts, UTC), "BTC", v, 1, "1min", *(getattr(m.cubo, x) for x in ps.IMPORTES),
                      m.cubo.trade_count, m.cubiertos) for (v, ts), m in hechos.items()]
        await spot_trades_agg.escribe_minuto(c, registros, sorted({("BTC", r[0]) for r in registros}))
        base = await c.fetch(f"SELECT ts, {', '.join(ps.IMPORTES)}, trade_count, venue_count, covered_seconds FROM spot_trades_agg "
                             "WHERE exchange='combined' ORDER BY ts")
    mias = [f for f in ps.filas("BTC", hechos) if f["exchange"] == "combined"]
    assert 0 < len(base) < len({ts for _, ts in hechos})
    assert [(r["ts"].isoformat(), *(repr(r[x]) for x in ps.IMPORTES), str(r["trade_count"]), str(r["venue_count"]),
             "" if r["covered_seconds"] is None else str(r["covered_seconds"])) for r in base] == [
        tuple(f[x] for x in ("ts", *ps.IMPORTES, "trade_count", "venue_count", "covered_seconds")) for f in mias]


def test_un_minuto_con_operaciones_en_un_solo_mercado_no_da_combinada_ni_un_cero(tmp_path) -> None:
    pon_binance(tmp_path, [(T0 + 1000, 60000.0, 1.0, True), (T0 + 61_000, 60000.0, 1.0, True)])
    pon_bybit(tmp_path, [(T0 + 1000, 60000.0, 2.0, False), (FIN - 1, 60000.0, 1.0, True)])
    hechos = ps.minutos_publicos(tmp_path, "BTC", [DIA])
    assert set(ps.combina(hechos)) == {T0 // 1000}
    assert ("bybit", T0 // 1000 + 60) not in hechos
    por_mercado = [(f["exchange"], f["ts"][11:16]) for f in ps.filas("BTC", hechos)]
    assert por_mercado == [("binance", "00:00"), ("binance", "00:01"), ("bybit", "00:00"), ("bybit", "23:59"), ("combined", "00:00")]


# ----------------------------------------------------------------- lo nuestro primero


def _m(x: float, cubiertos: int | None, origen: str = "propio") -> object:
    return ps.Minuto(ws.Bucket(buy_vol_usd=x, retail_buy_usd=x, trade_count=1), cubiertos, origen)


def test_el_minuto_propio_entero_no_se_toca_y_el_publico_pone_los_demas() -> None:
    propios = {("binance", 0): _m(1, 60), ("binance", 60): _m(2, 59), ("binance", 120): _m(3, None), ("bybit", 0): _m(4, 0),
               ("bybit", 240): _m(5, 30)}
    publicos = {(v, t): _m(100, 60, "publico") for v in ps.VENUES for t in (0, 60, 120, 180)}
    elegidos = ps.elige(propios, publicos)
    assert {k: m.origen for k, m in elegidos.items()} == {
        ("binance", 0): "propio", ("binance", 60): "publico", ("binance", 120): "publico", ("binance", 180): "publico",
        ("bybit", 0): "publico", ("bybit", 60): "publico", ("bybit", 120): "publico", ("bybit", 180): "publico",
        ("bybit", 240): "propio"}
    assert elegidos["bybit", 240].cubiertos == 30  # a medias y sin publico: con lo que cubrio
    assert ps.combina(elegidos)[0].origen == "propio y publico"


def test_el_contraste_dice_cuantos_son_iguales_y_de_que_clase_es_cada_diferencia() -> None:
    def cubo(*importes: float, n: int) -> object:
        b = ws.Bucket()
        for x in importes:
            b.add(x, True, 1e9)
        b.trade_count = n
        return ps.Minuto(b, 60, "propio")

    propios = {("binance", 0): cubo(.1, .2, .3, n=3), ("binance", 60): cubo(.1, .2, .3, n=3), ("binance", 120): cubo(5, n=1),
               ("binance", 180): cubo(5, n=2), ("binance", 240): cubo(5, n=1), ("binance", 300): cubo(7, n=1), ("bybit", 0): _m(9, 59)}
    publicos = {("binance", 0): cubo(.1, .2, .3, n=3), ("binance", 60): cubo(.3, .2, .1, n=3), ("binance", 120): cubo(5, 5, n=2),
                ("binance", 180): cubo(5, n=1), ("binance", 240): cubo(6, n=1)}
    assert publicos["binance", 60].cubo.buy_vol_usd != propios["binance", 60].cubo.buy_vol_usd  # el ultimo digito
    c = ps.contrasta(propios, publicos)
    assert c["bybit"].n == 0 and c["bybit"].parte is None  # el minuto a medias no se compara, y sin nada no sale un 0 %
    b = c["binance"]
    assert (b.n, b.exactos, b.al_redondeo) == (6, 1, 1)
    assert b.clases == {"exacto": 1, "al redondeo": 1, "el publico trae mas operaciones": 1, "el publico trae menos operaciones": 1,
                        "las mismas operaciones, otro importe": 1, "falta en el publico": 1}
    assert b.dif == pytest.approx(5 + 0 + 1 + 7) and b.volumen == pytest.approx(23.2)
    assert b.suma(c["bybit"]).parte == pytest.approx(13 / 23.2)


# ----------------------------------------------------------------- un fichero vale entero o no vale


def test_desordenado_da_los_mismos_bytes(tmp_path) -> None:
    ops = ops_de(3000)
    for carpeta, revuelve in ((tmp_path / "a", False), (tmp_path / "b", True)):
        carpeta.mkdir()
        for pon in (pon_binance, pon_bybit):
            f = pon(carpeta, ops)
            if revuelve:
                if pon is pon_bybit:
                    cab, *filas = gzip.decompress(f.read_bytes()).decode().split()
                    pon(carpeta, None, filas=random.Random(3).sample(filas, len(filas)))
                else:
                    with zipfile.ZipFile(f) as z:
                        filas = z.read(z.namelist()[0]).decode().split()
                    pon(carpeta, None, filas=random.Random(3).sample(filas, len(filas)))
    a, b = (ps.filas("BTC", ps.minutos_publicos(tmp_path / x, "BTC", [DIA])) for x in "ab")
    assert a == b and len(a) > 2000


def _filas(f: Path) -> list[str]:
    if f.suffix == ".zip":
        with zipfile.ZipFile(f) as z:
            return z.read(z.namelist()[0]).decode().split()
    return gzip.decompress(f.read_bytes()).decode().split()[1:]


@pytest.mark.parametrize("venue", ps.VENUES)
@pytest.mark.parametrize(("averia", "motivo"), [
    ("repetida", "esta repetida"), ("falta una", "no sigue a la"), ("otro dia", "operacion de otro dia"),
    ("un ms despues", "operacion de otro dia"), ("precio cero", "precio o cantidad imposible"), ("cantidad nan", "precio o cantidad imposible"),
    ("lado raro", "no se entiende la fila"), ("campo de menos", "no se entiende la fila"), ("sin filas", "vac|ninguna operacion|no se entiende la fila 1"),
])
def test_un_fichero_malo_no_da_ni_un_minuto(tmp_path, venue, averia, motivo) -> None:
    pon = pon_binance if venue == "binance" else pon_bybit
    f = pon(tmp_path, ops_de(50))
    filas = _filas(f)
    precio, cantidad, hora, lado = (1, 2, 5, 6) if venue == "binance" else (2, 3, 1, 4)
    escala = 1000 if venue == "binance" else 1

    def con(columna: int, valor: str) -> list[str]:
        c = filas[25].split(",")
        c[columna] = valor
        return [*filas[:25], ",".join(c), *filas[26:]]

    pon(tmp_path, None, filas={
        "repetida": [*filas[:25], filas[24], *filas[25:]], "falta una": filas[:25] + filas[26:], "otro dia": con(hora, str((T0 - 1) * escala)),
        "un ms despues": con(hora, str(FIN * escala)), "precio cero": con(precio, "0"), "cantidad nan": con(cantidad, "nan"),
        "lado raro": con(lado, "quiza"), "campo de menos": [*filas[:25], ",".join(filas[25].split(",")[:4]), *filas[26:]],
        "sin filas": [""]}[averia])
    with pytest.raises(ps.Malo, match=f"^{f.name}: .*({motivo})"):
        ps.operaciones(tmp_path, venue, "BTC", DIA)


def test_repetido_dentro_de_un_revuelto_tambien_se_ve(tmp_path) -> None:
    """Uno repetido y otro que falta: la cuenta cuadra, los numeros no."""
    filas = _filas(pon_bybit(tmp_path, ops_de(50)))
    pon_bybit(tmp_path, None, filas=[filas[30], *filas[:10], *filas[11:]])
    with pytest.raises(ps.Malo, match="no sigue a la 10|esta repetida"):
        ps.operaciones(tmp_path, "bybit", "BTC", DIA)


@pytest.mark.parametrize("averia", ["cortado", "vacio", "un byte cambiado", "sin huella", "huella de otro", "falta"])
@pytest.mark.parametrize("venue", ps.VENUES)
def test_cortado_vacio_o_con_otra_huella(tmp_path, venue, averia) -> None:
    f = (pon_binance if venue == "binance" else pon_bybit)(tmp_path, ops_de(200))
    sello, crudo = f.with_name(f.name + ".CHECKSUM"), f.read_bytes()
    if averia == "cortado":
        f.write_bytes(crudo[:-9])
    elif averia == "vacio":
        f.write_bytes(b"")
    elif averia == "un byte cambiado":
        f.write_bytes(crudo[:60] + bytes([crudo[60] ^ 1]) + crudo[61:])
    elif averia == "falta":
        f.unlink()
    elif venue == "bybit":
        return  # no publica huella
    elif averia == "sin huella":
        sello.unlink()
    else:
        sello.write_text(f"{'0' * 64}  {f.name}")
    with pytest.raises(ps.Malo, match=f"^{f.name}: "):
        ps.operaciones(tmp_path, venue, "BTC", DIA)


@pytest.mark.parametrize(("ms", "vale"), [(ps.BORDE_MS, True), (ps.BORDE_MS + 1, False)])
def test_bybit_recortado_y_vuelto_a_comprimir_se_ve_en_los_bordes(tmp_path, ms, vale) -> None:
    for ops in ([(T0 + ms, 1.0, 1.0, True), (FIN - 1, 1.0, 1.0, True)], [(T0, 1.0, 1.0, True), (FIN - ms, 1.0, 1.0, True)]):
        pon_bybit(tmp_path, ops)
        if vale:
            assert len(ps.operaciones(tmp_path, "bybit", "BTC", DIA)) == 2
        else:
            with pytest.raises(ps.Malo, match="no llega a los bordes del dia"):
                ps.operaciones(tmp_path, "bybit", "BTC", DIA)
    ps.ruta(tmp_path, "bybit", "BTC", DIA).write_bytes(gzip.compress(b"id,timestamp,price,volume,side\n"))
    with pytest.raises(ps.Malo, match="ninguna operacion"):
        ps.operaciones(tmp_path, "bybit", "BTC", DIA)
    pon_bybit(tmp_path, None, filas=[x for x in _filas(pon_bybit(tmp_path, ops_de(50)))[1:]])  # le falta la primera
    with pytest.raises(ps.Malo, match="empieza en la operacion 2"):
        ps.operaciones(tmp_path, "bybit", "BTC", DIA)


# ----------------------------------------------------------------- las velas


def pon_velas(carpeta: Path, dia: date = DIA, filas=None, cabecera: bool = True) -> Path:
    f, desde = ps.ruta(carpeta, "velas", "BTC", dia), ps._inicio_ms(dia)
    filas = filas or [f"{desde + i * 60000},100.5,101,99.5,100.25,{7 + i % 5}.125,{desde + i * 60000 + 59999},700,{10 + i},3.5,350,0"
                      for i in range(1440)]
    cab = "open_time,open,high,low,close,volume,close_time,quote_volume,count,taker_buy_volume,taker_buy_quote_volume,ignore\n"
    with zipfile.ZipFile(f, "w") as z:
        z.writestr(f.stem + ".csv", (cab if cabecera else "") + "\n".join(filas) + "\n")
    sella(f)
    return f


def test_las_velas_con_la_forma_de_ohlcv(tmp_path) -> None:
    pon_velas(tmp_path)
    velas = ps.velas_publicas(tmp_path, "BTC", [DIA])
    assert len(velas) == 1440 and velas[T0 // 1000 + 60] == {
        "ts": "2026-08-28T00:01:00+00:00", "symbol": "BTCUSDT_PERP.A", "interval": "1min", "open": "100.5", "high": "101", "low": "99.5",
        "close": "100.25", "volume": "8.125", "buy_volume": "3.5", "tx": "11", "btx": "0"}
    filas = _filas(pon_velas(tmp_path, cabecera=False))
    assert len(filas) == 1440 and ps.velas_publicas(tmp_path, "BTC", [DIA]) == velas
    for malas in (filas[:-1], [*filas, filas[-1]], [filas[1], filas[0], *filas[2:]], [*filas[:-1], filas[-1].replace("100.5,", "nan,")],
                  [*filas[:-1], filas[-1].rsplit(",", 6)[0]]):
        pon_velas(tmp_path, filas=malas)
        with pytest.raises(ps.Malo, match="^BTCUSDT-1m-2026-08-28.zip: "):
            ps.velas_publicas(tmp_path, "BTC", [DIA])


# ----------------------------------------------------------------- dias, bajada y orden


def test_los_dias_de_una_sesion_y_los_del_cambio_de_hora() -> None:
    def dias(s: date) -> list[str]:
        return [str(x) for x in ps.dias_de(*session_bounds(s))]

    assert dias(DIA) == ["2026-08-27", "2026-08-28"]
    inicio, fin = session_bounds(date(2026, 11, 1))
    assert fin - inicio == timedelta(hours=25) and dias(date(2026, 11, 1)) == ["2026-10-31", "2026-11-01"]
    medianoche = datetime(2026, 8, 28, tzinfo=UTC)
    assert ps.dias_de(medianoche - timedelta(hours=1), medianoche) == [date(2026, 8, 27)]
    assert ps.dias_de(medianoche, medianoche + timedelta(microseconds=1)) == [DIA]


def test_baja_lo_que_falta_y_nada_a_medias(tmp_path) -> None:
    origen, destino = tmp_path / "origen", tmp_path / "destino"
    origen.mkdir()
    destino.mkdir()
    for f in (pon_binance, pon_bybit):
        f(origen, ops_de(20))
    pon_velas(origen)
    pedidas = []

    def pide(url: str) -> bytes:
        pedidas.append(url)
        return (origen / url.rsplit("/", 1)[1]).read_bytes()

    assert ps.baja(destino, [DIA], ("BTC",), pide) == 5
    assert sorted(f.name for f in destino.iterdir()) == sorted(f.name for f in origen.iterdir())
    assert "https://data.binance.vision/data/spot/daily/aggTrades/BTCUSDT/BTCUSDT-aggTrades-2026-08-28.zip" in pedidas
    assert "https://public.bybit.com/spot/BTCUSDT/BTCUSDT_2026-08-28.csv.gz" in pedidas
    assert "https://data.binance.vision/data/futures/um/daily/klines/BTCUSDT/1m/BTCUSDT-1m-2026-08-28.zip.CHECKSUM" in pedidas
    assert ps.baja(destino, [DIA], ("BTC",), pide) == 0  # lo que esta no se vuelve a pedir

    ps.ruta(destino, "binance", "BTC", DIA).unlink()

    def se_cae(_url: str) -> bytes:
        raise TimeoutError("se cayo")

    with pytest.raises(ps.Malo, match="no se pudo bajar"):
        ps.baja(destino, [DIA], ("BTC",), se_cae)
    assert not ps.ruta(destino, "binance", "BTC", DIA).exists()
    with pytest.raises(ps.Malo, match="su sha256 no es el del CHECKSUM"):  # otro contenido con el mismo nombre
        ps.baja(destino, [DIA], ("BTC",), lambda _u: b"otra cosa")


def test_la_orden_contrasta(tmp_path, capsys) -> None:
    pon_binance(tmp_path, ops_de(500, 1))
    pon_bybit(tmp_path, ops_de(500, 2))
    filas = ps.filas("BTC", ps.minutos_publicos(tmp_path, "BTC", [DIA]))
    filas[0]["buy_vol_usd"], filas[0]["trade_count"] = "1.0", "0"  # un minuto nuestro al que le faltan operaciones
    propios = tmp_path / "propios.csv.gz"
    propios.write_bytes(gzip.compress(("\n".join([",".join(ps.COLUMNAS), *(",".join(f.values()) for f in filas)]) + "\n").encode()))
    assert ps.main(["contrasta", str(tmp_path), str(propios), "--csv", str(tmp_path / "d.csv")]) == 0
    uno, dos = capsys.readouterr().out.splitlines()
    n = sum(f["exchange"] == "binance" for f in filas)
    assert uno.startswith(f"BTC\tbinance\tminutos={n}\texactos={n - 1}\tal_redondeo=0\t") and uno.endswith("el publico trae mas operaciones: 1")
    assert "desacuerdo=0.0000 %" in dos
    assert (tmp_path / "d.csv").read_text().count("el publico trae mas operaciones") == 1
    ps.ruta(tmp_path, "bybit", "BTC", DIA).unlink()
    assert ps.main(["contrasta", str(tmp_path), str(propios)]) == 2 and "PARA: BTCUSDT_2026-08-28.csv.gz" in capsys.readouterr().out
