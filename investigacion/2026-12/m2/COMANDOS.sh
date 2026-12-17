#!/bin/bash
# M2 · todo lo corrido, en orden (2026-12-17). PY = envoltorio del venv de investigacion. NO relanzar entero: el paso 7 abre el
# sellado y deja un cerrojo (/datos/investigacion/fable-1216/m2/SELLADO_MIRADO.json); una segunda vez se niega.
PY="bash /home/impl/scripts-t42/py.sh"
S=/home/impl/wt-fable-investigacion/investigacion/2026-12/m2/scripts

# 1. Formas de los insumos (no mide): nombres, fechas, cabeceras.
$PY $S/m2_inspecciona.py x
# 2. Preregistro ANTES de medir (8 familias, mismo fichero).
bash $S/registra_m2.sh
# 3. Base por evento (privada). La primera corrida fallo al guardar (faltaba la carpeta privada) despues de imprimir solo el
#    contraste con har_BTCUSDT.tsv; se anadio os.makedirs y se repitio. ~30 s.
$PY $S/m2_base.py
# 4. Fase seleccion: replica de #34b (el sellado ya gastado), QLIKE, calibracion, ELECCION, tasas, Brier, horas, costes (AS).
$PY $S/m2_mide.py seleccion
# 5. Ensayo del codigo de la fase sellado sobre el tramo de SELECCION (salida privada; no toca el sellado). Dos veces: la
#    segunda tras fijar la regla de las replicas con un tercil vacio y anadir n_bajo / n_alto a la tabla.
$PY $S/m2_mide.py ensayo
$PY $S/m2_mide.py ensayo
# 6. Enmienda 1 del preregistro + eleccion congelada + codigo, registrados ANTES de abrir el sellado.
bash $S/registra_enmienda1.sh
# 7. SELLADO, una sola vez.
$PY $S/m2_mide.py sellado
# 8. Resumen de tablas (no mide), ambiguas a 1 min resueltas con operaciones reales, decisiones compuestas y log.
$PY $S/m2_resumen.py
$PY $S/m2_ambiguas.py
bash $S/cierra.sh
bash $S/cierra.sh   # repetido tras quitar las fechas de las tres filas M2-AMBIGUAS (idempotente)
