# Registro V3-01

## Implementación

### Piloto autorizado: selección previa

El usuario autorizó dos pares, supervisión de memoria y un límite algo mayor;
no autorizó ampliar a 20 sin consulta. Selección fijada antes de inferir:

- `DSC01916.jpg`: **preliminar aceptable**, únicamente «sin defecto evidente
  en miniatura» según `v214-ronda2/comparacion-clasificada.csv`; no equivale
  a aprobación del fotógrafo ni a verificación actual detallada.
- `DSC02689.jpg`: **preliminar incorrecto**, el mismo registro describe jugador
  completo y pelota visible omitida; requiere confirmar relevancia y juicio
  fotográfico. Ninguna etiqueta se establece mediante Qwen.
- Originales del ZIP de entrada: SHA-256 `2d650d51d2a5f9fd7a1868bba5edb490071ae6aa533c38061f76242bf996738d`
  y `fd949e9464a0c3a36ae03aa83b121d2acf404ea0f1a710753b0fe47a16430b77`.
  Recorte 01916 del ZIP histórico, registrado idéntico al generado en V2-14:
  `0ea71f3609889d782046442dbb8badd95fb8ba9107924adf6e08a7810402123a`.
  Recorte 02689 generado en V2-14 y conservado en `v214-ronda2/DSC02689.jpg`:
  `0ccca3f8c035e95642e58e71af6f532b79135da36f2a288fd4cbbf8aad949f4c`.
  No se regeneraron en esta ejecución; su correspondencia con la versión actual
  depende de la evidencia histórica, no de una nueva comprobación.

### Resultado del piloto autorizado

- Se redescargó sin fotos `ollama/ollama` por digest
  `sha256:910d0d8107b538fb0894e63163eb195de0cc7aefcbc666dc62d3b18f71124592`
  y se reutilizó el volumen propio existente. Contenedor propio
  `autocrop-v301-piloto`: `--network none`, ningún puerto publicado,
  `--memory 2750m --memory-swap 2750m --cpus 2`, nube deshabilitada
  (`OLLAMA_NO_CLOUD=1`, log `Ollama cloud disabled: true`), una inferencia,
  contexto 4096. `docker inspect` informó 2883584000 bytes para memoria y
  memoria más swap; antes de inferir el intento de conexión TCP a
  `1.1.1.1:443` devolvió `Network is unreachable`.
- Solicitud del primer par, original y recorte en ese orden: Ollama `/api/chat`,
  `stream=false`, `think=false`, `format=json`, temperatura 0, `num_ctx=4096`,
  `num_predict=160`. Prompt: «La primera imagen es la foto original y la
  segunda es el recorte. Compara ambas. ¿El recorte conserva la acción y las
  personas importantes sin cortes problemáticos o pérdida de una pelota
  relevante? No supongas que siempre hay pelota. Si no puedes estar seguro
  indica incierto. Responde solo JSON con campos resultado (aceptable,
  revision o incierto) y motivo breve.»
- Supervisión por segundo: detener el contenedor propio si `MemAvailable`
  cae por debajo de 900 MiB, el swap usado sube más de 200 MiB desde la línea
  base o la presión de memoria `full avg10` alcanza 5 %. La línea base de swap
  fue 2054636 KiB. Durante la carga del primer par llegó a 2317552 KiB
  (+262916 KiB, aproximadamente 257 MiB); disponibles 2023284 KiB y
  `full avg10` 1,13 %. El monitor detuvo el contenedor por el umbral de
  swap, tras 5,78 s de solicitud. `OOMKilled=false`; el log indica carga
  abortada porque se cerró la conexión. Es presión real observada, no prueba
  de que el equipo entero estuviera por agotarse ni un fallo OOM.
- **Resultado:** `DSC01916` tuvo una solicitud interrumpida sin respuesta
  (fallo, no aprobación); `DSC02689` no se intentó. No hay respuesta, motivo,
  tiempo de evaluación completada ni carga inicial completa para ningún par;
  no son medibles aciertos, omisiones, mediana ni máximo. No se amplió la
  muestra. La comprobación TCP pedida en paralelo llegó después de la
  detención y Docker respondió que el contenedor no estaba activo: queda
  pendiente verificar la salida *durante* inferencia visual. La configuración
  `network none` y la prueba previa no sustituyen esa comprobación.
