"""T53-A · LA CALCULADORA DE TAMANO: cuanto sale por el riesgo que se da, que se pierde de verdad en el stop y si la
liquidacion llega antes. PURA: ni base ni red (la ruta, en app/rutas/calculadora.py). Ensena; no propone otro tamano que
el que da el riesgo, no dice si la operacion es buena y no manda ordenes.

Amplia app/bot/calc.py: con diferencial, deslizamiento y funding a 0 da lo mismo (tests/test_calculadora.py).
Todo en Decimal desde el texto: el redondeo al paso es exacto y la perdida en el stop no pasa nunca del riesgo.

POR UNIDAD, lo que se pierde en el stop: |entrada - stop| + (entrada + stop) x taker + entrada x (diferencial +
deslizamiento) + el funding que se PAGA. Un funding que se cobra no agranda el tamano.

LIQUIDACION en margen aislado: precio_liquidacion, la formula que publica Bybit y la unica del arbol (app/bot/calc.py la llama).
Si llega antes que el stop se pierde el margen y las comisiones de entrada y de salida, no lo del stop.

UN DATO QUE FALTA es None con su motivo: ni 0 ni relleno. Lo supuesto lo dice."""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from decimal import ROUND_CEILING, Decimal
from fractions import Fraction
from math import ceil, floor
from typing import Any

VENUE = "bybit_linear"
LADOS = {"largo": 1, "corto": -1}
PLURAL = {1: "largos", -1: "cortos"}
HORAS_SIGMA = (1, 4, 24)
HORAS_MAX = 8760
PASO_APALANCAMIENTO = Decimal("0.01")  # leverageStep de los tres
FUNDING_VIEJO_S = 300  # el umbral de app/posicion.py VIEJA_S
MEDIDO, DEL_EXCHANGE, SUPUESTO, DADO = "medido", "del exchange", "supuesto", "dado"
NUMERO = re.compile(r"[+-]?\d{1,12}(\.\d{1,12})?", re.ASCII)


class Peticion(ValueError):
    """Un dato de entrada que no vale, con la frase que se le dice a quien pregunta."""


# ------------------------------------------------------------------------------------------ lo que se sabe del exchange
@dataclass(frozen=True)
class Tramo:
    hasta_usd: Decimal  # riskLimitValue
    mmr: Decimal
    deduccion: Decimal
    apalancamiento_max: Decimal | None  # maxLeverage del tramo; None, sin grabar


@dataclass(frozen=True)
class Pasada:
    """Lo que el precio pasa del stop en el minuto en que lo toca: ver MARGEN_FUENTE."""

    p95: Decimal  # fraccion de la entrada
    n: int


@dataclass(frozen=True)
class Mercado:
    paso: Decimal  # qtyStep
    minimo: Decimal  # minOrderQty
    minimo_usd: Decimal  # minNotionalValue
    apalancamiento_max: Decimal
    funding_h: Decimal  # fundingInterval, en horas; solo si no se puede medir con los pagos
    tramos: tuple[Tramo, ...]  # los grabados, por limite creciente; por encima del ultimo, sin dato
    tramos_fuente: str
    tramos_hora: str
    pasada: dict[int, Pasada | None]  # por lado, como LADOS; None, sin medir
    hora: str = "2026-12-22T01:53:10Z"


