"""Primitiva: avanzar en línea recta.

Usa el behavior DriveOnHeading de Nav2, que se para si ve un obstáculo.
Precondición: brazo en home.

    python3 avanzar.py 0.5                  # 0,5 m a la velocidad máxima
    python3 avanzar.py 0.3 --velocidad 0.1
"""

from nucleo import (OrdenAccion, argumento_velocidad, duracion_ros, ejecutar_primitiva,
                    limites_base, validar_lineal)


def argumentos(parser):
    parser.add_argument('metros', type=float, help='distancia a avanzar (m)')
    argumento_velocidad(parser, 'm/s')


def preparar(args, config):
    from nav2_msgs.action import DriveOnHeading
    orden = validar_lineal(args.metros, args.velocidad, limites_base(config))
    goal = DriveOnHeading.Goal()
    goal.target.x = orden.distancia
    goal.speed = orden.velocidad
    goal.time_allowance = duracion_ros(orden.tiempo_max_s)
    return OrdenAccion(DriveOnHeading, config['base']['accion_avanzar'], goal,
                       orden.tiempo_max_s,
                       f'avanzar {orden.distancia:.2f} m a {orden.velocidad:.2f} m/s',
                       exige_brazo_home=True, vigilar_odometria=True)


if __name__ == '__main__':
    raise SystemExit(ejecutar_primitiva('Avanza en línea recta', argumentos, preparar))
