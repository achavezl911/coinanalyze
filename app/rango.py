"""Veredicto de estructura sobre una VENTANA ELEGIDA, con su ventana de control.

POR QUE EXISTE. La mesa contesta «que pasa AHORA». Alejandro pregunto «que paso ENTRE ESTOS DOS
INSTANTES» -viernes 03:30 y ahora- y no habia donde escribir esa ventana: de las once rutas
estructurales, siete toman solo `symbol` y cuatro toman un RETROCESO (`days`, `limit`), que es
«hacia atras desde ahora» y no un rango. **Cero aceptan desde/hasta.**

LOS CRITERIOS NO SE INVENTAN AQUI. Son las cinco pruebas que `app/wyckoff.py` ya usa -`cvd_spot`,
`delta_futuros`, `volumen_precio`, `progreso_precio`, `spring_upthrust`- y la regla que esta casa
aprendio y escribio en el README:255-262: un panel etiquetado «Acumulacion / distribucion»
clasificaba por el signo del DIFERENCIAL, y «una sesion con spot vendiendo salia como acumulacion
siempre que los futuros vendieran mas (36 sesiones asi solo en BTC)». La correccion fue clasificar
por el signo de **ambas patas**. Aqui se hereda esa leccion.

LO QUE ESTA CASA NO SABIA NOMBRAR, y por eso se anade una categoria. El vocabulario existente es
`compatible_con_acumulacion` / `compatible_con_distribucion` / `equilibrio_sin_ventaja`. Los tres
suponen que el papel CAMBIA DE MANOS: alguien compra lo que otro vende, y el interes abierto
AGUANTA. Cuando el interes abierto CAE con el precio, no hay traspaso: hay posiciones que se
cierran. Eso no es acumulacion ni distribucion, y forzarlo a una de las dos seria el mismo error
del README. Se nombra **`desapalancamiento`** y se defiende con su prueba: la caida de OI.

NO ES PREDICCION. Es lectura de lo que YA paso. No hay regla de entrada, ni puntuacion, ni
«probabilidad de que continue»: esta medido que la señal no anticipa, y un veredicto de rango que
insinuara direccion futura seria una afirmacion nueva sin una sola medida detras.

CADA PRUEBA DICE SU LADO Y SU CIFRA, y las que no se pueden medir NO VOTAN y se declaran. El
veredicto es legible como cuenta -«4 de 6 votan X»- y no como un numero magico: un peso que no
sale de una medida es un peso inventado.
"""

from __future__ import annotations

import math
from datetime import UTC, datetime, timedelta
from typing import Any

import asyncpg

from app.metrics import COBERTURA_MINIMA, cobertura_suficiente, segundos_cubiertos_sql
from app.oi_monedas import cambio_pct, monedas, precio_de_barra_sql
from app.presion import ESCRITO

# El tramo «ballena» de spot NO VOTA. PAN-4: aqui habia una cifra escrita a mano -«0 de 20 118 minutos», «nunca se
# alcanza»- y la misma fila ensenaba 14.2 M. Cuantos minutos lo alcanzan lo cuenta la consulta y va en la cifra.
BALLENA_NO_VOTA = (
    "solo cuenta operaciones SUELTAS de spot por encima del umbral de su activo, «whale_threshold_usd», que es muy alto "
    "para spot: un cero no dice que no hubo manos grandes, y lo que pasa sale de muy pocas operaciones. NO VOTA."
)


# EL CERO MEDIDO NO ES UN LADO, y tampoco es un hueco (L38-R). `vota` es None en los dos casos -asi el recuento de
# votantes y el del panel cuentan solo a las que votaron- y el motivo los separa: el de un cero medido empieza por
# este texto, y la prueba conserva su cifra; la que no se pudo medir lleva «N/D».
CERO_MEDIDO = "se midio y es cero exacto: "

# UN LADO SE DECLARA SI SOBRESALE (PAN-4). Con 15.6 M de largos y 15.7 M de cortos decia «se rompen los cortos» y votaba
# alcista por un 0,6 %. La regla: un lado tiene que liquidar al menos 1,1 veces lo del otro, un 10 % mas. Es la menor
# que se puede defender y no esta calibrada: por debajo, lo que un canal deja de oir unos minutos ya da la vuelta al lado.
LADO_LIQ_DECIMOS = 11  # once decimos del otro lado; en enteros, para que el borde justo no dependa de la coma flotante
SPOT_A_MEDIAS = "el spot no se oyo entero en la ventana"
SIN_LADO = "se midio y ningun lado sobresale: "


