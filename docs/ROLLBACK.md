# Rollback

El rollback vuelve `current` al release anterior registrado en `deployment.json`
(`previous_commit`), reinicia servicios y hace smoke test. **No** revierte migraciones de
base de datos automáticamente (ver abajo).

## Cómo hacer rollback

Vía GitHub Actions (recomendado, mismo mecanismo que el deploy):

```bash
gh workflow run "Deploy production" -f action=rollback --ref main
gh run watch
```

Internamente ejecuta en prod:

```bash
sudo -n /usr/local/sbin/deploy-coinalyze rollback
```

Que hace:

```
lee deployment.json.previous_commit
        ↓
current -> releases/<previous>
        ↓
systemctl restart (5 servicios)
        ↓
smoke test (/api/healthz, /api/symbols, /api/ai/profiles)
        ↓
escribe deployment.json (commit=<previous>, previous=<el que estaba>, source=manual-rollback)
```

Como `previous_commit` se intercambia, ejecutar rollback de nuevo **rueda hacia adelante** al
release que estaba activo. Así el rollback es bidireccional y no deja prod inconsistente.

El estado vive en **`/var/lib/coinalyze/deployment.json`** (0644, lo escribe `write_state` del
wrapper). Si necesitas saber a dónde va a ir el rollback antes de dispararlo, ese fichero lo dice.

**El árbol al que vuelves también se poda: sólo quedan los CINCO releases más recientes**
(`KEEP_RELEASES=5` en el wrapper, `prune_releases` corre en cada despliegue). Los `legacy-*`
están exentos, y también el release del que siga corriendo alguna unidad, por viejo que sea. Con el ritmo de despliegue de esta casa eso son menos de dos días de historia de
código: **no se puede volver seis despliegues atrás**, y el rollback fallará con
`no previous_commit recorded` o con el directorio ausente. Lo que sí queda siempre es
reconstruir el release desde git.

## Rollback automático en un deploy fallido

Redesplegar el commit que ya corre no reconstruye nada: el wrapper sale con rc 17 sin tocar el release. Para volver atrás, `rollback`.

Si el smoke test post-deploy falla, el wrapper hace rollback **solo**, al release anterior,
reinicia y verifica, y devuelve código de error a GitHub Actions:

```
CURRENT: releases/A
NUEVO:   releases/B  (build → schema → switch → restart → smoke)
smoke B falla → current -> A → restart → smoke A → estado registrado → job falla
```

## Base de datos (IMPORTANTE)

Restaurar el código **no** revierte cambios de esquema. Por eso:

- El wrapper hace `pg_dump` **antes** de cada deploy **que aplica el esquema** (desde el 2026-12-07; un
  deploy sin cambio de `schema.sql` no toca la base y no vuelca: el log dice `skipped`) en
  `/var/backups/coinalyze/predeploy-<sha>-<ts>.sql.gz`.
  El `<sha>` es el del release que **entra**, así que `predeploy-<sha>` es la foto de la base
  justo antes de que ese release aplicara su esquema; **puede no existir uno para `<current>`**: el
  que vale es el del último deploy con cambio de esquema. **Se quedan LOS 2 MÁS RECIENTES, sin
  límite de edad** (`PREDEPLOY_KEEP=2` en `scripts/backup.sh`; pesan ~3,6 GB cada uno). La vida de
  3 días que tuvieron se quitó: no acotaba nada con varios intentos al día (el disco de 140 se
  llenó el 2026-11-23) y una semana sin desplegar borraba el del release activo. Los podan el
  propio wrapper, tras cada volcado entero, y el servicio diario `coinalyze-backup.timer`.
  **Un deploy que falla después de volcar también cuenta:** dos intentos fallidos con cambio de
  esquema se llevan el volcado del release que corre. Ver la tabla de abajo antes de contar con él.
- `schema.sql` debe ser **idempotente y compatible hacia atrás** (regla 16 de
  `AI_ENGINEERING_RULES.md`): un rollback de código sobre el esquema nuevo debe seguir funcionando.
- Cambios de esquema **destructivos** (DROP/rename de columnas en uso) requieren estrategia
  explícita de migración/rollback en dos pasos (expand → migrate → contract), nunca en un solo
  deploy.
