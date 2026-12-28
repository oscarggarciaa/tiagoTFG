# Bitácora del TFG

Registro diario de lo que se hace, qué ficheros se tocan y qué conclusiones se sacan.
La entrada más reciente va arriba.

Plantilla para cada día:

```
## AAAA-MM-DD — Título corto

### Qué se ha hecho
### Ficheros tocados
### Conclusiones
### Pendiente
```

---

## 2026-12-28 (3) — Código de coger: primitiva, skill y pruebas

### Qué se ha hecho
- `detectar.py` estima el tamaño de cada objeto (radio por el ancho de la caja, alto y altura
  de la mesa con la profundidad de las filas de arriba y abajo de la caja) y guarda la última
  detección en `/home/user/exchange/percepcion/ultima_deteccion.json`.
- `comun.enviar_accion` devuelve el resultado de la acción en `datos['resultado']`.
- Nueva primitiva `coger.py N` (caja N de la última detección) y skill `coger` (mueve el robot,
  en la lista blanca; prompt actualizado). Secuencia: volver a detectar y reencontrar la caja,
  escena de MoveIt (losa de mesa, vecinos, objetivo), abrir, probar ángulos (pre-agarre
  plan_only + recta comprobada desde su final), pre-agarre, recta, cerrar suave, comprobar
  dedos, adjuntar y levantar 10 cm; si falla, abre y se retira. Limpia la escena al acabar.
- Sección `manipulacion` en primitivas.yaml (todos los parámetros).
- Tests fuera del repo: `test_coger.py` (lógica pura + preparar sin ROS); 156 pasan; flake8 limpio.

### Conclusiones
- `gripper_grasping_frame` NO está entre las yemas: está 2,2 cm delante de la palma (URDF y STL:
  palma hasta z -0.108 de gripper_link, frame en -0.13, dedos hasta -0.23). Llevarlo al centro
  del objeto hacía que la palma lo empujara. Ahora se deja el centro a radio + 1,5 cm de la palma.
- La comprobación de agarre mira la SUMA de los dedos: son independientes y con el objeto
  descentrado uno llega a su posición y el otro no.
- Gazebo: la base se desliza 2 cm hacia atrás al mover el brazo y la odometría de ruedas no lo
  ve (no hay frame odom sin navegación). Teletransportar el robot con `gz model` rompe la física.
- Gazebo: toda la secuencia funciona (planifica a -15°, llega sin tocar la lata, cierra, detecta
  agarre/no agarre, se retira), pero al apretar la lata sale disparada (contactos ODE, sin plugin
  de agarre). En una prueba la levantó 3 mm antes de salir volando.
- Las esperas de ejecución usan `factor_tiempo` (Gazebo va más lento que el reloj).

### Pendiente
- Agarre físico en Gazebo: probar un plugin de agarre solo para simulación (gazebo_grasp_fix /
  link attacher) o validar directamente en el robot real (con Oscar y la seta a mano).
- En el robot real: comprobar el registro profundidad-RGB antes de fiarse de las medidas.
- Soltar/entregar (place) y quitar el objeto adjunto de la escena al soltarlo.

## 2026-12-28 (2) — Primeros experimentos de agarre con MoveIt (Gazebo)

### Qué se ha hecho
- Exploración de MoveIt en la simulación: `/move_action`, `/execute_trajectory`,
  `/compute_ik`, `/compute_fk`, `/compute_cartesian_path` y `/apply_planning_scene`. Grupo
  `arm_torso` (torso + 7 articulaciones) y enlace de agarre `gripper_grasping_frame` (15 cm por
  delante de `arm_tool_link`; su eje x es la dirección de aproximación).
- Experimentos fuera del repo (`~/exchange/pruebas_primitivas/experimentos_coger/`): barridos de
  IK/FK, orientaciones y ángulos de aproximación, y una secuencia de agarre lateral completa.

### Conclusiones
- **Orientación**: pinza horizontal con cuaternio identidad (respecto a la base) = dedos que se
  abren de lado a lado (eje y), lo correcto para objetos de pie.
