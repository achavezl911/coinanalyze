"""L50-S (apagon-6): si se para una de las dos copias al disco externo del nodo, el vigia lo dice. El guion de verdad
(deploy/nodo/nodo-json.sh) contra carpetas de mentira, con dobles de lvs, pct, df y mountpoint; y el juicio, app/bot/vigia.py."""

from __future__ import annotations

import json
import os
import pathlib
import shutil
import time
from datetime import UTC, datetime, timedelta

import httpx
import pytest

from app.bot import vigia
from tests.test_vigia_nodo import (
    AHORA,
    ESQUEMA_V1,
    _corre,
    _cumple,
    _dobles,
    _doc,
    _enc,
    _p,
    _pasada,
    _sj,
    _telegram,
)

CABECERA = "tabla\thora\tfilas\tbytes\tsha256\tescrito"
VIEJAS = set(getattr(vigia, "CLAVES_NODO", ())) - {"externo"}


class Nodo:
    """El nodo con sus dos discos: tres copias cifradas y 80 h de archivo de mercado, todo copiado hace un rato."""

    def __init__(self, tmp: pathlib.Path) -> None:
        self.tmp, self.env = tmp, _dobles(tmp)
        self.bin, self.arch, self.ext = tmp / "bin", tmp / "archivo", tmp / "externo"
        self.doble("mountpoint", f'echo x >> {tmp}/miradas\n[ "$2" = "{self.ext}" ] && [ ! -e {tmp}/desmontado ] || exit 32\n')
        self.doble("df", f'case "$3" in "{self.ext}") l=$(cat {tmp}/libre) ;; *) l=740 ;; esac\nprintf " Avail\\n  %sG\\n" "$l"\n')
        (tmp / "libre").write_text("610")
        self.copias = self.ext / "coinalyze/copias"
        self.copias.mkdir(parents=True)
        (self.ext / ".centinela-ssd").touch()
        for dias in (2, 1, 0):
            nombre = f"coinalyze-full-{dias}.tar.gz.enc"
            _enc(self.env["_copias"], nombre, 5 + 24 * dias)
            self.lleva(nombre)
        self.ahora = datetime.now(UTC)
        self.lineas = [CABECERA]
        primera = self.ahora.replace(minute=0, second=0, microsecond=0) - timedelta(hours=80)
        for i in range(79):
            h = primera + timedelta(hours=i)
            for tabla, carpeta in (("orderflow_cinta", "cinta"), ("open_interest", "oi")):
                f = self.arch / f"coinalyze/{carpeta}/{h:%Y-%m-%d}/{tabla}-{h:%Y%m%dT%H}Z.tsv.gz"
                f.parent.mkdir(parents=True, exist_ok=True)
                f.write_bytes(b"x" * (100 + i))
                escrito = h + timedelta(hours=1, minutes=12)
                os.utime(f, (escrito.timestamp(),) * 2)
                self.lineas.append(f"{tabla}\t{h:%Y-%m-%dT%H:00:00Z}\t9\t{100 + i}\t{'a' * 64}\t{escrito:%Y-%m-%dT%H:%M:%SZ}")
        (self.arch / "coinalyze/MANIFIESTO.tsv").write_text("\n".join(self.lineas) + "\n")
        self.rsync(0)

    def doble(self, orden: str, cuerpo: str) -> None:
        (self.bin / orden).write_text("#!/bin/sh\n" + cuerpo)
        (self.bin / orden).chmod(0o755)

    def lleva(self, nombre: str) -> None:
        for f in (nombre, nombre + ".sha256"):
            shutil.copy2(pathlib.Path(self.env["_copias"]) / f, self.copias / f)

    def rsync(self, horas: float, ficheros: float | None = None) -> None:
        """La copia del archivo de mercado como la dejo un rsync de hace `horas`; ficheros: el que si acabo con las carpetas."""
        de, a = self.arch / "coinalyze", self.ext / "archivo-nodo"
        shutil.rmtree(a, ignore_errors=True)
        corte = (self.ahora - timedelta(hours=horas if ficheros is None else ficheros)).timestamp()
        shutil.copytree(de, a, ignore=lambda d, fs: [f for f in fs if f.endswith(".gz") and os.stat(f"{d}/{f}").st_mtime > corte])
        tope = f"{self.ahora - timedelta(hours=horas):%Y-%m-%dT%H:%M:%SZ}"
        (a / "MANIFIESTO.tsv").write_text("\n".join([CABECERA] + [x for x in self.lineas[1:] if x.split("\t")[5] <= tope]) + "\n")

    def corre(self) -> dict:
        doc = _corre(self.env)
        assert _cumple(doc, ESQUEMA_V1) == [], doc
        assert "externo" in doc, "el nodo no mira el disco externo"
        return doc

    def dice(self) -> tuple[dict, str | None]:
        """-> (externo, lo que avisa el vigia). Las demas claves no se mueven con lo que pase en el disco externo."""
        doc = self.corre()
        ts = datetime.fromisoformat(doc["ts"])
        p = _p(doc, ts)
        assert not VIEJAS & set(p), p
        assert ("externo" in p) + ("externo" in _sj(doc, ts)) <= 1
        return doc["externo"], p.get("externo")