# LA TABLA (version, fuente y fecha). El bot lee esto de Bybit en cada /calc (app/bot/servicio.py:1434); la API no sale a
# la red, asi que va grabado. Al cambiarlo Bybit se cambia aqui y sube la version.
TABLA_VERSION = "2026-12-22.2"  # .2: el primer tramo de ETH llega a 300.000 USD y entra el segundo
MERCADO_FUENTE = "Bybit, GET /v5/market/instruments-info?category=linear (grabado)"
_RIESGO = "Bybit, GET /v5/market/risk-limit?category=linear (grabado; los dos primeros tramos)"
_RIESGO_SOL = _RIESGO + "; el apalancamiento máximo del segundo, sin grabar"
_RIESGO_HORA = "2026-12-22T21:01:00Z"
# EL MARGEN: lo que el precio pasa del stop en el minuto en que lo toca, percentil 95 de la peor de las dos muestras
# (T53_Q2.tsv: tramo ajuste, cada lado por separado). Es la unica medida de deslizamiento que hay y exagera: es el extremo
# del minuto, no el precio de la ejecucion. Con la liquidacion mas cerca del stop que eso, no se sabe cual llega primero.
MARGEN_MEDIDO = "en Binance, no en Bybit, con entradas simuladas, de 2021-12 a 2023-12 y con el stop a media sigma del día"
MARGEN_FUENTE = ("estudio T53, tabla T53_Q2: lo que el precio pasó del stop en el minuto del toque, percentil 95, cada lado por"
                 f" separado; medido {MARGEN_MEDIDO}")
MARGEN_HORA = "2026-12-22T19:11:52Z"  # la del estudio ya auditado
MERCADOS = {
    "BTC": Mercado(Decimal("0.001"), Decimal("0.001"), Decimal(5), Decimal(150), Decimal(8),
                   (Tramo(Decimal(300_000), Decimal("0.0033"), Decimal(0), Decimal(150)),
                    Tramo(Decimal(2_000_000), Decimal("0.005"), Decimal(510), Decimal(100))),
                   _RIESGO, _RIESGO_HORA, {1: Pasada(Decimal("0.007993"), 2596), -1: Pasada(Decimal("0.007274"), 2620)}),
    "ETH": Mercado(Decimal("0.01"), Decimal("0.01"), Decimal(5), Decimal(150), Decimal(8),
                   (Tramo(Decimal(300_000), Decimal("0.0033"), Decimal(0), Decimal(150)),
                    Tramo(Decimal(900_000), Decimal("0.005"), Decimal(510), Decimal(100))),
                   _RIESGO, _RIESGO_HORA, {1: Pasada(Decimal("0.00941"), 2694), -1: Pasada(Decimal("0.00762"), 2585)}, "2026-12-22T01:53:40Z"),
    "SOL": Mercado(Decimal("0.1"), Decimal("0.1"), Decimal(5), Decimal(100), Decimal(8),
                   (Tramo(Decimal(50_000), Decimal("0.005"), Decimal(0), Decimal(100)),
                    Tramo(Decimal(100_000), Decimal("0.0056"), Decimal(30), None)),
                   _RIESGO_SOL, _RIESGO_HORA, {1: Pasada(Decimal("0.01107"), 2441), -1: Pasada(Decimal("0.01131"), 2325)}, "2026-12-22T01:53:40Z"),
}


@dataclass(frozen=True)
class Costes:
    """Fracciones. taker, por lado; diferencial y deslizamiento, de ida y vuelta sobre la entrada."""

    taker: Decimal = Decimal("0.00055")  # el de app/bot/calc.py TAKER
    diferencial: Decimal = Decimal("0.0001")
    deslizamiento: Decimal = Decimal("0.00005")


COSTES = Costes()
TAKER_FUENTE = "tarifa de tomador de Bybit sin nivel VIP, 0,055 % por lado (app/bot/calc.py, sin fecha de lectura); si la entrada límite no toma, es menor"
LIQUIDACION_FUENTE = ("Bybit, centro de ayuda, «Liquidation Price Calculation under Isolated Mode (UTA)», actualizado el 2026-05-28:"
                      " margen aislado, con el mantenimiento al precio de marca; sin comparar con ninguna posición real en Bybit")
LIQUIDACION_LEIDA = "2026-12-22"
ROCE_FUENTE = "supuesto del estudio T53 para unos 200 USD de nominal: no hay ejecuciones con las que medirlo"


@dataclass(frozen=True)
class Funding:
    """La ultima tasa prevista que se sabe del venue y cuando paga."""

    tasa: Decimal
    proximo: datetime
    intervalo: timedelta
    intervalo_origen: str
    hora: datetime


