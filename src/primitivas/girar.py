"""Primitiva: girar sobre sí mismo.

Control propio por cmd_vel + TF odom -> base_footprint (no usa /spin de Nav2:
ignoraba la velocidad pedida y se pasaba ~25°). En PAL el frame odom lo
publica la odometría láser, más fiable que las ruedas (que patinan al girar).
- Velocidad máxima: la de primitivas.yaml (<= 0,3 rad/s).
- Frena de forma progresiva en los últimos grados.
- Al terminar, por error o con Ctrl+C, SIEMPRE manda velocidad 0.
- Si la odometría deja de actualizarse (> 0,5 s), se para: girar a ciegas no.
- No comprueba colisiones: la base del TIAGo es redonda y gira sobre su
  centro, pero no girar con el brazo fuera (precondición: brazo en home).

    python3 girar.py 90      # 90° a la izquierda (antihorario)
    python3 girar.py -45     # 45° a la derecha
"""

from dataclasses import dataclass
import math
import time
from typing import Optional

from nucleo import (FALLO, ODOMETRIA, TIMEOUT, Resultado, VigilanteOdometria,
                    argumento_velocidad, error, ejecutar_primitiva, esperar, limites_base, ok,
                    validar_giro)


# --- Lógica pura ---------------------------------------------------------------

def normalizar(angulo: float) -> float:
    """Ángulo en (-pi, pi]."""
    return math.atan2(math.sin(angulo), math.cos(angulo))


def yaw_de_cuaternio(q) -> float:
    return math.atan2(2.0 * (q.w * q.z + q.x * q.y), 1.0 - 2.0 * (q.y * q.y + q.z * q.z))


def velocidad_giro(restante: float, v_max: float, v_min: float, zona_frenado: float) -> float:
    """Velocidad con signo: máxima lejos del objetivo, baja lineal dentro de la zona de frenado."""
    v = v_max * min(1.0, abs(restante) / zona_frenado)
    return math.copysign(max(v, v_min), restante)


# --- Orden ----------------------------------------------------------------------

@dataclass(frozen=True)
class OrdenGirar:
    angulo_rad: float
    velocidad: float
    tiempo_max_s: float
    descripcion: str
    exige_brazo_home: bool = True

    def ejecutar(self, nodo, config: dict) -> Resultado:
        from geometry_msgs.msg import Twist
        import rclpy

        p = config['base']['giro']
        odometria = VigilanteOdometria(nodo, config)
        pub = nodo.create_publisher(Twist, p['topic_cmd_vel'], 10)

        def yaw_actual() -> Optional[float]:
            """Orientación de la base en el frame odom (odometría láser en PAL)."""
            t = odometria.transformada()
            return None if t is None else yaw_de_cuaternio(t.transform.rotation)

        def mandar(w: float) -> None:
            t = Twist()
            t.angular.z = w
            pub.publish(t)

        problema = odometria.esperar_viva()
        if problema:
            return error(ODOMETRIA, f'{self.descripcion}: {problema}; no se mueve')

        tolerancia = math.radians(p['tolerancia_deg'])
        zona = math.radians(p['zona_frenado_deg'])
        periodo = 1.0 / p['frecuencia_hz']
        tiempo_max = self.tiempo_max_s * p['factor_tiempo']
        reloj = time.monotonic
        inicio = reloj()
        previo = yaw_actual()
        girado = 0.0          # acumulado con signo: soporta pasar por ±180°
        ultimo_avance = (inicio, 0.0)   # (instante, girado) del último progreso real
        nodo.get_logger().info(f'Ejecutando: {self.descripcion}')
        try:
            while True:
                restante = self.angulo_rad - girado
                # Llegado, o pasado (no se corrige girando al revés: se informa)
                if abs(restante) < tolerancia or restante * self.angulo_rad < 0:
                    break
                ahora = reloj()
                problema = odometria.problema()
                if problema:
                    return error(ODOMETRIA, f'{self.descripcion}: {problema}; parado '
                                            f'(girado {math.degrees(girado):.1f}°)')
                if ahora - inicio > tiempo_max:
                    return error(TIMEOUT, f'{self.descripcion}: no terminó a tiempo '
                                          f'(girado {math.degrees(girado):.1f}°)')
                if abs(girado - ultimo_avance[1]) > math.radians(0.5):
                    ultimo_avance = (ahora, girado)
                elif ahora - ultimo_avance[0] > p['sin_avance_s']:
                    return error(FALLO, f'{self.descripcion}: la base no gira '
                                        f'(¿bloqueada?); girado {math.degrees(girado):.1f}°')

                mandar(velocidad_giro(restante, self.velocidad, p['velocidad_min'], zona))
                siguiente = ahora + periodo
                while reloj() < siguiente:          # publicar a frecuencia fija
                    rclpy.spin_once(nodo, timeout_sec=max(0.0, siguiente - reloj()))
                yaw = yaw_actual()
                if yaw is not None:
                    girado += normalizar(yaw - previo)
                    previo = yaw
        except Exception as e:  # noqa: BLE001 - cualquier fallo debe parar la base
            return error(FALLO, f'{self.descripcion}: {e}')
        finally:
            for _ in range(5):        # varias veces: que el twist_mux lo reciba seguro
                mandar(0.0)
                rclpy.spin_once(nodo, timeout_sec=0.02)

        # Medir dónde se ha quedado de verdad tras frenar
        esperar(nodo, lambda: False, 0.5)
        yaw = yaw_actual()
        if yaw is not None:
            girado += normalizar(yaw - previo)
        return ok(f'{self.descripcion}: completado (girado {math.degrees(girado):.1f}°)')


def argumentos(parser):
    parser.add_argument('grados', type=float,
                        help='ángulo de giro (positivo = izquierda, negativo = derecha)')
    argumento_velocidad(parser, 'rad/s')


def preparar(args, config):
    orden = validar_giro(args.grados, args.velocidad, limites_base(config))
    return OrdenGirar(orden.angulo_rad, orden.velocidad, orden.tiempo_max_s,
                      f'girar {math.degrees(orden.angulo_rad):.1f}° a {orden.velocidad:.2f} rad/s')


if __name__ == '__main__':
    raise SystemExit(ejecutar_primitiva('Gira sobre sí mismo', argumentos, preparar))