@pytest.fixture
def nodo(tmp_path):
    return Nodo(tmp_path)


def _escrito(iso: str) -> float:
    return (datetime.now(UTC) - datetime.fromisoformat(iso)).total_seconds() / 3600


# --- el guion y el juicio, juntos ---

def test_todo_bien_no_avisa_y_no_deja_nada_sin_juzgar(nodo):
    doc = nodo.corre()
    x = doc["externo"]
    assert (x["montado"], x["libre_gb"]) == (True, 610)
    assert x["copias"] == {"n_enc": 3, "ultimo_enc": "coinalyze-full-0.tar.gz.enc", "ultimo_ts": doc["archivo"]["ultimo_ts"],
                           "tamano_ok": True, "suma_ok": True}
    assert x["archivo"] == {"falta": None, "falta_ts": None, "atraso_h": 0}
    ts = datetime.fromisoformat(doc["ts"])
    assert not set(vigia.CLAVES_NODO) & set(_p(doc, ts)) and set(_sj(doc, ts)) & set(vigia.CLAVES_NODO) == {"fuera_nodo"}


def test_sin_montar_dice_que_las_dos_copias_estan_paradas_y_desde_cuando(nodo):
    visto = nodo.corre()["externo"]["visto_ts"]
    antes = f"{datetime.fromisoformat(visto) - timedelta(hours=30):%Y-%m-%dT%H:%M:%SZ}"
    (nodo.tmp / "estado/externo-visto").write_text(antes)
    (nodo.tmp / "desmontado").touch()
    shutil.rmtree(nodo.ext)
    nodo.ext.mkdir()  # queda la carpeta vacia del disco del nodo
    for _ in range(2):
        x, aviso = nodo.dice()
        assert x == {"visto_ts": antes, "montado": False, "libre_gb": None, "copias": dict.fromkeys(x["copias"]),
                     "archivo": dict.fromkeys(x["archivo"])}
        assert "no esta montado" in aviso and f"{datetime.fromisoformat(antes):%m-%d %H:%MZ}" in aviso
        assert "cifrada" in aviso and "mercado" in aviso


def test_montado_sin_su_testigo_es_otro_disco(nodo):
    (nodo.ext / ".centinela-ssd").unlink()
    x, aviso = nodo.dice()
    assert x["montado"] is False and "el montado no es el suyo" in aviso


def test_la_cifrada_de_hace_dos_dias(nodo):
    for f in nodo.copias.glob("*-[01].tar*"):
        f.unlink()
    x, aviso = nodo.dice()
    assert (x["copias"]["n_enc"], x["copias"]["ultimo_enc"], x["copias"]["tamano_ok"]) == (1, "coinalyze-full-2.tar.gz.enc", True)
    assert "copia cifrada diaria" in aviso and "48 h mas vieja" in aviso and "coinalyze-full-2" in aviso and "mercado" not in aviso
    nodo.lleva("coinalyze-full-1.tar.gz.enc")  # un dia de menos es lo normal hasta las 15:40Z
    assert nodo.dice()[1] is None