- Tras `20260809_temporal_partitioning`, el rollback de aplicación soportado es el release
  bridge `fix: prepare liquidation writes for partition migration`; el escritor raw de
  `5ed802f` no es compatible con la clave de la tabla particionada.
- Restauración de datos (último recurso): descomprimir el dump previo y restaurar con `psql`
  (operación manual y consciente, fuera del flujo automático). **Qué dump te queda depende de
  cuánto haya pasado desde el despliegue: la tabla siguiente.**

## Qué te queda, según cuánto haya pasado

Son cuatro redes con cuatro vidas distintas. **Usa la primera que siga viva.**

| red | qué recupera | cuánto vive | quién la poda |
|---|---|---|---|
| `releases/<sha>` | el **código** anterior | los **5** más recientes, y los que ejecute una unidad viva | `prune_releases`, en cada despliegue |
| `predeploy-<sha>-<ts>.sql.gz` | la base **justo antes de ese despliegue** (solo los que aplican esquema), sin cifrar | los **2** más recientes, sin límite de edad | el wrapper, tras cada volcado, y `backup.sh`, a diario |
| `coinalyze-full-<ts>.tar.gz.enc` | la base entera + rootfs, **cifrada**, en 140 | **4 días** (`BACKUP_RETENTION_DAYS=4`): la borra la primera pasada que la encuentra con 5 días cumplidos | `backup.sh`, a diario y solo tras un respaldo correcto |
| la misma, **fuera del nodo** | lo mismo, si 140 o su disco ya no están | las **7** verificadas más recientes | `tools/copia_fuera.py`, desde 143, a las 01:45 y 13:45 UTC |

El respaldo diario sale a las 03:15 hora de 140 (~09:15 UTC), con hasta 10 min de retraso al azar.
El nodo copia además los cifrados a su disco: ahí vive la historia larga, y cuánto se guarda no
está en este repositorio.

```
los 2 últimos deploys         predeploy-<sha> exacto, tenga la edad que tenga. Pierdes sólo lo
  con esquema                 escrito desde ese deploy. Un deploy sin cambio de esquema no vuelca.
otro momento de los           el cifrado del día, que es de las ~03:15: pierdes hasta 24 h y
  últimos 4 días              necesitas /etc/coinalyze/backup.key
más de 4 días                 en 140 ya no está. Fuera del nodo, las 7 últimas; más atrás, sólo lo
                              que guarde el disco del nodo.
```

**La consecuencia incómoda, y es la razón de esta tabla:** cuanto más tiempo lleva corriendo un
release, más caro es volver a su `predeploy`. El volcado sigue ahí, pero restaurarlo tira todo lo
escrito desde entonces; el cifrado pierde como mucho un día, y viene ya con el esquema nuevo. Por
eso `schema.sql` tiene que ser compatible hacia atrás: **la compatibilidad no es una buena
práctica, es la red que de verdad sostiene el día cinco.**

Esto **declara** la retención, no la propone ni la cambia: sale de `scripts/backup.sh`,
`deploy/140/deploy-coinalyze`, `deploy/systemd/coinalyze-backup.timer` y `tools/copia_fuera.py`.

## Lo que corre en 140 es una copia de lo que hay aquí

Casi todo lo de arriba —el `pg_dump` previo, el intercambio de `previous_commit`, el smoke test,
`KEEP_RELEASES`, `prune_releases`— vive en **`/usr/local/sbin/deploy-coinalyze`**, en 140. Su
fuente está en este repositorio, `deploy/140/deploy-coinalyze`, con revisión, CI e historia; lo que
corre es la copia instalada, y que sea la misma lo mira el check K100. Lo mismo vale para el
drop-in `coinalyze-backup.service.d/10-current.conf` (`deploy/140/`), que hace que el servicio
diario ejecute el `backup.sh` del release en vez de una copia congelada del árbol legacy.

**Consecuencia práctica al leer esto de madrugada:** el wrapper y `backup.sh` podan los
`predeploy-*.sql.gz` con la misma cuenta, los 2 más recientes. Si el servicio diario falla, los
`predeploy` siguen acotados y los cifrados dejan de podarse: no caduca el último bueno.

## Verificación tras rollback

```bash
sudo -n /usr/local/sbin/deploy-coinalyze status     # (en prod)
# o desde el runner por SSH; comprobar servicios activos y el commit en deployment.json
```
