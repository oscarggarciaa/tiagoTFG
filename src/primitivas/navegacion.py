"""Primitiva: ir a una zona con nombre del mapa.

Usa NavigateToPose de Nav2: planifica la ruta en el mapa, esquiva obstáculos con
el costmap y se localiza con AMCL. Las zonas (nombre -> x, y, orientación) están
en el fichero de zonas de primitivas.yaml (base.navegacion.fichero_zonas).
Precondición: brazo en home.

    python3 navegacion.py --lista       # zonas disponibles
    python3 navegacion.py centro

El goal de NavigateToPose no lleva velocidad: se limita con el topic speed_limit
de Nav2, repetido durante toda la navegación. Si nadie lo escucha, NO se navega.
Se usa un árbol de comportamiento propio, sin la recuperación Spin (giraba a 1,0 rad/s).
"""

from dataclasses import dataclass
import math
import os
import time
from typing import Optional

import yaml

from nucleo import (FALLO, ODOMETRIA, SIN_SERVIDOR, ErrorLimite, Resultado, VigilanteOdometria,
                    comprobar_finito, ejecutar_primitiva, enviar_accion, error, esperar, ok,
                    velocidad_efectiva)


# --- Lógica pura (sin ROS) ------------------------------------------------------

def ruta_config(ruta: str) -> str:
    """Rutas del YAML: absolutas tal cual; relativas, desde la carpeta de las primitivas."""
    if os.path.isabs(ruta):
        return ruta
    return os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), ruta))


def cargar_zonas(config: dict) -> dict:
    with open(ruta_config(config['base']['navegacion']['fichero_zonas']),
              encoding='utf-8') as f:
        return yaml.safe_load(f)['zonas']


def validar_zona(nombre: str, zonas: dict) -> dict:
    if nombre not in zonas:
        raise ErrorLimite(f'zona "{nombre}" desconocida. Zonas: ' + ', '.join(zonas))
    zona = zonas[nombre]
    for campo in ('x', 'y', 'yaw_deg'):
        comprobar_finito(f'{nombre}.{campo}', zona[campo])
    return zona


def cuaternio_de_yaw(yaw: float):
    """(z, w) del cuaternio de un giro yaw (rad) sobre el eje vertical."""
    return math.sin(yaw / 2.0), math.cos(yaw / 2.0)


class SeguimientoLlegada:
    """Decide si el robot ya ha llegado o si no avanza.

    Llegado: una zona es un sitio, no un punto exacto. A menos de `tolerancia_m`
    del objetivo se da por llegado (Nav2 pide 0,2 m y orientación exacta; con el
    giro limitado a 0,3 rad/s la aproximación final se eternizaba).
    Atascado: en `sin_progreso_s` el robot ni se desplaza `progreso_min_m` ni gira
    `giro_min_rad`. Se mide el MOVIMIENTO y no el acercamiento: para ir a otra sala
    la ruta puede alejarse un rato del objetivo (rodear una pared, buscar la puerta),
    y girar en el sitio para orientarse también es avanzar.
    """

    def __init__(self, tolerancia_m: float, progreso_min_m: float, sin_progreso_s: float,
                 giro_min_rad: float = math.radians(10.0)):
        self.tolerancia_m = tolerancia_m
        self.progreso_min_m = progreso_min_m
        self.sin_progreso_s = sin_progreso_s
        self.giro_min_rad = giro_min_rad
        self._referencia = None     # (x, y, yaw, instante): última pose desde la que se avanzó

    def actualizar(self, distancia: float, x: float, y: float, yaw: float,
                   ahora: float) -> Optional[str]:
        """distancia al objetivo y pose actual -> 'llegado', 'atascado' o None (sigue)."""
        if distancia <= self.tolerancia_m:
            return 'llegado'
        r = self._referencia
        if (r is None or math.hypot(x - r[0], y - r[1]) >= self.progreso_min_m
                or abs(math.atan2(math.sin(yaw - r[2]), math.cos(yaw - r[2])))
                >= self.giro_min_rad):
            self._referencia = (x, y, yaw, ahora)
        elif ahora - r[3] > self.sin_progreso_s:
            return 'atascado'
        return None


# --- Con ROS ------------------------------------------------------------------------

class LimiteVelocidad:
    """Publica el límite de velocidad de Nav2 (topic speed_limit) y lo REPITE.

    Publicarlo una sola vez no basta: el controlador MPPI vuelve a sus límites
    base al empezar a seguir cada ruta nueva (y Nav2 replanifica a 10 Hz).
    Medido en Gazebo: publicado solo antes del goal, el controlador mandó hasta
    0,77 m/s; repetido cada 0,5 s aún se colaban rampas de ~0,45 m/s al reiniciar
    el seguimiento de ruta. Por eso se repite en cada vuelta del bucle de espera.
    """

    def __init__(self, nodo, topic: str, velocidad: float, periodo_s: float):
        from nav2_msgs.msg import SpeedLimit
        self._pub = nodo.create_publisher(SpeedLimit, topic, 10)
        self._msg = SpeedLimit(percentage=False, speed_limit=velocidad)
        self._topic = topic
        self._periodo = periodo_s
        self._ultimo = None

    def esperar_suscriptor(self, nodo, espera_s: float) -> Optional[str]:
        if esperar(nodo, lambda: self._pub.get_subscription_count() > 0, espera_s):
            return None
        return f'nadie escucha {self._topic}: no se puede limitar la velocidad'

    def publicar_si_toca(self) -> None:
        ahora = time.monotonic()
        if self._ultimo is None or ahora - self._ultimo >= self._periodo:
            self._pub.publish(self._msg)
            self._ultimo = ahora