def test_volver_a_copiar_una_vieja_no_la_rejuvenece(nodo):
    for f in nodo.copias.glob("*-[01].tar*"):
        f.unlink()
    os.utime(nodo.copias / "coinalyze-full-2.tar.gz.enc")
    assert "48 h mas vieja" in nodo.dice()[1]
    nodo.lleva("coinalyze-full-0.tar.gz.enc")  # y con la nueva en su sitio, la vieja recien tocada no la tapa
    x, aviso = nodo.dice()
    assert x["copias"]["ultimo_enc"] == "coinalyze-full-0.tar.gz.enc" and aviso is None


def test_una_copia_que_el_archivo_ya_no_tiene_vale_por_su_fecha_y_no_se_compara(nodo):
    for f in nodo.copias.glob("*-[01].tar*"):
        f.unlink()
    for f in pathlib.Path(nodo.env["_copias"]).glob("*-2.tar*"):
        f.unlink()
    x, aviso = nodo.dice()
    assert (x["copias"]["tamano_ok"], x["copias"]["suma_ok"]) == (None, None) and "48 h mas vieja" in aviso


@pytest.mark.parametrize("menos", [1, 3000])
def test_copia_truncada(nodo, menos):
    f = nodo.copias / "coinalyze-full-0.tar.gz.enc"
    st = f.stat()
    os.truncate(f, st.st_size - menos)
    os.utime(f, ns=(st.st_atime_ns, st.st_mtime_ns))
    x, aviso = nodo.dice()
    assert (x["copias"]["tamano_ok"], x["copias"]["suma_ok"]) == (False, True) and "no mide lo mismo" in aviso


def test_la_linea_de_la_suma_distinta_o_ausente(nodo):
    suma = nodo.copias / "coinalyze-full-0.tar.gz.enc.sha256"
    bien = suma.read_text()
    suma.write_text("0" * 64 + bien[64:])
    x, aviso = nodo.dice()
    assert (x["copias"]["tamano_ok"], x["copias"]["suma_ok"]) == (True, False) and ".sha256" in aviso
    suma.unlink()
    assert nodo.dice()[0]["copias"]["suma_ok"] is False
    suma.write_text(bien)
    assert nodo.dice()[1] is None
    suma_archivo = pathlib.Path(nodo.env["_copias"]) / suma.name
    suma_archivo.unlink()  # sin la del archivo no hay con que comparar: no se sabe
    doc = nodo.corre()
    assert doc["externo"]["copias"]["suma_ok"] is None and "externo" in _sj(doc, datetime.fromisoformat(doc["ts"]))


def test_la_que_se_esta_copiando_no_se_juzga_hasta_que_reposa(nodo):
    f = nodo.copias / "coinalyze-full-0.tar.gz.enc"
    f.write_bytes(b"medio")
    x, aviso = nodo.dice()
    assert (x["copias"]["tamano_ok"], x["copias"]["suma_ok"], aviso) == (None, None, None)
    hace = time.time() - 901
    os.utime(f, (hace, hace))
    assert nodo.dice()[0]["copias"]["tamano_ok"] is False


def test_ninguna_cifrada_es_un_aviso_y_no_poder_mirar_no(nodo):
    visto = nodo.corre()["externo"]["visto_ts"]
    nodo.copias.chmod(0)
    try:
        doc = nodo.corre()
    finally:
        nodo.copias.chmod(0o755)
    ts = datetime.fromisoformat(doc["ts"])
    assert doc["externo"]["copias"]["n_enc"] is None and doc["externo"]["visto_ts"] == visto
    assert "externo" not in _p(doc, ts) and "externo" in _sj(doc, ts)
    shutil.rmtree(nodo.copias)
    x, aviso = nodo.dice()
    assert x["copias"]["n_enc"] == 0 and "no hay ninguna" in aviso
    nodo.copias.mkdir()
    assert nodo.dice()[0]["copias"]["n_enc"] == 0


