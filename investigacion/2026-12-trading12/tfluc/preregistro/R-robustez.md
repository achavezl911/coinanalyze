# R · Pruebas para tumbar lo que salió positivo

Escrito DESPUÉS de ver E, F y G, y antes de estas cuentas. No crea clases nuevas: si una de estas pruebas falla, el DESCRIPTOR correspondiente baja a RUIDO
(o a «lo explica otra cosa») aunque pasara Holm.

- **R1, libro cargado y tamaño del movimiento (F1b).** Rival: el libro se carga justo después de moverse el precio, y a un rato movido le sigue otro movido. Misma cuenta con un estrato
  más: quintil de la volatilidad de los 60 min anteriores (raíz de la suma de los retornos de 1 min al cuadrado, en sigmas de M1; cortes del ajuste). Celda = trimestre x tramo de 4 horas
  del día x quintil. 6 contrastes por tramo (bandas 1 % y 5 %; 5 min, 1 h, 4 h), Holm propio.
- **R2, moverse más tras tocar la zona estimada (T58-Q3) y volver menos a ella (T58-Q4).** Rival: la zona GC se borra en cuanto el precio pasa, así que tocarla es entrar en precios que
  hace tiempo no se visitan. Misma cuenta con dos estratos más, medidos al tocar: horas desde la última vez que el precio estuvo en ese nivel antes de T (<24, 24-72, 72-168, >168) y
  tercil de la volatilidad de los 60 min previos al toque. 2 contrastes por tramo.
- **R3, el contado se adelanta unos segundos en flujo (E2c).** Rival: el flujo de futuros dura más que el de contado y eso solo ya da asimetría. Por día: regresión del flujo de futuros en
  t+1..t+5 s sobre los dos flujos en t, y la simétrica; diferencia de los coeficientes cruzados tipificados (contado→futuros menos futuros→contado). 1 contraste por tramo.
- **R4, en las velas grandes el contado pesa más (E3).** Rival: quedarse con |r| grande acerca al 50 % cualquier reparto. Se simula r = parte ajustada con F y S + residuo barajado dentro del
  mes, con el MISMO reparto en todas las velas, y se mide la misma diferencia (20 simulaciones). Efecto = diferencia observada menos la simulada. 6 contrastes por tramo.
- **R5, muros (descriptivo).** De los muros que desaparecen, cuántos tienen en esa misma foto otro de tamaño parecido (razón <= 1,5) que aparece a 5 niveles o menos (la orden se mudó, no se
  fue), contra la misma cuenta 30 fotos después. Cuánto frena un nivel corriente tocado. Qué parte de los niveles guardados llega a U.