@dataclass(frozen=True)
class OrdenIrA:
    """Navegar a una pose del mapa con el límite de velocidad SIEMPRE activo.

    Si nadie escucha el límite, no se navega. Mientras se navega (en el bucle de
    espera de enviar_accion): se repite el límite, se vigila la odometría y se
    sigue la distancia al objetivo (llegado / no avanza).
    """

    goal: object
    nombre_accion: str
    tiempo_max_s: float
    descripcion: str
    velocidad_max: float
    topic_limite: str
    periodo_limite_s: float
    tolerancia_llegada_m: float
    progreso_min_m: float
    sin_progreso_s: float
    exige_brazo_home: bool = True

    def ejecutar(self, nodo, config: dict) -> Resultado:
        from nav2_msgs.action import NavigateToPose
        from rclpy.time import Time
        from tf2_ros import Buffer, TransformListener

        limite = LimiteVelocidad(nodo, self.topic_limite, self.velocidad_max,
                                 self.periodo_limite_s)
        problema = limite.esperar_suscriptor(nodo, config['espera_servidor_s'])
        if problema:
            return error(SIN_SERVIDOR, f'{self.descripcion}: {problema}; no se mueve')
        vigilante = VigilanteOdometria(nodo, config)
        problema = vigilante.esperar_viva()
        if problema:
            return error(ODOMETRIA, f'{self.descripcion}: {problema}; no se mueve')

        # Posición en el mapa (AMCL): para saber cuánto falta
        buffer = Buffer()
        escucha_tf = TransformListener(buffer, nodo)  # noqa: F841 - debe vivir mientras navega
        frames = (self.goal.pose.header.frame_id, config['base']['odometria']['frame_base'])
        objetivo = self.goal.pose.pose.position
        seguimiento = SeguimientoLlegada(self.tolerancia_llegada_m, self.progreso_min_m,
                                         self.sin_progreso_s)

        def pose():
            try:
                return buffer.lookup_transform(*frames, Time()).transform
            except Exception:  # noqa: BLE001 - aún no hay TF del mapa
                return None

        def vigilar():
            limite.publicar_si_toca()
            problema_odom = vigilante.problema()
            if problema_odom:
                return problema_odom
            t = pose()
            if t is None:
                return None
            p, q = t.translation, t.rotation
            yaw = math.atan2(2.0 * (q.w * q.z + q.x * q.y), 1.0 - 2.0 * (q.y * q.y + q.z * q.z))
            d = math.hypot(objetivo.x - p.x, objetivo.y - p.y)
            estado = seguimiento.actualizar(d, p.x, p.y, yaw, time.monotonic())
            if estado == 'llegado':
                return ok(f'{self.descripcion}: completado (a {d:.2f} m del punto)')
            if estado == 'atascado':
                return error(FALLO, f'{self.descripcion}: no avanza desde hace '
                                    f'{self.sin_progreso_s:.0f} s (¿camino bloqueado?); '
                                    f'parado a {d:.2f} m del punto')
            return None

        limite.publicar_si_toca()            # ya activo antes de enviar el goal
        esperar(nodo, lambda: False, 0.2)
        return enviar_accion(nodo, config, NavigateToPose, self.nombre_accion, self.goal,
                             self.tiempo_max_s, self.descripcion, vigilar=vigilar)


# --- Primitiva ------------------------------------------------------------------------

def argumentos(parser):
    parser.add_argument('zona', nargs='?', help='nombre de la zona')
    parser.add_argument('--lista', action='store_true', help='mostrar las zonas disponibles')


def preparar(args, config):
    nav = config['base']['navegacion']
    zonas = cargar_zonas(config)
    if args.lista:
        for nombre, z in zonas.items():
            print(f'{nombre}: ({z["x"]}, {z["y"]}) {z["yaw_deg"]}° - {z["descripcion"]}')
        raise SystemExit(0)
    if args.zona is None:
        raise ErrorLimite('falta la zona. Zonas: ' + ', '.join(zonas))
    zona = validar_zona(args.zona, zonas)
    velocidad = velocidad_efectiva(nav['velocidad_max'],
                                   config['base']['limites']['velocidad_lineal_max'])

    from nav2_msgs.action import NavigateToPose
    goal = NavigateToPose.Goal()
    goal.pose.header.frame_id = nav['frame']
    goal.pose.pose.position.x = float(zona['x'])
    goal.pose.pose.position.y = float(zona['y'])
    qz, qw = cuaternio_de_yaw(math.radians(zona['yaw_deg']))
    goal.pose.pose.orientation.z = qz
    goal.pose.pose.orientation.w = qw
    # Árbol propio sin la recuperación Spin (giraba a 1,0 rad/s): ver primitivas.yaml
    goal.behavior_tree = ruta_config(nav['arbol_comportamiento'])

    return OrdenIrA(goal, nav['accion'], nav['tiempo_max_s'],
                    f'ir a {args.zona} a {velocidad:.2f} m/s', velocidad,
                    nav['topic_limite_velocidad'], nav['periodo_limite_s'],
                    nav['tolerancia_llegada_m'], nav['progreso_min_m'], nav['sin_progreso_s'])


if __name__ == '__main__':
    raise SystemExit(ejecutar_primitiva('Va a una zona con nombre del mapa', argumentos,
                                        preparar))
