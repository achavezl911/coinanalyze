"""L77 · tools/archivo/repone_oi.py extrae-historia: que dias salen, contra que se juzga la bolsa y como se parte el fichero.

Sin base ni red: las dos bolsas de mentira son las de test_repone_oi.py.
"""
from __future__ import annotations

import csv
import hashlib
import urllib.error
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import pytest
from test_repone_oi import (
    BTC,
    CINCO,
    ETH,
    SHA,
    SOL,
    _dia,
    bolsa,
    contratos,
    precio,
    r,
    verdad,
    zip_de,
)

DESDE, HASTA = date(2026, 6, 29), date(2026, 7, 2)
SERIES = (BTC, ETH, SOL)


def medianoche(dia: date) -> datetime:
    return datetime(dia.year, dia.month, dia.day, tzinfo=UTC)


def cierre(ts: datetime, tabla: str = "open_interest") -> float:
    return contratos(ts, tabla) * precio(ts)


def guardados(ruta: Path, que: str, filas) -> Path:
    with ruta.open("w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow([que, "symbol", "source", "oi_close"])
        w.writerows(filas)
    return ruta


def sesiones(ruta: Path, *, primero=date(2026, 6, 24), n=16, por=1.0001, paso=0, solo=None, simbolos=SERIES, ventana=r.ventana_de) -> Path:
    return guardados(ruta, "session_date", [
        (dia, s, "", repr(cierre(ventana(dia)[1] + paso * CINCO) * (por if solo in (None, dia) else 1)))
        for s in simbolos for dia in (primero + timedelta(days=i) for i in range(n))])


def dias(ruta: Path, *, n=6, fuente="bybit", por=1.0) -> Path:
    tabla = {"bybit": "oi_bybit", "coinalyze": "open_interest"}[fuente]
    return guardados(ruta, "day", [(dia, s, fuente, repr(cierre(medianoche(dia) + timedelta(days=1), tabla) * por))
                                   for s in SERIES for dia in (date(2026, 7, 1) + timedelta(days=i) for i in range(n))])


def nuestras(desde=None, n=286, por=1.0, tablas=tuple(r.TABLAS)) -> dict:
    """Lo que medimos: el ultimo dia del tramo menos sus dos primeras barras, con su recorrido de verdad."""
    return {(t, s): {ts: r.Propia(tuple(x * por for x in verdad(ts, t).values()), "espejo", SHA)
                     for ts in ((desde or medianoche(HASTA) + 2 * CINCO) + i * CINCO for i in range(n))} for t in tablas for s in SERIES}


@pytest.fixture
def corre(tmp_path, monkeypatch, capsys):
    publico = tmp_path / "publico"
    publico.mkdir()

    def _corre(*args, ses=None, dia=None, desde=DESDE, hasta=HASTA, pide=bolsa, propias=None):
        monkeypatch.setattr(r, "lee_propias", lambda carpeta: nuestras() if propias is None else propias)
        monkeypatch.setattr(r.extrae_historia, "__kwdefaults__", {"pide": pide})
        monkeypatch.setattr(r, "PAUSA_BYBIT_S", 0)
        salida = tmp_path / f"salida{len(list(tmp_path.iterdir()))}"
        rc = r.main(["extrae-historia", "--desde", str(desde), "--hasta", str(hasta), "--publico", str(publico), "--baja",
                     "--propias", "p", "--sesiones", str(ses or sesiones(tmp_path / "s.csv")), "--dias", str(dia or dias(tmp_path / "d.csv")),
                     "--salida", str(salida), *args])
        ficheros = sorted(salida.iterdir()) if salida.exists() else []
        return rc, capsys.readouterr().out, [r.dias_de(f.read_text(), f.name) for f in ficheros]
    _corre.publico = publico
    return _corre


def test_salen_todos_los_dias_de_lo_mas_nuevo_a_lo_mas_viejo_con_la_formula_del_proveedor(corre) -> None:
    rc, dicho, (leidos,) = corre()
    assert rc == 0, dicho
    assert [(x.dia, x.tabla, x.symbol) for x in leidos] == [
        (HASTA - timedelta(days=i), t, s) for i in range(4) for t in ("oi_bybit", "open_interest") for s in SERIES]
    for x in leidos:
        assert sorted(x.barras) == _dia(x.dia)
        for ts, (o, h, b, c) in x.barras.items():
            v = verdad(ts, x.tabla)
            assert (o, c) == pytest.approx((v["oi_open"], v["oi_close"]), rel=1e-12)
            propia = ts >= medianoche(HASTA) + 2 * CINCO
            assert (o, h, b, c) == tuple(v.values()) if propia else (h, b) == (max(o, c), min(o, c))
        assert x.fuente.startswith("286 propias (espejo); 2 con apertura") if x.dia == HASTA else "propias" not in x.fuente
    # y dice de que trimestre salio cada juicio: Bybit no tiene nada guardado del segundo
    assert "open_interest BTCUSDT_PERP.A: 2026-T2: mediana=0.0100 % peor=0.0100 % n=7; dispersion=0.0000 %" in dicho
    assert "oi_bybit BTCUSDT_PERP.A: 2026-T2: solo 0 cierres guardados con que comparar" in dicho


@pytest.mark.parametrize(("por", "rc"), [(1.00499, 0), (1.00501, 3)])
def test_el_tope_a_un_lado_y_al_otro_y_un_solo_dia_basta(corre, tmp_path, por, rc) -> None:
    malo = date(2026, 6, 26)
    dado, dicho, ficheros = corre(ses=sesiones(tmp_path / "x.csv", por=por, solo=malo))
    assert dado == rc, dicho
    tablas = {x.tabla for f in ficheros for x in f}
    assert tablas == ({"open_interest", "oi_bybit"} if rc == 0 else {"oi_bybit"})
    assert ("2026-T2: la peor diferencia es 0.501 %" in dicho) is (rc == 3)


@pytest.mark.parametrize(("como", "motivo"), [
    (dict(paso=1), "no casa mejor con la foto de su instante"),
    (dict(paso=-1), "no casa mejor con la foto de su instante"),
    (dict(primero=date(2026, 7, 1)), "2026-T2: hacen falta 5 cierres guardados y hay 0"),  # un trimestre del tramo sin juez
    (dict(n=11), "2026-T3: hacen falta 5 cierres guardados y hay 4"),
    (dict(simbolos=(BTC, ETH)), "SOLUSDT_PERP.A: 2026-T2: hacen falta 5"),  # una moneda para a las tres
])
def test_sin_juicio_o_con_mal_juicio_no_sale_la_tabla(corre, tmp_path, como, motivo) -> None:
    rc, dicho, ficheros = corre(ses=sesiones(tmp_path / "x.csv", **como))
    assert rc == 3 and motivo in dicho and {x.tabla for f in ficheros for x in f} == {"oi_bybit"}, dicho


@pytest.mark.parametrize(("antes", "suyo", "despues", "vale"), [
    (1, 0.69, 1, True), (1, 0.71, 1, False), (1, 1.4, 1, False),
    (1, 0.71, 9, False), (9, 0.71, 1, False),  # manda la de al lado que baila menos, este antes o despues
])
def test_el_juez_a_un_lado_y_al_otro_de_lo_que_puede_bailar_en_su_instante(antes, suyo, despues, vale) -> None:
    """Seis cierres, cada foto a mas y a menos un 0,02 % por lo suyo: en su instante, muy por debajo del tope, que aqui calla."""
    guardado, fotos = {}, {}
    for i in range(6):
        ts = medianoche(date(2026, 7, 2 + i))  # la del dia 1 es el cierre del 06-30, de otro trimestre
        guardado["day", ts] = 1e9
        for paso, baila in ((-1, antes), (0, suyo), (1, despues)):
            fotos[ts + paso * CINCO] = r.Foto(1.0, 1e9 / (1 + (-1) ** i * baila * 0.02 / 100), (SHA,))
    (dicho,), motivo = r.juzga(guardado, fotos, ["2026-T3"], exige=True)
    assert f"n=6; dispersion={suyo * 0.02:.4f} %, y con las fotos de al lado {antes * 0.02:.4f} y {despues * 0.02:.4f}" in dicho
    assert motivo == (None if vale else "2026-T3: lo guardado no casa mejor con la foto de su instante que con las de al lado")


def test_bybit_se_juzga_con_lo_suyo(corre, tmp_path) -> None:
    rc, dicho, (leidos,) = corre(dia=dias(tmp_path / "x.csv", por=1.0051))
    assert rc == 3 and {x.tabla for x in leidos} == {"open_interest"} and "PARA oi_bybit" in dicho
    # sin ningun cierre suyo guardado lo juzgan las barras que medimos, y sin ellas no sale
    assert corre(dia=dias(tmp_path / "y.csv", fuente="coinalyze"))[0] == 0
    for n, rc_ in ((144, 0), (143, 3)):
        rc, dicho, _ = corre(propias=nuestras(n=286, tablas=("open_interest",)) | nuestras(n=n, tablas=("oi_bybit",)))
        assert rc == rc_ and ("PARA oi_bybit" in dicho) is (rc_ == 3), dicho
    rc, dicho, (leidos,) = corre(propias=nuestras(tablas=("open_interest",)) | nuestras(por=1.0051, tablas=("oi_bybit",)))
    assert rc == 3 and {x.tabla for x in leidos} == {"open_interest"} and "contra las barras que medimos, el p99 es 0.510 %" in dicho
    rc, dicho, (leidos,) = corre(propias=nuestras(tablas=("oi_bybit",)) | nuestras(por=1.0051, tablas=("open_interest",)))
    assert rc == 3 and {x.tabla for x in leidos} == {"oi_bybit"}


def _con_ceros(ts: datetime, columna: int):
    """La bolsa, con la foto de `ts` de BTC a cero, y parciales (la mitad) en las dos horas de alrededor."""
    parciales = [(ts + timedelta(minutes=m), k, f"{v * 0.5:.8f}") for m in (-120, -5, 5, 120)
                 for k, v in ((2, contratos(ts + timedelta(minutes=m), "open_interest")), (3, cierre(ts + timedelta(minutes=m))))]

    def pide(url: str) -> bytes:
        if "BTCUSDT-metrics-" not in url or str(ts.date()) not in url:
            return bolsa(url)
        crudo = zip_de(ts.date(), cambia=[(ts, columna, "0.0000000000000000"), *parciales])
        return crudo if url.endswith(".zip") else f"{hashlib.sha256(crudo).hexdigest()}  BTCUSDT-metrics-{ts.date()}.zip\n".encode()
    return pide


@pytest.mark.parametrize("columna", [2, 3])
def test_un_cero_y_las_parciales_de_su_alrededor_no_se_escriben(corre, columna) -> None:
    cero = medianoche(date(2026, 6, 30)) + timedelta(hours=12)
    rc, dicho, (leidos,) = corre(pide=_con_ceros(cero, columna))
    assert rc == 0, dicho
    btc = {ts: v for x in leidos if (x.tabla, x.symbol) == ("open_interest", BTC) for ts, v in x.barras.items()}
    faltan = {ts for x in leidos if (x.tabla, x.symbol) == ("open_interest", BTC) for ts in _dia(x.dia)} - btc.keys()
    # fuera las fotos de 10:00 a 14:00, los dos bordes incluidos: con ellas, las barras de 09:55 a 14:00. Una mas alla, no
    assert faltan == {cero + i * CINCO for i in range(-25, 25)}
    assert all(v[3] == pytest.approx(cierre(ts + CINCO), rel=1e-12) for ts, v in btc.items())
    assert "1 lecturas a cero o rotas; 48 fotos apartadas" in dicho
    assert all(sorted(x.barras) == _dia(x.dia) for x in leidos if (x.tabla, x.symbol) != ("open_interest", BTC))


@pytest.mark.parametrize("como", ["cuerpo", 403, 429])
def test_al_primer_limite_de_bybit_se_para_y_despues_sigue(corre, como) -> None:
    pedidos = []

    def pide(url: str) -> bytes:
        if "api.bybit.com" in url:
            pedidos.append(url)
            if len(pedidos) == 5:
                if como == "cuerpo":
                    return b'{"retCode": 10006, "retMsg": "Too many visits!", "result": {}}'
                raise urllib.error.HTTPError(url, como, "limite", None, None)
        return bolsa(url)
    rc, dicho, ficheros = corre(pide=pide)
    assert rc == 2 and "Bybit pide parar" in dicho and len(pedidos) == 5 and not ficheros  # ni una llamada mas
    assert len([f for f in corre.publico.iterdir() if "bybit" in f.name]) == 4  # y lo bajado se queda
    rc, dicho, (leidos,) = corre(pide=pide)
    assert rc == 0 and len(leidos) == 24 and len(set(pedidos)) == len(pedidos) - 1  # solo se repite la que no llego


def test_las_llamadas_a_bybit_van_espaciadas_y_las_demas_no() -> None:
    esperas = []
    pide = r.con_calma(lambda url: b"{}", esperas.append)
    for url in (r.BYBIT + "kline?x", r.VISION.format(par="BTCUSDT", fichero="x"), r.VISION_VELAS.format(par="BTCUSDT", fichero="x"), r.BYBIT + "open-interest?x"):
        pide(url)
    assert esperas == [r.PAUSA_BYBIT_S] * 2 and r.PAUSA_BYBIT_S >= 2


def test_la_ultima_barra_del_tramo_usa_la_foto_del_dia_siguiente(corre) -> None:
    pedidos = []

    def pide(url: str) -> bytes:
        pedidos.append(url)
        return bolsa(url)
    corre(pide=pide)
    assert any(f"BTCUSDT-metrics-{HASTA + timedelta(days=1)}.zip" in u for u in pedidos)


def test_se_parte_por_dias_enteros_sin_pasar_del_tope(corre, monkeypatch) -> None:
    _, _, (todo,) = corre()
    dos_dias = sum(len(r.escribe_barras(x.dia, x.barras)) + 400 for x in todo if x.dia >= date(2026, 7, 1))
    monkeypatch.setattr(r, "TOPE_FICHERO", dos_dias)
    rc, _, ficheros = corre()
    assert rc == 0 and [sorted({x.dia for x in f}) for f in ficheros] == [[date(2026, 7, 1), HASTA], [DESDE, date(2026, 6, 30)]]


def test_el_tope_cabe_en_lo_que_recibe_coin_op() -> None:
    coin_op = (r.AQUI.parents[2] / "deploy/140/coin-op").read_text()
    assert "TOPE_DIARIO=$((4 * 1024 * 1024))" in coin_op
    assert r.TOPE_FICHERO + len("\t".join(r.CABECERA_DIA)) + 1 <= 4 * 1024 * 1024


# ----------------------------------------------------------------- el fichero


def linea(dia="2026-07-01", s=BTC, tabla="open_interest", barras=None, fuente="publico", sha=SHA) -> str:
    return "\t".join((tabla, f"{s}/{dia}", barras or " ".join(["2.0:3.0"] * 288), fuente, sha))


def fichero(*lineas: str) -> str:
    return "\n".join(["\t".join(r.CABECERA_DIA), *lineas]) + "\n"


def tres(dia="2026-07-01", **mas) -> list[str]:
    return [linea(dia, s, **mas) for s in SERIES]


def test_ida_y_vuelta_al_mismo_bit() -> None:
    dia = date(2026, 7, 1)
    barras = {ts: (o, max(o, c) * (1 + (i % 2) / 3e3), min(o, c) * (1 - (i % 3) / 7e3), c) for i, ts in enumerate(_dia(dia)) if i % 5
              for o, c in [(1e9 / 3 + i, 1e9 / 7 + i * 1.1)]}
    assert r.lee_barras(dia, r.escribe_barras(dia, barras)) == barras


@pytest.mark.parametrize(("texto", "motivo"), [
    (fichero(*tres())[:-1], "la ultima linea esta cortada"),
    ("otra\n", "la cabecera no es"),
    (fichero(), "ninguna fila"),
    (fichero(*tres(), linea()), "ya esta en la linea 2"),
    (fichero(*tres()[:2]), "no trae los mismos dias en las tres monedas"),
    (fichero(*tres("2026-07-01"), *tres("2026-07-03")), "se salta algun dia"),
    (fichero(*tres(barras=" ".join(["2.0:3.0"] * 287))), "287 barras en vez de 288"),
    (fichero(*tres(barras=" ".join(["0.0:3.0", *["2.0:3.0"] * 287]))), "no es una cantidad"),
    (fichero(*tres(barras=" ".join(["2.0:nan", *["2.0:3.0"] * 287]))), "no es un numero finito"),
    (fichero(*tres(barras=" ".join(["2.0", *["2.0:3.0"] * 287]))), "barra 0"),
    (fichero(*tres(barras=" ".join(["2.0:3.0:3.0", *["2.0:3.0"] * 287]))), "barra 0"),
    (fichero(*tres(barras=" ".join(["2.0:2.9:1.0:3.0", *["2.0:3.0"] * 287]))), "no cubren la apertura y el cierre"),
    (fichero(*tres(barras=" ".join(["2.0:3.0:2.1:3.0", *["2.0:3.0"] * 287]))), "no cubren la apertura y el cierre"),
    (fichero(*tres(tabla="ohlcv")), "tabla fuera de la lista"),
    (fichero(*tres("2026-7-1")), "no es symbol/AAAA-MM-DD"),
    (fichero(*tres(sha="x")), "sha256 del origen invalido"),
    (fichero(*tres(fuente=" ")), "fuente vacia"),
])
def test_un_fichero_malo_no_entra_ni_en_parte(texto, motivo) -> None:
    with pytest.raises(r.Para, match=motivo) as exc:
        r.dias_de(texto, "f")
    assert exc.value.rc == 2


def test_el_orden_de_las_lineas_da_igual() -> None:
    lineas = [*tres("2026-07-01"), *tres("2026-07-02")]
    assert {(x.symbol, x.dia) for x in r.dias_de(fichero(*lineas[::-1]), "f")} == {(x.symbol, x.dia) for x in r.dias_de(fichero(*lineas), "f")}


@pytest.mark.parametrize("args", [
    ["extrae-historia", "--desde", "2026-07-02", "--hasta", "2026-07-01", "--publico", "p", "--propias", "p", "--salida", "s"],
    ["extrae-historia", "--desde", "2026-07-02", "--hasta", "AYER", "--publico", "p", "--propias", "p", "--salida", "s"],
    ["extrae-historia", "--desde", "hoy", "--hasta", "2026-07-01", "--publico", "p", "--propias", "p", "--salida", "s"],
    ["extrae-historia", "--desde", "2026-07-01", "--hasta", "2026-07-01", "--publico", "p", "--salida", "s"],  # sin las nuestras
    ["repone-historia"], ["repone-historia", "f"], ["repone-historia", "f", "--sha256", SHA, "--deshace", "1"],
    ["repone-historia", "--deshace", "1", "--lotes", "2"], ["repone-historia", "f", "--sha256", SHA, "--lotes", "0"],
    ["repone", "f", "--sha256", SHA, "--lotes", "2"]])
def test_argumentos_malos(args, reloj, monkeypatch) -> None:
    monkeypatch.setattr(r, "datetime", datetime)  # el ya parado: un solo dia para la prueba y para la herramienta
    ayer = str(datetime.now(UTC).date() - timedelta(days=1))  # aqui y no arriba: importar no lee el reloj
    args = [ayer if a == "AYER" else a for a in args]
    with pytest.raises(SystemExit) as exc:
        r.argumentos(args)
    assert exc.value.code == 2
