"""OF-4a · LA LECTURA del libro: lo que sirve /api/libro/* desde las tablas que escribe app/libro.py (la foto agregada de
un rango, para el mapa de liquidez) y el libro VIVO por websocket desde el relevo NOTIFY del colector (para la
escalera).

Cada respuesta dice QUE es, con que paso, en que unidad y de que venues. Cantidades y niveles en TEXTO decimal exacto:
asi lo servido se compara con lo guardado (K110 d). Los topes no recortan en silencio: 422 diciendo cual.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import time
from bisect import bisect_left, bisect_right
from collections import defaultdict
from datetime import UTC, datetime, timedelta
from decimal import ROUND_HALF_EVEN, Decimal, InvalidOperation
from functools import lru_cache
from typing import Any

import asyncpg
from fastapi import WebSocket, WebSocketDisconnect
from fastapi.responses import JSONResponse

from app import libro_honda
from app.conexiones import SinConexion
from app.config import get_settings
from app.libro import BANDA, CANAL, FOTO_S, PASOS, RELEVO_NIVELES, RELEVO_S, VENUES
from app.orderflow import nivel_de
from app.orderflow_lectura import (
    FALTA_DATO,
    HECHO,
    MARCOS,
    ORIGEN,
    TOPE_CELDAS,
    TOPE_VELAS,
    Peticion,
    _cabecera,
    _edad,
    activo_de,
    instante,
    iso,
    pasos,
    texto,
    ventana,
)

LOGGER = logging.getLogger(__name__)
TOPE_FOTOS = 2000
TOPE_FOTOS_MAPA = 3000
MARCOS_S = {"5s": 5, "15s": 15, "30s": 30, **{k: 60 * m for k, m in MARCOS.items()}}
TOPE_HUECOS = 200
RANGO_FOTOS = timedelta(days=7)
# P3 (campana 144): con 3 clientes de los nueve venues (~32 avisos/s cada uno) la API gasto 12.8 % de un nucleo, ~4 %
# por cliente con parametros distintos (los que comparten symbol, paso y niveles comparten la transformacion).
TOPE_CLIENTES = 10
ESPERA_BASE_S = 5.0  # un alta del libro vivo guarda su plaza este tiempo como mucho mientras espera a la base
AVISO_IDA_S = 0.1  # y si la base tarda mas de esto, el alta escucha ademas si el cliente se va
LATIDO_S = 15.0  # sin avisos, el websocket manda un latido: dice el estado del relevo y descubre a quien se fue
NIVELES_VIVO = 50  # por omision, por lado
NIVEL = "borde INFERIOR del nivel: floor(precio / paso) * paso, en aritmetica decimal exacta (como OF-1)"
ORDEN = ("compras.cantidades[i] es el nivel compras.desde - i * paso (de la mejor compra hacia abajo); "
         "ventas.cantidades[i] es ventas.desde + i * paso (de la mejor venta hacia arriba); 0 = nivel sin ordenes")
ALCANCE = ("hasta donde el libro se conoce de verdad: en los venues que lo mantienen por websocket, su nivel mas "
           "profundo; en Binance, el de su foto REST. Un nivel que el alcance corta por la mitad no se guarda ni se "
           "sirve: nunca un nivel a medio conocer, y lo que no se conoce no se rellena")
AVISO = ("el libro tiene poca memoria: mas de ~30 minutos atras, el mapa es un REGISTRO de donde estuvo la "
         "liquidez, no la que hay; sumar venues mezcla USD (Coinbase, Deribit), USDT y USDC sin convertir")


def venues_de(valor: str | None) -> list[str]:
    if not valor:
        return list(VENUES)
    pedidos = [v.strip() for v in valor.split(",") if v.strip()]
    desconocidos = sorted(set(pedidos) - set(VENUES))
    if desconocidos or not pedidos:
        raise Peticion(f"venues desconocidos: {', '.join(desconocidos) or '(vacio)'}. Admitidos: {', '.join(VENUES)}")
    return [v for v in VENUES if v in set(pedidos)]


def paso_de(valor: str | None, guardado: Decimal) -> Decimal:
    if not valor:
        return guardado
    try:
        paso = Decimal(valor)
    except InvalidOperation as exc:
        raise Peticion(f"paso no es un numero: {valor!r}") from exc
    if not paso.is_finite() or paso <= 0 or paso % guardado != 0:
        raise Peticion(f"paso tiene que ser un multiplo entero positivo de {texto(guardado)}")
    return paso


def reagrega(desde: Decimal, cantidades: list[Decimal], fino: Decimal, paso: Decimal,
             abajo: bool) -> tuple[Decimal, list[Decimal]] | None:
    """Los niveles de `fino` (desde, desde -+ i*fino) sumados a niveles de `paso` (multiplo de fino). Un nivel grueso
    del borde que los finos no cubren entero NO sale: la compra sigue hasta el ultimo nivel grueso cuyo borde inferior
    esta dentro de lo conocido; la venta, hasta el ultimo cuyo borde superior lo esta. Del lado del mejor precio, la
    parte del nivel grueso que queda al otro lado del mejor se sabe vacia."""
    if paso == fino:
        return desde, cantidades
    suma: dict[Decimal, Decimal] = {}
    for i, q in enumerate(cantidades):
        n = nivel_de(desde - i * fino if abajo else desde + i * fino, paso)
        suma[n] = suma.get(n, Decimal(0)) + q
    ultimo = desde - (len(cantidades) - 1) * fino if abajo else desde + (len(cantidades) - 1) * fino
    enteros = sorted((n for n in suma if (n >= ultimo if abajo else n + paso <= ultimo + fino)), reverse=abajo)
    if not enteros:
        return None
    return enteros[0], [suma[n] for n in enteros]


FOTOS_SQL = """
SELECT ts, venue, ts_libro, compra, venta, paso, compra_nivel, compras, venta_nivel, ventas, alcance_compra,
       alcance_venta
  FROM libro_foto
 WHERE symbol = $1 AND venue = ANY($2::text[]) AND ts >= $3 AND ts < $4
   AND extract(epoch FROM ts)::bigint % $5 = 0
 ORDER BY ts, venue
 LIMIT $6
