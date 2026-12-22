"""L52-R · la copia de HOY solo se declara OK o «ya estaba verificada» con su .sha256 LEIDO en el destino. Si solo falla ese
.sha256 se envia y se lee otra vez, sin volver a mover la copia; si sigue mal, FALLO. Un destino que no contesta, SIN JUZGAR."""

from __future__ import annotations

import ftplib
import hashlib
from datetime import timedelta

import pytest

from tests.test_copia_fuera import AHORA, HOY, Banco, Destino, _Falso, cf, nombre, verificadas

DIA = timedelta(days=1)
OTRA = hashlib.sha256(b"otra copia").hexdigest()
# lo que queda en el destino en lugar del .sha256 enviado; None: no queda nada; una excepcion: esta, y no se deja leer
DANOS = {
    "ausente": (lambda b: None, "sin .sha256"),
    "vacio": (lambda b: b"", ".sha256 vacio"),
    "cortado-1": (lambda b: b[:1], "su .sha256 no es el del registro"),
    "cortado-63": (lambda b: b[:63], "su .sha256 no es el del registro"),
    "una-letra-de-mas": (lambda b: b[:64] + b"0", "su .sha256 no es el del registro"),
    "de-otra-copia": (lambda b: f"{OTRA}  {HOY}\n".encode(), "su .sha256 no es el del registro"),
    "enorme": (lambda b: b * 40, ".sha256 ilegible"),
    "ilegible-550": (lambda b: ftplib.error_perm("550 no"), ".sha256 ilegible"),
}


class Danado(Destino):
    """Estropea el .sha256 de las copias que se envian, mientras queden `veces` (None: siempre)."""

    def __init__(self, ficheros=None, dano=None, veces=None):
        super().__init__(ficheros)
        self.dano, self.veces, self.corta = dano, veces, None

    def fabrica(self, **kw):
        return _Danado(self, **kw)


class _Danado(_Falso):
    def storbinary(self, cmd, fp, blocksize=8192):
        super().storbinary(cmd, fp, blocksize)
        if cmd.endswith(".sha256") and self.d.dano and self.d.veces != 0:
            self.d.veces = None if self.d.veces is None else self.d.veces - 1
            estropea(self.d, cmd[5:], self.d.dano)

    def retrbinary(self, cmd, cb, blocksize=8192):
        if self.d.corta and cmd.endswith(self.d.corta[0]):
            raise self.d.corta[1]
        if isinstance(self.d.f[cmd[5:]][0], Prohibido):
            self.d.ordenes.append(cmd)
            raise ftplib.error_perm("550 no")
        super().retrbinary(cmd, cb, blocksize)


class Prohibido(bytes):
    """Un fichero que el destino lista con sus bytes y no deja leer."""


def estropea(d: Destino, n: str, dano) -> None:
    b, t = d.f[n]
    queda = dano(b)
    if queda is None:
        del d.f[n]
    else:
        d.f[n] = (Prohibido(b) if isinstance(queda, Exception) else queda, t)


@pytest.fixture
def banco(tmp_path):
    return Banco(tmp_path)


def _movidas(d: Destino) -> int:
    """Cuantas veces ha viajado una copia entera, de ida o de vuelta."""
    return sum(o.startswith(("STOR", "RETR")) and not o.endswith(".sha256") for o in d.ordenes)


def _envios(d: Destino) -> int:
    return d.ordenes.count(f"STOR {HOY}.sha256")


def _dele(d: Destino) -> list[str]:
    return [o for o in d.ordenes if o.startswith("DELE")]


def _con_viejas(banco, dano=None, veces=None) -> Danado:
    d = Danado(verificadas(9), dano, veces)
    banco.registra(d.f)
    return d


