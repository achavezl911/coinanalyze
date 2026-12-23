"""T53-B · 1.000 casos al azar contados aparte: moneda, hora y X -> cuántos recorridos del ajuste llegan a X con la σ de esa hora.

No importa nada de app/ ni de scripts/: lee las velas crudas y hace otra vez la σ paso a paso, el perfil horario y la cuenta, un caso
cada vez y a fuerza bruta sobre todos los recorridos. tests/test_colas.py exige que /api/colas dé lo mismo en los 1.000.

  python investigacion/2026-12-colas/cuenta_aparte.py [cinta]             escribe CUENTA_APARTE.tsv
  python investigacion/2026-12-colas/cuenta_aparte.py [cinta] --contra    T53-C: otros 1.000 del recorrido en contra
                                                                          (CUENTA_APARTE_CONTRA.tsv) y, contadas también aquí, las tres
                                                                          tablas de la auditoría (TRES_TABLAS.tsv y RITMO.tsv)"""

import json
import math
import random
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path

import duckdb
import numpy as np

SUELTOS = [a for a in sys.argv[1:] if not a.startswith("--")]
CINTA = Path(SUELTOS[0] if SUELTOS else "/datos/derivados/v2")
CERO = datetime(2020, 1, 1, tzinfo=UTC)
DIAS = (datetime(2026, 11, 13, tzinfo=UTC) - CERO).days
AJUSTE_FIN = (datetime(2024, 1, 1, tzinfo=UTC) - CERO).days
EQUIS = (0.5, 1.0, 2.0, 3.0, 5.0, 10.0)
random.seed(53)


def lee(moneda):
    """Apertura, máximo, mínimo y cierre por minuto: la vela de la cinta si está completa; si no, los cuatro de la publicada."""
    x = np.full((DIAS * 1440, 4), np.nan)
    precios = "epoch(ts)::bigint as s, apertura, maximo, minimo, cierre"
    for consulta in (f"select {precios} from '{CINTA}/precio_vela/datos.parquet' where bolsa='binance' and mercado='perpetuo' and simbolo='{moneda}'",
                     f"select {precios} from '{CINTA}/velas_1m/bolsa=binance/mercado=perpetuo/simbolo={moneda}/*/*.parquet' where cobertura=1 "
                     "and conocido_ts = ts + interval '1 minute' and cierre is not null"):
        t = duckdb.sql(consulta).fetchall()
        for s, *cuatro in t:
            k = (s - int(CERO.timestamp())) // 60
            if 0 <= k < len(x) and None not in cuatro:
                x[k] = cuatro
    return x


def finde(dia):
    return (CERO + timedelta(days=dia)).weekday() > 4


def prepara(x):
    """Por día: el cuadrado de cada retorno de 5 min (NaN si falta un cierre) y la σ con pesos de cada mes."""
    c5 = x[4::5, 3]
    r2 = np.append(np.nan, np.log(c5[1:] / c5[:-1]) ** 2).reshape(DIAS, 288)
    hay = (~np.isnan(r2)).sum(1)
    con = [math.log(np.nansum(r2[d]) * 288 / hay[d]) if hay[d] >= 276 else None for d in range(DIAS)]
    entero = [con[d] if hay[d] == 288 else None for d in range(DIAS)]
    filas = {}
    for d in range(30, DIAS):
        atras = entero[d - 30:d]
        if entero[d] is not None and None not in atras:
            filas[d] = ([1.0, atras[-1], sum(atras[-7:]) / 7, sum(atras) / 30], entero[d])
    sigma, pesos, de_mes = {}, None, None
    for d in range(30, DIAS):
        atras = con[d - 30:d]
        if atras[-1] is None or sum(v is not None for v in atras) < 27:
            continue
        mes = (CERO + timedelta(days=d)).strftime("%Y%m")
        if mes != de_mes:
            usa = [filas[k] for k in filas if k < d]
            if len(usa) < 365:
                continue
            A, b = np.array([f[0] for f in usa]), np.array([f[1] for f in usa])
            pesos, de_mes = np.linalg.solve(A.T @ A, A.T @ b), mes
        s7, s30 = [v for v in atras[-7:] if v is not None], [v for v in atras if v is not None]
        sigma[d] = math.sqrt(math.exp(pesos[0] + pesos[1] * atras[-1] + pesos[2] * sum(s7) / len(s7) + pesos[3] * sum(s30) / len(s30)))
    return r2, sigma