- **Alcance**: el brazo está montado a la derecha; apuntando exactamente al frente (yaw 0) casi
  nunca sale plan. Como un cilindro es simétrico, se prueban varios yaw (0, ±15, ±30...); en las
  pruebas funcionó +15° o -15°.
- **Objetos bajos** (cubo de 6 cm): de lado la palma choca con la mesa; desde arriba o inclinado
  el brazo no llega lo bastante abajo. Se dejan para más adelante. Los objetos altos (latas,
  botes) sí se pueden coger de lado.
- **Comprobar antes de mover**: planificar el pre-agarre sin ejecutarlo, calcular la recta de
  aproximación desde la postura final de ese plan y ejecutar solo si sale al 100 %. Y ejecutar
  ESA recta ya comprobada: recalcularla desde la postura real puede fallar (38 %) por milésimas
  de radián.
- **Gazebo**: si la pinza toca o aprieta un objeto con fuerza, el motor de física lo dispara
  (bote de Pringles a 8 m) y puede llegar a colgar la simulación y desplazar la base. Cerrar
  hasta el diámetro menos 1 cm, no hasta 0. El bote de Pringles (8 cm en una pinza de 9 cm) es
  demasiado justo; la lata de Bifrutas (5 cm) es buen objetivo.
- **Secuencia final sin tirar nada** (pre-agarre → recta al 10 % → cierre suave → subir 10 cm),
  pero NO cogió la lata: un intento anterior la había movido 4-5 cm y se usó la detección vieja.
  Hay que detectar justo antes de coger.
- **Comprobar el agarre**: si los dedos llegan a la posición ordenada, no hay nada entre ellos;
  con objeto se paran en su radio.
- El experimento usaba posiciones del mundo como si fueran de `base_footprint`: error mío.
  Las posiciones deben venir siempre de `detectar` (relativas a la base en ese momento).

### Pendiente
- Primitiva y skill `coger`: detectar justo antes, escena (mesa + objetos), varios yaw,
  pre-agarre y recta comprobados, cierre suave, comprobar dedos, subir, postura de transporte.
  Abortar en el primer fallo. Al 10 % de velocidad.
- Estimar la mesa (altura, borde) y el tamaño del objeto a partir de la percepción, en lugar
  de valores fijos.
- `dejar` (place) y una postura de transporte segura con el objeto.

---

## 2026-12-28 — Percepción: detectar objetos y situarlos en 3D

### Qué se ha hecho
- **Primitiva `detectar.py`** (solo lectura): busca objetos por texto en inglés con
  **YOLO-World** (vocabulario abierto, sin dataset propio), mide la distancia con la cámara de
  profundidad (mediana del centro de la caja), calcula el punto 3D con el modelo pinhole y la
  calibración (`camera_info`) y lo pasa con tf2 a `base_footprint` y a `map`. Guarda la imagen
  con las cajas numeradas.
- **Skill `detectar`** para el LLM: no mueve nada; devuelve el texto y la imagen.
- **Instalación** en el contenedor sin tocar el sistema: torch (CPU), ultralytics y CLIP en
  `~/exchange/pylibs_vision`, con `numpy<2` para no romper ROS. `comun.py` añade esa carpeta al
  principio del path antes de que nada importe numpy.
- Telemetría de ultralytics desactivada y carpeta de pesos fija.
- Validación del texto de entrada (inglés, sin caracteres raros ni de control).
- Tests de la lógica pura (texto, filtrado, profundidad, pinhole, transformadas).

### Ficheros tocados
- Nuevo: `src/primitivas/detectar.py`.
- `src/primitivas/comun.py` (rutas extra de Python), `primitivas.yaml` (secciones `python` y
  `percepcion`), `src/skills/skills.py` (skill `detectar`), `src/planificador/planificador.yaml`
  (lista blanca y prompt).
- Fuera del repo: `test_detectar.py` (105 tests pasan en total).

### Conclusiones
- En Gazebo (mundo `objects_on_table`, cabeza a -30°), **las posiciones son fiables**: 2-4 cm de
  error frente a las poses reales (la cámara ve la cara frontal, no el centro).
