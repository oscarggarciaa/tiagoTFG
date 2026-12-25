"""Avanza en línea recta.

Uso (dentro del contenedor, con `source /opt/pal/alum/setup.bash`):
    python3 src/primitivas/avanzar.py 0.5
    python3 src/primitivas/avanzar.py 0.5 --velocidad 0.1
"""

from comun import _duracion, ejecutar_primitiva, validar_lineal


def preparar(metros, velocidad, limites, config):
    from nav2_msgs.action import DriveOnHeading
    orden = validar_lineal(metros, velocidad, limites)
    goal = DriveOnHeading.Goal()
    goal.target.x = orden.distancia
    goal.speed = orden.velocidad
    goal.time_allowance = _duracion(orden.tiempo_max_s)
    texto = f'avanzar {orden.distancia:.2f} m a {orden.velocidad:.2f} m/s'
    return DriveOnHeading, 'avanzar', goal, orden.tiempo_max_s, texto


if __name__ == '__main__':
    raise SystemExit(ejecutar_primitiva('Avanza en línea recta', 'metros', preparar))
