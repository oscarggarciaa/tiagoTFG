TFG TIAGo — Asistente de laboratorio controlado por lenguaje natural
Qué es este proyecto

TFG de Oscar García (Ingeniería Informática, La Salle – URL). Tutora: Selene. Título provisional: Robot de servicio controlado por lenguaje natural: un planificador LLM para tareas de manipulación con TIAGo.

El robot recibe órdenes por voz ("tráeme la taza de la mesa 1"), un LLM las convierte en un plan de skills, el robot navega, detecta el objeto, lo coge y lo entrega. Pregunta si la orden es ambigua y se recupera de fallos.

Se parte de cero: no se reutiliza código ni pesos de TFG anteriores con TIAGo (p. ej. el de Emilio Sánchez, 2025, ROS 1), solo se usan como referencia.

Arquitectura prevista
Voz → STT → Planificador LLM (nube) → Validador de seguridad → Ejecutor ROS 2 (skills)
                  ▲                                                   │
       Mapa semántico (YAML) + memoria de objetos ◄── Percepción ◄────┘
Skills (actions/nodos ROS 2): navigate_to(zona), look_at, detect(objeto), pick, place, say, ask_user.
El LLM NUNCA mueve motores directamente: solo compone skills validadas.
Mapa: SLAM del laboratorio + zonas con nombre en YAML + memoria de dónde se ha visto cada objeto.
Percepción: detector 2D (YOLO / vocabulario abierto) + nube de puntos → centroide 3D → tf2 a base_link/map.
Planificador LLM: SDK oficial de Anthropic (Python) con tool calling y bucle propio (decisión de Oscar, 25/12/2026: modelo de Anthropic; ya no LangChain).
El robot (confirmado en el laboratorio, dic 2026)
TIAGo de PAL Robotics, hostname tiago-134c, pinza paralela de 2 dedos.
PAL OS 25.01 (PAL_DISTRO=alum) sobre Ubuntu 22.04.5 + ROS 2 Humble (confirmado 21/12/2026).
Red ROS del robot: ROS_DOMAIN_ID=2, RMW_IMPLEMENTATION=rmw_cyclonedds_cpp.
Conexión actual: cable Ethernet al panel del torso. Robot en 10.68.0.1; portátil Windows con IP fija 10.68.0.128/24 (sin puerta de enlace). Rango 10.68.0.0/24 reservado para la red interna del robot; el robot reparte IPs por DHCP en esa red (la VM recibió 10.68.0.215).
SSH: `ssh tiago` (alias en ~/.ssh/config de Windows → pal@10.68.0.1, con clave ed25519 ya autorizada). Las contraseñas NO se guardan en este repositorio.
Acciones disponibles en el robot (ros2 action list, 45): /navigate_to_pose, /navigate_through_poses, /follow_waypoints, /spin, /backup, /drive_on_heading, /move_action y /execute_trajectory (MoveIt), /{arm,torso,head,gripper}_controller/follow_joint_trajectory, /head_controller/point_head_action (base para look_at), /play_motion2, /tts_engine/tts y /skill/say (base para say), /skill/chat, /led_manager_node/do_effect, entre otras.
OJO: /webgui_ros2_utils_node/execute_bash ejecuta bash en el robot vía ROS: NUNCA debe estar al alcance del LLM (fuera de la lista blanca del validador).
En el robot, solo /home/pal es persistente (el resto se pierde al reiniciar). Código de Oscar en ~/oscar_tfg.
Topics útiles (vistos con ros2 topic list)
Cámara RGB-D (Orbbec Astra S, profundidad 0,4–2 m): /head_front_camera/rgb/image_raw, /head_front_camera/depth/points, /head_front_camera/rgb/camera_info. OJO: el handbook y el TFG de 2025 usan /xtion/... (ROS 1) — en este robot NO existen.
Láser: /scan. Sonar: /sonar_base. IMU: /base_imu.
Estado: /joint_states, /tf, /tf_static, /robot_description.
Energía: /power/battery_level, /power/is_emergency, /power/is_plugged, /power/is_charging.
Base: /mobile_base_controller/cmd_vel, /cmd_vel, /key_vel, /joy_vel (hay un multiplexor de prioridades).
Controladores: arm_controller, torso_controller, head_controller, gripper_controller (tienen .../joint_trajectory; cabeza y torso también .../safe_command).
Navegación (Nav2): amcl, bt_navigator, planner_server, controller_server, /map, /goal_pose, costmaps.
MoveIt 2: move_group, /planning_scene. Movimientos predefinidos: play_motion2.
Voz: tts_engine, /audio_in/raw (micrófono). Pila HRI de PAL: /humans/..., /intents, /kb/....
Reglas de seguridad (OBLIGATORIAS)

