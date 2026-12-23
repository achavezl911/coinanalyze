"""T54-B · la referencia congelada: el fichero que se sirve, y el programa que lo hace (scripts/eventos_congela.py) sobre series inventadas.
Sin la cinta ni duckdb: rehacerlo entero es `eventos_congela.py --comprueba`, a mano, en el servidor de investigación."""

from __future__ import annotations

import hashlib
import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

import numpy as np
import pytest

from app import eventos_controles as C
from scripts import eventos_congela as F

RAIZ = Path(__file__).resolve().parents[1]
DOC = json.loads(F.SALIDA.read_bytes())
CALENDARIO = F.lee_calendario()
HORAS = [t for t, _ in CALENDARIO]
CELDAS = [(m, t, h, c) for m, x in DOC["monedas"].items() for t, y in x.items() for h, c in y["tramos"].items()]


# ------------------------------------------------------------------------------------------------------- el fichero
def test_el_fichero_es_el_de_estos_programas_y_este_calendario():
    """Tocar la regla de los controles, el calendario o el programa sin rehacer el fichero lo deja sin dueño."""
    assert DOC["programas"] == {p: hashlib.sha256((RAIZ / p).read_bytes()).hexdigest() for p in F.PROGRAMAS}
    assert DOC["calendario"] == {"ruta": "config/eventos/calendario-1.tsv", "sha256": hashlib.sha256(F.CALENDARIO.read_bytes()).hexdigest(), "eventos": 308}
    assert F.SALIDA.stat().st_size < 60_000 and F.escribe(DOC) == F.SALIDA.read_bytes()
    assert DOC["cinta"]["ficheros"] == 191 and DOC["servido"] == {"junta": ["2022-2023", "2024-2025"], "desde": "2022-01-01", "hasta": "2025-06-30"}


def test_estan_las_45_celdas_y_cada_etiqueta_sale_de_sus_dos_periodos():
    assert len(CELDAS) == 45 and {(m, t, h) for m, t, h, _ in CELDAS} == {(m, t, str(h)) for m in F.MONEDAS for t in C.MEDIDOS for h in C.TRAMOS}
    for m, t, h, c in CELDAS:
        a, b, s = c["2022-2023"], c["2024-2025"], c["servido"]
        assert s["n"] == a["n"] + b["n"] and s["controles"] == a["controles"] + b["controles"], (m, t, h)
        medido = s["n"] >= 30 and ((a["lo"] > 1 and b["lo"] > 1) or (a["hi"] < 1 and b["hi"] < 1))
        assert c["clase"] == ("MEDIDO" if medido else "SIN CALIBRAR"), (m, t, h)
        assert s["lo"] < s["razon"] < s["hi"] and 0 <= s["subio"] <= s["n"] and s["mov_p50_pb"] < s["mov_p90_pb"]


def test_lo_que_dice_el_fichero():
    """Las cifras de las que sale lo que lee el dueño: si cambian, cambian los textos."""
    clase = {(m, t, h): c["clase"] for m, t, h, c in CELDAS}
    assert sum(x == "MEDIDO" for x in clase.values()) == DOC["multiplicidad"]["medido"] == 27
    assert all(clase[m, "CPI", str(h)] == "MEDIDO" for m in F.MONEDAS for h in C.TRAMOS)
    assert all(clase[m, "NFP", str(h)] == ("SIN CALIBRAR" if h == 240 else "MEDIDO") for m in F.MONEDAS for h in C.TRAMOS)
    assert {(c["clase"], c["servido"]["n"]) for m, t, h, c in CELDAS if t == "FOMC"} == {("SIN CALIBRAR", 28)}
    ipc = DOC["monedas"]["BTC"]["CPI"]["tramos"]["5"]  # el cambio que la media escondía (AUD-TCTXC): x1,2, x7,3 y x5,1
    assert [round(ipc[p]["razon"], 1) for p in F.PERIODOS] == [1.2, 7.2, 5.2] and ipc["2020-2021"]["lo"] < 1 < ipc["2020-2021"]["hi"]


