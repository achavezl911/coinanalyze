"""CAB-2 (CER1-N10, N13, N14, N15) · la noche de la cinta que corta un despliegue se vuelve a lanzar; la orden que falla no deja su unidad cargada;
y ninguna bajada dura para siempre ni va sin techo."""
from __future__ import annotations

import inspect
import io
import re
import socket
import subprocess
import threading
import time
import urllib.request
from pathlib import Path

import pytest
from test_coin_op import m  # noqa: F401 -- la fixture
from test_deploy_unidades import _banco_u, _despliega, _log

from scripts import orderflow_repone as R
from scripts import techo_red as TR
from tools.archivo import publico_spot, repone_oi

RAIZ = Path(__file__).resolve().parents[1]
DEPLOY = (RAIZ / "deploy/140/deploy-coinalyze").read_text(encoding="utf-8")
LANZA = "start --no-block coinalyze-cinta.service"


# ------------------------------------------------------------------------------------------------ la cinta y el despliegue
def _trozo(tmp_path: Path, guion: str, *, corre: int = 1, habilitada: int = 0, arranca: int = 0) -> tuple[str, Path]:
    """Las dos funciones de verdad, con systemd de mentira y el reloj de la prueba (las 02:45Z del 2026-12-25 son 1.798.166.700)."""
    suyas = DEPLOY[DEPLOY.index('CINTA_DEBE="'):DEPLOY.index("stop_services(){")] if "CINTA_DEBE=" in DEPLOY else ""
    (tmp_path / "coinalyze-cinta.service").write_text("[Service]\n")
    (tmp_path / "coinalyze-cinta.timer").write_text((RAIZ / "deploy/140/coinalyze-cinta.timer").read_text(encoding="utf-8"))
    p = subprocess.run(["bash", "-uc", f"""
STATE={tmp_path}/deployment.json UNIT_DIR={tmp_path}
unset EPOCHSECONDS; EPOCHSECONDS=0
log(){{ echo "LOG $*"; }}; pon(){{ mv -fT -- "$1" "$2"; }}
corre(){{ return {corre}; }}; unidad_esta(){{ return {habilitada}; }}
systemctl(){{ echo "$*"; return {arranca}; }}
date(){{ command date -u -d "2026-12-25 ${{3#today }}" +%s; }}
{suyas}
{guion}"""], capture_output=True, text=True)
    assert p.returncode == 0, p.stderr
    return p.stdout, tmp_path / "cinta-por-lanzar"


HORA = 1_798_166_700


@pytest.mark.parametrize(("corre", "para", "arranca", "lanza"), [
    (0, HORA + 3600, HORA + 3700, True),                                  # corria
    (2, HORA + 3600, HORA + 3700, True),                                  # systemd no lo sabe decir
    (1, HORA - 30, HORA + 90, True),                                      # su hora paso con el temporizador parado
    (1, HORA - 30, HORA, True), (1, HORA - 30, HORA - 1, False),          # borde: aun no ha llegado, la lanza su temporizador
    (1, HORA + 60, HORA + 90, True), (1, HORA + 61, HORA + 90, False),    # borde: ya corrio y acabo
    (1, HORA + 80_000, HORA + 86_400 + 5, False)])                       # manana es otra vez su temporizador (el de hoy no se corto)
def test_se_lanza_si_corria_o_si_su_hora_paso(tmp_path, corre, para, arranca, lanza):
    dice, apunte = _trozo(tmp_path, f"EPOCHSECONDS={para}; apunta_cinta; EPOCHSECONDS={arranca}; lanza_cinta; lanza_cinta", corre=corre)
    assert dice.count(LANZA) == int(lanza) and ("se lanza ahora" in dice) is lanza and not apunte.exists()


def test_el_apunte_dura_hasta_que_arranca_y_no_se_pisa(tmp_path):
    dice, apunte = _trozo(tmp_path, f"EPOCHSECONDS={HORA + 9}; apunta_cinta; EPOCHSECONDS={HORA + 9000}; corre(){{ return 1; }}; apunta_cinta; lanza_cinta",
                          corre=0, arranca=1)
    assert "queda apuntada" in dice and apunte.read_text() == f"{HORA + 9} si\n"
    dice, apunte = _trozo(tmp_path, "lanza_cinta")                        # la siguiente orden, tras un corte
    assert dice.count(LANZA) == 1 and not apunte.exists()


