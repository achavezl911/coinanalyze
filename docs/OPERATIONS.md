# Operaciones

Referencia operativa del entorno DEV/CI-CD (LXC 143) y del deploy a producción (LXC 140).

## Inventario

| Recurso | Valor |
|---|---|
| Proxmox | `prox` <IP_PROXMOX> (PVE 9.2.2, Debian 13) |
| DEV/CI-CD | LXC **143** `coin-cicd`, `<IP_DEV>/<PREFIJO>` vlan10, gw `<GATEWAY>`, DNS `<DNS_INTERNO>,1.1.1.1` |
| DEV recursos | 4 vCPU / 4 GB / 2 GB swap / rootfs 30 GB en storage `local` |
| Producción | LXC **140** `coinalyze-final`, `<IP_INTERNA>` vlan151 |
| Repo | github.com/achavezl911/coinanalyze (default `main`) |

## Usuarios y privilegios

| Usuario | Host | Rol | Privilegio |
|---|---|---|---|
| `devops` | LXC 143 | desarrollo, asistentes de código, git/gh | login por clave; en grupo sudo (sin NOPASSWD) |
| `github-runner` | LXC 143 | CI runner | sin sudo, solo su grupo |
| `coinalyze` | LXC 140 | runtime de la app | dueño de servicios; sin sudo |
| `coinalyze-deploy` | LXC 140 | recibe el paquete del release (`git archive`, hecho en 143) y se lo da al wrapper con su sha256 y su commit | sudo SOLO a `/usr/local/sbin/deploy-coinalyze` |

Claves SSH:
- `~/.ssh/coin-cicd_ed25519` (Windows) → `devops@<IP_DEV>`.
- `~devops/.ssh/coinalyze_deploy_ed25519` (LXC 143) → `coinalyze-deploy@<IP_INTERNA>`; la privada
  también en el secret `DEPLOY_SSH_KEY`.

## Comandos frecuentes

```bash
# --- DEV (ssh coin-cicd) ---
coin-worktree-create <agente> <slug>     # nueva tarea/rama
coin-worktree-list
cd /srv/coinanalyze/repo && git fetch origin && git -C . log --oneline -3

# --- CI runner ---
systemctl status github-runner ; journalctl -u github-runner -f

# --- Deploy / rollback (GitHub Actions) ---
gh workflow run "Deploy production" -f action=deploy   -f confirm="deploy production" --ref main
gh workflow run "Deploy production" -f action=rollback --ref main
gh run watch

# --- ¿Qué commit corre producción? ---
#   (en prod, vía consola Proxmox o SSH como coinalyze-deploy)
sudo -n /usr/local/sbin/deploy-coinalyze status
cat /var/lib/coinalyze/deployment.json
```

## Qué código entra en 140, y quién lo decide

En 140 solo entra lo que GitHub dice que es `main`, y lo comprueba 140, no quien se lo entrega.

El workflow hace el paquete en 143 (`git archive`) y se lo pasa a 140 con su sha256 y su commit. 140 lo copia y lo abre en una carpeta de root, y entonces:

1. le pregunta a GitHub qué commit es `main`;
2. le pregunta qué **árbol** tiene ese commit: un número que sale de los nombres, los bytes y el permiso de ejecución de todos sus ficheros, y que cambia si
   cambia cualquiera de ellos;
3. calcula ese número con lo que ha abierto, y compara.

Solo si son iguales se instala. Quien tenga la clave de `coinalyze-deploy` puede pedir un despliegue, pero no elegir el código.

| sale | qué pasa | qué hacer |
|---|---|---|
| rc 3, `su arbol no es el de <commit>: ...` | lo que llegó no es ese commit. Dice la primera ruta distinta. No se ha tocado nada | repetir el workflow. Si se repite, **alguien o algo cambió el paquete por el camino**: mirar 143 antes de volver a intentarlo |
| rc 3, otra cosa (`cortada`, `su sha256 no es...`) | el paquete llegó mal | repetir el workflow |
| rc 16, `main=unreachable` o `no dice que arbol tiene` | GitHub no contesta, falla, o se le ha preguntado demasiado desde esta IP | esperar y repetir. Lo que corre sigue corriendo |
| rc 16, `main=<otro>` | `main` ya es otro commit | lanzar un despliegue nuevo |
| rc 16, `repositorio privado o commit inexistente` | GitHub no se lo enseña a 140 | lo que sigue |

### El día que el repositorio sea privado

GitHub deja de contestar a quien pregunta sin credencial, y 140 deja de desplegar: rc 16, y lo que corre sigue corriendo. `rollback` no pregunta a
GitHub y funciona igual. Para volver a desplegar, 140 necesita una credencial **solo de lectura**. La crea y la pone el dueño, si decide hacerlo:

