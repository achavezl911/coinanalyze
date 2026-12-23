"""L77-R · tools/archivo/repone_oi.py: de que instante es cada lectura publica, las barras que medimos y Bybit entre Binance.

Binance publico del 2026-07-21 al 11-15 cada lectura con la etiqueta 5 min atrasada, y entre el 12-16 y el 12-22 volvio a sacar esos
ficheros con la buena: el mismo dia puede estar en una carpeta de las dos maneras.
"""
from __future__ import annotations

import csv
import gzip
import hashlib
import io
import random
from datetime import UTC, date, datetime, timedelta

import pytest
import test_repone_oi as base
import test_repone_oi_historia as hist
from test_repone_oi import (
    BTC,
    CINCO,
    DESDE,
    ETH,
    SHA,
    SOL,
    _dia,
    bolsa,
    precio,
    r,
    vecinos,
    velas_de,
    verdad,
    zip_de,
)

corre, corre_historia = base.corre, hist.corre
CERO = timedelta(0)
DIA = date(2026, 11, 16)


def servida(atraso, *, solo=("BTCUSDT", "ETHUSDT", "SOLUSDT"), velas=precio):
    """La bolsa, con la etiqueta de cada lectura `atraso(ts)` cubos por detras de su instante."""
    def pide(url: str) -> bytes:
        nombre = url.rsplit("/", 1)[1]
        par, que, resto = nombre.partition("-1m-" if "-1m-" in nombre else "-metrics-")
        if not que or par not in solo:
            return bolsa(url)
        dia = date.fromisoformat(resto[:10])
        crudo = zip_de(dia, par, atraso=atraso) if que == "-metrics-" else velas_de(dia, par, velas)
        return crudo if nombre.endswith(".zip") else f"{hashlib.sha256(crudo).hexdigest()}  {nombre[:-9]}\n".encode()
    return pide


def lecturas(k: int = 0, dia: date = DIA) -> dict[datetime, float]:
    return {ts: precio(ts + k * CINCO) for ts in _dia(dia)}


def minutos(dia: date = DIA, precio=precio) -> dict[datetime, float]:
    return {ts: precio(ts) for ts in _dia(dia)}


# ----------------------------------------------------------------- un dia


@pytest.mark.parametrize("k", [0, 1])
def test_el_precio_dice_el_instante_y_el_orden_da_igual(k) -> None:
    pares = list(lecturas(k).items())
    random.Random(3).shuffle(pares)  # noqa: S311
    assert r.desfase_de(dict(pares), minutos()) == k * CINCO


@pytest.mark.parametrize("k", [-1, 2])
def test_otro_desfase_no_se_toma_por_uno_de_los_dos(k) -> None:
    assert "su precio no dice de que instante es" in r.desfase_de(lecturas(k), minutos())


def test_el_ganador_a_un_lado_y_al_otro_del_margen() -> None:
    """Las velas suben el 1 % en cada cubo; la lectura se queda a una parte de lo que hay de T a T+5."""
    velas = {ts: 1.01**i for i, ts in enumerate(_dia(DIA))}
    for parte, dice in ((0.33, CERO), (0.34, None), (0.5, None), (0.66, None), (0.67, CINCO)):
        dicho = r.desfase_de({ts: velas[ts] * (1 + 0.01 * parte) for ts in _dia(DIA)}, velas)
        assert dicho == dice if dice is not None else "su precio no dice" in dicho, parte


def test_un_dia_sin_movimiento_o_con_pocas_lecturas_o_sin_velas_no_se_decide() -> None:
    quieto = dict.fromkeys(_dia(DIA), 100.0)
    assert "su precio no dice" in r.desfase_de({ts: 100.01 for ts in quieto}, quieto)
    pares = list(lecturas().items())
    assert r.desfase_de(dict(pares[:144]), minutos()) == CERO
    assert "solo 143 lecturas" in r.desfase_de(dict(pares[:143]), minutos())
    assert "solo 0 lecturas" in r.desfase_de(lecturas(), {})


