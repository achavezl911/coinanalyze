"""LA EXTRACCION de la anatomia (BOT-3e): reduce el archivo a una rejilla de 1 minuto por simbolo. Biblioteca
estandar, Python 3.13, lectura pura: corre en el NODO.

USO:  python3 anatomia_extrae.py ARCHIVO SALIDA [--desde AAAA-MM-DD] [--hasta AAAA-MM-DD]

ARCHIVO/<dir>/<AAAA-MM-DD>/<tabla>-<AAAAMMDD>T<HH>Z.tsv.gz (COPY de Postgres, TSV sin cabecera, nulo = \\N).
Escribe SALIDA/dias/<AAAA-MM-DD>.json + SALIDA/dias/<SIM>/<AAAA-MM-DD>.tsv.gz por dia y, al final,
SALIDA/base-<SIM>.tsv.gz (columnas COLUMNAS_BASE de anatomia_comun, con cabecera) y SALIDA/huecos.json.
REANUDABLE: un dia con su .json marcado completo y de esta VERSION_DIA no se rehace; uno incompleto (le faltaba alguna
hora) o de otra version, si, salvo que el archivo ya no traiga alguna hora que ese dia tiene guardada: entonces, antes de
escribir nada, para con salida distinta de 0 y dice que dias y que horas (PerderiaHoras).
Los dias son TODOS los de [--desde, --hasta], los dos incluidos, tengan carpetas o no. Sin --hasta, el ultimo es el ultimo
dia con alguna carpeta, y la salida lo dice. Un dia sin carpetas sale con sus 1440 minutos vacios y todas sus horas en
horas_faltantes, y con sus activos en «sin_archivo» (dias/<dia>.json y huecos.json: {dia: [activos]}); ahi va tambien el
activo del que un dia con carpetas no trae ni un dato.
Memoria: un dia de acumuladores por minuto y, de la cinta, una linea cada vez (nunca el fichero entero).

Una hora que falta se cuenta en huecos.json y se deja vacia: nunca se rellena. Dentro de una hora presente, un
minuto sin filas es CERO para liquidaciones (la tabla publica lo que ocurre), y VACIO para precios y libro. Para
flujos (A5, DATOS A), un minuto sin filas de una clase (perp, spot, el venue de referencia) es CERO solo si
orderflow_cobertura (dir COBERTURA, hora a hora como la cinta) certifica que TODOS sus venues se escucharon ese minuto
entero (segundos = 60) y no hubo nada que oir (operaciones = 0); si no, o si la hora de cobertura no esta archivada, VACIO:
no se sabe. Un minuto de 60 s con operaciones y sin filas perdio su cinta (no cupo en la memoria, o se repuso despues:
scripts/orderflow_repone.py no repone la cinta). Con filas, lo oido se queda (es un minimo). Se cuentan en
minutos_flujo_sin_certificar.
Las 5 min de coinalyze (liquidaciones, oi, funding...) sin fila en una hora presente: cero en liquidaciones (coinalyze
no publica cubos vacios; el latido que lo certifica no esta en el archivo: SUPUESTO), vacio en el resto.
"""
from __future__ import annotations

import argparse
import gzip
import json
import os
import sys
from collections import deque
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import anatomia_comun as C  # noqa: E402

from app import anatomia as A  # noqa: E402  (anatomia_comun pone la raiz en sys.path)

