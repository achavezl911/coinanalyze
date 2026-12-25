"""OF-1 · LA LECTURA del order-flow: lo que sirve /api/orderflow/* desde las tablas que escribe app/orderflow.py.

Cada respuesta dice QUE es, con que paso, en que unidad y de que venues. Volumenes y niveles salen en TEXTO
decimal exacto, no en float: asi lo servido se compara byte a byte con lo recalculado desde las celdas (K108 d).
Los topes no recortan en silencio: si una peticion los pasa, 422 diciendo cual.
"""

from __future__ import annotations

import contextlib
import json
import math
from datetime import UTC, date, datetime, timedelta
from decimal import ROUND_FLOOR, ROUND_HALF_EVEN, Decimal, InvalidOperation, localcontext
from typing import Any

from app.anatomia import CASCADA_N, CASCADA_S
from app.config import WS_SYMBOL_MAP, get_settings
from app.cutoffs import tramo_certificado
from app.metrics import barrido_de_liquidaciones
from app.orderflow import (
    ACTIVOS,
    AJENOS,
    CINTA_VENCE,
    MERCADOS,
    VENUES_CUENTA_AJENA,
    VENUES_SPOT,
    carga_config,
)
from app.orderflow_juicio import CUADRE_TAMANO_SQL
from app.sesiones_plaza import SESIONES, en_utc

MARCOS = {"1m": 1, "3m": 3, "5m": 5, "15m": 15, "1h": 60, "4h": 240, "1d": 1440}  # minutos por vela
ORIGEN = datetime(2000, 1, 1, tzinfo=UTC)  # date_bin: las velas empiezan en minutos UTC multiplos del marco
TOPE_VELAS = 1500
TOPE_CELDAS = 50_000
TOPE_NIVELES = 20_000
TOPE_HUECOS = 200
RANGO_MAXIMO = timedelta(days=31)
RANGO_GRANDES = timedelta(days=366)
VALUE_AREA = Decimal("0.70")
NIVEL = "borde INFERIOR del nivel: floor(precio / paso) * paso, en aritmetica decimal exacta"
ALGORITMO_VA = (
    "Se parte del POC (el nivel de mayor volumen total; a igualdad, el de precio mas bajo). Mientras el volumen "
    "del area sea menor que el 70 % del total del perfil, se compara el nivel con volumen inmediatamente por "
    "encima del area con el inmediatamente por debajo y se anade el de mas volumen (a igualdad, el de arriba; si "
    "un lado se agota, el otro). VAL y VAH son los bordes inferiores de los niveles extremos: el area cubre "
    "[VAL, VAH + paso)."
)
# OF-2 (campana 142, P3): con OBJETIVO_NIVELES = 20, sobre 30 dias de velas reales de los seis marcos, la vela mediana
# toca 12-17 niveles y menos del 0.1 % pasa de 150.
OBJETIVO_NIVELES = 20
REGLA_PASO = (
    "paso=auto: el menor de la escalera 1, 2, 5, 10, 20, 50... veces el paso base con el que la vela MEDIANA de la "
    "ventana pedida (de las que tienen celdas; la mediana es el elemento n // 2 de la lista ordenada) toca como mucho "
    f"{OBJETIVO_NIVELES} niveles. Una vela toca los niveles que van del de su celda mas baja al de la mas alta. Nunca "
    "por debajo del paso base."
)


class Peticion(ValueError):
    """Un parametro que no se puede honrar: la ruta lo devuelve como 422 con este texto."""


def texto(valor: Decimal | int) -> str:
    if isinstance(valor, int):
        return str(valor)
    return "0" if valor == 0 else format(valor.normalize(), "f")


def iso(momento: datetime) -> str:
    return momento.astimezone(UTC).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def instante(valor: str | None, nombre: str) -> datetime:
    if not valor:
        raise Peticion(f"falta {nombre} (ISO-8601 con zona)")
    try:
        momento = datetime.fromisoformat(valor)
    except ValueError as exc:
        raise Peticion(f"{nombre} no es ISO-8601: {valor!r}") from exc
    if momento.tzinfo is None:
        raise Peticion(f"{nombre} necesita zona horaria explicita")
    return momento.astimezone(UTC)


def activo_de(symbol: str) -> str:
    activo = symbol.upper()
    if activo not in ACTIVOS:
        raise Peticion(f"symbol tiene que ser uno de {', '.join(ACTIVOS)}")
    return activo


def venues_de(valor: str | None) -> list[str]:
    if not valor:
        return list(MERCADOS)
    pedidos = [v.strip() for v in valor.split(",") if v.strip()]
    desconocidos = sorted(set(pedidos) - set(MERCADOS))
    if desconocidos or not pedidos:
        raise Peticion(f"venues desconocidos: {', '.join(desconocidos) or '(vacio)'}. Admitidos: "
                       f"{', '.join(MERCADOS)}")
    return [v for v in MERCADOS if v in set(pedidos)]  # orden canonico, sin repetidos


def unidad_de(valor: str | None) -> str:
    unidad = valor or "base"
    if unidad not in ("base", "usd"):
        raise Peticion("unidad tiene que ser base o usd")
    return unidad


async def pasos(conn: Any) -> dict[str, Decimal]:
    return {r["symbol"]: Decimal(r["paso"]) for r in await conn.fetch(
        "SELECT symbol, paso::text AS paso FROM orderflow_paso")}


def paso_de(valor: str | None, base: Decimal) -> Decimal:
    if not valor:
        return base
    try:
        paso = Decimal(valor)
    except InvalidOperation as exc:
        raise Peticion(f"paso no es un numero: {valor!r}") from exc
    if not paso.is_finite() or paso <= 0 or paso % base != 0:
        raise Peticion(f"paso tiene que ser un multiplo entero positivo del paso base {texto(base)}")
    return paso


