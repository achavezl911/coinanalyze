"""MED-6 item 8 · K52 sabe que un venue se cae y que la luz se va.

La falta que escaparia, plantada: 45 s SIN ninguna linea del journal, y un minuto de 60 s A TRAVES de un reinicio o de un
corte de luz. Los verdes son las dos noches que acuso mal (2026-12-19 y 2026-12-22) y el corte de 10:02Z a 12:06Z.

El journal lo sirve un doble con la forma de `journalctl -o short-iso --utc`, y el grep, el bucle de los arranques y los
cortes de linea del check corren DE VERDAD en un sh: el doble solo sustituye a journalctl."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest
from banco_checks import arnes, corre, ejecutable

from app.escucha import Escucha

K52 = "K52-el-minuto-corto.sh"
DIA = datetime(2026, 12, 22, 6, 0, tzinfo=UTC)
UNIDAD = "coinalyze-ws.service"

PRODSQL = """#!/bin/sh
case "$1" in
  *information_schema*) echo 1 ;;
  *derivados_vivo*) cat "$DOBLES/testigo" 2>/dev/null || { echo "ERROR: no contesta" >&2; exit 3; } ;;
  *) cat "$BANCO_DATOS" ;;
esac
"""
# journalctl de mentira: con -u, el de la unidad; con -b -N, la ultima linea o el arranque N (ficheros arranque-N)
PROD = """#!/bin/sh
PATH="$DOBLES:$PATH"; export PATH
exec sh -c "$1"
"""
JOURNALCTL = """#!/bin/sh
b=; u=; n=
while [ $# -gt 0 ]; do
  case "$1" in -b) b=$2; shift ;; -u) u=$2; shift ;; -n) n=$2; shift ;; esac
  shift
