"""CAP-7 · los tres procesos de verdad que oyen operaciones (app.ws_collector, app.scalp_collector y app.orderflow) contra unas bolsas falsas y un
Postgres de verdad, y un despliegue que los reinicia en el orden que se le diga.

El reloj de todos va deprisa: un segundo suyo dura F de los de verdad. Postgres no lo sabe, y ninguna de sus cuentas lo necesita. Cada proceso
importa sus modulos antes de que le toque y espera la orden de arrancar: lo que tarda en importar no cuenta como parado.

La cinta sale de una cuenta (`operacion`): cualquiera puede decir que se opero en cada minuto sin preguntarle a nadie.

    python cap7_banco.py <ws|scalp|orderflow|bolsas> <arbol> <json>     lo lanza Banco"""

from __future__ import annotations

import asyncio
import json
import os
import re
import signal
import subprocess
import sys
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
MONEDAS = {"BTC": (500, 100_000.0), "ETH": (1_000, 3_000.0), "SOL": (2_000, 150.0)}  # cada cuantos ms opera, y su precio
VENUES = {"binance_spot": 0, "bybit_spot": 1, "binance_usdm": 2, "bybit_linear": 3}
NACE_S = 2.0  # lo que tarda systemd en tener el proceso nuevo oyendo la red, sin contar la conexion
TABLAS = {"spot": ("spot_trades_agg", "spot_trades_realtime"), "futuros": ("futures_trades_agg", "futures_trades_realtime")}
DE = {"spot": {"binance": "binance_spot", "bybit": "bybit_spot"}, "futuros": {"binance": "binance_usdm", "bybit": "bybit_linear"}}


# ------------------------------------------------------------------------------------------------ la cinta
def operacion(venue: str, moneda: str, k: int) -> tuple[int, float, float, bool]:
    """(ms, precio, cantidad, compra) de la k-esima. Una cada `paso` ms, dentro de su hueco."""
    paso, base = MONEDAS[moneda]
    v = VENUES[venue]
    return k * paso + (k * 7919 + v * 131) % paso, base + (k * 31 + v) % 7, 0.25 * (1 + (k * 17 + v) % 9), (k * 13 + v) % 5 < 3


