"""Código común de las primitivas del TIAGo.

Cada primitiva (avanzar.py, mirar.py, postura.py...) hace solo dos cosas:
1. Validar sus argumentos contra los límites de primitivas.yaml (lógica pura,
   sin ROS) y construir una ORDEN.
2. Pasarle esa orden a ejecutar_primitiva(), que arranca ROS, comprueba las
   precondiciones de seguridad y la ejecuta.

Política de límites:
- Distancias, ángulos y posiciones fuera de rango se RECHAZAN: hacer menos de
  lo pedido sin avisar haría creer al planificador que ha llegado donde no está.
- Velocidades por encima del máximo se RECORTAN: ir más despacio es seguro.

Todas las primitivas terminan imprimiendo una sola línea "[CODIGO] mensaje"
y devuelven 0 (éxito) o 1 (fallo): fácil de leer para una persona y para el
planificador.
"""

import argparse
from dataclasses import dataclass
import math
import os
import sys
import time
from typing import Callable, Dict, Iterable, Mapping, Optional, Sequence

import yaml

RUTA_CONFIG = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'primitivas.yaml')


def _anadir_rutas_python(ruta_config: str = RUTA_CONFIG) -> None:
    """Pone DELANTE del sistema las librerías instaladas con pip --target (python.rutas_extra).

    Tiene que pasar antes de que nada importe numpy: torch y ultralytics (detectar.py)
    necesitan numpy 1.26 y Ubuntu 22.04 trae el 1.21. Con un solo numpy para todo el
    proceso no hay mezcla (ROS y cv_bridge funcionan con el 1.26: comprobado).
    """
    try:
        with open(ruta_config, encoding='utf-8') as f:
            rutas = ((yaml.safe_load(f) or {}).get('python') or {}).get('rutas_extra') or []
    except OSError:
        return
    for ruta in reversed(rutas):
        if os.path.isdir(ruta) and ruta not in sys.path:
            sys.path.insert(0, ruta)


_anadir_rutas_python()


# --- Resultado uniforme --------------------------------------------------------

OK = 'OK'
LIMITE = 'LIMITE'                        # orden fuera de los límites de seguridad
BRAZO_NO_RECOGIDO = 'BRAZO_NO_RECOGIDO'  # el brazo no está en home
SIN_ESTADO = 'SIN_ESTADO'                # no llegan datos (articulaciones, odometría, cámara)
ODOMETRIA = 'ODOMETRIA'                  # la odometría se congela durante el movimiento
SIN_SERVIDOR = 'SIN_SERVIDOR'            # la acción no está disponible
RECHAZADO = 'RECHAZADO'                  # el servidor rechazó el goal
TIMEOUT = 'TIMEOUT'                      # no terminó a tiempo (se cancela)
FALLO = 'FALLO'                          # el servidor abortó o informó de un error


@dataclass(frozen=True)
class Resultado:
    exito: bool
    codigo: str
    mensaje: str
    datos: Optional[dict] = None   # información extra para quien llama (p. ej., ruta de la foto)


def ok(mensaje: str, datos: Optional[dict] = None) -> Resultado:
    return Resultado(True, OK, mensaje, datos)


def error(codigo: str, mensaje: str) -> Resultado:
    return Resultado(False, codigo, mensaje)


# --- Validación (lógica pura) --------------------------------------------------

class ErrorLimite(ValueError):
    """Orden fuera de los límites de seguridad."""


def comprobar_finito(nombre: str, valor: float) -> None:
    if not math.isfinite(valor):
        raise ErrorLimite(f'{nombre} no es un número finito: {valor}')


def velocidad_efectiva(pedida: Optional[float], maxima: float) -> float:
    """Sin velocidad pedida: la máxima. Por encima de la máxima: se recorta."""
    if pedida is None:
        return maxima
    comprobar_finito('velocidad', pedida)
    if pedida <= 0.0:
        raise ErrorLimite(f'la velocidad debe ser positiva (recibido {pedida})')
    return min(pedida, maxima)