done
if [ -n "$u" ]; then cat "$JOURNAL_U"; exit 0; fi
f="$DOBLES/arranque$b"
[ -f "$f" ] || { echo "Data from the specified boot is not available" >&2; exit 1; }
if [ -n "$n" ]; then tail -n "$n" "$f"; else cat "$f"; fi
"""


def _h(texto: str) -> datetime:
    h, m, *s = texto.split(":")
    return DIA.replace(hour=int(h), minute=int(m), second=int(s[0]) if s else 0)


def _linea(cuando: str, texto: str) -> str:
    t = _h(cuando)
    return f"{t:%Y-%m-%dT%H:%M:%S+00:00} coinalyze python[812]: {t:%Y-%m-%d %H:%M:%S},101 {texto}"


def _systemd(cuando: str, verbo: str) -> str:
    return f"{_h(cuando):%Y-%m-%dT%H:%M:%S+00:00} coinalyze systemd[1]: {verbo} {UNIDAD} - spot trades collector."


class Banco:
    def __init__(self, tmp_path):
        self.tmp = tmp_path
        self.dobles = tmp_path / "dobles"
        arnes(tmp_path, prodsql=PRODSQL, prod=PROD)
        ejecutable(self.dobles / "journalctl", JOURNALCTL)

    def arranques(self, *tramos: tuple[str, str]) -> None:
        """(primera linea, ultima linea) de cada arranque de la maquina, del actual hacia atras."""
        for i, (a, b) in enumerate(tramos):
            nombre = f"arranque-{i}"
            (self.dobles / nombre).write_text("\n".join(_linea(x, "algo") for x in (a, b)) + "\n", encoding="utf-8")

    def corre(self, desde: str, hasta: str, journal: list[str], cortos: dict[str, int] | None = None,
              faltan: tuple[str, str] | None = None, monedas=("BTCUSDT", "ETHUSDT", "SOLUSDT")) -> tuple[int, str]:
        filas, t = [], _h(desde)
        while t < _h(hasta):
            hm = f"{t:%H:%M}"
            if not (faltan and _h(faltan[0]) <= t < _h(faltan[1])):
                filas += [f"{t:%Y-%m-%dT%H:%M:%SZ}|{s}|{(cortos or {}).get((hm, s), (cortos or {}).get(hm, 60))}|900"
                          for s in monedas]
            t += timedelta(minutes=1)
        (self.tmp / "datos").write_text("\n".join(filas) + "\n", encoding="utf-8")
        (self.tmp / "journal").write_text("".join(f"{x}\n" for x in journal), encoding="utf-8")
        return corre(self.tmp, K52, BANCO_DATOS=str(self.tmp / "datos"), JOURNAL_U=str(self.tmp / "journal"),
                     DOBLES=str(self.dobles))


@pytest.fixture
def banco(tmp_path):
    return Banco(tmp_path)


REINICIO = [_systemd("08:10:20", "Stopping"), _systemd("08:10:25", "Stopped"), _systemd("08:10:26", "Started"),
            _linea("08:10:28", "INFO binance_connected"), _linea("08:10:29", "INFO bybit_connected")]


# --- los verdes que acusaba
@pytest.mark.parametrize(("venue", "cayo", "volvio", "minuto", "segundos"), [
    ("binance", "07:24:54", "07:24:56", "07:24", 37),  # la noche del 2026-12-19, a su hora 04:24:54Z
    ("bybit", "06:35:06", "06:35:08", "06:35", 49),  # la del 2026-12-22
])
def test_la_caida_de_un_venue_explica_su_minuto_corto(banco, venue, cayo, volvio, minuto, segundos):
    rc, sale = banco.corre("06:01", "12:00", [_linea(cayo, f"WARNING {venue}_disconnected retry=1.0s"),
                                              _linea(volvio, f"INFO {venue}_connected")], {minuto: segundos})
    assert rc == 0 and "3 buckets cortos por la caida de un venue" in sale, sale


def test_el_corte_de_luz_no_acusa_a_los_minutos_sanos_de_antes(banco):
    """10:02Z a 12:06Z del 2026-12-22: 126 minutos sin fila, y 543 buckets sanos de antes que salian acusados."""
    banco.arranques(("12:05:40", "12:30:00"), ("06:00:00", "10:02:11"))
    rc, sale = banco.corre("07:00", "12:30", [_systemd("12:06:01", "Started"), _linea("12:06:03", "INFO binance_connected")],
                           {"12:06": 55}, faltan=("10:02", "12:06"))
    assert rc == 0 and "3 buckets que solapan un reinicio llevan marca" in sale, sale


# --- los rojos plantados
def test_un_corto_sin_ninguna_linea_del_journal_es_rojo(banco):
    rc, sale = banco.corre("06:01", "12:00", [], {"09:15": 45})
    assert rc == 1 and "CONTROL POSITIVO ROTO: 3 buckets" in sale and "09:15/BTCUSDT marcado 45s SIN reinicio" in sale, sale


def test_sesenta_segundos_a_traves_de_un_reinicio_es_rojo(banco):
    rc, sale = banco.corre("06:01", "12:00", REINICIO)
    assert rc == 1 and "3 buckets que solapan un reinicio pasan por completos" in sale, sale


def test_sesenta_segundos_a_traves_de_un_corte_de_luz_es_rojo(banco):
    """El dato no es su propio testigo: las filas llegan hasta el Started y la maquina murio a las 10:02."""
    banco.arranques(("12:05:40", "12:30:00"), ("06:00:00", "10:02:11"))
    rc, sale = banco.corre("07:00", "12:30", [_systemd("12:06:01", "Started")], {"12:06": 55})
    assert rc == 1 and "pasan por completos" in sale and "10:08/BTCUSDT dice 60s" in sale, sale
    assert "10:07/" not in sale, sale


def test_una_caida_de_venue_no_tapa_el_reinicio(banco):
    """La caida EXPLICA cortos; un minuto de 60 s a traves de un reinicio sigue siendo rojo aunque caiga un venue."""
    rc, sale = banco.corre("06:01", "12:00", [_linea("08:09:50", "WARNING binance_disconnected retry=1.0s"), *REINICIO])
    assert rc == 1 and "pasan por completos" in sale, sale


# --- el borde: 60 s antes de la linea, y 1 s despues de reconectar
@pytest.mark.parametrize(("minuto", "rc_debido"), [("08:58", 1), ("08:59", 0), ("09:00", 0), ("09:02", 0), ("09:03", 1)])
def test_el_borde_de_la_caida(banco, minuto, rc_debido):
    """Cae a las 09:00:30 (su ultimo mensaje, como pronto, 08:59:30) y vuelve a las 09:02:59 (+1 s: 09:03:00)."""
    rc, sale = banco.corre("06:01", "12:00", [_linea("09:00:30", "WARNING binance_disconnected retry=1.0s"),
                                              _linea("09:02:59", "INFO binance_connected")], {minuto: 45})
    assert rc == rc_debido, sale


def test_reintentos_repetidos_y_lineas_fuera_de_orden(banco):
    """Cada reintento escribe otra linea: la caida empieza en la primera. Y el journal desordenado da lo mismo."""
    lineas = [_linea(f"09:0{m}:10", "WARNING bybit_disconnected retry=32.0s") for m in range(1, 6)]
    lineas.append(_linea("09:06:10", "INFO bybit_connected"))
    for orden in (lineas, lineas[::-1]):
        rc, sale = banco.corre("06:01", "12:00", orden, dict.fromkeys(("09:01", "09:03", "09:06"), 20))
        assert rc == 0 and "9 buckets cortos por la caida" in sale, sale
    rc, sale = banco.corre("06:01", "12:00", lineas, {"09:08": 20})
    assert rc == 1, sale


def test_un_venue_que_no_vuelve_y_uno_que_ya_venia_caido(banco):
    rc, sale = banco.corre("06:01", "12:00", [_linea("11:00:10", "ERROR binance_consumer_failed retry=1.0s")],
                           {"11:30": 0, "11:58": 0})
    assert rc == 0, sale
    vuelve = [_linea("06:04:15", "INFO bybit_connected")]  # su caida es de antes de las 6 h
    assert banco.corre("06:01", "12:00", vuelve, {"06:02": 10, "06:04": 50})[0] == 0
    assert banco.corre("06:01", "12:00", vuelve, {"06:01": 10})[0] == 1  # mas de 130 s antes de volver: sin explicar


# --- los Started huerfanos
def test_el_ultimo_bucket_corto_tambien_es_del_corte(banco):
    banco.arranques(("12:05:40", "12:30:00"), ("06:00:00", "10:02:11"))
    rc, sale = banco.corre("07:00", "12:30", [_systemd("12:06:01", "Started")], {"10:01": 40, "12:06": 55},
                           faltan=("10:02", "12:06"))
    assert rc == 0 and "6 buckets que solapan un reinicio" in sale, sale


def test_un_corte_de_luz_tras_un_reinicio_limpio_de_la_misma_ventana(banco):
    """El Started del corte tiene una parada ANTES, la del reinicio de las 08:10, pero ninguna SUYA."""
    banco.arranques(("12:05:40", "12:30:00"), ("06:00:00", "10:02:11"))
    journal = [*REINICIO, _systemd("12:06:01", "Started")]
    cortos = {"08:10": 50, "12:06": 55}
    rc, sale = banco.corre("07:00", "12:30", journal, cortos, faltan=("10:02", "12:06"))
    assert rc == 0 and "sobre 2 ventanas" in sale, sale
    rc, sale = banco.corre("07:00", "12:30", journal, cortos)
    assert rc == 1 and "10:08/BTCUSDT dice 60s" in sale, sale


def test_sin_saber_cuando_murio_la_maquina_es_no_medido(banco):
    rc, sale = banco.corre("07:00", "12:30", [_systemd("12:06:01", "Started")], {"12:06": 55})
    assert rc == 2 and "el journal no dice cuando se apago la maquina" in sale, sale


def test_la_parada_que_cayo_antes_de_las_seis_horas(banco):
    """Lo de siempre: el Started del borde, con su parada fuera de la ventana."""
    rc, sale = banco.corre("06:01", "12:00", [_systemd("06:02:30", "Started")], {"06:01": 5, "06:02": 20})
    assert rc == 0 and "6 buckets que solapan un reinicio" in sale, sale


def test_un_dia_tranquilo_y_un_reinicio_marcado_dicen_lo_de_siempre(banco):
    rc, sale = banco.corre("06:01", "12:00", [])
    assert rc == 0 and "BRAZO DEL SOLAPE SIN SUJETO Y DECLARADO" in sale and "venue" not in sale, sale
    rc, sale = banco.corre("06:01", "12:00", REINICIO, {"08:10": 50})
    assert rc == 0 and "sobre 1 ventanas" in sale and "venue" not in sale, sale


def test_un_canal_caido_no_es_un_dia_tranquilo(banco):
    ejecutable(banco.tmp / "harness/bin/prod", "#!/bin/sh\nexit 255\n")
    rc, sale = banco.corre("06:01", "12:00", [])
    assert rc == 2 and "el canal del journal" in sale, sale


@pytest.mark.parametrize("dia", [datetime(2027, 1, 1, 6, 0, tzinfo=UTC), datetime(2031, 7, 9, 6, 0, tzinfo=UTC)])
def test_el_ano_que_viene_tambien_se_mide(banco, monkeypatch, dia):
    """El filtro de las filas llevaba el 2026 escrito: desde el 2027-01-01 no quedaba ninguna y el check no media."""
    monkeypatch.setitem(globals(), "DIA", dia)
    rc, sale = banco.corre("06:01", "12:00", [])
    assert rc == 0 and "1077 minutos sin reinicio" in sale, sale
    rc, sale = banco.corre("06:01", "12:00", [], {"09:15": 45})
    assert rc == 1 and "CONTROL POSITIVO ROTO: 3 buckets" in sale, sale


# --- L76B-N2: un corte de luz de menos de seis minutos
CORTO = (("10:04:40", "12:30:00"), ("06:00:00", "10:02:11"))


def _testigo(banco, cuando: str) -> None:
    (banco.dobles / "testigo").write_text(f"{_h(cuando):%Y-%m-%dT%H:%M:%SZ}\n" if cuando else "\n")


def _corte_corto(banco, **k) -> tuple[int, str]:
    """La maquina muere tras las 10:02:11, vuelve a las 10:04:40 y el servicio arranca a las 10:05:01."""
    banco.arranques(*CORTO)
    return banco.corre("07:00", "12:30", [_systemd("10:05:01", "Started")], {"10:05": 55}, **k)


def test_un_minuto_entero_a_traves_de_un_corte_corto_es_rojo(banco):
    """Sin testigo: el minuto en que la maquina estaba arrancando (10:04:40 a 10:05:01) no pudo escucharse entero."""
    rc, sale = _corte_corto(banco)
    assert rc == 1 and "3 buckets que solapan un reinicio pasan por completos: 10:04/" in sale, sale


@pytest.mark.parametrize(("visto", "acusados"), [
    ("10:02:25", ["10:03", "10:04"]),  # vivio hasta las 10:02:25: ni el 10:03 ni el 10:04 pudieron cerrarse
    ("10:02:59", ["10:03", "10:04"]), ("10:03:00", ["10:04"]),  # el borde: un minuto despues son las 10:04:00
    ("10:02:11", ["10:04"]), ("10:01:00", ["10:04"]),  # no pasa de la ultima linea del journal: no dice nada de la maquina
    ("", ["10:04"])])
def test_la_ultima_muestra_de_otro_colector_acota_el_corte(banco, visto, acusados):
    _testigo(banco, visto)
    rc, sale = _corte_corto(banco)
    assert rc == 1 and f"{3 * len(acusados)} buckets que solapan un reinicio pasan por completos" in sale, sale
    assert f": {acusados[0]}/" in sale, sale


def test_un_corte_corto_bien_escrito_no_se_acusa(banco):
    _testigo(banco, "10:02:25")
    rc, sale = _corte_corto(banco, faltan=("10:02", "10:05"))
    assert rc == 0 and "3 buckets que solapan un reinicio llevan marca" in sale, sale


def test_el_testigo_tambien_estrecha_un_corte_largo(banco):
    banco.arranques(("12:05:40", "12:30:00"), ("06:00:00", "10:02:11"))
    _testigo(banco, "10:02:25")
    rc, sale = banco.corre("07:00", "12:30", [_systemd("12:06:01", "Started")], {"12:06": 55})
    assert rc == 1 and "10:03/BTCUSDT dice 60s" in sale and "10:02/" not in sale, sale


# --- LR10-S: los cortos de hoy, con las lineas que escribe el colector
@pytest.mark.parametrize("venue", ["binance", "bybit"])
def test_el_minuto_en_que_vuelve_el_dato_tambien_esta_explicado(banco, venue):
    """El socket abre a las :58 y la primera operacion llega a las :27 del minuto siguiente: los dos minutos van cortos. K52 cierra la
    caida en «_connected», que ahora se dice al oirla; dicha al abrir, el segundo minuto salia sin explicar."""
    cortos = {"09:00": 40, "09:01": 33}
    antes = [_linea("09:00:50", f"WARNING {venue}_disconnected error=OSError code=104 cerro=red motivo='x' sin_mensajes=0.1s retry=1.0s"),
             _linea("09:00:58", f"INFO {venue}_socket_abierto")]
    rc, sale = banco.corre("06:01", "12:00", [*antes, _linea("09:01:27", f"INFO {venue}_connected")], cortos)
    assert rc == 0 and "6 buckets cortos por la caida de un venue" in sale, sale
    rc, sale = banco.corre("06:01", "12:00", [antes[0], _linea("09:00:58", f"INFO {venue}_connected")], cortos)
    assert rc == 1, sale


def test_tras_un_arranque_bybit_puede_tardar_un_minuto_mas_que_binance(banco):
    """Binance se oye a las :28 y Bybit a las :05 del minuto siguiente: ese minuto dice 55 por Bybit, y lo explica su linea de arranque."""
    lineas = [*REINICIO[:3], _linea("08:10:27", "INFO bybit_disconnected arranque"), _linea("08:10:27", "INFO binance_disconnected arranque"),
              _linea("08:10:28", "INFO binance_connected"), _linea("08:11:05", "INFO bybit_connected")]
    cortos = {"08:10": 32, "08:11": 55}
    rc, sale = banco.corre("06:01", "12:00", lineas, cortos)
    assert rc == 0, sale
    rc, sale = banco.corre("06:01", "12:00", [x for x in lineas if "arranque" not in x], cortos)
    assert rc == 1, sale


@pytest.mark.parametrize("venue", ["binance", "bybit"])
@pytest.mark.parametrize(("volvio", "segundos", "rc_debido"), [("09:01:59", 59, 0), ("09:01:59", 58, 1), ("09:01:58", 59, 1)])
def test_la_vuelta_justo_antes_del_minuto_explica_el_59_del_siguiente(banco, venue, volvio, segundos, rc_debido):
    """La primera operacion llega a las 09:01:59: una moneda callada dice 59 en las 09:02 (CRUCE_S). Un 58, o volver un
    segundo antes, ya es de otra cosa y sale rojo."""
    lineas = [_linea("09:01:40", f"WARNING {venue}_disconnected error=OSError code=104 retry=1.0s"), _linea(volvio, f"INFO {venue}_connected")]
    rc, sale = banco.corre("06:01", "12:00", lineas, {"09:01": 40, "09:02": segundos})
    assert rc == rc_debido, sale
    assert ("CONTROL POSITIVO ROTO: 3 buckets" in sale and "09:02/" in sale) is bool(rc_debido), sale


def _dicha(caplog, moneda: str | None, cuando: str, **mas) -> str:
    """La linea tal como la escribe el colector: la hace Escucha, no esta prueba."""
    caplog.clear()
    ahora = _h(cuando).timestamp()
    with pytest.MonkeyPatch.context() as mp, caplog.at_level("WARNING"):
        mp.setattr("app.escucha.time.time", lambda: ahora)
        Escucha("bybit").tira(moneda, mas.get("precio", "10"), "1", mas.get("ts_ms", int(ahora * 1000) + 5000))
    return _linea(cuando, f"WARNING app.escucha {caplog.records[-1].getMessage()}")


def test_las_operaciones_tiradas_explican_su_minuto_y_su_moneda_y_se_nombran(banco, caplog):
    btc, todas = _dicha(caplog, "BTC", "09:15:20"), _dicha(caplog, None, "10:20:10", precio="x")
    monedas = ("BTC", "ETH", "SOL")
    assert "minutos=[BTC 09:15 adelantada x1]" in btc and "minutos=[todas 10:20 " in todas
    rc, sale = banco.corre("06:01", "12:00", [btc, todas], {("09:15", "BTC"): 59, "10:20": 59}, monedas=monedas)
    assert rc == 0 and "4 buckets cortos por OPERACIONES TIRADAS" in sale, sale
    for otro in (("09:15", "ETH"), ("09:16", "BTC"), ("10:21", "BTC")):
        rc, sale = banco.corre("06:01", "12:00", [btc, todas], {("09:15", "BTC"): 59, "10:20": 59, otro: 59}, monedas=monedas)
        assert rc == 1 and f"CONTROL POSITIVO ROTO: 1 buckets marcados sin reinicio que los explique: {otro[0]}/{otro[1]}" in sale, sale


def test_la_hora_de_una_tirada_es_la_del_dia_de_su_linea(banco, caplog):
    """La linea trae solo la hora: dicha a las 06:03 de una operacion de las 06:01, es de hoy y no de ayer."""
    linea = _dicha(caplog, "BTC", "06:03:00", ts_ms=int(_h("06:01:30").timestamp() * 1000), precio="x")
    rc, sale = banco.corre("06:01", "12:00", [linea], {("06:01", "BTC"): 59}, monedas=("BTC", "ETH", "SOL"))
    assert rc == 0 and "1 buckets cortos por OPERACIONES TIRADAS" in sale, sale
