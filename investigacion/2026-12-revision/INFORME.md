# Revisión externa de #32–#34 y del diseño de riesgo

17 de diciembre de 2026 UTC · base ea1b0363 · BTC, ETH y SOL · solo diseño

**Mantener HAR por activo como referencia diaria. Mostrar la distancia al stop en σ y conservar las barreras especificadas por el usuario.** La corrección a varios días mejora las seis estimaciones puntuales de QLIKE a las 00 UTC, pero ninguna supera Holm. Escalar la distancia en porcentaje con nominal constante **aumentó** la pérdida del peor 5% en los seis casos principales. El cambio de tamaño merece una lectura separada.

| Módulo | Decisión | Evidencia decisiva o límite |
|---|---|---|
| M1 | Referencia de riesgo diario | 11 de 12 contrastes favorables. La excepción es MAE de varianza SOL contra ayer |
| M2 | Tasas base con margen. Suma de varianzas en paralelo, sin declarar calibración | BTC 3 d, ΔQLIKE −0,01821, p de Holm 0,0516. ΔBrier común +0,00014 |
| T46 | Descartar el cambio automático propuesto | BTC largo 24 h, 452 entradas. Pérdida de cola 214,3 → 293,1 pb. Esperanza neta −21,55 → −26,05 pb |
| T26 | Describir desvío, financiación y censura | BTC Binance, 11.977 desvíos válidos. 1.034 sin reducción a la mitad en 24 h |
| T32 | Contexto de magnitud y reloj | Una asimetría de 36 sobrevive con el mismo signo en selección. No establece quién origina el movimiento |
| T41 | Mostrar definición, unidad, cobertura, frecuencia y volumen | BTC perpetuo, umbral semanal de grupos, 32,80/h y 11,78% de USD. Al aplicar ese mismo umbral a filas, 8,06/h y 3,06% |

## Cómo leer las cifras

A es ajuste hasta diciembre de 2023. S es selección de enero de 2024 a junio de 2025. G empieza el 1 de julio de 2025. En #33/#34 llega al 15 de diciembre de 2026 incluido y está **gastado**. Su repetición aquí es aritmética. En los estudios nuevos G termina al agotarse la cinta, como máximo el 13 de noviembre a las 00 UTC, extremo excluido para minutos de apertura. OKX termina ocho horas antes. Las conclusiones nuevas se refieren a hipótesis registradas y a mercados ya conocidos. No hay confirmación en activos intactos.

[CIFRAS.tsv](CIFRAS.tsv) contiene las estimaciones con IC95. [REPRODUCCION.tsv](REPRODUCCION.tsv) separa publicado, réplica, diferencia y causa en 379 filas. Una diferencia se calcula como réplica menos original. En predicción, las pérdidas menores son mejores. IC en las consultas antiguas también significa correlación de rangos. Las frecuencias nuevas son fracciones. Los costes y rendimientos se expresan en puntos básicos sobre el presupuesto. N es el número que efectivamente contribuye a la estimación, después de filtros. Se indican bloques para no confundir ventanas, observaciones independientes y meses. Las filas de los tres activos, los dos lados y los distintos relojes no se suman como muestras independientes.

Se registraron 72 contrastes nuevos en cuatro familias de 12, 12, 12 y 36. Holm bilateral al 5% dentro de cada familia. [HIPOTESIS.tsv](HIPOTESIS.tsv) contabiliza además 141 variantes históricas, incluidas las descartadas, tres líneas fuera de alcance y 6.760 combinaciones descriptivas según las dimensiones indicadas en cada fila. Estas últimas incluyen las bases de los contrastes y controles idénticos. No son otras 6.760 oportunidades de decisión. Los años, tramos y columnas de una misma estimación son desgloses. Las p en blanco indican que no se hizo inferencia nueva. Las p de permutación antiguas están en la réplica.

Remuestreo pareado de días en #32 y meses de origen en el resto, 10.000 réplicas, semilla 32052, IC percentil. Se muestrean bloques con reemplazo, se preserva su tamaño real y se recalculan diferencias y colas. Para p se usa la proporción bilateral de errores bootstrap centrados tan extremos como la estimación, con corrección de uno. IC percentil y p centrada pueden discrepar con asimetría. Holm opera sobre p sin redondeo de presentación. Los horizontes se completan dentro de cada tramo nuevo. Los meses parciales y las ventanas que comparten días cerca de cambios de mes limitan la precisión. El remuestreo condiciona en los pronósticos y umbrales ya estimados.

## W1 · Qué reproduce y qué se escapó

### Fechas, cobertura y unidades

