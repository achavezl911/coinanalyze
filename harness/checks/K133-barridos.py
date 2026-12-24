"""K133 · Barridos por día de las 5 tablas y cancelaciones por timeout en 140 (ver K133-los-barridos-y-las-cancelaciones.sh)."""

import os
import re
import subprocess
from collections import Counter
from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

TABLAS = ("metrics_snapshot", "ohlcv", "signal_observation", "signal_outcome", "spot_trades_agg")
UMBRAL = 494_000_000
SEPARACION_MIN = timedelta(hours=20)
TIMEOUTS_MAX = 2
LOG = "/var/log/postgresql/postgresql-17-main.log"
# Del más viejo al más nuevo. Rota semanal: con .1 y .2.gz la ventana de 7 días queda cubierta aunque rotara hoy.
FICHEROS = (f"{LOG}.2.gz", f"{LOG}.1", LOG)
# prod pasa sus argumentos a un shell de 140 sin comillas: sin espacios en los patrones ni | ; & $ < > comillas comodines.
# Cada salida trae su prueba de lectura: tail -v pone la cabecera de cada fichero y la de cancelaciones ACABA con la
# primera línea con fecha de cada fichero (-n la distingue), en la misma llamada.
ULTIMAS = f"tail -v -n 50 {FICHEROS[1]} {FICHEROS[2]}"
# zgrep -a: el log de 140 trae bytes que no son texto, y sin -a grep contesta «binary file matches» en vez de las lineas:
# la noche del 2026-12-23 la medida se perdio (HAL-3), porque el corte de luz del 12-22 dejo 2 738 bytes a cero en el log.
# Las del 12-18 al 12-22 si midio, y salio ROJO. Tambien pueden ser los de un nombre de usuario ajeno.
CANCELACIONES = (f"find {' '.join(FICHEROS)} -exec zgrep -a -H -e canceling.statement.due.to.statement.timeout"
                 " -e canceling.statement.due.to.lock.timeout {} + -exec zgrep -a -H -n -m 1 -e ^20 {} +")
FECHA = re.compile(r"(\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}(?:\.\d+)?) (\S+) ")
CANCELA = re.compile(r"ERROR:  canceling statement due to (statement|lock) timeout")
# QUIEN la sufrio (log_line_prefix de 140: «%m [%p] %q%u@%d »). Solo se aparta al rol de lectura del arnes, porque sus
# cancelaciones son las de los propios checks (MED-6: K68, una por noche); se cuentan y se dicen, pero no deciden. NO es
# una lista de «usuarios buenos»: cualquier otro -un servicio nuevo, uno que nadie conoce, una linea sin usuario- decide.
LECTOR = "coinalyze_ro"
USUARIO = re.compile(FECHA.pattern + r"\[\d+\] ([^@\s]+)@\S+ ERROR:  ")
HUECO_MAX = timedelta(days=1)


class NoMedido(Exception):
    pass


def _texto(crudo):
    """Los bytes que no son UTF-8 salen como el caracter de sustitucion: ni paran la lectura ni parten la linea."""
    return crudo.decode("utf-8", "replace")


def corre(variable, argumento, **entorno):
    r = subprocess.run([os.environ[variable], argumento], capture_output=True, env=dict(os.environ, **entorno))
    if r.returncode:
        motivo = (_texto(r.stderr).strip().splitlines() or ["sin stderr"])[-1][:160]
        raise NoMedido(f"NO MEDIDO (CANAL): {os.path.basename(os.environ[variable])} rc={r.returncode}: {motivo}")
    return _texto(r.stdout)


def lee_estado(fichero):
    lecturas = []
    try:
        with open(fichero) as f:
            lineas = f.read().splitlines()
    except FileNotFoundError:
        return lecturas
    for linea in lineas:
        instante, *campos = linea.split("\t")
        try:
            valores = dict(c.split("=") for c in campos)
            lecturas.append((datetime.fromisoformat(instante), {t: int(valores[t]) for t in TABLAS}))
        except (ValueError, KeyError):
            continue
    return sorted(lecturas, key=lambda x: x[0])


