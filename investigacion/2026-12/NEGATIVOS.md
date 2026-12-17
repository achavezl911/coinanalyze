# NEGATIVOS · lo que no salio, lo que se refuto y lo que no se pudo medir

Se publica todo lo que no funciono, con el mismo detalle que lo que si. Las cifras completas estan en `HIPOTESIS.tsv` y en el
`RESULTADOS.md` de cada modulo.

## T46 (principal)
- **La hipotesis del dueno queda refutada en BTC/ETH/SOL:** escalar las barreras por sigma, a nominal fijo, SUBE la perdida media
  del peor 5 % (D = +0,25 [+0,17; +0,32] en diseno; +0,27 [+0,15; +0,36] en el SELLADO; los tres activos en el mismo sentido).
- **El tamano inverso a sigma tampoco baja la cola por debajo del stop fijo** (D = +0,09 [+0,06; +0,12]) y cuesta 2,6 pb por
  operacion de esperanza neta ([-4,2; -1,1]).
- **Ningun esquema de barreras tiene esperanza neta positiva** con entradas mecanicas: entre -11,7 y -13,8 pb, es decir, el coste.
- La forma 2 sigma / 1 sigma (S2) y el horizonte de 24 h (S1) dan el mismo resultado que el caso principal.
- A 24 h la diferencia de esperanza no se distingue de 0 (IC de +-3 a +-5 pb): con 3.000-7.000 operaciones no hay potencia para 2 pb.

## M1
- El HAR lineal (sobre RV, no ln RV) sobrepredice; anadir la RV de 1 min como regresor no mejora; GARCH y GJR pierden frente al HAR.
- La correccion de Jensen no pasa Holm en SOL en el SELLADO; en 2023 queda sesgo; con MAE sobre la varianza gana la version sin corregir.
- La cinta real (operaciones) no mejora la sigma frente a las velas de 1 min (<= 0,11 % de media).

## M2
- **Ninguna sigma elimina la diferencia de toque entre terciles** con el criterio preregistrado (IC dentro de +-5 puntos) en el SELLADO.
  La mejor (HAR directo sobre la excursion) solo REDUCE a 3 d; a 1 d y 9 d, INCONCLUSO. Con la sigma directa: INCONCLUSO en los tres.
- Inestable por tramo (exploratorio, del ensayo del codigo en seleccion): ahi la excursion dio +27,5 [+17,6; +40,5] a 3 d.
- El ajuste de Duan por tercil y el HAR iterado no mejoran a la prevision directa. La directa no mejora a `sigma x raiz(h)` a 8 h
  desde 00Z (el sesgo de Jensen y la calma de 00-08Z se cancelan).
- **Sin direccion:** P(TP largo) - P(TP corto), 0 rechazos de 24. Brier: la frecuencia pasada solo gana a la constante del paseo
  aleatorio a 8 h (6 de 72 en el SELLADO); el tercil de sigma no anade nada (0-1 de 72). Ninguna de 96 celdas cubre 11 pb.
- No se aplicaron diferencial, deslizamiento ni funding (solo 11 pb y el estres).

## Mercados / T32
- **Sin liderazgo aprovechable** entre bolsas a 1, 5 o 15 min: el maximo esta en el desfase 0; Binance -> Bybit cambia de signo en el SELLADO.
- **Direccion por hora UTC o dia de la semana: 0 de 279** pasan Holm. El regimen de tendencia no se confirma.
- No se comprobaron los relojes con operaciones crudas ni se monto el factor horario encima del HAR.

## T26
- El AR(1)/OU no describe el desvio del basis: tres semividas distintas (10, 26 y 173 min). La semivida por episodios no discrimina
  (5-10 min en las nueve celdas). La phi de SOL en ajuste no es informativa (IC 0,67-0,99).
- Estabilidad: solo 1 de 12 pruebas rechaza (la phi de BTC en el SELLADO).
- El basis de ultimas operaciones no sirve para cambios de 5 min (correlacion 0,22 con la prima oficial).

## T41
- Los umbrales fijos (1 M y 500 mil USD) no son estables: el volumen que capturan cambia 8,3x y 5,4x entre anos.
- **El 1 % del delta horario no es medible** como serie diaria: el 62 % de las horas queda bajo el suelo de 50 mil USD de la tabla
  de operaciones grandes; sus 4 pruebas quedan NO MEDIBLES.
- **«El umbral semanal del codigo es el mas estable» queda refutado** por el P99,9 movil en el SELLADO (regla preregistrada). El
  umbral semanal cambia el 38 % de las semanas, con saltos de hasta x2,8.
- En ajuste+seleccion ninguna definicion cumple los tres criterios preregistrados en las 12 series. Juntar bolsas no mejora.

## Replica (W1)
- No reproducibles: el desglose de H3 por signo (#32-R1), el «volumen coincide al 99,3 %» y el «100 %» de cierres iguales (99,981 %).
- #32 y #32-R1 solo se replican parcialmente (corte 30 h mas corto); su subtramo sellado de 23-24 dias no es estable a un dia.

## Lo que no se hizo
Ver PENDIENTES al final de `INFORME.md`. Nada excluido por R6 se midio.
