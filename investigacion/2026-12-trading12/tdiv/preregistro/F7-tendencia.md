# F7 · tendencia en cada marco (primera familia que se mide)

## Definiciones
- **E, estructura (principal).** Con los dos ultimos maximos y los dos ultimos minimos CONFIRMADOS (pivote de 3 velas, el de produccion):
  ALCISTA si los dos suben y el cierre no ha perdido el ultimo minimo confirmado; BAJISTA si los dos bajan y el cierre no ha superado
  el ultimo maximo confirmado; si no, SIN TENDENCIA.
- **D, desplazamiento (alternativa).** z = ln(cierre / cierre de hace 20 velas) / (desviacion de los ultimos 50 retornos x raiz(20)).
  ALCISTA si z > 1, BAJISTA si z < -1, si no SIN TENDENCIA.
- **Giro** (el aviso): el estado pasa a ALCISTA o BAJISTA y el ultimo estado con signo era el contrario. Hora: el cierre de esa vela.

## Medidas
- **S1, persistencia de la etiqueta.** P(el estado 10 velas despues es el mismo), con el estado con signo ahora. Una etiqueta hecha con velas
  que se solapan persiste sola, aunque el precio sea azar: el control es el MISMO calculo sobre series con cada vela reflejada o no a cara o
  cruz (el signo del retorno al azar, la volatilidad intacta), 200 series por marco y moneda, semilla 32052. Mejora = medida - control.
- **S2, persistencia del precio.** `r` a 10 velas de cada giro, a favor del giro, contra el control A del documento comun.
- **C, confluencia.** Giros E del marco bajo con los dos altos: 15m con 1h y 4h; 1h con 4h y 1d; 4h con 8h y 1d. Diferencia de `r`
  entre los giros con los dos altos A FAVOR y los giros con los dos altos EN CONTRA (ultima vela cerrada de cada marco alto).

## Familia de Holm «F7»
S1 y S2 para E y D en los 9 marcos (36) y C (3): 39, menos las celdas sin calibrar. Mismo criterio de los dos tramos.
La definicion que se propone para la pantalla es la de mayor mejora media de S1 en AJUSTE entre los marcos calibrados; en empate (diferencia
menor de 1 punto) gana E, porque es la que ya usa produccion.

## Descriptivo (sin p)
Reparto del tiempo por estado; duracion de cada tendencia en velas y horas (mediana, p25, p75) y la del control; giros por semana; retraso:
velas y sigmas que el precio ya recorrio desde el extremo cuando el giro se conoce; en 3d y 9d, cuanto cambia la etiqueta al mover el ancla.

Prediccion escrita antes: S1 ~ 0 en marcos bajos, quiza algo positiva en 1d; S2 no se distingue de 0 y nunca paga 12,5 pb.
