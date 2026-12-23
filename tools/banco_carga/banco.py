#!/usr/bin/env python3
"""T8a (fase 2, PR 13) · banco de carga del colector de orderflow.

    celda   una hora archivada (orderflow_cinta-<hora>Z.tsv.gz, como la deja tools/archivo/archiva.sh) reinyectada
            como Op ya normalizados en la costura del colector, Almacen.anade -> vuelca (app/orderflow.py), contra
            un cluster DESECHABLE propio (initdb en --dir, solo socket unix en su carpeta: nunca el postgres de la
            maquina) al ritmo original x --ritmo. El reloj del almacen es el de pared; la marca de cada operacion
            se comprime, ts' = T0 + (ts - h0) / ritmo: a x5 un minuto de pared lleva cinco de la cinta (sus ids,
            sus celdas y su cola), que es la carga que se quiere medir. Mide pico de RSS, cola, perdidas, filas/s,
            retraso de volcado, WAL y tamano de la base; al acabar para y borra el cluster.
    tramas  micro-banco de interpreta(): tramas por segundo por venue, con tramas rehechas desde la cinta con la
            forma de las grabadas en tests/test_orderflow.py (MUESTRAS).
    censo   filas por hora de una carpeta de cinta.

Lo que el banco NO es: el colector entero. No hay websockets ni json en la celda (el lector de TSV ocupa su sitio
en el mismo bucle; su tiempo sale aparte, `lector_s`), ni latido, poda ni vuelta horaria. Solo stdlib + asyncpg.
"""

from __future__ import annotations

import argparse
import asyncio
import contextlib
import gzip
import hashlib
import json
import os
import resource
import shutil
import signal
import statistics
import subprocess
import sys
import tempfile
import time
from collections import defaultdict
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(RAIZ))

import asyncpg  # noqa: E402

from app import conexiones  # noqa: E402
from app import orderflow as of  # noqa: E402

TANDA = 500  # filas por vuelta del lector antes de ceder el bucle al escritor
BD = "banco"


# --------------------------------------------------------------------------------------------- la hora
def _ms(ts: str, cache: dict[str, int]) -> int:
    """'2026-12-04 20:00:00.01+00' (COPY con la sesion en UTC) -> ms de epoch."""
    if not ts.endswith("+00"):
        raise ValueError(f"marca sin +00: {ts!r}")
    minuto = ts[:16]
    base = cache.get(minuto)
    if base is None:
        base = cache[minuto] = int(datetime.fromisoformat(minuto + ":00+00:00").timestamp()) * 1000
    frac = ts[20:-3] if len(ts) > 22 else ""
    return base + int(ts[17:19]) * 1000 + int((frac + "000")[:3])


def filas(hora: Path, minutos: int | None = None):
    """(ms, venue, activo, precio, base, usd, compra, id) de cada fila, en el orden del fichero (ORDER BY ts)."""
    cache: dict[str, int] = {}
    h0 = None
    with gzip.open(hora, "rt", encoding="ascii", newline="\n") as f:
        for linea in f:
            ts, venue, activo, precio, base, usd, compra, ident = linea.rstrip("\n").split("\t")
            ms = _ms(ts, cache)
            if h0 is None:
                h0 = ms // 3_600_000 * 3_600_000
            if minutos is not None and ms >= h0 + minutos * 60_000:
                return
            yield ms, venue, activo, precio, base, usd, compra == "t", ident


# --------------------------------------------------------------------------------------------- el cluster
def pg_bin() -> Path:
    if os.environ.get("BANCO_PG_BIN"):
        return Path(os.environ["BANCO_PG_BIN"])
    if shutil.which("initdb"):
        return Path(shutil.which("initdb")).parent  # type: ignore[arg-type]
    versiones = sorted(Path("/usr/lib/postgresql").glob("*/bin/initdb"), key=lambda p: int(p.parts[-3]))
    if not versiones:
        raise RuntimeError("no hay initdb (BANCO_PG_BIN)")
    return versiones[-1].parent