PERP, SPOT = A.PERP, A.SPOT
NCOL = len(C.COLUMNAS_BASE)
COL = {n: i for i, n in enumerate(C.COLUMNAS_BASE)}
# A5: la cobertura de la cinta por (minuto, venue, activo): (directorio, tabla). El directorio lo decide quien escribe,
# tools/archivo/archiva.sh (DIR[orderflow_cobertura]=celdas), y este es su unico sitio aqui; que sigan iguales lo mira
# tests/test_anatomia_cobertura.py. No esta en C.TABLAS: una hora sin cobertura no es un hueco del dia, deja sus minutos
# sin filas sin certificar.
COBERTURA = ("celdas", "orderflow_cobertura")
# La clave de la cache de dias: sube cuando cambia lo que un dia extraido significa. 2 = Z5-17: los de antes (sin version)
# buscaron la cobertura en un directorio que nadie escribe y dejaron vacios minutos que si se oyeron. 3 = LR2: los de la 2
# tienen un 0 en los minutos de 60 s con operaciones y sin cinta.
VERSION_DIA = 3
# (venues que lo componen, columnas, si el minuto no tuvo filas de la clase)
CLASES = ((PERP, ("vol_perp", "dp", "dp100k", "dp1m", "np"), lambda f: f[COL["np"]] == 0),
          (SPOT, ("vol_spot", "ds", "ds100k", "ds1m", "ns"), lambda f: f[COL["ns"]] == 0),
          (frozenset({A.VENUE_REF}), ("vol_ref",), lambda f: f[COL["fuente"]] != A.FUENTE_CINTA))


# Que deja en la fila de un minuto cada directorio, para saber si un dia guardado tiene una hora de el. Hace falta porque
# «horas_faltantes» solo cuenta los de C.ESPERADO_DESDE: el precio de respaldo, el oi agregado y la cobertura no estan.
_COLUMNA = {"cinta": "np", "libro": "deseq05_todos", "liquidaciones-realtime": "liq_l", "liquidaciones-5min": "liq5_l",
            "oi-bybit": "oi", "oi": "oi_ag", "funding": "fr", "funding-previsto": "pfr", "largos-cortos": "ls",
            "spot-agregado": "sa_delta"}
_FUENTE = {"futuros-realtime": str(C.FUENTE_FUTUROS), "libro-l1": str(C.FUENTE_L1)}


class PerderiaHoras(RuntimeError):
    """Rehacer algun dia guardado le quitaria horas que ya tiene. No se ha escrito nada."""


def epoch(ts: str) -> float:
    if ts.endswith("+00"):
        ts = ts[:-3]
        return datetime.fromisoformat(ts).replace(tzinfo=UTC).timestamp()
    return datetime.fromisoformat(ts).timestamp()


def base_de(simbolo: str):
    for s in C.SIMBOLOS:
        if simbolo.startswith(s):
            return s
    return None


def fichero(archivo: Path, d: str, dia: str, hora: int) -> Path:
    tabla = COBERTURA[1] if d == COBERTURA[0] else C.TABLAS[d][0]
    p = archivo / d / dia / f"{tabla}-{dia.replace('-', '')}T{hora:02d}Z.tsv.gz"
    # una hora que crecio despues de archivarse tiene <hora>Z.vN.tsv.gz (tools/archivo/archiva.sh): vale la ultima
    nuevas = p.parent.glob(p.name.replace(".tsv.gz", ".v*.tsv.gz"))
    return max(nuevas, key=lambda x: int(x.name.split(".")[1][1:]), default=p)


def esperado(d: str, dia: str) -> bool:
    return d in C.ESPERADO_DESDE and dia >= C.ESPERADO_DESDE[d]


def lineas(p: Path):
    with gzip.open(p, "rt", encoding="utf-8", newline="\n") as f:
        for ln in f:
            ln = ln.rstrip("\n")
            if ln:
                yield ln.split("\t")


def num(s):
    return None if s == "\\N" or s == "" else float(s)


def arr(s):
    """Array de Postgres {a,b,NULL} -> lista con None en los nulos."""
    if s == "\\N":
        return None
    s = s.strip("{}")
    return [None if x in ("NULL", "") else float(x) for x in s.split(",")] if s else []