# --------------------------------------------------------------------------------------------------- la entrada
def _es(x: Decimal, decimales: int = 2) -> str:
    """Como lo lee el dueno: 1234.5 -> «1.234,50»; sin decimales fijos (-1), con las cifras que tenga."""
    texto = f"{x:,.{decimales}f}" if decimales >= 0 else f"{x:,f}"
    if decimales < 0 and "." in texto:
        texto = texto.rstrip("0").rstrip(".")
    return texto.translate(str.maketrans(",.", ".,"))


def numero(nombre: str, valor: Any, *, cero: bool = False) -> Decimal:
    """Un numero finito y positivo (con `cero`, tambien 0), o Peticion con su frase. Texto: cifras con punto decimal."""
    if isinstance(valor, bool) or not isinstance(valor, str | int | float | Decimal):
        raise Peticion(f"{nombre}: falta o no es un número")
    if isinstance(valor, str):
        if not NUMERO.fullmatch(valor.strip()):
            raise Peticion(f"{nombre}: «{valor[:30]}» no es un número que se pueda usar (cifras con punto decimal, sin separar miles)")
        x = Decimal(valor.strip())
    else:
        x = Decimal(str(valor))
    if not x.is_finite():
        raise Peticion(f"{nombre}: tiene que ser un número finito")
    if x < 0 or (x == 0 and not cero):
        raise Peticion(f"{nombre}: tiene que ser {'cero o más' if cero else 'mayor que cero'}")
    return x


def lado_pedido(lado: Any) -> int:
    signo = LADOS.get(lado.strip().lower()) if isinstance(lado, str) else None
    if signo is None:
        raise Peticion("lado: tiene que ser largo o corto")
    return signo


# --------------------------------------------------------------------------------------------------- las piezas
def tramo_de(mercado: Mercado, nominal: Decimal) -> Tramo | None:
    """El primer tramo que cubre el nominal; None por encima de lo grabado."""
    return next((t for t in mercado.tramos if nominal <= t.hasta_usd), None)


def precio_liquidacion(signo: int, entrada: Any, cantidad: Any, apalancamiento: Any, mmr: Any, deduccion: Any) -> Fraction:
    """El precio de marca en el que el margen que queda es el de mantenimiento, exacto (LIQUIDACION_FUENTE):
      largo, (nominal - nominal / apalancamiento - deduccion) / (cantidad x (1 - MMR));
      corto, (nominal + nominal / apalancamiento + deduccion) / (cantidad x (1 + MMR)).
    El margen que se anadiera entraria donde la deduccion. 0: el margen de un largo cubre el nominal y ningun precio lo liquida."""
    nominal = Fraction(entrada) * Fraction(cantidad)
    margen = nominal / Fraction(apalancamiento) + Fraction(deduccion)
    return max(Fraction(0), (nominal - signo * margen) / (Fraction(cantidad) * (1 - signo * Fraction(mmr))))


def pagos_dentro(ahora: datetime, horas: Decimal, proximo: datetime, intervalo: timedelta) -> int:
    """Los pagos con ahora < pago <= ahora + horas, en las horas de pago del venue (no horas / 8)."""
    fin = ahora + timedelta(seconds=float(horas * 3600))
    if proximo <= ahora or intervalo <= timedelta(0):
        raise ValueError("el proximo pago tiene que ser posterior a ahora, y el intervalo, positivo")
    return 0 if fin < proximo else (fin - proximo) // intervalo + 1


SONDAS_H = (1, 2, 4, 8)  # los intervalos de pago que se reconocen


def intervalo_medido(proximo: datetime, sondas: dict[int, datetime | None], ahora: datetime) -> timedelta | None:
    """El intervalo entre el pago anterior y el proximo. sondas[h]: el proximo pago que se anunciaba justo antes de
    `proximo` - h horas (None: sin fila). Con intervalo I, la sonda de I anuncia el pago de esa hora y las menores ya
    anuncian `proximo`. Una sonda que falta antes de encontrarlo lo deja sin medir: podria haber un pago ahi."""
    for h in SONDAS_H:
        if proximo - timedelta(hours=h) > ahora:
            continue  # esa hora no ha llegado: el pago anterior es de mas atras
        visto = sondas.get(h)
        if visto == proximo - timedelta(hours=h):
            return timedelta(hours=h)
        if visto != proximo:
            return None
    return None


