"""El banco de puerta72: 72 h sanas en 140 y 143, y lo que se le cambie. Los dobles de prodsql y prod son guiones de sh que
dan lo que daria 140: una linea JSON por fila y la fila de fin (prodsql), el journal en short-unix (prod). Que la consulta
de verdad da estas filas lo prueba tests/test_puerta72_postgres.py contra Postgres.

Los de prod OBEDECEN lo que decide: journalctl, --since, --until (los dos bordes entran) y -n (las mas nuevas), y pone su
«-- Boot» solo entre dos lineas de arranques distintos de las que ensena; systemctl is-active contesta por las unidades que
se le nombran, en ese orden. Lo que una prueba cambia con `cambia` sale tal cual: ahi la respuesta es la prueba."""

import importlib.machinery
import importlib.util
import json
import subprocess
import sys
import tempfile
from datetime import UTC, datetime, timedelta
from functools import lru_cache
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
GUION = ROOT / "harness/bin/puerta72"


def _carga():
    spec = importlib.util.spec_from_loader("puerta72", importlib.machinery.SourceFileLoader("puerta72", str(GUION)))
    mod = importlib.util.module_from_spec(spec)
    sys.modules["puerta72"] = mod
    spec.loader.exec_module(mod)
    return mod


p72 = _carga()
CONTROLES = tuple(sorted(f.stem for f in (ROOT / "harness/checks").glob("K*.sh")))  # los de verdad: una noche entera los trae todos
_REPO = tempfile.TemporaryDirectory(prefix="puerta72-repo-")


def _git(*orden: str, entra: str = "") -> str:
    fijo = {f"GIT_{q}_{x}": y for q in ("AUTHOR", "COMMITTER") for x, y in (("NAME", "x"), ("EMAIL", "x@x"), ("DATE", "1790000000 +0000"))}
    return subprocess.run(["git", "-C", _REPO.name, *orden], input=entra, capture_output=True, text=True, check=True, env=fijo | {
        "PATH": "/usr/bin:/bin", "GIT_CONFIG_NOSYSTEM": "1", "HOME": _REPO.name}).stdout.strip()


@lru_cache
def repo_de_mentira() -> Path:
    """El clon donde puerta72 mira que controles tenia cada release."""
    _git("init", "-q")
    return Path(_REPO.name)


@lru_cache
def commit_con(nombres: tuple[str, ...]) -> str:
    """Un release cuyo harness/checks trae esos K*.sh, su .py de al lado y un control .bash, que no son checks."""
    repo_de_mentira()
    hoja = _git("hash-object", "-w", "--stdin")
    arbol = _git("mktree", entra="".join(f"100755 blob {hoja}\t{n}\n" for n in [*(f"{c}.sh" for c in nombres), "K00-de-al-lado.py", "K00-control.bash"]))
    for carpeta in ("checks", "harness"):
        arbol = _git("mktree", entra=f"040000 tree {arbol}\t{carpeta}\n")
    return _git("commit-tree", arbol, "-m", "x")


def ep(texto: str) -> int:
    return int(datetime.fromisoformat(texto).timestamp())


B = ep("2026-12-28T16:00:00+00:00")  # 10:00 de CDMX
A = B - 72 * 3600
AHORA = B + 900
TODAS = [(v, a) for v in p72.VENUES for a in p72.ACTIVOS]
TRIM = (("binance_usdm", "BTCUSDT_270326"), ("bybit_linear", "ETHUSDT-26MAR27"), ("bybit_inverse", "BTCUSDH27"))
VENCIDO = ("binance_usdm", "BTCUSDT_261225")  # acabo a las 08:00Z del 25-12, ocho horas antes de la ventana
MERCADO = {"binance_spot": "spot", "bybit_spot": "spot", "okx_spot": "spot", "coinbase_spot": "spot"}

