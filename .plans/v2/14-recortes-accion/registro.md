# Registro V2-14

## Implementación

El director comunica aprobación explícita del contrato por el usuario y delega implementación autónoma, sin commits ni push.

### Separación previa a calibración con fotos

Reserva fijada por bloques consecutivos de nombres: números 2200–2399 y
2900–2999 de `muestra.json`; desarrollo: resto. Son bloques de nombres, no
se ha comprobado que correspondan a secuencias fotográficas distintas: los
metadatos/horarios deben verificarlo antes de considerar válida la reserva.
La evaluación visual histórica ya examinó toda la muestra en miniaturas; no
es una reserva ciega para esa evaluación previa. No se modificará esta
separación tras inspeccionar resultados.

### Política de pelota: bloqueo

No se implementa asociación automática: las 130 detecciones previas no están
etiquetadas para presencia, falsos positivos ni relación con la acción. Los
cuatro ejemplos dirigidos incluyen una pelota en vuelo alejada, que podría
ser indistinguible geométricamente de una pelota real ajena; la confianza
YOLO no demuestra relación causal. Sin ejemplos negativos etiquetados ni
umbrales validados no es responsable inventar distancia o confianza como
criterio seguro. F2/F3 y T1/T6 de pelota quedan pendientes.

### Entrega parcial y resultados

- `tests/test_v214_action.py`: dos escenarios sintéticos para protagonista
  enfocado frente a formación desenfocada y formación nítida frente a
  espectador desenfocado. Antes de modificar producción: 1 falló por
  seleccionar `group` y 1 pasó. No se escribieron los tests de pelota al
  detener esa parte por el bloqueo anterior.
- `app/subject.py`: propuesta parcial, **no validada para uso**. Compara el
  mejor individuo fuera de la envolvente de la formación con el mejor miembro
  de esta usando las puntuaciones existentes (nitidez 0,60, área 0,20 y
  centralidad 0,20); el individuo gana si supera por al menos 0,10 y tiene
  mayor nitidez normalizada. Conserva las detecciones contenidas en la
  envolvente relacionada. Esta regla falla en un caso F1 real.
- `.venv/bin/python -m pytest --version` falla: `.venv` fue creado con Python
  3.12, pero `/usr/bin/python3` ahora es 3.14 y no encuentra pytest. No se
  modificó esa instalación preexistente de 6,1 GiB. Alternativa local:
  imagen `mondin0/autocrop:latest` ID `fc0f1e56a5bf`, sin red, Python 3.12.16,
  repositorio montado solo lectura y paquetes de
  `.venv/lib/python3.12/site-packages` en `PYTHONPATH`.
- En esa alternativa, `python -m pytest -p no:cacheprovider
  tests/test_v214_action.py tests/test_target_selection.py
  tests/test_processor_selection.py`: **80 passed**. Suite completa con
  `python -m pytest -p no:cacheprovider`: **618 passed, 4 skipped,
  2 failed, 19 errors**; los dos fallos son por ausencia del ejecutable
  `docker` dentro del contenedor y los errores por ausencia de Chromium dentro
  del contenedor. No son resultados verdes ni reemplazan la ejecución
  requerida desde `.venv`. `python -m pip check` en esa alternativa: sin
  requisitos rotos. `git diff --check`: limpio.
- Inspección local con `yolo11n.pt`, CPU, 640, confianza personas 0,25,
  red deshabilitada: `DSC02550.jpg` pasa de banco a jugador completo
  (0,04 s en segunda inferencia); `DSC02689.jpg` mantiene tribuna y corta al
  jugador (1,53 s primera inferencia, incluye inicialización). Fotos resultantes
  en `~/Desktop/evaluacion-autocrop/v214-parcial/`; comparación anterior en
  `detalle-DSC02550.jpg` y `detalle-DSC02689.jpg`. En `DSC02689` la persona
  tiene score 0,70 y un espectador de la formación 0,78: la nitidez del fondo
  hace fallar la regla. F1 **incumplido**.
- Se inspeccionaron las cuatro comparativas previas de pelota: muestran al
  menos una pelota parcial o fuera del recorte anterior, y las uniones
  manuales preservan la pelota; no son resultados del algoritmo propuesto ni
  demuestran F2/F3. No se hicieron la comparación nueva de 130 imágenes,
  evaluación de reserva ni controles V2-12; F4/F5/T3/T4 pendientes.
