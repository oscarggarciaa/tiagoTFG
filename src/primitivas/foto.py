"""Primitiva: hacer una foto con la cámara de la cabeza (solo lectura).

Guarda la imagen RGB en PNG e informa de la distancia al centro de la imagen
(cámara de profundidad: fiable entre ~0,4 y 2 m).

    python3 foto.py                       # /tmp/foto_<fecha>.png
    python3 foto.py --salida mesa.png

No mueve nada.
"""

from dataclasses import dataclass
import math
import os
import time

from nucleo import SIN_ESTADO, FALLO, Resultado, error, ejecutar_primitiva, esperar, ok


def distancia_centro(profundidad, radio: int = 5):
    """Mediana de la profundidad (m) en un cuadrado del centro, ignorando NaN/0/inf."""
    import numpy as np
    alto, ancho = profundidad.shape[:2]
    cy, cx = alto // 2, ancho // 2
    zona = profundidad[cy - radio:cy + radio + 1, cx - radio:cx + radio + 1].astype(float)
    if profundidad.dtype == np.uint16:
        zona = zona / 1000.0       # 16UC1 viene en milímetros; 32FC1 ya en metros
    validos = zona[np.isfinite(zona) & (zona > 0)]
    return float(np.median(validos)) if validos.size else math.nan


@dataclass(frozen=True)
class OrdenFoto:
    ruta: str
    descripcion: str = 'foto'

    def ejecutar(self, nodo, config: dict) -> Resultado:
        import cv2
        from cv_bridge import CvBridge
        from sensor_msgs.msg import Image

        c = config['camara']
        recibido = {}
        subs = [nodo.create_subscription(Image, c['topic_rgb'],
                                         lambda m: recibido.setdefault('rgb', m), 1),
                nodo.create_subscription(Image, c['topic_profundidad'],
                                         lambda m: recibido.setdefault('prof', m), 1)]
        try:
            if not esperar(nodo, lambda: 'rgb' in recibido and 'prof' in recibido,
                           config['espera_datos_s'] * 2):
                return error(SIN_ESTADO, f'no llegan imágenes de {c["topic_rgb"]} '
                                         f'y {c["topic_profundidad"]}')
        finally:
            for s in subs:
                nodo.destroy_subscription(s)

        puente = CvBridge()
        imagen = puente.imgmsg_to_cv2(recibido['rgb'], desired_encoding='bgr8')
        profundidad = puente.imgmsg_to_cv2(recibido['prof'], desired_encoding='passthrough')
        if not cv2.imwrite(self.ruta, imagen):
            return error(FALLO, f'no se pudo guardar {self.ruta}')
        d = distancia_centro(profundidad)
        texto_d = f'{d:.2f} m' if math.isfinite(d) else 'sin dato (muy cerca o muy lejos)'
        alto, ancho = imagen.shape[:2]
        datos = {'ruta': self.ruta, 'distancia_centro_m': d if math.isfinite(d) else None}
        return ok(f'foto {ancho}x{alto} guardada en {self.ruta}; '
                  f'distancia al centro: {texto_d}', datos)


def argumentos(parser):
    parser.add_argument('--salida', default=None, help='ruta del PNG')


def preparar(args, config):
    nombre = time.strftime('foto_%Y%m%d_%H%M%S.png')
    ruta = getattr(args, 'salida', None) or os.path.join(config['camara']['carpeta_fotos'], nombre)
    return OrdenFoto(os.path.abspath(ruta))


if __name__ == '__main__':
    raise SystemExit(ejecutar_primitiva('Hace una foto con la cámara de la cabeza',
                                        argumentos, preparar))
