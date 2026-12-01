# Handbook operativo — `scripts/`

Scripts de diagnóstico y monitoreo **de solo lectura** para el stack local de Autocrop (`compose.yaml`). Ninguno reinicia contenedores, borra volúmenes ni imprime secretos.

## Scripts disponibles

| Script | Uso | Qué revisa |
| --- | --- | --- |
| `./scripts/health.sh` | Chequeo rápido (`exit 0` sano, `exit 1` con fallos) | Contenedores, healthchecks, `ollama-pull`, HTTP de API/frontend, `PING` de Redis, `/health` de RustFS, modelo cargado en Ollama y espacio en disco/volúmenes. |
| `./scripts/monitor.sh [--watch 5]` | Seguimiento en vivo durante un lote | Cola y jobs en Redis (`jobs:queue`, `jobs:active`, progreso `processed/total`), CPU/RAM por contenedor, `ollama ps` y últimas líneas del `worker`. |
| `./scripts/triage.sh [lineas]` | Diagnóstico rápido ante un incidente | `Status`, `ExitCode`, `OOMKilled`, `RestartCount` y filtro de errores recientes (`Traceback`, `vlm_unavailable`, timeouts, 404/500) en todos los servicios. |

## Guía rápida por síntoma

| Síntoma | Qué correr primero | Causa típica | Remediación manual sugerida |
| --- | --- | --- | --- |
| Todo sale con `vlm_unavailable` en `reporte.html` | `./scripts/health.sh` y `./scripts/triage.sh` | `ollama-pull` todavía descargando, falló el pull o `AUTOCROP_OLLAMA_MODEL` no coincide con el modelo bajado. | Revisar `docker compose logs ollama-pull`. Si falló por red, correr `docker compose up -d ollama-pull` (reintenta sin perder `ollama-data`). |
| Un trabajo queda pegado en `running` o no avanza | `./scripts/monitor.sh --watch 5` | Lote grande procesando en CPU (YOLO + VLM) o worker interrumpido con un *claim* pendiente en `jobs:active`. | Ver CPU/RAM de `autocrop-worker` y `autocrop-ollama`. Si ambos están en 0% y el job no avanza, revisar `docker compose logs --tail 50 worker` y reiniciar solo el worker (`docker compose restart worker`) para que ejecute `reconcile()`. |
| API o frontend no responden en `localhost` | `./scripts/health.sh` | Contenedor caído, puerto ocupado en el host o `redis`/`rustfs` no healthy. | Ver `docker compose ps -a` y `./scripts/triage.sh`. Si hay conflicto de puerto, ajustar `AUTOCROP_API_PORT` / `AUTOCROP_FRONTEND_PORT` en `.env`. |
| Error `NoSuchBucket` o fallos al subir/bajar ZIP | `./scripts/triage.sh` | `autocrop-rustfs` caído, reiniciando o sin espacio en disco. | Verificar disco en `./scripts/health.sh` (sección 4) y logs con `docker compose logs --tail 50 rustfs`. |
| Contenedor se reinicia solo (`OOMKilled=true`) | `./scripts/triage.sh` | Falta de RAM al correr YOLO + `lfm3-vl` en paralelo. | Bajar `AUTOCROP_OLLAMA_PARALLEL=1` en `.env` y recrear `worker` y `ollama` (`docker compose up -d worker ollama`). |