def _decimal(x: Fraction) -> Decimal:
    return Decimal(x.numerator) / Decimal(x.denominator)


@dataclass(frozen=True)
class _Cuenta:
    """Los datos ya validados y lo que pierde una unidad en el stop."""

    signo: int
    entrada: Decimal
    stop: Decimal
    apalancamiento: Decimal
    mercado: Mercado
    costes: Costes
    fund: Decimal | None  # por unidad, con signo: > 0 se paga; None, sin dato

    @property
    def distancia(self) -> Decimal:
        return abs(self.entrada - self.stop)

    @property
    def por_unidad(self) -> Decimal:
        """Lo que se resta del riesgo por unidad: sin el funding que se cobra ni el que no se sabe."""
        fijo = self.distancia + (self.entrada + self.stop) * self.costes.taker
        fijo += self.entrada * (self.costes.diferencial + self.costes.deslizamiento)
        return fijo if self.fund is None or self.fund < 0 else fijo + self.fund

    def perdida(self, q: Decimal) -> dict[str, Any]:
        partes = {
            "precio_usd": q * self.distancia,
            "comision_usd": q * (self.entrada + self.stop) * self.costes.taker,
            "diferencial_usd": q * self.entrada * self.costes.diferencial,
            "deslizamiento_usd": q * self.entrada * self.costes.deslizamiento,
        }
        sin = sum(partes.values(), Decimal(0))
        fund = None if self.fund is None else q * self.fund
        return {
            "total_usd": None if fund is None else sin + fund,
            "total_sin_funding_usd": sin,
            **partes,
            "funding_usd": fund,
            "dice": "sin contar el funding" if fund is None else "con el funding previsto",
        }

    def liquidacion(self, q: Decimal) -> dict[str, Any]:
        e, m, nominal = self.entrada, self.mercado, q * self.entrada
        margen, com = nominal / self.apalancamiento, nominal * self.costes.taker
        # Bybit aparta con el margen la comision de cerrar al precio de bancarrota: al liquidar tambien se pierde
        salida = q * e * (1 - self.signo / self.apalancamiento) * self.costes.taker
        t, pasada = tramo_de(m, nominal), m.pasada[self.signo]
        base = {
            "cantidad": q, "margen_seguridad_pct": None if pasada is None else 100 * pasada.p95,
            "perdida_real_usd": margen + com + salida, "margen_usd": margen, "comision_entrada_usd": com, "comision_salida_usd": salida,
            "clase": "SIN CALIBRAR", "n": 0,
        }
        if t is None:
            return {
                **base, "llega": None, "precio": None, "distancia_entrada_pct": None, "distancia_stop_pct": None,
                "apalancamiento_max_stop_primero": None, "apalancamiento_max_con_margen": None, "mmr_pct": None,
                "motivo": f"no hay margen de mantenimiento grabado para más de {_es(m.tramos[-1].hasta_usd, 0)} USD de nominal",
            }
        # las distancias, en fraccion de la entrada y EXACTAS: 1 / 75 no cabe en un Decimal, y en el borde decide el ultimo digito
        precio = precio_liquidacion(self.signo, e, q, self.apalancamiento, t.mmr, t.deduccion)
        hasta_liq = self.signo * (1 - precio / Fraction(e))
        hasta_stop = Fraction(self.distancia) / Fraction(e)
        motivo = None if precio else "el margen de este largo cubre todo el nominal: ningún precio lo liquida"
        if hasta_liq <= hasta_stop:
            llega = "antes_del_stop"
        elif pasada is None:
            llega, motivo = None, SIN_MEDIR[self.signo]
        else:
            llega = "junto_al_stop" if hasta_liq - hasta_stop <= Fraction(pasada.p95) else "despues_del_stop"

        def tope(lejos: Fraction) -> Decimal | None:
            """precio_liquidacion despejada: con mas apalancamiento que este, la liquidacion no queda mas alla de `lejos`."""
            mmr = Fraction(t.mmr)
            return self.apalancamiento_max(mmr - Fraction(t.deduccion) / Fraction(nominal) + lejos * (1 - self.signo * mmr), t)

        return {
            **base, "llega": llega, "precio": _decimal(precio),
            "distancia_entrada_pct": _decimal(100 * hasta_liq), "distancia_stop_pct": _decimal(100 * (hasta_liq - hasta_stop)),
            "apalancamiento_max_stop_primero": tope(hasta_stop),
            "apalancamiento_max_con_margen": None if pasada is None else tope(hasta_stop + Fraction(pasada.p95)),
            "mmr_pct": 100 * t.mmr, "motivo": motivo,
        }

    def apalancamiento_max(self, gasto: Fraction, t: Tramo) -> Decimal | None:
        """El mayor, en pasos de 0,01, con 1 / apalancamiento > gasto (en el borde exacto, el paso de antes) y sin pasar del que
        da Bybit en ese tramo; None si ni con 1x."""
        x = t.apalancamiento_max or self.mercado.apalancamiento_max
        if gasto > 0:
            x = min(x, PASO_APALANCAMIENTO * (ceil(1 / (gasto * Fraction(PASO_APALANCAMIENTO))) - 1))
        return x if x >= 1 else None

    def plan(self, q: Decimal) -> dict[str, Any]:
        """Todo lo que depende de la cantidad."""
        liq = self.liquidacion(q)
        return {"cantidad": q, "nominal_usd": q * self.entrada, "margen_usd": liq["margen_usd"],
                "perdida_al_stop": self.perdida(q), "liquidacion": liq}


