"""CER-1 · las bajadas de las ordenes de reposicion no compiten con la captura en vivo: un techo de megas por segundo, real en la linea.

Contra un servidor de la prueba que manda todo lo que le dejan: cuenta lo que ha podido poner en la linea en cada momento, que es lo que ve la
captura. Que el programa lea despacio no basta: el sistema guarda por el lo que llegue."""

from __future__ import annotations

import argparse
import io
import re
import socket
import subprocess
import sys
import threading
import time
import urllib.request
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path

import pytest
from test_coin_op import m  # noqa: F401 -- la fixture

from scripts import orderflow_bordes as B
from scripts import orderflow_diaria as D
from scripts import orderflow_repone as R
from scripts import recupera_huecos as H
from scripts import sesiones_repone as SES
from scripts import spot_repone as S
from scripts import techo_red as TR

RAIZ = Path(__file__).resolve().parents[1]
MEGA = 1_000_000


@pytest.fixture(autouse=True)
def _sin_restos():
    antes = urllib.request._opener  # type: ignore[attr-defined]
    yield
    urllib.request._opener = antes  # type: ignore[attr-defined]


@pytest.fixture
def bolsa():
    """Un servidor que manda tan deprisa como puede. `puestos`: (hora, bytes que ha aceptado el socket hasta entonces), en orden."""
    s = socket.create_server(("127.0.0.1", 0))
    s.setsockopt(socket.SOL_SOCKET, socket.SO_SNDBUF, 64 * 1024)
    puestos: list[tuple[float, int]] = []
    tamano = [3 * MEGA]

    def atiende() -> None:
        while True:
            try:
                c, _ = s.accept()
            except OSError:
                return
            with c:
                pedido = b""
                while b"\r\n\r\n" not in pedido:
                    pedido += c.recv(4096)
                total = 0
                try:
                    c.sendall(b"HTTP/1.1 200 OK\r\nContent-Length: %d\r\nConnection: close\r\n\r\n" % tamano[0])
                    while total < tamano[0]:
                        total += c.send(b"x" * min(65536, tamano[0] - total))
                        puestos.append((time.monotonic(), total))
                except OSError:
                    pass
    threading.Thread(target=atiende, daemon=True).start()
    yield f"http://127.0.0.1:{s.getsockname()[1]}/fichero", puestos, tamano
    s.close()


def _lo_que_se_adelanta(puestos, empieza: float, megas: float) -> float:
    """Lo mas que la bolsa llego a poner en la linea por encima del techo, en bytes."""
    return max(n - (t - empieza) * megas * MEGA for t, n in puestos)


def test_sin_techo_la_linea_se_llena(bolsa):
    """El control: sin el, el fichero entero esta en la linea en decimas de segundo."""
    url, puestos, _ = bolsa
    urllib.request._opener = None  # type: ignore[attr-defined]
    empieza = time.monotonic()
    with urllib.request.urlopen(url) as r:
        assert len(r.read()) == 3 * MEGA
    assert _lo_que_se_adelanta(puestos, empieza, 2.0) > 2 * MEGA


def test_el_techo_es_de_verdad_en_la_linea(bolsa):
    url, puestos, _ = bolsa
    TR.instala(2.0)
    empieza = time.monotonic()
    sitio = io.BytesIO()
    assert R.Red().baja(url, sitio) and len(sitio.getvalue()) == 3 * MEGA
    duro = time.monotonic() - empieza
    assert duro > 1.4, f"3 MB a 2 MB/s en {duro:.2f} s"
    # de mas solo puede haber lo que cabe entre los dos: el sitio de recepcion (el sistema reserva el doble) y el de envio del servidor
    assert _lo_que_se_adelanta(puestos, empieza, 2.0) < 2 * TR.SITIO + 4 * 64 * 1024


def test_lo_que_cabe_en_el_sistema_se_paga_al_empezar():
    """El sitio de recepcion se llena de golpe sin que nadie lea. Sin pagarlo, el primer segundo llevaba 1,23 MB con el techo en 1."""
    class Socket:
        def makefile(self, *_a, **_k):
            return io.BufferedReader(io.BytesIO(b"HTTP/1.1 200 OK\r\nContent-Length: 3\r\n\r\nabc"))
    reloj = _Reloj()
    techo = TR.Techo(1.0, duerme=reloj.duerme, reloj=reloj)
    r = TR._Respuesta(Socket(), techo=techo)
    assert techo.libre - reloj() == pytest.approx(2 * TR.SITIO / 1e6)
    antes = reloj()
    r.begin()
    assert reloj() - antes >= 2 * TR.SITIO / 1e6 and r.read() == b"abc"


