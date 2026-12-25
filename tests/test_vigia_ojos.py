"""Fase 1, PR 3 (T5 A): el vigia de 140 con mas ojos. 2026-12-05 20:45Z dijo «0 problema(s)» con healthz degradado desde
hacia 1175 min. (a) nucleo puro con reloj plantado, una prueba por clave: dispara, en el borde no, y sin poder leerla sin
juzgar; (b) pasada() con dobles de borde de forma real (healthz de la serie de 143, texto de systemctl show con
MemoryMax=infinity, /proc/meminfo); (c) sin API_INTERNAL_TOKEN, sin juzgar y dicho en el diario, y el token no sale en
nada de lo que el vigia escribe; (d) healthz informa del latido del vigia y no cambia su status. Dobles: sin base.
"""

from __future__ import annotations

import inspect
import json
import pathlib
import subprocess
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import asyncpg
import httpx
import pytest

from app import api
from app.bot import vigia
from app.rutas import operacion as rutas_operacion

AHORA = datetime(2026, 12, 7, 6, 2, tzinfo=UTC)
DEGRADADO = json.loads((pathlib.Path(__file__).parent / "fixtures" / "healthz_degradado_20261204.json").read_text())["h"]
TOPE_SCALP = 536870912  # MemoryMax de coinalyze-scalp en 140: 512M
VIVO = {"ActiveState": "active", "SubState": "running", "Result": "success"}
# Los helpers aguantan el vigia de main (sin ojos): asi las pruebas caen alli por el sintoma (no avisa, no dice sin juzgar),
# no por un nombre que falta.
UNIDADES = ("coinalyze-api", "coinalyze-ingest", "coinalyze-ws", "coinalyze-scalp", "coinalyze-daily", "coinalyze-libro",
            "coinalyze-orderflow", "coinalyze-derivados", "coinalyze-bot", "postgresql@17-main", "nginx")
SIN_TOKEN = getattr(vigia, "SIN_TOKEN", "sin API_INTERNAL_TOKEN")


def _ojos_kw(f, **kw) -> dict:
    return {k: v for k, v in kw.items() if k in inspect.signature(f).parameters}


def show(activa: str = "active", sub: str = "running", result: str = "success", n: int = 0, actual: str = "73400320",
         tope: str = "infinity") -> str:
    """El texto de `systemctl show <u> -p ...` (una linea Clave=valor por propiedad, en el orden de systemd, no el de -p)."""
    return (f"Result={result}\nNRestarts={n}\nMemoryCurrent={actual}\nMemoryMax={tope}\nLoadState=loaded\n"
            f"ActiveState={activa}\nSubState={sub}\n")


def sano() -> dict:
    """Unos ojos que lo ven todo bien (la forma de lee_ojos)."""
    return {"api": True, "healthz": {"status": "ok"}, "causa_api": None,
            "unidades": {u: dict(ln.split("=", 1) for ln in show().splitlines()) for u in UNIDADES},
            "host": {"MemTotal": 8388608, "MemAvailable": 7549747, "SwapTotal": 1048576, "SwapFree": 838861},
            "despliegue": {"ts": "2026-12-06T10:00:00Z", "resultado": "ok"}, "causa_despliegue": None}


def juzga(pasadas: list[tuple[datetime, dict]]) -> tuple[dict, dict]:
    """-> (problemas, sin_leer) de la ultima de una serie de pasadas, con la memoria encadenada como en pasada()."""
    m = None
    for ahora, o in pasadas:
        m = vigia.recuerda(ahora, o, m) if hasattr(vigia, "recuerda") else None
    ahora, o = pasadas[-1]
    return (vigia.problemas(ahora, VIVO, None, None, ahora, True, True, None, **_ojos_kw(vigia.problemas, ojos=o, memoria=m)),
            vigia.sin_leer(10**12, None, ahora, False, False, **_ojos_kw(vigia.sin_leer, ojos=o)))


def con(o: dict, **cambios) -> dict:
    return o | cambios


def unidad(o: dict, u: str, **props) -> dict:
    return o | {"unidades": o["unidades"] | {u: o["unidades"][u] | props}}


# (a) ----------------------------------------------------------------------------------------------------------------


