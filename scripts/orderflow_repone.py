"""OF-1 REPONE: repone los minutos del order-flow que el servicio declaro incompletos, desde el historico PUBLICO de cada
venue (sin claves), con un contraste previo contra minutos que el servicio si oyo enteros.

USO (en 140, como el servicio: User=coinalyze, /opt/coinalyze/current, /etc/coinalyze/coinalyze.env; sin --dsn toma el
suyo):
  .venv/bin/python scripts/orderflow_repone.py [--dsn DSN] --desde 2026-12-04T23:00Z --hasta 2026-12-05T16:00Z
        [--venue okx_swap --venue bitget_usdt ...] [--contraste 5] [--escribe]

  sin --escribe   lista lo que haria (por venue y activo: minutos, el primero y el ultimo) y CONTRASTA si se le da
                  --contraste N. No escribe nada.
  --contraste N   (por defecto 5) por venue y activo, los N minutos anteriores al primero del hueco que el servicio dejo
                  ENTEROS (60 s, definitivos; hasta 6 h antes) se reconstruyen desde la fuente y se comparan CELDA A
                  CELDA con orderflow_celda. Un venue en el que un solo minuto no cuadra NO se escribe y se dice.
  --escribe       contrasta primero (N >= 1) y escribe solo los venues que cuadran.

Que minutos: los de las filas de data_gap feed=orderflow, detection_source=app.orderflow, status=unrecoverable, y los
de orderflow_cobertura con segundos < 60 y definitivos; nunca uno con 60, nunca uno que el servicio aun pueda
reescribir (cerrado hace menos de REESCRIBE_S).

Escritura, por minuto y en UNA transaccion, con el cerrojo de la suma horaria (app.orderflow.HORA_CERROJO):
  - quita la marca de su hora en orderflow_hora_hecha: la suma la rehace el servicio;
  - DELETE + INSERT de las celdas de ese (minuto, venue, activo), con la definicion del servicio: interpreta() con el
    mensaje EN VIVO equivalente a cada fila historica, nivel_de() y los filtros de Almacen.anade;
  - su cobertura a 60 s con las operaciones de la fuente (definitivo);
  - las grandes (>= config/orderflow.json) con app.orderflow.GRANDES_SQL: ON CONFLICT DO NOTHING; el id es el del vivo
    (bybit_spot no: su fichero numera por dia; las que ya estaban se reconocen por contenido);
  - la cinta NO (retencion de 48 h);
  - la MARCA DE ORIGEN: la fila de data_gap que cubre el minuto acumula en recovery_metadata.repone la fuente y los
    conteos, y pasa a status=recovered (recovered_by=scripts.orderflow_repone) cuando TODOS sus minutos estan repuestos.
    Un minuto sin fila (parcial suelto) deja una fila propia de 1 min, ya recovered. Un minuto en vivo nunca esta
    dentro de una fila de data_gap de app.orderflow con 60 s: el que lo esta, salio de aqui. Sin cambio de esquema.

Bybit publica el fichero de un dia al dia siguiente: los dias que aun no estan se dicen (PENDIENTE) y quedan para otra
corrida, que completa sin duplicar (lo repuesto ya tiene 60 s y no se vuelve a elegir). Salida: 0 hecho, 1 algun
contraste no cuadra, 2 queda algo pendiente.
"""
from __future__ import annotations

import argparse
import asyncio
import gzip
import io
import json
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable, Iterable, Iterator
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app import orderflow as OF  # noqa: E402

FUENTE = "scripts.orderflow_repone"
URL_BINANCE = {"binance_spot": "https://api.binance.com/api/v3/aggTrades",
               "binance_usdm": "https://fapi.binance.com/fapi/v1/aggTrades"}
URL_OKX = "https://www.okx.com/api/v5/market/history-trades"
URL_COINBASE = "https://api.exchange.coinbase.com/products/{}/trades"
URL_BITGET = "https://api.bitget.com/api/v2/mix/market/fills-history"
URL_DERIBIT = "https://www.deribit.com/api/v2/public/get_last_trades_by_instrument_and_time"
URL_BYBIT = {"bybit_linear": "https://public.bybit.com/trading/{i}/{i}{d}.csv.gz",
             "bybit_spot": "https://public.bybit.com/spot/{i}/{i}_{d}.csv.gz"}
# Pausa entre peticiones, por venue, por debajo del limite publico de cada una (citado en la entrega).
PAUSA_S = {"binance_spot": 0.1, "binance_usdm": 0.6, "okx_spot": 0.12, "okx_swap": 0.12, "coinbase_spot": 0.15,
           "bitget_usdt": 0.12, "deribit_perp": 0.1, "bybit_spot": 0, "bybit_linear": 0}
