"""CAP-10 · a: el umbral de «orden grande» se calibra con los ultimos 7 dias COMPLETOS (apagado salvo ORDERFLOW_UMBRAL_7_DIAS=1), y las
lecturas dicen si U cambio dentro de lo que sirven.

Con PostgreSQL de verdad y fechas fijas: todo va con `ahora` explicito."""

from __future__ import annotations

import logging
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal as D

import pytest
from cap9_util import Base

from app import orderflow as of
from app import orderflow_juicio as oj
from app import orderflow_lectura as ol
from app.metrics import COBERTURA_MINIMA

DIA = timedelta(days=1)
PERP = [v for v in of.MERCADOS if v not in of.VENUES_SPOT]
SPOT = [v for v in of.MERCADOS if v in of.VENUES_SPOT]
LUNES = datetime(2026, 12, 21, tzinfo=UTC)
# 1000 USD por tipo y dia; el 10 % de arriba empieza en 44 y el 2 % en 48 (perp), y en 34 y 34 (spot)
ESCALONES = {"perp": {48: 20_000, 44: 80_000, 40: 900_000}, "spot": {38: 5_000, 34: 95_000, 30: 900_000}}
TOTAL = 1_000_000


class Pool:
    def __init__(self, conn) -> None:
        self.conn = conn

    def acquire(self):
        return self

    async def __aenter__(self):
        return self.conn

    async def __aexit__(self, *_):
        return False


@pytest.fixture
async def c():
    async with Base() as base:
        await base.conn.execute("SELECT ensure_temporal_partitions($1, 16, 5)", LUNES)
        yield base.conn


@pytest.fixture
def encendido(monkeypatch):
    monkeypatch.setenv("ORDERFLOW_UMBRAL_7_DIAS", "1")
    getattr(oj, "_DICHO", {}).clear()


async def _dia(c, dia: date, *, marca: bool | None = False, minuto: dict | None = None, sin_oir: dict | None = None,
               escalones: dict | None = None, activo: str = "BTC") -> None:
    """Un dia: su histograma, los USD de sus minutos (`minuto` por tipo; si no, los mismos), sus segundos y su marca (None: sin sumar)."""
    t0 = datetime(dia.year, dia.month, dia.day, tzinfo=UTC)
    for tipo, venues in (("perp", PERP), ("spot", SPOT)):
        for k, usd in (escalones or ESCALONES)[tipo].items() if marca is False else ():
            await c.execute("INSERT INTO orderflow_tamano(dia,venue,symbol,compra,escalon,n,usd) VALUES ($1,$2,$3,true,$4,1,$5)",
                            dia, venues[0], activo, k, D(usd))
        await c.execute("""INSERT INTO orderflow_minuto(ts,venue,symbol,compra_usd,venta_usd,compra_base,venta_base,compras,ventas,
                           compra_grande_usd,venta_grande_usd,compras_grandes,ventas_grandes) VALUES ($1,$2,$3,$4,0,0,0,0,0,0,0,0,0)""",
                        t0 + timedelta(hours=5), venues[0], activo, D((minuto or {}).get(tipo, TOTAL)))
        await c.execute("""INSERT INTO orderflow_cobertura(ts,venue,symbol,segundos,operaciones,definitivo)
                           SELECT $1::timestamptz + (i || ' min')::interval, v, $2,
                                  greatest(0, 60 - greatest(0, $4 - 60 * i))::int, 0, true
                             FROM generate_series(0, 1439) i, unnest($3::text[]) v
                            WHERE v <> $3[1]
                            UNION ALL
                           SELECT $1::timestamptz + (i || ' min')::interval, $3[1], $2,
                                  60 - least(60, greatest(0, $5 - 60 * i))::int, 0, true FROM generate_series(0, 1439) i""",
                        t0, activo, venues, 0, (sin_oir or {}).get(tipo, 0))
    if marca is not None:
        await c.execute("INSERT INTO orderflow_tamano_hecha(dia,symbol,filas,perdida) VALUES ($1,$2,$3,$4)", dia, activo,
                        None if marca else 0, marca)


async def _siembra(c, buenos: list[int], perdidos: list[int] = (), **mas) -> None:
    for d in buenos:
        await _dia(c, date(2026, 12, d), **mas)
    for d in perdidos:
        await _dia(c, date(2026, 12, d), marca=True)


async def _recalcula(c, d: int, h: int = 1) -> set:
    return {o[1:] for o in await of.recalcula_umbrales(Pool(c), None, ahora=datetime(2026, 12, d, h, 20, tzinfo=UTC)) if o[0] == "BTC"}


