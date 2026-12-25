"""L41 · app/orderflow_lectura.py: el umbral de su momento, la hora retirada, el corte de `hasta`, la foto unica y el reloj.

Z4-04 grandes_ahora: cada orden con el U vigente en su milisegundo, tambien en la hora que cruza el cambio del lunes.
Z4-05 grandes_zona: una hora sin marca valida no suma y sale como hueco; marcas y suma, de la misma foto.
Z4-06 indicadores: ningun valor (ni cero certificado) de un punto de 5 min que acaba despues de hasta.
Z4-14 perfil y las demas lecturas de dos consultas: una escritura confirmada a mitad no se ve a medias.
Z4-18 vwap: ningun punto de una vela que no ha empezado; una ventana cerrada no cambia.
"""

from __future__ import annotations

import json
import os
import random
import uuid
from collections import defaultdict
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import asyncpg
import pytest

from app import orderflow_lectura as lec
from app.orderflow import MARCA_ORDEN_SQL, RESUMA_ORDEN_SQL

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
with open(os.path.join(ROOT, "sql", "schema.sql"), encoding="utf-8") as _f:
    SCHEMA_SQL = _f.read()
D = Decimal
US = timedelta(microseconds=1)
MS = timedelta(milliseconds=1)
SEG = timedelta(seconds=1)
MIN = timedelta(minutes=1)
HORA = timedelta(hours=1)
LUNES = datetime(2026, 12, 21, tzinfo=UTC)
ARRANQUE = datetime(2026, 12, 11, tzinfo=UTC)  # el primer U de sql/schema.sql
SPOT = {"binance_spot", "okx_spot", "bybit_spot", "coinbase_spot"}
S5 = "BTCUSDT_PERP.A"


def _dsn() -> str:
    dsn = os.environ.get("TEST_DATABASE_URL")
    if not dsn:
        pytest.skip("TEST_DATABASE_URL is not configured")
    return dsn


async def _conecta(schema: str) -> asyncpg.Connection:
    c = await asyncpg.connect(_dsn())
    await c.execute(f'SET search_path TO "{schema}", public')
    await c.execute("SET TIME ZONE 'UTC'")
    return c


@pytest.fixture
async def esquema():
    nombre = f"l41_{uuid.uuid4().hex}"
    c = await asyncpg.connect(_dsn())
    await c.execute(f'CREATE SCHEMA "{nombre}"')
    await c.close()
    c = await _conecta(nombre)
    await c.execute(SCHEMA_SQL)
    await c.execute("SELECT ensure_temporal_partitions($1, 12, 2)", LUNES)
    try:
        yield nombre
    finally:
        await c.execute("SET search_path TO public")
        await c.execute(f'DROP SCHEMA IF EXISTS "{nombre}" CASCADE')
        await c.close()


@pytest.fixture
async def conn(esquema):
    c = await _conecta(esquema)
    try:
        yield c
    finally:
        await c.close()


@pytest.fixture
async def escritor(esquema):
    """La SEGUNDA conexion de verdad: confirma lo suyo a mitad de una lectura."""
    c = await _conecta(esquema)
    try:
        yield c
    finally:
        await c.close()


class Lector:
    """La conexion del lector; tras la primera consulta cuyo texto lleva `marca`, corre `escribe` (una vez)."""

    def __init__(self, conexion, marca: str, escribe) -> None:
        self._conexion, self._marca, self._escribe = conexion, marca, escribe

    def __getattr__(self, atributo):
        return getattr(self._conexion, atributo)

    async def _tras(self, metodo: str, sql: str, args) -> object:
        r = await getattr(self._conexion, metodo)(sql, *args)
        if self._escribe is not None and self._marca in sql:
            escribe, self._escribe = self._escribe, None
            await escribe()
        return r

    async def fetch(self, sql, *args):
        return await self._tras("fetch", sql, args)

    async def fetchrow(self, sql, *args):
        return await self._tras("fetchrow", sql, args)

    async def fetchval(self, sql, *args):
        return await self._tras("fetchval", sql, args)

    @property
    def escribio(self) -> bool:
        return self._escribe is None


async def _cinta(conn, filas, symbol: str = "BTC") -> None:
    """filas: (ts, venue, usd, compra); precio 90000."""
    await conn.executemany(
        "INSERT INTO orderflow_cinta(ts,venue,symbol,precio,base,usd,compra,id) VALUES ($1,$2,$3,90000,$4,$5,$6,$7)",
        [(ts, v, symbol, D(u) / 90000, D(u), c, uuid.uuid4().hex) for ts, v, u, c in filas])