- No se ejecutó flujo web nuevo de subida/avance/descarga: no existe entrega
  candidata que cumpla F1 o política de pelota y el contenedor de pruebas
  carece de Chromium. La prueba previa en `pruebas-tecnicas.md` corresponde
  a la versión anterior y no acredita T5 de esta entrega.
- ZIP original montado solo lectura: SHA-256 antes y después
  `096462803b96502cf1838d99a9628904d704909e3b832f82ed857a6163cb8202`.
  Inferencia y tests usaron contenedores `docker run --rm --network none`;
  se eliminaron solo scripts y copias temporales propios. Los seis
  contenedores preexistentes y tres volúmenes tienen los mismos IDs/nombres
  antes y después. No se creó ni alteró ningún navegador Playwright ni se
  enviaron fotos a la nube. No hubo commit ni push.

### Segunda entrega: correcciones R1–R3

**R1 — selección y regresiones.** Antes de corregir, se añadió
`test_larger_player_wins_over_sharper_distant_row`; falló funcionalmente con
`group`. Se agregó a la propuesta una alternativa para una persona separada
por debajo de la envolvente del grupo: su área debe ser al menos 1,7 veces la
del mayor integrante y su nitidez al menos la mitad de la del integrante con
mejor puntuación. La alternativa anterior exige además que el candidato no
sea menor que el mayor integrante. Son heurísticas, no reconocimiento de
intención. Esto es importante: una primera comparación real mostró una
regresión en `DSC02411.jpg` (un espectador nítido desplazó a los jugadores).
Se añadió primero `test_small_sharp_spectator_does_not_replace_larger_formation`,
falló y se corrigió con esa restricción; la comparación posterior vuelve a
conservar a los jugadores. En F1, `DSC02550` y `DSC02689` muestran al jugador
completo, pero en la última se pierde la pelota y sigue requiriendo
corrección. Fotos y comparación en `~/Desktop/evaluacion-autocrop/v214-ronda2/`.

**R2 — investigación de pelota y bloqueo persistente.** Se etiquetaron
visualmente 24 imágenes de desarrollo local: las primeras 12 con detección y
las primeras 12 sin ella del JSON histórico, excluidos los bloques reservados.
Hojas y registro por foto en `v214-ronda2/{detectadas-1,detectadas-2,
sin-detectar-1,sin-detectar-2,detalle-detecciones}.jpg` y
`v214-ronda2/etiquetas-pelota.csv`. Con `yolo11n.pt`, CPU, tamaño 640,
clase 32 y umbral 0,15 de la prueba anterior se identifican 11 cajas de
pelota verdaderas y 3 falsas: pie en `DSC03003` (0,186), pierna en
`DSC02820` (0,390) y mancha en `DSC02517` (0,475). Las otras 12 imágenes
sin detección no muestran pelota evidente en las hojas reducidas; esto no
descarta una pelota pequeña u oculta. La muestra fue seleccionada según
predicción, pertenece a un único partido y no permite estimar precisión o
sensibilidad poblacional. Se observan verdaderas en 0,559 y 0,631: elevar el
umbral a 0,5 eliminaría esos tres falsos concretos, pero no demuestra que
filtre otros falsos ni que preserve todas las pelotas verdaderas.

La asociación tampoco se resuelve solo con confianza ni distancia:
`DSC02103` contiene una pelota en vuelo alejada de quien patea;
`DSC02029` muestra la pelota próxima a otro jugador tras la patada del
arquero. Se consideraron cercanía, confianza y revisión de dudas, pero no se
identificó con este corpus una frontera que separe con evidencia suficiente
pelota falsa/ajena de pelota lejana de F2, ni ejemplos confiables de pelota
verdadera pero ajena al protagonista con los que probarla. Tratar toda
pelota lejana como irrelevante incumpliría F2; unirlas todas incumpliría F3;
mandar toda pelota lejana a revisión no satisface F2. Por la cláusula de
detención se mantiene sin implementar esa parte, en vez de atribuir
seguridad a un umbral arbitrario. Se necesitan negativos de asociación,
etiquetas independientes y validación con secuencias diversas. F2/F3 y los
tests técnicos específicos de pelota siguen pendientes.