def test_el_sitio_de_recepcion_es_pequeno_desde_antes_de_conectar(bolsa, monkeypatch):
    """Puesto despues no vale: la ventana se acuerda al conectar."""
    url, _, _ = bolsa
    visto = []
    connect = socket.socket.connect

    def conecta(s, donde):
        visto.append(s.getsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF))
        return connect(s, donde)
    monkeypatch.setattr(socket.socket, "connect", conecta)
    TR.instala(10.0)
    urllib.request.urlopen(url).close()
    assert visto == [2 * TR.SITIO]  # el sistema reserva el doble y lo dice asi
    assert TR.SITIO <= 64 * 1024  # la ventana se abre a saltos de ese tamano: con el doble, en un segundo cualquiera entraban 1,15 MB


def test_una_pausa_del_programa_no_se_recupera_despues(bolsa):
    """Tras parar dos segundos no se baja de golpe lo que no se bajo: el techo es de ahora, no una media de toda la orden."""
    url, puestos, tamano = bolsa
    tamano[0] = MEGA
    TR.instala(1.0)
    with urllib.request.urlopen(url) as r:
        r.read(1000)
        time.sleep(1.0)
        t = time.monotonic()
        assert len(r.read()) == MEGA - 1000
        assert time.monotonic() - t > 0.8


class _Reloj:
    def __init__(self) -> None:
        self.t, self.dormido = 100.0, []

    def __call__(self) -> float:
        return self.t

    def duerme(self, s: float) -> None:
        self.dormido.append(s)
        self.t += s


def test_la_cuenta_del_techo():
    reloj = _Reloj()
    techo = TR.Techo(1.0, duerme=reloj.duerme, reloj=reloj)
    techo.espera()
    assert reloj.dormido == []  # lo primero no espera
    techo.gasta(500_000)
    techo.espera()
    assert reloj.dormido == [pytest.approx(0.5)]
    techo.gasta(250_000)
    reloj.t += 0.25  # justo en el borde: ya ha pasado lo que tocaba
    techo.espera()
    assert len(reloj.dormido) == 1
    techo.gasta(0)
    techo.espera()
    assert len(reloj.dormido) == 1
    with pytest.raises(ValueError):
        TR.Techo(0)


def test_nunca_se_lee_mas_de_un_trozo_y_el_cierre_llega_al_socket():
    class Dentro(io.RawIOBase):
        pedidos: list[int] = []

        def readinto(self, b):
            self.pedidos.append(len(b))
            return len(b)
    dentro, reloj = Dentro(), _Reloj()
    x = TR._Lento(dentro, TR.Techo(1.0, duerme=reloj.duerme, reloj=reloj))
    assert x.readinto(bytearray(10 * TR.TROZO)) == TR.TROZO and dentro.pedidos == [TR.TROZO]
    x.close()
    x.close()
    assert dentro.closed


@pytest.mark.parametrize(("dicho", "vale"), [(None, 1.0), ("0.1", 0.1), ("10", 10.0), ("0.09", None), ("10.1", None), ("0", None), ("nan", None), ("x", None)])
def test_el_argumento(dicho, vale, capsys):
    ap = argparse.ArgumentParser()
    TR.argumento(ap)
    if vale is None:
        with pytest.raises(SystemExit):
            ap.parse_args(["--techo", dicho])
    else:
        assert ap.parse_args(["--techo", dicho] if dicho else []).techo == vale


# ------------------------------------------------------------------------------------------- todas las ordenes lo ponen


def _velas_main(args):
    sys.path.insert(0, str(RAIZ / "tools/archivo"))
    import repone_velas
    monkey = repone_velas._corre
    try:
        repone_velas._corre = _nada
        return repone_velas.main(args)
    finally:
        repone_velas._corre = monkey


async def _nada(*_a, **_k):
    return 0


DIAS = ["--desde", "2026-12-20", "--hasta", "2026-12-21"]