async def _releva(conn, tipo: str, nivel: str, escalon: int, desde: datetime = LUNES) -> None:
    """Lo que escribe recalcula_umbrales: cierra el vigente y abre el nuevo, los dos en `desde`."""
    async with conn.transaction():
        await conn.execute("UPDATE orderflow_umbral SET hasta=$3 WHERE symbol='BTC' AND tipo=$1 AND nivel=$2 "
                           "AND hasta IS NULL", tipo, nivel, desde)
        await conn.execute("""INSERT INTO orderflow_umbral(symbol,tipo,nivel,usd,escalon,desde,origen,dias,calibrada,creada)
            VALUES ('BTC',$1,$2,round(power(2::float8,$3::int/2.0))::numeric,$3,$4,'semanal',7,true,$4)""",
                           tipo, nivel, escalon, desde)


def _reloj(monkeypatch, momento: datetime) -> None:
    monkeypatch.setattr(lec, "_ahora", lambda: momento)


# ------------------------------------------------------------------------------------------- Z4-04 · grandes_ahora
# Arranque de BTC: perp 41/46 (1482910 y 8388608 USD), spot 34/39 (131072 y 741455). El lunes perp grande BAJA a 40
# (1048576), muy_grande a 45 (5931642) y spot grande SUBE a 36 (262144): un cambio en cada sentido.
RELEVO = (("perp", "grande", 40), ("perp", "muy_grande", 45), ("spot", "grande", 36))
U_DOMINGO = {("perp", "grande"): D(1482910), ("perp", "muy_grande"): D(8388608), ("spot", "grande"): D(131072),
             ("spot", "muy_grande"): D(741455)}
U_LUNES = {**U_DOMINGO, ("perp", "grande"): D(1048576), ("perp", "muy_grande"): D(5931642), ("spot", "grande"): D(262144)}
CRUCE = [
    # entre los dos U de perp, a 1 ms de la medianoche a cada lado
    (LUNES - MS, "binance_usdm", 1_200_000, True), (LUNES, "binance_usdm", 1_200_000, True),
    (LUNES + MS, "binance_usdm", 1_200_000, True),
    (LUNES - US, "okx_swap", 1_200_000, True),  # el ultimo microsegundo: su milisegundo es 23:59:59.999
    # justo en cada U y un dolar por debajo
    (LUNES - MS, "bybit_linear", 1_482_910, False), (LUNES - 2 * MS, "bybit_linear", 1_482_909, False),
    (LUNES, "bybit_linear", 1_048_576, False), (LUNES + MS, "bybit_linear", 1_048_575, False),
    # spot sube: grande el domingo, no el lunes
    (LUNES - MS, "coinbase_spot", 200_000, True), (LUNES, "coinbase_spot", 200_000, True),
    (LUNES + 2 * MS, "coinbase_spot", 262_144, True),
    # muy grande solo con el U del lunes, en dos trozos del MISMO milisegundo (ninguno llega solo)
    (LUNES + 5 * MIN + 100 * US, "deribit_perp", 3_000_000, False), (LUNES + 5 * MIN + 900 * US, "deribit_perp", 3_000_000, False),
    (LUNES - 5 * MIN, "deribit_perp", 6_000_000, False),
    (LUNES - 7 * MIN, "okx_spot", 90_000, True), (LUNES + 7 * MIN, "okx_spot", 90_000, False),
]


def _a_mano(filas, b: datetime, m: int, u_de) -> dict:
    """{(tipo, nivel, lado): (n, usd)} y {(tipo, lado): volumen} de la ventana (b - m, b], con u_de(ms) el U de cada ms."""
    orden = defaultdict(lambda: D(0))
    for ts, v, usd, c in filas:
        orden[ts - timedelta(microseconds=ts.microsecond % 1000), v, c] += D(usd)
    cuenta, vol = defaultdict(lambda: (0, D(0))), defaultdict(lambda: D(0))
    for (ms, v, c), usd in orden.items():
        if not b - m * MIN < ms <= b:
            continue
        tipo, lado = "spot" if v in SPOT else "perp", "compra" if c else "venta"
        vol[tipo, lado] += usd
        for nivel in ("grande", "muy_grande"):
            if usd >= u_de(ms)[tipo, nivel]:
                n, x = cuenta[tipo, nivel, lado]
                cuenta[tipo, nivel, lado] = n + 1, x + usd
    return {"cuenta": cuenta, "vol": vol}


def _comprueba_ahora(d: dict, filas, b: datetime, u_de) -> None:
    for v in d["ventanas"]:
        ref = _a_mano(filas, b, v["minutos"], u_de)
        if not any(b - v["minutos"] * MIN + MS <= f[0] < b + MS for f in filas):  # CAP9-N12: sin una operacion no son 0, es que no se oia
            assert all(v[t]["volumen_usd"]["total"] is None and v[t]["grande"]["estado"] == "FALTA DATO" for t in ("perp", "spot"))
            continue
        for tipo in ("perp", "spot"):
            total = ref["vol"][tipo, "compra"] + ref["vol"][tipo, "venta"]
            assert v[tipo]["volumen_usd"]["total"] == lec.texto(total)
            for nivel in ("grande", "muy_grande"):
                assert v[tipo][nivel]["estado"] == "HECHO"
                for lado in ("compra", "venta"):
                    n, usd = ref["cuenta"][tipo, nivel, lado]
                    pct = lec._redondea(usd * 100 / total, lec.PCT) if total else None
                    assert v[tipo][nivel][lado] == {"n": n, "usd": lec.texto(usd), "pct_volumen": pct}, \
                        (v["minutos"], tipo, nivel, lado)