- **Las etiquetas no**: el objeto más llamativo se queda con la palabra pedida ("red mug" 0,92 o
  "bottle" 0,88 sobre un bote de Pringles) y los nombres concretos ("chips can") no encuentran
  nada. La confianza de YOLO-World mide parecido con el texto, no certeza.
- Diseño resultante: **YOLO localiza y Claude identifica** la caja mirando la imagen numerada.
  Probado con el planificador: Claude situó bien los cuatro objetos y avisó de que las etiquetas
  no eran fiables.
- Con la cabeza recta la mesa queda cortada; -40° corta el fondo; -30° va bien a ~1 m.
- Se necesita NMS agnóstico al pedir varias clases (si no, la misma caja sale dos veces).
- CPU: 0,1-0,2 s por imagen; la primera llamada de cada proceso ~12 s (carga torch y CLIP).

### Pendiente
- Laboratorio: comprobar que la profundidad de la Orbbec está registrada con la RGB; fotos de
  los objetos reales con luz de mañana y tarde; medir aciertos y error de posición; decidir si
  hace falta un dataset propio.
- Retoques: "a X m de la cámara" en la salida; fotos en `~/exchange/fotos`; pista de -30° en
  `mirar`.
- Manipulación (`coger` / `dejar`) con MoveIt.

---

## 2026-12-26 — Skills de cabeza, torso, pinza y posturas; navegación a zonas

### Qué se ha hecho
- **Skills nuevas** para el LLM: `mirar`, `torso`, `pinza`, `postura` e `ir_a`. Todas mueven el
  robot, así que el validador pide confirmación humana antes de cada una. Esquemas estrictos:
  las posturas y las zonas son `enum` que salen del YAML, y la velocidad no se expone al LLM.
  Las descripciones se generan con los límites del YAML.
- Probadas en Gazebo llamando a las skills: `mirar` 30/-20 exacto (pan 200 → `LIMITE`),
  `torso` 0,25, `pinza` cerrar/abrir, `postura` wave → home.
- **Arreglo del error 400** "Invalid signature in thinking block": al cambiar el prompt y las
  herramientas, el razonamiento guardado en la memoria dejaba de ser válido. Ahora se pide a la
  API que descarte esos bloques (`drop_block`, beta `thinking-binding-controls-2026-08-01`) en vez
  de fallar. Comprobado con la memoria real del planificador.
- **Navegación a zonas con nombre** (`ir_a.py`): zonas = poses (x, y, orientación) en el mapa,
  en `src/mapas/zonas_sim.yaml` (7 zonas del mapa `pal_office` de PAL, elegidas con >2 m de
  holgura). `zona_actual.py` imprime la pose actual del robot lista para pegar como zona nueva
  (forma de marcar zonas en el laboratorio: llevar el robot y ejecutarlo).
- **Límite de velocidad en Nav2** sin tocar su configuración: topic `/speed_limit` (0,15 m/s).
  El controlador MPPI escala también el giro (→ 0,3 rad/s). Descubierto que MPPI vuelve a sus
  límites base cada vez que replanifica: publicado una vez se llegaba a 0,77 m/s; cada 0,5 s aún
  se colaban picos de 0,45; republicado en cada vuelta (0,05 s), 0 violaciones.
- **Árbol de comportamiento propio** (`arboles/navegar_sin_giro.xml`): copia del de PAL sin la
  recuperación `Spin`, que giraba 180° a 1,0 rad/s ignorando el límite. Se pasa en cada goal.
- **Llegada y atasco propios**: se da por llegado a 0,5 m del punto y se para si en 45 s no se
  desplaza 10 cm ni gira 10° (medido por desplazamiento, no por acercamiento, para no confundir
  un rodeo con un atasco). Tiempo máximo 600 s.
- Baterías de pruebas de navegación en Gazebo (12 trayectos).
- Windows: desactivada la suspensión para que no se pare la VM con la simulación.

### Ficheros tocados
- Nuevos: `src/primitivas/ir_a.py`, `zona_actual.py`, `arboles/navegar_sin_giro.xml`,
  `src/mapas/zonas_sim.yaml`.