@pytest.mark.parametrize("orden", ["repone-cinta", "bordes-cinta", "repone-spot", "repone-sesiones", "repone-velas", "recupera", "diaria"])
@pytest.mark.parametrize("techo", [None, "0.5"])
def test_cada_orden_baja_con_su_techo(monkeypatch, tmp_path, orden, techo):
    puestos = []
    monkeypatch.setattr(TR, "instala", lambda megas=TR.MEGAS, *otros: puestos.append((megas, otros)))
    extra = ["--techo", techo] if techo else []

    def argv(*x):
        monkeypatch.setattr(sys, "argv", ["x", *x, *extra])
    if orden in ("repone-cinta", "bordes-cinta"):
        modulo = R if orden == "repone-cinta" else B
        monkeypatch.setattr(R, "CARPETA_COPIAS", tmp_path)
        monkeypatch.setattr(R, "de_la_orden", lambda _a: tmp_path)
        monkeypatch.setattr(modulo.R if modulo is B else R, "de_la_orden", lambda _a: tmp_path)
        monkeypatch.setattr(modulo, "_main", _nada)
        argv(*DIAS, "--venue", "okx_spot")
        assert modulo.main() == 0
    elif orden == "repone-spot":
        monkeypatch.setattr(S, "_corre", _nada)
        assert S.main([*DIAS, *extra]) == 0
    elif orden == "repone-sesiones":
        monkeypatch.setattr(SES, "_corre", _nada)
        assert SES.main([*DIAS, *extra]) == 0
    elif orden == "repone-velas":
        assert _velas_main([*DIAS, "--intervalo", "ratio", *extra]) == 0
    elif orden == "recupera":
        async def run(*_a):
            return {}
        monkeypatch.setattr(H, "run", run)
        monkeypatch.setattr(H, "LATIDO", tmp_path / "latido.json")
        argv()
        assert H.main() == 0
    else:
        import contextlib

        @contextlib.asynccontextmanager
        async def base(_dsn):
            yield None
        monkeypatch.setattr(D.R, "_conexion", base)
        monkeypatch.setattr(D, "CARPETA", tmp_path)
        monkeypatch.setattr(D, "COPIAS", tmp_path)
        monkeypatch.setattr(D, "corrida", _nada)
        monkeypatch.setattr(D, "linea", lambda _x: "")
        argv("--seco")
        assert D.main() == 0
    (megas, otros), = puestos
    assert megas == (0.5 if techo else 1.0) and otros == ((D._SinDesvio,) if orden == "diaria" else ())


def test_el_desvio_de_la_diaria_sigue_vetado_con_el_techo(bolsa):
    TR.instala(1.0, D._SinDesvio)
    assert any(isinstance(h, D._SinDesvio) for h in urllib.request._opener.handlers)  # type: ignore[attr-defined]
    assert sum(isinstance(h, urllib.request.HTTPRedirectHandler) for h in urllib.request._opener.handlers) == 1  # type: ignore[attr-defined]


@pytest.mark.parametrize(("orden", "opciones"), [
    ("repone-cinta", "--desde 2026-12-20 --hasta 2026-12-21 --venue okx_spot"), ("repone-cinta", "--desde 2026-12-20 --hasta 2026-12-21 --venue okx_spot --escribe"),
    ("bordes-cinta", "--todo --desde 2026-12-20 --hasta 2026-12-21 --venue bybit_spot --escribe"), ("repone-spot", "--desde 2026-12-20 --hasta 2026-12-21"),
    ("repone-velas", "--desde 2026-12-20 --hasta 2026-12-21 --intervalo ratio --escribe")])
def test_coin_op_pasa_el_techo_y_solo_el_bueno(m, opciones, orden):  # noqa: F811
    m.llama(orden, *opciones.split(), "--techo", "0.5")
    assert m.llamadas[-2].endswith(f"{opciones} --techo 0.5")
    m.llama(orden, *opciones.split())
    assert m.llamadas[-2].endswith(opciones)  # sin el, la orden es la de antes: el programa pone 1
    for malo in ("0", "0.05", "11", "1.5.2", "-1", "x", ""):
        m.rechaza(orden, *opciones.split(), "--techo", malo)
    m.rechaza(orden, *opciones.split(), "--techo")


# ------------------------------------------------------------------------------------------- la hora de la corrida diaria