**R3 — validaciones.** Se instaló en el espacio de usuario Python 3.12.15
mediante `uv python install 3.12`; `.venv/bin/python3` se redirigió a ese
intérprete, preservando el enlace anterior `/usr/bin/python3` como
`.venv/bin/python3.v214-original`. No se recreó ni borró `.venv`, ni se
reinstalaron sus dependencias. `.venv/bin/python -m pytest -p no:cacheprovider
tests/test_v214_action.py tests/test_target_selection.py
tests/test_processor_selection.py`: **82 passed**; tras la corrección final,
`.venv/bin/python -m pytest -p no:cacheprovider`: **644 passed, 1 skipped,
1 warning**; `.venv/bin/python -m pip check`: sin requisitos rotos;
`git diff --check`: limpio.

Se procesaron las 130 fotos exactas de `muestra.json` con la versión modificada
en un contenedor efímero sin red, `yolo11n.pt`, confianza personas 0,25,
CPU, 640 y margen 0,15: 15,4 s total en la ejecución registrada. Se comparó
la salida JPEG generada con el ZIP histórico: 128 bytes idénticos y solo
`DSC02689` y `DSC02550` distintos. `v214-ronda2/resultados.json` registra
por foto selección, recorte, tiempo e igualdad; trece hojas muestran
original/anterior/nuevo. `comparacion-clasificada.csv` reaprovecha las
clasificaciones visuales previas para las 128 salidas idénticas y anota las
dos nuevas. Resultado **a escala de miniatura**, no aprobación fotográfica:
antes 84 sin defecto evidente, 14 posibles problemas, 30 originales para
revisión y 2 fallos graves aparentes; después 85, 15, 30 y 0,
respectivamente. La pelota omitida en `DSC02689` explica su pase de grave a
posible problema, no a aceptable. La identidad de bytes demuestra igualdad
de archivos, no calidad. Las 130 imágenes no fueron evaluadas de nuevo en
detalle por el fotógrafo.

La reserva predefinida no fue demostrada independiente: EXIF `DateTime` de
ejemplo cambia aproximadamente por orden de archivo durante minutos
(`DSC02204` 18:58:26, `DSC02301` 18:58:50, `DSC02426` 18:59:20);
no demuestra separación de jugadas ni proporciona captura original fiable.
Ya había sido inspeccionada en miniaturas, por lo que no es una reserva
ciega. La corrección tras hallar `DSC02411` se hizo sobre desarrollo, pero
no se afirma aceptación T3/T4. Las fotos de control V2-12 `DSC06443`,
`DSC06460` y `DSC06461` no están en `Archivo.zip` ni se encontraron en
`Desktop/fotos`, `Desktop/evaluacion-autocrop` o el repositorio; persiste
la comprobación visual de formaciones auténticas. Los controles sintéticos
de formación pasan.

No se repitió Playwright/Docker de subida y descarga: la pelota sigue sin
implementación y por tanto no existe candidata completa de la etapa; la
suite local sí ejecutó sus pruebas de navegador. T5 integrado queda
pendiente. El ZIP original conserva SHA-256
`096462803b96502cf1838d99a9628904d704909e3b832f82ed857a6163cb8202`;
los seis contenedores y tres volúmenes anteriores conservan IDs/nombres.
Los contenedores propios usaron `--rm --network none`, no se modificaron
recursos Playwright, y se quitaron los scripts temporales propios. Una
prueba fallida por un error tipográfico en el nombre del ZIP creó un
directorio vacío con ese nombre mediante `docker -v`; se identificó y
eliminó únicamente ese directorio propio. Sin envío de fotos a nube,
commits ni push.

### Tercera entrega — segundo ciclo de correcciones

