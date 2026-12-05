# V3-03 — Aceleración de inferencia CPU sin pérdida de calidad

Estado: completada

Dependencias: V3-02 completada; dirección general de [V3](../PLAN.md).

## Objetivo

Explotar la capacidad de hardware del servidor CPU bare-metal (Intel Xeon Silver
4110: 8 cores físicos / 16 hilos, 62 GiB RAM, sin GPU) para maximizar la
velocidad de inferencia de `lfm3-vl` y del pipeline de preparación/I/O sin
renunciar a la calidad de recorte ni de validación visual.

## Evidencia base medida en este hardware

Benchmarks ejecutados sobre este host con imágenes 24MP (6000×4000, ~8 MB) y
recortes viewfinder de 512px distintos (sin reutilización de warmup):

- Baseline actual (`1x Ollama PARALLEL=2`, `mmproj BF16`, `AVX-512`, sin caché
  de prefijo): **4.19 s/foto** (`0.24 img/s`).
- `llama-server` directo (`mmproj F32` bit-exacto lossless respecto a BF16,
  backend `AVX2 haswell` evitando downclocking AVX-512 de Xeon Silver, prompt
  fijo en `role: system` cacheando 105 tokens):
  - `1x` (8 cores físicos): **3.43 s/foto** (`0.29 img/s`, 1.22x).
  - `4x` réplicas (2P/4T c/u, `t=2 tb=4`): **2.63 s/foto** (`0.38 img/s`, 1.59x, ~8.4 GiB RAM).
  - `8x` réplicas (1P/2T c/u, `t=2 tb=2`): **2.47 s/foto** (`0.41 img/s`, **1.70x**, ~16.8 GiB RAM).
- Pipeline Pillow + I/O (24MP):
  - Eliminar `.convert("RGB")` redundante en apertura/EXIF: **243.6 ms → 166.2 ms/foto** (-77 ms).
  - `tmpfs` en RAM (**2.4 GB/s**) frente a disco RAID `/tmp` (**346 MB/s**, 7x).

## Alcance

- **Servicio VLM acelerado en un único contenedor (`compose.yaml`, `.env.example`):**
  - Reemplazar los servicios por defecto `ollama` + `ollama-pull` por un único
    servicio `vlm` (`container_name: autocrop-vlm`, imagen `ollama/ollama:latest`,
    sin puertos publicados, sin `network_mode: host`, `OLLAMA_NO_CLOUD=1`,
    volumen persistente `ollama-data:/root/.ollama`).
  - Arranque autocontenido (sin bind mounts de scripts ni carpetas del host):
    1. Si el modelo configurado (`AUTOCROP_OLLAMA_MODEL`, default `lfm3-vl`) no
       existe en `/root/.ollama`, levanta `ollama serve` temporalmente, descarga
       el modelo con `ollama pull` y detiene el proceso temporal de Ollama.
    2. Localiza los blobs GGUF del modelo y proyector desde el manifiesto local.
    3. Genera una sola vez en `/root/.ollama/vlm-cache/` la conversión bit-exacta
       `mmproj-...-F32.gguf` mediante `/usr/lib/ollama/llama-quantize ... F32`
       (reutilizada en arranques posteriores).
    4. Cuando `AUTOCROP_VLM_AVX2=1` (default `1`), prepara el directorio de
       librerías sin los backends AVX-512 para seleccionar `libggml-cpu-haswell.so`
       (AVX2).
    5. Detecta los cores físicos y sus hermanos HT en `/sys/devices/system/cpu`
       y levanta `AUTOCROP_VLM_REPLICAS` procesos `llama-server` (default `8`,
       acotado al número de cores físicos disponibles) en puertos internos
       `8081..(8080+N)`, cada uno fijado con `taskset -c <hermanos_core>` y
       `--parallel 1 -c 1024 -fa on -b 512 -ub 512 --load-mode none --no-webui --offline -t <t> -tb <tb>`.
    6. Healthcheck que verifica que los `N` servidores responden en `/health`
       (usando herramientas verificadas dentro de `ollama/ollama:latest`).
  - Montar `tmpfs` en `/tmp` del servicio `worker` (`size: 16G`, `mode: 1777` o
    writable para `AUTOCROP_UID:AUTOCROP_GID` manteniendo `HOME=/tmp/home`) para
    que extracción y empaquetado de ZIP operen en RAM.
  - Documentar las variables nuevas en `.env.example` (`AUTOCROP_VLM_URLS`,
    `AUTOCROP_VLM_REPLICAS`, `AUTOCROP_VLM_AVX2`, `AUTOCROP_WORKER_TMPFS_SIZE`).
  - Conservar intactos el perfil `v1` (`autocrop`), los puertos locales vigentes
    de `api` y `frontend` y los volúmenes nombrados `redis-data`, `rustfs-data`
    y `ollama-data`.