Los 11 comprimidos del corte coincidieron con su manifiesto en bytes, filas y SHA-256. Ver [COBERTURA.tsv](COBERTURA.tsv). En el control de v2 cuadran tamaño y SHA calculado con los del manifiesto de 22.783 fuentes, 509.629.664.549 bytes. Otras 1.313 son anteriores al inicio. Esto verifica el registro de T42. No se volvieron a leer los 510 GB. [T42.tsv](T42.tsv) recoge por serie inicios, duplicados, huecos y contraste de ΔCVD del informe de v2. Una marca repetida en liquidaciones no prueba duplicación de evento.

- Binance perpetuo empieza en enero de 2020 para BTC y ETH y el 14 de septiembre para SOL. En Bybit, el primer perpetuo BTC es del 25 de marzo de 2020 y el spot del 1 de diciembre de 2022. OKX spot empieza el 31 de agosto de 2021 a las 16 UTC y el swap el 30 de septiembre a las 16 UTC. El doble lado del primer octubre no permite firmar. Los segundos enteros de Bybit tampoco permiten reconstruir grupos de milisegundo.
- Una partición con cobertura completa puede contener intervalos sin operaciones. En BTC perpetuo Binance hay hasta 4.320 minutos seguidos sin precio de ejecución. No se transportó el cierre ni se imputó un retorno cero. Para inferencia entre mercados se parte de enero de 2023, cuando existen los seis mercados y ha pasado el cambio de resolución.
- Las liquidaciones propias comienzan el 9 de noviembre a las 03:53:58 UTC. Hay 402.144 filas hasta el 15 de diciembre a las 00:09:59. Entre el 16 de noviembre a las 15:30:57 y el 18 a las 02:05:43 pasan 34,58 h sin eventos de ninguna de las dos bolsas. Por bolsa, 34,58 y 34,71 h. Coincide con 34,60 h entre marcas del flujo. Con días sueltos del archivo público no se repara una discontinuidad de captura.
- En los minutos comunes de BTC, Δ = 2 × compra base − volumen base coincide con el delta de operaciones a menos de 0,01 BTC en 45.534 de 45.858. Correlación 0,9563. El 1,7% de error de volumen de d2.sql usa en el denominador también los minutos sin pareja. Con su fórmula sale 1,689% y en soporte común 1,909%. Véase [DELTA.tsv](DELTA.tsv). En las 3.240 marcas comunes de v2 y flujo propio de noviembre, la mediana del error absoluto de delta es prácticamente cero, pero el máximo es 635,21 BTC. T42 localiza los cuatro errores relevantes junto a reconexiones.
- El cotejo de noviembre de #33 sí da 43.200 frente a 42.717 minutos. Sobre estos últimos, igualdad absoluta a 1e−7 en cierre, volumen y compra de 99,981%, 86,289% y 92,853%. La prueba exploratoria a 0,01 da 99,981%, 92,205% y 96,100%. El redondeo explica el 100% de cierre. No se acreditan 99,3% y 99,4% en cantidades. v1.sql del paquete SQL solo extrae columnas y no especifica la tolerancia. Este nombre de consulta no designa un derivado usado.

### Los 118 días de #32

El cubo se fecha por apertura, en UTC. El intervalo nominal del 18 de agosto al 16 de diciembre excluido tiene 120 fechas. El corte local acaba el **15 a las 00:10**, con dos velas de cinco minutos de esa fecha. La extracción q15.sql usa un límite inferior móvil. En mide2.py:5–6 solo hay un filtro inferior. La consulta original está fechada el 16 hacia las 06 UTC.

| Paso BTC | Medida local |
|---|---|
| Precio a 15 min desde el 18 | 11.423 cubos observados en 120 fechas. 11.421 con tres velas. El 27 de octubre faltan 00:00 y 00:15, y 00:30 tiene dos. El otro parcial es 15 de diciembre 00:00 |
| Días completos | 118 con 96 ternas. Si se admiten al menos 90 cubos, como en mide2.py:78, son 119. Se descuentan 30 para rezagos y 40 para ajustar. Quedan 49 |
| z de spot | El guion exige más de 200 observaciones previas, hasta 2.880 disponibles. Primer z el 20 de agosto a las 02:15. No hay spot el 17 de noviembre. La ventana abarca más de 30 días si hay huecos |
| Retorno futuro válido | 11.421 y 11.415 etiquetas de precio a 15 y 60 min. Con z de spot quedan 10.880 y 10.874, en **116** fechas del 20 de agosto al 14 de diciembre |
| Cinco series disponibles sin imputar | Primera fila el 20 de agosto a las 15:00. Inicio de prueba 45 días después, el 4 de octubre. A 1 h quedan 5.986 filas de **71** fechas. El umbral de decil original se eligió sobre todas las predicciones de prueba |