def test_a_healthz():
    mal = con(sano(), healthz=DEGRADADO)
    p, _ = juzga([(AHORA, mal), (AHORA + timedelta(minutes=16), mal)])
    assert "healthz" in p and "scalp" in p["healthz"] and "16 min" in p["healthz"]
    p, _ = juzga([(AHORA, mal), (AHORA + timedelta(minutes=15), mal)])
    assert "healthz" not in p  # «mas de» 15 min
    p, s = juzga([(AHORA, con(sano(), api=None, healthz=None, causa_api=SIN_TOKEN))])
    assert "healthz" not in p and "healthz" in s


CORTA = "funding_rate@binance BTC 18/288 desde 12-17 07:05Z"


def ciclo(nombre: str, cortas: str | None = None, **cambios) -> dict:
    """La fila de un ciclo de la ingesta como la da healthz; ``cortas`` None: vino entera (o es un release anterior)."""
    corta = f"corta={cortas}," if cortas else ""
    detalle = f"feed={nombre},source_cutoff=2026-12-18T00:00:00+00:00,coverage=54/4320,missing=4266,{corta}sources=y,rows=1"
    return {"service": f"ingest:{nombre}", "status": "ok", "detail": detalle, "lag_seconds": 60.0} | cambios


ARRANCA = {"status": "degraded", "detail": "collector starting; awaiting successful cycle"}
ERROR = {"status": "error", "detail": "CoinalyzeError: feed=metrics_5m,corta=falsa 0/288,x=1"}


def ingesta(metricas: dict, ohlcv: dict | None = None, estado: str = "ok") -> dict:
    metricas, ohlcv = ciclo("metrics_5m") | metricas, ciclo("ohlcv_1m") | (ohlcv or {})
    resumen = {"service": "ingest", "status": estado, "detail": f"metrics_5m={metricas['status']}:{metricas['detail']}", "lag_seconds": 60.0}
    return con(sano(), healthz={"status": estado, "services": [resumen, metricas, ohlcv]})


def con_proveedor(cortas: str | None) -> dict:
    """healthz en ok con la respuesta corta en el detalle del ciclo de metricas."""
    return ingesta(ciclo("metrics_5m", cortas))


def test_a_proveedor():
    """L5b-R2: una respuesta corta sostenida se avisa con su texto, y healthz no: el dato esta."""
    mal, bien = con_proveedor(CORTA), con_proveedor(None)
    p, _ = juzga([(AHORA, mal), (AHORA + timedelta(minutes=8), mal), (AHORA + timedelta(minutes=16), mal)])
    assert list(p) == ["proveedor"] and p["proveedor"].endswith(CORTA) and "desde hace 16 min (06:02Z)" in p["proveedor"]
    assert juzga([(AHORA, mal), (AHORA + timedelta(minutes=15), mal)])[0] == {}  # «mas de» 15 min
    # Un ok en medio corta la racha; no poder leer healthz ni la corta ni resuelve.
    m16, m8 = AHORA + timedelta(minutes=16), AHORA + timedelta(minutes=8)
    assert juzga([(AHORA, mal), (m8, bien), (m16, mal)])[0] == {}
    ciego = con(sano(), api=False, healthz=None, causa_api="HTTP 502")
    m5 = AHORA + timedelta(minutes=5)  # HAL-2 (L5B3-N1): entre dos cortas de la misma racha no pasan mas de 15 min
    assert "proveedor" in juzga([(AHORA, mal), (m5, mal), (m8, ciego), (m16, mal)])[0]
    p, s = juzga([(AHORA, mal), (m16, ciego)])
    assert "proveedor" not in p and "proveedor" in s


@pytest.mark.parametrize("h", [
    con_proveedor(None),  # respuesta entera, o un release anterior, que no dice corta=
    ingesta({"service": "ingest:liquidations_history", "detail": ciclo("x", CORTA)["detail"]}),
    ingesta({"detail": None}), ingesta(ERROR), ingesta(ARRANCA, ARRANCA), ingesta({"lag_seconds": 901.0, "detail": ciclo("x", CORTA)["detail"]}),
    con(sano(), healthz={"status": "ok", "services": [{"service": "proveedor", "status": "degraded",
                                                       "detail": f"metrics_5m=degraded:{CORTA};ohlcv_1m=ok:respuesta entera"}]}),
    con(sano(), healthz={"status": "ok", "services": None}), sano()])
def test_a_proveedor_sin_respuesta_corta_no_dice_nada(h):
    h = h | {"healthz": h["healthz"] | {"status": "ok"}}
    assert juzga([(AHORA + timedelta(minutes=m), h) for m in range(0, 125, 5)])[0] == {}


