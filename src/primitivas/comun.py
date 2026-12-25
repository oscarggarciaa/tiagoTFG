"""Código común de las primitivas de la base móvil del TIAGo.

- Validación de seguridad (lógica pura, sin ROS): distancias, ángulos y
  velocidades contra los límites de primitivas.yaml.
- Precondición: la base solo se mueve con el brazo recogido (home).
- Cliente genérico de los behaviors de Nav2, que comprueban colisiones
  con el costmap (en simulación: lanzar Gazebo con navigation:=True).

Política de límites:
- Distancias y ángulos fuera de rango se RECHAZAN: mover menos de lo pedido
  sin avisar haría creer al planificador que ha llegado donde no está.
- Velocidades por encima del máximo se RECORTAN: ir más despacio es seguro.
"""

import argparse
from dataclasses import dataclass
import math
import os
from typing import Callable, Dict, Mapping, Optional, Tuple

import yaml

RUTA_CONFIG = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'primitivas.yaml')


# --- Resultado uniforme --------------------------------------------------------

OK = 'OK'
LIMITE = 'LIMITE'                        # orden fuera de los límites de seguridad
BRAZO_NO_RECOGIDO = 'BRAZO_NO_RECOGIDO'  # el brazo no está en home
SIN_ESTADO = 'SIN_ESTADO'                # no llega /joint_states
SIN_SERVIDOR = 'SIN_SERVIDOR'            # la acción de Nav2 no está disponible
RECHAZADO = 'RECHAZADO'                  # Nav2 rechazó el goal
TIMEOUT = 'TIMEOUT'                      # no terminó a tiempo (se cancela)
FALLO = 'FALLO'                          # Nav2 abortó (p. ej., obstáculo)


@dataclass(frozen=True)
class Resultado:
    exito: bool
    codigo: str
    mensaje: str


def ok(mensaje: str) -> Resultado:
    return Resultado(True, OK, mensaje)


def error(codigo: str, mensaje: str) -> Resultado:
    return Resultado(False, codigo, mensaje)


# --- Límites (lógica pura) -----------------------------------------------------

class ErrorLimite(ValueError):
    """Orden de movimiento fuera de los límites de seguridad."""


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


def _comprobar_finito(nombre: str, valor: float) -> None:
    if not math.isfinite(valor):
        raise ErrorLimite(f'{nombre} no es un número finito: {valor}')


def _velocidad_efectiva(pedida: Optional[float], maxima: float) -> float:
    if pedida is None:
        return maxima
    _comprobar_finito('velocidad', pedida)
    if pedida <= 0.0:
        raise ErrorLimite(f'la velocidad debe ser positiva (recibido {pedida})')
    return min(pedida, maxima)


def validar_lineal(distancia: float, velocidad: Optional[float],
                   limites: LimitesBase) -> OrdenLineal:
    """Valida un avance o retroceso. La dirección la decide quien llama."""
    _comprobar_finito('distancia', distancia)
    if distancia <= 0.0:
        raise ErrorLimite(f'la distancia debe ser positiva (recibido {distancia} m)')
    if distancia > limites.distancia_max:
        raise ErrorLimite(
            f'distancia {distancia} m supera el máximo de {limites.distancia_max} m')
    v = _velocidad_efectiva(velocidad, limites.velocidad_lineal_max)
    return OrdenLineal(distancia, v, distancia / v + limites.tiempo_extra_s)


def validar_giro(angulo_deg: float, velocidad: Optional[float],
                 limites: LimitesBase) -> OrdenGiro:
    """Valida un giro en grados (positivo = izquierda, negativo = derecha)."""
    _comprobar_finito('ángulo', angulo_deg)
    if angulo_deg == 0.0:
        raise ErrorLimite('el ángulo de giro no puede ser 0')
    if abs(angulo_deg) > limites.angulo_max_deg:
        raise ErrorLimite(
            f'ángulo {angulo_deg}° supera el máximo de {limites.angulo_max_deg}°')
    v = _velocidad_efectiva(velocidad, limites.velocidad_angular_max)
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


# --- Configuración -------------------------------------------------------------

def cargar_config(ruta: str = RUTA_CONFIG) -> dict:
    with open(ruta, encoding='utf-8') as f:
        return yaml.safe_load(f)


def limites_desde_config(config: dict) -> LimitesBase:
    return LimitesBase(**config['limites'])


# --- Cliente ROS de los behaviors de Nav2 --------------------------------------
# Los imports de ROS van aquí dentro para que la lógica pura se pueda usar
# (y probar) sin tener ROS cargado.

