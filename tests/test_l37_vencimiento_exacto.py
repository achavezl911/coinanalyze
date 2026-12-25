"""Z3-19 · La salida del retro de CVD es la sesion con la fecha EXACTA, y las ventanas son seguidas.

Contando filas, una sesion ausente corria la salida un dia y una perdida del 10 % salia como
ganancia del 10 %. Lo esperado se calcula AQUI por calendario, sin la aritmetica de indices de la
funcion: la senal de cada dia es la lectura «de hoy» con lo que habia ese dia.
"""

import random
from datetime import date, datetime, timedelta

import pytest

from app.interpretation import cvd_swing_read

INICIO = date(2025, 9, 1)  # cruza los dos cambios de hora, un fin de ano y todos los fines de semana
DIA = timedelta(days=1)


def _sesiones(n: int, semilla: int = 19) -> list[dict]:
    azar = random.Random(semilla)
    precio, filas = 100.0, []
    for i in range(n):
        precio *= 1 + azar.gauss(0, 0.02)
        filas.append({"session_date": INICIO + i * DIA, "price_close": precio,
                      "cvd_spot_usd": azar.gauss(0, 1e6), "cvd_fut_usd": azar.gauss(0, 1e7)})
    return filas


def _sin(filas: list[dict], *fechas: date) -> list[dict]:
    return [f for f in filas if f["session_date"] not in fechas]


def _resultados(filas: list[dict]) -> dict[date, tuple[str, float]]:
    """{entrada: (lado, retorno firmado)} por calendario, sobre una serie completa."""
    cierre = {f["session_date"]: f["price_close"] for f in filas}
    salen = {}
    for k in range(93, len(filas) + 1):
        entrada = filas[k - 1]["session_date"]
        lado = cvd_swing_read(filas[k - 93 : k])["signal"]
        if lado != "ESPERAR" and entrada + 2 * DIA in cierre:
            r = (cierre[entrada + 2 * DIA] / cierre[entrada] - 1) * 100
            salen[entrada] = (lado, r if lado == "LONG" else -r)
    return salen


def _con_ausentes(filas: list[dict], *ausentes: date) -> dict[date, tuple[str, float]]:
    """Lo mismo cuando faltan sesiones (LR7), con la regla escrita por fechas: hasta 3 de las 91 pueden faltar y ninguna de
    las 4 ultimas; en la base, una ventana de 3 dias o un cambio de precio que use una ausente no entra en la muestra."""
    hay = {f["session_date"]: f for f in _sin(filas, *ausentes)}
    pct = lambda v, muestra: 100 * sum(m <= v for m in muestra) / len(muestra)  # noqa: E731
    flujo = lambda d: sum(hay[d - k * DIA]["cvd_spot_usd"] for k in (2, 1, 0))  # noqa: E731
    cambio = lambda d: (hay[d]["price_close"] / hay[d - 3 * DIA]["price_close"] - 1) * 100  # noqa: E731
    salen = {}
    for d in hay:
        ventana = [d - k * DIA for k in range(91)]
        if ventana[-1] < INICIO or sum(v not in hay for v in ventana) > 3 or any(v not in hay for v in ventana[:4]):
            continue
        flujos = [flujo(v) for v in ventana[1:-2] if all(v - k * DIA in hay for k in (0, 1, 2))]
        cambios = [cambio(v) for v in ventana[1:-3] if v in hay and v - 3 * DIA in hay]
        score = pct(flujo(d), flujos) - pct(cambio(d), cambios)
        if abs(score) >= 30 and d + 2 * DIA in hay:
            r = (hay[d + 2 * DIA]["price_close"] / hay[d]["price_close"] - 1) * 100
            salen[d] = ("LONG", r) if score > 0 else ("SHORT", -r)
    return salen


def _coincide(leido: dict, esperado: dict[date, tuple[str, float]]) -> None:
    b = leido["backtest"]
    assert b["trades"] == len(esperado)
    assert b["longs"] == sum(lado == "LONG" for lado, _ in esperado.values())
    assert b["shorts"] == sum(lado == "SHORT" for lado, _ in esperado.values())
    retornos = [r for _, r in esperado.values()]
    assert b["mean_return_pct"] == pytest.approx(sum(retornos) / len(retornos), abs=6e-4)
    assert b["win_rate_pct"] == pytest.approx(100 * sum(r > 0 for r in retornos) / len(retornos), abs=0.06)


@pytest.fixture(scope="module")
def serie():
    # 92 dias planos delante: las entradas 90 y 91 no tienen 93 filas detras y `_resultados` no las ve
    filas = _sesiones(330)
    for f in filas[:92]:
        f.update(price_close=100.0, cvd_spot_usd=1.0, cvd_fut_usd=1.0)
    return filas, _resultados(filas)


def test_con_la_serie_completa_el_retro_es_el_del_calendario(serie):
    filas, todos = serie
    assert len(todos) > 60 and {lado for lado, _ in todos.values()} == {"LONG", "SHORT"}
    _coincide(cvd_swing_read(filas), todos)
    assert _con_ausentes(filas) == todos


@pytest.mark.parametrize("falta,la_entrada_cuenta", [(0, False), (1, True), (2, False)],
                         ids=["entrada", "en-medio", "salida"])
def test_una_fecha_ausente_quita_solo_lo_que_no_se_puede_medir(serie, falta, la_entrada_cuenta):
    """Sin el dia X no hay entrada con X entre sus 4 ultimas, ni resultado que venza en X (LR7: X en la base ya no la apaga)."""
    filas, todos = serie
    entrada = next(d for d in todos if d >= INICIO + 130 * DIA)
    x = entrada + falta * DIA
    esperado = _con_ausentes(filas, x)
    assert (entrada in esperado) is la_entrada_cuenta
    assert not {x, x + DIA, x + 2 * DIA, x + 3 * DIA, x - 2 * DIA} & set(esperado) and len(esperado) > 60
    _coincide(cvd_swing_read(_sin(filas, x)), esperado)