@pytest.mark.parametrize("hora", [1, 5, 12, 20, 23])
@pytest.mark.parametrize("sentido", [0, 1])
def test_un_cambio_a_mitad_del_dia_se_ve(hora, sentido) -> None:
    corte = datetime(DIA.year, DIA.month, DIA.day, hora, tzinfo=UTC)
    dicho = r.desfase_de({ts: precio(ts + CINCO * (sentido if ts < corte else 1 - sentido)) for ts in _dia(DIA)}, minutos())
    assert isinstance(dicho, str), dicho


# ----------------------------------------------------------------- extrae


def test_con_la_etiqueta_corrida_salen_las_mismas_filas(corre, tmp_path, monkeypatch) -> None:  # noqa: F811
    _, _, bien = corre(tablas=("open_interest",))
    for f in corre.publico.iterdir():
        f.unlink()
    monkeypatch.setattr(r.extrae, "__kwdefaults__", {"pide": servida(lambda ts: 1)})
    rc, dicho, corrida = corre(tablas=("open_interest",))
    assert rc == 0 and "cada lectura es de +5 min de su etiqueta" in dicho, dicho
    assert [(b.clave, b.valores) for b in corrida] == [(b.clave, b.valores) for b in bien] and len(bien) == 312


def test_si_la_etiqueta_se_arregla_entre_dos_dias_no_se_pierde_ni_se_corre_nada(corre, monkeypatch) -> None:  # noqa: F811
    """Como el 11-15 y el 11-16: la ultima del dia corrido y la primera del bueno son la misma foto."""
    monkeypatch.setattr(r.extrae, "__kwdefaults__", {"pide": servida(lambda ts: ts.date() <= DIA)})
    rc, dicho, barras = corre(tablas=("open_interest",))
    assert rc == 0 and "del 2026-11-17 al 2026-11-19, cada lectura es de +0" in dicho and len(barras) == 312
    for b in barras:
        assert (b.valores[0], b.valores[3]) == pytest.approx((verdad(b.ts, b.tabla)["oi_open"], verdad(b.ts, b.tabla)["oi_close"]), rel=1e-12)


def test_si_se_estropea_entre_dos_dias_faltan_las_dos_barras_de_esa_foto(corre, monkeypatch) -> None:  # noqa: F811
    """Como el 07-20 y el 07-21: la de las 00:00 no la trae nadie."""
    monkeypatch.setattr(r.extrae, "__kwdefaults__", {"pide": servida(lambda ts: ts.date() > DIA)})
    rc, dicho, barras = corre(tablas=("open_interest",))
    cero = datetime(2026, 11, 17, tzinfo=UTC)
    assert rc == 0 and "6 barras se quedan sin dato" in dicho
    assert {b.ts for b in barras} == {DESDE + i * CINCO for i in range(104)} - {cero - CINCO, cero}


@pytest.mark.parametrize("como", ["ambiguo", "a mitad"])
def test_el_dia_sin_instante_no_sale_y_se_dice_por_que(corre, monkeypatch, como) -> None:  # noqa: F811
    medio = datetime(2026, 11, 16, 12, tzinfo=UTC)
    pide = (servida(lambda ts: 0.5 if ts.date() == DIA else 0) if como == "ambiguo" else servida(lambda ts: ts.date() == DIA and ts < medio))
    monkeypatch.setattr(r.extrae, "__kwdefaults__", {"pide": pide})
    rc, dicho, barras = corre(tablas=("open_interest",))
    motivo = "su precio no dice de que instante es" if como == "ambiguo" else "la etiqueta cambia de instante dentro del dia"
    assert rc == 3 and dicho.count(f"2026-11-16 no vale: {motivo}") == 3, dicho
    assert {b.ts for b in barras} == {datetime(2026, 11, 17, tzinfo=UTC), datetime(2026, 11, 17, 0, 5, tzinfo=UTC)}


