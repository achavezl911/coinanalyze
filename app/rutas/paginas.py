"""Las paginas (fase 2, PR 27 · T16c), movidas de app/api.py sin cambiar ninguna respuesta: /mesa, /panel, /flujo,
/espacio, /libro y /, cada una un fichero de static/. app/api.py las monta con include_router."""

from __future__ import annotations

from fastapi import APIRouter
from fastapi.responses import FileResponse

from app.rutas.comun import STATIC_DIR

router = APIRouter()


@router.get("/mesa")
async def mesa() -> FileResponse:
    """LA MESA DE OPERACION, tambien en la ruta donde nacio (campana 130).

    Desde la campana 133 la mesa es la PUERTA y la sirve `/`, aqui abajo. Esta ruta se queda y
    sirve los MISMOS bytes: hay marcadores, auditorias y una red (K102) que la abren por `/mesa`.
    """
    return FileResponse(STATIC_DIR / "mesa.html")


@router.get("/panel")
async def panel() -> FileResponse:
    """EL PANEL VIEJO, que hasta la campana 133 servia `/`. El mismo fichero en otra puerta."""
    return FileResponse(STATIC_DIR / "index.html")


@router.get("/flujo")
async def flujo() -> FileResponse:
    """EL FOOTPRINT (campana 142, OF-2): por vela y nivel de precio, el volumen del agresor vendedor y comprador, el
    delta, los desequilibrios, el POC y la value area. La pinta static/flujo.html desde /api/orderflow/footprint."""
    return FileResponse(STATIC_DIR / "flujo.html")


@router.get("/espacio")
async def espacio() -> FileResponse:
    """EL ESPACIO (campana OF-6b, OF-6 segunda parte): 1, 2 o 4 marcos de /flujo a la vez, cada uno con su activo, su
    marco temporal y su raton y teclado; la disposicion y la vista de cada marco, en el hash. La pinta
    static/espacio.html con static/espacio/; /flujo es la unica ruta que se deja enmarcar (y solo por el mismo origen)."""
    return FileResponse(STATIC_DIR / "espacio.html")


@router.get("/libro")
async def libro() -> FileResponse:
    """EL LIBRO (campana 145, OF-4b): la escalera en vivo y el mapa de liquidez de BTC, ETH y SOL. La pinta
    static/libro.html con la historia de /api/libro/fotos y el vivo del websocket /api/libro/vivo o, si no pasa,
    /api/libro/ultimo cada segundo."""
    return FileResponse(STATIC_DIR / "libro.html")


@router.get("/")
async def index() -> FileResponse:
    """LA PUERTA ES LA MESA (campana 133; lo decidio el operador por delegacion de Alejandro).

    El panel viejo sigue entero en `/panel`, y desde cada pantalla se llega a la otra con un
    enlace a la vista. `index` conserva el nombre: es la funcion de la raiz, no la de un fichero.
    """
    return FileResponse(STATIC_DIR / "mesa.html")