def test_lo_que_pasaria_por_azar_esta_escrito_y_es_poco():
    """200 veces con cada evento en otra semana: no salen más «MEDIDO» de los que da el azar (0,04 celdas de 45 en teoría)."""
    x = DOC["multiplicidad"]
    azar = x["por_azar_medido"]
    assert (x["celdas"], x["con_n_bastante"], x["por_azar_en_teoria"], azar["sorteos"]) == (45, 30, 0.038, 200)
    assert azar["celdas_medido_por_sorteo"] <= 0.1 and azar["maximo_en_un_sorteo"] <= 3 and 4 < azar["intervalos_que_dejan_fuera_el_1_pct"] < 6


def test_cuantos_eventos_pierden_controles():
    x = DOC["horas_de_control"]
    assert {t: (y["eventos"], y["pierden_alguna"], y["quedan_mediana"], y["sin_bastantes"]) for t, y in x.items()} == {
        "CPI": (66, 65, 13.0, 0), "NFP": (66, 66, 12.0, 0), "FOMC": (43, 43, 11.0, 0)}


# ------------------------------------------------------------------------------------------------------- la cuenta, sobre series inventadas
N = F.indice(F.FIN)
NY_830 = np.array([F.indice((datetime(2020, 1, 1, 8, 30, tzinfo=C.NY) + timedelta(days=d)).astimezone(UTC)) for d in range(2005)])


def serie(semilla: int, veces: dict[str, float] | None = None, tipo: str = "CPI", manana: float = 3.0) -> F.Serie:
    """Un paseo cuya agitación se multiplica por `manana` de 08:30 a 09:30 de Nueva York todos los días, y por `veces[periodo]` en los eventos
    de ese tipo."""
    r = np.random.default_rng(semilla).normal(0, 3e-4, N)
    for k in range(60):
        r[NY_830 + k] *= manana
    for t, k in CALENDARIO:
        if k == tipo and veces and t < F.FIN:
            r[F.indice(t) : F.indice(t) + 240] *= veces.get(F.periodo(t), 1.0)
    return F.Serie(100 * np.exp(np.cumsum(r)))


def celda(s: F.Serie, tipo: str = "CPI", h: int = 15, calendario=CALENDARIO) -> dict:
    normales = {t: C.controles(t, HORAS) for t, k in calendario if k == tipo}
    return F.celda(s, tipo, h, calendario, normales, np.random.default_rng(1))


@pytest.mark.parametrize("veces, clase", [
    ({"2022-2023": 4, "2024-2025": 4}, "MEDIDO"), ({"2022-2023": 0.3, "2024-2025": 0.3}, "MEDIDO"), ({"2022-2023": 4}, "SIN CALIBRAR"),
    ({"2024-2025": 4}, "SIN CALIBRAR"), ({"2022-2023": 4, "2024-2025": 0.3}, "SIN CALIBRAR"), ({"2020-2021": 4}, "SIN CALIBRAR"), (None, "SIN CALIBRAR")])
def test_un_efecto_plantado_se_mide_y_uno_de_un_solo_periodo_no_se_da_por_medido(veces, clase):
    c = celda(serie(3, veces))
    assert c["clase"] == clase
    for p in F.PERIODOS:  # y la hora de la mañana, agitada todos los días, no cuenta como efecto
        esperado = (veces or {}).get(p, 1)
        assert 0.85 * esperado < c[p]["razon"] < 1.15 * esperado, p


@pytest.mark.parametrize("n, clase", [(29, "SIN CALIBRAR"), (30, "MEDIDO")])
def test_con_29_no_y_con_30_si(n, clase):
    assert F.clase([1, 1], n) == F.clase([-1, -1], n) == clase and F.clase([1, 0], 99) == F.clase([1, -1], 99) == F.clase([0, 0], 99) == "SIN CALIBRAR"
    assert [F.lado(*x) for x in ((1.0, 2.0), (1.001, 2.0), (0.5, 1.0), (0.5, 0.999))] == [0, 1, 0, -1]