- **Cliente VLM con pool de réplicas y caché de prefijo (`app/validator.py`, `app/runtime.py`):**
  - Extender `app/validator.py` (usando únicamente stdlib + `Pillow`, cero
    dependencias nuevas) para soportar:
    - Pool de endpoints OpenAI-compatible (`/v1/chat/completions` de
      `llama-server`) mediante `LlamaServerValidator` (o soporte unificado en
      `OllamaValidator` / nueva clase `LlamaServerValidator` con la misma
      interfaz duck-typed `validate_crop(original, crop, *, crop_box=None)` y
      atributo `concurrency = len(urls)`).
    - Asignación por cola de slots libres (`queue.Queue` con las `N` URLs) para
      garantizar como máximo 1 solicitud simultánea por réplica (evitando
      contención en `--parallel 1`) y balanceo dinámico ante respuestas de
      distinta longitud.
    - Separación del prompt fijo en `role: "system"` y la imagen viewfinder
      (512px) en `role: "user"`, con `temperature: 0`, `max_tokens: 80`,
      `response_format: {"type": "json_object"}` y
      `chat_template_kwargs: {"enable_thinking": False}`, habilitando caché de
      prefijo de 105 tokens en `llama-server`.
    - Contrato fail-safe idéntico a V3-02: cualquier error HTTP/red, timeout,
      JSON inválido o veredicto fuera de `{"aceptable", "revision", "incierto"}`
      devuelve `("unavailable", <motivo en una línea>)` y nunca aprueba.
    - Compatibilidad hacia atrás: si `AUTOCROP_VLM_URLS` está definida,
      `build_validator()` construye el validador de pool `llama-server`; si está
      vacía pero `AUTOCROP_OLLAMA_URL` está definida, mantiene `OllamaValidator`
      contra Ollama `/api/chat`; si ambas están vacías, devuelve `None`.
  - Evitar copias `.convert("RGB")` redundantes en `_render_viewfinder()` y
    `_encode_image()` cuando la imagen ya está en modo `"RGB"`.
- **Pipeline CPU e I/O (`app/processor.py`, `app/archive.py`):**
  - Evitar `.convert("RGB")` redundante en `_prepare_candidate()` cuando
    `ImageOps.exif_transpose(handle)` ya devuelve `"RGB"`.
  - En `process_folder()`, aceptar parámetro opcional `copy_review: bool = True`
    (default `True` para preservar intacto el contrato de CLI V1 y tests
    existentes). Cuando `copy_review=False` (usado por `process_archive()`, que
    ya toma los originales sin modificar desde `in_dir` al armar el ZIP final),
    omitir `shutil.copy2(..., review_dir / name)` para evitar duplicación de
    archivos de 8 MB por foto descartada.
  - En `process_folder()` con `vlm_workers > 1`, mantener la cola en vuelo
    (`max_in_flight = vlm_workers + 2` o similar acotada) de modo que el hilo de
    preparación (Pillow + YOLO + filtros rápidos) solape su ejecución con las
    `N` réplicas VLM activas sin saturar RAM.
- **Scripts operativos y tests (`scripts/`, `tests/`):**
  - Actualizar `scripts/health.sh`, `scripts/monitor.sh`, `scripts/triage.sh` y
    `scripts/README.md` para reflejar `autocrop-vlm` (y sus réplicas activas).
  - Actualizar `tests/test_compose_nodata.py` (servicios por defecto) y
    `tests/test_validator.py` en lo estrictamente afectado por el cambio de
    servicio `ollama` → `vlm`, y agregar suite dedicada
    `tests/test_vlm_acceleration.py` cubriendo los criterios F1–F6.

## Exclusiones

- Reducción de resolución por debajo de `MAX_IMAGE_SIDE=512`, cuantización
  agresiva del modelo base o cambios de modelo que degraden calidad.
- Incorporación de OpenVINO / ONNX Runtime u otras dependencias pesadas en
  `Dockerfile` o `pyproject.toml`.
- Cambios en interfaz web (`frontend/`), autenticación, exposición pública o
  reglas de selección fotográfica (`app/subject.py`, `app/crop.py`).
