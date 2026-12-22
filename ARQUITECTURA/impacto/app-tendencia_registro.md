# Impacto · `app/tendencia_registro.py`

> Generado por `harness/bin/arquitectura`. No editar a mano.

1 funciones de este fichero alcanzan alguna ruta. **Tocar cualquiera de ellas puede cambiar las rutas que se listan.**

El radio POR TABLA va con **dos numeros**: `k=0` es lo que la funcion escribe ella misma (**exacto**), y `k<=2` sube por los llamadores (**cota superior declarada**). Nunca uno solo.

| funcion | linea | por llamada | tabla k=0 | tabla k<=2 (cota) | total exacto |
|---|---|---|---|---|---|
| [`vuelta`](#vuelta) | 68 | 0 | **1** | 1 | **1** |

## vuelta

`app/tendencia_registro.py:68` · clave completa `app.tendencia_registro.Registro.vuelta`

**Radio exacto: 1 rutas** de 106 · **cota superior: 1** (igual al exacto)

### Por llamada — 0 rutas

La ruta **ejecuta** esta funcion. Es exacto: o esta en su cierre o no esta.

_ninguna ruta la ejecuta._

### Por tabla · k=0 — 1 rutas · **exacto**

Escribe **ella misma**: `tendencia_giro`

Y esas tablas las leen:

- [`/api/tendencia`](../rutas/api-tendencia.md)

### Por tabla · k<=2 — 1 rutas · **cota superior**

Ella o alguien que la llama hasta k=2 escribe:

- `tendencia_giro` — la escribe `app.tendencia_registro.Registro.vuelta`

Y esas tablas las leen:

- [`/api/tendencia`](../rutas/api-tendencia.md)

**1 rutas se enteran SOLO por el dato**, sin
ejecutar nada de esta funcion. Son las que un grafo de llamadas no ve:

- [`/api/tendencia`](../rutas/api-tendencia.md)

<sub>k=0 es exacto. La cota k<=2 sube por 0 llamadores y **no es una lista de afectadas**: es un techo. Lo que este mas arriba de k=2 no se afirma en ninguno de los dos.</sub>