def _del_cruce(ms: datetime) -> dict:
    return U_DOMINGO if ms < LUNES else U_LUNES


@pytest.mark.parametrize("b", [LUNES - MS, LUNES, LUNES + MS, LUNES + 5 * MIN, LUNES + 20 * MIN,
                               LUNES + 60 * MIN - 2 * MS, LUNES + 60 * MIN - MS, LUNES + 60 * MIN], ids=lec.iso)
async def test_ahora_cada_orden_con_el_u_de_su_milisegundo(conn, monkeypatch, b) -> None:
    filas = CRUCE[:]
    random.Random(41).shuffle(filas)  # el orden de llegada no cambia nada
    await _cinta(conn, filas)
    for r in RELEVO:
        await _releva(conn, *r)
    _reloj(monkeypatch, b + lec.MARGEN_ORDENES)
    d = await lec.grandes_ahora(conn, symbol="BTC")
    json.dumps(d)
    assert d["hasta"] == lec.iso(b)
    _comprueba_ahora(d, CRUCE, b, _del_cruce)
    # `umbrales` son los vigentes en hasta; el estado cuenta todos los que rigen en la hora
    assert d["umbrales"]["perp"]["grande"]["usd"] == ("1482910" if b < LUNES else "1048576")
    assert d["estado"]["umbral"] == "SIN CALIBRAR"


async def test_ahora_a_1_ms_de_la_medianoche_cuenta_a_mano(conn, monkeypatch) -> None:
    await _cinta(conn, CRUCE[:3])
    await _releva(conn, "perp", "grande", 40)
    _reloj(monkeypatch, LUNES + 20 * MIN + lec.MARGEN_ORDENES)
    hora = (await lec.grandes_ahora(conn, symbol="BTC"))["ventanas"][-1]
    assert hora["perp"]["grande"]["compra"] == {"n": 2, "usd": "2400000", "pct_volumen": "66.6667"}


async def test_ahora_el_u_que_llega_tarde_rige_desde_su_desde(conn, monkeypatch) -> None:
    """El recalculo de las 00:15 abre el U con desde = 00:00 (Z2-10): antes de escribirse, todo con el del domingo."""
    await _cinta(conn, CRUCE)
    b = LUNES + 14 * MIN
    _reloj(monkeypatch, b + lec.MARGEN_ORDENES)
    _comprueba_ahora(await lec.grandes_ahora(conn, symbol="BTC"), CRUCE, b, lambda _ms: U_DOMINGO)
    for r in RELEVO:
        await _releva(conn, *r)
    _comprueba_ahora(await lec.grandes_ahora(conn, symbol="BTC"), CRUCE, b, _del_cruce)
    # un trozo que llega tarde a la cinta, del mismo milisegundo, hace grande a su orden; la repetida en otro venue es otra
    tarde = [(LUNES + MS + 300 * US, "bybit_linear", 1, False), (LUNES + MS, "bitget_usdt", 1_048_576, False)]
    await _cinta(conn, tarde)
    _comprueba_ahora(await lec.grandes_ahora(conn, symbol="BTC"), CRUCE + tarde, b, _del_cruce)


@pytest.mark.parametrize(("adelanto", "hechas"), [(MS, [1, 3, 5, 15, 60]), (2 * MS, [1, 3, 5, 15])])
async def test_ahora_sin_u_en_parte_de_la_ventana_es_falta_dato(conn, monkeypatch, adelanto, hechas) -> None:
    """El primer U rige desde ARRANQUE: la ventana de 60 min que empieza justo ahi vale; 1 ms antes, falta dato."""
    b = ARRANQUE + 60 * MIN - adelanto
    await _cinta(conn, [(ARRANQUE - MS, "binance_usdm", 9_000_000, True), (b, "binance_usdm", 9_000_000, True)])
    _reloj(monkeypatch, b + lec.MARGEN_ORDENES)
    d = await lec.grandes_ahora(conn, symbol="BTC")
    assert [v["minutos"] for v in d["ventanas"] if v["perp"]["grande"]["estado"] == "HECHO"] == hechas
    for v in d["ventanas"]:
        blo = v["perp"]["grande"]
        if v["minutos"] in hechas:
            assert blo["total"]["n"] == 1
        else:
            assert blo == {"estado": "FALTA DATO", "por_que": "la ventana empieza antes del primer U de este tipo y nivel"}


