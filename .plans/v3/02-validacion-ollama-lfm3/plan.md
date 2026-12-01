# V3-02 — Validación visual local con Ollama (`lfm3-vl`)

Estado: completada

Dependencias: V2-14 completada; dirección general de [V3](../PLAN.md).

## Objetivo

Integrar en el flujo local de Autocrop un evaluador visual síncrono respaldado
por Ollama (`lfm3-vl`) dentro de `compose.yaml`, que compare cada recorte
candidato contra su fotografía original justo antes de marcar la foto como
guardada. Ante problemas, dudas o fallos del servicio visual, conservar siempre
el original byte por byte y registrar el motivo en `review.log` y `reporte.html`.

## Alcance

- **Infraestructura Compose (`compose.yaml`, `.env.example`):**
  - Agregar el servicio `ollama` con `image: ollama/ollama:latest`,
    `container_name: autocrop-ollama`, sin puertos publicados, `OLLAMA_NO_CLOUD=1`,
    volumen persistente nombrado `ollama-data:/root/.ollama` y un entrypoint
    que inicie `ollama serve` y ejecute `ollama pull` del modelo configurado
    (`lfm3-vl` por defecto) en segundo plano si no está presente, sin bloquear
    el arranque del resto del stack.
  - Pasar al servicio `worker` las variables `AUTOCROP_OLLAMA_URL` (default
    `http://ollama:11434`), `AUTOCROP_OLLAMA_MODEL` (default `lfm3-vl`) y
    `AUTOCROP_OLLAMA_TIMEOUT` (default `60`).
  - Documentar las nuevas variables en `.env.example`.
  - Conservar sin cambios la configuración local vigente del puerto de `frontend`
    y los servicios V1/V2 existentes.
- **Evaluador visual (`app/validator.py`):**
  - Implementar `OllamaValidator` usando únicamente biblioteca estándar
    (`urllib.request`, `json`, `base64`, `io`) y `Pillow` (ya declarada), sin
    nuevas dependencias en `pyproject.toml` ni `Dockerfile`.
  - Interfaz duck-typed: `validate_crop(original: Image.Image, crop: Image.Image) -> tuple[str, str]`,
    que devuelve `(verdict, reason)` donde `verdict` es uno de
    `"aceptable"`, `"revision"`, `"incierto"` o `"unavailable"`.
  - Redimensionar copias en memoria (lado largo máximo 1024 px, JPEG calidad 85)
    antes de codificar en base64 para `/api/chat` con `stream=false`,
    `format="json"`, temperatura `0` y timeout configurable.
  - Normalizar el motivo a una sola línea breve (sin saltos de línea para
    mantener el formato de `review.log`).
  - Tratar errores HTTP, de red, timeouts, JSON inválido o veredictos
    desconocidos como `"unavailable"` (nunca como aprobación).
- **Pipeline y reporte (`app/processor.py`, `app/archive.py`, `app/jobs.py`, `app/runtime.py`, `app/worker.py`):**
  - Aceptar `validator: object | None = None` en `process_image()`,
    `process_folder()`, `process_archive()`, `JobService.run_next()` y
    `worker.pump_once()`/`worker.main()`.
  - Ejecutar `validator.validate_crop(image, cropped)` en `app/processor.py`
    únicamente después de superar el filtro `partial_person` y antes de guardar
    el recorte como `"saved"`.
  - Si `validator is None` (p. ej. CLI V1 o `AUTOCROP_OLLAMA_URL` vacía), el
    comportamiento existente permanece intacto.
  - Resolución fail-safe cuando `validator` está presente:
    - `"aceptable"` → guardar recorte y devolver `"saved"`.
    - `"revision"` → copiar original byte por byte a `review/`, devolver
      `"review"` con motivo `vlm_rejected` o `vlm_rejected: <motivo>`.
    - `"incierto"` → copiar original byte por byte a `review/`, devolver
      `"review"` con motivo `vlm_uncertain` o `vlm_uncertain: <motivo>`.
    - `"unavailable"` o excepción no controlada del validador → copiar original
      byte por byte a `review/`, devolver `"review"` con motivo
      `vlm_unavailable` o `vlm_unavailable: <motivo>`.
  - En `app/archive.py`, agregar a la sección de referencia de `reporte.html`
    los motivos `vlm_rejected`, `vlm_uncertain` y `vlm_unavailable`.
  - En `app/runtime.py`, incorporar `ollama_url`, `ollama_model` y
    `ollama_timeout` a `Settings` y un constructor `build_validator(settings)`
    que devuelva `None` si `ollama_url` está vacía.

