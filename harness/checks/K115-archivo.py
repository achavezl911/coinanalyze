"""K115 · EL ARCHIVO · campana 147. Juzga el MANIFIESTO del archivo del nodo contra la base.

El archivador del nodo (tools/archivo/archiva.sh) guarda cada hora cerrada de once tablas finas en /mnt/archivo y
deja una linea por hora en su MANIFIESTO (tabla, hora, filas, bytes, sha256, escrito; otra si la hora crecio despues, y
vale la ultima), que copia a 140 al acabar cada
pase. Desde 143 no se ve el nodo: se lee esa copia por bin/prod y la base por bin/prodsql.

  (a) ninguna hora que la base aun tiene, cerrada hace mas de 75 min, falta en el manifiesto;
  (b) las filas de cada linea == count(*) de su hora en la base, mientras la base tenga la hora entera;
  (c) el archivador vive: la ultima linea de la copia de 140 se escribio hace menos de 75 min;
  (d) la continuidad: ninguna hora desde la primera archivada (NACE, declarada) que la base ya no tiene falta.

QUE HORAS TIENE LA BASE. La ventana de retencion de 140 (config.py del release, pisada por coinalyze.env) dice desde
donde la base tiene las horas ENTERAS; dentro de ella se cuenta hora a hora y la primera hora con filas es el borde
que la poda recorta, asi que (b) empieza en la siguiente. Ese suelo sale del dato A PROPOSITO: con la retencion de
DECIDE alargada en el entorno, la base tarda 30 dias en llenarse, y una hora que la base ya no tiene no es un fallo
del archivo sino de la base (K18/K104). Una hora sin linea antes de ese suelo es (d), despues es (a).

LO QUE SE PERDIO Y YA SE SABE (MED-6 item 11). PERDIDAS declara las horas que el corte de noviembre dejo sin archivar:
el suelo de (d) es fijo, asi que sin declararlas el check se queja de ellas PARA SIEMPRE. Cada tramo exime exactamente
sus horas; si una aparece en el manifiesto o la base la tiene, la declaracion esta CADUCADA y es ROJO.
libro_honda (L13-H): del 2026-11-04 al 12-18 solo volvio lo que tenian nueve copias viejas. HUECOS_HONDA es la lista de
lo que ninguna tiene, y mueve el suelo de la tabla a su primera hora: las horas recuperadas se exigen como cualquier otra.

libro_minuto y libro_reposicion (L67-N6) guardan 400 dias: su base aun tiene todo lo que han escrito. Su suelo es la primera
hora que tiene la base, o la primera linea del manifiesto si es anterior: sin ninguna linea, cada hora de la base es (a). Un
release que aun no tiene la tabla (sin su variable de retencion) la deja SIN JUZGAR, dicho, y las demas se juzgan igual.

DESDE DONDE SE COMPARA orderflow_cobertura. Su poda borra a proposito los minutos completos y se queda los cortos, asi
que una hora podada tiene filas y no las que se archivaron. L14 subio su retencion de 30 a 120 dias el 2026-12-21
18:46Z, y desde entonces 816 horas ya podadas parecian «distintas». (b) la compara desde COMPARA_DESDE, una fecha
DECLARADA que solo mueve la retencion: buscar «la primera hora con minutos completos» esconderia una perdida en cabeza.

Una consulta por hora y tabla, en autocommit y con lock_timeout de 1 s: ninguna se acerca a los 3 s de lock_timeout
del mantenimiento de particiones (app/db.py). La cinta no tiene indice que empiece por ts y contar una hora barria la
particion del dia (1287 ms, 2026-10-18): va por (symbol, ts DESC) con symbol = ANY(...) (363-752 ms). En produccion
no cuenta en los minutos :00-:02 (el ciclo de coinalyze-daily es a los :01).

  K115-archivo.py                       sujeto por entorno: K115_SUJETO=produccion (K115_HARNESS) o local
                                        (K115_MANIFIESTO fichero, K115_BASE dsn de psql, K115_AHORA, K115_REPO)
rc: 0 VERDE · 1 ROJO · 2 NO MEDIDO.
"""
from __future__ import annotations