TROZO_MS = 10 * 60_000   # las fuentes que paginan hacia atras se juntan y ordenan por trozos de 10 min
IDS_PROPIOS = {"bybit_spot"}
VENTANA_PREVIOS = timedelta(hours=6)

PASOS_SQL = "SELECT symbol, paso FROM orderflow_paso"
GAPS_SQL = """
SELECT id, exchange AS venue, symbol, start_ts, end_ts, status, recovery_metadata FROM data_gap
 WHERE feed = 'orderflow' AND detection_source = 'app.orderflow' AND status = 'unrecoverable'
   AND exchange = ANY($1::text[]) AND start_ts < $3 AND end_ts > $2
 ORDER BY exchange, symbol, start_ts"""
COB_SQL = """
SELECT ts, venue, symbol, segundos, operaciones, definitivo FROM orderflow_cobertura
 WHERE venue = ANY($1::text[]) AND ts >= $2 AND ts < $3"""
PREVIOS_SQL = """
SELECT ts FROM orderflow_cobertura
 WHERE venue = $1 AND symbol = $2 AND ts < $3 AND ts >= $3 - interval '6 hours' AND segundos = 60 AND definitivo
 ORDER BY ts DESC LIMIT $4"""
CELDAS_LEE_SQL = """
SELECT nivel, compra_base, venta_base, compra_usd, venta_usd, compras, ventas FROM orderflow_celda
 WHERE symbol = $1 AND ts = $2 AND venue = $3"""
GRANDES_LEE_SQL = """
SELECT ts, precio, base, compra FROM orderflow_grande
 WHERE venue = $1 AND symbol = $2 AND ts >= $3 AND ts < $3 + interval '1 minute'"""
BORRA_SQL = "DELETE FROM orderflow_celda WHERE symbol = $1 AND ts = $2 AND venue = $3"
CELDAS_SQL = """INSERT INTO orderflow_celda(ts,venue,symbol,nivel,compra_base,venta_base,compra_usd,venta_usd,
                                            compras,ventas)
   SELECT * FROM unnest($1::timestamptz[],$2::text[],$3::text[],$4::numeric[],$5::numeric[],
                        $6::numeric[],$7::numeric[],$8::numeric[],$9::int[],$10::int[])"""
COBERTURA_SQL = """
INSERT INTO orderflow_cobertura(ts,venue,symbol,segundos,operaciones,definitivo) VALUES ($1,$2,$3,60,$4,true)
ON CONFLICT (symbol,ts,venue) DO UPDATE SET segundos = 60, operaciones = EXCLUDED.operaciones, definitivo = true,
                                            escrito = now()"""
GAP_REPUESTO_SQL = """
UPDATE data_gap SET
  recovery_metadata = recovery_metadata || jsonb_build_object('repone', $2::jsonb),
  recovery_attempts = recovery_attempts + 1, last_recovery_attempt_at = now(),
  status = CASE WHEN $3 THEN 'recovered' ELSE status END,
  recovered_at = CASE WHEN $3 THEN now() ELSE recovered_at END,
  recovered_by = CASE WHEN $3 THEN $4 ELSE recovered_by END,
  resolution_reason = CASE WHEN $3 THEN $5 ELSE resolution_reason END
 WHERE id = $1 AND status = 'unrecoverable'"""
GAP_SUELTO_SQL = """
INSERT INTO data_gap(feed,feed_class,exchange,market,symbol,granularity,start_ts,end_ts,evidence_type,
                     detection_reason,detection_source,status,resolved_at,recovered_at,recovered_by,
                     resolution_reason,recovery_metadata)
VALUES ('orderflow','event_stream',$1,$2,$3,'event',$4::timestamptz,$4::timestamptz + interval '1 minute','disconnect',
        $5,$6,'recovered',now(),now(),$6,'repuesto desde el historico publico del venue, con contraste previo',
        jsonb_build_object('repone', $7::jsonb))
ON CONFLICT DO NOTHING"""
RAZON = "repuesto desde el historico publico del venue (scripts/orderflow_repone.py), con contraste previo"


class Pendiente(Exception):
    """La fuente aun no publica ese dia (Bybit: el fichero de un dia sale al siguiente)."""


def lee_json(texto: str | bytes) -> Any:
    """Como el servicio: las cantidades con decimales quedan en Decimal, nunca en float."""
    return json.loads(texto, parse_float=Decimal)


def _json(valor: Any) -> dict:
    """jsonb: asyncpg lo da en texto; el doble de las pruebas, ya en dict."""
    return (json.loads(valor) if isinstance(valor, str) else valor) or {}


def _vivo(venue: str, msg: dict) -> list[OF.Op]:
    """La fila historica, vestida como el mensaje EN VIVO de esa operacion, por el MISMO interpreta() del servicio."""
    return OF.interpreta(venue, json.dumps(msg, default=str))


