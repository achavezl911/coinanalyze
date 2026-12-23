"""VIG-1-R (decision 3): 30 min (cinta, libro) o 60 (lo demas) solo cuando calla la fuente ENTERA, todas sus bolsas a la vez; una
bolsa, un activo o varias sin ser todas, 180. Y los 15 dias de cortes que describe la auditoria: 3 mensajes como mucho."""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta

import pytest
from test_vig1_fuentes import (
    ACTIVOS,
    CINTA,
    FUNDING,
    LIBRO,
    MIN,
    PERP,
    T0,
    TRIM,
    Mundo,
    Vigia,
    corte,
)

from app.bot import informativas as inf
from app.bot import vigia

A = T0 + timedelta(hours=8)
ENTERAS = {"orderflow": CINTA, "libro": LIBRO, "derivados": PERP, "derivados:trimestrales": TRIM}
PLAZO = {"orderflow": 30, "libro": 30, "derivados": 60, "derivados:trimestrales": 60}


def _llena(s: str) -> int:
    """Los derivados se miden de muestra a muestra: un corte de n min deja n + 1 entre lecturas."""
    return 1 if s.startswith("derivados") else 0


@pytest.mark.parametrize("desfase", range(5))
@pytest.mark.parametrize("fuente", ENTERAS)
@pytest.mark.parametrize("de_mas", [-1, 0, 1])
def test_la_fuente_entera_en_su_borde(fuente, desfase, de_mas):
    n = PLAZO[fuente] - _llena(fuente) + de_mas
    v = Vigia(Mundo(corte(ENTERAS[fuente], n)), desfase)
    v.corre(4, desde=T0 + timedelta(hours=7))
    alertas = [x for _, x in v.enviados if "ALERTA" in x or "ya han vuelto" in x]
    assert len(alertas) == (de_mas >= 0) and len(v.enviados) <= 2, v.enviados
    if alertas:
        assert v.enviados[0][0] - A <= timedelta(minutes=PLAZO[fuente] + 8)
        assert f"{n + _llena(fuente)} min sin lectura buena" in v.enviados[-1][1]


@pytest.mark.parametrize("desfase", range(5))
@pytest.mark.parametrize("parte", [CINTA[3:6], LIBRO[3:6], LIBRO[4:5], LIBRO[:6], CINTA[3:6] + LIBRO[3:6], PERP[3:], PERP[:1], TRIM[1:],
                                   [LIBRO[0], LIBRO[3], LIBRO[6]]],
                         ids=["bolsa-cinta", "bolsa-libro", "un-activo", "dos-de-tres", "bolsa-en-dos-fuentes", "bolsa-derivados",
                              "un-perp", "un-trimestral", "un-activo-en-todas"])
def test_una_parte_a_los_180(parte, desfase):
    """179 nada; 180 y 181, un aviso, con lo que duro. (El borde exacto de lo que sigue callado, abajo.)"""
    for n in (31, 61, 179, 180, 181):
        v = Vigia(Mundo(corte(parte, n - _llena(parte[0]))), desfase)
        v.corre(5, desde=T0 + timedelta(hours=7))
        alertas = [x for _, x in v.enviados if "ALERTA" in x or "ya han vuelto" in x]
        assert len(alertas) == (n >= 180) and len(v.enviados) <= 2, (n, v.enviados)
        if alertas:
            assert f"3 h {n - 180} min sin lectura buena" in v.enviados[-1][1]


def _m(ultimas: dict, t: datetime) -> dict:
    return vigia._memoria({"ultimas": {s: x.isoformat() for s, x in ultimas.items()}, "leidos": {"latidos": t.isoformat()}})


def _cae(m: dict, ahora: datetime, latidos: dict | None = None, sin_leer: dict | None = None) -> set:
    lectura = {"series": {}, "latidos": latidos or {}, "filas": [s for s in inf.FUENTES_SQL if s not in (sin_leer or {})], "sin_leer": sin_leer or {}}
    return {s for c in vigia.sigue_fuentes(ahora, m, lectura, set())["caidas"] for s in c["series"]}


@pytest.mark.parametrize(("una", "otra", "plazo"), [(LIBRO[0], LIBRO[3], 183), (CINTA[0], CINTA[1], 183), (PERP[0], PERP[1], 180), (TRIM[0], TRIM[1], 180)])
def test_borde_exacto_de_una_parte(una, otra, plazo):
    """Un microsegundo antes no; justo, si. La otra serie de la fuente, viva."""
    for falta, sale in ((timedelta(microseconds=1), False), (timedelta(0), True)):
        ahora = A + timedelta(minutes=plazo) - falta
        assert _cae(_m({una: A, otra: ahora - MIN}, A), ahora) == ({una} if sale else set())