**R3: flujo integrado de la versión parcial, no aprobación de pelota.** Se
usó Compose aislado `v214checkb2`, imagen local existente
`mondin0/autocrop:latest` (`fc0f1e56a5bf`) y servicios propios Redis y RustFS,
con volúmenes propios y red Docker `internal: true`. Código `app/` y
`frontend/` del checkout montados en solo lectura, sin reconstruir imagen;
el worker confirmó SHA-256 de `subject.py`
`bd6bd7ad70c7fe5d70ffc2ec16922a343324f73e0825a2a4a8f38f05cee71dec`
y de `yolo11n.pt`
`0ebbc80d4a7680d14987a577cd21342b65ecfd94632bd9a8da63ae6417644ee1`.
El primer intento de Playwright a `127.0.0.1:18754` falló con
`ERR_CONNECTION_REFUSED`: el puerto publicado no quedó accesible en esa red
interna. Se accedió después desde el host a la IP privada del frontend
`172.20.0.6:8080`; el navegador bloqueó rutas ajenas a esa dirección.

Con Playwright de `.venv`, se seleccionó y subió `Archivo.zip` real, se
observaron 149 respuestas de estado incluyendo `processing` con avance
positivo y se descargó desde el enlace de la interfaz. Resultado en 205,23 s:
`completed`, **1254/1254**, 1028 guardadas, 226 revisión; sin error visible
ni excepciones de página. El ZIP descargado de 398.157.425 bytes tiene 1255
entradas únicas, exactamente los 1254 nombres originales más `reporte.html`;
`ZipFile.testzip()` sin errores. Los 226 archivos coincidentes con el original
por tamaño y CRC se confirmaron **uno a uno mediante SHA-256** idénticos a su
entrada y sus nombres figuran en el reporte. Los recortes web de
`DSC02689`, `DSC02550` y `DSC02411` coinciden byte a byte con los calculados
por la versión parcial en la comparación local. No se interpreta
`saved` como calidad. Captura, muestras de progreso y verificación en
`v214-ronda2/web-parcial-completado.png` y `web-parcial-resultado.json`;
se guardaron también `browser.py` y el `compose.yaml` temporal como evidencia
de reproducción, sujetos a cambiar IP y rutas locales.

En el lote completo, 30 fotos difieren del ZIP histórico por CRC o tamaño,
no solo las dos diferencias dentro de la muestra de 130. Los nombres y hojas
original/anterior/nuevo están en `v214-ronda2/zip-real-diferencias.txt` y
`zip-real-diferencias-{1,2,3}.jpg`. La inspección en miniatura muestra
numerosos cambios de tribuna a jugador; por ejemplo, `DSC02203` cambia un
encuadre colectivo a otro más cerrado y debe ser evaluado por el fotógrafo
como posible pérdida de contexto. No se afirma ausencia de regresiones ni
aceptación de calidad del lote completo.

**R1: controles visuales disponibles.** `DSC06443`, `DSC06444`, `DSC06460`
y `DSC06461` no aparecen en `Archivo.zip`; `/tmp/v212`, fuente histórica de
la validación V2-12, ya no existe. Se buscaron esos nombres y ZIPs en las
carpetas de fotos/evaluación y repositorio, y en Desktop, Downloads,
Documents y Pictures sin encontrar el corpus anterior. Se inspeccionaron
original y salida idéntica anterior/nueva de tres grupos disponibles en
`v214-ronda2/controles-grupos-disponibles.jpg`: `DSC02563` conserva los
cinco suplentes centrales del banco; `DSC02725` conserva el núcleo de
jugadores pero corta a una persona lateral; `DSC02204` conserva varias
personas de la jugada, pero corta la parte superior del jugador que salta
y excluye la pelota. Son grupos de juego/banco, **no** sustituyen las
formaciones posadas V2-12 y no demuestran F4/T4; los dos últimos problemas
ya estaban en la salida anterior idéntica. También se examinaron las primeras
20 fotos del ZIP en `exploracion-inicio-lote.jpg`, sin hallar una formación
posada de equipo.

