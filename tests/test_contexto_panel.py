"""T56-B · las reglas de /api/correlacion y /api/estacional sin base de datos: los bordes, uno a cada lado, y los ficheros congelados.
Contra Postgres y contra otra cuenta, tests/test_contexto_panel_postgres.py."""

from __future__ import annotations

import asyncio
import csv
import hashlib
import json
import math
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import pytest

from app import contexto_congelado, correlacion, daily_agg, estacional
from app.config import get_settings
from app.contexto_congelado import CORRELACION, PERFIL, congelado
from app.correlacion_pasada import TRAMO, tramos
from scripts import contexto_congela as guion

RAIZ = Path(__file__).resolve().parents[1]
TABLAS = RAIZ / "investigacion/2026-12-contexto"
DIA, MIN = timedelta(days=1), timedelta(minutes=1)
D = date(2026, 3, 10)  # martes


def en(d: date, h: int = 0, m: int = 0, s: int = 0) -> datetime:
    return datetime(d.year, d.month, d.day, h, m, s, tzinfo=UTC)


# ------------------------------------------------------------------------------------------------------------- la correlación
def test_una_serie_quieta_no_tiene_correlacion():
    assert correlacion.pearson([1.0, 1.0, 1.0], [1.0, 2.0, 3.0]) is None and correlacion.pearson([1.0], [2.0]) is None
    assert correlacion.pearson([1.0, 2.0, 3.0], [2.0, 4.0, 6.0]) == pytest.approx(1) and correlacion.pearson([1.0, 2.0, 3.0], [3.0, 2.0, 1.0]) == pytest.approx(-1)


def test_la_media_es_la_de_fisher_y_un_1_exacto_no_la_revienta():
    assert correlacion.media_fisher([0.9, 0.1]) == pytest.approx(math.tanh((math.atanh(0.9) + math.atanh(0.1)) / 2)) != pytest.approx(0.5)
    assert 0.99 < correlacion.media_fisher([1.0, 1.0]) < 1 and math.isfinite(correlacion.media_fisher([1.0, -0.5]))


def test_el_percentil_cuenta_los_menores_y_medio_empate():
    assert [correlacion.percentil(x, [0.1, 0.2, 0.3, 0.4]) for x in (0.0, 0.1, 0.25, 0.4, 0.5)] == [0.0, 12.5, 50.0, 87.5, 100.0]


@pytest.mark.parametrize(("segundos", "ultima", "n"), [(419, None, 0), (420, None, 1), (719, None, 1), (720, None, 2), (300, 0, 1), (0, None, 0)])
def test_una_vela_se_echa_en_falta_a_los_dos_minutos_de_cerrar_o_si_llego(segundos, ultima, n):
    assert correlacion.esperados_hoy(en(D) + timedelta(seconds=segundos), None if ultima is None else en(D)) == n


def _par(n_hoy: int, buenos: int, n_dia: int = 288, corr=0.8):
    dias = {D - DIA * k: {"corr": corr, "beta": 1.1, "n": n_dia, "ultima": None} for k in range(1, buenos + 1)}
    if n_hoy:
        dias[D] = {"corr": 0.9, "beta": 1.3, "n": n_hoy, "ultima": en(D) + timedelta(minutes=5 * (n_hoy - 1))}
    return correlacion.par("BTC", "ETH", dias, en(D, 23, 59, 59), congelado(CORRELACION)["pares"]["BTC-ETH"], "ETH")


@pytest.mark.parametrize(("buenos", "n_dia", "media", "ano"), [(24, 288, False, False), (25, 288, True, False), (29, 288, True, False), (30, 270, True, True), (30, 269, False, False)])
def test_la_media_pide_25_dias_de_270_tramos_y_el_ano_30(buenos, n_dia, media, ano):
    p = _par(200, buenos, n_dia)
    assert ((p["media30"]["corr"] is not None), (p["percentil"]["valor"] is not None)) == (media, ano)
    assert (p["media30"]["motivo"] is None) is media and (p["percentil"]["motivo"] is None) is ano
    assert p["media30"]["enteros"] == (buenos if n_dia == 288 else 0)
    assert len(p["media30"]["con_huecos"]) == (30 if n_dia < 288 else 30 - buenos) and {x["cuenta"] for x in p["media30"]["con_huecos"]} <= {n_dia >= 270, False}


def test_un_dia_a_medias_dice_que_los_extremos_son_mas_faciles_y_uno_entero_no():
    assert "va a medias" in _par(269, 301)["texto"] and "va a medias" not in _par(270, 301)["texto"]


