"""CIN-3 · LA CINTA, CADA DIA: los minutos del order-flow que quedaron cortos se reponen solos con el fichero publico de su dia.

Lo lanza coinalyze-cinta.timer (deploy/140), a las 02:45Z. Mira los DIAS ultimos dias cerrados de las seis bolsas que publican uno (el dia
de OKX va de 16:00Z a 16:00Z), no solo ayer: lo que un dia no se pudo hacer, por la red, la luz o un fichero que no habia salido, se hace al siguiente.

USO (en 140 lo llama coin-op cinta-diaria; corre como el servicio):
  .venv/bin/python scripts/orderflow_diaria.py                     la corrida. Apagada no hace nada, ni ensaya
  .venv/bin/python scripts/orderflow_diaria.py --seco              que haria ahora; no escribe nada, tampoco su latido. Vale apagada
  .venv/bin/python scripts/orderflow_diaria.py --estado            que hizo la ultima, y cuantos segundos se han repuesto cada dia
  .venv/bin/python scripts/orderflow_diaria.py --marca-encendida | --marca-apagada

DE CADA (dia, bolsa, activo), en ese orden:
  1. los minutos que dicen 60 s, contra el fichero (el juicio de orderflow_bordes.py): el corto se baja, con su copia;
  2. los que dicen menos de 60 s, o los cubre un hueco, se reponen con orderflow_repone.repone: su contraste, su copia y su --deshace.
Un dia comparado entero no se vuelve a bajar, salvo que le quede algun minuto corto. Lo ya repuesto tiene 60 s: una segunda corrida no escribe nada.

LO QUE NO TOCA: ningun dia anterior al de `encendida.json`, ninguna hora podada, ningun minuto que el servicio aun pueda reescribir.

SOLO FICHEROS PUBLICOS (Ficheros, abajo). La captura en vivo sale por la misma direccion: aqui no se le pide nada a ninguna API, ni la vela.
Una bajada cada vez, con su techo (techo_red.py), PAUSA_S entre una y otra, y al primer 403, 418 o 429 de cualquiera se acaba la corrida. Sin la vela, un minuto lo prueba:
  - Binance y OKX numeran cada operacion: un salto deja sus minutos sin probar, y no se escriben;
  - los ficheros de Bybit no lo dicen. Valen si contienen TODO lo que se oyo ese dia: con un solo minuto guardado que el fichero no traiga
    entero, de ese fichero no se escribe nada.

UNA ORDEN CADA VEZ: el cerrojo de orderflow_repone.una_orden, el mismo de coin-op repone-cinta y bordes-cinta.
SI MUERE A MEDIAS: cada minuto es una transaccion, con su copia hecha antes; la siguiente corrida sigue por donde iba.

EL LATIDO (CARPETA/latido.json, lo lee app/bot/vigia.py): la hora, y por bolsa los minutos mirados, cortos, repuestos (y sus segundos) y sin
reponer, con el motivo; los atascados (cortos con su dia cerrado hace ATASCO, menos los de un fichero que no salio) y los segundos repuestos de
cada dia, que salen de las copias. En el diario, una linea por corrida; el detalle de la ultima, en CARPETA/detalle.log.

Salida: 0 la corrida acabo, aunque quede algo por reponer (lo dice el latido), o esta apagada, o habia otra orden; 1 no acabo.
"""
from __future__ import annotations

import argparse
import asyncio
import contextlib
import dataclasses
import gzip
import io
import json
import os
import resource
import sys
import tempfile
import time
import traceback
import urllib.error
import urllib.request
from collections import Counter
from collections.abc import Callable, Iterator
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import IO, Any

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import orderflow_bordes as B  # noqa: E402
import orderflow_repone as R  # noqa: E402

from app import orderflow as OF  # noqa: E402
from app import orderflow_poda as OP  # noqa: E402