**Reserva: corrección de evidencia previa y opciones.** La afirmación previa
de que el EXIF no permitía captura era incompleta: se había leído el
`DateTime` principal (exportación Lightroom), pero el IFD EXIF anidado sí
contiene `DateTimeOriginal` y `SubsecTimeOriginal`. Los 130 archivos de la
muestra tienen ambos tiempos disponibles. Sin cambiar la reserva fijada,
se calcularon las distancias al desarrollo de la muestra: 34 reservadas,
ninguna a menos de 18,195 s de la foto de desarrollo más cercana, dos a
menos de 30 s y cuatro a menos de 60 s. Detalles por imagen en
`v214-ronda2/reserva-exif-original.json`. Es una comprobación temporal,
no prueba de jugadas independientes ni ceguera: las miniaturas ya fueron
inspeccionadas. Sobre los 1254 JPEG, se identificaron 95 archivos fuera de
las 130 fotos muestreadas y las primeras 20 exploradas que distan más de
120 s de esas fotos según EXIF; listado en `opciones-no-reservadas.json`.
Son solo candidatos para una posible reserva futura: faltaría comprobar
historial de visualización y secuencias, fijar protocolo y etiquetas antes
de inspeccionarlos, y preferir otro evento/corpus independiente. No se
cambió ni se declaró válida la reserva predefinida.

**Limpieza y pendientes.** Tras la prueba se eliminaron únicamente los cinco
contenedores, red interna y dos volúmenes del proyecto `v214checkb2`, y el
ZIP descargado y scripts temporales propios. Contenedores, volúmenes, redes
e imágenes preexistentes coinciden con los inventarios de antes; procesos
Playwright previos siguen presentes y no quedó Chromium de la prueba. El
ZIP original conserva SHA-256
`096462803b96502cf1838d99a9628904d704909e3b832f82ed857a6163cb8202`.
No se cambió código ni contrato, no se envió ninguna foto a nube y no hubo
commit ni push. T5 se verificó para la **versión parcial**, no para una
solución completa: pelota, F2/F3, la validación de formaciones originales y
la reserva independiente siguen pendientes.

### Entrega con dirección conservadora revisada

El director comunica que, tras la consulta obligatoria, el usuario aprobó la
dirección general: fotos de deportes generales, revisión con original y
reporte ante dudas identificables, sin otro modelo ni promesa de encontrar
todos los errores. Corrección R5: no aprobó expresamente el umbral técnico
ni la sustitución de todos los criterios anteriores. El plan conserva esos
criterios y precisa que el nuevo umbral es propuesta técnica. No se intenta
asociar pelotas.

Se examinaron las tres hojas de las 30 salidas cambiadas de la tercera entrega.
La mayoría mejora la elección frente a tribunas, pero hay cortes parciales de
personas y `DSC02203` pierde contexto. Se eligió una única comprobación general
posterior a la geometría: intersección parcial estricta de una caja de persona
de área >= 15% del área de la caja seleccionada. No detecta personas ausentes
de YOLO, cajas completamente fuera, objetos ni errores de intención, y puede
enviar a revisión por público irrelevante. En grupos el denominador es la
envolvente seleccionada. El umbral no está calibrado en un corpus diverso.

- Tests primero: `.venv/bin/python -m pytest -q -p no:cacheprovider
  tests/test_v214_action.py` dio **3 fallos funcionales y 8 aprobados**:
  faltaban las revisiones parcial/límite y ZIP. Después: **11 aprobados**.
  Los casos cubren umbral inclusivo, inferior, contenido, contacto,
  exclusión, ratio explícito, original y reporte; el ZIP usa selección real
  sintética, sin mock de selección. Los tests previos de grupos permanecen.
- `app/processor.py` envía `partial_person` por el flujo existente;
  `app/archive.py` describe el motivo en el reporte; se amplió
  `tests/test_v214_action.py`. Se preservó la implementación parcial previa
  de `app/subject.py`. Suite final `.venv/bin/python -m pytest -p
  no:cacheprovider`: **651 passed, 1 skipped, 1 warning**; `pip check` sin
  requisitos rotos. No se agregó dependencia.
- Playwright real con Compose propio `v214conservador`, red `internal`,
  imágenes locales sin pull, código y frontend montados solo lectura:
  subida de ZIP con las 30 fotos cambiadas, avance positivo observado,
  descarga y ZIP íntegro de **31 entradas únicas**, **30/30**, 15 guardadas
  y 15 revisión, sin errores de página. Los 15 renglones `partial_person`
  tienen SHA-256 idéntico al original de entrada. El navegador solo permitió
  la IP privada del frontend. Son las mismas 30 fotos seleccionadas por haber
  cambiado en la entrega anterior, no una muestra aleatoria ni independiente.
