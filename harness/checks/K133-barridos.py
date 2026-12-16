"""K133 · Barridos por día de las 5 tablas y cancelaciones por timeout en 140 (ver K133-los-barridos-y-las-cancelaciones.sh)."""

import os
import re
import subprocess
from collections import Counter
from datetime import UTC, date, datetime, timedelta

TABLAS = ("metrics_snapshot", "ohlcv", "signal_observation", "signal_outcome", "spot_trades_agg")
UMBRAL = 494_000_000
SEPARACION_MIN = timedelta(hours=20)
TIMEOUTS_MAX = 2
LOG = "/var/log/postgresql/postgresql-17-main.log"
# Del más viejo al más nuevo. Rota semanal: con .1 y .2.gz la ventana de 7 días queda cubierta aunque rotara hoy.
FICHEROS = f"{LOG}.2.gz {LOG}.1 {LOG}"
# prod pasa sus argumentos a un shell de 140 sin comillas: sin espacios en los patrones ni | ; & $ < > comillas comodines.
SENTENCIAS = {
    "primeras": f"zgrep -h -m 1 -e ^20 {FICHEROS}",
    "ultimas": f"tail -q -n 50 {LOG}.1 {LOG}",
    "cancelaciones": "zgrep -h -e canceling.statement.due.to.statement.timeout"
    f" -e canceling.statement.due.to.lock.timeout {FICHEROS}",
}
FECHA = re.compile(r"(\d{4}-\d{2}-\d{2}) \d{2}:\d{2}:\d{2}(?:\.\d+)? (\S+) ")
CANCELA = re.compile(r"ERROR:  canceling statement due to (statement|lock) timeout")


class NoMedido(Exception):
    pass


def corre(variable, argumento, **entorno):
    r = subprocess.run([os.environ[variable], argumento], capture_output=True, text=True,
                       env=dict(os.environ, **entorno))
    if r.returncode:
        motivo = (r.stderr.strip().splitlines() or ["sin stderr"])[-1][:160]
        raise NoMedido(f"NO MEDIDO (CANAL): {os.path.basename(os.environ[variable])} rc={r.returncode}: {motivo}")
    return r.stdout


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


def fechadas(texto):
    return [(date.fromisoformat(m.group(1)), m.group(2), linea)
            for linea in texto.splitlines() if (m := FECHA.match(linea))]


def cancelaciones(hoy):
    """Devuelve (estado, máximo por día de statement_timeout, detalle)."""
    dias = [hoy - timedelta(days=k) for k in range(int(os.environ["K133_DIAS"]), 0, -1)]
    leido = {}
    for clave, sentencia in SENTENCIAS.items():
        leido[clave] = corre("K133_PROD", sentencia, MAX_BYTES="4000000")
        if "[CORTADO" in leido[clave]:
            raise NoMedido(f"NO MEDIDO: la salida de prod vino cortada ({clave})")
    primeras, ultimas = fechadas(leido["primeras"]), fechadas(leido["ultimas"])
    if not primeras or not ultimas:
        visto = (leido["primeras"].strip().splitlines() or ["nada"])[0][:120]
        raise NoMedido(f"NO MEDIDO: el log de Postgres de 140 no tiene líneas con fecha ({LOG}, .1, .2.gz): {visto}")
    zonas = {z for _, z, _ in primeras + ultimas} - {"UTC", "GMT"}
    if zonas:
        raise NoMedido(f"NO MEDIDO: el log no está en UTC ({', '.join(sorted(zonas))}): los días no casarían")
    desde, hasta = min(d for d, _, _ in primeras), max(d for d, _, _ in ultimas)
    if desde >= dias[0] or hasta < hoy:
        raise NoMedido(f"NO MEDIDO: el log va del {desde} al {hasta} y la ventana es {dias[0]}..{dias[-1]} entera")

    cuentas = {"statement": Counter(), "lock": Counter()}
    for dia, _, linea in fechadas(leido["cancelaciones"]):
        if dia in dias and (m := CANCELA.search(linea)):
            cuentas[m.group(1)][dia] += 1
    maximo = max((cuentas["statement"][d] for d in dias), default=0)
    malos = [f"{cuentas['statement'][d]} el {d}" for d in dias if cuentas["statement"][d] >= TIMEOUTS_MAX]
    locks = sum(cuentas["lock"][d] for d in dias)
    detalle = (f"statement_timeout {sum(cuentas['statement'][d] for d in dias)} en {dias[0]}..{dias[-1]}"
               f"{' · 2 o más: ' + ', '.join(malos) if malos else ''} · lock_timeout {locks} (no decide)")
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
