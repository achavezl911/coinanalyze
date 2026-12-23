# Enmienda 1 a REP-1

Escrita DESPUÉS de ver ajuste y selección con la cinta reparada, y antes de abrir el tramo ya usado. Dice qué se decide sobre tres cosas que el preregistro no preveía. Ninguna rescata una clase.

1. **Dos celdas de E1 salen sin cifra: ETH 4 h y ETH 1 d.** El programa tipifica cada mes (media 0, desviación 1). En ETH a 4 h queda UNA vela válida en 2023-05, y a 1 día una en 2023-07: con un solo
   dato no hay desviación, el vacío pasa a las sumas y toda la celda queda vacía. `clase_de` la llama RUIDO porque una p vacía no es menor que 0,05. Está mal dicho: no hay ninguna medida que la
   tumbe. Por la regla escrita del estudio («SIN CALIBRAR: … o sin ajuste/selección», `00-comun.md`) su clase es **SIN CALIBRAR**. La columna `clase_programa` de HIPOTESIS.tsv guarda lo que dice el programa.
   - Quitando solo esa vela, ETH 4 h da +14,7 [10,3; 19,5] con 1.042 velas de 40 semanas: volvería a ser DESCRIPTOR. NO se adopta: es una regla pensada después de ver que la celda se caía, y para
     devolverle la respuesta de la primera vez. Queda como exploratorio (`tablas/SIN_CIFRA.tsv`). ETH 1 d no llega a 30 semanas de ninguna manera.
   - Las dos salen del congelado, porque dejan de ser DESCRIPTOR. Sale la celda, no la conclusión: su selección (79 semanas, sin cambios) sigue en +15,7 y +17,5.
2. **R4 en BTC 5 m pasa Holm en ajuste y selección (+3,9 y +5,7 puntos).** `R-robustez.md` dice que esas pruebas no crean clases: no se le da ninguna. Tampoco levanta «en las velas grandes el contado pesa
   más»: su signo es el contrario. «Vela grande» sigue en RUIDO en las seis celdas.
3. **El azar de T50-Q1, E5 y R4.** El estudio saca un solo sorteo que recorre las monedas y los tramos seguidos: si el ajuste tiene menos casos, a la selección le tocan otros números. Por eso cambian cifras de
   la selección cuyo dato no cambió. En Q1 se calcula aparte el valor exacto del sorteo (los 256 repartos, sin azar) para separar una cosa de la otra: `tablas/Q1_EXACTO.tsv`, exploratorio.