def test_un_escalon_fijo_no_cambia_lo_que_mejor_casa(corre, tmp_path) -> None:  # noqa: F811
    """Lo que guarda el proveedor de ETH va un 0,077 % por encima de lo publicado."""
    def alto(ts, tabla):
        return {k: v * 1.0025 for k, v in verdad(ts, tabla).items()}
    rc, dicho, barras = corre(csvs={"open_interest": vecinos(tmp_path / "v.csv", "open_interest", de=alto)})
    assert rc == 0 and len(barras) == 312, dicho


# ----------------------------------------------------------------- la historia


def test_la_historia_sale_igual_con_la_etiqueta_de_las_dos_maneras(corre_historia) -> None:  # noqa: F811
    _, _, (bien,) = corre_historia()
    for f in corre_historia.publico.iterdir():
        f.unlink()
    rc, dicho, (corrida,) = corre_historia(pide=servida(lambda ts: 1))
    assert rc == 0, dicho
    assert [(x.tabla, x.clave, x.barras) for x in corrida] == [(x.tabla, x.clave, x.barras) for x in bien]


def test_la_primera_barra_del_tramo_sale_con_la_etiqueta_atrasada(corre_historia, tmp_path) -> None:  # noqa: F811
    """Su foto de las 00:00 esta en el fichero de la vispera, que aqui ningun cierre guardado hace leer."""
    ses = hist.sesiones(tmp_path / "x.csv", primero=date(2026, 6, 20), n=20)
    ses.write_text("".join(x for x in ses.read_text().splitlines(True) if "2026-06-27" not in x and "2026-06-28" not in x))
    rc, dicho, (leidos,) = corre_historia(ses=ses, pide=servida(lambda ts: 1))
    assert rc == 0, dicho
    assert {len(x.barras) for x in leidos} == {288}


def test_el_juez_se_pone_rojo_con_la_etiqueta_corrida(corre_historia, monkeypatch) -> None:  # noqa: F811
    """Aunque nadie corrigiera el instante. Con los cierres a 0,26 % como mucho, el tope solo no la veia."""
    monkeypatch.setattr(r, "desfase_de", lambda precios, velas: CERO)
    monkeypatch.setattr(r, "P99_MAXIMO", 5)
    rc, dicho, (leidos,) = corre_historia(pide=servida(lambda ts: 1))
    assert rc == 3 and {x.tabla for x in leidos} == {"oi_bybit"} and "2026-T3: lo guardado no casa mejor con la foto de su instante" in dicho


def test_el_juez_se_pone_rojo_con_el_cierre_en_otro_instante(corre_historia, tmp_path) -> None:  # noqa: F811
    from app.daily_agg import session_bounds

    rc, dicho, (leidos,) = corre_historia(ses=hist.sesiones(tmp_path / "x.csv", ventana=session_bounds))  # las de junio, no
    assert rc == 3 and {x.tabla for x in leidos} == {"oi_bybit"} and "2026-T2: " in dicho.split("PARA open_interest")[1]


def test_un_dia_ambiguo_no_sale_y_los_demas_si(corre_historia) -> None:  # noqa: F811
    malo = date(2026, 6, 30)
    rc, dicho, (leidos,) = corre_historia(pide=servida(lambda ts: 0.5 if ts.date() == malo else 0, solo=("BTCUSDT",)))
    assert rc == 3 and f"open_interest no se escribe {BTC} {malo}: su precio no dice" in dicho
    for x in leidos:
        if (x.tabla, x.symbol) != ("open_interest", BTC):
            assert len(x.barras) == 288
        elif x.dia == malo:
            assert not x.barras and "no se escribe: su precio no dice" in x.fuente
        else:  # la ultima barra de la vispera pide la foto de las 00:00, que es del dia malo
            assert len(x.barras) == (287 if x.dia == malo - timedelta(days=1) else 288)


