# V2-14 — Corrección de recortes de acción

Estado: completada

Dependencias: V2-12 y V2-13. El usuario aprobó cerrar con el alcance parcial y las limitaciones documentadas.

## Dirección revisada aprobada por el usuario

Tras dos rondas y consulta al usuario, la dirección aprobada es una
corrección conservadora para eventos deportivos generales (incluidos
maratones, partidos y grupos). Bajar errores aparentes y conservar como
originales con reporte los casos identificados como dudosos; no se promete
detectar todos los errores, ni se agrega otro modelo o servicio externo.
Los criterios anteriores se sustituyen para este cierre parcial; sus pendientes
y bloqueos se conservan en `registro.md` y no se presentan como resueltos.

La solución técnica conservada es la de la entrega parcial.
Tras calcular el
recorte, si este atraviesa una caja de persona detectada cuya área es al menos
15% de la caja seleccionada, se envía el original a revisión con motivo
`partial_person`. Una caja completamente incluida, completamente fuera o
menor al umbral no activa esta señal; tampoco una caja que solo toca el borde.
El umbral limita revisiones por público diminuto, no prueba relevancia o
intención. No se modifica el encuadre ni se infiere presencia de pelota.
Esta comprobación aplica también a ratios explícitos, CLI y web.

**F1:** recortes que atraviesan una caja relevante se conservan
originales y figuran en el reporte; los demás siguen el flujo existente.
**F2:** no modificar originales, respetar proporciones y formatos
existentes, sin modelo adicional ni nube.
**T1:** pruebas primero para intersección parcial, límites, cajas
pequeñas y excluidas, selección de grupos, ratio explícito e integración
con original y reporte ZIP; suite completa, pip check y diff check.
**T2:** evaluar ejemplos disponibles y registrar errores aparentes y
revisiones potencialmente innecesarias, denominadores y limitaciones, sin
extrapolar; intentar flujo aislado Docker/Playwright y registrar bloqueos.
La evaluación fotográfica independiente y corpus diverso siguen siendo
limitaciones, no validaciones alegadas.

## Contrato anterior (histórico, no cumplido)

### Objetivo y alcance anterior

Reducir recortes que priorizan personas del fondo y recortes que excluyen la pelota visible de la acción, conservando el funcionamiento de CLI y web. Reutilizar el modelo local existente; no enviar fotografías a servicios externos.

## Contrato propuesto

- Evaluar grupos junto con candidatos individuales relevantes, sin dar prioridad automática a una formación geométrica sobre un protagonista claramente dominante. Preservar equipos en formación cuando sean el sujeto principal.
- Detectar también la clase de pelota con los pesos existentes y considerar su inclusión únicamente cuando haya evidencia suficiente de relación con el sujeto o la acción. No incorporar automáticamente toda pelota detectada: falsos positivos, pelotas lejanas o dudas deben evitar cambios injustificados.
- Si no se detecta pelota confiable, conservar el comportamiento de selección y recorte correspondiente; si no cabe la escena requerida respetando proporción y límites, conservar el original para revisión en lugar de cortar silenciosamente al sujeto requerido.
- Mantener originales, orientación EXIF, proporciones explícitas, interfaz y formato ZIP; sin excepciones por nombre de archivo, servicios de nube ni nuevas dependencias.
- La decisión concreta de asociación entre pelota, personas y grupos debe documentarse con sus umbrales, límites y casos ambiguos antes de implementar. Si los datos no permiten formular una regla general segura, detener esa parte y registrar el bloqueo; no inventar certeza.

## Criterios funcionales

- **F1:** en `DSC02689.jpg` y `DSC02550.jpg` no se recorta priorizando respectivamente la tribuna o el banco sobre el jugador principal. La salida debe conservar al jugador completo presente en el original; revisión no satisface estos casos.
- **F2:** en `DSC02103.jpg`, `DSC01976.jpg`, `DSC01895.jpg` y `DSC02877.jpg`, si la pelota y el jugador son detectados de forma confiable y caben en la proporción automática, el recorte conserva ambos completos.
- **F3:** una pelota falsa, lejana o sin relación suficiente con la escena no debe desplazar al sujeto ni ampliar arbitrariamente el encuadre. Si existe incertidumbre relevante, conservar el original para revisión.
- **F4:** conservar los equipos y casos visuales obligatorios de V2-12, y las garantías de originales y reporte de V2-13; los casos de revisión siguen identificables.
- **F5:** mostrar, para la misma muestra real anterior y posterior, cuántas fotos son aceptables, requieren corrección o revisión, y los errores graves. No equiparar `saved` con calidad ni afirmar una mejora no evaluada.

## Criterios técnicos y validación

- **T1:** tests primero con fallos funcionales: falso grupo de fondo frente a jugador, formación auténtica, pelota válida, pelota falsa o lejana, ausencia de pelota, detecciones dudosas y geometría imposible. Probar resultados sin red y sin fotografías privadas en los tests públicos.
- **T2:** tests de integración del motor compartido, protección de originales, ratios explícitos, reporte y ZIP; ejecutar tests focales y suite completa desde `.venv`, además de `pip check` y `git diff --check`.
- **T3:** comparar la versión anterior y la nueva con la misma muestra real identificada en `~/Desktop/evaluacion-autocrop/muestra.json`, con anotaciones por imagen y evidencia visual. Separar una muestra reservada de secuencias distintas antes de calibrar; documentar cómo se separó y no ajustarla tras verla.
- **T4:** inspeccionar visualmente los seis casos de F1/F2 y los controles de V2-12. Para la muestra reservada, no cerrar si aparecen nuevas regresiones graves o si no se observa mejora frente a la línea de base; registrar incertidumbre y decisión del fotógrafo cuando esté disponible.
- **T5:** validar la subida, el avance y la descarga con Playwright y Docker aislados, incluido el ZIP real si el entorno lo permite. Comparar recursos Docker y Playwright antes y después; limpiar solo los creados para esta etapa, sin tocar servicios o datos preexistentes.
- **T6:** documentar modelo, umbral de confianza, detecciones verdaderas y falsas sobre fotos etiquetadas, tiempos y resultados. No usar conteos de detecciones como precisión o sensibilidad sin etiquetas.

## Exclusiones

Sin integración de Ollama Cloud, entrenamiento, subida a Git ni cambios de infraestructura del usuario. No prometer un porcentaje de acierto ni declarar completada la etapa sin evidencia visual independiente.