Hay dos formas de llegar al número 118. Por integridad de precio se obtiene exactamente en el corte. Para la muestra de spot que imprime el guion, del 20 de agosto al 16 de diciembre **incluido** hay 119 fechas, menos el 17 de noviembre quedan 118. Del 4 de octubre al 16 de diciembre incluido hay 74, menos una quedan 73. Con fin estricto el 16 a medianoche serían 117 y 72. La mañana del 16 explica simultáneamente ambos números si esas últimas barras eran válidas. Es una reconstrucción compatible con el código. El extracto disponible no permite comprobar esa mañana. El guion r1.py sí impone el extremo final y usa ternas completas. De 96 + 24 días previstos hay 96 + 23.

En el tramo común del 18 de agosto al 12 de noviembre hay 125.280 minutos públicos y 124.451 locales emparejados. Coinciden 99,984% de cierres y 98,778% de volúmenes a 1e−7. A 15 minutos coinciden 8.348 de 8.350 cierres. HAR sobre esos 87 días produce 17 errores y MAE log de 0,75685 local y 0,75684 público. No se empalmó diciembre con otra fuente.

### Resultados de la réplica

- **#32.** Momentum 1 h, N 2.348 con |z|>1, bruto −0,77 y neto histórico −11,77 pb frente a −11,6 publicado. Liquidaciones largas, 293 frente a 316, bruto +4,13 y neto −6,87 frente a −5,6. Las cortas tienen 202 elegibles frente a 249. En 1.394 de los 11.423 cubos no hay observación de liquidaciones y solo 4.033 tienen las tres. El guion sustituía ausencia por cero. En q15 se conserva la suma disponible y se excluye la ausencia total. En R1 se exigen los tres componentes. No se puede atribuir la diferencia únicamente a la última fecha.
- **Exclusiones.** El mandato de reproducir cada cifra choca con R6 y las exclusiones del encargo de fondo. Se conservaron como originales −13,4 y −12,4 pb de spot y ΔOI, −4,2 de cortos, R² de −0,29% y −0,49%, acierto 50% y decil neto −13,0 y −15,4. No se estimaron esas predicciones, H1, resultados direccionales H2/H3, resultado H5 ni signo por delta, OI o funding en #34c. Contar elegibilidad no implica verificar rendimiento. Las series de libro, archivo y derivados en vivo ausentes del manifiesto tampoco se certifican.
- **#32-R1.** Coinciden las cuatro celdas H2 de A+S con 243, 17, 24 y 271 observaciones. En H3 sobre magnitud, los dos campos de liquidaciones dan p empírica 0,030 en A+S al respetar ausencias. Los desplazamientos de 96 filas válidas pierden alineación por día en series dispersas. H4 pasa de 224 a 82 casos en A+S y de 49 a 24 al final. A+S da TP 30,5%, SL 48,8%, retorno a 4 h −1,9 pb. El neto publicado restaba 11 al retorno a plazo, sin ejecutar la barrera. H6 reproduce 36,7/28,1 y 126,9/87,4 pb en 435 eventos frente a controles. En el tramo de 23 días son 58,7/62,3 y 168,3/208,8 con 86 eventos. El control es una media de cuantiles por decil, distinta del cuantil de una mezcla.
- **#33 y #34a.** Coinciden 2.541 días, 1.066/547/533 pronósticos y los errores publicados a tres decimales. En G BTC, 0,531/0,646/0,612 HAR/ayer/EWMA, GARCH y GJR 0,606 ambos. ETH 0,505/0,601/0,572 y SOL 0,470/0,542/0,527. El plan inicial decía reajuste diario, el código es mensual. har.py reinicia el cierre previo en cada fichero. m1.py lo enlaza. La diferencia BTC de 0,531360 a 0,531340 queda oculta al redondear.
- **#34b.** En BTC G largo 1:1 vuelven a salir 25%, 28%, 31% y 22% con 1.598, 532, 177 y 58 ventanas. A 9 días hay 13 TP, 21 SL y 24 vencimientos. El margen histórico de TP es 12–32% y el de 10.000 remuestreos de bloques mensuales 12,5–33,3%. La referencia simulada, añadida después, da 61–62% de toque según plazo. El 50/50 o 33/67 sin plazo no es una probabilidad incondicional de TP. Los terciles originales usan toda la distribución del tramo y pueden dejar un grupo vacío en el remuestreo. En el cálculo de márgenes se excluyen remuestreos con un grupo vacío. El reparto de 8 h ya contiene 00, 08 y 16 UTC. En los demás plazos sí se partía solo de medianoche. La condición de fin usa el inicio de la última barra y pierde una ventana completa si termina justo después de ella.
- **#34c.** 60.984 h, reversión a 1 h con correlaciones −0,058/−0,067/−0,028 y netos −9,9/−8,2/−11,6. A 4 h −9,4/−5,3/−11,9 pb. Cuentas a 4 h en A, +11,2 bruto y +0,2 tras comisión, se apaga después. El código asigna rangos sucesivos a empates, puede usar etiquetas que cruzan el cambio de tramo y exige una barra adicional para el objetivo de 1 h. Son cifras históricas, sin decisión nueva. [COSTES_R.tsv](COSTES_R.tsv) distingue el escenario con pagos observados hasta el corte público y los nominales. H4 final queda sin soporte de pagos común.