# ------------------------------------------------------------------------------------------------------- la red
class Red:
    def __init__(self, intentos: int = 8) -> None:
        self.intentos = intentos
        self.peticiones = 0

    def _abre(self, url: str) -> Any:
        req = urllib.request.Request(url, headers={"User-Agent": "coinalyze-orderflow-repone/1"})
        for i in range(self.intentos):
            try:
                self.peticiones += 1
                return urllib.request.urlopen(req, timeout=60)
            except urllib.error.HTTPError as e:
                if e.code not in (418, 429) and e.code < 500 or i == self.intentos - 1:
                    raise
                espera = float(e.headers.get("Retry-After") or 2 ** i)
            except (urllib.error.URLError, TimeoutError):
                if i == self.intentos - 1:
                    raise
                espera = 2 ** i
            time.sleep(min(espera, 120))
        raise RuntimeError("inalcanzable")

    def json(self, url: str, params: dict, pausa: float = 0.0) -> Any:
        with self._abre(f"{url}?{urllib.parse.urlencode(params)}") as r:
            datos = lee_json(r.read())
        time.sleep(pausa)
        return datos

    def lineas(self, url: str) -> Iterator[str] | None:
        try:
            r = self._abre(url)
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return None
            raise
        return io.TextIOWrapper(gzip.GzipFile(fileobj=r), encoding="ascii")


# ---------------------------------------------------------------------------------------------------- las fuentes
# Cada una: (red, venue, activo, ini_ms, fin_ms) -> Op de [ini_ms, fin_ms) EN ORDEN de minuto.
def binance(red: Any, venue: str, activo: str, ini: int, fin: int) -> Iterator[OF.Op]:
    """aggTrades: startTime/endTime (< 1 h) hasta la primera, despues fromId. Mismo agregado que el stream @aggTrade."""
    inst, url, pausa = OF.MERCADOS[venue].instrumentos[activo], URL_BINANCE[venue], PAUSA_S[venue]
    t = ini
    while t < fin:
        lote = red.json(url, {"symbol": inst, "startTime": t, "endTime": min(t + 3_600_000, fin) - 1, "limit": 1000},
                        pausa)
        if not lote:
            t += 3_600_000
            continue
        while lote:
            for x in lote:
                if int(x["T"]) >= fin:
                    return
                yield from _vivo(venue, {"data": {**x, "e": "aggTrade", "s": inst}})
            lote = red.json(url, {"symbol": inst, "fromId": int(lote[-1]["a"]) + 1, "limit": 1000}, pausa)
        return


def _trozos(ini: int, fin: int) -> Iterator[tuple[int, int]]:
    for a in range(ini, fin, TROZO_MS):
        yield a, min(a + TROZO_MS, fin)


def okx(red: Any, venue: str, activo: str, ini: int, fin: int) -> Iterator[OF.Op]:
    """history-trades, de la mas nueva hacia atras: type=2 (por ts) la primera, type=1 (por tradeId) despues; 100 por
    peticion. El canal trades en vivo AGREGA: un mensaje por orden agresora y precio, con la suma de sz y el tradeId
    de la ULTIMA (medido 12-05 contra tres grandes de 140). Se agregan igual las seguidas con mismo ts, lado y px.
    LIMITE (medido 12-05 contra el footprint de 140, SOL 12-04 23:00-23:02Z): el volumen cuadra nivel a nivel, el
    numero de operaciones NO (okx_spot vivo 993, crudas 1682, agregadas asi 812): history-trades no trae la orden
    agresora, que es la clave del canal en vivo. El contraste falla por eso y OKX no se escribe."""
    inst, pausa = OF.MERCADOS[venue].instrumentos[activo], PAUSA_S[venue]
    for a, b in _trozos(ini, fin):
        filas, params = [], {"instId": inst, "type": 2, "after": b, "limit": 100}
        while True:
            r = red.json(URL_OKX, params, pausa)
            if r.get("code") != "0":
                raise RuntimeError(f"okx {inst}: {str(r)[:200]}")
            data = r["data"]
            filas += [x for x in data if a <= int(x["ts"]) < b]
            if not data or min(int(x["ts"]) for x in data) < a:
                break
            params = {"instId": inst, "type": 1, "after": data[-1]["tradeId"], "limit": 100}
        filas.sort(key=lambda x: int(x["tradeId"]))
        grupos: list[dict] = []
        for x in filas:
            g = grupos[-1] if grupos else None
            if g and (g["ts"], g["side"], Decimal(g["px"])) == (x["ts"], x["side"], Decimal(x["px"])) \
                    and int(x["tradeId"]) == int(g["tradeId"]) + 1:
                g["sz"], g["tradeId"] = str(Decimal(g["sz"]) + Decimal(x["sz"])), x["tradeId"]
            else:
                grupos.append(dict(x))
        for g in grupos:
            yield from _vivo(venue, {"arg": {"channel": "trades", "instId": inst}, "data": [g]})


