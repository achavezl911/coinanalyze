# Particionado temporal realtime

Las tablas `futures_trades_realtime`, `spot_trades_realtime`,
`orderbook_snapshot`, `liquidations_realtime` y `scalp_signal_snapshot` usan
particiones diarias UTC por rango de `ts`. `orderbook_depth` no se particiona:
representa únicamente el estado actual y conserva una fila por símbolo y venue.

`ensure_temporal_partitions()` crea de forma idempotente el día anterior, el día
actual y los dos días siguientes. Cada servicio la ejecuta al abrir su pool; un
advisory lock transaccional serializa arranques concurrentes. Los lectores y
escritores siguen usando exclusivamente el nombre lógico de la tabla padre.

La retención llama a `apply_temporal_retention()`. Primero elimina solamente
particiones cuyo límite superior completo ya está fuera de retención y después
borra las filas expiradas de la partición que cruza el cutoff. Las duraciones no
cambian.

Las tablas que se sumaron después usan el mismo mecanismo; la lista viva es
`PARTITIONED_TEMPORAL_TABLES` (`app/partitioning.py`), igual a la de las dos funciones de
`sql/schema.sql`. Las del libro de órdenes, con lo que guarda cada una:

| tabla | qué guarda | cada cuánto | retención | archivo del nodo |
|---|---|---|---|---|
| `libro_foto` | la escalera del libro por niveles de paso fijo | 5 s | `LIBRO_RETENTION_DAYS` (3 días) | `libro/` |
| `libro_honda` | la escalera lejos del precio, por REST | 30 s | `LIBRO_RETENTION_DAYS` (3 días) | `libro-honda/` |
| `libro_minuto` | la última `libro_foto` de cada minuto | 1 min | `LIBRO_MINUTO_RETENTION_DAYS` (400 días) | `libro-minuto/` |
| `libro_reposicion` | por lado, cuánto se añadió y cuánto se retiró a menos de 10 pb del precio medio, lo que entró o salió de esa banda sin un cambio del mercado, los niveles que cambiaron, la profundidad al empezar y al acabar y los segundos válidos | 1 min | `LIBRO_REPOSICION_RETENTION_DAYS` (400 días) | `libro-reposicion/` |

Un minuto sin fila en `libro_reposicion` no es un cero: o no hubo libro válido (`libro_cobertura` y `data_gap`
lo dicen) o la cuenta falló (`libro_cobertura` tiene segundos y aquí no hay fila).

El minuto de `libro_reposicion` y de `libro_cobertura` es el de la hora en que se leyó cada mensaje, no la de la bolsa. Una ráfaga
de 10 s a 20 veces el ritmo normal deja al colector del libro entre 15 y 56 s por detrás (simulado con mensajes reales, 2026-12-22):
lo que pasó en la bolsa en un minuto así puede estar contado en el siguiente. Es un proceso de un solo hilo.

## Unicidad de liquidaciones

PostgreSQL exige que una clave única de una tabla particionada incluya la clave
de partición. Por ello la PK física pasa de `(exchange,event_id)` a
`(exchange,event_id,ts)`. El trigger
`liquidations_realtime_event_unique_trigger` conserva la semántica más fuerte de
unicidad global por `(exchange,event_id)`: toma un advisory lock para esa
identidad y convierte duplicados, incluso en días distintos, en no-ops.

## Migración y rollback

La migración requiere que `20260809_partition_compatibility_bridge` figure en
`schema_migration` y que la tabla legacy conserve el arbiter único de tres
columnas. Así, una instalación que no haya desplegado primero el bridge falla
antes de bloquear, copiar o renombrar tablas.

`schema.sql` incluye explícitamente la migración mediante `\ir`; no se considera
que `CREATE TABLE IF NOT EXISTS ... PARTITION BY` convierta una tabla existente.
`psql -v ON_ERROR_STOP=1` hace que cualquier fallo de la conversión aborte el
deployment, y el éxito queda registrado como `20260809_temporal_partitioning`.

`20260809_temporal_partitioning.sql` bloquea las cinco fuentes, crea reemplazos,
copia filas y verifica `COUNT/MIN/MAX`, columnas, constraints e índices antes de
hacer el swap. Las tablas originales quedan como
`*_unpartitioned_backup`.

El rollback compara padre y backup en ambas direcciones con `EXCEPT ALL`. Solo
revierte si son idénticos; cualquier escritura o retención posterior hace que
falle explícitamente para evitar pérdida de datos. El destino soportado de
rollback de aplicación es el release bridge, no el código raw de `5ed802f`.