## M1 · Varianza diaria

El HAR corto de #32 dio 0,795 frente a 0,771 de ayer y 0,803 de EWMA, contra 0,786/0,766/0,793 en los 50 días originales. La diferencia local contra ayer es +0,0233 [−0,142, +0,194] en 49 días. #32 suma cuadrados de retornos apertura-cierre de 15 min, #33 usa cierre-cierre de 5 min. Cambian calentamiento, régimen y tamaño. No hay contradicción con la ventaja de largo plazo.

En cinta v2 se exigen 288 retornos de cinco minutos diarios y 30 días de historia completa. OLS por activo sobre log RV con rezagos de ayer y medias de log RV de 7 y 30 días. Reajuste mensual expansivo tras 365 filas válidas. EWMA principal sobre log RV, λ 0,9. Para las pérdidas en nivel se exponencia, sin corrección automática. QLIKE es y/f − log(y/f) − 1. MAE está en unidades de varianza de retornos decimales.

| G, 452 días y 16 meses por activo | QLIKE HAR / ayer / EWMA | MAE × 10⁶ HAR / ayer / EWMA |
|---|---|---|
| BTC | 0,302 / 0,444 / 0,431 | 246 / 301 / 278 |
| ETH | 0,274 / 0,387 / 0,371 | 477 / 564 / 541 |
| SOL | 0,345 / 0,418 / 0,489 | 804 / 1.085 / 860 |

[M1.tsv](M1.tsv) da métricas por año y tramo, diferencias pareadas y controles secundarios. La señal es más firme en QLIKE. Para SOL, MAE frente a ayer da p ajustada 0,0749. Exponenciar un pronóstico log no estima automáticamente la media. Multiplicar por la media pasada del exponencial del residuo baja el QLIKE de BTC a 0,279, pero sube el MAE a 306 × 10⁻⁶. Es sensibilidad.

[RV.tsv](RV.tsv) distingue precio ausente de archivo ausente. En los tres activos, G tiene 500 días de velas, 498 de cinta con 288 retornos y coincidencia exacta en esos 498. Aun así cambia el entrenamiento. A soporte común BTC el QLIKE es 0,30188 en cinta y 0,30116 en velas. La pérdida de muestra por exigir historia continua importa más que el cambio de precio en G. **Refutación** en una muestra futura si no se conserva la ventaja de QLIKE frente a ambos controles por activo con intervalos y multiplicidad. No universalizar el MAE de SOL.

### Segunda medida, sobre la cinta reparada (2026-12-23)

El mismo m1.py con un solo cambio: el cierre de un minuto sin dato es el de la vela que publicó Binance (`precio_vela`: 90 minutos en BTC, 93 en ETH, 718 en SOL). QLIKE en G, primera medida → segunda. Fuente, [M1.tsv](M1.tsv) y [M1_REPARADA.tsv](M1_REPARADA.tsv); los días de velas, en [RV_REPARADA.tsv](RV_REPARADA.tsv).

| G | n | meses | HAR | ayer | EWMA | HAR por la media | EWMA en nivel |
|---|---|---|---|---|---|---|---|
| BTC | 452 → 469 | 16 → 17 | 0,3019 → 0,3015 | 0,4441 → 0,4531 | 0,4311 → 0,4291 | 0,2787 → 0,2779 | 0,3490 → 0,3469 |
| ETH | 452 → 469 | 16 → 17 | 0,2736 → 0,2783 | 0,3870 → 0,4074 | 0,3715 → 0,3723 | 0,2498 → 0,2540 | 0,2964 → 0,2968 |
| SOL | 452 → 469 | 16 → 17 | 0,3445 → 0,3371 | 0,4180 → 0,4183 | 0,4886 → 0,4798 | 0,3157 → 0,3107 | 0,4270 → 0,4190 |