def test_llevados_a_otra_semana_no_queda_nada_aunque_el_efecto_sea_grande():
    """La prueba del azar sobre un mundo con un efecto de x5 en cada IPC: con las fechas movidas, las celdas del IPC no salen."""
    series = {"BTC": serie(5, dict.fromkeys(F.PERIODOS, 5.0))}
    assert celda(series["BTC"])["clase"] == "MEDIDO"
    x = F.azar(series, CALENDARIO, sorteos=40, replicas=400)
    assert x["celdas_medido_por_sorteo"] <= 0.2 and x["intervalos_que_dejan_fuera_el_1_pct"] < 9


def test_la_prueba_del_azar_ve_un_control_a_deshora(monkeypatch):
    """Con los controles una hora más tarde (el error del cambio de reloj) la mañana agitada parece un efecto, y la prueba del azar grita."""
    bueno = C.controles
    corre = lambda t: timedelta(hours=0 if t in HORAS else 1)  # noqa: E731 · la fecha movida, a su hora; sus controles, no
    monkeypatch.setattr(C, "controles", lambda t, cal, *, solo_antes=False: [x + corre(t) for x in bueno(t, cal, solo_antes=solo_antes)])
    assert F.azar({"BTC": serie(5)}, CALENDARIO, sorteos=3, replicas=200)["celdas_medido_por_sorteo"] > 1


def test_el_ancho_del_intervalo():
    """La t de Student de las tablas, y el intervalo que da: con 12 eventos de una normal, fuera el 5 % de las veces y no el 8."""
    assert [round(float(F.ancho(n) * 1.959964 / np.sqrt(n / (n - 1))), 2) for n in (6, 12, 28)] == [2.57, 2.20, 2.05]  # tabla: 2,571, 2,201 y 2,052
    rng = np.random.default_rng(7)
    fuera = sum(F.lado(*F.intervalo(rng.normal(0, 0.5, 12), 400, rng)) != 0 for _ in range(1500)) / 1500
    assert 0.035 < fuera < 0.068


@pytest.mark.parametrize("t, p", [((2021, 12, 31, 23, 59), "2020-2021"), ((2022, 1, 1), "2022-2023"), ((2023, 12, 31, 23, 59), "2022-2023"),
                                  ((2024, 1, 1), "2024-2025"), ((2025, 6, 30, 23, 59), "2024-2025")])
def test_el_borde_de_los_periodos(t, p):
    assert F.periodo(datetime(*t, tzinfo=UTC)) == p


def test_lo_que_acaba_despues_del_fin_no_entra():
    justo = F.FIN - timedelta(minutes=60)
    assert F.eventos_de("JOLTS", [(justo, "JOLTS")], 60) == [justo] and F.eventos_de("JOLTS", [(justo + F.MIN, "JOLTS")], 60) == []


def test_un_minuto_sin_precio_quita_ese_evento_o_ese_control_y_no_se_rellena():
    s = serie(3)
    t = datetime(2023, 3, 14, 12, 30, tzinfo=UTC)
    i, normales = F.indice(t), C.controles(t, HORAS)
    lleno = F.mide(s, t, 15, normales)
    for k, pierde in ((-2, False), (-1, True), (0, True), (14, True), (15, False)):
        c = s.c.copy()
        c[i + k] = np.nan
        assert (F.mide(F.Serie(c), t, 15, normales) is None) is pierde, k
        c = s.c.copy()
        c[F.indice(normales[0]) + k] = np.nan
        assert len(F.mide(F.Serie(c), t, 15, normales)["ctl"]) == len(lleno["ctl"]) - pierde, k
    assert F.mide(s, t, 15, normales[:3]) is None and F.mide(s, t, 15, normales[:4]) is not None
    parado = s.c.copy()
    parado[i - 1 : i + 15] = 100.0  # quince minutos sin moverse no son una agitación de 0
    assert F.mide(F.Serie(parado), t, 15, normales) is None


# ------------------------------------------------------------------------------------------------------- de qué ficheros sale
def test_une_toma_de_la_publicada_solo_lo_que_falta():
    a, b = np.arange(4), np.array([10.0, np.nan, 12.0, np.nan])
    c, n = F.une(6, (a, b), (np.array([0, 1, 3, 5]), np.array([99.0, 11.0, 0.0, 15.0])))
    assert n == 2 and c[[0, 1, 2, 5]].tolist() == [10, 11, 12, 15] and np.isnan(c[[3, 4]]).all()  # un 0 no es un precio