SIN_MEDIR = {s: f"cuánto pasa el precio de un stop está sin medir en los {lado}" for s, lado in PLURAL.items()}
PARTES = "el margen y las comisiones de entrada y de salida"


def _dice_pasada(moneda: str, m: Mercado, signo: int) -> str:
    """Lo medido de su lado y del otro, con su n, y en que se midio. Solo se llama con el lado pedido medido."""
    a, b = m.pasada[signo], m.pasada[-signo]
    otro = f"en los {PLURAL[-signo]}, sin medir" if b is None else f"en los {PLURAL[-signo]}, un {_es(100 * b.p95)} % (n {_es(Decimal(b.n), 0)})"
    return (f"95 de cada 100 {PLURAL[signo]} de {moneda} que tocan el stop lo pasan en ese minuto como mucho un {_es(100 * a.p95)} %"
            f" (n {_es(Decimal(a.n), 0)}); {otro}. Está medido {MARGEN_MEDIDO}.")


def _aviso_liquidacion(liq: dict[str, Any], perdida: dict[str, Any], pasada: str, signo: int, de_que: str = "") -> dict[str, Any] | None:
    """El aviso que va EL PRIMERO. pasada: la frase de _dice_pasada; de_que: con que tamano se ha hecho la cuenta, si no es el que
    da el riesgo."""
    llega = liq["llega"]
    if llega == "despues_del_stop":
        return None
    real = _es(liq["perdida_real_usd"])
    if llega is None:
        return {"tipo": "liquidacion_sin_dato", "texto": f"No se sabe si la liquidación llega antes que el stop: {liq['motivo']}."
                f" Si llega antes, se pierden {real} USD: {PARTES}.{de_que}", "perdida_real_usd": liq["perdida_real_usd"],
                "apalancamiento_max": None, "clase": liq["clase"], "n": liq["n"]}
    tope, margen = liq["apalancamiento_max_con_margen"], liq["margen_seguridad_pct"]
    fin = (f"El apalancamiento más alto con margen, sin dato: {SIN_MEDIR[signo]}." if margen is None else
           "Ni con 1x llega antes el stop con ese margen." if tope is None else
           f"El apalancamiento más alto con el que el stop llega antes, con ese margen, es {_es(tope, -1)}x.")
    sin = "" if perdida["total_usd"] is not None else ", sin contar el funding"
    del_stop = _es(perdida["total_usd"] if perdida["total_usd"] is not None else perdida["total_sin_funding_usd"])
    con = "" if margen is None else f" (margen: {_es(margen)} %)"
    if llega == "antes_del_stop":
        texto = (f"La liquidación llega antes que el stop: a un {_es(liq['distancia_entrada_pct'])} % de la entrada. Se pierden"
                 f" {real} USD, {PARTES}, y no los {del_stop} USD del stop{sin}. {fin[:-1]}{con}.")
    else:
        texto = (f"La liquidación queda a solo un {_es(liq['distancia_stop_pct'])} % del stop y puede llegar antes: {pasada} Si llega antes, se pierden"
                 f" {real} USD, {PARTES}, y no los {del_stop} USD del stop{sin}. {fin}")
    return {"tipo": f"liquidacion_{llega}", "texto": texto + de_que, "perdida_real_usd": liq["perdida_real_usd"], "apalancamiento_max": tope,
            "clase": liq["clase"], "n": liq["n"]}


