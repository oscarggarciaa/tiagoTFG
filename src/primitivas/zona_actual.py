"""Herramienta para marcar zonas (SOLO LECTURA: no mueve nada).

Imprime la posición actual del robot en el mapa en el formato del fichero de
zonas. Uso: llevar el robot al sitio (con navegacion.py, el mando o RViz) y ejecutar

    python3 zona_actual.py mesa_1

Después, pegar la salida en el fichero de zonas y escribir la descripción.
"""

import argparse
import math

from nucleo import cargar_config, esperar


def main() -> int:
    parser = argparse.ArgumentParser(description='Posición actual del robot como zona')
    parser.add_argument('nombre', nargs='?', default='nueva_zona', help='nombre de la zona')
    args = parser.parse_args()

    import rclpy
    from rclpy.time import Time
    from tf2_ros import Buffer, TransformListener

    config = cargar_config()
    frame_mapa = config['base']['navegacion']['frame']
    frame_base = config['base']['odometria']['frame_base']

    rclpy.init()
    nodo = rclpy.create_node('zona_actual')
    buffer = Buffer()
    TransformListener(buffer, nodo)
    try:
        hay = esperar(nodo, lambda: buffer.can_transform(frame_mapa, frame_base, Time()),
                      config['espera_servidor_s'])
        if not hay:
            print(f'[SIN_ESTADO] no hay TF {frame_mapa} -> {frame_base} '
                  '(¿Nav2/AMCL en marcha y el robot localizado?)')
            return 1
        t = buffer.lookup_transform(frame_mapa, frame_base, Time()).transform
        q = t.rotation
        yaw = math.atan2(2.0 * (q.w * q.z + q.x * q.y), 1.0 - 2.0 * (q.y * q.y + q.z * q.z))
        print(f'  {args.nombre}:\n'
              f'    x: {t.translation.x:.2f}\n'
              f'    y: {t.translation.y:.2f}\n'
              f'    yaw_deg: {math.degrees(yaw):.1f}\n'
              f'    descripcion: ESCRIBE AQUÍ QUÉ ES ESTE SITIO')
        return 0
    finally:
        nodo.destroy_node()
        rclpy.shutdown()


if __name__ == '__main__':
    raise SystemExit(main())
