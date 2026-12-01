# Registro V3-02

## Implementación

### Archivos creados y modificados
- Creados:
  - `.plans/v3/02-validacion-ollama-lfm3/plan.md`
  - `.plans/v3/02-validacion-ollama-lfm3/registro.md`
  - `app/validator.py` (`OllamaValidator` con stdlib `urllib.request` + `Pillow`, sin dependencias nuevas)
  - `tests/test_validator.py` (22 tests unitarios para F1–F5)
- Modificados:
  - `.plans/v3/PLAN.md` (enlace a V3-02)
  - `compose.yaml` (servicio `ollama` sin puertos, `OLLAMA_NO_CLOUD=1`, volumen `ollama-data`, entrypoint con `ollama serve` y `ollama pull` condicional de `lfm3-vl`; variables Ollama en `worker`; se conserva intacta la configuración local del puerto de `frontend`)
  - `.env.example` (`AUTOCROP_OLLAMA_URL`, `AUTOCROP_OLLAMA_MODEL`, `AUTOCROP_OLLAMA_TIMEOUT`)
  - `app/processor.py` (soporte `validator` opcional en `_execute`, `process_image` y `process_folder`, ejecutado después de `partial_person` y antes de `saved`, fail-safe conservando original)
  - `app/archive.py` (propagación de `validator` en `process_archive` y documentación de `vlm_rejected`, `vlm_uncertain`, `vlm_unavailable` en `reporte.html`)
  - `app/jobs.py` (propagación opcional de `validator` en `JobService.run_next` manteniendo compatibilidad con `process_fn` sin `validator`)
  - `app/runtime.py` (`Settings` con `ollama_url`, `ollama_model`, `ollama_timeout` y `build_validator`)
  - `app/worker.py` (cableado de `validator` en `pump_once` y `main`)
  - `tests/test_compose_nodata.py` (actualización de `V2_DEFAULT` para incluir el nuevo servicio por defecto `ollama` según contrato V3-02)
  - `tests/test_progress.py` (actualización de `test_signatures_compatible` para reflejar el parámetro opcional `validator=None` en `process_archive`)

### Comandos y resultados reales
1. Creación de `.venv` e instalación de dependencias de prueba + paquete editable (`autocrop`):
   - `python3 -m venv --without-pip --clear .venv` + `get-pip.py` + `pip install pytest pyyaml httpx fastapi python-multipart uvicorn redis boto3 Pillow` + `pip install --no-deps -e .`: **OK**.
2. Tests primero (fase roja, antes de implementar producción):
   - `.venv/bin/python -m pytest tests/test_validator.py`: **22 failed in 0.63s** (fallos funcionales esperados: `NotImplementedError`, servicio `ollama` ausente, argumentos/atributos faltantes).
3. Tests focales tras implementación (fase verde):
   - `.venv/bin/python -m pytest tests/test_validator.py -v`: **22 passed in 0.60s**.
4. Validación de Compose y formato de diff:
   - `docker compose config >/dev/null`: **OK** (exit 0).
   - `docker compose config --services`: `rustfs`, `redis`, `api`, `frontend`, `ollama`, `worker`.
   - `git diff --check`: **OK** (exit 0).