CARPETA = Path(os.environ.get("CINTA_CARPETA", "/var/lib/coinalyze-cinta"))
COPIAS = Path(os.environ.get("CINTA_COPIAS", str(R.CARPETA_COPIAS)))
DIAS = 3
CONTRASTE = 5                     # minutos enteros de antes de cada hueco, los de orderflow_repone
PAUSA_S = 5.0                     # desde que acaba una bajada hasta que se pide la siguiente
LIMITE_S = 105 * 60               # pasado, no se empieza nada mas; lo que falte, al dia siguiente. Los controles de la noche van a las 06:20Z
FRENOS = (403, 418, 429)
ATASCO = timedelta(hours=72)      # un minuto corto que sigue asi con su dia cerrado hace esto ya no lo va a arreglar esta corrida
MEMORIA = timedelta(days=28)      # lo que se mira hacia atras buscando atascados: las celdas duran 30 dias
SALIDA_DIAS = 7                   # de cuantos dias se dicen los segundos repuestos
SIN_SALIR = "su fichero no ha salido"
SIN_PRUEBA = "ese dia no se oyo ningun minuto entero igual al de su fichero: nada prueba que este entero, y no se escribe nada con el"

# Los que tomaria orderflow_bordes.TODOS_SQL en un dia reciente: con 60 s oidos en vivo y, por si alguno se quedo sin ella, sin fila ni hueco.
MIRA_SQL = f"""
{B.ENTEROS_SQL.strip().removesuffix("ORDER BY 1").replace("c.operaciones FROM", "c.operaciones, true AS fila FROM")}
UNION ALL
SELECT m.ts, (SELECT coalesce(sum(d.compras + d.ventas), 0) FROM orderflow_celda d WHERE d.symbol = $1 AND d.ts = m.ts AND d.venue = $2), false
  FROM generate_series($3::timestamptz, $4::timestamptz - interval '1 minute', interval '1 minute') AS m(ts)
 WHERE {R.SIN_FILA.format(activo="$1::text", venue="$2::text", ts="m.ts")} ORDER BY 1"""


def atascados_sql(desde: datetime, hasta: datetime) -> str:
    """Los minutos cortos de las seis bolsas en [desde, hasta), contados por bolsa, activo y dia de fichero. Sin parametros: la usa tambien K138."""
    a, b = (f"'{t.astimezone(UTC).isoformat()}'::timestamptz" for t in (desde, hasta))
    venues = ", ".join(f"'{v}'" for v in R.CON_FICHERO)
    return f"""
WITH cortos AS (
  SELECT c.venue, c.symbol, c.ts FROM orderflow_cobertura c
   WHERE c.venue IN ({venues}) AND c.ts >= {a} AND c.ts < {b} AND c.segundos < 60 AND c.definitivo
  UNION
  SELECT g.exchange, g.symbol, m.ts FROM data_gap g CROSS JOIN LATERAL generate_series(
           date_trunc('minute', greatest(g.start_ts, {a})), least(g.end_ts, {b}) - interval '1 microsecond', interval '1 minute') AS m(ts)
   WHERE g.feed = 'orderflow' AND g.detection_source = 'app.orderflow' AND g.status = 'unrecoverable' AND g.exchange IN ({venues})
     AND g.evidence_type IN ({", ".join(f"'{t}'" for t in R.COBERTURA)}) AND g.start_ts < {b} AND g.end_ts > {a}
     AND NOT EXISTS (SELECT 1 FROM orderflow_cobertura c WHERE c.symbol = g.symbol AND c.ts = m.ts AND c.venue = g.exchange AND c.segundos >= 60))
SELECT venue, symbol, to_char(ts AT TIME ZONE 'UTC' + CASE WHEN venue IN ({", ".join(f"'{v}'" for v in R.SIN_CUENTA)}) THEN interval '8 hours'
       ELSE interval '0' END, 'YYYY-MM-DD') AS dia, count(*) AS n FROM cortos GROUP BY 1, 2, 3 ORDER BY 3, 1, 2"""


# ---------------------------------------------------------------------------------------------------- la red
def permitidas() -> tuple[str, ...]:
    """Por donde empiezan las direcciones de los ficheros publicos; ninguna otra se pide."""
    return tuple(u.split("{")[0] for u in (R.URL_BINANCE_SPOT, R.URL_USDM, R.URL_OKX_DIA, *R.URL_BYBIT.values()))