async def _filas(c) -> list[tuple]:
    return [tuple(f) for f in await c.fetch("SELECT symbol,tipo,nivel,usd,escalon,desde,hasta,origen,dias,calibrada FROM orderflow_umbral "
                                            "ORDER BY 1,2,3,6")]


NUEVO = {("perp", "grande", "nuevo", 44, 7), ("perp", "muy_grande", "nuevo", 48, 7), ("spot", "grande", "nuevo", 34, 7),
         ("spot", "muy_grande", "nuevo", 34, 7)}
HECHA = {(t, n, "hecha", k, d) for t, n, _, k, d in NUEVO}
# Lo de 140 el 2026-12-25: los dias que se perdieron y los que no
BUENOS, PERDIDOS = [11, 12, 13, 14, 16, 21, 23, 24], [15, 17, 18, 19, 20, 22]


async def test_a_con_siete_dias_completos_sueltos_se_calibra_y_dice_cuales(c, encendido, caplog):
    """Lo de 140: ninguna semana natural entera, y si 7 dias completos de los 14 anteriores al 12-24."""
    caplog.set_level(logging.INFO)
    await _siembra(c, BUENOS, PERDIDOS)
    antes = await _filas(c)
    assert await _recalcula(c, 25) == NUEVO  # en la base: («-», «-», «pocos_dias», None, 2)
    filas = [f for f in await _filas(c) if f not in antes]
    assert {f[5:] for f in filas if f[6] is None} == {(datetime(2026, 12, 24, tzinfo=UTC), None, "semanal", 7, True)}
    linea, = [r.getMessage() for r in caplog.records if "orderflow_umbral_dias symbol=BTC" in r.getMessage()]
    assert "corte=2026-12-24 usa=2026-12-11,2026-12-12,2026-12-13,2026-12-14,2026-12-16,2026-12-21,2026-12-23 fuera=" in linea
    assert "2026-12-22(perdido)" in linea
    # repetido: ni otra fila ni otra linea, tampoco a la vuelta siguiente ni dos dias despues, con otro dia completo
    despues = await _filas(c)
    await _dia(c, date(2026, 12, 25))
    assert await _recalcula(c, 25, 2) == await _recalcula(c, 26) == HECHA
    assert await _filas(c) == despues
    assert len([r for r in caplog.records if "orderflow_umbral_dias symbol=BTC" in r.getMessage()]) == 1


async def test_a_con_seis_no_cambia_y_dice_por_que(c, encendido, caplog):
    caplog.set_level(logging.INFO)
    await _siembra(c, BUENOS[1:-1], [*PERDIDOS, 11, 24])
    antes = await _filas(c)
    assert await _recalcula(c, 25) == {("-", "-", "pocos_dias", None, 6)}  # del 12-11 al 12-24
    assert await _filas(c) == antes
    dicho = [r.getMessage() for r in caplog.records if "symbol=BTC corte=2026-12-25" in r.getMessage()]
    assert dicho and "hay=6 de 7: el umbral sigue como estaba" in dicho[0] and "2026-12-24(perdido)" in dicho[0]


async def test_a_no_se_miran_mas_de_catorce_dias(c, encendido):
    """El setimo dia esta 14 dias antes del corte: cuenta. Uno mas atras, no."""
    await _siembra(c, [11, 12, 13, 14, 15, 16, 24], [17, 18, 19, 20, 21, 22, 23])  # 12-25 - 14 = 12-11
    assert await _recalcula(c, 25) == NUEVO
    async with Base() as otra:
        await otra.conn.execute("SELECT ensure_temporal_partitions($1, 16, 5)", LUNES)
        await _siembra(otra.conn, [10, 12, 13, 14, 15, 16, 24], [11, 17, 18, 19, 20, 21, 22, 23])
        assert await _recalcula(otra.conn, 25) == {("-", "-", "pocos_dias", None, 6)}


@pytest.mark.parametrize(("mas", "cuenta"), [
    ({"minuto": {"perp": 1_020_408}}, True), ({"minuto": {"perp": 1_020_409}}, False),  # 1.000.000 / 0,98 = 1.020.408,16
    ({"minuto": {"spot": 1_020_408}}, True), ({"minuto": {"spot": 1_020_409}}, False),
    ({"minuto": {"perp": 900_000}}, True),  # la cinta puede pasar de los minutos
    ({"sin_oir": {"perp": 8_640}}, True), ({"sin_oir": {"perp": 8_641}}, False),  # el 2 % de 5 x 86.400
    ({"sin_oir": {"spot": 6_912}}, True), ({"sin_oir": {"spot": 6_913}}, False),  # el 2 % de 4 x 86.400
], ids=str)
async def test_a_un_dia_completo_es_el_98_por_ciento_exacto_de_cada_tipo(c, encendido, mas, cuenta):
    await _siembra(c, list(range(14, 20)))
    await _dia(c, date(2026, 12, 20), **mas)
    assert await _recalcula(c, 21) == (NUEVO if cuenta else {("-", "-", "pocos_dias", None, 6)})