def validar_rango(nombre: str, valor: float, minimo: float, maximo: float,
                  unidad: str = '') -> float:
    comprobar_finito(nombre, valor)
    if not minimo <= valor <= maximo:
        raise ErrorLimite(f'{nombre} {valor}{unidad} fuera del rango '
                          f'[{minimo}, {maximo}]{unidad}')
    return valor


@dataclass(frozen=True)
class LimitesBase:
    velocidad_lineal_max: float   # m/s
    velocidad_angular_max: float  # rad/s
    distancia_max: float          # m por orden
    angulo_max_deg: float         # grados por orden
    tiempo_extra_s: float         # margen sobre el tiempo teórico


@dataclass(frozen=True)
class OrdenLineal:
    distancia: float     # m, siempre positiva
    velocidad: float     # m/s, siempre positiva
    tiempo_max_s: float


@dataclass(frozen=True)
class OrdenGiro:
    angulo_rad: float    # con signo: positivo = izquierda (antihorario)
    velocidad: float     # rad/s, siempre positiva
    tiempo_max_s: float


def validar_lineal(distancia: float, velocidad: Optional[float],
                   limites: LimitesBase) -> OrdenLineal:
    """Valida un avance o retroceso. La dirección la decide quien llama."""
    comprobar_finito('distancia', distancia)
    if distancia <= 0.0:
        raise ErrorLimite(f'la distancia debe ser positiva (recibido {distancia} m)')
    if distancia > limites.distancia_max:
        raise ErrorLimite(
            f'distancia {distancia} m supera el máximo de {limites.distancia_max} m')
    v = velocidad_efectiva(velocidad, limites.velocidad_lineal_max)
    return OrdenLineal(distancia, v, distancia / v + limites.tiempo_extra_s)


def validar_giro(angulo_deg: float, velocidad: Optional[float],
                 limites: LimitesBase) -> OrdenGiro:
    """Valida un giro en grados (positivo = izquierda, negativo = derecha)."""
    comprobar_finito('ángulo', angulo_deg)
    if angulo_deg == 0.0:
        raise ErrorLimite('el ángulo de giro no puede ser 0')
    if abs(angulo_deg) > limites.angulo_max_deg:
        raise ErrorLimite(
            f'ángulo {angulo_deg}° supera el máximo de {limites.angulo_max_deg}°')
    v = velocidad_efectiva(velocidad, limites.velocidad_angular_max)
    angulo_rad = math.radians(angulo_deg)
    return OrdenGiro(angulo_rad, v, abs(angulo_rad) / v + limites.tiempo_extra_s)


def brazo_recogido(actual: Mapping[str, float], home: Mapping[str, float],
                   tolerancia: float) -> bool:
    """True si todas las articulaciones están cerca de home.

    Si falta alguna en el estado actual: NO recogido (ante la duda, no se mueve).
    """
    for articulacion, objetivo in home.items():
        if articulacion not in actual:
            return False
        if abs(actual[articulacion] - objetivo) > tolerancia:
            return False
    return True


def duracion_trayectoria(actual: Sequence[float], objetivo: Sequence[float],
                         velocidad_max: float, minima_s: float) -> float:
    """Tiempo para que la articulación que más se mueve no supere velocidad_max."""
    desplazamiento = max(abs(o - a) for a, o in zip(actual, objetivo))
    return max(desplazamiento / velocidad_max, minima_s)


class DetectorCongelado:
    """Detecta si una marca de tiempo deja de cambiar durante más de max_s.

    Se compara con el reloj de pared (no con la marca): así funciona igual con
    el reloj simulado de Gazebo que con el del robot real.
    """

    def __init__(self, max_s: float):
        self.max_s = max_s
        self._marca = None
        self._cambio = None   # instante (reloj de pared) del último cambio

    def actualizar(self, marca, ahora: float) -> Optional[float]:
        """Devuelve los segundos sin cambios si supera max_s; si no, None."""
        if marca != self._marca or self._cambio is None:
            self._marca, self._cambio = marca, ahora
            return None
        quieto = ahora - self._cambio
        return quieto if quieto > self.max_s else None

    @property
    def ha_cambiado(self) -> bool:
        return self._cambio is not None