class _SinDesvio(urllib.request.HTTPRedirectHandler):
    """Un fichero que redirige a otro sitio no se sigue: podria llevar a un servidor de los que no se tocan."""

    def redirect_request(self, req: Any, fp: Any, code: int, msg: str, headers: Any, newurl: str) -> Any:
        if not newurl.startswith(permitidas()):
            raise urllib.error.HTTPError(req.full_url, code, "redirige fuera de los ficheros publicos", headers, fp)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


class Ficheros(R.Red):
    """La red de la corrida: los ficheros publicos de cada dia y nada mas. `parada`: por que no se pide nada mas, si algo la paro."""

    solo_ficheros = True

    def __init__(self, limite_s: float = LIMITE_S, intentos: int = 3) -> None:
        super().__init__(intentos)
        self.fin = time.monotonic() + limite_s
        self.libre = -PAUSA_S                    # cuando acabo la ultima
        self.parada = ""
        self.mb = 0.0
        self.guardado: tuple[str, IO[bytes]] | None = None

    def _abre(self, url: str) -> Any:
        if not url.startswith(permitidas()):
            raise R.Pendiente("eso solo lo da una API, y la corrida diaria no le pide nada a ninguna")
        for i in range(self.intentos):
            if not self.parada and time.monotonic() > self.fin:
                self.parada = "se acabo el tiempo de la corrida"
            if self.parada:
                raise R.Pendiente(self.parada)
            time.sleep(max(0.0, self.libre + PAUSA_S - time.monotonic()))
            try:
                self.peticiones += 1
                return urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "lector-de-ficheros/1"}), timeout=60)
            except urllib.error.HTTPError as e:
                if e.code in FRENOS:
                    self.parada = f"{url.split('/')[2]} contesto HTTP {e.code}: no se pide nada mas en esta corrida"
                    raise R.Pendiente(self.parada) from e
                if e.code < 500 or i == self.intentos - 1:
                    raise
            except (urllib.error.URLError, TimeoutError):
                if i == self.intentos - 1:
                    raise
            finally:
                self.libre = time.monotonic()
        raise RuntimeError("inalcanzable")

    def json(self, url: str, params: dict, pausa: float = 0.0) -> Any:
        return self._abre(url)                   # nunca es un fichero: Pendiente

    def primera(self, url: str) -> str | None:
        try:
            return super().primera(url)
        finally:
            self.libre = time.monotonic()

    def _baja(self, url: str, sitio: IO[bytes], suma: Any) -> Any:
        antes = sitio.tell()
        try:
            return super()._baja(url, sitio, suma)
        finally:
            self.libre = time.monotonic()
            self.mb += (sitio.tell() - antes) / 1e6

    def lineas(self, url: str) -> Iterator[str] | None:
        """Las de un .gz (Bybit), que se baja una vez y se lee del disco las que haga falta. En disco, uno."""
        if self.guardado is None or self.guardado[0] != url:
            self.suelta()
            f = tempfile.TemporaryFile(dir=R.CARPETA_BAJADAS)  # noqa: SIM115 -- lo cierra suelta()
            try:
                with R._o_pendiente():
                    hay = self.baja(url, f)
            except R.Pendiente:
                f.close()
                raise
            if hay is None:
                f.close()
                return None
            self.guardado = (url, f)
        f = self.guardado[1]
        f.seek(0)
        return io.TextIOWrapper(gzip.GzipFile(fileobj=f), encoding="ascii")

    def suelta(self) -> None:
        if self.guardado:
            self.guardado[1].close()
        self.guardado = None


# ---------------------------------------------------------------------------------------------------- lo que hay que mirar
def tramo(venue: str, dia: date) -> tuple[datetime, datetime]:
    """[desde, hasta) del fichero de ese dia."""
    a = datetime(dia.year, dia.month, dia.day, tzinfo=UTC) - (R.DIA_OKX if venue in R.SIN_CUENTA else timedelta(0))
    return a, a + timedelta(days=1)


