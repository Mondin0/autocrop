# Registro V3-03

## Implementación

### Archivos creados y modificados
- Creados:
  - `.plans/v3/03-aceleracion-inferencia-cpu/plan.md`
  - `.plans/v3/03-aceleracion-inferencia-cpu/registro.md`
  - `tests/test_vlm_acceleration.py` (15 tests unitarios/de contrato para F1–F6)
  - `scripts/bench.sh` (benchmark y oráculo determinista de regresión con salida humana y `--json`, sin efectos secundarios en Redis/RustFS/originales)
- Modificados:
  - `.plans/v3/PLAN.md` (enlace a V3-03)
  - `app/validator.py` (nuevo `LlamaServerValidator` con pool 1-a-1 por `queue.Queue`, `/v1/chat/completions`, `role: "system"` para caché de prefijo, fail-safe idéntico a V3-02; helper `_resized_rgb()` para evitar copias `.convert("RGB")` redundantes en `_render_viewfinder()` y `_encode_image()`; mantiene `OllamaValidator` intacto)
  - `app/runtime.py` (`Settings.vlm_urls` desde `AUTOCROP_VLM_URLS` con precedencia sobre `AUTOCROP_OLLAMA_URL` y retorno `None` si ambas están vacías)
  - `app/processor.py` (evita `.convert("RGB")` redundante en `_prepare_candidate()`; agrega `copy_review: bool | None = None` para omitir copias de 8 MB a `review/` cuando el llamador ya usa los originales de entrada; ajusta `max_in_flight = vlm_workers + 2`)
  - `app/archive.py` (pasa `copy_review=False` a `process_folder()` conservando la entrega del original byte por byte desde `in_dir`)
  - `compose.yaml` (reemplaza `ollama` + `ollama-pull` por el servicio único `vlm` con `ollama/ollama:latest`, pull condicional, conversión lossless `mmproj` `BF16 → F32` cacheada en `ollama-data/vlm-cache/`, selección `AVX2` (`libggml-cpu-haswell.so`) con `AUTOCROP_VLM_AVX2=1`, `AUTOCROP_VLM_REPLICAS=8` procesos `llama-server` pineados con `taskset` por core físico + HT y healthcheck de los 8 puertos; agrega `AUTOCROP_VLM_URLS` y `tmpfs` `/tmp` de 16G al `worker`; preserva intacta la configuración local de puertos de `frontend` y el perfil `v1`)
  - `.env.example` (documentación de `AUTOCROP_VLM_URLS`, `AUTOCROP_VLM_REPLICAS`, `AUTOCROP_VLM_PORT_START`, `AUTOCROP_VLM_AVX2`, `AUTOCROP_WORKER_TMPFS_SIZE`)
  - `scripts/health.sh`, `scripts/monitor.sh`, `scripts/triage.sh`, `scripts/README.md` (monitoreo y triage actualizados para `autocrop-vlm` y sus réplicas `llama-server`)
  - `tests/test_compose_nodata.py` (actualización de `V2_DEFAULT` para reflejar `vlm` en lugar de `ollama` + `ollama-pull` según contrato V3-03)
  - `tests/test_validator.py` (actualización de `test_f1_compose_defines_ollama_service_and_worker_env` para el servicio unificado `vlm`)

### Comandos y resultados reales
1. Tests primero (fase roja, antes de implementar producción):
   - `.venv/bin/python -m pytest tests/test_vlm_acceleration.py -v`: **15 failed in 0.77s** (fallos funcionales esperados: `NotImplementedError`, servicio `vlm` ausente, `Settings.vlm_urls` ausente, `.convert("RGB")` redundante, `copy_review` ausente, scripts sin `autocrop-vlm`).
2. Tests focales tras implementación (fase verde):
   - `.venv/bin/python -m pytest tests/test_vlm_acceleration.py tests/test_validator.py -v`: **41 passed in 1.08s**.
   - `docker compose config >/dev/null`: **OK** (servicios por defecto: `redis`, `rustfs`, `vlm`, `worker`, `api`, `frontend`).
   - `git diff --check`: **OK**.
3. Suite de regresión existente:
   - `.venv/bin/python -m pytest tests/test_vlm_acceleration.py tests/test_validator.py tests/test_progress.py tests/test_packaging.py tests/test_processor.py tests/test_archive.py tests/test_archive_report.py tests/test_api_worker.py tests/test_job_stores.py tests/test_lifecycle.py tests/test_cli.py tests/test_crop.py tests/test_subject.py tests/test_detector.py tests/test_target_selection.py tests/test_processor_selection.py tests/test_v214_action.py tests/test_setup_mac.py tests/test_crop_oracle.py tests/test_crop_bigint_r9.py tests/test_crop_bigint_r9b.py`: **587 passed, 1 skipped in 11.99s**.
   - `.venv/bin/python -m pytest tests/test_compose.py tests/test_compose_nodata.py tests/test_docker_hub.py -v -k "config or v1_profile or nodata or default_services or no_host_data or weights or volumes or readme"`: **15 passed, 1 failed** — el único fallo (`test_compose_nodata.py::test_t1_loopback_ports_and_no_host_network`) es preexistente por la modificación local del usuario en el puerto de `frontend` (`${AUTOCROP_FRONTEND_PORT:-8080}:8080`), preservada explícitamente.
   - Re-ejecución tras ajuste menor de formato en `scripts/monitor.sh`: `.venv/bin/python -m pytest tests/test_vlm_acceleration.py tests/test_validator.py tests/test_progress.py tests/test_packaging.py -q`: **57 passed**.