def coinbase(red: Any, venue: str, activo: str, ini: int, fin: int) -> Iterator[OF.Op]:
    """/products/<p>/trades: trade_id correlativo por producto; after=X da las de id < X (1000 como mucho). Se busca por
    biseccion el primer id con hora >= ini y se avanza de 1000 en 1000. side es el del MAKER, como en matches."""
    prod, pausa = OF.MERCADOS[venue].instrumentos[activo], PAUSA_S[venue]
    url = URL_COINBASE.format(prod)

    def hora(fila: dict) -> int:
        return OF._ms_iso(fila["time"])

    lo, hi = 1, int(red.json(url, {"limit": 1}, pausa)[0]["trade_id"]) + 1
    while lo < hi:
        mid = (lo + hi) // 2
        r = red.json(url, {"limit": 1, "after": mid + 1}, pausa)
        if r and hora(r[0]) >= ini:
            hi = mid
        else:
            lo = mid + 1
    k = lo
    while True:
        pagina = red.json(url, {"limit": 1000, "after": k + 1000}, pausa)
        if not pagina:
            return
        for x in sorted(pagina, key=lambda x: int(x["trade_id"])):
            t = hora(x)
            if t >= fin:
                return
            if t >= ini:
                yield from _vivo(venue, {"type": "match", "product_id": prod, **x})
        k += 1000


def bitget(red: Any, venue: str, activo: str, ini: int, fin: int) -> Iterator[OF.Op]:
    """fills-history (USDT-FUTURES): de la mas nueva hacia atras dentro de [startTime, endTime], 1000 por peticion,
    idLessThan para la siguiente. side llega 'Buy'/'Sell'; en vivo, en minusculas."""
    inst, pausa = OF.MERCADOS[venue].instrumentos[activo], PAUSA_S[venue]
    for a, b in _trozos(ini, fin):
        filas: list[dict] = []
        params = {"symbol": inst, "productType": "USDT-FUTURES", "startTime": a, "endTime": b - 1, "limit": 1000}
        while True:
            r = red.json(URL_BITGET, params, pausa)
            if r.get("code") != "00000":
                raise RuntimeError(f"bitget {inst}: {str(r)[:200]}")
            if not r["data"]:
                break
            filas += r["data"]
            params = {**params, "idLessThan": r["data"][-1]["tradeId"]}
        for x in sorted(filas, key=lambda x: (int(x["ts"]), int(x["tradeId"]))):
            yield from _vivo(venue, {"action": "update", "arg": {"instType": "USDT-FUTURES", "channel": "trade",
                                                                 "instId": inst},
                                     "data": [{**x, "side": str(x["side"]).lower()}]})


def deribit(red: Any, venue: str, activo: str, ini: int, fin: int) -> Iterator[OF.Op]:
    """get_last_trades_by_instrument_and_time, ascendente, 1000 por peticion; la siguiente empieza en el ultimo ms (sin
    repetir sus trade_id). Precio y amount llegan como NUMERO: se leen en Decimal, como el servicio."""
    inst, pausa = OF.MERCADOS[venue].instrumentos[activo], PAUSA_S[venue]
    t, vistos = ini, set()
    while True:
        r = red.json(URL_DERIBIT, {"instrument_name": inst, "start_timestamp": t, "end_timestamp": fin - 1,
                                   "count": 1000, "sorting": "asc"}, pausa)["result"]
        trades = r["trades"]
        nuevos = [x for x in trades if x["trade_id"] not in vistos]
        for x in nuevos:
            yield from _vivo(venue, {"jsonrpc": "2.0", "method": "subscription",
                                     "params": {"channel": f"trades.{inst}.100ms", "data": [x]}})
        if not r.get("has_more") or not trades:
            return
        ultimo = int(trades[-1]["timestamp"])
        if ultimo == t and not nuevos:
            raise RuntimeError(f"deribit {inst}: mas de 1000 operaciones en el ms {t}")
        vistos = {x["trade_id"] for x in trades if int(x["timestamp"]) == ultimo} | (vistos if ultimo == t else set())
        t = ultimo