El robot pesa 72 kg y tiene un brazo de 7 GDL. Claude no ve el laboratorio.

Comandos de solo lectura (ros2 topic list/echo/hz, ros2 node list, ros2 action list, ros2 control list_controllers, leer ficheros, diagnóstico): se pueden ejecutar libremente.
Cualquier comando que mueva el robot (publicar en cmd_vel o joint_trajectory, enviar goals de navegación, play_motion2, MoveIt, abrir/cerrar pinza) requiere confirmación explícita de Oscar en ese momento, explicando antes qué se va a mover y cuánto. Oscar debe estar junto al robot con la parada de emergencia a mano.
Velocidades bajas en todas las pruebas (base ≤ 0,2 m/s, giros ≤ 0,3 rad/s; trayectorias de brazo lentas).
No navegar con el brazo extendido; usar home antes de mover la base.
No tocar la configuración del robot sin permiso explícito: red/wifi, modo escritura del disco (rw), pal_upgrade, firmware, arranque de servicios del sistema, controladores por defecto.
Probar primero en simulación (Gazebo) siempre que sea posible; al robot real solo código ya probado.
Nunca escribir contraseñas, claves o tokens en el código ni en git.
Recordatorios prácticos
Con el cargador enchufado la navegación se pausa (la base no se mueve).
Parada de emergencia: seta roja trasera; para rearmar, girar en sentido horario y pulsar On/Off 1 s.
Si el brazo choca: emergencia (sujetando la muñeca), apartar el robot, rearmar.
El láser (a ~15 cm del suelo) solo ve las patas de las mesas: tenerlo en cuenta en el mapa/costmap.
La cámara no tiene balance de blancos automático: la luz del día afecta a la detección.
Los motores de la cabeza se calientan en sesiones largas.
Entorno de desarrollo
Portátil Windows + VS Code + Claude Code. Código del proyecto en esta carpeta (git).
VM de desarrollo (montada el 21/12/2026, funcionando):
- VMware Workstation 17.6, VM `tiago-dev` en C:\VMs\tiago-dev (fuera de OneDrive y del repo). Ubuntu 24.04.1 (el host da igual: ROS va dentro del Docker). 8 núcleos, 12 GB RAM, disco 120 GB, aceleración 3D (glxinfo: SVGA3D, OpenGL 4.3).
- Sesión "Ubuntu on Xorg" (no Wayland): necesaria para el portapapeles de VMware y para las ventanas del Docker de PAL.
- Red: adaptador 1 NAT (internet; VM en 192.168.65.129) + adaptador 2 en puente VMnet0 → Intel I219-V (Ethernet al robot, IP por DHCP del robot).
- SSH desde Windows: `ssh tiago-vm` (oscar@192.168.65.129, clave autorizada). Claude puede ejecutar comandos en la VM así. VS Code: Remote-SSH → tiago-vm, y Dev Containers → Attach → tiago-134-dev.
- Docker Engine oficial (NO el snap). Usuario oscar en el grupo docker.
Docker de PAL:
- Script `~/tiago/la-salle-build-docker.sh` (de la Nextcloud de PAL; enlace en info/MaterialPAL.docx). Contiene las claves del repositorio de PAL: NO subirlo a git, igual que info/MaterialPAL.docx. La ISO del robot (6,7 GB) no hace falta: es para reinstalar el robot.
- Imagen `development-tiago-134:alum-25.01` (14,7 GB), contenedor `tiago-134-dev` (--net host, --privileged, X11). Log de construcción en ~/tiago/build.log.
- El contenedor se creó con `DISPLAY=:0 ./la-salle-build-docker.sh --create -- sleep infinity` y `docker update --restart unless-stopped`: arranca solo con la VM y no depende de ninguna ventana. (Por defecto el script usa `terminator` como proceso principal: al cerrar esa ventana se paraba el contenedor y con él la simulación.)
- El contenedor monta $HOME en solo lectura; la única carpeta escribible es ~/exchange (VM) = /home/user/exchange (contenedor). El workspace ROS vive ahí.
- Entrar: `ssh tiago-vm` → `docker exec -it -u user tiago-134-dev bash` → `source /opt/pal/alum/setup.bash`.
- Ventanas (Gazebo/RViz): salen en la pantalla de la VM (DISPLAY=:0). Tras reiniciar o cerrar sesión, ejecutar `xhost +local:` en una terminal del escritorio de la VM.
- FIX simulación (25/12/2026): los láseres y sonars de Gazebo son `gpu_ray` y la GPU virtual de VMware no los renderiza -> /scan_raw todo infinito -> el filtro de huella de PAL falla ("We need an index channel...") -> /scan vacío -> sin frame odom -> Nav2 no arranca (y costmap con obstáculos fantasma: "Collision Ahead"). Solución SOLO en el contenedor: cambiar `gpu_ray` por `ray` (CPU) en /opt/pal/alum/share/pal_urdf_utils/urdf/laser/*.gazebo.xacro (copias *.orig_gpu). Script para reaplicarlo si se recrea el contenedor: `bash ~/tiago/parche_sim_laser_cpu.sh` (VM). Con esto el filtro original de PAL funciona; el override 99_fix_laser_filter_sim.yaml ya NO se usa (desactivado en /home/user/.pal/). NO aplicar nada de esto en el robot real.
- Para parar/relanzar la simulación: `docker restart tiago-134-dev` (pkill del ros2 launch deja huérfanos gzserver/Nav2 y el siguiente Gazebo muere con exit 255).
- Prueba en Gazebo con láser funcionando (25/12/2026): avanzar 0.5 -> 0.59 m; retroceder 0.3 -> 0.37 m (frenada, +7-9 cm); girar ±90 -> ±114-116° (+24-26°); velocidad 2 m/s recortada a 0.2: /spin gira a max_rotational_vel=1.0 rad/s del behavior_server (> límite 0.3) -> pendiente rehacer girar.py con cmd_vel + odometría.
- Simulación: `ros2 launch tiago_gazebo tiago_gazebo.launch.py` (args: navigation, slam, moveit, world_name, tuck_arm, ...). Nav2 NO arranca por defecto (navigation:=True). Los ERROR iniciales de play_motion2 ("not claimed by any active controller") son normales: arranca antes que los controladores.
- OJO red: dentro del contenedor setup.bash pone ROS_DOMAIN_ID=1 → aislado del robot (dominio 2) solo por el dominio; ROS_LOCALHOST_ONLY NO está activo en las terminales de `docker exec` (comprobado). En el laboratorio: `export ROS_LOCALHOST_ONLY=0 ROS_DOMAIN_ID=2 RMW_IMPLEMENTATION=rmw_cyclonedds_cpp`.
Alternativa: copiar scripts al robot con scp y ejecutarlos por SSH en ~/oscar_tfg.
Repositorio y código:
- GitHub (PÚBLICO): https://github.com/oscarggarciaa/tiagoTFG. Clon principal de código: ~/exchange/tiagoTFG en la VM (= /home/user/exchange/tiagoTFG en el contenedor). El clon de Windows (carpeta del TFG) es para docs; hacer pull antes de editar ahí.
- Decisión de Oscar (25/12/2026): por ahora SIN paquetes ROS (sin package.xml, setup.py, CMakeLists ni __init__.py). Solo scripts sueltos en src/primitivas/, ejecutables con python3 tras `source /opt/pal/alum/setup.bash` (rclpy y nav2_msgs ya están en el contenedor). Empaquetar más adelante cuando hagan falta launch files, actions propias (exigen CMakeLists + rosidl) o ros2 run.
- Si se empaqueta: NO usar el nombre `perception` (choca con el metapaquete de ROS Humble). Oscar no quiere prefijo tfg_. Copia de los paquetes anteriores en ~/tiago/backup_src_20261225_095533 (VM).
- src/primitivas/ (un script por primitiva; todas imprimen una línea "[CODIGO] mensaje" y salen con 0/1):
  - Base: avanzar.py / retroceder.py (Nav2 /drive_on_heading y /backup, con costmap), girar.py (control propio cmd_vel + TF odom->base_footprint, <= 0,3 rad/s, frenado progresivo). Precondición: brazo en home.
  - torso.py (altura 0-0.35 m), mirar.py (pan/tilt en grados; + izquierda / + arriba), pinza.py (abrir | cerrar | metros), postura.py (play_motion2, LISTA BLANCA en el YAML), talk.py (/tts_engine/tts), foto.py (RGB a PNG + distancia al centro; solo lectura).
  - nucleo.py: validación pura, Resultado/códigos (OK, LIMITE, BRAZO_NO_RECOGIDO, SIN_ESTADO, SIN_SERVIDOR, RECHAZADO, TIMEOUT, FALLO, ODOMETRIA), órdenes (OrdenAccion, OrdenTrayectoria), cliente de acciones, vigilante de odometría. primitivas.yaml: TODOS los límites y nombres.
  - Tests de la lógica pura FUERA del repo (decisión de Oscar: en el repo solo código): ~/exchange/pruebas_primitivas/test_primitivas.py (pytest dentro del contenedor).
- Diseño para el LLM: el modelo NUNCA llama a las primitivas. Capas: primitivas (herramientas) -> skills (navigate_to, look_at, pick, say...) -> validador (lista blanca) -> LLM.
- Seguridad comprobada en Gazebo (25/12/2026):
  - Ctrl+C: avanzar/retroceder/torso/cabeza/pinza cancelan el goal y paran; girar manda velocidad 0; postura fija los controladores en la posición actual (cancelar play_motion2 NO para el brazo: termina el movimiento).
  - NO usar rclpy.spin_until_future_complete con acciones sin feedback: bloquea en C y el Ctrl+C llega cuando ya terminó (~6 s tarde). Usar esperar() de nucleo.py (spin_once a pasos de 0,05 s). Y rclpy.init(signal_handler_options=NO) para poder mandar "parar" tras el Ctrl+C.
  - Vigilante de odometría: si el TF odom->base_footprint no se actualiza en 0,5 s, la base se para (FALLO ODOMETRIA). Motivo: con la odometría congelada, DriveOnHeading avanzó 0,92 m en vez de 0,4.
- /spin de Nav2 ya NO se usa (ignoraba la velocidad: 1,0 rad/s en sim, y se pasaba ~25°).
- La base es diferencial: no hay movimiento lateral; "derecha" = girar -90 + avanzar.
- Signos del TIAGo: head_1_joint + = izquierda; head_2_joint - = abajo (head_down de PAL = -0.4). Pinza: cada dedo 0-0.045 m.
- Brazo: niveles articulaciones (/arm_controller/follow_joint_trajectory), posturas (/play_motion2) y cartesiano con MoveIt (/move_action, base de pick/place; pendiente).
- Simulación: el giro de la base tiene zona muerta (por debajo de ~0,15 rad/s apenas gira; a 0,3 ordenado gira ~0,07): girar.py tarda ~30 s en 90° en Gazebo. En el robot real debería ir mucho mejor.
- Simulación: la VM va saturada (carga ~13 con 8 núcleos). Si pal_laser_filters pierde el heartbeat 10 s, el lifecycle_manager_laser_sim apaga láser + odometría y NO sabe levantarlos (bug PAL "parameter 'input_topic' has already been declared"): `docker restart tiago-134-dev` y relanzar. Para pruebas sin pantalla: cerrar RViz y gzclient (`pkill -f rviz2; pkill -9 -x gzclient`), ahorran ~130 % de CPU.
- Simulación: tts_engine no viene con Gazebo: `ros2 launch tts_engine tts_engine.launch.py` (solo voces en_US).
- Planificador LLM (25/12/2026): src/planificador/planificador.py (bucle con Claude), validador.py (lista blanca + esquema + confirmación humana si la skill mueve el robot), planificador.yaml (modelo claude-haiku-5-5 de momento, el más barato; fallbacks solo con Opus/Sonnet; esfuerzo, límites, LISTA BLANCA y prompt de sistema). Skills en src/skills/skills.py (26/12/2026: talk, foto, mirar, torso, pinza, postura, navegacion; todas menos talk/foto con mueve_robot=True). Las skills llaman a las primitivas con nucleo.ejecutar(preparar, **args). Esquemas estrictos con enum (posturas y zonas salen del YAML); al LLM NO se le expone la velocidad.
  - Razonamiento: si cambian el prompt de sistema o las herramientas, los bloques de thinking guardados dan 400 ("Invalid signature in thinking block"). Arreglo: thinking.block_binding.prefix_mismatch_behavior=drop_block + beta thinking-binding-controls-2026-08-01 (planificador.yaml).
  - Bucle propio (no el tool runner del SDK) para que el validador esté SIEMPRE entre el LLM y el robot. Historial solo se añade; si una orden se interrumpe, se vuelve al historial anterior a esa orden.
  - SDK `anthropic` 2.x instalado con `python3 -m pip install --target /home/user/exchange/pylibs "anthropic>=2.25,<3" "brotli>=1.2"` (el contenedor no tiene python3-venv; ruta en planificador.yaml). OJO: sin brotli>=1.2 toda llamada real falla con "APIConnectionError" (el brotli 1.0.9 del sistema no admite output_buffer_limit de httpx2); NO es la red.
  - Clave: ANTHROPIC_API_KEY en el .env de la raíz del repo (plantilla: .env.example; .env ignorado por git).
  - Ejecutar (contenedor, con la simulación y `ros2 launch tts_engine tts_engine.launch.py`): `cd ~/exchange/tiagoTFG/src/planificador && python3 planificador.py`.
  - Memoria entre sesiones: conversación completa en /home/user/exchange/memoria/conversacion.json (fuera del repo: datos personales). `python3 planificador.py --nueva` empieza de cero (copia la anterior en .anterior). NO recortar ni editar el historial a mano: la API rechaza (400) un historial editado con razonamiento del modelo. Memoria del mundo (dónde está cada objeto): pendiente, con percepción.
  - Si se vuelve a Opus 5.6: exige retención de datos de 30 días en la organización y conviene activar `fallbacks: default`.
- Navegación a zonas (26/12/2026): src/primitivas/navegacion.py (NavigateToPose a zonas con nombre de src/mapas/zonas_sim.yaml, mapa pal_office de PAL) y zona_actual.py (imprime la pose actual como entrada de zona; solo lectura).
  - Límite de velocidad: topic /speed_limit (absoluto, 0.15 m/s). MPPI escala todo por limite/vx_max (1.0) -> giro 0.3 rad/s. MPPI vuelve a sus límites base en cada FollowPath nuevo: hay que republicarlo en CADA vuelta (0,05 s); cada 0,5 s se colaban picos de 0,45 m/s.
  - Árbol propio src/primitivas/arboles/navegar_sin_giro.xml (el de PAL tiene recuperación Spin a 1,0 rad/s que ignora el límite). Se pasa por goal (goal.behavior_tree); la config de Nav2 NO se toca. En el robot real bt_navigator corre en el robot: copiar el XML a /home/pal/oscar_tfg/ y usar ruta absoluta.
  - Llegada propia: tolerancia 0,5 m y "atascado" si no se desplaza 0,10 m ni gira 10° en 45 s (Gazebo con zona muerta de giro se queda maniobrando cerca del punto). Tiempo máx 600 s.
  - Resultados en Gazebo: llegan bien centro, sala_grande, inicio, despacho_2; fallan despacho_1/3 y sala_norte (puertas estrechas + zona muerta + VM saturada -> /scan a 5 Hz -> vigilante de odometría). Límite de velocidad respetado siempre; Ctrl+C, brazo fuera de home y zona desconocida probados. Pendiente validar en el robot real.
- Percepción (28/12/2026): src/primitivas/detectar.py + skill `detectar` (no mueve). YOLO-World (vocabulario abierto, texto en inglés) -> caja -> mediana de profundidad del centro de la caja -> pinhole con K de camera_info -> tf2 a base_footprint y map. Devuelve texto + imagen con cajas numeradas. Config en primitivas.yaml `percepcion`.
  - Librerías en ~/exchange/pylibs_vision (torch 2.14+cpu, ultralytics 8.4, CLIP, numpy 1.26, opencv-python 4.11); pesos en ~/exchange/modelos (yolov8s-worldv2.pt, clip/ViT-B-32.pt). nucleo.py mete `python.rutas_extra` en sys.path AL IMPORTARSE (antes de que nada importe numpy; ROS/cv_bridge van bien con numpy 1.26). Fijar numpy<2 y opencv-python<4.12. El pip 22 del sistema instala CLIP como "UNKNOWN": usar un pip moderno temporal (pip install --target /tmp/pipnuevo pip).
  - ultralytics: detectar.py fija weights_dir (por defecto relativo al directorio actual) y sync=False (por defecto manda estadísticas de uso).
  - Resultados en Gazebo (mundo objects_on_table, cabeza -30°): posiciones con 2-4 cm de error; las ETIQUETAS NO son fiables (el objeto más llamativo se queda la palabra pedida: "red mug" 0,92 sobre los pringles; nombres concretos no detectan nada). Diseño: YOLO localiza y Claude identifica la caja mirando la imagen. NMS agnóstico activado. CPU: inferencia 0,1-0,2 s; primera llamada por proceso ~12 s.
  - En sim, profundidad y RGB comparten frame (head_front_camera_color_optical_frame) y 640x480. EN EL ROBOT REAL comprobar que la profundidad está registrada con la RGB (si no, distancias en el píxel equivocado).
- Coger (28/12/2026): src/primitivas/coger.py N (caja N de la última detección, guardada por detectar en /home/user/exchange/percepcion/ultima_deteccion.json) + skill `coger` (mueve_robot). Config `manipulacion` en primitivas.yaml. Agarre lateral, pinza horizontal (cuaternión de yaw), grupo arm_torso; solo objetos de pie, diámetro <= 7 cm y alto >= ~10,5 cm.
  - `gripper_grasping_frame` está 2,2 cm DELANTE DE LA PALMA, no entre las yemas (dedos hasta 10 cm más allá): no llevarlo al centro del objeto (la palma lo empuja). Ver palma_m / holgura_palma_m.
  - Planificar el pre-agarre en plan_only y comprobar la recta desde el estado final del plan; ejecutar ESA recta. Ralentizar los caminos cartesianos (salen a velocidad máxima).
  - Comprobar agarre con la suma de los dedos (independientes). Volver a detectar justo antes de coger.
  - Gazebo: la base se desliza ~2 cm al mover el brazo (la odometría no lo ve); apretar un objeto lo lanza (sin plugin de agarre); `gz model -m tiago` (teleport del robot) rompe la física: reiniciar el contenedor. Secuencia validada en Gazebo salvo el agarre físico.
- Windows: suspensión desactivada (powercfg standby-timeout-ac/dc 0) para que no se pare la VM con la simulación. Revertir: powercfg /change standby-timeout-ac 5 y -dc 3.
- Finales de línea LF forzados por .gitattributes.
Bitácora:
- BITACORA.md (raíz del repo): al final de cada sesión de trabajo, añadir arriba una entrada con fecha (AAAA-MM-DD), qué se ha hecho, ficheros tocados, conclusiones y pendiente. Sirve de seguimiento y para la memoria del TFG.
Estilo de código
Python 3 + rclpy. Un nodo por skill, interfaces claras (actions de ROS 2).
Comentarios y mensajes en español.
Todo parámetro sensible (velocidades, límites, nombres de topics) en ficheros YAML de configuración, no hardcodeado.