4. Validación integrada en vivo del stack (`docker compose up -d --build`):
   - Todos los servicios levantaron sanos (`autocrop-vlm` pasó a `healthy` en ~15 s tras convertir `mmproj` a `F32` lossless una sola vez en `ollama-data/vlm-cache/`).
   - `./scripts/health.sh`: **Estado general: SANO (0 fallos)** — `autocrop-vlm: 8/8 replicas llama-server listas en :8081..:8088`.
   - `./scripts/monitor.sh`: `autocrop-vlm` en **15.07 GiB / 62.34 GiB (24.17%)** con 8 procesos `llama-server` en `:8081..:8088`.
   - `./scripts/triage.sh 50`: 6/6 contenedores `running`, `OOM=false`, `RESTARTS=0`, 0 errores en logs.
   - Verificación de backend y afinidad CPU:
     - `/proc/$pid/maps` en `llama-server` activo: **`libggml-cpu-haswell.so`** (AVX2).
     - `taskset -pc` de los 8 PIDs: **`0,8`, `1,9`, `2,10`, `3,11`, `4,12`, `5,13`, `6,14`, `7,15`**.
     - `df -h /tmp` en `autocrop-worker`: **`tmpfs 16G`** montado y operativo.
   - Verificación en vivo de caché de prefijo, throughput y pipeline completo desde `autocrop-worker`:
     - Timing directo en `:8081`: **`prompt_n: 188, cache_n: 105`**, respuesta `{"resultado":"aceptable"}`.
     - Lote de **16 imágenes distintas** vía `LlamaServerValidator` (8 réplicas): **`wall=39.35s` → `2.46 s/img` (`0.41 img/s`)**, **1.70x más rápido** que el baseline medido (`4.19 s/img`), cumpliendo T4 (`≤ 2.70 s/img`).
     - `process_archive()` completo en `tmpfs` (8 fotos → 8 réplicas `autocrop-vlm`): **`wall=19.83s` (`2.48 s/img`)**, `summary={'processed': 8, 'saved': 8, 'review': 0, 'skipped': 0}`, 9 archivos en ZIP (8 recortes + `reporte.html`).
     - Fail-safe en vivo contra puerto cerrado (`http://vlm:19999`) + carga real de `YOLODetector`: `summary={'processed': 1, 'saved': 0, 'review': 1, 'skipped': 0}`, original conservado byte por byte en ZIP y `vlm_unavailable` registrado en `reporte.html`.

   - `./scripts/bench.sh --quick --max-vlm-s 2.70 --min-cache-n 100 --expect-backend haswell`: **PASS** (exit 0) — `8/8 healthy`, `libggml-cpu-haswell.so`, `mmproj_F32=True`, `disjoint_cpuset=True`, `tmpfs (16G)`, CPU 24MP `450.2 ms/img` (`viewfinder512: 45.5 ms/img` tras añadir `reducing_gap=2.0`), `cache_n=105`, VLM `2.47 s/img`, `process_archive` `2.48 s/img`, fail-safe `exact_bytes=True`.

### Criterios cubiertos y pendientes
- **Cubiertos:** F1, F2, F3, F4, F5, F6, T1, T2, T3, T4, T5.
- **Nota de verificación posterior con fotos reales del usuario:** al no residir `Recorte.zip` en este host, la comparación 1-a-1 de veredictos sobre fotos deportivas reales del fotógrafo queda disponible para correr directamente contra el stack ya levantado en `http://localhost:8080`.

## Revisión

- Revisión del diff completo (`13 files changed, 371 insertions(+), 121 deletions(-)` + `tests/test_vlm_acceleration.py` + `.plans/v3/03-aceleracion-inferencia-cpu/`):
  - Cero dependencias nuevas en `pyproject.toml` ni `Dockerfile` (T2 verificado).
  - Contratos históricos de V1, V2, V3-01 y V3-02 preservados intactos; modificación local previa del puerto de `frontend` conservada.
  - `LlamaServerValidator` garantiza exclusión 1-a-1 por réplica (`queue.Queue`), liberación de slot en `finally` ante fallos, fail-safe estricto y compatibilidad hacia atrás con `OllamaValidator`.
  - Validación en vivo confirmada: 8/8 réplicas pineadas por core físico+HT, `libggml-cpu-haswell.so`, `cache_n=105`, `2.46 s/img` sobre 16 imágenes distintas y `tmpfs` de 16G en `worker`.
  - Sin `git commit` ni `git push`; originales intactos.
- **Cierre:** sin hallazgos pendientes. Etapa marcada como `completada` en `plan.md`.
