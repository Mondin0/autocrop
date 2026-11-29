# V3-01 — Evaluación local de Qwen

Estado: en revisión

Dependencias: V2-14 completada con alcance parcial; decisiones de
[V3](../PLAN.md).

## Objetivo

Determinar si `qwen3.5:0.8b` mediante Ollama puede comparar localmente cada
original con su recorte y detectar errores útiles con un costo aceptable.
Esta etapa produce evidencia y una recomendación; no modifica el flujo
productivo de Autocrop ni activa Qwen para los usuarios.

## Alcance y decisiones

- El usuario autorizó continuar exclusivamente con el piloto de dos pares,
  con etiquetas preliminares explícitas si no son verificables localmente;
  ampliar la muestra requiere una nueva consulta.
- El usuario aprobó el contrato y pidió usar el Qwen más pequeño; se seleccionó
  `qwen3.5:0.8b`, el menor de esa familia disponible con visión.
- Usar `~/Desktop/fotos/Archivo.zip` y la evidencia de
  `~/Desktop/evaluacion-autocrop/` como fuentes de solo lectura. Generar
  recortes con la versión actual y seleccionar únicamente candidatos que
  Autocrop entregaría recortados.
- Seleccionar hasta 20 pares: objetivo de 10 recortes claramente incorrectos y
  10 aceptables. Antes de consultar Qwen, fijar identidad y clasificación
  visual por par; dejar fuera de ambas categorías los casos dudosos y
  registrarlos por separado. Solicitar criterio del fotógrafo cuando sea
  posible. No suponer que una selección histórica equivale a etiqueta.
- Incluir, si existen en el material, errores de selección de fondo, cortes de
  personas o grupos y pérdida de pelota relevante, además de controles sin
  pelota. No presentar un único partido como muestra de maratones o eventos
  diversos. No usar resultados de esta muestra como tasas poblacionales.
- Empezar con dos pares, uno bueno y otro malo si están disponibles, para
  verificar carga, tiempos y presión de memoria. Si el equipo no puede
  ejecutarlos sin riesgo o el servicio falla, detener la prueba y documentar
  el bloqueo; no detener servicios preexistentes para liberar recursos.
- Tras el piloto, fijar prompt, parámetros y tratamiento de respuestas antes
  de evaluar los demás pares. Solicitar resultado estructurado `aceptable`,
  `revision` o `incierto`, con motivo breve. Respuestas inválidas, errores y
  timeouts se cuentan como fallos, no como aprobaciones.
- Usar un contenedor Ollama propio sin puerto publicado y un volumen propio
  persistente. Descargar el modelo si falta, sin fotos; deshabilitar nube y
  verificar que durante la inferencia no haya salida a Internet. La persistencia
  del modelo no autoriza reutilizar ni alterar volúmenes existentes.
- En la evaluación ejecutar una inferencia por vez. El paralelismo entre
  Autocrop y Qwen y la cola acotada pertenecen a la integración prevista; esta
  etapa debe medir recursos y señalar si parecen viables, sin implementarlos.

## Criterios funcionales

- **F1:** para cada par evaluado, conservar identificación, etiqueta previa,
  respuesta, motivo y tiempo; distinguir errores detectados, errores omitidos,
  buenos enviados a revisión, inciertos y fallos.
- **F2:** informar recuentos y denominadores por categoría, más el tiempo de
  carga inicial, mediana y máximo de evaluación, versión y digest del modelo,
  recursos observados, limitaciones y recomendación. No declarar mejora global.
- **F3:** ninguna foto sale del entorno local; originales y datos previos
  permanecen intactos. Los recursos de prueba temporales son propios y se
  limpian sin tocar recursos anteriores; el volumen propio del modelo persiste.
- **F4:** si el piloto o la evaluación se bloquean, registrar qué se intentó,
  el fallo y qué queda sin medir; no interpretar el bloqueo como éxito.
- **F5:** presentar resultados al usuario y detenerse antes de cualquier
  integración. La decisión sobre utilidad, tiempo aceptable y cambios a los
  controles existentes corresponde al usuario con esos resultados.

## Criterios técnicos y validación

- **T1:** documentar selección y etiquetas antes de inferir, parámetros,
  versión de Ollama, identificador y cuantización del modelo, condiciones
  de red, hardware, memoria y swap. El piloto se informa por separado si
  motivó cambios de prompt; no reutilizarlo como evaluación independiente.
- **T2:** inventariar antes y después contenedores y volúmenes; usar nombres y
  redes de prueba aislados, sin colisionar con los nombres fijos de Compose.
  Verificar integridad del ZIP de entrada. No detener ni borrar recursos
  preexistentes.
- **T3:** probar efectivamente el aislamiento de salida durante inferencia y
  la desactivación de nube; la descarga previa no debe recibir fotografías.
- **T4:** si se escribe código para la prueba, seguir tests primero con fallos
  funcionales, tests focales y suite existente según `AGENTS.md`; usar `.venv`
  y registrar comandos y resultados reales. No alterar comportamiento
  productivo ni contratos históricos.
- **T5:** si no se pueden reunir suficientes ejemplos claramente etiquetados,
  informar los disponibles y no aplicar mecánicamente umbrales. Como referencia
  exploratoria propuesta, 7/10 errores detectados y como máximo 3/10 buenos
  enviados a revisión no constituyen validación estadística ni autorización de
  integración. El tiempo aceptable queda por decidir tras medir.

## Exclusiones

Sin integración automática, entrenamiento, nube, cambios de interfaz o
despliegue, promesas de conservar siempre la pelota, ni generalizaciones a
eventos no medidos. El contrato de integración y sus pruebas, incluida la cola
acotada y el comportamiento ante fallos, se definirán después de la evaluación.