@pytest.mark.parametrize("m", [[0, 1, 1], [0, 2, 1]])
def test_minutos_repetidos_o_en_desorden_no_se_congelan(m):
    x = (np.array(m), np.ones(3))
    with pytest.raises(SystemExit, match="repetidos o en desorden"):
        F.une(5, x, (np.array([], dtype=int), np.array([])))


@pytest.mark.parametrize("cambia", [lambda x: [*x, x[-1]], lambda x: [*x[:4], x[5], x[4], *x[6:]], lambda x: [*x, "2030-01-01T00:00:00Z\tOTRO\tx"]])
def test_un_calendario_repetido_en_desorden_o_con_otro_tipo_no_se_congela(tmp_path, cambia):
    f = tmp_path / "c.tsv"
    f.write_text("\n".join(cambia(F.CALENDARIO.read_text(encoding="utf-8").splitlines())) + "\n", encoding="utf-8")
    with pytest.raises(SystemExit, match="eventos repetidos"):
        F.lee_calendario(f)


@pytest.fixture
def cinta(tmp_path, monkeypatch):
    for m in F.MONEDAS:
        for mes in ("2025-06", "2025-07"):
            p = tmp_path / "cinta/velas_1m/bolsa=binance/mercado=perpetuo" / f"simbolo={m}" / f"mes={mes}" / "a.parquet"
            p.parent.mkdir(parents=True)
            p.write_bytes(f"{m} {mes}".encode())
    p = tmp_path / "cinta" / F.PUBLICADAS
    p.parent.mkdir(parents=True)
    p.write_bytes(b"publicadas")
    monkeypatch.setattr(F, "SALIDA", tmp_path / "eventos-1.json")
    return tmp_path / "cinta"


def corre(monkeypatch, *args) -> int:
    monkeypatch.setattr("sys.argv", ["eventos_congela.py", *map(str, args)])
    return F.main()


def test_otra_cinta_se_rechaza_y_un_mes_posterior_no_cuenta(cinta, monkeypatch, capsys):
    monkeypatch.setattr(F, "congela", lambda raiz: json.dumps({"cinta": {"sha256": F.huella(F.ficheros(raiz).encode())}}).encode())
    assert corre(monkeypatch, "--cinta", cinta, "--comprueba") == 1 and "no existe" in capsys.readouterr().err
    assert corre(monkeypatch, "--cinta", cinta) == 0 and corre(monkeypatch, "--cinta", cinta, "--comprueba") == 0
    assert "igual byte a byte" in capsys.readouterr().out
    ruta = cinta / "velas_1m/bolsa=binance/mercado=perpetuo/simbolo=ETH"
    (ruta / "mes=2025-07/a.parquet").write_bytes(b"otro")  # posterior al fin: no es de esta cinta
    assert corre(monkeypatch, "--cinta", cinta, "--comprueba") == 0
    (ruta / "mes=2025-06/a.parquet").write_bytes(b"ETH 2025-0x")  # un byte
    for args in ((), ("--comprueba",)):
        assert corre(monkeypatch, "--cinta", cinta, *args) == 1 and "OTRA CINTA" in capsys.readouterr().err


def test_un_fichero_distinto_no_se_pisa(cinta, monkeypatch, capsys):
    suya = {"cinta": {"sha256": F.huella(F.ficheros(cinta).encode())}}
    F.SALIDA.write_text(json.dumps(suya | {"a": 1}), encoding="utf-8")
    antes = F.SALIDA.read_bytes()
    monkeypatch.setattr(F, "congela", lambda raiz: json.dumps(suya | {"a": 2}).encode())
    for args in ((), ("--comprueba",)):
        assert corre(monkeypatch, "--cinta", cinta, *args) == 1 and "DISTINTO" in capsys.readouterr().err
    assert F.SALIDA.read_bytes() == antes