- `src/skills/skills.py` (5 skills nuevas), `src/planificador/planificador.py` y
  `planificador.yaml` (lista blanca, prompt, `drop_block`), `src/primitivas/comun.py` (`vigilar`
  puede devolver un `Resultado`), `primitivas.yaml` (sección `base.navegacion`).
- Fuera del repo: `test_skills.py`, `test_ir_a.py`, `test_planificador.py` (74 tests pasan).

### Conclusiones
- Seguridad: límite de velocidad respetado en los 12 trayectos; Ctrl+C para la base (0,000 m/s);
  con el brazo fuera de home no se mueve; zona desconocida → `LIMITE`; vigilante de odometría y
  detección de atasco funcionan. Cuando falla, falla parado y avisando.
- Llegada en Gazebo: 5 de 12. Bien `centro`, `sala_grande`, `inicio`, `despacho_2`. Fallan
  `despacho_1`, `despacho_3`, `sala_norte` (puertas estrechas). Causas de simulación: zona muerta
  de giro de Gazebo (por debajo de ~0,15 rad/s no gira) y VM saturada (carga 13-18, `/scan` a
  5 Hz → el vigilante de odometría corta). No tiene sentido afinar la navegación a los defectos
  de Gazebo: hay que validarla en el robot real.

### Pendiente
- Probar las skills nuevas conversando con Claude (p. ej. "ve al despacho del medio").
- Robot real: copiar el árbol a `/home/pal/oscar_tfg/` (ruta absoluta), revisar `vx_max`/`wz_max`
  de MPPI, mapa del laboratorio con SLAM y zonas con `zona_actual.py`, primeras navegaciones cortas.
- Pick and place con MoveIt; percepción.

---

## 2026-12-25 (3) — Primer planificador LLM: decir y foto

### Qué se ha hecho
- **Arquitectura en capas**: planificador (Claude) → validador → skills → primitivas. El LLM solo
  ve las skills de la lista blanca; nunca las primitivas.
- `src/skills/skills.py`: skills `decir` (altavoz) y `foto` (cámara; la imagen vuelve a Claude
  para que pueda describirla). Cada skill tiene descripción para el LLM, esquema JSON estricto y
  la marca `mueve_robot`.
- `src/planificador/validador.py`: lista blanca, comprobación del esquema y **confirmación humana**
  para cualquier skill que mueva el robot (ninguna todavía).
- `src/planificador/planificador.py`: consola `tú> ... / robot> ...` con bucle de herramientas
  propio sobre la API de Claude (`claude-opus-5-6`, SDK `anthropic` 2.25).
- **Memoria**: la conversación se guarda entera tras cada orden en `~/exchange/memoria/conversacion.json` y se recupera al arrancar (`--nueva` para empezar de cero). Varias herramientas en una misma respuesta funcionan (se ejecutan en orden y los resultados vuelven juntos).
- `comun.ejecutar(preparar, **args)`: las primitivas se pueden llamar desde código con la misma
  validación y el mismo Ctrl+C seguro que desde la línea de comandos.
- Pruebas: 8 tests nuevos del validador y del bucle con un cliente falso (sin API ni robot), y
  prueba real de las skills en Gazebo (habla y foto 640x480).

### Ficheros tocados
- Nuevos: `src/skills/skills.py`, `src/planificador/planificador.py`, `validador.py`,
  `planificador.yaml`, `.env.example`.
- `src/primitivas/comun.py` (`ejecutar()`, campo `datos` en `Resultado`), `foto.py` (devuelve la ruta).
- `CLAUDE.md`: decisión del SDK de Anthropic y cómo ejecutar el planificador.
- Fuera del repositorio: `~/exchange/pylibs/` (SDK), `~/exchange/pruebas_primitivas/test_planificador.py`.

### Conclusiones
- Tres tipos de memoria: de la sesión (el historial), entre sesiones (guardar el historial) y del mundo (dónde está cada objeto; irá con la percepción). El historial no se puede recortar: el razonamiento del modelo va firmado y ligado a la conversación exacta.
- El validador es la pieza de seguridad: aunque la API ya fuerza el esquema (`strict`), se vuelve
  a comprobar antes de tocar el robot.
