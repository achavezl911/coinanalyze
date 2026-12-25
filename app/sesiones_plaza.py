"""Las horas de las sesiones, una tabla para todos: /flujo (app/orderflow_lectura.py) y los niveles de /api/reference-levels (CAB-1).

PAN-3: Europa y EE.UU. abren por el reloj de Londres y de Nueva York, y cada sesion lleva el desfase de SU fecha (hasta el 2026-12-24
iban a sus horas de verano todo el año: en invierno el VWAP de Nueva York empezaba una hora antes de abrir). Asia sigue en UTC: son las
09:00-17:00 de Tokio, que no cambia de hora. La pagina hace la misma cuenta: static/flujo/flujo-calculo.js, SESIONES."""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta, tzinfo
from zoneinfo import ZoneInfo

SESIONES = {"dia": ("00:00", "24:00", UTC), "asia": ("00:00", "08:00", UTC),
            "europa": ("08:00", "17:00", ZoneInfo("Europe/London")), "eeuu": ("09:30", "16:00", ZoneInfo("America/New_York"))}
# Los nombres con que /api/reference-levels sirve las suyas
NIVELES = {"asia": "asia", "london": "europa", "new_york": "eeuu"}


def en_utc(dia: date, inicio: int, minutos: int, zona: tzinfo) -> tuple[datetime, datetime]:
    """La sesion [inicio, fin) que empieza ese dia de su reloj, en UTC. Ninguna de las dos plazas cambia la hora dentro de su sesion."""
    s = (datetime.combine(dia, datetime.min.time(), zona) + timedelta(minutes=inicio)).astimezone(UTC)
    return s, s + timedelta(minutes=minutos)


def de_hoy(dia: date) -> dict[str, tuple[datetime, datetime]]:
    """Las tres de los niveles, con las horas que tienen ese dia. Las tres empiezan y acaban dentro del dia UTC."""
    fuera = {}
    for nombre, plantilla in NIVELES.items():
        abre, cierra, zona = SESIONES[plantilla]
        ini, fin = (int(h[:2]) * 60 + int(h[3:]) for h in (abre, cierra))
        fuera[nombre] = en_utc(dia, ini, fin - ini, zona)
    return fuera