G empieza el 2025-07-01 en las dos; la primera acababa el 2026-10-26 y la segunda, el 2026-11-12. HAR sigue por debajo de «ayer» y de EWMA en los tres activos, con el intervalo de la diferencia entero bajo cero. Las 405 filas `vela` de M1, que no leen la cinta, son idénticas en las dos. Con la cinta reparada y sin las velas publicadas, SOL se quedaba en 403 días.

Cuánto se mueve la σ al cambiar los pesos, con los mismos cierres y la regla de días cortos que rige, en los 90 últimos días de la cinta (2026-08-15 a 2026-11-12, n = 90 por activo):

| cambio de σ, % | 1 día, mediana / peor | 3 días | 9 días |
|---|---|---|---|
| BTC | 0,35 / +1,44 (2026-08-22) | 0,35 / +1,20 | 0,38 / +1,05 |
| ETH | 0,31 / +1,07 (2026-08-24) | 0,36 / +1,43 | 0,49 / +1,90 |
| SOL | 0,63 / +3,96 (2026-08-23) | 0,85 / +4,46 | 1,19 / +5,28 |

La mediana es la del valor absoluto; el peor, el mayor en valor absoluto, con su signo.

La regla de días cortos (276 retornos, 27 de 30 días) no cambia. Del primer día entero de cada activo al 2026-11-12, con las velas publicadas:

| | días | con 288 | cortos que cuentan (276 a 287) | no cuentan (menos de 276) |
|---|---|---|---|---|
| BTC | 2507 | 2500 | 6 | 1 |
| ETH | 2507 | 2497 | 9 | 1 |
| SOL | 2250 | 2219 | 30 | 1 |

El que no cuenta es el mismo en los tres, 2021-03-02, con 275. Sin las velas publicadas los cortos eran 11, 14 y 41. Los que quedan son minutos en que la bolsa no cruzó ninguna operación.

## M2 · Primer toque y corrección de σ

**3 y 9 días son horizontes.** En los insumos, `m2.py:3` define las duraciones, `m2.py:20–27` construye el segmento futuro y evalúa `sqrt(exp(P[d])*hs/86400)`, y `m2.py:33–34` prioriza SL. Véanse también `CONSULTAS-32-a-35.md:76` y `PARAMETROS-TRADING.md:65`. Las ventanas retrospectivas son 1, 7 y 30 días.

A cada entrada se fijan parámetros y últimas 30 log RV cerradas. Para h días se comparan √(h × f₁) y √(f₁ + … + fₕ). Cada f es la exponencial del pronóstico log diario. Al avanzar el pronóstico solo se añaden pronósticos, nunca días realizados. Se dejan nueve días entre el último origen de ajuste y la primera entrada de cada reajuste mensual. Es una trayectoria condicional central, sin integrar incertidumbre de las innovaciones. A un día dan exactamente lo mismo. Un error de calibración a un día no puede corregirse sumando un único término.

Se comparan contra la suma de cuadrados posterior, en ventanas no solapadas de cada rejilla desde enero de 2020. Las fases 00/06/12/18 UTC se informan por separado. Se desplaza también el cierre diario. Dentro de un día se usa el último pronóstico disponible. Se exigen extremos en cada minuto y se toma la primera apertura, con barreras logarítmicas. Las rejillas y los filtros distintos impiden atribuir a σ toda diferencia con #34b.

| G, 00 UTC | N | QLIKE raíz → suma | ΔBrier común | p ajustada de QLIKE |
|---|---:|---:|---:|---:|
| BTC 3 d | 149 | 0,2481 → 0,2299 | +0,00014 | 0,0516 |
| BTC 9 d | 47 | 0,2760 → 0,2364 | −0,00017 | 0,572 |
| ETH 3 d | 149 | 0,2494 → 0,2331 | −0,00640 | 0,572 |
| ETH 9 d | 47 | 0,2807 → 0,2474 | +0,00035 | 1 |
| SOL 3 d | 149 | 0,3384 → 0,3239 | −0,00265 | 0,650 |
| SOL 9 d | 47 | 0,4088 → 0,3469 | −0,00175 | 0,572 |

Los seis contrastes de Brier comparten familia con los seis de QLIKE. El Brier común predice si se toca alguna barrera fija log de ±0,02 × √días. Se usa la distribución de máximos absolutos anteriores normalizados por cada σ, con al menos 30 ventanas vencidas. El riesgo de comparar Brier al cambiar barreras es que también cambia el suceso. Por eso el Brier de TP propio, contra frecuencia expansiva previa del mismo diseño, se publica aparte y no elige método.