- Un bucle propio cuesta pocas líneas y deja claro dónde está cada control.
- El historial de la conversación debe quedar siempre válido: una petición de herramienta sin su
  resultado rompe todas las siguientes.

### Problema encontrado al probar con la clave real
- `[error] sin conexión con la API`, pero la red funcionaba. Causa: el SDK envuelve como
  `APIConnectionError` cualquier fallo HTTP; el real era `TypeError: process() takes no keyword
  arguments` al descomprimir la respuesta con el `brotli` 1.0.9 del sistema. Con una clave falsa
  no salía (el 401 no viene comprimido). Arreglo: `brotli>=1.2` en `~/exchange/pylibs`, y el
  planificador ahora muestra la causa real del error.
- Lección: un mensaje de error "amable" que oculta la causa hace perder tiempo. Mostrar siempre la causa.

- **Prueba de extremo a extremo OK** con `claude-haiku-5-5` (se cambió a Haiku 5.5, el modelo más
  barato; sin fallback del servidor, que Haiku no admite): "di hola en voz alta" -> Claude eligió
  `decir`, el validador lo dejó pasar y el robot simulado habló.

### Pendiente
- Probar `foto` ("¿qué ves?") y la memoria entre sesiones con la API real.
- Siguientes skills: `mirar` y `postura` (con confirmación), luego `navigate_to` con el mapa semántico.
- Voz a texto (micrófono) para no tener que escribir.

---

## 2026-12-25 (2) — Primitivas hasta postura, Ctrl+C seguro y vigilante de odometría

### Qué se ha hecho
- **Nuevas primitivas** (todas probadas en Gazebo): `torso.py`, `mirar.py`, `pinza.py`, `postura.py`
  (lista blanca de posturas), `decir.py` y `foto.py`. **`girar.py` reescrito** con control propio
  por `cmd_vel` + TF `odom→base_footprint` (ya no usa `/spin`).
- **`comun.py` rediseñado**: cada primitiva valida sus argumentos (sin ROS) y devuelve una *orden*
  que sabe ejecutarse (`OrdenAccion`, `OrdenTrayectoria`, `OrdenGirar`, `OrdenFoto`). El cliente de
  acciones, la precondición del brazo y el resultado uniforme están en un solo sitio.
- **Pruebas de seguridad** en Gazebo:
  - **Ctrl+C** a mitad de movimiento: la base, el torso y la cabeza se paran. La postura **no se
    paraba**: cancelar `play_motion2` no detiene la trayectoria ya enviada al controlador. Arreglo:
    fijar los controladores en la posición actual **antes** de cancelar.
  - El Ctrl+C llegaba **6 s tarde** con `play_motion2`: `rclpy.spin_until_future_complete` se
    bloquea en C hasta que llega algún mensaje. Arreglo: esperar con `spin_once` en pasos de 0,05 s.
  - **Odometría congelada**: la cadena del láser de la simulación se cayó a mitad de prueba y
    `avanzar 0.4` recorrió **0,92 m**, porque Nav2 mide la distancia con la odometría. Arreglo: un
    vigilante que comprueba antes y durante el movimiento que el TF `odom→base_footprint` se
    actualiza; si no, para la base (`[ODOMETRIA]`). Probado congelando la odometría a propósito.
- Tests de la lógica pura (14, `pytest`) fuera del repositorio: `~/exchange/pruebas_primitivas/`.
- **Resultados en Gazebo**, medidos con la posición real (`/ground_truth_odom`):

  | Orden | Resultado | Medido |
  |---|---|---|
  | `girar.py 90` / `-90` / `180` | OK | 88,7° / −88,8° / 178,8° (antes, con `/spin`: +25°) |
  | `avanzar.py 0.4` / `retroceder.py 0.2` | OK | 0,436 m / 0,247 m |
  | `torso.py 0.30`, `mirar.py 30 -30`, `pinza.py 0.04` | OK | exactos (0,300 m; 30°/−30°; 2 cm por dedo) |
  | `postura.py` home, offer, prepare_grasp, unfold_arm, wave, head_front | OK | — |
  | `girar.py 30` con el brazo en `offer` | `BRAZO_NO_RECOGIDO`, no se mueve | — |
  | `decir.py "Hola, soy TIAGo"` / `foto.py` | OK | PNG 640x480 + distancia al centro |
  | Ctrl+C en girar / avanzar / postura / torso | `FALLO` (interrumpido), robot parado | — |
  | Odometría congelada en avanzar / girar | `ODOMETRIA`, robot parado | — |