@pytest.mark.parametrize(("buenos", "n_hoy", "clase", "dice", "calla"), [
    (29, 200, "sin dato", None, "puesto"), (30, 200, "SIN CALIBRAR", "SIN CALIBRAR: solo hay 30 días guardados, y hoy va a medias.", "36 de cada 100"),
    (151, 288, "SIN CALIBRAR", "SIN CALIBRAR: solo hay 151 días guardados.", "a medias"), (300, 200, "SIN CALIBRAR", "solo hay 300 días", "de cada 100"),
    (301, 200, "DESCRIPTOR", "36 de cada 100", "SIN CALIBRAR"), (365, 288, "DESCRIPTOR", None, "SIN CALIBRAR")])
def test_un_puesto_sacado_de_pocos_dias_no_se_lee_como_el_de_un_ano(buenos, n_hoy, clase, dice, calla):
    """Producción guarda velas de 5 min desde julio de 2026: hasta mayo de 2027 el puesto sale de menos de 300 días."""
    p = _par(n_hoy, buenos)
    assert (p["percentil"]["clase"], p["percentil"]["n"]) == (clase, buenos)
    assert (dice or "") in p["texto"] and calla not in p["texto"] and len(p["texto"]) < 240


# ---------------------------------------------------------------------------------------------------------------- lo externo
@pytest.mark.parametrize(("serie", "dia", "conocido"), [
    ("nasdaq", date(2026, 3, 6), "2026-03-07T00:00"), ("vix", date(2026, 12, 23), "2026-12-24T00:00"),
    ("usd_broad", date(2026, 3, 2), "2026-03-10T00:00"), ("usd_broad", date(2026, 3, 6), "2026-03-10T00:00"),  # lunes y viernes, juntos
    ("usd_broad", date(2026, 2, 13), "2026-02-18T00:00"), ("usd_broad", date(2026, 9, 4), "2026-09-09T00:00"),  # el lunes siguiente es festivo
    ("usd_broad", date(2027, 7, 2), "2027-07-07T00:00"),  # el 4 de julio de 2027 cae en domingo y se guarda el lunes 5
])
def test_cuando_se_conoce_cada_valor(serie, dia, conocido):
    assert correlacion.conocido_en(serie, dia).isoformat().startswith(conocido)


def test_los_lunes_festivos_de_tres_anos():
    assert [str(d) for k in range(1096) if correlacion.lunes_festivo(d := date(2025, 1, 1) + DIA * k)] == [
        "2025-01-20", "2025-02-17", "2025-05-26", "2025-09-01", "2025-10-13",
        "2026-01-19", "2026-02-16", "2026-05-25", "2026-09-07", "2026-10-12",
        "2027-01-18", "2027-02-15", "2027-05-31", "2027-07-05", "2027-09-06", "2027-10-11"]


def test_la_hora_del_valor_sigue_el_cambio_de_hora_de_nueva_york():
    casos = {("nasdaq", date(2026, 3, 6)): 21, ("nasdaq", date(2026, 3, 9)): 20, ("nasdaq", date(2026, 10, 30)): 20, ("nasdaq", date(2026, 11, 2)): 21,
             ("usd_broad", date(2026, 3, 6)): 17, ("usd_broad", date(2026, 3, 9)): 16}
    assert {k: correlacion.fijado_en(*k).hour for k in casos} == casos


@pytest.mark.parametrize(("salto", "hay"), [(5, True), (6, False)])
def test_un_festivo_alarga_el_tramo_y_seis_dias_ya_son_un_hueco(salto, hay):
    dias = [D, D + DIA * salto]
    precios = {correlacion.fijado_en("nasdaq", d): 100.0 * (k + 1) for k, d in enumerate(dias)}
    (_, b, x), = correlacion.tramos("nasdaq", [(d, 10.0 + k) for k, d in enumerate(dias)], precios)
    assert (b is not None, x is not None) == (hay, hay)


def _ext(n: int, edad: int, serie: str = "nasdaq"):
    contra = [(D - DIA * (n + edad - k), math.sin(k), math.sin(k) + math.cos(3 * k)) for k in range(1, n + 1)]
    return correlacion._externa(serie, "X", contra, D - DIA * edad, en(D), 5, en(D, 12), "FRED:X", None, congelado(CORRELACION)["series"][serie])


@pytest.mark.parametrize(("n", "edad", "hay"), [(29, 1, False), (30, 1, True), (60, 5, True), (60, 6, False)])
def test_lo_externo_pide_30_tramos_y_un_valor_fresco(n, edad, hay):
    r = _ext(n, edad)
    assert ((r["corr60"] is not None), (r["lo"] is not None), (r["motivo"] is None)) == (hay, hay, hay) and (r["n"], r["faltan"]) == (n, 60 - n)
    assert not hay or r["lo"] < r["corr60"] < r["hi"]
    assert hay or r["motivo"].startswith("sin dato: ")