def test_lo_que_medimos_va_primero_y_tal_cual(corre_historia) -> None:  # noqa: F811
    """Y un agujero entre los nuestros sale de lo publico, y se dice."""
    una = hist.medianoche(hist.HASTA) + 100 * CINCO
    propias = {k: {ts: p for ts, p in v.items() if ts != una} for k, v in hist.nuestras(desde=hist.medianoche(date(2026, 7, 1)), n=576).items()}
    rc, dicho, (leidos,) = corre_historia(propias=propias)
    assert rc == 0 and dicho.count("2026-07-02, 1 barras que no medimos salen de lo publico") == 6
    for x in leidos:
        for ts, v in x.barras.items():
            if p := propias[x.tabla, x.symbol].get(ts):
                assert v == p.valores
            else:
                assert v[1:3] == (max(v[0], v[3]), min(v[0], v[3]))
    del_uno = {(x.tabla, x.symbol): x for x in leidos if x.dia == date(2026, 7, 1)}
    assert all(x.fuente == "288 propias (espejo)" and x.origen == SHA for x in del_uno.values())


@pytest.mark.parametrize(("salto", "quedan"), [(1.249, 4), (1.251, 2)])
def test_un_salto_de_bybit_entre_binance_deja_fuera_su_trimestre(corre_historia, salto, quedan) -> None:  # noqa: F811
    """El cierre del 06-30 es la foto de las 00:00 del 07-01: hasta ella, inclusive, Bybit en otra unidad."""
    corte = hist.medianoche(date(2026, 7, 1))

    def pide(url: str) -> bytes:
        crudo = bolsa(url)
        if "open-interest" not in url or "ETHUSDT" not in url:
            return crudo
        sobre = r.json.loads(crudo)
        for f in sobre["result"]["list"]:
            if datetime.fromtimestamp(int(f["timestamp"]) / 1000, UTC) <= corte:
                f["openInterest"] = repr(float(f["openInterest"]) * salto)
        return r.json.dumps(sobre).encode()
    rc, dicho, ficheros = corre_historia(pide=pide)
    dias = {t: {x.dia for f in ficheros for x in f if x.tabla == t} for t in r.TABLAS}
    assert len(dias["open_interest"]) == 4 and len(dias["oi_bybit"]) == quedan and rc == (0 if quedan == 4 else 3), dicho
    assert ("da un salto en 2026-T2: ese trimestre y los anteriores se quedan fuera" in dicho) is (quedan == 2)


def test_desde_por_omision_es_el_borde_de_la_poda_mas_catorce_dias(monkeypatch, capsys) -> None:
    class Reloj(datetime):
        @classmethod
        def now(cls, tz=None):
            return datetime(2026, 12, 25, 23, 59, tzinfo=tz)
    monkeypatch.setattr(r, "datetime", Reloj)
    comun = ["extrae-historia", "--hasta", "2026-08-18", "--publico", "p", "--propias", "p", "--salida", "s"]
    assert r.argumentos(comun).desde == date(2026, 1, 8) and "--desde 2026-01-08: la poda borra a los 365 dias" in capsys.readouterr().out
    assert r.argumentos([*comun, "--poda", "364"]).desde == date(2026, 1, 9)
    assert r.argumentos([*comun, "--desde", "2026-07-01"]).desde == date(2026, 7, 1)
    assert "365" in (r.AQUI.parents[2] / "harness/checks/K104-tablas.tsv").read_text() and r.PODA_DIAS == 365


# ----------------------------------------------------------------- la carpeta de lo que medimos