### Ficheros tocados
- Nuevos: `src/primitivas/torso.py`, `mirar.py`, `pinza.py`, `postura.py`, `decir.py`, `foto.py`.
- Reescritos: `src/primitivas/comun.py`, `girar.py`, `primitivas.yaml` (una sección por subsistema).
- Adaptados: `avanzar.py`, `retroceder.py`.
- `CLAUDE.md`: primitivas, diseño de capas para el LLM y avisos de seguridad y de simulación.
- Fuera del repositorio: `~/exchange/pruebas_primitivas/test_primitivas.py`.

### Conclusiones
- **El LLM no debe llamar a las primitivas.** Encima van las skills (`navigate_to`, `look_at`,
  `pick`, `say`…) y un validador con lista blanca. Las primitivas son herramientas internas.
- **Cancelar un goal no siempre para el robot.** Hay que comprobarlo servidor a servidor: Nav2 y los
  controladores sí; `play_motion2` no.
- **Un sensor congelado es tan peligroso como uno ciego.** Cualquier movimiento que dependa de
  la odometría debe vigilar que esta sigue viva.
- La simulación tiene sus propios defectos (zona muerta al girar, VM saturada, cadena del láser
  frágil): no hay que confundirlos con fallos del código, pero tampoco ignorarlos, porque destapan
  casos que también pueden pasar en el robot real.
- Probar los caminos de error (Ctrl+C, sensores caídos, órdenes inválidas) es tan importante como
  probar que el robot se mueve.

### Pendiente
- Probar en el robot real, en este orden y con Oscar junto a la seta: `decir`, `foto`, `mirar`,
  `torso`, `pinza`, `postura home`; después la base con distancias cortas.
- En el robot real: comprobar los idiomas del TTS (`es_ES`) y que existe el TF `odom→base_footprint`.
- Commit y push.
- Siguiente capa: skills + validador + primer prototipo del planificador LLM (tool calling).

---

## 2026-12-25 — Primitivas de la base y arreglo de Nav2 en simulación

### Qué se ha hecho
- **Estructura del código.** Primero se renombraron los paquetes ROS 2 quitando el prefijo `tfg_`
  (`perception` se cambió a `percepcion` porque choca con el metapaquete de ROS Humble). Después se
  decidió **quitar todo el empaquetado** (`package.xml`, `setup.py`, `CMakeLists.txt`, `__init__.py`)
  y dejar solo scripts sueltos en `src/primitivas/`, ejecutables con `python3` dentro del contenedor.
- **Primitivas de la base móvil**: `avanzar`, `retroceder` y `girar`, sobre los behaviors de Nav2
  (`/drive_on_heading`, `/backup`, `/spin`), que comprueban colisiones con el costmap.
  - Seguridad en el código: las distancias y los ángulos fuera de límites se **rechazan**; las
    velocidades por encima del máximo se **recortan**. La validación ocurre antes de arrancar ROS.
  - Precondición: la base solo se mueve si el brazo está en `home`.
  - Límites y nombres de acciones en `primitivas.yaml` (nada en el código).
  - Se escribieron primero 21 tests de la lógica de límites (TDD); quedaron fuera al simplificar
    (están en la copia de seguridad).