# --- Configuración -------------------------------------------------------------

def cargar_config(ruta: str = RUTA_CONFIG) -> dict:
    with open(ruta, encoding='utf-8') as f:
        return yaml.safe_load(f)


def limites_base(config: dict) -> LimitesBase:
    return LimitesBase(**config['base']['limites'])


# --- Utilidades ROS ------------------------------------------------------------
# Los imports de ROS van dentro de las funciones para que la lógica pura se
# pueda usar (y probar) sin tener ROS cargado.

def duracion_ros(segundos: float):
    from builtin_interfaces.msg import Duration
    entero = int(segundos)
    return Duration(sec=entero, nanosec=int((segundos - entero) * 1e9))


def esperar(nodo, condicion: Callable[[], bool], timeout_s: float) -> bool:
    """Procesa mensajes hasta que se cumpla la condición o pase el tiempo."""
    import rclpy
    fin = nodo.get_clock().now().nanoseconds + int(timeout_s * 1e9)
    while not condicion():
        if nodo.get_clock().now().nanoseconds > fin:
            return False
        rclpy.spin_once(nodo, timeout_sec=0.05)
    return True


def leer_articulaciones(nodo, config: dict,
                        nombres: Iterable[str]) -> Optional[Dict[str, float]]:
    """Posición actual de las articulaciones pedidas, o None si no llega a tiempo."""
    from sensor_msgs.msg import JointState
    nombres = list(nombres)
    estado: Dict[str, float] = {}
    sub = nodo.create_subscription(
        JointState, config['topic_joint_states'],
        lambda msg: estado.update(zip(msg.name, msg.position)), 10)
    try:
        if not esperar(nodo, lambda: all(n in estado for n in nombres),
                       config['espera_datos_s']):
            return None
        return {n: estado[n] for n in nombres}
    finally:
        nodo.destroy_subscription(sub)


def comprobar_brazo_home(nodo, config: dict) -> Optional[Resultado]:
    """None si el brazo está recogido; si no, el Resultado de error."""
    home = dict(zip(config['brazo_home']['articulaciones'],
                    config['brazo_home']['posiciones']))
    actual = leer_articulaciones(nodo, config, home)
    if actual is None:
        return error(SIN_ESTADO, 'no llega el estado de las articulaciones')
    if not brazo_recogido(actual, home, config['brazo_home']['tolerancia_rad']):
        return error(BRAZO_NO_RECOGIDO,
                     'el brazo no está en home: ejecuta "postura.py home" antes')
    return None


class VigilanteOdometria:
    """Lee el TF odom -> base y detecta si deja de actualizarse.

    Nav2 (DriveOnHeading/BackUp) mide la distancia con la odometría: si se
    congela, el robot sigue avanzando hasta agotar time_allowance. Pasó en
    Gazebo (avanzar 0.4 recorrió 0,92 m al caerse la odometría láser).
    """

    def __init__(self, nodo, config: dict):
        from tf2_ros import Buffer, TransformListener
        p = config['base']['odometria']
        self._nodo = nodo
        self._buffer = Buffer()
        self._escucha = TransformListener(self._buffer, nodo)
        self._frames = (p['frame_odom'], p['frame_base'])
        self._detector = DetectorCongelado(p['max_sin_actualizar_s'])
        self._espera = config['espera_datos_s']

    def transformada(self):
        from rclpy.time import Time
        try:
            return self._buffer.lookup_transform(*self._frames, Time())
        except Exception:  # noqa: BLE001 - aún no hay TF
            return None

    def problema(self) -> Optional[str]:
        """None si la odometría está viva; si no, la descripción del problema."""
        t = self.transformada()
        if t is None:
            return f'no hay TF {self._frames[0]} -> {self._frames[1]}'
        quieto = self._detector.actualizar((t.header.stamp.sec, t.header.stamp.nanosec),
                                           time.monotonic())
        if quieto is not None:
            return f'la odometría no se actualiza desde hace {quieto:.1f} s'
        return None

    def esperar_viva(self) -> Optional[str]:
        """Comprueba ANTES de moverse que la odometría llega y se actualiza."""
        vista = []

        def viva() -> bool:
            t = self.transformada()
            if t is not None:
                marca = (t.header.stamp.sec, t.header.stamp.nanosec)
                if marca not in vista:
                    vista.append(marca)
            return len(vista) >= 2   # ha cambiado al menos una vez

        if esperar(self._nodo, viva, self._espera):
            self.problema()           # arranca el detector con la marca actual
            return None
        if not vista:
            return f'no hay TF {self._frames[0]} -> {self._frames[1]}'
        return 'la odometría no se actualiza (¿cadena del láser caída?)'


