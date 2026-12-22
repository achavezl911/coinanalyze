"""LREP-R punto 5 · tools/archivo/prepara_reparacion.py: las siete fuentes, sus guardas y el fichero, siempre los mismos bytes.

Las entradas son plantadas, con los nombres y las formas de las de verdad y muy pocas filas dañadas. La corrida con las
de verdad va en la entrega.
"""
from __future__ import annotations

import csv
import gzip
import hashlib
import importlib.util
import math
import sys
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit

import asyncpg
import pytest
from repara_diario_siembra import BTC, RAIZ, dsn, esquema, rd
from test_publico_spot import pon_binance, pon_bybit, pon_velas, ps

from app.daily_agg import session_bounds

GUION = RAIZ / "tools/archivo/prepara_reparacion.py"
_spec = importlib.util.spec_from_file_location("prepara_reparacion", GUION)
pr = importlib.util.module_from_spec(_spec)
sys.modules["prepara_reparacion"] = pr
_spec.loader.exec_module(pr)

PROD = "produccion-20261222"
CINCO = timedelta(minutes=5)
FOTO = "2026-12-22 05:00:49.5+00"
SESION = ("cvd_fut_2v_minutes", "session_date", "symbol", *rd.COLUMNAS["daily_session_agg"], "updated_at")


def t(texto: str) -> datetime:
    return datetime.fromisoformat(texto).replace(tzinfo=UTC)


