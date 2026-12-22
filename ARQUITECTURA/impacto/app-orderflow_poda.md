# Impacto · `app/orderflow_poda.py`

> Generado por `harness/bin/arquitectura`. No editar a mano.

2 funciones de este fichero alcanzan alguna ruta. **Tocar cualquiera de ellas puede cambiar las rutas que se listan.**

El radio POR TABLA va con **dos numeros**: `k=0` es lo que la funcion escribe ella misma (**exacto**), y `k<=2` sube por los llamadores (**cota superior declarada**). Nunca uno solo.

| funcion | linea | por llamada | tabla k=0 | tabla k<=2 (cota) | total exacto |
|---|---|---|---|---|---|
| [`_poda_cinta`](#-poda-cinta) | 55 | 0 | **0** | 1 ↑ | **0** |
| [`espera_vuelta`](#espera-vuelta) | 117 | 0 | **0** | 1 ↑ | **0** |

## _poda_cinta

`app/orderflow_poda.py:55` · clave completa `app.orderflow_poda._poda_cinta`

**Radio exacto: 0 rutas** de 106 · **cota superior: 1** (mas ancha)

### Por llamada — 0 rutas

La ruta **ejecuta** esta funcion. Es exacto: o esta en su cierre o no esta.

_ninguna ruta la ejecuta._

### Por tabla · k=0 — 0 rutas · **exacto**

_no escribe ninguna tabla ella misma._ Si es una funcion pura, su
impacto por dato viaja por quien la llama: mira la cota de abajo.

### Por tabla · k<=2 — 1 rutas · **cota superior**

**Esta cota es MAS ANCHA que el dato exacto** (1 contra 0). Parte de la diferencia puede entrar por un bucle
de colector que solo comparte llamador, no dato. **Es un techo, no una lista**
**de afectadas.**

Ella o alguien que la llama hasta k=2 escribe:

- `orderflow_celda_hora` — la escribe `app.orderflow.suma_horas`
- `orderflow_cobertura` — la escribe `app.orderflow._poda_vuelta`
- `orderflow_grande` — la escribe `app.orderflow._poda_vuelta`
- `orderflow_hora_hecha` — la escribe `app.orderflow._poda_vuelta`, `app.orderflow.suma_horas`
- `orderflow_minuto` — la escribe `app.orderflow.suma_minutos`
- `orderflow_minuto_hecha` — la escribe `app.orderflow._poda_vuelta`, `app.orderflow.suma_minutos`
- `orderflow_orden` — la escribe `app.orderflow.suma_ordenes`
- `orderflow_orden_hecha` — la escribe `app.orderflow._poda_vuelta`, `app.orderflow.suma_ordenes`

Y esas tablas las leen:

- [`/api/impacto-flujo`](../rutas/api-impacto-flujo.md)

**1 rutas se enteran SOLO por el dato**, sin
ejecutar nada de esta funcion. Son las que un grafo de llamadas no ve:

- [`/api/impacto-flujo`](../rutas/api-impacto-flujo.md)

<sub>k=0 es exacto. La cota k<=2 sube por 3 llamadores y **no es una lista de afectadas**: es un techo. Lo que este mas arriba de k=2 no se afirma en ninguno de los dos.</sub>

## espera_vuelta

`app/orderflow_poda.py:117` · clave completa `app.orderflow_poda.espera_vuelta`

**Radio exacto: 0 rutas** de 106 · **cota superior: 1** (mas ancha)

### Por llamada — 0 rutas

La ruta **ejecuta** esta funcion. Es exacto: o esta en su cierre o no esta.

_ninguna ruta la ejecuta._

### Por tabla · k=0 — 0 rutas · **exacto**

_no escribe ninguna tabla ella misma._ Si es una funcion pura, su
impacto por dato viaja por quien la llama: mira la cota de abajo.

### Por tabla · k<=2 — 1 rutas · **cota superior**

**Esta cota es MAS ANCHA que el dato exacto** (1 contra 0). Parte de la diferencia puede entrar por un bucle
de colector que solo comparte llamador, no dato. **Es un techo, no una lista**
**de afectadas.**

Ella o alguien que la llama hasta k=2 escribe:

- `orderflow_cobertura` — la escribe `app.orderflow.declara_parada_anterior`, `app.orderflow.vuelca`
- `service_ownership` — la escribe `app.db.acquire_service_lock`

Y esas tablas las leen:

- [`/api/impacto-flujo`](../rutas/api-impacto-flujo.md)

**1 rutas se enteran SOLO por el dato**, sin
ejecutar nada de esta funcion. Son las que un grafo de llamadas no ve:

- [`/api/impacto-flujo`](../rutas/api-impacto-flujo.md)

<sub>k=0 es exacto. La cota k<=2 sube por 2 llamadores y **no es una lista de afectadas**: es un techo. Lo que este mas arriba de k=2 no se afirma en ninguno de los dos.</sub>

