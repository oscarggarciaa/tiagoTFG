"""Primitiva: retroceder en línea recta.

Usa el behavior BackUp de Nav2, que se para si ve un obstáculo.
OJO: el láser va delante; detrás el robot ve poco. Distancias cortas.
Precondición: brazo en home.

    python3 retroceder.py 0.3
"""

from nucleo import (OrdenAccion, argumento_velocidad, duracion_ros, ejecutar_primitiva,
                    limites_base, validar_lineal)


def argumentos(parser):
    parser.add_argument('metros', type=float, help='distancia a retroceder (m, positiva)')
    argumento_velocidad(parser, 'm/s')


def preparar(args, config):
    from nav2_msgs.action import BackUp
    orden = validar_lineal(args.metros, args.velocidad, limites_base(config))
    goal = BackUp.Goal()
    goal.target.x = orden.distancia   # BackUp aplica -fabs(): siempre va hacia atrás
    goal.speed = orden.velocidad
    goal.time_allowance = duracion_ros(orden.tiempo_max_s)
    return OrdenAccion(BackUp, config['base']['accion_retroceder'], goal,
                       orden.tiempo_max_s,
                       f'retroceder {orden.distancia:.2f} m a {orden.velocidad:.2f} m/s',
                       exige_brazo_home=True, vigilar_odometria=True)


if __name__ == '__main__':
    raise SystemExit(ejecutar_primitiva('Retrocede en línea recta', argumentos, preparar))