NADA = "-- No entries --\n"  # lo que escribe journalctl cuando nada casa
NO_CORRIA = "orderflow: el servicio no corria; nadie escucho esos minutos"  # app/orderflow.py, declara_parada_anterior
PRODSQL = """#!/bin/sh
D={d}
printf '%s\\n' "$#" "$*" >> "$D/argv"
n=${{1#*puerta72:}}; n=${{n%% *}}
echo "$n" >> "$D/llamadas"
[ -f "$D/$n.lento" ] && exec sleep 30
cat "$D/$n.out"
[ -f "$D/$n.rc" ] || exit 0
echo 'psql:<stdin>:1: ERROR:  canceling statement due to statement timeout' >&2
exit "$(cat "$D/$n.rc")"
"""
PROD = """#!/bin/sh
D={d}
printf '%s\\n' "$#" "$*" >> "$D/argv"
s= u= m= antes=
for x in "$@"; do
  case $x in --since=@*) s=${{x#--since=@}} ;; --until=@*) u=${{x#--until=@}} ;; esac
  [ "$antes" = -n ] && m=$x
  antes=$x
done
case "$*" in
  *coinalyze-backup*"-n 1") n=alcance_copia ;; *nginx*"-n 1") n=alcance_systemd ;; *"-n 1") n=alcance_colectores ;; *--grep=_disconnected*) n=caidas ;; *--grep=_silencio*) n=silencios ;;
  *is-active*) n=activas ;; *is-enabled*) n=interruptor ;; *--grep=libro_fotografo_tarde*) n=tarde ;; *coinalyze-backup*) n=copia ;; *_PID=1*) n=unidades ;; *) exit 9 ;;
esac
echo "$n" >> "$D/llamadas"
case $n in alcance_*) ls "$D/$n".* > /dev/null 2>&1 || n=alcance ;; esac  # las tres dan lo mismo, si no se cambia una
[ -f "$D/$n.lento" ] && exec sleep 30
[ -f "$D/$n.out" ] || n=alcance
if [ -f "$D/$n.crudo" ] || [ "$n" = interruptor ]; then cat "$D/$n.out"
elif [ "$n" = activas ]; then
  awk -v q="$*" '{{ e[$1] = $2 }} END {{ k = split(q, u, " "); for (i = 3; i <= k; i++) print (u[i] in e) ? e[u[i]] : "inactive" }}' "$D/$n.out"
else awk -v s="$s" -v u="$u" -v m="$m" '
  /^-- Boot / {{ boot++; marca[boot] = $0; next }}
  /^-- No entries --/ {{ next }}
  /^[0-9]+[.0-9]* / {{ n++; t[n] = $1 + 0; b[n] = boot + 0; x[n] = $0; next }}
  {{ x[n] = x[n] "\\n" $0 }}
  END {{
    for (i = 1; i <= n; i++) if ((s == "" || t[i] >= s + 0) && (u == "" || t[i] <= u + 0)) y[++k] = i
    for (j = (m != "" && k > m + 0) ? k - m + 1 : 1; j <= k; j++) {{
      if (hay && b[y[j]] != ya) print marca[b[y[j]]]
      print x[y[j]]; hay = 1; ya = b[y[j]]
    }}
    if (!hay) print "-- No entries --"
  }}' "$D/$n.out"
fi
[ -f "$D/$n.rc" ] || exit 0
echo 'prod: respuesta INCOMPLETA: la conexion acabo sin la marca de fin de la orden (ssh rc=255)' >&2
exit "$(cat "$D/$n.rc")"
"""


def sql(filas, desde=A - 86400) -> str:
    return "".join(json.dumps(f) + "\n" for f in [*filas, {"fin": len(filas), "desde": desde}])


def linea(t: float, de: str, texto: str) -> str:
    return f"{t:.6f} {de}: {texto}\n"


def app(t: float, modulo: str, texto: str, nivel: str = "WARNING") -> str:
    """Una linea de un colector en el journal: lo que escribe app/logging_setup.py detras de su proceso."""
    return linea(t, "python[812]", f"{datetime.fromtimestamp(t, UTC):%Y-%m-%d %H:%M:%S},120 {nivel} app.{modulo} {texto}")


