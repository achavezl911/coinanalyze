# T59-W · Preregistro de Wyckoff medido

Escrito ANTES de calcular ningun desenlace. Lo unico visto antes de cerrarlo es `tablas/recuento.tsv`: cuantos rangos, rupturas y alertas salen con cada
definicion. Con ese recuento no se cambio ningun umbral: los de abajo son los primeros que se escribieron.

## 0. Que daria la razon a la teoria y que se la quitaria

- **Se la daria:** despues de un spring el precio sube mas (y despues de un upthrust baja mas) que despues de una ruptura falsa de una linea puesta AL AZAR a la misma
  distancia, en ajuste (2020-2023) y otra vez en seleccion (2024 a mitad de 2025), y lo que queda tras pagar comisiones es mayor que cero en los dos.
- **Se la quitaria:** que la linea al azar haga lo mismo. Entonces lo que hay es el rebote corriente tras una mecha, y el rango no anade nada. En numeros: si el extremo de
  arriba del intervalo de la mejora queda por debajo de lo que cuesta operar en ese marco (12,5 pb en sigmas), la mejora, si existe, no paga.
- **Ni lo uno ni lo otro:** un intervalo que contiene a la vez el cero y el coste. Se dice «no se sabe», con los casos que harian falta.

## 1. Lo que ya esta medido y no se repite