import datetime as dt
import os
import re
import subprocess
import sys
import time
from collections import Counter
from pathlib import Path

MANIFIESTO_140 = "/var/lib/coinalyze/archivo/MANIFIESTO.tsv"
# tabla: (variable de retencion, horas por unidad, contar por (symbol, ts) en vez de por ts). La cinta, desde F2 PR 6:
# hoy y ayer, y una hija anterior hasta CINTA_VENCE h tras el fin de su dia (app/orderflow.py del sujeto), asi que la
# base puede tener desde CINTA_VENCE + 24 h atras; un release sin CINTA_VENCE, su ORDERFLOW_TAPE_RETENTION_HOURS.
TABLAS = {
    "orderflow_cinta": ("CINTA_VENCE", 1, True),
    "libro_foto": ("LIBRO_RETENTION_DAYS", 24, False),
    "orderflow_celda": ("ORDERFLOW_CELL_RETENTION_DAYS", 24, False),
    "scalp_signal_snapshot": ("SCALP_SIGNAL_RETENTION_HOURS", 1, False),
    "futures_trades_realtime": ("SCALP_TRADE_RETENTION_HOURS", 1, False),
    "orderbook_snapshot": ("SCALP_ORDERBOOK_RETENTION_HOURS", 1, False),
    "libro_cobertura": ("LIBRO_RETENTION_DAYS", 24, False),
    "orderflow_cobertura": ("ORDERFLOW_CELL_RETENTION_DAYS", 24, False),
    "libro_honda": ("LIBRO_RETENTION_DAYS", 24, False),
    "libro_minuto": ("LIBRO_MINUTO_RETENTION_DAYS", 24, False),
    "libro_reposicion": ("LIBRO_REPOSICION_RETENTION_DAYS", 24, False),
}
TIEMPO = {"libro_minuto": "minuto"}  # la columna de la hora donde no es ts, como TIEMPO en archiva.sh
DESDE_LA_BASE = ("libro_minuto", "libro_reposicion")
# La primera hora archivada de cada tabla, DECLARADA: la copia de 140 a las 2026-10-18T21:36Z (x1-tmp/c147/p2.out).
# Un manifiesto que pierde su cabeza no mueve este suelo: es (d).
NACE = {
    "orderflow_cinta": "2026-10-17T07:00:00Z",
    "libro_foto": "2026-10-18T03:00:00Z",
    "orderflow_celda": "2026-10-17T07:00:00Z",
    "scalp_signal_snapshot": "2026-10-15T19:00:00Z",
    "futures_trades_realtime": "2026-10-18T07:00:00Z",
    "orderbook_snapshot": "2026-10-18T13:00:00Z",
    "libro_cobertura": "2026-10-18T03:00:00Z",
    "orderflow_cobertura": "2026-10-17T07:00:00Z",
    # L13: sin declarar hasta que el nodo tenga el archiva.sh que la archiva. Mientras, el suelo es su primera linea del
    # manifiesto y, sin ninguna, el borde de su retencion: lo que la base aun tiene y no esta archivado es (a).
    "libro_honda": None,
    "libro_minuto": None,
    "libro_reposicion": None,
}
# Medido en MED-6 (2026-12-22) contra 140 y el nodo.
CORTE_NOVIEMBRE = ("el corte de noviembre: el archivador no corrio y la base la podo antes de que volviera")
# L13-H: los tramos que imprime `tools/archivo/recupera_honda.py --escribe`, tal cual y todos. VACIA mientras el lote no
# este puesto en el nodo: hasta entonces el suelo de libro_honda es su primera linea del manifiesto.
HUECOS_HONDA: tuple[tuple[str, str], ...] = (
    ("2026-11-04T00:00:00Z", "2026-11-04T14:00:00Z"),
    ("2026-11-08T05:00:00Z", "2026-11-24T18:00:00Z"),
    ("2026-11-27T19:00:00Z", "2026-12-02T18:00:00Z"),
    ("2026-12-07T05:00:00Z", "2026-12-07T16:00:00Z"),
    ("2026-12-17T10:00:00Z", "2026-12-18T11:00:00Z"),
)
# tabla: (tramos -primera hora, ultima hora, las dos dentro-, por que)
PERDIDAS: dict[str, tuple[tuple[tuple[str, str], ...], str]] = {
    "futures_trades_realtime": ((("2026-11-17T03:00:00Z", "2026-11-18T01:00:00Z"),), CORTE_NOVIEMBRE),
    "orderbook_snapshot": ((("2026-11-16T21:00:00Z", "2026-11-18T01:00:00Z"),), CORTE_NOVIEMBRE),
    "libro_honda": (HUECOS_HONDA, "no se archivaba y ninguna copia vieja de la base tiene la hora entera"),
}
# tabla: la primera hora que su base tiene ENTERA aunque la retencion diga que llega mas atras, y los dias que guardaba
# antes. Mientras el reloj no pase de esa hora + esos dias, el borde es el de siempre: la poda aun no habia llegado.
COMPARA_DESDE = {"orderflow_cobertura": ("2026-11-21T19:00:00Z", 30)}
H1 = dt.timedelta(hours=1)
EXIGIBLE = dt.timedelta(minutes=75)  # (a) desde el cierre de la hora, (c) desde la ultima linea
CERRADA = dt.timedelta(minutes=10)  # archiva.sh solo toma horas cerradas hace >= 10 min
LOTE = 40_000  # bytes de SQL por llamada: bin/prodsql la pasa por la linea de ssh, en base64 dos veces