- Modificación de estados o registros históricos de V1, V2 o V3-01/V3-02.

## Decisiones de contrato

- **Calidad estrictamente preservada:** se mantienen exactamente `yolo11n.pt`,
  `LFM3-VL-2B-Q4_K_M.gguf`, `MAX_IMAGE_SIDE=512`, `temperature=0`, mismos
  criterios de prompt y resolución fail-safe. La conversión `BF16 → F32` de
  `mmproj` es matemáticamente bit-exacta sin pérdida.
- **Portabilidad del número de réplicas:** `AUTOCROP_VLM_REPLICAS` por defecto
  es `8` (óptimo medido en este Xeon de 8 cores / 62 GiB RAM), pero el
  entrypoint acota automáticamente las réplicas a los cores físicos disponibles
  y permite reducir a `4` o `2` desde `.env` en hosts menores.
- **Worker tolerante al arranque de VLM:** igual que en V3-02, `worker` no
  bloquea su arranque esperando a `vlm`; si llega un trabajo antes de que
  `vlm` esté listo, el validador responde fail-safe (`vlm_unavailable`) y
  conserva los originales intactos.

## Criterios funcionales

- **F1:** `compose.yaml` define el servicio `vlm` (`ollama/ollama:latest`, sin
  puertos publicados, sin `network_mode: host`, `OLLAMA_NO_CLOUD=1`, volumen
  `ollama-data:/root/.ollama`) que descarga `lfm3-vl` si falta, genera y
  reutiliza `mmproj` F32 lossless, aplica backend AVX2 cuando
  `AUTOCROP_VLM_AVX2=1`, levanta `AUTOCROP_VLM_REPLICAS` instancias
  `llama-server` fijadas por core y expone healthcheck real. `worker` recibe
  `AUTOCROP_VLM_URLS` y monta `tmpfs` en `/tmp`. `.env.example` documenta todas
  las variables nuevas.
- **F2:** `LlamaServerValidator` (en `app/validator.py`) distribuye llamadas en
  un pool de URLs con exclusión 1-a-1 por slot, envía `role: "system"` con el
  prompt fijo + `role: "user"` con la imagen viewfinder 512px en formato
  `/v1/chat/completions`, interpreta `aceptable`, `revision` e `incierto`, y
  devuelve `("unavailable", ...)` ante errores HTTP/red, timeouts, JSON
  inválido o veredictos inesperados.
- **F3:** `Settings.from_env()` y `build_validator()` priorizan
  `AUTOCROP_VLM_URLS` (soportando lista separada por comas), mantienen
  compatibilidad con `AUTOCROP_OLLAMA_URL` cuando `AUTOCROP_VLM_URLS` está
  vacía, y devuelven `None` cuando ambas están vacías.
- **F4:** `_prepare_candidate()`, `_render_viewfinder()` y `_encode_image()`
  evitan `.convert("RGB")` cuando la imagen ya es `"RGB"`, preservando
  exactamente el resultado para imágenes RGB y no-RGB (p. ej. `L`, `RGBA`, `CMYK`).
- **F5:** `process_folder(..., copy_review=False)` omite la copia de originales
  a `review/` manteniendo intactos `review.log`, el resumen y el comportamiento
  por defecto (`copy_review=True`); `process_archive()` usa `copy_review=False`
  y continúa entregando en el ZIP el original byte por byte para toda foto en
  revisión.
- **F6:** Los scripts operativos (`scripts/health.sh`, `scripts/monitor.sh`,
  `scripts/triage.sh`) monitorean `autocrop-vlm` sin errores y reportan el
  estado real de sus réplicas.

## Criterios técnicos y validación

- **T1:** Tests escritos primero en `tests/test_vlm_acceleration.py` con fallos
  funcionales verificados antes de implementar la lógica de producción.
- **T2:** Cero dependencias Python nuevas en `pyproject.toml` y `Dockerfile`
  (pasan `tests/test_packaging.py`).
- **T3:** Suite `pytest` en `.venv` ejecutada sobre la entrega final,
  `docker compose config` y `git diff --check` sin errores.
- **T4:** Validación integrada en vivo levantando el stack (`autocrop-vlm` +
  `worker`): verificar las 8 réplicas `llama-server` pineadas por core,
  `cache_n=105` en logs/timings, throughput medido ≤ 2.7 s/foto en lote de ≥ 8
  fotos distintas y comportamiento fail-safe intacto.
- **T5:** Originales nunca modificados; sin `git commit` ni `git push`.