def test_el_intervalo_es_el_de_fisher_por_el_factor_de_su_serie():
    assert correlacion.intervalo(0.5, 60, 1.0) == pytest.approx((0.28186, 0.66899), abs=1e-4)
    assert correlacion.intervalo(0.5, 60, 1.25) == pytest.approx((0.22112, 0.70330), abs=1e-4)
    una, otra, series = _ext(60, 1, "nasdaq"), _ext(60, 1, "ethbtc"), congelado(CORRELACION)["series"]
    assert una["corr60"] == otra["corr60"] and series["ethbtc"]["factor"] > series["nasdaq"]["factor"] >= 1
    assert otra["lo"] < una["lo"] < una["hi"] < otra["hi"]


def test_junto_a_cada_externa_va_lo_que_se_midio_del_dia_siguiente():
    """«No dice nada» solo donde el 0 cae en su intervalo del 99 %. ETH/BTC no: su -0,06 se dice, y que es casi nada."""
    textos = {s: _ext(60, 1, s)["texto"] for s in congelado(CORRELACION)["series"]}
    assert textos == {
        "nasdaq": "Mismo día; del siguiente, nada que se distinga del azar (521 días).", "sp500": "Mismo día; del siguiente, nada que se distinga del azar (521 días).",
        "vix": "Mismo día; del siguiente, nada que se distinga del azar (536 días).", "usd_broad": "Mismo día; del siguiente, nada que se distinga del azar (518 días).",
        "ethbtc": "Mismo día; del siguiente, casi nada: -0,06 (2.506 días)."}


# ----------------------------------------------------------------------------------------------------------------- por hora
@pytest.mark.parametrize(("dia", "utc"), [
    (date(2026, 3, 6), "14:30"), (date(2026, 3, 9), "13:30"), (date(2026, 10, 30), "13:30"), (date(2026, 11, 2), "14:30"), (date(2026, 3, 7), None), (date(2026, 11, 1), None)])
def test_la_apertura_de_nueva_york_y_su_cambio_de_hora(dia, utc):
    a = estacional.apertura_ny(dia)
    assert a["hora_utc"] == utc and (a["utc"] is None) is (utc is None) is (a["motivo"] is not None)


def test_en_los_festivos_de_la_bolsa_nueva_york_no_abre():
    """Los de su calendario publicado. El de Colón y el de los Veteranos abre; el 1 de enero de 2028 es sábado y no se guarda el viernes."""
    ano = [date(2026, 1, 1) + DIA * k for k in range(1096)]
    assert [str(d) for d in ano if estacional.apertura_ny(d)["motivo"] == "festivo: Nueva York no abre"] == [
        "2026-01-01", "2026-01-19", "2026-02-16", "2026-04-03", "2026-05-25", "2026-06-19", "2026-07-03", "2026-09-07", "2026-11-26", "2026-12-25",
        "2027-01-01", "2027-01-18", "2027-02-15", "2027-03-26", "2027-05-31", "2027-06-18", "2027-07-05", "2027-09-06", "2027-11-25", "2027-12-24",
        "2028-01-17", "2028-02-21", "2028-04-14", "2028-05-29", "2028-06-19", "2028-07-04", "2028-09-04", "2028-11-23", "2028-12-25"]
    assert estacional.apertura_ny(date(2026, 12, 25))["hora_utc"] is None and estacional.apertura_ny(date(2026, 12, 24))["hora_utc"] == "14:30"
    assert not estacional.festivo_ny(date.max) and estacional.festivo_ny(date.min)  # los dos bordes de `fecha`: contestan, no revientan


@pytest.mark.parametrize(("previas", "hay"), [(575, False), (576, True), (720, True)])
def test_la_media_de_30_dias_pide_576_horas_y_no_mira_la_suya(previas, hay):
    h = en(D)
    r = estacional.relativas({h: 6.0} | {h - timedelta(hours=k): 2.0 for k in range(1, previas + 1)} | {h - timedelta(hours=721): 1e9}, h, h + timedelta(hours=1))
    assert r == ({h: pytest.approx(math.log(3))} if hay else {})