@pytest.mark.parametrize("dano,por", DANOS.values(), ids=DANOS)
def test_si_su_sha256_sigue_mal_es_fallo_y_la_copia_no_se_mueve_mas(banco, dano, por):
    d = _con_viejas(banco, dano)
    assert banco.sube(d) == 1
    f = banco.filas()[-1]
    assert f["estado"] == "FALLO" and f["motivo"].endswith(f"{HOY} sigue sin verificar: {por}"), f["motivo"]
    assert (_movidas(d), _envios(d), _dele(d)) == (2, 2, [])  # una subida y una rebajada; el .sha256, dos veces
    for i in range(1, 20):  # diez dias, dos pasadas al dia, la misma copia
        assert banco.sube(d, AHORA + i * DIA / 2) == 1
        assert banco.filas()[-1]["estado"] == "FALLO" and por in banco.filas()[-1]["motivo"]
    assert (_movidas(d), _envios(d), _dele(d)) == (2, 21, [])
    d.dano = None
    assert banco.sube(d, AHORA + 10 * DIA) == 0
    f = banco.filas()[-1]
    assert f["estado"] == "OK" and f["motivo"].startswith("verificada: rebajada en la pasada de 2026-12-08T13:45:00Z")
    assert f"no valia ({por}): enviado otra vez y leido" in f["motivo"]
    assert _movidas(d) == 2 and d.f[HOY + ".sha256"][0].split()[0].decode() == f["sha256"]
    assert banco.sube(d, AHORA + 11 * DIA) == 0 and banco.filas()[-1]["motivo"].startswith("ya estaba verificada")


@pytest.mark.parametrize("dano,por", DANOS.values(), ids=DANOS)
def test_bien_justo_al_segundo_envio(banco, dano, por):
    d = _con_viejas(banco, dano, veces=1)
    assert banco.sube(d) == 0
    f = banco.filas()[-1]
    assert f["estado"] == "OK" and (_movidas(d), _envios(d)) == (2, 2)
    assert f["motivo"] == f"verificada leyendo el destino; su .sha256 no valia ({por}): enviado otra vez y leido"
    assert len(_dele(d)) == 6  # hoy ya es una de las siete: la retencion corre


@pytest.mark.parametrize("vuelve", [True, False])
@pytest.mark.parametrize("dano,por", DANOS.values(), ids=DANOS)
def test_una_ya_verificada_que_pierde_su_sha256(banco, dano, por, vuelve):
    d = _con_viejas(banco)
    assert banco.sube(d) == 0
    estropea(d, HOY + ".sha256", dano)
    d.dano = None if vuelve else dano
    d.ordenes.clear()
    assert banco.sube(d, AHORA + DIA / 2) == (0 if vuelve else 1)
    f = banco.filas()[-1]
    assert (_movidas(d), _envios(d)) == (0, 1) and por in f["motivo"]
    assert f["estado"] == ("NADA" if vuelve else "FALLO")  # NADA: la copia no se ha vuelto a leer, no renueva la ultima OK
    d.dano = None
    assert banco.sube(d, AHORA + DIA) == 0
    assert banco.filas()[-1]["estado"] == "NADA" and _movidas(d) == 0


def test_64_caracteres_justos_son_la_suma_entera(banco):
    d = _con_viejas(banco, lambda b: b[:64])
    assert banco.sube(d) == 0 and _envios(d) == 1 and banco.filas()[-1]["motivo"] == "verificada leyendo el destino"
    assert banco.sube(d, AHORA + DIA) == 0 and banco.filas()[-1]["motivo"] == "ya estaba verificada"


def test_diez_dias_seguidos_con_una_copia_nueva_cada_dia(banco):
    """Con el .sha256 siempre mal: ningun OK, ninguna borrada, cada copia movida una vez. Al arreglarse, solo la de hoy."""
    d = _con_viejas(banco, DANOS["vacio"][0])
    oks = len([f for f in banco.filas() if f["estado"] == "OK"])
    for i in range(10):
        n = nombre(AHORA + i * DIA - timedelta(hours=4))
        banco.copia(n, b"dia %d" % i)
        for media in (0, 1):
            assert banco.sube(d, AHORA + (i + media / 2) * DIA) == 1
    assert _movidas(d) == 20 and _dele(d) == [] and sum(cf.es_copia(n) for n in d.f) == 19
    assert len([f for f in banco.filas() if f["estado"] == "OK"]) == oks and not [f for f in banco.filas() if f["estado"] == "NADA"]
    d.dano = None
    assert banco.sube(d, AHORA + 10 * DIA) == 0
    f = banco.filas()[-1]
    assert f["estado"] == "OK" and "9 sin verificar en el destino" in f["motivo"] and _movidas(d) == 20
    assert len(_dele(d)) == 6  # de las diez verificadas (nueve viejas y la de hoy) sobran tres, con su .sha256


