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
  - Solución **solo en el contenedor**: override de configuración de PAL que sustituye ese filtro por un filtro de rango neutro.
- Otros dos problemas encontrados durante la depuración:
  - Al parar la simulación con `pkill` quedaban procesos huérfanos (Gazebo, Nav2) y el siguiente Gazebo moría. Se para con `docker restart`.
  - Un error tipográfico en `primitivas.yaml` (`arm_7_joi  nt`) hacía que la comprobación del brazo no se cumpliera nunca (`[SIN_ESTADO]`). Ante la duda, la primitiva no movió la base, como debía.
- **Prueba en Gazebo, medida con la odometría:**

  | Orden | Resultado | Medido |
  |---|---|---|
  | `avanzar.py 0.3` | OK | 0,351 m (+5 cm) |
  | `retroceder.py 0.2` | OK | 0,251 m (+5 cm) |
  | `girar.py 45` | OK | **61,6° (+16,6°)** |

### Ficheros tocados
- Nuevos: `src/primitivas/avanzar.py`, `retroceder.py`, `girar.py`, `comun.py`, `primitivas.yaml`.
- Borrados: `src/interfaces/`, `src/skills/`, `src/percepcion/`, `src/planner/`, `src/bringup/`. Copia en la VM: `~/tiago/backup_src_20261225_095533`.
- `CLAUDE.md`: nueva estructura, arreglo de Nav2, cómo parar la simulación y corrección sobre `ROS_LOCALHOST_ONLY`.
- Contenedor (fuera del repositorio): `/home/user/.pal/config/99_fix_laser_filter_sim.yaml`. Copia en la VM: `~/tiago/pal_config_overrides/`.
- `BITACORA.md` (este fichero).

### Conclusiones
- ROS 2 no es un lenguaje: es un framework de comunicación. Se programa en Python (`rclpy`) o C++ (`rclcpp`). Para este TFG basta Python: el código orquesta y lo que necesita tiempo real ya lo hacen PAL, Nav2 y MoveIt en C++.
- La base del TIAGo es **diferencial**: no se mueve de lado. "Ir a la derecha" es girar -90° y avanzar.
- El brazo se mueve a tres niveles: articulaciones (`follow_joint_trajectory`), posturas predefinidas (`play_motion2`) y cartesiano con MoveIt (`/move_action`, con control de colisiones; es la base de `pick` y `place`).
- **`/spin` de Nav2 (Humble) no acepta velocidad**: gira a `max_rotational_vel` del `behavior_server` (1,0 rad/s en simulación), por encima del límite de 0,3 rad/s. Por eso se pasa de ángulo al frenar. Es un problema de seguridad y de precisión.
- Avanzar y retroceder se pasan unos 5 cm por la frenada. Es aceptable de momento.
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