def test_una_casilla_con_29_dias_esta_sin_calibrar_y_con_cuatro_semanas_no_lleva_intervalo():
    def de(n: int, semanas: int):
        return estacional.casilla([(k % semanas, 0.1 * (k % 7)) for k in range(n)])
    assert [de(n, 6)["clase"] for n in (29, 30)] == ["SIN CALIBRAR", "DESCRIPTOR"] and de(29, 6)["n"] == 29
    assert (de(40, 4)["lo"], de(40, 4)["hi"]) == (None, None) and de(40, 5)["lo"] < de(40, 5)["valor"] < de(40, 5)["hi"]
    assert estacional.casilla([]) == {"valor": None, "lo": None, "hi": None, "n": 0, "semanas": 0, "clase": "sin dato"}


def test_t975_contra_la_tabla():
    for g, x in {4: 2.7764, 5: 2.5706, 10: 2.2281, 25: 2.0595, 100: 1.9840}.items():
        assert estacional.t975(g) == pytest.approx(x, rel=0.006)


def _ahora(dias: int, t: datetime, quita=(), variable: str = "volumen"):
    hechos = (t - t.replace(minute=0, second=0)) // MIN
    uno = {k: (100.0 + (k % 3), 2.0) for k in range(-1, 60)}
    por_dia = {t.date() - DIA * j: dict(uno) for j in range(1, dias + 1)} | {t.date(): {k: (100.0 + (k % 3), 4.0) for k in range(-1, hechos) if k not in quita}}
    return estacional.ahora(por_dia, variable, t, {"laborable": 0.7, "fin_de_semana": 0.64})


@pytest.mark.parametrize(("dias", "valor"), [(4, None), (5, 2.0)])
def test_la_hora_en_curso_pide_cinco_dias(dias, valor):
    a = _ahora(dias, en(D, 10, 30))
    assert (a["valor"], a["n"], a["minutos_usados"], a["clase"]) == (valor, dias, 30, "DESCRIPTOR" if valor else "sin dato") and (a["motivo"] is None) is (valor is not None)


def test_al_empezar_la_hora_no_hay_dato_y_un_minuto_sin_llegar_no_es_una_falta_hasta_los_dos():
    assert _ahora(9, en(D, 10))["motivo"] == "sin dato: la hora acaba de empezar"
    assert [_ahora(9, en(D, 10, 7, s), quita=(6,))["faltan"] for s in (0, 59)] == [0, 0] and _ahora(9, en(D, 10, 9), quita=(6,))["faltan"] == 1
    assert (_ahora(9, en(D, 10, 9), quita=(6,), variable="volatilidad")["minutos_usados"], _ahora(9, en(D, 10, 9), quita=(6,))["minutos_usados"]) == (7, 8)


# --------------------------------------------------------------------------------------------------------------- la pasada
def test_los_dias_seguidos_van_de_31_en_31_y_un_salto_corta():
    dias = [D + DIA * k for k in range(TRAMO + 1)] + [D + DIA * 50]
    assert tramos(dias) == [(D, D + DIA * (TRAMO - 1)), (D + DIA * TRAMO,) * 2, (D + DIA * 50,) * 2] and tramos([]) == []


async def test_el_diario_lanza_la_pasada_en_cada_ciclo_y_al_parar_no_la_deja_viva(monkeypatch):
    """_corre de verdad, con el ciclo, la base y la espera de mentira: dos ciclos y la orden de parar."""
    anteriores, vueltas = [], []

    class Nada:
        def __init__(self, *_a, **_k): ...
        async def __aenter__(self): return self
        async def __aexit__(self, *_a): return None
        async def close(self): ...
        def progreso(self): ...

    async def dame(*_a, **_k):
        return Nada()

    async def dormida(*_a, **_k):
        await asyncio.sleep(3600)

    async def ciclo(*_a, **_k):
        vueltas.append(1)

    async def espera(stop, *_a, **_k):
        if len(vueltas) == 2:
            stop.set()
        return stop.is_set()

    def lanza(anterior, *_a):
        anteriores.append(anterior)
        return anterior or asyncio.create_task(dormida())
    for nombre, falso in {"acquire_service_lock": dame, "create_pool": dame, "monitor_service_lock": dormida, "CoinalyzeClient": Nada, "cycle": ciclo,
                          "PostgresSlidingWindowRateLimiter": Nada, "wait_for_stop_or_lock_loss": espera, "lanza_correlacion": lanza}.items():
        monkeypatch.setattr(daily_agg, nombre, falso)
    monkeypatch.setattr(daily_agg.conexiones, "empieza_la_parada", lambda _pool: None)
    await asyncio.wait_for(daily_agg._corre(get_settings(), Nada()), 20)
    assert len(vueltas) == len(anteriores) == 2 and anteriores[0] is None and anteriores[1].cancelled()


