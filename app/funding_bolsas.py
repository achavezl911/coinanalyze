"""T57 · FUNDING, BASE Y CARRY POR BOLSA: lo que sirven /api/funding/bolsas, /api/base/trimestrales y /api/carry/bolsas.

Describe, no aconseja. Lo medido (investigacion/2026-12-trading12/tdisc, T57) y lo que por eso NO se dice aqui: el funding no
adelanta lo que hara el precio; el corto solo para cobrar un funding alto perdio dinero; el carry (contado + corto) esta SIN
CALIBRAR; y las dos bolsas marcan signo distinto en un 10-25 % de los pagos, asi que no hay «media del mercado».

UNIDADES. funding_pago.tasa es la fraccion de UN pago. Aqui todo va en % por 8 h con el intervalo REAL de ese pago:
tasa x 100 x 8 / horas. Lo cobrado es la suma de las tasas tal cual. Positivo: pagan los largos.

SOLO LO SABIDO EN `ahora`: cada consulta corta por la hora del dato y por la de recepcion. Lo que falta es null con su
motivo; una ventana a la que le falta un pago no tiene ni media ni suma."""

from __future__ import annotations

import asyncio
import re
from collections.abc import Generator
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from typing import Any

import asyncpg

from app.anatomia import COMISION
from app.config import CLOCK_TOLERANCE_SECONDS, REALTIME_STALE_SECONDS
from app.funding_pago import GRACIA, HORA, NOMBRE, VENUES, intervalos
from app.scalp_logic import basis_quality

SIN_CALIBRAR = "SIN CALIBRAR"
DIAS_MEDIA = 3
DIAS_PERCENTIL, PAGOS_PERCENTIL = 90, 90
PREVISTO_VIEJO_S = 600.0  # DISENO.md, seccion 5: open interest y funding, 10 min
VIEJO_TRIM_S = 150.0  # app/derivados.py HUECO_TRIM_S: un trimestral se lee una vez por minuto. Aqui no se importa el colector
DIAS_BASE_MIN = 3.0  # con menos, 365 / dias convierte un tick en cientos de puntos al ano
REGLA_8H = 0.02  # % por 8 h, media de 3 dias (preregistro T57): el doble de la tasa neutra
VENTANA_CARRY = timedelta(days=7)
PRIMERO = datetime(2019, 1, 1, tzinfo=UTC)  # antes del primer pago de las tres: toda la historia
DIAS_CARRY_MAX = 90  # el tope de `dias` en /api/carry/bolsas
TROZO = 1000  # pagos que se cuentan sin ceder el bucle: la API tiene un solo proceso
CAPITAL = 1.33  # el contado entero y un tercio de margen para el corto (3x)
COSTES = (
    ("comisión de contado, entrada y salida", 20.0, "2 x 10 pb, tarifa base de contado de Binance (preregistro T57)"),
    ("comisión del perpetuo, entrada y salida", round(2 * COMISION * 1e4, 2), "2 x 5,5 pb, app/anatomia.py COMISION"),
    ("diferencial y deslizamiento de las dos patas", 2.0, "1 pb por pata, SUPUESTO en el estudio T57: no medido"),
)
COSTE_PB = round(sum(c[1] for c in COSTES), 2)


@dataclass(frozen=True)
class Cobro:
    ts: datetime
    tasa: float
    horas: int | None  # las reales desde el pago anterior; None si no se sabe

    @property
    def ocho(self) -> float | None:
        return None if self.horas is None else self.tasa * 100 * 8 / self.horas


# ------------------------------------------------------------------------------------------------ nucleo puro
def completa(filas: list[tuple[datetime, float, int | None]]) -> list[Cobro]:
    """El intervalo guardado al recibir el pago; donde entonces no se sabia, el que ya dicen los pagos conocidos."""
    if all(f[2] is not None for f in filas):
        return [Cobro(*f) for f in filas]
    ahora_se_sabe = intervalos([f[0] for f in filas])
    return [Cobro(ts, tasa, h if h is not None else d) for (ts, tasa, h), d in zip(filas, ahora_se_sabe, strict=True)]


def tocaba(pagos: list[Cobro]) -> datetime | None:
    """Cuando toca el pago siguiente al ultimo conocido, al ritmo de ahora."""
    ritmo = next((p.horas for p in reversed(pagos) if p.horas is not None), None)
    return None if ritmo is None else pagos[-1].ts + ritmo * HORA