| BTC G, largo 1:1, suma, fase 00 | N | TP / SL / vence | TP con IC95 | Brier TP |
|---|---:|---|---|---:|
| 8 h | 1.360 | 356 / 377 / 627 | 26,2% [24,5, 28,0] | 0,1934 |
| 1 d | 452 | 132 / 144 / 176 | 29,2% [24,5, 33,8] | 0,2071 |
| 3 d | 149 | 47 / 50 / 52 | 31,5% [25,0, 38,1] | 0,2174 |
| 9 d | 47 | 11 / 16 / 20 | 23,4% [14,0, 33,3] | 0,1843 |

[M2.tsv](M2.tsv) incluye largos, cortos, 1:1 y 2:1 con ambas cotas. No hubo empate al minuto en estas pruebas. [SIGMA.tsv](SIGMA.tsv) muestra que en BTC 3 d el ΔQLIKE de las cuatro fases fue −0,0182/−0,0206/−0,0221/−0,0293. A 9 d, la tasa TP con suma va de 22,9% a 27,1% según inicio, con 47–48 ventanas por fase.

[TERCILES.tsv](TERCILES.tsv) usa los cortes de σ diaria disponibles antes de cada entrada. El código −1 reúne ventanas con tercil asignable. En BTC 9 d, 25 ventanas de calma contra 7 de turbulencia. La frecuencia de tocar alguno pasa de 84% a 76% en calma y queda en 42,9% en el alto. En calma, RV agregada / previsión baja de 1,76 a 1,54. En toda la muestra de 47, de 1,29 a 1,26. Persiste subestimación. **Refutación** de la reserva sobre usar la suma para barreras si ambas pérdidas mejoran en muestra nueva con intervalos y Holm, dirección ya favorable en selección y precisión suficiente en extremos. Con 47 casos no presentar 9 d como probabilidad calibrada.

## T46 · Distinguir distancia de exposición

Se fijaron [MULTIPLICADORES.tsv](MULTIPLICADORES.tsv) con medianas de A+S antes de evaluar los resultados de barrera en G. Para BTC 24 h, N 1.140 y mediana σ 2,3341%. La fija es ±2% simple y la escalada ±0,856874 σ. A 3 y 9 d las fijas son ±2% × √días. El control separado a 4 h tiene objetivo +1% y stop −0,5% en el sentido de la posición. Se multiplica cada distancia por σ / mediana. Sin búsqueda de óptimo. Largo y corto se calculan por separado sin escoger lado.

La salida teórica es al nivel tocado o al cierre por vencimiento. Se presupone ejecución al nivel, sin saltos. [T46.tsv](T46.tsv) explica el neto. Sobre nominal, 11 pb de comisión total, diferencial supuesto 1 pb total, deslizamiento supuesto 0,5 pb por cada 200 USD de nominal efectivo y estrés adicional de 2 pb. Los 11 cubren solo comisión. Se suma el flujo de funding observado durante la posición con signo contrario para corto, sobre nominal de entrada, desde entrada excluida hasta el fin del minuto de salida incluido. Se exigió continuidad de pagos y un pago posterior que acote la cobertura. No hay libro ejecutable histórico sincronizado. Son escenarios de fricción y no mediciones del coste real.

| BTC largo, G, presupuesto 200 USD | N | Barreras | Bruto pb | Neto pb | Estrés pb | Pérdida media peor 5% neta pb |
|---|---:|---|---:|---:|---:|---:|
| 24 h nominal | 452 | fijas | −8,21 | −21,55 | −23,55 | 214,31 |
| 24 h nominal | 452 | escaladas | −12,85 | −26,05 | −28,05 | 293,14 |
| 24 h inverso | 452 | fijas | −2,63 | −19,72 | −22,24 | 348,81 |
| 24 h inverso | 452 | escaladas | −8,91 | −25,78 | −28,29 | 224,12 |
| 4 h nominal | 2.722 | fijas | −2,75 | −15,39 | −17,39 | 63,24 |
| 4 h nominal | 2.722 | escaladas | −2,65 | −15,28 | −17,28 | 83,07 |

A 24 h, nominal fijo, hay 187 vencimientos con fijas y 136 con escaladas. Para 1.000 USD, −23,55 frente a −28,05 pb y con estrés −25,55 frente a −30,05. A 200 USD el aumento de cola es +78,84 pb [17,38, 131,55], p ajustada 0,0540. En ETH es +109,71 largo y +68,86 corto, ambas p ajustadas 0,0012. No se acredita una reducción con esperanza preservada en ningún caso principal.