def cubos(desde: str, hasta: str, paso: timedelta = CINCO) -> list[datetime]:
    a, b = t(desde), t(hasta)
    return [a + i * paso for i in range((b - a) // paso)]


def pon(f: Path, filas: list[tuple], cabecera: tuple | None, sep: str) -> None:
    f.parent.mkdir(parents=True, exist_ok=True)
    lineas = ([sep.join(cabecera)] if cabecera else []) + [sep.join(map(str, x)) for x in filas]
    f.write_bytes(gzip.compress(("\n".join(lineas) + "\n").encode()))


def oi_de(ts: list[datetime]) -> list[tuple]:
    return [(x, BTC, "5min", 100.25 + x.hour, 130.5, 99.25, 101 + x.hour) for x in ts]


def liq_de(ts: list[datetime]) -> list[tuple]:
    return [(x, BTC, "5min", 10, 5) for x in ts]


def firma(entradas: Path) -> None:
    for carpeta in (entradas, entradas / PROD):
        fs = [f for f in sorted(carpeta.iterdir()) if f.is_file() and f.name != "SHA256SUMS"]
        (carpeta / "SHA256SUMS").write_text("".join(f"{hashlib.sha256(f.read_bytes()).hexdigest()}  {f.name}\n" for f in fs))


def sesion(dia: str, **vacias) -> dict:
    """Una fila medida entera, menos los grupos que se dan sin dato."""
    fila = dict.fromkeys(rd.COLUMNAS["daily_session_agg"], "7") | dict.fromkeys(
        ("liquidation_observed_at", "liquidation_source_start_at", "liquidation_source_cutoff_at"), FOTO)
    for grupo in vacias:
        fila |= dict.fromkeys({"liq": rd.LIQUIDACIONES, "spot": rd.SPOT[:2], "precio": rd.PRECIO[:-1]}[grupo], "")
    return fila | {"session_date": dia, "symbol": BTC, "updated_at": FOTO, "cvd_fut_2v_minutes": 0}


def ops(dia: date, venue: str) -> list[tuple[int, float, float, bool]]:
    """Dos operaciones por minuto, una de cada lado."""
    a, extra = ps._inicio_ms(dia), 0.25 if venue == "bybit" else 0.0
    return [(a + i * 30_000, 60000.5 + i % 7, 0.5 + extra + (i % 11) / 8, i % 2 == 0) for i in range(2880)]


@pytest.fixture(scope="module")
def modelo(tmp_path_factory) -> Path:
    e = tmp_path_factory.mktemp("lrepr") / "entradas"
    horas = cubos("2026-08-13T17:00", "2026-08-18T01:00", timedelta(hours=1))
    assert len(horas) == 104
    for carpeta, tabla, hace in (("oi", "open_interest", oi_de), ("oi-bybit", "oi_bybit", oi_de), ("liquidaciones-5min", "liquidations", liq_de)):
        for h in horas:
            pon(e / carpeta / f"{h:%Y-%m-%d}" / f"{tabla}-{h:%Y%m%dT%H}Z.tsv.gz", hace([h + i * CINCO for i in range(12)]), None, "\t")
    p = e / PROD
    # el espejo se solapa una hora con el nodo y dice lo mismo
    for tabla in ("open_interest", "oi_bybit"):
        pon(p / f"esp-{tabla}.tsv.gz", oi_de(cubos("2026-08-11T00:00", "2026-08-13T18:00")), pr.COL_OI, "\t")
    pon(p / "esp-liquidations.tsv.gz", liq_de(cubos("2026-08-10T00:00", "2026-08-13T18:00")), pr.COL_LIQ, "\t")
    pon(p / "liquidations-viva.csv.gz", liq_de(cubos("2026-08-18T00:30", "2026-08-19T00:00") + cubos("2026-10-31T00:00", "2026-11-02T00:00")),
        pr.COL_LIQ, ",")
    columnas = ("ts", "symbol", "exchange", "interval", *ps.IMPORTES, "trade_count", "venue_count")
    pon(p / "esp-spot_trades_agg.tsv.gz", [(m, "BTC", v, "1min", 9, 4, 0, 0, 0, 0, 9, 4, 3, r"\N") for v in ps.VENUES
                                           for m in cubos("2026-08-09T13:30", "2026-08-12T13:30", timedelta(minutes=1))], columnas, "\t")
    pon(p / "open_interest_daily.csv.gz",
        [(d, BTC, s, 100, 101, 99, 100.5, 18, 288, "2026-10-21 02:07:09.123457+00") for d, s in
         (("2026-08-12", "coinalyze"), ("2026-08-12", "bybit"), ("2026-08-13", "coinalyze"), ("2026-08-14", "bybit"), ("2026-08-18", "coinalyze"))],
        ("day", "symbol", "source", *rd.OI[:-1], "expected_samples", "built_at"), ",")
    filas = [sesion("2026-08-10", spot=1), sesion("2026-08-12", liq=1, spot=1), sesion("2026-08-14", liq=1), sesion("2026-08-28", liq=1),
             sesion("2026-09-24", spot=1), sesion("2026-11-01", liq=1), sesion("2026-11-17", precio=1)]
    pon(p / "daily_session_agg.csv.gz", [tuple(f[c] for c in SESION) for f in filas], SESION, ",")
    publico = e / "publico"
    publico.mkdir()
    for d in (date(2026, 9, 23), date(2026, 9, 24)):
        pon_binance(publico, ops(d, "binance"), d)
        pon_bybit(publico, ops(d, "bybit"), d)
    for d in (date(2026, 11, 16), date(2026, 11, 17)):
        pon_velas(publico, d)
    pon_propios(p)
    publicas = ps.velas_publicas(publico, "BTC", [date(2026, 11, 16)])
    pon(p / "vela-propia.csv.gz", [tuple(publicas[k][c] for c in pr.COL_VELA) for k in sorted(publicas) if k >= t("2026-11-16T20:00").timestamp()],
        pr.COL_VELA, ",")
    pon_proveedor(e, 4320)
    firma(e)
    return e


def pon_proveedor(e: Path, total: float) -> None:
    dias = cubos("2026-08-13T00:00", "2026-08-19T00:00", timedelta(days=1))
    (e / "liq-hist-diario-20261123.csv").write_text("symbol,interval,t,long_usd,short_usd\n" + "".join(
        f"{BTC},daily,{int(d.timestamp())},{total},0\n" for d in dias))


def pon_propios(p: Path, factor: float = 1.0) -> None:
    """Del 09-24, enteros desde las 00:00Z (binance por `factor`) y tres a medias, con otra cifra, el dia de antes."""
    publicos = ps.minutos_publicos(p.parent / "publico", "BTC", [date(2026, 9, 23), date(2026, 9, 24)])
    filas = []
    for (venue, ts), m in sorted(publicos.items()):
        x = ps.fila("BTC", venue, ts, m)
        if ts >= t("2026-09-24T00:00").timestamp():
            if venue == "binance":
                x |= {c: repr(float(x[c]) * factor) for c in ps.IMPORTES}
            filas.append(x)
        elif t("2026-09-23T20:00").timestamp() <= ts < t("2026-09-23T20:03").timestamp():
            filas.append(x | {"buy_vol_usd": "1", "covered_seconds": "30"})
    pon(p / "spot-propio.csv.gz", [tuple(x.values()) for x in filas], tuple(filas[0]), ",")


@pytest.fixture
def entradas(modelo, tmp_path) -> Path:
    """Una copia de enlaces duros: quien cambia un fichero lo sustituye, no lo pisa."""
    copia = tmp_path / "entradas"
    for f in modelo.rglob("*"):
        if f.is_file():
            (copia / f.relative_to(modelo)).parent.mkdir(parents=True, exist_ok=True)
            (copia / f.relative_to(modelo)).hardlink_to(f)
    return copia


def cambia(f: Path, filas: list[tuple], cabecera, sep: str) -> None:
    f.unlink()
    pon(f, filas, cabecera, sep)


async def _todo(entradas: Path) -> tuple[pr.Preparacion, str]:
    async with esquema() as c:
        p = pr.Preparacion(entradas, entradas / "publico", c)
        return p, await p.todo()


def _por_fila(contenido: str) -> dict[tuple[str, str], dict[str, str]]:
    hechas: dict = {}
    for x in csv.reader(contenido.splitlines()[1:], delimiter="\t"):
        hechas.setdefault((x[0], x[1]), {})[x[2]] = x[4]
    return hechas


# ----------------------------------------------------------------- todo junto


async def test_cada_fuente_repara_lo_suyo_y_lo_que_no_sale_dice_por_que(entradas) -> None:
    p, contenido = await _todo(entradas)
    hechas = _por_fila(contenido)
    S, OI = "daily_session_agg", "open_interest_daily"
    assert {k: set(v) for k, v in hechas.items()} == {
        (OI, f"{BTC}/coinalyze/2026-08-12"): set(rd.OI), (OI, f"{BTC}/bybit/2026-08-12"): set(rd.OI),
        (OI, f"{BTC}/coinalyze/2026-08-13"): set(rd.OI), (OI, f"{BTC}/bybit/2026-08-14"): set(rd.OI),
        (S, f"{BTC}/2026-08-10"): set(rd.SPOT[:2]), (S, f"{BTC}/2026-08-12"): {*rd.LIQUIDACIONES, *rd.SPOT[:2]},
        (S, f"{BTC}/2026-08-14"): set(rd.LIQUIDACIONES), (S, f"{BTC}/2026-09-24"): set(rd.SPOT[:2]),
        (S, f"{BTC}/2026-11-01"): set(rd.LIQUIDACIONES), (S, f"{BTC}/2026-11-17"): set(rd.PRECIO[:-1])}
    assert set(p.informe.fuera) == {(OI, f"{BTC}/coinalyze/2026-08-18", "oi"), (S, f"{BTC}/2026-08-28", "liquidaciones")}
    assert "falta open_interest-viva.csv.gz" in p.informe.fuera[OI, f"{BTC}/coinalyze/2026-08-18", "oi"]
    # las cifras, con la cuenta hecha aparte. El dia del cambio de hora la sesion dura 25 horas
    a, b = session_bounds(date(2026, 11, 1))
    assert b - a == timedelta(hours=25)
    cambio = hechas[S, f"{BTC}/2026-11-01"]
    assert (float(cambio["long_liq_usd"]), float(cambio["short_liq_usd"])) == (3000, 1500) and cambio["liquidation_coverage_version"] == "2"
    assert float(hechas[S, f"{BTC}/2026-08-14"]["long_liq_usd"]) == 2880
    assert float(hechas[S, f"{BTC}/2026-08-10"]["cvd_spot_usd"]) == 1440 * 2 * 5
    assert hechas[OI, f"{BTC}/coinalyze/2026-08-13"]["samples"] == "288"
    ventana = [int(x.timestamp()) * 1000 for x in session_bounds(date(2026, 9, 24))]
    suyas = [(q if compra else -q) * precio for d in (date(2026, 9, 23), date(2026, 9, 24)) for v in ps.VENUES
             for ms, precio, q, compra in ops(d, v) if ventana[0] <= ms < ventana[1]]
    assert math.isclose(float(hechas[S, f"{BTC}/2026-09-24"]["cvd_spot_usd"]), math.fsum(suyas), rel_tol=1e-9)
    # la hora de «cuando se rehizo» es la de la foto, no la del reloj
    assert {v[c] for v in hechas.values() for c in ("built_at", "liquidation_observed_at") if c in v} == {"2026-12-22T05:00:49.500000+00:00"}
    dicho = "\n".join(pr.resumen(p, contenido))
    assert "cubre 10 de las 11 filas con fuente posible" in dicho and "FUERA\tdaily_session_agg" in dicho


async def test_las_mismas_entradas_dan_los_mismos_bytes_y_la_base_de_trabajo_no_queda(entradas, tmp_path, monkeypatch, capsys) -> None:
    servidor = urlunsplit(urlsplit(dsn())._replace(query=""))
    huellas = []
    for i, dia in enumerate((2, 40)):  # con otro reloj tambien
        class Tipo(type):
            def __instancecheck__(cls, x):
                return isinstance(x, datetime)

        class Reloj(datetime, metaclass=Tipo):
            @classmethod
            def now(cls, tz=None):
                return datetime(2027, 1, 1, tzinfo=UTC).astimezone(tz) + timedelta(days=dia)  # noqa: B023

        monkeypatch.setattr(rd, "datetime", Reloj)
        contenido, dicho = await pr.prepara(entradas, entradas / "publico", servidor)
        huellas.append((contenido, dicho))
        assert i == 0 or huellas[0] == huellas[1]
    jefe = await asyncpg.connect(servidor)
    try:
        assert await jefe.fetchval("SELECT count(*) FROM pg_database WHERE datname LIKE $1", f"prepara_reparacion_{pr.os.getpid()}_%") == 0
    finally:
        await jefe.close()
    # la orden: escribe esos bytes, dice su huella, y no pisa un fichero
    async def hecho(*_a):
        return huellas[0]

    monkeypatch.setattr(pr, "prepara", hecho)
    monkeypatch.setattr(pr.asyncio, "run", lambda coro: (coro.close(), huellas[0])[1])
    salida = tmp_path / "filas.tsv"
    assert pr.main([str(entradas), str(salida)]) == 0
    crudo = salida.read_bytes()
    assert crudo.decode() == huellas[0][0] and f"sha256={hashlib.sha256(crudo).hexdigest()}" in capsys.readouterr().out
    assert rd.lee(salida, hashlib.sha256(crudo).hexdigest())
    assert pr.main([str(entradas), str(salida)]) == 2 and "ya existe" in capsys.readouterr().out and salida.read_bytes() == crudo


# ----------------------------------------------------------------- las entradas


def test_una_huella_un_fichero_o_una_hora_que_no_estan_paran(entradas) -> None:
    pr.comprueba(entradas)
    f = entradas / PROD / "vela-propia.csv.gz"
    crudo = f.read_bytes()
    f.unlink()
    with pytest.raises(rd.Para, match="vela-propia.csv.gz: falta o no es"):
        pr.comprueba(entradas)
    f.write_bytes(crudo + b"\0")
    with pytest.raises(rd.Para, match="vela-propia.csv.gz: falta o no es"):
        pr.comprueba(entradas)
    f.write_bytes(crudo)
    (entradas / "produccion-20261223").mkdir()
    with pytest.raises(rd.Para, match="y hay 2"):
        pr.comprueba(entradas)
    assert len(pr.horas_del_nodo(entradas / "oi", "open_interest")) == 104
    for hora in ("20260813T17", "20260815T09", "20260818T00"):
        una = entradas / "oi" / f"{hora[:4]}-{hora[4:6]}-{hora[6:8]}" / f"open_interest-{hora}Z.tsv.gz"
        crudo = una.read_bytes()
        una.unlink()
        with pytest.raises(rd.Para, match=f"faltan 1 de las 104 horas del nodo; la primera, open_interest-{hora}Z"):
            pr.horas_del_nodo(entradas / "oi", "open_interest")
        una.write_bytes(crudo)


@pytest.mark.parametrize("averia", ["cortado", "vacio", "repetida", "nan", "columna de menos"])
def test_un_fichero_de_serie_malo_no_se_lee_a_medias(tmp_path, averia) -> None:
    f = tmp_path / "liquidations.tsv.gz"
    filas = liq_de(cubos("2026-08-14T00:00", "2026-08-14T01:00"))
    pon(f, {"repetida": [*filas, filas[3]], "nan": [*filas[:-1], (*filas[-1][:3], "nan", 5)],
            "columna de menos": [*filas[:-1], filas[-1][:4]]}.get(averia, filas), None, "\t")
    if averia == "cortado":
        f.write_bytes(f.read_bytes()[:-9])
    if averia == "vacio":
        f.write_bytes(b"")
        # un gzip de cero bytes no da error al abrirlo: son cero filas, y la hora que falta la ve la guarda del hueco
        assert pr.lee_serie([f], pr.COL_LIQ, sep="\t", cabecera=False) == {}
        return
    with pytest.raises(rd.Para, match="^liquidations.tsv.gz: no se puede leer entero"):
        pr.lee_serie([f], pr.COL_LIQ, sep="\t", cabecera=False)


def test_dos_fuentes_que_no_dicen_lo_mismo_paran_y_las_que_si_se_juntan(tmp_path) -> None:
    def serie(filas):
        pon(tmp_path / "x.gz", filas, None, "\t")
        return pr.lee_serie([tmp_path / "x.gz"], pr.COL_LIQ, sep="\t", cabecera=False)

    filas = liq_de(cubos("2026-08-14T00:00", "2026-08-14T01:00"))
    una, otra = serie(filas[:8]), serie([(*x[:3], "10.0", 5) for x in filas[4:]])
    assert len(pr.une(una, otra)) == 12 and [x["ts"] for x in pr.tabla(pr.une(otra, una))[1]] == sorted(x["ts"] for x in pr.une(una, otra).values())
    mala = serie([(*filas[7][:3], math.nextafter(10, 11), 5)])
    with pytest.raises(rd.Para, match="dos fuentes no dicen lo mismo de BTCUSDT_PERP.A 2026-08-14T00:35"):
        pr.une(una, mala)


# ----------------------------------------------------------------- las guardas, en su borde


def test_el_hueco_cuenta_los_dos_bordes() -> None:
    a, b = t("2026-08-12T00:00"), t("2026-08-13T00:00")
    seg = [int(x.timestamp()) for x in cubos("2026-08-12T00:00", "2026-08-13T00:00")]
    assert pr.hueco_mayor(seg, a, b) == CINCO and pr.hueco_mayor([], a, b) == timedelta(days=1)
    for quita, hueco in ((seg[24:], 120), (seg[25:], 125), (seg[:-23], 120), (seg[:-24], 125), (seg[:50] + seg[73:], 120)):
        assert pr.hueco_mayor(quita, a, b) == timedelta(minutes=hueco)


@pytest.mark.parametrize(("faltan", "sale"), [(23, True), (24, False)])  # 23 cubos menos son un hueco de 2 h justas
async def test_dos_horas_de_hueco_entran_y_cinco_minutos_mas_no(entradas, faltan, sale) -> None:
    p = entradas / PROD
    oi = [x for x in cubos("2026-08-11T00:00", "2026-08-13T18:00") if not t("2026-08-12T06:00") <= x < t("2026-08-12T06:00") + faltan * CINCO]
    cambia(p / "esp-open_interest.tsv.gz", oi_de(oi), pr.COL_OI, "\t")
    liq = [x for x in cubos("2026-08-18T00:30", "2026-08-19T00:00") + cubos("2026-10-31T00:00", "2026-11-02T00:00")
           if not t("2026-11-01T14:30") - faltan * CINCO <= x < t("2026-11-01T14:30")]  # contra el final de la sesion
    # el borde del final cuenta desde el ultimo cubo: uno de menos para el mismo hueco
    cambia(p / "liquidations-viva.csv.gz", liq_de(liq), pr.COL_LIQ, ",")
    firma(entradas)
    prep, contenido = await _todo(entradas)
    hechas = _por_fila(contenido)
    for clave, grupo in ((("open_interest_daily", f"{BTC}/coinalyze/2026-08-12"), "oi"), (("daily_session_agg", f"{BTC}/2026-11-01"), "liquidaciones")):
        assert (clave in hechas) is sale
        assert ("hueco de 2:05:00" in prep.informe.fuera.get((*clave, grupo), "")) is not sale


@pytest.mark.parametrize(("suya", "vale"), [(106, True), (94, True), (106.01, False), (93.99, False), (0, False)])
def test_el_total_del_proveedor_hasta_el_6_por_ciento_justo(tmp_path, suya, vale) -> None:
    dia = date(2026, 8, 14)
    f = tmp_path / "p.csv"
    f.write_text("symbol,interval,t,long_usd,short_usd\n" + "".join(
        f"{s},daily,{int(t('2026-08-14').timestamp())},60,40\n" for s in rd.SIMBOLOS[:2]))
    serie = {(BTC, int(t("2026-08-14T12:00").timestamp())): {"long_liq": str(suya), "short_liq": "0"}} if suya else {}
    malos = pr.cuadra_con_el_proveedor(serie, f, [dia])
    assert ((BTC, dia) not in malos) is vale
    assert malos[rd.SIMBOLOS[2], dia] == "el proveedor no da total del 2026-08-14"  # sin total no se da por bueno


async def test_un_dia_que_no_cuadra_con_el_proveedor_deja_fuera_solo_las_del_nodo(entradas) -> None:
    (entradas / "liq-hist-diario-20261123.csv").unlink()
    pon_proveedor(entradas, 4320 * 1.1)
    firma(entradas)
    p, contenido = await _todo(entradas)
    hechas = _por_fila(contenido)
    assert ("daily_session_agg", f"{BTC}/2026-08-14") not in hechas and ("daily_session_agg", f"{BTC}/2026-11-01") in hechas
    assert "el 2026-08-13 suma 4320 USD y el proveedor da 4752 (-9.1 %); el 2026-08-14 " in p.informe.fuera[
        "daily_session_agg", f"{BTC}/2026-08-14", "liquidaciones"]


async def test_lo_publico_que_se_aparta_mas_del_medio_por_ciento_deja_fuera_la_sesion_entera(entradas, monkeypatch) -> None:
    propio = entradas / PROD / "spot-propio.csv.gz"
    propio.unlink()
    pon_propios(entradas / PROD, 1.02)
    firma(entradas)
    clave = ("daily_session_agg", f"{BTC}/2026-09-24")
    async with esquema() as c:
        async def con(tope: float | None):
            if tope is not None:
                monkeypatch.setattr(pr, "DESACUERDO_MAXIMO", tope)
            p = pr.Preparacion(entradas, entradas / "publico", c)
            p.spot_espejo = {a: {} for a in pr.WS_SYMBOL_MAP.values()}
            await p.con_lo_publico()
            return p

        p = await con(None)
        motivo = p.informe.fuera[(*clave, "spot")]
        assert motivo.startswith("lo publico se aparta el 0.") and "nuestros 1620 minutos enteros" in motivo
        assert not any(clave[1] in x for x in p.informe.lineas) and any("2026-11-17" in x for x in p.informe.lineas)
        # el borde justo: igual al tope entra, un paso de flotante por encima no
        publicos = ps.minutos_publicos(entradas / "publico", "BTC", [date(2026, 9, 23), date(2026, 9, 24)])
        a, b = (int(x.timestamp()) for x in session_bounds(date(2026, 9, 24)))
        medida = ps.contrasta({k: m for k, m in ps.lee_minutos(propio)["BTC"].items() if a <= k[1] < b}, publicos)
        parte = medida["binance"].suma(medida["bybit"]).parte
        assert 0.005 < parte < 0.02
        assert (*clave, "spot") not in (await con(parte)).informe.fuera
        assert (*clave, "spot") in (await con(math.nextafter(parte, 0))).informe.fuera


async def test_con_el_5_min_vivo_del_18_de_agosto_esa_fila_tambien_sale(entradas) -> None:
    pon(entradas / PROD / "open_interest-viva.csv.gz", oi_de(cubos("2026-08-18T00:00", "2026-08-19T00:00")), pr.COL_OI, ",")
    firma(entradas)
    async with esquema() as c:
        p = pr.Preparacion(entradas, entradas / "publico", c)
        await p.oi()
    assert p.informe.fuera == {("daily_session_agg", f"{BTC}/2026-08-28", "liquidaciones"): p.informe.fuera[
        "daily_session_agg", f"{BTC}/2026-08-28", "liquidaciones"]}
    assert sum("/2026-08-18\t" in x for x in p.informe.lineas) == len(rd.OI)
