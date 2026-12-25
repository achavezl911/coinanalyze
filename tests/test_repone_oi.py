"""L63-OI · tools/archivo/repone_oi.py sin base: leer lo publico, juzgarlo contra lo guardado, montar el fichero y leerlo.

Lo publico es de mentira, con la forma de lo real bajado el 2026-12-22: el CSV de metrics viene desordenado, el .CHECKSUM trae
«huella  nombre», y Bybit da en cada foto openInterest y singleOpenInterest (la mitad).
"""
from __future__ import annotations

import csv
import hashlib
import io
import json
import math
import random
import sys
import urllib.error
import urllib.parse
import zipfile
from datetime import UTC, date, datetime
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools/archivo"))
import repone_oi as r  # noqa: E402

BTC, ETH, SOL = r.rd.SIMBOLOS
CINCO = r.CINCO
DESDE, HASTA = datetime(2026, 11, 16, 15, 30, tzinfo=UTC), datetime(2026, 11, 17, 0, 10, tzinfo=UTC)
TRAMO = ["--desde", "2026-11-16T15:30Z", "--hasta", "2026-11-17T00:10Z"]
SHA = "a" * 64


def contratos(ts: datetime, tabla: str) -> float:
    i = ts.timestamp() / 300
    return round((90000 if tabla == "open_interest" else 60000) * (1 + 0.004 * math.sin(i * 0.9) + 0.02 * math.sin(i / 200)), 3)


def precio(ts: datetime) -> float:
    i = ts.timestamp() / 300
    return round(60000 * (1 + 0.003 * math.sin(i * 1.7) + 0.03 * math.sin(i / 90)), 1)


def verdad(ts: datetime, tabla: str) -> dict[str, float]:
    """La barra como la guarda el proveedor: contratos por UN precio, el del final. Dentro hubo algo mas de recorrido."""
    fin = precio(ts + CINCO)
    o, c = contratos(ts, tabla) * fin, contratos(ts + CINCO, tabla) * fin
    return {"oi_open": o, "oi_high": max(o, c) * 1.0005, "oi_low": min(o, c) * 0.9995, "oi_close": c}


def _dia(dia: date) -> list[datetime]:
    return [datetime(dia.year, dia.month, dia.day, tzinfo=UTC) + i * CINCO for i in range(288)]


def zip_de(dia: date, par: str = "BTCUSDT", quita=(), cambia=None, atraso=lambda ts: 0) -> bytes:
    """`atraso`: etiqueta -> cuantos cubos va por detras de su instante."""
    filas = [[f"{ts:%Y-%m-%d %H:%M:%S}", par, f"{contratos(ts + atraso(ts) * CINCO, 'open_interest'):.16f}",
              f"{contratos(ts + atraso(ts) * CINCO, 'open_interest') * precio(ts + atraso(ts) * CINCO):.16f}", "1.6", "1.5", "1.4", "1.1"]
             for ts in _dia(dia) if ts not in quita]
    for ts, columna, valor in cambia or ():
        next(f for f in filas if f[0] == f"{ts:%Y-%m-%d %H:%M:%S}")[columna] = valor
    random.Random(7).shuffle(filas)  # noqa: S311
    texto = io.StringIO()
    csv.writer(texto, lineterminator="\n").writerows([[
        "create_time", "symbol", "sum_open_interest", "sum_open_interest_value", "count_toptrader_long_short_ratio",
        "sum_toptrader_long_short_ratio", "count_long_short_ratio", "sum_taker_long_short_vol_ratio"], *filas])
    return _zip(f"{par}-metrics-{dia}.csv", texto.getvalue())


