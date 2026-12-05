# Handbook operativo y toolkit determinista — `scripts/`

Scripts de diagnóstico, monitoreo y medición **de solo lectura / sin efectos secundarios** para el stack local de Autocrop (`compose.yaml`). Ninguno reinicia contenedores, modifica originales, escribe jobs en Redis/RustFS ni imprime secretos.

## Scripts disponibles

| Script | Uso | Qué revisa |
| --- | --- | --- |
| `./scripts/health.sh` | Chequeo rápido (`exit 0` sano, `exit 1` con fallos) | Contenedores, healthchecks, HTTP de API/frontend, `PING` de Redis, `/health` de RustFS, réplicas `llama-server` en `autocrop-vlm` y espacio en disco/volúmenes. |
| `./scripts/monitor.sh [--watch 5]` | Seguimiento en vivo durante un lote | Cola y jobs en Redis (`jobs:queue`, `jobs:active`, progreso `processed/total`), CPU/RAM por contenedor, procesos `llama-server` activos en `autocrop-vlm` y últimas líneas del `worker`. |
| `./scripts/triage.sh [lineas]` | Diagnóstico rápido ante un incidente | `Status`, `ExitCode`, `OOMKilled`, `RestartCount` y filtro de errores recientes (`Traceback`, `vlm_unavailable`, timeouts, 404/500) en todos los servicios. |
| `./scripts/bench.sh [--quick] [--json] [--max-vlm-s 2.70]` | Benchmark y oráculo determinista (`exit 0` PASS, `exit 1` regresión) | Invariantes de hardware (réplicas sanas, backend GGML, `taskset` disjunto, `mmproj` F32, `tmpfs`), pipeline CPU 24MP (semilla fija), throughput VLM sobre imágenes distintas, caché de prefijo (`cache_n`), `process_archive` y fail-safe. |

## Baseline de referencia (Xeon Silver 4110, 8C/16T, 62 GiB RAM, sin GPU)

Medida con `./scripts/bench.sh --quick --max-vlm-s 2.70 --min-cache-n 100 --expect-backend haswell` tras V3-03:

- **VLM (`autocrop-vlm`):** `8/8 healthy` en `:8081..:8088`, backend `libggml-cpu-haswell.so` (AVX2), `mmproj_F32=True`, `disjoint_cpuset=True` (`0,8` … `7,15`), RAM ~17.3 GiB / 62 GiB.
- **Throughput VLM (`lfm3-vl`, 512px viewfinder):** **`2.47 s/img` (`0.41 img/s`)** con `cache_n=105`, `prompt_n=188`, `unavailable=0` (frente al baseline original `1x Ollama PAR=2` de `4.19 s/img`, **1.70x** más rápido; techo físico cercano al 79% del pico FP32 del silicio).
- **Pipeline CPU 24MP (6000×4000, ~8 MB):** **`~450 ms/img`** (`open+exif+rgb ~212 ms`, `yolo11n ~148 ms`, `viewfinder512 ~45 ms`, `save_jpeg_q95 ~44 ms`).
- **Worker I/O:** `/tmp` en `tmpfs` (`16G`, ~2.4 GB/s) y `process_archive()` con `copy_review=False` (originales intactos byte por byte desde `in_dir`).
- **End-to-end (`process_archive` 8 fotos → 8 réplicas):** **`2.48 s/img`**, fail-safe `exact_bytes=True` y `logged_unavailable=True`.

## Protocolo para pruebas con tandas grandes e iteraciones

1. **Antes de recibir la tanda (pre-flight):**
   ```bash
   ./scripts/health.sh
   ./scripts/bench.sh --quick --max-vlm-s 2.70 --min-cache-n 100 --expect-backend haswell
   ```