def test_a_completo_es_el_98_por_ciento_de_v12():
    assert D(str(COBERTURA_MINIMA)) == oj.COMPLETO


async def test_a_un_dia_sin_un_minuto_no_esta_completo(c, encendido):
    await _siembra(c, list(range(14, 21)))
    await c.execute("DELETE FROM orderflow_minuto WHERE ts >= '2026-12-17Z' AND ts < '2026-12-18Z'")
    assert await _recalcula(c, 21) == {("-", "-", "pocos_dias", None, 6)}


async def test_a_el_domingo_que_se_suma_tarde_se_espera_y_entra(c, encendido):
    """Hay otros siete dias completos: no los usa mientras el domingo no se sume. A los dos dias deja de esperarlo."""
    await _siembra(c, list(range(12, 20)))
    await _dia(c, date(2026, 12, 20), marca=None)
    antes = await _filas(c)
    assert {o[2] for o in await _recalcula(c, 21)} == {o[2] for o in await _recalcula(c, 22)} == {"pocos_dias"}
    assert await _filas(c) == antes
    otro = {"perp": {50: 700_000, 40: 300_000}, "spot": ESCALONES["spot"]}
    for tipo, venues in (("perp", PERP), ("spot", SPOT)):
        for k, usd in otro[tipo].items():
            await c.execute("INSERT INTO orderflow_tamano(dia,venue,symbol,compra,escalon,n,usd) VALUES ('2026-12-20',$1,'BTC',true,$2,1,$3)",
                            venues[0], k, D(usd))
    await c.execute("INSERT INTO orderflow_tamano_hecha(dia,symbol,filas,perdida) VALUES ('2026-12-20','BTC',0,false)")
    assert ("perp", "grande", "nuevo", 50, 7) in await _recalcula(c, 22, 2)
    assert {f[5] for f in await _filas(c) if f[0] == "BTC" and f[6] is None} == {LUNES}


async def test_a_un_dia_que_nunca_se_suma_deja_de_esperarse(c, encendido):
    await _siembra(c, list(range(12, 20)))
    await _dia(c, date(2026, 12, 20), marca=None)
    assert await _recalcula(c, 23) == NUEVO
    # rige desde ayer y no desde el lunes: lo de antes ya no se puede volver a sumar con el suelo nuevo
    assert {f[5] for f in await _filas(c) if f[0] == "BTC" and f[6] is None} == {datetime(2026, 12, 22, tzinfo=UTC)}


async def test_a_reparar_un_dia_usado_no_lo_cambia_otra_vez_esa_semana(c, encendido):
    """CAP10-N8. Se calibra el viernes con corte en el jueves 24; al 23 le reponen un hueco (crecen sus minutos y no su histograma), deja de
    estar completo y el corte pasa al 25, con el 24 dentro. Antes eso cambiaba el U por segunda vez en la semana."""
    await _siembra(c, [d for d in BUENOS if d != 24], PERDIDOS)
    await _dia(c, date(2026, 12, 24), escalones={"perp": {56: TOTAL}, "spot": {55: TOTAL}})
    assert await _recalcula(c, 25) == NUEVO
    filas = await _filas(c)
    await c.execute("UPDATE orderflow_minuto SET compra_usd = compra_usd * 1.05 WHERE ts >= '2026-12-23 00:00Z' AND ts < '2026-12-24 00:00Z'")
    corte, _, dias = await oj.dias_del_umbral(c, "BTC", date(2026, 12, 25))
    assert (corte, dias[-1]) == (date(2026, 12, 25), date(2026, 12, 24))  # control: los dias si cambiaron
    assert await _recalcula(c, 25, 2) == HECHA and await _filas(c) == filas


async def test_a_con_la_semana_entera_sale_lo_mismo_que_con_la_regla_de_siempre(c, monkeypatch):
    """Diferencial: los siete dias de la semana, marcados en desorden, dejan las mismas filas con el interruptor y sin el."""
    async def corre():
        async with Base() as base:
            await base.conn.execute("SELECT ensure_temporal_partitions($1, 16, 5)", LUNES)
            await _siembra(base.conn, [17, 20, 14, 19, 16, 18, 15, 13, 12])
            return await _recalcula(base.conn, 21), await _recalcula(base.conn, 23), await _filas(base.conn)
    sin = await corre()
    monkeypatch.setenv("ORDERFLOW_UMBRAL_7_DIAS", "1")
    assert await corre() == sin and sin[0] == NUEVO and sin[1] == HECHA