def bybit(red: Any, venue: str, activo: str, ini: int, fin: int) -> Iterator[OF.Op]:
    """Ficheros diarios de public.bybit.com (un dia se publica al siguiente; si no esta: Pendiente).
    trading (lineal): timestamp en s con decimales, side Buy/Sell, size en base, trdMatchID = el i del vivo.
    spot: id (correlativo DEL DIA, no el del vivo), timestamp en ms, side en minusculas: id propio 'fichero:<dia>:<id>'."""
    inst = OF.MERCADOS[venue].instrumentos[activo]
    dia = datetime.fromtimestamp(ini / 1000, UTC).date()
    while dia <= datetime.fromtimestamp((fin - 1) / 1000, UTC).date():
        d = dia.isoformat()
        it = red.lineas(URL_BYBIT[venue].format(i=inst, d=d))
        if it is None:
            raise Pendiente(d)
        cab = next(it).strip().split(",")
        for linea in it:
            c = linea.strip().split(",")
            if venue == "bybit_linear":
                if cab[:7] != ["timestamp", "symbol", "side", "size", "price", "tickDirection", "trdMatchID"]:
                    raise RuntimeError(f"bybit {d}: cabecera inesperada {cab}")
                ts, x = int(Decimal(c[0]) * 1000), {"s": inst, "S": c[2], "v": c[3], "p": c[4], "i": c[6]}
            else:
                if not (cab[0] == "id" and cab[1].startswith("timestamp") and cab[2:5] == ["price", "volume", "side"]):
                    raise RuntimeError(f"bybit {d}: cabecera inesperada {cab}")
                ts, x = int(c[1]), {"s": inst, "S": c[4].capitalize(), "v": c[3], "p": c[2], "i": f"fichero:{d}:{c[0]}"}
            if ts < ini:
                continue
            if ts >= fin:
                return
            yield from _vivo(venue, {"topic": f"publicTrade.{inst}", "data": [{"T": ts, **x}]})
        dia += timedelta(days=1)


FUENTES: dict[str, Callable[..., Iterator[OF.Op]]] = {
    "binance_spot": binance, "binance_usdm": binance, "okx_spot": okx, "okx_swap": okx, "coinbase_spot": coinbase,
    "bitget_usdt": bitget, "deribit_perp": deribit, "bybit_linear": bybit, "bybit_spot": bybit}
DOC = {
    "binance_spot": URL_BINANCE["binance_spot"], "binance_usdm": URL_BINANCE["binance_usdm"], "okx_spot": URL_OKX,
    "okx_swap": URL_OKX, "coinbase_spot": URL_COINBASE.format("<producto>"), "bitget_usdt": URL_BITGET,
    "deribit_perp": URL_DERIBIT, "bybit_linear": "https://public.bybit.com/trading/",
    "bybit_spot": "https://public.bybit.com/spot/"}


# ------------------------------------------------------------------------------------------- lo puro: que y como
def minutos_de(g: dict) -> list[datetime]:
    """Los minutos que toca una fila de data_gap: desde el del start_ts (truncado) hasta antes de end_ts."""
    m, out = g["start_ts"].replace(second=0, microsecond=0), []
    while m < g["end_ts"]:
        out.append(m)
        m += timedelta(minutes=1)
    return out


def elige(gaps: Iterable[dict], cob: dict, desde: datetime, hasta: datetime,
          ahora: datetime) -> dict[tuple[str, str], list[datetime]]:
    """Minutos a reponer por (venue, activo): los de las filas de data_gap del servicio y los parciales definitivos de
    orderflow_cobertura, sin los que ya tienen 60 s y sin los que el servicio aun puede reescribir.
    `cob`: (venue, activo, ts) -> (segundos, definitivo)."""
    limite = ahora - timedelta(seconds=60 + OF.REESCRIBE_S)
    out: dict[tuple[str, str], set[datetime]] = {}
    for g in gaps:
        out.setdefault((g["venue"], g["symbol"]), set()).update(m for m in minutos_de(g) if desde <= m < hasta)
    for (v, a, ts), (seg, definitivo) in cob.items():
        if seg < 60 and definitivo and desde <= ts < hasta:
            out.setdefault((v, a), set()).add(ts)
    res = {}
    for clave, ms in out.items():
        lista = sorted(m for m in ms if m <= limite and cob.get((*clave, m), (0, True))[0] < 60)
        if lista:
            res[clave] = lista
    return res


@dataclass
class Acum:
    celdas: dict[Decimal, list[Any]] = field(default_factory=dict)
    ids: set[str] = field(default_factory=set)
    ops: int = 0
    descartadas: int = 0
    grandes: list[tuple[Any, ...]] = field(default_factory=list)