def _sigmas(distancia: Decimal, sigma_d: Any, motivo: str) -> dict[str, Any]:
    """La distancia al stop en sigmas del horizonte. sigma_d: la prevision del dia, en fraccion."""
    if sigma_d is None:
        return {**{f"h{h}": None for h in HORAS_SIGMA}, "sigma_dia_pct": None, "motivo": motivo}
    s = numero("sigma", sigma_d)
    return {**{f"h{h}": distancia / (s * (Decimal(h) / 24).sqrt()) for h in HORAS_SIGMA}, "sigma_dia_pct": 100 * s, "motivo": None}


def _funding(funding: Funding | None, motivo: str, signo: int, entrada: Decimal, horas: Decimal, ahora: datetime
             ) -> tuple[Decimal | None, dict[str, Any]]:
    """(funding por unidad con signo o None, el bloque que se sirve)."""
    base = {"pagos": None, "tasa_pct": None, "proximo": None, "intervalo_h": None, "intervalo_origen": None, "hora": None,
            "venue": VENUE, "origen": None, "n": 0, "motivo": None}
    if horas == 0:
        return Decimal(0), {**base, "pagos": 0, "motivo": "con 0 horas dentro no hay ningún pago"}
    if funding is None:
        return None, {**base, "motivo": motivo}
    n = pagos_dentro(ahora, horas, funding.proximo, funding.intervalo)
    bloque = {
        **base, "pagos": n, "tasa_pct": 100 * funding.tasa, "proximo": funding.proximo,
        "intervalo_h": Decimal(str(funding.intervalo.total_seconds())) / 3600, "intervalo_origen": funding.intervalo_origen,
        "hora": funding.hora, "origen": DEL_EXCHANGE if n <= 1 else SUPUESTO, "n": 1,
        "dice": "la tasa prevista cambia hasta el pago" + ("" if n <= 1 else f"; se supone la misma en los {n} pagos"),
    }
    return signo * entrada * funding.tasa * n, bloque