async def test_ahora_umbral_y_conteo_de_la_misma_foto(conn, escritor, monkeypatch) -> None:
    await _cinta(conn, CRUCE)
    _reloj(monkeypatch, LUNES + 20 * MIN + lec.MARGEN_ORDENES)
    antes = await lec.grandes_ahora(conn, symbol="BTC")

    async def escribe():
        for r in RELEVO:
            await _releva(escritor, *r)
    lector = Lector(conn, "umbral_vigente", escribe)
    assert await lec.grandes_ahora(lector, symbol="BTC") == antes and lector.escribio
    assert await lec.grandes_ahora(conn, symbol="BTC") != antes


# --------------------------------------------------------------------------------------------- Z4-05 · grandes_zona
async def _ordenes(conn, filas) -> None:
    """filas: (ts, venue, usd, compra); precio medio 90000."""
    await conn.executemany(
        """INSERT INTO orderflow_orden(ts,venue,symbol,compra,tipo,usd,base,trozos,precio_medio,ts_ultimo,suelo_usd)
           VALUES ($1,$2,'BTC',$3,$4,$5,$6,1,90000,$1,1)""",
        [(ts, v, c, "spot" if v in SPOT else "perp", D(u), D(u) / 90000) for ts, v, u, c in filas])


async def _marcas(conn, horas, perdida: bool = False) -> None:
    await conn.executemany(MARCA_ORDEN_SQL if not perdida else
                           "INSERT INTO orderflow_orden_hecha(ts,symbol,filas,perdida) VALUES ($2,$1,$3::int,true)",
                           [("BTC", h, None if perdida else 0) for h in horas])


async def _zona(conn, desde: datetime, hasta: datetime) -> tuple[int, str, list]:
    """(n, usd, horas sin dato) de compra y venta de toda la zona."""
    d = await lec.grandes_zona(conn, symbol="BTC", desde=lec.iso(desde), hasta=lec.iso(hasta), paso=None)
    json.dumps(d)
    n = sum(x[lado]["n"] for x in d["niveles"] for lado in ("compra", "venta"))
    usd = sum((D(x[lado]["usd"]) for x in d["niveles"] for lado in ("compra", "venta")), D(0))
    assert n == sum(x[t][lado]["n"] for x in d["niveles"] for t in ("perp", "spot") for lado in ("compra", "venta"))
    return n, lec.texto(usd), [(h["hora"], h["motivo"]) for h in d["horas_sin_dato"]]


H = [LUNES + k * HORA for k in range(-2, 4)]  # 22:00 del domingo .. 03:00 del lunes


async def test_zona_la_hora_sin_marca_no_suma_y_sale_como_hueco(conn, monkeypatch) -> None:
    _reloj(monkeypatch, H[5] + 30 * MIN)
    # 2 M, 4 M, 8 M... cada orden con su cifra: la suma dice cuales entraron. A 1 ms de cada borde de la hora retirada
    filas = [(H[1], "binance_usdm", 2_000_000, True), (H[2] - MS, "binance_usdm", 4_000_000, True),
             (H[2], "binance_usdm", 8_000_000, True), (H[3] - MS, "okx_swap", 16_000_000, False),
             (H[3], "coinbase_spot", 32_000_000, False), (H[4] - MS, "binance_usdm", 64_000_000, True)]
    random.Random(5).shuffle(filas)
    await _ordenes(conn, filas)
    await _marcas(conn, [H[3], H[1], H[2], H[0]])  # sin orden
    assert await _zona(conn, H[0], H[4]) == (6, "126000000", [])
    await conn.execute("DELETE FROM orderflow_orden_hecha WHERE symbol='BTC' AND ts=$1", H[2])
    sin = (4, "102000000", [(lec.iso(H[2]), "sin marca")])
    assert await _zona(conn, H[0], H[4]) == sin
    assert await _zona(conn, H[2], H[3]) == (0, "0", sin[2])  # solo esa hora: nada, y dicho
    # vuelve la marca (tarde, y dos veces: la marca es idempotente): vuelve la suma entera
    for _ in range(2):
        await _marcas(conn, [H[2]])
    assert await _zona(conn, H[0], H[4]) == (6, "126000000", [])


async def test_zona_la_retirada_de_resuma_y_su_vuelta(conn, monkeypatch) -> None:
    """Lo que hace el recalculo del lunes (RESUMA_ORDEN_SQL): quita la marca y deja las filas del suelo viejo."""
    _reloj(monkeypatch, H[5])
    await _cinta(conn, [(H[1], "binance_usdm", 100, True), (H[2] + MIN, "binance_usdm", 1_600_000, True)])
    await _ordenes(conn, [(H[2] + MIN, "binance_usdm", 1_600_000, True)])
    await _marcas(conn, H[1:4])
    await _releva(conn, "perp", "grande", 34)
    for quitadas in ("DELETE 2", "DELETE 0"):
        assert await conn.execute(RESUMA_ORDEN_SQL, "BTC", LUNES) == quitadas
        assert await _zona(conn, H[1], H[4]) == (0, "0", [(lec.iso(H[2]), "sin marca"), (lec.iso(H[3]), "sin marca")])
    await _marcas(conn, H[2:4])
    assert await _zona(conn, H[1], H[4]) == (1, "1600000", [])


