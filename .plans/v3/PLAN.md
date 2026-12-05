# V3 — Evaluación visual local de recortes

## Objetivo

Reducir recortes deportivos incorrectos mediante un evaluador visual local que
compare cada recorte candidato con su original. Conservar la interfaz local,
la entrada ZIP y el formato de salida de V2. No se promete detectar todos
los errores ni se presupone que haya pelota o una única persona importante.

## Dirección acordada

- Investigar primero Ollama con `qwen3.5:0.8b`; medir su utilidad y viabilidad
  antes de integrar. Presentar resultados al usuario y esperar su decisión
  explícita antes de implementar la integración.
- Cambio solicitado por el usuario: sustituir el candidato original `4b` por el
  Qwen más pequeño; se seleccionó `0.8b` por ser el menor de Qwen 3.5 con visión.
- Flujo previsto si se aprueba la integración: Autocrop genera el recorte;
  Qwen compara original y recorte para cada foto que Autocrop entregaría
  recortada. Si detecta un problema o tiene dudas, el ZIP contiene el original
  byte por byte y el reporte indica que Qwen lo señaló y explica el motivo.
  Si el análisis falla o no está disponible, conservar el original e informar
  que no pudo evaluarse; nunca indicar que el modelo aprobó esa foto.
- Las fotos que ya pasan a revisión por Autocrop conservan su original y
  motivo. Medir también el costo de estas revisiones; no asumir que las
  comprobaciones existentes son suficientes ni modificarlas sin contrato.
- Si se integra, el análisis será asíncrono respecto del recorte, con cola
  acotada y una sola evaluación Qwen simultánea. Si la cola se llena, el
  productor espera. El ZIP se publica solo cuando todas las fotos tengan una
  resolución, incluida la alternativa segura ante fallos.
- Ollama tendrá contenedor propio sin puerto publicado y almacenamiento
  persistente dedicado. La inicialización descarga el modelo si falta antes
  de habilitar su evaluación y reutiliza el volumen en arranques posteriores.
  Fallos de descarga o arranque no impiden la alternativa segura indicada.
- El análisis de fotos es exclusivamente local: sin Ollama Cloud ni envío de
  fotos a servicios externos. La descarga de imagen y modelo puede usar red
  sin fotos; durante la inferencia se verifica aislamiento efectivo de salida.
- No modificar originales, ni detener o borrar recursos Docker existentes.
  Las pruebas usan recursos propios aislados; el volumen propio del modelo se
  conserva. No hacer commits ni push.

## Etapas

1. [Evaluación local de Qwen](01-evaluacion-qwen/plan.md): comprobar
   viabilidad y comparar ejemplos etiquetados; no integrar al flujo productivo.
2. [Validación visual local con Ollama (`lfm3-vl`)](02-validacion-ollama-lfm3/plan.md):
   servicio `ollama` con descarga automática en `compose.yaml` y validación
   síncrona fail-safe post-recorte en el flujo de Autocrop.
3. [Aceleración de inferencia CPU sin pérdida de calidad](03-aceleracion-inferencia-cpu/plan.md):
   contenedor único `vlm` con 8 réplicas `llama-server` pineadas por core
   (`mmproj` F32 lossless, AVX2, caché de system prompt), pool en
   `app/validator.py`, `tmpfs` en `worker` y reducción de copias Pillow/I/O.

La integración es una decisión posterior, no una etapa ya aprobada. Se
definirá su contrato cuando el usuario lo solicite y tras examinar la evidencia.
Se mantienen intactos los contratos y registros históricos de V1 y V2.
