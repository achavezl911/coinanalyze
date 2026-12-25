"""ESTRUCTURA R1: los avisos deterministas del bridge de Telegram (coinalyze-ai-bridge en 140, fuera del repo), en el bot.

El bridge, en SEND_MODE=alert_only, manda cada ANALYSIS_INTERVAL_SECONDS «ESTRUCTURA / LIQUIDACIONES (<ts>)» con tres
clases de linea (su analyzer.py del 11-26, copia en x1-tmp/ref-bridge):
  giro de estructura    structure_horizons.<h>.bias pasa de alcista a bajista o al reves (solo patrones decisivos)
  liquidaciones masivas liq_burst.total >= max(LIQ_BURST_FLOOR_USD, LIQ_BURST_MULT x baseline_5m), una por activo
                        cada MIN_SEND_INTERVAL_SECONDS (en el bot, por activo y LADO y nunca antes de que se renueve
                        entera la ventana de la suma: AV-LIQ R5, `pendientes`)
  flujo pasivo          passive_flow.horizons.<1h|4h|8h>.reading pasa a reacumulacion/redistribucion silenciosa con
                        confianza alta o media
de /api/ai/context/bundle (o /api/ai/context con un solo simbolo), perfil default. Aqui va lo MISMO, con los mismos
nombres de variable, los mismos valores por defecto y el mismo texto, byte a byte (tests/test_bot_estructura.py lo
compara con el bridge), salvo el pie (PIE, ESTRUCTURA R3) y las palabras de AVISOS R1 (H3, abajo). La anti-repeticion es la suya: la estructura se apunta solo cuando no hay aviso o cuando el aviso
se entrego; el flujo pasivo se apunta al calcular; la rafaga de liquidaciones, cuando se entrego.

Lo que NO se trae: la divergencia CVD (detect_cvd_divergence_alerts) y build_alert_text. En alert_only el bridge la
calcula y la mete en local_alerts, pero el mensaje que manda (build_structural_alert) no la lee: nunca llego al dueno.

AVISOS R1 (Fable v6, H3; Fable I18: ninguna senal da direccion): las palabras del bridge que anunciaban adonde va el
precio (giro ALCISTA/BAJISTA con flechas, cascada BAJISTA, squeeze ALCISTA, REACUMULACION/REDISTRIBUCION) y el icono de la
cabecera se cambian por el hecho medido. La decision de enviar y la anti-repeticion no cambian: la prueba de equivalencia
compara el texto con el dorado del bridge mas su tabla de sustituciones (tests/test_bot_estructura.py, SUSTITUCIONES).

Funciones puras: el estado es un dict serializable {"kv", "t", "avisos"} que el bot guarda en bot_estado.
"""

from __future__ import annotations

import hashlib
import json
import math
import re
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

MODOS = ("apagado", "sombra", "enviar")
RUTA_LIQ = "/api/ai/context/liq-burst"
SIMBOLOS = ["BTCUSDT_PERP.A", "ETHUSDT_PERP.A", "SOLUSDT_PERP.A"]  # config.py:148 del bridge
# ESTRUCTURA R3: el pie del bridge remitia a dos ordenes suyas que el bot no tiene. El bot contesta preguntas libres
# (AYUDA, servicio.py): el detalle se le pide asi. Es lo unico en que el texto difiere del bridge.
PIE = "Detalle: preguntame por el activo (por ejemplo, como esta BTC)."

_DECISIVO = {"alcista", "bajista"}
# el hecho detras de cada valor del sobre: bias alcista/bajista = patron HH_HL/LH_LL (app/setups.py:1265); la lectura del
# flujo pasivo = ventas/compras agresivas absorbidas con el CVD de contado opuesto (app/scalp_logic.py, _classify_passive)
_GIRO = {"alcista": "pasa a maximos y minimos mas altos", "bajista": "pasa a maximos y minimos mas bajos"}
_PASIVO = {"reacumulacion_silenciosa": "ventas agresivas absorbidas y contado comprando",
           "redistribucion_silenciosa": "compras agresivas absorbidas y contado vendiendo"}