5. Suite de tests existente:
   - `.venv/bin/python -m pytest tests/test_validator.py tests/test_progress.py tests/test_packaging.py tests/test_processor.py tests/test_archive.py tests/test_archive_report.py tests/test_api_worker.py tests/test_job_stores.py tests/test_lifecycle.py tests/test_cli.py tests/test_crop.py tests/test_subject.py tests/test_detector.py tests/test_target_selection.py tests/test_processor_selection.py tests/test_v214_action.py tests/test_setup_mac.py tests/test_crop_oracle.py tests/test_crop_bigint_r9.py tests/test_crop_bigint_r9b.py`: **568 passed, 1 skipped in 11.42s**.
   - `.venv/bin/python -m pytest tests/test_compose.py tests/test_compose_nodata.py tests/test_docker_hub.py -v -k "config or v1_profile"`: **6 passed in 1.82s**.
   - `.venv/bin/python -m pytest tests/test_compose.py tests/test_compose_nodata.py tests/test_docker_hub.py -v -k "not config"`: **32 passed, 3 failed** — los 3 fallos son preexistentes al cambio:
     - `test_compose.py::test_f2_only_api_publishes_loopback_port` y `test_compose_nodata.py::test_t1_loopback_ports_and_no_host_network` (al igual que `test_frontend.py::test_t1_compose_runs_frontend_and_api_separately_on_loopback`): causados por la modificación local previa del usuario en el puerto de `frontend` en `compose.yaml` (`${AUTOCROP_FRONTEND_PORT:-8080}:8080` sin `127.0.0.1:`), conservada explícitamente por instrucción del usuario.
     - `test_docker_hub.py::test_env_and_example_default_latest`: falla por ausencia del archivo gitignored `.env` en este checkout (`.env.example` sí existe y está actualizado).
   - Nota de entorno: los tests de navegador (`test_v209_consistent.py`, `test_frontend_browser.py`, `test_v210_acceptance.py`) requieren `pytest-playwright` y servicios levantados; `test_bounded_transfers.py` excedió el timeout de 35 s en la prueba de transferencia grande y no se modificó su código.

### Pruebas reales integradas con `Recorte.zip` (384 fotos, `autocrop-ollama` + `lfm3-vl:latest`)
- **Fail-safe en vivo durante descarga de `lfm3-vl`** (1 foto, `28112026-DSC03234.jpg`):
  - Trabajo completado sin error (`saved: 0, review: 1`), original conservado byte por byte y motivo registrado `vlm_unavailable: HTTP Error 404: Not Found` en `reporte.html`.
- **Corrida base (12 fotos espaciadas de `Recorte.zip`, `MAX_IMAGE_SIDE=1024`, sin `think=False`):**
  - Tiempo total: **234.2 s** (~46 s por foto evaluada por VLM; 7 descartadas en ~0.3 s por YOLO/geometría y 5 evaluadas por `lfm3-vl`).
  - Resultado: 4 aprobadas (`DSC03001`, `DSC03110`, `DSC03183`, `DSC03249`), 1 rechazada por VLM (`DSC03147`, motivo descriptivo en español en `reporte.html`), 0 fallos JSON/red.
- **Corrida optimizada (`MAX_IMAGE_SIDE=512`, `think=False`, `num_predict=120`) sobre la misma muestra de 12 fotos:**
  - Tiempo total: **53.4 s** (**~9.5 s por foto evaluada por VLM, 4.4x más rápido**).
  - Resultado: 5 aprobadas (`DSC03001`, `DSC03110`, `DSC03147`, `DSC03183`, `DSC03249`), 7 en revisión por YOLO/geometría, 0 fallos JSON/red. Verificación visual confirmó recortes limpios en los 5 casos (incluido `DSC03147`, retrato completo del corredor #667 sin cortes parciales de la corredora #108).

### Criterios cubiertos y pendientes
- **Cubiertos:** F1, F2, F3, F4, F5, T1, T2, T3, T4 y validación integrada real con `Recorte.zip`.
- **Pendiente:** ninguno en el alcance de V3-02.

## Revisión

- Revisión del diff completo:
  - Sin nuevas dependencias en `pyproject.toml` ni `Dockerfile` (`app/validator.py` usa stdlib + `Pillow`, verificado por `test_packaging_runtime_deps_declared`).
  - Sin cambios en V1 ni en registros históricos de V1/V2; modificación local previa del puerto de `frontend` preservada intacta.
  - Flujo fail-safe verificado: cualquier rechazo, incertidumbre, JSON inválido, error HTTP/red, timeout o excepción del validador conserva el original byte por byte en `review/` y lo refleja en `review.log` y `reporte.html`, nunca como aprobación.
  - `ollama` no publica puertos, fija `OLLAMA_NO_CLOUD=1`, usa volumen dedicado `ollama-data` y evita redescargar el modelo si ya está presente en caché (`ollama show`).
  - Sin `git commit` ni `git push`.
- **Cierre:** sin hallazgos pendientes. Etapa marcada como `completada` en `plan.md`.