def ciclo(t: float, unidad: str, *, solo: bool = False) -> list[tuple[float, str]]:
    """El reinicio de una unidad en el journal de systemd: ordenado, o caido y rearrancado."""
    s = "systemd[1]"
    if solo:
        return [(t, linea(t, s, f"{unidad}.service: Main process exited, code=exited, status=70/SOFTWARE")),
                (t + .1, linea(t + .1, s, f"{unidad}.service: Failed with result 'exit-code'.")),
                (t + 5, linea(t + 5, s, f"{unidad}.service: Scheduled restart job, restart counter is at 1.")),
                (t + 5.2, linea(t + 5.2, s, f"Started {unidad}.service - Coinalyze."))]
    return [(t, linea(t, s, f"Stopping {unidad}.service - Coinalyze...")),
            (t + 3, linea(t + 3, s, f"{unidad}.service: Deactivated successfully.")),
            (t + 3.1, linea(t + 3.1, s, f"Stopped {unidad}.service - Coinalyze.")),
            (t + 9, linea(t + 9, s, f"Started {unidad}.service - Coinalyze."))]


class Banco:
    """Sano al nacer. `faltas`: (feed, venue, activo, t) -> segundos que faltan, o None si el minuto no tiene fila."""

    def __init__(self, tmp: Path) -> None:
        self.d = tmp / "canal"
        self.estado = tmp / "estado"
        (self.estado / "noche").mkdir(parents=True)
        self.d.mkdir()
        for nombre, texto in (("prodsql", PRODSQL), ("prod", PROD)):
            f = tmp / nombre
            f.write_text(texto.format(d=self.d), encoding="utf-8")
            f.chmod(0o755)
        self.tmp = tmp
        self.b = B
        self.journal = A - 100  # lo mas viejo que guarda el journal de 140
        self.faltas: dict = {}
        self.huecos: list[dict] = []
        self.ops = {t: 20_000 for t in range(A, B, 60)}
        self.sin_cinta: set = set()  # (venue, activo) sin una operacion en toda la ventana
        self.velas = {(a, t): 1000 for a in p72.ACTIVOS for t in range(A, B, 60)}
        self.medido: list[dict] = []
        self.ajenos: list[dict] = []
        # derivados_vivo: serie -> [su ultima fila antes de la ventana, la primera de dentro y la ultima], y los ratos sin filas
        self.vivo = {s: [A - 3, A + 2, B - 3] for s in (*p72.PERPETUOS, *TRIM)} | {VENCIDO: [ep("2026-12-25T07:59:31+00:00"), None, None]}
        self.callan: list[tuple] = []  # (serie, ultima fila de antes, primera de despues)
        self.sin_leer_derivados: list[dict] = []  # sus filas de data_gap
        self.interruptor = "enabled"
        self.caidas: list[tuple[float, str]] = []
        self.silencios: list[tuple[float, str]] = []
        self.tarde: list[tuple[float, str]] = []
        self.unidades: list[tuple[float, str]] = []
        self.activas = dict.fromkeys(p72.UNIDADES, "active")
        self.copias = [ep(f"2026-12-{d}T10:07:00+00:00") for d in (25, 26, 27, 28)]
        self.tamano = [{"symbol": a, "dia": f"2026-12-{d}", "perdida": False} for a in p72.ACTIVOS for d in range(23, 28)]
        self.minuto = [{"symbol": a, "t": t} for a in p72.ACTIVOS for t in range(A // 3600 * 3600, B, 3600)]
        self.diaria = [{"symbol": s, "dia": f"2026-12-{d}", "medida": True} for s in p72.VELA for d in range(23, 29)]
        self.serie = [(t + 2, SANO) for t in range(A, B, 60)]
        self.fuera = [(B - 86400, "OK", "subida")]
        self.noches = {f"2026-12-{d}": [(c, "VERDE") for c in CONTROLES] for d in (26, 27, 28)}
        self.release: dict[str, tuple[str, ...]] = {}  # noche -> los K*.sh del release que la escribio; por omision, los del arbol
        self.rc_noche = dict.fromkeys(self.noches, "0")
        self.lista = self.nomed = "# check<TAB>tarea<TAB>hasta<TAB>razon\n"
        self.cambia: dict[str, object] = {}  # nombre.out -> f(texto) justo antes de correr

    # -- lo que se estropea --
    def falta(self, feed: str, venue: str, activo: str, t: int, s: int | None, prueba: str | None = "disconnect",
              motivo: str = "ok") -> None:
        """Un minuto incompleto con su hueco declarado, como lo escribe el colector."""
        self.faltas[(feed, venue, activo, t)] = s
        if prueba:
            queda = 60 - (60 if s is None else s)
            self.hueco(feed, venue, activo, t, t + 60, prueba,
                       f"libro: minuto con {queda} s de 60 con libro valido de {venue} ({motivo})" if feed == "libro" else
                       f"orderflow: minuto con {queda} s de 60 cubiertos por la conexion de {venue}")

    def hueco(self, feed, venue, activo, desde, hasta, prueba, motivo, cola=None, recuperado=False, repone=False) -> None:
        self.huecos.append({"feed": feed, "venue": venue, "symbol": activo, "desde": desde, "hasta": hasta, "prueba": prueba,
                            "motivo": motivo, "recuperado": recuperado, "repone": repone, "cola": cola})

    def deriva(self, series, desde: float, hasta: float, prueba: str | None = "source_failure", motivo: str = "sin motivo",
               motivos: list | None = None, viejo: bool = False) -> None:
        """Un rato sin leer de unas series de derivados: sus filas faltan, y con `prueba` el colector lo declara, con sus motivos
        ([[segundos, motivo], ...]; por defecto, `motivo` todo el rato). viejo: como el colector de antes de LG2-U, sin ellos."""
        if prueba == "source_failure" and not viejo:
            motivos = motivos or [[hasta - desde, motivo]]
        for s in series:
            if prueba:
                self.sin_leer_derivados.append({
                    "venue": s[0], "symbol": s[1], "desde": desde, "hasta": hasta, "prueba": prueba, "n": 0, "motivos": motivos, "motivo":
                    f"derivados: {s[0]} {s[1]} sin muestra nueva ({motivo})" if prueba == "source_failure" else f"derivados: {prueba}"})
            antes, primera, ultima = self.vivo[s]
            if desde <= A and hasta >= B:
                self.vivo[s] = [desde, None, None]
            elif desde <= A:
                self.vivo[s] = [desde, hasta, ultima]
            elif hasta >= B:
                self.vivo[s] = [antes, primera, desde]
            else:
                self.callan.append((s, desde, hasta))

    def _derivados(self) -> list[dict]:
        """Lo que devuelve q_derivados."""
        def fila(s, desde, hasta, n=1):
            return {"venue": s[0], "symbol": s[1], "desde": desde, "hasta": hasta, "prueba": None, "motivo": None, "motivos": None, "n": n}
        out = []
        for s, (antes, primera, ultima) in self.vivo.items():
            out += [fila(s, antes, primera), fila(s, ultima, None)] if primera else [fila(s, antes, None, 0)] if antes else []
        return out + [fila(*c) for c in self.callan if c[2] - c[1] > p72.CALLA_S] + self.sin_leer_derivados

    def repuesto(self, venue, activo, desde, minutos=1, *, motivo=NO_CORRIA, prueba="collector_outage", cerrado=True) -> None:
        """Un hueco del order flow despues de scripts/orderflow_repone.py: sus minutos, con sus 60 s de cobertura."""
        self.hueco("orderflow", venue, activo, desde, desde + 60 * minutos, prueba, motivo, None, cerrado, True)

    def cae(self, feed: str, venue: str, t: float, error: str = "ConnectionClosedError", code="1006") -> None:
        self.caidas.append((t, app(t, feed, f"{feed}_disconnected venue={venue} error={error} code={code}")))

    # -- lo que responde cada canal --
    def _cobertura(self, feed: str) -> list[dict]:
        """Lo que devuelve q_cobertura: solo las filas incompletas y los bordes de lo que no tiene fila."""
        suyas = {}
        for (f, v, a, t), s in self.faltas.items():
            if f == feed:
                suyas.setdefault((v, a), {})[t] = s
        out = []
        for v, a in TODAS:
            mias = suyas.get((v, a), {})
            hay = [t for t in range(A, B, 60) if mias.get(t, 0) is not None]
            for i, t in enumerate(hay):
                ant, sig = hay[i - 1] if i else None, hay[i + 1] if i + 1 < len(hay) else None
                if t in mias or ant is None or sig is None or sig - t > 60:
                    out.append({"symbol": a, "venue": v, "t": t, "s": 60 - mias.get(t, 0), "ant": ant, "sig": sig, "entero": A})
        return out

    def _operaciones(self) -> list[dict]:
        """Lo que devuelve q_operaciones: la suma de cada minuto, y la de cada serie en la ventana."""
        total = sum(self.ops.values())
        return [{"t": t, "venue": None, "symbol": None, "n": n} for t, n in self.ops.items()] + [
            {"t": None, "venue": v, "symbol": a, "n": 0 if (v, a) in self.sin_cinta else total // 27} for v, a in TODAS if self.ops]

    def _tabla(self, fecha: str) -> str:
        filas, head = self.noches[fecha], commit_con(tuple(self.release.get(fecha, CONTROLES)))
        n = [sum(e == x for _, e in filas) for x in ("VERDE", "ROJO", "NOMED")]
        return "\n".join([
            f"# verify-noche fecha={fecha} inicio={fecha}T06:20:04Z fin={fecha}T06:41:30Z duracion_s=1286 rc={self.rc_noche[fecha]} "
            "espera_s=0 ocupado=no carga1=0.51/2.10 arbol=main@2ca0fb8b " + f"head={head} head_fecha=2026-12-22T01:00:00+00:00 ayer=ok rc=1",
            *(f"{c}\t{e}\t3\t{e}: lo que dijo" for c, e in filas), f"# resumen {n[0]} {n[1]} {n[2]}"]) + "\n"

    def escribe(self) -> None:
        horas: dict = {}
        for (a, t), v in self.velas.items():
            horas.setdefault((f"{a}USDT_PERP.A", t // 3600), []).append((t, v))
        velas = [{"symbol": s, "t": [t for t, _ in x], "v": [v for _, v in x]} for (s, _), x in horas.items()]
        ordena = lambda xs: "".join(ln for _, ln in sorted(xs)) or NADA  # noqa: E731
        textos = {
            "libro_cobertura": sql(self._cobertura("libro")), "orderflow_cobertura": sql(self._cobertura("orderflow")),
            "operaciones": sql(self._operaciones(), None),
            "data_gap": sql(self.huecos), "ohlcv": sql(velas), "orderflow_minuto": sql(self.medido, None),
            "data_gap_otros": sql(self.ajenos, None), "derivados": sql(self._derivados()), "interruptor": self.interruptor + "\n",
            "orderflow_tamano_hecha": sql(self.tamano, None),
            "orderflow_minuto_hecha": sql(self.minuto, None), "daily_session_agg": sql(self.diaria, None),
            "alcance": app(self.journal, "orderflow", "orderflow_connected venue=okx_spot", "INFO"),
            "caidas": ordena(self.caidas), "silencios": ordena(self.silencios), "tarde": ordena(self.tarde),
            "unidades": ordena(self.unidades), "activas": "".join(f"{u}.service {e}\n" for u, e in self.activas.items()),
            "copia": "".join(linea(t - 3000, "systemd[1]", "Starting coinalyze-backup.service - Daily...")
                             + linea(t, "systemd[1]", "Finished coinalyze-backup.service - Encrypted full backup for Coinalyze.")
                             for t in self.copias) or NADA,
        }
        textos |= {n: textos["alcance"] for n in self.cambia if n.startswith("alcance_")}
        for f in self.d.glob("*.crudo"):
            f.unlink()
        for n, texto in textos.items():
            if n in self.cambia:
                (self.d / f"{n}.crudo").touch()
            (self.d / f"{n}.out").write_text(self.cambia.get(n, str)(texto), encoding="utf-8")
        (self.estado / "healthz-serie.jsonl").write_text("".join(
            f'{{"t":"{datetime.fromtimestamp(t, UTC):%Y-%m-%dT%H:%M:%SZ}","h":{h}}}\n' for t, h in self.serie), encoding="utf-8")
        (self.estado / "copia-fuera.tsv").write_text("".join("\t".join(
            [f"{datetime.fromtimestamp(t, UTC):%Y-%m-%dT%H:%M:%SZ}", e, "coinalyze-full-20261227T091700Z.tar.gz.enc", "a" * 64,
             "10", "1.0", "1.0", "borrados=0", m]) + "\n" for t, e, m in self.fuera), encoding="utf-8")
        for f in (self.estado / "noche").iterdir():
            f.unlink()
        for fecha in self.noches:
            (self.estado / f"noche/verify-{fecha}.tsv").write_text(self._tabla(fecha), encoding="utf-8")
        (self.tmp / "lista.tsv").write_text(self.lista, encoding="utf-8")
        (self.tmp / "nomed.tsv").write_text(self.nomed, encoding="utf-8")

    def args(self, *extra: str) -> list[str]:
        return ["--hasta", datetime.fromtimestamp(self.b, UTC).isoformat(), "--estado", str(self.estado), "--noche-root",
                str(self.tmp / "sin-constancia"), "--lista", str(self.tmp / "lista.tsv"), "--nomed", str(self.tmp / "nomed.tsv"),
                "--repo", str(repo_de_mentira()), *extra]

    def entorno(self) -> dict[str, str]:
        return {"PUERTA72_PROD": str(self.tmp / "prod"), "PUERTA72_PRODSQL": str(self.tmp / "prodsql")}


def _h(status: str = "ok", *mal: dict, **cambia) -> str:
    """Un healthz con la forma de tests/fixtures/healthz_*.json. mal: los servicios que cambian."""
    servicios = {s: {"service": s, "updated_at": "2026-12-25T16:00:00Z", "status": "ok", "detail": None, "lag_seconds": 12.5}
                 for s in ("api", "daily", "ingest", "ingest:metrics_5m", "ingest:ohlcv_1m", "libro", "orderflow", "scalp", "ws")}
    for m in mal:
        servicios[m["service"]] = {**servicios[m["service"]], **m}
    return json.dumps({"status": status, "missing_services": [], "missing_symbols": [], "services": list(servicios.values()),
                       "symbols": [{"symbol": s, "latest_snapshot": "2026-12-25T16:00:00Z", "lag_seconds": 40.0} for s in p72.VELA],
                       **cambia})


SANO = _h()
DETALLE_VELA = ("feed=ohlcv_1m,source_cutoff=2026-12-05T18:57:00+00:00,coverage=4439/4440,missing=1,"
                "sources=ohlcv_1min@binance:persisted24h:4319/4320:m1|ohlcv_1min@binance:response40m:120/120:m0,rows=120,rollup_5m=21")
SIN_VELA = _h("degraded", {"service": "ingest", "status": "degraded", "detail": "metrics_5m=ok:feed=metrics_5m,liquidations_history=ok;ohl"},
              {"service": "ingest:ohlcv_1m", "status": "degraded", "detail": DETALLE_VELA})
SCALP = _h("degraded", {"service": "scalp", "status": "degraded", "detail": "symbols=BTCUSDT_PERP.A;trade_binance_BTC:-1s"})


def dias(n: float) -> timedelta:
    return timedelta(days=n)