- **Arreglo de la simulación con Nav2** (`navigation:=True`), que rechazaba todos los goals. Causa en cadena:
  1. El filtro de huella del láser de PAL fallaba en Gazebo (*"We need an index channel..."*), así que `/scan` estaba vacío.
  2. Sin `/scan`, la odometría por láser de PAL no publicaba el frame `odom`.
  3. Sin `odom`, el `controller_server` no se configuraba, el `behavior_server` quedaba inactivo y Nav2 rechazaba los goals.
  - Primer arreglo (**parche de síntoma**): un override de PAL que sustituía el filtro por uno neutro. Nav2 arrancó, pero después abortaba con *"Collision Ahead"*.
  - **Causa raíz**: los láseres simulados son `gpu_ray` (Gazebo los calcula con la GPU) y la GPU virtual de VMware no los renderiza, así que **todas las lecturas eran infinito**. El láser estaba ciego, el filtro fallaba con la nube vacía y el costmap tenía obstáculos fantasma.
  - **Arreglo definitivo** (solo en el contenedor): `gpu_ray` → `ray` (calculado por CPU) en los modelos de láser de PAL. Con eso el filtro original de PAL funciona y el override sobra (desactivado).
- Otros dos problemas encontrados durante la depuración:
  - Al parar la simulación con `pkill` quedaban procesos huérfanos (Gazebo, Nav2) y el siguiente Gazebo moría. Se para con `docker restart`.
  - Un error tipográfico en `primitivas.yaml` (`arm_7_joi  nt`) hacía que la comprobación del brazo no se cumpliera nunca (`[SIN_ESTADO]`). Ante la duda, la primitiva no movió la base, como debía.
- **Prueba en Gazebo, medida con la odometría:**

  | Orden | Resultado | Medido |
  |---|---|---|
  | `avanzar.py 0.5` | OK | 0,591 m (+9 cm) |
  | `retroceder.py 0.3` | OK | 0,370 m (+7 cm) |
  | `girar.py 90` / `girar.py -90` | OK | **113,5° / −116,0° (+24–26°)** |
  | `avanzar.py 0.5 --velocidad 2` | OK, recortado a 0,2 m/s | 0,582 m |
  | `avanzar.py 3`, `girar.py 270` | rechazados (`LIMITE`) sin moverse | — |

### Ficheros tocados
- Nuevos: `src/primitivas/avanzar.py`, `retroceder.py`, `girar.py`, `comun.py`, `primitivas.yaml`.
- Borrados: `src/interfaces/`, `src/skills/`, `src/percepcion/`, `src/planner/`, `src/bringup/`. Copia en la VM: `~/tiago/backup_src_20261225_095533`.
- `CLAUDE.md`: nueva estructura, arreglo de Nav2, cómo parar la simulación y corrección sobre `ROS_LOCALHOST_ONLY`.
- Contenedor (fuera del repositorio): `/opt/pal/alum/share/pal_urdf_utils/urdf/laser/*.gazebo.xacro` (`gpu_ray` → `ray`; copias en `*.orig_gpu`). Script para reaplicarlo: `~/tiago/parche_sim_laser_cpu.sh` (VM). Override del filtro desactivado: `/home/user/.pal/99_fix_laser_filter_sim.yaml.desactivado`.
- Errores tipográficos accidentales corregidos: `primitivas.yaml` (`arm_7_joi  nt`) y `comun.py` (`else 1º`).
- `BITACORA.md` (este fichero).

### Conclusiones
- ROS 2 no es un lenguaje: es un framework de comunicación. Se programa en Python (`rclpy`) o C++ (`rclcpp`). Para este TFG basta Python: el código orquesta y lo que necesita tiempo real ya lo hacen PAL, Nav2 y MoveIt en C++.
- La base del TIAGo es **diferencial**: no se mueve de lado. "Ir a la derecha" es girar -90° y avanzar.
- El brazo se mueve a tres niveles: articulaciones (`follow_joint_trajectory`), posturas predefinidas (`play_motion2`) y cartesiano con MoveIt (`/move_action`, con control de colisiones; es la base de `pick` y `place`).
- **`/spin` de Nav2 (Humble) no acepta velocidad**: gira a `max_rotational_vel` del `behavior_server` (1,0 rad/s en simulación), por encima del límite de 0,3 rad/s. Por eso se pasa de ángulo al frenar. Es un problema de seguridad y de precisión.
- Avanzar y retroceder se pasan entre 7 y 9 cm por la frenada. Es aceptable de momento; se puede compensar.
- Lección de depuración: el primer arreglo tapó el síntoma (el filtro) y no la causa (el láser ciego por la GPU virtual). Hay que comprobar los datos de origen (`/scan_raw`) antes de arreglar lo que va detrás.
- Sin commit, los cambios accidentales hechos en el editor no se ven: conviene hacer commit a menudo para poder comparar.
- Cuando algo falla, hay que seguir la cadena de dependencias (topics, frames, nodos): el error casi nunca está donde se ve el síntoma.