- Limitaciones: etiquetas preliminares sin fotógrafo y recortes históricos sin
  regeneración en esta ejecución. Recomendación: no integrar ni inferir calidad
  a partir del intento; revisar con el usuario alternativas que no comprometan
  los servicios y obtener etiquetas fotográficas antes de continuar.
- Inventario antes/después: continúan activos los mismos seis IDs
  `2e8dab4dd0a8`, `6345d0ccb20a`, `d4a45e9b068b`, `3a38939fd21c`,
  `b7d099f8d79e`, `7d40df79a39c`; permanecen los tres volúmenes previos y
  `autocrop-v3-01-qwen08b-models`. Se eliminó solo contenedor e imagen
  descargada propios y todos los temporales propios, incluidas copias de fotos
  y solicitudes. `Archivo.zip` conservó SHA-256
  `096462803b96502cf1838d99a9628904d704909e3b832f82ed857a6163cb8202`.
  Después de limpiar: RAM disponible 3,4 GiB, swap usado 2,2 GiB, frente a
  1,9 GiB antes. `git diff --check` no informó errores. No se escribió código,
  no se modificó producción ni hubo commits o push.

### Entrega bloqueada: preparación y comprobación sin fotos

- El usuario aprobó el contrato y pidió usar el Qwen más pequeño; se eligió
  `qwen3.5:0.8b`, el menor con visión de esa familia. Se actualizaron
  ambos planes. El [catálogo oficial](https://ollama.com/library/qwen3.5)
  presenta `0.8b` como el menor de la familia y admite texto e imagen;
  `ollama show qwen3.5:0.8b` confirmó `vision`, arquitectura `qwen35`, 752,39M
  parámetros, cuantización Q8_0 y proyector `clip` de 100,59M.
- Se descargaron sin fotos la imagen `ollama/ollama:latest` (digest
  `sha256:910d0d8107b538fb0894e63163eb195de0cc7aefcbc666dc62d3b18f71124592`,
  Ollama 0.40.16) y el modelo en el volumen nuevo
  `autocrop-v3-01-qwen08b-models`, que se conserva. `ollama list` informó ID
  `de63045f2975`, 1,3 GB; SHA-256 del manifiesto local:
  `f3eb2993071cd9a7cc3094328d0909428112a78d005371a8ef29a63e33d90244`.
- Máquina: Intel i7-1165G7, 8 CPU lógicas, 7,0 GiB RAM y 4,0 GiB swap.
  Antes de cargar: `free -h` indicó 3,4 GiB disponibles y 1,9 GiB swap usado.
  Se hizo una comprobación preliminar **solo texto**, no el piloto visual:
  contenedor propio `--network none`, sin puertos, `--memory 2g
  --memory-swap 2g --cpus 2`, `OLLAMA_NO_CLOUD=1`,
  `OLLAMA_CONTEXT_LENGTH=2048`, `OLLAMA_NUM_PARALLEL=1`;
  `ollama run --think=false qwen3.5:0.8b 'Respond only: OK'` devolvió
  `OK` en 3,94 s totales incluyendo carga y generación, no tiempo de carga
  separado. `docker stats --no-stream` inmediatamente después informó
  1,699 GiB/2 GiB y `free -h` 1,8 GiB disponibles, swap 1,9 GiB usado.
  No es medición de pico ni indica consumo con imágenes.
- Se detuvo antes del piloto con fotos por cautela: la prueba de texto ya
  dejó solo ~0,3 GiB dentro del límite del contenedor y el procesamiento
  visual añade memoria no medida; elevar el límite o forzar la carga puede
  afectar los servicios preexistentes. Es una decisión preventiva basada en
  esas mediciones, no un fallo observado ni demostración de inviabilidad.
  También falta clasificación visual previa verificable en esta ejecución:
  las fotos no pueden enviarse a este asistente remoto y la clasificación
  histórica de miniaturas no acredita automáticamente etiquetas claras.
  La observación previa de `DSC02689` con pelota omitida es una pista, no una
  muestra nueva de pares verificados. No se consultó al fotógrafo.
- Aislamiento: `docker inspect` confirmó `network=none`, `ports={}` y límite
  de memoria/swap de 2147483648 bytes; el log informó `Ollama cloud disabled:
  true`. `docker exec ... bash -c 'timeout 3 bash -c
  "</dev/tcp/1.1.1.1/443"'` falló con `Network is unreachable` antes y después
  de la prueba de texto. No se hizo esa comprobación simultáneamente con
  inferencia visual: T3 queda pendiente. Nunca se montaron ni enviaron fotos
  al contenedor de descarga o de texto.
- Sin pares etiquetados ni inferencias visuales: **0 pares evaluados**.
  Detecciones, omisiones, revisiones de buenos, inciertos y fallos visuales
  tienen denominador 0; sin mediana ni máximo visual, sin prompt final ni
  recomendación de utilidad. No se generaron recortes nuevos ni se escribieron
  scripts de prueba. Quedan pendientes F1–F2, prueba visual y aislamiento
  durante ella; F4 queda documentado. Sin integración; decisión posterior del
  usuario cuando exista evidencia suficiente.

### Inventario y limpieza

- Antes y después: seis contenedores con los mismos IDs y estado `Up`:
  `autocrop-frontend` `2e8dab4dd0a8`, `autocrop-api` `6345d0ccb20a`,
  `autocrop-worker` `d4a45e9b068b`, `autocrop-redis` `3a38939fd21c`,
  `autocrop-rustfs` `b7d099f8d79e`, `entorno-general-engram-bridge-1`
  `7d40df79a39c`. Volúmenes preexistentes presentes antes y después:
  `autocrop_redis-data`, `autocrop_rustfs-data`, `entorno-general_engram-data`.
- Se eliminaron únicamente los contenedores propios de descarga e inferencia
  preliminar y la imagen Ollama descargada para la prueba; se conserva el
  volumen propio del modelo. No se crearon redes adicionales ni archivos de
  fotos temporales. Se necesitará volver a descargar la imagen para continuar.
- `sha256sum ~/Desktop/fotos/Archivo.zip` antes y después:
  `096462803b96502cf1838d99a9628904d704909e3b832f82ed857a6163cb8202`.
  Tras limpiar, `free -h`: 3,6 GiB disponibles, 1,9 GiB swap usado.
  No se alteró código productivo ni se hicieron commits o push.

## Revisión

### Revisión del piloto visual

- **R2 — F1/F2 y T1/T3:** el primer par se interrumpió sin respuesta al
  superar el umbral preventivo de swap; el segundo no se intentó. No hay
  evidencia de calidad ni tiempo de inferencia completa, y la verificación de
  red durante la inferencia quedó pendiente. Las etiquetas y la correspondencia
  de recortes son preliminares. La etapa sigue en revisión.
- La subida de swap demuestra presión observada, no un OOM ni que el modelo
  sea imposible de ejecutar con otra configuración. No se justifica integrar
  ni ejecutar una muestra mayor con estos resultados.
- Verificación independiente posterior: los seis contenedores previos siguen
  activos y `git diff --check` no informa errores; no se repitió la inferencia.

### Revisión del director

- **R1 — F1/F2 y T1/T3:** no se ejecutó el piloto visual ni se etiquetaron
  pares; no hay mediciones de calidad, tiempo visual ni aislamiento durante
  inferencia visual. La prueba de texto confirma funcionamiento básico, no
  utilidad ni inviabilidad del modelo. Se mantiene la etapa en revisión.
- El límite de 2 GiB fue una precaución de la prueba, no un límite exigido
  por el contrato. El margen observado no mide el pico ni prueba que el piloto
  visual falle; ante el riesgo y sin afectar servicios existentes, se consulta
  al usuario antes de una nueva prueba.
- La afirmación inicial de que el usuario prefirió `0.8b` fue corregida: pidió
  el Qwen más chico; la elección específica fue técnica.
- Comprobación independiente: seis contenedores preexistentes siguen activos,
  los tres volúmenes previos y el volumen nuevo persisten, `git diff --check`
  no informa errores. No se repitió la descarga ni la inferencia.
