"""L50-T (L50S-N1 y N3): el disco externo del nodo y cada una de sus copias, con su clave: cada caida y cada vuelta tienen su mensaje.
La pasada entera del vigia, con un Telegram de mentira; y el guion del nodo cuando lvs no contesta."""

from __future__ import annotations

import contextlib
import json
import os
import re
import signal
import time
from datetime import timedelta

import pytest

from app.bot import vigia
from tests.test_l50s_copia_externa import EXTERNAS, Nodo, _con, _iso
from tests.test_vigia_nodo import AHORA, _p, _pasada

CIFRADA = {"copias": {"ultimo_ts": _iso(3 + 48)}}
MERCADO = {"archivo": {"atraso_h": 40, "falta_ts": _iso(40), "falta": "cinta/2026-12-05/orderflow_cinta-20261205T21Z.tsv.gz"}}
SIN_MONTAR = {"montado": False, "libre_gb": None, "copias": {"n_enc": None, "ultimo_enc": None, "ultimo_ts": None, "tamano_ok": None,
                                                             "suma_ok": None}, "archivo": {"falta": None, "falta_ts": None, "atraso_h": None}}
COLGADO = SIN_MONTAR | {"montado": None}


class Movil:
    """Lo que le llega al dueno: pasa() es una pasada del vigia con el nodo.json de hace un minuto; cada una, un proceso nuevo."""

    def __init__(self, tmp) -> None:
        self.tmp, self.enviados = tmp, []

    async def pasa(self, minutos: int, **x) -> list[tuple[str, str]]:
        ahora, antes = AHORA + timedelta(minutes=minutos), len(self.enviados)
        hora = f"{ahora - timedelta(minutes=1):%Y-%m-%dT%H:%M:%SZ}"
        (self.tmp / "nodo.json").write_text(json.dumps(_con(**{"visto_ts": hora} | x) | {"ts": hora}))
        await _pasada(self.tmp, ahora, self.enviados)
        return [("ALERTA" if "ALERTA" in m.splitlines()[0] else "resuelto",
                 "cifrada" if "copia cifrada diaria:" in ln else "mercado" if "copia del archivo de mercado:" in ln else "disco")
                for m in self.enviados[antes:] for ln in m.splitlines() if "disco externo" in ln]


@pytest.fixture
def movil(tmp_path):
    return Movil(tmp_path)


@pytest.mark.parametrize("una, otra, cual, segunda", [(CIFRADA, MERCADO, "cifrada", "mercado"), (MERCADO, CIFRADA, "mercado", "cifrada")])
async def test_cada_caida_y_cada_vuelta_tienen_su_mensaje(movil, una, otra, cual, segunda):
    assert await movil.pasa(0) == []
    assert await movil.pasa(60, **una) == [("ALERTA", cual)]
    assert await movil.pasa(65, **una) == []
    assert await movil.pasa(120, **una, **otra) == [("ALERTA", segunda)]
    assert await movil.pasa(180, **otra) == [("resuelto", cual)]
    assert await movil.pasa(185, **otra) == []
    assert await movil.pasa(240) == [("resuelto", segunda)]
    assert await movil.pasa(245) == []


async def test_sin_montar_un_aviso_y_al_volver_un_resuelto(movil):
    await movil.pasa(0)
    assert await movil.pasa(60, **SIN_MONTAR, visto_ts=_iso(0)) == [("ALERTA", "disco")]
    for minutos in (65, 120, 600):
        assert await movil.pasa(minutos, **SIN_MONTAR, visto_ts=_iso(0)) == []
    assert await movil.pasa(660) == [("resuelto", "disco")]
    assert await movil.pasa(665) == []


async def test_sin_montar_con_una_copia_ya_parada_no_la_da_por_resuelta(movil):
    assert await movil.pasa(0, **CIFRADA) == [("ALERTA", "cifrada")]
    assert await movil.pasa(60, **SIN_MONTAR) == [("ALERTA", "disco")]
    assert await movil.pasa(120, copias={"suma_ok": None}) == [("resuelto", "disco")]  # el disco esta; de la copia, aun no se sabe
    assert await movil.pasa(180, **CIFRADA) == []
    assert await movil.pasa(240) == [("resuelto", "cifrada")]