LADOS = ("largos", "cortos")
PAUSAS = (15.0, 30.0, 60.0, 120.0)  # s tras cada envio que Telegram no recibio (AV-LIQ R5)
# La vuelta que toca a los 300 s cae unos ms antes o despues de la marca. Sin holgura se salta a la de 315 s, y lo liquidado en los
# 15 s que siguen a un aviso queda fuera de la ventana sin avisarse nunca.
HOLGURA = 0.5
VENTANA = "5m"  # la de la suma cuando la fila no la dice (liq_burst.window, app/scalp_logic.py liquidation_burst)


def segundos(ventana: Any) -> float | None:
    """«5m» -> 300.0; lo que no se entiende, None (nunca 0: un silencio de 0 s repetiria la rafaga en cada lectura)."""
    m = re.fullmatch(r"([1-9]\d{0,4})([smh])", ventana) if isinstance(ventana, str) else None
    return float(m[1]) * {"s": 1, "m": 60, "h": 3600}[m[2]] if m else None


@dataclass
class Umbrales:
    modo: str = "sombra"
    simbolos: list = field(default_factory=lambda: list(SIMBOLOS))
    bps: int = 10
    piso: float = 2_000_000.0
    mult: float = 4.0
    enfriamiento: float = segundos(VENTANA)  # solo puede ALARGAR el silencio: el minimo es la ventana de cada suma
    intervalo: float = 300.0
    intervalo_liq: float = 15.0

    @classmethod
    def desde(cls, e: dict) -> tuple[Umbrales, list[str]]:
        """Las variables del bridge (config.py:195-206), que llegan por el mismo EnvironmentFile; un valor que no se
        entiende se queda en el de serie y se dice."""
        u, avisos = cls(), []
        modo = (e.get("BOT_ESTRUCTURA") or "sombra").strip().lower()
        if modo not in MODOS:
            avisos.append(f"BOT_ESTRUCTURA={modo[:20]!r} no es apagado|sombra|enviar: va en sombra")
            modo = "sombra"
        u.modo = modo
        raw = (e.get("SYMBOLS") or "").strip()
        if raw:
            try:  # config.py:46 _list_env: JSON o separado por comas
                v = json.loads(raw) if raw.startswith("[") else raw.split(",")
                u.simbolos = [str(x).strip() for x in v if str(x).strip()] or u.simbolos
            except ValueError:
                avisos.append("SYMBOLS no se entiende: van los de serie")
        for nombre, atr, tipo in (("LIQUIDATION_BUCKET_BPS", "bps", int), ("LIQ_BURST_FLOOR_USD", "piso", float),
                                  ("LIQ_BURST_MULT", "mult", float), ("MIN_SEND_INTERVAL_SECONDS", "enfriamiento", float),
                                  ("ANALYSIS_INTERVAL_SECONDS", "intervalo", float),
                                  ("LIQ_BURST_INTERVAL_SECONDS", "intervalo_liq", float)):
            if e.get(nombre) not in (None, ""):
                try:
                    valor = tipo(e[nombre])
                    if atr == "intervalo_liq" and not math.isfinite(valor):
                        raise ValueError
                    setattr(u, atr, valor)
                except ValueError:
                    avisos.append(f"{nombre} no es un numero: va {getattr(u, atr)}")
        u.intervalo = max(u.intervalo, 60.0)
        u.intervalo_liq = max(u.intervalo_liq, 5.0)  # como mucho 12 lecturas por minuto
        return u, avisos


def ruta(u: Umbrales) -> str:
    """analyzer.py:577-599: con un simbolo, su contexto; con varios, el bundle. Perfil default (scheduler.py:151)."""
    if len(u.simbolos) == 1:
        return f"/api/ai/context?symbol={u.simbolos[0]}&profile=default&bucket_bps={u.bps}"
    return f"/api/ai/context/bundle?symbols={','.join(u.simbolos)}&profile=default&bucket_bps={u.bps}"


def ruta_liquidaciones(u: Umbrales) -> str:
    return f"{RUTA_LIQ}?symbols={','.join(u.simbolos)}"