def por_minuto(ops: Iterable[OF.Op], ini: int, fin: int, paso: Decimal, umbral: Decimal,
               venue: str) -> Iterator[tuple[int, Acum]]:
    """[ini, fin) en s de epoch -> (minuto, Acum) de CADA minuto, con los filtros de Almacen.anade (precio, base y usd
    > 0, sin repetir id en el minuto). Una fuente que vuelve a un minuto ya cerrado es un error, no se reordena."""
    actual, acc = ini, Acum()
    for op in ops:
        m = op.ts_ms // 60_000 * 60
        if m < ini:
            continue
        if m < actual:
            raise RuntimeError(f"{venue}: la fuente vuelve atras ({op.ts_ms} tras el minuto {actual})")
        while m > actual and actual < fin:
            yield actual, acc
            actual, acc = actual + 60, Acum()
        if m >= fin:
            break
        if op.precio <= 0 or op.base <= 0 or op.usd <= 0 or not op.precio.is_finite():
            acc.descartadas += 1
            continue
        if op.id in acc.ids:
            continue
        acc.ids.add(op.id)
        nivel = OF.nivel_de(op.precio, paso)
        c = acc.celdas.setdefault(nivel, [OF.ZERO, OF.ZERO, OF.ZERO, OF.ZERO, 0, 0])
        if op.compra:
            c[0] += op.base
            c[2] += op.usd
            c[4] += 1
        else:
            c[1] += op.base
            c[3] += op.usd
            c[5] += 1
        acc.ops += 1
        if op.usd >= umbral:
            acc.grandes.append((OF.EPOCH + timedelta(milliseconds=op.ts_ms), venue, op.activo, op.precio, op.base,
                                op.usd, op.compra, op.id, umbral))
    while actual < fin:
        yield actual, acc
        actual, acc = actual + 60, Acum()


def _tramos(minutos: list[datetime]) -> list[tuple[datetime, datetime]]:
    """Minutos ordenados -> tramos seguidos [desde, hasta)."""
    out: list[list[datetime]] = []
    for m in minutos:
        if out and out[-1][1] == m:
            out[-1][1] = m + timedelta(minutes=1)
        else:
            out.append([m, m + timedelta(minutes=1)])
    return [(a, b) for a, b in out]


def _ms(t: datetime) -> int:
    return int(t.timestamp() * 1000)


def reconstruye(red: Any, venue: str, activo: str, minutos: list[datetime], paso: Decimal,
                umbral: Decimal) -> Iterator[tuple[datetime, Acum]]:
    for a, b in _tramos(minutos):
        ops = FUENTES[venue](red, venue, activo, _ms(a), _ms(b))
        for m, acc in por_minuto(ops, int(a.timestamp()), int(b.timestamp()), paso, umbral, venue):
            yield datetime.fromtimestamp(m, UTC), acc


def _cuadra(acc: Acum, filas: list) -> str | None:
    base = {Decimal(f["nivel"]): [f["compra_base"], f["venta_base"], f["compra_usd"], f["venta_usd"], f["compras"],
                                  f["ventas"]] for f in filas}
    if base == acc.celdas:
        return None
    if base.keys() == acc.celdas.keys() and all(base[n][:4] == acc.celdas[n][:4] for n in base):
        vivo, fuente = (sum(c[4] + c[5] for c in x.values()) for x in (base, acc.celdas))
        return f"volumen exacto en los {len(base)} niveles, operaciones NO: vivo {vivo} fuente {fuente}"
    for n in sorted(set(base) | set(acc.celdas)):
        if base.get(n) != acc.celdas.get(n):
            return f"nivel {n}: vivo {base.get(n)} fuente {acc.celdas.get(n)} ({len(base)} vs {len(acc.celdas)} niveles)"
    return "?"


# ---------------------------------------------------------------------------------------------------- la corrida
async def contrasta(db: Any, red: Any, venue: str, primeros: dict[str, datetime], n: int, pasos: dict,
                    umbral: dict) -> dict:
    """Los N minutos enteros anteriores al hueco, por activo, celda a celda contra orderflow_celda."""
    inf: dict[str, Any] = {"cuadra": True, "minutos": 0, "difieren": []}
    for activo, primero in sorted(primeros.items()):
        previos = sorted(f["ts"] for f in await db.fetch(PREVIOS_SQL, venue, activo, primero, n))
        if len(previos) < n:
            inf["cuadra"] = False
            inf["difieren"].append(f"{activo}: solo {len(previos)} de {n} minutos enteros en las 6 h anteriores")
            continue
        for m, acc in reconstruye(red, venue, activo, previos, pasos[activo], umbral[activo]):
            if m not in previos:
                continue
            inf["minutos"] += 1
            dif = _cuadra(acc, await db.fetch(CELDAS_LEE_SQL, activo, m, venue))
            if dif:
                inf["cuadra"] = False
                inf["difieren"].append(f"{activo} {m.isoformat()}: {dif}")
    return inf


