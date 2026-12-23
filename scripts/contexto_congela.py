"""T56-B · CONGELA lo medido del contexto: config/contexto/perfil-hora-1.json y config/contexto/correlacion-1.json.

Se corre A MANO en el servidor de investigación, nunca en producción: necesita la cinta pública (duckdb) y las series externas.
Producción solo lee los dos ficheros. Un cambio de cinta o de regla es un fichero NUEVO con su versión: estos no se reescriben.

  python scripts/contexto_congela.py                 escribe los que no existan
  python scripts/contexto_congela.py --comprueba     los rehace en memoria y compara byte a byte: rc 1 si difieren, rc 2 si la
                                                     cinta o las series externas son otras (y entonces no rehace nada)
  python scripts/contexto_congela.py --tablas DIR    además, las tablas de lo medido

LAS MISMAS VELAS QUE PRODUCCIÓN: del minuto se pasa a la vela de 5 min solo si están sus cinco minutos, como hace app/datos/ohlcv.py;
lo que falta en la cinta sigue faltando. Volumen en monedas y volatilidad = raíz de la suma de los retornos de 5 min al cuadrado.

CRITERIOS, escritos antes de mirar:
  E1 laborables y fin de semana van aparte si, en los tres activos y las dos variables, el perfil partido del año anterior quita más
     error que el junto, con el IC95 (bloques de mes) de esa ganancia por encima de 0;
  E2 el perfil congelado con 2025 envejece más que su intervalo si más del 10 % de sus 48 horas acaban, de agosto a noviembre de
     2026, fuera de su IC95 (`fuera_con_ruido` quita además el ruido de medir la media nueva con pocos días);
  E3 la referencia de «ahora» es la de menos error absoluto medio del logaritmo;
  F1 la distancia habitual es la media de |corr de la semana - media de los 30 días| (medias de Fisher; un día vale desde 270 de 288
     retornos, una semana desde 6 días y un mes desde 25: las reglas del estudio, investigacion/2026-12-trading12/tctxc);
  F2 cuántas veces cae «hoy» en los extremos (bajo el p10 o sobre el p90 de 365 días) solo por ser un día a medias;
  F3 el intervalo de 60 días es el de Fisher por lo que diga remuestrear los días: `factor` = sigma remuestreada / 1/raíz(57);
  F4 el día siguiente «no dice nada» si 0 cae en su intervalo del 99 % (cinco series a la vez), por bloques de 20 días.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import sys
from collections.abc import Callable
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import numpy as np

RAIZ = Path(__file__).resolve().parents[1]
CINTA = Path("/datos/derivados/v2")
EXTERNAS = Path("/home/impl/insumos/trading12/external_macro_observation.psv")  # copia de la tabla, leída el 2026-12-22T13:15Z
CARPETA = RAIZ / "config/contexto"
PERFIL, CORRELACION = "perfil-hora-1", "correlacion-1"
ACTIVOS = ("BTC", "ETH", "SOL")
PARES = (("BTC", "ETH"), ("BTC", "SOL"), ("ETH", "SOL"))
VARIABLES = ("volumen", "volatilidad")
TIPOS = ("laborable", "fin_de_semana")
NY = ZoneInfo("America/New_York")
CIERRE_NY = {"nasdaq": 16, "sp500": 16, "vix": 16, "usd_broad": 12}  # hora de Nueva York a la que se fija el valor del día
ORIGEN = date(2020, 1, 1)
HASTA = date(2026, 11, 12)  # último día entero de la cinta
DIAS = (HASTA - ORIGEN).days + 1
SEMILLA, REPLICAS = 5626, 4000
VENTANA = 60  # días de mercado de lo externo


# ------------------------------------------------------------------------------------------------------------ la entrada
def ficheros(cinta: Path) -> str:
    """Los ficheros que se leen, uno por línea: ruta, bytes y sha256. La huella de la cinta es la de este texto."""
    lineas = []
    for a in ACTIVOS:
        for f in sorted((cinta / "velas_1m/bolsa=binance/mercado=perpetuo" / f"simbolo={a}").glob("*/*.parquet")):
            crudo = f.read_bytes()
            lineas.append(f"{f.relative_to(cinta)}\t{len(crudo)}\t{hashlib.sha256(crudo).hexdigest()}\n")
    return "".join(lineas)


def minutos(cinta: Path, activo: str) -> tuple[np.ndarray, np.ndarray]:
    """Cierre y volumen en monedas de cada minuto desde ORIGEN hasta el fin de HASTA; NaN = sin dato."""
    import duckdb

    a = int(datetime(ORIGEN.year, ORIGEN.month, ORIGEN.day, tzinfo=UTC).timestamp())
    con = duckdb.connect(config={"threads": 4, "memory_limit": "5GB"})
    x = con.execute(f"""select (epoch(ts)::bigint - {a}) // 60 m, cierre, volumen_base
          from '{cinta}/velas_1m/bolsa=binance/mercado=perpetuo/simbolo={activo}/*/*.parquet'
         where cobertura = 1 and cierre is not null and volumen_base is not null
           and epoch(ts) >= {a} and epoch(ts) < {a + DIAS * 86400} order by ts""").fetchnumpy()
    m = np.asarray(x["m"])
    c, v = np.full(DIAS * 1440, np.nan), np.full(DIAS * 1440, np.nan)
    c[m], v[m] = np.asarray(x["cierre"], float), np.asarray(x["volumen_base"], float)
    return c, v


def externas(ruta: Path) -> dict[str, dict[date, float]]:
    fuera: dict[str, dict[date, float]] = {}
    for linea in ruta.read_text(encoding="utf-8").splitlines():
        serie, dia, valor, *_ = linea.split("|")
        fuera.setdefault(serie, {})[date.fromisoformat(dia)] = float(valor)
    return fuera


# ------------------------------------------------------------------------------------------------------------ las piezas
def retornos(c: np.ndarray) -> np.ndarray:
    r = np.full(c.size, np.nan)
    with np.errstate(invalid="ignore", divide="ignore"):
        r[1:] = np.log(c[1:] / c[:-1])
    return r


def velas_5m(c: np.ndarray, v: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    entera = np.isfinite(c).reshape(-1, 5).all(1)
    return np.where(entera, c[4::5], np.nan), np.where(entera, v.reshape(-1, 5).sum(1), np.nan)


def por_hora(c5: np.ndarray, v5: np.ndarray) -> dict[str, np.ndarray]:
    """Volumen y volatilidad de cada hora con sus 12 velas (y la anterior, para el primer retorno); si no, NaN."""
    return {"volumen": v5.reshape(-1, 12).sum(1), "volatilidad": np.sqrt((retornos(c5) ** 2).reshape(-1, 12).sum(1))}


def relativa(x: np.ndarray, w: int = 720) -> np.ndarray:
    """Logaritmo de cada hora entre la media de las w anteriores; hacen falta el 80 % de ellas."""
    q = np.isfinite(x)
    s, k = np.r_[0, np.cumsum(np.where(q, x, 0))], np.r_[0, np.cumsum(q)]
    i = np.arange(x.size)
    a = np.maximum(i - w, 0)
    m = k[i] - k[a]
    with np.errstate(invalid="ignore", divide="ignore"):
        y = np.log(x / np.where(m >= 0.8 * w, (s[i] - s[a]) / np.maximum(m, 1), np.nan))
    y[~np.isfinite(y)] = np.nan
    return y


def media_por(y: np.ndarray, g: np.ndarray, k: int) -> np.ndarray:
    q = np.isfinite(y)
    with np.errstate(invalid="ignore", divide="ignore"):
        return np.bincount(g[q], y[q], k) / np.bincount(g[q], minlength=k)


def remuestra(d: np.ndarray, bloque: np.ndarray) -> tuple[float, float, float, float]:
    """Media, IC95 y error típico, remuestreando bloques enteros."""
    q = np.isfinite(d)
    _, b = np.unique(bloque[q], return_inverse=True)
    k = int(b.max()) + 1
    s, m = np.bincount(b, d[q], k), np.bincount(b, minlength=k).astype(float)
    r = np.random.default_rng(SEMILLA).integers(0, k, (REPLICAS, k))
    e = s[r].sum(1) / m[r].sum(1)
    lo, hi = np.percentile(e, [2.5, 97.5])
    return float(s.sum() / m.sum()), float(lo), float(hi), float(e.std())


def corr_filas(x: np.ndarray, y: np.ndarray, minimo: float) -> np.ndarray:
    q = np.isfinite(x) & np.isfinite(y)
    n = q.sum(1)
    a, b = np.where(q, x, 0.0), np.where(q, y, 0.0)
    with np.errstate(invalid="ignore", divide="ignore"):
        ma, mb = a.sum(1) / n, b.sum(1) / n
        va, vb = (a * a).sum(1) / n - ma**2, (b * b).sum(1) / n - mb**2
        return np.where(n >= minimo, ((a * b).sum(1) / n - ma * mb) / np.sqrt(va * vb), np.nan)


def corr(a: np.ndarray, b: np.ndarray) -> float:
    return float(np.corrcoef(a, b)[0, 1])


def corr_ic(x: np.ndarray, nivel: float) -> dict[str, Any]:
    """Correlación de las dos columnas con su intervalo, por bloques de 20 días seguidos."""
    x = x[np.isfinite(x).all(1)]
    k = (len(x) + 19) // 20
    rng = np.random.default_rng(SEMILLA)
    e = []
    for _ in range(REPLICAS):
        w = np.concatenate([np.arange(20 * h, min(20 * h + 20, len(x))) for h in rng.integers(0, k, k)])
        e.append(corr(x[w, 0], x[w, 1]))
    lo, hi = np.percentile(e, [50 - nivel / 2, 50 + nivel / 2])
    return {"corr": corr(x[:, 0], x[:, 1]), "lo": float(lo), "hi": float(hi), "n": len(x)}


def redondo(x: Any) -> Any:
    """Seis cifras significativas: el último bit depende de la máquina, y el fichero no debe."""
    if isinstance(x, dict):
        return {k: redondo(v) for k, v in x.items()}
    if isinstance(x, (list, tuple)):
        return [redondo(v) for v in x]
    return float(f"{x:.6g}") if isinstance(x, (float, np.floating)) else int(x) if isinstance(x, np.integer) else x


# ------------------------------------------------------------------------------------------------------- el perfil por hora
HORA, DIA = np.arange(DIAS * 24) % 24, np.arange(DIAS * 24) // 24
FINDE = (DIA + ORIGEN.weekday()) % 7 >= 5
FECHA = np.datetime64(ORIGEN) + DIA
ANO, MES = FECHA.astype("datetime64[Y]").astype(int) + 1970, FECHA.astype("datetime64[M]").astype(int)
CASILLA = HORA + 24 * FINDE


def ganancia_de_partir(y: np.ndarray) -> dict[str, Any]:
    """E1: cuánto error de menos deja el perfil de laborables y fin de semana aparte, con el perfil del año anterior."""
    d, bloque, por_ano = [], [], {}
    for a in range(2021, 2027):
        antes, q = a - 1 == ANO, a == ANO
        if np.isfinite(y[antes]).sum() < 2000:
            continue
        junto = (y[q] - media_por(y[antes], HORA[antes], 24)[HORA[q]]) ** 2
        aparte = (y[q] - media_por(y[antes], CASILLA[antes], 48)[CASILLA[q]]) ** 2
        d.append(junto - aparte)
        bloque.append(MES[q])
        por_ano[str(a)] = float(np.nanmean(junto - aparte) / np.nanmean(junto))
    m, lo, hi, _ = remuestra(np.concatenate(d), np.concatenate(bloque))
    return {"ganancia": m, "lo": lo, "hi": hi, "parte_del_error_por_ano": por_ano}


def envejece(y: np.ndarray, desde: date) -> tuple[dict[str, Any], dict[str, list]]:
    """E2: el perfil de 2025 y cuántas de sus 48 casillas se salen de su IC95 desde `desde` hasta HASTA."""
    q25, q26 = ANO == 2025, np.datetime64(desde) <= FECHA
    perfil: dict[str, list] = {t: [] for t in TIPOS}
    fuera, con_ruido, cambio, medio = 0, 0, [], []
    for j in range(48):
        w, z = q25 & (j == CASILLA), q26 & (j == CASILLA)
        m, lo, hi, se = remuestra(y[w], MES[w])
        x, _, _, se_x = remuestra(y[z], DIA[z] // 7)
        fuera += not lo <= x <= hi
        con_ruido += abs(x - m) > 1.96 * float(np.hypot(se, se_x))
        cambio.append(abs(x - m))
        medio.append((hi - lo) / 2)
        perfil[TIPOS[j // 24]].append([*np.exp([m, lo, hi]), int(np.isfinite(y[w]).sum())])
    return {"desde": str(desde), "hasta": str(HASTA), "casillas": 48, "fuera": fuera, "fuera_con_ruido": con_ruido,
            "cambio_mediano": float(np.expm1(np.median(cambio))), "medio_intervalo_mediano": float(np.expm1(np.median(medio)))}, perfil


def error_por_ventana(y: np.ndarray) -> dict[str, float]:
    """El error absoluto medio (log) en las horas de agosto a noviembre de 2026 con el perfil de 2025 y con uno en vivo de w días."""
    q = np.flatnonzero(np.datetime64("2026-08-01") <= FECHA)
    fijo = media_por(y[ANO == 2025], CASILLA[ANO == 2025], 48)
    fuera = {"congelado_2025": float(np.nanmean(np.abs(y[q] - fijo[CASILLA[q]])))}
    for w in (90, 180, 365):
        e = []
        for i in q[::24]:
            t = slice(i - w * 24, i)
            e.append(np.abs(y[i:i + 24] - media_por(y[t], CASILLA[t], 48)[CASILLA[i:i + 24]]))
        fuera[f"vivo_{w}_dias"] = float(np.nanmean(np.concatenate(e)))
    return fuera


def ahora(x: np.ndarray, raiz: bool) -> tuple[list[list], dict[str, float]]:
    """E3, desde 2025: el error de tres referencias para la hora a medias, y cuántas horas caen en el p10-p90 de la elegida.
    `x`: volumen o retorno al cuadrado de cada minuto."""
    mm, finde = x.reshape(-1, 24, 60), (np.arange(DIAS) + ORIGEN.weekday()) % 7 >= 5
    filas, dentro = [], {t: [] for t in TIPOS}
    for k in (15, 30, 45, 60):
        p = mm[:, :, :k].sum(2)
        p = np.sqrt(p) if raiz else p
        err: dict[str, list] = {"30_dias": [], "su_tipo_en_30_dias": [], "30_de_su_tipo": []}
        for d in range((date(2025, 1, 1) - ORIGEN).days, DIAS):
            antes = np.arange(d - 30, d)
            suyos = antes[finde[antes] == finde[d]]
            for nombre, w in (("30_dias", antes), ("su_tipo_en_30_dias", suyos), ("30_de_su_tipo", np.flatnonzero(finde[:d] == finde[d])[-30:])):
                with np.errstate(invalid="ignore", divide="ignore"):
                    e = np.abs(np.log(p[d] / np.nanmean(p[w], 0)))
                err[nombre].append(e[np.isfinite(e)])
            lo, hi = np.nanquantile(p[suyos], [0.1, 0.9], axis=0)
            hay = np.isfinite(p[d])
            dentro[TIPOS[int(finde[d])]].append(((p[d] >= lo) & (p[d] <= hi))[hay])
        filas.append([k, *(float(np.concatenate(e).mean()) for e in err.values())])
    return filas, {t: float(np.concatenate(v).mean()) for t, v in dentro.items()}


def perfil_hora(velas: dict[str, tuple], tablas: dict[str, list]) -> dict[str, Any]:
    activos: dict[str, Any] = {}
    for a, (c, v, c5, v5) in velas.items():
        activos[a] = {}
        horas = por_hora(c5, v5)
        for nombre in VARIABLES:
            y = relativa(horas[nombre])
            e1 = ganancia_de_partir(y)
            fin, perfil = envejece(y, date(2026, 8, 1))
            ano, _ = envejece(y, date(2026, 1, 1))
            filas, dentro = ahora(v if nombre == "volumen" else retornos(c) ** 2, nombre == "volatilidad")
            errores = error_por_ventana(y)
            activos[a][nombre] = {
                "horas": int(np.isfinite(y).sum()), "desde": str(FECHA[np.flatnonzero(np.isfinite(y))[0]]), "hasta": str(HASTA),
                "laborable_y_finde_aparte": e1, "perfil_2025": perfil, "envejece": [ano, fin], "error_ago_nov_2026": errores,
                "ahora_dentro_de_p10_p90": dentro,
            }
            tablas["e1_partir"].append([a, nombre, e1["ganancia"], e1["lo"], e1["hi"], json.dumps(redondo(e1["parte_del_error_por_ano"]))])
            tablas["e2_envejece"] += [[a, nombre, *t.values()] for t in (ano, fin)]
            tablas["e2_error"].append([a, nombre, *errores.values()])
            tablas["e3_ahora"] += [[a, nombre, *f] for f in filas]
    fines = [activos[a][n]["envejece"][1] for a in activos for n in VARIABLES]
    return {
        "metodo": "media del logaritmo de cada hora UTC entre la media de los 30 días anteriores, en veces; laborables y fin de semana aparte",
        "se_sirve": "en vivo" if any(f["fuera"] > 0.1 * f["casillas"] for f in fines) else "congelado",
        "porque": f"de agosto a noviembre de 2026, {sum(f['fuera'] for f in fines)} de {sum(f['casillas'] for f in fines)} casillas del "
                  "perfil de 2025 quedan fuera de su propio intervalo",
        "activos": activos,
    }


# ---------------------------------------------------------------------------------------------------------- la correlación
def pares(velas: dict[str, tuple], tablas: dict[str, list]) -> dict[str, Any]:
    r = {a: retornos(x[2]).reshape(-1, 288) for a, x in velas.items()}
    fuera = {}
    for a, b in PARES:
        co = corr_filas(r[a], r[b], 270)
        with np.errstate(divide="ignore"):
            z = np.arctanh(co)
        e, cuando = [], []
        for d in range(90, DIAS - 6, 7):
            sigue, mes = z[d:d + 7], z[d - 30:d]
            if np.isfinite(sigue).sum() >= 6 and np.isfinite(mes).sum() >= 25:
                e.append(abs(float(np.tanh(np.nanmean(sigue)) - np.tanh(np.nanmean(mes)))))
                cuando.append(d)
        e, cuando = np.array(e), np.array(cuando)
        fuera[f"{a}-{b}"] = {"distancia_semana": float(e.mean()), "semanas": len(e), "desde": str(ORIGEN + timedelta(days=int(cuando[0]))),
                             "hasta": str(ORIGEN + timedelta(days=int(cuando[-1]) + 6))}
        tablas["f1_distancia"].append([f"{a}-{b}", len(e), float(e.mean()), float(np.median(e)), float(np.quantile(e, 0.9)),
                                       *(float(e[(cuando >= i) & (cuando < i + 365)].mean()) for i in (731, 1096, 1461, 1827, 2192))])
        for n in (60, 100, 144, 216, 288):
            hoy = corr_filas(r[a][:, :n], r[b][:, :n], 0.9 * min(n, 270))
            p = []
            for d in range(1096, DIAS):
                h = co[d - 365:d]
                h = h[np.isfinite(h)]
                if np.isfinite(hoy[d]) and h.size > 300:
                    p.append(float((h < hoy[d]).mean()))
            p = np.array(p)
            extremos = float(((p < 0.1) | (p > 0.9)).mean())
            tablas["f2_a_medias"].append([f"{a}-{b}", n, len(p), float((p < 0.1).mean()), float((p > 0.9).mean()), extremos])
            if n == 60:
                fuera[f"{a}-{b}"]["extremos_con_60_retornos"] = extremos
            if n == 288:
                fuera[f"{a}-{b}"]["extremos_con_288_retornos"] = extremos
    return fuera


def series_externas(velas: dict[str, tuple], ex: dict[str, dict[date, float]]) -> dict[str, np.ndarray]:
    """Por serie, una fila por día: (BTC el mismo tramo, la serie, BTC en las 24 h desde las 00:00Z siguientes)."""
    btc, eth = velas["BTC"][2], velas["ETH"][2]
    t0 = datetime(ORIGEN.year, ORIGEN.month, ORIGEN.day, tzinfo=UTC)

    def precio(c: np.ndarray, t: datetime) -> float:
        i = int((t - t0).total_seconds()) // 300 - 1  # la vela de 5 min que cierra en t
        return float(np.log(c[i])) if 0 <= i < c.size else np.nan

    def siguiente(d: date) -> float:
        m = datetime(d.year, d.month, d.day, tzinfo=UTC) + timedelta(days=1)
        return precio(btc, m + timedelta(days=1)) - precio(btc, m)
    fuera = {}
    for serie, hora in CIERRE_NY.items():
        dias = sorted(d for d in ex[serie] if d <= HASTA)
        t = [datetime(d.year, d.month, d.day, hora, tzinfo=NY).astimezone(UTC) for d in dias]
        fuera[serie] = np.array([(precio(btc, t[k]) - precio(btc, t[k - 1]), np.log(ex[serie][dias[k]] / ex[serie][dias[k - 1]]), siguiente(dias[k]))
                                 for k in range(1, len(dias))])
    medianoche = [t0 + timedelta(days=k) for k in range(1, DIAS + 1)]
    b, e = (np.array([precio(c, m) for m in medianoche]) for c in (btc, eth))
    fuera["ethbtc"] = np.column_stack([np.diff(b), np.diff(e - b), np.r_[np.diff(b)[1:], np.nan]])
    return fuera


def externo(velas: dict[str, tuple], ex: dict[str, dict[date, float]], tablas: dict[str, list]) -> dict[str, Any]:
    fuera = {}
    for serie, x in series_externas(velas, ex).items():
        y = x[np.isfinite(x[:, :2]).all(1)]
        r = np.array([corr(y[k - VENTANA:k, 0], y[k - VENTANA:k, 1]) for k in range(VENTANA, len(y) + 1)])
        rng, se = np.random.default_rng(SEMILLA), []
        for k in range(VENTANA, len(y) + 1, 20):
            j = rng.integers(0, VENTANA, (400, VENTANA))
            a, b = (y[k - VENTANA:k, i][j] for i in (0, 1))
            a, b = a - a.mean(1, keepdims=True), b - b.mean(1, keepdims=True)
            se.append(float(np.arctanh((a * b).sum(1) / np.sqrt((a**2).sum(1) * (b**2).sum(1))).std()))
        mismo, sigue = corr_ic(x[:, :2], 95), corr_ic(x[:, [2, 1]], 99)
        fuera[serie] = {
            "habitual": {"p10": float(np.quantile(r, 0.1)), "p90": float(np.quantile(r, 0.9)), "ventanas": len(r), "sin_solape": len(y) // VENTANA,
                         "desde": str(ORIGEN + timedelta(days=1)) if serie == "ethbtc" else str(sorted(ex[serie])[1]), "hasta": str(HASTA)},
            "factor": max(1.0, float(np.median(se)) * float(np.sqrt(VENTANA - 3))),
            "mismo_dia": mismo, "dia_siguiente": sigue,
        }
        tablas["f4_externas"].append([serie, *mismo.values(), *sigue.values(), len(r), *np.quantile(r, [0.1, 0.5, 0.9]), fuera[serie]["factor"]])
    return fuera


# ------------------------------------------------------------------------------------------------------------ los ficheros
COLUMNAS = {
    "e1_partir": ["activo", "variable", "ganancia", "lo", "hi", "parte_del_error_por_ano"],
    "e2_envejece": ["activo", "variable", "desde", "hasta", "casillas", "fuera", "fuera_con_ruido", "cambio_mediano", "medio_intervalo_mediano"],
    "e2_error": ["activo", "variable", "congelado_2025", "vivo_90", "vivo_180", "vivo_365"],
    "e3_ahora": ["activo", "variable", "minutos", "30_dias", "su_tipo_en_30_dias", "30_de_su_tipo"],
    "f1_distancia": ["par", "semanas", "media", "mediana", "p90", "2022", "2023", "2024", "2025", "2026"],
    "f2_a_medias": ["par", "retornos", "dias", "bajo_p10", "sobre_p90", "extremos"],
    "f4_externas": ["serie", "mismo_dia", "lo95", "hi95", "n", "dia_siguiente", "lo99", "hi99", "n_siguiente", "ventanas", "p10", "p50", "p90", "factor"],
}


def procedencia(cinta: Path, ruta_externas: Path) -> dict[str, Any]:
    lista = ficheros(cinta)
    return {
        "cinta": {"que": "cinta pública v2 reparada, velas de 1 min del perpetuo de Binance", "ficheros": lista.count("\n"),
                  "sha256": hashlib.sha256(lista.encode()).hexdigest(), "desde": str(ORIGEN), "hasta": str(HASTA)},
        "externas": {"que": "external_macro_observation, leída el 2026-12-22", "sha256": hashlib.sha256(ruta_externas.read_bytes()).hexdigest()},
    }


def congela(cinta: Path, ruta_externas: Path, tablas: dict[str, list], lee: Callable[[Path, str], tuple] = minutos) -> dict[str, bytes]:
    de = procedencia(cinta, ruta_externas)
    velas = {}
    for a in ACTIVOS:
        c, v = lee(cinta, a)
        velas[a] = (c, v, *velas_5m(c, v))
    programa = {"ruta": "scripts/contexto_congela.py", "sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest()}
    docs = {
        PERFIL: {"version": PERFIL, "programa": programa, "cinta": de["cinta"], **perfil_hora(velas, tablas)},
        CORRELACION: {"version": CORRELACION, "programa": programa, **de, "pares": pares(velas, tablas),
                      "series": externo(velas, externas(ruta_externas), tablas)},
    }
    if procedencia(cinta, ruta_externas) != de:
        raise SystemExit("la cinta ha cambiado mientras se leía: no se congela nada")
    return {k: (json.dumps(redondo(d), ensure_ascii=False, indent=1, allow_nan=False) + "\n").encode() for k, d in docs.items()}


def otra_entrada(carpeta: Path, cinta: Path, ruta_externas: Path) -> list[str]:
    """Los ficheros ya congelados que dicen haber salido de otra cinta o de otras series externas."""
    de, fuera = procedencia(cinta, ruta_externas), []
    for nombre in (PERFIL, CORRELACION):
        f = carpeta / f"{nombre}.json"
        doc = json.loads(f.read_text(encoding="utf-8")) if f.exists() else {}
        fuera += [f"{nombre}: {k}" for k in de if k in doc and doc[k] != de[k]]
    return fuera


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--comprueba", action="store_true")
    p.add_argument("--cinta", type=Path, default=CINTA)
    p.add_argument("--externas", type=Path, default=EXTERNAS)
    p.add_argument("--carpeta", type=Path, default=CARPETA)
    p.add_argument("--tablas", type=Path)
    a = p.parse_args(argv)
    if distinta := otra_entrada(a.carpeta, a.cinta, a.externas):
        print(f"no salen de esta entrada ({'; '.join(distinta)}): un cambio de cinta es un fichero nuevo con su versión", file=sys.stderr)
        return 2
    tablas: dict[str, list] = {k: [] for k in COLUMNAS}
    mal = 0
    for nombre, nuevo in congela(a.cinta, a.externas, tablas).items():
        f = a.carpeta / f"{nombre}.json"
        if a.comprueba or f.exists():
            igual = f.exists() and f.read_bytes() == nuevo
            print(nombre, "igual byte a byte" if igual else "DISTINTO", hashlib.sha256(nuevo).hexdigest())
            mal |= not igual
        else:
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_bytes(nuevo)
            print(nombre, "escrito", hashlib.sha256(nuevo).hexdigest())
    if a.tablas:
        a.tablas.mkdir(parents=True, exist_ok=True)
        for nombre, filas in tablas.items():
            with open(a.tablas / f"{nombre}.tsv", "w", encoding="utf-8", newline="") as fh:
                csv.writer(fh, delimiter="\t", lineterminator="\n").writerows([COLUMNAS[nombre], *redondo(filas)])
    return int(mal)


if __name__ == "__main__":
    sys.exit(main())