def _carpeta(raiz, cambia=None) -> None:
    prod = raiz / "produccion-20261222"
    prod.mkdir(parents=True)
    horas = [r.pr.NODO_DESDE + timedelta(hours=i) for i in range(104)]
    primera = datetime(2026, 8, 13, 16, 55, tzinfo=UTC)
    for tabla, carpeta in (("open_interest", "oi"), ("oi_bybit", "oi-bybit")):
        def fila(ts, s, tabla=tabla):
            v = {**verdad(ts, tabla), **((cambia or {}).get((tabla, ts), {}))}
            return [f"{ts.astimezone(r.pr.datetime.fromisoformat('2026-08-13T00:00:00-06:00').tzinfo):%Y-%m-%d %H:%M:%S}-06", s, "5min", *map(repr, v.values())]
        texto = io.StringIO()
        w = csv.writer(texto, delimiter="\t", lineterminator="\n")
        w.writerow(r.pr.COL_OI)
        w.writerows(fila(primera + i * CINCO, s) for s in (BTC, ETH, SOL) for i in range(3))
        (prod / f"esp-{tabla}.tsv.gz").write_bytes(gzip.compress(texto.getvalue().encode()))
        for h in horas:
            f = raiz / carpeta / f"{h:%Y-%m-%d}" / f"{tabla}-{h:%Y%m%dT%H}Z.tsv.gz"
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_bytes(gzip.compress("".join(
                "\t".join([f"{ts:%Y-%m-%d %H:%M:%S}+00", s, "5min", *map(repr, verdad(ts, tabla).values())]) + "\n"
                for ts in (h + i * CINCO for i in range(12)) for s in (BTC, ETH, SOL)).encode()))
    for donde, ficheros in ((prod, prod.glob("*.gz")), (raiz, [f for c in ("oi", "oi-bybit") for f in (raiz / c).rglob("*.gz")])):
        (donde / "SHA256SUMS").write_text("".join(f"{hashlib.sha256(f.read_bytes()).hexdigest()}  {f.relative_to(donde)}\n" for f in sorted(ficheros)))


def test_lee_el_espejo_y_el_archivo_al_mismo_bit_y_con_su_zona(tmp_path) -> None:
    _carpeta(tmp_path / "e")
    propias = r.lee_propias(tmp_path / "e")
    for (tabla, _), v in propias.items():
        assert (min(v), max(v), len(v)) == (datetime(2026, 8, 13, 16, 55, tzinfo=UTC), datetime(2026, 8, 18, 0, 55, tzinfo=UTC), 1 + 104 * 12)
        assert all(p.valores == tuple(verdad(ts, tabla).values()) for ts, p in v.items())
        assert [v[k].de for k in sorted(v)][:4] == ["espejo del 2026-08-13"] * 3 + ["archivo horario"]
        assert len({p.origen for p in v.values()}) == 2
    assert len(propias) == 6


def test_si_el_espejo_y_el_archivo_no_dicen_lo_mismo_o_falta_algo_para(tmp_path) -> None:
    _carpeta(tmp_path / "a", {("oi_bybit", datetime(2026, 8, 13, 17, 0, tzinfo=UTC)): {"oi_close": 5.0}})
    with pytest.raises(r.Para, match="dos fuentes no dicen lo mismo"):
        r.lee_propias(tmp_path / "a")
    _carpeta(tmp_path / "b", {("oi_bybit", datetime(2026, 8, 13, 16, 55, tzinfo=UTC)): {"oi_close": 0.0}})
    with pytest.raises(r.Para, match="no es una cantidad"):
        r.lee_propias(tmp_path / "b")
    _carpeta(tmp_path / "c")
    next((tmp_path / "c/oi/2026-08-15").iterdir()).unlink()
    with pytest.raises(r.Para, match="falta o no es el de SHA256SUMS"):
        r.lee_propias(tmp_path / "c")


def test_un_dia_entero_nuestro_sale_aunque_lo_publico_no_diga_su_instante(corre_historia) -> None:  # noqa: F811
    propias = hist.nuestras(desde=hist.medianoche(date(2026, 7, 1)), n=576)
    rc, _, (leidos,) = corre_historia(propias=propias, pide=servida(lambda ts: 0.5 if ts.date() == date(2026, 7, 1) else 0))
    assert rc == 0 and all(len(x.barras) == (287 if x.dia == date(2026, 6, 30) and x.tabla == "open_interest" else 288) for x in leidos)