def test_el_archivo_de_mercado_un_dia_atras_es_lo_normal_y_dos_no(nodo):
    nodo.rsync(24)
    x, aviso = nodo.dice()
    assert 22.9 < x["archivo"]["atraso_h"] <= 24.1 and aviso is None
    assert x["archivo"]["falta"] and abs(_escrito(x["archivo"]["falta_ts"]) - x["archivo"]["atraso_h"]) < 0.1
    nodo.rsync(40)
    x, aviso = nodo.dice()
    assert 38.9 < x["archivo"]["atraso_h"] <= 40.1 and "copia del archivo de mercado: atrasada" in aviso and "cifrada" not in aviso
    assert f"desde {datetime.fromisoformat(x['archivo']['falta_ts']):%m-%d %H:%MZ}" in aviso


def test_un_rsync_cortado_con_el_manifiesto_ya_puesto(nodo):
    """El manifiesto va antes que las carpetas: el de la copia dice que estan, y los ficheros no."""
    nodo.rsync(0, ficheros=40)
    x, aviso = nodo.dice()
    assert 38.9 < x["archivo"]["atraso_h"] <= 40.1 and x["archivo"]["falta"].endswith(".tsv.gz") and "archivo de mercado" in aviso


def test_un_fichero_a_medias_en_la_copia_cuenta_como_que_falta(nodo):
    ayer = f"{datetime.now(UTC) - timedelta(days=1):%Y-%m-%d}"
    f = sorted((nodo.ext / f"archivo-nodo/oi/{ayer}").iterdir())[0]
    f.write_bytes(b"x")
    assert nodo.dice()[0]["archivo"]["falta"] == f"oi/{ayer}/{f.name}"


def test_sin_copia_del_archivo_de_mercado(nodo):
    shutil.rmtree(nodo.ext / "archivo-nodo")
    x, aviso = nodo.dice()
    assert x["archivo"]["atraso_h"] > 78 and "archivo de mercado" in aviso


def test_a_la_copia_le_sobran_lineas_y_no_le_falta_nada(nodo):
    """Tras quitar un lote en el archivo, el manifiesto de la copia lleva lineas que el del archivo ya no tiene."""
    with open(nodo.ext / "archivo-nodo/MANIFIESTO.tsv", "a") as f:
        f.write(nodo.lineas[-1].replace("open_interest", "libro_honda") + "\n")
    x, aviso = nodo.dice()
    assert x["archivo"] == {"falta": None, "falta_ts": None, "atraso_h": 0} and aviso is None


def test_disco_lleno_en_su_borde(nodo):
    (nodo.tmp / "libre").write_text("20")
    assert nodo.dice()[1] is None
    (nodo.tmp / "libre").write_text("19")
    assert "19 GB libres (umbral 20 GB)" in nodo.dice()[1]


def test_un_nombre_con_caracteres_raros(nodo):
    raro = 'coinalyze full "ñ"\n$(x)\\.enc'
    _enc(nodo.env["_copias"], raro, 1)
    nodo.lleva(raro)
    x, aviso = nodo.dice()
    assert (x["copias"]["n_enc"], x["copias"]["ultimo_enc"], x["copias"]["tamano_ok"], aviso) == (4, None, True, None)
    os.truncate(nodo.copias / raro, 5)
    hace = time.time() - 3600
    os.utime(nodo.copias / raro, (hace, hace))
    assert "de nombre ilegible" in nodo.dice()[1]


def test_sin_el_disco_de_archivo_no_hay_con_que_comparar(nodo):
    (nodo.arch / ".DISCO-ARCHIVO").unlink()
    doc = nodo.corre()
    assert doc["externo"]["montado"] is True and doc["externo"]["archivo"]["atraso_h"] is None
    ts = datetime.fromisoformat(doc["ts"])
    assert "externo" not in _p(doc, ts) and "externo" in _sj(doc, ts)