- Inspección de miniaturas de las 30 salidas anteriores y nuevas: **15/30
  (50%)** se derivaron a revisión. Como estimación subjetiva y no fotográfica,
  al menos **7/15 revisiones (47%)** parecen potencialmente innecesarias
  porque el recorte anterior conservaba al protagonista y solo cortaba
  personas secundarias o de fondo: `DSC02017`, `DSC02305`, `DSC02424`,
  `DSC02586`, `DSC02605`, `DSC02611`, `DSC02627`. No se califican las otras
  ocho como necesariamente justificadas. Entre los 15 recortes que siguen
  guardándose queda al menos **1/15 (6,7%)** con problema aparente:
  `DSC02689` excluye la pelota visible; es una cota observada, no una tasa
  exhaustiva de errores ni una estimación para otros eventos. `DSC02203`
  ahora queda en revisión, pero no se afirma que su encuadre anterior fuera
  objetivamente incorrecto. No hay comparación cuantitativa independiente
  de errores antes/después ni clasificación profesional: pendiente para el
  director y fotógrafo.
- Un primer intento local con script ejecutado desde `/work` informó 30
  guardadas: **inválido**, cargó el paquete instalado de la imagen en lugar
  del checkout montado. No se usa para evaluar la solución. La prueba web
  anterior ejecuta el worker desde `/app` con `app/` montado.
- `Archivo.zip` conserva SHA-256
  `096462803b96502cf1838d99a9628904d704909e3b832f82ed857a6163cb8202`.
  Se eliminaron contenedores, red y dos volúmenes propios de Compose; ningún
  servicio previo fue detenido. No hubo nube, commit ni push.

### Respuesta a R4/R5: 25 pares del usuario

La ruta informada ya no estaba en Desktop; se encontró la misma carpeta en
`~/.local/share/Trash/files/Revision_inconclusos_no_implica_cruce_20261115_222554_4f19157b`
(su `.trashinfo` confirma la ruta original). Se leyó sin restaurar ni modificar.
El usuario identificó estas 25 fotos como problemáticas; el `INDICE.md`
describe su selección automática como *inconclusa*, no como prueba de cruces.
No se infiere que las 25 estén mal ni que representen el lote.

Se ejecutó la versión actual con el detector local `yolo11n.pt`, confianza
0,25, CPU, ratio automático y margen 0,15, sobre los 25 originales; se
compararon visualmente original, `salida/` histórica y salida actual. Se
repitió con `docker run --rm --network none`, `PYTHONPATH=/app`, checkout
montado solo lectura: resultados SHA-256 iguales a la primera ejecución
local para las 25. Esa primera ejecución local no tenía aislamiento de red;
no se enviaron fotos intencionalmente a ningún servicio externo. El reporte
de cada caso sigue el estado real de `process_image`; para los 10 en revisión
el SHA-256 de la copia coincide con su original, y el flujo ZIP/report ya
está cubierto por el test de integración. Las observaciones visuales son
descriptivas y no reemplazan el juicio del fotógrafo.

