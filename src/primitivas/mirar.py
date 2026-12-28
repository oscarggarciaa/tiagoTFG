"""Primitiva: orientar la cabeza (y con ella la cámara).

Ángulos absolutos en grados respecto a mirar al frente:
- pan:  positivo = izquierda, negativo = derecha
- tilt: positivo = arriba,    negativo = abajo

    python3 mirar.py 0 0        # al frente
    python3 mirar.py 0 -40      # mirar a la mesa / al suelo cercano
    python3 mirar.py 45 0       # mirar a la izquierda

Más adelante, la skill look_at(punto 3D) usará /head_controller/point_head_action
(existe en el robot real, no en la simulación).
"""

import math

from nucleo import OrdenTrayectoria, argumento_velocidad, ejecutar_primitiva, validar_rango, \
    velocidad_efectiva


def argumentos(parser):
    parser.add_argument('pan', type=float, help='grados: + izquierda, - derecha')
    parser.add_argument('tilt', type=float, help='grados: + arriba, - abajo')
    argumento_velocidad(parser, 'rad/s')


def preparar(args, config):
    c = config['cabeza']
    pan = validar_rango('pan', args.pan, *c['pan_deg'], '°')
    tilt = validar_rango('tilt', args.tilt, *c['tilt_deg'], '°')
    v = velocidad_efectiva(args.velocidad, c['velocidad_max'])
    # Mismo convenio que el robot: head_2_joint negativo = abajo (head_down de
    # PAL deja head_2 en -0.4); head_1_joint positivo = izquierda.
    objetivo = [math.radians(pan), math.radians(tilt)]
    return OrdenTrayectoria(c['accion'], c['articulaciones'], objetivo, v,
                            c['duracion_minima_s'], f'mirar pan {pan:.0f}° tilt {tilt:.0f}°')


if __name__ == '__main__':
    raise SystemExit(ejecutar_primitiva('Orienta la cabeza', argumentos, preparar))