def atrasado(pagos: list[Cobro], ahora: datetime) -> str | None:
    toca = tocaba(pagos)
    if toca is None:
        return "no se sabe cada cuanto paga: hay un solo pago guardado o les falta uno en medio"
    return f"falta el pago de {_hora(toca)}" if toca + GRACIA <= ahora else None


def ventana(pagos: list[Cobro], ahora: datetime, dias: int) -> tuple[list[Cobro], str | None]:
    """Los pagos de (ahora - dias, ahora] y, si no cubren la ventana entera, por que."""
    dentro = [p for p in pagos if ahora - timedelta(days=dias) < p.ts <= ahora]
    if not dentro:
        return dentro, f"ningún pago en los últimos {dias} días"
    # horas = lo que va desde el pago anterior: si todas se saben, no falta ninguno en medio y el de antes ya es de fuera
    sin = sum(1 for p in dentro if p.horas is None)
    if sin:
        return dentro, f"{sin} de {len(dentro)} pagos sin intervalo sabido: puede faltar alguno en la ventana"
    return dentro, atrasado(pagos, ahora)


def media_8h(pagos: list[Cobro]) -> float:
    """% por 8 h de una ventana entera: lo pagado entre las horas que cubre."""
    return sum(p.tasa for p in pagos) * 100 * 8 / sum(p.horas for p in pagos if p.horas is not None)


def percentil(pagos: list[Cobro], ahora: datetime) -> tuple[float | None, int, str | None]:
    """El puesto del ultimo pago entre los de 90 dias, el incluido (los iguales cuentan la mitad), y con cuantos."""
    valores = [p.ocho for p in pagos if ahora - timedelta(days=DIAS_PERCENTIL) < p.ts <= ahora and p.ocho is not None]
    n, ultimo = len(valores), pagos[-1].ocho
    if ultimo is None:
        return None, n, "el último pago no tiene intervalo sabido"
    if n < PAGOS_PERCENTIL:
        return None, n, f"sin calibrar: {n} pagos en {DIAS_PERCENTIL} días, hacen falta {PAGOS_PERCENTIL}"
    menos = sum(1 for v in valores if v < ultimo)
    return 100.0 * (menos + sum(1 for v in valores if v == ultimo) / 2) / n, n, None


def regla(media: float) -> bool:
    """La regla del estudio, con el borde dentro: sin redondear, 0,02 exacto caeria a un lado u otro por la coma flotante."""
    return round(media, 9) >= REGLA_8H


def casos_de_la_regla(pagos: list[Cobro]) -> dict[str, Any]:
    """En cuantos pagos guardados valia la regla (media de 3 dias >= REGLA_8H), y cuantos casos separados son: ventanas de
    7 dias que no se pisan, y episodios, que empiezan tras 7 dias sin la regla."""
    cuenta = _cuenta(pagos)
    while True:
        try:
            next(cuenta)
        except StopIteration as fin:
            return fin.value


def _cuenta(pagos: list[Cobro]) -> Generator[None, None, dict[str, Any]]:
    """La cuenta de casos_de_la_regla, con una parada cada TROZO pagos."""
    tasas, horas, sin, i = 0.0, 0, 0, 0  # lo que suman los pagos de la media: los de [i, este]
    con_regla = ventanas = episodios = 0
    libre = anterior = None
    for k, p in enumerate(pagos, 1):
        if not k % TROZO:
            yield
        tasas, horas, sin = tasas + p.tasa, horas + (p.horas if p.horas is not None else 0), sin + (p.horas is None)
        borde = p.ts - timedelta(days=DIAS_MEDIA)
        while pagos[i].ts <= borde:
            q, i = pagos[i], i + 1
            tasas, horas, sin = tasas - q.tasa, horas - (q.horas if q.horas is not None else 0), sin - (q.horas is None)
        if sin or not regla(tasas * 800 / horas):
            continue
        con_regla += 1
        episodios += anterior is None or p.ts - anterior > VENTANA_CARRY
        anterior = p.ts
        if libre is None or p.ts >= libre:
            ventanas, libre = ventanas + 1, p.ts + VENTANA_CARRY
    return {"desde": _hora(pagos[0].ts), "hasta": _hora(pagos[-1].ts), "pagos": len(pagos), "pagos_con_regla": con_regla,
            "ventanas": ventanas, "episodios": episodios}


MES_BYBIT = {"MAR": 3, "JUN": 6, "SEP": 9, "DEC": 12}
MES_CODIGO = {"H": 3, "M": 6, "U": 9, "Z": 12}