| Foto | Salida actual | Comparación con salida histórica |
|---|---|---|
| DSC01921 | guardada, distinta | Antes cortaba a un jugador en primer plano; ahora lo muestra entero. |
| DSC01927 | guardada, idéntica | Jugador y pelota visibles; no se infiere defecto solo por la selección. |
| DSC01964 | guardada, idéntica | El recorte muestra dos pelotas y un fragmento de persona; la persona visible del centro del original queda fuera. Posible selección de fondo que sigue escapando. |
| DSC02048 | revisión `partial_person` | Antes mostraba un espectador tras la red y omitía la jugada; ahora conserva el original. |
| DSC02156 | guardada, idéntica | Jugador sentado visible; pelota visible en original queda fuera. Si era importante, el problema persiste. |
| DSC02177 | guardada, distinta | Antes encuadraba espectadores desenfocados; ahora muestra jugadores y pelota. |
| DSC02188 | revisión `partial_person` | Antes mostraba al arquero con pelota; ahora conserva la escena completa. No se afirma que la revisión fuera necesaria. |
| DSC02214 | guardada, idéntica | Arquero visible; pelota en vuelo aparece parcialmente cortada en borde superior izquierdo. |
| DSC02257 | guardada, idéntica | Jugador y pelota visibles; no se concluye defecto. |
| DSC02265 | revisión `partial_person` | Antes mostraba un jugador aislado; ahora conserva la escena completa. |
| DSC02341 | guardada, idéntica | Jugador visible; pelota del original queda fuera. Relevancia fotográfica no determinada. |
| DSC02375 | guardada, idéntica | Muestra al jugador sin camiseta; sin juicio sobre intención. |
| DSC02391 | guardada, distinta | Antes mostraba público desenfocado; ahora muestra al jugador completo. |
| DSC02392 | guardada, distinta | Antes mostraba público desenfocado; ahora muestra al jugador completo. |
| DSC02416 | revisión `partial_person` | Antes mostraba jugador agachado y pelota; ahora conserva original. Necesidad de revisión no determinada. |
| DSC02424 | revisión `partial_person` | Antes mostraba espectadores y excluía al jugador; ahora conserva original. |
| DSC02491 | revisión `partial_person` | Antes mostraba jugador agachado; ahora conserva escena completa. Necesidad de revisión no determinada. |
| DSC02493 | revisión `partial_person` | Antes mostraba jugador de espaldas; ahora conserva escena completa. Necesidad de revisión no determinada. |
| DSC02499 | revisión `partial_person` | Antes mostraba jugadores rojos y parte de la pelota; ahora conserva escena completa. |
| DSC02574 | guardada, idéntica | Arquero visible; sin juicio sobre intención. |
| DSC02598 | guardada, idéntica | Arquero visible; pelota en el extremo derecho aparece cortada. |
| DSC02606 | revisión `partial_person` | Antes mostraba jugador y pelota, con otras personas cortadas; ahora conserva original. |
| DSC02699 | guardada, distinta | Antes priorizaba fondo y fragmento de jugador; ahora muestra jugador. |
| DSC02795 | guardada, idéntica | Jugador y pelota visibles; no se concluye defecto. |
| DSC02859 | revisión `partial_person` | Antes priorizaba espectadores y cortaba jugadores; ahora conserva original. |

Resumen de **25/25**, no representativos: 10/25 revisión (40%, todas con
`partial_person`), 15/25 guardadas (60%); de estas, 10 son idénticas a la
histórica y 5 distintas. En 1/15 guardadas (`DSC01964`) se observa una
selección de fondo con persona central fuera; en 2/15 (`DSC02214`, `DSC02598`)
la pelota aparece parcialmente cortada y en otras 2 (`DSC02156`, `DSC02341`)
queda fuera; no se deduce automáticamente que cada encuadre sea inaceptable.
No se dispone de etiquetas independientes para contar errores de manera
exhaustiva ni para cuantificar una mejora global.

**Señal adicional bloqueada:** revisar toda persona detectada completamente
fuera del recorte también marcaría espectadores, rivales o participantes
irrelevantes; esta muestra de un solo partido no permite separar intención
de fondo ni medir falsos positivos en eventos variados. La presencia de pelota
sin asociación ya tiene el bloqueo documentado. No se añadió un umbral nuevo,
ni se afirma reducción fiable: hace falta evidencia diversa y etiquetada, o
aceptar explícitamente un costo de revisión más amplio. No se cambiaron
código ni tests en esta ronda; R5 se corrigió en plan y en el párrafo anterior.
Validación tras los cambios: `.venv/bin/python -m pytest -p no:cacheprovider
tests/test_v214_action.py tests/test_processor_selection.py tests/test_archive.py`
**49 passed, 1 skipped**; `git diff --check` limpio. El hash local de pesos
es `0ebbc80d4a7680d14987a577cd21342b65ecfd94632bd9a8da63ae6417644ee1`.
El contenedor de inferencia fue efímero (`--rm`); los seis contenedores y
tres volúmenes existentes siguen con sus IDs/nombres previos.

## Revisión

### Cierre del director — alcance parcial aprobado

El usuario aprobó expresamente cerrar la etapa con la solución parcial y sus
limitaciones, sin desplegar ni subir cambios. Se aceptan los criterios
conservadores de la versión revisada, no se declaran cumplidos los criterios
históricos de pelota, reserva independiente o formaciones posadas.