def paso_automatico(rangos: list[tuple[Decimal, Decimal]], base: Decimal) -> tuple[Decimal, int | None]:
    """(paso, niveles que toca la vela mediana) segun REGLA_PASO, sobre (nivel minimo, nivel maximo) de cada vela."""
    if not rangos:
        return base, None
    for e in range(12):
        for m in (1, 2, 5):
            p = base * m * 10**e
            n = sorted(int((hi / p).to_integral_value(ROUND_FLOOR) - (lo / p).to_integral_value(ROUND_FLOOR)) + 1
                       for lo, hi in rangos)[len(rangos) // 2]
            if n <= OBJETIVO_NIVELES:
                return p, n
    return p, n


def ventana(desde: datetime, hasta: datetime, maximo: timedelta, minutos: int = 1) -> None:
    if hasta <= desde:
        raise Peticion("hasta tiene que ser posterior a desde")
    if hasta - desde > maximo:
        raise Peticion(f"la ventana maxima es {maximo.days} dias")
    for nombre, momento in (("desde", desde), ("hasta", hasta)):
        if (momento - ORIGEN) % timedelta(minutes=minutos):
            raise Peticion(f"{nombre} tiene que caer en un borde de vela ({minutos} min, UTC)")


def poc_de(totales: dict[Decimal, Decimal]) -> Decimal | None:
    if not totales:
        return None
    mayor = max(totales.values())
    return min(n for n, t in totales.items() if t == mayor)


def value_area(totales: dict[Decimal, Decimal]) -> tuple[Decimal, Decimal, Decimal] | None:
    """(VAL, VAH, volumen del area) segun ALGORITMO_VA, sobre {nivel: volumen total}."""
    poc = poc_de(totales)
    if poc is None:
        return None
    niveles = sorted(totales)
    objetivo = sum(totales.values()) * VALUE_AREA
    i = j = niveles.index(poc)
    volumen = totales[poc]
    while volumen < objetivo:
        arriba = totales[niveles[j + 1]] if j + 1 < len(niveles) else None
        abajo = totales[niveles[i - 1]] if i > 0 else None
        if arriba is None and abajo is None:
            break
        if abajo is None or (arriba is not None and arriba >= abajo):
            j += 1
            volumen += totales[niveles[j]]
        else:
            i -= 1
            volumen += totales[niveles[i]]
    return niveles[i], niveles[j], volumen


CELDAS_SQL = """
SELECT {vela} AS vela, floor(nivel / $5) * $5 AS n,
       sum(compra_base) AS cb, sum(venta_base) AS vb, sum(compra_usd) AS cu, sum(venta_usd) AS vu,
       sum(compras)::bigint AS nc, sum(ventas)::bigint AS nv
  FROM orderflow_celda
 WHERE symbol = $1 AND venue = ANY($2::text[]) AND ts >= $3 AND ts < $4
 GROUP BY 1, 2 ORDER BY 1, 2
 LIMIT {tope}
"""
RANGOS_SQL = """
SELECT {vela} AS vela, min(nivel) AS lo, max(nivel) AS hi
  FROM orderflow_celda
 WHERE symbol = $1 AND venue = ANY($2::text[]) AND ts >= $3 AND ts < $4
 GROUP BY 1
"""
# OF-1b (campana 149): con marco de 1h o mas, cada (hora, venue) con marca en orderflow_hora_hecha se lee de
# orderflow_celda_hora y lo demas de los minutos. La suma de sumas numeric es exacta: el resultado es el mismo,
# celda a celda. Sin marca, minutos: la marca es la unica fuente de verdad (ni now() ni la existencia de filas).
# Las celdas se agregan en dos tramos (horas y minutos, cada uno sobre su tabla, lo que deja al planificador
# repartirlo entre procesos) y se suman al final. El paso auto sale del lo/hi de la marca: no relee celdas.
HORA = timedelta(hours=1)
TRABAJO_HORAS = "32MB"  # P2: con los 4 MB de serie el agregado de 1d ordena en disco
HECHAS_SQL = """
SELECT ts, venue FROM orderflow_hora_hecha
 WHERE symbol = $1 AND venue = ANY($2::text[]) AND ts >= $3 AND ts < $4
"""
FILTRO = "symbol = $1 AND venue = ANY($2::text[]) AND ts >= $3 AND ts < $4"
CELDAS_TRAMO_SQL = """
SELECT {vela} AS vela, floor(nivel / $5) * $5 AS n,
       sum(compra_base) AS cb, sum(venta_base) AS vb, sum(compra_usd) AS cu, sum(venta_usd) AS vu,
       sum(compras) AS nc, sum(ventas) AS nv
  FROM {tabla}
 WHERE {filtro} AND ({tramos})
 GROUP BY 1, 2"""
CELDAS_HORAS_SQL = """
SELECT vela, n, sum(cb) AS cb, sum(vb) AS vb, sum(cu) AS cu, sum(vu) AS vu,
       sum(nc)::bigint AS nc, sum(nv)::bigint AS nv
  FROM ({horas}
 UNION ALL {minutos}) AS x
 GROUP BY 1, 2 ORDER BY 1, 2
 LIMIT {tope}
"""
RANGOS_HORAS_SQL = """
SELECT vela, min(lo) AS lo, max(hi) AS hi
  FROM (SELECT {vela} AS vela, lo, hi FROM orderflow_hora_hecha WHERE {filtro} AND lo IS NOT NULL AND ({horas})
        UNION ALL
        SELECT {vela}, min(nivel), max(nivel) FROM orderflow_celda WHERE {filtro} AND ({minutos}) GROUP BY 1) AS x
 GROUP BY 1
"""


def tramos(hechas: set[tuple[datetime, str]], vs: list[str], a: datetime, b: datetime
           ) -> tuple[list[list[Any]], list[list[Any]]]:
    """Las horas de [a, b) (alineados a la hora) partidas por fuente: [desde, hasta, venues] de la tabla horaria y
    de los minutos. Horas seguidas con el mismo conjunto de venues van en un solo tramo."""
    horaria: list[list[Any]] = []
    minutos: list[list[Any]] = []
    h = a
    while h < b:
        con = tuple(v for v in vs if (h, v) in hechas)
        sin = tuple(v for v in vs if (h, v) not in hechas)
        for lista, grupo in ((horaria, con), (minutos, sin)):
            if not grupo:
                continue
            if lista and lista[-1][1] == h and lista[-1][2] == grupo:
                lista[-1][1] = h + HORA
            else:
                lista.append([h, h + HORA, grupo])
        h += HORA
    return horaria, minutos


def condicion(lista: list[list[Any]], args: list[Any]) -> str:
    """Los tramos como condicion SQL; sus parametros se anaden a `args` (que ya trae los fijos de la consulta).
    Una (hora, venue) cae en los tramos de las horas o en los de los minutos, nunca en los dos."""
    conds = []
    for x, y, grupo in lista:
        i = len(args) + 1
        conds.append(f"(ts >= ${i} AND ts < ${i + 1} AND venue = ANY(${i + 2}::text[]))")
        args += [x, y, list(grupo)]
    return " OR ".join(conds) or "false"


def consulta_horas(que: str, vela: str, horaria: list[list[Any]], minutos: list[list[Any]], args: list[Any],
                   tope: int = 0) -> str:
    """RANGOS ('rangos') o CELDAS ('celdas') para marco >= 1h; anade a `args` los parametros de los tramos."""
    if que == "rangos":
        return RANGOS_HORAS_SQL.format(vela=vela, filtro=FILTRO, horas=condicion(horaria, args),
                                       minutos=condicion(minutos, args))
    horas = CELDAS_TRAMO_SQL.format(vela=vela, tabla="orderflow_celda_hora", filtro=FILTRO,
                                    tramos=condicion(horaria, args))
    de_minutos = CELDAS_TRAMO_SQL.format(vela=vela, tabla="orderflow_celda", filtro=FILTRO,
                                         tramos=condicion(minutos, args))
    return CELDAS_HORAS_SQL.format(horas=horas, minutos=de_minutos, tope=tope)


# LR8-B · la cuenta de operaciones sin los minutos repuestos cuya cuenta es de otra fuente (app.orderflow.AJENOS). Se resta lo que esos
# minutos pusieron en cada nivel: el volumen se queda entero. Una hora sumada cuyos minutos ya podo la retencion no se puede partir: de
# ella se quita la cuenta entera de ese venue.
AJENOS_SQL = f"SELECT * FROM ({AJENOS.format(symbol='$1', desde='$3', hasta='$4')}) a WHERE venue = ANY($2::text[])"
AJENAS_SQL = f"""
WITH ajenos AS MATERIALIZED ({AJENOS_SQL}), x AS (
SELECT c.ts, nivel, compras + ventas AS n FROM orderflow_celda c JOIN ajenos USING (venue, ts)
 WHERE symbol = $1 AND venue = ANY($2::text[]) AND ts >= $3 AND ts < $4 {{ademas}})
SELECT {{vela}} AS vela, floor(nivel / {{paso}}) * {{paso}} AS n, sum(n)::bigint AS ajenas FROM x GROUP BY 1, 2"""
AJENAS_HORA = """
UNION ALL
SELECT ts, nivel, compras + ventas FROM orderflow_celda_hora h
 WHERE symbol = $1 AND venue = ANY($2::text[]) AND ts >= $3 AND ts < $4
   AND ts < coalesce((SELECT min(ts) FROM orderflow_celda WHERE symbol = $1), 'infinity')
   AND EXISTS (SELECT 1 FROM ajenos a WHERE a.venue = h.venue AND a.ts >= h.ts AND a.ts < h.ts + interval '1 hour')"""


async def _ajenos(conn: Any, activo: str, vs: list[str], a: datetime, b: datetime) -> list[Any]:
    suyos = [v for v in vs if v in VENUES_CUENTA_AJENA]
    return list(await conn.fetch(AJENOS_SQL, activo, suyos, a, b)) if suyos else []


def _sin_ajenos(ajenos: list[Any], que: str) -> str:
    """Lo que dice una respuesta de lo que ha dejado fuera; vacio si no ha dejado nada."""
    if not ajenos:
        return ""
    return (f"; {len(ajenos)} minutos de {', '.join(sorted({f['venue'] for f in ajenos}))} se repusieron desde su historico, que trae las "
            f"ejecuciones sueltas y no como el canal en vivo: {que}")


SIN_CONTAR = "su volumen esta y su numero de operaciones no se cuenta (un nivel que solo sea de ellos lleva 0)"

COBERTURA_SQL = """
SELECT {vela} AS vela, count(*) AS filas, count(*) FILTER (WHERE segundos = 60) AS completos,
       coalesce(sum(segundos), 0)::bigint AS segundos, coalesce(bool_and(definitivo), false) AS definitiva
  FROM orderflow_cobertura
 WHERE symbol = $1 AND venue = ANY($2::text[]) AND ts >= $3 AND ts < $4
 GROUP BY 1
"""

# REMATE 4 (148, punto D): apertura y cierre por vela. Las celdas no los guardan (son volumen por nivel, sin orden):
# salen de la CINTA, cada operacion, del venue de REFERENCIA, el mismo con el que /flujo situa el precio en vivo
# (flujo-app.js venueReferencia). Uno solo porque sumar venues mezcla cotizaciones (USD, USDT, USDC) y la vela
# dejaria de ser la del precio que se ve. Una vela que empieza antes de la operacion mas antigua que guarda la cinta
# (CINTA_GUARDA) puede haber perdido su apertura: va sin ellas, igual que una vela sin operaciones de ese venue.
# F2 PR 6 R1: lo que guarda la cinta, con el numero de la poda (app/orderflow.py, CINTA_VENCE).
CINTA_GUARDA = (f"hoy y ayer (UTC); los dias anteriores, hasta que esten archivados y como mucho "
                f"{CINTA_VENCE // timedelta(hours=1)} h tras su fin")
VELA_PRECIO_SQL = """
WITH v AS (SELECT k, $3::timestamptz + k * $5::interval AS t0, $3::timestamptz + (k + 1) * $5::interval AS t1
             FROM generate_series(0, $4::int - 1) k)
SELECT k,
       (SELECT precio FROM orderflow_cinta WHERE symbol = $1 AND venue = $2 AND ts >= t0 AND ts < t1
         ORDER BY ts, id LIMIT 1) AS apertura,
       (SELECT precio FROM orderflow_cinta WHERE symbol = $1 AND venue = $2 AND ts >= t0 AND ts < t1
         ORDER BY ts DESC, id DESC LIMIT 1) AS cierre
  FROM v
 WHERE t0 >= (SELECT min(ts) FROM orderflow_cinta WHERE symbol = $1 AND venue = $2)
"""
REGLA_APERTURA = ("apertura y cierre: la primera y la ultima operacion de la vela en la cinta del venue de referencia "
                  "(binance_usdm si se pide, si no binance_spot, si no el primero pedido); a igualdad de hora, el id. "
                  f"null si ese venue no opero en la vela o si la vela empieza antes de lo que guarda la cinta "
                  f"({CINTA_GUARDA})")


def venue_referencia(vs: list[str]) -> str:
    return next((r for r in ("binance_usdm", "binance_spot") if r in vs), vs[0])


def _nivel_json(n: Decimal, compra: Decimal, venta: Decimal, ops: int) -> dict[str, Any]:
    return {"nivel": texto(n), "compra": texto(compra), "venta": texto(venta), "delta": texto(compra - venta),
            "total": texto(compra + venta), "operaciones": ops}


def _cobertura_json(fila: Any, esperados: int) -> dict[str, Any]:
    return {
        "minutos_esperados": esperados,
        "minutos_con_fila": int(fila["filas"]) if fila else 0,
        "minutos_completos": int(fila["completos"]) if fila else 0,
        "segundos": int(fila["segundos"]) if fila else 0,
        "completa": bool(fila) and int(fila["completos"]) == esperados,
        "definitiva": bool(fila) and bool(fila["definitiva"]) and int(fila["filas"]) == esperados,
    }


def _cabecera(que: str, activo: str, paso: Decimal, base: Decimal, venues: list[str], unidad: str | None,
              desde: datetime | None, hasta: datetime | None) -> dict[str, Any]:
    cab: dict[str, Any] = {"que": que, "symbol": activo, "paso": texto(paso), "paso_base": texto(base),
                           "nivel": NIVEL, "venues": venues}
    if unidad:
        cab["unidad"] = unidad
        cab["volumen"] = ("del AGRESOR: compra = operaciones en que el agresor compro, venta = en que vendio; "
                          f"en {'unidades del activo' if unidad == 'base' else 'USD (precio x base)'}")
    if desde is not None and hasta is not None:
        cab["desde"], cab["hasta"] = iso(desde), iso(hasta)
    return cab


def _instantanea(conn: Any) -> Any:
    """Las marcas y las celdas, de la misma foto: REPEATABLE READ de solo lectura. Dentro de una transaccion ya
    abierta (un test), manda esa. L41 (Z4-14): va con ella toda lectura que junta lo de dos consultas; si no, una
    escritura confirmada entre las dos da un total de antes con una cobertura de despues."""
    if conn.is_in_transaction():
        return contextlib.nullcontext()
    return conn.transaction(isolation="repeatable_read", readonly=True)


def _vela(minutos: int) -> str:
    return f"date_bin(interval '{minutos} minutes', ts, '{ORIGEN.isoformat()}'::timestamptz)"


def _velas_de(marco: str, desde: str | None, hasta: str | None) -> tuple[int, datetime, datetime, int]:
    """(minutos por vela, desde, hasta, numero de velas) con las reglas de ventana, marco y TOPE_VELAS del footprint."""
    if marco not in MARCOS:
        raise Peticion(f"marco tiene que ser uno de {', '.join(MARCOS)}")
    minutos = MARCOS[marco]
    a, b = instante(desde, "desde"), instante(hasta, "hasta")
    ventana(a, b, RANGO_MAXIMO, minutos)
    n_velas = (b - a) // timedelta(minutes=minutos)
    if n_velas > TOPE_VELAS:
        raise Peticion(f"{n_velas} velas pasan el tope de {TOPE_VELAS}: pide un marco mayor o un rango menor")
    return minutos, a, b, n_velas


async def _paso_resuelto(conn: Any, activo: str, vs: list[str], a: datetime, b: datetime, minutos: int,
                         paso: str | None, p: Decimal, base: Decimal
                         ) -> tuple[Decimal, dict[str, Any] | None, list[list[Any]], list[list[Any]]]:
    """(paso, paso_auto, tramos de horas, tramos de minutos) del footprint, dentro de su _instantanea: con marco >= 1h
    los tramos de orderflow_hora_hecha; con paso=auto, REGLA_PASO sobre las celdas de la ventana. La capa de ordenes
    grandes lo llama igual, asi su paso es el del footprint para el mismo rango."""
    vela = _vela(minutos)
    auto: dict[str, Any] | None = None
    horaria: list[list[Any]] = []
    de_minutos: list[list[Any]] = []
    horas = minutos >= 60
    if horas:
        await conn.execute(f"SET LOCAL work_mem = '{TRABAJO_HORAS}'")
        hechas = {(f["ts"], f["venue"]) for f in await conn.fetch(HECHAS_SQL, activo, vs, a, b)}
        horaria, de_minutos = tramos(hechas, vs, a, b)
    if paso == "auto":
        args: list[Any] = [activo, vs, a, b]
        q = consulta_horas("rangos", vela, horaria, de_minutos, args) if horas else RANGOS_SQL.format(vela=vela)
        rangos = [(f["lo"], f["hi"]) for f in await conn.fetch(q, *args)]
        p, mediana = paso_automatico(rangos, base)
        auto = {"regla": REGLA_PASO, "objetivo_niveles": OBJETIVO_NIVELES, "velas_con_celdas": len(rangos),
                "niveles_vela_mediana": mediana}
    return p, auto, horaria, de_minutos


async def footprint(conn: Any, *, symbol: str, desde: str | None, hasta: str | None, marco: str,
                    paso: str | None, venues: str | None, unidad: str | None) -> dict[str, Any]:
    activo = activo_de(symbol)
    minutos, a, b, n_velas = _velas_de(marco, desde, hasta)
    base = (await pasos(conn))[activo]
    p, vs, u = paso_de(None if paso == "auto" else paso, base), venues_de(venues), unidad_de(unidad)
    vela = _vela(minutos)
    ref = venue_referencia(vs)
    async with _instantanea(conn):
        horas = minutos >= 60
        p, auto, horaria, de_minutos = await _paso_resuelto(conn, activo, vs, a, b, minutos, paso, p, base)
        args = [activo, vs, a, b, p]
        q = (consulta_horas("celdas", vela, horaria, de_minutos, args, TOPE_CELDAS + 1) if horas
             else CELDAS_SQL.format(vela=vela, tope=TOPE_CELDAS + 1))
        filas = await conn.fetch(q, *args)
        if len(filas) > TOPE_CELDAS:
            raise Peticion(f"mas de {TOPE_CELDAS} celdas: pide un paso mayor o un rango menor")
        ajenos = await _ajenos(conn, activo, vs, a, b)
        menos = {(f["vela"], f["n"]): f["ajenas"] for f in await conn.fetch(
            AJENAS_SQL.format(vela=vela, paso="$5", ademas=AJENAS_HORA if horas else ""), activo, vs, a, b, p)} if ajenos else {}
        cob = {f["vela"]: f for f in await conn.fetch(COBERTURA_SQL.format(vela=vela), activo, vs, a, b)}
        oc = {f["k"]: f for f in await conn.fetch(VELA_PRECIO_SQL, activo, ref, a, n_velas,
                                                  timedelta(minutes=minutos))}
    por_vela: dict[datetime, list[Any]] = {}
    for f in filas:
        por_vela.setdefault(f["vela"], []).append(f)
    c, v = ("cb", "vb") if u == "base" else ("cu", "vu")
    velas = []
    for k in range(n_velas):
        inicio = a + timedelta(minutes=minutos * k)
        niveles = por_vela.get(inicio, [])
        compra = sum((f[c] for f in niveles), Decimal(0))
        venta = sum((f[v] for f in niveles), Decimal(0))
        ops = {f["n"]: int(f["nc"] + f["nv"]) - menos.get((inicio, f["n"]), 0) for f in niveles}
        totales = {f["n"]: f[c] + f[v] for f in niveles}
        poc = poc_de(totales)
        va = value_area(totales)
        ap, ci = (oc[k]["apertura"], oc[k]["cierre"]) if k in oc else (None, None)
        velas.append({
            "ts": iso(inicio),
            "apertura": texto(ap) if ap is not None else None, "cierre": texto(ci) if ci is not None else None,
            "compra": texto(compra), "venta": texto(venta), "delta": texto(compra - venta),
            "total": texto(compra + venta), "operaciones": sum(ops.values()),
            "poc": texto(poc) if poc is not None else None,
            "value_area": {"val": texto(va[0]), "vah": texto(va[1]), "volumen": texto(va[2])} if va else None,
            "cobertura": _cobertura_json(cob.get(inicio), minutos * len(vs)),
            "niveles": [_nivel_json(f["n"], f[c], f[v], ops[f["n"]]) for f in niveles],
        })
    return {**_cabecera("footprint: por vela y nivel, volumen del agresor comprador y vendedor" + _sin_ajenos(ajenos, SIN_CONTAR), activo,
                        p, base, vs, u, a, b),
            "marco": marco, "velas_alineadas": "date_bin sobre UTC: cada vela empieza en un multiplo del marco",
            "poc": "por vela, el nivel de mayor total; a igualdad, el de precio mas bajo",
            "apertura_cierre": {"venue": ref, "regla": REGLA_APERTURA},
            "value_area": {"porcentaje": 70, "algoritmo": "por vela, el mismo que el perfil: " + ALGORITMO_VA},
            **({"paso_auto": auto} if auto else {}),
            "celdas": len(filas), "tope_celdas": TOPE_CELDAS, "tope_velas": TOPE_VELAS, "velas": velas}


async def perfil(conn: Any, *, symbol: str, desde: str | None, hasta: str | None, paso: str | None,
                 venues: str | None, unidad: str | None) -> dict[str, Any]:
    activo = activo_de(symbol)
    a, b = instante(desde, "desde"), instante(hasta, "hasta")
    ventana(a, b, RANGO_MAXIMO)
    base = (await pasos(conn))[activo]
    p, vs, u = paso_de(paso, base), venues_de(venues), unidad_de(unidad)
    async with _instantanea(conn):
        filas = await conn.fetch(CELDAS_SQL.format(vela="0", tope=TOPE_NIVELES + 1), activo, vs, a, b, p)
        if len(filas) > TOPE_NIVELES:
            raise Peticion(f"mas de {TOPE_NIVELES} niveles: pide un paso mayor o un rango menor")
        ajenos = await _ajenos(conn, activo, vs, a, b)
        menos = {f["n"]: f["ajenas"] for f in await conn.fetch(AJENAS_SQL.format(vela="0", paso="$5", ademas=""), activo, vs, a, b,
                                                               p)} if ajenos else {}
        cob = await conn.fetchrow(COBERTURA_SQL.format(vela="0"), activo, vs, a, b)
    c, v = ("cb", "vb") if u == "base" else ("cu", "vu")
    totales = {f["n"]: f[c] + f[v] for f in filas}
    va = value_area(totales)
    total = sum(totales.values(), Decimal(0))
    poc = poc_de(totales)
    return {**_cabecera("perfil de volumen del rango: por nivel, volumen del agresor comprador y vendedor" + _sin_ajenos(ajenos, SIN_CONTAR),
                        activo, p, base, vs, u, a, b),
            "total": texto(total), "poc": texto(poc) if poc is not None else None,
            "value_area": {
                "porcentaje": 70, "algoritmo": ALGORITMO_VA,
                "val": texto(va[0]) if va else None, "vah": texto(va[1]) if va else None,
                "volumen": texto(va[2]) if va else None,
            },
            "cobertura": _cobertura_json(cob, int((b - a) // timedelta(minutes=1)) * len(vs)),
            "tope_niveles": TOPE_NIVELES,
            "niveles": [_nivel_json(f["n"], f[c], f[v], int(f["nc"] + f["nv"]) - menos.get(f["n"], 0)) for f in filas]}


def _operacion(f: Any) -> dict[str, Any]:
    return {"ts": iso(f["ts"]), "venue": f["venue"], "precio": texto(f["precio"]), "base": texto(f["base"]),
            "usd": texto(f["usd"]), "agresor": "compra" if f["compra"] else "venta", "id": f["id"]}


# F2 PR 6 (T7a): la cinta guarda hoy y ayer (UTC) enteros (app/orderflow.py, _poda_cinta), asi que lo pedido se recorta
# a disponible_desde: las 00:00Z de ayer, o la primera fila del activo si es posterior. Una hija de antes que espera al
# archivo no se sirve: puede irse en la vuelta siguiente.
RETENCION_CINTA = "hoy y ayer (UTC) enteros"
DISPONIBLE_SQL = """
SELECT greatest(a, (SELECT min(ts) FROM orderflow_cinta WHERE symbol = $1 AND ts >= a))
  FROM (SELECT date_trunc('day', now() AT TIME ZONE 'UTC') AT TIME ZONE 'UTC' - interval '1 day' AS a) d"""


async def cinta(conn: Any, *, symbol: str, venues: str | None, min_usd: str | None, minutos: int,
                limit: int) -> dict[str, Any]:
    activo = activo_de(symbol)
    vs = venues_de(venues)
    try:
        minimo = Decimal(min_usd or "0")
    except InvalidOperation as exc:
        raise Peticion(f"min_usd no es un numero: {min_usd!r}") from exc
    if not minimo.is_finite() or minimo < 0:
        raise Peticion("min_usd tiene que ser >= 0")
    async with _instantanea(conn):
        desde = await conn.fetchval(DISPONIBLE_SQL, activo)
        filas = await conn.fetch(
            """SELECT ts, venue, precio, base, usd, compra, id FROM orderflow_cinta
                WHERE symbol = $1 AND venue = ANY($2::text[]) AND ts >= greatest(now() - make_interval(mins => $3), $6)
                  AND usd >= $4
                ORDER BY ts DESC, venue, id LIMIT $5""", activo, vs, minutos, minimo, limit + 1, desde)
    return {"que": "la cinta: cada operacion, la mas reciente primero", "symbol": activo, "venues": vs,
            "min_usd": texto(minimo), "minutos": minutos, "limit": limit, "truncada": len(filas) > limit,
            "retencion": RETENCION_CINTA, "disponible_desde": iso(desde),
            "operaciones": [_operacion(f) for f in filas[:limit]]}


async def grandes(conn: Any, *, symbol: str, desde: str | None, hasta: str | None, venues: str | None,
                  limit: int) -> dict[str, Any]:
    activo = activo_de(symbol)
    a, b = instante(desde, "desde"), instante(hasta, "hasta")
    ventana(a, b, RANGO_GRANDES)
    vs = venues_de(venues)
    filas = await conn.fetch(
        """SELECT ts, venue, precio, base, usd, compra, id, umbral_usd FROM orderflow_grande
            WHERE symbol = $1 AND venue = ANY($2::text[]) AND ts >= $3 AND ts < $4
            ORDER BY ts DESC, venue, id LIMIT $5""", activo, vs, a, b, limit + 1)
    ajenos = await _ajenos(conn, activo, vs, a, b)
    return {"que": "las operaciones grandes: al menos el umbral en USD de su activo" + _sin_ajenos(
                ajenos, "de ellos solo estan las grandes que se oyeron en vivo"), "symbol": activo,
            "venues": vs, "desde": iso(a), "hasta": iso(b),
            "umbral_usd_vigente": texto(carga_config()["grandes_usd"][activo]), "limit": limit,
            "truncada": len(filas) > limit,
            "operaciones": [{**_operacion(f), "umbral_usd": texto(f["umbral_usd"])} for f in filas[:limit]]}


async def _completos_desde(conn: Any, activo: str, a: datetime) -> datetime:
    """CAP-9 · desde cuando se guardan los minutos completos: la poda del colector los tira a los ORDERFLOW_CELL_RETENTION_DAYS y deja los
    cortos. Va cada hora: si en la ventana queda alguno mas viejo, desde el."""
    corte = _ahora() - timedelta(days=get_settings().ORDERFLOW_CELL_RETENTION_DAYS)
    corte += (ORIGEN - corte) % timedelta(minutes=1)
    if a >= corte:
        return corte
    viejo = await conn.fetchval("SELECT min(ts) FROM orderflow_cobertura WHERE symbol = $1 AND segundos = 60 AND ts >= $2 AND ts < $3",
                                activo, a, corte)
    return viejo or corte


async def _nacio(conn: Any, activo: str, vs: list[str]) -> dict[str, datetime]:
    """CAP-10 · el primer minuto de cada serie: de antes no se esperaba ninguno. Un hueco suyo anterior tambien prueba que ya se seguia. La
    que no tiene ni una cosa ni la otra no sale."""
    return {f["venue"]: f["ts"] for f in await conn.fetch(
        """SELECT venue, min(ts) AS ts FROM (
                  SELECT v.venue, (SELECT min(ts) FROM orderflow_cobertura WHERE symbol = $1 AND venue = v.venue) AS ts
                    FROM unnest($2::text[]) AS v(venue)
                   UNION ALL
                  SELECT exchange, start_ts FROM data_gap WHERE feed = 'orderflow' AND symbol = $1 AND exchange = ANY($2::text[])) x
            WHERE ts IS NOT NULL GROUP BY venue""", activo, vs)}


async def cobertura(conn: Any, *, symbol: str, desde: str | None, hasta: str | None,
                    venues: str | None) -> dict[str, Any]:
    activo = activo_de(symbol)
    a, b = instante(desde, "desde"), instante(hasta, "hasta")
    ventana(a, b, RANGO_MAXIMO)
    vs = venues_de(venues)
    async with _instantanea(conn):
        guarda, nacio = await _completos_desde(conn, activo, a), await _nacio(conn, activo, vs)
        completos_desde = {v: max(guarda, nacio.get(v, guarda)) for v in vs}
        filas = {f["venue"]: f for f in await conn.fetch(
            """SELECT venue, count(*) AS filas, count(*) FILTER (WHERE segundos = 60) AS completos,
                      sum(segundos)::bigint AS segundos, sum(operaciones)::bigint AS operaciones,
                      sum(tardias)::bigint AS tardias, sum(fuera)::bigint AS fuera,
                      sum(reconexiones)::bigint AS reconexiones
                 FROM orderflow_cobertura
                WHERE symbol = $1 AND venue = ANY($2::text[]) AND ts >= $3 AND ts < $4
                GROUP BY venue""", activo, vs, a, b)}
        ajenos = await _ajenos(conn, activo, vs, a, b)
        menos = {f["venue"]: f["ajenas"] for f in await conn.fetch(
            f"""SELECT venue, sum(c.operaciones - a.operaciones)::bigint AS ajenas
                  FROM orderflow_cobertura c JOIN ({AJENOS_SQL}) a USING (venue, ts) WHERE c.symbol = $1 GROUP BY venue""",
            activo, vs, a, b)} if ajenos else {}
        huecos: dict[str, list[dict[str, Any]]] = {}
        for f in await conn.fetch(  # el tope, de cada venue: con uno para todos, los trozos de uno escondian los huecos de otro (HUE-1)
            """SELECT g.* FROM unnest($2::text[]) AS v(venue) CROSS JOIN LATERAL (
                      SELECT exchange, start_ts, end_ts, evidence_type, status FROM data_gap
                       WHERE feed = 'orderflow' AND symbol = $1 AND exchange = v.venue AND start_ts < $4 AND end_ts > $3
                       ORDER BY start_ts, end_ts, id LIMIT $5) g
                ORDER BY g.exchange, g.start_ts, g.end_ts""", activo, vs, a, b, TOPE_HUECOS + 1):
            huecos.setdefault(f["exchange"], []).append({
                "desde": iso(f["start_ts"]), "hasta": iso(f["end_ts"]), "evidencia": f["evidence_type"],
                "estado": f["status"]})
    por_venue = []
    for venue in vs:
        f = filas.get(venue)
        por_venue.append({
            "venue": venue, "minutos_esperados": max(0, int((b - max(a, completos_desde[venue])) // timedelta(minutes=1))),
            **{k: int(f[k]) - (menos.get(venue, 0) if k == "operaciones" else 0) if f else 0 for k in (
                "filas", "completos", "segundos", "operaciones", "tardias", "fuera", "reconexiones")},
            "huecos_declarados": huecos.get(venue, [])[:TOPE_HUECOS],
            **({"huecos_truncados": True} if len(huecos.get(venue, [])) > TOPE_HUECOS else {}),
        })
    return {"que": "la cobertura: por venue, minutos con fila, minutos completos (60 s entregando) y huecos "
                   "declarados en data_gap; un minuto incompleto se declara y no se rellena"
                   + _sin_ajenos(ajenos, "van completos, y de sus operaciones solo se cuentan las que se oyeron en vivo"),
            "symbol": activo, "desde": iso(a), "hasta": iso(b), "tope_huecos": TOPE_HUECOS,
            "completos_desde": iso(min(completos_desde.values())), "venues": por_venue}


async def referencia(conn: Any) -> dict[str, Any]:
    s = get_settings()
    return {
        "que": "la referencia del order-flow: pasos, mercados, unidades, agresor, umbrales, retencion y topes",
        "pasos": {k: texto(v) for k, v in sorted((await pasos(conn)).items())},
        "nivel": NIVEL,
        "mercados": [{"venue": m.venue, "mercado": m.mercado, "instrumentos": m.instrumentos, "cotiza": m.cotiza,
                      "unidad": m.unidad, "agresor": m.agresor} for m in MERCADOS.values()],
        "operaciones": "tal como las publica el venue: Binance (aggTrade) y OKX (trades) agregan las de un mismo "
                       "agresor al mismo precio",
        "grandes_usd": {k: texto(v) for k, v in carga_config()["grandes_usd"].items()},
        "retencion": {"celdas_dias": s.ORDERFLOW_CELL_RETENTION_DAYS, "cinta": RETENCION_CINTA,
                      "grandes_dias": s.ORDERFLOW_LARGE_RETENTION_DAYS,
                      "cobertura": f"{s.ORDERFLOW_CELL_RETENTION_DAYS} dias los minutos completos; los "
                                   "incompletos no se podan"},
        "marcos": list(MARCOS),
        "topes": {"velas": TOPE_VELAS, "celdas": TOPE_CELDAS, "niveles": TOPE_NIVELES,
                  "rango_dias": RANGO_MAXIMO.days, "rango_grandes_dias": RANGO_GRANDES.days},
        "value_area": {"porcentaje": 70, "algoritmo": ALGORITMO_VA},
        "aviso": "sumar venues mezcla cotizaciones en USD (Coinbase, Deribit), USDT y USDC: el nivel es el precio "
                 "tal como lo publica cada venue, sin convertir",
    }


# =====================================================================================================================
# OF-3 (campana 143) · LOS PERFILES: el perfil de cada SESION y su COMPUESTO, el TPO y el VWAP de la sesion con sus
# bandas. Solo se ANADE: nada de lo de OF-1/OF-2 cambia. POC y value area son poc_de() y value_area() de arriba,
# tambien en el TPO (sobre {nivel: numero de TPO}).
# =====================================================================================================================
REGLA_SESION = (
    "Una sesion es una ventana diaria de HH:MM a HH:MM: dia 00:00-24:00 UTC, asia 00:00-08:00 UTC, europa 08:00-17:00 de Londres, "
    "eeuu 09:30-16:00 de Nueva York, o una propia en UTC. Las de Londres y Nueva York llevan el cambio de hora de su fecha; inicio y "
    "fin van aqui en UTC, los de la ultima que empieza antes de hasta. Si su fin no es posterior a su inicio, CRUZA la medianoche y es "
    "UNA sola, de un dia al siguiente. Cada sesion que toca la ventana pedida se calcula ENTERA desde su inicio y se corta en hasta: "
    "una ventana del pasado se repite igual y una sesion viva crece. La cobertura cuenta los minutos-venue de "
    "[inicio, corte), con corte = el menor de su fin, hasta y el ultimo minuto que cerro hace 90 s; en_curso: el "
    "corte queda antes de su fin."
)
CIERRE = timedelta(seconds=90)  # un minuto se da por escuchado 90 s despues de cerrarse (el colector lo reescribe a 70)
PERIODO_TPO = 30  # minutos
LETRAS_TPO = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuv"  # 48 periodos: un dia UTC
REGLA_TPO = (
    "Periodos de 30 min desde el inicio de la sesion, con letra A-Z y luego a-v (48: un dia). Un periodo TOCA todos "
    "los niveles del de su celda mas baja al de su celda mas alta (la misma definicion de «toca» que paso=auto): un "
    "TPO por nivel tocado. POC y value area del 70 % son las del perfil sobre el numero de TPO de cada nivel. Balance "
    "inicial: los niveles que tocan los periodos de la primera hora. Single prints: los niveles con UN solo TPO, en "
    "tramos de niveles seguidos; extremo dice si el tramo toca el nivel mas alto o el mas bajo de la sesion (una cola)."
)
REGLA_PASO_TPO = (
    "paso=auto: el menor de la escalera 1, 2, 5, 10, 20, 50... veces el paso base con el que el periodo de 30 min "
    "MEDIANO de las sesiones pedidas (de los que tienen celdas; el elemento n // 2 de la lista ordenada) toca como "
    f"mucho {OBJETIVO_NIVELES} niveles: la regla de paso=auto del footprint, sobre periodos en vez de velas."
)
REGLA_VWAP = (
    "VWAP = suma de usd / suma de base de todas las operaciones de la sesion hasta el final de cada vela: el precio "
    "medio de cada operacion pesado por su cantidad, EXACTO. Las bandas son VWAP +- k desviaciones (k = 1, 2, 3). La "
    "varianza se calcula al PRECIO DE CADA NIVEL base, que es el precio medio de sus operaciones en la sesion (suma "
    "usd / suma base del nivel): el primer momento sigue exacto y, como la varianza dentro de un nivel de ancho "
    "paso_base no pasa de paso_base^2/4, sigma servida <= sigma real <= sigma servida + paso_base/2. VWAP, sigma y "
    "bandas en texto decimal redondeado (mitad al par) a paso_base/100."
)
# L41 (Z4-18): se anade a REGLA_VWAP solo si la ventana pasa del ultimo minuto cerrado; una ventana cerrada no cambia.
REGLA_VWAP_VIVA = (
    " Una vela que no ha empezado al leer no tiene punto; una vela que acaba despues de corte esta en formacion: su punto "
    "lleva lo que hay al leer."
)
BANDAS = (1, 2, 3)
# P1 de la campana 143 (x1-tmp/c143/p1_banco_mide.py): en un banco con celdas reales de 140 replicadas 10 dias, las
# sesiones de BTC perpetuos tardan 0.6 s con 5 dias, 1.6 s con 7 y 2.2 s con 10, casi todo SQL (barrer las celdas), al
# ritmo de un sabado; 30 dias pasarian de 5 s (y de 15 al ritmo medio que proyecto OF-1). El tope: 7 dias.
RANGO_SESIONES = timedelta(days=7)
POR_QUE_SESIONES = ("las sesiones son caras: barrer 30 dias de celdas pasa de 5 s (medido en la campana 143), asi que "
                    "de la primera sesion a hasta caben 7 dias")


def _minuto(hhmm: str) -> int:
    if len(hhmm) != 5 or hhmm[2] != ":" or not (hhmm[:2] + hhmm[3:]).isdigit():
        raise Peticion(f"sesion: {hhmm!r} no es HH:MM")
    h, m = int(hhmm[:2]), int(hhmm[3:])
    if m > 59 or h * 60 + m > 1440:
        raise Peticion(f"sesion: {hhmm!r} no es una hora del dia (00:00-24:00)")
    return h * 60 + m


def sesion_de(valor: str | None) -> dict[str, Any]:
    """La plantilla: {nombre, inicio, fin, minutos, cruza_medianoche}, y en `_ini` y `_zona` su minuto del dia de inicio y en que reloj."""
    nombre = valor or "dia"
    *partes, zona = SESIONES.get(nombre) or (*nombre.split("-"), UTC)
    if len(partes) != 2:
        raise Peticion(f"sesion tiene que ser {', '.join(SESIONES)} o HH:MM-HH:MM (UTC)")
    ini, fin = _minuto(partes[0]), _minuto(partes[1])
    if ini == 1440:
        raise Peticion("sesion: no puede empezar a las 24:00")
    minutos = (fin - ini) % 1440 or 1440
    return {"nombre": nombre, "inicio": partes[0], "fin": partes[1], "minutos": minutos,
            "cruza_medianoche": ini + minutos > 1440, "regla": REGLA_SESION, "_ini": ini, "_zona": zona}


def _sesion_del(ses: dict[str, Any], dia: date) -> tuple[datetime, datetime]:
    """La sesion [inicio, fin) que empieza ese dia de su reloj, en UTC."""
    return en_utc(dia, ses["_ini"], ses["minutos"], ses["_zona"])


def instancias(ses: dict[str, Any], a: datetime, b: datetime) -> list[tuple[datetime, datetime]]:
    """Las sesiones [inicio, fin) que tocan [a, b), en orden. Una que cruza la medianoche es UNA."""
    dia, out = a.astimezone(ses["_zona"]).date() - timedelta(days=1), []
    while (s := _sesion_del(ses, dia))[0] < b:
        if s[1] > a:
            out.append(s)
        dia += timedelta(days=1)
    return out


def _cerrado(ahora: datetime) -> datetime:
    return (ahora - CIERRE).replace(second=0, microsecond=0)


def _siete_dias(zona: Any, a: datetime, b: datetime) -> timedelta:
    """El tope, en dias del reloj de la sesion: la semana en que se atrasa la hora, siete sesiones ocupan una hora mas."""
    return RANGO_SESIONES + max(a.astimezone(zona).utcoffset() - b.astimezone(zona).utcoffset(), timedelta(0))


async def _ventana_de_sesiones(conn: Any, symbol: str, desde: str | None, hasta: str | None, sesion: str | None,
                               venues: str | None, minutos: int = 1) -> tuple:
    activo = activo_de(symbol)
    a, b = instante(desde, "desde"), instante(hasta, "hasta")
    zona = SESIONES.get(sesion or "dia", ("", "", UTC))[2]
    ventana(a, b, _siete_dias(zona, a, b), minutos)
    ses, vs = sesion_de(sesion), venues_de(venues)
    inst = instancias(ses, a, b)
    if inst and b - inst[0][0] > _siete_dias(zona, inst[0][0], b):
        raise Peticion(f"la primera sesion que toca la ventana empieza el {iso(inst[0][0])} y de ahi a hasta pasa de "
                       f"{RANGO_SESIONES.days} dias: {POR_QUE_SESIONES}")
    if zona is not UTC:  # las horas que se dicen, las de la ultima que empieza antes de hasta
        dia = b.astimezone(zona).date()
        ini, fin = next(x for k in range(3) if (x := _sesion_del(ses, dia - timedelta(days=k)))[0] < b)
        ses.update(inicio=f"{ini:%H:%M}", fin=f"{fin:%H:%M}")
    return activo, a, b, ses, vs, inst, (await pasos(conn))[activo], [s for s, _ in inst], [e for _, e in inst]


def _sesion_publica(ses: dict[str, Any]) -> dict[str, Any]:
    return {k: v for k, v in ses.items() if not k.startswith("_")}


# $5 y $6: los inicios y los fines de las sesiones de la ventana, en orden (instancias). La de un minuto es la ultima que empezo en o antes
# de el; antes de la primera no hay (NULL) y el minuto no entra.
INICIO_SESION = "($5::timestamptz[])[width_bucket(ts, $5::timestamptz[])]"
EN_SESION = "AND ts < ($6::timestamptz[])[width_bucket(ts, $5::timestamptz[])]"
SESIONES_SQL = f"""
SELECT {INICIO_SESION} AS s, floor(nivel / $7) * $7 AS n,
       sum(compra_base) AS cb, sum(venta_base) AS vb, sum(compra_usd) AS cu, sum(venta_usd) AS vu,
       sum(compras)::bigint AS nc, sum(ventas)::bigint AS nv
  FROM orderflow_celda
 WHERE symbol = $1 AND venue = ANY($2::text[]) AND ts >= $3 AND ts < $4 {EN_SESION}
 GROUP BY 1, 2 ORDER BY 1, 2
 LIMIT {{tope}}
"""
COBERTURA_PERIODO_SQL = f"""
SELECT date_bin(interval '{{minutos}} minutes', ts, {INICIO_SESION}) AS s, count(*) AS filas,
       count(*) FILTER (WHERE segundos = 60) AS completos, coalesce(sum(segundos), 0)::bigint AS segundos,
       coalesce(bool_and(definitivo), false) AS definitiva
  FROM orderflow_cobertura
 WHERE symbol = $1 AND venue = ANY($2::text[]) AND ts >= $3 AND ts < $4 {EN_SESION}
 GROUP BY 1
"""
TPO_SQL = f"""
SELECT date_bin(interval '{PERIODO_TPO} minutes', ts, {INICIO_SESION}) AS p, min(nivel) AS lo, max(nivel) AS hi
  FROM orderflow_celda
 WHERE symbol = $1 AND venue = ANY($2::text[]) AND ts >= $3 AND ts < $4 {EN_SESION}
 GROUP BY 1 ORDER BY 1
"""
VWAP_SQL = f"""
SELECT {INICIO_SESION} AS s,
       date_bin(interval '{{minutos}} minutes', ts, '{ORIGEN.isoformat()}'::timestamptz) AS v, nivel,
       sum(compra_usd) + sum(venta_usd) AS u, sum(compra_base) + sum(venta_base) AS q
  FROM orderflow_celda
 WHERE symbol = $1 AND venue = ANY($2::text[]) AND ts >= $3 AND ts < $4 {EN_SESION}
 GROUP BY 1, 2, 3 ORDER BY 1, 2
"""


async def _coberturas(conn: Any, activo: str, vs: list[str], inst: list, hasta: datetime, inicios: list[datetime],
                      fines: list[datetime], minutos: int) -> dict[datetime, Any]:
    """{inicio del periodo: fila de cobertura} de los minutos en sesion de [primer inicio, hasta)."""
    if not inst or hasta <= inst[0][0]:
        return {}
    return {f["s"]: f for f in await conn.fetch(COBERTURA_PERIODO_SQL.format(minutos=minutos), activo, vs,
                                                inst[0][0], hasta, inicios, fines)}


def _suma_coberturas(filas: list[Any]) -> dict[str, Any] | None:
    filas = [f for f in filas if f]
    if not filas:
        return None
    return {"filas": sum(int(f["filas"]) for f in filas), "completos": sum(int(f["completos"]) for f in filas),
            "segundos": sum(int(f["segundos"]) for f in filas), "definitiva": all(f["definitiva"] for f in filas)}


def _perfil(niveles: dict[Decimal, list]) -> dict[str, Any]:
    """{nivel: [compra, venta, operaciones]} -> totales, POC, value area y niveles, como el perfil de OF-1."""
    compra = sum((x[0] for x in niveles.values()), Decimal(0))
    venta = sum((x[1] for x in niveles.values()), Decimal(0))
    totales = {n: x[0] + x[1] for n, x in niveles.items()}
    poc, va = poc_de(totales), value_area(totales)
    return {"compra": texto(compra), "venta": texto(venta), "delta": texto(compra - venta),
            "total": texto(compra + venta), "operaciones": sum(x[2] for x in niveles.values()),
            "poc": texto(poc) if poc is not None else None,
            "value_area": {"val": texto(va[0]), "vah": texto(va[1]), "volumen": texto(va[2])} if va else None,
            "niveles": [_nivel_json(n, *niveles[n]) for n in sorted(niveles)]}


async def sesiones(conn: Any, *, symbol: str, desde: str | None, hasta: str | None, sesion: str | None,
                   paso: str | None, venues: str | None, unidad: str | None) -> dict[str, Any]:
    activo, a, b, ses, vs, inst, base, inicios, fines = await _ventana_de_sesiones(conn, symbol, desde, hasta, sesion,
                                                                                 venues)
    p, u = paso_de(paso, base), unidad_de(unidad)
    cerrado = _cerrado(datetime.now(UTC))  # antes de la foto: ningun minuto se da por cerrado despues de ella
    async with _instantanea(conn):
        filas = await conn.fetch(SESIONES_SQL.format(tope=TOPE_NIVELES + 1), activo, vs, inst[0][0], b, inicios, fines,
                                 p) if inst else []
        if len(filas) > TOPE_NIVELES:
            raise Peticion(f"mas de {TOPE_NIVELES} niveles entre todas las sesiones: pide un paso mayor o menos "
                           "sesiones")
        ajenos = [x for x in await _ajenos(conn, activo, vs, inst[0][0], b) if any(i <= x["ts"] < f for i, f in inst)] if inst else []
        menos = {(f["vela"], f["n"]): f["ajenas"] for f in await conn.fetch(
            AJENAS_SQL.format(vela=INICIO_SESION, paso="$7", ademas=EN_SESION), activo, vs, inst[0][0],
            b, inicios, fines, p)} if ajenos else {}
        cob = await _coberturas(conn, activo, vs, inst, min(b, cerrado), inicios, fines, 1440)
    c, v = ("cb", "vb") if u == "base" else ("cu", "vu")
    por_sesion: dict[datetime, dict[Decimal, list]] = {}
    for f in filas:
        por_sesion.setdefault(f["s"], {})[f["n"]] = [f[c], f[v], int(f["nc"] + f["nv"]) - menos.get((f["s"], f["n"]), 0)]
    salida, todos, esperados = [], {}, 0
    for s, e in inst:
        corte = max(s, min(e, b, cerrado))
        n_esp = int((corte - s) // timedelta(minutes=1)) * len(vs)
        esperados += n_esp
        for n, x in por_sesion.get(s, {}).items():
            t = todos.setdefault(n, [Decimal(0), Decimal(0), 0])
            t[0], t[1], t[2] = t[0] + x[0], t[1] + x[1], t[2] + x[2]
        salida.append({"inicio": iso(s), "fin": iso(e), "corte": iso(corte), "en_curso": corte < e,
                       **_perfil(por_sesion.get(s, {})), "cobertura": _cobertura_json(cob.get(s), n_esp)})
    compuesto = None
    if inst:
        compuesto = {"inicio": iso(inst[0][0]), "corte": salida[-1]["corte"], "sesiones": len(inst),
                     "en_curso": salida[-1]["en_curso"], **_perfil(todos),
                     "cobertura": _cobertura_json(_suma_coberturas([cob.get(s) for s, _ in inst]), esperados)}
    return {**_cabecera("perfiles de sesion: el de cada sesion que toca la ventana, entera desde su inicio y cortada "
                        "en hasta, y el COMPUESTO de todas" + _sin_ajenos(ajenos, SIN_CONTAR), activo, p, base, vs, u, a, b),
            "sesion": _sesion_publica(ses),
            "poc": "el nivel de mayor total; a igualdad, el de precio mas bajo",
            "value_area": {"porcentaje": 70, "algoritmo": ALGORITMO_VA},
            "tope_niveles": TOPE_NIVELES, "sesiones": salida, "compuesto": compuesto}


async def tpo(conn: Any, *, symbol: str, desde: str | None, hasta: str | None, sesion: str | None,
              paso: str | None, venues: str | None) -> dict[str, Any]:
    activo, a, b, ses, vs, inst, base, inicios, fines = await _ventana_de_sesiones(conn, symbol, desde, hasta, sesion,
                                                                                 venues)
    cerrado = _cerrado(datetime.now(UTC))
    async with _instantanea(conn):
        filas = await conn.fetch(TPO_SQL, activo, vs, inst[0][0], b, inicios, fines) if inst else []
        cob = await _coberturas(conn, activo, vs, inst, min(b, cerrado), inicios, fines, PERIODO_TPO)
    auto = None
    if paso in (None, "auto"):
        p, mediana = paso_automatico([(f["lo"], f["hi"]) for f in filas], base)
        auto = {"regla": REGLA_PASO_TPO, "objetivo_niveles": OBJETIVO_NIVELES, "periodos_con_celdas": len(filas),
                "niveles_periodo_mediano": mediana}
    else:
        p = paso_de(paso, base)
    toques = sum((f["hi"] / p).to_integral_value(ROUND_FLOOR) - (f["lo"] / p).to_integral_value(ROUND_FLOOR) + 1
                 for f in filas)
    if toques > TOPE_CELDAS:
        raise Peticion(f"{toques} TPO pasan el tope de {TOPE_CELDAS}: pide un paso mayor o menos sesiones")
    por_periodo = {f["p"]: f for f in filas}
    salida = []
    for s, e in inst:
        corte = max(s, min(e, b, cerrado))
        periodos, letras, ib = [], {}, []
        k = 0
        while s + timedelta(minutes=PERIODO_TPO * k) < min(e, b):
            ini = s + timedelta(minutes=PERIODO_TPO * k)
            n_esp = max(0, int((min(ini + timedelta(minutes=PERIODO_TPO), corte) - ini) // timedelta(minutes=1)))
            per = {"letra": LETRAS_TPO[k], "inicio": iso(ini), "lo": None, "hi": None,
                   "cobertura": _cobertura_json(cob.get(ini), n_esp * len(vs))}
            f = por_periodo.get(ini)
            if f is not None:
                lo = (f["lo"] / p).to_integral_value(ROUND_FLOOR) * p
                hi = (f["hi"] / p).to_integral_value(ROUND_FLOOR) * p
                per["lo"], per["hi"] = texto(lo), texto(hi)
                n = lo
                while n <= hi:
                    letras.setdefault(n, []).append(LETRAS_TPO[k])
                    n += p
                if k * PERIODO_TPO < 60:
                    ib.append((lo, hi))
            periodos.append(per)
            k += 1
        cuenta = {n: len(x) for n, x in letras.items()}
        poc, va = poc_de(cuenta), value_area(cuenta)
        orden = sorted(cuenta)
        tramos: list[list[Decimal]] = []
        for n in orden:
            if cuenta[n] == 1:
                if tramos and n - tramos[-1][-1] == p:
                    tramos[-1].append(n)
                else:
                    tramos.append([n])
        salida.append({
            "inicio": iso(s), "fin": iso(e), "corte": iso(corte), "en_curso": corte < e,
            "tpo": sum(cuenta.values()),
            "cobertura": _cobertura_json(_suma_coberturas([f for x, f in cob.items() if s <= x < e]),
                                         int((corte - s) // timedelta(minutes=1)) * len(vs)),
            "poc": texto(poc) if poc is not None else None,
            "value_area": {"val": texto(va[0]), "vah": texto(va[1]), "tpo": texto(va[2])} if va else None,
            "balance_inicial": {"lo": texto(min(x for x, _ in ib)), "hi": texto(max(y for _, y in ib))} if ib else None,
            "single_prints": [{"desde": texto(t[0]), "hasta": texto(t[-1]), "niveles": len(t),
                               "extremo": ("los dos" if t[0] == orden[0] and t[-1] == orden[-1] else
                                           "alto" if t[-1] == orden[-1] else "bajo" if t[0] == orden[0] else None)}
                              for t in tramos],
            "periodos": periodos,
            "niveles": [{"nivel": texto(n), "tpo": cuenta[n], "letras": "".join(letras[n])} for n in orden],
        })
    return {**_cabecera("TPO (perfil de mercado): por sesion, los periodos de 30 min que tocaron cada nivel", activo, p,
                        base, vs, None, a, b),
            "sesion": _sesion_publica(ses), "periodo_minutos": PERIODO_TPO, "letras": LETRAS_TPO, "regla": REGLA_TPO,
            **({"paso_auto": auto} if auto else {}), "tope_tpo": TOPE_CELDAS, "sesiones": salida}


def _redondea(x: Decimal, q: Decimal) -> str:
    return texto(x.quantize(q, rounding=ROUND_HALF_EVEN))


async def vwap(conn: Any, *, symbol: str, desde: str | None, hasta: str | None, marco: str, sesion: str | None,
               venues: str | None) -> dict[str, Any]:
    if marco not in MARCOS:
        raise Peticion(f"marco tiene que ser uno de {', '.join(MARCOS)}")
    minutos = MARCOS[marco]
    activo, a, b, ses, vs, inst, base, inicios, fines = await _ventana_de_sesiones(conn, symbol, desde, hasta, sesion,
                                                                                 venues, minutos)
    n_velas = (b - a) // timedelta(minutes=minutos)
    if n_velas > TOPE_VELAS:
        raise Peticion(f"{n_velas} velas pasan el tope de {TOPE_VELAS}: pide un marco mayor o un rango menor")
    q = base / 100
    ahora = _ahora()
    cerrado = _cerrado(ahora)
    async with _instantanea(conn):
        filas = await conn.fetch(VWAP_SQL.format(minutos=minutos), activo, vs, inst[0][0], b, inicios,
                                 fines) if inst else []
        cob = await _coberturas(conn, activo, vs, inst, min(b, cerrado), inicios, fines, 1440)
    por_sesion: dict[datetime, list] = {}
    for f in filas:
        por_sesion.setdefault(f["s"], []).append(f)
    salida = []
    with localcontext() as ctx:
        ctx.prec = 50
        for s, e in inst:
            corte = max(s, min(e, b, cerrado))
            filas_s = por_sesion.get(s, [])
            u_n: dict[Decimal, Decimal] = {}
            q_n: dict[Decimal, Decimal] = {}
            suma_u = suma_q = suma_p2 = Decimal(0)  # sum usd, sum base y sum usd_n^2 / base_n por nivel
            i, puntos = 0, []
            for k in range(-1, n_velas):
                limite = a + timedelta(minutes=minutos * (k + 1))
                while i < len(filas_s) and filas_s[i]["v"] < limite:
                    n, du, dq = filas_s[i]["nivel"], filas_s[i]["u"], filas_s[i]["q"]
                    if n in q_n:
                        suma_p2 -= u_n[n] * u_n[n] / q_n[n]
                    u_n[n], q_n[n] = u_n.get(n, Decimal(0)) + du, q_n.get(n, Decimal(0)) + dq
                    suma_p2 += u_n[n] * u_n[n] / q_n[n]
                    suma_u, suma_q = suma_u + du, suma_q + dq
                    i += 1
                inicio_vela = limite - timedelta(minutes=minutos)
                if k < 0 or not suma_q or limite <= s or inicio_vela >= min(e, b) or inicio_vela > ahora:
                    continue
                medio = suma_u / suma_q
                sigma = max(suma_p2 / suma_q - medio * medio, Decimal(0)).sqrt()
                puntos.append({"ts": iso(inicio_vela), "vwap": _redondea(medio, q), "sigma": _redondea(sigma, q),
                               "bandas": {str(k_): [_redondea(medio - k_ * sigma, q), _redondea(medio + k_ * sigma, q)]
                                          for k_ in BANDAS}})
            salida.append({"inicio": iso(s), "fin": iso(e), "corte": iso(corte), "en_curso": corte < e,
                           "cobertura": _cobertura_json(cob.get(s), int((corte - s) // timedelta(minutes=1)) * len(vs)),
                           "puntos": puntos})
    return {**_cabecera("VWAP de la sesion: por vela, el VWAP acumulado desde el inicio de la sesion y sus bandas",
                        activo, base, base, vs, None, a, b),
            "marco": marco, "sesion": _sesion_publica(ses),
            "regla": REGLA_VWAP + (REGLA_VWAP_VIVA if cerrado < b else ""), "bandas": list(BANDAS),
            "redondeo": texto(q), "sesiones": salida}


# =====================================================================================================================
# OF-5a (campana 146) · LOS INDICADORES y LA ORDEN AGREGADA. Solo se ANADE: nada de lo de OF-1..OF-4 cambia.
# Las series de 5 min las trae app/ingest.py de Coinalyze (su BTCUSDT_PERP.A es BINANCE; el OI de Bybit, su
# BTCUSDT.6, va aparte) y las liquidaciones sueltas el colector de scalp: aqui solo se leen y se ponen en la rejilla de
# la ventana del footprint. Lo que falta se dice (estado de cada cubo); un cubo sin dato nunca sale como cero.
# =====================================================================================================================
CADENCIA = timedelta(minutes=5)
# Un punto de 5 min que falta y cuyo intervalo acabo hace menos de esto es PENDIENTE, no hueco: en 140 el punto de las
# 14:30Z ya estaba escrito a las 14:35:18Z (latido ingest:metrics_5m, 2026-10-18; P1 de la campana 146).
ESPERA_PUNTO = timedelta(minutes=15)
TOPE_SUELTAS = 5000
COINALYZE = {activo: simbolo for simbolo, activo in WS_SYMBOL_MAP.items()}
# (clave, tabla, {lo que se sirve: columna}, la fuente que escribe la pantalla, unidad, como llega a un cubo mayor)
SERIES_5M = (
    ("oi_binance", "open_interest", {"oi": "oi_close"},
     "interes abierto · Binance (Coinalyze, cada 5 min)", "USD", "ultimo"),
    ("oi_bybit", "oi_bybit", {"oi": "oi_close"},
     "interes abierto · Bybit (Coinalyze, cada 5 min)", "USD", "ultimo"),
    ("funding", "funding_rate", {"funding": "fr_close"},
     "funding · Binance (Coinalyze, cada 5 min)", "% por periodo de funding", "ultimo"),
    ("funding_predicho", "predicted_funding_rate", {"funding": "pfr_close"},
     "funding predicho · Binance (Coinalyze, cada 5 min)", "% por periodo de funding", "ultimo"),
    ("largos_cortos", "long_short_ratio", {"largos": "long_pct", "cortos": "short_pct", "ratio": "ratio"},
     "largos/cortos · Binance (Coinalyze, cada 5 min)", "% de cuentas", "ultimo"),
    ("liquidaciones", "liquidations", {"largos": "long_liq", "cortos": "short_liq"},
     "liquidaciones · Binance (Coinalyze, cada 5 min)", "USD", "suma"),
)
COMO_CUBO = {"ultimo": "el valor de un cubo es el CIERRE de su ultimo punto de 5 min",
             "suma": "el valor de un cubo es la SUMA de sus puntos de 5 min"}
REGLA_CUBO = (
    "Los puntos de Coinalyze son de 5 min. Con velas de 1 min el cubo dura 5 min y con velas de 3 min dura 15 min. "
    "En ambos casos abarca 5 velas y se pinta como ESCALON. A partir de 5 min hay un cubo por vela. "
    "Estado de cada cubo: completo (todos sus puntos), en_curso (los que faltan "
    "aun no tocan: su intervalo acabo hace menos de 15 min), incompleto (falta alguno que ya tocaba), pendiente (ninguno, "
    "y aun no tocaba) y hueco (ninguno, y ya tocaba). Un hueco no vale cero: su valor es null."
)
# L41 (Z4-06): solo con velas de 1 y 3 min puede caer hasta DENTRO del ultimo cubo; la regla lo dice cuando pasa.
REGLA_CORTE = (
    " hasta cae dentro del ultimo cubo: sus puntos de 5 min que acaban despues de hasta no se usan y cuentan como "
    "pendientes."
)
REGLA_LIQ = (
    "Coinalyze no publica los cubos de 5 min SIN liquidaciones (medido en 140 el 2026-10-18: 120 de 288 cubos de BTC en "
    "24 h tienen fila, y ninguna con los dos ceros). Un cubo sin fila es un CERO solo si lo cubre el ultimo barrido de la "
    "ingesta (latido ingest:liquidations_history con estado ok y ese activo entre los pedidos y los respondidos, de "
    "source_start_ts a 5 min antes de source_cutoff_ts: los "
    "ultimos 5 min pueden no haber llegado aun); fuera, no se sabe: pendiente si acaba de cerrar, y si no, falta."
)
FUENTE_SUELTAS = "liquidaciones sueltas · binance y bybit perpetuos (colector propio: cada liquidacion)"
# DONDE SE EJECUTO cada liquidacion (campana 150, remate 1). `price` es la `p` de la orden forzada (limite en binance,
# quiebra en bybit), ~0.4 % mas alla del mercado: el operador midio 32-39 bps contra la cinta (2026-11-08). Por orden:
# la `ap` de binance (avg_price); si no, la impresion de la cinta del MISMO venue y del lado de la orden forzada (largo
# liquidado = VENTA), a <= 1 s, la mas cercana en tiempo entre las de usd >= la mitad de la liquidacion (si no hay,
# la mas cercana de ese venue y lado; empate en tiempo: la de usd mas parecido); si tampoco (ver CINTA_GUARDA),
# sin_dato y ejecucion null. Una consulta por ventana: un LATERAL por liquidacion sobre el indice parcial
# orderflow_cinta_liq_lado_ts_idx (symbol, venue, compra, ts) de sql/schema.sql. IND R2 (V-06): por (symbol, ts) cada
# sondeo leia las impresiones de los 9 venues en 2 s y descartaba ~92 %, y el orden convertia notional_usd a numeric y
# sacaba el epoch en cada fila; 24 h de BTC iban a 7.1 s en 140. El `venue IN (...)` literal es el predicado del indice
# (sin el, el planificador no puede usarlo) y la conversion va una vez por liquidacion (n, mitad): mismo orden, mismas
# filas. greatest(d, -d) ordena como abs(extract(epoch FROM d)) para intervalos de menos de un dia.
VENUE_CINTA_LIQ = {"binance": "binance_usdm", "bybit": "bybit_linear"}
VENTANA_EJECUCION = timedelta(seconds=1)
REGLA_EJECUCION = (
    "ejecucion: la ap (precio medio ejecutado) de binance; si no la hay, la impresion de la cinta del mismo venue "
    "(binance_usdm, bybit_linear) y del lado de la orden forzada (largo liquidado = venta) a <= 1 s: la mas cercana "
    "en tiempo de las de usd >= la mitad de la liquidacion, y si no hay, la mas cercana (empate: usd mas parecido); "
    "si tampoco, sin_dato. precio es la p de la orden (limite / quiebra), no donde se negocio."
)
# L41-R: la ventana es [desde, hasta) tambien para la impresion; la regla lo dice cuando el corte toca a alguna liquidacion.
REGLA_EJECUCION_CORTE = (
    " hasta queda a 1 s o menos de alguna de estas liquidaciones: su impresion se busca solo antes de hasta."
)
SUELTAS_SQL = """
SELECT l.ts, l.exchange, l.side, l.notional_usd, l.price, l.qty, l.avg_price,
       c.ts AS c_ts, c.venue AS c_venue, c.compra AS c_compra, c.precio AS c_precio, c.usd AS c_usd
  FROM (SELECT ts, exchange, side, notional_usd, price, qty, avg_price, event_id, notional_usd::numeric AS n,
               notional_usd::numeric / 2 AS mitad FROM liquidations_realtime
         WHERE symbol = $1 AND ts >= $2 AND ts < $3 ORDER BY ts DESC, exchange DESC, event_id DESC LIMIT $4) l
  LEFT JOIN LATERAL (
        SELECT k.ts, k.venue, k.compra, k.precio, k.usd FROM orderflow_cinta k
         WHERE l.avg_price IS NULL AND k.symbol = $5 AND k.venue IN ('binance_usdm', 'bybit_linear')
           AND k.venue = (CASE l.exchange WHEN 'binance' THEN $6 ELSE $7 END)
           AND k.compra = (l.side = 'short')
           AND k.ts >= l.ts - $8::interval AND k.ts <= l.ts + $8::interval AND k.ts < $3
         ORDER BY (k.usd >= l.mitad) DESC, greatest(k.ts - l.ts, l.ts - k.ts), abs(k.usd - l.n), k.id
         LIMIT 1) c ON true
 ORDER BY l.ts, l.exchange, l.event_id
"""


def _evento(f: Any) -> dict[str, Any]:
    e = {"ts": iso(f["ts"]), "exchange": f["exchange"], "lado": f["side"], "usd": texto(_decimal(f["notional_usd"])),
         "precio": texto(_decimal(f["price"])), "cantidad": texto(_decimal(f["qty"]))}
    if f["avg_price"] is not None:
        e.update(ejecucion=texto(_decimal(f["avg_price"])), ejecucion_fuente="ap")
    elif f["c_precio"] is not None:
        e.update(ejecucion=texto(f["c_precio"]), ejecucion_fuente="cinta",
                 ejecucion_impresion={"ts": iso(f["c_ts"]), "venue": f["c_venue"], "compra": f["c_compra"],
                                      "usd": texto(f["c_usd"])})
    else:
        e.update(ejecucion=None, ejecucion_fuente="sin_dato")
    return e


# la cascada M8 del estudio (app/anatomia.py), servida para que la pagina no lleve otra copia (campana 150)
REGLA_CASCADA = (
    f"cascada: >= {CASCADA_N} liquidaciones del mismo lado (binance y bybit juntos, cualquier tamano) en "
    f"{CASCADA_S:g} s"
)


def _ahora() -> datetime:
    return datetime.now(UTC)  # un solo reloj para las dos rutas: los tests lo plantan


def _decimal(x: Any) -> Decimal:
    return Decimal(str(x))  # la representacion mas corta del float de la base: exacta y repetible


async def _barrido_liquidaciones(conn: Any) -> dict[str, Any]:
    """El ultimo barrido de liquidaciones de la ingesta: [desde, hasta), su estado y los simbolos de los que certifica el
    silencio (metrics.barrido_de_liquidaciones). Quien lo usa pasa antes por barrido_del_simbolo."""
    fila = await conn.fetchrow(
        "SELECT updated_at, status, detail FROM pipeline_heartbeat WHERE service = 'ingest:liquidations_history'")
    if not fila:
        return {"estado": "sin_latido", "desde": None, "hasta": None}
    try:
        d = json.loads(fila["detail"] or "{}")
        a = datetime.fromtimestamp(int(d["source_start_ts"]), UTC)
        b = datetime.fromtimestamp(int(d["source_cutoff_ts"]), UTC)
    except (ValueError, KeyError, TypeError):
        return {"estado": f"{fila['status']} (sin ventana legible)", "desde": None, "hasta": None}
    leido = barrido_de_liquidaciones(fila)
    return {"estado": fila["status"], "desde": a, "hasta": b, "simbolos": leido[1] if leido else frozenset()}


def barrido_del_simbolo(barrido: dict[str, Any], simbolo: str) -> dict[str, Any]:
    """El barrido, visto por un simbolo: uno que acabo ok sin pedirlo, sin respuesta suya o sin decir de quien es no prueba
    nada de el, y sale sin ventana (REV-2: con un barrido de solo ETH, BTC servia ceros)."""
    if barrido["estado"] != "ok" or simbolo in barrido.get("simbolos", (simbolo,)):
        return barrido
    return {"estado": f"ok (no certifica {simbolo})", "desde": None, "hasta": None}


def _cubo(inicio: datetime, cubo: timedelta, por_ts: dict, columnas: dict, como: str, barrido: dict,
          ahora: datetime, hasta: datetime) -> dict[str, Any]:
    """Un cubo con sus puntos de 5 min acabados en `hasta` o antes; los de despues son pendientes: ni valor ni cero."""
    certificado = tramo_certificado(barrido) if como == "suma" else None
    puntos = [inicio + CADENCIA * k for k in range(cubo // CADENCIA)]
    presentes = [por_ts[p] for p in puntos if p in por_ts and p + CADENCIA <= hasta]
    ceros = faltan = pendientes = 0
    for p in puntos:
        if p + CADENCIA > hasta:
            pendientes += 1
        elif p in por_ts:
            continue
        elif certificado and certificado[0] <= p and p + CADENCIA <= certificado[1]:
            ceros += 1
        elif p + CADENCIA > ahora - ESPERA_PUNTO:
            pendientes += 1
        else:
            faltan += 1
    con_dato = len(presentes) + ceros
    if not con_dato:
        estado = "hueco" if faltan else "pendiente"
    else:
        estado = "incompleto" if faltan else "en_curso" if pendientes else "completo"
    valores = None
    if presentes and como == "ultimo":
        valores = {n: texto(_decimal(presentes[-1][n])) for n in columnas}
    elif con_dato and como == "suma":
        valores = {n: texto(sum((_decimal(f[n]) for f in presentes), Decimal(0))) for n in columnas}
    return {"ts": iso(inicio), "estado": estado, "puntos": len(presentes), "ceros": ceros, "faltan": faltan,
            "pendientes": pendientes, "valores": valores}


async def indicadores(conn: Any, *, symbol: str, desde: str | None, hasta: str | None,
                      marco: str) -> dict[str, Any]:
    activo = activo_de(symbol)
    if marco not in MARCOS:
        raise Peticion(f"marco tiene que ser uno de {', '.join(MARCOS)}")
    minutos = MARCOS[marco]
    a, b = instante(desde, "desde"), instante(hasta, "hasta")
    ventana(a, b, RANGO_MAXIMO, minutos)
    n_velas = (b - a) // timedelta(minutes=minutos)
    if n_velas > TOPE_VELAS:
        raise Peticion(f"{n_velas} velas pasan el tope de {TOPE_VELAS}: pide un marco mayor o un rango menor")
    cubo = timedelta(minutes=math.lcm(CADENCIA // timedelta(minutes=1), minutos))
    primero = a - (a - ORIGEN) % cubo  # el cubo que contiene `desde`
    inicios = [primero + cubo * k for k in range((b - primero + cubo - timedelta(microseconds=1)) // cubo)]
    ahora = _ahora()
    simbolo = COINALYZE[activo]
    async with _instantanea(conn):
        barrido = barrido_del_simbolo(await _barrido_liquidaciones(conn), simbolo)
        series = {}
        for clave, tabla, columnas, fuente, unidad, como in SERIES_5M:
            lista = ", ".join(f"{c} AS {n}" for n, c in columnas.items())
            filas = await conn.fetch(
                f"SELECT ts, {lista} FROM {tabla} WHERE symbol = $1 AND interval = '5min' AND ts >= $2 AND ts <= $3",
                simbolo, primero, b - CADENCIA)
            por_ts = {f["ts"]: f for f in filas}
            series[clave] = {"fuente": fuente, "tabla": tabla, "unidad": unidad, "como": COMO_CUBO[como],
                             "cubos": [_cubo(t, cubo, por_ts, columnas, como, barrido, ahora, b) for t in inicios]}
        retencion = timedelta(days=get_settings().LIQ_REALTIME_RETENTION_DAYS)
        borde = max(a, ahora - retencion)
        sueltas = []
        if borde < b:
            # el planificador estima ~10 k impresiones por ventana de 2 s (son ~600) y 140 compila la consulta con JIT:
            # ~1 s en vez de 77-125 ms (EXPLAIN ANALYZE en 140, BTC 4 h y 3 d, remate 1). Sin JIT en su transaccion.
            await conn.execute("SET LOCAL jit = off")
            sueltas = await conn.fetch(
                SUELTAS_SQL, simbolo, borde, b, TOPE_SUELTAS + 1, activo, VENUE_CINTA_LIQ["binance"],
                VENUE_CINTA_LIQ["bybit"], VENTANA_EJECUCION)
        huecos = await conn.fetch(  # el tope, de cada bolsa: con uno para las dos, una escondia los huecos de la otra (REV-2)
            """SELECT exchange, start_ts, end_ts, status, turno,
                      CASE WHEN recovery_metadata->>'method' IN ('liquidaciones_sucesos_perdidos', 'liquidaciones_perdidas_sin_importe')
                           THEN resolution_reason
                           ELSE evidence_type END AS evidence_type
                 FROM (SELECT *, row_number() OVER (PARTITION BY exchange ORDER BY start_ts, end_ts, id) AS turno FROM data_gap
                        WHERE feed = 'liquidations' AND symbol = $1 AND start_ts < $3 AND end_ts > $2) g
                WHERE turno <= $4 ORDER BY start_ts, exchange, turno""", simbolo, a, b, TOPE_HUECOS + 1)
    eventos = sueltas[-TOPE_SUELTAS:]
    cortadas = any(f["avg_price"] is None and f["ts"] + VENTANA_EJECUCION >= b for f in eventos)
    return {
        "que": "los indicadores de la ventana del footprint: las series de 5 min de Coinalyze y las liquidaciones "
               "sueltas", "symbol": activo, "simbolo_coinalyze": simbolo, "desde": iso(a), "hasta": iso(b),
        "marco": marco, "cadencia_minutos": 5, "cubo_minutos": cubo // timedelta(minutes=1),
        "regla": REGLA_CUBO + (REGLA_CORTE if inicios[-1] + cubo > b else ""),
        "liquidaciones_barrido": {"estado": barrido["estado"],
                                  "desde": iso(barrido["desde"]) if barrido["desde"] else None,
                                  "hasta": iso(barrido["hasta"]) if barrido["hasta"] else None, "regla": REGLA_LIQ},
        "series": series,
        "sueltas": {
            "fuente": FUENTE_SUELTAS, "retencion_h": retencion // timedelta(hours=1),
            "desde_dato": iso(min(borde, b)), "truncada": len(sueltas) > TOPE_SUELTAS,
            "regla_ejecucion": REGLA_EJECUCION + (REGLA_EJECUCION_CORTE if cortadas else ""),
            "eventos": [_evento(f) for f in eventos],
            "huecos": [{"exchange": f["exchange"], "desde": iso(f["start_ts"]), "hasta": iso(f["end_ts"]),
                        "evidencia": f["evidence_type"], "estado": f["status"]} for f in huecos if f["turno"] <= TOPE_HUECOS],
            **({"huecos_truncados": True} if any(f["turno"] > TOPE_HUECOS for f in huecos) else {}),
            "cascada": {"n": CASCADA_N, "s": CASCADA_S, "regla": REGLA_CASCADA},
        },
    }


# LA ORDEN AGREGADA (P2 de la campana 146, x1-tmp/c146/p2*). El instante de la cinta se guarda al milisegundo (0 de las
# operaciones de 1 h de los nueve venues con fraccion de ms) y, contra la verdad de suelo de la grabacion de OF-1
# (taker_order_id de coinbase, seq de bybit, starbase_timestamp de deribit), ninguna orden de verdad abarca mas de un
# milisegundo: juntar los milisegundos vecinos solo mezcla agresores distintos.
DEFINICION_ORDEN = (
    "una orden de mercado agregada son las operaciones del MISMO venue, el MISMO milisegundo y el MISMO lado del "
    "agresor; su tamano es la suma, y precio_min/precio_max el rango que barrio. En el mismo milisegundo pueden caer "
    "ordenes de agresores distintos, y salen juntas (no hay con que separarlas en la cinta)"
)
# El hasta servido va MARGEN_ORDENES por detras de ahora: con el, la cinta ya tiene todas las operaciones de lo servido
# (P2: el retraso de lo ultimo en la cinta de 140 tuvo p99 3.965 s en 180 muestras; x 2, redondeado). Asi una orden no
# sale partida entre dos peticiones y el vivo pide SOLO lo nuevo: (desde, hasta], y la siguiente desde ese hasta.
MARGEN_ORDENES = timedelta(seconds=8)
VENTANA_ORDENES = timedelta(minutes=60)
ORDENES_SQL = """
SELECT date_trunc('milliseconds', ts) AS ms, venue, compra, count(*)::int AS n, sum(base) AS base, sum(usd) AS usd,
       min(precio) AS pmin, max(precio) AS pmax
  FROM orderflow_cinta
 WHERE symbol = $1 AND venue = ANY($2::text[]) AND ts > $3 AND ts <= $4
 GROUP BY 1, 2, 3 HAVING sum(usd) >= $5
 ORDER BY 1 DESC, 2, 3
 LIMIT $6
"""


async def ordenes(conn: Any, *, symbol: str, venues: str | None, min_usd: str | None, desde: str | None,
                  hasta: str | None, limit: int) -> dict[str, Any]:
    activo, vs = activo_de(symbol), venues_de(venues)
    try:
        minimo = Decimal(min_usd or "0")
    except InvalidOperation as exc:
        raise Peticion(f"min_usd no es un numero: {min_usd!r}") from exc
    if not minimo.is_finite() or minimo < 0:
        raise Peticion("min_usd tiene que ser >= 0")
    cerrado = _ahora() - MARGEN_ORDENES
    cerrado = cerrado.replace(microsecond=cerrado.microsecond // 1000 * 1000)
    b = min(instante(hasta, "hasta"), cerrado) if hasta else cerrado
    a = instante(desde, "desde") if desde else b - VENTANA_ORDENES
    for nombre, t in (("desde", a), ("hasta", b)):
        if t.microsecond % 1000:
            raise Peticion(f"{nombre} tiene que caer en un milisegundo entero")
    if b - a > VENTANA_ORDENES:
        raise Peticion(f"la ventana de ordenes es de {VENTANA_ORDENES // timedelta(minutes=1)} min como mucho: "
                       "agregar mas cinta de una vez es caro; el vivo pide solo lo nuevo")
    filas = await conn.fetch(ORDENES_SQL, activo, vs, a, b, minimo, limit + 1) if b > a else []
    return {"que": "las ordenes de mercado agregadas de la cinta, la mas reciente primero", "definicion": DEFINICION_ORDEN,
            "symbol": activo, "venues": vs, "min_usd": texto(minimo), "desde": iso(a), "hasta": iso(max(a, b)),
            "margen_s": MARGEN_ORDENES // timedelta(seconds=1), "limit": limit, "truncada": len(filas) > limit,
            "retencion": RETENCION_CINTA,
            "ordenes": [{"ts": iso(f["ms"]), "venue": f["venue"], "agresor": "compra" if f["compra"] else "venta",
                         "operaciones": f["n"], "base": texto(f["base"]), "usd": texto(f["usd"]),
                         "precio_min": texto(f["pmin"]), "precio_max": texto(f["pmax"])} for f in filas[:limit]]}


# T41 PR-3a (fase 2) · LAS LECTURAS DE «ORDEN GRANDE» para la pantalla (Fable T41, C). Una orden grande es una orden M
# (DEFINICION_ORDEN) con usd >= U(activo, tipo, nivel) de orderflow_umbral (PR-2), el vigente en el momento de la orden
# (umbral_vigente). Cada dato lleva su EDAD y un ESTADO (revision-fase2-modelos.md:121-128): HECHO, CALIBRADA,
# SIN CALIBRAR o FALTA DATO. Solo leen.
HECHO, CALIBRADA, SIN_CALIBRAR, FALTA_DATO = "HECHO", "CALIBRADA", "SIN CALIBRAR", "FALTA DATO"
TIPOS = ("perp", "spot")
NIVELES_U = ("grande", "muy_grande")
LADOS = (("compra", True), ("venta", False))
VENUES_SPOT_CANON = tuple(v for v in MERCADOS if v in VENUES_SPOT)
PCT = Decimal("0.0001")
VENTANAS_AHORA = (1, 3, 5, 15, 60)  # minutos
TOPE_DIAS_TAMANOS = 30
TOPE_HORAS_SPOT = 168
FUENTE_CINTA = ("cinta: orderflow_cinta, que guarda hoy y ayer (UTC) y queda ~0,2 % por debajo de orderflow_minuto (no recupera los "
                "huecos que se reparan en los minutos)")
FUENTE_ORDEN = ("orderflow_orden: las ordenes M de la cinta por encima de su suelo, por hora cerrada; una hora vale si "
                "tiene marca (no perdida) en orderflow_orden_hecha. Fuente ultima: cinta")
FUENTE_TAMANO = ("orderflow_tamano: el histograma diario de ordenes M por escalon; un dia vale si tiene marca (no perdida) "
                 "en orderflow_tamano_hecha; se da por perdido el dia al que le falta demasiado volumen de un tipo o de un venue, o "
                 "que se quedo sin cinta, sin horas sumadas o sin velas. Fuente ultima: cinta")
REGLA_GRANDE = ("orden grande: orden M con usd >= U(activo, tipo, 'grande'); muy grande: usd >= U(activo, tipo, "
                "'muy_grande'). U es el usd de la fila de orderflow_umbral vigente en el momento de la orden "
                "(umbral_vigente); spot = " + ", ".join(VENUES_SPOT_CANON) + "; perp, los demas venues")
REGLA_DESGLOSE = ("perp y spot desglosan la compra y la venta de cada nivel. Cada orden cuenta en el tipo de su venue. "
                  f"Son spot {', '.join(VENUES_SPOT_CANON)} y los demas son perp. "
                  "En cada lado, perp + spot = el total de ese lado en n y USD.")
REGLA_PCT = ("pct_volumen: USD de las ordenes del lado / USD de TODA la cinta del mismo tipo en la ventana (los dos "
             "lados) x 100, a 4 decimales; null si la ventana no tiene volumen")
REGLA_ESCALON = ("escalon k: 2^(k/2) <= usd < 2^((k+1)/2); borde_usd = 2^(k/2) a 2 decimales (el U de orderflow_umbral "
                 "lo redondea al dolar). pct_volumen: USD del escalon / USD de su venue y lado x 100, a 4 decimales")
# REV-3: los U que rigieron en algun momento de [$4, $5), con el tramo en que lo hicieron: `desde` y `hasta` son los de
# umbral_vigente, no los nominales. El semanal rige desde que se calculo (`creada`, minutos despues del lunes 00:00Z) y
# hasta entonces sigue el anterior; el de arranque, desde su `desde`. Quien los filtraba por su vigencia nominal daba por
# umbral del lunes a las 00:02 uno que aun no existia.
UMBRALES_RANGO_SQL = """
WITH u AS (
SELECT *, CASE WHEN origen = 'arranque' THEN desde ELSE greatest(desde, creada) END AS rige
  FROM orderflow_umbral WHERE symbol = $1 AND tipo = ANY($2::text[]) AND nivel = ANY($3::text[]))
SELECT u.tipo, u.nivel, u.usd, u.escalon, u.rige AS desde, s.rige AS hasta, u.origen, u.dias, u.calibrada
  FROM u LEFT JOIN u s ON s.tipo = u.tipo AND s.nivel = u.nivel AND s.desde = u.hasta
 WHERE u.rige < $5 AND (s.rige IS NULL OR (s.rige > $4 AND s.rige > u.rige))
 ORDER BY u.tipo, u.nivel, u.desde
"""
# La ventana de m minutos son las ordenes con milisegundo en (hasta - m, hasta], como `ordenes`. La cinta se lee desde
# el borde de 60 min ENTERO (ts >= hasta - 60 min) para que el milisegundo del borde salga completo y el WHERE de fuera
# lo deje fuera; hasta es un milisegundo entero y su orden acaba antes de hasta + 1 ms.
# L41 (Z4-04): cada orden, con umbral_vigente en SU milisegundo; una ventana que cruza el lunes tiene dos U. Preguntarlo
# por cada orden de la hora (~209 mil en BTC, muestra del 12-14) costaria de mas: la pasada junta en `ms` y `usds` solo las
# que llegan al MENOR U que ha tenido su tipo (por debajo ninguna puede ser grande en ningun momento) y se juzgan esas.
AHORA_SQL = f"""
WITH o AS (
SELECT date_trunc('milliseconds', ts) AS ms, venue = ANY($3::text[]) AS spot, compra, sum(usd) AS usd
  FROM orderflow_cinta
 WHERE symbol = $1 AND ts >= $2::timestamptz - interval '{max(VENTANAS_AHORA)} minutes'
   AND ts < $2::timestamptz + interval '1 millisecond'
 GROUP BY 1, venue, 3)
, s AS (
SELECT min(usd) FILTER (WHERE tipo = 'perp') AS perp, min(usd) FILTER (WHERE tipo = 'spot') AS spot
  FROM orderflow_umbral WHERE symbol = $1), v AS (
SELECT m.m AS minutos, o.spot, o.compra, sum(o.usd) AS vol,
       array_agg(o.ms) FILTER (WHERE o.usd >= CASE WHEN o.spot THEN s.spot ELSE s.perp END) AS ms,
       array_agg(o.usd) FILTER (WHERE o.usd >= CASE WHEN o.spot THEN s.spot ELSE s.perp END) AS usds
  FROM o, s, unnest($4::int[]) AS m(m)
 WHERE o.ms > $2::timestamptz - make_interval(mins => m.m)
 GROUP BY 1, 2, 3)
SELECT v.minutos, v.spot, v.compra, v.vol, j.*
  FROM v, LATERAL (
SELECT count(*) FILTER (WHERE c.usd >= g.usd)::int AS ng, sum(c.usd) FILTER (WHERE c.usd >= g.usd) AS ug,
       count(*) FILTER (WHERE c.usd >= mg.usd)::int AS nmg, sum(c.usd) FILTER (WHERE c.usd >= mg.usd) AS umg
  FROM unnest(v.ms, v.usds) AS c(ms, usd)
  LEFT JOIN LATERAL umbral_vigente($1, CASE WHEN v.spot THEN 'spot' ELSE 'perp' END, 'grande', c.ms) g ON true
  LEFT JOIN LATERAL umbral_vigente($1, CASE WHEN v.spot THEN 'spot' ELSE 'perp' END, 'muy_grande', c.ms) mg ON true) j
"""
ULTIMO_CINTA_SQL = "SELECT max(ts) FROM orderflow_cinta WHERE symbol = $1 AND ts < $2::timestamptz + interval '1 millisecond'"
# L41 (Z4-05): solo las horas con marca (no perdida). Al retirar una marca (RESUMA_ORDEN_SQL de app/orderflow.py) las filas
# de su hora siguen ahi, sumadas con el suelo viejo, hasta que se rehace: esa hora sale en horas_sin_dato y no se suma.
# L41-R: las marcas van en UN valor (h: los tramos de horas con marca; sin ninguna, null y no se suma nada), no en un JOIN.
# Con el plan generico, desde la 6a llamada de una conexion, el JOIN volvia a leer las ordenes de toda la ventana por cada
# hora marcada. El CASE deja la pregunta de la hora para las ordenes que ya pasan su U, ~1 de cada 12 en BTC.
ZONA_SQL = f"""
SELECT floor(o.precio_medio / $4) * $4 AS n, o.compra, count(*)::int AS ops, sum(o.usd) AS usd,
       count(*) FILTER (WHERE o.venue <> ALL($5::text[]))::int AS n_perp,
       sum(o.usd) FILTER (WHERE o.venue <> ALL($5::text[])) AS usd_perp,
       count(*) FILTER (WHERE o.venue = ANY($5::text[]))::int AS n_spot,
       sum(o.usd) FILTER (WHERE o.venue = ANY($5::text[])) AS usd_spot
  FROM orderflow_orden o, LATERAL umbral_vigente(o.symbol, o.tipo, 'grande', o.ts) u
 WHERE o.symbol = $1 AND o.ts >= $2 AND o.ts < $3
   AND CASE WHEN o.usd >= u.usd THEN o.ts <@ (
       SELECT range_agg(tstzrange(h.ts, h.ts + interval '1 hour')) FROM orderflow_orden_hecha h
        WHERE h.symbol = $1 AND NOT h.perdida AND h.ts >= $2 AND h.ts < $3) END
 GROUP BY 1, 2 ORDER BY 1, 2
 LIMIT {2 * TOPE_NIVELES + 1}
"""
SPOT_SQL = """
SELECT date_bin(interval '1 hour', o.ts, timestamptz '2000-01-01 00:00:00+00') AS hora, o.venue, o.compra,
       count(*)::int AS n, sum(o.usd) AS usd
  FROM orderflow_orden o, LATERAL umbral_vigente(o.symbol, 'spot', 'grande', o.ts) u
 WHERE o.symbol = $1 AND o.tipo = 'spot' AND o.ts >= $2 AND o.ts < $3 AND o.usd >= u.usd
 GROUP BY 1, 2, 3
"""
# `ultima` es la ultima hora con marca que acaba en el corte $2 o antes, este o no en la ventana; null si nunca hubo ninguna.
MARCAS_ORDEN_SQL = """
SELECT min(ts) FILTER (WHERE NOT perdida) AS primera,
       max(ts) FILTER (WHERE NOT perdida AND ts <= $2::timestamptz - interval '1 hour') AS ultima,
       (SELECT max(d) FROM (SELECT min(CASE WHEN origen = 'arranque' THEN desde ELSE greatest(desde, creada) END) AS d
                              FROM orderflow_umbral WHERE symbol = $1 AND nivel = 'grande'
                             GROUP BY tipo) x) AS umbral_desde
  FROM orderflow_orden_hecha WHERE symbol = $1
"""
HORAS_ORDEN_SQL = """
SELECT h.ts AS hora, d.perdida, d.falta
  FROM generate_series($2::timestamptz, $3::timestamptz - interval '1 hour', interval '1 hour') AS h(ts)
  LEFT JOIN orderflow_orden_hecha d ON d.symbol = $1 AND d.ts = h.ts
 ORDER BY 1
"""
DIAS_ORDEN_SQL = """
SELECT count(*)::int FROM (SELECT 1 FROM orderflow_orden_hecha WHERE symbol = $1 AND NOT perdida
                            GROUP BY date_bin(interval '1 day', ts, timestamptz '2000-01-01 00:00:00+00')
                           HAVING count(*) = 24) d
"""
TAMANOS_SQL = """
SELECT venue, compra, escalon, sum(n)::bigint AS n, sum(usd) AS usd
  FROM orderflow_tamano WHERE symbol = $1 AND dia >= $2 AND dia < $3
 GROUP BY 1, 2, 3
"""
DIAS_TAMANO_SQL = """
SELECT d::date AS dia, h.perdida
  FROM generate_series($2::date, $3::date - 1, interval '1 day') AS d
  LEFT JOIN orderflow_tamano_hecha h ON h.symbol = $1 AND h.dia = d::date
 ORDER BY 1
"""


def _umbral_json(f: Any, corte: datetime | None = None) -> dict[str, Any]:
    """Una fila de UMBRALES_RANGO_SQL: el U y el tramo en que rigio. Con `corte` (las lecturas de una ventana pedida), su fin
    no pasa de el: en el corte no se sabia cual venia detras. El que rige en el corte acaba en el corte."""
    fin = f["hasta"] if corte is None else min(f["hasta"] or corte, corte)
    return {"usd": texto(f["usd"]), "escalon": f["escalon"], "desde": iso(f["desde"]),
            "hasta": iso(fin) if fin else None, "origen": f["origen"], "dias": f["dias"],
            "calibrada": f["calibrada"], "estado": CALIBRADA if f["calibrada"] else SIN_CALIBRAR}


def _estado_umbrales(filas: list[Any]) -> str:
    if not filas:
        return FALTA_DATO
    return CALIBRADA if all(f["calibrada"] for f in filas) else SIN_CALIBRAR


def _miles(x: Decimal) -> str:
    return f"{x:,.0f}".replace(",", ".")


def _varios_umbrales(usados: list[Any]) -> str:
    """CAP-10 · detras de la regla: que U cambio dentro de lo que se sirve, cuando y a cuanto. Vacio si no cambio ninguno."""
    por: dict[tuple[str, str], list[Any]] = {}
    for f in usados:
        por.setdefault((f["tipo"], f["nivel"]), []).append(f)
    cambios = [f"{t} {n.replace('_', ' ')}: {_miles(x['usd'])} USD hasta el {y['desde'].astimezone(UTC):%Y-%m-%d %H:%M} UTC y "
               f"{_miles(y['usd'])} desde entonces"
               for (t, n), filas in por.items() for x, y in zip(filas, filas[1:], strict=False) if x["usd"] != y["usd"]]
    return (". El umbral cambio dentro de este rango (" + "; ".join(cambios) + "): lo de antes y lo de despues no se compara ni "
            "se suma como una sola medida") if cambios else ""


CORTO_MIN = Decimal("0.005")  # los dias enteros de la muestra (2026-12-11 y 12) se quedan hasta un 0,4 % por debajo


def _dias_cortos(cuadre: list[Any], sumados: list[date]) -> str:
    """CAP-10 · detras de la fuente: los dias sumados cuyo histograma no tiene lo que orderflow_minuto."""
    por: dict[date, list[str]] = {}
    for f in cuadre:
        if f["dia"] in sumados and f["minuto"] - f["histograma"] >= CORTO_MIN * f["minuto"] > 0:
            falta = _redondea((f["minuto"] - f["histograma"]) * 100 / f["minuto"], Decimal("0.1")).replace(".", ",")
            por.setdefault(f["dia"], []).append(f"{falta} % de {'spot' if f['spot'] else 'perp'}")
    return (". Dias cortos: " + "; ".join(f"al {d.isoformat()} le falta el {' y el '.join(x)}" for d, x in sorted(por.items()))
            + " de los USD de orderflow_minuto: lo que se repuso de un hueco esta en los minutos y no en la cinta") if por else ""


async def _vigentes(conn: Any, activo: str, momento: datetime) -> dict[tuple[str, str], Any]:
    filas = await conn.fetch(UMBRALES_RANGO_SQL, activo, list(TIPOS), list(NIVELES_U), momento,
                             momento + timedelta(microseconds=1))
    return {(f["tipo"], f["nivel"]): f for f in filas}


def _pct(x: Decimal, total: Decimal) -> str | None:
    return _redondea(x * 100 / total, PCT) if total else None


def _edad(ahora: datetime, fin: datetime | None) -> float | None:
    return None if fin is None else round((ahora - fin).total_seconds(), 3)


def _n_usd(n: int, usd: Decimal) -> dict[str, Any]:
    return {"n": n, "usd": texto(usd)}


async def grandes_ahora(conn: Any, *, symbol: str) -> dict[str, Any]:
    """C1 · la barra «Ahora»: ordenes grandes y muy grandes en VENTANAS_AHORA hasta (ahora - MARGEN_ORDENES), cada una con
    el U de su momento. `umbrales` son los vigentes en hasta; estado.umbral, el de todos los que rigen en la hora."""
    activo, ahora = activo_de(symbol), _ahora()
    b = ahora - MARGEN_ORDENES
    b = b.replace(microsecond=b.microsecond // 1000 * 1000)
    ms = timedelta(milliseconds=1)
    async with _instantanea(conn):
        u = await _vigentes(conn, activo, b)
        usados = await conn.fetch(UMBRALES_RANGO_SQL, activo, list(TIPOS), list(NIVELES_U),
                                  b - timedelta(minutes=max(VENTANAS_AHORA)) + ms, b + ms)
        filas = await conn.fetch(AHORA_SQL, activo, b, list(VENUES_SPOT_CANON), list(VENTANAS_AHORA))
        ultimo = await conn.fetchval(ULTIMO_CINTA_SQL, activo, b)
    u_desde: dict[tuple[str, str], datetime] = {}
    for f in usados:  # por vigencia: la primera de cada tipo y nivel es la que ya regia, si habia, al empezar la hora
        u_desde.setdefault((f["tipo"], f["nivel"]), f["desde"])
    por = {(f["minutos"], "spot" if f["spot"] else "perp", f["compra"]): f for f in filas}
    ventanas = []
    for m in VENTANAS_AHORA:
        bloque: dict[str, Any] = {"minutos": m, "desde": iso(b - timedelta(minutes=m)), "hasta": iso(b)}
        sin_cinta = ultimo is None or ultimo <= b - timedelta(minutes=m)  # CAP-9: BTC, ETH y SOL no pasan un minuto sin operar
        for t in TIPOS:
            vol = {lado: por[m, t, c]["vol"] if (m, t, c) in por else Decimal(0) for lado, c in LADOS}
            total = vol["compra"] + vol["venta"]
            de_tipo: dict[str, Any] = {"volumen_usd": {k: None if sin_cinta else texto(v) for k, v in {**vol, "total": total}.items()}}
            for nivel, cn, cu in (("grande", "ng", "ug"), ("muy_grande", "nmg", "umg")):
                if (t, nivel) not in u:
                    de_tipo[nivel] = {"estado": FALTA_DATO, "por_que": "no hay U vigente para este tipo y nivel"}
                    continue
                if sin_cinta:
                    de_tipo[nivel] = {"estado": FALTA_DATO, "por_que": "la cinta no tiene ni una operacion en la ventana: no se estaba "
                                                                       "escuchando, y no saber no es 0"}
                    continue
                if u_desde[t, nivel] > b - timedelta(minutes=m) + ms:  # sin U no se sabe si una orden es grande: no es 0
                    de_tipo[nivel] = {"estado": FALTA_DATO, "por_que": "la ventana empieza antes del primer U de este tipo "
                                                                       "y nivel"}
                    continue
                cuenta = {lado: (por[m, t, c][cn], por[m, t, c][cu] or Decimal(0)) if (m, t, c) in por
                          else (0, Decimal(0)) for lado, c in LADOS}
                cuenta["total"] = (sum(x[0] for x in cuenta.values()), sum((x[1] for x in cuenta.values()), Decimal(0)))
                de_tipo[nivel] = {"estado": HECHO, **{lado: {**_n_usd(n, usd), "pct_volumen": _pct(usd, total)}
                                                      for lado, (n, usd) in cuenta.items()}}
            bloque[t] = de_tipo
        ventanas.append(bloque)
    return {"que": "ordenes grandes de la cinta en los ultimos 1, 3, 5, 15 y 60 min, por tipo y lado",
            "definicion": DEFINICION_ORDEN, "regla": REGLA_GRANDE + _varios_umbrales(usados), "regla_pct": REGLA_PCT, "fuente": FUENTE_CINTA,
            "symbol": activo, "hasta": iso(b), "margen_s": MARGEN_ORDENES // timedelta(seconds=1),
            "ventana": "ordenes con milisegundo en (hasta - minutos, hasta]",
            "ultimo_dato": iso(ultimo) if ultimo else None, "edad_s": _edad(ahora, ultimo),
            "estado": {"conteos": HECHO if ultimo and ultimo > b - timedelta(minutes=min(VENTANAS_AHORA)) else FALTA_DATO, "umbral": _estado_umbrales(usados)},
            "umbrales": {t: {n: _umbral_json(u[t, n]) if (t, n) in u else None for n in NIVELES_U} for t in TIPOS},
            "ventanas": ventanas}


def _huecos(horas: list[Any]) -> list[dict[str, str]]:
    return [{"hora": iso(f["hora"]), "motivo": "perdida" if f["perdida"] else "sin marca"}
            for f in horas if f["perdida"] is not False]


REGLA_A_MEDIAS = ("horas que se suman y a las que les faltan las ordenes de una parte de sus minutos, repuestos cuando aun no las traian: "
                  "falta_pct es esa parte del volumen de la hora, y sus conteos son de lo demas. sin_medir: horas sumadas a las que nadie se lo "
                  "ha mirado; no quiere decir que esten enteras")


def _a_medias(horas: list[tuple[datetime, bool | None, Decimal | None]]) -> dict[str, Any]:
    """CAB-2 (CAP6-N11): (hora, perdida, falta) de las marcas de la ventana. Solo cuentan las que se suman."""
    sumadas = [(h, falta) for h, perdida, falta in horas if perdida is False]
    return {"regla": REGLA_A_MEDIAS, "sin_medir": sum(falta is None for _, falta in sumadas),
            "horas": [{"hora": iso(h), "falta_pct": _redondea(falta * 100, PCT)} for h, falta in sumadas if falta is not None]}


def _lados_zona() -> dict[str, Any]:
    return {lado: _n_usd(0, Decimal(0)) for lado, _ in LADOS}


POR_QUE_SIN_ORDEN = ("antes de la primera hora con marca de orderflow_orden o del primer U: la orden M no se puede "
                     f"rehacer mas alla de lo que guarda la cinta ({CINTA_GUARDA})")


async def grandes_zona(conn: Any, *, symbol: str, desde: str | None, hasta: str | None,
                       paso: str | None) -> dict[str, Any]:
    """C2 · la barra «Zona»: USD y n de ordenes grandes por nivel de precio, compra y venta, con el U de su momento."""
    activo, ahora = activo_de(symbol), _ahora()
    a, b = instante(desde, "desde"), instante(hasta, "hasta")
    ventana(a, b, RANGO_MAXIMO, 60)
    base = (await pasos(conn))[activo]
    p = paso_de(paso, base)
    async with _instantanea(conn):
        marcas = await conn.fetchrow(MARCAS_ORDEN_SQL, activo, b)
        primera, umbral_desde = marcas["primera"], marcas["umbral_desde"]
        dato_desde = max(primera, umbral_desde) if primera and umbral_desde else None
        falta = []
        if dato_desde is None or a < dato_desde:
            fin = b if dato_desde is None else min(b, dato_desde)
            falta.append({"desde": iso(a), "hasta": iso(fin), "estado": FALTA_DATO,
                          "por_que": POR_QUE_SIN_ORDEN})
        c = a if dato_desde is None or a >= dato_desde else min(b, dato_desde)
        horas_ = await conn.fetch(HORAS_ORDEN_SQL, activo, c, b) if dato_desde and c < b else []
        filas = await conn.fetch(ZONA_SQL, activo, a, b, p, list(VENUES_SPOT_CANON))
        usados = await conn.fetch(UMBRALES_RANGO_SQL, activo, list(TIPOS), ["grande"], a, b)
    niveles: dict[Decimal, dict[str, Any]] = {}
    for f in filas:
        if f["n"] not in niveles:
            niveles[f["n"]] = {**_lados_zona(), **{t: _lados_zona() for t in TIPOS}}
        nivel = niveles[f["n"]]
        lado = "compra" if f["compra"] else "venta"
        nivel[lado] = _n_usd(f["ops"], f["usd"])
        for t in TIPOS:
            nivel[t][lado] = _n_usd(f[f"n_{t}"], f[f"usd_{t}"] or Decimal(0))
    if len(niveles) > TOPE_NIVELES or len(filas) > 2 * TOPE_NIVELES:
        raise Peticion(f"mas de {TOPE_NIVELES} niveles: pide un paso mayor o un rango menor")
    ultima = marcas["ultima"]  # SLCR-N3: aunque sea de antes de la ventana, su edad se dice (y crece); la hora, solo la de dentro
    return {"que": "ordenes grandes ejecutadas por nivel de precio, compra y venta por separado",
            "regla_desglose": REGLA_DESGLOSE,
            "definicion": DEFINICION_ORDEN, "regla": REGLA_GRANDE + _varios_umbrales(usados), "regla_nivel": NIVEL, "fuente": FUENTE_ORDEN,
            "symbol": activo, "desde": iso(a), "hasta": iso(b), "paso": texto(p), "paso_base": texto(base),
            "precio": "precio_medio de la orden (usd / base)",
            "dato_desde": iso(dato_desde) if dato_desde else None, "falta_dato": falta, "horas_sin_dato": _huecos(horas_),
            "horas_a_medias": _a_medias([tuple(f) for f in horas_]),
            "ultima_hora": iso(ultima) if ultima and ultima >= a else None, "edad_s": _edad(ahora, ultima + HORA if ultima else None),
            "estado": {"conteos": HECHO, "umbral": _estado_umbrales(usados)},
            "umbrales": [{"tipo": f["tipo"], **_umbral_json(f, b)} for f in usados], "tope_niveles": TOPE_NIVELES,
            "niveles": [{"nivel": texto(n), **lados} for n, lados in sorted(niveles.items())]}


async def tamanos(conn: Any, *, symbol: str, dias: int) -> dict[str, Any]:
    """C3 · la matriz de cinta: orderflow_tamano de los ultimos `dias` dias UTC cerrados por (venue, lado, escalon)."""
    activo, ahora = activo_de(symbol), _ahora()
    if not 1 <= dias <= TOPE_DIAS_TAMANOS:
        raise Peticion(f"dias tiene que ir de 1 a {TOPE_DIAS_TAMANOS}")
    hoy = ahora.date()
    a = hoy - timedelta(days=dias)
    async with _instantanea(conn):
        marcas = await conn.fetch(DIAS_TAMANO_SQL, activo, a, hoy)
        sumados = [f["dia"] for f in marcas if f["perdida"] is False]
        filas = await conn.fetch(TAMANOS_SQL, activo, a, hoy)
        cuadre = await conn.fetch(CUADRE_TAMANO_SQL, activo, a, hoy, list(VENUES_SPOT_CANON))
        u = await _vigentes(conn, activo, ahora)
    vol: dict[tuple[str, bool], Decimal] = {}
    for f in filas:
        vol[f["venue"], f["compra"]] = vol.get((f["venue"], f["compra"]), Decimal(0)) + f["usd"]
    orden = list(MERCADOS)
    matriz = []
    for f in sorted(filas, key=lambda f: (orden.index(f["venue"]), not f["compra"], f["escalon"])):
        t = "spot" if f["venue"] in VENUES_SPOT else "perp"
        k = f["escalon"]
        matriz.append({"venue": f["venue"], "tipo": t, "lado": "compra" if f["compra"] else "venta", "escalon": k,
                       "borde_usd": _redondea(Decimal(2 ** (k / 2)), Decimal("0.01")), "n": f["n"],
                       "usd": texto(f["usd"]), "pct_volumen": _pct(f["usd"], vol[f["venue"], f["compra"]]),
                       "umbral": next((n for n in NIVELES_U if (t, n) in u and u[t, n]["escalon"] == k), None)})
    ultimo = max(sumados, default=None)
    fin = datetime(ultimo.year, ultimo.month, ultimo.day, tzinfo=UTC) + timedelta(days=1) if ultimo else None
    return {"que": "la matriz de tamanos de orden M por venue, lado y escalon", "definicion": DEFINICION_ORDEN,
            "regla": REGLA_ESCALON, "fuente": FUENTE_TAMANO + _dias_cortos(cuadre, sumados), "symbol": activo, "dias": dias,
            "desde": a.isoformat(), "hasta": hoy.isoformat(), "dias_sumados": len(sumados),
            "dias_sin_dato": [{"dia": f["dia"].isoformat(), "motivo": "perdido" if f["perdida"] else "sin marca"}
                              for f in marcas if f["perdida"] is not False],
            "ultimo_dia": ultimo.isoformat() if ultimo else None, "edad_s": _edad(ahora, fin),
            "estado": HECHO,
            "umbrales": {t: {n: _umbral_json(u[t, n]) if (t, n) in u else None for n in NIVELES_U} for t in TIPOS},
            "volumen_usd": [{"venue": v, "lado": "compra" if c else "venta", "usd": texto(x)}
                            for (v, c), x in sorted(vol.items(), key=lambda i: (orden.index(i[0][0]), not i[0][1]))],
            "matriz": matriz}


async def grandes_spot(conn: Any, *, symbol: str, horas: int) -> dict[str, Any]:
    """C4 · la tabla spot: n y USD de ordenes >= U spot por hora cerrada y venue spot, compra y venta."""
    activo, ahora = activo_de(symbol), _ahora()
    if not 1 <= horas <= TOPE_HORAS_SPOT:
        raise Peticion(f"horas tiene que ir de 1 a {TOPE_HORAS_SPOT}")
    b = ahora.replace(minute=0, second=0, microsecond=0)
    a = b - horas * HORA
    async with _instantanea(conn):
        marcas = await conn.fetch(HORAS_ORDEN_SQL, activo, a, b)
        filas = await conn.fetch(SPOT_SQL, activo, a, b)
        por = {(f["hora"], f["venue"], f["compra"]): f for f in filas}
        usados = await conn.fetch(UMBRALES_RANGO_SQL, activo, ["spot"], ["grande"], a, b)
        n_dias = await conn.fetchval(DIAS_ORDEN_SQL, activo)
    tabla = []
    for m in marcas:
        if m["perdida"] is not False:
            continue
        h = m["hora"]
        tabla.append({"hora": iso(h), "venues": [
            {"venue": v, **{lado: _n_usd(por[h, v, c]["n"], por[h, v, c]["usd"]) if (h, v, c) in por
                            else _n_usd(0, Decimal(0)) for lado, c in LADOS}} for v in VENUES_SPOT_CANON]})
    ultima = max((m["hora"] for m in marcas if m["perdida"] is False), default=None)
    return {"que": "ordenes grandes de spot por hora cerrada y venue, compra y venta", "definicion": DEFINICION_ORDEN,
            "regla": REGLA_GRANDE + ". Una hora sale solo si tiene marca: sin marca va en horas_sin_dato y no se "
                     "rellena con ceros; un 0 en una hora con marca es que la cinta de ese venue no tuvo ninguna "
                     "(un venue caido tambien da 0: eso lo dice /api/orderflow/cobertura)" + _varios_umbrales(usados),
            "fuente": FUENTE_ORDEN, "symbol": activo, "horas": horas, "desde": iso(a), "hasta": iso(b),
            "venues": list(VENUES_SPOT_CANON), "horas_sin_dato": _huecos(marcas),
            "horas_a_medias": _a_medias([tuple(f) for f in marcas]),
            "ultima_hora": iso(ultima) if ultima else None, "edad_s": _edad(ahora, ultima + HORA if ultima else None),
            "estado": {"conteos": HECHO, "umbral": _estado_umbrales(usados)},
            "umbrales": [_umbral_json(f) for f in usados],
            "etiqueta_fuerte": {"estado": SIN_CALIBRAR, "n_dias": n_dias,
                                "por_que": "«fuerte» no tiene calibracion (Fable T41 C: NO MEDIDO, INFERIDO inestable); "
                                           "se ensenan n, dias y U, sin color. n_dias = dias UTC con sus 24 horas "
                                           "con marca en orderflow_orden_hecha"},
            "filas": tabla}


# T41 PR-3b · LA CAPA «ORDENES GRANDES» DEL FOOTPRINT (Fable T41 C, fila «Capas del footprint»): por (vela, nivel), n y
# USD de las ordenes M >= U grande de su momento, compra y venta, y cuantas de ellas llegan a U muy grande. Mismas
# reglas de ventana, marco, paso (auto incluido: _paso_resuelto) y venues que footprint, para pintarla celda a celda.
# Las horas con marca salen de orderflow_orden; las que no la tienen y estan en la cinta (la hora abierta y las que el
# escritor aun no sumo, ~1 h), de agrupar la cinta como SUMA_ORDEN_SQL (app/orderflow.py) hasta ahora - MARGEN_ORDENES.
# Las dos fuentes se parten en bordes de hora: una orden cae en la hora de su milisegundo y solo en una.
REGLA_CAPA = (REGLA_GRANDE + ". Por (vela, nivel): vela = date_bin(marco) del milisegundo de la orden; nivel = NIVEL "
              "aplicado al precio_medio de la orden (usd / base): una orden que barre varios niveles cae ENTERA en el de "
              "su precio medio. compra y venta por separado (lado del agresor); muy_grande = las de ellas con usd >= U "
              "muy_grande. Una vela con algun tramo sin dato va con estado FALTA DATO (lo que si tiene dato, se cuenta)")
FUENTE_CAPA = (FUENTE_ORDEN + ". Las horas sin marca dentro de la cinta (desde su primera hora entera) salen de "
               "agrupar la cinta igual, hasta ahora - margen_s; " + FUENTE_CINTA)
SIN_U = "antes del primer U de orderflow_umbral"
PERDIDA = "hora perdida: la cinta no llego a dar todas sus ordenes a orderflow_orden"
FUERA = "hora sin marca en orderflow_orden_hecha y fuera de la cinta"
EN_CURSO = "despues de ahora - margen_s: la cinta aun puede recibir operaciones de ese tramo"
MARCAS_CAPA_SQL = "SELECT ts, perdida, falta FROM orderflow_orden_hecha WHERE symbol = $1 AND ts >= $2 AND ts < $3"
# La primera hora ENTERA de la cinta del activo, como PRIMERA_ORDEN de app/orderflow.py.
CINTA_DESDE_SQL = f"""
SELECT date_bin(interval '1 hour', min(ts) - interval '1 microsecond', '{ORIGEN.isoformat()}'::timestamptz)
       + interval '1 hour'
  FROM orderflow_cinta WHERE symbol = $1
"""
ULTIMO_CAPA_SQL = "SELECT max(ts) FROM orderflow_cinta WHERE symbol = $1 AND venue = ANY($2::text[]) AND ts < $3"
# $3 el tipo de cada venue de $2; $4 el menor U grande que rigio en el rango (la cinta solo pasa los grupos que pueden llegar);
# $5 el paso. El agrupado de la cinta es el de SUMA_ORDEN_SQL: mismo milisegundo, mismo precio_medio. El tipo se pone
# DESPUES del HAVING (a los pocos grupos que pasan): un join por fila costaba ~10 % del agrupado (P de PR-3b).
CAPA_SQL = """
WITH o AS (
SELECT ts, tipo, compra, usd, precio_medio FROM orderflow_orden
 WHERE symbol = $1 AND venue = ANY($2::text[]) AND ({orden})
 UNION ALL
SELECT ms, ($3::text[])[array_position($2::text[], venue)], compra, usd, usd / base
  FROM (SELECT date_bin(interval '1 millisecond', ts, '{origen}'::timestamptz) AS ms, venue, compra, sum(usd) AS usd,
               sum(base) AS base
          FROM orderflow_cinta
         WHERE symbol = $1 AND venue = ANY($2::text[]) AND ({cinta})
         GROUP BY 1, 2, 3 HAVING sum(usd) >= $4::numeric) AS c)
SELECT {vela} AS vela, floor(o.precio_medio / $5) * $5 AS n, o.compra, count(*)::int AS ng, sum(o.usd) AS ug,
       count(*) FILTER (WHERE o.usd >= mg.usd)::int AS nmg,
       coalesce(sum(o.usd) FILTER (WHERE o.usd >= mg.usd), 0) AS umg
  FROM o JOIN LATERAL umbral_vigente($1, o.tipo, 'grande', o.ts) g ON o.usd >= g.usd
  LEFT JOIN LATERAL umbral_vigente($1, o.tipo, 'muy_grande', o.ts) mg ON true
 GROUP BY 1, 2, 3 ORDER BY 1, 2, 3
 LIMIT {tope}
"""


def _fuentes(a: datetime, b: datetime, marcas: dict[datetime, bool], cinta_desde: datetime | None,
             cerrado: datetime, umbral_desde: datetime | None) -> list[list[Any]]:
    """[desde, hasta, fuente] que cubren [a, b) en orden: 'orden' (hora con marca), 'cinta' (hora sin marca desde la
    primera hora entera de la cinta y antes de `cerrado`) o el motivo de FALTA DATO. Contiguos iguales, juntos."""
    trozos: list[list[Any]] = []

    def pon(x: datetime, y: datetime, fuente: str) -> None:
        if x >= y:
            return
        if trozos and trozos[-1][1] == x and trozos[-1][2] == fuente:
            trozos[-1][1] = y
        else:
            trozos.append([x, y, fuente])

    h = a - (a - ORIGEN) % HORA
    while h < b:
        x, y = max(a, h), min(b, h + HORA)
        u = y if umbral_desde is None else min(max(x, umbral_desde), y)
        pon(x, u, SIN_U)
        marca = marcas.get(h)
        if marca is False:
            pon(u, y, "orden")
        elif marca is None and cinta_desde is not None and h >= cinta_desde:
            c = min(max(u, cerrado), y)
            pon(u, c, "cinta")
            pon(c, y, EN_CURSO)
        else:
            pon(u, y, PERDIDA if marca else FUERA)
        h += HORA
    return trozos


def _condicion_ts(trozos: list[list[Any]], args: list[Any]) -> str:
    conds = []
    for x, y, _ in trozos:
        i = len(args) + 1
        conds.append(f"(ts >= ${i} AND ts < ${i + 1})")
        args += [x, y]
    return " OR ".join(conds) or "false"


def _lado_capa(f: Any | None) -> dict[str, Any]:
    if f is None:
        return {**_n_usd(0, Decimal(0)), "muy_grande": _n_usd(0, Decimal(0))}
    return {**_n_usd(f["ng"], f["ug"]), "muy_grande": _n_usd(f["nmg"], f["umg"])}


async def grandes_capa(conn: Any, *, symbol: str, desde: str | None, hasta: str | None, marco: str,
                       paso: str | None, venues: str | None) -> dict[str, Any]:
    """PR-3b · la capa «ordenes grandes» del footprint: por (vela, nivel) n y USD de ordenes >= U grande de su momento,
    compra y venta, y las muy grandes; de orderflow_orden y, en las horas sin marca, de la cinta."""
    activo, ahora = activo_de(symbol), _ahora()
    minutos, a, b, n_velas = _velas_de(marco, desde, hasta)
    base = (await pasos(conn))[activo]
    p, vs = paso_de(None if paso == "auto" else paso, base), venues_de(venues)
    tipos = ["spot" if v in VENUES_SPOT else "perp" for v in vs]
    cerrado = ahora - MARGEN_ORDENES
    cerrado = cerrado.replace(microsecond=cerrado.microsecond // 1000 * 1000)
    async with _instantanea(conn):
        p, auto, _, _ = await _paso_resuelto(conn, activo, vs, a, b, minutos, paso, p, base)
        await conn.execute(f"SET LOCAL work_mem = '{TRABAJO_HORAS}'")  # el agrupado de la cinta, en memoria
        marcas_activo = await conn.fetchrow(MARCAS_ORDEN_SQL, activo, b)
        marcadas = await conn.fetch(MARCAS_CAPA_SQL, activo, a - (a - ORIGEN) % HORA, b)
        marcas = {f["ts"]: f["perdida"] for f in marcadas}
        cinta_desde = await conn.fetchval(CINTA_DESDE_SQL, activo)
        trozos = _fuentes(a, b, marcas, cinta_desde, cerrado, marcas_activo["umbral_desde"])
        usados = await conn.fetch(UMBRALES_RANGO_SQL, activo, sorted(set(tipos)), list(NIVELES_U), a, b)
        suelo = min((f["usd"] for f in usados if f["nivel"] == "grande"), default=None)
        args: list[Any] = [activo, vs, tipos, suelo, p]
        de_orden = _condicion_ts([t for t in trozos if t[2] == "orden"], args)
        de_cinta = _condicion_ts([t for t in trozos if t[2] == "cinta"], args)
        filas = []
        if de_orden != "false" or de_cinta != "false":
            filas = await conn.fetch(CAPA_SQL.format(orden=de_orden, cinta=de_cinta, origen=ORIGEN.isoformat(),
                                                     vela=_vela(minutos), tope=2 * TOPE_CELDAS + 1), *args)
        con_dato = [t for t in trozos if t[2] in ("orden", "cinta")]
        ultimo = None
        if con_dato:
            ultimo = (await conn.fetchval(ULTIMO_CAPA_SQL, activo, vs, con_dato[-1][1]) if con_dato[-1][2] == "cinta"
                      else con_dato[-1][1])
    celdas: dict[tuple[datetime, Decimal], dict[bool, Any]] = {}
    for f in filas:
        celdas.setdefault((f["vela"], f["n"]), {})[f["compra"]] = f
    if len(celdas) > TOPE_CELDAS or len(filas) > 2 * TOPE_CELDAS:
        raise Peticion(f"mas de {TOPE_CELDAS} celdas: pide un paso mayor o un rango menor")
    marco_td = timedelta(minutes=minutos)
    sin_dato = [t for t in trozos if t[2] not in ("orden", "cinta")]
    incompletas: set[int] = set()
    for x, y, _ in sin_dato:
        incompletas.update(range((x - a) // marco_td, -((a - y) // marco_td)))
    por_vela: dict[datetime, list[Any]] = {}
    for (v, n), lados in celdas.items():
        por_vela.setdefault(v, []).append((n, lados))
    velas = []
    for k in range(n_velas):
        inicio = a + k * marco_td
        velas.append({"ts": iso(inicio), "estado": FALTA_DATO if k in incompletas else HECHO,
                      "niveles": [{"nivel": texto(n), "compra": _lado_capa(lados.get(True)),
                                   "venta": _lado_capa(lados.get(False))} for n, lados in por_vela.get(inicio, [])]})
    primera, umbral_desde = marcas_activo["primera"], marcas_activo["umbral_desde"]
    inicios = [x for x in (primera, cinta_desde) if x is not None]
    dato_desde = max(umbral_desde, min(inicios)) if inicios and umbral_desde else None
    fuente = {"orden": "orderflow_orden", "cinta": "cinta"}
    return {**_cabecera("capa de ordenes grandes del footprint: por vela y nivel, n y USD de ordenes grandes compra y "
                        "venta y cuantas son muy grandes", activo, p, base, vs, None, a, b),
            "marco": marco, "velas_alineadas": "date_bin sobre UTC: cada vela empieza en un multiplo del marco",
            "definicion": DEFINICION_ORDEN, "regla": REGLA_CAPA + _varios_umbrales(usados), "fuente": FUENTE_CAPA,
            **({"paso_auto": auto} if auto else {}),
            "margen_s": MARGEN_ORDENES // timedelta(seconds=1),
            "dato_desde": iso(dato_desde) if dato_desde else None,
            "fuentes": [{"desde": iso(x), "hasta": iso(y), "fuente": fuente[f]} for x, y, f in con_dato],
            "tramos_sin_dato": [{"desde": iso(x), "hasta": iso(y), "estado": FALTA_DATO, "motivo": f}
                                for x, y, f in sin_dato],
            "horas_a_medias": _a_medias(sorted(tuple(f) for f in marcadas if f["ts"] + HORA <= min(b, cerrado))),  # la que acaba tras el corte no se sabia
            "ultimo_dato": iso(ultimo) if ultimo else None, "edad_s": _edad(ahora, ultimo),
            "estado": {"conteos": HECHO, "umbral": _estado_umbrales(usados)},
            "umbrales": [{"tipo": f["tipo"], "nivel": f["nivel"], **_umbral_json(f, b)} for f in usados],
            "celdas": len(celdas), "tope_celdas": TOPE_CELDAS, "tope_velas": TOPE_VELAS, "velas": velas}