def del_minuto(venue: str, moneda: str, minuto: int) -> tuple[int, float]:
    """(cuantas, dolares) de verdad en [minuto, minuto + 60)."""
    paso = MONEDAS[moneda][0]
    ops = [operacion(venue, moneda, k) for k in range(minuto * 1000 // paso - 1, (minuto + 60) * 1000 // paso + 1)]
    suyas = [p * q for ms, p, q, _ in ops if minuto * 1000 <= ms < (minuto + 60) * 1000]
    return len(suyas), sum(suyas)


# ------------------------------------------------------------------------------------------------ el reloj
class Reloj:
    """Segundos suyos: `f` de los de verdad cada uno; en el instante `r` eran `v`."""

    def __init__(self, f: float, r: float, v: float) -> None:
        self.f, self.r, self.v = f, r, v
        self._t = time.time

    def __call__(self) -> float:
        return self.v + (self._t() - self.r) / self.f

    async def hasta(self, t: float) -> None:
        while (falta := (t - self()) * self.f) > 0:
            await asyncio.sleep(falta)

    def planta(self) -> None:
        """En este proceso, `time` y las esperas de asyncio van con el."""
        from asyncio import selector_events
        mono, f, nace = time.monotonic, self.f, selector_events.BaseSelectorEventLoop.__init__
        time.time, time.monotonic = self, lambda: mono() / f

        def init(loop, selector=None):
            nace(loop, selector)
            mira = loop._selector.select
            loop._selector.select = lambda t=None: mira(t * f if t and t > 0 else t)

        selector_events.BaseSelectorEventLoop.__init__ = init


class _Meta(type(datetime)):
    def __instancecheck__(cls, x) -> bool:
        return isinstance(x, datetime)


class Hora(datetime, metaclass=_Meta):
    """`datetime`, con `now` en el reloj plantado: el de verdad lo lee C y no pasa por `time.time`."""

    @classmethod
    def now(cls, tz=None) -> datetime:
        return datetime.fromtimestamp(time.time(), tz)


# ------------------------------------------------------------------------------------------------ los procesos
async def bolsas(puerto: int) -> None:
    from websockets.asyncio.server import serve

    def mensaje(venue: str, moneda: str, k: int, canal: str) -> str:
        ms, p, q, compra = operacion(venue, moneda, k)
        if venue.startswith("binance"):
            datos = {"e": canal, "E": ms, "s": f"{moneda}USDT", "p": str(p), "q": str(q), "T": ms, "m": not compra, "a": k, "t": k}
            return json.dumps({"stream": f"{moneda.lower()}usdt@{canal}", "data": datos})
        i = str(k) if venue == "bybit_spot" else f"{moneda}-{k}"
        return json.dumps({"topic": f"publicTrade.{moneda}USDT", "type": "snapshot", "ts": ms, "data": [
            {"T": ms, "s": f"{moneda}USDT", "S": "Buy" if compra else "Sell", "v": str(q), "p": str(p), "i": i}]})

    def libro(venue: str, moneda: str, u: int) -> str:
        p = MONEDAS[moneda][1]
        ms = int(time.time() * 1000) - 20
        b, a = [[str(p - 1), "1"]], [[str(p + 1), "1"]]
        if venue.startswith("binance"):
            return json.dumps({"stream": f"{moneda.lower()}usdt@depth10@100ms", "data": {"e": "depthUpdate", "E": ms, "s": f"{moneda}USDT", "b": b, "a": a}})
        return json.dumps({"topic": f"orderbook.50.{moneda}USDT", "type": "snapshot", "ts": ms, "data": {"s": f"{moneda}USDT", "b": b, "a": a, "u": u, "seq": u}})

    async def sirve(ws, venue: str, canal: str, con_libro: bool) -> None:
        desde = time.time() * 1000
        van = {m: int(desde) // paso for m, (paso, _) in MONEDAS.items()}
        u, foto = 0, time.time()
        while True:
            sale = min((operacion(venue, m, k)[0], m) for m, k in van.items())
            if (falta := sale[0] / 1000 + 0.05 - time.time()) > 0:
                await asyncio.sleep(falta)
            if sale[0] >= desde:
                await ws.send(mensaje(venue, sale[1], van[sale[1]], canal))
            van[sale[1]] += 1
            if con_libro and time.time() >= foto:
                foto, u = foto + 2, u + 1
                for m in MONEDAS:
                    await ws.send(libro(venue, m, u))

    async def atiende(ws) -> None:
        _, venue, resto = ws.request.path.split("/", 2)
        tarea = None
        if venue.startswith("binance") and "rade" in resto:
            tarea = asyncio.create_task(sirve(ws, venue, "aggTrade" if "@aggTrade" in resto else "trade", "@depth10" in resto))
        try:
            async for raw in ws:
                if json.loads(raw).get("op") == "ping":
                    await ws.send('{"op":"pong"}')
                elif "publicTrade" in raw and tarea is None:
                    await ws.send('{"op":"subscribe","success":true}')
                    tarea = asyncio.create_task(sirve(ws, venue, "", "orderbook" in raw))
        finally:
            if tarea is not None:
                tarea.cancel()

    async with serve(atiende, "127.0.0.1", puerto):
        print("listo", flush=True)
        await asyncio.Future()


def proceso() -> None:
    que, arbol, cfg = sys.argv[1], sys.argv[2], json.loads(sys.argv[3])
    Reloj(*cfg["reloj"]).planta()
    if que == "bolsas":
        asyncio.run(bolsas(cfg["puerto"]))
        return
    sys.path.insert(0, arbol)
    a = f"ws://127.0.0.1:{cfg['puerto']}/"
    if que == "orderflow":
        from dataclasses import replace

        from app import orderflow as m
        for v in list(m.MERCADOS):
            if v not in VENUES:
                del m.MERCADOS[v]
            else:
                m.MERCADOS[v] = replace(m.MERCADOS[v], url=f"{a}{v}/" + (m.MERCADOS[v].url.split("?")[-1] if v.startswith("binance") else ""))
        corre = m.run
    elif que == "ws":
        from app import ws_collector as m
        m.BINANCE_STREAM_BASE, m.BYBIT_URL = a + "binance_spot/", a + "bybit_spot/"
        corre = m.run
    else:
        from app import scalp_collector as m
        m.BINANCE_STREAM_BASE, m.BINANCE_MARKET_STREAM_BASE, m.BYBIT_LINEAR_WS = (a + x for x in (
            "binance_usdm/", "binance_usdm/liquidaciones/", "bybit_linear/"))
        corre = m.main
    assert m.__file__.startswith(arbol + "/"), m.__file__
    for modulo in [x for n, x in sys.modules.items() if n.startswith("app.")]:
        if getattr(modulo, "datetime", None) is datetime:
            modulo.datetime = Hora
    print("listo", flush=True)
    sys.stdin.readline()
    os.dup2(2, 1)  # el tubo no lo lee nadie mas
    if hasattr(m, "PROCESO_INICIADO"):
        m.PROCESO_INICIADO = time.time()
    asyncio.run(corre())


# ------------------------------------------------------------------------------------------------ el despliegue
def pregunta_del_desplegador(desde: int) -> str | None:
    """None: el desplegador de este arbol no espera a nadie."""
    texto = (RAIZ / "deploy/140/deploy-coinalyze").read_text(encoding="utf-8")
    sql = re.search(r'^CAPTURAS_SQL="(.*?)"$', texto, flags=re.M | re.S)
    return sql and sql.group(1).replace("%s", str(desde))


class Banco:
    """`arbol`: de que codigo corren los procesos. T0 es el instante del despliegue: el segundo `segundo` de un minuto."""

    def __init__(self, arbol: Path, dsn: str, conn, puerto: int, segundo: float, carpeta: Path, f: float = 0.1) -> None:
        self.arbol, self.conn, self.carpeta, self.puerto = arbol, conn, carpeta, puerto
        r = time.time() + 6  # para entonces han importado
        self.m0 = int(r) // 60 * 60 + 240  # el minuto del despliegue
        self.t0 = self.m0 + segundo
        self.reloj = Reloj(f, r, self.m0 - 150)
        self.cfg = json.dumps({"reloj": [f, r, self.m0 - 150], "puerto": puerto})
        host, bd = re.search(r"host=([^&]+)", dsn).group(1), dsn.partition("?")[0].rsplit("/", 1)[1]
        usuario = re.search(r"//([^:@/]*)[:@]", dsn)
        self.env = {**os.environ, "PG_HOST": host, "PG_DB": bd, "PG_USER": usuario.group(1) if usuario else "", "LOG_LEVEL": "INFO",
                    "PYTHONDONTWRITEBYTECODE": "1"}
        self.vivos: dict[str, subprocess.Popen] = {}
        self.listos: dict[str, list[subprocess.Popen]] = {}
        self.fotos: list[tuple[float, dict]] = []
        self.reinicios: list[tuple[str, float, float]] = []  # quien, cuando se le mando parar, cuando arranco el nuevo

    def _lanza(self, que: str) -> subprocess.Popen:
        log = (self.carpeta / f"{que}.log").open("ab")
        return subprocess.Popen([sys.executable, __file__, que, str(self.arbol), self.cfg], env=self.env, cwd=self.carpeta, stdin=subprocess.PIPE,
                                stdout=subprocess.PIPE, stderr=log)

    async def prepara(self, veces: int = 2) -> None:
        for t in ("orderflow_celda", "orderflow_cinta"):
            await self.conn.execute(f"CREATE TABLE IF NOT EXISTS {t}_cap7 PARTITION OF {t} DEFAULT")
        self.vivos["bolsas"] = self._lanza("bolsas")
        for que in ("ws", "scalp", "orderflow"):
            self.listos[que] = [self._lanza(que) for _ in range(veces)]
        for p in (self.vivos["bolsas"], *(p for ps in self.listos.values() for p in ps)):
            linea = await asyncio.to_thread(p.stdout.readline)
            assert linea.strip() == b"listo", (self.carpeta / "ws.log").read_text()[-2000:]
        await self.reloj.hasta(self.m0 - 150)
        for que in ("ws", "scalp", "orderflow"):
            self.arranca(que)

    def arranca(self, que: str) -> None:
        p = self.vivos[que] = self.listos[que].pop(0)
        p.stdin.write(b"ya\n")
        p.stdin.flush()

    async def reinicia(self, que: str, senal: int = signal.SIGTERM) -> None:
        """Como `systemctl restart`: vuelve cuando el nuevo ha nacido."""
        para = self.reloj()
        self.vivos[que].send_signal(senal)
        await asyncio.to_thread(self.vivos[que].wait, 60)
        await self.reloj.hasta(self.reloj() + NACE_S)
        self.arranca(que)
        self.reinicios.append((que, para, self.reloj()))

    async def como_antes(self) -> None:
        for que in ("ws", "scalp", "orderflow"):
            await self.reinicia(que)

    async def en_dos_pasos(self, techo: float = 230.0) -> bool:
        """Lo que hace deploy-coinalyze (reinicia_plan), con su pregunta. Uno que no la tenga los reinicia seguidos."""
        if pregunta_del_desplegador(0) is None:
            await self.como_antes()
            return True
        await self.reinicia("orderflow")
        desde = int(self.reloj())
        while not (oye := await self.conn.fetchval(pregunta_del_desplegador(desde)) > 0) and self.reloj() - desde < techo:
            await self.reloj.hasta(self.reloj() + 3)
        for que in ("ws", "scalp"):
            await self.reinicia(que)
        return oye

    async def fotografia(self, cada: float = 10.0) -> None:
        """Lo que un lector veria cada `cada` segundos: los totales de 1 min y los cubos de 5 s de las dos tablas."""
        while True:
            t = self.reloj()
            foto = {}
            for mercado, (agg, rt) in TABLAS.items():
                foto[mercado, "1min"] = [tuple(x) for x in await self.conn.fetch(
                    f"SELECT left(symbol,3), exchange, ts, trade_count, covered_seconds, buy_vol_usd + sell_vol_usd FROM {agg}")]
                foto[mercado, "5s"] = [tuple(x) for x in await self.conn.fetch(
                    f"SELECT left(symbol,3), ts, trade_count FROM {rt} WHERE exchange='combined'")]
            self.fotos.append((t, foto))
            await self.reloj.hasta(t + cada)

    def cierra(self) -> None:
        for p in (*self.vivos.values(), *(p for ps in self.listos.values() for p in ps)):
            p.kill()
            p.wait()
            for tubo in (p.stdin, p.stdout):
                tubo.close()

    # --- lo que se mira
    async def minutos(self, hasta: int) -> dict[tuple[str, str, int], tuple[int, int, float] | None]:
        """(mercado, venue o combined o orderflow, minuto desde el del despliegue) -> (segundos, operaciones, dolares) de BTC; None, sin fila."""
        out = {}
        for i in range(-1, hasta):
            ts = datetime.fromtimestamp(self.m0 + 60 * i, UTC)
            for mercado, (agg, _) in TABLAS.items():
                for ex in ("binance", "bybit", "combined"):
                    r = await self.conn.fetchrow(f"SELECT covered_seconds, trade_count, buy_vol_usd + sell_vol_usd FROM {agg} "
                                                 "WHERE symbol LIKE 'BTC%' AND exchange=$1 AND ts=$2", ex, ts)
                    out[mercado, ex, i] = tuple(r) if r else None
            for v in VENUES:
                r = await self.conn.fetchrow("SELECT segundos, operaciones, 0::float8 FROM orderflow_cobertura WHERE symbol='BTC' AND venue=$1 AND ts=$2", v, ts)
                out["orderflow", v, i] = tuple(r) if r else None
        return out

    def mienten(self, minutos: dict) -> list:
        """Las filas que dicen 60 s y no traen lo que se opero."""
        malas = []
        for (mercado, ex, i), f in minutos.items():
            if f is None or f[0] != 60 or mercado == "orderflow":
                continue
            suyos = DE[mercado].values() if ex == "combined" else [DE[mercado][ex]]
            n, usd = map(sum, zip(*(del_minuto(v, "BTC", self.m0 + 60 * i) for v in suyos), strict=True))
            if f[1] != n or abs(f[2] - usd) > 1e-6 * usd:
                malas.append((mercado, ex, i, f, n, usd))
        return malas


class _Cubos:
    """Lo unico que flujo_ventana pregunta a la base con lo leido por delante: que cubos de 5 s hay en unos minutos. Aqui operan todas las monedas
    en todos: el que tiene total tiene las dos bolsas, y el que no, a nadie."""

    def __init__(self, filas: list) -> None:
        self.filas = filas

    async def fetch(self, _sql: str, _symbol: str, minutos: list[datetime], *_a) -> list[dict]:
        return [{"ts": ts, "binance": True, "bybit": True, "total": True} for ts, _ in self.filas if ts.replace(second=0) in minutos]


async def ventanas_sin_dato(fotos: list[tuple[float, dict]], mercado: str, moneda: str, t0: float, segundos: tuple[int, ...],
                      hasta: float = 3900.0, paso: float = 15.0) -> dict[int, float]:
    """Cuantos segundos, desde t0 y durante `hasta`, dice «sin dato» cada ventana de CAP-3 (app/flujo_ventana.py), leida como se leeria en
    vivo. Lo de antes de que arrancara el banco y lo de despues de la ultima foto se pone entero."""
    from app import flujo_ventana as fv

    t_ini = int(fotos[0][0]) // 60 * 60 + 60  # el minuto en que arrancaron, entero
    t_fin = fotos[-1][0]
    fuera = dict.fromkeys(segundos, 0.0)
    t = t0
    while t < t0 + hasta:
        foto = next(f for m, f in reversed(fotos) if m <= min(t, t_fin) or m == fotos[0][0])
        corte, vio = datetime.fromtimestamp(t, UTC), min(t, t_fin)
        filas = [(ts, n) for m, ts, n in foto[mercado, "5s"] if m == moneda and t_ini <= ts.timestamp()]
        totales = [(ts, n, s) for m, ex, ts, n, s, _ in foto[mercado, "1min"] if m == moneda and ex == "combined" and ts.timestamp() >= t_ini]
        hecho = int(t - max(segundos) - 300) // 60 * 60
        hay = max((x[0].timestamp() for x in filas), default=0.0)
        for a, b in ((hecho, t_ini), (int(hay) + 5 if vio < t else int(t), int(t))):
            filas += [(datetime.fromtimestamp(s, UTC), 10) for s in range(a, b, 5) if s + 5 <= t - 3]
        ultimo = max((x[0].timestamp() for x in totales), default=0.0)
        for a, b in ((hecho, t_ini), (int(ultimo) + 60 if vio < t else int(t), int(t - 185))):
            totales += [(datetime.fromtimestamp(s, UTC), 120, 60) for s in range(a // 60 * 60, b, 60)]
        filas = sorted(f for f in filas if f[0] <= corte)
        totales = sorted(x for x in totales if x[0] <= corte - timedelta(minutes=1))
        juicio = await fv.juzga(_Cubos(filas), TABLAS[mercado][1], moneda, segundos, corte, leido=fv.Leido(corte, filas, totales))
        for s in segundos:
            if not juicio.ventana(s).entera:
                fuera[s] += paso
        t += paso
    return fuera


if __name__ == "__main__":
    proceso()