# --------------------------------------------------------------------------------------------------------- lo congelado
def test_lo_congelado_sale_del_guion_de_esta_rama_y_cuadra_con_sus_tablas():
    programa = hashlib.sha256((RAIZ / "scripts/contexto_congela.py").read_bytes()).hexdigest()
    perfil, corr = congelado(PERFIL), congelado(CORRELACION)
    assert perfil["programa"]["sha256"] == corr["programa"]["sha256"] == programa and perfil["cinta"] == corr["cinta"] and perfil["cinta"]["hasta"] == "2026-11-12"
    with open(TABLAS / "e2_envejece.tsv", encoding="utf-8", newline="") as fh:
        filas = list(csv.DictReader(fh, delimiter="\t"))
    fin = [f for f in filas if f["desde"] == "2026-08-01"]
    assert len(fin) == 6
    for f in fin:
        e = perfil["activos"][f["activo"]][f["variable"]]["envejece"][1]
        assert (str(e["fuera"]), str(e["casillas"])) == (f["fuera"], f["casillas"]) and e["fuera"] > 0.1 * e["casillas"]  # el criterio E2: más del 10 %
    assert perfil["se_sirve"] == "en vivo"


def test_un_fichero_congelado_con_otra_version_no_se_lee(tmp_path):
    (tmp_path / "perfil-hora-1.json").write_text(json.dumps({"version": "perfil-hora-2"}), encoding="utf-8")
    with pytest.raises(ValueError, match="perfil-hora-2"):
        contexto_congelado.congelado("perfil-hora-1", tmp_path)


def test_el_guion_se_niega_sobre_otra_cinta_y_no_reescribe(tmp_path, monkeypatch, capsys):
    cinta, ext, carpeta = tmp_path / "cinta", tmp_path / "ext.psv", tmp_path / "config"
    vela = cinta / "velas_1m/bolsa=binance/mercado=perpetuo/simbolo=BTC/ano=2026/x.parquet"
    vela.parent.mkdir(parents=True)
    vela.write_bytes(b"uno")
    ext.write_text("x", encoding="utf-8")
    sale = {"n": 1}

    def falsa(c, e, tablas, lee=None):
        de = guion.procedencia(c, e)
        return {k: json.dumps({"version": k, **de, "n": sale["n"]}).encode() for k in (guion.PERFIL, guion.CORRELACION)}
    monkeypatch.setattr(guion, "congela", falsa)
    base = ["--cinta", str(cinta), "--externas", str(ext), "--carpeta", str(carpeta)]
    assert guion.main([*base, "--comprueba"]) == 1 and not carpeta.exists()  # comprobar no escribe
    assert guion.main(base) == 0
    escrito = {f.name: f.read_bytes() for f in carpeta.iterdir()}
    assert sorted(escrito) == ["correlacion-1.json", "perfil-hora-1.json"] and guion.main([*base, "--comprueba"]) == 0
    sale["n"] = 2
    assert guion.main(base) == guion.main([*base, "--comprueba"]) == 1 and {f.name: f.read_bytes() for f in carpeta.iterdir()} == escrito
    vela.write_bytes(b"dos")  # la cinta se reparó: ni se rehace ni se compara
    capsys.readouterr()
    assert guion.main([*base, "--comprueba"]) == 2 and "perfil-hora-1: cinta" in capsys.readouterr().err
    vela.write_bytes(b"uno")
    ext.write_text("y", encoding="utf-8")
    assert guion.main(base) == 2 and "correlacion-1: externas" in capsys.readouterr().err
    assert {f.name: f.read_bytes() for f in carpeta.iterdir()} == escrito


# ------------------------------------------------------------------------------------------------- junto a las rutas de antes
def _cifras(x) -> set[str]:
    """Los nombres de las cifras de una respuesta, de tests/formas_rutas.json."""
    fuera: set[str] = set()
    for k, v in x.items() if isinstance(x, dict) else ():
        fuera |= set(k.split(",")) if v in ("num", "null", "null|num") or isinstance(v, int | float) else _cifras(v)
    return fuera


@pytest.mark.parametrize(("nueva", "antes"), [("correlacion", "cross-asset"), ("estacional", "orderflow/sesiones")])
def test_ninguna_cifra_nueva_se_llama_como_una_de_la_ruta_de_antes(nueva, antes):
    """La pantalla puede pintar las dos: dos cifras distintas con el mismo nombre serian una contradiccion en la cara."""
    formas = json.loads((RAIZ / "tests/formas_rutas.json").read_text(encoding="utf-8"))
    assert len(_cifras(formas[nueva])) > 8 and _cifras(formas[antes]) and not _cifras(formas[nueva]) & _cifras(formas[antes])
