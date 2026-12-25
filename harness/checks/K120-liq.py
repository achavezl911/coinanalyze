#!/usr/bin/env python3
"""K120-liq · el juez de K120 (las liquidaciones sobre el precio, campana 150). Lo llama K120-las-liquidaciones-en-el-precio.sh.

Por pagina (/flujo 1m y /libro, del pasado, con las liquidaciones encendidas), contra la ruta /api/orderflow/indicadores
que la pagina pidio (se vuelve a pedir, igual) y la regla escrita AQUI, no la de la pagina:
  (P) LIQ_PINTADAS = las sueltas de la ruta con usd >= 10 000 y ejecucion: mismo ts, exchange, lado, p, ejecucion, fuente y
      USD; LIQ_SIN_PRECIO = las de >= 10 000 sin ejecucion; y LIQ_REGLA dice 10 000
  (X) cada pintada en su x/y del eje vigente, y en su EJECUCION (no en la p de la orden forzada: remate 1) (FLUJO_PINTADO / LIBRO_PINTADO, +-1.5 px), su radio min(18, max(3, 3 sqrt(usd/1e4)))
      y el color de su lado (largo liquidado = venta forzada, corto = compra forzada)
  (F) la ficha de hasta 5 celdas (la del racimo, una en un hueco irrecuperable, una con una, una vacia con dato, y en
      /libro la columna con mas liquidaciones de su minuto FUERA de ella): sus lineas `liq` son las de la regla (y N mas,
      SIN DATO, ninguna, cascada). La celda de /libro es la COLUMNA [ts_j, ts_j + cada), no su minuto
  (E) cada liquidacion >= 10 000 con fuente 'cinta': su impresion es de su venue (binance -> binance_usdm, bybit ->
      bybit_linear), del lado de la orden forzada (largo liquidado = venta) y a <= 1 s; con base, existe en orderflow_cinta
      con ese precio. 'ap' solo en binance. Y contra 140 (solo lectura): BTC/ETH/SOL 24 h; sin desplegar, lo dice
  (C) LIQ_CASCADAS = la cascada M8 recalculada aqui con n y s de la ruta, y n, s = CASCADA_N, CASCADA_S de app/anatomia.py
  (R) el raton (12 movimientos) no cambia LIQ_PINTADAS ni LIQ_CASCADAS ni pide nada a /api
  (T) la ruta retiene >= 720 h y, con base (K120_*_DB), sirve todas las filas de la tabla en su ventana
  (D) 140, solo lectura: con la retencion desplegada hace >= 13 h, hay liquidaciones de mas de 12 h. Sin desplegar: lo dice.
"""

import asyncio
import contextlib
import importlib.util
import io
import json
import math
import os
import pathlib
import re
import ssl
import subprocess
import sys
import urllib.error
import urllib.parse
import urllib.request
from datetime import UTC, datetime, timedelta

AQUI = pathlib.Path(__file__).resolve().parent
REPO = AQUI.parent.parent
FLUJO = os.environ.get("K120_FLUJO", "")  # banco de /flujo; sin el, PRODUCCION
LIBRO = os.environ.get("K120_LIBRO", "")
os.environ["K114_BASE"] = ""
os.environ["K111_BASE"], os.environ["K113_BASE"] = LIBRO, FLUJO
UMBRAL = 10000.0
PROD = REPO.parent / "harness" / "bin"


def _modulo(nombre: str, fichero: str):
    spec = importlib.util.spec_from_file_location(nombre, AQUI / fichero)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


K114 = _modulo("k114", "K114-raton-libro.py")
K113, K111 = K114.K113, K114.K111


def ms(iso: str) -> int:
    return int(datetime.fromisoformat(iso.replace("Z", "+00:00")).timestamp() * 1000)


def hhmmss(t: int) -> str:
    return datetime.fromtimestamp(t / 1000, UTC).strftime("%H:%M:%S")


def jsnum(x: float) -> str:
    return str(int(x)) if x == int(x) and abs(x) < 1e21 else repr(x)


def usd_txt(v: float) -> str:
    return f"{v / 1e6:.2f} M" if v >= 1e6 else f"{v / 1e3:.1f} k" if v >= 1e3 else f"{v:.0f}"


def radio(usd: float) -> float:
    return min(18.0, max(3.0, 3 * math.sqrt(max(0.0, usd) / 1e4)))


VENUE = {"binance": "binance_usdm", "bybit": "bybit_linear"}