def _minutos_esperados(v: dict[str, Any]) -> int | None:
    """Los minutos enteros de la ventana por las dos bolsas de spot: contra eso se lee cuantos hay."""
    if not v.get("desde") or not v.get("hasta"):
        return None
    return 2 * _minutos(*(datetime.fromisoformat(v[k].replace("Z", "+00:00")) for k in ("desde", "hasta")))


def _sobre_minutos(v: dict[str, Any]) -> str:
    esperados = _minutos_esperados(v)
    if esperados is None:
        return f'{v["minutos_spot"]} minutos'
    faltan = max(0, esperados - v["minutos_spot"])
    return f'{v["minutos_spot"]} de {esperados} minutos de las dos bolsas' + (f", faltan {faltan}" if faltan else "")


def _oido(v: dict[str, Any]) -> str:
    """Cuanto se oyo del contado, cuando no llega a lo que se pide (V-12)."""
    return (f'de los minutos que se piden se oyeron {getattr(v, "oidos_s", 0.0) / 60:.0f} de {getattr(v, "pedidos_s", 0.0) / 60:.0f}, '
            f"y hace falta el {COBERTURA_MINIMA:.0%}: lo que falta puede cambiar el lado")


def _redondea(x: float, decimales: int) -> float:
    """Un valor que no es cero no se publica como cero: 81 000.1 -> 81 000.2 es +0.000123 %, y con tres decimales
    era un 0.0 que votaba «el precio baja». Con doce, el ruido de sumar en coma flotante (1e-17) si es cero.
    El `+ 0.0` quita el signo al -0.0."""
    return (round(x, decimales) or round(x, 12)) + 0.0


async def _escalar(conn: asyncpg.Connection, sql: str, *args) -> float | None:
    v = await conn.fetchval(sql, *args)
    return float(v) if v is not None else None


class Ventana(dict[str, Any]):
    """Lo que se sirve de una ventana, y al lado lo que solo necesitan sus pruebas: no es una clave de la respuesta."""

    minutos_ballena: int | None = None
    oidos_s: float = 0.0  # segundos en que se oyo a las dos bolsas de contado, de los que se piden
    pedidos_s: float = 0.0