def unidades(ahora: datetime, desde: datetime | None) -> list[tuple[date, str, str]]:
    """(dia, venue, activo): los DIAS ultimos dias cerrados de cada venue, el mas viejo delante, sin los que acaban antes de `desde`."""
    out = []
    for venue in R.CON_FICHERO:
        ultimo = R._dia_de(ahora, venue) - timedelta(days=1)
        for i in range(DIAS):
            if desde is None or tramo(venue, ultimo - timedelta(days=i))[1] > desde:
                out += [(ultimo - timedelta(days=i), venue, a) for a in sorted(OF.ACTIVOS)]
    orden = {v: i for i, v in enumerate(R.CON_FICHERO)}
    return sorted(out, key=lambda u: (u[0], orden[u[1]], u[2]))


async def por_reponer(db: Any, venue: str, activo: str, a: datetime, b: datetime, ahora: datetime) -> dict[datetime, int]:
    """{minuto por reponer de [a, b): los segundos que dice ahora}, con la regla de orderflow_repone (elige) y sin las horas podadas."""
    gaps = [g for g in await db.fetch(R.GAPS_SQL, [venue], a, b) if g["symbol"] == activo]
    cob = {(f["venue"], f["symbol"], f["ts"]): (f["segundos"], f["definitivo"])
           for f in await db.fetch(R.COB_SQL, [venue], a, b) if f["symbol"] == activo}
    ms = R.elige(gaps, cob, a, b, ahora).get((venue, activo), [])
    podadas = {h for h in sorted({m.replace(minute=0) for m in ms}) if await OP.hora_podada(db, activo, h)}
    return {m: cob[venue, activo, m][0] if (venue, activo, m) in cob else 0 for m in ms if m.replace(minute=0) not in podadas}


@dataclasses.dataclass
class Unidad:
    """Lo que paso con un dia de un activo de una bolsa."""
    mirados: int = 0
    cortos: int = 0
    repuestos: int = 0
    segundos: int = 0
    sin_reponer: int = 0
    motivo: str = ""
    comparado: bool = False       # su fichero se leyo entero y no quedo ningun minuto por comparar
    sin_fichero: bool = False


async def compara(db: Any, red: Any, dias: Any, venue: str, activo: str, a: datetime, b: datetime, paso: Decimal, ahora: datetime, *,
                  escribe: bool, copias: Path | None, log: Callable[[str], None], u: Unidad) -> str:
    """Los minutos de [a, b) que dicen 60 s contra su fichero, y los cortos bajados. Devuelve por que no se puede usar ese fichero, o ""."""
    filas = await db.fetch(MIRA_SQL, activo, venue, a, b)
    if not filas:
        u.comparado = True
        return SIN_PRUEBA if venue in R.URL_BYBIT else ""
    guardado, sin_fila = {f["ts"]: f["operaciones"] for f in filas}, {f["ts"] for f in filas if not f["fila"]}
    # El primer minuto del dia lo prueba el ultimo numero del dia de antes. Si no se sabe de otra corrida no se baja ese fichero entero solo por el.
    quien = OF.MERCADOS[venue].instrumentos[activo] if venue in R.SIN_CUENTA else activo
    vispera = (quien, R._dia_de(a, venue) - timedelta(days=1), "ultima")
    a_ciegas = venue not in R.URL_BYBIT and vispera not in dias.bordes
    if a_ciegas:
        dias.bordes[vispera] = None
    hechos: dict[datetime, B.Juicio] = {}
    fallo = ""

    async def lee(minutos: list[datetime]) -> None:
        for m, acc, ops in B._de_la_fuente(red, dias, venue, activo, minutos, paso, ahora, fichero=True):
            g = await R.guardado_de(db, venue, activo, m)
            j = B._juicio(acc, ops, g, guardado[m], paso, m, venue)
            if acc.sin_probar:                               # si es lo mismo que se oyo, da igual que el fichero no lo pruebe
                igual = B._juicio(dataclasses.replace(acc, sin_probar=""), ops, g, guardado[m], paso, m, venue)
                j = igual if igual.que in ("igual", "vacio") else j
            j.fila = m not in sin_fila
            hechos[m] = j

    try:
        try:
            await lee(sorted(guardado))
        finally:
            if a_ciegas:
                del dias.bordes[vispera]
        if a_ciegas and a in hechos and hechos[a].que == "pendiente":
            await lee([a])
        resto = B.Juicio("pendiente", texto="la fuente no llega a ese minuto")
    except R.Pendiente as p:
        fallo, resto = str(p), B.Juicio("pendiente", texto=str(p))
        u.sin_fichero = "sin publicar" in fallo and not hechos
    except (R.Invalido, RuntimeError) as e:
        fallo, resto = f"su fichero no vale: {e}", B.Juicio("distinto", texto=f"la fuente no vale: {e}")
    cuenta: Counter = Counter()
    todos = {m: hechos.get(m, resto) for m in sorted(guardado)}
    bajan = B._dice_okx(venue, activo, R._dia_de(a, venue), todos, escribe, None, cuenta, log)
    u.mirados, u.cortos = len(hechos), cuenta["cortos"]
    malos = [m for m, j in hechos.items() if j.que == "distinto"] if venue in R.URL_BYBIT else []
    u.comparado = not fallo and not malos and not cuenta["pendientes"]       # uno rechazado se vuelve a mirar: puede salir corregido
    if fallo:
        return SIN_SALIR if u.sin_fichero else fallo
    if malos:
        return (f"su fichero no trae todo lo que se oyo ese dia ({len(malos)} minutos, el primero {malos[0]:%Y-%m-%dT%H:%MZ}): no prueba que este "
                "entero, y no se escribe nada con el")
    if venue in R.URL_BYBIT and not any(j.que == "igual" for j in hechos.values()):
        return SIN_PRUEBA
    if escribe:
        await B._baja(db, venue, {activo: bajan}, copias, cuenta, log)
    else:
        u.sin_reponer += len(bajan)
        u.motivo = "ensayo: se bajarian y se repondrian" if bajan else ""
    return ""