def test_un_disco_colgado_no_para_la_tarea_ni_amontona_procesos(nodo):
    visto = nodo.corre()["externo"]["visto_ts"]
    buena = (nodo.bin / "mountpoint").read_text()
    # sordo a TERM, como el que espera a un disco que no contesta
    nodo.doble("mountpoint", f"trap '' TERM\necho x >> {nodo.tmp}/colgados\nwhile [ ! -e {nodo.tmp}/vuelve ]; do sleep 0.1; done\n")
    nodo.env["EXTERNO_S"] = "1"
    try:
        for _ in range(2):
            t = time.monotonic()
            doc = nodo.corre()
            assert time.monotonic() - t < 15
            x = doc["externo"]
            assert x == {"visto_ts": visto, "montado": None, "libre_gb": None, "copias": dict.fromkeys(x["copias"]),
                         "archivo": dict.fromkeys(x["archivo"])}
            assert doc["archivo"]["sha_ok"] is True and doc["pool"]["data_pct"] == 59.1  # lo demas llega igual
        assert (nodo.tmp / "colgados").read_text() == "x\n"
    finally:
        (nodo.tmp / "vuelve").touch()
    (nodo.bin / "mountpoint").unlink()
    nodo.doble("mountpoint", buena.split("\n", 1)[1])
    nodo.env["EXTERNO_S"] = "20"
    for _ in range(50):
        if nodo.corre()["externo"]["montado"]:
            return
        time.sleep(0.1)
    raise AssertionError("el disco volvio y no se mira")


@pytest.mark.parametrize("recuerdo", ["", "ayer", "2099-01-01T00:00:00Z"])
def test_sin_recuerdo_legible_cuenta_desde_ahora(nodo, recuerdo):
    (nodo.tmp / "estado").mkdir(exist_ok=True)
    (nodo.tmp / "estado/externo-visto").write_text(recuerdo)
    (nodo.tmp / "desmontado").touch()
    x, aviso = nodo.dice()
    assert _escrito(x["visto_ts"]) < 0.05 and aviso
    assert nodo.dice()[0]["visto_ts"] == x["visto_ts"]


# --- el juicio solo: bordes, contrato viejo y nuevo ---

def _iso(horas: float) -> str:
    return f"{AHORA - timedelta(hours=horas):%Y-%m-%dT%H:%M:%SZ}"


def _con(**x) -> dict:
    """nodo.json de AHORA en punto, con el disco externo sano salvo x (copias y archivo se mezclan)."""
    return _doc(ts=_iso(0), externo=_doc()["externo"] | {k: _doc()["externo"][k] | v if isinstance(v, dict) else v for k, v in x.items()})


SEG = 1 / 3600


@pytest.mark.parametrize("cambio, avisa", [
    ({"copias": {"ultimo_ts": _iso(3 + 36)}}, False), ({"copias": {"ultimo_ts": _iso(3 + 36 + SEG)}}, True),
    ({"archivo": {"atraso_h": 36}}, False), ({"archivo": {"atraso_h": 36.01}}, True),
    ({"libre_gb": 20}, False), ({"libre_gb": 19}, True),
    ({"visto_ts": _iso(3)}, False), ({"visto_ts": _iso(3 + SEG)}, True),
    ({"montado": None, "visto_ts": _iso(3)}, False), ({"montado": None, "visto_ts": _iso(3 + SEG)}, True),
])
def test_borde_exacto(cambio, avisa):
    assert ("externo" in _p(_con(**cambio))) is avisa


def test_dos_males_salen_juntos_en_un_aviso():
    aviso = _p(_con(copias={"tamano_ok": False}, archivo={"atraso_h": 50, "falta_ts": _iso(50)})).get("externo", "")
    assert "copia cifrada diaria" in aviso and "copia del archivo de mercado: atrasada 50 h" in aviso