def eventos(s: dict) -> list[dict]:
    out = []
    for e in (s or {}).get("eventos", []):
        try:
            ej = float(e.get("ejecucion")) if e.get("ejecucion") is not None else None
        except (TypeError, ValueError):
            ej = None
        ej = ej if ej is not None and math.isfinite(ej) and ej > 0 else None
        imp = e.get("ejecucion_impresion") or {}
        out.append({"ts": e["ts"], "t": ms(e["ts"]), "exchange": e["exchange"], "lado": e["lado"], "p": float(e["precio"]),
                    "usd": float(e["usd"]), "ejecucion": ej, "ej_txt": e.get("ejecucion"),
                    "fuente": e.get("ejecucion_fuente") if ej is not None else "sin_dato",
                    "venue": imp.get("venue") if ej is not None else None, "imp": imp,
                    "trae_fuente": "ejecucion_fuente" in e})
    return out


def ejec_txt(e: dict) -> str:
    if e["ejecucion"] is None:
        return f"ejecución: sin dato · orden a {jsnum(e['p'])}"
    f = f"ap de {e['exchange']}" if e["fuente"] == "ap" else "cinta" + (f" de {e['venue']}" if e["venue"] else "")
    return f"ejecución {jsnum(e['ejecucion'])} ({f}) · orden a {jsnum(e['p'])}"


def sin_dato(s: dict, a: int, b: int) -> list[dict]:
    out = []
    dd = ms(s["desde_dato"]) if s.get("desde_dato") else None
    if dd is not None and dd > a:
        out.append({"desde": a, "hasta": min(dd, b), "motivo": f"antes de la retención ({s['retencion_h']} h): sin dato"})
    if s.get("truncada"):
        ev = s.get("eventos") or []
        out.append({"desde": max(dd, a) if dd is not None else a, "hasta": ms(ev[0]["ts"]) if ev else b,
                    "motivo": "la ruta cortó por su tope de eventos: lo de antes no está"})
    if s.get("huecos_truncados"):  # PAG-1: puede haber otros que la ruta no trae
        out.append({"desde": a, "hasta": b, "motivo": "la ruta cortó su lista de huecos"})
    for h in s.get("huecos") or []:
        if h["estado"] != "recovered":
            out.append({"desde": max(ms(h["desde"]), a), "hasta": min(ms(h["hasta"]), b),
                        "motivo": f"hueco de {h['exchange']} ({h['estado']}): sin dato"})
    return [x for x in out if x["hasta"] > x["desde"]]


def cascadas(ev: list[dict], n: int, s: float) -> list[dict]:
    """M8: una liquidacion cierra cascada si hay >= n del mismo lado en [t - s, t] (las de su mismo t cuentan);
    el episodio va de la primera a la ultima de esas ventanas, y dos ventanas que comparten una liquidacion son uno."""
    out = []
    for lado in ("long", "short"):
        a = sorted((e for e in ev if e["lado"] == lado), key=lambda e: (e["t"], e["usd"]))
        ventanas = []
        for i, e in enumerate(a):
            hi = max(j for j in range(i, len(a)) if a[j]["t"] == e["t"])
            lo = min(j for j in range(hi + 1) if a[j]["t"] >= e["t"] - s * 1000)
            if hi - lo + 1 >= n:
                ventanas.append((lo, hi))
        cur = None
        for lo, hi in ventanas:
            if cur and lo <= cur[1]:
                cur[1] = max(cur[1], hi)
            else:
                cur and out.append(cur)
                cur = [lo, hi]
        cur and out.append(cur)
        out[:] = [x if isinstance(x, dict) else {"lado": lado, "desde": a[x[0]]["t"], "hasta": a[x[1]]["t"],
                                                  "n": x[1] - x[0] + 1, "usd": sum(e["usd"] for e in a[x[0]:x[1] + 1])}
                  for x in out]
    return sorted(out, key=lambda c: (c["desde"], c["lado"]))


def texto_cascada(c: dict) -> str:
    q = "de largos (venta forzada)" if c["lado"] == "long" else "de cortos (compra forzada)"
    return f"cascada {q} · {hhmmss(c['desde'])}–{hhmmss(c['hasta'])}Z · {c['n']} liq · {usd_txt(c['usd'])} USD"


