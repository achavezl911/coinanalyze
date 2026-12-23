"""T54-B · CONGELA cuánto se mueve el precio alrededor del IPC, del empleo y de la Fed: config/eventos/eventos-1.json.

Se corre A MANO en el servidor de investigación, nunca en producción: necesita la cinta pública (duckdb, numpy). Producción solo
lee el fichero (app/eventos.py). Otra cinta, otra regla u otro calendario son un fichero NUEVO (eventos-2.json): este no se
reescribe. El fichero lleva la huella de los dos programas, del calendario y de cada fichero de la cinta.

    /opt/investigacion/venv/bin/python scripts/eventos_congela.py              escribe el fichero si no existe
    /opt/investigacion/venv/bin/python scripts/eventos_congela.py --comprueba  lo rehace y lo compara byte a byte (rc 1 si difiere)

LO QUE SE MIDE, por moneda, tipo y tramo (los primeros 5, 15, 60, 120 y 240 minutos, acumulados), con velas de 1 min del perpetuo
de Binance:
  movimiento  el valor absoluto del rendimiento logarítmico del tramo, en puntos básicos (100 = 1 %): la mitad y el 90 %.
  razon       la agitación del tramo (raíz de la suma de los rendimientos de 1 min al cuadrado) entre la media geométrica de la
              de sus horas de control. Es la medida del estudio (T54). Por tipo, la media geométrica de los eventos, con su
              intervalo del 95 % remuestreando EVENTOS enteros.
  subio       en cuántos acabó el tramo por encima. Solo la cuenta: no dice hacia dónde.
Las horas de control y qué evento se puede medir, en app/eventos_controles.py. Un evento o un control con un minuto sin precio en
el tramo no cuenta: no se rellena.

LOS TRES PERIODOS VAN APARTE porque la media los esconde: en 2020-2021 el IPC no movía BTC (x1,2) y después sí (x7 y x5). Lo que se
sirve junta los dos últimos.

EL INTERVALO. Remuestrear 12, 18 o 24 eventos lo da estrecho: con cada evento llevado a otra semana, donde no hay nada, dejaba
fuera el 1 el 7,9 % de las veces y no el 5 %. Por eso cada mitad se ensancha por el tamaño de la muestra (`ancho`). Lo que queda,
medido igual, va en multiplicidad.por_azar_medido.

LA ETIQUETA es «MEDIDO» si el intervalo de la razón deja fuera el 1 en LOS DOS periodos servidos, por el mismo lado, y suman MIN_N
eventos o más; si no, «SIN CALIBRAR». `azar` dice cuántas celdas pasarían sin que hubiera nada: la cuenta teórica, y la medida
llevando cada evento a otra semana suya SORTEOS veces.

`como_en_vivo` repite los 15 primeros minutos como los cuenta la ruta con un evento de hoy: tres velas de 5 min y solo las semanas
de ANTES. Es con lo que se compara lo que hizo un evento, no con `razon`.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path

import numpy as np

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ))
from app import eventos_controles as C  # noqa: E402

VERSION = "eventos-1"
MONEDAS = ("BTC", "ETH", "SOL")
CINTA = Path("/datos/derivados/v2")
PUBLICADAS = "precio_vela/datos.parquet"
CALENDARIO = RAIZ / "config/eventos/calendario-1.tsv"
SALIDA = RAIZ / f"config/eventos/{VERSION}.json"
PROGRAMAS = ("scripts/eventos_congela.py", "app/eventos_controles.py")
ORIGEN = datetime(2020, 1, 1, tzinfo=UTC)  # el minuto 0 de las series
FIN = datetime(2025, 7, 1, tzinfo=UTC)  # sin incluirlo: nada posterior entra, ni en los controles
PERIODOS = {"2020-2021": (ORIGEN, datetime(2022, 1, 1, tzinfo=UTC)), "2022-2023": (datetime(2022, 1, 1, tzinfo=UTC), datetime(2024, 1, 1, tzinfo=UTC)),
            "2024-2025": (datetime(2024, 1, 1, tzinfo=UTC), FIN)}
SERVIDOS = ("2022-2023", "2024-2025")
MIN_N = 30
REPLICAS, SEMILLA = 10_000, 20261223
SORTEOS, REPLICAS_AZAR = 200, 1_000
MIN = timedelta(minutes=1)


# ------------------------------------------------------------------------------------------------------- la cinta
def ficheros(cinta: Path) -> str:
    """Los ficheros que se leen, uno por línea: ruta, bytes y sha256. La huella de la cinta es la de este texto."""
    rutas = [p for s in MONEDAS for p in sorted((cinta / "velas_1m/bolsa=binance/mercado=perpetuo" / f"simbolo={s}").glob("mes=*/*.parquet"))
             if p.parent.name < f"mes={FIN:%Y-%m}"] + [cinta / PUBLICADAS]
    return "".join(f"{p.relative_to(cinta)}\t{len(b)}\t{hashlib.sha256(b).hexdigest()}\n" for p in rutas for b in [p.read_bytes()])


def cierres(cinta: Path, moneda: str) -> tuple[np.ndarray, int]:
    """El cierre de cada minuto desde ORIGEN hasta FIN (NaN: sin precio) y cuántos salen de la vela que publicó Binance, que es
    de donde se toma el minuto que la cinta no trae. Solo velas completas y conocidas a su cierre."""
    import duckdb

    con = duckdb.connect(config={"threads": 1, "memory_limit": "4GB"})
    a, b = int(ORIGEN.timestamp()), int(FIN.timestamp())
    minuto = f"select (epoch(ts)::bigint - {a}) // 60 m,"
    corte = f"epoch(ts) >= {a} and epoch(ts) < {b} order by ts"
    propia = con.execute(f"""{minuto} case when cobertura = 1 and conocido_ts = ts + interval '1 minute' then cierre end c
        from '{cinta}/velas_1m/bolsa=binance/mercado=perpetuo/simbolo={moneda}/*/*.parquet' where {corte}""").fetchnumpy()
    otra = con.execute(f"""{minuto} cierre c from '{cinta}/{PUBLICADAS}' where bolsa = 'binance' and mercado = 'perpetuo'
        and simbolo = '{moneda}' and fuente = 'binance_klines_1m' and {corte}""").fetchnumpy()
    return une((b - a) // 60, *((v["m"], np.ma.filled(np.ma.asarray(v["c"], dtype=float), np.nan)) for v in (propia, otra)))


def une(n: int, propia: tuple[np.ndarray, np.ndarray], publicada: tuple[np.ndarray, np.ndarray]) -> tuple[np.ndarray, int]:
    c = np.full(n, np.nan)
    for m, _ in (propia, publicada):
        if len(m) and (np.diff(m) <= 0).any():
            raise SystemExit("la cinta trae minutos repetidos o en desorden: no se congela nada")
    c[propia[0]] = propia[1]
    faltan = np.isnan(c[publicada[0]]) & (publicada[1] > 0)
    c[publicada[0][faltan]] = publicada[1][faltan]
    return c, int(faltan.sum())


def lee_calendario(ruta: Path = CALENDARIO) -> list[tuple[datetime, str]]:
    """(hora UTC, tipo) de cada evento, en orden y sin repetir."""
    with open(ruta, encoding="utf-8") as f:
        filas = csv.DictReader((x for x in f if not x.startswith("#")), delimiter="\t")
        ev = [(datetime.fromisoformat(r["utc"].replace("Z", "+00:00")), r["tipo"]) for r in filas]
    if ev != sorted(set(ev)) or {k for _, k in ev} != set(C.TIPOS):
        raise SystemExit(f"{ruta.name}: eventos repetidos, en desorden o de un tipo que no se conoce")
    return ev


# ------------------------------------------------------------------------------------------------------- las medidas
class Serie:
    """El cierre por minuto de una moneda, con la suma acumulada de los cuadrados de sus rendimientos de 1 y de 5 min."""

    def __init__(self, c: np.ndarray):
        self.c, self.n = c, len(c)
        self.s1, self.f1 = self._acumula(c)
        self.s5, self.f5 = self._acumula(c[4::5])

    @staticmethod
    def _acumula(c: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        r = np.full(len(c), np.nan)
        r[1:] = np.log(c[1:] / c[:-1])
        return np.concatenate([[0.0], np.cumsum(np.nan_to_num(r) ** 2)]), np.concatenate([[0], np.cumsum(np.isnan(r))])

    def agitacion(self, i: int, h: int, *, velas: int = 1) -> float | None:
        """La raíz de la suma de los cuadrados en [i, i + h); None si le falta un precio o no se movió ni una vez."""
        s, f = (self.s1, self.f1) if velas == 1 else (self.s5, self.f5)
        a, b = i // velas, (i + h) // velas
        if i < 1 or i + h > self.n or f[b] != f[a] or not s[b] > s[a]:
            return None
        return float(np.sqrt(s[b] - s[a]))

    def mueve(self, i: int, h: int) -> float | None:
        """El rendimiento logarítmico entre el último cierre antes de i y el de i + h, en puntos básicos."""
        if i < 1 or i + h > self.n:
            return None
        x = np.log(self.c[i + h - 1] / self.c[i - 1]) * 1e4
        return float(x) if np.isfinite(x) else None


def indice(t: datetime) -> int:
    return int((t - ORIGEN) / MIN)


def mide(serie: Serie, t: datetime, h: int, normales: list[datetime], *, velas: int = 1) -> dict | None:
    """Un evento contra sus horas normales, o None si le falta el precio o quedan menos de MIN_CONTROLES."""
    i = indice(t)
    ag, mv = serie.agitacion(i, h, velas=velas), serie.mueve(i, h)
    otras = [(a, m) for x in normales for a, m in [(serie.agitacion(indice(x), h, velas=velas), serie.mueve(indice(x), h))]
             if a is not None and m is not None]
    if ag is None or mv is None or len(otras) < C.MIN_CONTROLES:
        return None
    return {"t": t, "d": float(np.log(ag) - np.mean([np.log(a) for a, _ in otras])), "mv": mv, "ctl": [abs(m) for _, m in otras]}


def ancho(n: int) -> float:
    """Cuánto se ensancha cada mitad del intervalo con n eventos: raíz(n / (n - 1)) por t(0,975; n - 1) / 1,96. El cuantil de la t,
    por su desarrollo alrededor del de la normal (con 11 grados, 2,2009 donde la tabla dice 2,2010)."""
    z, v = 1.959964, n - 1
    t = z + (z**3 + z) / (4 * v) + (5 * z**5 + 16 * z**3 + 3 * z) / (96 * v**2) + (3 * z**7 + 19 * z**5 + 17 * z**3 - 15 * z) / (384 * v**3)
    return float(np.sqrt(n / v) * t / z)


def intervalo(d: np.ndarray, replicas: int, rng: np.random.Generator) -> tuple[float, float]:
    """El 95 % de la media geométrica remuestreando eventos enteros, ensanchado por ser pocos (ver EL INTERVALO)."""
    medias = d[rng.integers(0, len(d), (replicas, len(d)))].mean(1)
    lo, hi = np.exp(d.mean() + ancho(len(d)) * (np.percentile(medias, [2.5, 97.5]) - d.mean()))
    return float(lo), float(hi)


def lado(lo: float, hi: float) -> int:
    """+1 si el intervalo queda entero por encima de 1, -1 si por debajo, 0 si lo contiene."""
    return 1 if lo > 1 else -1 if hi < 1 else 0


def clase(lados: list[int], n: int) -> str:
    return "MEDIDO" if n >= MIN_N and len(set(lados)) == 1 and lados[0] else "SIN CALIBRAR"


def cifra(x: float, cifras: int = 3) -> float:
    return float(f"{x:.{cifras}g}")


def bloque(medidas: list[dict], rng: np.random.Generator) -> dict:
    """Lo que se guarda de un grupo de eventos. Con menos de tres no hay intervalo."""
    n = len(medidas)
    sale: dict = {"n": n, "controles": sum(len(m["ctl"]) for m in medidas)}
    if n < 3:
        return sale
    d, mv = np.array([m["d"] for m in medidas]), np.abs([m["mv"] for m in medidas])
    ctl = np.concatenate([m["ctl"] for m in medidas])
    lo, hi = intervalo(d, REPLICAS, rng)
    return sale | {
        "mov_p50_pb": cifra(np.quantile(mv, 0.5)), "mov_p90_pb": cifra(np.quantile(mv, 0.9)),
        "normal_p50_pb": cifra(np.quantile(ctl, 0.5)), "normal_p90_pb": cifra(np.quantile(ctl, 0.9)),
        "razon": cifra(np.exp(d.mean())), "lo": cifra(lo), "hi": cifra(hi),
        "razon_p50": cifra(np.exp(np.quantile(d, 0.5))), "razon_p90": cifra(np.exp(np.quantile(d, 0.9))),
        "subio": int(sum(m["mv"] > 0 for m in medidas)),
    }


def periodo(t: datetime) -> str:
    return next(k for k, (a, b) in PERIODOS.items() if a <= t < b)


def eventos_de(tipo: str, calendario: list[tuple[datetime, str]], h: int) -> list[datetime]:
    """Los de ese tipo cuyo tramo acaba antes de FIN y no comparten su movimiento con otro."""
    return [t for t, k in calendario if k == tipo and t + h * MIN <= FIN
            and not C.estorba(t, t + h * MIN, [o for o in calendario if o != (t, k)])]


def celda(serie: Serie, tipo: str, h: int, calendario: list, normales: dict, rng: np.random.Generator) -> dict:
    por = {p: [] for p in PERIODOS}
    for t in eventos_de(tipo, calendario, h):
        m = mide(serie, t, h, normales[t])
        if m:
            por[periodo(t)].append(m)
    sale = {p: bloque(m, rng) for p, m in por.items()}
    servido = bloque([m for p in SERVIDOS for m in por[p]], rng)
    lados = [lado(sale[p]["lo"], sale[p]["hi"]) if "lo" in sale[p] else 0 for p in SERVIDOS]
    return {"clase": clase(lados, servido["n"]), "servido": servido, **sale}


def como_en_vivo(serie: Serie, tipo: str, calendario: list, horas: list[datetime]) -> dict:
    """La razón de los 15 min tal como la da la ruta: velas de 5 min y solo semanas de antes; eventos servidos."""
    ms = [m for t in eventos_de(tipo, calendario, 15) if periodo(t) in SERVIDOS
          for m in [mide(serie, t, 15, C.controles(t, horas, solo_antes=True), velas=5)] if m]
    d = np.exp([m["d"] for m in ms])
    return {"n": len(ms), "razon_p10": cifra(np.quantile(d, 0.1)), "razon_p50": cifra(np.quantile(d, 0.5)), "razon_p90": cifra(np.quantile(d, 0.9))}


def azar(series: dict[str, Serie], calendario: list, sorteos: int = SORTEOS, replicas: int = REPLICAS_AZAR) -> dict:
    """Cuántas celdas salen «MEDIDO» si cada evento se lleva a otra semana suya sin eventos: ahí no hay nada que medir."""
    horas = [t for t, _ in calendario]
    rng = np.random.default_rng(SEMILLA + 1)
    movidos, memo = {}, {}
    for t, k in calendario:
        if k in C.MEDIDOS and t < FIN:
            movidos[t, k] = [x for x in C.controles(t, horas) if ORIGEN + timedelta(days=60) < x < FIN - timedelta(days=1)]
    normales = {x: C.controles(x, horas) for xs in movidos.values() for x in xs}

    def medida(moneda: str, x: datetime, h: int) -> float | None:
        clave = (moneda, x, h)
        if clave not in memo:
            m = mide(series[moneda], x, h, normales[x])
            memo[clave] = m["d"] if m else None
        return memo[clave]

    cuenta, fuera, pares = [], 0, 0
    for _ in range(sorteos):
        fechas = {e: xs[rng.integers(0, len(xs))] for e, xs in movidos.items() if xs}
        medidos = 0
        for tipo in C.MEDIDOS:
            suyas = [(t, x) for (t, k), x in fechas.items() if k == tipo]
            for moneda in series:
                for h in C.TRAMOS:
                    lados, n = [], 0
                    for p in SERVIDOS:
                        d = np.array([v for t, x in suyas if periodo(t) == p for v in [medida(moneda, x, h)] if v is not None])
                        n += len(d)
                        lados.append(lado(*intervalo(d, replicas, rng)) if len(d) >= 3 else 0)
                    pares += len(lados)
                    fuera += sum(x != 0 for x in lados)
                    medidos += clase(lados, n) == "MEDIDO"
        cuenta.append(medidos)
    return {"sorteos": sorteos, "celdas_medido_por_sorteo": cifra(float(np.mean(cuenta))), "sorteos_con_alguna": int(sum(x > 0 for x in cuenta)),
            "maximo_en_un_sorteo": int(max(cuenta)), "intervalos_que_dejan_fuera_el_1_pct": cifra(100 * fuera / pares)}


def pierden(calendario: list, horas: list[datetime]) -> dict:
    """De 16 horas posibles por evento, cuántas quedan: la regla quita las que tienen otro evento cerca o ese día."""
    sale = {}
    for tipo in C.MEDIDOS:
        ts = [t for t, k in calendario if k == tipo and t < FIN]
        n = [len(C.controles(t, horas)) for t in ts]
        antes = [len(C.controles(t, horas, solo_antes=True)) for t in ts]
        sale[tipo] = {"eventos": len(ts), "pierden_alguna": sum(x < 2 * C.SEMANAS for x in n), "quedan_mediana": float(np.median(n)),
                      "quedan_minimo": min(n), "sin_bastantes": sum(x < C.MIN_CONTROLES for x in n), "solo_antes_minimo": min(antes)}
    return sale


# ------------------------------------------------------------------------------------------------------- el fichero
def documento(series: dict[str, Serie], calendario: list[tuple[datetime, str]], cabecera: dict) -> dict:
    horas = [t for t, _ in calendario]
    normales = {t: C.controles(t, horas) for t, k in calendario if k in C.MEDIDOS and t < FIN}
    rng = np.random.default_rng(SEMILLA)
    monedas = {m: {tipo: {"tramos": {str(h): celda(s, tipo, h, calendario, normales, rng) for h in C.TRAMOS},
                          "como_en_vivo": como_en_vivo(s, tipo, calendario, horas)} for tipo in C.MEDIDOS} for m, s in series.items()}
    celdas = [c for m in monedas.values() for t in m.values() for c in t["tramos"].values()]
    con_n = sum(c["servido"]["n"] >= MIN_N for c in celdas)
    return cabecera | {
        "periodos": {k: [f"{a:%Y-%m-%d}", f"{b - MIN:%Y-%m-%d}"] for k, (a, b) in PERIODOS.items()},
        "servido": {"junta": list(SERVIDOS), "desde": f"{PERIODOS[SERVIDOS[0]][0]:%Y-%m-%d}", "hasta": f"{FIN - MIN:%Y-%m-%d}"},
        "tramos_min": list(C.TRAMOS),
        "regla": {"medido": f"el intervalo del 95 % de la razón deja fuera el 1 en los dos periodos servidos, por el mismo lado, y suman {MIN_N} eventos o más",
                  "controles": f"el mismo día de la semana y la misma hora de Nueva York, de 1 a {C.SEMANAS} semanas a cada lado, sin otro evento a 4 h o menos ni ese día",
                  "min_controles": C.MIN_CONTROLES},
        "horas_de_control": pierden(calendario, horas),
        "multiplicidad": {"celdas": len(celdas), "con_n_bastante": con_n, "medido": sum(c["clase"] == "MEDIDO" for c in celdas),
                          "por_azar_en_teoria": cifra(con_n * 2 * 0.025**2, 2), "por_azar_medido": azar(series, calendario)},
        "monedas": monedas,
    }


def huella(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def cabecera(cinta: dict, eventos: int) -> dict:
    return {
        "version": VERSION,
        "que_es": "cuánto se movió el precio en los primeros minutos de cada IPC, informe de empleo y decisión de la Fed, contra la misma hora de una semana normal",
        "programas": {p: huella((RAIZ / p).read_bytes()) for p in PROGRAMAS},
        "calendario": {"ruta": CALENDARIO.relative_to(RAIZ).as_posix(), "sha256": huella(CALENDARIO.read_bytes()), "eventos": eventos},
        "cinta": cinta,
    }


def escribe(doc: dict) -> bytes:
    """Una línea por bloque de cifras: con sangría entera pasaría de los 60 KB que admite el fichero."""
    def j(x: object) -> str:
        return json.dumps(x, ensure_ascii=False, allow_nan=False)

    def nivel(x: dict, hondo: int, sangria: str) -> str:
        if not hondo or not isinstance(x, dict):
            return j(x)
        mas = sangria + " "
        return "{\n" + ",\n".join(f"{mas}{j(k)}: {nivel(v, hondo - 1, mas)}" for k, v in x.items()) + "\n" + sangria + "}"

    cuerpo = ",\n".join(f" {j(k)}: {nivel(v, 5 if k == 'monedas' else 0, ' ')}" for k, v in doc.items())
    return ("{\n" + cuerpo + "\n}\n").encode()


def congela(raiz: Path) -> bytes:
    lista = ficheros(raiz)
    calendario = lee_calendario()
    series, publicados, sin_precio = {}, {}, {}
    for m in MONEDAS:
        c, publicados[m] = cierres(raiz, m)
        primero = int(np.flatnonzero(np.isfinite(c))[0])
        sin_precio[m] = int(np.isnan(c[primero:]).sum())
        series[m] = Serie(c)
    if ficheros(raiz) != lista:
        raise SystemExit("la cinta ha cambiado mientras se leía: no se congela nada")
    cinta = {"que_es": "cinta pública v2 reparada, velas de 1 min del perpetuo de Binance; el minuto que le falta, de la vela publicada",
             "ficheros": lista.count("\n"), "sha256": huella(lista.encode()), "minutos_de_la_vela_publicada": publicados, "minutos_sin_precio": sin_precio}
    return escribe(documento(series, calendario, cabecera(cinta, len(calendario))))


def otra_cinta(viejo: dict, raiz: Path) -> bool:
    return viejo["cinta"]["sha256"] != huella(ficheros(raiz).encode())


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--comprueba", action="store_true")
    p.add_argument("--cinta", type=Path, default=CINTA)
    a = p.parse_args()
    if SALIDA.exists() and otra_cinta(json.loads(SALIDA.read_bytes()), a.cinta):
        print(f"OTRA CINTA: {SALIDA.name} salió de otros ficheros; una referencia nueva es eventos-2.json", file=sys.stderr)
        return 1
    if a.comprueba and not SALIDA.exists():
        print(f"no existe {SALIDA}", file=sys.stderr)
        return 1
    nuevo = congela(a.cinta)
    if SALIDA.exists() and SALIDA.read_bytes() != nuevo:
        print("DISTINTO", huella(nuevo), "" if a.comprueba else "· ya existe y es otro: un reajuste es un fichero nuevo con su versión", file=sys.stderr)
        return 1
    if not a.comprueba:
        SALIDA.write_bytes(nuevo)
    print("igual byte a byte" if a.comprueba else SALIDA, huella(nuevo), len(nuevo), "bytes")
    return 0


if __name__ == "__main__":
    sys.exit(main())
