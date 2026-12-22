# Lo que se congela tras ajuste y seleccion

Todo lo demas (F1, F2, F3, F4, F6 y el resto de F5 y F7) salio RUIDO o SIN CALIBRAR: no se congela y no se vuelve a mirar.

| Id | Hipotesis | Ajuste | Seleccion | Signo que se espera | Cierre |
|---|---|---|---|---|---|
| C1 | S1 de la tendencia E en 3m (la etiqueta sigue igual 10 velas despues, menos lo que da el azar) | -0,044 | -0,033 | negativo | 1 |
| C2 | S1 de E en 9m | -0,048 | -0,034 | negativo | 1 |
| C3 | S1 de E en 15m | -0,050 | -0,040 | negativo | 1 |
| C4 | S1 de la tendencia D en 3m | -0,039 | -0,042 | negativo | 1 |
| C5 | S1 de D en 9m | -0,022 | -0,033 | negativo | 1 |
| C6 | MAG de `choch` en 3m (recorrido en 30 min tras cerrar mas alla del ultimo pivote contra la tendencia), contra A y B | -0,033 | -0,037 | negativo | 2 |
| C7 | S1 de E en 1h | -0,040 | -0,038 | negativo | 2 |

- Definiciones, codigo y umbrales: los del preregistro comun, F7 y F5, sin tocar.
- Definicion de tendencia para la pantalla, por la regla escrita antes de medir (mayor mejora media de S1 en ajuste entre los marcos
  calibrados): **D** (+0,004 de media frente a -0,038 de E).
- Tramo ya usado (2025-07-01..2026-12-15): `usado.py`, una sola vez. No decide.
- Confirmacion: datos desde 2026-12-23T00:00Z, `confirma.py`. Cierre 1 (C1-C5): 13 semanas. Cierre 2 (C6, C7): 52 semanas, porque con 13 su
  intervalo seria mas ancho que el efecto. Cada cierre se corre UNA vez.

## Orden de los hechos

Las horas y los puntos 1 a 3 son de la primera sesion (`tdiv`); el 4, de la continuacion (`tdivc`).
1. C1-C6 se congelaron a las 14:18Z del 2026-12-22 y se miro el tramo ya usado (tablas/usado.tsv).
2. Despues se encontro un fallo en `reflejada()`: tras el hueco de SOL de febrero de 2022, SOL se quedaba sin series de azar, y el control de S1
   salia solo de BTC y ETH. Se arreglo, con su prueba, y se repitieron F7 y las filas C1-C5 del tramo usado (tablas/usado_corregido.tsv). La
   primera version queda publicada: tablas/F7_primera.tsv y tablas/usado.tsv. Las cifras de arriba son las corregidas; ninguna cambia mas de 0,006.
3. Con el arreglo, E en 1h pasa Holm tambien en seleccion (antes, 0,13). Es la unica clase que cambia. Se congela como C7 AHORA, antes de mirar el
   tramo ya usado para ella.
4. El mismo 2026-12-22, antes de que empiece el tramo futuro, el protocolo se vuelve a cerrar porque `base.py` cambia en dos cosas: la carpeta de datos
   (`tdivc`) y que el OI publicado a 0 es un hueco. Ninguna de las siete usa OI: F7 y F5 salen iguales byte a byte y el ensayo de `confirma.py`, tambien.
   La base que lee `confirma.py` vive en /datos/investigacion/trading12/tdivc/base; si se borra, los pasos 1 y 2 de COMANDOS.sh la rehacen identica.