### Pendiente
- Rehacer `girar.py` con `cmd_vel` y la odometría, controlando la velocidad (≤ 0,3 rad/s) y frenando de forma progresiva.
- En el robot real, **leer** (sin tocar) `max_rotational_vel` del `behavior_server` antes de usar `/spin`.
- Commit y push de los cambios (desde VS Code con Remote-SSH, que reenvía las credenciales de GitHub).
- Primitivas del brazo, la pinza, el torso y la cabeza.
- Decidir la licencia del código.

---

## 2026-12-21 — Conexión con el robot, entorno de desarrollo y repositorio

### Qué se ha hecho
- **Conexión con el robot por SSH con clave** (sin contraseña): alias `ssh tiago` (pal@10.68.0.1).
- **Lectura del robot (solo lectura):** batería al 60 %, PAL OS 25.01 sobre Ubuntu 22.04.5, ROS 2 Humble, `ROS_DOMAIN_ID=2`, `rmw_cyclonedds_cpp` y 45 acciones disponibles (Nav2, MoveIt, `play_motion2`, TTS…).
- **VM de desarrollo:** VMware 17.6, Ubuntu 24.04, 8 núcleos, 12 GB de RAM, 120 GB de disco, aceleración 3D, sesión Xorg. Red NAT para internet y red en puente a la Ethernet para el robot. Acceso por `ssh tiago-vm`.
- **Docker de PAL:** script `la-salle-build-docker.sh`, imagen `development-tiago-134:alum-25.01` (14,7 GB) y contenedor `tiago-134-dev`. El contenedor se recreó con `sleep infinity` como proceso principal y reinicio automático, porque con `terminator` se paraba al cerrar la ventana.
- **Simulación:** `tiago_gazebo` funcionando, con 7 controladores activos y las posturas de `play_motion2` comprobadas (la postura se llama `offer`, no `offer_gripper`).
- **Repositorio en GitHub (público):** `oscarggarciaa/tiagoTFG`, con `.gitignore` (excluye `info/`, el script de PAL, secretos y artefactos), `.gitattributes` (LF), `README.md` y `CLAUDE.md`. Commit `4fc192e`. Clonado en la VM en `~/exchange/tiagoTFG`.
- **Guardar el robot:** el movimiento `home` recoge el brazo y baja el torso a 0,15 m. Para la caja de transporte se comprobó en simulación (MoveIt y Gazebo) que el torso puede bajar a 0,00 m con el brazo en `home` sin colisiones.

### Ficheros tocados
- Windows: `C:\Users\osky0\.ssh\config` (alias `tiago` y `tiago-vm`).
- Repositorio: `.gitignore`, `.gitattributes`, `README.md` y `CLAUDE.md`.
- VM: `~/tiago/la-salle-build-docker.sh` y `~/tiago/build.log`.

### Conclusiones
- El host de la VM puede ser Ubuntu 24.04: ROS y PAL van dentro del Docker (Ubuntu 22.04).
- Para hablar con el robot desde el contenedor hacen falta `ROS_DOMAIN_ID=2` y Cyclone DDS. En el contenedor el dominio por defecto es el 1, así que la simulación queda aislada del robot.
- La ISO del robot solo sirve para reinstalarlo; no hace falta para desarrollar.
- `/webgui_ros2_utils_node/execute_bash` ejecuta comandos en el robot: el LLM nunca debe tener acceso a esa acción.
- Al apagar el robot, el brazo cae (los motores no tienen freno). Por eso se hace `home`, se sujetan las muñecas y se apoya el brazo sobre la base.
- El script de PAL y `info/MaterialPAL.docx` contienen credenciales: no se suben a git.