class Cluster:
    """initdb + pg_ctl en una carpeta propia; escucha solo en un socket unix dentro de ella (listen_addresses
    vacio), asi que el puerto no choca con nadie. Como root, los binarios corren como `postgres`."""

    def __init__(self, padre: Path, puerto: int) -> None:
        self.raiz = Path(tempfile.mkdtemp(prefix="banco-carga-", dir=padre))
        self.datos = self.raiz / "datos"
        self.puerto = puerto
        self.bin = pg_bin()
        self.como = ["runuser", "-u", "postgres", "--"] if os.geteuid() == 0 else []

    def _pg(self, *args: str) -> None:
        subprocess.run([*self.como, str(self.bin / args[0]), *args[1:]], check=True, stdout=subprocess.DEVNULL,
                       stderr=subprocess.PIPE, timeout=180)

    def arranca(self) -> None:
        if self.como:
            shutil.chown(self.raiz, "postgres")
        self._pg("initdb", "-D", str(self.datos), "-U", BD, "-A", "trust", "-E", "SQL_ASCII", "--locale=C")
        with (self.datos / "postgresql.conf").open("a") as f:
            f.write(f"port = {self.puerto}\nlisten_addresses = ''\nunix_socket_directories = '{self.raiz}'\n"
                    "max_connections = 20\n")
        self._pg("pg_ctl", "-D", str(self.datos), "-l", str(self.raiz / "pg.log"), "-w", "-t", "120", "start")

    def para(self) -> None:
        """Para y borra. Si el apagado rapido no contesta, inmediato; y si queda el postmaster, SIGKILL."""
        if (self.datos / "postmaster.pid").exists():
            for modo in ("fast", "immediate"):
                try:
                    self._pg("pg_ctl", "-D", str(self.datos), "-m", modo, "-w", "-t", "60", "stop")
                    break
                except (subprocess.SubprocessError, OSError):
                    continue
            with contextlib.suppress(OSError, ValueError):
                os.kill(int((self.datos / "postmaster.pid").read_text().split()[0]), signal.SIGKILL)
        shutil.rmtree(self.raiz, ignore_errors=True)

    async def conecta(self, base: str = BD) -> asyncpg.Connection:
        return await asyncpg.connect(host=str(self.raiz), port=self.puerto, user=BD, database=base)

    async def prepara(self) -> conexiones.Pool:
        adm = await self.conecta("postgres")
        try:
            await adm.execute(f"CREATE DATABASE {BD} TEMPLATE template0")
        finally:
            await adm.close()
        c = await self.conecta()
        try:
            await c.execute((RAIZ / "sql" / "schema.sql").read_text(encoding="utf-8"))
            await c.execute("SELECT ensure_temporal_partitions()")
        finally:
            await c.close()
        # Lo mismo que app.db.create_pool le da al colector (sin su identidad ni su catalogo, que escriben).
        return await conexiones.abre(
            espera_s=conexiones.ESPERA_COLECTOR_S,
            host=str(self.raiz), port=self.puerto, user=BD, database=BD, min_size=1, max_size=4,
            max_inactive_connection_lifetime=300, command_timeout=30,
            server_settings={"timezone": "UTC", "statement_timeout": "20s", "lock_timeout": "3s",
                             "idle_in_transaction_session_timeout": "30s", "application_name": "banco-carga"})


# --------------------------------------------------------------------------------------------- la celda
def _status(clave: str) -> float:
    for linea in Path("/proc/self/status").read_text().splitlines():
        if linea.startswith(clave + ":"):
            return int(linea.split()[1]) / 1024
    return float("nan")


def _ionice() -> str:
    with contextlib.suppress(OSError, subprocess.SubprocessError):
        return subprocess.run(["ionice", "-p", str(os.getpid())], capture_output=True, text=True,
                              timeout=5).stdout.strip()
    return "no se sabe"