@pytest.mark.parametrize("error", [ConnectionResetError(), EOFError(), ftplib.error_temp("421 adios")])
def test_si_se_corta_al_leer_el_de_hoy_es_sin_juzgar_y_la_siguiente_solo_lo_lee(banco, error):
    d = _con_viejas(banco)
    d.corta = (HOY + ".sha256", error)
    assert banco.sube(d) == 2
    f = banco.filas()[-1]
    assert f["estado"] == "SIN JUZGAR" and "destino se corto a mitad" in f["motivo"] and _dele(d) == []
    assert banco.sube(d, AHORA + DIA / 2) == 2 and _movidas(d) == 2
    d.corta = None
    assert banco.sube(d, AHORA + DIA) == 0 and banco.filas()[-1]["estado"] == "OK"
    assert (_movidas(d), _envios(d)) == (2, 1)  # estaba bien: no hacia falta enviarlo


def test_si_el_destino_no_admite_el_sha256_es_fallo_con_su_codigo(banco):
    class Rechaza(_Danado):
        def storbinary(self, cmd, fp, blocksize=8192):
            if cmd.endswith(".sha256") and self.d.dano:
                raise ftplib.error_perm("553 no")
            super().storbinary(cmd, fp, blocksize)

    d = _con_viejas(banco, dano=True)
    d.fabrica = lambda **kw: Rechaza(d, **kw)
    assert banco.sube(d) == 1 and "rechazo una orden (553)" in banco.filas()[-1]["motivo"]
    d.dano = None
    assert banco.sube(d, AHORA + DIA) == 0 and _movidas(d) == 2 and banco.filas()[-1]["estado"] == "OK"


# ---- cuando la copia SI hay que moverla otra vez ----
@pytest.mark.parametrize("sobra", [-1, 1])
@pytest.mark.parametrize("dano", [None, DANOS["vacio"][0]], ids=["con-ok", "solo-rebajada"])
def test_con_un_byte_de_mas_o_de_menos_se_sube_entera(banco, dano, sobra):
    d = _con_viejas(banco, dano)
    assert banco.sube(d) == (1 if dano else 0)
    b, t = d.f[HOY]
    d.f[HOY] = (b[:-1] if sobra < 0 else b + b"x", t)
    d.dano = None
    assert banco.sube(d, AHORA + DIA) == 0
    assert _movidas(d) == 4 and banco.filas()[-1]["motivo"] == "verificada leyendo el destino" and d.f[HOY][0] == banco.contenido


def test_otro_contenido_con_el_mismo_nombre_se_sube_entero(banco):
    d = _con_viejas(banco, DANOS["vacio"][0])
    assert banco.sube(d) == 1
    d.dano, nuevo = None, bytes(reversed(banco.contenido))
    banco.copia(HOY, nuevo)
    assert banco.sube(d, AHORA + DIA) == 0 and _movidas(d) == 4 and d.f[HOY][0] == nuevo
    banco.copia(HOY, banco.contenido)  # y de vuelta al primero: manda la ultima rebajada, no cualquiera del registro
    assert banco.sube(d, AHORA + 2 * DIA) == 0 and _movidas(d) == 6 and d.f[HOY][0] == banco.contenido


def test_una_rebajada_mala_no_cuenta_como_rebajada(banco):
    d = _con_viejas(banco)
    d.corrompe = True
    assert banco.sube(d) == 1
    d.corrompe = False
    assert banco.sube(d, AHORA + DIA) == 0 and _movidas(d) == 4
