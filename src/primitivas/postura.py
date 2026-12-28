"""Primitiva: llevar brazo/torso/cabeza a una postura predefinida de PAL.

Usa play_motion2. Solo se aceptan las posturas de la lista blanca de
primitivas.yaml (postura.permitidas).

    python3 postura.py home          # brazo recogido: obligatorio antes de mover la base
    python3 postura.py offer         # ofrecer lo que lleva en la pinza
    python3 postura.py --lista

play_motion2 planifica con MoveIt (skip_planning = False) para llegar al
primer punto del movimiento sin chocar consigo mismo.

Con Ctrl+C (o TIMEOUT) se cancela el goal Y se fijan los controladores en la
posición actual: cancelar play_motion2 solo no para el brazo.
"""

from nucleo import ErrorLimite, OrdenAccion, ejecutar_primitiva, mantener_posicion


def validar_postura(nombre: str, permitidas) -> str:
    if nombre not in permitidas:
        raise ErrorLimite(f'postura "{nombre}" no permitida. Permitidas: {", ".join(permitidas)}')
    return nombre


def argumentos(parser):
    parser.add_argument('nombre', nargs='?', help='nombre de la postura')
    parser.add_argument('--lista', action='store_true', help='mostrar las posturas permitidas')


def preparar(args, config):
    from play_motion2_msgs.action import PlayMotion2
    c = config['postura']
    if args.lista:
        print('Posturas permitidas: ' + ', '.join(c['permitidas']))
        raise SystemExit(0)
    if args.nombre is None:
        raise ErrorLimite('falta el nombre. Permitidas: ' + ', '.join(c['permitidas']))
    nombre = validar_postura(args.nombre, c['permitidas'])
    goal = PlayMotion2.Goal(motion_name=nombre, skip_planning=False)
    return OrdenAccion(PlayMotion2, c['accion'], goal, c['tiempo_max_s'],
                       f'postura {nombre}',
                       revisar=lambda r: None if r.success else (r.error or 'play_motion2 falló'),
                       al_cancelar=lambda nodo: mantener_posicion(nodo, config,
                                                                  c['controladores']))


if __name__ == '__main__':
    raise SystemExit(ejecutar_primitiva('Lleva el robot a una postura predefinida',
                                        argumentos, preparar))