"""


def _lado(desde: Decimal, cantidades: list[Decimal]) -> dict[str, Any]:
    return {"desde": texto(desde), "cantidades": [texto(q) for q in cantidades]}


async def fotos(conn: Any, *, symbol: str, desde: str | None, hasta: str | None, venues: str | None,
                paso: str | None, cada: int | None) -> dict[str, Any]:
    activo = activo_de(symbol)
    a, b = instante(desde, "desde"), instante(hasta, "hasta")
    if b <= a:
        raise Peticion("hasta tiene que ser posterior a desde")
    if b - a > RANGO_FOTOS:
        raise Peticion(f"la ventana maxima es {RANGO_FOTOS.days} dias")
    vs = venues_de(venues)
    guardado = PASOS[activo]
    p = paso_de(paso, guardado)
    c = cada or FOTO_S
    if c % FOTO_S:
        raise Peticion(f"cada tiene que ser un multiplo de {FOTO_S} s (una foto cada {FOTO_S} s)")
    filas = await conn.fetch(FOTOS_SQL, activo, vs, a, b, c, TOPE_FOTOS + 1)
    if len(filas) > TOPE_FOTOS:
        raise Peticion(f"mas de {TOPE_FOTOS} fotos: pide un cada mayor, menos venues o un rango menor")
    salida = []
    for f in filas:
        compras = reagrega(f["compra_nivel"], list(f["compras"]), f["paso"], p, True)
        ventas = reagrega(f["venta_nivel"], list(f["ventas"]), f["paso"], p, False)
        salida.append({
            "ts": iso(f["ts"]), "venue": f["venue"], "ts_libro": iso(f["ts_libro"]),
            "compra": texto(f["compra"]), "venta": texto(f["venta"]),
            "compras": _lado(*compras) if compras else None, "ventas": _lado(*ventas) if ventas else None,
            "alcance": {"compra": texto(f["alcance_compra"]), "venta": texto(f["alcance_venta"])},
        })
    return {"que": "las fotos del libro: por instante y venue, la cantidad en cada nivel de compra y de venta",
            "symbol": activo, "desde": iso(a), "hasta": iso(b), "venues": vs, "paso": texto(p),
            "paso_guardado": texto(guardado), "cada": c, "nivel": NIVEL, "orden": ORDEN, "unidad": "base",
            "alcance": ALCANCE, "aviso": AVISO, "tope_fotos": TOPE_FOTOS, "fotos": salida}


# REV2-N3: `primera` mira el activo y no los venues pedidos. El indice (symbol, ts, venue) no salta al primer instante de un venue: hay que
# recorrer todo lo anterior, 65-69 ms con tres dias de fotos y un venue que empezo a las 60 h, y crece con la retencion. Se dice de quien es.
DATO_DESDE_DE = "del activo, en cualquier bolsa"
# Una sola lectura, incluso sin fotos en la ventana. Las marcas no llevan el filtro de muestreo.
# Las escaleras viajan como texto decimal: se decodifica una vela a la vez, fuera del bucle de la API.
MAPA_SQL = """
SELECT primera, ultima, date_bin($6::interval, ts, $7::timestamptz) AS vela, true AS muestreada,
       venue, paso, compra_nivel, array_to_string(compras, ',') AS compras,
       venta_nivel, array_to_string(ventas, ',') AS ventas
  FROM (SELECT (SELECT min(ts) FROM libro_foto WHERE symbol = $1) AS primera,
               (SELECT max(ts) FROM libro_foto WHERE symbol = $1 AND venue = ANY($2::text[]) AND ts <= $4) AS ultima
       ) marcas
  LEFT JOIN libro_foto ON symbol = $1 AND venue = ANY($2::text[]) AND ts >= $3 AND ts < $4
                       AND extract(epoch FROM ts)::bigint % $5 = 0
 ORDER BY ts
"""
# Con muestreo, la ultima foto de cada venue en la vela puede caer fuera de la rejilla de $5 s: `ultimo` la lee aparte,
# en la misma sentencia, y no cuenta en `fotos`. Una bajada por el indice (symbol, ts, venue) por vela y venue. El paso
# de la serie va en segundos: con '1 day' dependeria del huso de la sesion.
MAPA_ULTIMO_SQL = """
SELECT primera, ultima, date_bin($6::interval, ts, $7::timestamptz) AS vela, muestreada,
       venue, paso, compra_nivel, array_to_string(compras, ',') AS compras,
       venta_nivel, array_to_string(ventas, ',') AS ventas
  FROM (SELECT (SELECT min(ts) FROM libro_foto WHERE symbol = $1) AS primera,
               (SELECT max(ts) FROM libro_foto WHERE symbol = $1 AND venue = ANY($2::text[]) AND ts <= $4) AS ultima
       ) marcas
  LEFT JOIN (
       SELECT true AS muestreada, ts, venue, paso, compra_nivel, compras, venta_nivel, ventas
         FROM libro_foto
        WHERE symbol = $1 AND venue = ANY($2::text[]) AND ts >= $3 AND ts < $4
          AND extract(epoch FROM ts)::bigint % $5 = 0
       UNION ALL
       SELECT false, u.*
         FROM (SELECT extract(epoch FROM $6::interval) * interval '1 second' AS largo) d
        CROSS JOIN LATERAL generate_series($3::timestamptz, $4::timestamptz - d.largo, d.largo) AS v(inicio)
        CROSS JOIN unnest($2::text[]) AS w(venue)
        CROSS JOIN LATERAL (
              SELECT f.ts, f.venue, f.paso, f.compra_nivel, f.compras, f.venta_nivel, f.ventas
                FROM libro_foto f
               WHERE f.symbol = $1 AND f.venue = w.venue AND f.ts >= v.inicio AND f.ts < v.inicio + d.largo
               ORDER BY f.ts DESC LIMIT 1) u
        WHERE extract(epoch FROM u.ts)::bigint % $5 <> 0
       ) fotos ON true
 ORDER BY ts
