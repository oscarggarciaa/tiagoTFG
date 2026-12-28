"""Primitiva: subir o bajar el torso a una altura absoluta.

    python3 torso.py 0.30     # torso arriba (máximo 0.35 m)
    python3 torso.py 0.0      # torso abajo del todo
    python3 torso.py 0.15 --velocidad 0.02

OJO: bajar el torso con el brazo extendido puede chocar con la base o con
una mesa. Con el brazo en home se ha comprobado (MoveIt) que baja hasta 0 sin
contactos.
"""

from nucleo import OrdenTrayectoria, argumento_velocidad, ejecutar_primitiva, validar_rango, \
    velocidad_efectiva


def argumentos(parser):
    parser.add_argument('altura', type=float, help='altura del torso (m)')
    argumento_velocidad(parser, 'm/s')


def preparar(args, config):
    c = config['torso']
    altura = validar_rango('altura del torso', args.altura, c['minimo'], c['maximo'], ' m')
    v = velocidad_efectiva(args.velocidad, c['velocidad_max'])
    return OrdenTrayectoria(c['accion'], [c['articulacion']], [altura], v,
                            c['duracion_minima_s'], f'torso a {altura:.2f} m')


if __name__ == '__main__':
    raise SystemExit(ejecutar_primitiva('Mueve el torso a una altura', argumentos, preparar))