def calcula(
    moneda: str, lado: Any, entrada: Any, stop: Any, riesgo: Any, apalancamiento: Any, horas: Any, *, ahora: datetime,
    funding: Funding | None = None, funding_motivo: str = "no se ha dado la tasa", tamano: Any = None,
    sigma_d: Any = None, sigma_motivo: str = "no hay previsión de volatilidad del día", mercado: Mercado | None = None,
    costes: Costes = COSTES,
) -> dict[str, Any]:
    """La respuesta entera, con Decimal y datetime (a_json la pasa a JSON). Peticion si un dato no vale."""
    m = mercado if mercado is not None else MERCADOS.get(moneda)
    if m is None:
        raise Peticion(f"symbol: tiene que ser uno de {', '.join(MERCADOS)}")
    signo = lado_pedido(lado)
    e, s, r = numero("entrada", entrada), numero("stop", stop), numero("riesgo", riesgo)
    x, h = numero("apalancamiento", apalancamiento), numero("horas", horas, cero=True)
    if s == e:
        raise Peticion("el stop es igual que la entrada: sin distancia no hay tamaño")
    if (e - s) * signo < 0:
        donde, va = ("encima", "debajo") if signo > 0 else ("debajo", "encima")
        raise Peticion(f"el stop {_es(s, -1)} está por {donde} de la entrada {_es(e, -1)}: en un {'largo' if signo > 0 else 'corto'}"
                       f" va por {va}")
    if x < 1:
        raise Peticion("apalancamiento: el mínimo es 1x")
    if x > m.apalancamiento_max:
        raise Peticion(f"apalancamiento: el máximo de {moneda} en Bybit es {_es(m.apalancamiento_max, -1)}x (leído el {m.hora[:10]})")
    if h > HORAS_MAX:
        raise Peticion(f"horas: como mucho {HORAS_MAX} (un año)")
    ya = None if tamano is None else numero("tamano", tamano)

    fund, bloque_funding = _funding(funding, funding_motivo, signo, e, h, ahora)
    c = _Cuenta(signo, e, s, x, m, costes, fund)
    por_unidad = c.por_unidad
    q = floor(Fraction(r) / Fraction(por_unidad * m.paso)) * m.paso  # HACIA ABAJO al paso, exacto
    minimo = max(m.minimo, (m.minimo_usd / e / m.paso).to_integral_value(ROUND_CEILING) * m.paso)
    cabe = q >= minimo
    plan = c.plan(q if cabe else minimo)
    de_que = "" if cabe else f" Cuenta hecha con el mínimo de Bybit, {_es(minimo, -1)} {moneda}."
    pasada = _dice_pasada(moneda, m, signo) if m.pasada[signo] is not None else ""
    aviso = _aviso_liquidacion(plan["liquidacion"], plan["perdida_al_stop"], pasada, signo, de_que)
    avisos = [aviso] if aviso else []
    t = tramo_de(m, plan["nominal_usd"])
    if t is not None and t.apalancamiento_max is not None and x > t.apalancamiento_max:
        avisos.append({"tipo": "apalancamiento_del_tramo", "texto": f"Con {_es(plan['nominal_usd'])} USD de nominal, el apalancamiento"
                       f" máximo de {moneda} en Bybit es {_es(t.apalancamiento_max, -1)}x, y se han pedido {_es(x, -1)}x.{de_que}"})
    motivo = None
    if not cabe:
        motivo = (f"El mínimo de Bybit, {_es(minimo, -1)} {moneda}, es más que el tamaño que da el riesgo: en el stop pierde"
                  f" {_es(minimo * por_unidad)} USD{'' if fund is not None else ' sin contar el funding'}, y el riesgo dado es"
                  f" {_es(r)} USD.")
        avisos.append({"tipo": "no_cabe", "texto": motivo})
    propio = c.plan(ya) if ya is not None else None
    if propio is not None:
        nombre, otro = ("largo", "corto") if signo > 0 else ("corto", "largo")
        propio |= {"dice": f"Se supone que el tamaño que ya hay es {nombre}, el lado pedido, y se mide solo. Si es {otro}, no se suma con"
                           " este plan y estas cifras no son las suyas.",
                   "veces_el_riesgo": ya * por_unidad / r,
                   "aviso": _aviso_liquidacion(propio["liquidacion"], propio["perdida_al_stop"], pasada, signo,
                                              f" Cuenta hecha con el tamaño que ya hay, {_es(ya, -1)} {moneda}.")}
    llega = plan["liquidacion"]["llega"]
    return {
        "avisos": avisos,
        "symbol": moneda, "lado": "largo" if signo > 0 else "corto", "venue": VENUE, "hora": ahora,
        "pedido": {"entrada": e, "stop": s, "riesgo_usd": r, "apalancamiento": x, "horas": h, "tamano": ya},
        "cabe": cabe, "motivo": motivo,
        "cantidad": q if cabe else None, "cantidad_sin_redondear": r / por_unidad, "paso": m.paso,
        "nominal_usd": plan["nominal_usd"] if cabe else None, "margen_usd": plan["margen_usd"] if cabe else None,
        "distancia_stop_pct": 100 * c.distancia / e,
        # lo que se pierde en el stop si se llega a el; con la liquidacion antes, lo que se pierde es liquidacion.perdida_real_usd
        "perdida_al_stop": plan["perdida_al_stop"] if cabe else None,
        "stop_llega_primero": None if llega in (None, "junto_al_stop") else llega == "despues_del_stop",
        "riesgo": {"pedido_usd": r, "tras_redondear_usd": q * por_unidad if cabe else None,
                   "sin_usar_usd": r - q * por_unidad if cabe else None, "cuenta_el_funding": fund is not None},
        "liquidacion": plan["liquidacion"],
        "minimo": {"cantidad": minimo, "nominal_usd": minimo * e, "perdida_al_stop_usd": minimo * por_unidad,
                   "cuenta_el_funding": fund is not None},
        "tamano_actual": propio,
        "funding": bloque_funding,
        "sigmas": _sigmas(c.distancia / e, sigma_d, sigma_motivo),
        "origenes": origenes(m, signo, costes, bloque_funding, ahora),
    }