def ficha(pint: list[dict], sin: list[dict], cas: list[dict], t0: int, t1: int) -> list[str]:
    # las pintadas y despues las sin precio del tramo, por ts (orden estable: a igual ts, la pintada primero)
    en = sorted([e for e in pint if t0 <= e["t"] < t1 and e["ejecucion"] is not None]
                + [e for e in pint if t0 <= e["t"] < t1 and e["ejecucion"] is None], key=lambda e: e["t"])
    s = [x for x in sin if x["desde"] < t1 and x["hasta"] > t0]
    lado = {"long": "largo liquidado (venta forzada)", "short": "corto liquidado (compra forzada)"}
    out = [f"liq {e['ts'][11:19]}Z · {e['exchange']} · {lado.get(e['lado'], lado['short'])} · {ejec_txt(e)} · "
           f"{usd_txt(e['usd'])} USD" for e in en[:4]]
    if len(en) > 4:
        out.append(f"liq: y {len(en) - 4} más")
    if not en and not s:
        out.append(f"liq ≥ {usd_txt(UMBRAL)} USD: ninguna")
    out += [f"liq SIN DATO: {x['motivo']}" for x in s]
    return out + [texto_cascada(c) for c in cas if c["desde"] < t1 and c["hasta"] >= t0]


LEE = r"""(() => { const flujo = !!window.FLUJO_PINTADO; const cv = document.getElementById(flujo ? 'lienzo' : 'mapa');
  const r = cv.getBoundingClientRect(); const g = flujo ? FLUJO_PINTADO : (window.LIBRO_PINTADO || {}).mapa || {};
  const pal = flujo ? {long: JSON.stringify(COLOR.venta), short: JSON.stringify(COLOR.compra)}
                    : {long: JSON.stringify(MAPA_COLOR.venta), short: JSON.stringify(MAPA_COLOR.compra)};
  const col = (x) => JSON.stringify(x);
  return {flujo, r: [r.left, r.top], pal, regla: window.LIQ_REGLA || null,
          pint: (window.LIQ_PINTADAS || null) && LIQ_PINTADAS.map((e) => Object.assign({}, e, {color: col(e.color)})),
          cas: window.LIQ_CASCADAS === undefined ? 'indefinido' : window.LIQ_CASCADAS,
          sinp: window.LIQ_SIN_PRECIO === undefined ? 'indefinido' : window.LIQ_SIN_PRECIO,
          escala: flujo ? g.escala : null, W: g.ancho, fin: g.fin, ver: g.ver, ejep: flujo ? LZ.EJE_P : null, velas: flujo ? (g.velas || []).map((v) => [v.ts, v.x0, v.ancho]) : null,
          eje: flujo ? null : g.eje, paso: flujo ? null : g.paso, cada: flujo ? null : g.cada,
          columnas: flujo ? null : (g.columnas || []).map((c) => [c.ts, c.x0, c.x1])}; })()"""
FICHA_F = "(() => { const f = window.FLUJO_FICHA || {}; return {vela: f.vela || null, lineas: f.lineas || []}; })()"
FICHA_L = ("(() => { const c = window.LIBRO_CRUZ; return c ? {ts: c.ficha.ts, lineas: c.ficha.lineas.filter((x) => x[0] "
           "=== 'liq').map((x) => x[1])} : null; })()")


def trae_url(url: str, cab: dict) -> tuple[int, bytes]:
    ctx = ssl.create_default_context()
    ctx.check_hostname, ctx.verify_mode = False, ssl.CERT_NONE  # el certificado de 140 es propio
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers=cab), timeout=60, context=ctx) as r:
            return r.status, r.read()
    except urllib.error.HTTPError as e:
        return e.code, b""


def pedidas_api(v) -> list[str]:
    return [e["params"]["request"]["url"] for e in v.s.eventos if e.get("method") == "Network.requestWillBeSent"
            and "/api/" in e["params"]["request"]["url"]]