@pytest.mark.parametrize(("habilitada", "queda"), [(1, False), (2, True)])
def test_apagada_por_el_operador_no_se_lanza(tmp_path, habilitada, queda):
    dice, apunte = _trozo(tmp_path, f"EPOCHSECONDS={HORA}; apunta_cinta; lanza_cinta", corre=0, habilitada=habilitada)
    assert LANZA not in dice and apunte.exists() is queda


def test_un_apunte_cortado_cuenta_como_que_corria(tmp_path):
    (tmp_path / "cinta-por-lanzar").write_text("")
    dice, apunte = _trozo(tmp_path, f"EPOCHSECONDS={HORA}; lanza_cinta")
    assert dice.count(LANZA) == 1 and not apunte.exists()


@pytest.mark.parametrize("corria", [True, False])
def test_el_despliegue_entero_la_vuelve_a_lanzar_despues_de_los_servicios(tmp_path, corria):
    b = _banco_u(tmp_path, {"sql/schema.sql": "select 2;\n"})
    if not corria:
        (b["sb"] / "parado-coinalyze-cinta.service").touch()
        unidad = b["sb"] / "units/coinalyze-cinta.timer"                  # su hora, hace diez minutos: ni corre ni le toca
        hace = time.strftime("%H:%M:00", time.gmtime(time.time() - 600))
        for f in (unidad, b["sb"] / "fuente/deploy/140/coinalyze-cinta.timer"):
            f.write_text(re.sub(r"\d\d:\d\d:00 UTC", f"{hace} UTC", f.read_text(encoding="utf-8")), encoding="utf-8")
        from test_deploy_wrapper import _tar
        _tar(b["sb"] / "fuente", b["sb"] / "github.tgz", "achavezl911-coinanalyze-aaaaaaa")
    r = _despliega(b)
    assert r.returncode == 0, r.stderr[-2000:]
    ordenes = _log(b, "systemctl.log").splitlines()
    para = next(i for i, x in enumerate(ordenes) if x.startswith("stop ") and "coinalyze-cinta.service" in x)
    if corria:
        assert ordenes.count(LANZA) == 1 and para < next(i for i, x in enumerate(ordenes) if x.startswith("start coinalyze-api")) < ordenes.index(LANZA)
    else:
        assert LANZA not in ordenes


@pytest.mark.parametrize("apagada", [False, True])
def test_si_el_humo_falla_la_cinta_no_se_queda_con_el_release_rechazado(tmp_path, apagada):
    """AUD-CAB2: el arranque del candidato la lanza; al volver atras se corta y se lanza otra vez, sobre el release que queda. Apagada, ni una."""
    b = _banco_u(tmp_path, {"sql/schema.sql": "select 2;\n"}, smoke_max=2)
    r = _despliega(b, ESCENA="muerto", **({"DISABLED_UNIT": "coinalyze-cinta.timer"} if apagada else {}))
    assert r.returncode == 10, r.stderr[-2000:]
    ordenes = _log(b, "systemctl.log").splitlines()
    lanza = [i for i, x in enumerate(ordenes) if x == LANZA]
    if apagada:
        assert not lanza
        return
    corta, vuelve = ordenes.index("stop coinalyze-cinta.service"), max(i for i, x in enumerate(ordenes) if x.startswith("restart ") and "coinalyze-api" in x)
    assert len(lanza) == 2 and lanza[0] < corta < vuelve < lanza[1]
    assert not list(b["sb"].rglob("cinta-por-lanzar*"))


# ------------------------------------------------------------------------------------------------ la unidad que falla
def test_toda_unidad_de_coin_op_se_descarga_tambien_si_falla():
    guion = (RAIZ / "deploy/140/coin-op").read_text(encoding="utf-8")
    lanzan = re.findall(r"^\s*sistema systemd-run .*$", guion, re.M)
    assert len(lanzan) >= 7 and all(" --wait --collect " in x for x in lanzan)