class Canal(Exception):
    pass


class NoMedido(Exception):
    """El sujeto se leyo pero no se sabe juzgarlo (una forma que el check no lee): NO MEDIDO con el motivo, sin regla."""


def iso(t: dt.datetime) -> str:
    return t.strftime("%Y-%m-%dT%H:%M:%SZ")


def lee(s: str) -> dt.datetime:
    return dt.datetime.strptime(s, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=dt.UTC)


def techo(t: dt.datetime) -> dt.datetime:
    h = t.replace(minute=0, second=0, microsecond=0)
    return h if h == t else h + H1


def suelo(t: str, m: dict, ret: dict[str, int], ahora: dt.datetime, nacen: dict[str, dt.datetime]) -> dt.datetime:
    """La primera hora que se exige de t: NACE si esta declarada; si no, su primera linea o el borde de su retencion, o la
    primera que declara PERDIDAS si es anterior: sin eso, perder la primera hora recuperada moveria el suelo sin verse."""
    if NACE[t]:
        return lee(NACE[t])
    suyas = [lee(h) for (tt, h) in m if tt == t]
    if t in DESDE_LA_BASE:
        return min(suyas + ([nacen[t]] if t in nacen else []), default=ahora)
    suyas = suyas or [techo(ahora - dt.timedelta(hours=ret[t]))]
    return min(suyas + [lee(desde) for desde, _ in PERDIDAS.get(t, ((), ""))[0]])


def perdida(t: str, h: dt.datetime) -> str | None:
    """Por que se perdio esa hora de t, si esta declarada."""
    tramos, motivo = PERDIDAS.get(t, ((), ""))
    return motivo if any(lee(desde) <= h <= lee(hasta) for desde, hasta in tramos) else None


def di_perdidas(t: str, horas: int) -> str:
    tramos, motivo = PERDIDAS[t]
    return (f"; {horas} horas PERDIDAS y declaradas{f' en {len(tramos)} tramos' if len(tramos) > 1 else ''}, "
            f"{tramos[0][0]} a {tramos[-1][1]}: {motivo}")