2. **Durante el procesamiento de un lote grande (multideporte / 100–500+ fotos):**
   ```bash
   ./scripts/monitor.sh --watch 5
   ```
   - Verificar que `autocrop-vlm` mantenga uso alto repartido en las 8 réplicas (`:8081..:8088`) y que `autocrop-worker` no acumule errores.
   - Si el ZIP descomprimido superara los 16 GiB (límite de entrada actual es 5 GiB), ajustar `AUTOCROP_WORKER_TMPFS_SIZE` en `.env`.
3. **Después de la tanda (auditoría de fallas y calidad):**
   ```bash
   ./scripts/triage.sh 200
   ```
   - Revisar `reporte.html` del ZIP resultante para clasificar motivos reales por deporte (`no_person`, `ambiguous_subject`, `partial_person`, `ball_outside_crop`, `vlm_rejected`, `vlm_uncertain`, `vlm_unavailable`).
4. **Al iterar cambios de código o configuración (oráculo antes/después):**
   ```bash
   # Antes del cambio:
   ./scripts/bench.sh --max-vlm-s 2.70 --min-cache-n 100 --expect-backend haswell --save /tmp/bench-before.json
   # Después del cambio + rebuild:
   ./scripts/bench.sh --max-vlm-s 2.70 --min-cache-n 100 --expect-backend haswell --save /tmp/bench-after.json
   ```

## Guía rápida por síntoma

| Síntoma | Qué correr primero | Causa típica | Remediación manual sugerida |
| --- | --- | --- | --- |
| Todo sale con `vlm_unavailable` en `reporte.html` | `./scripts/health.sh` y `./scripts/triage.sh` | `autocrop-vlm` todavía descargando el modelo, convirtiendo `mmproj` F32 o levantando las réplicas `llama-server`. | Revisar `docker compose logs vlm`. Esperar a que `autocrop-vlm` pase a `healthy`. |
| Un trabajo queda pegado en `running` o no avanza | `./scripts/monitor.sh --watch 5` | Lote grande procesando en CPU (YOLO + 8 réplicas VLM) o worker interrumpido con un *claim* pendiente en `jobs:active`. | Ver CPU/RAM de `autocrop-worker` y `autocrop-vlm`. Si ambos están en 0% y el job no avanza, revisar `docker compose logs --tail 50 worker` y reiniciar solo el worker (`docker compose restart worker`) para que ejecute `reconcile()`. |
| API o frontend no responden en `localhost` o LAN | `./scripts/health.sh` | Contenedor caído, puerto ocupado en el host, `redis`/`rustfs` no healthy o firewall (`ufw`). | Ver `docker compose ps -a` y `./scripts/triage.sh`. Si hay conflicto de puerto, ajustar `AUTOCROP_API_PORT` / `AUTOCROP_FRONTEND_PORT` en `.env`. |
| Error `NoSuchBucket` o fallos al subir/bajar ZIP | `./scripts/triage.sh` | `autocrop-rustfs` caído, reiniciando o sin espacio en disco. | Verificar disco en `./scripts/health.sh` (sección 4) y logs con `docker compose logs --tail 50 rustfs`. |
| Contenedor se reinicia solo (`OOMKilled=true`) | `./scripts/triage.sh` | Falta de RAM al correr 8 réplicas `llama-server` (~17 GiB) en un host más chico. | Bajar `AUTOCROP_VLM_REPLICAS=4` (y ajustar `AUTOCROP_VLM_URLS` a 4 puertos) en `.env` y recrear `worker` y `vlm` (`docker compose up -d worker vlm`). |
| Regresión de velocidad tras un cambio | `./scripts/bench.sh --quick --max-vlm-s 2.70 --min-cache-n 100 --expect-backend haswell` | Se perdió `cache_n`, cambió backend GGML (`skylakex` vs `haswell`), se desactivó `tmpfs`, o se agregó una copia/resize lento en Pillow. | Inspeccionar las 4 secciones de `bench.sh` para aislar si la regresión es de runtime, CPU 24MP, VLM o E2E. |