async def una(db: Any, red: Any, dias: Any, venue: str, activo: str, dia: date, desde: datetime | None, paso: Decimal, ahora: datetime, *,
              comparado: bool, escribe: bool, copias: Path | None, log: Callable[[str], None]) -> Unidad:
    """Un dia de un activo de una bolsa: comparar (si no se hizo ya), bajar y reponer."""
    a, b = tramo(venue, dia)
    a, b = max(a, desde or a), min(b, B._cerrados(ahora))
    if comparado and venue in R.URL_BYBIT and await por_reponer(db, venue, activo, a, b, ahora):
        comparado = False                                    # lo unico que prueba un fichero de Bybit es compararlo, y el que se baja hoy es otro
    u = Unidad(comparado=comparado)
    log(f"--- {venue} {activo} {dia}")
    motivo = "" if comparado else await compara(db, red, dias, venue, activo, a, b, paso, ahora, escribe=escribe, copias=copias, log=log, u=u)
    faltan = await por_reponer(db, venue, activo, a, b, ahora)
    if not faltan:
        return u
    motivos = [motivo or red.parada]
    if not motivos[0]:
        inf = await R.repone(db, red, [venue], a, b, contraste_n=CONTRASTE, escribe=escribe, ahora=ahora, log=log, copias=copias,
                             lista={venue: list(faltan)}, activo=activo, ficheros=dias)
        motivos = [*inf["pendientes"], *inf["menos"], *inf["invalidos"], *(d for c in inf["contraste"].values() for d in c["difieren"])]
        if not escribe and (n := inf["cuenta"]["por_escribir"]):
            motivos = [f"ensayo: se repondrian {n}", *motivos]
        u.sin_fichero |= any("sin publicar" in x for x in inf["pendientes"])
    quedan = await por_reponer(db, venue, activo, a, b, ahora)
    hechos = faltan.keys() - quedan.keys()
    u.repuestos, u.segundos = len(hechos), sum(60 - faltan[m] for m in hechos)
    u.sin_reponer += len(quedan)
    if quedan:
        u.motivo = "; ".join(x for x in (u.motivo, *dict.fromkeys(x[:240] for x in motivos[:3] if x)) if x) or "no se sabe por que: mira detalle.log"
    return u