def test_la_diaria_acaba_antes_de_los_controles_de_la_noche():
    servicio, reloj = ((RAIZ / f"deploy/140/coinalyze-cinta.{x}").read_text(encoding="utf-8") for x in ("service", "timer"))
    noche = re.search(r"^OnCalendar=\S+ (\d\d):(\d\d)", (RAIZ / "deploy/143/coinalyze-verify-noche.timer").read_text(encoding="utf-8"), re.M)
    hora = re.search(r"^OnCalendar=\*-\*-\* (\d\d):(\d\d):00 UTC$", reloj, re.M)
    tope = re.search(r"^TimeoutStartSec=(\d+)h(\d+)min$", servicio, re.M)
    assert hora and tope and noche
    a, dura, b = timedelta(hours=int(hora[1]), minutes=int(hora[2])), timedelta(hours=int(tope[1]), minutes=int(tope[2])), timedelta(
        hours=int(noche[1]), minutes=int(noche[2]))
    assert a == timedelta(hours=2, minutes=45) and a + dura + timedelta(minutes=10) <= b
    # lo que no haya salido a esa hora se mira la noche siguiente: el fichero mas tardio sale a las 09:46Z del dia de despues
    assert D.DIAS >= 2


# ------------------------------------------------------------------------------------------- el procesador


def test_de_un_dia_se_leen_solo_los_tramos_pedidos():
    t = datetime(2026, 12, 20, tzinfo=UTC)
    m_ = [t + timedelta(minutes=x) for x in (0, 1, 11, 22, 23, 600)]
    assert list(B._por_tramos(m_)) == [m_[:3], m_[3:5], m_[5:]]  # diez minutos juntan; once, no
    assert list(B._por_tramos(m_[:1])) == [m_[:1]]


class _Dias(R.DiasUsdm):
    """Sirve operaciones sin fichero y apunta que tramos le piden."""

    def __init__(self) -> None:
        super().__init__()
        self.pedidos: list[tuple[int, int]] = []

    def ops(self, red, venue, activo, ini, fin):
        self.pedidos.append((ini, fin))
        for ts in range(ini, fin, 20_000):
            yield R.OF.Op(activo, ts, Decimal(100), Decimal(1), Decimal(100), True, str(ts))


@pytest.mark.parametrize(("venue", "tramos"), [("binance_usdm", 3), ("binance_spot", 3), ("okx_swap", 3)])
def test_lo_leido_a_tramos_es_lo_mismo_que_leido_seguido(monkeypatch, venue, tramos):
    ahora = datetime(2026, 12, 24, tzinfo=UTC)
    minutos = [datetime(2026, 12, 19, 1, tzinfo=UTC) + timedelta(minutes=x) for x in (0, 1, 60, 300)]

    def lee():
        dias = _Dias()
        x = [(m_, len(acc.ids), [o.id for o in ops]) for m_, acc, ops in B._de_la_fuente(None, dias, venue, "BTC", minutos, Decimal(1), ahora, fichero=True)]
        return x, dias.pedidos
    a_tramos, pedidos = lee()
    assert len(pedidos) == tramos and sum(b - a for a, b in pedidos) == 4 * 60_000
    monkeypatch.setattr(B, "SALTA", timedelta(days=2))
    seguido, de_una = lee()
    assert a_tramos == seguido and len(de_una) == 1 and [x[0] for x in seguido] == minutos


def test_el_fichero_de_bybit_se_lee_de_una_vez(monkeypatch):
    """No tiene indice: cada lectura lo baja otra vez."""
    pedidos = []

    def lee(red, venue, activo, ini, fin):
        pedidos.append((ini, fin))
        return iter(())
    monkeypatch.setattr(B.R, "del_fichero", lambda *_a: lee)
    minutos = [datetime(2026, 12, 19, h, tzinfo=UTC) for h in (1, 9, 20)]
    list(B._de_la_fuente(None, _Dias(), "bybit_linear", "BTC", minutos, Decimal(1), datetime(2026, 12, 24, tzinfo=UTC), fichero=True))
    assert len(pedidos) == 1


def test_el_guion_de_la_puerta_se_entiende():
    assert subprocess.run(["bash", "-n", str(RAIZ / "deploy/140/coin-op")], capture_output=True).returncode == 0
