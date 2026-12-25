"""Retrocede en línea recta (sin girarse).

Uso (dentro del contenedor, con `source /opt/pal/alum/setup.bash`):
    python3 src/primitivas/retroceder.py 0.3
    python3 src/primitivas/retroceder.py 0.3 --velocidad 0.1

OJO: el láser del TIAGo mira hacia delante; hacia atrás se ve poco.
"""

from comun import _duracion, ejecutar_primitiva, validar_lineal


def preparar(metros, velocidad, limites, config):
    from nav2_msgs.action import BackUp
    orden = validar_lineal(metros, velocidad, limites)
    goal = BackUp.Goal()
    goal.target.x = orden.distancia
    goal.speed = orden.velocidad
    goal.time_allowance = _duracion(orden.tiempo_max_s)
    texto = f'retroceder {orden.distancia:.2f} m a {orden.velocidad:.2f} m/s'
    return BackUp, 'retroceder', goal, orden.tiempo_max_s, texto


if __name__ == '__main__':
    raise SystemExit(ejecutar_primitiva('Retrocede en línea recta', 'metros', preparar))