class Dia:
    def __init__(self, archivo: Path, dia: str):
        self.archivo, self.dia = archivo, dia
        self.t0 = int(datetime.fromisoformat(dia).replace(tzinfo=UTC).timestamp())
        self.m = {s: [[None] * NCOL for _ in range(1440)] for s in C.SIMBOLOS}
        self.huecos: dict[str, list[str]] = {}
        self.ignorados: dict[str, list[str]] = {}
        self.fuera = 0
        self.oc = {}                 # (sim, minuto) -> [ts_o, ts_c]
        self.sin_cert = {s: 0 for s in C.SIMBOLOS}

    def minuto(self, ts: str):
        if ts.endswith("+00") and ts[:10] == self.dia:
            return int(ts[11:13]) * 60 + int(ts[14:16])
        m = int(epoch(ts) - self.t0) // 60
        if 0 <= m < 1440:
            return m
        self.fuera += 1
        return None

    def horas(self, d: str):
        """(hora, ruta) de las horas presentes; las que faltan van a huecos si el dir ya debia existir."""
        for h in range(24):
            p = fichero(self.archivo, d, self.dia, h)
            if p.exists():
                yield h, p
            elif esperado(d, self.dia):
                self.huecos.setdefault(d, []).append(f"{self.dia}T{h:02d}")

    def ceros(self, h: int, cols):
        for s in C.SIMBOLOS:
            for m in range(h * 60, h * 60 + 60):
                f = self.m[s][m]
                for c in cols:
                    if f[COL[c]] is None:
                        f[COL[c]] = 0.0

    def callados(self, h: int):
        """{(sim, minuto): venues escuchados el minuto ENTERO y sin una operacion} de orderflow_cobertura, o {} si la hora no
        esta."""
        p = fichero(self.archivo, COBERTURA[0], self.dia, h)
        callados: dict = {}
        if p.exists():
            for x in lineas(p):          # ts, venue, symbol, segundos, operaciones, ...
                m = self.minuto(x[0])
                if m is not None and x[3] == "60" and x[4] == "0":
                    callados.setdefault((x[2], m), set()).add(x[1])
        return callados

    def sin_certificar(self, h: int):
        """A5 (F3-F3): el cero de una clase sin filas se queda solo si todos sus venues se oyeron el minuto entero y sin
        operaciones."""
        callados = self.callados(h)
        for s in C.SIMBOLOS:
            for m in range(h * 60, h * 60 + 60):
                f, cero = self.m[s][m], callados.get((s, m), set())
                vacio = False
                for venues, cols, sin_filas in CLASES:
                    if sin_filas(f) and not venues <= cero:
                        vacio = True
                        for c in cols:
                            f[COL[c]] = None
                self.sin_cert[s] += vacio

    # ---------------------------------------------------------------- cinta
    def cinta(self):
        # la fila, con la definicion que comparte la sombra del bot (app/anatomia.cinta_fila)
        for h, p in self.horas("cinta"):
            self.ceros(h, A.FLUJO_CINTA)     # cinta_fila suma: el cero va antes; sin_certificar lo quita despues
            for x in lineas(p):
                s = x[2]
                if s not in self.m:
                    continue
                m = self.minuto(x[0])
                if m is None:
                    continue
                A.cinta_fila(self.m[s][m], self.oc.setdefault((s, m), {}), x[0], x[1], float(x[3]), float(x[5]),
                             x[6] == "t")
            self.sin_certificar(h)
        self.oc.clear()

    # ---------------------------------------------------------------- precio de respaldo (solo capa A)
    def respaldo(self):
        for d, fuente in (("futuros-realtime", C.FUENTE_FUTUROS), ("libro-l1", C.FUENTE_L1)):
            vistos = {}
            for _h, p in self.horas(d):
                for x in lineas(p):
                    if x[2] != "binance":
                        continue
                    s = base_de(x[1])
                    m = self.minuto(x[0]) if s else None
                    if m is None:
                        continue
                    f = self.m[s][m]
                    if f[COL["fuente"]] not in (None, fuente):
                        continue
                    px = num(x[8]) if d == "futuros-realtime" else num(x[5])
                    if px is None:
                        continue
                    f[COL["fuente"]] = fuente
                    if d == "futuros-realtime":
                        f[COL["vol_ref"]] = (f[COL["vol_ref"]] or 0.0) + float(x[3]) + float(x[4])
                    k = (s, m)
                    if k not in vistos:
                        vistos[k] = [x[0], x[0]]
                        f[COL["o"]] = f[COL["h"]] = f[COL["l"]] = f[COL["c"]] = px
                        continue
                    oc = vistos[k]
                    if x[0] < oc[0]:
                        oc[0], f[COL["o"]] = x[0], px
                    if x[0] >= oc[1]:
                        oc[1], f[COL["c"]] = x[0], px
                    f[COL["h"]] = max(f[COL["h"]], px)
                    f[COL["l"]] = min(f[COL["l"]], px)

    # ---------------------------------------------------------------- liquidaciones al segundo
    def liq_rt(self):
        ev = []
        previo = (date.fromisoformat(self.dia) - timedelta(days=1)).isoformat()
        p = fichero(self.archivo, "liquidaciones-realtime", previo, 23)
        fuentes = [p] if p.exists() else []
        for h, q in self.horas("liquidaciones-realtime"):
            fuentes.append(q)
            self.ceros(h, ("liq_l", "liq_s", "liq_l_n", "liq_s_n"))
        for q in fuentes:
            for x in lineas(q):
                s = base_de(x[1])
                if s and x[3] in ("long", "short"):
                    ev.append((epoch(x[0]), s, x[3][0], float(x[4])))
        ev.sort()
        racha = {}
        for t, s, lado, usd in ev:
            dq = racha.setdefault((s, lado), deque())
            dq.append(t)
            while dq and dq[0] < t - C.CASCADA_S:
                dq.popleft()
            m = int(t - self.t0) // 60
            if not 0 <= m < 1440:
                continue
            f = self.m[s][m]
            f[COL[f"liq_{lado}"]] += usd
            f[COL[f"liq_{lado}_n"]] += 1
            f[COL[f"liq_{lado}_ult"]] = t
            f[COL[f"liq_{lado}_casc"]] = 1 if len(dq) >= C.CASCADA_N else 0
            if usd >= C.LIQ_GRANDE_USD[s]:
                f[COL[f"liq_{lado}_gr_ult"]] = t

    # ---------------------------------------------------------------- libro
    def libro(self):
        previo = {}                      # sim -> foto de binance_usdm del minuto anterior
        for _h, p in self.horas("libro"):
            ultima = {}
            for x in lineas(p):
                s = x[2]
                if s not in self.m:
                    continue
                m = self.minuto(x[0])
                if m is None:
                    continue
                k = (s, m, x[1])
                if k not in ultima or x[0] >= ultima[k][0]:
                    ultima[k] = x
            por_min = {}
            for (s, m, v), x in ultima.items():
                por_min.setdefault((s, m), {})[v] = foto(x)
            for (s, m) in sorted(por_min):
                fotos, f = por_min[(s, m)], self.m[s][m]
                b05 = a05 = 0.0
                for ft in fotos.values():
                    if ft is None:
                        continue
                    b, a = profundidad(ft, C.LIBRO_BANDAS[1])
                    b05 += b
                    a05 += a
                f[COL["deseq05_todos"]] = (b05 - a05) / (b05 + a05) if b05 + a05 > 0 else None
                r = fotos.get(C.VENUE_REF)
                if r is None:
                    previo.pop(s, None)
                    continue
                for col, banda in zip(("deseq01", "deseq05"), C.LIBRO_BANDAS, strict=True):
                    b, a = profundidad(r, banda)
                    f[COL[col]] = (b - a) / (b + a) if b + a > 0 else None
                f[COL["alc_c"]] = 1 - r["alc_c"] / r["medio"]
                f[COL["alc_v"]] = r["alc_v"] / r["medio"] - 1
                f[COL["mayor_med"]] = mayor_mediana(r)
                ant = previo.get(s)
                if ant is not None and ant["m"] == m - 1:
                    f[COL["muro_c"]], f[COL["muro_v"]] = muro(ant, r, f[COL["l"]], f[COL["h"]])
                r["m"] = m
                previo[s] = r

    # ---------------------------------------------------------------- 5 min de coinalyze
    def cinco(self):
        reglas = (("liquidaciones-5min", (("liq5_l", 3), ("liq5_s", 4)), True),
                  ("oi-bybit", (("oi", 6),), False), ("oi", (("oi_ag", 6),), False),
                  ("funding", (("fr", 6),), False), ("funding-previsto", (("pfr", 6),), False),
                  ("largos-cortos", (("ls", 5),), False))
        for d, cols, cero in reglas:
            elegido = {}
            for h, p in self.horas(d):
                if cero:
                    self.ceros(h, [c for c, _ in cols])
                for x in lineas(p):
                    s = base_de(x[1])
                    if s is None:
                        continue
                    if elegido.get(s) != x[1]:
                        if s not in elegido or (x[1].endswith("_PERP.A") and not elegido[s].endswith("_PERP.A")):
                            if s in elegido:
                                self.ignorados.setdefault(d, []).append(elegido[s])
                            elegido[s] = x[1]
                        else:
                            if x[1] not in self.ignorados.setdefault(d, []):
                                self.ignorados[d].append(x[1])
                            continue
                    m = self.minuto(x[0])
                    if m is None:
                        continue
                    m += 4 if x[2] == "5min" else 0
                    if m < 1440:
                        for c, i in cols:
                            self.m[s][m][COL[c]] = num(x[i])
        for _h, p in self.horas("spot-agregado"):
            for x in lineas(p):
                if x[2] != "combined" or x[1] not in self.m:
                    continue
                m = self.minuto(x[0])
                if m is None:
                    continue
                m += 4 if x[3] == "5min" else 0
                if m < 1440:
                    b, v = float(x[4]), float(x[5])
                    self.m[x[1]][m][COL["sa_delta"]] = b - v
                    self.m[x[1]][m][COL["sa_vol"]] = b + v

    def corre(self):
        self.cinta()
        self.respaldo()
        self.liq_rt()
        self.libro()
        self.cinco()
        for s in C.SIMBOLOS:
            for m, f in enumerate(self.m[s]):
                f[0] = self.t0 + 60 * m
                if f[COL["fuente"]] is None:
                    f[COL["fuente"]] = 0
        return self