## Exclusiones

- Ejecución asíncrona o cola concurrente de inferencias (se adopta flujo
  síncrono foto a foto por decisión explícita del usuario).
- Cambios en la interfaz web (`frontend/`), autenticación o exposición pública.
- Descarga de pesos adicionales en `Dockerfile` o nuevas dependencias Python.
- Modificación de estados o registros históricos de V1 o V2.

## Decisiones de contrato

- Esta etapa actualiza los servicios por defecto de `compose.yaml` para incluir
  `ollama` (sin perfil), por lo que la lista de servicios por defecto verificada
  en `tests/test_compose_nodata.py` se actualiza para reflejar `ollama` junto a
  los servicios V2 existentes.
- El servicio `worker` no bloquea su arranque esperando la descarga de
  `lfm3-vl`; si llega un trabajo mientras Ollama aún descarga o está caído,
  cada foto candidata pasa a revisión con `vlm_unavailable` conservando el
  original intacto.

## Criterios funcionales

- **F1:** `compose.yaml` define el servicio `ollama` con imagen
  `ollama/ollama:latest`, sin puertos publicados, `OLLAMA_NO_CLOUD=1`, volumen
  persistente `ollama-data` y entrypoint que inicia `ollama serve` y descarga
  el modelo configurado si falta; `worker` recibe `AUTOCROP_OLLAMA_URL` y
  `AUTOCROP_OLLAMA_MODEL`; `.env.example` documenta todas las variables nuevas.
- **F2:** `OllamaValidator` envía original y recorte redimensionados a
  `/api/chat` con `stream=false` y `format="json"`, interpreta correctamente
  `aceptable`, `revision` e `incierto`, y devuelve `unavailable` ante errores
  de red, timeouts, HTTP != 200, JSON inválido o campos inesperados.
- **F3:** En `app/processor.py`, el validador se invoca únicamente sobre
  candidatos que superan `partial_person`; con `validator=None` el flujo no
  cambia. Ante rechazo, duda o fallo, no escribe recorte en salida, copia el
  original byte por byte a `review/` y registra el motivo en una sola línea.
- **F4:** `process_archive()` propaga `validator`, entrega el original intacto
  en el ZIP para fotos rechazadas/inciertas/no evaluadas por el VLM e incluye
  los motivos `vlm_rejected`, `vlm_uncertain` y `vlm_unavailable` en
  `reporte.html`.
- **F5:** `Settings.from_env()`, `build_validator()`, `JobService.run_next()` y
  `worker.main()`/`pump_once()` conectan el validador cuando
  `AUTOCROP_OLLAMA_URL` está definida y mantienen compatibilidad total cuando
  no está definida o con `process_fn` de prueba sin parámetro `validator`.

## Criterios técnicos y validación

- **T1:** Tests escritos primero en `tests/test_validator.py` con fallos
  funcionales verificados antes de implementar la lógica de producción.
- **T2:** Cero dependencias terceras nuevas (`app/validator.py` usa stdlib +
  `Pillow`); pasan las comprobaciones de empaquetado existentes.
- **T3:** Suite `pytest` en `.venv` ejecutada sobre la entrega final,
  validación de `docker compose config` y `git diff --check` sin errores.
- **T4:** Originales nunca modificados; sin `git commit` ni `git push`.