def primera_comparable(t: str, borde: dt.datetime | None, retenida: dt.datetime, ahora: dt.datetime) -> dt.datetime | None:
    """La primera hora que (b) compara: la siguiente al borde que recorta la poda o, si la tabla lo declara, su fecha."""
    if t in COMPARA_DESDE:
        fecha, dias = lee(COMPARA_DESDE[t][0]), COMPARA_DESDE[t][1]
        if ahora - dt.timedelta(days=dias) >= fecha:
            return max(fecha, retenida)
    return borde + H1 if borde is not None else None


class Sujeto:
    def __init__(self) -> None:
        self.prod = os.environ.get("K115_SUJETO", "produccion") == "produccion"
        self.b = os.environ.get("K115_HARNESS", "/srv/coinanalyze/harness")
        self.repo = Path(os.environ.get("K115_REPO", "/srv/coinanalyze/repo"))

    def _corre(self, args: list[str], entrada: str | None = None) -> str:
        try:
            r = subprocess.run(args, input=entrada, capture_output=True, text=True, timeout=300,
                               env={**os.environ, "TODO": "1"})
        except (OSError, subprocess.TimeoutExpired) as exc:
            raise Canal(f"{args[0]}: {exc}") from exc
        if r.returncode != 0:
            raise Canal(f"{' '.join(args[:2])[:60]} rc={r.returncode}: {r.stderr.strip()[:160]}")
        return r.stdout

    def manifiesto(self) -> tuple[str | None, str]:
        """(texto o None si no existe, origen). En produccion entre cabecera y cierre: bin/prod mezcla stderr y su rc es 0."""
        if not self.prod:
            f = os.environ.get("K115_MANIFIESTO", "")
            return (Path(f).read_text() if f and Path(f).is_file() else None), f"local {f}"
        out = self._corre(["sh", f"{self.b}/bin/prod",
                           f"if [ -r {MANIFIESTO_140} ]; then echo MANIFIESTO $(stat -c %Y {MANIFIESTO_140}); "
                           f"cat {MANIFIESTO_140}; echo FIN-MANIFIESTO; else echo SIN-MANIFIESTO; fi"])
        lineas = out.split("\n")
        if lineas and lineas[0] == "SIN-MANIFIESTO":
            return None, f"140:{MANIFIESTO_140}"
        if not re.fullmatch(r"MANIFIESTO \d+", lineas[0] if lineas else "") or "FIN-MANIFIESTO" not in lineas:
            raise Canal(f"bin/prod no devolvio el manifiesto entero: {out[:160]!r}")
        mtime = dt.datetime.fromtimestamp(int(lineas[0].split()[1]), dt.UTC)
        cuerpo = "\n".join(lineas[1:lineas.index("FIN-MANIFIESTO")]) + "\n"
        return cuerpo, f"140:{MANIFIESTO_140} (mtime {iso(mtime)})"

    def retencion(self) -> dict[str, int]:
        """Horas de retencion por tabla: el config.py del sujeto, pisado por su entorno (en produccion); la cinta, de
        CINTA_VENCE en su orderflow.py (el entorno no lo pisa); con CINTA_VENCE en otra forma, NoMedido."""
        nombres = "|".join(sorted({v for v, _, _ in TABLAS.values()} - {"CINTA_VENCE"}
                                  | {"ORDERFLOW_TAPE_RETENTION_HOURS"}))
        if self.prod:
            texto = self._corre(["sh", f"{self.b}/bin/prod", f"grep -hoE '({nombres})(: int = Field\\(default=|=)[0-9]+' "
                                 "/opt/coinalyze/current/app/config.py /opt/coinalyze/current/app/orderflow.py "
                                 "/etc/coinalyze/coinalyze.env; "
                                 "grep -n '^CINTA_VENCE\\b' /opt/coinalyze/current/app/orderflow.py || [ $? -eq 1 ]"])
        else:
            texto = "\n".join((self.repo / f).read_text() for f in ("app/config.py", "app/orderflow.py"))
            texto += "\n" + "\n".join(f"{i}:{x}" for i, x in enumerate(  # como el grep -n de 140
                (self.repo / "app/orderflow.py").read_text().splitlines(), 1) if re.match(r"CINTA_VENCE\b", x))
        val = {n: int(x) for n, x in re.findall(rf"\b({nombres})(?:: int = Field\(default=|=)(\d+)", texto)}
        lineas = re.findall(r"^(\d+):(CINTA_VENCE\b.*)$", texto, re.M)
        vence = re.fullmatch(r"CINTA_VENCE = timedelta\(hours=(\d+)\)\s*(#.*)?", lineas[0][1].strip()) if lineas else None
        if lineas and (len(lineas) > 1 or not vence):
            raise NoMedido(f"CINTA_VENCE con forma no leible en app/orderflow.py:{','.join(n for n, _ in lineas)}: "
                           "la cinta no se juzga, tampoco con la retencion por horas")
        if vence:
            val["CINTA_VENCE"] = int(vence[1]) + 24
        elif "ORDERFLOW_TAPE_RETENTION_HOURS" in val:  # un release anterior a F2 PR 6
            val["CINTA_VENCE"] = val["ORDERFLOW_TAPE_RETENTION_HOURS"]
        falta = [v for t, (v, _, _) in TABLAS.items() if v not in val and t not in DESDE_LA_BASE]
        if falta:
            raise Canal(f"no se pudo leer la retencion {falta[0]}")
        return {t: val[v] * k for t, (v, k, _) in TABLAS.items() if v in val}

    def sql(self, q: str) -> list[list[str]]:
        q = "SET lock_timeout = '1s';\n" + q
        if self.prod:
            out = self._corre(["sh", f"{self.b}/bin/prodsql", q])
        else:
            out = self._corre(["psql", os.environ.get("K115_BASE", ""), "-X", "-A", "-F|", "-t", "-q",
                               "-v", "ON_ERROR_STOP=1", "-f", "-"], entrada=q)
        return [x.split("|") for x in out.splitlines() if x.strip()]