def paquete(carga: dict, u: Umbrales, *, solo_liq: bool = False) -> tuple[str, list[dict]]:
    """(generated_at, filas) como las arma collect_payload: con un simbolo la hora es la de la lectura, no la del sobre."""
    if not solo_liq and len(u.simbolos) == 1:
        return datetime.now(UTC).isoformat(), [carga]
    filas = carga.get("symbols") if isinstance(carga, dict) else None
    if not isinstance(filas, list):
        raise LookupError("el bundle no trae symbols")
    filas = [x for x in filas if isinstance(x, dict)]
    if solo_liq:  # ni siquiera una respuesta con campos de mas debe adelantar un giro o un flujo
        filas = [{"symbol": _sym(x), "liq_burst": x.get("liq_burst")} for x in filas]
    return str(carga.get("generated_at") or datetime.now(UTC).isoformat()), filas


def nuevo() -> dict:
    return {"kv": {}, "t": {}, "avisos": []}


def _px(v: Any) -> str:
    try:
        return f"{float(v):,.2f}"
    except (TypeError, ValueError):
        return "—"


def _usd(v: float) -> str:
    a = abs(v)
    for div, suf in ((1e9, "B"), (1e6, "M"), (1e3, "K")):
        if a >= div:
            return f"${v / div:.1f}{suf}"
    return f"${v:.0f}"


def _sym(item: dict) -> str:
    return str(item.get("symbol") or item.get("asset") or "")


def _regla(item: dict) -> str | None:
    """La huella de la regla con que la ruta midio la estructura: el texto con que la declara. None si no lo dice."""
    detalle = item.get("structure_detail")
    metodo = detalle.get("state_method") if isinstance(detalle, dict) else None
    return hashlib.sha256(metodo.encode()).hexdigest()[:16] if isinstance(metodo, str) and metodo else None


def con_otra_regla(filas: list[dict], kv: dict) -> dict[str, str]:
    """PAN1-N8: los activos cuya estructura se apunto con OTRA regla, o con una que no consta. Comparar la lectura de hoy
    con aquella daria un giro que no es del mercado: esa primera lectura se apunta y no se compara."""
    reglas = {_sym(x): r for x in filas if (r := _regla(x))}
    return {simbolo: r for simbolo, r in reglas.items() if kv.get(f"regla:{simbolo}") != r}


def estructuras(filas: list[dict]) -> list[dict]:
    out = []
    for item in filas:
        hz = item.get("structure_horizons")
        if not isinstance(hz, dict):
            continue
        for h, x in hz.items():
            if isinstance(x, dict) and x.get("bias") in _DECISIVO:
                out.append({"symbol": _sym(item), "horizon": h, "group": x.get("group"), "bias": x.get("bias"),
                            "structure": x.get("structure"), "close": x.get("close")})
    return out


def rafagas(filas: list[dict], u: Umbrales) -> list[dict]:
    out = []
    vistos = set()
    for item in filas:
        lb = item.get("liq_burst")
        simbolo = _sym(item)
        if not isinstance(lb, dict) or not simbolo or simbolo in vistos:
            continue
        # LR3: con el canal sin escuchar en parte, total es null y largos y cortos son lo oido, un minimo. Si ese minimo ya
        # llega al umbral, la rafaga es cierta y se avisa como «al menos»; si no, no se sabe y se calla.
        minimo = lb.get("available") is False and lb.get("total") is None
        try:
            # en un minimo, el lado del que no se oyo nada viene null: no suma
            largos, cortos = (0.0 if minimo and lb[k] is None else float(lb[k]) for k in ("long_liq", "short_liq"))
            total = largos + cortos if minimo else float(lb["total"])
            # sin un solo cubo escuchado en 3 h no hay mediana: decide el piso solo
            base = None if lb["baseline_5m"] is None and "available" in lb else float(lb["baseline_5m"])
        except (KeyError, TypeError, ValueError, OverflowError):
            continue
        if not all(math.isfinite(x) and x >= 0 for x in (total, largos, cortos, *([] if base is None else [base]))):
            continue
        umbral = u.piso if base is None else max(u.piso, u.mult * base)
        if total <= 0 or total < umbral:
            continue
        vistos.add(simbolo)
        ventana = lb.get("window") if segundos(lb.get("window")) else VENTANA
        out.append({"symbol": simbolo, "total": total, "base": base, "largos": largos, "cortos": cortos,
                    "umbral": umbral, "ventana": ventana} | ({"minimo": True} if minimo else {}))
    return out