- Etiqueta de compra o venta neta de contado dentro de un rango comprimido (consulta #41): no anticipa la ruptura mas alla de donde esta el precio, ni el retorno a 48 h.
- Absorcion (+1,6 ± 3,3 pb) y defensa de niveles (#26b): igual que el azar. Punto de control, area de valor y nodos: 9 de 9 celdas RUIDO contra un nivel falso a la misma
  distancia (T47). Ruptura de un pivote: la de un nivel falso se mueve lo mismo o mas (T47).
- NEGATIVOS.md: direccion con flujo, OI o funding a 15-60 min no paga (T32, #34c, #32-R1).

## 2. Datos, velas y sigma

- Perpetuo USDT de Binance (BTC, ETH, SOL) de 1 min; marcos 1h, 4h y 1d en UTC. Contado de Binance solo para la pregunta del contado.
- Sigma de una vela: raiz de la media de los ultimos 100 rendimientos ln al cuadrado, conocida al cierre. Tercil de volatilidad: puesto de esa sigma en los 365 dias anteriores
  (minimo 90 dias; antes no se mide).
- Volumen relativo de una vela: ln(volumen / mediana de su misma hora de la semana en las 8 semanas anteriores; hacen falta 6). BAJO < 0, ALTO >= 0.

## 3. Dos definiciones de rango, cerradas

| | Regla en codigo (`lib.candidatos`) | Frase para comprobar en el grafico | De donde sale |
|---|---|---|---|
| D1 pivotes | Los 4 ultimos pivotes confirmados (3 velas a cada lado) se alternan; los 2 suelos a <= 1 sigma entre si y los 2 techos tambien; ningun cierre fuera desde el primero. S = suelo mas bajo, R = techo mas alto. Nace 3 velas despues del cuarto pivote | «Dos suelos a la misma altura y dos techos a la misma altura, uno detras de otro, y ningun cierre fuera» | Los textos clasicos piden que soporte y resistencia se prueben (climax, reaccion automatica y prueba secundaria). Los 3+3 y las 4 puntas son de la casa; la tolerancia de 1 sigma es mia |
| D2 anchura | Las ultimas 40 velas caben en 1,2 x sigma x raiz(40), con la sigma de ANTES de esas 40. S = minimo, R = maximo | «Cuarenta velas seguidas metidas en una caja estrecha para lo que se venia moviendo» | 1,2 de la consulta #41; 40 de la ventana minima de app/wyckoff.py. Que la caja sea estrecha es la «causa» de los textos; el numero es de la casa |

- S y R quedan FIJOS al confirmarse. Un solo rango vivo a la vez por moneda, marco y definicion. Muere cuando el precio pasa 3 velas sin cerrar dentro tras una ruptura.
- **Ruptura:** la mecha pasa el borde en mas de 0,2 sigmas (igualar el borde no es romperlo). **Spring:** ruptura del soporte y primer cierre de vuelta dentro en 3 velas, contando la de la
  ruptura; la alerta existe en ese cierre y se entra a la apertura del minuto siguiente. **Upthrust:** el espejo en la resistencia. Si en ese cierre estaban rotos los dos lados, no hay
  alerta. Decide la PRIMERA alerta de cada lado de cada rango; las siguientes se anotan y son exploratorias.
- Los textos clasicos describen el spring como una perforacion del soporte que vuelve pronto; no dan ni profundidad ni plazo. 0,2 es de app/wyckoff.py:233; las 3 velas son mias.
  Los textos se citan de memoria: este encargo se hace sin web y no se han podido cotejar pagina a pagina.

## 4. Controles

- **(a) Rango al azar (el que decide).** Cada rango de verdad se copia 100 veces: los mismos dos bordes a la misma distancia en sigmas del precio, puestos en un cierre al azar de la misma
  moneda, marco, tramo y tercil de volatilidad. Corre el MISMO codigo: la misma ruptura, la misma vuelta dentro, la misma primera alerta. Se compara por estrato de moneda x tercil en la alerta.
- **(b) Todas las rupturas del rango**, vuelvan o no, entrando al cierre de la vela que rompe. Dice que se gana por esperar a la vuelta.
- **(c) Tasa base:** entrar en la misma direccion en cualquier vela de la misma moneda, trimestre, hora y fin de semana o no.

## 5. Desenlaces (fijados)

- r1, r3, r6, r12: movimiento a favor de la teoria a 1, 3, 6 y 12 velas, en sigmas de una vela.
- TP: toca +1,5 sigmas antes que -1 sigma en 12 velas, con el camino de 1 min; los dos en el mismo minuto = perdida. Neto = bruto - 12,5 pb (11 comision, 1 diferencial, 0,5 deslizamiento) - funding;
  estres, 2 pb mas.
- Otro lado: en 60 velas, ¿toca el otro borde antes que el extremo de la perforacion? `exceso` = valor de la carrera menos lo justo por distancia (distancia al extremo entre la suma de las dos), que en
  un precio sin direccion vale 0 de media. Con ello, probabilidad y velas que tarda.

## 6. Familias, tramos y criterio

Ajuste 2020-01..2023-12; seleccion 2024-01..2025-06; purga: la entrada y su plazo caben en el tramo. Remuestreo por bloques (mes natural; trimestre en 1d) con las tres monedas juntas, 10.000 replicas,
semilla 32052, IC 95 %, p bilateral. Holm al 5 % por familia y tramo. n efectivo = casos que no se pisan en 12 velas, con las tres monedas en una sola cola: el mismo susto en las tres es UN caso.
Una celda con n efectivo < 30 en un tramo es SIN CALIBRAR y no entra en Holm.

| Familia | Contraste | Celdas |
|---|---|---|
| F1 (principal) | r12 de la alerta menos control (a) | spring/upthrust x D1/D2 x 1h/4h/1d = 12 |
| F2 | r1, r3, r6 y TP menos control (a) | 48 |
| F3 | exceso hacia el otro lado menos control (a) | 12 |
| F4 | r12 con volumen BAJO en la ruptura menos r12 con ALTO; la teoria dice que es positivo | 12 |
| FB | las preguntas del dueno (seccion 7) | 11 |

- **CANDIDATA:** Holm < 0,05 en ajuste Y en seleccion con el mismo signo a favor contra (a); a favor tambien contra (c) con p < 0,05 en los dos; y neto medio > 0 con IC que excluye 0 en los dos.
- **DESCRIPTOR:** Holm < 0,05 en los dos con el mismo signo, sin lo demas. **RUIDO:** el resto. **SIN CALIBRAR:** n efectivo < 30 en alguno de los dos.
- Las tres monedas juntas deciden; por separado se publican y no deciden.

## 7. Preguntas del dueno: medida exacta

Q1-Q7 son del encargo; Q8-Q12 salieron de `scripts/sorteo.py` (semilla 32052) sobre el banco comun, y luego se redactaron. «Agrupado» = D1 y D2, 1h, 4h y 1d, tres monedas, en sigmas, con estratos
definicion x marco x moneda x tercil.

| Id | Pregunta | Medida |
|---|---|---|
| T59-Q1 | ¿El spring sirve para entrar en largo o es una ruptura falsa más? | r12 agrupado de los springs menos control (a) |
| T59-Q2 | ¿Y el upthrust para corto? | lo mismo con upthrusts |
| T59-Q3 | ¿Con volumen bajo es mejor, como dice la teoría? | r12 agrupado, BAJO menos ALTO, springs y upthrusts juntos; al lado, la misma resta en el control (a) |
| T59-Q4 | ¿En qué temporalidad funciona menos mal? | mejora de r12 en 4h menos mejora en 1h (los dos lados y definiciones juntos); 1d se publica y no entra |
| T59-Q5 | ¿Cuántas veces la fase que se ve hoy cambia de nombre después? | descriptiva, seccion 8 |
| T59-Q6 | ¿El rango completo se puede operar o solo reconocer cuando ya acabó? | desde que se confirma: en el primer toque de un borde con cierre dentro, entrar hacia el otro borde con salida 1 sigma detras del tocado; exceso agrupado menos control (a). Al lado: cuanto de la vida del rango queda al confirmarse |
| T59-Q7 | Si solo rompe futuros y spot no, ¿cambia algo? | r12 agrupado de las alertas en que el contado no perforo SU borde (0,2 sigmas, mismas velas; borde del contado = extremo del contado en las mismas velas que dieron S o R) menos las que si |
| T59-Q8 | Cuando la perforación limpia a los largos de abajo, ¿cuánto se mueve después el precio, sin importar hacia dónde? | &#124;r12&#124; tras springs con OI en contratos a la baja entre el cierre anterior a la ruptura y la alerta, menos control (a) con OI a la baja. Las liquidaciones publicas no tienen historia: el OI es el sustituto y se dice |
| T59-Q9 | Después del spring, ¿qué probabilidad hay de que llegue al techo del rango, y cuánto tarda? | exceso agrupado de los springs menos control (a); probabilidad y velas medianas |
| T59-Q10 | De los springs que fallaron, ¿era redistribución? ¿Venía cayendo el precio? | exceso de los springs en rangos precedidos de una caida (rendimiento de las 40 velas anteriores al rango < 0) menos el de los precedidos de una subida. Los demas rasgos, exploratorios |
| T59-Q11 | Si el dato me llega cinco minutos tarde, ¿todavía sirve el aviso? | neto entrando 5 min despues menos neto a tiempo, los mismos avisos de 1h, las mismas barreras en precio; al lado, cuantas alertas cambian si faltan minutos |
| T59-Q12 | Si sale el spring en una moneda y en las otras dos hay más largos que cortos de lo normal, ¿vale menos? | r12 agrupado de springs con la media de la proporcion de cuentas largas (Bybit, 1 h) de las otras dos por encima de su mediana de 30 dias, menos el resto |

En Q6, Q9 y Q10 «agrupado» es 1h y 4h: 60 velas de 1d no caben en un bloque de un mes. Q5 no entra en Holm: son 11 contrastes. En Q3, Q7, Q10 y Q12 el n efectivo es el del grupo mas
pequeno. Una respuesta en la que el azar da lo mismo es RUIDO tambien aqui, aunque el numero suelto parezca bueno.

## 8. Fases, solo descriptivo

Maquina de estados de acumulacion (`fases.py`; la distribucion es el espejo). Cada paso usa velas cerradas; un pivote existe 3 velas despues.

- **Climax (SC):** la vela cae al minimo de 40 velas, con amplitud y volumen >= percentil 95 de las 100 anteriores, y el precio ha caido mas de 1 sigma x raiz(20) en 20 velas.
- **Reaccion automatica (AR):** el primer pivote alto confirmado despues. Pone R; el minimo del climax pone S.
- **Prueba secundaria (ST):** el primer pivote bajo posterior a <= 1 sigma del minimo del climax y con menos volumen. Acaba la fase A y empieza la B.
- **Fase C:** spring, con la regla de la seccion 3. **Fase D:** primer cierre sobre R con volumen sobre la mediana de 100 (SOS), y despues un pivote bajo sobre la mitad del rango con menos volumen (LPS).
  **Fase E:** un cierre sobre el maximo alcanzado desde el SOS.
- Se anula si pasa 3 velas fuera sin cerrar dentro por donde no toca (A, B, C) o si cierra bajo la mitad del rango (D).

Se publica: cuantas llegan a cada fase por moneda y marco y cuantas se completan; la parte de las velas con nombre cuya estructura se ha anulado 12, 40 y 100 velas despues y al final («cambia de nombre»); la
misma cuenta en 200 series con el signo de cada vela echado a suertes (mismo volumen y misma volatilidad, sin direccion); y los casos y anos que harian falta. Ademas, la ficha que hoy
calcula app/wyckoff.py, dia a dia sobre velas publicas con lo que se sabia cada dia: cuanto dura su fase y su lectura.

## 9. Exploratorio declarado

OI sube o baja en la ruptura; quien golpea (delta agresivo de las velas de la ruptura); contado; segunda y tercera alerta del mismo rango; rasgos de los fallos; monedas por separado; lado por el que sale el rango
tras un spring. No decide nada.

## 10. Lo que se congela

Q1, Q2 y Q3 agrupadas se congelan salga lo que salga, mas toda celda CANDIDATA o DESCRIPTOR. El tramo ya usado (2025-07..2026-12) se abre UNA vez, solo para eso, con la etiqueta «tramo ya usado». La
confirmacion es con datos desde 2026-12-23T00:00Z: `confirma.py`.

## 11. Pruebas de la vara

Ya corridas con series inventadas, antes de cerrar esto (`tests/test_vara.py`, `scripts/calibra.py`). En 40 tandas sin efecto dice «hay algo» (p < 0,05) entre el 2,5 % y el 10 % de las veces segun el
desenlace; lo esperable es el 5 % con un error de 3,4 puntos.

Serie sintetica con un efecto plantado tras cada spring (hay que encontrarlo y medir su tamano); serie sintetica sin efecto y precio real barajado por bloques (no hay que encontrar nada); vela en el borde exacto; dos
eventos en la misma vela; corte en 20 instantes al azar y corte justo en la alerta, con el futuro borrado y con el futuro cambiado por ruido.