class Horas:
    """El perfil horario de los 90 días anteriores a uno."""

    def __init__(self, r2):
        self.h = r2.reshape(DIAS, 24, 12).sum(2)
        self.fin = np.array([finde(d) for d in range(DIAS)])
        self.hecho = {}

    def de(self, dia):
        if dia not in self.hecho:
            w, f = self.h[dia - 90:dia], self.fin[dia - 90:dia]
            self.hecho[dia] = None
            celdas = [[w[f == k, h][~np.isnan(w[f == k, h])] for h in range(24)] for k in (False, True)]
            if min(len(c) for c in celdas[0]) >= 45 and min(len(c) for c in celdas[1]) >= 18:
                media = np.nanmean(w)
                self.hecho[dia] = [[c.mean() / media for c in fila] for fila in celdas]
        return self.hecho[dia]

    def factor(self, minuto, plazo):
        if plazo == 1440:
            return 1.0
        dia, hora = divmod(minuto // 60, 24)
        p = self.de(dia)
        if p is None:
            return None
        v = [p[bool(self.fin[dia + (hora + k) // 24])][(hora + k) % 24] for k in range(plazo // 60)]
        return sum(v) / len(v)


def main():
    salida = [("moneda", "entrada", "minutos", "x_pct", "sigma_d", "factor", "n", "llegan")]
    for moneda in ("BTC", "ETH", "SOL"):
        x = lee(moneda)
        r2, sigma = prepara(x)
        horas = Horas(r2)

        def sigma_de(e, plazo, sigma=sigma, horas=horas):
            f = horas.factor(e, plazo) if e // 1440 in sigma else None
            return None if f is None else sigma[e // 1440] * math.sqrt(plazo / 1440 * f)

        pasados = {}
        for plazo in (60, 240, 1440):
            v = []
            for e in range(0, AJUSTE_FIN * 1440 - plazo + 1, plazo):
                s, w = sigma_de(e, plazo), x[e:e + plazo]
                if s is not None and not np.isnan(w).any():
                    v.append(max(w[:, 1].max() / w[0, 0] - 1, 1 - w[:, 2].min() / w[0, 0]) / s)
            pasados[plazo] = np.array(v)
        faltan = 334 if moneda == "BTC" else 333
        while faltan:
            plazo = random.choice((60, 240, 1440))
            e = random.randrange(AJUSTE_FIN * 24, DIAS * 24) * 60
            e -= e % 1440 if plazo == 1440 else 0
            s = sigma_de(e, plazo)
            if s is None:
                continue
            equis = random.choice(EQUIS)
            llegan = sum(1 for r in pasados[plazo] if r >= equis / 100 / s)
            salida.append((moneda, (CERO + timedelta(minutes=e)).strftime("%Y-%m-%dT%H:%MZ"), plazo, equis, repr(float(sigma[e // 1440])),
                           repr(float(horas.factor(e, plazo))), len(pasados[plazo]), llegan))
            faltan -= 1
        print(moneda, {k: len(v) for k, v in pasados.items()}, flush=True)
    (Path(__file__).parent / "CUENTA_APARTE.tsv").write_text("".join("\t".join(map(str, f)) + "\n" for f in salida))


# --------------------------------------------------------------------------- T53-C: en contra, y las tres tablas de la auditoría
RAIZ = Path(__file__).resolve().parents[2]
DESDE_CERO = {"ajuste": (0, AJUSTE_FIN), "seleccion": (AJUSTE_FIN, (datetime(2025, 7, 1, tzinfo=UTC) - CERO).days),
              "usado": ((datetime(2025, 7, 1, tzinfo=UTC) - CERO).days, DIAS)}
EDADES = (1, 4, 12, 24, 72)
TERCILES = ("tranquilo", "medio", "movido")


def con_pesos(r2, w):
    """La σ de cada día con unos pesos fijos, los de har-1.json."""
    hay = (~np.isnan(r2)).sum(1)
    y = np.array([math.log(np.nansum(r2[d]) * 288 / hay[d]) if hay[d] >= 276 else np.nan for d in range(DIAS)])
    sale = {}
    for d in range(30, DIAS):
        a = y[d - 30:d]
        if not np.isnan(a[-1]) and (~np.isnan(a)).sum() >= 27:
            sale[d] = math.exp((w[0] + w[1] * a[-1] + w[2] * np.nanmean(a[-7:]) + w[3] * np.nanmean(a)) / 2)
    return sale


class Medida:
    """Por hora en punto desde 2020: lo que ha sabido quien pregunta y lo que ha hecho el precio después."""

    def __init__(self, x, r2, horas, sigma):
        self.s = np.array([sigma.get(d, np.nan) for d in range(DIAS)])
        self.ter = np.full(DIAS, -1)
        for d in sigma:
            antes = self.s[max(0, d - 365):d]
            antes = antes[~np.isnan(antes)]
            if len(antes) >= 180:
                self.ter[d] = int(np.sum(self.s[d] > np.percentile(antes, [100 / 3, 200 / 3])))
        nada = [[np.nan] * 24] * 2
        self.p = np.array([(horas.de(d) if d >= 90 else None) or nada for d in range(DIAS)])
        self.fin = np.array([finde(d) for d in range(DIAS + 4)]).astype(int)
        por_hora = horas.h.ravel()
        self.coc = np.full(DIAS * 24, np.nan)
        t = np.arange(3, DIAS * 24)
        self.coc[t] = (por_hora[t - 1] + por_hora[t - 2] + por_hora[t - 3]) / (self.s[t // 24] ** 2 / 24 * self.pesa(t - 3, t // 24, 3))
        self.op, self.hi, self.lo = x[::60, 0], x[:, 1].reshape(-1, 60).max(1), x[:, 2].reshape(-1, 60).min(1)

    def pesa(self, t, dia, k):
        """Lo que suman los perfiles, con los 90 días anteriores a `dia`, de las k horas desde t."""
        return sum(self.p[dia, self.fin[(t + j) // 24], (t + j) % 24] for j in range(k))

    def ritmo(self, t):
        r = self.coc[t]
        return np.where(np.isnan(r), -1, (r >= 0.5) * 1 + (r > 2) * 1 + (r > 4) * 1)

    def recorrido(self, t, k):
        """(sube, baja) en k horas desde cada una de t."""
        alto, bajo = self.hi[t], self.lo[t]
        for j in range(1, k):
            alto, bajo = np.maximum(alto, self.hi[t + j]), np.minimum(bajo, self.lo[t + j])
        return alto / self.op[t] - 1, 1 - bajo / self.op[t]

    def contra(self, pregunta, lado, h):
        """{tramo: (recorrido en contra en σ, hora de entrada, tercil, ritmo, entrada)}."""
        t = np.arange(DIAS * 24 - h)
        pide = t + h if pregunta == "cumple" else t
        dia = pide // 24
        v = np.maximum(self.recorrido(t, h)[lado == "largo"], 0) / self.s[dia] / (np.sqrt(self.pesa(t, dia, h) / 24) if h < 12 else 1)
        sale = {}
        for nom, (a, z) in DESDE_CERO.items():
            k = np.flatnonzero((t >= a * 24) & (t + h <= z * 24) & ~np.isnan(v) & (self.ter[dia] >= 0))
            sale[nom] = v[k], t[k] % 24, self.ter[dia[k]], self.ritmo(pide[k]), t[k]
        return sale


def de_cada(pasa, clase, cuantas):
    n = np.bincount(clase, minlength=cuantas)
    return 100 * np.bincount(clase, pasa, cuantas) / np.maximum(n, 1), n


def tres_tablas(moneda, medidas, tabla, x, filas):
    """El p95 que lleva MEDIDO: cuántas de cada 100 veces se pasa, por hora de entrada, por ritmo y por tercil."""
    a, avisa = tabla["activos"][moneda], tabla["avisa"]
    grupo = np.array([0] * 8 + [1] * 5 + [2] * 3 + [3] * 8)

    def fila(que, plazo, sigma, nom, pasa, hora, ritmo, callado, tercil=None):
        por, n = de_cada(pasa, hora, 24)
        r, nr = de_cada(pasa[ritmo >= 0], ritmo[ritmo >= 0], 4)
        t, _ = de_cada(pasa, tercil, 3) if tercil is not None else (["", "", ""], 0)
        cruce, nc = de_cada(pasa, tercil * 24 + hora, 72) if tercil is not None else (por, n)  # hora y tercil a la vez: pocos casos
        k = int(np.argmax(por))
        filas.append([moneda, que, plazo, sigma, nom, len(pasa), k, f"{por[k]:.2f}", n[k], *(f"{v:.2f}" for v in r), *nr, "no" if callado else "si",
                      *(v if v == "" else f"{v:.2f}" for v in t), int((nc > 0).sum()), int(nc[nc > 0].min()), int((cruce > 8).sum())])
    base = medidas["mes"]
    for pregunta in ("cumple", "entro"):
        for lado in ("largo", "corto"):
            for h in EDADES:
                aj = base.contra(pregunta, lado, h)["ajuste"]
                orden = [np.sort(aj[0][aj[2] == i]) for i in range(3)]
                corte = np.array([v[round(0.95 * (len(v) - 1))] for v in orden])
                si = np.array([[c[0] == "MEDIDO" for c in a["contra"][pregunta][lado][t][str(h)]["q"]["95"]] for t in TERCILES])
                for i, t in enumerate(TERCILES):
                    assert a["contra"][pregunta][lado][t][str(h)]["n"] == len(orden[i]), (moneda, pregunta, lado, t, h, len(orden[i]))
                for sigma, z in medidas.items():
                    for nom, (v, hora, ter, ritmo, _) in z.contra(pregunta, lado, h).items():
                        k = si[ter, grupo[hora]]
                        if nom != "ajuste" and k.any():
                            fila(f"{pregunta} {lado}", 60 * h, sigma, nom, (v[k] >= corte[ter[k]] - 5e-5) * 1.0, hora[k], ritmo[k], h in avisa[pregunta], ter[k])
    for m in (5, 15, 60, 240, 1440):
        if a["movimientos"][str(m)]["q"]["95"][0] != "MEDIDO":
            continue
        de_tabla = np.arange(0, DIAS * 1440, m)
        todas = np.arange(0, (DIAS * 24 - 4) * 60, 60) if m == 240 else de_tabla

        def en_sigma(z, e, m=m):
            """El recorrido hacia cualquier lado, minuto a minuto, entre la σ de sus horas."""
            sale = np.full(len(e), np.nan)
            for j in range(0, len(e), 20_000):
                w = x[e[j:j + 20_000][:, None] + np.arange(m)]
                sale[j:j + 20_000] = np.maximum(w[:, :, 1].max(1) / w[:, 0, 0] - 1, 1 - w[:, :, 2].min(1) / w[:, 0, 0])
            k = max(1, m // 60)
            return np.maximum(sale, 0) / z.s[e // 1440] / np.sqrt(m / 1440 * (z.pesa(e // 60, e // 1440, k) / k if m < 1440 else 1))
        v = en_sigma(base, de_tabla)
        v = np.sort(v[(de_tabla + m <= AJUSTE_FIN * 1440) & ~np.isnan(v)])
        assert a["movimientos"][str(m)]["n"] == len(v)
        corte = v[round(0.95 * (len(v) - 1))]
        for sigma, z in medidas.items():
            v = en_sigma(z, todas)
            for nom in ("seleccion", "usado"):
                i, f = DESDE_CERO[nom]
                k = np.flatnonzero((todas >= i * 1440) & (todas + m <= f * 1440) & ~np.isnan(v))
                pasa, hora, ritmo = (v[k] >= corte - 5e-5) * 1.0, todas[k] // 60 % 24, z.ritmo(todas[k] // 60)
                if m == 1440:  # por el día se puede preguntar a cualquiera de sus horas
                    pasa, hora, ritmo = np.repeat(pasa, 24), np.repeat(hora, 24), z.ritmo((todas[k] // 60)[:, None] + np.arange(24)).ravel()
                fila("movimiento", m, sigma, nom, pasa, hora, ritmo, m in avisa["movimientos"])


def dicho_y_visto(moneda, z, tabla, x, filas):
    """La tercera tabla de la auditoría: las probabilidades MEDIDO a 1 y 4 h, lo dicho y lo visto según el ritmo."""
    for m in (60, 240):
        e = np.arange(0, DIAS * 1440, m)
        w = x.reshape(-1, m, 4)
        k = m // 60
        mueve = np.maximum(w[:, :, 1].max(1) / w[:, 0, 0] - 1, 1 - w[:, :, 2].min(1) / w[:, 0, 0])
        s = z.s[e // 1440] * np.sqrt(m / 1440 * z.pesa(e // 60, e // 1440, k) / k)
        vale = ~np.isnan(mueve / s)
        orden = np.sort((mueve / s)[vale & (e + m <= AJUSTE_FIN * 1440)])
        for nom in ("seleccion", "usado"):
            i, f = DESDE_CERO[nom]
            c = np.flatnonzero(vale & (e >= i * 1440) & (e + m <= f * 1440))
            dicho, visto, ritmo = [], [], []
            for equis in EQUIS:
                p = 1 - np.searchsorted(orden, equis / 100 / s[c]) / len(orden)
                g = np.searchsorted([0.05, 0.1, 0.15, 0.2, 0.4, 0.6, 0.8], p + 1e-9, side="right")
                si = np.array([tabla["activos"][moneda]["celdas"][str(m)].get(f"{b}:{equis:g}", [""])[0] == "MEDIDO" for b in range(8)])[g]
                dicho.append(p[si])
                visto.append((mueve[c][si] + 1e-12 >= equis / 100) * 1.0)
                ritmo.append(z.ritmo(e[c][si] // 60))
            dicho, visto, ritmo = map(np.concatenate, (dicho, visto, ritmo))
            for b in range(4):
                j = ritmo == b
                filas.append([moneda, m, nom, b, int(j.sum()), *(f"{100 * float(q[j].mean()):.2f}" if j.any() else "" for q in (dicho, visto))])


def al_azar(moneda, z, cuantos, filas):
    """Casos sueltos en contra: el recorrido del ajuste, uno a uno, contra una cifra y la σ de un día cualquiera."""
    listas = {}
    while cuantos:
        clave = pregunta, lado, h = random.choice(("cumple", "entro")), random.choice(("largo", "corto")), random.choice(EDADES)
        if clave not in listas:
            listas[clave] = z.contra(pregunta, lado, h)
        v, hora, ter, _, t = listas[clave][random.choice(("seleccion", "usado"))]
        k = random.randrange(len(v))
        pide = t[k] + h if pregunta == "cumple" else t[k]
        contra, aj = random.choice(EQUIS), listas[clave]["ajuste"]
        s = z.s[pide // 24] * (math.sqrt(z.pesa(t[k], pide // 24, h) / 24) if h < 12 else 1)
        suyos = aj[0][aj[2] == ter[k]]
        filas.append([moneda, pregunta, lado, TERCILES[ter[k]], h, (CERO + timedelta(hours=int(t[k]))).strftime("%Y-%m-%dT%H:%MZ"), contra, repr(float(s)),
                      len(suyos), sum(1 for u in suyos if u >= contra / 100 / s)])
        cuantos -= 1


def en_contra(monedas):
    """Lee la tabla congelada solo para saber qué lleva MEDIDO; los cortes se cuentan aquí otra vez."""
    tabla = json.loads((RAIZ / "config/volatilidad/colas-2.json").read_text())
    pesos = json.loads((RAIZ / "config/volatilidad/har-1.json").read_text())["activos"]
    tablas, ritmos, casos = [], [], []
    for moneda in monedas:
        x = lee(moneda)
        r2, sigma = prepara(x)
        horas = Horas(r2)
        medidas = {"mes": Medida(x, r2, horas, sigma), "har": Medida(x, r2, horas, con_pesos(r2, list(pesos[moneda]["pesos"].values())))}
        al_azar(moneda, medidas["mes"], 334 if moneda == "BTC" else 333, casos)
        tres_tablas(moneda, medidas, tabla, x, tablas)
        dicho_y_visto(moneda, medidas["mes"], tabla, x, ritmos)
        print(moneda, "en contra", flush=True)
    for nombre, cabeza, filas in (
            ("CUENTA_APARTE_CONTRA.tsv", "moneda pregunta lado tercil horas entrada contra_pct sigma n llegan", casos),
            ("TRES_TABLAS.tsv", "moneda que minutos sigma tramo n peor_hora pasa n_hora r0 r1 r2 r3 n0 n1 n2 n3 con_prisa tranquilo medio movido cruces n_cruce cruces_altos", tablas),
            ("RITMO.tsv", "moneda minutos tramo ritmo n dicho visto", ritmos)):
        (Path(__file__).parent / nombre).write_text("".join("\t".join(map(str, f)) + "\n" for f in [cabeza.split(), *filas]))


if __name__ == "__main__":
    if "--contra" in sys.argv:
        en_contra(("BTC", "ETH", "SOL"))
    else:
        main()