def pasivos(filas: list[dict]) -> list[dict]:
    out = []
    for item in filas:
        pf = item.get("passive_flow")
        if not isinstance(pf, dict):
            continue
        for h, x in (pf.get("horizons") or {}).items():
            if h not in ("1h", "4h", "8h") or not isinstance(x, dict):
                continue
            r = x.get("reading")
            if r is None:  # sin dato no es «neutral»: ni avisa ni rearma el aviso que ya se dio
                continue
            decisivo = r in _PASIVO and x.get("confidence") in ("alta", "media")
            out.append({"symbol": _sym(item), "horizon": h, "location": pf.get("location"), "confidence": x.get("confidence"),
                        "state": r if decisivo else "neutral", "label": _PASIVO.get(r)})
    return out


def linea_rafaga(r: dict) -> str:
    veces = f" · {r['total'] / r['base']:.1f}x baseline" if r["base"] else ""
    cuanto = f"{'al menos ' if r.get('minimo') else ''}{_usd(r['total'])}"
    return f"- {r['symbol']} · liquidaciones masivas {r['ventana']}: {cuanto}, {r['side']}{veces}"


def mensaje(generado: str, lineas: list[str]) -> str:
    return "\n".join([f"ESTRUCTURA / LIQUIDACIONES ({generado})", "", *lineas, "", PIE])


def construye(generado: str, filas: list[dict], est: dict, u: Umbrales, ahora: float, edad: float = 0.0,
              reservadas: Iterable[str] = ()) -> str | None:
    """build_structural_alert (analyzer.py:401): el texto, o None. Apunta YA el flujo pasivo, como el bridge."""
    kv, t, lineas = est["kv"], est["t"], []
    cambiadas = con_otra_regla(filas, kv)
    for s in estructuras(filas):
        antes = kv.get(f"struct:{s['symbol']}:{s['horizon']}")
        if antes and antes != s["bias"] and s["symbol"] not in cambiadas:
            grupo = "medio" if s["group"] == "med" else "largo"
            lineas.append(f"- {s['symbol']} · estructura {s['horizon']} ({grupo}): "
                          f"{_GIRO[s['bias']]} (patron {s['structure']}, cierre {_px(s['close'])})")
    lineas += [linea_rafaga(r) for r in pendientes(filas, u, t, ahora, edad, reservadas)]
    for p in pasivos(filas):
        k = f"passive:{p['symbol']}:{p['horizon']}"
        antes, ahora_es = kv.get(k), p["state"]
        if antes and antes != ahora_es and ahora_es != "neutral":
            lineas.append(f"- {p['symbol']} · flujo pasivo {p['horizon']}: {p['label']} (precio en {p['location']}, {p['confidence']})")
        if antes != ahora_es:
            kv[k] = str(ahora_es)
    if not lineas:
        return None
    return mensaje(generado, lineas)


def registra(filas: list[dict], est: dict) -> None:
    """record_structural_state (analyzer.py:437): la estructura de ahora es la base del siguiente giro. Si la regla cambio,
    se olvida lo apuntado con la otra, tambien en los marcos que hoy no tienen lado."""
    for simbolo, regla in con_otra_regla(filas, est["kv"]).items():
        for k in [k for k in est["kv"] if k.startswith(f"struct:{simbolo}:")]:
            del est["kv"][k]
        est["kv"][f"regla:{simbolo}"] = regla
    for s in estructuras(filas):
        est["kv"][f"struct:{s['symbol']}:{s['horizon']}"] = str(s["bias"])


def _libre(simbolo: str, lado: str, ventana: str, u: Umbrales, t: dict, ahora: float, edad: float) -> bool:
    """AV-LIQ R5: ninguna liquidacion en dos avisos del mismo activo y lado. La suma de ahora empieza una ventana antes de
    LEERSE, y se leyo como pronto hace `edad` s; la del aviso anterior acaba, como tarde, en su marca."""
    marcas = [t[k] for k in (f"liqburst:{simbolo}", f"liqburst:{simbolo}:{lado}") if k in t]
    if not marcas:
        return True
    pasado = ahora - max(marcas) + HOLGURA
    return pasado >= u.enfriamiento and pasado >= segundos(ventana) + max(edad, 0.0)


