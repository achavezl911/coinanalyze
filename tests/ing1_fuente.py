"""Lo comun de las pruebas de ING-1: una fuente con su historia, y un proveedor HTTP que la cuenta entera, tarde, a trozos, vacia, con 500,
con 429 o cortando sin contestar. El cliente es el de verdad; solo el transporte es un doble. Sin red."""
from __future__ import annotations

import random
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any

import httpx
from comun_ojo3 import BTC, ETH, SIMBOLOS, SOL

from app.coinalyze import CoinalyzeClient
from app.config import BYBIT_SYMBOL_MAP

# Las seis series del ciclo de metricas (la peticion se distingue por el endpoint y, en el OI, por la bolsa) y la de las velas.
METRICAS = ("oi", "oi_bybit", "funding", "predicted", "liquidations", "long_short")
SERIES = (*METRICAS, "ohlcv")
MODOS = ("entera", "tarde", "a_trozos", "vacia", "500", "429", "corta")
ENDPOINT = {"open-interest-history": "oi", "funding-rate-history": "funding", "predicted-funding-rate-history": "predicted",
            "liquidation-history": "liquidations", "long-short-ratio-history": "long_short", "ohlcv-history": "ohlcv"}
TABLA = {"oi": "open_interest", "oi_bybit": "oi_bybit", "funding": "funding_rate", "predicted": "predicted_funding_rate",
         "liquidations": "liquidations", "long_short": "long_short_ratio"}
DE_BYBIT = {v: k for k, v in BYBIT_SYMBOL_MAP.items()}


def serie_de(endpoint: str, simbolos: list[str]) -> str:
    serie = ENDPOINT[endpoint]
    return "oi_bybit" if serie == "oi" and simbolos[0] in DE_BYBIT else serie


class Fuente:
    """La historia de cada serie, funcion solo de la marca y de la semilla. Las liquidaciones tienen silencios, como las de verdad: un activo
    solo calla hasta 17 cubos seguidos y los tres a la vez, hasta 5 (medido en la muestra, app/ingest.py CUBOS_A_LA_VEZ)."""

    def __init__(self, semilla: int = 0) -> None:
        self.semilla = semilla

    def _azar(self, *clave: Any) -> random.Random:
        return random.Random(f"{self.semilla}|{'|'.join(map(str, clave))}")

    def hubo_liquidacion(self, simbolo: str, t: int) -> bool:
        cubo = t // 300
        if cubo % 6 == SIMBOLOS.index(simbolo):  # nunca mas de 5 a la vez, ni callan todos los cubos
            return True
        if simbolo == SOL:
            return cubo % 18 == 2
        return self._azar(simbolo, t).random() < 0.6

    def filas(self, serie: str, simbolo: str, t: int) -> dict[str, Any] | None:
        azar = self._azar(serie, simbolo, t)
        if serie == "ohlcv":
            p = round(100 + azar.random(), 4)
            return {"t": t, "o": p, "h": p + 1, "l": p - 1, "c": p, "v": 10.0, "bv": 6.0, "tx": 10, "btx": 6}
        if serie == "liquidations":
            return {"t": t, "l": float(azar.randint(1, 9999)), "s": float(azar.randint(0, 9999))} if self.hubo_liquidacion(simbolo, t) else None
        if serie == "long_short":
            largo = round(azar.uniform(40, 60), 2)
            return {"t": t, "l": largo, "s": round(100 - largo, 2), "r": round(largo / (100 - largo), 4)}
        v = round(azar.uniform(1e6, 2e6), 2) if serie.startswith("oi") else round(azar.uniform(-0.01, 0.02), 6)
        return {"t": t, "o": v, "h": v, "l": v, "c": v}

    async def siembra_directo(self, conn, desde: datetime, hasta: datetime) -> None:
        """Un suceso de binance en cada cubo con liquidaciones, que es lo que se midio: ninguno en los vacios. Cada uno pesa lo que hace falta
        para que su cubo solo ya cuente (app/ingest.py OIDO_MINIMO_USD)."""
        await conn.executemany(
            "INSERT INTO liquidations_realtime(ts,symbol,exchange,side,notional_usd,price,qty,event_id)"
            " VALUES ($1,$2,'binance','long',10000,100,100,$3)",
            [(datetime.fromtimestamp(t + 7, UTC), s, f"{s}{t}") for s in SIMBOLOS
             for t in range(int(desde.timestamp()), int(hasta.timestamp()), 300) if self.hubo_liquidacion(s, t)])