@pytest.mark.parametrize("campo", ["montado", "libre_gb", "copias", "archivo", "n_enc", "ultimo_ts", "tamano_ok", "suma_ok", "atraso_h"])
def test_lo_que_falta_es_sin_juzgar(campo):
    for quita in (False, True):
        d = _con()
        x = d["externo"]
        en = next(y for y in (x, x["copias"], x["archivo"]) if campo in y)
        en[campo] = None
        if quita:
            del en[campo]
        assert "externo" not in _p(d) and "externo" in _sj(d), (campo, quita)


def test_nodo_json_viejo_es_sin_juzgar_y_el_nuevo_no_mueve_las_demas_claves():
    for externo in (None, [], "x", {}, {"montado": "si", "libre_gb": "9", "copias": [], "archivo": 3, "visto_ts": "2026-12-01T00:00:00"}):
        d = _con() | {"externo": externo}
        assert "externo" not in _p(d) and "externo" in _sj(d), externo
    for resto in ({}, {"pool": {"data_pct": 91}}, {"archivo": {"sha_ok": False}}, {"archivo": {"libre_gb": None}}):
        viejo = _doc(ts=_iso(0), **resto)
        del viejo["externo"]
        assert "externo" not in _p(viejo) and "externo" in _sj(viejo)
        for x in (_con(), _con(montado=False)):
            nuevo = viejo | {"externo": x["externo"]}
            assert {k: v for k, v in _p(nuevo).items() if k != "externo"} == _p(viejo)
            assert _sj(nuevo) - {"externo"} == _sj(viejo) - {"externo"}


# --- la pasada entera ---

async def test_una_caida_un_aviso_aunque_el_bot_reinicie_y_otro_al_volver(tmp_path):
    f, enviados = tmp_path / "nodo.json", []

    async def pasa(minutos: int, **x) -> list[str]:
        """Una pasada `minutos` despues; el nodo escribio hace un minuto."""
        ahora, antes = AHORA + timedelta(minutes=minutos), len(enviados)
        f.write_text(json.dumps(_con(**x) | {"ts": f"{ahora - timedelta(minutes=1):%Y-%m-%dT%H:%M:%SZ}"}))
        await _pasada(tmp_path, ahora, enviados)  # cada pasada es un proceso nuevo: solo queda estado.json
        return [t for t in enviados[antes:] if "externo" in t]

    vista = _iso(-0.5)
    assert await pasa(0) == []
    avisos = await pasa(60, montado=False, visto_ts=vista)
    assert len(avisos) == 1 and "ALERTA" in avisos[0] and "no esta montado" in avisos[0]
    assert await pasa(65, montado=False, visto_ts=vista) == []
    assert await pasa(120, montado=None, visto_ts=vista) == []  # no se sabe: ni otro aviso ni un «resuelto» falso
    assert await pasa(180, copias={"suma_ok": None}, visto_ts=_iso(-3)) == []
    avisos = await pasa(240, visto_ts=_iso(-4))
    assert len(avisos) == 1 and "resuelto" in avisos[0] and "no esta montado" in avisos[0]
    assert await pasa(245, visto_ts=_iso(-4)) == []


async def test_si_telegram_falla_se_repite_en_la_siguiente(tmp_path):
    (tmp_path / "nodo.json").write_text(json.dumps(_con(montado=False)))
    e = {"TELEGRAM_BOT_TOKEN": "1:p", "TELEGRAM_CHAT_ID": "-1", "BOT_INFORMES": str(tmp_path)}

    async def sin_base():
        raise OSError("sin base en esta prueba")

    async def pasa(http):
        return await vigia.pasada(e, http, {"ActiveState": "active"}, sin_base, tmp_path / "estado.json", AHORA,
                                  nodo=vigia.lee_nodo(tmp_path / "nodo.json"))

    p = await pasa(httpx.AsyncClient(transport=httpx.MockTransport(lambda r: httpx.Response(500))))
    assert "externo" in p["problemas"] and "externo" not in p["notificados"]
    enviados: list[str] = []
    assert "externo" in (await pasa(_telegram(enviados)))["notificados"] and any("disco externo" in t for t in enviados)