# Las que una reposicion reescribe con las mismas filas: `reescrita` en tools/archivo/archiva.sh
REESCRITAS = {"orderflow_cobertura", "libro_cobertura", "orderflow_celda"}
# Y de ellas, las que ademas vuelven con MENOS filas cuando una reposicion se deshace (OPE1-N8): `deshecha` en archiva.sh
DESHECHAS = {"orderflow_cobertura", "orderflow_celda"}


def parsea(texto: str) -> tuple[dict[tuple[str, str], tuple[int, dt.datetime]], list[str]]:
    lineas = texto.rstrip("\n").split("\n")
    malas, vistas, repetidas = [], Counter(), set()
    m: dict[tuple[str, str], tuple[int, dt.datetime]] = {}
    if lineas[0].split("\t") != ["tabla", "hora", "filas", "bytes", "sha256", "escrito"]:
        malas.append(f"cabecera: {lineas[0][:80]!r}")
    for i, li in enumerate(lineas[1:], 2):
        c = li.split("\t")
        try:
            assert len(c) == 6 and re.fullmatch(r"[0-9a-f]{64}", c[4])
            lee(c[1])
            k, nueva = (c[0], c[1]), (int(c[2]), lee(c[5]))
            vale = nueva[0] > m[k][0] or nueva[1] > m[k][1] and k[0] in (REESCRITAS if nueva[0] == m[k][0] else DESHECHAS) if k in m else True
            if not vale:
                repetidas.add(k)
            m[k] = nueva
            vistas[k] += 1
        except (AssertionError, ValueError):
            malas.append(f"linea {i}: {li[:80]!r}")
    # Vale la ultima linea. Un mes de signal_* puede tener varias versiones cualesquiera (archiva.sh senales); una hora, solo si
    # cada una trae MAS filas que la anterior o, y despues, las mismas (REESCRITAS) o menos (DESHECHAS): por nada mas la vuelve a
    # archivar archiva.sh, que es quien mira que esa hora no este podada. La version de antes sigue en su fichero.
    malas += [f"{t} {h} esta {vistas[t, h]} veces" for t, h in sorted(repetidas) if not t.startswith("signal_")]
    return m, malas