def origenes(m: Mercado, signo: int, costes: Costes, fund: dict[str, Any], ahora: datetime) -> dict[str, dict[str, Any]]:
    """De donde sale cada cifra: origen, fuente, hora y n (lecturas o casos que hay detras; 0 en lo supuesto)."""
    def o(origen: str | None, fuente: str, hora: Any, n: int, **mas: Any) -> dict[str, Any]:
        return {"origen": origen, "fuente": fuente, "hora": hora, "n": n, **mas}

    pasada = {lado: m.pasada[s] for lado, s in LADOS.items()}
    suya = m.pasada[signo]
    roce = {"origen": SUPUESTO, "fuente": ROCE_FUENTE, "hora": None, "n": 0}
    return {
        "precio": o(DADO, "la entrada y el stop de la petición", ahora, 1),
        "comision": o(DEL_EXCHANGE, TAKER_FUENTE, None, 1, pct=100 * costes.taker),
        "diferencial": {**roce, "pct": 100 * costes.diferencial},
        "deslizamiento": {**roce, "pct": 100 * costes.deslizamiento},
        "funding": o(fund["origen"], "derivados_vivo, tasa prevista de Bybit", fund["hora"], fund["n"]),
        "paso_minimo_y_maximo": o(DEL_EXCHANGE, MERCADO_FUENTE, m.hora, 1, version=TABLA_VERSION),
        "margen_mantenimiento": o(DEL_EXCHANGE, m.tramos_fuente, m.tramos_hora, 1, version=TABLA_VERSION),
        "formula_liquidacion": o(DEL_EXCHANGE, LIQUIDACION_FUENTE, LIQUIDACION_LEIDA, 0, clase="SIN CALIBRAR"),
        "margen_seguridad": o(MEDIDO if suya else None, MARGEN_FUENTE if suya else SIN_MEDIR[signo], MARGEN_HORA if suya else None,
                              suya.n if suya else 0, pct=100 * suya.p95 if suya else None,
                              **{lado: p and {"pct": 100 * p.p95, "n": p.n} for lado, p in pasada.items()}),
    }


def a_json(v: Any) -> Any:
    """Decimal -> numero con 12 cifras; datetime -> ISO en UTC con Z."""
    if isinstance(v, dict):
        return {k: a_json(x) for k, x in v.items()}
    if isinstance(v, list):
        return [a_json(x) for x in v]
    if isinstance(v, Decimal):
        return float(f"{v:.12g}")
    if isinstance(v, datetime):
        return v.astimezone(UTC).isoformat().replace("+00:00", "Z")
    return v