def _duracion(segundos: float):
    from builtin_interfaces.msg import Duration
    entero = int(segundos)
    return Duration(sec=entero, nanosec=int((segundos - entero) * 1e9))


def _ejecutar_en_ros(config: dict, tipo_accion, clave_accion: str, goal,
                     tiempo_max_s: float, descripcion: str) -> Resultado:
    from action_msgs.msg import GoalStatus
    import rclpy
    from rclpy.action import ActionClient
    from sensor_msgs.msg import JointState

    home = dict(zip(config['brazo_home']['articulaciones'],
                    config['brazo_home']['posiciones']))
    tolerancia = config['brazo_home']['tolerancia_rad']
    espera_servidor = config['espera_servidor_s']
    nombre_accion = config['acciones'][clave_accion]

    rclpy.init()
    nodo = rclpy.create_node('primitiva_' + clave_accion)
    articulaciones: Dict[str, float] = {}
    nodo.create_subscription(
        JointState, config['topic_joint_states'],
        lambda msg: articulaciones.update(zip(msg.name, msg.position)), 10)
    try:
        # 1. Precondición de seguridad: brazo en home
        fin = nodo.get_clock().now().nanoseconds + int(config['espera_joint_states_s'] * 1e9)
        while not all(a in articulaciones for a in home):
            if nodo.get_clock().now().nanoseconds > fin:
                return error(SIN_ESTADO, 'no llega el estado de las articulaciones')
            rclpy.spin_once(nodo, timeout_sec=0.1)
        if not brazo_recogido(articulaciones, home, tolerancia):
            return error(BRAZO_NO_RECOGIDO,
                         'el brazo no está en home: ejecuta "home" antes de mover la base')

        # 2. Servidor de la acción disponible
        cliente = ActionClient(nodo, tipo_accion, nombre_accion)
        if not cliente.wait_for_server(timeout_sec=espera_servidor):
            return error(SIN_SERVIDOR, f'la acción {nombre_accion} no está disponible '
                                       '(¿Nav2 arrancado? En simulación: navigation:=True)')

        # 3. Enviar el goal y esperar el resultado
        nodo.get_logger().info(f'Ejecutando: {descripcion}')
        futuro_goal = cliente.send_goal_async(goal)
        rclpy.spin_until_future_complete(nodo, futuro_goal, timeout_sec=espera_servidor)
        handle = futuro_goal.result()
        if handle is None or not handle.accepted:
            return error(RECHAZADO, f'{descripcion}: goal rechazado')

        futuro_res = handle.get_result_async()
        rclpy.spin_until_future_complete(
            nodo, futuro_res, timeout_sec=tiempo_max_s + espera_servidor)
        if not futuro_res.done():
            handle.cancel_goal_async()
            rclpy.spin_once(nodo, timeout_sec=0.5)
            return error(TIMEOUT, f'{descripcion}: no terminó a tiempo, cancelado')

        estado = futuro_res.result().status
        if estado == GoalStatus.STATUS_SUCCEEDED:
            return ok(f'{descripcion}: completado')
        return error(FALLO, f'{descripcion}: terminó con estado {estado} '
                            '(posible obstáculo o error de Nav2)')
    finally:
        nodo.destroy_node()
        rclpy.shutdown()


# Una primitiva concreta solo define cómo pasar de (valor, velocidad) a un goal.
Preparar = Callable[[float, Optional[float], LimitesBase, dict],
                    Tuple[object, str, object, float, str]]


def ejecutar_primitiva(descripcion: str, ayuda_valor: str, preparar: Preparar) -> int:
    """Punto de entrada común: argumentos, validación y ejecución en ROS."""
    parser = argparse.ArgumentParser(description=descripcion)
    parser.add_argument('valor', type=float, help=ayuda_valor)
    parser.add_argument('--velocidad', type=float, default=None,
                        help='m/s o rad/s; por defecto, el máximo de primitivas.yaml')
    args = parser.parse_args()

    config = cargar_config()
    try:
        # La validación ocurre ANTES de arrancar ROS: una orden fuera de
        # límites nunca llega a enviarse.
        tipo, clave, goal, tiempo_max_s, texto = preparar(
            args.valor, args.velocidad, limites_desde_config(config), config)
    except ErrorLimite as e:
        resultado = error(LIMITE, str(e))
    else:
        resultado = _ejecutar_en_ros(config, tipo, clave, goal, tiempo_max_s, texto)

    print(f'[{resultado.codigo}] {resultado.mensaje}')
    return 0 if resultado.exito else 1