def test_la_salida_ausente_no_es_la_siguiente_fila():
    """El caso del informe: 90 -> 81 (-10 %) no puede volverse 90 -> 99 (+10 %)."""
    filas = [{"session_date": date(2026, 1, 1) + i * DIA, "cvd_fut_usd": 1,
              "cvd_spot_usd": 100 if i == 90 else 1,
              "price_close": {90: 90, 91: 90, 92: 81, 93: 99}.get(i, 100)} for i in range(200)]
    assert cvd_swing_read(filas[:93])["backtest"]["mean_return_pct"] == -10
    sin_salida = cvd_swing_read([f for i, f in enumerate(filas) if i != 92])
    # entran el dia 90 y el 91; el 90 vencia en el 92, que falta: queda solo 91 -> 93 (90 -> 99)
    assert sin_salida["backtest"]["trades"] == 1
    assert sin_salida["backtest"]["mean_return_pct"] == 10


def test_el_cierre_de_salida_sin_medir_tampoco_da_resultado(serie):
    filas, todos = serie
    entrada = next(d for d in todos if d >= INICIO + 130 * DIA)
    nula = [{**f, "price_close": None} if f["session_date"] == entrada + 2 * DIA else f for f in filas]
    assert cvd_swing_read(nula)["backtest"] == cvd_swing_read(_sin(filas, entrada + 2 * DIA))["backtest"]


@pytest.mark.parametrize("atras,disponible", [(1, False), (2, False), (3, False), (4, True), (89, True),
                                              (90, True), (91, True), (92, True)])
def test_la_lectura_de_hoy_exige_sus_91_fechas_y_ni_una_mas(serie, atras, disponible):
    filas, _ = serie
    leido = cvd_swing_read(_sin(filas, filas[-1]["session_date"] - atras * DIA))
    assert leido["available"] is disponible
    assert ("Cobertura" in leido.get("warning", "")) is (disponible and atras <= 90)  # LR7: dentro de las 91, se dice
    if disponible and atras > 90:
        entera = cvd_swing_read(filas)
        assert {k: leido[k] for k in ("signal", "score", "evidence", "reference_levels")} == {
            k: entera[k] for k in ("signal", "score", "evidence", "reference_levels")}
    elif not disponible:
        falta = filas[-1]["session_date"] - atras * DIA  # L37-P: el motivo dice que sesion falta
        assert leido == {"available": False,
                         "reason": f"La ventana contiene datos incompletos: falta la fila de la sesión {falta}."
                         f" Vuelve con la sesión {falta + 4 * DIA} si las que faltan por llegar vienen enteras."}


def test_dos_fechas_ausentes_seguidas_y_separadas(serie):
    filas, _ = serie
    for xs in ((INICIO + 140 * DIA, INICIO + 141 * DIA), (INICIO + 120 * DIA, INICIO + 150 * DIA)):
        _coincide(cvd_swing_read(_sin(filas, *xs)), _con_ausentes(filas, *xs))
    cuatro = [INICIO + k * DIA for k in (140, 150, 160, 170)]  # y con 4 no hay entrada que las tenga dentro
    esperado = _con_ausentes(filas, *cuatro)
    assert not [d for d in esperado if cuatro[-1] <= d <= cuatro[0] + 90 * DIA]
    _coincide(cvd_swing_read(_sin(filas, *cuatro)), esperado)


def test_la_fecha_que_llega_tarde_y_el_desorden_dan_lo_mismo_que_la_serie_en_orden(serie):
    filas, _ = serie
    entera = cvd_swing_read(filas)
    tarde = _sin(filas, filas[200]["session_date"]) + [filas[200]]
    assert cvd_swing_read(tarde) == entera
    revueltas = filas[:]
    random.Random(3).shuffle(revueltas)
    assert cvd_swing_read(revueltas) == entera


def test_una_fecha_repetida_no_se_usa_ni_de_entrada_ni_de_salida(serie):
    """La clave (symbol, session_date) no lo deja pasar; si pasara, dos cierres no son un cierre."""
    filas, todos = serie
    x = INICIO + 140 * DIA
    doble = filas + [{**filas[140], "price_close": filas[140]["price_close"] * 2}]
    esperado = {d: v for d, v in todos.items() if (d < x or d > x + 90 * DIA) and d + 2 * DIA != x}
    _coincide(cvd_swing_read(doble), esperado)
    assert cvd_swing_read(filas + [filas[-1]])["available"] is False


def test_la_fecha_vale_como_date_como_datetime_y_como_texto(serie):
    filas, _ = serie
    entera = cvd_swing_read(filas)
    texto = cvd_swing_read([{**f, "session_date": f["session_date"].isoformat()} for f in filas])
    hora = cvd_swing_read([{**f, "session_date": datetime.combine(f["session_date"], datetime.min.time())}
                           for f in filas])
    assert texto == entera
    assert hora["backtest"] == entera["backtest"]


def test_una_fecha_ilegible_no_es_una_sesion(serie):
    filas, _ = serie
    mala = [{**f, "session_date": None} if i == len(filas) - 1 else f for i, f in enumerate(filas)]
    assert cvd_swing_read(mala)["as_of"] == str(filas[-2]["session_date"])
    assert cvd_swing_read([{**f, "session_date": "?"} for f in filas])["available"] is False
