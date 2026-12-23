"""T57-B · la fila `derivados:funding` de pipeline_heartbeat, y la de OKX, no deshacen un despliegue ni una vuelta atras.

/api/healthz juzga todas las filas, tambien las que ya nadie escribe. Estas dos se libran por su prefijo: `derivados` esta en
HEALTHZ_INFORMATIVOS desde T30a, asi que el release de origin/main ya las publica sin que cuenten. Aqui corre ese release de
verdad (su API y su scripts/smoke_test.sh, el molde de tests/test_l5b_vuelta_atras.py) sobre la base con el esquema nuevo."""

from __future__ import annotations

import time

import pytest
from test_l5b_vuelta_atras import ROOT, _corre, _healthz, _humo, _sql, _vuelve, anterior, api, dsn  # noqa: F401 - fixtures

from app.derivados import SERVICIO_OKX
from app.funding_pago import SERVICIO_FUNDING

FILA = ("INSERT INTO pipeline_heartbeat (service, updated_at, status, detail) VALUES ('{}', now(), '{}', 'okx_swap BTC: falta el pago')"
        " ON CONFLICT (service) DO UPDATE SET updated_at = now(), status = EXCLUDED.status")


@pytest.mark.parametrize("estado", ["degraded", "error"])
def test_el_release_de_main_no_juzga_el_latido_del_funding(anterior, dsn, api, tmp_path, estado):  # noqa: F811
    """Mal y al dia, y mal y sin que nadie la escriba ya: 0, 14, 16 y 120 minutos (el tope es de 15)."""
    propias = (SERVICIO_FUNDING, SERVICIO_OKX)
    try:
        for minutos in ("0", "14", "16", "120"):
            _corre(ROOT, dsn, "entera")
            _sql(dsn, *(FILA.format(s, estado) for s in propias))
            h, r = _vuelve(anterior, dsn, api, minutos, tmp_path)
            assert (h["status"], r.returncode) == ("ok", 0), (minutos, r.stderr)
            info = {s["service"]: s["failing"] for s in h["informative_services"]}
            assert all(info[s] is True for s in propias)  # se ve que falla, y no cuenta
        desde = time.time()  # un despliegue: el servicio nuevo late mal despues del reinicio
        _corre(anterior, dsn, "servicios")
        _sql(dsn, *(FILA.format(s, estado) for s in propias))
        assert _healthz(api)["status"] == "ok" and _humo(anterior, api, desde, tmp_path).returncode == 0
        _sql(dsn, FILA.format("funding", estado))  # control: la misma fila sin el prefijo lo tira
        assert _healthz(api)["status"] == "degraded" and _humo(anterior, api, desde, tmp_path).returncode == 86
    finally:
        _sql(dsn, "DELETE FROM pipeline_heartbeat WHERE service LIKE '%funding' OR service LIKE 'derivados%'")