async def test_zona_hora_perdida_y_hora_anterior_a_la_primera_marca_no_suman(conn, monkeypatch) -> None:
    _reloj(monkeypatch, H[5])
    await _ordenes(conn, [(h + MIN, "binance_usdm", 2_000_000, True) for h in H[:4]])
    assert await _zona(conn, H[0], H[4]) == (0, "0", [])  # sin ninguna marca: todo en falta_dato
    await _marcas(conn, [H[1], H[3]])
    await _marcas(conn, [H[2]], perdida=True)
    assert await _zona(conn, H[0], H[4]) == (2, "4000000", [(lec.iso(H[2]), "perdida")])
    d = await lec.grandes_zona(conn, symbol="BTC", desde=lec.iso(H[0]), hasta=lec.iso(H[4]), paso=None)
    assert [(f["desde"], f["hasta"]) for f in d["falta_dato"]] == [(lec.iso(H[0]), lec.iso(H[1]))]


async def test_zona_marcas_y_suma_de_la_misma_foto(conn, escritor, monkeypatch) -> None:
    """La hora se rehace entre las marcas y la suma: o como estaba (hueco y nada) o como quedo, nunca hueco Y suma."""
    _reloj(monkeypatch, H[5])
    await _ordenes(conn, [(H[2] + MIN, "binance_usdm", 2_000_000, True)])
    await _marcas(conn, [H[1], H[3]])

    async def rehace():
        async with escritor.transaction():
            await escritor.execute("DELETE FROM orderflow_orden WHERE symbol='BTC' AND ts >= $1", H[2])
            await _ordenes(escritor, [(H[2] + MIN, "binance_usdm", 2_000_000, True), (H[2] + 2 * MIN, "okx_swap", 3_000_000, False)])
            await _marcas(escritor, [H[2]])
    lector = Lector(conn, "FROM generate_series", rehace)
    assert await _zona(lector, H[1], H[4]) == (0, "0", [(lec.iso(H[2]), "sin marca")]) and lector.escribio
    assert await _zona(conn, H[1], H[4]) == (2, "5000000", [])


# ---------------------------------------------------------------------------------------------- Z4-06 · indicadores
CINCO = timedelta(minutes=5)
COLUMNAS_5M = {"open_interest": ("oi_open", "oi_high", "oi_low", "oi_close"), "oi_bybit": ("oi_open", "oi_high", "oi_low",
               "oi_close"), "funding_rate": ("fr_open", "fr_high", "fr_low", "fr_close"), "predicted_funding_rate":
               ("pfr_open", "pfr_high", "pfr_low", "pfr_close"), "long_short_ratio": ("long_pct", "short_pct", "ratio"),
               "liquidations": ("long_liq", "short_liq")}


def _valor(p: datetime) -> int:
    """El valor de cada punto dice de que punto es (0..99: long_pct no pasa de 100; las ventanas miran <= 1 cubo)."""
    return int((p - ARRANQUE) / CINCO) % 97 + 1


async def _puntos(conn, momentos, valor=_valor) -> None:
    for tabla, cols in COLUMNAS_5M.items():
        await conn.executemany(
            f"INSERT INTO {tabla}(ts,symbol,interval,{','.join(cols)}) VALUES ($1,'{S5}','5min',{','.join(['$2'] * len(cols))}) "
            f"ON CONFLICT (symbol,interval,ts) DO UPDATE SET {', '.join(f'{c} = EXCLUDED.{c}' for c in cols)}",
            [(p, float(valor(p))) for p in momentos])


async def _indicadores(conn, desde: datetime, hasta: datetime, marco: str) -> dict:
    d = await lec.indicadores(conn, symbol="BTC", desde=lec.iso(desde), hasta=lec.iso(hasta), marco=marco)
    json.dumps(d)
    return d


