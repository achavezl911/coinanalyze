"""Lo carga solo cada python que arranca una prueba (tests/conftest.py pone esta carpeta en PYTHONPATH). Solo cierra la red."""

import sin_red

sin_red.cierra()