El tamaño inverso multiplica el presupuesto por mediana / σ, acotado a [0,5, 2] para ambos brazos. El nominal medio BTC 24 h sube a 251,25 USD por 200 de presupuesto. En el interior de esas cotas, tamaño inverso por distancia escalada cancela σ mecánicamente. La mejora de −124,69 pb de cola frente a fijas **con ese mismo tamaño variable** coexiste con −6,06 pb de diferencia media. Frente al punto de partida, nominal y barreras fijos, la cola de la combinación sigue siendo mayor, 224,12 frente a 214,31. No confundir estabilizar dólares arriesgados con mejorar un pronóstico.

[EXCURSIONES.tsv](EXCURSIONES.tsv) mide el recorrido íntegro, incluso tras un toque. BTC largo 24 h, adversa P95/P99 de 464,5/735,7 pb y favorable 459,9/804,9. Para la pérdida de cola se toma exactamente el 5% con peso fraccional. En 47 entradas equivale a 2,35 observaciones. Los cuatro empates de ETH 4 h contando una vez cada lado y tipo de barrera se imputan a SL. La cota favorable reasigna esas salidas a TP. Por ejemplo en corto fijo hay dos de 2.722 y el neto de 200 USD varía de −12,85 a −12,74 pb. No hizo falta abrir crudos de eventos.

**Refutación** si a igual presupuesto y entradas, con costes observables y datos futuros, el extremo superior de Δpérdida queda bajo cero y el inferior de Δesperanza al menos en cero, superando multiplicidad y sensibilidades. [DIF_T46.tsv](DIF_T46.tsv) usa escalada menos fija.

## T26 · Basis, prima y financiación

Base en pb = 10.000 × (perpetuo / spot − 1), últimos precios del mismo minuto al cierre horario. Cada desvío usa la mediana de los 30 días previos, fijada al origen. Se mide la primera vez que la distancia absoluta cae a la mitad, con 24 h completas en precios y prima y siete días en pagos. La mediana incorpora observaciones censuradas. No cruzar la mitad en plazo no implica ausencia de reversión futura.

BTC en G, medias de −4,475 pb en Binance, −4,331 en Bybit y −4,301 en OKX (12.001/12.001/11.993 horas). Las medianas de tiempo son 3 h. Siguen fuera de la mitad al día 8,63%, 11,83% y 12,50% sobre 11.977/11.977/11.969 desvíos. El índice de prima BTC Binance tiene media −4,445 pb, N 11.977, y semivida empírica 3 h. Es una serie distinta del cociente de precios. Por pago de funding, el largo BTC pagó en media 0,389 pb en Binance y 0,361 en Bybit, el corto cobró el opuesto, N 1.501 por bolsa. Mediana a la mitad 24 h en ambos. [T26.tsv](T26.tsv) omite financiación OKX y primas ETH/SOL no suministradas. La sincronía es de minuto, no de la última operación exacta. **Refutación** si la mediana futura no se alcanza dentro del horizonte o cambia al medir con cotizaciones simultáneas. Mantener indicador de censura por mercado.

## T32 · Relojes y régimen

En BTC perpetuo G los precios de Bybit y OKX distan de Binance 0,80 y 0,88 pb absolutos medios. Correlaciones simultáneas de delta 0,652 y 0,683 sobre 719.955 y 719.475 minutos. [MERCADOS.tsv](MERCADOS.tsv) distingue spot y perpetuo. [LIDER.tsv](LIDER.tsv) compara correlación entre retorno previo de Binance y siguiente de la otra bolsa, menos la inversa, en rejillas de 1/5/15 minutos. Se utilizan precios, sin proyección direccional con flujo.

BTC spot Bybit a 1 min da −0,00833 [−0,01268, −0,00466], N 719.999, Holm 0,0105. Mismo signo que S pero opuesto a A. La ida es negativa y la vuelta apenas positiva. Puede reflejar reversión o microestructura. BTC perpetuo con esa bolsa cambia de signo entre S y G a pesar de Holm 0,0072. Ningún liderazgo generalizable a varios relojes.

[T32.tsv](T32.tsv) incluye horas, días (lunes 0), cruces hora-día y regímenes, por bolsa, horizonte y tramo. En BTC Binance G la magnitud media a 4 h es 66,79 pb el lunes y 31,26 el sábado, N 1.704 cada uno. Tras tendencia semanal negativa, 81,74 pb en tercil alto y 45,47 en bajo (2.362/1.931). La fracción de subidas es 50,3% y 51,3%. Son ejemplos descriptivos, no contrastes seleccionados entre celdas. Volatilidad de 24 retornos horarios cerrados ordenada en 180 días, mínimo 90 días de historia útil. **Refutación** si con relojes de ejecución más finos desaparece la asimetría o no se repite el patrón de magnitud en datos futuros. No atribuir dirección al régimen.