"""


def _cada_mapa(segundos: int, velas: int, venues: int) -> int:
    for cada in range(FOTO_S, segundos + 1, FOTO_S):
        if segundos % cada == 0 and velas * venues * (segundos // cada) <= TOPE_FOTOS_MAPA:
            return cada
    raise Peticion(f"mas de {TOPE_FOTOS_MAPA} fotos: pide menos venues, un marco mayor o un rango menor")


@lru_cache(maxsize=128)
def _escalones(mejor: Decimal, largo: int, fino: Decimal, paso: Decimal, abajo: bool) -> list[tuple[Decimal, Decimal]]:
    """Por escalon fino, su nivel de salida y su centro. Solo depende de la geometria, nunca de las cantidades."""
    # Reagrupar unos da cuantos finos aporta cada nivel entero. El borde incompleto queda fuera de la lista.
    escalera = reagrega(mejor, [Decimal(1)] * largo, fino, paso, abajo)
    if not escalera:
        return []
    nivel, anchos = escalera
    centro = mejor + fino / 2
    escalones = []
    for ancho in anchos:
        for _ in range(int(ancho)):
            escalones.append((nivel, centro))
            centro += -fino if abajo else fino
        nivel += -paso if abajo else paso
    return escalones


def _acumula(f: Any, paso: Decimal, niveles: dict[Decimal, list]) -> list[Decimal]:
    """Suma una foto a `niveles`: por nivel, [compra, venta] en USD, None en el lado que ninguna trajo ahi. Devuelve los
    niveles de los extremos de sus dos caras: la foto llega del menor al mayor. Vacio si no llega entera a ninguno."""
    bordes: list[Decimal] = []
    for i, lado in enumerate(("compra", "venta")):
        qs = f[lado + "s"].split(",")
        escalones = _escalones(f[lado + "_nivel"], len(qs), f["paso"], paso, i == 0)
        if not escalones:
            continue
        bordes += (escalones[0][0], escalones[-1][0])
        anterior, usd = None, []
        for (nivel, centro), q in zip(escalones, map(Decimal, qs), strict=False):
            if nivel != anterior:
                anterior, usd = nivel, niveles.get(nivel) or niveles.setdefault(nivel, [None, None])
            usd[i] = q * centro if usd[i] is None else usd[i] + q * centro
    return bordes


def _conocido(f: Any, paso: Decimal) -> tuple[Decimal, Decimal] | None:
    """El primer y el ultimo nivel de salida que la foto conoce ENTEROS por sus dos lados, o None. La compra se sabe desde su
    nivel mas hondo hacia arriba y la venta desde el suyo hacia abajo: lo que queda entre la mejor compra y la mejor venta
    es un 0 de verdad. Con un paso tan grueso que un lado no llena ninguno, lo del otro lado solo no es el nivel entero."""
    fino = f["paso"]
    honda = f["compra_nivel"] - f["compras"].count(",") * fino
    alta = f["venta_nivel"] + (f["ventas"].count(",") + 1) * fino
    desde, hasta = nivel_de(honda, paso), nivel_de(alta, paso) - paso
    if desde != honda:
        desde += paso
    return (desde, hasta) if desde <= hasta else None


def _une(tramos: list[tuple[Decimal, Decimal]], paso: Decimal) -> list[tuple[Decimal, Decimal]]:
    """La union de tramos de niveles. Dos se juntan si se pisan o si el uno empieza en el nivel siguiente al ultimo del otro."""
    unidos: list[tuple[Decimal, Decimal]] = []
    for desde, hasta in sorted(tramos):
        if unidos and desde <= unidos[-1][1] + paso:
            unidos[-1] = (unidos[-1][0], max(unidos[-1][1], hasta))
        else:
            unidos.append((desde, hasta))
    return unidos


def _alcances(vistos: list[tuple[Decimal, Decimal] | None], paso: Decimal) -> tuple[dict[str, str], dict[str, Any] | None] | None:
    """`cubre` y `tramos` de un venue en una vela, de lo que conoce cada una de sus fotos (en orden de ts). Sin `tramos` si
    todas vieron lo mismo: `cubre` ya lo dice, y repetirlo hacia la respuesta hasta un 47 % mayor."""
    tramos = [t for t in vistos if t]
    if not tramos:
        return None
    unidos = _une(tramos, paso)
    desde, hasta = next(t for t in unidos if t[0] <= tramos[-1][0] <= t[1])  # el tramo en que esta la ultima foto
    comun = max(t[0] for t in tramos), min(t[1] for t in tramos)
    if len(tramos) == len(vistos) and unidos == [comun]:
        return {"desde": texto(desde), "hasta": texto(hasta)}, None
    return ({"desde": texto(desde), "hasta": texto(hasta)},
            {"alguna": [[texto(a), texto(b)] for a, b in unidos],
             "todas": [texto(x) for x in comun] if len(tramos) == len(vistos) and comun[0] <= comun[1] else None})


def _total(usd: list) -> Decimal:
    return sum((x for x in usd if x is not None), Decimal(0))


def _niveles_mapa(por_venue: dict[str, list[Any]], paso: Decimal, estadistica: str,
                  tramos: dict | None = None) -> tuple[dict, list]:
    """Una vela. Cada venue aporta UNA medida por nivel, con la compra y la venta de las mismas fotos (PAN-3): el precio que
    cruza un nivel lo tiene primero de un lado y luego del otro, y medir cada lado por su cuenta lo contaba dos veces.
      media   lo que suman las fotos, entre TODAS las que llegan al nivel: la que no tiene nada ahi cuenta 0.
      maximo  la foto de mayor compra + venta (a igualdad, la primera), con lo que tenia cada lado en ella.
      ultimo  la ultima foto y nada mas: lo que otra vio y esta no, o vale 0 (dentro de su alcance) o no se conoce (fuera).
    Un lado que no tuvo ninguna de las fotos medidas sale None.
    En `tramos` deja, por venue, los niveles vistos (REGLA_CELDAS). REV-2: los de las fotos de una vela pueden no tocarse, y
    los bordes de fuera daban por visto el hueco de en medio."""
    cubre, totales = {}, {}
    tramos = {} if tramos is None else tramos
    for venue, fotos in por_venue.items():
        medidas: dict[Decimal, list] = {}
        desdes, hastas = [], []
        usadas = fotos[-1:] if estadistica == "ultimo" else fotos  # en orden de ts, incluido el cero conocido
        for f in usadas:
            foto = medidas if estadistica == "media" else {}
            if bordes := _acumula(f, paso, foto):
                desdes.append(min(bordes))
                hastas.append(max(bordes))
            if foto is not medidas:
                medidas.update({n: usd for n, usd in foto.items() if n not in medidas or _total(usd) > _total(medidas[n])})
        if not medidas:
            continue
        desdes.sort()
        hastas.sort()
        if alcances := _alcances([_conocido(f, paso) for f in usadas], paso):
            cubre[venue], suyos = alcances
            if suyos:
                tramos[venue] = suyos
        for nivel, lados in medidas.items():
            celda = totales.setdefault(nivel, {"compra_usd": None, "venta_usd": None, "n": 0})
            celda["n"] += 1
            # las que empiezan en el o por debajo, menos las que acaban por debajo
            llegan = bisect_right(desdes, nivel) - bisect_left(hastas, nivel) if estadistica == "media" else 1
            for clave, usd in zip(("compra_usd", "venta_usd"), lados, strict=True):
                if usd is not None:
                    celda[clave] = (celda[clave] or 0) + usd / llegan
    niveles = []
    for nivel, celda in sorted(totales.items()):
        if celda["compra_usd"] or celda["venta_usd"]:
            for clave in ("compra_usd", "venta_usd"):
                if celda[clave] is not None:
                    celda[clave] = texto(celda[clave].quantize(Decimal("0.01"), rounding=ROUND_HALF_EVEN))
            niveles.append({"nivel": texto(nivel), **celda})
    return cubre, niveles


REGLA_CELDAS = (
    "tramos dice, por venue, los niveles [primero, ultimo] que se vieron enteros por los dos lados: alguna, los que vio "
    "alguna foto de la vela (varios tramos si no se tocan; un nivel entre dos tramos no lo vio ninguna), y todas, los que "
    "vieron todas (null si ninguno). Un nivel que no sale vale 0 conocido solo dentro de todas; dentro de alguna y fuera de "
    "todas valia 0 en las fotos que llegan y en las demas no se sabe; fuera de alguna, FALTA DATO. Dentro de un tramo, un "
    "lado null es que ninguna foto tuvo ordenes de ese lado ahi; un importe fuera de alguna (pasa a un paso grueso) es de fotos "
    "que solo conocian entero un lado del nivel. cubre es el tramo de alguna en que esta la ultima foto; un "
    "venue que esta en cubre y no en tramos tiene ese solo tramo, y lo vieron todas. ")
DIVISOR = {
    "media": "La media de cada venue divide por las fotos de la vela que llegan al nivel, no por todas.",
    "maximo": "El maximo de cada venue es el de las fotos de la vela que llegan al nivel.",
    "ultimo": "De cada venue cuenta solo la ultima foto: cubre es lo que vio.",
}


def _velas_mapa(filas: list[Any], vs: list[str], paso: Decimal, estadistica: str, a: datetime,
                duracion: timedelta, n_velas: int, esperadas: int) -> dict[str, Any]:
    por_vela = defaultdict(lambda: {v: [] for v in vs})
    for f in filas:
        if f["vela"] is not None:
            por_vela[f["vela"]][f["venue"]].append(f)
    velas, tramos = [], []
    celdas = faltan = 0
    cortados = False
    for k in range(n_velas):
        inicio = a + k * duracion
        grupos = por_vela[inicio]
        fotos = {v: sum(f["muestreada"] for f in grupos[v]) for v in vs}
        vistos: dict[str, Any] = {}
        cubre, niveles = _niveles_mapa(grupos, paso, estadistica, vistos)
        celdas += len(niveles)
        if celdas > TOPE_CELDAS:
            raise Peticion(f"mas de {TOPE_CELDAS} celdas: pide un paso mayor o un rango menor")
        estado = HECHO if 10 * min(fotos.values()) >= 9 * esperadas else FALTA_DATO
        ts = iso(inicio)
        if estado == FALTA_DATO:
            faltan += 1
            if tramos and tramos[-1]["hasta"] == ts:
                tramos[-1]["hasta"] = iso(inicio + duracion)
            elif len(tramos) < TOPE_HUECOS:
                tramos.append({"desde": ts, "hasta": iso(inicio + duracion), "estado": estado,
                               "motivo": "algun venue tiene menos del 90 % de las fotos esperadas"})
            else:
                cortados = True  # REV-2: la lista llega a TOPE_HUECOS y no lo decia
        velas.append({"ts": ts, "estado": estado, "fotos": fotos, "fotos_esperadas": esperadas,
                      "cubre": cubre, "tramos": vistos, "niveles": niveles})
    return {"estado": {"velas_hecho": n_velas - faltan, "velas_falta_dato": faltan},
            "tramos_sin_dato": tramos, **({"tramos_truncados": True} if cortados else {}), "celdas": celdas, "velas": velas}


async def mapa(conn: Any, *, symbol: str, desde: str | None, hasta: str | None, marco: str,
               paso: str | None, venues: str | None, estadistica: str = "media") -> dict[str, Any]:
    activo, vs = activo_de(symbol), venues_de(venues)
    base = PASOS[activo]
    p = paso_de(paso, base)
    if estadistica not in ("media", "maximo", "ultimo"):
        raise Peticion("estadistica tiene que ser media, maximo o ultimo")
    if marco not in MARCOS_S:
        raise Peticion(f"marco tiene que ser uno de {', '.join(MARCOS_S)}")
    segundos = MARCOS_S[marco]
    duracion = timedelta(seconds=segundos)
    a, b = instante(desde, "desde"), instante(hasta, "hasta")
    if b <= a or b - a > RANGO_FOTOS:
        raise Peticion(f"hasta tiene que ser posterior a desde, y la ventana maxima es {RANGO_FOTOS.days} dias")
    for nombre, t in (("desde", a), ("hasta", b)):
        if (t - ORIGEN) % duracion:
            raise Peticion(f"{nombre} tiene que caer en un borde de vela ({marco}, UTC)")
    n_velas = (b - a) // duracion
    if n_velas > TOPE_VELAS:
        raise Peticion(f"{n_velas} velas pasan el tope de {TOPE_VELAS}: pide un marco mayor o un rango menor")
    cada = _cada_mapa(segundos, n_velas, len(vs))
    esperadas = segundos // cada
    if estadistica == "ultimo" and cada > FOTO_S:  # la constante va escrita en cada fetch: asi la ve ARQUITECTURA/
        filas = await conn.fetch(MAPA_ULTIMO_SQL, activo, vs, a, b, cada, duracion, ORIGEN)
    else:
        filas = await conn.fetch(MAPA_SQL, activo, vs, a, b, cada, duracion, ORIGEN)
    primera, ultima = filas[0]["primera"], filas[0]["ultima"]
    matriz = await asyncio.to_thread(_velas_mapa, filas, vs, p, estadistica, a, duracion, n_velas, esperadas)
    return {**_cabecera("mapa del libro: liquidez en reposo por vela y nivel, suma de la estadistica de cada venue",
                        activo, p, base, vs, None, a, b),
            "marco": marco, "velas_alineadas": "date_bin sobre UTC: cada vela empieza en un multiplo del marco",
            "estadistica": estadistica, "cada_s": cada,
            "unidad": "USD = cantidad x centro del nivel fino; venues en USD, USDT o USDC sin convertir"
                      ". Total por lado y celda redondeado al centavo (empates al par)",
            "orden": ORDEN, "alcance": ALCANCE, "aviso": AVISO,
            "regla_celdas": REGLA_CELDAS + DIVISOR[estadistica],
            "dato_desde": iso(primera) if primera else None, "dato_desde_de": DATO_DESDE_DE, "ultimo_dato": iso(ultima) if ultima else None,
            "edad_s": _edad(datetime.now(UTC), ultima),
            "tope_celdas": TOPE_CELDAS, "tope_velas": TOPE_VELAS, "tope_fotos": TOPE_FOTOS_MAPA, **matriz}


async def _completos_desde(conn: Any, activo: str, a: datetime) -> datetime:
    """CAP-9 · desde cuando se guardan los minutos completos: libro.poda() los tira a los LIBRO_RETENTION_DAYS y deja los cortos. La poda va
    cada hora: si en la ventana queda alguno mas viejo, desde el."""
    corte = datetime.now(UTC) - timedelta(days=get_settings().LIBRO_RETENTION_DAYS)
    corte += (ORIGEN - corte) % timedelta(minutes=1)
    if a >= corte:
        return corte
    viejo = await conn.fetchval("SELECT min(ts) FROM libro_cobertura WHERE symbol = $1 AND segundos = 60 AND ts >= $2 AND ts < $3",
                                activo, a, corte)
    return viejo or corte


async def _nacio(conn: Any, activo: str, vs: list[str]) -> dict[str, datetime]:
    """CAP-10 · el primer minuto de cada serie: de antes no se esperaba ninguno. Un hueco suyo anterior tambien prueba que ya se seguia. La
    que no tiene ni una cosa ni la otra no sale."""
    return {f["venue"]: f["ts"] for f in await conn.fetch(
        """SELECT venue, min(ts) AS ts FROM (
                  SELECT v.venue, (SELECT min(ts) FROM libro_cobertura WHERE symbol = $1 AND venue = v.venue) AS ts
                    FROM unnest($2::text[]) AS v(venue)
                   UNION ALL
                  SELECT exchange, start_ts FROM data_gap WHERE feed = 'libro' AND symbol = $1 AND exchange = ANY($2::text[])) x
            WHERE ts IS NOT NULL GROUP BY venue""", activo, vs)}


async def cobertura(conn: Any, *, symbol: str, desde: str | None, hasta: str | None,
                    venues: str | None) -> dict[str, Any]:
    activo = activo_de(symbol)
    a, b = instante(desde, "desde"), instante(hasta, "hasta")
    ventana(a, b, RANGO_FOTOS)  # en minutos enteros, como la cobertura de ordenes: una fila es un minuto y no se parte
    vs = venues_de(venues)
    guarda, nacio = await _completos_desde(conn, activo, a), await _nacio(conn, activo, vs)
    completos_desde = {v: max(guarda, nacio.get(v, guarda)) for v in vs}
    filas = {f["venue"]: f for f in await conn.fetch(
        """SELECT venue, count(*) AS filas, count(*) FILTER (WHERE segundos = 60) AS completos,
                  sum(segundos)::bigint AS segundos, sum(fotos)::bigint AS fotos, sum(saltos)::bigint AS saltos,
                  sum(resincronizaciones)::bigint AS resincronizaciones, sum(reconexiones)::bigint AS reconexiones
             FROM libro_cobertura
            WHERE symbol = $1 AND venue = ANY($2::text[]) AND ts >= $3 AND ts < $4
            GROUP BY venue""", activo, vs, a, b)}
    huecos: dict[str, list[dict[str, Any]]] = {}
    for f in await conn.fetch(  # el tope, de cada venue, como en orderflow_lectura.cobertura (REV-2)
        """SELECT g.* FROM unnest($2::text[]) AS v(venue) CROSS JOIN LATERAL (
                  SELECT exchange, start_ts, end_ts, evidence_type, status FROM data_gap
                   WHERE feed = 'libro' AND symbol = $1 AND exchange = v.venue AND start_ts < $4 AND end_ts > $3
                   ORDER BY start_ts, end_ts, id LIMIT $5) g
            ORDER BY g.exchange, g.start_ts, g.end_ts""", activo, vs, a, b, TOPE_HUECOS + 1):
        huecos.setdefault(f["exchange"], []).append({
            "desde": iso(f["start_ts"]), "hasta": iso(f["end_ts"]), "evidencia": f["evidence_type"],
            "estado": f["status"]})
    claves = ("filas", "completos", "segundos", "fotos", "saltos", "resincronizaciones", "reconexiones")
    return {"que": "la cobertura del libro: por venue, minutos con fila, minutos completos (60 s con libro valido), "
                   "fotos, saltos de numeracion y huecos declarados en data_gap; un minuto incompleto se declara y no "
                   "se rellena", "symbol": activo, "desde": iso(a), "hasta": iso(b), "fotos_por_minuto_completo":
            60 // FOTO_S, "tope_huecos": TOPE_HUECOS, "completos_desde": iso(min(completos_desde.values())),
            "venues": [{"venue": v, "minutos_esperados": max(0, int((b - max(a, completos_desde[v])) // timedelta(minutes=1))),
                        **{k: int(filas[v][k]) if v in filas else 0 for k in claves},
                        "huecos_declarados": huecos.get(v, [])[:TOPE_HUECOS],
                        **({"huecos_truncados": True} if len(huecos.get(v, [])) > TOPE_HUECOS else {})} for v in vs]}


HONDA_ULTIMA_SQL = """SELECT DISTINCT ON (venue) * FROM libro_honda
                        WHERE symbol = $1 AND venue = ANY($2::text[]) AND ts > $3::timestamptz - interval '1 day' AND ts <= $3::timestamptz
                        ORDER BY venue, ts DESC"""
HONDA_RANGO_SQL = """SELECT * FROM libro_honda WHERE symbol = $1 AND venue = ANY($2::text[]) AND ts >= $3 AND ts < $4
                      ORDER BY ts, venue LIMIT $5"""


# Desde cuando `ts` es la hora de llegada (L45): su release quedo en produccion el 2026-12-22 a las 03:03Z, y dos minutos mas del
# reinicio. Lo unico que separa una fila de antes de una de ahora es CUANDO se guardo: de las de ahora, una de cada 5.000 llega
# justo en un multiplo de 5 s, y en las de antes el libro iba desde 0,084 s por delante de su ts (4.320 fotos de 140 del 2026-12-14).
L45_EN_PRODUCCION = datetime(2026, 12, 22, 3, 5, tzinfo=UTC)


def hora_de_foto(f: Any) -> datetime:
    """La hora contra la que se juzga una foto de un rango: la suya. Las de antes de L45 (L45_EN_PRODUCCION) llevan la hora
    PREVISTA, siempre en la rejilla de 5 s, y su libro es algo posterior: se juzgan en la de su libro, o los dias guardados
    saldrian sin niveles. Las demas, en la de su llegada caiga donde caiga: un venue con el reloj adelantado sale rancio en
    directo y al repetirlo (REV-3)."""
    vieja = f["ts"] < L45_EN_PRODUCCION and f["ts"].timestamp() % 5 == 0
    return max(f["ts"], f["ts_libro"]) if vieja else f["ts"]


def honda_fila(f: Any, ahora: datetime) -> dict[str, Any]:
    """Una foto honda servida. Rancia (mas de RANCIA_S entre la hora del venue y `ahora`): su hora y su alcance, SIN
    niveles: no cuenta como conocida."""
    r = libro_honda.rancia(f["ts_libro"], ahora)
    lado = {k: None if r or f[f"{k}_nivel"] is None else _lado(f[f"{k}_nivel"], list(f[f"{k}s"]))
            for k in ("compra", "venta")}
    return {"ts": iso(f["ts"]), "venue": f["venue"], "ts_libro": iso(f["ts_libro"]),
            "edad_s": round((ahora - f["ts_libro"]).total_seconds(), 3), "rancia": r, "fuente": f["fuente"],
            "paso": texto(f["paso"]), "cubo": texto(f["cubo"]), "precio": texto(f["precio"]),
            "vivo": {"compra": texto(f["vivo_compra"]), "venta": texto(f["vivo_venta"])},
            "alcance": {k: None if f[f"alcance_{k}"] is None else texto(f[f"alcance_{k}"]) for k in ("compra", "venta")},
            "compras": lado["compra"], "ventas": lado["venta"]}


async def honda(conn: Any, *, symbol: str, venues: str | None, desde: str | None, hasta: str | None,
                ahora: datetime | None = None) -> dict[str, Any]:
    """Sin rango: la ULTIMA foto honda de cada venue, rancia contra el reloj de la base. Con rango: las fotos del rango,
    cada una juzgada contra su propia hora (hora_de_foto)."""
    activo = activo_de(symbol)
    vs = [v for v in venues_de(venues) if v in {x.venue for x in libro_honda.FUENTES}]
    if (desde is None) != (hasta is None):
        raise Peticion("desde y hasta van juntos (o ninguno: la ultima foto de cada venue)")
    if desde is None:
        reloj = ahora or await conn.fetchval("SELECT now()")
        filas = await conn.fetch(HONDA_ULTIMA_SQL, activo, vs, reloj)
        salida = [honda_fila(f, reloj) for f in filas]
    else:
        a, b = instante(desde, "desde"), instante(hasta, "hasta")
        if b <= a or b - a > RANGO_FOTOS:
            raise Peticion(f"hasta tiene que ser posterior a desde, y la ventana maxima es {RANGO_FOTOS.days} dias")
        filas = await conn.fetch(HONDA_RANGO_SQL, activo, vs, a, b, TOPE_FOTOS + 1)
        if len(filas) > TOPE_FOTOS:
            raise Peticion(f"mas de {TOPE_FOTOS} fotos hondas: pide un rango menor o menos venues")
        salida = [honda_fila(f, hora_de_foto(f)) for f in filas]
    return {"que": "la capa HONDA del libro, aparte de lo vivo: por venue, la escalera al paso guardado desde el borde "
                   "del alcance vivo (vivo) hacia fuera, hasta +-2 % o el alcance de la foto REST (alcance)",
            "symbol": activo, "venues": vs, "rancia_s": libro_honda.RANCIA_S, "nivel": NIVEL, "orden": ORDEN,
            "unidad": "base", "frontera": HONDA_FRONTERA, "fotos": salida}


HONDA_FRONTERA = ("dentro del alcance vivo manda el websocket: compras.desde es el primer nivel por debajo de lo que "
                  "el vivo conocia entero, ventas.desde el primero por encima; si el vivo de ahora llega mas lejos, "
                  "se quitan los niveles que ya conoce (app/libro_honda.py: junta)")


async def referencia(conn: Any) -> dict[str, Any]:
    return {
        "que": "la referencia del libro: venues, canales, numeracion, foto, alcance, retencion, topes y relevo en vivo",
        "venues": [{"venue": v.venue, "mercado": v.mercado, "instrumentos": v.instrumentos, "canal": v.canal,
                    "numeracion": v.numeracion, "unidad": v.unidad} for v in VENUES.values()],
        "libro_valido": "sincronizado con su numeracion, con la conexion entregando y sin cruzar; un salto, un libro "
                        "cruzado o fuera de su alcance lo invalida: deja de fotografiarse y de publicarse hasta "
                        "resincronizar, y ese tiempo no cuenta como cobertura",
        "foto": {"cada_s": FOTO_S, "pasos": {k: texto(v) for k, v in PASOS.items()},
                 "paso_base_orderflow": {k: texto(v) for k, v in sorted((await pasos(conn)).items())},
                 "banda_niveles_por_lado": BANDA, "nivel": NIVEL, "orden": ORDEN, "alcance": ALCANCE,
                 "unidad": "base (OKX swap: contratos x ctVal; Deribit BTC/ETH: USD / precio del nivel)"},
        "cobertura": f"por minuto, segundos con libro valido; un minuto completo tiene {60 // FOTO_S} fotos; los "
                     "incompletos se declaran en data_gap (feed libro, metodo libro_sin_cobertura)",
        "retencion_dias": get_settings().LIBRO_RETENTION_DAYS,
        "topes": {"fotos": TOPE_FOTOS, "rango_dias": RANGO_FOTOS.days, "huecos": TOPE_HUECOS,
                  "clientes_vivo": TOPE_CLIENTES, "niveles_vivo": RELEVO_NIVELES},
        "vivo": {"ruta": "/api/libro/vivo (websocket)", "relevo": f"NOTIFY {CANAL} desde el colector, como mucho cada "
                 f"{RELEVO_S} s por libro; la API escucha con una conexion y reparte, siempre lo ultimo de cada venue",
                 "parametros": "symbol, venues, paso (multiplo del paso base), niveles (1-"
                               f"{RELEVO_NIVELES}, por omision {NIVELES_VIVO})",
                 "horas": "ts_libro_ms (hora del venue), recibido_ms (llego al colector), emitido_ms (salio del "
                          "colector), api_ms (llego a la API): epoch en ms"},
        "honda": {"ruta": "/api/libro/honda (symbol, venues; desde y hasta para un rango)", "tabla": "libro_honda",
                  "cada_s": libro_honda.HONDA_S, "escalonadas": True, "rancia_s": libro_honda.RANCIA_S,
                  "tope_precio": f"+-{texto(libro_honda.TOPE * 100)} %", "frontera": HONDA_FRONTERA,
                  "cubo": "un cubo agrupado vale si PARTE el paso: [P, P + cubo), el cubo divide al paso y cada "
                          "precio es multiplo del cubo (medido en cada foto: mcd de las diferencias de sus precios)",
                  "fuentes": [{"venue": x.venue, "activo": x.activo, "url": x.url, "lados": [
                      {"b": "compra", "a": "venta"}[k] for k, g in x.agrupa.items() if g != "techo"]}
                      for x in libro_honda.FUENTES],
                  "fuera": libro_honda.FUERA, "retencion_dias": get_settings().LIBRO_RETENTION_DAYS,
                  "topes": {"fotos": TOPE_FOTOS, "rango_dias": RANGO_FOTOS.days}},
        "aviso": AVISO,
    }


# --------------------------------------------------------------------------------------------- el libro vivo
class Cliente:
    """Un websocket: lo ultimo de cada venue que le toca, sin cola. Si va lento, se salta lo viejo (es una escalera)."""

    def __init__(self, activo: str, venues: list[str]) -> None:
        self.activo, self.venues = activo, set(venues)
        self.pendientes: dict[str, dict[str, Any]] = {}
        self.hay = asyncio.Event()

    def pon(self, d: dict[str, Any]) -> None:
        if d.get("s") == self.activo and d.get("v") in self.venues:
            self.pendientes[d["v"]] = d
            self.hay.set()


class Relevo:
    """UNA conexion por proceso que escucha el NOTIFY del colector y reparte a los clientes."""

    def __init__(self) -> None:
        self.clientes: set[Cliente] = set()
        self.ultimo: dict[tuple[str, str], dict[str, Any]] = {}
        self.estado = "sin escuchar"
        self.tarea: asyncio.Task[None] | None = None

    def reserva(self) -> Cliente | None:
        """Una plaza, o None si no queda. Mira y apunta sin ceder el control: dos altas no ven la misma plaza libre.
        La plaza es el propio Cliente en `clientes`; hasta que se acepta no tiene activo y no recibe avisos."""
        if len(self.clientes) >= TOPE_CLIENTES:
            return None
        cliente = Cliente("", [])
        self.clientes.add(cliente)
        return cliente

    def arranca(self, dsn: str) -> None:
        if self.tarea is None or self.tarea.done():
            self.tarea = asyncio.create_task(self._escucha(dsn), name="libro-relevo")

    def _aviso(self, _conn: Any, _pid: int, _canal: str, carga: str) -> None:
        try:
            d = json.loads(carga)
        except ValueError:
            return
        d["l"] = int(time.time() * 1000)
        self.ultimo[(d.get("v"), d.get("s"))] = d
        for c in list(self.clientes):
            c.pon(d)

    async def _escucha(self, dsn: str) -> None:
        while True:
            conn = None
            try:
                conn = await asyncpg.connect(dsn=dsn, server_settings={"application_name": "coinalyze-api-libro"})
                await conn.add_listener(CANAL, self._aviso)
                self.estado = "escuchando"
                while True:
                    await asyncio.sleep(10)
                    await asyncio.wait_for(conn.fetchval("SELECT 1"), timeout=10)
            except asyncio.CancelledError:
                raise
            except Exception as exc:  # noqa: BLE001 - se reintenta; mientras, los clientes lo ven en el latido
                self.estado = f"caido: {type(exc).__name__}"
                LOGGER.warning("libro_relevo_caido error=%s: %s", type(exc).__name__, exc)
            finally:
                if conn is not None:
                    with contextlib.suppress(Exception):
                        await conn.close()
            self.ultimo.clear()  # sin escuchar no se sabe que es lo ultimo: nada se sirve como vivo
            await asyncio.sleep(3)


RELEVO = Relevo()


def _escalera(pares: list[list[str]], mejor: Decimal, base: Decimal, n: int, paso: Decimal, niveles: int,
              abajo: bool) -> list[list[str]]:
    """Los niveles del aviso (al paso base, solo los que tienen cantidad; n CONOCIDOS desde el mejor) al `paso` del
    cliente, sin el nivel grueso del borde que el aviso no cubre entero, y como mucho `niveles`."""
    desde = nivel_de(mejor, base)
    denso = [Decimal(0)] * n
    for nivel, q in pares:
        k = int(abs(Decimal(nivel) - desde) / base)
        if k < n:
            denso[k] = Decimal(q)
    r = reagrega(desde, denso, base, paso, abajo)
    if r is None:
        return []
    inicio, qs = r
    return [[texto(inicio - i * paso if abajo else inicio + i * paso), texto(q)] for i, q in enumerate(qs[:niveles])]


def mensaje(d: dict[str, Any], base: Decimal, paso: Decimal, niveles: int) -> dict[str, Any]:
    if "x" in d:
        return {"tipo": "sin_libro", "venue": d.get("v"), "symbol": d.get("s"), "motivo": d["x"],
                "emitido_ms": d.get("e"), "api_ms": d.get("l")}
    compra, venta = Decimal(d["b"]), Decimal(d["a"])
    return {"tipo": "libro", "venue": d["v"], "symbol": d["s"], "ts_libro_ms": d["t"], "recibido_ms": d["r"],
            "emitido_ms": d["e"], "api_ms": d["l"], "compra": d["b"], "venta": d["a"], "paso": texto(paso),
            "compras": _escalera(d["c"], compra, base, int(d["kc"]), paso, niveles, True),
            "ventas": _escalera(d["w"], venta, base, int(d["kv"]), paso, niveles, False)}


def parametros(query: dict[str, str], bases: dict[str, Decimal]) -> tuple[str, list[str], Decimal, int]:
    sobran = sorted(set(query) - {"symbol", "venues", "paso", "niveles"})
    if sobran:
        raise Peticion(f"parametros no reconocidos: {', '.join(sobran)}. Admitidos: symbol, venues, paso, niveles")
    activo = activo_de(query.get("symbol") or "")
    vs = venues_de(query.get("venues"))
    paso = paso_de(query.get("paso"), bases[activo])
    try:
        niveles = int(query.get("niveles") or NIVELES_VIVO)
    except ValueError as exc:
        raise Peticion("niveles tiene que ser un entero") from exc
    if not 1 <= niveles <= RELEVO_NIVELES:
        raise Peticion(f"niveles tiene que estar entre 1 y {RELEVO_NIVELES} (lo que trae el relevo al paso base)")
    return activo, vs, paso, niveles


async def rechaza(ws: WebSocket, status: int, motivo: str) -> None:
    """Un apreton que no se puede honrar: HTTP `status` con su porque (si el servidor no sabe, cierre 1008)."""
    try:
        await ws.send_denial_response(JSONResponse(status_code=status, content={"detail": motivo}))
    except RuntimeError:
        await ws.close(code=1008, reason=motivo[:120])


async def vivo(ws: WebSocket, pool: asyncpg.Pool, dsn: str, prohibido: str | None) -> None:
    """El libro vivo de un activo por websocket: un mensaje `inicio`, despues un `libro` por venue cada vez que el
    colector publica (lo ultimo; si el cliente va lento se salta lo viejo), `sin_libro` cuando un libro deja de ser
    valido y un `latido` cada LATIDO_S sin avisos."""
    if prohibido:
        await rechaza(ws, 403, prohibido)
        return
    cliente = RELEVO.reserva()  # antes de ceder el control, y se devuelve salga por donde salga
    try:
        await _atiende(ws, pool, dsn, cliente)
    finally:
        RELEVO.clientes.discard(cliente)


class SinBase(Exception):
    """La base no dio los pasos base en ESPERA_BASE_S. Clase propia: un TimeoutError puede venir tambien de la conexion."""


async def _lee_bases(pool: asyncpg.Pool) -> dict[str, Decimal]:
    async with pool.acquire() as conn:
        return await pasos(conn)


async def _se_va(ws: WebSocket) -> None:
    """Vuelve cuando el cliente corta. Antes de aceptar solo pueden llegar el alta y el corte."""
    while (await ws.receive())["type"] != "websocket.disconnect":
        pass


async def _bases_o_nada(ws: WebSocket, pool: asyncpg.Pool) -> dict[str, Decimal] | None:
    """Los pasos base, o None si el cliente se fue mientras se esperaba. SinBase a los ESPERA_BASE_S: con el pool parado,
    pool.acquire() espera mas (ESPERA_API_S). Nada de esto espera a que se cancele lo pedido: la plaza se devuelve ya."""
    pide = asyncio.create_task(_lee_bases(pool))
    tareas = [pide]
    try:
        hechas, _ = await asyncio.wait(tareas, timeout=AVISO_IDA_S)
        if not hechas:
            tareas.append(asyncio.create_task(_se_va(ws)))
            hechas, _ = await asyncio.wait(tareas, timeout=ESPERA_BASE_S - AVISO_IDA_S,
                                           return_when=asyncio.FIRST_COMPLETED)
        if pide in hechas:
            return pide.result()
        if hechas:
            tareas[1].result()  # si escuchar fallo, que se vea: no es un cliente que se fue
            return None
        raise SinBase
    finally:
        for tarea in tareas:
            tarea.cancel()


async def _atiende(ws: WebSocket, pool: asyncpg.Pool, dsn: str, cliente: Cliente | None) -> None:
    """vivo() con la plaza ya decidida. `cliente` None: no quedaba; unos parametros malos se siguen diciendo antes."""
    sin_plaza = f"ya hay {TOPE_CLIENTES} clientes del libro vivo"
    try:
        bases = await _bases_o_nada(ws, pool)
    except SinBase:
        RELEVO.clientes.discard(cliente)  # antes de contestar: escribir el rechazo tambien puede tardar
        await rechaza(ws, 503, sin_plaza if cliente is None else
                      f"la base no contesto en {ESPERA_BASE_S:g} s: el libro vivo no se pudo abrir")
        return
    except SinConexion:
        RELEVO.clientes.discard(cliente)
        await rechaza(ws, 503, sin_plaza if cliente is None else "la base no da conexion: el libro vivo no se pudo abrir")
        return
    if bases is None:
        return
    try:
        activo, vs, paso, niveles = parametros(dict(ws.query_params), bases)
    except Peticion as exc:
        await rechaza(ws, 422, str(exc))
        return
    if cliente is None:
        await rechaza(ws, 503, sin_plaza)
        return
    await ws.accept()
    RELEVO.arranca(dsn)
    cliente.activo, cliente.venues = activo, set(vs)
    base = bases[activo]
    try:
        await ws.send_json({"tipo": "inicio", "symbol": activo, "venues": vs, "paso": texto(paso),
                            "paso_base": texto(base), "niveles": niveles, "relevo": RELEVO.estado,
                            "as_of": iso(datetime.now(UTC))})
        for (v, s), d in list(RELEVO.ultimo.items()):
            if s == activo and v in vs:
                cliente.pon(d)
        while True:
            try:
                await asyncio.wait_for(cliente.hay.wait(), timeout=LATIDO_S)
            except TimeoutError:
                await ws.send_json({"tipo": "latido", "relevo": RELEVO.estado, "as_of": iso(datetime.now(UTC))})
                continue
            cliente.hay.clear()
            lote, cliente.pendientes = cliente.pendientes, {}
            for d in lote.values():
                # el aviso es UNO para todos los clientes: cada forma (paso, niveles) se calcula una vez
                hecho = d.setdefault("_m", {})
                if (paso, niveles) not in hecho:
                    hecho[(paso, niveles)] = json.dumps(mensaje(d, base, paso, niveles), separators=(",", ":"))
                await ws.send_text(hecho[(paso, niveles)])
    except (WebSocketDisconnect, RuntimeError, ConnectionError):
        pass


# --------------------------------------------------------------------------------------------- OF-4b: el vivo por GET
# OF-4b (campana 145) · EL LIBRO VIVO SIN WEBSOCKET. El nginx de 140 no deja pasar el websocket (sin Upgrade en
# `location /`): la pantalla sondea esto cada segundo. Es lo ULTIMO que la API oyo del relevo -el mismo mensaje que
# mandaria el websocket, por venue- y no toca la base por peticion: los pasos base se leen UNA vez por proceso.
BASES: dict[str, Decimal] = {}
SIN_DATO = ("la API no ha oido todavia este libro en el relevo (escucha desde la primera peticion del libro vivo; un "
            "libro valido se publica en cuanto cambia)")


async def ultimo(pool: asyncpg.Pool, dsn: str, query: dict[str, str]) -> dict[str, Any]:
    if not BASES:
        async with pool.acquire() as conn:
            BASES.update(await pasos(conn))
    activo, vs, paso, niveles = parametros(query, BASES)
    RELEVO.arranca(dsn)
    base, ahora_ms = BASES[activo], int(time.time() * 1000)
    libros = []
    for v in vs:
        d = RELEVO.ultimo.get((v, activo))
        if d is None:
            libros.append({"tipo": "sin_dato", "venue": v, "symbol": activo, "motivo": SIN_DATO})
            continue
        hecho = d.setdefault("_r", {})  # el aviso es UNO para todos: cada forma (paso, niveles) se calcula una vez
        if (paso, niveles) not in hecho:
            hecho[(paso, niveles)] = mensaje(d, base, paso, niveles)
        libros.append({**hecho[(paso, niveles)], "edad_ms": ahora_ms - d["l"]})
    return {"que": "el libro VIVO por GET: por venue, lo ultimo que la API oyo del relevo (lo mismo que manda el "
                   "websocket), o sin_dato si aun no lo oyo; edad_ms = desde que llego a la API",
            "symbol": activo, "venues": vs, "paso": texto(paso), "paso_base": texto(base), "niveles": niveles,
            "relevo": RELEVO.estado, "libros": libros}