def test_la_entera_cuenta_desde_que_callo_la_ultima():
    """Una bolsa cae a las 08:00 y el resto a las 08:50: el libro entero lleva callado desde las 08:50, y a las 09:23 se dice todo."""
    resto = A + 50 * MIN
    for falta, sale in ((timedelta(microseconds=1), False), (timedelta(0), True)):
        m = _m({s: A if s in LIBRO[:3] else resto for s in LIBRO}, A)
        assert _cae(m, resto + 33 * MIN - falta) == (set(LIBRO) if sale else set())


@pytest.mark.parametrize("desfase", range(5))
@pytest.mark.parametrize(("primera", "avisos"), [(29, 0), (30, 1), (31, 1)])
def test_la_entera_acaba_cuando_vuelve_la_primera(primera, avisos, desfase):
    """El libro entero 30 min; las demas bolsas siguen hasta 100: no es ya la fuente entera, y a los 179 una parte no avisa."""
    v = Vigia(Mundo(corte(LIBRO[:3], primera) | corte(LIBRO[3:], 100)), desfase)
    v.corre(5, desde=T0 + timedelta(hours=7))
    assert sum("ALERTA" in x for _, x in v.enviados) == avisos, v.enviados


def test_una_parte_no_viaja_en_el_aviso_de_otra_fuente_entera():
    """Cae el libro entero 40 min y, a la vez, una bolsa de los derivados 2 h: de la bolsa, ni palabra."""
    v = Vigia(Mundo(corte(LIBRO, 40) | corte(PERP[3:], 120)))
    v.corre(6, desde=T0 + timedelta(hours=7))
    assert len(v.enviados) == 2 and not any("derivados" in x for _, x in v.enviados), v.enviados


@pytest.mark.parametrize("desfase", range(5))
def test_todas_las_fuentes_a_la_vez_son_un_aviso(desfase):
    """Sin red: la cinta y el libro pasan a los 30 y los derivados a los 60, pero es una caida."""
    v = Vigia(Mundo(corte(CINTA + LIBRO + PERP + TRIM, 90)), desfase)
    v.corre(5, desde=T0 + timedelta(hours=7))
    assert len(v.enviados) == 2 and all("derivados" in x and "orderflow" in x and "libro" in x for _, x in v.enviados), v.enviados


def test_por_el_latido():
    """Sin permiso para las filas: vivo y «degraded» puede ser una bolsa (180); el latido parado es la fuente entera (30 y 60)."""
    sin = dict.fromkeys(inf.FUENTES_SQL, inf.SIN_PERMISO)
    for s, entera, parte in (("libro", 33, 183), ("derivados", 60, 180), (FUNDING, 60, 180)):
        for falta, sale in ((timedelta(microseconds=1), set()), (timedelta(0), {s})):
            t = A + timedelta(minutes=entera) - falta
            assert _cae(_m({s: A}, t), t, {s: (True, A)}, sin) == sale
            assert _cae(_m({s: A - 20 * MIN}, t), t, {s: (False, A)}, sin) == sale  # fallaba ya, y ademas se paro
            t = A + timedelta(minutes=parte) - falta
            assert _cae(_m({s: A}, t), t, {s: (False, t)}, sin) == sale


def test_un_hueco_del_latido_ya_cerrado_no_se_cuenta_como_caida():
    """Sin permiso para las filas, 45 min «degraded» y vuelta: pudo ser una bolsa (180), asi que no hay aviso, ni al volver."""
    m, avisos = vigia._memoria({}), []
    for k in range(-6, 30):
        t = A + 5 * k * MIN
        lectura = {"series": {}, "latidos": {"libro": (not 0 <= k < 8, t)}, "filas": [],
                   "sin_leer": dict.fromkeys(inf.FUENTES_SQL, inf.SIN_PERMISO)}
        m = vigia.sigue_fuentes(t, m, lectura, set())
        for aviso, dado in vigia.avisos_fuentes(t, m):
            avisos.append(aviso)
            m = dado
    assert avisos == []


def test_sin_los_latidos_no_se_inventa_nada_de_ellos():
    """pipeline_heartbeat ilegible: lo que se juzgaba por latido no se juzga, ni al volver se le inventa una caida."""
    m, t = _m({FUNDING: A}, A), A + timedelta(hours=9)
    lectura = {"series": {}, "latidos": {}, "filas": list(inf.FUENTES_SQL), "sin_leer": {inf.LATIDOS: inf.SIN_PERMISO}}
    m = vigia._memoria(json.loads(json.dumps(vigia._guarda(vigia.sigue_fuentes(t, m, lectura, set())))))
    assert m["caidas"] == [] and m["ultimas"] == {FUNDING: A} and m["leidos"][inf.LATIDOS] == A
    vuelve = {"series": {}, "latidos": {FUNDING: (True, t + MIN)}, "filas": list(inf.FUENTES_SQL), "sin_leer": {}}
    assert vigia.sigue_fuentes(t + MIN, m, vuelve, set())["caidas"] == []


