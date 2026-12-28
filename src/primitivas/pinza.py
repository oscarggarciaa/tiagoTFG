"""Primitiva: abrir o cerrar la pinza paralela de 2 dedos.

    python3 pinza.py abrir
    python3 pinza.py cerrar
    python3 pinza.py 0.04      # apertura entre dedos en metros (0 - 0.09)

Al cerrar sobre un objeto los dedos se quedan en el ancho del objeto y no
llegan al objetivo: se acepta (tolerancia_m en primitivas.yaml). Saber si el
objeto está bien cogido será trabajo de la skill pick, no de esta primitiva.
"""

from nucleo import OrdenTrayectoria, ErrorLimite, argumento_velocidad, ejecutar_primitiva, \
    validar_rango, velocidad_efectiva


def apertura_pedida(texto: str, apertura_max: float) -> float:
    """'abrir' -> máxima, 'cerrar' -> 0, número -> ese número validado."""
    if texto == 'abrir':
        return apertura_max
    if texto == 'cerrar':
        return 0.0
    try:
        valor = float(texto)
    except ValueError:
        raise ErrorLimite(f'"{texto}" no es abrir, cerrar ni una apertura en metros')
    return validar_rango('apertura', valor, 0.0, apertura_max, ' m')


def argumentos(parser):
    parser.add_argument('apertura', help='abrir | cerrar | metros entre dedos')
    argumento_velocidad(parser, 'm/s por dedo')


def preparar(args, config):
    c = config['pinza']
    apertura = apertura_pedida(args.apertura, c['apertura_max'])
    v = velocidad_efectiva(args.velocidad, c['velocidad_max'])
    dedo = apertura / 2.0   # cada dedo se mueve la mitad
    return OrdenTrayectoria(c['accion'], c['articulaciones'], [dedo, dedo], v,
                            c['duracion_minima_s'], f'pinza a {apertura * 100:.1f} cm',
                            tolerancia_final=c['tolerancia_m'])


if __name__ == '__main__':
    raise SystemExit(ejecutar_primitiva('Abre o cierra la pinza', argumentos, preparar))
