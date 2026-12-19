import shlex
from pathlib import Path
from types import SimpleNamespace

import pytest
from pydantic import ValidationError
from starlette.requests import Request

import app.api as api
from app.config import Settings


def test_lista_vacia_deniega(monkeypatch):
    monkeypatch.setattr(api, "SETTINGS", SimpleNamespace(API_INTERNAL_ALLOWED_CIDRS=()))
    peticion = Request({"type": "http", "client": ("127.0.0.1", 8000)})
    assert api.client_ip_allowed(peticion) is False


def test_configuracion_rechaza_lista_vacia():
    with pytest.raises(ValidationError, match="API_INTERNAL_ALLOWED_CIDRS"):
        Settings(_env_file=None, API_INTERNAL_ALLOWED_CIDRS=())


@pytest.mark.parametrize("valor", ["", "   ", " , , ", "[]", '["", "  "]'])
def test_arranque_rechaza_csv_y_json_vacios(monkeypatch, valor):
    monkeypatch.setenv("API_INTERNAL_ALLOWED_CIDRS", valor)
    with pytest.raises(
        ValidationError, match="API_INTERNAL_ALLOWED_CIDRS must contain at least one CIDR"
    ):
        Settings(_env_file=None)


@pytest.mark.parametrize("valor", ["127.0.0.1/32,192.0.2.0/33", '["::1/128", "2001:db8::/129"]'])
def test_un_cidr_mal_formado_invalida_toda_la_lista(valor):
    with pytest.raises(ValidationError, match="API_INTERNAL_ALLOWED_CIDRS"):
        Settings(_env_file=None, API_INTERNAL_ALLOWED_CIDRS=valor)


@pytest.mark.parametrize(
    "host,permitida",
    [
        ("127.0.0.1", True),
        ("127.0.0.2", False),
        ("::1", True),
        ("::2", False),
        ("10.10.99.255", False),
        ("10.10.100.0", True),
        ("10.10.100.7", True),
        ("10.10.100.15", True),
        ("10.10.100.16", False),
    ],
)
def test_redes_por_defecto_y_sus_limites(monkeypatch, host, permitida):
    monkeypatch.delenv("API_INTERNAL_ALLOWED_CIDRS", raising=False)
    monkeypatch.setattr(api, "SETTINGS", Settings(_env_file=None))
    peticion = Request({"type": "http", "client": (host, 8000)})
    assert api.client_ip_allowed(peticion) is permitida


@pytest.mark.parametrize(
    "valor",
    [
        "192.0.2.1/32, 2001:db8::/126, 192.0.2.1/32",
        '["2001:db8::/126", "192.0.2.1/32", "2001:db8::/126"]',
    ],
)
def test_redes_repetidas_en_distinto_orden(monkeypatch, valor):
    ajustes = Settings(_env_file=None, API_INTERNAL_ALLOWED_CIDRS=valor)
    monkeypatch.setattr(api, "SETTINGS", ajustes)
    for host, permitida in [("192.0.2.1", True), ("2001:db8::3", True), ("2001:db8::4", False)]:
        peticion = Request({"type": "http", "client": (host, 8000)})
        assert api.client_ip_allowed(peticion) is permitida, host


@pytest.mark.parametrize("cliente", [None, ("", 8000), ("invalida", 8000), ("192.0.2.1", 8000)])
def test_una_cabecera_no_sustituye_al_cliente(monkeypatch, cliente):
    ajustes = Settings(_env_file=None, API_INTERNAL_ALLOWED_CIDRS=("127.0.0.1/32",))
    monkeypatch.setattr(api, "SETTINGS", ajustes)
    peticion = Request(
        {
            "type": "http",
            "client": cliente,
            "headers": [(b"x-forwarded-for", b"127.0.0.1")],
        }
    )
    assert api.client_ip_allowed(peticion) is False


def test_la_unidad_de_la_api_solo_confia_en_el_proxy_local():
    unidad = Path("deploy/systemd/coinalyze-api.service").read_text(encoding="utf-8")
    inicio = [linea for linea in unidad.splitlines() if linea.startswith("ExecStart=")]
    assert len(inicio) == 1
    args = shlex.split(inicio[0].removeprefix("ExecStart="), comments=True)
    assert "app.api:app" in args
    assert args.count("--proxy-headers") == 1
    assert "--no-proxy-headers" not in args
    assert [a for a in args if a.startswith("--forwarded-allow-ips")] == [
        "--forwarded-allow-ips=127.0.0.1"
    ]
