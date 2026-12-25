"""Gira sobre sí mismo. Positivo = izquierda, negativo = derecha.

La base es diferencial: no se mueve de lado. "Ir a la derecha" es
girar -90 y luego avanzar.

Uso (dentro del contenedor, con `source /opt/pal/alum/setup.bash`):
    python3 src/primitivas/girar.py 90
    python3 src/primitivas/girar.py -45

OJO: en Humble, la acción Spin de Nav2 NO acepta velocidad. Gira a la
velocidad configurada en el behavior_server del robot (max_rotational_vel),
no a la de primitivas.yaml. Aquí la velocidad solo sirve para calcular el
tiempo máximo permitido. Comprobar ese valor en el robot real antes de usarlo.
"""

from comun import _duracion, ejecutar_primitiva, validar_giro


def preparar(grados, velocidad, limites, config):
    from nav2_msgs.action import Spin
    orden = validar_giro(grados, velocidad, limites)
    goal = Spin.Goal()
    goal.target_yaw = orden.angulo_rad
    goal.time_allowance = _duracion(orden.tiempo_max_s)
    return Spin, 'girar', goal, orden.tiempo_max_s, f'girar {grados:.0f}°'


if __name__ == '__main__':
    raise SystemExit(ejecutar_primitiva(
        'Gira sobre sí mismo', 'grados (+ izquierda, - derecha)', preparar))