def barridos(ahora):
    """Devuelve (estado, cifra por día o None, detalle)."""
    salida = corre("K133_PRODSQL", "SELECT relname, seq_tup_read FROM pg_stat_user_tables WHERE schemaname = 'public'"
                   f" AND relname IN ({', '.join(repr(t) for t in TABLAS)}) ORDER BY relname")
    actual = {}
    for linea in salida.splitlines():
        tabla, _, valor = linea.partition("|")
        if tabla in TABLAS and valor.isdigit():
            actual[tabla] = int(valor)
    faltan = [t for t in TABLAS if t not in actual]
    if faltan:
        raise NoMedido(f"NO MEDIDO: prodsql no dio seq_tup_read de {', '.join(faltan)}")

    fichero = os.environ["K133_ESTADO"]
    previas = [lp for lp in lee_estado(fichero) if lp[0] < ahora]
    try:
        with open(fichero, "a") as f:
            f.write("\t".join([ahora.isoformat(), *(f"{t}={actual[t]}" for t in TABLAS)]) + "\n")
    except OSError as error:
        raise NoMedido(f"NO MEDIDO: no pude guardar la lectura en {fichero}: {error}") from error

    horas = timedelta(hours=int(os.environ["K133_HORAS"]))
    candidatas = [lp for lp in previas if ahora - lp[0] >= SEPARACION_MIN]
    if not candidatas:
        desde = (min(lp[0] for lp in previas) if previas else ahora) + SEPARACION_MIN
        raise NoMedido(f"NO MEDIDO: ninguna lectura guardada de hace 20 h o más ({len(previas)} en {fichero});"
                       f" medirá desde {desde:%Y-%m-%dT%H:%MZ}")
    referencia = min(candidatas, key=lambda lp: abs(ahora - lp[0] - horas))
    serie = [lp for lp in previas if lp[0] >= referencia[0]] + [(ahora, actual)]
    for (t0, l0), (t1, l1) in zip(serie, serie[1:], strict=False):
        bajan = [t for t in TABLAS if l1[t] < l0[t]]
        if bajan:
            raise NoMedido(f"NO MEDIDO: seq_tup_read bajó en {', '.join(bajan)} entre {t0:%Y-%m-%dT%H:%MZ} y"
                           f" {t1:%Y-%m-%dT%H:%MZ} (reinicio de estadísticas); medirá desde"
                           f" {t1 + SEPARACION_MIN:%Y-%m-%dT%H:%MZ}")
    escala = horas / (ahora - referencia[0])
    por_tabla = {t: (actual[t] - referencia[1][t]) * escala for t in TABLAS}
    cifra = sum(por_tabla.values())
    reparto = ", ".join(f"{t} {v / 1e6:.0f} M" for t, v in sorted(por_tabla.items(), key=lambda x: -x[1]))
    detalle = (f"contra la lectura de {referencia[0]:%Y-%m-%dT%H:%MZ} ({(ahora - referencia[0]) / timedelta(hours=1):.1f} h,"
               f" escalada a {horas / timedelta(hours=1):.0f} h): {reparto}")
    return ("ROJO" if cifra >= UMBRAL else "VERDE"), cifra, detalle


def lee_prod(clave, sentencia):
    # TODO=1: prod corta en 8000 bytes salvo con él; una salida cortada o vacía no se da por buena.
    texto = corre("K133_PROD", sentencia, TODO="1")
    if "[CORTADO" in texto:
        raise NoMedido(f"NO MEDIDO: la salida de prod vino cortada ({clave})")
    # Solo «\n» acaba una linea del log: splitlines() la parte tambien en un \r, un \f o un \x85 de dentro.
    return [linea for linea in texto.split("\n") if linea.strip()]


def trozos(linea):
    """Un corte de luz deja un tramo de ceros en el log, y lo que Postgres escribe al volver sigue en la MISMA linea:
    cada trozo entre ceros es una linea suya."""
    return [t for t in linea.split("\0") if t]


def raro(clave, linea):
    return NoMedido(f"NO MEDIDO: el log de 140 no dio lo esperado en {clave}: {linea[:160]}")