def foto(x):
    try:
        compra, venta, paso = float(x[4]), float(x[5]), float(x[6])
        return {"medio": (compra + venta) / 2, "compra": compra, "venta": venta, "paso": paso,
                "cn": float(x[7]), "c": arr(x[8]) or [], "vn": float(x[9]), "v": arr(x[10]) or [],
                "alc_c": float(x[11]), "alc_v": float(x[12])}
    except (ValueError, IndexError):
        return None


def niveles(ft, lado):
    """(precio del nivel, cantidad o None) por nivel del lado."""
    if lado == "c":
        return [(ft["cn"] - i * ft["paso"], q) for i, q in enumerate(ft["c"])]
    return [(ft["vn"] + i * ft["paso"], q) for i, q in enumerate(ft["v"])]


def profundidad(ft, banda):
    b = sum(p * q for p, q in niveles(ft, "c") if q is not None and p >= ft["medio"] * (1 - banda))
    a = sum(p * q for p, q in niveles(ft, "v") if q is not None and p <= ft["medio"] * (1 + banda))
    return b, a


def mediana(xs):
    xs = sorted(xs)
    n = len(xs)
    return None if n == 0 else (xs[n // 2] if n % 2 else (xs[n // 2 - 1] + xs[n // 2]) / 2)


def mayor_mediana(ft):
    xs = [p * q for lado in ("c", "v") for p, q in niveles(ft, lado) if q is not None and q > 0]
    md = mediana(xs)
    return max(xs) / md if md else None


def muro(ant, act, low, high):
    """M3 y su espejo: (muro de compra quitado, muro de venta quitado), 1/0, de la foto `ant` (minuto m-1) a `act`
    (minuto m). low/high: minimo y maximo de binance_usdm en m (None: se usa el mejor precio de `act`)."""
    out = []
    for lado, tope in (("c", low), ("v", high)):
        qs = [q for _p, q in niveles(ant, lado) if q is not None and q > 0]
        md = mediana(qs)
        if md is None or act["paso"] != ant["paso"]:
            out.append(None)                               # sin libro previo, o cambio de paso: no se sabe
            continue
        idx = {round(p / act["paso"]): q for p, q in niveles(act, lado)}
        quitado = 0
        for p, q in niveles(ant, lado):
            if q is None or q < C.MURO_VECES * md:
                continue
            if lado == "c" and p < ant["medio"] * (1 - C.MURO_DIST):
                continue
            if lado == "v" and p > ant["medio"] * (1 + C.MURO_DIST):
                continue
            k = round(p / ant["paso"])
            if k not in idx or idx[k] is None:
                continue                                   # fuera de la foto nueva o nulo: no se sabe
            llega = (tope if tope is not None else act["compra"]) <= p + ant["paso"] if lado == "c" else \
                (tope if tope is not None else act["venta"]) >= p
            if idx[k] < C.MURO_QUEDA * q and not llega:
                quitado = 1
        out.append(quitado)
    return out[0], out[1]


def fmt(v):
    if v is None:
        return ""
    if isinstance(v, float) and v.is_integer() and abs(v) < 1e15:
        return str(int(v))
    return repr(v) if isinstance(v, float) else str(v)


def escribe_gz(ruta: Path, filas, cabecera=None):
    tmp = ruta.with_suffix(ruta.suffix + ".tmp")
    with gzip.open(tmp, "wt", encoding="utf-8", newline="\n") as f:
        if cabecera:
            f.write("\t".join(cabecera) + "\n")
        for fila in filas:
            f.write(fila if isinstance(fila, str) else "\t".join(fmt(v) for v in fila) + "\n")
    os.replace(tmp, ruta)


def dias_pedidos(archivo: Path, desde: str, hasta: str | None = None) -> list[str]:
    """Todos los dias de [desde, hasta]. Sin `hasta`, hasta el ultimo con alguna carpeta (ninguno, si no hay ninguna)."""
    if hasta is None:
        vistos = {x.name for d in C.TABLAS if (archivo / d).is_dir() for x in (archivo / d).iterdir()
                  if x.is_dir() and len(x.name) == 10}
        hasta = max(vistos, default="")
    if hasta < desde:
        return []
    a, b = date.fromisoformat(desde), date.fromisoformat(hasta)
    return [(a + timedelta(days=i)).isoformat() for i in range((b - a).days + 1)]


def sin_archivo(salida: Path, dia: str) -> list[str]:
    """Los activos de los que el dia guardado no tiene ni un dato: los tres, si el dia no tenia carpetas. El 0 de una hora
    presente (liquidaciones) no es un dato suyo; el de la cinta si, que lo certifica la cobertura de ese activo."""
    def tiene(f: list[str]) -> bool:
        return f[COL["np"]] != "" or f[COL["ns"]] != "" or any(
            v not in ("", "0") for i, v in enumerate(f) if i not in (0, COL["fuente"]))
    return [s for s in C.SIMBOLOS if not any(tiene(f) for f in lineas(salida / "dias" / s / f"{dia}.tsv.gz"))]


def deja_huella(d: str, f: list[str], certifica: bool) -> bool:
    """Si la fila guardada `f` tiene algo que solo pudo venir del directorio `d`."""
    if d in _FUENTE:
        return f[COL["fuente"]] == _FUENTE[d]
    if d == COBERTURA[0]:                                  # el cero de una clase lo pone la cobertura (A5, sin_certificar)
        return certifica and ("0" in (f[COL["np"]], f[COL["ns"]])
                              or f[COL["vol_ref"]] == "0" and f[COL["fuente"]] != _FUENTE["futuros-realtime"])
    if d == "cinta":                                       # una hora con spot y sin perpetuo tambien es suya
        return f[COL["np"]] != "" or f[COL["ns"]] != ""
    return f[COL[_COLUMNA[d]]] != ""


def horas_perdidas(archivo: Path, salida: Path, dia: str) -> dict[str, list[int]]:
    """{directorio: horas} que el dia guardado tiene y el archivo ya no trae. De un directorio que se espera, las tiene si
    el .json no las dio por faltantes; de los demas, que el .json no cuenta, si dejaron datos en alguna fila."""
    meta = salida / "dias" / f"{dia}.json"
    if not meta.exists():
        return {}
    mt = json.loads(meta.read_text())
    ya_no = [(d, h) for d in (*C.TABLAS, COBERTURA[0]) for h in range(24) if not fichero(archivo, d, dia, h).exists()]
    if not ya_no:
        return {}
    filas: dict[int, list] = {}
    for s in C.SIMBOLOS:
        p = salida / "dias" / s / f"{dia}.tsv.gz"
        for m, f in enumerate(lineas(p) if p.exists() else ()):
            if len(f) == NCOL:
                filas.setdefault(m // 60, []).append(f)
    certifica = "minutos_flujo_sin_certificar" in mt       # antes de A5 el cero no lo certificaba nadie
    perdidas: dict[str, list[int]] = {}
    for d, h in ya_no:
        if (f"{dia}T{h:02d}" not in mt["horas_faltantes"].get(d, ()) if esperado(d, dia)
                else any(deja_huella(d, f, certifica) for f in filas.get(h, ()))):
            perdidas.setdefault(d, []).append(h)
    return perdidas


def comprueba_que_no_pierde(archivo: Path, salida: Path, dias: list[str]) -> None:
    malos = {dia: p for dia in dias if (p := horas_perdidas(archivo, salida, dia))}
    if malos:
        raise PerderiaHoras("\n".join([
            "No se ha escrito nada: rehacer estos dias les quitaria horas que ya tienen y que el archivo ya no trae.",
            *(f"  {dia}: " + "; ".join(f"{d} {' '.join(f'{h:02d}' for h in hs)}" for d, hs in p.items())
              for dia, p in malos.items()),
            "Repon esas horas en el archivo. Si aceptas perderlas, guarda aparte dias/<dia>.json y dias/*/<dia>.tsv.gz "
            "de la salida, quita el .json y repite."]))


def extrae(archivo: Path, salida: Path, desde: str = C.ARCHIVO_DESDE, log=print, hasta: str | None = None):
    if desde < C.ARCHIVO_DESDE:
        log(f"el archivo empieza el {C.ARCHIVO_DESDE}: los dias pedidos desde {desde} hasta ahi no salen")
        desde = C.ARCHIVO_DESDE
    dias = dias_pedidos(archivo, desde, hasta)
    por_hacer = []
    for dia in dias:
        meta = salida / "dias" / f"{dia}.json"
        if not (meta.exists() and (mt := json.loads(meta.read_text()))["completo"] and mt.get("version") == VERSION_DIA):
            por_hacer.append(dia)
    comprueba_que_no_pierde(archivo, salida, por_hacer)    # todos antes de escribir el primero
    (salida / "dias").mkdir(parents=True, exist_ok=True)
    for s in C.SIMBOLOS:
        (salida / "dias" / s).mkdir(exist_ok=True)
    for dia in por_hacer:
        meta = salida / "dias" / f"{dia}.json"
        d = Dia(archivo, dia).corre()
        for s in C.SIMBOLOS:
            escribe_gz(salida / "dias" / s / f"{dia}.tsv.gz", d.m[s])
        sin = {s: sum(1 for f in d.m[s] if f[COL["fuente"]] == 0) for s in C.SIMBOLOS}
        sin_cinta = {s: sum(1 for f in d.m[s] if f[COL["fuente"]] != C.FUENTE_CINTA) for s in C.SIMBOLOS} \
            if dia >= C.CINTA_DESDE else {s: 0 for s in C.SIMBOLOS}
        faltan = sin_archivo(salida, dia)
        tmp = meta.with_suffix(".tmp")
        tmp.write_text(json.dumps({"dia": dia, "version": VERSION_DIA,
                                   "completo": not d.huecos and len(faltan) < len(C.SIMBOLOS),
                                   "horas_faltantes": d.huecos, "sin_archivo": faltan,
                                   "minutos_sin_precio": sin, "minutos_sin_precio_cinta": sin_cinta,
                                   "minutos_flujo_sin_certificar": d.sin_cert,
                                   "simbolos_ignorados": d.ignorados, "filas_fuera_de_dia": d.fuera}))
        os.replace(tmp, meta)
        log(f"{dia} hecho, horas faltantes: {sum(len(v) for v in d.huecos.values())}"
            + (f"; sin archivo: {' '.join(faltan)}" if faltan else ""))
    huecos = {"dias": dias, "horas_faltantes": {}, "minutos_sin_precio": {s: 0 for s in C.SIMBOLOS},
              "minutos_sin_precio_cinta": {s: 0 for s in C.SIMBOLOS}, "simbolos_ignorados": {},
              "minutos_flujo_sin_certificar": {s: 0 for s in C.SIMBOLOS},
              "filas_fuera_de_dia": 0, "sin_archivo": {}}
    for dia in dias:
        mt = json.loads((salida / "dias" / f"{dia}.json").read_text())
        if faltan := sin_archivo(salida, dia):             # de las filas y no del .json: vale para los dias ya guardados
            huecos["sin_archivo"][dia] = faltan
        for k, v in mt["horas_faltantes"].items():
            huecos["horas_faltantes"].setdefault(k, []).extend(v)
        for k in ("minutos_sin_precio", "minutos_sin_precio_cinta", "minutos_flujo_sin_certificar"):
            for s in C.SIMBOLOS:
                huecos[k][s] += mt[k][s]
        for k, v in mt["simbolos_ignorados"].items():
            ig = huecos["simbolos_ignorados"].setdefault(k, [])
            ig.extend(x for x in v if x not in ig)
        huecos["filas_fuera_de_dia"] += mt["filas_fuera_de_dia"]
    huecos["horas_faltantes_n"] = {k: len(v) for k, v in huecos["horas_faltantes"].items()}
    for s in C.SIMBOLOS:
        def filas(s=s):
            for dia in dias:
                with gzip.open(salida / "dias" / s / f"{dia}.tsv.gz", "rt", encoding="utf-8") as f:
                    yield from f
        escribe_gz(salida / f"base-{s}.tsv.gz", filas(), C.COLUMNAS_BASE)
    tmp = salida / "huecos.json.tmp"
    tmp.write_text(json.dumps(huecos, indent=1))
    os.replace(tmp, salida / "huecos.json")
    return huecos


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("archivo", type=Path)
    ap.add_argument("salida", type=Path)
    ap.add_argument("--desde", default=C.ARCHIVO_DESDE)
    ap.add_argument("--hasta", help="el ultimo dia, incluido; sin el, el ultimo con alguna carpeta")
    a = ap.parse_args(argv)
    for dia in (a.desde, a.hasta or a.desde):
        try:
            bueno = date.fromisoformat(dia).isoformat() == dia
        except ValueError:
            bueno = False
        if not bueno:
            ap.error(f"{dia!r} no es un dia AAAA-MM-DD")
    if a.hasta and a.hasta < a.desde:
        ap.error("--hasta es anterior a --desde")
    try:
        h = extrae(a.archivo, a.salida, a.desde, hasta=a.hasta)
    except PerderiaHoras as e:
        raise SystemExit(str(e)) from None                 # el texto a stderr y salida 1
    dias, sin = h["dias"], h["sin_archivo"]
    enteros = [d for d, activos in sin.items() if len(activos) == len(C.SIMBOLOS)]
    print(f"{len(dias)} dias; horas faltantes por dir: {h['horas_faltantes_n']}")
    if dias and not a.hasta:
        print(f"sin --hasta: hasta el {dias[-1]}, el ultimo dia con carpetas")
    print(f"sin archivo: {len(enteros)} dias{' (' + ' '.join(enteros) + ')' if enteros else ''}"
          + "".join(f"; {d} {' '.join(activos)}" for d, activos in sin.items() if d not in enteros))


if __name__ == "__main__":
    main()