1. Antes de hacerlo privado, tener ya instalado en 140 este desplegador (`coin-op desplegador-instala`, [DEPLOYMENT.md](DEPLOYMENT.md)).
2. En GitHub, un *fine-grained personal access token* para **este repositorio y ninguno más**, con un solo permiso: *Contents: Read-only*. Apuntar cuándo caduca.
3. En 140, como root: `(umask 077; cat > /etc/coinalyze/github-lectura)`, pegarla, Intro y Ctrl-D. Así no queda en el historial de la consola.
4. El fichero tiene que ser de root, con permisos 0600, no ser un enlace, y tener dentro la credencial y nada más, en una línea. Si algo de eso falla, 140 no
   la usa, y el mensaje dice qué.

140 solo la usa cuando GitHub le niega la respuesta sin ella, se la da a GitHub y a nadie más, y no la escribe en ningún sitio. Si caduca o se retira, el mensaje
dice que GitHub contesta lo mismo `tambien con la credencial`: se crea otra y se repite el paso 3.

### Entregar un release a mano, desde 143

Hace falta cuando a un release que **ya está en 140** se le estropeó una unidad en un corte de luz y en 140 no queda otra copia entera. El desplegador lo dice y
da la línea entera que se pega en 143, como `devops`: hace el `git archive`, lo copia a `incoming/` y lanza el deploy con él.

- Para eso no hace falta que GitHub conteste: al aceptar un release, 140 guarda su árbol al lado (`releases/.<sha>.arbol`), y la entrega se compara con ese.
- De los releases que puso un desplegador de antes no se guardó. Con ellos sí hace falta que GitHub conteste, y el mensaje lo dice.
- Un release que 140 no ha aceptado nunca no entra por aquí: se le pide lo mismo que a cualquier despliegue.

## Estado y logs de producción

| Qué | Dónde |
|---|---|
| Release activo | `/opt/coinalyze/current` → `releases/<sha>` |
| Estado del deploy | `/var/lib/coinalyze/deployment.json` |
| Log del wrapper | `/var/log/coinalyze/deploy.log` |
| Backups pre-deploy (BD) | `/var/backups/coinalyze/predeploy-<sha>-<ts>.sql.gz` — **quedan los 2 más recientes**, sin límite de edad (`PREDEPLOY_KEEP`, `scripts/backup.sh`, y el propio wrapper); solo vuelca el deploy que aplica esquema |
| Backups cifrados diarios | `/var/backups/coinalyze/coinalyze-full-*.tar.gz.enc` — **viven 4 días** (`BACKUP_RETENTION_DAYS`): los borra la pasada diaria (03:15 hora de 140, hasta 10 min después) que los encuentra con 5 cumplidos. Fuera del nodo quedan las 7 últimas verificadas (`tools/copia_fuera.py`); la historia larga vive en el disco del nodo |
| Servicios | `systemctl status coinalyze-api|-ingest|-ws|-scalp|-daily|-ai-bridge` |
| Smoke manual | `sudo -n /usr/local/sbin/deploy-coinalyze status` |

**Reponer minutos del order-flow** (140, como root). `coin-op repone-cinta --desde D --hasta D --venue V` dice
qué haría y lo contrasta con minutos oídos enteros; con `--escribe` guarda una copia de lo que quita y repone.
`D` es `AAAA-MM-DD` o una hora entera en UTC, `AAAA-MM-DDTHH`; el final no entra. Con horas, el contraste solo
mira minutos de dentro del tramo, así que el tramo tiene que empezar al menos cinco minutos enteros antes del
hueco. `--deshace COPIA --escribe` devuelve lo que había: sale 0 si vuelve todo, 1 si no se puede (y no toca
nada) o si quedan minutos que esa corrida no apuntó, y 3 si vuelve lo apuntado por una corrida que se cortó.
Sin argumentos lista las copias de `/var/lib/coinalyze/repone-cinta` y lo que ocupan. Nada las borra.

`binance_usdm` tiene dos fuentes, y la salida dice de cuál sale cada hueco. Su API solo contesta a lo de las últimas
48 h; un hueco más viejo (o cuyo contraste lo es) sale del fichero público de cada día, que Binance publica al día
siguiente en `data.binance.vision`. Si la API falla, el hueco queda PENDIENTE: no se cambia de fuente. El fichero se
baja a `/var/tmp` (158 MB el de BTC del 2026-12-05; como mucho uno por activo a la vez, si queda 1 GB libre) y se
borra solo, aunque la corrida se corte. Si no vale entero (huella, cabecera, una fila que falta o de otro día) no se
repone nada de ese día y la salida es 1. Para los dos cortes de diciembre, primero así y, si cada hueco dice
`contraste cuadra`, otra vez con `--escribe` al final:

```bash
coin-op repone-cinta --desde 2026-12-04T13 --hasta 2026-12-06 --venue binance_usdm
coin-op repone-cinta --desde 2026-12-19T18 --hasta 2026-12-19T23 --venue binance_usdm
```

Las celdas viven 30 días: las del 2026-12-04 caducan hacia el 2027-01-03.

### La puerta de las 72 horas

`harness/bin/puerta72` (en 143, solo lee) dice si las últimas 72 h cumplen las nueve condiciones: sale con 0 si las
nueve se cumplen, 1 si alguna no y 2 si alguna no se puede contestar (una fuente que no contesta, viene cortada o no
llega 72 h atrás no es un sí). La condición 4 saca de systemd si cada servicio corría al empezar y al acabar la ventana,
también si se arrancó o se paró después; un arranque a más de 15 minutos de su parada no es un reinicio, aunque la parada
fuera ordenada. Un minuto que se repuso con
`coin-op repone-cinta` sigue contando como corte en las condiciones 1 y 2, porque en directo no se capturó; en la 3 su
volumen ya está. La primera línea dice cuántos hay. `--detalle` da una línea por condición y los huecos nuestros de más de 60 s; `--json`, lo
mismo para máquinas; `--hasta 2026-12-28T10:00` (hora de CDMX) mira otra ventana, hasta donde lleguen las fuentes: la
serie de healthz guarda 3 o 4 días. Los tres topes (180 s, 0.5 %, 1 %) están en `TOPES`, al principio del guion;
aprobados por el dueño el 2026-12-22. Un control rojo solo cuenta como explicado si
`harness/checks/rojos-explicados.tsv` trae su nombre entero, su tarea, hasta qué noche vale y la razón; la lista la
lleva el operador y una línea caducada no explica nada. Una noche en la que más de la quinta parte de los controles no
pudo medir no vale como noche sin rojos: la condición 9 no se puede contestar y dice cuántos fueron. Lo que ninguna regla sabe atribuir cuenta como nuestro; lo del
venue, la línea y el proveedor sale siempre aparte.

## Reparar filas viejas de los resúmenes diarios

`coin-op repara-diario` cambia cifras de `open_interest_daily` y `daily_session_agg` desde un fichero de cambios que
está en `/var/tmp/repara-diario/filas.tsv` (nunca en el repositorio) y que vale por su huella:
`coin-op repara-diario --sha256 <huella>` solo mira y dice, por tabla y columna, cuántas cambiarían, cuántas ya están,
cuántas no valen lo esperado y el mayor cambio; con `--escribe` lo hace en una transacción, y si una sola cifra no vale lo
que el fichero espera no escribe ninguna (rc 3). Antes guarda cada valor en `reparacion_diaria`: `--deshace <lote>`
(también solo mira sin `--escribe`) lo devuelve —si otro lote posterior volvió a cambiar algo suyo no devuelve nada y dice
cuáles van antes, del último al primero—, y esa tabla responde si una cifra se midió o se reconstruyó: tiene línea
con `deshecha_en` NULL y la fila sigue valiendo `valor_nuevo`. Las liquidaciones reconstruidas llevan
`liquidation_coverage_version = 2`; la 1 sigue siendo solo la observación publicada. **Lo que no se deshace:** con precio en
las sesiones del 2026-08-29 y el 2026-11-17, la siguiente pasada de `daily` registra resultados en `daily_verdict_outcome`,
que es inmutable (la muestra dice cuántos); `--sin-precio` deja fuera el precio y los futuros de esas dos sesiones, y sin
el del 11-17 la lectura de medio plazo sigue «datos incompletos» hasta la sesión del 2027-02-16.
Si dice «otra transacción tiene alguna de estas filas», es la pasada horaria de `daily`: repetir.

**Una cifra medida no se cambia:** solo entra la que hoy es NULL, o la de una fila de `open_interest_daily` con menos
muestras de las esperadas. Cualquier otra para el fichero entero con su línea, antes de escribir nada.

**rc 4, «no se sabe»:** la conexión se perdió al confirmar. No repetir con `--escribe` a ciegas: la misma orden sin
`--escribe` lo contesta (todo en «ya estaban» = quedó escrito; todo en «cambiaría» = no se escribió).

**Montar el fichero**, en un servidor que no es producción y con un Postgres de trabajo donde crear una base de usar y tirar:

1. `python tools/archivo/publico_spot.py baja CARPETA AAAA-MM-DD…` baja los ficheros públicos diarios (contado de los dos
   mercados y velas de 1 min de futuros) con su suma, si la fuente la publica.