async def test_si_vuelve_con_una_copia_atrasada_esa_da_su_aviso(movil):
    """El «resuelto» del disco no espera a las copias: si la que lo lleva se quedo parada, callarlo seria no decirlo nunca."""
    assert await movil.pasa(0, **SIN_MONTAR) == [("ALERTA", "disco")]
    assert await movil.pasa(60, **MERCADO) == [("ALERTA", "mercado"), ("resuelto", "disco")]
    assert await movil.pasa(120) == [("resuelto", "mercado")]


async def test_colgado_es_un_solo_aviso_a_las_3_h_y_no_resuelve_nada(movil):
    assert await movil.pasa(0, **MERCADO) == [("ALERTA", "mercado")]
    assert await movil.pasa(60, **COLGADO, visto_ts=_iso(0)) == []
    assert await movil.pasa(182, **COLGADO, visto_ts=_iso(0)) == [("ALERTA", "disco")]
    assert await movil.pasa(240) == [("resuelto", "mercado"), ("resuelto", "disco")]


# --- el estado que dejo L50-S: una sola clave, «externo», con todo lo que decia (textos suyos) ---

V_DISCO = ("disco externo del nodo: no esta montado, o el montado no es el suyo (visto bien por ultima vez: 12-06 06:03Z). Estan paradas las"
           " dos copias: la cifrada diaria y la del archivo de mercado")
V_CIFRADA = ("copia cifrada diaria: no llega ninguna desde la ultima (x.enc, del 12-05 09:03Z), 48 h mas vieja que la del archivo del nodo"
             " (umbral 36 h)")
V_SUMA = "copia cifrada diaria: el .sha256 de la ultima (x.enc, del 12-05 09:03Z) falta o no es el del archivo del nodo"
V_MERCADO = ("copia del archivo de mercado: atrasada 37 h (umbral 36 h); falta lo escrito desde 12-05 22:51Z"
             " (cinta/2026-12-05/orderflow_cinta-20261205T21Z.tsv.gz)")
V_SITIO, V_MUDO = "quedan 19 GB libres (umbral 20 GB)", "no contesta, o no a todo, desde 12-06 06:03Z (umbral 3 h): no se sabe como estan sus copias"


def _junto(*trozos: str) -> str:
    return "disco externo del nodo: " + "; ".join(trozos)


@pytest.mark.parametrize("dicho, ahora, sale, al_sanar", [
    (_junto(V_CIFRADA), CIFRADA, [], ["cifrada"]),
    (_junto(V_MERCADO), MERCADO, [], ["mercado"]),
    (_junto(V_CIFRADA, V_SUMA, V_MERCADO), CIFRADA | MERCADO, [], ["cifrada", "mercado"]),
    (_junto(V_CIFRADA, V_SITIO), CIFRADA | {"libre_gb": 19}, [], ["cifrada", "disco"]),
    (V_DISCO, SIN_MONTAR, [], ["disco"]),
    (_junto(V_MUDO), COLGADO | {"visto_ts": _iso(9)}, [], ["disco"]),
    (_junto(V_CIFRADA), COLGADO, [], ["cifrada"]),  # sin saber como esta, ni se repite ni se resuelve
    (_junto(V_CIFRADA), CIFRADA | MERCADO, [("ALERTA", "mercado")], ["cifrada", "mercado"]),  # lo que la clave unica callaba
    (_junto(V_CIFRADA), SIN_MONTAR, [("ALERTA", "disco")], ["cifrada", "disco"]),
    (_junto(V_CIFRADA), {}, [("resuelto", "cifrada")], []),
])
async def test_con_el_estado_de_antes_ni_repite_ni_resuelve_en_falso(movil, dicho, ahora, sale, al_sanar):
    (movil.tmp / "estado.json").write_text(json.dumps({"notificados": {"externo": dicho}}))
    assert await movil.pasa(0, **ahora) == sale
    assert await movil.pasa(5, **ahora) == []
    assert sorted(await movil.pasa(60)) == [("resuelto", x) for x in al_sanar]