def a_px(J, b: str, pref: str, g: dict) -> tuple:
    """-> (x(t), y(p), [(t0, t1, x, y) celdas candidatas]) en coordenadas del lienzo."""
    if g["flujo"]:
        e, vs = g["escala"], g["velas"]
        if not e or len(vs) < 3:
            J.mal(b, pref, f"sin eje de /flujo (escala {bool(e)}, {len(vs)} velas)")
            return None
        # la geometria de flujo-dibujo.js geo(): bs = (W - EJE_P) / ver y x(i) = ancho - (fin - i + 0.5) bs, con la
        # primera vela pintada en i0 = max(0, ceil(fin - ver + 0.5)); la liquidacion va a x(i) - bs/2 + fraccion bs
        ancho = g["W"] - g["ejep"]
        bs = ancho / g["ver"]
        i0 = max(0, math.ceil(g["fin"] - g["ver"] + 0.5))
        m0 = ms(vs[0][0])
        mm = ms(vs[1][0]) - m0

        def x(t):
            return ancho - (g["fin"] + 1 - i0) * bs + (t - m0) / mm * bs

        def y(p):
            return e["arriba"] + (e["hi"] - p) / (e["hi"] - e["lo"]) * (e["abajo"] - e["arriba"])
        celdas = [(ms(v[0]), ms(v[0]) + mm, v[1] + v[2] / 2, (e["arriba"] + e["abajo"]) / 2) for v in vs]
        return x, y, celdas, 1.5
    eje, cs = g["eje"], g["columnas"]
    if not eje or len(cs) < 2:
        J.mal(b, pref, "sin eje de /libro")
        return None
    bs, fh, paso, cada = eje["columna"], eje["fila"], float(g["paso"]), g["cada"] * 1000

    def x(t):
        return cs[0][1] + (t - ms(cs[0][0])) / cada * bs

    def y(p):
        return (eje["hi"] + 1 - p / paso) * fh
    # remate 1: la celda de /libro es la COLUMNA [ts_j, ts_j + cada), no su minuto
    celdas = [(ms(c[0]), ms(c[0]) + cada, (c[1] + c[2]) / 2, eje["alto"] / 2) for c in cs]
    return x, y, celdas, 1.5