def pendientes(filas: list[dict], u: Umbrales, t: dict, ahora: float, edad: float = 0.0,
               reservadas: Iterable[str] = ()) -> list[dict]:
    """La misma elegibilidad al reservar, escribir el texto y marcar la entrega. Decide la suma de los DOS lados, como el
    bridge, y sale un aviso con el total, que calla al lado que llega solo al umbral, o a los dos si no llega ninguno
    (marca sin lado: la de las versiones anteriores, que tambien calla a los dos). Si llegan los dos, o el otro ya se
    aviso, cada lado que llega solo va aparte y con SUS liquidaciones. `reservadas`: las marcas de los avisos que esperan
    su reintento, que callan igual que una entregada hace un instante."""
    out, t = [], t | dict.fromkeys(reservadas, math.inf)
    for r in rafagas(filas, u):
        libres = [x for x in LADOS if _libre(r["symbol"], x, r["ventana"], u, t, ahora, edad)]
        solos = [x for x in LADOS if r[x] >= r["umbral"]]
        clave = f"liqburst:{r['symbol']}"
        if len(libres) == 2 and len(solos) < 2:
            mayor = "largos" if r["largos"] >= r["cortos"] else "cortos"
            out.append(r | {"side": f"sobre todo de {mayor}", "clave": f"{clave}:{solos[0]}" if solos else clave})
        else:
            out += [r | {"total": r[x], "side": f"de {x}", "clave": f"{clave}:{x}"} for x in solos if x in libres]
    return out


def marca(filas: list[dict], est: dict, u: Umbrales, ahora: float, edad: float = 0.0,
          reservadas: Iterable[str] = ()) -> dict[str, float]:
    """mark_structural_alert_sent (analyzer.py:443): solo despues de entregar el aviso."""
    registra(filas, est)
    marcas = {r["clave"]: float(ahora) for r in pendientes(filas, u, est["t"], ahora, edad, reservadas)}
    est["t"].update(marcas)
    return marcas


def aplazado(generado: str, nuevas: list[dict], ahora: float, aviso: list) -> dict:
    """AV-LIQ R5: las rafagas de un mensaje que Telegram NO recibio. Vale lo que la ventana de su suma. El giro y el flujo
    del mismo mensaje no van aqui: el giro lo recalcula la lectura siguiente del contexto, como siempre."""
    return {"generado": generado, "rafagas": nuevas, "creado": ahora, "caduca": ahora + max(segundos(r["ventana"]) for r in nuevas),
            "intentos": 0, "proximo": ahora, "aviso": aviso}


def aplaza(p: dict, ahora: float) -> None:
    """La pausa tras un intento: PAUSAS y, gastadas o si ya no caben, un ultimo intento 1 s antes de caducar."""
    p["intentos"] += 1
    ultimo = p["caduca"] - 1.0
    pausa = PAUSAS[p["intentos"] - 1] if p["intentos"] <= len(PAUSAS) else math.inf
    p["proximo"] = math.inf if ahora >= ultimo else min(ahora + pausa, ultimo)


def vivas(p: dict, t: dict) -> list[dict]:
    """Las rafagas del aplazado que nadie ha entregado. Otra instancia deja en el registro la hora de SU primer intento, que
    puede ser anterior a la de este: al aplazar no habia ninguna marca dentro de la ventana, asi que cualquiera es de otra."""
    return [r for r in p["rafagas"] if not any(t.get(k, -math.inf) > p["creado"] - segundos(r["ventana"]) + HOLGURA
                                               for k in (r["clave"], f"liqburst:{r['symbol']}"))]


def restaura(guardado: Any) -> dict | None:
    """El estado de bot_estado, si se entiende; si no, None (y se empieza de cero, como un bridge con state.db nuevo)."""
    if not isinstance(guardado, dict):
        return None
    kv, t, av = guardado.get("kv"), guardado.get("t"), guardado.get("avisos")
    if not (isinstance(kv, dict) and isinstance(t, dict)):
        return None
    return {"kv": {str(k): str(v) for k, v in kv.items()},
            "t": {str(k): float(v) for k, v in t.items() if isinstance(v, (int, float))},
            "avisos": [list(x) for x in av if isinstance(x, list) and len(x) == 2] if isinstance(av, list) else []}
