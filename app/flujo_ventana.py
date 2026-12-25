"""Que se puede sumar de una ventana de flujo, minuto a minuto (CAP-3). Una regla para todos los que suman filas de 5 s.

QUE DICE UNA FILA DE 5 s QUE FALTA. Los colectores escriben la de cada bolsa solo si hubo operaciones, y la del total («combined») si
cada bolsa tiene la suya o se la oyo callar la ventana entera (COMB1, app/escucha.py). Asi que:
  - falta la de una bolsa y esta la del total: esa bolsa callaba. Es un cero probado;
  - esta la de una bolsa y falta la del total: de la otra no se sabe nada. No es un cero;
  - no hay ninguna de las tres: callaron las dos o no se oyo a ninguna. Lo dicen los de al lado (`_callan`).

LO QUE FALTA AL FINAL (CAP-8). Que otra moneda hable prueba que la conexion vivia, no que esta callara. Son cuatro cosas y se dicen distinto:
  - silencio confirmado: detras hay una operacion suya, o el total del minuto dice 60 s y no trae ni una mas. Entera, y es un cero medido;
  - silencio inferido: se oia a otra moneda y detras no hay nada suyo. No es entera: silence_unconfirmed;
  - captura perdida: no se oyo a nadie, o a una bolsa sola, o el total dice menos de 60 s. No es entera: internal_gap o agg_minutes_short;
  - fila que aun puede llegar: los MARGEN segundos de antes de la lectura no se piden. Se sirve, y end_gap_seconds dice cuanto falta.

LA REGLA. Un minuto cerrado con su total de 1 min sale de el si dice 60 segundos; y de las filas de 5 s, si juntas tienen ya todas sus
operaciones, que es lo que prueba que lo que falta es silencio. Con menos de 60 es corto, aunque esten las doce: un corte de 3 s deja una
fila corta y no la quita. Sin total -aun no escrito, o que no se pudo escribir- hace falta que cada fila de 5 s este o que se pruebe
el silencio. Lo mismo para el principio de la ventana que no llena su minuto, y para la cola. Un solo minuto sin saber y la ventana no es entera.

LO QUE SE PERDONA (V-12, el operador el 2026-12-24). Los segundos que faltan en minutos cortos -cerrados, con su total, que dice cuantos oyo-
si juntos no pasan del 2 % de la ventana (COBERTURA_MINIMA, app/metrics.py). Ese minuto da lo que mas operaciones tenga, su total o sus filas
de 5 s, nunca la suma; y la ventana va entera, pero dice agg_minutes_short y cuantos segundos le faltan. No se perdona, por larga que sea la
ventana, un minuto sin total cuyo silencio no se prueba, un total que no sabe cuanto oyo, ni un hueco en la cola.

Los umbrales de hueco que habia salian de la propia ventana: un hueco de 645 s entre 50 filas subia el p99 y se perdonaba a si mismo.

DONDE NO MANDA. Lo que las filas de 5 s no alcanzan se sirve solo con totales de 1 min, y ahi COBERTURA_MINIMA la cuenta quien los suma (lo
exige K83): aqui solo se mira su cola en vivo."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from math import ceil
from typing import Any

import asyncpg

from app.config import REALTIME_STALE_SECONDS, WS_SYMBOL_MAP
from app.escucha import CALLADA_MONEDA_S, MERCADOS
from app.metrics import cobertura_suficiente

TOTAL = "combined"
MINUTO_DE = {"spot_trades_realtime": "spot_trades_agg", "futures_trades_realtime": "futures_trades_agg"}
CUBO, MINUTO = timedelta(seconds=5), timedelta(minutes=1)
ORIGEN = datetime.fromisoformat("2000-01-01T00:00:00+00:00")
# Lo que puede tardar la fila de una ventana de 5 s: el volcado, y la prueba de que la otra bolsa callaba. Es la vara de siempre de la cola.
MARGEN = timedelta(seconds=REALTIME_STALE_SECONDS)
# Dos bolsas calladas a la vez mas que esto no se creen: es lo que el colector le cree a una moneda (180 s).
CALLADAS = int(CALLADA_MONEDA_S) // 5
# Por encima de LARGA se mira antes hasta donde llegan las filas de 5 s; de lo que no alcanzan basta leer la ultima hora, o desde el ultimo total.
LARGA, COLA = 4 * 3600, 3600
# De peor a mejor sabido, con las palabras que ya usaba la respuesta (scalp_logic._flow_coverage_reason).
RAZONES = ("span_incomplete", "internal_gap", "silence_unconfirmed", "agg_minutes_missing", "agg_coverage_unknown", "agg_minutes_short")


def evento_hasta(corte: str) -> str:
    """Z3-27: el cubo de 5 s cuyo ultimo evento pasa del corte queda FUERA, la misma condicion que scalp_context.
    `ts` es el INICIO del cubo: con ts <= corte, sus operaciones aun pueden ser posteriores al corte."""
    # en un SELECT aparte: se calcula una vez y no en cada fila (en 4 h de cubos era la mitad de la lectura)
    return f"last_event_ms <= (SELECT (EXTRACT(EPOCH FROM {corte}::timestamptz)*1000)::bigint)"


def ultimo_cubo(tabla: str, corte: str) -> str:
    """SLA-N7: el inicio del ultimo cubo de 5 s que cuenta en `corte`, UNO para las tres series. El que contiene el corte solo
    entra si entra su fila combinada; juzgado venue a venue, el que ya no opero despues lo contaba y la combinada no."""
    return (f"SELECT COALESCE(MAX(ts),{corte}::timestamptz-interval '5 seconds') AS ts FROM {tabla}"
            f" WHERE symbol=$1 AND exchange='combined' AND venue_count=2 AND ts > {corte}::timestamptz-interval '5 seconds' AND ts <= {corte}::timestamptz AND {evento_hasta(corte)}")


@dataclass(frozen=True)
class Ventana:
    alcanza: bool  # las filas de 5 s llegan hasta su principio
    entera: bool  # no hay un minuto sin saber (si no alcanza, solo se ha mirado la cola)
    del_total: tuple[datetime, ...] = ()  # los minutos cerrados que da su total de 1 min
    razon: str | None = None  # por que no es entera; o, siendolo, agg_minutes_short si se le perdonan segundos
    faltan_s: int = 0  # los segundos perdonados


@dataclass
class _Serie:
    lo: datetime | None = None
    hi: datetime | None = None
    hasta: datetime | None = None  # el ultimo total, si las filas de 5 s lo alcanzan
    filas: dict[datetime, tuple[int, int]] = field(default_factory=dict)  # minuto -> filas de 5 s, operaciones
    totales: dict[datetime, tuple[int, float | None]] = field(default_factory=dict)  # minuto -> operaciones, segundos oidos
    faltan: dict[datetime, str] = field(default_factory=dict)  # minuto cerrado que no se sabe -> por que
    cortos: dict[datetime, int] = field(default_factory=dict)  # minuto cerrado cuyo total dice menos de 60 s -> los que le faltan
    del_total: list[datetime] = field(default_factory=list)  # minuto cerrado que da su total: tiene mas operaciones que sus filas


def _al_minuto(t: datetime) -> datetime:
    return t - (t - ORIGEN) % MINUTO


class Juicio:
    """Lo leido de una tabla de 5 s y de su total de 1 min, y lo que de ahi se puede decir de cada ventana que acaba en `corte`.

    Se juzga la serie del total. Donde esta entera lo estan las dos bolsas: cada cubo suyo es la fila de cada una o su silencio probado. Las
    de cada bolsa solo se leen en los minutos en que el total falla (`malos`)."""

    def __init__(self, tabla: str, symbol: str, corte: datetime) -> None:
        self.tabla, self.symbol, self.corte = tabla, symbol, corte
        self.debe = corte - CUBO
        self.cuadran: set[datetime] = set()  # minutos con sus doce filas y un total de 60 s que no tiene ni una operacion mas
        self.hueco: float | None = None
        self.sumas: dict[int, dict[str, Any]] = {}  # segundos -> lo que suman sus filas de 5 s
        self.minutos: list[datetime] = []  # de la ventana mas larga, los que no cuadran
        self.malos: list[datetime] = []
        self.series: dict[str, _Serie] = {TOTAL: _Serie()}
        self.cubos: dict[datetime, Any] = {}

    def pon_reloj(self, reloj: datetime) -> None:
        """Pasado el margen, la fila tiene que estar. En vivo el margen acaba en el corte; en una lectura del pasado hace mucho que acabo."""
        self.debe = min(self.corte, reloj - MARGEN) - CUBO

    @property
    def cerrado(self) -> datetime:
        """Lo mismo que `ultimo_cubo`: el cubo que contiene el corte cuenta para las tres series, o para ninguna."""
        return max(self.series[TOTAL].hi or self.corte - CUBO, self.corte - CUBO)

    def _ultimo(self, bolsa: str) -> datetime | None:
        """Lo ultimo que se sabe de esa bolsa: una fila suya, o un total."""
        return max((x.hi for x in (self.series[bolsa], self.series[TOTAL]) if x.hi), default=None)

    def _ultimo_total(self, bolsa: str) -> datetime | None:
        return max((*self.cuadran, *self.series[bolsa].totales), default=None)

    def _pide(self, bolsa: str, desde: datetime, hasta: datetime) -> list[datetime]:
        """Los cubos de [desde, hasta) que tienen que estar: detras hay otros, o ya paso el margen."""
        tope, primero = max(self._ultimo(bolsa) or self.debe, self.debe), desde + (ORIGEN - desde) % CUBO
        return [t for i in range(12) if (t := primero + i * CUBO) < hasta and t <= tope]

    def _completo(self, bolsa: str, minuto: datetime) -> bool:
        if minuto in self.cuadran:
            return True
        filas = self.series[bolsa].filas.get(minuto, (0, 0))[0]
        return filas >= 12 or filas >= len(self._pide(bolsa, minuto, minuto + MINUTO))

    def sin_probar(self, bolsas: Sequence[str]) -> list[datetime]:
        """Los minutos sin total y con cubos de menos, y los tres de cada lado: los unicos que hay que leer fila a fila."""
        minutos = {m for bolsa in bolsas for m in (self.minutos if bolsa == TOTAL else self.malos)
                   if m not in self.series[bolsa].totales and not self._completo(bolsa, m)}
        lados = int(CALLADA_MONEDA_S) // 60
        return sorted({m + i * MINUTO for m in minutos for i in range(-lados, lados + 1)})

    def _callan(self, cubo: datetime) -> bool | None:
        """¿Un cubo sin ninguna fila de esta moneda es silencio de las dos bolsas? Lo es si a las dos se las oia -otra moneda tiene ahi su
        total- y el tramo mudo tiene a cada lado un cubo con total: las operaciones llegan en orden, y tras la siguiente no queda ninguna
        por llegar. Con una bolsa sin total a un lado, la otra venia tarde o cortada: False, se perdio.
        None: al final, sin una operacion suya detras, el silencio solo se infiere (CAP-8). La que lo prueba puede ser posterior al corte: en
        una lectura del pasado ya esta escrita, como lo esta el total de su minuto. Dice que callaba; sumar, no suma nada."""
        tope, mudos = max(self._ultimo(TOTAL) or self.debe, self.debe), 0
        for t, paso in ((cubo, -CUBO), (cubo + CUBO, CUBO)):
            while (fila := self.cubos.get(t)) is None or not fila["total"]:
                mudos += 1
                if fila is None or fila["binance"] or fila["bybit"] or mudos > CALLADAS:  # None: ahi no se oyo a nadie
                    return None if t > tope else False
                t += paso
        return True

    def _que_falta(self, bolsa: str, desde: datetime, hasta: datetime) -> str | None:
        """De un minuto, o de un trozo suyo: None si esta cada cubo de [desde, hasta) o se prueba que en el que falta no hubo operaciones.
        Si no, internal_gap, o silence_unconfirmed si todo lo que falta es un silencio que solo se infiere."""
        if self._completo(bolsa, _al_minuto(desde)):
            return None
        inferido = None
        for cubo in self._pide(bolsa, desde, hasta):
            fila = self.cubos.get(cubo)
            if fila is not None and (fila["total"] or (bolsa != TOTAL and fila[bolsa])):
                continue
            if (callan := self._callan(cubo)) is False:
                return "internal_gap"
            if callan is None:
                inferido = "silence_unconfirmed"
        return inferido

    def decide(self, bolsa: str = TOTAL) -> None:
        """Cada minuto cerrado, una vez: sirven sus filas de 5 s, sirve su total, o no se sabe."""
        x, ceros = self.series[bolsa], self.series[TOTAL].totales
        total_hi = self._ultimo_total(bolsa)
        for m in self.minutos if bolsa == TOTAL else self.malos:
            if m + MINUTO > self.corte:
                break
            total, operaciones = x.totales.get(m), x.filas.get(m, (0, 0))[1]
            if total is None:
                entero = m in ceros and ceros[m][1] is not None and ceros[m][1] >= 60
                if bolsa != TOTAL and not operaciones and entero:
                    continue  # esta el total y la suya no: callaba
                if falta := self._que_falta(bolsa, m, m + MINUTO):
                    x.faltan[m] = "agg_minutes_missing" if total_hi and m <= total_hi else falta
            elif total[1] is None:
                x.faltan[m] = "agg_coverage_unknown"
            else:
                if total[1] < 60:
                    x.cortos[m] = 60 - int(total[1])
                if operaciones < total[0]:
                    x.del_total.append(m)

    def ventana(self, segundos: int, bolsa: str = TOTAL) -> Ventana:
        """La que acaba en el corte. Lo que no llena un minuto -su principio, y el minuto en curso- solo lo pueden dar las filas de 5 s."""
        x, inicio, ultimo = self.series[bolsa], self.corte - timedelta(seconds=segundos), self._ultimo(bolsa)
        alcanza = x.lo is not None and x.lo <= inicio
        # y si lo ultimo que se sabe es de antes de su principio, no se ha leido nada de ella: el margen de la cola no es un silencio probado
        if ultimo is None or ultimo < max(self.corte - MARGEN, inicio):
            return Ventana(alcanza, False, (), "span_incomplete")
        if not alcanza:  # lo cerrado lo juzga la cuenta de segundos de sus totales
            if x.hasta is None:
                return Ventana(False, False, (), "agg_minutes_missing")
            inicio = max(inicio, x.hasta + MINUTO)
        # el milisegundo: un corte puesto justo antes de un borde (app/ventana_corta.py) no mete en la ventana el minuto de antes
        en_curso, primero = _al_minuto(self.corte), _al_minuto(inicio + timedelta(milliseconds=1))
        razones, faltan_s = [], 0
        if primero < inicio:
            # a su minuto le falta algo: sin total, puede ser fuera de la ventana; con el, no se sabe donde
            falta = primero < en_curso and (primero in x.del_total or primero in x.faltan)
            if falta and (primero in x.totales or self._que_falta(bolsa, inicio, primero + MINUTO)):
                razones.append("agg_minutes_short" if primero in x.cortos else x.faltan.get(primero, "internal_gap"))
            if primero in x.cortos:  # y con todo lo que se oyo: le faltan esos segundos, o los que caen dentro de la ventana
                faltan_s = min(x.cortos[primero], ceil((primero + MINUTO - inicio).total_seconds()))
            primero += MINUTO
        faltan_s += sum(s for m, s in x.cortos.items() if m >= primero)
        if faltan_s and not cobertura_suficiente(segundos - faltan_s, segundos):
            razones.append("agg_minutes_short")
        razones += [razon for m, razon in x.faltan.items() if m >= primero]
        if cola := self._que_falta(TOTAL if en_curso not in self.malos else bolsa, max(inicio, en_curso), self.corte):
            razones.append(cola)
        if razones:
            return Ventana(alcanza, False, (), min(razones, key=RAZONES.index))
        return Ventana(alcanza, True, tuple(m for m in x.del_total if m >= primero) if alcanza else (), "agg_minutes_short" if faltan_s else None, faltan_s)


async def _cubos(conn: asyncpg.Connection, juicio: Juicio, bolsas: Sequence[str]) -> None:
    """Fila a fila, los minutos que no se prueban con su cuenta: quien tiene fila en cada cubo, y si se oia a alguna otra moneda."""
    dudosos = juicio.sin_probar(bolsas)
    if not dudosos:
        return
    propias = [(juicio.symbol, bolsa) for bolsa in (*MERCADOS, TOTAL)]
    monedas = WS_SYMBOL_MAP.values() if juicio.tabla.startswith("spot") else WS_SYMBOL_MAP
    propias += [(s, TOTAL) for s in dict.fromkeys(monedas) if s != juicio.symbol]
    for f in await conn.fetch(
        f"""
        SELECT t.ts,bool_or(s.symbol=$1 AND s.exchange='binance') AS binance,bool_or(s.symbol=$1 AND s.exchange='bybit') AS bybit,
               bool_or(s.symbol=$1 AND s.exchange='combined') AS total  -- las tres en falso: la fila es de otra moneda
        FROM unnest($2::timestamptz[]) AS m(minuto) CROSS JOIN unnest($3::text[],$4::text[]) AS s(symbol,exchange) CROSS JOIN LATERAL (
          SELECT r.ts FROM {juicio.tabla} r WHERE r.symbol=s.symbol AND r.exchange=s.exchange AND (s.exchange <> 'combined' OR r.venue_count=2)
            AND r.ts >= m.minuto AND r.ts < m.minuto+interval '1 minute'  -- y los de detras del corte: solo dicen si callaba (_callan)
          ORDER BY r.ts LIMIT 12  -- las que caben; y sin el, el plan generico recorre los cubos de todas las monedas: 80 ms en vez de 1
        ) t GROUP BY t.ts
        """,
        juicio.symbol, dudosos, [s for s, _ in propias], [e for _, e in propias],
    ):
        juicio.cubos[f["ts"]] = f


@dataclass
class Leido:
    """Lo que juzga una ventana, para quien ya lo leyo en su propia sentencia: desde `desde_minuto`, y con la hora de la base."""

    reloj: datetime
    filas: list[tuple[datetime, int]]  # las de 5 s del total: su inicio y sus operaciones
    totales: list[tuple[datetime, int, float | None]]  # los de 1 min: su minuto, sus operaciones y sus segundos oidos


def desde_minuto(corte: datetime, segundos: int) -> datetime:
    """Tres minutos antes: lo que hay a la izquierda de un silencio que empieza con la ventana, y de paso si las filas la alcanzan."""
    return _al_minuto(corte - timedelta(seconds=segundos)) - timedelta(seconds=CALLADA_MONEDA_S)


async def totales(conn: asyncpg.Connection, tabla: str, symbol: str, principio: datetime, corte: datetime) -> list[tuple[datetime, int, float | None]]:
    return [tuple(f) for f in await conn.fetch(
        f"SELECT ts,trade_count,covered_seconds FROM {MINUTO_DE[tabla]} WHERE symbol=$1 AND exchange='combined' AND venue_count=2 AND interval='1min'"
        " AND ts >= $2 AND ts <= $3::timestamptz-interval '1 minute'", symbol, principio, corte)]


async def _lee(conn: asyncpg.Connection, juicio: Juicio, segundos: Sequence[int], principio: datetime, hueco: bool, sumar: bool) -> None:
    """En una sentencia: el reloj y los minutos en que todo cuadra (b), los demas con sus filas de 5 s y su total (m) y, si se piden, el
    hueco (h) y las sumas (s). Lo corriente es que cuadren: una lista en vez de una fila por minuto."""
    x = juicio.series[TOTAL]
    partes = ["""
        SELECT 'b' AS que,clock_timestamp() AS minuto,NULL::bigint AS n,NULL::bigint AS operaciones,NULL::bigint AS del_total,NULL::float8 AS uno,
               NULL::float8 AS dos,(SELECT MIN(ts) FROM filas) AS lo,(SELECT MAX(ts) FROM filas) AS hi,(SELECT array_agg(minuto) FROM minutos WHERE cuadra) AS buenos
        UNION ALL
        SELECT 'm',minuto,n,operaciones,del_total,oidos,NULL,NULL,NULL,NULL FROM minutos WHERE NOT cuadra"""]
    if hueco:
        partes.append("""
        SELECT 'h',NULL,NULL,NULL,NULL,MAX(EXTRACT(EPOCH FROM h.ts-GREATEST(h.previo,h.inicio)))::float8,NULL,NULL,NULL,NULL
        FROM (SELECT q.ts,lag(q.ts) OVER (ORDER BY q.ts) AS previo,(SELECT MIN(v.inicio) FROM unnest($4::int[],$5::timestamptz[]) AS v(s,inicio)) AS inicio
              FROM filas q) h WHERE h.ts >= h.inicio""")
    if sumar:
        partes.append("""
        SELECT 's',NULL,v.s,SUM(q.trade_count)::bigint,COUNT(*),SUM(q.delta),SUM(q.volume),NULL,NULL,NULL
        FROM unnest($4::int[],$5::timestamptz[]) AS v(s,inicio) JOIN filas q ON q.ts >= v.inicio GROUP BY v.s""")
    for que, minuto, n, operaciones, del_total, uno, dos, lo, hi, buenos in await conn.fetch(
        f"""
        WITH filas AS (
          SELECT ts,trade_count,buy_vol_usd-sell_vol_usd AS delta,buy_vol_usd+sell_vol_usd AS volume FROM {juicio.tabla}
          WHERE symbol=$1 AND exchange='combined' AND venue_count=2 AND ts >= $2 AND ts <= $3
            AND (ts <= $3::timestamptz-interval '5 seconds' OR {evento_hasta("$3")})
        ), minutos AS (
          SELECT COALESCE(f.minuto,t.ts) AS minuto,f.n,f.operaciones,t.trade_count AS del_total,t.covered_seconds AS oidos,
                 COALESCE(f.n >= 12 AND t.covered_seconds >= 60 AND f.operaciones >= t.trade_count,false) AS cuadra
          FROM (SELECT date_bin('1 minute',ts,timestamptz '2000-01-01 00:00:00+00') AS minuto,COUNT(*) AS n,SUM(trade_count)::bigint AS operaciones
                FROM filas GROUP BY 1) f
          FULL JOIN (SELECT ts,trade_count,covered_seconds FROM {MINUTO_DE[juicio.tabla]} WHERE symbol=$1 AND exchange='combined' AND venue_count=2
                     AND interval='1min' AND ts >= $2 AND ts <= $3::timestamptz-interval '1 minute') t ON t.ts=f.minuto
        ) {" UNION ALL ".join(partes)}
        """,
        juicio.symbol, principio, juicio.corte, *([list(segundos), [juicio.corte - timedelta(seconds=s) for s in segundos]] if hueco or sumar else []),
    ):
        if que == "m":
            if n:
                x.filas[minuto] = (n, operaciones)
            if del_total is not None:
                x.totales[minuto] = (del_total, uno)
        elif que == "b":
            juicio.pon_reloj(minuto)
            juicio.cuadran, x.lo, x.hi = set(buenos or ()), lo, hi
        elif que == "h":
            juicio.hueco = uno
        else:
            juicio.sumas[n] = {"delta": uno, "volume": dos, "trades": operaciones, "source_rows": del_total}


async def _principios(conn: asyncpg.Connection, juicio: Juicio) -> None:
    """Donde empiezan las filas de 5 s de cada serie y, para lo que no alcanzan, su ultimo total: `hasta` el lo cerrado, y detras las filas. Si
    entre ese total y la primera fila queda algo, no lo guarda nadie y no hay `hasta`. Se le pregunta a la base y no a lo leido, que depende de
    que mas se pida: 8 h decian una cosa solas y otra con 3 h en cuanto los totales llevaban mas de una hora sin salir (VEN-1)."""
    for f in await conn.fetch(
        f"""
        SELECT e.exchange,r.lo,(
          SELECT MAX(ts) FROM {MINUTO_DE[juicio.tabla]} WHERE symbol=$1 AND exchange=e.exchange AND (exchange <> 'combined' OR venue_count=2)
            AND interval='1min' AND ts >= r.lo-interval '1 minute' AND ts <= $3::timestamptz-interval '1 minute') AS hasta
        FROM unnest($2::text[]) AS e(exchange) CROSS JOIN LATERAL (
          SELECT MIN(ts) AS lo FROM {juicio.tabla} WHERE symbol=$1 AND exchange=e.exchange AND (exchange <> 'combined' OR venue_count=2) AND ts <= $3) r
        """, juicio.symbol, list(juicio.series), juicio.corte):
        serie = juicio.series[f["exchange"]]
        serie.lo, serie.hasta = f["lo"], f["hasta"]
    x = juicio.series[TOTAL]
    for serie in juicio.series.values():  # un cubo del total dice algo de las dos bolsas; lo de una sola vale donde el total no llega
        serie.lo, serie.hasta = min(filter(None, (serie.lo, x.lo)), default=None), x.hasta or serie.hasta


async def juzga(
    conn: asyncpg.Connection, tabla: str, symbol: str, segundos: Sequence[int], corte: datetime, bolsas: Sequence[str] = (TOTAL,),
    leido: Leido | None = None, hueco: bool = False, sumar: bool = False,
) -> Juicio:
    """Lee lo que hace falta para juzgar esas ventanas: los minutos del total, y de lo demas solo donde el total falla. Y si se
    piden, el mayor `hueco` entre filas del total en la mas larga, y las `sumas` de las filas de 5 s de cada una."""
    if tabla not in MINUTO_DE:
        raise ValueError("unsupported realtime flow table")
    juicio = Juicio(tabla, symbol, corte)
    juicio.series.update({b: _Serie() for b in bolsas})
    x = juicio.series[TOTAL]
    if max(segundos, default=0) > LARGA:  # lo que no alcanzan no se lee: de ello solo se mira la cola, lo que aun no tiene total
        await _principios(conn, juicio)
        lo, pedidas = min((serie.lo for serie in juicio.series.values() if serie.lo), default=None), len(segundos)
        segundos = [s for s in segundos if lo and corte - timedelta(seconds=s) >= lo]
        largo = max(*segundos, COLA, 0)
        if len(segundos) < pedidas:
            largo = max(largo, *(int((corte - serie.hasta).total_seconds()) for serie in juicio.series.values() if serie.hasta), 0)
    else:
        largo = max(segundos, default=0)
    principio, lo = desde_minuto(corte, largo), x.lo
    if leido is None:
        await _lee(conn, juicio, segundos, principio, hueco, sumar)
    else:
        juicio.pon_reloj(leido.reloj)
        for ts, operaciones in leido.filas:
            n, van = x.filas.get(minuto := _al_minuto(ts), (0, 0))
            x.filas[minuto] = (n + 1, van + operaciones)
        x.lo, x.hi = min((ts for ts, _ in leido.filas), default=None), max((ts for ts, _ in leido.filas), default=None)
        x.totales = {ts: (operaciones, oidos) for ts, operaciones, oidos in leido.totales}
    x.lo = min(filter(None, (lo, x.lo)), default=None)
    for serie in juicio.series.values():
        serie.lo = min(serie.lo or x.lo, x.lo) if x.lo else serie.lo
    if x.lo is None or any(corte - timedelta(seconds=s) < x.lo for s in segundos):  # o no alcanzan, o hay un hueco justo antes
        await _principios(conn, juicio)
    primeras = [serie.lo for serie in juicio.series.values() if serie.lo]
    if not primeras:
        return juicio
    primero = max(_al_minuto(corte - timedelta(seconds=largo)), _al_minuto(min(primeras)))
    juicio.minutos = [m for i in range((corte - primero) // MINUTO + 1) if (m := primero + i * MINUTO) not in juicio.cuadran]
    await _cubos(conn, juicio, (TOTAL,))
    juicio.decide()
    if len(bolsas) > 1:
        await _por_bolsa(conn, juicio, [b for b in bolsas if b != TOTAL])
    return juicio


async def _por_bolsa(conn: asyncpg.Connection, juicio: Juicio, bolsas: Sequence[str]) -> None:
    x, en_curso = juicio.series[TOTAL], _al_minuto(juicio.corte)
    callado = x.hi is None or x.hi < juicio.corte - MARGEN  # el total ya no llega: cada bolsa puede seguir por su cuenta
    juicio.malos = [m for m in juicio.minutos if m in x.faltan or m in x.cortos or m in x.del_total or (m == en_curso and not juicio._completo(TOTAL, m))
                    or (callado and (x.hi is None or m + MINUTO > x.hi))]
    if not juicio.malos:
        return
    for f in await conn.fetch(
        f"""
        SELECT e.exchange,m.minuto,r.n,r.operaciones,r.hi,a.ts IS NOT NULL AS hay,a.trade_count,a.covered_seconds
        FROM unnest($2::timestamptz[]) AS m(minuto) CROSS JOIN unnest($3::text[]) AS e(exchange) CROSS JOIN LATERAL (
          SELECT COUNT(*) AS n,SUM(t.trade_count)::bigint AS operaciones,MAX(t.ts) AS hi FROM {juicio.tabla} t WHERE t.symbol=$1 AND t.exchange=e.exchange
            AND t.ts >= m.minuto AND t.ts < m.minuto+interval '1 minute' AND t.ts <= $5
        ) r LEFT JOIN {MINUTO_DE[juicio.tabla]} a ON a.symbol=$1 AND a.exchange=e.exchange AND a.interval='1min' AND a.ts=m.minuto
                 AND a.ts <= $4::timestamptz-interval '1 minute'
        """,
        juicio.symbol, juicio.malos, list(bolsas), juicio.corte, juicio.cerrado,
    ):
        suya = juicio.series[f["exchange"]]
        if f["n"]:
            suya.filas[f["minuto"]], suya.hi = (f["n"], f["operaciones"]), max(filter(None, (suya.hi, f["hi"])))
        if f["hay"]:
            suya.totales[f["minuto"]] = (f["trade_count"], f["covered_seconds"])
    await _cubos(conn, juicio, bolsas)
    for b in bolsas:
        juicio.decide(b)


async def suma(conn: asyncpg.Connection, juicio: Juicio, segundos: int, del_total: Sequence[datetime], bolsa: str = TOTAL) -> dict[str, Any]:
    """Una ventana entera en la que algun minuto sale de su total: esos, de el; los demas, de sus filas de 5 s."""
    tabla = juicio.tabla
    fila = await conn.fetchrow(
        f"""
        SELECT SUM(p.buy_vol_usd-p.sell_vol_usd) AS delta,SUM(p.buy_vol_usd+p.sell_vol_usd) AS volume,SUM(p.trade_count) AS trades,
               COUNT(*)::bigint AS source_rows
        FROM (
          SELECT buy_vol_usd,sell_vol_usd,trade_count FROM {tabla}
          WHERE symbol=$1 AND exchange=$2 AND (exchange <> 'combined' OR venue_count=2)
            AND ts >= $3::timestamptz-($4::int*interval '1 second') AND ts <= ({ultimo_cubo(tabla, "$3")})
            AND date_bin('1 minute',ts,timestamptz '2000-01-01 00:00:00+00') <> ALL($5::timestamptz[])
          UNION ALL
          SELECT buy_vol_usd,sell_vol_usd,trade_count FROM {MINUTO_DE[tabla]}
          WHERE symbol=$1 AND exchange=$2 AND interval='1min' AND (exchange <> 'combined' OR venue_count=2) AND ts = ANY($5::timestamptz[])
        ) p
        """,
        juicio.symbol, bolsa, juicio.corte, segundos, list(del_total),
    )
    return {"delta": fila["delta"], "volume": fila["volume"], "trades": int(fila["trades"]), "source_rows": fila["source_rows"],
            "source": "agg_1min+realtime"}


async def flujo(conn: asyncpg.Connection, juicio: Juicio, segundos: int, leido: dict[str, Any]) -> dict[str, Any]:
    """El flujo del total en esa ventana para quien ya sumo sus filas de 5 s (`leido`): eso, si estan; con los totales de 1 min, si hacen
    falta; y nada si queda un minuto sin saber."""
    v = juicio.ventana(segundos)
    if not (v.alcanza and v.entera):
        return dict.fromkeys(("delta", "volume", "trades"))
    return await suma(conn, juicio, segundos, v.del_total) if v.del_total else leido
