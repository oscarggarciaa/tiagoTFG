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
Planificador LLM vía LangChain con tool calling nativo (proveedor intercambiable).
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
- FIX simulación con Nav2 (25/12/2026): el filtro de huella del láser de PAL (pal_laser_filters/LaserScanFootprintFilter) falla en Gazebo ("We need an index channel...") -> /scan vacío -> direct_laser_odometry no publica el frame odom -> controller_server no configura -> behavior_server inactivo -> Nav2 rechaza goals. Solución SOLO en el contenedor: override /home/user/.pal/config/99_fix_laser_filter_sim.yaml (filter2 -> LaserScanRangeFilter neutro). Copia en ~/tiago/pal_config_overrides/ (VM): si se recrea el contenedor, volver a copiarlo con `docker cp`. NO aplicar en el robot real.
- Para parar/relanzar la simulación: `docker restart tiago-134-dev` (pkill del ros2 launch deja huérfanos gzserver/Nav2 y el siguiente Gazebo muere con exit 255).
- Prueba en Gazebo (25/12/2026): avanzar 0.3 -> 0.351 m; retroceder 0.2 -> 0.251 m (frenada, +5 cm); girar 45 -> 61.6° (+16.6°): /spin gira a max_rotational_vel=1.0 rad/s del behavior_server (> límite 0.3) -> pendiente rehacer girar.py con cmd_vel + odometría.
- Simulación: `ros2 launch tiago_gazebo tiago_gazebo.launch.py` (args: navigation, slam, moveit, world_name, tuck_arm, ...). Nav2 NO arranca por defecto (navigation:=True). Los ERROR iniciales de play_motion2 ("not claimed by any active controller") son normales: arranca antes que los controladores.
- OJO red: dentro del contenedor setup.bash pone ROS_DOMAIN_ID=1 → aislado del robot (dominio 2) solo por el dominio; ROS_LOCALHOST_ONLY NO está activo en las terminales de `docker exec` (comprobado). En el laboratorio: `export ROS_LOCALHOST_ONLY=0 ROS_DOMAIN_ID=2 RMW_IMPLEMENTATION=rmw_cyclonedds_cpp`.
Alternativa: copiar scripts al robot con scp y ejecutarlos por SSH en ~/oscar_tfg.
Repositorio y código:
- GitHub (PÚBLICO): https://github.com/oscarggarciaa/tiagoTFG. Clon principal de código: ~/exchange/tiagoTFG en la VM (= /home/user/exchange/tiagoTFG en el contenedor). El clon de Windows (carpeta del TFG) es para docs; hacer pull antes de editar ahí.
- Decisión de Oscar (25/12/2026): por ahora SIN paquetes ROS (sin package.xml, setup.py, CMakeLists ni __init__.py). Solo scripts sueltos en src/primitivas/, ejecutables con python3 tras `source /opt/pal/alum/setup.bash` (rclpy y nav2_msgs ya están en el contenedor). Empaquetar más adelante cuando hagan falta launch files, actions propias (exigen CMakeLists + rosidl) o ros2 run.
- Si se empaqueta: NO usar el nombre `perception` (choca con el metapaquete de ROS Humble). Oscar no quiere prefijo tfg_. Copia de los paquetes anteriores en ~/tiago/backup_src_20261225_095533 (VM).
- src/primitivas/: avanzar.py, retroceder.py, girar.py (uno por movimiento), comun.py (límites, resultado uniforme, precondición brazo en home, cliente Nav2) y primitivas.yaml (límites y nombres de acciones; nada hardcodeado).
- Las primitivas de la base usan los behaviors de Nav2 (/drive_on_heading, /backup, /spin), que comprueban colisiones con el costmap. En simulación requieren `navigation:=True`. Las órdenes fuera de límites se rechazan ANTES de arrancar ROS.
- OJO /spin (Humble): no acepta velocidad en el goal; gira a max_rotational_vel del behavior_server. Comprobar (solo leer) ese valor en el robot real antes de usar girar.py.
- La base es diferencial: no hay movimiento lateral; "derecha" = girar -90 + avanzar.
- Brazo (pendiente): 3 niveles — articulaciones (/arm_controller/follow_joint_trajectory), posturas predefinidas (/play_motion2: home, offer, prepare_grasp...), cartesiano con MoveIt (/move_action, con control de colisiones; base de pick/place).
- Finales de línea LF forzados por .gitattributes.
Bitácora:
- BITACORA.md (raíz del repo): al final de cada sesión de trabajo, añadir arriba una entrada con fecha (AAAA-MM-DD), qué se ha hecho, ficheros tocados, conclusiones y pendiente. Sirve de seguimiento y para la memoria del TFG.
Estilo de código
Python 3 + rclpy. Un nodo por skill, interfaces claras (actions de ROS 2).
Comentarios y mensajes en español.
Todo parámetro sensible (velocidades, límites, nombres de topics) en ficheros YAML de configuración, no hardcodeado.