def juzga() -> int:
    s = Sujeto()
    try:
        texto, origen = s.manifiesto()
    except (Canal, OSError) as exc:
        print(f"NO MEDIDO (CANAL): K115 no pudo leer el manifiesto: {exc}")
        return 2
    if not texto or not texto.strip():
        print(f"NO MEDIDO: K115 no hay manifiesto del archivo en {origen}")
        return 2
    m, malas = parsea(texto)
    try:
        ret = s.retencion()
        if s.prod:
            while dt.datetime.now(dt.UTC).minute in (0, 1, 2):  # lejos del ciclo de coinalyze-daily (:01)
                time.sleep(20)
        cab = s.sql("SELECT to_char(now() AT TIME ZONE 'UTC', 'YYYY-MM-DD\"T\"HH24:MI:SS\"Z\"');\n"
                    "WITH RECURSIVE x AS (SELECT min(symbol) AS s FROM orderflow_cinta UNION ALL "
                    "SELECT (SELECT min(symbol) FROM orderflow_cinta WHERE symbol > x.s) FROM x WHERE x.s IS NOT NULL) "
                    "SELECT coalesce(string_agg(s, ','), '') FROM x WHERE s IS NOT NULL;")
        ahora = lee(os.environ["K115_AHORA"]) if os.environ.get("K115_AHORA") else lee(cab[0][0])
        simbolos = cab[1][0] if len(cab) > 1 and cab[1] else ""
        # las horas que la base puede tener enteras: desde su ventana de retencion (o la primera archivada) hasta la
        # ultima cerrada hace >= 10 min
        ultima = (ahora - CERRADA).replace(minute=0, second=0, microsecond=0) - H1
        nacen = {t: lee(h) for t, h in s.sql("\n".join(
            f"SELECT '{t}', to_char(date_trunc('hour', min({TIEMPO.get(t, 'ts')}) AT TIME ZONE 'UTC'), "
            f"'YYYY-MM-DD\"T\"HH24:MI:SS\"Z\"') FROM {t};" for t in DESDE_LA_BASE if t in ret)) if h}
        cuenta, sentencias = {}, []
        for t, (_, _, por_simbolo) in TABLAS.items():
            if t not in ret:
                continue
            ts = TIEMPO.get(t, "ts")
            h = max(suelo(t, m, ret, ahora, nacen), techo(ahora - dt.timedelta(hours=ret[t])))
            while h <= ultima:
                filtro = f"symbol = ANY('{{{simbolos}}}'::text[]) AND " if por_simbolo else ""
                sentencias.append(f"SELECT '{t}', '{iso(h)}', count(*) FROM {t} WHERE {filtro}"
                                  f"{ts} >= '{iso(h)}' AND {ts} < timestamptz '{iso(h)}' + interval '1 hour';")
                h += H1
        lote: list[str] = []
        for q in [*sentencias, None]:
            if q is None or sum(map(len, lote)) + len(q) > LOTE:
                for t, h, n in s.sql("\n".join(lote)) if lote else []:
                    cuenta[(t, h)] = int(n)
                lote = []
            if q is not None:
                lote.append(q)
        if len(cuenta) != len(sentencias):
            raise Canal(f"la base devolvio {len(cuenta)} cuentas de {len(sentencias)} horas")
    except (Canal, ValueError, IndexError) as exc:
        print(f"NO MEDIDO (CANAL): K115 {exc}")
        return 2
    except NoMedido as exc:
        print(f"NO MEDIDO: K115 {exc}")
        return 2

    rojos, info, sin_juzgar = [f"manifiesto ilegible: {x}" for x in malas], [], []
    if not m and not malas:
        print(f"NO MEDIDO: K115 el manifiesto de {origen} no trae ninguna linea")
        return 2
    for t in TABLAS:
        if t not in ret:
            sin_juzgar.append(t)
            info.append(f"{t}: el release no trae {TABLAS[t][0]}: aun no tiene la tabla")
            continue
        con_filas = sorted(h for (tt, h), n in cuenta.items() if tt == t and n > 0)
        # la primera hora con filas es el borde que la poda recorta: (b) empieza en la siguiente
        borde = lee(con_filas[0]) if con_filas else None
        comparable = primera_comparable(t, borde, techo(ahora - dt.timedelta(hours=ret[t])), ahora)
        comparadas, eximidas = 0, 0
        h = desde = suelo(t, m, ret, ahora, nacen)
        while h <= ultima:
            k = (t, iso(h))
            n_base = cuenta.get(k)
            motivo = perdida(t, h)
            if motivo and (k in m or n_base):
                donde = "esta en el manifiesto" if k in m else f"la base la tiene ({n_base} filas)"
                rojos.append(f"(d) {t} {iso(h)}: declarada PERDIDA y {donde}: la declaracion de PERDIDAS ha caducado")
            if k in m:
                if n_base is not None and comparable is not None and h >= comparable:
                    comparadas += 1
                    if m[k][0] != n_base:
                        rojos.append(f"(b) {t} {iso(h)}: el manifiesto dice {m[k][0]} filas y la base tiene {n_base}")
            elif h + H1 + EXIGIBLE <= ahora:
                if n_base is not None and borde is not None and h >= borde:
                    rojos.append(f"(a) {t} {iso(h)}: cerro hace {int((ahora - h - H1).total_seconds() // 60)} min y "
                                 f"no esta en el manifiesto; la base aun la tiene ({n_base} filas)")
                elif motivo:
                    eximidas += 1
                else:
                    rojos.append(f"(d) {t} {iso(h)}: la base ya no la tiene y no esta en el manifiesto: perdida")
            h += H1
        if comparadas == 0:
            sin_juzgar.append(t)
        info.append(f"{t}: {sum(1 for (tt, _) in m if tt == t)} lineas desde {iso(desde)}"
                    f"{'' if NACE[t] else ' (sin NACE)'}, {comparadas} horas contadas "
                    f"contra la base (retencion {ret[t]} h, borde {iso(borde) if borde else '-'})"
                    + (di_perdidas(t, eximidas) if eximidas else "")
                    + (f"; comparada desde {iso(comparable)}, declarado"
                       if comparable and (borde is None or comparable != borde + H1) else ""))
    if not m:
        print(f"ROJO  K115 {rojos[0][:200]}")
        return 1
    ultima_escrita = max(e for _, e in m.values())
    hace = int((ahora - ultima_escrita).total_seconds() // 60)
    if ahora - ultima_escrita > EXIGIBLE:
        rojos.append(f"(c) la ultima linea del manifiesto se escribio a las {iso(ultima_escrita)}, hace {hace} min: "
                     "el archivador esta parado o no copia el manifiesto a 140")
    otras = sorted({t for (t, _) in m} - set(TABLAS))
    if otras:
        info.append(f"tablas del manifiesto que K115 no juzga: {', '.join(otras)}")
    info.append(f"manifiesto {origen}: {len(m)} lineas, la ultima escrita hace {hace} min; ahora {iso(ahora)}; "
                f"{len(cuenta)} horas contadas en la base")
    if rojos:
        print(f"ROJO  K115 {rojos[0][:200]}")
        for r in rojos[1:30]:
            print(f"   - {r}")
        if len(rojos) > 30:
            print(f"   - y {len(rojos) - 30} mas")
    elif sin_juzgar:
        # una base que no devuelve ninguna hora entera no absuelve (b): seria un VERDE sin sujeto
        print(f"NO MEDIDO: K115 (b) sin juzgar: la base no tiene ninguna hora entera archivada de {', '.join(sin_juzgar)}")
    else:
        print(f"VERDE  K115 · el archivo: {len(TABLAS)} tablas, ninguna hora sin archivar, las filas cuadran con la "
              f"base y el archivador escribio hace {hace} min")
    for i in info:
        print(f"   · {i}")
    return 1 if rojos else (2 if sin_juzgar else 0)


if __name__ == "__main__":
    sys.exit(juzga())