La revisión comprobó los tests focales (11 aprobados) y el diff; la suite
completa y Playwright/Docker figuran en la evidencia de implementación.
Las 25 imágenes señaladas se evaluaron individualmente: 10 pasaron a revisión
y una salida guardada mantiene posible selección de fondo. La regla no detecta
personas enteramente fuera ni pelota, puede producir avisos innecesarios y no
demuestra una reducción global de errores. No se realizó evaluación
independiente diversa ni actualización de los servicios existentes.

### Revisión de los 25 casos señalados

- R4: evaluados los 25 casos y documentados individualmente; 10 pasan a revisión y `DSC01964` sigue guardándose con posible selección de fondo. La evidencia no demuestra una reducción global de errores ni cubre otros deportes.
- R5: el plan distingue ahora la dirección aprobada de la política técnica propuesta. La sustitución detallada de criterios previos requiere aprobación expresa; la etapa permanece en revisión.

### Revisión de la dirección conservadora

- **R4 — objetivo de reducir errores / `app/processor.py:168`:** la señal solo identifica cajas atravesadas, no protagonistas enteramente excluidos ni selecciones incorrectas del fondo. La muestra de 30 seleccionada por cambios no demuestra reducción de errores frente al resultado anterior y no incorpora los 25 pares que el usuario vio como problemáticos. Evaluar esos ejemplos frente a la línea de base y determinar qué errores se envían al reporte y cuáles siguen escapando; no afirmar reducción sin esa evidencia. Si no existe señal general útil, documentar el límite en vez de inventarla.
- **R5 — contrato:** el usuario aprobó la dirección general conservadora, no un umbral concreto del 15% ni la sustitución detallada de todos los criterios anteriores. Distinguir aprobación de dirección de decisiones técnicas propuestas; no presentar el contrato detallado como aprobado explícitamente.
- Verificación independiente: `.venv/bin/python -m pytest -q -p no:cacheprovider tests/test_v214_action.py` pasó 11 casos; `git diff --check` limpio.

### Primera revisión del director

- **R1 — F1, `app/subject.py`:** la regla basada en nitidez deja `DSC02689.jpg` seleccionando la tribuna y corta al jugador. Agregar regresión representativa antes de corregir; verificar visualmente ambos casos obligatorios y formaciones reales.
- **R2 — F2/F3/T1/T6, `app/detector.py` y procesamiento:** no se detecta ni asocia pelota; la entrega no resuelve el segundo problema. Etiquetar localmente ejemplos positivos y negativos del material disponible y evaluar si permiten una política segura; documentar bloqueo si no es posible, sin inventar garantías.
- **R3 — F4/F5/T2–T5:** faltan suite completa válida, comparación visual y reserva verificable, controles y flujo web de la versión modificada. Completar las verificaciones viables y registrar resultados o impedimentos concretos; la ejecución anterior no valida esta entrega.

### Segunda revisión del director

- **R1:** los dos casos reales informados mejoran y se agregó regresión sintética; la conservación de formaciones reales sigue sin verificarse (F4/T4).
- **R2:** la investigación agrega negativos de detección, pero no valida asociación ni implementa pelota (F2/F3/T1). Se respeta la cláusula de detener esa parte ante evidencia insuficiente; no se aprueba una regla arbitraria.
- **R3:** la suite de `.venv` y la comparación de 130 fotos están registradas. Siguen pendientes la reserva independiente y los controles reales (T3/T4), y no hay impedimento técnico demostrado para probar por Playwright el flujo integrado de la versión parcial, identificándolo como tal (T5).

### Revisión tras el segundo ciclo de correcciones

- El flujo web integrado del ZIP completo se verificó para la versión parcial, no para una solución de pelota. La comparación de 30 salidas cambiadas identifica `DSC02203.jpg` como posible pérdida de contexto pendiente de valoración fotográfica.
- Siguen incumplidos F2/F3 y T1 de pelota: el detector y el procesamiento aún no la incorporan. F4/T4 no están verificados para las formaciones posadas originales; T3 carece de reserva independiente y ciega.
- Se mantiene la etapa **en revisión**. Tras dos ciclos de correcciones con criterios obligatorios pendientes, se detienen nuevas delegaciones y se consulta al usuario, conforme a `AGENTS.md`.