def _minutos(a: datetime, b: datetime) -> int:
    """Los minutos enteros de [a, b)."""
    return max(0, int(b.timestamp() // 60) - math.ceil(a.timestamp() / 60))


async def _ventana(conn: asyncpg.Connection, symbol: str, base: str, a: datetime, b: datetime) -> Ventana:
    """Las cifras crudas de una ventana. Cada una con su DENOMINADOR: sin el, un cero puede ser
    «no paso nada» o «no habia con que mirar», y esta casa lleva doce vueltas separando eso.

    Una barra es de [a, b) solo si EMPIEZA en a o despues y TERMINA en b o antes. Con `ts < b` la
    barra de 16:00-16:05 entraba en una consulta hasta las 16:02, y la misma consulta daba otra
    estructura al llegar ese cierre (Z3-22). Los recuentos salen de la misma condicion."""
    fila = await conn.fetchrow(
        f"""
        SELECT
          (SELECT count(*) FROM ohlcv WHERE symbol=$1 AND interval='1min' AND ts>=$3 AND ts<=$4) AS velas,
          (SELECT open  FROM ohlcv WHERE symbol=$1 AND interval='1min' AND ts>=$3 AND ts<=$4 ORDER BY ts LIMIT 1) AS px_ini,
          (SELECT close FROM ohlcv WHERE symbol=$1 AND interval='1min' AND ts>=$3 AND ts<=$4 ORDER BY ts DESC LIMIT 1) AS px_fin,
          (SELECT sum(buy_vol_usd-sell_vol_usd) FROM spot_trades_agg
            WHERE symbol=$2 AND interval='1min' AND exchange<>'combined' AND ts>=$3 AND ts<=$4) AS cvd_spot,
          (SELECT count(*) FROM spot_trades_agg
            WHERE symbol=$2 AND interval='1min' AND exchange<>'combined' AND ts>=$3 AND ts<=$4) AS n_spot,
          (SELECT sum(inst_buy_usd+inst_sell_usd) FROM spot_trades_agg
            WHERE symbol=$2 AND interval='1min' AND exchange<>'combined' AND ts>=$3 AND ts<=$4) AS ballena,
          (SELECT count(*) FILTER (WHERE inst_buy_usd+inst_sell_usd > 0) FROM spot_trades_agg
            WHERE symbol=$2 AND interval='1min' AND exchange<>'combined' AND ts>=$3 AND ts<=$4) AS n_ballena,
          (SELECT {segundos_cubiertos_sql('u.oidos')}::float8 FROM (
             SELECT CASE WHEN count(*)=2 THEN min(COALESCE(covered_seconds,0)) END AS oidos FROM spot_trades_agg
             WHERE symbol=$2 AND interval='1min' AND exchange IN ('binance','bybit') AND ts>=$3 AND ts<=$4 GROUP BY ts) u) AS oidos,
          (SELECT oi_close FROM open_interest WHERE symbol=$1 AND interval='5min' AND ts>=$3 AND ts<=$5 ORDER BY ts LIMIT 1) AS oi_ini,
          (SELECT oi_close FROM open_interest WHERE symbol=$1 AND interval='5min' AND ts>=$3 AND ts<=$5 ORDER BY ts DESC LIMIT 1) AS oi_fin,
          (SELECT {precio_de_barra_sql('oi')} FROM open_interest oi WHERE oi.symbol=$1 AND oi.interval='5min' AND oi.ts>=$3 AND oi.ts<=$5 ORDER BY oi.ts LIMIT 1) AS oi_ini_px,
          (SELECT {precio_de_barra_sql('oi')} FROM open_interest oi WHERE oi.symbol=$1 AND oi.interval='5min' AND oi.ts>=$3 AND oi.ts<=$5 ORDER BY oi.ts DESC LIMIT 1) AS oi_fin_px,
          (SELECT count(*) FROM open_interest WHERE symbol=$1 AND interval='5min' AND ts>=$3 AND ts<=$5) AS n_oi,
          (SELECT avg(fr_close) FROM funding_rate WHERE symbol=$1 AND interval='5min' AND ts>=$3 AND ts<=$5) AS funding,
          (SELECT count(*) FROM funding_rate WHERE symbol=$1 AND interval='5min' AND ts>=$3 AND ts<=$5) AS n_fund,
          (SELECT sum(long_liq)  FROM liquidations WHERE symbol=$1 AND interval='5min' AND ts>=$3 AND ts<=$5) AS liq_long,
          (SELECT sum(short_liq) FROM liquidations WHERE symbol=$1 AND interval='5min' AND ts>=$3 AND ts<=$5) AS liq_short,
          (SELECT count(*) FROM liquidations WHERE symbol=$1 AND interval='5min' AND ts>=$3 AND ts<=$5) AS n_liq
        """,
        symbol, base, a, b - timedelta(minutes=1), b - timedelta(minutes=5),
    )
    d = dict(fila) if fila else {}
    def f(k):
        v = d.get(k)
        return float(v) + 0.0 if v is not None else None  # -0.0 -> 0.0
    px_i, px_f = f("px_ini"), f("px_fin")
    oi_i, oi_f = f("oi_ini"), f("oi_fin")
    # En monedas, sin el precio. Y con dos muestras (REV-1): con una, la primera es la ultima y su 0 % no mide nada.
    oi_pct = cambio_pct(monedas(oi_i, f("oi_ini_px")), monedas(oi_f, f("oi_fin_px"))) if oi_f and d["n_oi"] > 1 else None
    # CAP7-N3 · V-12: una fila corta no es un minuto entero. Se piden los minutos que ya se han podido escribir (app/presion.py)
    oidos, pedidos = f("oidos") or 0.0, 60 * _minutos(a, min(b, datetime.now(UTC) - ESCRITO + timedelta(minutes=1)))
    oido = cobertura_suficiente(oidos, pedidos)
    fuera = Ventana({
        "desde": a.isoformat().replace("+00:00", "Z"),
        "hasta": b.isoformat().replace("+00:00", "Z"),
        "horas": round((b - a).total_seconds() / 3600.0, 2),
        "velas_1min": int(d.get("velas") or 0),
        "precio_inicio": px_i, "precio_fin": px_f,
        "precio_pct": None if not (px_i and px_f) else _redondea(100.0 * (px_f / px_i - 1.0), 3),
        "cvd_spot_usd": f("cvd_spot") if oido else None, "minutos_spot": int(d.get("n_spot") or 0),
        "ballena_spot_usd": f("ballena") if oido else None,
        "oi_inicio": oi_i, "oi_fin": oi_f,
        "oi_pct": None if oi_pct is None else _redondea(oi_pct, 3),
        "muestras_oi": int(d.get("n_oi") or 0),
        # SIN *100: `fr_close` YA es un porcentaje por periodo de 8 h. Multiplicarlo daba
        # 0.276 % por 8 h = 302 % anual. La casa ya lo tenia bien en scalp_logic.py:3447,
        # que anualiza con `cur * 3 * 365` sobre el valor crudo.
        # Y el campo cambia de nombre A PROPOSITO: `_pct` a secas no dice el PERIODO, y por
        # eso se leia como «falta pasarlo a porcentaje». Ahora lo dice.
        "funding_medio_pct_8h": None if f("funding") is None else _redondea(f("funding"), 6),
        "muestras_funding": int(d.get("n_fund") or 0),
        "liq_largos_usd": f("liq_long"), "liq_cortos_usd": f("liq_short"),
        "muestras_liq": int(d.get("n_liq") or 0),
    })
    fuera.minutos_ballena = int(d["n_ballena"])  # un count(*): siempre viene
    fuera.oidos_s, fuera.pedidos_s = oidos, pedidos
    return fuera


def _prueba(clave: str, dice: str, lado: str | None, cifra: str, motivo: str = "") -> dict[str, Any]:
    return {"prueba": clave, "dice": dice, "vota": lado, "cifra": cifra, "no_vota_porque": motivo}


def _pruebas(v: dict[str, Any], c: dict[str, Any]) -> list[dict[str, Any]]:
    """Cada prueba con su lado y su cifra. `vota=None` no cuenta ni a favor ni en contra, y dice por que: o no se
    pudo medir (cifra «N/D») o se midio un cero exacto (CERO_MEDIDO, con su cifra). Un signo solo sale de un numero
    mayor o menor que cero; el cero no cae nunca en la rama de «lo demas»."""
    out: list[dict[str, Any]] = []

    # 1 · PROGRESO DEL PRECIO. Es el hecho, no una opinion.
    if v["precio_pct"] is None:
        out.append(_prueba("progreso_precio", "sin velas en la ventana", None, "N/D",
                           "no hay ohlcv 1min en el rango pedido"))
    else:
        cifra = f'{v["precio_pct"]:+.2f}% sobre {v["velas_1min"]} velas'
        if v["precio_pct"] == 0:
            out.append(_prueba("progreso_precio", "el precio acaba donde empezo", None, cifra,
                               CERO_MEDIDO + "el ultimo cierre es la primera apertura"))
        else:
            out.append(_prueba("progreso_precio",
                               "el precio sube" if v["precio_pct"] > 0 else "el precio baja",
                               "alcista" if v["precio_pct"] > 0 else "bajista", cifra))

    # 2 · CVD DE SPOT, CONTRA SU CONTROL. La leccion del README: no se clasifica por el
    # diferencial, se mira la pata de spot POR SI MISMA. Y el control importa: spot vendiendo no
    # significa lo mismo si el tramo anterior compraba que si tambien vendia.
    if v["cvd_spot_usd"] is None and v["minutos_spot"]:
        out.append(_prueba("cvd_spot", SPOT_A_MEDIAS, None, "N/D", _oido(v)))
    elif v["cvd_spot_usd"] is None or v["minutos_spot"] == 0:
        out.append(_prueba("cvd_spot", "sin minutos de spot en la ventana", None, "N/D",
                           "spot_trades_agg no tiene filas en el rango"))
    else:
        # Hay giro si los dos tramos tienen lado y es el contrario. Un control de 0, o sin dato, no «vendia».
        antes = c.get("cvd_spot_usd")
        giro = bool(antes) and (antes > 0) != (v["cvd_spot_usd"] > 0)
        cifra = f'{v["cvd_spot_usd"]/1e6:+.1f} M sobre {_sobre_minutos(v)}'
        if c.get("cvd_spot_usd") is not None:
            cifra += f' · control {c["cvd_spot_usd"]/1e6:+.1f} M'
        if v["cvd_spot_usd"] == 0:
            out.append(_prueba("cvd_spot", "el spot compra y vende lo mismo", None, cifra,
                               CERO_MEDIDO + "las compras y las ventas de los minutos guardados suman lo mismo"))
        else:
            out.append(_prueba("cvd_spot",
                               ("el spot vende, y en el tramo anterior compraba" if giro and v["cvd_spot_usd"] < 0
                                else "el spot compra, y en el tramo anterior vendia" if giro
                                else "el spot vende" if v["cvd_spot_usd"] < 0 else "el spot compra"),
                               "bajista" if v["cvd_spot_usd"] < 0 else "alcista", cifra))

    # 3 · INTERES ABIERTO. Es la prueba que distingue traspaso de cierre, y por eso su lado no es
    # alcista ni bajista: es «cambia de manos» o «se cierra».
    if v["muestras_oi"] == 1:
        # La primera y la ultima son la MISMA fila: su 0 % no es un interes abierto quieto, es una resta sin segundo
        # termino. Antes votaba «el papel cambia de manos» en toda ventana de menos de 10 minutos.
        out.append(_prueba("interes_abierto", "una sola muestra de OI", None, "N/D",
                           "hacen falta dos muestras de 5min para saber si cambio, y en el rango hay una"))
    elif v["oi_pct"] is None:
        # Un interes abierto de 0 en un extremo, o una barra sin su precio, no dan porcentaje, pero filas SI hay: no se dice lo contrario.
        out.append(_prueba("interes_abierto",
                           "sin porcentaje de OI" if v["muestras_oi"] else "sin muestras de OI", None, "N/D",
                           "hay filas de 5min, pero en un extremo el interes abierto es 0 o falta el precio" if v["muestras_oi"]
                           else "open_interest no tiene filas de 5min en el rango"))
    elif v["oi_pct"] == 0:
        out.append(_prueba("interes_abierto", "el interes abierto acaba igual que empezo", None,
                           f'{v["oi_pct"]:+.2f}% en monedas sobre {v["muestras_oi"]} muestras',
                           CERO_MEDIDO + "la primera muestra y la ultima dicen lo mismo"))
    else:
        out.append(_prueba("interes_abierto",
                           "el interes abierto cae: se cierran posiciones" if v["oi_pct"] < 0
                           else "el interes abierto sube: el papel cambia de manos",
                           "cierre" if v["oi_pct"] < 0 else "traspaso",
                           f'{v["oi_pct"]:+.2f}% en monedas sobre {v["muestras_oi"]} muestras'))

    # 4 · LIQUIDACIONES. Que lado se rompio.
    ll, ls = v.get("liq_largos_usd"), v.get("liq_cortos_usd")
    if ll is None or ls is None or v["muestras_liq"] == 0:
        out.append(_prueba("liquidaciones", "sin muestras de liquidaciones", None, "N/D",
                           "liquidations no tiene filas de 5min en el rango"))
    else:
        # EL EMPATE SE MIDIO Y NO TIENE LADO (Z3-21): con 0 = 0 decia «se rompen los cortos» y votaba
        # alcista. L38 lo dejo en un voto `empate`, que el panel sumaba entre los votantes (L38-R): ya no vota.
        motivo = ""
        if ll != ls and max(ll, ls) * 10 < min(ll, ls) * LADO_LIQ_DECIMOS:
            dice, lado = "se liquida parecido en largos y en cortos", None
            motivo = SIN_LADO + "entre largos y cortos hay menos de un 10 % de diferencia"
        elif ll > ls:
            dice, lado = "se rompen los largos", "bajista"
        elif ls > ll:
            dice, lado = "se rompen los cortos", "alcista"
        else:
            dice = "no hay liquidaciones en ningun lado" if ll == 0 else "se liquida lo mismo en largos y en cortos"
            lado, motivo = None, CERO_MEDIDO + "la diferencia entre largos y cortos"
        out.append(_prueba("liquidaciones", dice, lado,
                           f'{ll/1e6:.1f} M largos contra {ls/1e6:.1f} M cortos sobre {v["muestras_liq"]} muestras',
                           motivo))

    # 5 · FUNDING. Dice quien PAGA, que es posicionamiento y no direccion. Vota «posicionamiento»
    # y no alcista/bajista a proposito: un funding positivo con el precio cayendo significa que
    # los largos pagan Y pierden, y llamar a eso «alcista» seria leerlo al reves.
    if v["funding_medio_pct_8h"] is None:
        out.append(_prueba("funding", "sin muestras de funding", None, "N/D",
                           "funding_rate no tiene filas de 5min en el rango"))
    else:
        cifra = (f'{v["funding_medio_pct_8h"]:+.5f}% por 8 h sobre '
                 f'{v["muestras_funding"]} muestras')
        if c.get("funding_medio_pct_8h") is not None:
            cifra += f' · control {c["funding_medio_pct_8h"]:+.5f}%'
        if v["funding_medio_pct_8h"] == 0:
            out.append(_prueba("funding", "no paga ningun lado", None, cifra, CERO_MEDIDO + "la media del tramo"))
        else:
            out.append(_prueba("funding",
                               "pagan los largos" if v["funding_medio_pct_8h"] > 0 else "pagan los cortos",
                               "posicionamiento", cifra))

    # 6 · BALLENA DE SPOT. NO VOTA, y se dice por que; lo que hubo se cuenta, no se escribe a mano.
    # Sin minutos de spot la suma es NULL, y es «N/D»: antes salia «0.0 M en 0 minutos».
    ballena = v.get("ballena_spot_usd")
    con = getattr(v, "minutos_ballena", None)
    out.append(_prueba(
        "ballena_spot",
        (SPOT_A_MEDIAS if v["minutos_spot"] else "sin minutos de spot en la ventana") if ballena is None
        else "hubo operaciones de spot por encima del umbral" if ballena
        else "ninguna operacion de spot llego al umbral",
        None,
        "N/D" if ballena is None
        else f"{ballena/1e6:.1f} M en "
        + ("" if con is None else f"{con} minuto{'' if con == 1 else 's'} con alguna, de ") + _sobre_minutos(v),
        BALLENA_NO_VOTA))
    return out


# Las cuatro pruebas que el «porque» cita, con la frase de cada lado. Una prueba solo AFIRMA el
# lado que voto: si no voto, o voto el otro, la frase lo dice en vez de afirmarlo. Antes el
# «porque» era fijo -«el precio cae, el spot vende...»- aunque los dos votos bajistas fueran el
# precio y las liquidaciones: 22 de 120 ventanas de 6 h en 140 el 2026-11-22 afirmaban un voto que
# su tabla no tenia (Z-05, scripts/sonda_rango_porque.py).
_PATAS = (
    ("progreso_precio", "el precio", {"bajista": "el precio cae", "alcista": "el precio sube"}),
    ("cvd_spot", "el spot", {"bajista": "el spot vende", "alcista": "el spot compra"}),
    ("liquidaciones", "la prueba de liquidaciones",
     {"bajista": "se rompen los largos", "alcista": "se rompen los cortos"}),
    ("interes_abierto", "el interes abierto",
     {"cierre": "el interes abierto cae", "traspaso": "el interes abierto sube"}),
)


def _hechos(pruebas: list[dict[str, Any]], esperado: dict[str, str]) -> str:
    """Una frase por prueba, en orden fijo: el hecho si voto el lado esperado, «no voto» si no se
    pudo medir, «no toma lado (cero exacto)» si se midio un cero y «no acompana (vota X)» si voto el otro."""
    hecha = {p["prueba"]: p for p in pruebas}
    partes = []
    for prueba, sujeto, frases in _PATAS:
        p = hecha.get(prueba, {})
        v = p.get("vota")
        if v == esperado[prueba]:
            partes.append(frases[v])
        elif v is None and p.get("no_vota_porque", "").startswith(CERO_MEDIDO):
            partes.append(f"{sujeto} no toma lado (cero exacto)")
        elif v is None and p.get("no_vota_porque", "").startswith(SIN_LADO):
            partes.append(f"{sujeto} no toma lado (ninguno sobresale)")
        elif v is None:
            partes.append(f"{sujeto} no voto")
        else:
            partes.append(f"{sujeto} no acompana (vota {v})")
    return ", ".join(partes[:-1]) + " y " + partes[-1]


def _veredicto(pruebas: list[dict[str, Any]]) -> dict[str, Any]:
    """La cuenta, legible. Sin pesos: un peso que no sale de una medida es un peso inventado."""
    votan = [p for p in pruebas if p["vota"] is not None]
    n = len(votan)
    lados = [p["vota"] for p in votan]
    baja = lados.count("bajista")
    alta = lados.count("alcista")
    cierre = "cierre" in lados
    traspaso = "traspaso" in lados

    # LA REGLA, heredada del README:255-262: no se llama acumulacion a un tramo en el que el spot
    # vendio. Se mira la pata de spot POR SI MISMA, no el diferencial.
    spot = next((p for p in pruebas if p["prueba"] == "cvd_spot"), None)
    spot_lado = spot["vota"] if spot else None
    # El «porque» se COMPONE con los votos que hubo; la regla que elige el nombre no cambia.
    bajista = {"progreso_precio": "bajista", "cvd_spot": "bajista", "liquidaciones": "bajista"}
    alcista = {"progreso_precio": "alcista", "cvd_spot": "alcista", "liquidaciones": "alcista"}

    if cierre and baja >= 2:
        nombre = "desapalancamiento"
        porque = (_hechos(pruebas, {**bajista, "interes_abierto": "cierre"})
                  + ". No es distribucion: en una distribucion alguien compra lo que otro vende y "
                  "el OI aguanta. Aqui las posiciones se CIERRAN. Esta casa no tenia nombre para "
                  "esto -su vocabulario era acumulacion, distribucion o equilibrio- y forzarlo a "
                  "uno de los tres seria el mismo error que el README ya cuenta.")
    elif traspaso and baja >= 2 and spot_lado == "bajista":
        nombre = "compatible_con_distribucion"
        porque = _hechos(pruebas, {**bajista, "interes_abierto": "traspaso"}) + ": el papel cambia de manos."
    elif traspaso and alta >= 2 and spot_lado == "alcista":
        nombre = "compatible_con_acumulacion"
        porque = _hechos(pruebas, {**alcista, "interes_abierto": "traspaso"}) + "."
    elif not n and not any(p["no_vota_porque"].startswith((CERO_MEDIDO, SIN_LADO)) for p in pruebas):
        nombre = None  # L75: «ninguna» es haber mirado y no reconocerla; aqui no se miro nada
        porque = f"sin dato: ninguna de las {len(pruebas)} pruebas se pudo medir en la ventana."
    else:
        nombre = "ninguna"
        porque = ("las pruebas no apuntan a la misma estructura. Un veredicto que siempre elige "
                  "alguna no es un veredicto.")
        faltan = [sujeto for prueba, sujeto, _ in _PATAS
                  if any(p["prueba"] == prueba and p["cifra"] == "N/D" for p in pruebas)]
        if faltan:
            porque += f" Sin dato: {', '.join(faltan)}."
    return {
        "estructura": nombre,
        "porque": porque,
        "pruebas_que_votan": n,
        "pruebas_totales": len(pruebas),
        "reparto": {"bajista": baja, "alcista": alta,
                    "cierre": lados.count("cierre"), "traspaso": lados.count("traspaso"),
                    "posicionamiento": lados.count("posicionamiento")},
        "no_es_prediccion": ("Esto es LECTURA de lo que ya paso. No dice que viene despues: "
                             "esta medido que la señal no anticipa."),
    }


async def estructura_de_rango(
    conn: asyncpg.Connection, symbol: str, base: str,
    desde: datetime, hasta: datetime | None,
) -> dict[str, Any]:
    """`hasta=None` significa «hasta ahora». Se ECHA el instante que se uso, para que una ventana
    abierta se pueda volver a pedir cerrada y dar lo mismo: una ventana que acaba en now() da
    cifras distintas cada vez y no se puede auditar."""
    fin = hasta or datetime.now(UTC)
    dur = fin - desde
    v = await _ventana(conn, symbol, base, desde, fin)
    c = await _ventana(conn, symbol, base, desde - dur, desde)
    pruebas = _pruebas(v, c)
    return {
        "symbol": symbol,
        "ventana": v,
        "control": c,
        "fin_abierto": hasta is None,
        "pruebas": pruebas,
        "veredicto": _veredicto(pruebas),
        "as_of": datetime.now(UTC).isoformat().replace("+00:00", "Z"),
    }