def _claves(tramos: list[tuple[int, dict]], hasta: int) -> dict[int, list[str]]:
    """Pasadas cada 5 min encadenadas; ``tramos``: desde que minuto se ve cada healthz. -> {minuto: claves en pie}."""
    m, salida = None, {}
    for t in range(0, hasta + 1, 5):
        o = next(h for desde, h in reversed(tramos) if t >= desde)
        ahora = AHORA + timedelta(minutes=t)
        m = json.loads(json.dumps(vigia.recuerda(ahora, o, m)))  # de una pasada a otra va por estado.json
        salida[t] = sorted(vigia._ojos(ahora, o, m))
    return salida


def _en_pie(claves: dict[int, list[str]], clave: str = "proveedor") -> list[int]:
    return [t for t, k in claves.items() if clave in k]


def test_a_proveedor_los_dos_ciclos_a_la_vez():
    """Con tres series cada uno, lo mas largo que escriben (tests/test_l5b_latido_parcial.py), el aviso los trae enteros."""
    activos = ("BTC", "ETH", "SOL")
    metricas = "|".join(f"liquidations@binance {a} 100/888 de lo guardado desde 12-17 07:05Z" for a in activos) + "|y 15 mas"
    ohlcv = "|".join(f"ohlcv_1min@binance {a} 35/40 desde 12-18 05:56Z" for a in activos)
    h = ingesta(ciclo("metrics_5m", metricas), ciclo("ohlcv_1m", ohlcv))
    p, _ = juzga([(AHORA + timedelta(minutes=m), h) for m in (0, 8, 16)])
    assert p["proveedor"].endswith(f": {metricas}; {ohlcv}")


def test_a_proveedor_entera_en_medio_empieza_la_cuenta_otra_vez():
    corta, entera = con_proveedor(CORTA), con_proveedor(None)
    assert _en_pie(_claves([(0, corta), (10, entera), (15, corta)], 40)) == [35, 40]  # desde el 15, no desde el 0


@pytest.mark.parametrize("no_se_sabe", [ingesta(ERROR, estado="degraded"), ingesta(ARRANCA, ARRANCA, "degraded"), ingesta(ERROR, ARRANCA, "degraded")])
def test_a_proveedor_un_error_o_un_arranque_ni_empieza_ni_corta_la_racha(no_se_sabe):
    corta, entera = con_proveedor(CORTA), con_proveedor(None)
    # Antes de avisar: la racha sigue, pero no se avisa en una pasada que no la ve.
    assert _en_pie(_claves([(0, corta), (15, no_se_sabe), (25, corta)], 25)) == [25]
    # Avisado: se queda en pie, y se cierra con la primera respuesta entera.
    assert _en_pie(_claves([(0, corta), (25, no_se_sabe), (35, entera)], 60)) == [20, 25, 30]
    # Y nunca lo abre solo.
    assert _en_pie(_claves([(0, no_se_sabe)], 60)) == []


def test_a_proveedor_un_ciclo_en_error_no_calla_la_corta_del_otro():
    h = ingesta(ciclo("metrics_5m", CORTA), {**ERROR}, "degraded")
    assert _en_pie(_claves([(0, h)], 30)) == [20, 25, 30]


@pytest.mark.parametrize("para", ["sin_latir", "en_error"])
def test_a_proveedor_si_la_ingesta_se_para_queda_su_aviso_y_este_se_cierra(para):
    """La fila se queda con corta= puesta y nadie la reescribe: sin latir en 15 min ya no cuenta, y a los 15 siguientes se
    cierra. healthz ya esta en pie para entonces, y se queda."""
    corta = con_proveedor(CORTA)
    def parada(minutos: int) -> dict:
        viejo = {"lag_seconds": 60.0 * minutos}
        return ingesta(ERROR, ERROR, "degraded") if para == "en_error" else ingesta(ciclo("metrics_5m", CORTA) | viejo, viejo, "degraded")

    claves = _claves([(0, corta), *((30 + t, parada(t)) for t in range(5, 125, 5))], 150)
    assert _en_pie(claves) == list(range(20, (45 if para == "en_error" else 60) + 1, 5))
    assert _en_pie(claves, "healthz") == list(range(55, 151, 5))


def test_a_proveedor_una_fila_de_justo_15_min_aun_cuenta():
    for segundos, texto in ((900.0, CORTA), (900.1, None)):
        assert vigia.respuesta_corta(ingesta(ciclo("metrics_5m", CORTA, lag_seconds=segundos))["healthz"]) == texto