2. `python tools/archivo/prepara_reparacion.py ENTRADAS SALIDA --publico CARPETA` escribe el fichero, y dice qué columnas y
   filas lleva, qué queda fuera con su motivo y el sha256. Las mismas entradas dan los mismos bytes.

**Llevarlo a 140.** `harness/bin/prod` no sirve: corre `ssh -n`, sin entrada estándar. Desde 143, con sus mismas variables:

```bash
. /srv/coinanalyze/harness/env
H=$(sha256sum < filas.tsv | cut -d' ' -f1)
ssh -o BatchMode=yes -o ConnectTimeout=8 -i "$PROD_SSH_KEY" -o UserKnownHostsFile="$PROD_KNOWN_HOSTS" \
  "$PROD_SSH_USER@$PROD_HOST" "sudo -n /usr/local/sbin/coin-op repara-diario --recibe --sha256 $H" < filas.tsv
```

`--recibe` no corre nada ni admite una ruta: lee como mucho 4 MiB, exige la cabecera de la herramienta y la huella, y deja
`filas.tsv` (`root:coinalyze`, 0640) de un golpe. Si algo no cuadra no queda nada de lo recibido, y el fichero que hubiera
sigue como estaba. El release activo tiene que llevar ya este `coin-op` (`coin-op puerta-instala`).

## Reponer barras de interés abierto que faltan

`tools/archivo/repone_oi.py` llena huecos de `open_interest` (Binance) y `oi_bybit` con lo que publica cada bolsa. Vale para
cualquier hueco de días UTC ya cerrados que siga en su histórico. El tramo se da en UTC y el final no entra.

1. **Lo guardado alrededor**, de 48 h antes a 48 h después (con lo que haya dentro del tramo), de cada tabla:
   `COPY (SELECT * FROM oi_bybit WHERE ts >= T AND ts < T ORDER BY ts, symbol) TO STDOUT CSV HEADER`.
2. **Montar el fichero**, en un servidor que no es producción; no usa ninguna base:

   ```bash
   python tools/archivo/repone_oi.py extrae --desde 2026-11-16T15:30Z --hasta 2026-11-17T00:10Z --publico CARPETA --baja \
     --vecinos open_interest=oi.csv --vecinos oi_bybit=oi-bybit.csv --salida filas.tsv
   ```

   Dice cuánto difiere lo guardado de lo público. Si una bolsa pasa del 0,5 % (p99) en una moneda, o casa otro campo, no sale
   ninguna fila suya (rc 3) y dice por qué.
3. **Llevarlo a 140** como el de `repara-diario`, con `coin-op repone-oi --recibe --sha256 $H`; queda en
   `/var/tmp/repone-oi/filas.tsv`.
4. `coin-op repone-oi --sha256 <huella>` solo mira; con `--escribe` inserta las que faltan en una transacción, rehace
   `open_interest_daily` y el interés abierto de `daily_session_agg` de esos días y cierra sus huecos de `data_gap`. La
   segunda vez repone 0. Si un día ya tiene un resumen con todas sus muestras, no escribe nada (rc 3).
5. `coin-op repone-oi --deshace <lote>` (también solo mira sin `--escribe`) quita las que siguen como las puso el lote.

Qué barras son repuestas lo dice `reparacion_diaria` (`tabla` = `open_interest` u `oi_bybit`, clave `símbolo/bucket`). El
cierre es la foto pública; apertura, máximo y mínimo van marcados «aproximado»: el recorrido de dentro de la barra no lo
publica nadie, y el máximo y el mínimo son el mayor y el menor de apertura y cierre.
El rc 4 y el aviso de «otra transacción» significan lo mismo que en `repara-diario`.

## Mantenimiento del LXC DEV

- Actualizaciones: `sudo apt update && sudo apt upgrade` (Claude Code se actualiza por apt;
  el otro asistente, con su propio instalador como devops).
- Timezone: `America/Mexico_City`. onboot=1.
- Backup del contenedor: `vzdump 143` desde Proxmox (storage `local`).

## Troubleshooting

- **CI en cola y no arranca:** el runner está caído → `systemctl status github-runner` en LXC 143.
- **Deploy falla en smoke:** el wrapper ya hizo rollback; revisa `/var/log/coinalyze/deploy.log`
  y `journalctl -u coinalyze-api -n 120` en prod.
- **`gh`/git “not logged in” como devops:** la config vive en `~devops/.config/gh`; re-`gh auth login`.
- **`~/.ssh/config` roto tras editar desde PowerShell:** casi siempre es un **BOM UTF-8**;
  reescribir el archivo sin BOM.
- **El clasificador de auto-mode** bloquea acciones salientes/mutaciones (git push, gh api,
  deploy): ejecútalas tú en `ssh coin-cicd` o añade una regla de permiso.