class Reloj:
    """Pasa a UTC la hora de una línea con SU zona: UTC/GMT por la abreviatura; si no, log_timezone de 140 (prodsql),
    y la abreviatura de la línea tiene que casar con una sola hora de esa zona. Nunca se adivina."""

    def __init__(self):
        self.zona = None

    def utc(self, linea):
        m = FECHA.match(linea)
        local, abrev = datetime.fromisoformat(m.group(1)), m.group(2)
        if abrev in ("UTC", "GMT"):
            return local.replace(tzinfo=UTC)
        if self.zona is None:
            filas = corre("K133_PRODSQL", "SELECT name, setting FROM pg_settings WHERE name = 'log_timezone'")
            nombre = filas.strip().removeprefix("log_timezone|")
            if not filas.startswith("log_timezone|") or not nombre or "\n" in nombre:
                raise NoMedido(f"NO MEDIDO: prodsql no dio log_timezone: {filas.strip()[:120] or 'nada'}")
            try:
                self.zona = ZoneInfo(nombre)
            except (ZoneInfoNotFoundError, ValueError) as error:
                raise NoMedido(f"NO MEDIDO: log_timezone {nombre} es una zona desconocida") from error
        horas = {a.astimezone(UTC) for f in (0, 1) if (a := local.replace(tzinfo=self.zona, fold=f)).tzname() == abrev
                 and a.astimezone(UTC).astimezone(self.zona).replace(tzinfo=None) == local}
        if len(horas) != 1:
            raise NoMedido(f"NO MEDIDO: «{m.group(0).strip()}» no es una hora {'única' if horas else 'posible'}"
                           f" de log_timezone {self.zona.key}")
        return horas.pop()


def cancelaciones(hoy):
    """Devuelve (estado, máximo por día UTC de statement_timeout, detalle)."""
    dias = [hoy - timedelta(days=k) for k in range(int(os.environ["K133_DIAS"]), 0, -1)]
    inicio_ventana, fin_ventana = (datetime.combine(d, datetime.min.time(), UTC) for d in (dias[0], hoy))
    reloj = Reloj()

    ultima, fichero = {}, None
    for linea in lee_prod("ultimas", ULTIMAS):
        if (c := re.fullmatch(r"==> (.+) <==", linea)) and c.group(1) in FICHEROS:
            fichero = c.group(1)
        elif fichero is None or linea.startswith("tail: "):
            raise raro("ultimas", linea)
        elif con_fecha := [t for t in trozos(linea) if FECHA.match(t)]:
            ultima[fichero] = con_fecha[-1]
    primera, lineas = {}, []
    for linea in lee_prod("cancelaciones", CANCELACIONES):
        f = next((f for f in FICHEROS if linea.startswith(f + ":")), None)
        resto = linea[len(f) + 1:] if f else ""
        if (n := re.match(r"\d+:", resto)) and FECHA.match(resto[n.end():]) and f not in primera:
            primera[f] = resto[n.end():]
        elif not primera and (suyas := [t for t in trozos(resto) if "canceling" in t]) and all(map(FECHA.match, suyas)):
            lineas += suyas
        else:
            raise raro("cancelaciones", linea)
    faltan = [f for f in FICHEROS if f not in primera] + [f for f in FICHEROS[1:] if f not in ultima]
    if faltan:
        raise NoMedido(f"NO MEDIDO: el log de 140 no dio la primera y la última línea de {', '.join(faltan)}")

    # Cobertura: del vivo hacia atrás hasta el inicio de la ventana, sin huecos de más de un día entre ficheros.
    hasta = reloj.utc(ultima[LOG])
    if hasta < fin_ventana:
        raise NoMedido(f"NO MEDIDO: el log de 140 acaba el {hasta:%Y-%m-%dT%H:%MZ}, antes de hoy {hoy}")
    desde = reloj.utc(primera[LOG])
    for viejo, nuevo in zip(FICHEROS[1::-1], FICHEROS[:0:-1], strict=True):
        if desde <= inicio_ventana:
            break
        if viejo in ultima:
            fin_viejo = reloj.utc(ultima[viejo])
        else:  # .gz: sin tail, se busca una línea suya en las 24 h antes de la primera del siguiente
            local = datetime.fromisoformat(FECHA.match(primera[nuevo]).group(1))
            horas = sorted({f"-e ^{local - timedelta(hours=h):%Y-%m-%d.%H}" for h in range(24)})
            sonda = lee_prod("enlace", f"zgrep -a -H -m 1 {' '.join(horas)} {viejo}")
            if any(not (x.startswith(viejo + ":") and FECHA.match(x[len(viejo) + 1:])) for x in sonda):
                raise raro("enlace", next(x for x in sonda if not x.startswith(viejo + ":")) if sonda else "")
            fin_viejo = reloj.utc(sonda[0][len(viejo) + 1:]) if sonda else None
        if fin_viejo is None or desde - fin_viejo > HUECO_MAX:
            raise NoMedido(f"NO MEDIDO: el log de 140 tiene un hueco de más de un día entre {os.path.basename(viejo)}"
                           f" y {os.path.basename(nuevo)} (este empieza el {desde:%Y-%m-%dT%H:%MZ})")
        desde = reloj.utc(primera[viejo])
    if desde > inicio_ventana:
        raise NoMedido(f"NO MEDIDO: el log de 140 empieza el {desde:%Y-%m-%dT%H:%MZ} y la ventana es"
                       f" {dias[0]}..{dias[-1]} entera")

    cuentas = {"statement": Counter(), "lock": Counter()}
    aparte = Counter()
    for linea in lineas:
        dia = reloj.utc(linea).date()
        if dia in dias and (m := CANCELA.search(linea)):
            if m.group(1) == "statement" and (u := USUARIO.match(linea)) and u.group(3) == LECTOR:
                aparte[dia] += 1
            else:
                cuentas[m.group(1)][dia] += 1
    maximo = max((cuentas["statement"][d] for d in dias), default=0)
    malos = [f"{cuentas['statement'][d]} el {d}" for d in dias if cuentas["statement"][d] >= TIMEOUTS_MAX]
    locks = sum(cuentas["lock"][d] for d in dias)
    detalle = (f"statement_timeout {sum(cuentas['statement'][d] for d in dias)} en {dias[0]}..{dias[-1]}"
               f"{' · 2 o más: ' + ', '.join(malos) if malos else ''} · lock_timeout {locks} (no decide)"
               f"{f' · {LECTOR} {aparte.total()}, máx {max(aparte.values())}/día (el arnés: aparte, no decide)' if aparte else ''}"
               f"{f' · días UTC, log en {reloj.zona.key}' if reloj.zona else ''}")
    return ("ROJO" if malos else "VERDE"), maximo, detalle