def _zip(nombre: str, texto: str) -> bytes:
    crudo = io.BytesIO()
    with zipfile.ZipFile(crudo, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr(zipfile.ZipInfo(nombre), texto)
    return crudo.getvalue()


def velas_de(dia: date, par: str = "BTCUSDT", precio=precio) -> bytes:
    """Las 1.440 de un minuto; entre dos cubos, a mitad de camino."""
    filas = ["open_time,open,high,low,close,volume"]
    for ts in _dia(dia):
        for m in range(5):
            abre = precio(ts) * (1 - m / 5) + precio(ts + CINCO) * m / 5
            filas.append(f"{(int(ts.timestamp()) + 60 * m) * 1000},{abre!r},1,1,1,1")
    return _zip(f"{par}-1m-{dia}.csv", "\n".join(filas) + "\n")


def _bybit(par: str, lista: list) -> bytes:
    return json.dumps({"retCode": 0, "retMsg": "OK", "result": {"symbol": par, "category": "linear", "list": lista}}).encode()


def bolsa(url: str) -> bytes:
    """Contesta como las dos bolsas."""
    u = urllib.parse.urlsplit(url)
    if u.netloc == "data.binance.vision":
        nombre = u.path.rsplit("/", 1)[1]
        par, que, resto = nombre.partition("-1m-" if "-1m-" in nombre else "-metrics-")
        crudo = {"-1m-": velas_de, "-metrics-": zip_de}[que](date.fromisoformat(resto[:10]), par)
        return crudo if nombre.endswith(".zip") else f"{hashlib.sha256(crudo).hexdigest()}  {nombre[:-9]}\n".encode()
    q = dict(urllib.parse.parse_qsl(u.query))
    a, b = (int(q[k]) for k in (("start", "end") if u.path.endswith("kline") else ("startTime", "endTime")))
    marcas = [datetime.fromtimestamp(ms / 1000, UTC) for ms in range(a, b, 300_000)][::-1]  # de la mas nueva a la mas vieja
    if u.path.endswith("kline"):
        return _bybit(q["symbol"], [[str(int(t.timestamp()) * 1000), str(precio(t)), "9e9", "1", "5", "1", "1"] for t in marcas])
    assert len(marcas) <= int(q["limit"]) <= 200, "la bolsa recorta a 200"
    return _bybit(q["symbol"], [{"openInterest": f"{contratos(t, 'oi_bybit'):.8f}", "timestamp": str(int(t.timestamp()) * 1000),
                                 "singleOpenInterest": f"{contratos(t, 'oi_bybit') / 2:.8f}"} for t in marcas])


def vecinos(ruta: Path, tabla: str, *, desde=DESDE - r.VECINDAD, hasta=HASTA + r.VECINDAD, falta=lambda ts: DESDE <= ts < HASTA,
            de=verdad, simbolos=(BTC, ETH, SOL)) -> Path:
    with ruta.open("w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(["ts", "symbol", "interval", *r.CAMPOS])
        for s in simbolos:
            ts = desde
            while ts < hasta:
                if not falta(ts):
                    w.writerow([f"{ts:%Y-%m-%d %H:%M:%S}+00", s, "5min", *map(repr, de(ts, tabla).values())])
                ts += CINCO
    return ruta


@pytest.fixture
def corre(tmp_path, monkeypatch, capsys):
    """extrae con las dos bolsas de mentira -> (rc, lo que dice, barras o None)."""
    monkeypatch.setattr(r.extrae, "__kwdefaults__", {"pide": bolsa})
    publico = tmp_path / "publico"
    publico.mkdir()

    def _corre(*args, tablas=("open_interest", "oi_bybit"), csvs=None, tramo=TRAMO, baja=True):
        csvs = csvs or {t: vecinos(tmp_path / f"{t}.csv", t) for t in tablas}
        salida = tmp_path / "filas.tsv"
        salida.unlink(missing_ok=True)
        rc = r.main(["extrae", *tramo, "--publico", str(publico), *(["--baja"] if baja else []),
                     *(x for t, f in csvs.items() for x in ("--vecinos", f"{t}={f}")), "--salida", str(salida), *args])
        dicho = capsys.readouterr().out
        return rc, dicho, r.barras_de(salida.read_text(), "filas.tsv") if salida.exists() else None
    _corre.publico = publico
    return _corre


# ----------------------------------------------------------------- extrae


def test_el_hueco_entero_sale_y_casa_con_lo_que_habria_guardado_el_proveedor(corre, tmp_path) -> None:
    rc, dicho, barras = corre()
    assert rc == 0 and len(barras) == 624, dicho
    for b in barras:
        v = verdad(b.ts, b.tabla)
        assert b.valores[0] == pytest.approx(v["oi_open"], rel=1e-9) and b.valores[3] == pytest.approx(v["oi_close"], rel=1e-9)
        assert b.valores[1:3] == (max(b.valores[0], b.valores[3]), min(b.valores[0], b.valores[3]))
    for serie in {(b.tabla, b.symbol) for b in barras}:  # el borde exacto: ni 15:25 ni 00:10
        suyas = [b.ts for b in barras if (b.tabla, b.symbol) == serie]
        assert (min(suyas), max(suyas), len(suyas)) == (DESDE, HASTA - CINCO, 104)
    assert dicho.count("oi_close con la foto de +5 min: mediana=0.0000 %") == 6
    # el origen es la huella de cada fichero del que sale: la barra de las 23:55 cruza de dia y lleva los dos
    una = next(b for b in barras if b.tabla == "open_interest" and b.symbol == BTC and b.ts.hour == 23 and b.ts.minute == 55)
    assert una.origen.split(",") == [hashlib.sha256(zip_de(date(2026, 11, d))).hexdigest() for d in (16, 17)]
    crudo = (tmp_path / "filas.tsv").read_bytes()
    assert f"sha256={hashlib.sha256(crudo).hexdigest()}" in dicho
    corre(baja=False)  # y con los mismos ficheros, los mismos bytes
    assert (tmp_path / "filas.tsv").read_bytes() == crudo


def test_una_bolsa_que_no_casa_no_sale_y_la_otra_si(corre, tmp_path) -> None:
    def torcida(ts, tabla):
        return {k: x * (1.006 if tabla == "oi_bybit" and int(ts.timestamp()) // 300 % 50 == 0 else 1) for k, x in
                verdad(ts, tabla).items()}  # el 2 % de las barras, a 0,6 %: la mediana no lo ve y el p99 si
    rc, dicho, barras = corre(csvs={t: vecinos(tmp_path / f"{t}.csv", t, de=torcida) for t in r.TABLAS})
    assert rc == 3 and {b.tabla for b in barras} == {"open_interest"} and len(barras) == 312
    assert "PARA oi_bybit: no sale ninguna fila suya" in dicho and "el p99 es 0.600 % y el tope 0.5 %" in dicho


@pytest.mark.parametrize(("parte", "rc"), [(1.0049, 0), (1.0051, 3)])
def test_el_tope_del_p99_a_un_lado_y_al_otro(corre, tmp_path, parte, rc) -> None:
    csvs = {"oi_bybit": vecinos(tmp_path / "v.csv", "oi_bybit", de=lambda ts, t: {
        k: x * (parte if int(ts.timestamp()) // 300 % 50 == 0 else 1) for k, x in verdad(ts, t).items()})}
    assert corre(csvs=csvs)[0] == rc


@pytest.mark.parametrize(("de", "motivo"), [
    (lambda ts, t: verdad(ts - CINCO, t), "oi_close con la foto de +0 min"),
    (lambda ts, t: {k: contratos(ts, t) * precio(ts) for k in r.CAMPOS}, "con la foto de +0 min"),
])
def test_si_casa_otro_campo_u_otro_desfase_no_sale(corre, tmp_path, de, motivo) -> None:
    rc, dicho, barras = corre(csvs={"open_interest": vecinos(tmp_path / "v.csv", "open_interest", de=de)})
    assert rc == 3 and barras is None and motivo in dicho and "no se escribe el fichero" in dicho


def test_sin_medio_dia_de_vecinos_a_cada_lado_no_se_juzga(corre, tmp_path) -> None:
    for n, rc in ((144, 0), (143, 3)):
        csvs = {"open_interest": vecinos(tmp_path / "v.csv", "open_interest", desde=DESDE - n * CINCO)}
        assert corre(csvs=csvs)[0] == rc
        csvs = {"open_interest": vecinos(tmp_path / "v.csv", "open_interest", hasta=HASTA + n * CINCO)}
        assert corre(csvs=csvs)[0] == rc


def test_media_hora_de_una_sola_bolsa(corre, tmp_path) -> None:
    """L77 · el hueco del 2026-10-27: seis barras, de 00:05 a 00:30, y solo de Binance. Cada una lleva el precio de su foto final,
    que esta en el mismo fichero que los contratos: no hace falta ninguna vela."""
    desde, hasta = (datetime(2026, 11, 17, 0, minuto, tzinfo=UTC) for minuto in (5, 35))
    csvs = {"open_interest": vecinos(tmp_path / "v.csv", "open_interest", desde=desde - r.VECINDAD, hasta=hasta + r.VECINDAD,
                                     falta=lambda ts: desde <= ts < hasta)}
    rc, dicho, barras = corre(csvs=csvs, tramo=["--desde", "2026-11-17T00:05Z", "--hasta", "2026-11-17T00:35Z"])
    assert rc == 0, dicho
    assert [(b.tabla, b.symbol, b.ts) for b in barras] == [("open_interest", s, desde + i * CINCO) for s in (BTC, ETH, SOL) for i in range(6)]
    for b in barras:
        assert b.valores[0] == pytest.approx(contratos(b.ts, b.tabla) * precio(b.ts + CINCO), rel=1e-12)
        assert b.valores[3] == pytest.approx(contratos(b.ts + CINCO, b.tabla) * precio(b.ts + CINCO), rel=1e-12)


def test_lo_que_ya_esta_en_el_tramo_no_sale(corre, tmp_path) -> None:
    una = DESDE + 7 * CINCO
    csvs = {"open_interest": vecinos(tmp_path / "v.csv", "open_interest", falta=lambda ts: DESDE <= ts < HASTA and ts != una)}
    _, _, barras = corre(csvs=csvs)
    assert len(barras) == 309 and una not in {b.ts for b in barras}


def test_lo_que_falta_fuera_del_tramo_pedido_no_sale(corre, tmp_path) -> None:
    csvs = {"open_interest": vecinos(tmp_path / "v.csv", "open_interest", falta=lambda ts: DESDE - CINCO <= ts <= HASTA)}
    _, _, barras = corre(csvs=csvs)
    assert (min(b.ts for b in barras), max(b.ts for b in barras), len(barras)) == (DESDE, HASTA - CINCO, 312)


def _planta_zip(publico: Path, crudo: bytes, dia: str = "2026-11-16", huella: str | None = None) -> None:
    nombre = f"BTCUSDT-metrics-{dia}.zip"
    (publico / nombre).write_bytes(crudo)
    (publico / f"{nombre}.CHECKSUM").write_text(f"{huella or hashlib.sha256(crudo).hexdigest()}  {nombre}\n")


@pytest.mark.parametrize("roto", ["ausente", "cero", "vacio", "valor en cero"])
def test_una_foto_que_falta_deja_sin_dato_sus_dos_barras(corre, roto) -> None:
    ts = datetime(2026, 11, 16, 18, 0, tzinfo=UTC)
    corre.publico.mkdir(exist_ok=True)
    _planta_zip(corre.publico, zip_de(ts.date(), quita={ts}) if roto == "ausente" else zip_de(ts.date(), cambia=[
        (ts, 3 if roto == "valor en cero" else 2, "" if roto == "vacio" else "0.0000000000000000")]))
    rc, dicho, barras = corre(tablas=("open_interest",))
    assert rc == 0 and "2 barras se quedan sin dato" in dicho
    faltan = {DESDE + i * CINCO for i in range(104)} - {b.ts for b in barras if b.symbol == BTC}
    assert faltan == {ts - CINCO, ts} and all(min(b.valores) > 0 for b in barras)


@pytest.mark.parametrize("caso", ["huella", "a medias", "otro par", "repetida distinta", "fuera de rejilla"])
def test_un_fichero_publico_malo_para(corre, caso) -> None:
    dia, ts = date(2026, 11, 16), datetime(2026, 11, 16, 18, 0, tzinfo=UTC)
    bueno = zip_de(dia)
    crudo = {"a medias": bueno[:len(bueno) // 2], "otro par": zip_de(dia, "ETHUSDT"),
             "repetida distinta": zip_de(dia, cambia=[(ts, 0, "2026-11-16 18:05:00")]),
             "fuera de rejilla": zip_de(dia, cambia=[(ts, 0, "2026-11-16 18:00:01")])}.get(caso, bueno)
    _planta_zip(corre.publico, crudo, huella="0" * 64 if caso == "huella" else None)
    rc, dicho, barras = corre(tablas=("open_interest",))
    assert rc == 2 and barras is None and "BTCUSDT-metrics-2026-11-16.zip" in dicho, dicho


def test_baja_repite_el_error_que_llega_con_un_200_y_no_guarda_nada_malo(tmp_path) -> None:
    pedidas = []

    def a_ratos(url):
        pedidas.append(url)
        return b'{"retCode":10016,"retMsg":"svc error","result":{}}' if len(pedidas) % 2 else bolsa(url)
    dias = [date(2026, 11, 16)]
    assert r.baja(tmp_path, [("oi_bybit", BTC)], dias, a_ratos, espera=lambda s: None) == 3 and len(pedidas) == 6
    assert r.baja(tmp_path, [("oi_bybit", BTC)], dias, a_ratos) == 0 and len(pedidas) == 6
    assert len(r.fotos_de(tmp_path, "oi_bybit", BTC, dias[0])) == 288

    def no_esta(url):
        raise urllib.error.HTTPError(url, 404, "Not Found", None, None)
    with pytest.raises(r.Para, match=r"CHECKSUM: no se pudo bajar .*404"):
        r.baja(tmp_path, [("open_interest", BTC)], dias, no_esta)
    with pytest.raises(r.Para, match="no es la respuesta de ETHUSDT"):
        r.baja(tmp_path, [("oi_bybit", ETH)], dias, lambda url: _bybit("BTCUSDT", []), espera=lambda s: None)
    assert len(list(tmp_path.iterdir())) == 3


# ----------------------------------------------------------------- el fichero


def linea(tabla="open_interest", clave=f"{BTC}/2026-11-16T15:30:00Z", o="2.0", h="3.0", b="2.0", c="3.0", fuente="publico",
          origen=SHA) -> str:
    return "\t".join((tabla, clave, o, h, b, c, fuente, origen))


def fichero(*lineas: str) -> str:
    return "\n".join(["\t".join(r.CABECERA), *lineas]) + "\n"


def test_el_orden_de_las_lineas_da_igual() -> None:
    lineas = [linea(clave=f"{s}/2026-11-16T{h}:30:00Z", tabla=t) for t in r.TABLAS for s in (SOL, BTC) for h in (17, 15, 16)]
    claves = [(b.tabla, b.clave, b.valores) for b in r.barras_de(fichero(*lineas), "f")]
    assert claves == [(b.tabla, b.clave, b.valores) for b in r.barras_de(fichero(*reversed(lineas)), "f")] and len(claves) == 12


@pytest.mark.parametrize(("texto", "motivo"), [
    (fichero(linea(), linea()), "f:3: open_interest .* ya esta en la linea 2"),
    (fichero(linea(), linea(h="9.0", o="9.0", b="3.0")), "ya esta en la linea 2"),
    (fichero(linea()).rstrip("\n"), "cortada"),
    (fichero(linea())[:-20] + "\n", "sha256 del origen"),
    (fichero(), "ninguna fila"),
    (linea() + "\n", "la cabecera no es"),
    (fichero(linea(tabla="liquidations")), "tabla fuera de la lista"),
    (fichero(linea(clave="XRPUSDT_PERP.A/2026-11-16T15:30:00Z")), "simbolo fuera de la lista"),
    (fichero(linea(clave=f"{BTC}/2026-11-16T15:31:00Z")), "bucket de 5 min"),
    (fichero(linea(clave=f"{BTC}/2026-11-16T15:30:00+01:00")), "bucket de 5 min"),
    (fichero(linea(o="0", b="0")), "no es una cantidad"),
    (fichero(linea(c="nan", h="nan")), "no es un numero finito"),
    (fichero(linea(h="3.1")), "el maximo y el minimo no se conocen"),
    (fichero(linea(b="1.9")), "el maximo y el minimo no se conocen"),
    (fichero(linea(fuente=" ")), "fuente vacia"),
    (fichero(linea() + "\tmas"), "9 campos en vez de 8"),
])
def test_un_fichero_malo_no_entra_ni_en_parte(texto, motivo) -> None:
    with pytest.raises(r.Para, match=motivo) as exc:
        r.barras_de(texto, "f")
    assert exc.value.rc == 2


def test_la_huella_es_la_de_los_bytes(tmp_path) -> None:
    f = tmp_path / "filas.tsv"
    f.write_text(fichero(linea(), linea(clave=f"{BTC}/2026-11-16T15:35:00Z")))
    huella = hashlib.sha256(f.read_bytes()).hexdigest()
    assert len(r.lee(f, huella)) == 2
    f.write_bytes(f.read_bytes()[:-90])  # cortado por la mitad de una linea
    for pedida, motivo in ((huella, "el sha256 es"), (huella[:-1], "no es una huella"),
                           (hashlib.sha256(f.read_bytes()).hexdigest(), "cortada")):
        with pytest.raises(r.Para, match=motivo):
            r.lee(f, pedida)


@pytest.mark.parametrize("args", [
    ["repone"], ["repone", "f"], ["repone", "f", "--sha256", SHA, "--deshace", "1"], ["repone", "--deshace", "1", "--sha256", SHA],
    ["repone", "--deshace", "0"], ["repone", "f", "--sha", SHA],
    ["extrae", "--desde", "2026-11-17T00:10Z", "--hasta", "2026-11-17T00:10Z", "--publico", "p", "--vecinos", "oi_bybit=v", "--salida", "s"],
    ["extrae", "--desde", "2026-11-17T00:11Z", "--hasta", "2026-11-17T00:20Z", "--publico", "p", "--vecinos", "oi_bybit=v", "--salida", "s"],
    ["extrae", *TRAMO, "--publico", "p", "--vecinos", "liquidations=v", "--salida", "s"],
    ["extrae", *TRAMO, "--publico", "p", "--vecinos", "oi_bybit=v", "--vecinos", "oi_bybit=w", "--salida", "s"],
])
def test_argumentos_malos(args) -> None:
    with pytest.raises(SystemExit) as exc:
        r.argumentos(args)
    assert exc.value.code == 2


def test_un_dia_sin_cerrar_no_se_pide(corre, tmp_path, monkeypatch) -> None:
    """El fichero de un dia sale cuando se cierra: lo que necesita una foto de hoy se queda sin dato, y lo demas sale."""
    class Reloj(datetime):
        @classmethod
        def now(cls, tz=None):
            return datetime(2026, 11, 17, 12, 0, tzinfo=tz)
    monkeypatch.setattr(r, "datetime", Reloj)
    monkeypatch.setattr(r, "VECINOS_MINIMOS", 0)
    csvs = {"open_interest": vecinos(tmp_path / "v.csv", "open_interest", hasta=datetime(2026, 11, 17, 11, 0, tzinfo=UTC))}
    rc, dicho, barras = corre(csvs=csvs)
    assert rc == 0 and max(b.ts for b in barras) == datetime(2026, 11, 16, 23, 50, tzinfo=UTC) and "9 barras se quedan sin dato" in dicho
    assert not list(corre.publico.glob("*2026-11-17*"))


# ----------------------------------------------------------------- L63O-N3: media pagina que llega como buena


def _corta(trozo: str, dejan: int, veces: int = 99):
    """La bolsa, pero la pagina que lleva `trozo` en su url trae solo `dejan` lecturas las primeras `veces`."""
    pedidas = []

    def _pide(url):
        if trozo not in url or "bybit" not in url:
            return bolsa(url)
        pedidas.append(url)
        r_ = json.loads(bolsa(url))
        if len(pedidas) <= veces:
            r_["result"]["list"] = r_["result"]["list"][:dejan]
        return json.dumps(r_).encode()
    _pide.pedidas = pedidas
    return _pide


@pytest.mark.parametrize("trozo, dejan, son", [
    ("open-interest", 72, 144), ("open-interest", 143, 144), ("open-interest", 0, 144), ("kline", 287, 288)])
def test_media_pagina_no_deja_nada_a_medias_y_el_rc_lo_dice(corre, monkeypatch, trozo, dejan, son) -> None:
    media = _corta(trozo, dejan)
    monkeypatch.setattr(r.extrae, "__kwdefaults__", {"pide": media})
    monkeypatch.setattr(r.baja, "__defaults__", (r.techo_red.pide, lambda s: None))
    rc, dicho, barras = corre(tablas=("oi_bybit",))
    assert rc == 2 and barras is None and f"trae {dejan} de sus {son} lecturas" in dicho, dicho
    assert len(media.pedidas) == 5
    cortas = [f.name for f in corre.publico.iterdir() if len(json.loads(f.read_text())["result"]["list"]) not in (144, 288)]
    assert cortas == [] and not list(corre.publico.glob("*.parte"))
    monkeypatch.setattr(r.extrae, "__kwdefaults__", {"pide": bolsa})  # la corrida siguiente la pide otra vez y sale entero
    rc, dicho, barras = corre(tablas=("oi_bybit",))
    assert rc == 0 and len(barras) == 312, dicho


def test_media_pagina_una_vez_se_pide_otra_y_sale_lo_mismo(corre, monkeypatch) -> None:
    _, _, enteras = corre(tablas=("oi_bybit",))
    for f in corre.publico.iterdir():
        f.unlink()
    monkeypatch.setattr(r.extrae, "__kwdefaults__", {"pide": _corta("open-interest", 100, veces=1)})
    monkeypatch.setattr(r.baja, "__defaults__", (r.techo_red.pide, lambda s: None))
    rc, _, barras = corre(tablas=("oi_bybit",))
    assert rc == 0 and barras == enteras


def test_la_media_que_dejo_una_corrida_de_antes_se_vuelve_a_pedir(corre) -> None:
    corre(tablas=("oi_bybit",))
    vieja = corre.publico / "bybit-oi-BTCUSDT-2026-11-16-2.json"
    entera = vieja.read_text()
    r_ = json.loads(entera)
    r_["result"]["list"] = r_["result"]["list"][:72]
    vieja.write_text(json.dumps(r_))
    rc, dicho, barras = corre(tablas=("oi_bybit",), baja=False)  # sin pedir nada, tampoco sale a medias
    assert rc == 2 and barras is None and f"{vieja.name}: no vale (ValueError: trae 72 de sus 144 lecturas)" in dicho, dicho
    rc, dicho, barras = corre(tablas=("oi_bybit",))
    assert rc == 0 and len(barras) == 312 and vieja.read_text() == entera, dicho