def test_a_proveedor_vuelta_al_release_anterior_se_cierra():
    """El de antes escribe el mismo detalle sin corta=."""
    assert _en_pie(_claves([(0, con_proveedor(CORTA)), (30, con_proveedor(None))], 60)) == [20, 25]


def test_el_reloj_hacia_atras_no_retrasa_los_avisos():
    """El comienzo de una racha que queda en el futuro es ahora: sin eso, el aviso esperaria a que el reloj lo alcanzara."""
    mal = con_proveedor(CORTA)
    mal = unidad(mal | {"healthz": mal["healthz"] | {"status": "degraded"}}, "coinalyze-ws", ActiveState="inactive")
    atras = AHORA - timedelta(hours=3)
    p, _ = juzga([(AHORA, mal), (atras, mal), (atras + timedelta(minutes=15), mal)])
    assert set(p) == {"unidad:coinalyze-ws"}
    p, _ = juzga([(AHORA, mal), *((atras + timedelta(minutes=m), mal) for m in (0, 8, 16))])
    assert set(p) == {"healthz", "proveedor", "unidad:coinalyze-ws"} and "desde hace 16 min (03:02Z)" in p["proveedor"]
    # Y si al volver atras no se sabe como vino la respuesta, no queda nada de antes.
    m = vigia.recuerda(atras, ingesta(ERROR), vigia.recuerda(AHORA, mal, None))
    assert [m[k] for k in m if k.startswith("proveedor")] == [None] * 3


def test_a_api():
    caida = con(sano(), api=False, healthz=None, causa_api="sin respuesta HTTP de la API (ConnectError)")
    p, _ = juzga([(AHORA, caida), (AHORA + timedelta(minutes=5), caida)])
    assert "api" in p and "2 pasadas" in p["api"]
    p, _ = juzga([(AHORA, caida)])
    assert "api" not in p
    p, s = juzga([(AHORA, con(sano(), api=None, healthz=None, causa_api=SIN_TOKEN))])
    assert "api" not in p and "api" in s


def test_a_unidad():
    p, _ = juzga([(AHORA, unidad(sano(), "coinalyze-ws", ActiveState="failed", SubState="failed", Result="exit-code"))])
    assert "unidad:coinalyze-ws" in p and "failed" in p["unidad:coinalyze-ws"]
    parada = unidad(sano(), "postgresql@17-main", ActiveState="inactive", SubState="dead", MemoryCurrent="[not set]")
    p, _ = juzga([(AHORA, parada), (AHORA + timedelta(minutes=10), parada)])
    assert "unidad:postgresql@17-main" in p
    p, _ = juzga([(AHORA, parada), (AHORA + timedelta(minutes=9), parada)])
    assert "unidad:postgresql@17-main" not in p  # lo que dura un despliegue parado no avisa
    p, s = juzga([(AHORA, sano() | {"unidades": sano()["unidades"] | {"nginx": None}})])
    assert "unidad:nginx" not in p and "unidad:nginx" in s


def test_a_unidad_del_bot_dice_lo_mismo_que_hoy():
    """La clave «unidad» (coinalyze-bot) no cambia: ni su texto ni una unidad:coinalyze-bot repetida."""
    caido = {"ActiveState": "failed", "SubState": "failed", "Result": "exit-code"}
    o = unidad(sano(), "coinalyze-bot", ActiveState="failed")
    hoy = vigia.problemas(AHORA, caido, "exit-code", None, AHORA, True, True, None)
    p = vigia.problemas(AHORA, caido, "exit-code", None, AHORA, True, True, None,
                        **_ojos_kw(vigia.problemas, ojos=o, memoria=vigia.recuerda(AHORA, o, None) if hasattr(vigia, "recuerda") else None))
    assert p["unidad"] == hoy["unidad"] and "unidad:coinalyze-bot" not in p


def test_a_reinicios():
    serie = [(AHORA + timedelta(minutes=10 * i), unidad(sano(), "coinalyze-libro", NRestarts=str(n))) for i, n in enumerate((0, 1, 2, 3))]
    p, _ = juzga(serie)
    assert "reinicios:coinalyze-libro" in p and "3 veces" in p["reinicios:coinalyze-libro"]
    p, _ = juzga(serie[:3])
    assert "reinicios:coinalyze-libro" not in p  # 2 en una hora
    p, _ = juzga([(AHORA, unidad(sano(), "coinalyze-libro", NRestarts="0")),
                  (AHORA + timedelta(minutes=61), unidad(sano(), "coinalyze-libro", NRestarts="3"))])
    assert "reinicios:coinalyze-libro" not in p  # fuera de la hora
    p, s = juzga([(AHORA, sano() | {"unidades": sano()["unidades"] | {"coinalyze-libro": None}})])
    assert "reinicios:coinalyze-libro" not in p and "reinicios:coinalyze-libro" in s