def main():
    reloj = os.environ.get("K133_RELOJ")
    ahora = datetime.fromisoformat(reloj) if reloj else datetime.now(UTC)
    medidas = {}
    for nombre, mide, cuando in (("barridos", barridos, ahora), ("cancelaciones", cancelaciones, ahora.date())):
        try:
            medidas[nombre] = mide(cuando)
        except NoMedido as error:
            medidas[nombre] = "NO MEDIDO", None, str(error)
        except (OSError, ValueError, KeyError) as error:
            medidas[nombre] = "NO MEDIDO", None, f"NO MEDIDO: {type(error).__name__}: {error}"
    b, c = medidas["barridos"][1], medidas["cancelaciones"][1]
    print(f"barridos {'NO MEDIDO' if b is None else f'{b / 1e6:.0f} M'}/dia (umbral {UMBRAL // 1_000_000} M)"
          f" · cancelaciones max {'NO MEDIDO' if c is None else c}/dia en {os.environ['K133_DIAS']} dias")
    for nombre, (estado, _, detalle) in medidas.items():
        print(f"  {nombre}: {detalle}" if estado == "NO MEDIDO" else f"  {nombre}: {estado}: {detalle}")
    estados = {nombre: estado for nombre, (estado, _, _) in medidas.items()}
    if "ROJO" in estados.values():
        print(f"ROJO: {', '.join(n for n, e in estados.items() if e == 'ROJO')}")
        return 1
    if "NO MEDIDO" in estados.values():
        print("NO MEDIDO: sin las dos medidas no hay veredicto")
        return 2
    print("VERDE")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