def test_reinicios_en_una_parte_y_en_la_entera():
    """El vigia parado 20 min cinco veces, y una sobre la vuelta: ni pierde ni repite."""
    for cortes, dura in ((corte(LIBRO[3:6], 300), "5 h 0 min"), (corte(LIBRO, 100), "100 min")):
        v = Vigia(Mundo(cortes))
        paradas = [A + timedelta(minutes=m) for m in (20, 95, 170, 230, 290)]
        t = T0 + timedelta(hours=6, seconds=30)
        while t < T0 + timedelta(hours=16):
            if not any(a <= t < a + timedelta(minutes=20) for a in paradas):
                v.pasada(t)
            t += vigia.PASADA
        assert ["ALERTA" in x for _, x in v.enviados] == [True, False] and dura in v.enviados[1][1], v.enviados


def _cdmx(dia: int, hora: str) -> datetime:
    h, m = map(int, hora.split(":"))
    return datetime(2026, 12, dia, h + 6, m, tzinfo=UTC) if h < 18 else datetime(2026, 12, dia + 1, h - 18, m, tzinfo=UTC)


BOLSAS = ("binance_usdm", "bybit_linear", "coinbase_spot", "deribit_perp")
QUINCE = [f"{f} {b} {a}" for f in ("orderflow", "libro") for b in BOLSAS for a in ACTIVOS] + PERP
# (series, desde, hasta) en hora de CDMX, sacados de los 13 avisos de la auditoria: cada uno salio ~33 min despues de su caida
CORTES = [
    ([s for s in QUINCE if "deribit" in s], _cdmx(15, "03:01"), _cdmx(15, "03:49")),  # 48 min
    (["libro coinbase_spot ETH", "libro coinbase_spot SOL"], _cdmx(15, "08:20"), _cdmx(15, "09:40")),  # 80
    (["libro coinbase_spot SOL"], _cdmx(16, "13:36"), _cdmx(16, "15:02")),  # 86
    (["libro coinbase_spot ETH"], _cdmx(17, "17:50"), _cdmx(18, "00:53")),  # 7 h 3 min
    (["orderflow coinbase_spot BTC"], _cdmx(19, "10:05"), _cdmx(19, "12:20")),  # y vuelve a trozos
    (["libro coinbase_spot BTC"], _cdmx(19, "10:05"), _cdmx(19, "12:46")),
    (["libro coinbase_spot ETH", "libro coinbase_spot SOL"], _cdmx(19, "10:16"), _cdmx(19, "12:20")),
    (["libro coinbase_spot BTC"], _cdmx(19, "12:58"), _cdmx(19, "15:59")),  # recae: 181 min
]
APAGONES = [(_cdmx(19, "18:10"), 50), (_cdmx(22, "04:00"), 95), (_cdmx(22, "15:30"), 40)]  # los tres cortes de luz: (cuando, min)


def test_los_15_dias_de_la_auditoria_son_tres_mensajes():
    """Del 8 al 23 de diciembre, una pasada cada 5 min: con 30/60 para todo eran 13 mensajes."""
    cortes: dict = {}
    for series, a, b in [*CORTES, *((QUINCE, a, a + timedelta(minutes=n)) for a, n in APAGONES)]:
        for s in series:
            cortes.setdefault(s, []).append((a, b))
    inicio = datetime(2026, 12, 8, 6, 0, tzinfo=UTC)
    v = Vigia(Mundo(cortes, QUINCE, inicio))
    t, anterior = inicio + timedelta(minutes=10, seconds=30), None
    while t < datetime(2026, 12, 23, 6, 0, tzinfo=UTC):
        if not any(a <= t < a + timedelta(minutes=n) for a, n in APAGONES):  # el vigia tampoco corre sin luz
            arranque = next((a + timedelta(minutes=n) for a, n in APAGONES if anterior and anterior < a + timedelta(minutes=n) <= t), None)
            v.pasada(t, apagon=(anterior, arranque) if arranque else None)
            anterior = t
        t += vigia.PASADA
    horas = [(x.astimezone(inf.CDMX).strftime("%d %H:%M"), y) for x, y in v.enviados]
    assert [h for h, _ in horas] == ["17 20:55", "18 00:55", "19 16:05"], horas  # las mismas horas que dio la auditoria a 180/180
    assert "libro coinbase_spot (ETH): sin lectura buena desde las 17:50 (CDMX)" in horas[0][1]
    assert "libro coinbase_spot (ETH): 7 h 3 min sin lectura buena" in horas[1][1]
    assert "libro coinbase_spot (BTC): 3 h 1 min sin lectura buena, de las 12:58 (CDMX) a las 15:59 (CDMX)" in horas[2][1]


def test_los_dias_en_blanco_no_mandan_nada():
    v = Vigia(Mundo({}, QUINCE))
    assert v.corre(48) == []