class Limite:
    usados = 0

    async def acquire(self, units: int) -> None:
        self.usados += units


class Averia:
    """Lo que le pasa a UNA serie en una pasada. `quita(marca)` dice si esa fila no viene; `veces`, cuantas peticiones seguidas fallan."""

    def __init__(self, modo: str, *, quita: Callable[[int], bool] = lambda _t: False, veces: int = 99, lista_vacia: bool = False) -> None:
        self.modo, self.quita, self.veces, self.lista_vacia = modo, quita, veces, lista_vacia

    @classmethod
    def al_azar(cls, azar: random.Random, hasta: datetime, paso: int) -> Averia:
        modo, fin = azar.choice(MODOS), int(hasta.timestamp())
        if modo == "tarde":
            corte = fin - paso * azar.choice([1, 2, 3, 13, 40])
            return cls(modo, quita=lambda t: t >= corte)
        if modo == "a_trozos":
            trozos = [(a := fin - paso * azar.randint(2, 200), a + paso * azar.choice([1, 2, 12, 40])) for _ in range(azar.randint(1, 4))]
            return cls(modo, quita=lambda t: any(a <= t < b for a, b in trozos))
        return cls(modo, veces=azar.choice([1, 2, 99]), lista_vacia=azar.random() < 0.5)


def cliente(fuente: Fuente, averias: dict[str, Averia] | None = None, vistas: list[str] | None = None) -> CoinalyzeClient:
    """El cliente de verdad sobre un transporte que contesta con la fuente y la averia de cada serie."""
    van: dict[str, int] = {}

    def atiende(peticion: httpx.Request) -> httpx.Response:
        q = dict(peticion.url.params)
        simbolos = q["symbols"].split(",")
        serie = serie_de(peticion.url.path.strip("/"), simbolos)
        if vistas is not None:
            vistas.append(serie)
        averia = (averias or {}).get(serie) or Averia("entera")
        van[serie] = van.get(serie, 0) + 1
        if averia.modo in ("500", "429", "corta") and van[serie] <= averia.veces:
            if averia.modo == "corta":
                raise httpx.RemoteProtocolError("Server disconnected without sending a response.", request=peticion)
            return httpx.Response(int(averia.modo), headers={"Retry-After": "1"}, text="no")
        if averia.modo == "vacia" and averia.lista_vacia:
            return httpx.Response(200, json=[])
        paso = {"1min": 60, "5min": 300}[q["interval"]]
        marcas = [] if averia.modo == "vacia" else range(-(-int(q["from"]) // paso) * paso, int(q["to"]) + 1, paso)
        return httpx.Response(200, json=[
            {"symbol": s, "history": [f for t in marcas if not averia.quita(t) and (f := fuente.filas(serie, DE_BYBIT.get(s, s), t))]}
            for s in simbolos])

    c = CoinalyzeClient("http://127.0.0.1:9", "no-es-una-clave", Limite())
    c._client = httpx.AsyncClient(transport=httpx.MockTransport(atiende), base_url="http://127.0.0.1:9")
    return c


__all__ = ["BTC", "ENDPOINT", "ETH", "METRICAS", "MODOS", "SERIES", "SIMBOLOS", "SOL", "TABLA", "Averia", "Fuente", "cliente"]