@pytest.mark.parametrize("valor", [None, "", "0", "si"])
async def test_a_apagado_es_la_regla_de_siempre(c, monkeypatch, valor):
    """El interruptor: solo «1» lo enciende. Con los dias de 140, apagado no se toca nada."""
    monkeypatch.delenv("ORDERFLOW_UMBRAL_7_DIAS", raising=False)
    if valor is not None:
        monkeypatch.setenv("ORDERFLOW_UMBRAL_7_DIAS", valor)
    await _siembra(c, BUENOS, PERDIDOS)
    antes = await _filas(c)
    assert await _recalcula(c, 25) == {("-", "-", "pocos_dias", None, 2)}
    assert await _filas(c) == antes


# ------------------------------------------------------------------------------------- lo que dicen las lecturas de U
async def _u(c, *tramos, tipo="spot", nivel="grande") -> None:
    """Las filas de orderflow_umbral de un tipo y nivel de BTC: (escalon, desde, hasta). `creada`, la de su `desde`: las lecturas de REV-3
    cuentan el U semanal desde que se calculo, y con el reloj de hoy el cambio caia fuera del rango."""
    await c.execute("DELETE FROM orderflow_umbral WHERE symbol='BTC' AND tipo=$1 AND nivel=$2", tipo, nivel)
    for k, desde, hasta in tramos:
        await c.execute("INSERT INTO orderflow_umbral(symbol,tipo,nivel,usd,escalon,desde,hasta,origen,dias,calibrada,creada) "
                        "VALUES ('BTC',$1,$2,$3,$4,$5,$6,'semanal',7,true,$5)", tipo, nivel, of.borde_usd(k), k, desde, hasta)


CAMBIO = datetime(2026, 12, 21, tzinfo=UTC)
VIEJO = datetime(2026, 12, 12, tzinfo=UTC)
DICHO = (". El umbral cambio dentro de este rango (spot grande: 131.072 USD hasta el 2026-12-21 00:00 UTC y 185.364 desde entonces): lo de "
         "antes y lo de despues no se compara ni se suma como una sola medida")


async def _reglas(c, fin: datetime, monkeypatch) -> dict[str, str]:
    """Las seis horas que acaban en `fin`; la barra «Ahora», la hora que acaba media antes."""
    monkeypatch.setattr(ol, "_ahora", lambda: fin - timedelta(minutes=30))
    ahora = (await ol.grandes_ahora(c, symbol="BTC"))["regla"]
    monkeypatch.setattr(ol, "_ahora", lambda: fin)
    a, b = ol.iso(fin - timedelta(hours=6)), ol.iso(fin)
    return {"ahora": ahora,
            "zona": (await ol.grandes_zona(c, symbol="BTC", desde=a, hasta=b, paso=None))["regla"],
            "spot": (await ol.grandes_spot(c, symbol="BTC", horas=6))["regla"],
            "capa": (await ol.grandes_capa(c, symbol="BTC", desde=a, hasta=b, marco="1h", paso=None, venues=None))["regla"]}


async def test_a_la_lectura_que_junta_dos_umbrales_lo_dice_y_la_que_no_queda_igual(c, monkeypatch):
    uno, otro, limpio = CAMBIO + timedelta(hours=1), CAMBIO, CAMBIO + timedelta(hours=8)
    await _u(c, (34, VIEJO, CAMBIO), (35, CAMBIO, None))
    r = await _reglas(c, uno, monkeypatch)
    assert {k for k, v in r.items() if v.endswith(DICHO)} == {"ahora", "zona", "spot", "capa"}, r
    antes, despues = await _reglas(c, otro, monkeypatch), await _reglas(c, limpio, monkeypatch)
    assert antes == despues == {k: v.removesuffix(DICHO) for k, v in r.items()}
    # el mismo U en dos filas (el de arranque que se confirma calibrado) no es un cambio
    await _u(c, (34, VIEJO, CAMBIO), (34, CAMBIO, None))
    assert await _reglas(c, uno, monkeypatch) == antes


@pytest.mark.parametrize(("horas", "dice"), [(0, False), (1, True)])
async def test_a_el_borde_del_cambio(c, monkeypatch, horas, dice):
    """Un rango que acaba justo en el cambio no tiene nada del U nuevo; la hora siguiente, si."""
    await _u(c, (34, VIEJO, CAMBIO), (35, CAMBIO, None))
    fin = CAMBIO + timedelta(hours=horas)
    monkeypatch.setattr(ol, "_ahora", lambda: fin)
    r = await ol.grandes_zona(c, symbol="BTC", desde=ol.iso(fin - timedelta(hours=2)), hasta=ol.iso(fin), paso=None)
    assert r["regla"].endswith(DICHO) is dice