## T41 · La unidad cambia el recuento

En 0653b3fd, `app/orderflow.py:327–340,1566–1594,1663–1711`, se agrupa por bolsa, lado y ms. Los escalones son potencias de √2. El lunes se elige el mayor escalón cuya cola recoge al menos el 10% de USD de la semana anterior, por activo y mercado, ambos lados. Aquí se combinan las tres bolsas disponibles. En Binance una fila ya es un agregado al mismo precio.

| BTC perpetuo G, 11.992 h | Filas/h | Grupos/h | USD capturado por grupos | CV mensual de esa fracción |
|---|---:|---:|---:|---:|
| 1 M | 33,51 | 106,47 | 21,65% | 0,162 |
| 500 mil | 119,38 | 293,34 | 33,70% | 0,130 |
| 1% de valor absoluto de delta | 658,11–733,75 | 609,36–674,68 | 25,72–27,39% | 0,108 |
| Semanal de grupos | 8,06 | 32,80 | 11,78% | 0,079 |
| P99,9 por representación | 284,02 | 72,58 | 17,79% | 0,035 |

El P99,9 de recuentos usa 168 horas previas y el borde inferior del cubo. Su captura puede ser más estable que la semanal, pero mide otra cola. El semanal de grupos tuvo mediana 2.097.152 USD en perpetuo frente a 370.728 en spot BTC. Si se recalibra con filas, la mediana perpetua baja a 524.288 USD. Separar este cambio del cambio de unidad.

En 6.163 horas el delta fue negativo. Un umbral firmado admitiría cualquier tamaño positivo. En las 851 con |delta| inferior al 1% del volumen, incluso el umbral absoluto captura 70,69–72,35% del volumen agrupado. Además depende de la hora ya terminada. La frecuencia mensual agregada no resume esta degeneración local.

[T41.tsv](T41.tsv) usa importes grandes para fijos y escalones disponibles. Por debajo de 65.536 se aproxima el escalón semanal con centros geométricos del histograma. Las cotas de captura excluyen o incluyen el cubo fronterizo, condicionadas al umbral construido. Para importes grandes se clasifica por escalón antes de redondear el borde a dólares. El CV incluye el último mes parcial. **Refutación** si en periodos nuevos el semanal deja de aproximar el objetivo de volumen o la ventaja de agrupar desaparece con marcas reales de orden. Nunca identificar una cuenta, una apertura o una intención por el lado agresor.

## Consecuencias para la ficha y la posición

**T30.** Mantener cantidad, lado, entrada, marca, liquidación, PnL y stop del usuario como hechos con edad independiente. OI en base y USD por bolsa, instante conocido y huecos explícitos. Para la distancia al stop mostrar |log(stop / precio)| / σ del plazo restante, con reloj, método y σ original de entrada diferenciada de una actualización. No reconstruir quién abrió por delta u OI. Mostrar riesgo monetario además de la distancia.

**T31.** Ficha previa sin veredicto. Hechos de mercado y costes observados por separado de escenarios. Mostrar horizonte, barreras, N, fecha de corte, TP, SL, vencimiento, IC y Brier. Marcar M2 y las colas sin calibración prospectiva. M1 tiene comparación fuera de muestra, sin garantía de calibración de niveles. Datos ausentes como tales. La #39 queda en su resultado exploratorio sin evidencia favorable y no se repitió.

## PENDIENTES

1. Para cerrar #32 hacen falta las barras originales del 15 y de la mañana del 16, hora exacta de extracción y semántica certificada de liquidaciones ausentes. Para #33 falta el criterio de igualdad de cantidades. Permanecen fuera las predicciones excluidas y las series no entregadas.
2. Obtener diferenciales, profundidad ejecutable y deslizamiento por nominal antes de interpretar el escenario neto como coste. Importan saltos, latencia y pagos dentro del minuto. En T26 faltan series y en T41 la parte baja de los escalones exactos.
3. Aumentar ventanas independientes de 9 días y verificar en nuevos periodos las condiciones de refutación. Los días 19 y 20 corresponden al proceso ya encargado por separado. Aquí no se preparó ni ejecutó validación adicional ni se congeló nada. T25 espera a mayo de 2027 aproximadamente.
4. No hay contador de gasto económico accesible en esta sesión. Queda sin verificar el gasto USD equivalente frente al límite del encargo.