async def repone(db: Any, red: Any, venues: Iterable[str], desde: datetime, hasta: datetime, *, contraste_n: int,
                 escribe: bool, ahora: datetime | None = None, log: Callable[[str], None] = print) -> dict:
    venues = tuple(venues)
    ahora = ahora or datetime.now(UTC)
    umbral = OF.carga_config()["grandes_usd"]
    pasos = {f["symbol"]: Decimal(f["paso"]) for f in await db.fetch(PASOS_SQL)}
    gaps = await db.fetch(GAPS_SQL, list(venues), desde, hasta)
    # la cobertura de TODO lo que tocan las filas del hueco, no solo de la ventana: una fila se da por repuesta
    # cuando todos sus minutos tienen 60 s, esten o no en esta corrida
    cob_desde = min([desde, *(g["start_ts"].replace(second=0, microsecond=0) for g in gaps)])
    cob_hasta = max([hasta, *(g["end_ts"] for g in gaps)])
    filas_cob = await db.fetch(COB_SQL, list(venues), cob_desde, cob_hasta)
    cob = {(f["venue"], f["symbol"], f["ts"]): (f["segundos"], f["definitivo"]) for f in filas_cob}
    oidas = {(f["venue"], f["symbol"], f["ts"]): f["operaciones"] for f in filas_cob}
    elegidos = elige(gaps, cob, desde, hasta, ahora)
    inf: dict[str, Any] = {"contraste": {}, "minutos": [], "pendientes": [], "elegidos": {}, "menos": []}
    for (v, a), ms in sorted(elegidos.items()):
        inf["elegidos"][f"{v}/{a}"] = len(ms)
        log(f"{v} {a}: {len(ms)} minutos por reponer, {ms[0].isoformat()} .. {ms[-1].isoformat()}")
    if escribe and contraste_n < 1:
        raise ValueError("--escribe exige un contraste previo (--contraste N, N >= 1)")
    for venue in venues:
        mios = {a: ms for (v, a), ms in elegidos.items() if v == venue}
        if not mios:
            continue
        if contraste_n:
            c = inf["contraste"][venue] = await contrasta(db, red, venue, {a: ms[0] for a, ms in mios.items()},
                                                          contraste_n, pasos, umbral)
            log(f"{venue}: contraste {'cuadra' if c['cuadra'] else 'NO CUADRA'} ({c['minutos']} minutos)"
                + "".join(f"\n    {d}" for d in c["difieren"][:10]))
            if not c["cuadra"]:
                log(f"{venue}: NO se escribe")
                continue
        if not escribe:
            continue
        for activo, ms in sorted(mios.items()):
            try:
                llenos = {ts for (v, a, ts), (seg, _) in cob.items() if (v, a) == (venue, activo) and seg >= 60}
                oidos = {ts for (v, a, ts), n in oidas.items() if (v, a) == (venue, activo) and n}
                await _escribe(db, red, venue, activo, ms, gaps, llenos, oidos, pasos[activo], umbral[activo], inf,
                               log)
            except Pendiente as p:
                inf["pendientes"].append(f"{venue} {activo} {p}")
                log(f"{venue} {activo}: PENDIENTE, la fuente aun no publica el dia {p}; se completa en otra corrida")
    return inf


def _contiene(acc: Acum, filas: list) -> str | None:
    """Lo que el servicio oyo de un minuto parcial es un SUELO: cada celda viva tiene que estar en la de la fuente con
    sus seis valores <=. Si no, a la fuente le falta algo y ese minuto no se escribe."""
    for f in filas:
        n = Decimal(f["nivel"])
        vivo = [f["compra_base"], f["venta_base"], f["compra_usd"], f["venta_usd"], f["compras"], f["ventas"]]
        fuente = acc.celdas.get(n)
        if fuente is None or any(v > s for v, s in zip(vivo, fuente, strict=True)):
            return f"nivel {n}: vivo {vivo} fuente {fuente}"
    return None