def enviar_accion(nodo, config: dict, tipo_accion, nombre_accion: str, goal,
                  tiempo_max_s: float, descripcion: str,
                  revisar: Optional[Callable[[object], Optional[str]]] = None,
                  al_cancelar: Optional[Callable[[object], None]] = None,
                  vigilar: Optional[Callable[[], object]] = None) -> Resultado:
    """Envía un goal a una acción ROS 2 y espera el resultado.

    revisar(resultado) devuelve un texto de error si el servidor terminó "bien"
    pero informa de un problema en su respuesta (p. ej., error_code != 0).
    al_cancelar(nodo) se llama ANTES de cancelar el goal (Ctrl+C o TIMEOUT), para
    servidores que no paran el robot al cancelar (play_motion2).
    vigilar() se consulta mientras se espera. Si devuelve un texto, se cancela el
    goal y se devuelve ODOMETRIA (odometría congelada). Si devuelve un Resultado,
    se cancela el goal y se devuelve ese Resultado (p. ej., navegacion: "ya ha llegado"
    o "no avanza").
    """
    from action_msgs.msg import GoalStatus
    from rclpy.action import ActionClient

    espera = config['espera_servidor_s']
    cliente = ActionClient(nodo, tipo_accion, nombre_accion)
    try:
        if not cliente.wait_for_server(timeout_sec=espera):
            return error(SIN_SERVIDOR, f'la acción {nombre_accion} no está disponible')

        nodo.get_logger().info(f'Ejecutando: {descripcion}')
        futuro_goal = cliente.send_goal_async(goal)
        esperar(nodo, futuro_goal.done, espera)
        handle = futuro_goal.result()
        if handle is None or not handle.accepted:
            return error(RECHAZADO, f'{descripcion}: goal rechazado')

        def cancelar() -> None:
            # Primero parar el robot (no depende de lo que tarde el servidor en
            # atender la cancelación), después cancelar el goal.
            if al_cancelar:
                al_cancelar(nodo)
            futuro_cancel = handle.cancel_goal_async()
            esperar(nodo, futuro_cancel.done, 2.0)

        futuro_res = handle.get_result_async()
        try:
            # OJO: NO usar rclpy.spin_until_future_complete: se bloquea en C
            # hasta que llega algún mensaje y el Ctrl+C no se atiende hasta
            # entonces (con play_motion2, ~6 s tarde: el brazo acababa el
            # movimiento). esperar() hace spin_once en pasos de 0,05 s.
            aviso = []

            def terminado() -> bool:
                if futuro_res.done():
                    return True
                problema_vigilado = vigilar() if vigilar else None
                if problema_vigilado:
                    aviso.append(problema_vigilado)
                return bool(aviso)

            esperar(nodo, terminado, tiempo_max_s + espera)
        except KeyboardInterrupt:
            # Ctrl+C: cancelar el goal para que el robot se pare de verdad
            cancelar()
            raise
        if aviso:
            cancelar()
            if isinstance(aviso[0], Resultado):
                return aviso[0]
            return error(ODOMETRIA, f'{descripcion}: {aviso[0]}; cancelado')
        if not futuro_res.done():
            cancelar()
            return error(TIMEOUT, f'{descripcion}: no terminó a tiempo, cancelado')

        respuesta = futuro_res.result()
        if respuesta.status != GoalStatus.STATUS_SUCCEEDED:
            return error(FALLO, f'{descripcion}: terminó con estado {respuesta.status}')
        problema = revisar(respuesta.result) if revisar else None
        if problema:
            return error(FALLO, f'{descripcion}: {problema}')
        return ok(f'{descripcion}: completado', {'resultado': respuesta.result})
    finally:
        cliente.destroy()