def test_el_fallo_se_sigue_diciendo(m):  # noqa: F811
    dicho = m.llama("canal-mudo", "--desde", "2026-12-01", "--hasta", "2026-12-10", rc=3, rc_liq=3)
    assert "salida del diario" in dicho and m.log.read_text().rstrip().endswith("rc=3")


# ------------------------------------------------------------------------------------------------ las bajadas
@pytest.fixture(autouse=True)
def _sin_restos():
    antes = urllib.request._opener  # type: ignore[attr-defined]
    yield
    urllib.request._opener = antes  # type: ignore[attr-defined]


@pytest.fixture
def gota():
    """Una bolsa que manda un byte cada 20 ms y no acaba; en la segunda conexion, tambien las cabeceras."""
    s, sigue = socket.create_server(("127.0.0.1", 0)), threading.Event()

    def atiende(c, lentas: bool) -> None:
        with c:
            c.recv(4096)
            try:
                if not lentas:
                    c.sendall(b"HTTP/1.1 200 OK\r\nContent-Length: 1000000\r\n\r\n")
                while not sigue.wait(0.02):
                    c.sendall(b"x")
            except OSError:
                pass

    def acepta() -> None:
        n = 0
        while True:
            try:
                c, _ = s.accept()
            except OSError:
                return
            threading.Thread(target=atiende, args=(c, n == 1), daemon=True).start()
            n += 1
    threading.Thread(target=acepta, daemon=True).start()
    yield f"http://127.0.0.1:{s.getsockname()[1]}/f"
    sigue.set()
    s.close()


def test_una_bajada_que_gotea_acaba(gota, monkeypatch):
    monkeypatch.setattr(TR, "PLAZO_S", 0.4)
    monkeypatch.setattr(TR, "SIN_TAMANO", 0)
    TR.instala(10)                                                        # 0,4 s mas 0,4 por su millon de bytes
    for _ in range(2):                                                    # goteando el cuerpo, y goteando las cabeceras
        t = time.monotonic()
        with pytest.raises((TimeoutError, urllib.error.URLError), match="no ha acabado"):
            TR.pide(gota, timeout=5)
        assert time.monotonic() - t < 3
    red = R.Red(1)                                                        # las clases de la cinta: queda pendiente, no colgada
    with pytest.raises(R.Pendiente):
        red.baja(gota, io.BytesIO())


@pytest.mark.parametrize(("trae", "plazo"), [(1_000_000, 304.0), (0, 300.0), (None, 700.0)])
def test_el_borde_del_plazo(trae, plazo):
    ahora = [0.0]
    techo = TR.Techo(1.0, duerme=lambda s: None, reloj=lambda: ahora[0])
    x = TR._Lento(io.BytesIO(b"abc"), techo, lambda: trae)
    ahora[0] = plazo
    assert x.readinto(bytearray(1)) == 1
    x.leido, ahora[0] = 0, plazo + 0.001
    with pytest.raises(TimeoutError, match="0 bytes"):
        x.readinto(bytearray(1))


def test_las_de_repone_oi_y_publico_spot_van_por_el_mismo_sitio(monkeypatch):
    for f in (repone_oi.baja, repone_oi.extrae, repone_oi.extrae_historia, publico_spot.baja):
        assert inspect.signature(f).parameters["pide"].default is TR.pide
    urllib.request._opener = None  # type: ignore[attr-defined]
    puestos = []
    instala = TR.instala
    monkeypatch.setattr(TR, "instala", lambda *a: puestos.append(a) or instala(*a))
    s = socket.create_server(("127.0.0.1", 0))

    def una() -> None:
        for _ in range(2):
            c, _ = s.accept()
            with c:
                c.recv(4096)
                c.sendall(b"HTTP/1.1 200 OK\r\nContent-Length: 3\r\n\r\nabc")
    threading.Thread(target=una, daemon=True).start()
    url = f"http://127.0.0.1:{s.getsockname()[1]}/f"
    assert TR.pide(url) == TR.pide(url) == b"abc" and puestos == [()]     # se pone una vez, y el techo es uno para todas
    s.close()