@pytest.mark.parametrize("marco", list(lec.MARCOS))
async def test_indicadores_ningun_valor_de_un_punto_que_acaba_despues_de_hasta(conn, monkeypatch, marco) -> None:
    """Todos los marcos, con hasta en el borde de un cubo y una vela a cada lado; a 1 s del borde la ruta lo rechaza."""
    _reloj(monkeypatch, LUNES + timedelta(days=2))
    desde, vela = LUNES - timedelta(days=1), timedelta(minutes=lec.MARCOS[marco])
    await _puntos(conn, [desde + k * CINCO for k in range(3 * 288)])
    cubo = max(vela, timedelta(minutes=15 if marco == "3m" else 5))
    cortados = 0
    for hasta in (LUNES - vela, LUNES, LUNES + vela, LUNES + cubo):
        if hasta <= desde:
            continue
        a = max(desde, hasta - 40 * vela)
        d = await _indicadores(conn, a, hasta, marco)
        assert d["cubo_minutos"] == cubo // MIN
        for clave, serie in d["series"].items():
            for c in serie["cubos"]:
                inicio = datetime.fromisoformat(c["ts"])
                pts = [inicio + k * CINCO for k in range(cubo // CINCO)]
                dentro = [p for p in pts if p + CINCO <= hasta]
                assert (c["puntos"], c["pendientes"], c["faltan"], c["ceros"]) == (len(dentro), len(pts) - len(dentro), 0, 0)
                assert c["estado"] == ("completo" if dentro == pts else "en_curso" if dentro else "pendiente")
                if not dentro:
                    assert c["valores"] is None
                else:
                    v = sum(map(_valor, dentro)) if clave == "liquidaciones" else _valor(dentro[-1])
                    assert set(c["valores"].values()) == {str(v)}, (clave, c)
        corta = bool((hasta - lec.ORIGEN) % cubo)
        assert d["regla"] == lec.REGLA_CUBO + (lec.REGLA_CORTE if corta else "")
        cortados += corta
        for s in (-SEG, SEG):
            with pytest.raises(lec.Peticion, match="borde de vela"):
                await _indicadores(conn, a, hasta + s, marco)
    assert cortados == (2 if marco in ("1m", "3m") else 0)


@pytest.mark.parametrize(("sobra", "estado", "oi"), [(-SEG, "pendiente", None), (timedelta(0), "en_curso", {"oi": "7"}),
                                                       (SEG, "en_curso", {"oi": "7"})])
def test_cubo_a_un_segundo_del_final_del_punto(sobra, estado, oi) -> None:
    por_ts = {LUNES: {"oi": 7.0}, LUNES + CINCO: {"oi": 8.0}}
    c = lec._cubo(LUNES, 3 * CINCO, por_ts, {"oi": "oi_close"}, "ultimo", {"estado": "ok", "desde": None, "hasta": None},
                  LUNES + HORA, LUNES + CINCO + sobra)
    assert (c["estado"], c["valores"]) == (estado, oi) and c["puntos"] + c["pendientes"] == 3


async def test_indicadores_punto_ausente_tardio_revisado_y_desordenado(conn, monkeypatch) -> None:
    _reloj(monkeypatch, LUNES + 3 * HORA)

    async def ultimo(hasta: datetime) -> tuple:
        c = (await _indicadores(conn, LUNES, hasta, "3m"))["series"]["oi_binance"]["cubos"][-1]
        return c["estado"], c["valores"] and c["valores"]["oi"], c["faltan"], c["pendientes"]
    assert await ultimo(LUNES + 3 * MIN) == ("pendiente", None, 0, 3)  # nada acabado: ni hueco ni cero
    assert await ultimo(LUNES + 6 * MIN) == ("hueco", None, 1, 2)
    await _puntos(conn, [LUNES + 2 * CINCO, LUNES])  # el de :10 llega antes que el de :05
    assert await ultimo(LUNES + 12 * MIN) == ("incompleto", str(_valor(LUNES)), 1, 1)
    assert await ultimo(LUNES + 15 * MIN) == ("incompleto", str(_valor(LUNES + 2 * CINCO)), 1, 0)
    await _puntos(conn, [LUNES + CINCO])
    assert await ultimo(LUNES + 12 * MIN) == ("en_curso", str(_valor(LUNES + CINCO)), 0, 1)
    await _puntos(conn, [LUNES + CINCO, LUNES + 2 * CINCO], valor=lambda _p: 50)  # revisados: el de :10 no asoma
    assert await ultimo(LUNES + 12 * MIN) == ("en_curso", "50", 0, 1)


async def test_indicadores_el_cero_certificado_tampoco_pasa_de_hasta(conn, monkeypatch) -> None:
    _reloj(monkeypatch, LUNES + 3 * HORA)
    barrido = {"source_start_ts": int((LUNES - HORA).timestamp()), "source_cutoff_ts": int((LUNES + HORA).timestamp())}
    await conn.execute("INSERT INTO pipeline_heartbeat(service,updated_at,status,detail) VALUES "
                       "('ingest:liquidations_history', now(), 'ok', $1)", json.dumps(barrido))
    for hasta, ceros, estado in ((3, 0, "pendiente"), (12, 2, "en_curso"), (15, 3, "completo")):
        d = await _indicadores(conn, LUNES, LUNES + hasta * MIN, "3m")
        (c,) = d["series"]["liquidaciones"]["cubos"]
        assert (c["estado"], c["ceros"], c["pendientes"]) == (estado, ceros, 3 - ceros)
        assert c["valores"] == ({"largos": "0", "cortos": "0"} if ceros else None)


# ------------------------------------------------------------------------------------ Z4-14 · una sola foto por lectura
DOS_MIN = {"symbol": "BTC", "desde": lec.iso(LUNES), "hasta": lec.iso(LUNES + 2 * MIN), "venues": "binance_usdm"}
MINUTO_SQL = """
    INSERT INTO orderflow_celda VALUES (timestamptz '2026-12-21 00:00Z','binance_usdm','BTC',100000,1,0,100000,0,1,0),
                                       (timestamptz '2026-12-21 00:01Z','binance_usdm','BTC',100000,1,0,100000,0,1,0);
    INSERT INTO orderflow_cobertura(ts,venue,symbol,segundos,operaciones)
         VALUES (timestamptz '2026-12-21 00:00Z','binance_usdm','BTC',60,1), (timestamptz '2026-12-21 00:01Z','binance_usdm','BTC',60,1)"""
FOTOS = {
    "perfil": ("FROM orderflow_celda", MINUTO_SQL, {**DOS_MIN, "paso": None, "unidad": "usd"}),
    "sesiones": ("FROM orderflow_celda", MINUTO_SQL, {**DOS_MIN, "sesion": None, "paso": None, "unidad": "usd"}),
    "tpo": ("FROM orderflow_celda", MINUTO_SQL, {**DOS_MIN, "sesion": None, "paso": None}),
    "vwap": ("FROM orderflow_celda", MINUTO_SQL, {**DOS_MIN, "sesion": None, "marco": "1m"}),
    "cobertura": ("FROM orderflow_cobertura", MINUTO_SQL + """;
        INSERT INTO data_gap(feed,feed_class,exchange,market,symbol,granularity,start_ts,end_ts,evidence_type,
                             detection_reason,detection_source)
             VALUES ('orderflow','event_stream','binance_usdm','perpetual','BTC','trade','2026-12-21 00:01Z','2026-12-21 00:02Z',
                     'collector_outage','prueba','l41')""", DOS_MIN),
    "cinta": ("date_trunc('day', now()", """
        INSERT INTO orderflow_cinta VALUES (now(),'binance_usdm','BTC',100000,1,100000,true,'1')""",
              {"symbol": "BTC", "venues": None, "min_usd": None, "minutos": 60, "limit": 10}),
    "indicadores": ("FROM pipeline_heartbeat", f"""
        INSERT INTO liquidations(ts,symbol,interval,long_liq,short_liq) VALUES ('2026-12-21 00:00Z','{S5}','5min',7,0);
        INSERT INTO pipeline_heartbeat(service,updated_at,status,detail) VALUES ('ingest:liquidations_history', now(), 'ok',
            '{{"source_start_ts": 0, "source_cutoff_ts": 1798000000}}')""",
                    {"symbol": "BTC", "desde": lec.iso(LUNES), "hasta": lec.iso(LUNES + 10 * MIN), "marco": "5m"}),
    "tamanos": ("orderflow_tamano_hecha", """
        INSERT INTO orderflow_tamano(dia,venue,symbol,compra,escalon,n,usd) VALUES ('2026-12-20','binance_usdm','BTC',true,41,1,1500000);
        INSERT INTO orderflow_tamano_hecha(dia,symbol,filas) VALUES ('2026-12-20','BTC',1)""", {"symbol": "BTC", "dias": 2}),
    "grandes_spot": ("FROM generate_series", """
        INSERT INTO orderflow_orden VALUES ('2026-12-21 00:20Z','binance_spot','BTC',true,'spot',200000,2,1,100000,
                                            '2026-12-21 00:20Z',1);
        INSERT INTO orderflow_orden_hecha(ts,symbol,filas) VALUES ('2026-12-21 00:00Z','BTC',1);
        UPDATE orderflow_umbral SET hasta='2026-12-21 00:30Z' WHERE symbol='BTC' AND tipo='spot'""", {"symbol": "BTC", "horas": 2}),
}


@pytest.mark.parametrize("nombre", list(FOTOS))
async def test_una_escritura_a_mitad_de_la_lectura_no_se_ve_a_medias(conn, escritor, monkeypatch, nombre) -> None:
    """Dos conexiones de verdad: la escritura se confirma justo tras la primera consulta. Lo leido es lo de antes entero."""
    marca, escribe, kw = FOTOS[nombre]
    _reloj(monkeypatch, LUNES + HORA)
    monkeypatch.setattr(lec, "_cerrado", lambda _ahora: LUNES + HORA)
    lee = getattr(lec, nombre)

    async def confirma():
        async with escritor.transaction():
            await escritor.execute(escribe)
    antes = await lee(conn, **kw)
    lector = Lector(conn, marca, confirma)
    a_mitad = await lee(lector, **kw)
    assert lector.escribio and a_mitad == antes
    despues = await lee(conn, **kw)
    assert despues != antes and despues == await lee(conn, **kw)
    assert not conn.is_in_transaction()


async def test_perfil_nunca_certifica_un_total_anterior(conn, escritor) -> None:
    lector = Lector(conn, "FROM orderflow_celda", lambda: escritor.execute(MINUTO_SQL))
    vistos = [(r["total"], r["cobertura"]["completa"]) for r in
              [await lec.perfil(c, **FOTOS["perfil"][2]) for c in (lector, conn)]]
    assert vistos == [("0", False), ("200000", True)]


# ------------------------------------------------------------------------------------------------------ Z4-18 · vwap
async def _celdas(conn, filas) -> None:
    """filas: (minuto, nivel, base): compra al precio del nivel, con su minuto cubierto."""
    for ts, nivel, base in filas:
        await conn.execute("INSERT INTO orderflow_celda VALUES ($1,'binance_usdm','BTC',$2,$3,0,$4,0,1,0)", ts, D(nivel),
                           D(base), D(nivel) * D(base))
        await conn.execute("INSERT INTO orderflow_cobertura(ts,venue,symbol,segundos,operaciones,definitivo) VALUES "
                           "($1,'binance_usdm','BTC',60,1,true) ON CONFLICT DO NOTHING", ts)


async def _vwap(conn, desde: datetime, hasta: datetime, marco: str = "1m") -> tuple[list, dict, str]:
    d = await lec.vwap(conn, symbol="BTC", desde=lec.iso(desde), hasta=lec.iso(hasta), marco=marco, sesion="dia",
                       venues="binance_usdm")
    json.dumps(d)
    (s,) = d["sesiones"]
    return [(p["ts"], p["vwap"]) for p in s["puntos"]], s, d["regla"]


@pytest.mark.parametrize(("marco", "n"), [("1m", 1), ("5m", 5), ("1h", 60), ("4h", 240)])
async def test_vwap_solo_velas_que_ya_empezaron(conn, monkeypatch, marco, n) -> None:
    """El reloj a cada lado del inicio de la tercera vela: 1 us antes no tiene punto; en punto y 1 us despues, si."""
    vela = n * MIN
    await _celdas(conn, [(LUNES, 100000, 1)])
    for reloj, velas in ((LUNES + 2 * vela - US, 2), (LUNES + 2 * vela, 3), (LUNES + 2 * vela + US, 3)):
        _reloj(monkeypatch, reloj)
        puntos, s, regla = await _vwap(conn, LUNES, LUNES + 5 * vela, marco)
        assert puntos == [(lec.iso(LUNES + k * vela), "100000") for k in range(velas)]
        assert s["en_curso"] and regla == lec.REGLA_VWAP + lec.REGLA_VWAP_VIVA
        # la vela en formacion se distingue con ts, marco y corte, que ya iban: acaba despues de corte
        corte = datetime.fromisoformat(s["corte"])
        cerradas = [ts for ts, _ in puntos if datetime.fromisoformat(ts) + vela <= corte]
        assert corte == (reloj - lec.CIERRE).replace(second=0, microsecond=0) and len(cerradas) == (corte - LUNES) // vela


async def test_vwap_la_vela_en_formacion_crece_y_lo_tardio_entra_en_la_suya(conn, monkeypatch) -> None:
    _reloj(monkeypatch, LUNES + 2 * MIN + 40 * SEG)
    assert (await _vwap(conn, LUNES, LUNES + 5 * MIN))[0] == []  # sin operaciones no hay punto, ni a cero
    await _celdas(conn, [(LUNES + 2 * MIN, 100300, 1)])  # la que se forma llega antes que la primera
    assert (await _vwap(conn, LUNES, LUNES + 5 * MIN))[0] == [(lec.iso(LUNES + 2 * MIN), "100300")]
    await _celdas(conn, [(LUNES, 100000, 1)])
    esperado = [(lec.iso(LUNES), "100000"), (lec.iso(LUNES + MIN), "100000"), (lec.iso(LUNES + 2 * MIN), "100150")]
    for _ in range(2):
        assert (await _vwap(conn, LUNES, LUNES + 5 * MIN))[0] == esperado
    await _celdas(conn, [(LUNES + 2 * MIN, 100600, 1)])
    assert (await _vwap(conn, LUNES, LUNES + 5 * MIN))[0] == esperado[:2] + [(lec.iso(LUNES + 2 * MIN), "100300")]


async def test_vwap_una_ventana_cerrada_no_depende_del_reloj(conn, monkeypatch) -> None:
    """Cerrada: su ultimo minuto acabo hace 90 s. A 1 us de eso, el texto lo dice; los puntos ya son los mismos."""
    await _celdas(conn, [(LUNES, 100000, 1), (LUNES + 3 * MIN, 100200, 1)])
    fin = LUNES + 5 * MIN
    _reloj(monkeypatch, LUNES + timedelta(days=30))
    cerrada = await _vwap(conn, LUNES, fin)
    assert cerrada[2] == lec.REGLA_VWAP and len(cerrada[0]) == 5
    _reloj(monkeypatch, fin + lec.CIERRE)
    assert await _vwap(conn, LUNES, fin) == cerrada
    _reloj(monkeypatch, fin + lec.CIERRE - US)
    casi = await _vwap(conn, LUNES, fin)
    assert casi[0] == cerrada[0] and casi[2] == lec.REGLA_VWAP + lec.REGLA_VWAP_VIVA