def revisar_trayectoria(resultado) -> Optional[str]:
    """FollowJointTrajectory puede acabar en SUCCEEDED con error_code != 0."""
    if resultado.error_code != 0:
        return f'error_code {resultado.error_code} {resultado.error_string}'.strip()
    return None


def mantener_posicion(nodo, config: dict, controladores: Mapping[str, Sequence[str]]) -> None:
    """Para en seco: manda a cada controlador "quédate donde estás ahora".

    Cancelar play_motion2 NO detiene la trayectoria que ya envió a los
    controladores (comprobado en Gazebo: el brazo terminaba el movimiento).
    Una trayectoria vacía tampoco basta (sigue derivando). Una trayectoria de
    un punto con la posición actual sí lo para.
    """
    from trajectory_msgs.msg import JointTrajectory, JointTrajectoryPoint

    todas = [a for arts in controladores.values() for a in arts]
    actual = leer_articulaciones(nodo, config, todas)
    if actual is None:
        nodo.get_logger().error('no se pudo leer la posición para parar los controladores')
        return
    for controlador, arts in controladores.items():
        pub = nodo.create_publisher(JointTrajectory, f'/{controlador}/joint_trajectory', 10)
        msg = JointTrajectory(joint_names=list(arts))
        msg.points = [JointTrajectoryPoint(positions=[actual[a] for a in arts],
                                           time_from_start=duracion_ros(0.3))]
        pub.publish(msg)
    esperar(nodo, lambda: False, 0.3)   # dar tiempo a que salgan los mensajes
    fijada = ', '.join(f'{a}={v:.2f}' for a, v in actual.items())
    nodo.get_logger().warn(f'movimiento detenido en: {fijada}')


# --- Órdenes -------------------------------------------------------------------
# Una orden sabe ejecutarse sobre un nodo ROS ya creado y devuelve un Resultado.

@dataclass(frozen=True)
class OrdenAccion:
    """Enviar un goal ya construido a una acción ROS 2."""

    tipo_accion: object
    nombre_accion: str
    goal: object
    tiempo_max_s: float
    descripcion: str
    exige_brazo_home: bool = False
    revisar: Optional[Callable[[object], Optional[str]]] = None
    al_cancelar: Optional[Callable[[object], None]] = None
    vigilar_odometria: bool = False   # base móvil: parar si la odometría se congela

    def ejecutar(self, nodo, config: dict) -> Resultado:
        vigilar = None
        if self.vigilar_odometria:
            vigilante = VigilanteOdometria(nodo, config)
            problema = vigilante.esperar_viva()
            if problema:
                return error(ODOMETRIA, f'{self.descripcion}: {problema}; no se mueve')
            vigilar = vigilante.problema
        return enviar_accion(nodo, config, self.tipo_accion, self.nombre_accion,
                             self.goal, self.tiempo_max_s, self.descripcion, self.revisar,
                             self.al_cancelar, vigilar)