def vencimiento(symbol: str) -> datetime | None:
    """La hora en que vence un trimestral, de su nombre: BTCUSDT_270326, BTCUSDT-26MAR27 o BTCUSDH27 (ultimo viernes).
    Las tres formas vencen a las 08:00Z. None si el nombre no es de un trimestral."""
    m = re.fullmatch(r"(?:BTC|ETH|SOL)[A-Z]*(?:_(\d\d)(\d\d)(\d\d)|-(\d\d)(MAR|JUN|SEP|DEC)(\d\d)|([HMUZ])(\d\d))", symbol)
    if m is None:
        return None
    try:
        if m[1]:
            dia = date(2000 + int(m[1]), int(m[2]), int(m[3]))
        elif m[4]:
            dia = date(2000 + int(m[6]), MES_BYBIT[m[5]], int(m[4]))
        else:
            mes = MES_CODIGO[m[7]]
            fin = date(2000 + int(m[8]) + mes // 12, mes % 12 + 1, 1) - timedelta(days=1)
            dia = fin - timedelta(days=(fin.weekday() - 4) % 7)
    except ValueError:
        return None
    return datetime(dia.year, dia.month, dia.day, 8, tzinfo=UTC)


# ------------------------------------------------------------------------------------------------ formatos
def _hora(ts: datetime | None) -> str | None:
    return None if ts is None else ts.astimezone(UTC).isoformat().replace("+00:00", "Z")


def _r(v: float | None, decimales: int = 6) -> float | None:
    return None if v is None else round(v, decimales) + 0.0  # + 0.0: que un -0.0 no salga


def _es(v: float, decimales: int) -> str:
    return f"{v + 0.0:.{decimales}f}".replace(".", ",")


def _dos(a: float, b: float) -> tuple[str, str]:
    """Dos cifras distintas con los decimales justos para que se vea que lo son."""
    n = next((d for d in (4, 6) if _es(a, d) != _es(b, d)), 10)
    return _es(a, n), _es(b, n)


def _junta(partes: list[str]) -> str:
    return partes[0] if len(partes) == 1 else f"{', '.join(partes[:-1])} y {partes[-1]}"


# ------------------------------------------------------------------------------------------------ las lecturas
PAGOS_SQL = """
SELECT venue, ts, tasa::float8 AS tasa, intervalo_h FROM funding_pago
 WHERE venue = ANY($1::text[]) AND symbol = $2 AND ts > $3 AND ts <= $4 AND recibido <= $4
 ORDER BY venue, ts"""
# Que pagos hay, sin traerlos: funding_pago es solo anadir, asi que cuantos y cuales basta para saber si algo cambio.
HUELLA_SQL = """
SELECT venue, count(*) AS n, bit_xor(hash_record_extended(ROW(ts, tasa, intervalo_h), 0)) AS huella FROM funding_pago
 WHERE venue = ANY($1::text[]) AND symbol = $2 AND ts > $3 AND ts <= $4 AND recibido <= $4
 GROUP BY venue"""
# La ultima palabra de la bolsa sobre cada pago; si volvio a la guardada, ya no hay nada que decir.
CORREGIDOS_SQL = """
SELECT venue, ts, tasa_guardada::float8 AS guardada, tasa_nueva::float8 AS nueva, visto
  FROM (SELECT DISTINCT ON (venue, ts) * FROM funding_pago_correccion
         WHERE venue = ANY($1::text[]) AND symbol = $2 AND ts > $3 AND ts <= $4 AND visto <= $4
         ORDER BY venue, ts, visto DESC) c
 WHERE tasa_nueva <> tasa_guardada
 ORDER BY venue, ts"""
# La ventana de una hora acota las particiones: sin ella, una bolsa sin filas recorreria los 90 dias de su simbolo.
VIVO_SQL = """
SELECT v.venue, d.ts, d.marca::float8 AS marca, d.indice::float8 AS indice, d.funding_previsto::float8 AS previsto,
       d.funding_proximo
  FROM unnest($1::text[]) WITH ORDINALITY AS v(venue, n)
  JOIN LATERAL (SELECT * FROM derivados_vivo x WHERE x.symbol = $2 AND x.venue = v.venue
                   AND x.ts > $3::timestamptz - interval '1 hour' AND x.ts <= $3 AND x.recibido <= $3
                 ORDER BY x.ts DESC LIMIT 1) d ON true
 ORDER BY v.n"""
CONTADO_SQL = """
SELECT last_px::float8 AS precio, last_event_ms::float8 AS evento_ms FROM spot_trades_realtime
 WHERE symbol = $1 AND exchange = 'combined' AND venue_count = 2
   AND ts > $2::timestamptz - interval '1 hour' AND ts <= $2
   AND last_event_ms <= (extract(epoch FROM $2::timestamptz) * 1000)::bigint
 ORDER BY ts DESC LIMIT 1"""
# Los nombres salen a saltos por el indice (symbol, ts, venue): del perpetuo al primer contrato, de cada uno al siguiente.
CONTRATOS_SQL = """
WITH RECURSIVE s AS (
  SELECT $1::text AS symbol
  UNION ALL
  SELECT (SELECT x.symbol FROM derivados_vivo x WHERE x.symbol > s.symbol ORDER BY x.symbol LIMIT 1) FROM s
   WHERE s.symbol IS NOT NULL AND starts_with(s.symbol, $1)
), c AS (SELECT symbol FROM s WHERE starts_with(symbol, $1) AND symbol <> $1)
SELECT c.symbol, p.ts AS desde, u.venue, u.ts, u.marca::float8 AS marca, u.indice::float8 AS indice,
       u.oi_base::float8 AS oi_base
  FROM c
  JOIN LATERAL (SELECT ts FROM derivados_vivo x WHERE x.symbol = c.symbol AND x.recibido <= $2
                 ORDER BY x.ts LIMIT 1) p ON true
  JOIN LATERAL (SELECT * FROM derivados_vivo x WHERE x.symbol = c.symbol AND x.ts <= $2 AND x.recibido <= $2
                 ORDER BY x.ts DESC LIMIT 1) u ON true
 ORDER BY c.symbol"""


async def pagos_por_bolsa(conn: asyncpg.Connection, symbol: str, ahora: datetime, desde: datetime) -> dict[str, list[Cobro]]:
    por: dict[str, list[tuple[datetime, float, int | None]]] = {}
    for f in await conn.fetch(PAGOS_SQL, list(VENUES), symbol, desde, ahora):
        por.setdefault(f["venue"], []).append((f["ts"], f["tasa"], f["intervalo_h"]))
    return {v: completa(filas) for v, filas in por.items()}


async def corregidos(conn: asyncpg.Connection, symbol: str, ahora: datetime, ventanas: dict[str, datetime],
                     dichas: tuple[str, ...]) -> tuple[dict[str, Any], list[str]]:
    """Los pagos que la bolsa cambio despues de guardarlos: el campo de la respuesta y sus frases; nada si no hay ninguno.
    `ventanas`: cada cifra y desde cuando mira (sin incluirlo); en la frase, solo los que entran en una de `dichas`."""
    filas = await conn.fetch(CORREGIDOS_SQL, list(VENUES), symbol, min(ventanas.values()), ahora)
    if not filas:
        return {}, []
    pagos = [{"venue": f["venue"], "hora": _hora(f["ts"]), "guardada_pct": _r(f["guardada"] * 100, 12),
              "nueva_pct": _r(f["nueva"] * 100, 12), "visto": _hora(f["visto"]), "usa": "guardada",
              "ventanas": [q for q, desde in ventanas.items() if f["ts"] > desde]} for f in filas]
    frases = []
    for v in VENUES:
        suyos = [p for p in pagos if p["venue"] == v and set(p["ventanas"]) & set(dichas)]
        if suyos:
            a, b = _dos(suyos[-1]["guardada_pct"], suyos[-1]["nueva_pct"])
            cuantos = "un pago ya guardado" if len(suyos) == 1 else f"{len(suyos)} pagos ya guardados"
            frases.append(f"{NOMBRE[v]} ha cambiado {cuantos} de los que se usan aquí; el {'de' if len(suyos) == 1 else 'último, el de'} "
                          f"{suyos[-1]['hora']} se guardó con {a} % y ahora dice {b} %: se usa lo guardado.")
    return {"corregidos": {"que": "pagos que la bolsa cambió después de guardarlos; las cifras usan la tasa guardada",
                           "n": len(pagos), "pagos": pagos, "unidades": "% de ese pago, sin llevar a 8 h",
                           "fuente": "funding_pago_correccion"}}, frases


@dataclass(frozen=True)
class Historia:
    """Lo que el carry necesita de la historia entera de una serie: funcion solo de sus pagos, que no cambian."""
    huella: tuple[int, int]
    cola: list[Cobro]  # los de los DIAS_CARRY_MAX dias anteriores al ultimo, y siempre alguno con el intervalo sabido
    casos: dict[str, Any]


MEMORIA: dict[tuple[str, str], Historia] = {}  # (venue, symbol): nueve como mucho


async def _historia(filas: list[Any], huella: tuple[int, int]) -> Historia:
    """Con la historia entera, cediendo el bucle cada TROZO pagos."""
    pagos: list[Cobro] = []
    tras = [None] * len(filas)
    if any(f["intervalo_h"] is None for f in filas):
        tras = intervalos([f["ts"] for f in filas])
        await asyncio.sleep(0)
    for i in range(0, len(filas), TROZO):
        pagos += [Cobro(f["ts"], f["tasa"], f["intervalo_h"] if f["intervalo_h"] is not None else d)
                  for f, d in zip(filas[i:i + TROZO], tras[i:i + TROZO], strict=True)]
        await asyncio.sleep(0)
    cuenta = _cuenta(pagos)
    while True:
        try:
            next(cuenta)
        except StopIteration as fin:
            casos = fin.value
            break
        await asyncio.sleep(0)
    borde = pagos[-1].ts - timedelta(days=DIAS_CARRY_MAX)
    desde = len(pagos) - 1
    while desde and (pagos[desde - 1].ts > borde or pagos[desde].horas is None):
        desde -= 1
    return Historia(huella, pagos[desde:], casos)


async def historia_por_bolsa(conn: asyncpg.Connection, symbol: str, ahora: datetime) -> dict[str, Historia]:
    """La de cada bolsa con pagos sabidos en `ahora`. Se vuelve a leer y a contar solo si su huella cambia: un pago nuevo o
    uno que llego tarde. Una tasa cambiada por la bolsa no la mueve, porque se cuenta con la guardada (`corregidos` lo dice)."""
    por: dict[str, Historia] = {}
    for f in await conn.fetch(HUELLA_SQL, list(VENUES), symbol, PRIMERO, ahora):
        v, huella = f["venue"], (f["n"], f["huella"])
        historia = MEMORIA.get((v, symbol))
        if historia is None or historia.huella != huella:
            filas: list[Any] = []
            async with conn.transaction():  # a trozos: descifrar siete anos de una vez tambien retiene el bucle
                cursor = await conn.cursor(PAGOS_SQL, [v], symbol, PRIMERO, ahora)
                while trozo := await cursor.fetch(TROZO):
                    filas += trozo
            historia = await _historia(filas, huella)
            if len(filas) == f["n"]:  # si entro uno entre las dos lecturas, la huella no es la de estas filas
                MEMORIA[(v, symbol)] = historia
        por[v] = historia
    return por


def _previsto(fila: Any, pagos: list[Cobro], ahora: datetime) -> tuple[dict[str, Any], str | None]:
    """El funding que la bolsa preve para su proximo pago, a 8 h, y por que no si no se puede decir."""
    vacio = {"previsto_8h_pct": None, "previsto_hora": None, "falta_min": None}
    if fila is None:
        return vacio, "previsto: esta bolsa no tiene captura en vivo en la última hora"
    edad = (ahora - fila["ts"]).total_seconds()
    fuera = {**vacio, "previsto_hora": _hora(fila["ts"])}
    if edad > PREVISTO_VIEJO_S:
        return fuera, f"previsto: el último es de hace {edad:.0f} s (tope {PREVISTO_VIEJO_S:.0f})"
    falta = (fila["funding_proximo"] - ahora).total_seconds() / 60
    if falta <= 0:
        return fuera, "previsto: la hora de su pago ya pasó"
    fuera["falta_min"] = round(falta, 1)
    horas, resto = divmod(fila["funding_proximo"] - pagos[-1].ts, HORA)
    if resto or not 1 <= horas <= 8:
        return fuera, "previsto: el pago anterior al que se prevé no está guardado y no se sabe su intervalo"
    return {**fuera, "previsto_8h_pct": _r(fila["previsto"] * 100 * 8 / horas)}, None


async def funding_bolsas(conn: asyncpg.Connection, symbol: str, ahora: datetime) -> dict[str, Any]:
    por = await pagos_por_bolsa(conn, symbol, ahora, ahora - timedelta(days=DIAS_PERCENTIL + 5))
    vivo = {f["venue"]: f for f in await conn.fetch(VIVO_SQL, list(VENUES), symbol, ahora)}
    bolsas, sin_dato, al_dia = [], [], {}
    for v in VENUES:
        pagos = por.get(v)
        if not pagos:
            sin_dato.append({"venue": v, "motivo": "ningún pago guardado en funding_pago"})
            continue
        ultimo, tarde = pagos[-1], atrasado(pagos, ahora)
        if tarde:
            sin_dato.append({"venue": v, "motivo": tarde})
        elif ultimo.ocho is not None:
            al_dia[v] = ultimo.ocho
        dentro, no_media = ventana(pagos, ahora, DIAS_MEDIA)
        puesto, n, no_puesto = percentil(pagos, ahora)
        previsto, no_previsto = _previsto(vivo.get(v), pagos, ahora)
        no_ultimo = None if ultimo.ocho is not None else "último pago: no se sabe su intervalo (falta el anterior o acaba de cambiar)"
        bolsas.append({
            "venue": v, "ultimo_pago_8h_pct": _r(ultimo.ocho), "hora": _hora(ultimo.ts), "intervalo_h": ultimo.horas, **previsto,
            "media_3d_8h_pct": None if no_media else _r(media_8h(dentro)), "media_3d_n": len(dentro),
            "percentil_90d": _r(puesto, 1), "n": n, "clase": "DESCRIPTIVO" if puesto is not None else SIN_CALIBRAR,
            "motivos": [m for m in (no_ultimo, no_media and f"media de 3 días: {no_media}",
                                    no_puesto and f"percentil: {no_puesto}", no_previsto) if m],
        })
    signos = {v > 0 for v in al_dia.values() if v}
    distinto = len(signos) == 2 if len(al_dia) >= 2 else None
    frase = [f"Funding de {symbol}: "
             + (f"{_junta([f'{NOMBRE[v]} {_es(x, 4)} %' for v, x in al_dia.items()])} por 8 horas." if al_dia else "sin dato.")]
    frase += [f"{NOMBRE[s['venue']]}: sin dato ({s['motivo']})." for s in sin_dato]
    if distinto:
        frase.append("Las bolsas marcan signo distinto: no saques el signo de una sola.")
    cambiados, dicho = await corregidos(conn, symbol, ahora, {
        "media_3d_8h_pct": ahora - timedelta(days=DIAS_MEDIA), "percentil_90d": ahora - timedelta(days=DIAS_PERCENTIL)},
        ("media_3d_8h_pct", "percentil_90d"))
    frase += dicho
    frase.append("Medido, no dice qué hará el precio.")
    return {
        "symbol": symbol, "bolsas": bolsas,
        "diferencia_8h_pct": _r(max(al_dia.values()) - min(al_dia.values())) if len(al_dia) >= 2 else None,
        "signo_distinto": distinto, "sin_dato": sin_dato, **cambiados, "frase": " ".join(frase),
        "fuente": "funding_pago (historia pública de cada bolsa) y derivados_vivo (previsto)",
        "unidades": "% por 8 h con el intervalo real de cada pago; positivo, pagan los largos",
        "hora": _hora(ahora),
    }


async def carry_bolsas(conn: asyncpg.Connection, symbol: str, dias: int, ahora: datetime) -> dict[str, Any]:
    por = await historia_por_bolsa(conn, symbol, ahora)
    bolsas, sin_dato, frase = [], [], []
    for v in VENUES:
        if v not in por:
            sin_dato.append({"venue": v, "motivo": "ningún pago guardado en funding_pago"})
            continue
        pagos, casos = por[v].cola, dict(por[v].casos)
        dentro, no_suma = ventana(pagos, ahora, dias)
        tres, no_media = ventana(pagos, ahora, DIAS_MEDIA)
        media = None if no_media else media_8h(tres)
        cobrado = None if no_suma else sum(p.tasa for p in dentro) * 1e4
        neto = None if cobrado is None else cobrado - COSTE_PB
        bolsas.append({
            "venue": v, "cobrado_pct": _r(None if cobrado is None else cobrado / 100), "coste_pb": COSTE_PB, "neto_pb": _r(neto, 2),
            "capital": "1,33 x", "anual_sobre_capital_pct": _r(None if neto is None else neto / 100 / CAPITAL * 365 / dias, 2),
            "media_3d_8h_pct": _r(media), "regla_activa": None if media is None else regla(media),
            "n": len(dentro), "n_ef": casos["ventanas"], "casos": casos, "hora": _hora(pagos[-1].ts), "clase": SIN_CALIBRAR,
            "motivos": [m for m in (no_suma and f"cobrado: {no_suma}", no_media and f"regla: {no_media}") if m],
        })
        if neto is not None:
            frase.append(f"En {dias} días el corto cobró {_es(cobrado / 100, 3)} % en {NOMBRE[v]}; las dos patas cuestan "
                         f"{_es(COSTE_PB / 100, 2)} % entre entrada y salida: quedan {_es(neto, 1)} puntos básicos, sin lo que cambie la base.")
        else:
            sin_dato.append({"venue": v, "motivo": no_suma})
    frase += [f"{NOMBRE[s['venue']]}: sin dato ({s['motivo']})." for s in sin_dato]
    cambiados, dicho = await corregidos(conn, symbol, ahora, {
        "cobrado_pct": ahora - timedelta(days=dias), "media_3d_8h_pct": ahora - timedelta(days=DIAS_MEDIA), "casos": PRIMERO},
        ("cobrado_pct", "media_3d_8h_pct"))
    frase += dicho
    frase.append("SIN CALIBRAR: en el estudio la regla tuvo 3 episodios de 2024-01 a 2025-06 y 0 en la última muestra, desde 2025-07.")
    return {
        "symbol": symbol, "dias": dias, "bolsas": bolsas, "sin_dato": sin_dato, **cambiados, "clase": SIN_CALIBRAR, "frase": " ".join(frase),
        "coste": {"total_pb": COSTE_PB, "partes": [{"que": q, "pb": pb, "origen": o} for q, pb, o in COSTES]},
        "regla": {"que": f"media de {DIAS_MEDIA} días >= {REGLA_8H} % por 8 h", "ventana_dias": VENTANA_CARRY.days,
                  "origen": "preregistro T57, congelado"},
        "estudio": {"muestra": "2024-01 a 2025-06, Binance, 3 monedas juntas", "ventanas": 14, "episodios": 3, "neto_7d_pb": 28.5,
                    "ic95_pb": [0.6, 44.1], "sin_los_dos_mejores_pb": -1.1, "hacen_falta": "30 ventanas de al menos 10 episodios",
                    "fuente": "investigacion/2026-12-trading12/tdisc/INFORME.md, T57 y notas del operador"},
        "no_incluye": "el cambio de la base entre entrada y salida, ni el margen de más o la liquidación del corto si el precio sube",
        "fuente": "funding_pago (historia pública de cada bolsa)", "hora": _hora(ahora),
    }


# T26, cerrado como descriptor: el tiempo empirico y los que no habian vuelto. Ninguna vida media servida como ley: la
# constante unica de reversion quedo refutada.
DESVIOS = {"BTC": tuple({"venue": v, "mediana_h": 3, "sin_volver_24h_pct": p, "n": n} for v, p, n in (
    ("binance_usdm", 8.63, 11977), ("bybit_linear", 11.83, 11977), ("okx_swap", 12.50, 11969)))}


def _desvios(symbol: str) -> dict[str, Any]:
    bolsas = [dict(d) for d in DESVIOS.get(symbol, ())]
    return {
        "que": "horas hasta que el desvío de perpetuo/contado frente a su mediana de 30 días baja a la mitad por primera vez",
        "bolsas": bolsas,
        "motivo": None if bolsas else "sin dato: el estudio T26 solo lo publicó para BTC",
        "muestra": "2025-07-01 a 2026-11-12, cada hora", "clase": "DESCRIPTIVO",
        "nota": "tiempo medido, no una ley: no hay una constante única de vuelta, y los que no volvieron en 24 h están contados",
        "fuente": "investigacion/2026-12-revision/INFORME.md, T26",
    }


def _perpetuo(v: str, fila: Any, contado: Any, ahora: datetime) -> dict[str, Any]:
    """La base del perpetuo contra su indice (los dos de la misma fila) y contra el contado, con la edad de cada pata."""
    ahora_ms = ahora.timestamp() * 1000
    fuera: dict[str, Any] = {"venue": v, "hora": None, "edad_s": None, "base_indice_pct": None, "base_contado_pct": None,
                             "contado_edad_s": None, "motivos": []}
    if fila is None:
        return {**fuera, "motivos": ["sin fila de esta bolsa en derivados_vivo en la última hora"]}
    edad = (ahora - fila["ts"]).total_seconds()
    fuera |= {"hora": _hora(fila["ts"]), "edad_s": round(edad, 1)}
    if -CLOCK_TOLERANCE_SECONDS <= edad <= REALTIME_STALE_SECONDS:
        fuera["base_indice_pct"] = _r((fila["marca"] - fila["indice"]) / fila["indice"] * 100, 4)
    else:
        fuera["motivos"].append(f"índice: marca e índice de hace {edad:.0f} s (tope {REALTIME_STALE_SECONDS:.0f})")
    b = basis_quality(fila["marca"], contado and contado["precio"], fila["ts"].timestamp() * 1000,
                      contado and contado["evento_ms"], ahora_ms)
    fuera["contado_edad_s"] = b["spot_age_seconds"]
    if b["basis_bps"] is None:
        fuera["motivos"].append(f"contado: {b['reason']}")
    fuera["base_contado_pct"] = _r(None if b["basis_bps"] is None else b["basis_bps"] / 100, 4)
    return fuera


async def base_trimestrales(conn: asyncpg.Connection, symbol: str, ahora: datetime) -> dict[str, Any]:
    contratos, desde = [], None
    for f in await conn.fetch(CONTRATOS_SQL, symbol, ahora):
        desde = f["desde"] if desde is None else min(desde, f["desde"])
        vence = vencimiento(f["symbol"])
        if vence is not None and vence <= ahora:
            continue  # vencido: el siguiente ya esta en la lista
        dias = None if vence is None else (vence - ahora).total_seconds() / 86400
        edad = (ahora - f["ts"]).total_seconds()
        base = anual = motivo = None
        if edad > VIEJO_TRIM_S:
            motivo = f"el último dato es de hace {edad:.0f} s (tope {VIEJO_TRIM_S:.0f}: se lee una vez por minuto)"
        else:
            base = (f["marca"] - f["indice"]) / f["indice"] * 100
            if dias is None:
                motivo = "no se reconoce el vencimiento en el nombre del contrato"
            elif dias < DIAS_BASE_MIN:
                motivo = f"anual: vence en {_es(dias, 1)} días; con menos de {DIAS_BASE_MIN:.0f} la cifra anual se dispara"
            else:
                anual = base * 365 / dias
        contratos.append({"venue": f["venue"], "symbol": f["symbol"], "vence": _hora(vence), "dias": _r(dias, 2),
                          "base_pct": _r(base, 4), "base_anual_pct": _r(anual, 2), "oi_base": f["oi_base"], "hora": _hora(f["ts"]),
                          "edad_s": round(edad, 1), "motivo": motivo})
    contratos.sort(key=lambda c: (c["vence"] or "9", c["venue"], c["symbol"]))
    por = await pagos_por_bolsa(conn, symbol, ahora, ahora - timedelta(days=DIAS_MEDIA + 5))
    funding, sin_dato = {}, []
    for v in VENUES:
        dentro, motivo = ventana(por[v], ahora, DIAS_MEDIA) if v in por else ([], "ningún pago guardado en funding_pago")
        funding[v] = None if motivo else _r(media_8h(dentro) * 3 * 365, 2)
        if motivo:
            sin_dato.append({"venue": v, "que": "funding_anual_pct", "motivo": motivo})
    if not contratos:
        sin_dato.append({"venue": None, "que": "contratos", "motivo": "ningún trimestral vivo en derivados_vivo"})
    vivo = {f["venue"]: f for f in await conn.fetch(VIVO_SQL, list(VENUES), symbol, ahora)}
    contado = await conn.fetchrow(CONTADO_SQL, symbol, ahora)
    n_dias = 0 if desde is None else (ahora - desde).days
    con_anual = [c for c in contratos if c["base_anual_pct"] is not None]
    frase = [f"Base anual de {symbol}: "
             + (_junta([f"{NOMBRE['bybit_linear' if c['venue'].startswith('bybit') else c['venue']]} {c['symbol']} "
                        f"{_es(c['base_anual_pct'], 1)} %" for c in con_anual]) + "." if con_anual else "sin dato."),
             f"SIN CALIBRAR: datos desde {desde:%Y-%m-%d}." if desde else "Aún no hay ninguna fila de trimestrales."]
    cambiados, dicho = await corregidos(conn, symbol, ahora, {"funding_anual_pct": ahora - timedelta(days=DIAS_MEDIA)},
                                        ("funding_anual_pct",))
    frase += dicho
    return {
        "symbol": symbol, "contratos": contratos, "funding_anual_pct": funding,
        "perpetuo": [_perpetuo(v, vivo.get(v), contado, ahora) for v in VENUES], "desvios_del_perpetuo": _desvios(symbol),
        "desde": _hora(desde), "n_dias": n_dias, "clase": SIN_CALIBRAR, "sin_dato": sin_dato, **cambiados, "frase": " ".join(frase),
        "fuente": "derivados_vivo (marca e índice de la misma fila), funding_pago y spot_trades_realtime (último contado de"
                  " Binance y Bybit)",
        "unidades": "base = (marca - índice) / índice en %; anual x 365 / días hasta el vencimiento; funding_anual_pct, la media de"
                    " 3 días x 1095, por bolsa",
        "hora": _hora(ahora),
    }