def _pct(xs: list[float], q: float) -> float:
    return sorted(xs)[min(len(xs) - 1, int(q * len(xs)))] if xs else 0.0


class Celda:
    def __init__(self, hora: Path, ritmo: float, acelera: float, minutos: int | None, muestras: Path | None):
        self.hora, self.ritmo, self.efectivo, self.minutos = hora, ritmo, ritmo * acelera, minutos
        self.muestras = muestras
        self.inyectadas = 0
        self.lector_s = self.anade_s = 0.0
        self.atraso_max = 0.0
        self.vuelcas: list[float] = []
        self.fallidas = 0
        self.serie: list[tuple] = []
        self.acabada = False
        self.parar = asyncio.Event()

    async def inyecta(self, alm: of.Almacen, w0: float) -> float:
        """Cada fila entra cuando le toca (w0 + (ts - h0) / ritmo), en llamadas a anade por (venue, ms) como
        llegarian en una trama. Devuelve el instante de la ultima."""
        h0 = None
        lote: list[tuple] = []
        ultima = w0
        it = filas(self.hora, self.minutos)
        fila = next(it, None)
        while fila is not None:
            t = time.perf_counter()
            if h0 is None:
                h0 = fila[0] // 3_600_000 * 3_600_000
            ahora = time.time()
            n = 0
            while fila is not None and n < TANDA:
                ms_nuevo = int(w0 * 1000 + (fila[0] - h0) / self.efectivo)
                if ms_nuevo / 1000 > ahora:
                    break
                self.atraso_max = max(self.atraso_max, ahora - ms_nuevo / 1000)
                _, venue, activo, precio, base, usd, compra, ident = fila
                lote.append((venue, ms_nuevo, of.Op(activo, ms_nuevo, Decimal(precio), Decimal(base), Decimal(usd),
                                                    compra, ident)))
                n += 1
                fila = next(it, None)
            self.lector_s += time.perf_counter() - t
            t = time.perf_counter()
            i = 0
            while i < len(lote):
                j = i
                while j < len(lote) and lote[j][:2] == lote[i][:2]:
                    j += 1
                venue = lote[i][0]
                alm.coberturas[venue].abre(ahora)
                alm.anade(venue, [x[2] for x in lote[i:j]], ahora)
                i = j
            self.inyectadas += len(lote)
            if lote:
                ultima = ahora
            lote.clear()
            self.anade_s += time.perf_counter() - t
            if fila is None:
                break
            espera = int(w0 * 1000 + (fila[0] - h0) / self.efectivo) / 1000 - time.time()
            await asyncio.sleep(min(0.05, max(0.0, espera)) if n < TANDA else 0)
        return ultima

    async def escritor(self, pool: asyncpg.Pool, alm: of.Almacen, inicio: float) -> None:
        """El bucle de app.orderflow.escritor, cronometrado. Para entre dos vuelcas, no a mitad: el colector lo
        cancela, y una cancelacion durante el COMMIT de un lote de cinta lo deja en la cola y se repite (medido:
        20Z a x5, 2000 filas dos veces). Eso es del apagado, no de la carga, y la cuenta de (a) lo pide exacto."""
        while not self.parar.is_set():
            await asyncio.sleep(1.0)
            t = time.perf_counter()
            if not await of.vuelca(pool, None, alm, time.time(), inicio):
                self.fallidas += 1
            self.vuelcas.append(time.perf_counter() - t)

    async def muestrea(self, alm: of.Almacen, w0: float) -> None:
        f = self.muestras.open("w") if self.muestras else None
        try:
            if f:
                f.write("t_s\trss_mb\tcola_cinta\tcola_grandes\tminutos\tperdidas_cinta\tinyectadas\t"
                        "cinta_edad_s\tcierre_retraso_s\tcarga1\n")
            while True:
                ahora = time.time()
                edad = ahora - alm.cinta[0][0].timestamp() if alm.cinta else 0.0
                cierre = max(0.0, ahora - (alm.proximo_final + 60 + of.REESCRIBE_S))
                fila = (round(ahora - w0, 1), round(_status("VmRSS"), 1), len(alm.cinta), len(alm.grandes),
                        len(alm.minutos), alm.perdidas_cinta, self.inyectadas, round(edad, 2), round(cierre, 2),
                        os.getloadavg()[0], self.acabada)
                self.serie.append(fila)
                if f:
                    f.write("\t".join(map(str, fila[:-1])) + "\n")
                    if len(self.serie) % 10 == 0:
                        f.flush()
                await asyncio.sleep(1.0)
        finally:
            if f:
                f.close()

    async def corre(self, cluster: Cluster) -> dict:
        pool = await cluster.prepara()
        adm = await cluster.conecta()
        try:
            async with pool.acquire() as conn:
                pasos = {r["symbol"]: Decimal(r["paso"]) for r in await conn.fetch(
                    "SELECT symbol, paso::text AS paso FROM orderflow_paso")}
            wal0 = await adm.fetchval("SELECT pg_current_wal_lsn()")
            inicio = time.time()
            alm = of.Almacen(pasos, of.carga_config()["grandes_usd"], inicio)
            rss_base = _status("VmRSS")
            cpu0 = resource.getrusage(resource.RUSAGE_SELF)
            nice0, carga0 = os.getpriority(os.PRIO_PROCESS, 0), os.getloadavg()
            w0 = time.time()
            muestreo = asyncio.create_task(self.muestrea(alm, w0))
            escritor = asyncio.create_task(self.escritor(pool, alm, inicio))
            ultima = await self.inyecta(alm, w0)
            duracion = ultima - w0
            self.acabada = True
            # El apagado del colector (app/orderflow.py, _corre): cierra las conexiones, para el escritor y vuelca.
            parando = time.time()
            for venue in alm.coberturas:
                alm.cierra(venue, parando)
            self.parar.set()
            await escritor
            for _ in range(30):
                if await of.vuelca(pool, None, alm, time.time(), inicio, apagando=True) and not alm.cinta:
                    break
                self.fallidas += 1
            drenaje = time.time() - parando
            muestreo.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await muestreo
            cpu1 = resource.getrusage(resource.RUSAGE_SELF)
            cuenta = {t: await adm.fetchval(f"SELECT count(*) FROM {t}") for t in
                      ("orderflow_cinta", "orderflow_grande", "orderflow_celda", "orderflow_cobertura", "data_gap")}
            usd = await adm.fetchval("SELECT sum(usd)::text FROM orderflow_cinta")
            ids = await adm.fetchval("SELECT count(DISTINCT (venue, symbol, id)) FROM orderflow_cinta")
            wal = await adm.fetchval("SELECT pg_wal_lsn_diff(pg_current_wal_lsn(), $1::pg_lsn)", wal0)
            base_mb = await adm.fetchval("SELECT pg_database_size(current_database())") / 2**20
        finally:
            await adm.close()
            await pool.close()
        serie = [s for s in self.serie if not s[-1]]
        cargas = [s[9] for s in self.serie]
        rompe = []
        if alm.perdidas_cinta or alm.perdidas_grandes or alm.perdidos_minutos:
            t = next((s[0] for s in self.serie if s[5]), None)
            rompe.append(f"perdidas (cinta {alm.perdidas_cinta}, grandes {alm.perdidas_grandes}, minutos "
                         f"{alm.perdidos_minutos}) desde t={t} s")
        fuera = self.inyectadas - alm.descartadas - alm.duplicadas - alm.perdidas_cinta - cuenta["orderflow_cinta"]
        if fuera:
            rompe.append(f"{fuera} filas fuera de plazo o sin escribir")
        if self.atraso_max > 5:
            rompe.append(f"el lector va {self.atraso_max:.0f} s tarde (CPU)")
        if serie and len(serie) >= 10:
            decimo = max(1, len(serie) // 10)
            ini = statistics.mean(s[2] for s in serie[:decimo])
            fin = statistics.mean(s[2] for s in serie[-decimo:])
            if fin > 4 * max(ini, of.LOTE_FILAS):
                rompe.append(f"cola de cinta que crece: {ini:.0f} -> {fin:.0f} (primer/ultimo decimo)")
        if self.fallidas:
            rompe.append(f"{self.fallidas} vuelcas fallidas")
        return {
            "comando": " ".join(sys.argv), "app": of.__file__,
            "banco_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest()[:12], "hora": self.hora.name, "ritmo": self.ritmo,
            "ritmo_efectivo": self.efectivo, "minutos": self.minutos, "inyectadas": self.inyectadas,
            "duracion_s": round(duracion, 2), "drenaje_s": round(drenaje, 2),
            "rss_base_mb": round(rss_base, 1), "rss_pico_mb": round(_status("VmHWM"), 1),
            "rss_p50_mb": round(_pct([s[1] for s in serie], 0.5), 1),
            "cola_cinta_max": max((s[2] for s in self.serie), default=0),
            "cola_cinta_p50": _pct([s[2] for s in serie], 0.5),
            "cola_grandes_max": max((s[3] for s in self.serie), default=0),
            "minutos_max": max((s[4] for s in self.serie), default=0),
            "perdidas_cinta": alm.perdidas_cinta, "perdidas_grandes": alm.perdidas_grandes,
            "perdidos_minutos": alm.perdidos_minutos, "descartadas": alm.descartadas,
            "duplicadas": alm.duplicadas, "fuera_o_sin_escribir": fuera,
            "filas_base": cuenta, "cinta_usd": usd, "cinta_ids": ids, "filas_s": round(cuenta["orderflow_cinta"] / duracion, 1) if duracion else None,
            "cinta_edad_max_s": max((s[7] for s in self.serie), default=0),
            "cierre_retraso_max_s": max((s[8] for s in serie), default=0),
            "vuelca_p50_s": round(_pct(self.vuelcas, 0.5), 3), "vuelca_p99_s": round(_pct(self.vuelcas, 0.99), 3),
            "vuelca_max_s": round(max(self.vuelcas, default=0), 3), "vuelcas": len(self.vuelcas),
            "vuelcas_fallidas": self.fallidas, "atraso_lector_max_s": round(self.atraso_max, 2),
            "lector_s": round(self.lector_s, 1), "anade_s": round(self.anade_s, 1),
            "cpu_s": round(cpu1.ru_utime + cpu1.ru_stime - cpu0.ru_utime - cpu0.ru_stime, 1),
            "wal_mb": round(float(wal) / 2**20, 1), "base_mb": round(base_mb, 1),
            "carga_inicio": round(carga0[0], 2), "carga_media": round(statistics.mean(cargas), 2) if cargas else None,
            "carga_max": round(max(cargas, default=0), 2), "carga_fin": round(os.getloadavg()[0], 2),
            "nice_inicio": nice0, "nice_fin": os.getpriority(os.PRIO_PROCESS, 0), "ionice": _ionice(),
            "rompe": rompe or ["no rompe"], "raiz": str(cluster.raiz),
        }


def celda(a: argparse.Namespace) -> int:
    cluster = Cluster(Path(a.dir), a.puerto)

    def _termina(signum, _frame):
        raise KeyboardInterrupt(f"senal {signum}")

    signal.signal(signal.SIGTERM, _termina)
    try:
        cluster.arranca()
        res = asyncio.run(Celda(Path(a.hora), a.ritmo, a.acelera, a.minutos,
                                Path(a.muestras) if a.muestras else None).corre(cluster))
    finally:
        cluster.para()
    texto = json.dumps(res, ensure_ascii=False, indent=1)
    if a.salida:
        Path(a.salida).write_text(texto + "\n")
    print(texto)
    return 0


# --------------------------------------------------------------------------------------------- tramas
def _trama(venue: str, grupo: list[tuple]) -> str:
    """Las filas de un grupo (mismo venue, activo y ms) en el formato del venue: el de MUESTRAS."""
    m = of.MERCADOS[venue]
    ms, _, activo = grupo[0][:3]
    inst = m.instrumentos[activo]
    if venue in ("binance_spot", "binance_usdm"):
        _, _, _, p, b, _, compra, i = grupo[0]
        return json.dumps({"stream": f"{inst.lower()}@aggTrade", "data": {
            "e": "aggTrade", "E": ms, "s": inst, "a": int(i), "p": p, "q": b, "f": int(i), "l": int(i), "T": ms,
            "m": not compra, "M": True}}, separators=(",", ":"))
    if venue in ("bybit_spot", "bybit_linear"):
        return json.dumps({"topic": f"publicTrade.{inst}", "type": "snapshot", "ts": ms, "data": [
            {"T": ms, "s": inst, "S": "Buy" if c else "Sell", "v": b, "p": p, "L": "PlusTick", "i": i, "BT": False,
             "RPI": False, "seq": 0} for _, _, _, p, b, _, c, i in grupo]}, separators=(",", ":"))
    if venue in ("okx_spot", "okx_swap"):
        mult = m.multiplicador.get(activo, Decimal(1))
        return json.dumps({"arg": {"channel": "trades", "instId": inst}, "data": [
            {"instId": inst, "tradeId": i, "px": p, "sz": str(Decimal(b) / mult), "side": "buy" if c else "sell",
             "ts": str(ms), "count": "1", "source": "0", "seqId": 0} for _, _, _, p, b, _, c, i in grupo]},
            separators=(",", ":"))
    if venue == "coinbase_spot":
        _, _, _, p, b, _, compra, i = grupo[0]
        hora = datetime.fromtimestamp(ms / 1000, UTC).strftime("%Y-%m-%dT%H:%M:%S.%fZ")
        return json.dumps({"type": "match", "trade_id": int(i), "maker_order_id": "-", "taker_order_id": "-",
                           "side": "sell" if compra else "buy", "size": b, "price": p, "product_id": inst,
                           "sequence": 0, "time": hora}, separators=(",", ":"))
    if venue == "bitget_usdt":
        return json.dumps({"action": "update", "arg": {"instType": "USDT-FUTURES", "channel": "trade",
                                                       "instId": inst}, "data": [
            {"ts": str(ms), "price": p, "size": b, "side": "buy" if c else "sell", "tradeId": i}
            for _, _, _, p, b, _, c, i in grupo], "ts": ms}, separators=(",", ":"))
    # deribit_perp: numeros, no textos; amount en USD en los inversos.
    datos = ",".join(
        f'{{"timestamp":{ms},"price":{p},"direction":"{"buy" if c else "sell"}","index_price":{p},'
        f'"instrument_name":"{inst}","trade_seq":0,"amount":{u if inst in of.INVERSOS else b},"mark_price":{p},'
        f'"tick_direction":0,"trade_id":"{i}","contracts":1.0}}' for _, _, _, p, b, u, c, i in grupo)
    return (f'{{"jsonrpc":"2.0","method":"subscription","params":{{"channel":"trades.{inst}.100ms",'
            f'"data":[{datos}]}}}}')


def tramas(a: argparse.Namespace) -> int:
    """Las primeras --n filas de la hora, agrupadas en tramas (Binance y Coinbase: una operacion por trama; el
    resto: las del mismo activo y ms; Deribit: las de su cubo de 100 ms), y interpreta() sobre ellas en bucle
    durante --segundos por venue. Comprueba antes que cada trama devuelve sus operaciones."""
    por_venue: dict[str, list[str]] = defaultdict(list)
    ops_venue: dict[str, int] = defaultdict(int)
    grupo: list[tuple] = []

    def cierra() -> None:
        if grupo:
            por_venue[grupo[0][1]].append(_trama(grupo[0][1], grupo))
            ops_venue[grupo[0][1]] += len(grupo)
            grupo.clear()

    for n, fila in enumerate(filas(Path(a.hora))):
        if n >= a.n:
            break
        venue = fila[1]
        clave = (venue, fila[2], fila[0] // 100 if venue == "deribit_perp" else fila[0])
        uno = venue in ("binance_spot", "binance_usdm", "coinbase_spot")
        if grupo and (uno or (grupo[0][1], grupo[0][2],
                              grupo[0][0] // 100 if venue == "deribit_perp" else grupo[0][0]) != clave):
            cierra()
        grupo.append(fila)
    cierra()
    print("venue\ttramas\tops\tops_por_trama\ttramas_s\tops_s\tvueltas\tsegundos")
    for venue in sorted(por_venue):
        lista = por_venue[venue]
        if sum(len(of.interpreta(venue, r)) for r in lista) != ops_venue[venue]:
            raise SystemExit(f"{venue}: las tramas no devuelven sus {ops_venue[venue]} operaciones")
        vueltas, t0 = 0, time.perf_counter()
        while time.perf_counter() - t0 < a.segundos:
            for r in lista:
                of.interpreta(venue, r)
            vueltas += 1
        dt = time.perf_counter() - t0
        print(f"{venue}\t{len(lista)}\t{ops_venue[venue]}\t{ops_venue[venue] / len(lista):.2f}\t"
              f"{vueltas * len(lista) / dt:.0f}\t{vueltas * ops_venue[venue] / dt:.0f}\t{vueltas}\t{dt:.1f}")
    print(f"# carga1={os.getloadavg()[0]:.2f} nice={os.getpriority(os.PRIO_PROCESS, 0)} {_ionice()}")
    return 0


def ultimas(carpeta: Path) -> list[Path]:
    """Un fichero por hora de cinta: el de su version mas nueva (<hora>Z.vN.tsv.gz, tools/archivo/archiva.sh)."""
    horas: dict[str, tuple[int, Path]] = {}
    for f in carpeta.glob("orderflow_cinta-*.tsv.gz"):
        hora, _, v = f.name.removesuffix(".tsv.gz").partition(".v")
        horas[hora] = max(horas.get(hora, (0, f)), (int(v or 1), f))
    return [f for _, (_, f) in sorted(horas.items())]


def censo(a: argparse.Namespace) -> int:
    for hora in ultimas(Path(a.carpeta)):
        with gzip.open(hora, "rb") as f:
            print(f"{hora.name}\t{sum(1 for _ in f)}", flush=True)
    return 0


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = p.add_subparsers(dest="orden", required=True)
    c = sub.add_parser("celda")
    c.add_argument("--hora", required=True, help="orderflow_cinta-<hora>Z.tsv.gz")
    c.add_argument("--ritmo", type=float, required=True, help="1, 2, 5: veces el ritmo original")
    c.add_argument("--acelera", type=float, default=1.0, help="solo pruebas: multiplica el ritmo")
    c.add_argument("--minutos", type=int, help="solo los primeros N minutos de la hora")
    c.add_argument("--dir", default="/var/tmp", help="donde va el cluster (no un tmpfs: el WAL iria a RAM)")
    c.add_argument("--puerto", type=int, default=55433)
    c.add_argument("--salida", help="resumen JSON")
    c.add_argument("--muestras", help="serie por segundo (TSV)")
    t = sub.add_parser("tramas")
    t.add_argument("--hora", required=True)
    t.add_argument("--n", type=int, default=200_000)
    t.add_argument("--segundos", type=float, default=5.0)
    s = sub.add_parser("censo")
    s.add_argument("carpeta")
    a = p.parse_args()
    return {"celda": celda, "tramas": tramas, "censo": censo}[a.orden](a)


if __name__ == "__main__":
    sys.exit(main())