@dataclass(frozen=True)
class OrdenTrayectoria:
    """Mover articulaciones a posiciones ya validadas, sin superar velocidad_max.

    La duración depende de dónde están ahora: por eso se calcula al ejecutar.
    """

    nombre_accion: str
    articulaciones: Sequence[str]
    objetivo: Sequence[float]
    velocidad_max: float      # rad/s o m/s según la articulación
    duracion_minima_s: float
    descripcion: str
    exige_brazo_home: bool = False
    tolerancia_final: Optional[float] = None  # None: lo decide el controlador

    def ejecutar(self, nodo, config: dict) -> Resultado:
        from control_msgs.action import FollowJointTrajectory
        from control_msgs.msg import JointTolerance
        from trajectory_msgs.msg import JointTrajectoryPoint

        actual = leer_articulaciones(nodo, config, self.articulaciones)
        if actual is None:
            return error(SIN_ESTADO, 'no llega el estado de las articulaciones')
        duracion = duracion_trayectoria([actual[a] for a in self.articulaciones],
                                        self.objetivo, self.velocidad_max,
                                        self.duracion_minima_s)

        goal = FollowJointTrajectory.Goal()
        goal.trajectory.joint_names = list(self.articulaciones)
        goal.trajectory.points = [JointTrajectoryPoint(
            positions=list(self.objetivo), time_from_start=duracion_ros(duracion))]
        if self.tolerancia_final is not None:
            goal.goal_tolerance = [JointTolerance(name=a, position=self.tolerancia_final)
                                   for a in self.articulaciones]
        return enviar_accion(nodo, config, FollowJointTrajectory, self.nombre_accion,
                             goal, duracion + config['tiempo_extra_s'],
                             f'{self.descripcion} en {duracion:.1f} s', revisar_trayectoria)


# --- Punto de entrada común ----------------------------------------------------

def _ejecutar_en_ros(orden, config: dict) -> Resultado:
    import rclpy
    from rclpy.signals import SignalHandlerOptions
    # Sin el manejador de señales de rclpy: con Ctrl+C salta KeyboardInterrupt
    # pero el contexto ROS sigue vivo, y así se puede mandar "parar" o
    # cancelar el goal antes de salir.
    rclpy.init(signal_handler_options=SignalHandlerOptions.NO)
    nodo = rclpy.create_node('primitiva')
    try:
        if getattr(orden, 'exige_brazo_home', False):
            problema = comprobar_brazo_home(nodo, config)
            if problema:
                return problema
        return orden.ejecutar(nodo, config)
    finally:
        nodo.destroy_node()
        rclpy.shutdown()


def ejecutar(preparar: Callable[[object, dict], object], config: Optional[dict] = None,
             **argumentos) -> Resultado:
    """Ejecuta una primitiva desde código (lo usan las skills).

    Mismo camino que la línea de comandos: validación sin ROS, ejecución en ROS
    y Ctrl+C seguro. Los argumentos son los mismos que los del script, por
    nombre: ejecutar(talk.preparar, texto='Hola', idioma=None).
    """
    from types import SimpleNamespace
    config = config or cargar_config()
    try:
        orden = preparar(SimpleNamespace(**argumentos), config)
    except ErrorLimite as e:
        return error(LIMITE, str(e))
    try:
        return _ejecutar_en_ros(orden, config)
    except KeyboardInterrupt:
        return error(FALLO, 'interrumpido por el usuario (Ctrl+C)')


def ejecutar_primitiva(descripcion: str,
                       definir_argumentos: Callable[[argparse.ArgumentParser], None],
                       preparar: Callable[[argparse.Namespace, dict], object]) -> int:
    """Argumentos -> validación (sin ROS) -> ejecución en ROS -> "[CODIGO] mensaje"."""
    parser = argparse.ArgumentParser(description=descripcion)
    definir_argumentos(parser)
    args = parser.parse_args()
    # La validación ocurre ANTES de arrancar ROS: una orden fuera de límites
    # nunca llega a enviarse.
    resultado = ejecutar(preparar, **vars(args))
    print(f'[{resultado.codigo}] {resultado.mensaje}')
    return 0 if resultado.exito else 1


def argumento_velocidad(parser: argparse.ArgumentParser, unidad: str) -> None:
    parser.add_argument('--velocidad', type=float, default=None,
                        help=f'{unidad}; por defecto, el máximo de primitivas.yaml')
