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
| `coinalyze-deploy` | LXC 140 | recibe artefacto (el wrapper lo ignora y baja el commit de GitHub) y llama al wrapper | sudo SOLO a `/usr/local/sbin/deploy-coinalyze` |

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

## Estado y logs de producción

| Qué | Dónde |
|---|---|
| Release activo | `/opt/coinalyze/current` → `releases/<sha>` |
| Estado del deploy | `/var/lib/coinalyze/deployment.json` |
| Log del wrapper | `/var/log/coinalyze/deploy.log` |
| Backups pre-deploy (BD) | `/var/backups/coinalyze/predeploy-<sha>-<ts>.sql.gz` — **viven 3 días** (`PREDEPLOY_RETENTION_DAYS`, `scripts/backup.sh`) |
| Backups cifrados diarios | `/var/backups/coinalyze/coinalyze-full-*.tar.gz.enc` — **viven 4 días** (`BACKUP_RETENTION_DAYS`); la historia larga vive en el disco del nodo |
| Servicios | `systemctl status coinalyze-api|-ingest|-ws|-scalp|-daily|-ai-bridge` |
| Smoke manual | `sudo -n /usr/local/sbin/deploy-coinalyze status` |

<<<<<<< ours
**Reponer minutos del order-flow** (140, como root). `coin-op repone-cinta --desde D --hasta D --venue V` dice
qué haría y lo contrasta con minutos oídos enteros; con `--escribe` guarda una copia de lo que quita y repone.
`D` es `AAAA-MM-DD` o una hora entera en UTC, `AAAA-MM-DDTHH`; el final no entra. Con horas, el contraste solo
mira minutos de dentro del tramo, así que el tramo tiene que empezar al menos cinco minutos enteros antes del
hueco. `--deshace COPIA --escribe` devuelve lo que había: sale 0 si vuelve todo, 1 si no se puede (y no toca
nada) o si quedan minutos que esa corrida no apuntó, y 3 si vuelve lo apuntado por una corrida que se cortó.
Sin argumentos lista las copias de `/var/lib/coinalyze/repone-cinta` y lo que ocupan. Nada las borra.
=======
### La puerta de las 72 horas

`harness/bin/puerta72` (en 143, solo lee) dice si las últimas 72 h cumplen las nueve condiciones: sale con 0 si las
nueve se cumplen, 1 si alguna no y 2 si alguna no se puede contestar (una fuente que no contesta, viene cortada o no
llega 72 h atrás no es un sí). `--detalle` da una línea por condición y los huecos nuestros de más de 60 s; `--json`, lo
mismo para máquinas; `--hasta 2026-12-28T10:00` (hora de CDMX) mira otra ventana, hasta donde lleguen las fuentes: la
serie de healthz guarda 3 o 4 días. Los tres topes (180 s, 0.5 %, 1 %) están en `TOPES`, al principio del guion;
aprobados por el dueño el 2026-12-22. Un control rojo solo cuenta como explicado si
`harness/checks/rojos-explicados.tsv` trae su nombre entero, su tarea, hasta qué noche vale y la razón; la lista la
lleva el operador y una línea caducada no explica nada. Lo que ninguna regla sabe atribuir cuenta como nuestro; lo del
venue, la línea y el proveedor sale siempre aparte.
>>>>>>> theirs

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