# ---------------------------------------------------------------------------------------------------- lo que queda escrito
def lee(nombre: str) -> dict:
    """Un fichero de la corrida; vacio si no esta. Uno que no se entiende cuenta como que no esta: solo cuesta volver a comparar."""
    try:
        x = json.loads((CARPETA / nombre).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return x if isinstance(x, dict) else {}


def guarda(nombre: str, x: dict) -> None:
    R._a_disco(CARPETA / nombre, (json.dumps(x, ensure_ascii=False) + "\n").encode())


def encendida() -> datetime | None:
    """Desde que instante puede tocar la corrida, o None si esta apagada. Un interruptor que no se entiende es apagada: no se toca nada."""
    try:
        return datetime.fromisoformat(lee("encendida.json")["desde"]).astimezone(UTC)
    except (KeyError, TypeError, ValueError):
        return None


def repuestos_por_dia(carpeta: Path, dias: set[str]) -> dict[str, dict[str, list[int]]]:
    """{dia UTC: {venue: [minutos, segundos]}} de lo que se ha repuesto, por esta corrida o a mano: de cada copia sin deshacer, los minutos que
    su corrida apunto, y de cada uno los segundos que le faltaban. Sale de las copias porque estan en el disco antes que cada minuto."""
    faltaba: dict[str, dict[str, dict[Any, int]]] = {}         # por minuto: uno apuntado por una corrida que murio antes de confirmarlo y
    for ruta in sorted(carpeta.glob("repone-*.jsonl.gz")):     # escrito por la siguiente esta en dos copias, y es uno
        dia = ruta.name.removesuffix(".jsonl.gz")[-10:]
        if dia not in dias or R._deshecho(ruta).exists():
            continue
        with contextlib.suppress(R.NoDeshace, OSError, ValueError, KeyError):
            cabecera, minutos, _, suma = R._lee_copia(ruta)
            if cabecera.keys() & {"baja", "parte", "solo_grandes"}:
                continue
            c = faltaba.setdefault(dia, {}).setdefault(cabecera["venue"], {})
            for clave in R._lee_escrito(ruta, suma)[0]:
                antes = minutos[clave]["cobertura"]
                c[clave] = 60 - (json.loads(antes)["segundos"] if antes else 0)
    return {d: {v: [len(m), sum(m.values())] for v, m in x.items()} for d, x in sorted(faltaba.items()) if any(x.values())}


async def atascados(db: Any, desde: datetime, ahora: datetime, sin_fichero: set[str]) -> dict:
    """Los minutos cortos cuyo dia cerro hace ATASCO o mas, desde el encendido: esta corrida ya no los pide. `sin_fichero`: cuantos de ellos son
    de un fichero que no habia salido la ultima vez que se pidio."""
    hasta, por, primero, mudos = ahora - ATASCO, Counter[str](), "", 0
    if (a := max(desde, ahora - MEMORIA)) < hasta:
        for f in await db.fetch(atascados_sql(a, hasta)):
            if date.fromisoformat(f["dia"]) < R._dia_de(hasta, f["venue"]):
                por[f["venue"]] += f["n"]
                mudos += f["n"] if f"{f['venue']}/{f['symbol']}/{f['dia']}" in sin_fichero else 0
                primero = primero or f["dia"]
    return {"minutos": sum(por.values()), "primero": primero, "venues": dict(por), "sin_fichero": mudos}


def linea(latido: dict) -> str:
    """La unica de cada corrida en el diario."""
    v = latido["venues"].values()
    motivos = [f"{venue} {s['activo']} {s['dia']}: {s['minutos']} ({s['motivo'][:120]})" for venue, x in latido["venues"].items() for s in x["sin_reponer"]]
    return (f"cinta-diaria: {sum(x['mirados'] for x in v)} minutos mirados, {sum(x['cortos'] for x in v)} cortos que decian 60 s, "
            f"{sum(x['repuestos'] for x in v)} repuestos ({sum(x['segundos'] for x in v)} s), {sum(s['minutos'] for x in v for s in x['sin_reponer'])} "
            f"sin reponer" + (": " + "; ".join(motivos[:4]) + (f" y {len(motivos) - 4} mas" if len(motivos) > 4 else "") if motivos else "")
            + (f"; atascados {latido['atascados']['minutos']}" if latido["atascados"]["minutos"] else "")
            + (f"; PARO: {latido['paro']}, quedan {len(latido['quedan'])} ficheros para manana" if latido["paro"] else "")
            + f"; {latido['mb']} MB en {latido['duro_s']} s, {latido['memoria_mib']} MiB")


async def corrida(db: Any, red: Any, desde: datetime | None, ahora: datetime, *, escribe: bool, log: Callable[[str], None]) -> dict:
    """Todas las unidades, en orden, hasta acabar o hasta que la red pare. Con `escribe` deja lo aprendido en estado.json tras cada una."""
    t0 = time.monotonic()
    estado = lee("estado.json")
    hechas, bordes = dict(estado.get("comparadas") or {}), dict(estado.get("bordes") or {})
    sin_fichero = set(estado.get("sin_fichero") or [])
    pasos = {f["symbol"]: Decimal(f["paso"]) for f in await db.fetch(R.PASOS_SQL)}
    venues: dict[str, dict] = {v: {"mirados": 0, "cortos": 0, "repuestos": 0, "segundos": 0, "sin_reponer": []} for v in R.CON_FICHERO}
    quedan, viejo = [], (ahora.date() - timedelta(days=35)).isoformat()
    with contextlib.ExitStack() as cierra:
        cierra.callback(red.suelta)
        dias = {v: cierra.enter_context(contextlib.closing(R.dias_de(v, ahora))) for v in R.CON_FICHERO}
        for k, x in bordes.items():
            v, quien, d = k.split("/")
            dias[v].bordes[quien, date.fromisoformat(d), "ultima"] = tuple(x)
        for dia, venue, activo in unidades(ahora, desde):
            clave = f"{venue}/{activo}/{dia}"
            if red.parada:
                quedan.append(clave)
                continue
            u = await una(db, red, dias[venue], venue, activo, dia, desde, pasos[activo], ahora, comparado=clave in hechas, escribe=escribe,
                          copias=COPIAS if escribe else None, log=log)
            for k in list(dias[venue].dias):                 # en disco, un fichero cada vez; los numeros de sus bordes se quedan
                dias[venue]._suelta(k)
            red.suelta()
            x = venues[venue]
            for campo in ("mirados", "cortos", "repuestos", "segundos"):
                x[campo] += getattr(u, campo)
            if u.sin_reponer:
                x["sin_reponer"].append({"dia": str(dia), "activo": activo, "minutos": u.sin_reponer, "motivo": u.motivo})
            if u.comparado:
                hechas[clave] = True
            if red.parada and not u.comparado:
                quedan.append(clave)
            (sin_fichero.add if u.sin_fichero else sin_fichero.discard)(clave)
            if escribe:
                bordes |= {f"{venue}/{q}/{d}": list(n) for (q, d, cual), n in dias[venue].bordes.items() if cual == "ultima" and n}
                guarda("estado.json", {"comparadas": {k: v for k, v in hechas.items() if k[-10:] > viejo},
                                       "bordes": {k: v for k, v in bordes.items() if k[-10:] > viejo},
                                       "sin_fichero": sorted(k for k in sin_fichero if k[-10:] > viejo)})
    ultimos = {str(ahora.date() - timedelta(days=i)) for i in range(SALIDA_DIAS + 1)}
    return {"ts": datetime.now(UTC).isoformat(timespec="seconds"), "desde": desde and desde.isoformat(), "paro": red.parada, "quedan": quedan,
            "venues": venues, "sin_fichero": sorted(sin_fichero), "atascados": await atascados(db, desde or ahora, ahora, sin_fichero),
            "repuestos_por_dia": repuestos_por_dia(COPIAS, ultimos), "mb": round(red.mb), "duro_s": round(time.monotonic() - t0),
            "memoria_mib": resource.getrusage(resource.RUSAGE_SELF).ru_maxrss // 1024}


async def _corre(dsn: str | None, desde: datetime | None, *, escribe: bool, log: Callable[[str], None], ahora: datetime | None = None,
                 techo: float = R.TR.MEGAS) -> dict:
    R.TR.instala(techo, _SinDesvio)
    async with R._conexion(dsn) as db:
        return await corrida(db, Ficheros(), desde, ahora or datetime.now(UTC), escribe=escribe, log=log)


def dice_estado() -> str:
    desde, x = encendida(), lee("latido.json")
    out = [f"encendida: toca desde {desde:%Y-%m-%d %H:%MZ}, y nada de antes" if desde else "apagada: no hace nada"]
    if not x:
        return "\n".join([*out, "aun no ha acabado ninguna corrida"])
    out += [f"ultima corrida: acabo a las {x['ts']}", linea(x)]
    for v, c in x["venues"].items():
        out.append(f"  {v}: {c['mirados']} mirados, {c['cortos']} cortos, {c['repuestos']} repuestos ({c['segundos']} s)")
        out += [f"    sin reponer, {s['activo']} {s['dia']}: {s['minutos']}; {s['motivo']}" for s in c["sin_reponer"]]
    a = x["atascados"]
    out.append(f"atascados (cortos con su dia cerrado hace {ATASCO // timedelta(hours=1)} h o mas): {a['minutos']}" + (f", desde el {a['primero']}" if a["minutos"] else ""))
    out.append("segundos repuestos de cada dia (de las copias sin deshacer, tambien las de repone-cinta):")
    out += [f"  {d}: {sum(s for _, s in v.values())} s en {sum(n for n, _ in v.values())} minutos ("
            + ", ".join(f"{k} {s} s" for k, (_, s) in sorted(v.items())) + ")"
            for d, v in x["repuestos_por_dia"].items()] or ["  ninguno en los ultimos dias"]
    return "\n".join(out)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--dsn", help="por defecto el del servicio: app.config.get_settings().pg_dsn (su EnvironmentFile)")
    que = ap.add_mutually_exclusive_group()
    que.add_argument("--seco", action="store_true", help="que haria ahora; no escribe nada")
    que.add_argument("--estado", action="store_true")
    que.add_argument("--marca-encendida", action="store_true", help="desde hoy a las 00:00Z; si ya lo estaba, no cambia la fecha")
    que.add_argument("--marca-apagada", action="store_true")
    R.TR.argumento(ap)
    args = ap.parse_args()
    if args.estado:
        print(dice_estado())
        return 0
    if args.marca_encendida:
        if not encendida():
            ahora = datetime.now(UTC)
            guarda("encendida.json", {"desde": ahora.replace(hour=0, minute=0, second=0, microsecond=0).isoformat(),
                                      "ts": ahora.isoformat(timespec="seconds")})
        print(dice_estado().splitlines()[0])
        return 0
    if args.marca_apagada:
        (CARPETA / "encendida.json").unlink(missing_ok=True)
        print(dice_estado().splitlines()[0])
        return 0
    desde = encendida()
    if desde is None and not args.seco:
        print("cinta-diaria: apagada, no se hace nada")
        return 0
    try:
        with R.una_orden(COPIAS, "cinta-diaria"):
            if args.seco:
                if desde is None:
                    print("apagada: se mira como si no lo estuviera. Al encenderla no tocara ningun dia anterior a ese")
                print("ensayo, no se escribe nada: " + linea(asyncio.run(_corre(args.dsn, desde, escribe=False, log=print, techo=args.techo))))
                return 0
            with (CARPETA / "detalle.log").open("w", encoding="utf-8") as f:
                def log(x: str) -> None:
                    f.write(f"{datetime.now(UTC):%H:%M:%S} {x}\n")
                    f.flush()

                try:
                    latido = asyncio.run(_corre(args.dsn, desde, escribe=True, log=log, techo=args.techo))
                except Exception as e:           # la base que se reinicia, un disco lleno: una linea aqui y la traza en el detalle
                    log(traceback.format_exc())
                    print(f"cinta-diaria: NO ACABO ({type(e).__name__}); lo hecho vale y lo demas queda para la siguiente. La traza, en detalle.log")
                    return 1
            guarda("latido.json", latido)
            print(linea(latido))
    except R.Ocupada as e:
        print(f"cinta-diaria: {e}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