def test_a_memoria():
    p, _ = juzga([(AHORA, unidad(sano(), "coinalyze-scalp", MemoryMax=str(TOPE_SCALP), MemoryCurrent=str(TOPE_SCALP * 85 // 100 + 1)))])
    assert "memoria:coinalyze-scalp" in p
    p, _ = juzga([(AHORA, unidad(sano(), "coinalyze-scalp", MemoryMax=str(TOPE_SCALP), MemoryCurrent=str(TOPE_SCALP * 84 // 100)))])
    assert "memoria:coinalyze-scalp" not in p
    p, s = juzga([(AHORA, unidad(sano(), "coinalyze-api", MemoryMax="infinity", MemoryCurrent=str(8 * 2**30)))])
    assert "memoria:coinalyze-api" not in p and "memoria:coinalyze-api" not in s  # sin tope no se juzga
    p, s = juzga([(AHORA, unidad(sano(), "coinalyze-scalp", MemoryMax=str(TOPE_SCALP), MemoryCurrent="[not set]"))])
    assert "memoria:coinalyze-scalp" not in p and "memoria:coinalyze-scalp" in s


def test_a_memoria_host():
    p, _ = juzga([(AHORA, con(sano(), host={"MemTotal": 8388608, "MemAvailable": 838860, "SwapTotal": 1048576, "SwapFree": 838861}))])
    assert "memoria_host" in p and "MemAvailable 10 %" in p["memoria_host"]
    p, _ = juzga([(AHORA, con(sano(), host={"MemTotal": 8388608, "MemAvailable": 838861, "SwapTotal": 1048576, "SwapFree": 262144}))])
    assert "memoria_host" not in p  # en el borde de los dos
    p, _ = juzga([(AHORA, con(sano(), host={"MemTotal": 8388608, "MemAvailable": 8000000, "SwapTotal": 1048576, "SwapFree": 262143}))])
    assert "swap libre" in p["memoria_host"]
    p, s = juzga([(AHORA, con(sano(), host=None))])
    assert "memoria_host" not in p and "memoria_host" in s


def test_a_despliegue():
    r = {"ts": "2026-12-07T05:40:00Z", "candidato": "bc5a5511aaaa", "anterior": "901e611bbbb", "resultado": "critico",
         "motivo": "smoke: api degraded", "tolerados": []}
    p, _ = juzga([(AHORA, con(sano(), despliegue=r))])
    assert list(k for k in p if k.startswith("despliegue")) == ["despliegue:critico:2026-12-07T05:40:00Z"]
    p, _ = juzga([(AHORA, con(sano(), despliegue=r | {"resultado": "ok"}))])
    assert not any(k.startswith("despliegue") for k in p)
    p, s = juzga([(AHORA, con(sano(), despliegue=None, causa_despliegue="no existe /var/lib/coinalyze/ultimo-despliegue.json"))])
    assert not any(k.startswith("despliegue") for k in p) and "despliegue" in s
    avisado = {"despliegue:critico:x": (AHORA - vigia.DESPLIEGUE_REPITE).isoformat()}
    assert vigia.repite(AHORA, {"despliegue:critico:x": "t"}, {"despliegue:critico:x": "t"}, avisado) == {}
    avisado = {"despliegue:critico:x": (AHORA - vigia.DESPLIEGUE_REPITE + timedelta(minutes=1)).isoformat()}
    assert vigia.repite(AHORA, {"despliegue:critico:x": "t"}, {"despliegue:critico:x": "t"}, avisado) != {}
    assert "despliegue:critico:x" in vigia.inciertos({"despliegue:critico:x": "t"}, frozenset({"despliegue"}))


# (b) ----------------------------------------------------------------------------------------------------------------


class _Db:
    def __init__(self, reloj: dict) -> None:
        self.reloj, self.escrito = reloj, []

    async def fetchval(self, sql: str, *_a):
        if "SELECT ts FROM bot_estado" in sql:
            return self.reloj["ahora"] - timedelta(minutes=1)
        if "orderflow" in sql:
            return self.reloj["ahora"] - timedelta(minutes=1)
        return True if "EXISTS" in sql else None

    async def execute(self, *a):
        self.escrito.append(repr(a))

    async def close(self):
        return None


class Banco:
    """Los bordes de una pasada: la API y Telegram (httpx), systemctl, /proc/meminfo, el fichero del despliegue y la base."""

    def __init__(self, tmp: pathlib.Path, monkeypatch, entorno: dict | None = None) -> None:
        self.tmp, self.enviados, self.escrito, self.cabeceras = tmp, [], [], []
        self.reloj = {"ahora": AHORA}
        self.healthz: dict | Exception = {"status": "ok"}
        self.systemd: dict[str, str] = {u: show() for u in UNIDADES}
        self.base: Exception | None = None
        self.entorno = {"TELEGRAM_BOT_TOKEN": "1:p", "TELEGRAM_CHAT_ID": "-1", "BOT_INFORMES": str(tmp),
                        "API_INTERNAL_TOKEN": "tok-de-prueba"} if entorno is None else entorno
        self.meminfo(8388608, 7549747, 1048576, 838861)
        self.despliegue({"ts": "2026-12-06T10:00:00Z", "candidato": "a" * 40, "anterior": "b" * 40, "resultado": "ok",
                         "motivo": "", "tolerados": []})
        monkeypatch.setattr(vigia, "MEMINFO", tmp / "meminfo", raising=False)
        monkeypatch.setattr(vigia, "DESPLIEGUE", tmp / "ultimo-despliegue.json", raising=False)
        monkeypatch.setattr(vigia.subprocess, "run", self.run)

    def run(self, argv, **_k):
        assert argv[:2] == ["systemctl", "show"]
        return subprocess.CompletedProcess(argv, 0, stdout=self.systemd.get(argv[2], ""), stderr="")

    def meminfo(self, total: int, disponible: int, swap: int, swap_libre: int) -> None:
        (self.tmp / "meminfo").write_text(f"MemTotal:        {total} kB\nMemFree:          412000 kB\nMemAvailable:    {disponible} kB\n"
                                          f"Buffers:           30000 kB\nSwapCached:            0 kB\nSwapTotal:       {swap} kB\n"
                                          f"SwapFree:        {swap_libre} kB\n")

    def despliegue(self, r: dict) -> None:
        (self.tmp / "ultimo-despliegue.json").write_text(json.dumps(r))

    def responde(self, r: httpx.Request) -> httpx.Response:
        if r.url.host == "api.telegram.org":
            self.enviados.append(json.loads(r.content)["text"])
            return httpx.Response(200, json={"ok": True})
        self.cabeceras.append(dict(r.headers))
        if isinstance(self.healthz, Exception):
            raise self.healthz
        return httpx.Response(200, json=self.healthz)

    async def pasada(self, minutos: float) -> dict:
        self.reloj["ahora"] = AHORA + timedelta(minutes=minutos)

        async def conecta():
            if self.base is not None:
                raise self.base
            db = _Db(self.reloj)
            db.escrito = self.escrito
            return db

        async with httpx.AsyncClient(transport=httpx.MockTransport(self.responde)) as http:
            return await vigia.pasada(self.entorno, http, VIVO, conecta, self.tmp / "estado.json", self.reloj["ahora"],
                                      disco_libre=10**12, orderflow=True, **_ojos_kw(vigia.pasada, ojos=True))

    def alertas(self) -> list[str]:
        return [t for t in self.enviados if "resuelto" not in t.lower()]


async def test_b1_healthz_degradado_16_min(tmp_path, monkeypatch):
    b = Banco(tmp_path, monkeypatch)
    await b.pasada(0)
    b.healthz = DEGRADADO
    for t in (5, 10, 15, 20):
        p = await b.pasada(t)
    assert "healthz" not in p["notificados"] and not b.alertas()  # degradado desde el minuto 5: 15 min
    p = await b.pasada(21)
    p = await b.pasada(26)
    assert len(b.alertas()) == 1 and "scalp" in b.alertas()[0] and "healthz" in p["notificados"]
    assert b.cabeceras[-1]["x-internal-token"] == "tok-de-prueba"


async def test_b1_proveedor_corto_avisa_una_vez_y_se_cierra(tmp_path, monkeypatch):
    b = Banco(tmp_path, monkeypatch)
    await b.pasada(0)
    b.healthz = con_proveedor(CORTA)["healthz"]
    for t in (5, 10, 15, 20):
        await b.pasada(t)
    assert not b.alertas()
    for t in (21, 26, 31):
        p = await b.pasada(t)
    assert len(b.alertas()) == 1 and CORTA in b.alertas()[0] and list(p["notificados"]) == ["proveedor"]
    b.healthz = None  # la API no contesta: ni se repite ni se da por resuelto
    p = await b.pasada(33)
    assert "proveedor" in p["notificados"]
    enviados = len(b.enviados)
    b.healthz = con_proveedor(None)["healthz"]
    p = await b.pasada(36)
    assert "proveedor" not in p["notificados"] and len(b.enviados) == enviados + 1


async def test_b2_api_parada_dos_pasadas(tmp_path, monkeypatch):
    b = Banco(tmp_path, monkeypatch)
    await b.pasada(0)
    b.healthz = httpx.ConnectError("Connection refused")
    p = await b.pasada(5)
    assert not b.alertas() and "healthz" in p["sin_juzgar"]
    for t in (10, 15):
        p = await b.pasada(t)
    assert len(b.alertas()) == 1 and "api" in p["notificados"] and "ConnectError" in b.alertas()[0]
    b.healthz = {"status": "ok"}
    p = await b.pasada(20)
    assert "api" not in p["notificados"] and "resuelto" in b.enviados[-1].lower()


async def test_b3_base_caida(tmp_path, monkeypatch):
    b = Banco(tmp_path, monkeypatch)
    await b.pasada(0)
    b.base = ConnectionRefusedError(111, "Connect call failed ('127.0.0.1', 5432)")
    b.systemd["postgresql@17-main"] = show("inactive", "dead", actual="[not set]")
    p = await b.pasada(5)
    assert "base" in p["notificados"] and "unidad:postgresql@17-main" not in p["problemas"]
    for t in (10, 15, 20):
        p = await b.pasada(t)
    assert "unidad:postgresql@17-main" in p["notificados"] and len(b.alertas()) == 2


async def test_b4_unidad_failed(tmp_path, monkeypatch):
    b = Banco(tmp_path, monkeypatch)
    await b.pasada(0)
    b.systemd["coinalyze-ws"] = show("failed", "failed", "exit-code", actual="[not set]")
    await b.pasada(5)
    p = await b.pasada(10)
    assert "unidad:coinalyze-ws" in p["notificados"] and len(b.alertas()) == 1


async def test_b5_memoria_al_90(tmp_path, monkeypatch):
    b = Banco(tmp_path, monkeypatch)
    await b.pasada(0)
    b.systemd["coinalyze-scalp"] = show(actual=str(TOPE_SCALP * 9 // 10), tope=str(TOPE_SCALP))
    await b.pasada(5)
    p = await b.pasada(10)
    assert "memoria:coinalyze-scalp" in p["notificados"] and len(b.alertas()) == 1 and "90 %" in b.alertas()[0]


async def test_b6_despliegue_critico_y_su_repeticion(tmp_path, monkeypatch):
    b = Banco(tmp_path, monkeypatch)
    await b.pasada(0)
    b.despliegue({"ts": "2026-12-07T06:05:00Z", "candidato": "c" * 40, "anterior": "d" * 40, "resultado": "critico",
                  "motivo": "rollback failed: smoke", "tolerados": ["ws"]})
    await b.pasada(5)
    await b.pasada(10)
    assert len(b.alertas()) == 1 and "CRITICO" in b.alertas()[0]
    await b.pasada(5 + 6 * 60 - 5)
    assert len(b.alertas()) == 1
    await b.pasada(5 + 6 * 60)
    await b.pasada(5 + 6 * 60 + 5)
    assert len(b.alertas()) == 2  # otra vez a las 6 h, y una sola
    b.despliegue({"ts": "2026-12-07T12:30:00Z", "candidato": "e" * 40, "anterior": "d" * 40, "resultado": "ok", "motivo": "", "tolerados": []})
    p = await b.pasada(5 + 6 * 60 + 10)
    assert not any(k.startswith("despliegue") for k in p["notificados"]) and len(b.alertas()) == 2


async def test_b_sano_no_avisa(tmp_path, monkeypatch):
    b = Banco(tmp_path, monkeypatch)
    for t in (0, 5):
        p = await b.pasada(t)
    assert not b.enviados and p["problemas"] == {} and not [k for k in p["sin_juzgar"] if k in ("api", "healthz")]
    assert vigia.UNIDADES == UNIDADES and not [k for k in p["sin_juzgar"] if k.split(":")[0] in ("unidad", "reinicios", "memoria")]


# (c) ----------------------------------------------------------------------------------------------------------------


async def test_c_sin_token_sin_juzgar_y_el_diario_lo_dice(tmp_path, monkeypatch):
    b = Banco(tmp_path, monkeypatch, {"TELEGRAM_BOT_TOKEN": "1:p", "TELEGRAM_CHAT_ID": "-1", "BOT_INFORMES": str(tmp_path)})
    for t in (0, 5, 10, 20, 30):
        p = await b.pasada(t)
    assert {"api", "healthz"} <= set(p["sin_juzgar"]) and not b.enviados and not b.cabeceras
    assert not [k for k in p["problemas"] if k in ("api", "healthz")]
    assert "sin API_INTERNAL_TOKEN" in vigia.linea_diario(p)
    assert "sin API_INTERNAL_TOKEN" not in vigia.linea_diario(p | {"sin_juzgar": {}})


async def test_c_el_token_no_sale_en_nada_de_lo_que_escribe(tmp_path, monkeypatch, capsys):
    plantado = "PLANTADO-tk-7f3a91c0"
    e = {"TELEGRAM_BOT_TOKEN": "1:p", "TELEGRAM_CHAT_ID": "-1", "BOT_INFORMES": str(tmp_path), "API_INTERNAL_TOKEN": plantado}
    b = Banco(tmp_path, monkeypatch, e)
    await b.pasada(0)
    b.healthz = httpx.ConnectError(f"fallo con cabecera X-Internal-Token: {plantado}")  # un error que lo lleva dentro
    for t in (5, 10):
        p = await b.pasada(t)
    b.healthz = DEGRADADO
    for t in (15, 35):
        p = await b.pasada(t)
    assert len(b.alertas()) == 2  # api y healthz: se avisa, y aun asi el token no sale
    print(vigia.linea_diario(p))
    salida = capsys.readouterr()
    escrito = {"stdout": salida.out, "stderr": salida.err, "estado.json": (tmp_path / "estado.json").read_text(),
               "base": "\n".join(b.escrito), "telegram": "\n".join(b.enviados), "publica": json.dumps(p)}
    assert {k: v.count(plantado) for k, v in escrito.items()} == dict.fromkeys(escrito, 0)
    assert all(c["x-internal-token"] == plantado for c in b.cabeceras)  # solo en la cabecera de la pregunta


# (d) ----------------------------------------------------------------------------------------------------------------


class _Health:
    def __init__(self, vigia_lag) -> None:
        self.vigia_lag = vigia_lag

    async def __aenter__(self):
        return self

    async def __aexit__(self, *_a):
        return None

    async def fetchval(self, sql, *_a):
        if "bot_estado" in sql:
            if isinstance(self.vigia_lag, Exception):
                raise self.vigia_lag
            return self.vigia_lag
        return 1

    async def fetch(self, sql, *_a):
        if "pipeline_heartbeat" in sql:
            now = datetime.now(UTC)
            return [{"service": s, "status": "ok", "updated_at": now, "lag_seconds": 0.0, "detail": None}
                    for s in ("api", "daily", "ws", "scalp", "ingest", "ingest:ohlcv_1m", "ingest:metrics_5m")]
        return [{"symbol": s, "latest_snapshot": datetime.now(UTC), "lag_seconds": 0.0} for s in api.SETTINGS.SYMBOLS]


class _Pool:
    def __init__(self, c) -> None:
        self.c = c

    def acquire(self):
        return self.c


@pytest.mark.parametrize("lag,estado", [(60.0, "ok"), (900.0, "ok"), (901.0, "stale"),
                                        (None, "ausente"), (asyncpg.InsufficientPrivilegeError("permission denied"), "sin_leer")])
async def test_d_healthz_informa_del_vigia_sin_cambiar_su_status(monkeypatch, lag, estado):
    async def nada(*_a, **_k):
        return None

    monkeypatch.setattr(rutas_operacion, "heartbeat", nada)
    monkeypatch.setattr(api.app.state, "pool", _Pool(_Health(lag)), raising=False)
    h = await rutas_operacion.health(SimpleNamespace(app=api.app))
    assert h["status"] == "ok" and "vigia" not in h["governed_services"]
    v = [i for i in h["informative_services"] if i["service"] == "vigia"]
    assert len(v) == 1 and v[0]["status"] == estado and v[0]["max_age_seconds"] == 900.0
    assert v[0]["failing"] is (estado != "ok")