async def _escribe(db: Any, red: Any, venue: str, activo: str, minutos: list[datetime], gaps: list, llenos: set,
                   oidos: set, paso: Decimal, umbral: Decimal, inf: dict, log: Callable[[str], None]) -> None:
    """`llenos`: los minutos de (venue, activo) que ya tienen 60 s; se le anade cada minuto repuesto. Una fila de
    data_gap pasa a recovered cuando todos sus minutos estan en `llenos` (un minuto puede estar en varias filas:
    una desconexion dentro de una parada; se anotan todas). `oidos`: los minutos parciales con operaciones en vivo,
    que la fuente tiene que contener (_contiene)."""
    mercado = OF.MERCADOS[venue].mercado
    filas = {g["id"]: g for g in gaps if (g["venue"], g["symbol"]) == (venue, activo)}
    cuenta = {gid: dict(_json(g["recovery_metadata"]).get("repone") or {"repuestos": 0, "operaciones": 0})
              for gid, g in filas.items()}
    suyos = {gid: minutos_de(g) for gid, g in filas.items()}
    elegidos = set(minutos)
    for m, acc in reconstruye(red, venue, activo, minutos, paso, umbral):
        if m not in elegidos:
            continue
        if m in oidos:
            falta = _contiene(acc, await db.fetch(CELDAS_LEE_SQL, activo, m, venue))
            if falta:
                inf["menos"].append(f"{venue} {activo} {m.isoformat()}: {falta}")
                log(f"{venue} {activo} {m.isoformat()}: la fuente trae MENOS que el vivo ({falta}); NO se escribe")
                continue
        grandes = acc.grandes
        if venue in IDS_PROPIOS and grandes:
            ya = {(f["ts"], f["precio"], f["base"], f["compra"]) for f in await db.fetch(GRANDES_LEE_SQL, venue,
                                                                                         activo, m)}
            grandes = [g for g in grandes if (g[0], g[3], g[4], g[6]) not in ya]
        gids = [i for i, ms in suyos.items() if m in ms]
        meta = {"fuente": DOC[venue], "venue": venue, "minuto": m.isoformat()}
        async with db.transaction():
            await db.execute(OF.HORA_CERROJO)
            await db.execute(OF.DESMARCA_SQL, [activo], [m], [venue])
            await db.execute(BORRA_SQL, activo, m, venue)
            if acc.celdas:
                await db.execute(CELDAS_SQL, *map(list, zip(*[(m, venue, activo, n, *c) for n, c in acc.celdas.items()],
                                                             strict=True)))
            await db.execute(COBERTURA_SQL, m, venue, activo, acc.ops)
            if grandes:
                await db.execute(OF.GRANDES_SQL, *map(list, zip(*grandes, strict=True)))
            if not gids:
                await db.execute(GAP_SUELTO_SQL, venue, mercado, activo, m,
                                 f"orderflow: minuto parcial de {venue} repuesto", FUENTE,
                                 json.dumps({**meta, "minutos": 1, "repuestos": 1, "operaciones": acc.ops}))
            llenos.add(m)
            for gid in gids:
                k = cuenta[gid]
                k.update(fuente=DOC[venue], minutos=len(suyos[gid]), repuestos=k["repuestos"] + 1,
                         operaciones=k["operaciones"] + acc.ops, ultimo=m.isoformat())
                completo = all(x in llenos for x in suyos[gid])
                await db.execute(GAP_REPUESTO_SQL, gid, json.dumps(k), completo, FUENTE, RAZON)
        inf["minutos"].append({"venue": venue, "activo": activo, "ts": m.isoformat(), "operaciones": acc.ops,
                               "grandes": len(grandes), "escrito": True})
        if len(inf["minutos"]) % 60 == 0:
            log(f"{venue} {activo}: repuesto hasta {m.isoformat()} ({acc.ops} operaciones en ese minuto)")


def codigo(inf: dict) -> int:
    if any(not c["cuadra"] for c in inf["contraste"].values()) or inf["menos"]:
        return 1
    return 2 if inf["pendientes"] else 0


def _momento(texto: str) -> datetime:
    t = datetime.fromisoformat(texto.replace("Z", "+00:00"))
    return t if t.tzinfo else t.replace(tzinfo=UTC)


async def _main(args: argparse.Namespace) -> int:
    import asyncpg

    if not args.dsn:
        from app.config import get_settings

        args.dsn = get_settings().pg_dsn
    conn = await asyncpg.connect(args.dsn)
    try:
        await conn.execute("SET TIME ZONE 'UTC'")
        inf = await repone(conn, Red(), args.venue or OF.VENUES_CELDA, _momento(args.desde), _momento(args.hasta),
                           contraste_n=args.contraste, escribe=args.escribe)
    finally:
        await conn.close()
    hechos: dict[str, int] = {}
    for m in inf["minutos"]:
        hechos[m["venue"]] = hechos.get(m["venue"], 0) + 1
    print(json.dumps({"elegidos": inf["elegidos"], "repuestos": hechos, "pendientes": inf["pendientes"],
                      "contraste": {v: {"cuadra": c["cuadra"], "minutos": c["minutos"]}
                                    for v, c in inf["contraste"].items()}}, indent=1))
    return codigo(inf)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--dsn", help="por defecto el del servicio: app.config.get_settings().pg_dsn (su EnvironmentFile)")
    ap.add_argument("--desde", required=True)
    ap.add_argument("--hasta", required=True)
    ap.add_argument("--venue", action="append", choices=sorted(FUENTES), help="uno o varios; por defecto los nueve")
    ap.add_argument("--contraste", type=int, default=5, metavar="N")
    ap.add_argument("--escribe", action="store_true")
    return asyncio.run(_main(ap.parse_args()))


if __name__ == "__main__":
    sys.exit(main())
