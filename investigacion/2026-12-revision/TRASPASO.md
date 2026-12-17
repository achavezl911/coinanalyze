# Traspaso de la revisión externa

Rama impl/revision-investigacion, base ea1b0363. Cambios locales sin commit. Las entradas son de mercado. Ninguna tarea de explotación o publicación forma parte de esta entrega.

## Lectura

1. Empezar por INFORME.md, REPRODUCCION.tsv y NEGATIVOS.md. Comparar por nombre, definición, soporte, horizonte, lado y unidad. Las cifras de intervalos en la réplica conservan el número de remuestreos histórico cuando se identifica así en la causa o en el informe. Los intervalos nuevos tienen prioridad para incertidumbre.
2. PREREGISTROS.tsv contiene instante UTC, ruta y SHA-256 de cada plan. El complemento W1 describe comprobaciones posteriores y no decide. HIPOTESIS.tsv desglosa familias, pruebas y dimensiones. L es liderazgo de precio. R significa réplica. Las filas descriptivas cuentan combinaciones, no pruebas inferenciales. Para H3 los valores históricos cero equivalen a cero excedencias de 200.
3. CIFRAS.tsv contiene una observación por estimación clave. N es la unidad analítica, bloques el número de meses o días cuando se conservó. Consultar las tablas del módulo para estimaciones de control y tamaños de celdas. IC95 se expresa en la misma unidad de la cifra. NA significa indisponible o inaplicable. No convertirlo en cero.

## Flujo y archivos

- Corte local y manifiestos → scripts/corte.py, sql/produccion.sql y scripts/calidad.py → COBERTURA, DELTA y T42. El indicador de repetición de marca temporal en eventos no se interpreta como ID duplicado.
- Guiones de referencia y ZIP → original.py, replica.py y complemento.py → registros privados, barras, errores y COSTES_R. La primera ruta requiere los insumos locales sin cambios. Solo se ejecutan las partes autorizadas. El comparador tabla_r.py combina lectura de los registros con transcripción de resultados agregados de esta corrida y referencias publicadas. No usarlo como importador genérico de otro corte. margenes.py y margenes34a.py recalculan IC pareados de los mismos estimandos. Los originales conservan peculiaridades de calendario. No reutilizar el decil de predicciones de la muestra como regla en vivo.
- Minutos de v2 → m1.py → RV, M1 y cinta privada. En M1 el sufijo par restringe los dos pronósticos al mismo soporte. Ayer y EWMA se comparan siempre en fechas HAR. Sin días de relleno.
- m2.py → SIGMA, TERCILES, M2 y ventanas privadas. L y C representan largo y corto. V representa vencimiento. Horas y fecha se refieren a UTC. Las distancias de M2 son logarítmicas. Los métodos raíz y suma coinciden hasta 24 h. Brier común y propio no se intercambian.
- constantes.py → MULTIPLICADORES usando solo A+S. t46.py aplica esos valores a las ventanas de G. En T46 las distancias son porcentajes simples. DIF_T46, EXCURSIONES e INTERVALOS distinguen posición, recorrido completo y pérdida de cola. Los archivos de evento permanecen fuera del árbol.
- mercados.py → MERCADOS, LIDER y T32. Ida significa Binance antes. Reloj horario de cierre. Regímenes alta, media, baja con signo de tendencia de siete días. IC para grupos marginales y regímenes, cruce horario por día solo puntual. t26.py → T26. Tiempos en horas y financiación en pb de coste por pago. t41.py → T41. Los bordes de histogramas dan un intervalo de discretización separado del IC estadístico. Los campos con sufijo max indican cota favorable de inclusión de eventos.
- sintesis.py → HIPOTESIS y CIFRAS. verifica.py comprueba coherencia, elegibilidad y hashes de planes. huellas.py registra el contenido privado relativo a /home/revisor/privado. No adjuntar los insumos, los registros de ejecución ni sus particiones al repositorio.

## Reproducción técnica

Python 3.13.5 del entorno indicado en COMANDOS.sh, dependencias en entorno.txt. No se instaló nada. El script de comandos conserva las horas de lanzamiento y comenta intentos ya corregidos. Presenta la secuencia reproducible en serie. Ciertas lecturas de entrada independientes se solaparon en la sesión. Las consultas usan seis hilos como máximo por conexión y cuatro para T41, memoria configurada de 10 GB por conexión, BLAS a un hilo. No se midió el pico de memoria del proceso completo.

La ejecución de COMANDOS.sh regenera las salidas en las rutas indicadas. Revisar primero las huellas si se comparan copias. No ejecutar para obtener una segunda validación. Los resultados agregados se pueden auditar sin repetir el análisis de los tramos. Desde este directorio, la comprobación local se realiza con los comandos siguientes.

```sh
export PYTHONDONTWRITEBYTECODE=1 OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1
B=/opt/investigacion/venv/bin/python
$B -m pytest -q -p no:cacheprovider pruebas
$B scripts/verifica.py
awk -F '\t' 'NR>1 {print $3"  "$2}' PREREGISTROS.tsv | sha256sum -c -
awk -F '\t' 'NR>1 {print $3"  /home/revisor/privado/"$1}' HASHES.tsv | sha256sum -c --quiet -
```

Los binarios serializados pueden cambiar de hash por orden físico entre ejecuciones. La referencia es la entrega presente. El control sustantivo son las cifras en su muestra exacta y los criterios registrados.

En REPRODUCCION las filas H6 de control llevan el N de eventos que determina los pesos. Los conjuntos de referencia antes de reponderar incluyen 8.775 y 2.118 ventanas fuera del umbral en los respectivos tramos. En H4 las filas de control indican el tamaño del conjunto de referencia sin reponderar. En los contrastes de meses escasos no se interpreta el número de remuestreos como información adicional.