def test_repartir_no_toca_lo_de_ahora_ni_las_demas_claves():
    otras = {"archivo": "archivo del nodo: quedan 90 GB libres; copia cifrada", "nodo_mudo": "x"}
    for n in ({}, otras, otras | _p(_con(**SIN_MONTAR)), otras | {k: v for k, v in _p(_con(**CIFRADA, **MERCADO, libre_gb=1)).items() if k in EXTERNAS}):
        assert vigia.reparte_externo(n) == n
    n = vigia.reparte_externo(otras | {"externo": _junto(V_CIFRADA, V_SUMA, V_MERCADO, V_SITIO)})
    assert n == otras | {"externo": _junto(V_SITIO), "externo:cifrada": _junto(V_CIFRADA, V_SUMA), "externo:mercado": _junto(V_MERCADO)}


# --- las horas, en la del dueno ---

@pytest.mark.parametrize("cambio, clave, dice", [
    (SIN_MONTAR | {"visto_ts": "2026-12-06T03:30:00Z"}, "externo", "por ultima vez: 12-05 21:30 CDMX)"),
    ({"visto_ts": "2026-12-06T03:30:00Z"}, "externo", "desde 12-05 21:30 CDMX (umbral 3 h)"),
    ({"copias": {"ultimo_ts": "2026-12-04T05:59:00Z"}}, "externo:cifrada", "(x.enc, del 12-03 23:59 CDMX)"),
    ({"archivo": {"atraso_h": 40, "falta_ts": "2026-12-05T06:00:00Z", "falta": "oi_bybit/2026-12-05T05:00:00Z"}}, "externo:mercado",
     "desde 12-05 00:00 CDMX (oi_bybit, la hora de 12-04 23:00 CDMX)"),
    (MERCADO, "externo:mercado", "(cinta/2026-12-05/orderflow_cinta-20261205T21Z.tsv.gz)"),
    ({"archivo": {"atraso_h": 40}}, "externo:mercado", "desde no se sabe cuando (de nombre ilegible)"),
])
def test_las_horas_son_de_cdmx_y_llevan_su_dia(cambio, clave, dice):
    p = _p(_con(**cambio))
    assert EXTERNAS & set(p) == {clave} and dice in p[clave] and not re.search(r"\d:\d\d(:\d\d)?Z", p[clave]), p


# --- L50S-N3: lvs mira todos los discos; si uno no contesta, tampoco para la tarea ---

def test_lvs_colgado_no_para_la_tarea_ni_se_amontona(tmp_path):
    nodo = Nodo(tmp_path)
    buena = (nodo.bin / "lvs").read_text()
    # como el de verdad: cierra lo que hereda (un candado en un descriptor no lo ata) y su padre muere sin el (systemd, a la hora)
    nodo.doble("lvs", f"trap '' TERM\nexec 7>&- 8>&- 9>&-\necho $PPID >> {tmp_path}/lvs\n"
                      f"for _ in $(seq 600); do [ ! -e {tmp_path}/vuelve ] || exit; sleep 0.1; done\n")
    nodo.env["LVS_S"] = "1"
    try:
        for _ in range(2):
            t = time.monotonic()
            doc = nodo.corre()
            assert time.monotonic() - t < 15
            assert doc["pool"] == {"nombre": "pve/data", "data_pct": None, "meta_pct": None}
            assert doc["archivo"]["sha_ok"] is True and doc["externo"]["copias"]["suma_ok"] is True  # lo demas llega igual
            padres = (tmp_path / "lvs").read_text().split()
            assert len(padres) == 1  # la segunda pasada no lanza otro
            with contextlib.suppress(ProcessLookupError):
                os.kill(int(padres[0]), signal.SIGKILL)
    finally:
        (tmp_path / "vuelve").touch()
    nodo.doble("lvs", buena.split("\n", 1)[1])
    nodo.env["LVS_S"] = "20"
    for _ in range(50):
        if nodo.corre()["pool"]["data_pct"] == 59.1:
            return
        time.sleep(0.1)
    raise AssertionError("el disco volvio y el pool no se mide")