async def mira(J, pagina: str, vista: str, base_db: str) -> dict:
    pref = pagina
    res: dict = {}
    cab = (K113.cabecera() if not FLUJO else {}) if pagina == "/flujo" else (K111.cabecera() if not LIBRO else {})

    async def recorrido(v, out):
        g = await v.evalua(LEE)
        res["g"] = g
        urls = [u for u in pedidas_api(v) if "/api/orderflow/indicadores" in u]
        if not urls:
            J.mal("P", pref, "la pagina no pidio /api/orderflow/indicadores")
            return
        u = urllib.parse.urlparse(urls[-1])
        st, cuerpo = trae_url(urls[-1], cab)
        if st != 200:
            J.mal("P", pref, f"la ruta contesto HTTP {st}")
            return
        d = json.loads(cuerpo)
        res["d"] = d
        s = d.get("sueltas") or {}
        ev = eventos(s)
        esp = [e for e in ev if e["usd"] >= UMBRAL]
        pint = g["pint"] or []
        # (T)
        if (s.get("retencion_h") or 0) < 720:
            J.mal("T", pref, f"la ruta retiene {s.get('retencion_h')} h (< 720): las liquidaciones viejas no llegan")
        if base_db:
            q = urllib.parse.parse_qs(u.query)
            r = subprocess.run(["psql", base_db, "-XAtc", "SELECT count(*) FROM liquidations_realtime WHERE symbol = "
                                f"'{d.get('simbolo_coinalyze')}' AND ts >= '{q['desde'][0]}' AND ts < '{q['hasta'][0]}'"],
                               capture_output=True, text=True, timeout=60)
            n_db = r.stdout.strip()
            if not s.get("truncada") and n_db != str(len(ev)):
                J.mal("T", pref, f"la tabla tiene {n_db} liquidaciones en la ventana y la ruta sirve {len(ev)}")
            if s.get("truncada") and s.get("eventos"):
                # al cortar, la ruta se queda con las MAS RECIENTES (U-04): nada de la tabla despues de su ultimo evento
                ult = s["eventos"][-1]["ts"]
                r = subprocess.run(["psql", base_db, "-XAtc", "SELECT count(*) FROM liquidations_realtime WHERE symbol = "
                                    f"'{d.get('simbolo_coinalyze')}' AND ts >= '{ult}'::timestamptz + interval '1 ms' "
                                    f"AND ts < '{q['hasta'][0]}'"], capture_output=True, text=True, timeout=60)
                if r.stdout.strip() != "0":
                    J.mal("T", pref, f"la ruta corto y faltan {r.stdout.strip()} liquidaciones despues de {ult}")
        # (P)
        if (g["regla"] or {}).get("umbral_usd") != UMBRAL:
            J.mal("P", pref, f"LIQ_REGLA.umbral_usd = {(g['regla'] or {}).get('umbral_usd')}, no {UMBRAL:g}")
        clave = lambda e: (e["ts"], e["exchange"], e["lado"], round(float(e["p"]), 8),  # noqa: E731
                           None if e["ejecucion"] is None else round(float(e["ejecucion"]), 8), e["fuente"],
                           round(float(e["usd"]), 6))
        con, sinp = [e for e in esp if e["ejecucion"] is not None], [e for e in esp if e["ejecucion"] is None]
        a, b = [clave(e) for e in pint], [clave(e) for e in con]
        if a != b:
            sa, sb = set(a), set(b)
            J.mal("P", pref, f"pintadas {len(a)} contra {len(b)} de la ruta >= {UMBRAL:g} con ejecucion: de mas "
                             f"{sorted(sa - sb, key=str)[:2]} · faltan {sorted(sb - sa, key=str)[:2]}")
        gs = g.get("sinp")
        if not isinstance(gs, list):
            J.mal("P", pref, f"LIQ_SIN_PRECIO = {str(gs)[:60]}")
        elif [clave(e) for e in gs] != [clave(e) for e in sinp]:
            J.mal("P", pref, f"LIQ_SIN_PRECIO {len(gs)} contra {len(sinp)} de la ruta >= {UMBRAL:g} sin ejecucion")
        res["fuentes"] = {k: sum(1 for e in esp if e["fuente"] == k) for k in ("ap", "cinta", "sin_dato")}
        # (E)
        juzga_ejecucion(J, pref, esp, base_db)
        # (X)
        px = a_px(J, "X", pref, g)
        if px:
            fx, fy, celdas, tol = px
            malas = []
            for e in pint:
                t, p, u_ = ms(e["ts"]), float(e["ejecucion"]), float(e["usd"])
                if e["x"] is None or e["y"] is None:
                    malas.append(f"{e['ts']} {e['lado']} {p:g}: x {e['x']} y {e['y']} sin posicion")
                    continue
                dx, dy = abs(e["x"] - fx(t)), abs(e["y"] - fy(p))
                if dx > tol or dy > tol:
                    malas.append(f"{e['ts']} {e['lado']} {p:g}: x {e['x']} (regla {fx(t):.1f}) y {e['y']} (regla {fy(p):.1f})")
                if abs(e["r"] - radio(u_)) > 0.011:
                    malas.append(f"{e['ts']} {u_:g} USD: radio {e['r']}, la regla da {radio(u_):.2f}")
                if e.get("color") != g["pal"].get(e["lado"]):
                    malas.append(f"{e['ts']} {e['lado']}: color {e.get('color')}, el de su lado es {g['pal'].get(e['lado'])}")
            if malas:
                J.mal("X", pref, f"{len(malas)} de {len(pint)} pintadas fuera de la regla · {malas[0]}")
            res["dibujadas"] = sum(1 for e in pint if e.get("dibujada"))
        # (C)
        c = s.get("cascada") or {}
        txt = (REPO / "app" / "anatomia.py").read_text()
        mm = re.search(r"^CASCADA_N, CASCADA_S = (\d+), ([\d.]+)", txt, re.M)
        if not mm or (c.get("n"), c.get("s")) != (int(mm.group(1)), float(mm.group(2))):
            J.mal("C", pref, f"la ruta dice n={c.get('n')} s={c.get('s')} y app/anatomia.py {mm.groups() if mm else None}")
        cas = cascadas(ev, int(c.get("n") or 5), float(c.get("s") or 60))
        res["cascadas"] = len(cas)
        got = g["cas"]
        if not isinstance(got, list):
            J.mal("C", pref, f"LIQ_CASCADAS = {str(got)[:60]}")
        else:
            ka = [(x["lado"], ms(x["desde"]), ms(x["hasta"]), x["n"], round(x["usd"], 2)) for x in got]
            kb = [(x["lado"], x["desde"], x["hasta"], x["n"], round(x["usd"], 2)) for x in cas]
            if ka != kb:
                J.mal("C", pref, f"cascadas pintadas {len(ka)} contra {len(kb)} de la regla: de mas "
                                 f"{[texto_cascada(dict(zip(('lado', 'desde', 'hasta', 'n', 'usd'), k, strict=True))) for k in ka if k not in kb][:1]} · "
                                 f"faltan {[texto_cascada(x) for x in cas if (x['lado'], x['desde'], x['hasta'], x['n'], round(x['usd'], 2)) not in ka][:1]}")
        # (F)
        if px:
            sin = sin_dato(s, ms(d["desde"]), ms(d["hasta"]))
            cuenta = lambda c_: sum(1 for e in esp if c_[0] <= e["t"] < c_[1])  # noqa: E731
            vis = [c_ for c_ in celdas if 4 < c_[2] < (g["eje"] or {}).get("ancho", 1e9) - 4]
            fuera = lambda c_: cuenta((c_[0] // 60000 * 60000, c_[0] // 60000 * 60000 + 60000)) - cuenta(c_)  # noqa: E731
            otra = max(vis, key=fuera, default=None)
            elegir = [max(vis, key=cuenta, default=None),
                      next((c_ for c_ in vis if any(x["desde"] < c_[1] and x["hasta"] > c_[0] and "hueco" in x["motivo"]
                                                    for x in sin)), None),
                      next((c_ for c_ in vis if cuenta(c_) == 1), None),
                      next((c_ for c_ in vis if cuenta(c_) == 0 and not any(x["desde"] < c_[1] and x["hasta"] > c_[0]
                                                                             for x in sin)), None),
                      otra if otra and fuera(otra) > 0 else None]
            vistas_f = []
            for c_ in dict.fromkeys(x for x in elegir if x):
                await v.mueve(g["r"][0] + c_[2], g["r"][1] + c_[3])
                await v.s.drena(0.3)
                f = await v.evalua(FICHA_F if g["flujo"] else FICHA_L)
                if not f:
                    J.mal("F", pref, f"la ficha no se abrio en {hhmmss(c_[0])}Z")
                    continue
                if g["flujo"]:
                    t0 = ms(f["vela"]) if f["vela"] else None
                    lin = [x for x in f["lineas"] if x.startswith("liq") or x.startswith("cascada")]
                    t1 = t0 + (c_[1] - c_[0]) if t0 is not None else None
                else:
                    t0 = ms(f["ts"])
                    lin, t1 = f["lineas"], t0 + g["cada"] * 1000
                if t0 != c_[0]:
                    J.mal("F", pref, f"apunte a la celda de {hhmmss(c_[0])}Z y la ficha es de {hhmmss(t0) if t0 else None}Z")
                    continue
                e_ = ficha(esp, sin, cas, t0, t1)
                vistas_f.append(f"{hhmmss(t0)}Z:{cuenta(c_)}")
                if lin != e_:
                    J.mal("F", pref, f"la ficha de {hhmmss(t0)}Z dice {lin[:3]} y la regla {e_[:3]}")
            res["fichas"] = vistas_f
        # (R)
        antes = len(pedidas_api(v))
        g0 = await v.evalua(LEE)
        for k in range(12):
            await v.mueve(g["r"][0] + 40 + k * 37, g["r"][1] + 60 + (k % 4) * 45)
        await v.s.drena(0.6)
        g1 = await v.evalua(LEE)
        geo = lambda h: (json.dumps([[e["ts"], e["x"], e["y"], e["r"]] for e in h["pint"] or []]), json.dumps(h["cas"]))  # noqa: E731
        if geo(g0) != geo(g1):
            J.mal("R", pref, "12 movimientos del raton cambiaron LIQ_PINTADAS o LIQ_CASCADAS")
        nuevas = pedidas_api(v)[antes:]
        if nuevas:
            J.mal("R", pref, f"12 movimientos del raton pidieron {len(nuevas)} a /api: {nuevas[0][:120]}")

    if pagina == "/flujo":
        out = await K113.abre(K102, vista, 1920, 1080, cab, recorrido)
    else:
        out = await K114.abre(K102, vista, 1920, 1080, cab, False, recorrido)
    if not out.get("listo"):
        J.mal("P", pref, f"la pagina {pagina}{vista} no llego a pintarse")
    for x in out.get("excepciones", [])[:1]:
        J.mal("P", pref, f"excepcion en la pagina: {x[:200]}")
    return res


def juzga_ejecucion(J, pref: str, esp: list[dict], base_db: str) -> None:
    if esp and not any(e["trae_fuente"] for e in esp):
        J.mal("E", pref, f"la ruta no trae ejecucion_fuente en ninguna de sus {len(esp)} liquidaciones >= {UMBRAL:g}")
        return
    malas = []
    for e in esp:
        im = e["imp"]
        if e["fuente"] == "ap" and e["exchange"] != "binance":
            malas.append(f"{e['ts']} {e['exchange']}: fuente ap fuera de binance")
        if e["fuente"] != "cinta":
            continue
        dt = abs(ms(im["ts"]) - e["t"]) if im.get("ts") else None
        if im.get("venue") != VENUE.get(e["exchange"]) or im.get("compra") is not (e["lado"] == "short") or dt is None \
                or dt > 1000:
            malas.append(f"{e['ts']} {e['exchange']} {e['lado']}: impresion {im.get('venue')} compra={im.get('compra')} "
                         f"a {dt} ms (la regla: {VENUE.get(e['exchange'])} compra={e['lado'] == 'short'} a <= 1000 ms)")
    cin = [e for e in esp if e["fuente"] == "cinta" and e["imp"].get("ts")]
    if base_db and cin:
        vals = ",".join(f"('{e['imp']['ts']}'::timestamptz, '{e['imp'].get('venue')}', "
                        f"{str(bool(e['imp'].get('compra'))).lower()}, '{e['ej_txt']}'::numeric)" for e in cin)
        r = subprocess.run(["psql", base_db, "-XAtc", f"SELECT count(*) FROM (VALUES {vals}) v(ts, venue, compra, precio) "
                            "WHERE NOT EXISTS (SELECT 1 FROM orderflow_cinta k WHERE k.ts = v.ts AND k.venue = v.venue "
                            "AND k.compra = v.compra AND k.precio = v.precio)"], capture_output=True, text=True, timeout=60)
        if r.stdout.strip() != "0":
            malas.append(f"{r.stdout.strip() or r.stderr.strip()[:80]} de {len(cin)} impresiones no estan en orderflow_cinta "
                         "con su venue, lado y precio")
    if malas:
        J.mal("E", pref, f"{len(malas)} de {len(esp)} liquidaciones >= {UMBRAL:g} con la ejecucion fuera de la regla · {malas[0]}")


def ejecucion_140(J) -> str:
    """(E) contra 140, solo lectura: la ruta de BTC/ETH/SOL en las ultimas 24 h. Sin ejecucion_fuente, SIN DESPLEGAR."""
    # la ruta exige desde/hasta en borde de vela del marco: al minuto daba 422 cuatro de cada cinco (auditoria del remate 1)
    n = datetime.now(UTC)
    b = n.replace(minute=n.minute - n.minute % 5, second=0, microsecond=0)
    q = lambda a: urllib.parse.urlencode({"symbol": a, "desde": (b - timedelta(hours=24)).strftime("%Y-%m-%dT%H:%M:%SZ"),  # noqa: E731
                                          "hasta": b.strftime("%Y-%m-%dT%H:%M:%SZ"), "marco": "5m"})
    cab, partes = K113.cabecera(), []
    for a in ("BTC", "ETH", "SOL"):
        st, cuerpo = K113.trae(f"/api/orderflow/indicadores?{q(a)}", cab)
        if st != 200:
            return f"140 (E) NO MEDIDO (HTTP {st} en {a})"
        esp = [e for e in eventos(json.loads(cuerpo).get("sueltas")) if e["usd"] >= UMBRAL]
        if esp and not any(e["trae_fuente"] for e in esp):
            return "140 (E) SIN DESPLEGAR (la ruta no trae ejecucion_fuente): no se juzga"
        juzga_ejecucion(J, f"140 {a}", esp, "")
        partes.append(f"{a} " + "/".join(str(sum(1 for e in esp if e["fuente"] == k)) for k in ("ap", "cinta", "sin_dato")))
    return "140 (E) ap/cinta/sin_dato >= 10 k en 24 h: " + " · ".join(partes)


def produccion(J) -> str:
    def prod(cmd: str) -> str:
        r = subprocess.run([str(PROD / "prod"), cmd], capture_output=True, text=True, timeout=60)
        return r.stdout

    cur = prod("readlink -f /opt/coinalyze/current").strip().splitlines()
    cur = cur[0] if cur else ""
    if not cur.startswith("/opt/coinalyze/releases/"):
        return f"140 NO MEDIDO (canal: {cur[:80]!r})"
    tiene = prod(f"grep -c LIQ_REALTIME_RETENTION_DAYS {cur}/app/config.py").strip().splitlines()
    if not tiene or tiene[0].strip() in ("", "0") or not tiene[0].strip().isdigit():
        return f"140 SIN DESPLEGAR (el release {cur.rsplit('/', 1)[-1][:12]} no trae LIQ_REALTIME_RETENTION_DAYS): no se juzga"
    st = prod(f"stat -c %Y {cur}").strip().splitlines()
    edad_h = (datetime.now(UTC).timestamp() - int(st[0])) / 3600 if st and st[0].isdigit() else None
    if edad_h is None or edad_h < 13:
        return f"140 desplegado hace {edad_h if edad_h is None else round(edad_h, 1)} h: aun no se juzga la retencion (>= 13 h)"
    r = subprocess.run([str(PROD / "prodsql"), "SELECT count(*), min(ts) FROM liquidations_realtime WHERE ts < now() - "
                        "interval '12 hours'"], capture_output=True, text=True, timeout=120)
    m = re.search(r"(\d+)\s*\|", r.stdout)
    if not m:
        return f"140 NO MEDIDO (prodsql: {r.stdout.strip()[:80]!r})"
    if m.group(1) == "0":
        J.mal("D", "140", f"desplegada la retencion hace {edad_h:.0f} h y no hay ninguna liquidacion de mas de 12 h")
    return f"140: {m.group(1)} liquidaciones de mas de 12 h (desplegado hace {edad_h:.0f} h)"


K102 = None


def juzga() -> int:
    global K102
    K102 = K111._modulo("k102_mesa", "K102-mesa.py")
    try:
        with contextlib.redirect_stderr(io.StringIO()):
            K102.binario_chromium()
    except SystemExit:
        print("NO MEDIDO: sin Chromium (o sin websockets) en 143 no se puede mirar la pagina")
        return 2
    ahora = datetime.now(UTC).replace(minute=0, second=0, microsecond=0) - timedelta(hours=1)
    hf = os.environ.get("K120_FLUJO_HASTA") or ahora.strftime("%Y-%m-%dT%H:%M:%SZ")
    hl = os.environ.get("K120_LIBRO_HASTA") or ahora.strftime("%Y-%m-%dT%H:%M:%SZ")
    vistas = [("/flujo", f"#BTC/1m/perp/hasta={hf}/ind=delta,cvd,grandes,liqp,cinta", os.environ.get("K120_FLUJO_DB", "")),
              ("/libro", f"#BTC/perp/hasta={hl}/liq=1", os.environ.get("K120_LIBRO_DB", ""))]
    sujeto = f"el ARBOL en {FLUJO} y {LIBRO}" if FLUJO and LIBRO else "PRODUCCION"
    J = K113.Juez()
    J.malos.update({"X": [], "D": [], "E": []})
    notas = []
    try:
        if not (FLUJO and LIBRO):
            st, _ = K113.trae("/static/flujo/flujo-liq.js", K113.cabecera())
            if st != 200:
                notas.append(f"paginas SIN DESPLEGAR (/static/flujo/flujo-liq.js HTTP {st}): no se juzgan")
                vistas = []
            elif b"parteLiq" not in _:
                notas.append("paginas SIN DESPLEGAR el remate 1 (flujo-liq.js sin parteLiq): no se juzgan")
                vistas = []
        for pagina, vista, db in vistas:
            r = asyncio.run(mira(J, pagina, vista, db))
            notas.append(f"{pagina}: {len((r.get('g') or {}).get('pint') or [])} pintadas ({r.get('dibujadas')} a la vista), "
                         f"{r.get('cascadas')} cascadas, fichas {r.get('fichas')}, fuentes {r.get('fuentes')}")
        if os.environ.get("K120_SIN_PROD") != "1":
            notas.append(produccion(J))
            notas.append(ejecucion_140(J))
    except (K113.Canal, K111.Canal, K102.SystemExit2, OSError, subprocess.TimeoutExpired) as exc:
        print(f"NO MEDIDO (CANAL): {str(exc)[:200]} · sujeto: {sujeto}")
        return 2
    malos = [(b, m) for b in "PXFCRTED" for m in J.malos.get(b, [])]
    cab = f"K120 las liquidaciones en el precio · sujeto: {sujeto} · " + " · ".join(notas)
    # no condenar no es dar VERDE: sin ninguna pagina mirada ni la retencion de 140 contada, no se midio nada
    if not malos and not vistas and not any(n.startswith("140: ") for n in notas):
        print("NO MEDIDO  " + cab)
        return 2
    print(("ROJO  " if malos else "VERDE  ") + cab)
    for b, m in malos[:40]:
        print(f"  ROJO ({b}) {m[:400]}")
    return 1 if malos else 0


if __name__ == "__main__":
    sys.exit(juzga() if sys.argv[1:] == ["juzga"] else 2)
