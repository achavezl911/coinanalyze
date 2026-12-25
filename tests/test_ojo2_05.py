"""OJO2-5 · vigia143: (a) los avisos que no caben en 4000 caracteres se dan por entregados; (b) si no puede leer la serie de healthz no
lo dice nadie, pasada tras pasada, con rc 0. El main() de verdad contra un Telegram local."""

import json
import threading
from datetime import UTC, datetime, timedelta
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest
from banco_ojo2 import RAIZ

from tools import vigia143 as V

AHORA = datetime(2026, 12, 25, 12, 0, tzinfo=UTC)
CHECKS = sorted(f.stem for f in (RAIZ / "harness/checks").glob("K*.sh"))


@pytest.fixture
def banco(tmp_path):
    recibidos = []

    class Telegram(BaseHTTPRequestHandler):
        def do_POST(self):  # noqa: N802
            recibidos.append(json.loads(self.rfile.read(int(self.headers["Content-Length"])))["text"])
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b"{}")

        def log_message(self, *_):
            pass

    s = HTTPServer(("127.0.0.1", 0), Telegram)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    serie, noche = tmp_path / "serie.jsonl", tmp_path / "noche"
    noche.mkdir()
    entorno = {"TELEGRAM_BOT_TOKEN": "x", "TELEGRAM_CHAT_ID": "1", "VIGIA143_TELEGRAM": f"http://127.0.0.1:{s.server_port}"}

    def pasa(ahora):
        return V.main(["--serie", str(serie), "--noche", str(noche), "--noche-root", str(tmp_path / "no"), "--repo", str(tmp_path),
                       "--copia-fuera", str(tmp_path / "no.tsv"), "--unidades", str(tmp_path / "no.show"),
                       "--estado", str(tmp_path / "estado.json")], ahora, entorno)
    yield serie, noche, recibidos, pasa
    s.shutdown()


def _sana(serie, ahora):
    vigia = {"service": "vigia", "status": "ok", "lag_seconds": 5, "max_age_seconds": 900}
    serie.write_text("".join(json.dumps({"t": f"{ahora - timedelta(minutes=m):%Y-%m-%dT%H:%M:%SZ}",
                                         "h": {"status": "ok", "informative_services": [vigia]}}, separators=(",", ":")) + "\n"
                             for m in range(5, -1, -1)), encoding="utf-8")


def _noches(noche, mudos):
    """Tres noches con esos checks NOMED: lo que deja una clave de ssh caducada."""
    for d in (23, 24, 25):
        filas = [(c, "NOMED" if c in mudos else "VERDE") for c in CHECKS]
        n = len(mudos)
        (noche / f"verify-2026-12-{d}.tsv").write_text("\n".join([
            f"# verify-noche fecha=2026-12-{d} inicio=2026-12-{d}T06:20:04Z fin=2026-12-{d}T06:41:30Z duracion_s=1286 rc={int(n < 0)} head=x",
            *(f"{c}\t{e}\t10\tNO MEDIDO (CANAL): prodsql no contesto (rc=255). NO es una poblacion" for c, e in filas),
            f"# resumen {len(CHECKS) - n} {0} {n}", ""]), encoding="utf-8")


def _dichos(recibidos):
    return {c for c in CHECKS if any(f"sin_medir:{c}:" in t for t in recibidos)}


def test_control_dos_checks_mudos_se_avisan_los_dos(banco):
    serie, noche, recibidos, pasa = banco
    _sana(serie, AHORA)
    _noches(noche, CHECKS[:2])
    assert pasa(AHORA) == 0
    assert _dichos(recibidos) == set(CHECKS[:2]), recibidos


def test_a_cuarenta_checks_mudos_se_avisan_todos_o_no_se_dan_por_avisados(banco, tmp_path):
    serie, noche, recibidos, pasa = banco
    mudos = CHECKS[:40]
    _noches(noche, mudos)
    for k in range(3):
        _sana(serie, AHORA + timedelta(minutes=5 * k))
        assert pasa(AHORA + timedelta(minutes=5 * k)) == 0
    apuntados = {k.split(":")[1] for k in json.loads((tmp_path / "estado.json").read_text())["notificados"] if k.startswith("sin_medir")}
    callados = apuntados - _dichos(recibidos)
    assert not callados, (f"{len(callados)} de {len(apuntados)} alertas apuntadas como avisadas no salieron en ningun mensaje "
                          f"({len(recibidos)} mensajes, el mayor de {max(map(len, recibidos))})")


def test_control_si_la_serie_no_avanza_se_avisa(banco):
    serie, _, recibidos, pasa = banco
    _sana(serie, AHORA - timedelta(hours=1))
    pasa(AHORA)
    assert any("captura_parada" in t for t in recibidos)


def test_b_una_serie_que_no_se_puede_leer_se_avisa_o_la_pasada_falla(banco):
    serie, _, recibidos, pasa = banco
    serie.mkdir()  # read_bytes da OSError, como un 0600 de otro usuario: el vigia corre con DynamicUser
    rcs = [pasa(AHORA + timedelta(minutes=5 * k)) for k in range(12)]
    assert recibidos or any(rcs), f"una hora sin poder leer la serie: rc {set(rcs)} y {len(recibidos)} avisos"
