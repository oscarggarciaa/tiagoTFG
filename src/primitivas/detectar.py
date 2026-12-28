"""Primitiva: buscar objetos con la cámara de la cabeza y situarlos en 3D (solo lectura).

Detector 2D de vocabulario abierto (YOLO-World): se le dice con texto en inglés QUÉ
buscar ("chips can", "red mug") y devuelve cajas en la imagen RGB. Para cada caja:
1. la imagen de profundidad da la distancia (mediana del centro de la caja),
2. la calibración de la cámara (camera_info) convierte píxel + distancia en un punto 3D,
3. tf2 pasa ese punto al frame de la base y al del mapa.

    python3 detectar.py "chips can"
    python3 detectar.py "chips can, green cube"     # varios a la vez
    python3 detectar.py cup --modelo yolo           # YOLO normal (80 clases de COCO)

Guarda una imagen con las cajas dibujadas. No mueve nada.

El modelo (torch, ultralytics, CLIP) está instalado aparte, en la carpeta de
python.rutas_extra de primitivas.yaml (ver nucleo.py). Cargarlo tarda unos segundos:
se guarda en memoria y el planificador lo reutiliza entre órdenes.
"""

from dataclasses import dataclass
import math
import os
import re
import time
from typing import List, Optional, Sequence, Tuple

from nucleo import (LIMITE, SIN_ESTADO, ErrorLimite, Resultado, ejecutar_primitiva, error,
                    esperar, ok)

Caja = Tuple[int, int, int, int]        # x1, y1, x2, y2 en píxeles
Punto = Tuple[float, float, float]


# --- Lógica pura (sin ROS ni modelo) ------------------------------------------------

_PALABRAS = re.compile(r"^[a-z0-9][a-z0-9 '\-]*$")


def parsear_objetos(texto: str, max_objetos: int, max_caracteres: int) -> List[str]:
    """'Chips can, green cube' -> ['chips can', 'green cube'].

    En inglés y solo letras, números, espacios, guion y apóstrofo: es lo que entiende
    el modelo de texto (CLIP) y así nada raro llega al detector.
    """
    if texto is None or not texto.strip():
        raise ErrorLimite('falta qué buscar (en inglés, p. ej. "cup" o "red mug")')
    if len(texto) > max_caracteres:
        raise ErrorLimite(f'texto demasiado largo ({len(texto)} > {max_caracteres} caracteres)')
    if not texto.isprintable():
        raise ErrorLimite('el texto tiene caracteres de control (saltos de línea, tabuladores)')
    objetos = []
    for parte in texto.split(','):
        nombre = ' '.join(parte.lower().split())
        if not nombre:
            continue
        if not _PALABRAS.match(nombre):
            raise ErrorLimite(f'"{nombre}" no vale: en inglés, solo letras, números y espacios')
        if nombre not in objetos:
            objetos.append(nombre)
    if not objetos:
        raise ErrorLimite('falta qué buscar (en inglés, p. ej. "cup" o "red mug")')
    if len(objetos) > max_objetos:
        raise ErrorLimite(f'demasiados objetos a la vez ({len(objetos)} > {max_objetos})')
    return objetos


@dataclass(frozen=True)
class Deteccion:
    objeto: str
    confianza: float
    caja: Caja


def filtrar(detecciones: Sequence[Deteccion], confianza_min: float,
            max_detecciones: int) -> List[Deteccion]:
    """Las más seguras primero, sin las de confianza baja, como mucho max_detecciones."""
    buenas = [d for d in detecciones if d.confianza >= confianza_min]
    return sorted(buenas, key=lambda d: d.confianza, reverse=True)[:max_detecciones]


def escalar_caja(caja: Caja, tam_origen: Tuple[int, int], tam_destino: Tuple[int, int]) -> Caja:
    """Caja de la imagen RGB (ancho, alto) a la de profundidad, si tienen otro tamaño."""
    sx = tam_destino[0] / tam_origen[0]
    sy = tam_destino[1] / tam_origen[1]
    x1, y1, x2, y2 = caja
    return (int(x1 * sx), int(y1 * sy), int(math.ceil(x2 * sx)), int(math.ceil(y2 * sy)))


def profundidad_caja(profundidad, caja: Caja, fraccion: float) -> float:
    """Distancia (m) al objeto: mediana del centro de la caja, sin NaN/0/inf.

    Solo el centro (una `fraccion` del ancho y del alto): los bordes de la caja suelen
    coger el fondo o la mesa. NaN si no hay ningún dato válido.
    """
    import numpy as np
    alto, ancho = profundidad.shape[:2]
    x1, y1, x2, y2 = caja
    cx, cy = (x1 + x2) / 2.0, (y1 + y2) / 2.0
    mx = max(1.0, (x2 - x1) * fraccion / 2.0)
    my = max(1.0, (y2 - y1) * fraccion / 2.0)
    xa, xb = max(0, int(cx - mx)), min(ancho, int(math.ceil(cx + mx)))
    ya, yb = max(0, int(cy - my)), min(alto, int(math.ceil(cy + my)))
    zona = profundidad[ya:yb, xa:xb].astype(float)
    if profundidad.dtype == np.uint16:
        zona = zona / 1000.0       # 16UC1 viene en milímetros; 32FC1 ya en metros
    validos = zona[np.isfinite(zona) & (zona > 0)]
    return float(np.median(validos)) if validos.size else math.nan


def profundidad_fila(profundidad, caja: Caja, fila: float, fraccion: float,
                     alto_ventana: int = 2) -> float:
    """Distancia (m) en una fila de la caja: fila=0 arriba, fila=1 abajo.

    Para estimar la parte de arriba y la base del objeto. Mediana de una franja de
    2*alto_ventana+1 filas y `fraccion` del ancho centrada. NaN si no hay datos.
    """
    import numpy as np
    alto, ancho = profundidad.shape[:2]
    x1, y1, x2, y2 = caja
    cx = (x1 + x2) / 2.0
    mx = max(1.0, (x2 - x1) * fraccion / 2.0)
    v = int(round(y1 + (y2 - y1) * fila))
    xa, xb = max(0, int(cx - mx)), min(ancho, int(math.ceil(cx + mx)))
    ya, yb = max(0, v - alto_ventana), min(alto, v + alto_ventana + 1)
    zona = profundidad[ya:yb, xa:xb].astype(float)
    if profundidad.dtype == np.uint16:
        zona = zona / 1000.0
    validos = zona[np.isfinite(zona) & (zona > 0)]
    return float(np.median(validos)) if validos.size else math.nan


def ancho_metrico(ancho_px: float, z: float, fx: float) -> float:
    """Ancho real (m) de algo que ocupa ancho_px píxeles a distancia z (modelo pinhole)."""
    return ancho_px * z / fx


def pixel_a_3d(u: float, v: float, z: float, k: Sequence[float]) -> Punto:
    """Modelo pinhole: píxel (u, v) a distancia z -> punto en el frame óptico de la cámara.

    k es la matriz K de camera_info (9 valores, por filas): fx, cx en k[0], k[2];
    fy, cy en k[4], k[5]. Frame óptico: x a la derecha, y abajo, z hacia delante.
    """
    fx, cx, fy, cy = k[0], k[2], k[4], k[5]
    return ((u - cx) * z / fx, (v - cy) * z / fy, z)


def aplicar_transformada(traslacion: Punto, rotacion: Tuple[float, float, float, float],
                         punto: Punto) -> Punto:
    """p' = R(q) * p + t, con q = (x, y, z, w) como los da tf2."""
    qx, qy, qz, qw = rotacion
    px, py, pz = punto
    # v' = v + w * t + q_xyz x t, con t = 2 * (q_xyz x v)
    tx = 2.0 * (qy * pz - qz * py)
    ty = 2.0 * (qz * px - qx * pz)
    tz = 2.0 * (qx * py - qy * px)
    rx = px + qw * tx + (qy * tz - qz * ty)
    ry = py + qw * ty + (qz * tx - qx * tz)
    rz = pz + qw * tz + (qx * ty - qy * tx)
    return (rx + traslacion[0], ry + traslacion[1], rz + traslacion[2])


def describir(objeto: dict) -> str:
    """Una detección en una línea corta para la salida de la primitiva."""
    texto = f'"{objeto["objeto"]}" ({objeto["confianza"]:.2f})'
    if objeto['distancia_m'] is None:
        return texto + ' sin distancia (fuera del rango de la cámara de profundidad)'
    texto += f' a {objeto["distancia_m"]:.2f} m de la cámara'
    for frame, p in objeto['posiciones'].items():
        texto += f'; {frame} ({p[0]:.2f}, {p[1]:.2f}, {p[2]:.2f})'
    if objeto.get('radio_m') is not None and objeto.get('alto_m') is not None:
        texto += (f'; unos {objeto["radio_m"] * 200:.0f} cm de ancho y '
                  f'{objeto["alto_m"] * 100:.0f} cm de alto')
    return texto


def guardar_json(ruta: str, datos: dict) -> None:
    """Escribe el JSON de forma atómica (fichero temporal + rename): quien lo lea
    nunca ve un fichero a medias."""
    import json
    os.makedirs(os.path.dirname(ruta), exist_ok=True)
    temporal = ruta + '.tmp'
    with open(temporal, 'w', encoding='utf-8') as f:
        json.dump(datos, f, ensure_ascii=False, indent=1)
    os.replace(temporal, ruta)


# --- Modelo (torch + ultralytics) -------------------------------------------------

class DetectorYolo:
    """Envuelve el modelo de ultralytics: imagen BGR + nombres -> lista de Deteccion.

    yolo_world: vocabulario abierto; las clases se fijan con texto en cada consulta.
    yolo: las 80 clases fijas de COCO; los nombres pedidos tienen que ser de esas.
    """

    def __init__(self, tipo: str, config_percepcion: dict):
        import torch
        from ultralytics import YOLO, YOLOWorld, settings
        p = config_percepcion
        # Pesos y modelo de texto (CLIP) en una carpeta fija (por defecto es relativa
        # al directorio actual) y SIN mandar estadísticas de uso a Ultralytics.
        settings.update({'weights_dir': p['carpeta_modelos'], 'sync': False})
        torch.set_num_threads(p['hilos_cpu'])
        self.tipo = tipo
        pesos = p['pesos'][tipo]
        self._modelo = YOLOWorld(pesos) if tipo == 'yolo_world' else YOLO(pesos)
        self._clases = None
        self._nms_agnostico = p['nms_agnostico']

    def clases_validas(self, objetos: Sequence[str]) -> Optional[str]:
        if self.tipo == 'yolo_world':
            return None
        nombres = set(self._modelo.names.values())
        fuera = [o for o in objetos if o not in nombres]
        if fuera:
            return f'{", ".join(fuera)} no es una clase de COCO; usa el modelo yolo_world'
        return None

    def detectar(self, imagen_bgr, objetos: Sequence[str], confianza_min: float) -> List[Deteccion]:
        if self.tipo == 'yolo_world' and list(objetos) != self._clases:
            self._modelo.set_classes(list(objetos))
            self._clases = list(objetos)
        # NMS agnóstico: una sola etiqueta por caja (la más segura). Si no, el mismo objeto
        # sale dos veces cuando se piden varias clases ("soda can" y "green cube").
        r = self._modelo.predict(imagen_bgr, conf=confianza_min, verbose=False,
                                 agnostic_nms=self._nms_agnostico)[0]
        detecciones = []
        for b in r.boxes:
            nombre = r.names[int(b.cls)]
            if self.tipo == 'yolo' and nombre not in objetos:
                continue
            x1, y1, x2, y2 = (int(round(v)) for v in b.xyxy[0].tolist())
            detecciones.append(Deteccion(nombre, float(b.conf), (x1, y1, x2, y2)))
        return detecciones


_DETECTORES = {}    # tipo -> DetectorYolo: cargar el modelo tarda segundos


def obtener_detector(tipo: str, config_percepcion: dict) -> DetectorYolo:
    if tipo not in _DETECTORES:
        _DETECTORES[tipo] = DetectorYolo(tipo, config_percepcion)
    return _DETECTORES[tipo]


def dibujar(imagen_bgr, objetos: Sequence[dict]):
    import cv2
    salida = imagen_bgr.copy()
    for i, o in enumerate(objetos, 1):
        x1, y1, x2, y2 = o['caja']
        cv2.rectangle(salida, (x1, y1), (x2, y2), (0, 255, 0), 2)
        d = f' {o["distancia_m"]:.2f}m' if o['distancia_m'] is not None else ''
        cv2.putText(salida, f'{i} {o["objeto"]} {o["confianza"]:.2f}{d}', (x1, max(12, y1 - 5)),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.45, (0, 255, 0), 1, cv2.LINE_AA)
    return salida


# --- Con ROS ------------------------------------------------------------------------

@dataclass(frozen=True)
class OrdenDetectar:
    objetos: Tuple[str, ...]
    modelo: str
    ruta: str
    descripcion: str

    def ejecutar(self, nodo, config: dict) -> Resultado:
        p = config['percepcion']
        detector = obtener_detector(self.modelo, p)
        problema = detector.clases_validas(self.objetos)
        if problema:
            return error(LIMITE, problema)

        import cv2
        from cv_bridge import CvBridge
        from rclpy.time import Time
        from sensor_msgs.msg import CameraInfo, Image
        from tf2_ros import Buffer, TransformListener

        # El TF se escucha desde ya: mientras llegan las imágenes se va llenando
        buffer = Buffer()
        escucha_tf = TransformListener(buffer, nodo)  # noqa: F841 - debe vivir hasta el final

        c = config['camara']
        recibido = {}
        subs = [nodo.create_subscription(Image, c['topic_rgb'],
                                         lambda m: recibido.setdefault('rgb', m), 1),
                nodo.create_subscription(Image, c['topic_profundidad'],
                                         lambda m: recibido.setdefault('prof', m), 1),
                nodo.create_subscription(CameraInfo, p['topic_info_profundidad'],
                                         lambda m: recibido.setdefault('info', m), 1)]
        try:
            if not esperar(nodo, lambda: len(recibido) == 3, config['espera_datos_s'] * 2):
                faltan = [n for n in ('rgb', 'prof', 'info') if n not in recibido]
                return error(SIN_ESTADO, f'no llegan datos de la cámara ({", ".join(faltan)})')
        finally:
            for s in subs:
                nodo.destroy_subscription(s)

        puente = CvBridge()
        imagen = puente.imgmsg_to_cv2(recibido['rgb'], desired_encoding='bgr8')
        profundidad = puente.imgmsg_to_cv2(recibido['prof'], desired_encoding='passthrough')
        info = recibido['info']
        frame_camara = recibido['prof'].header.frame_id

        detecciones = filtrar(detector.detectar(imagen, self.objetos, p['confianza_min']),
                              p['confianza_min'], p['max_detecciones'])

        # Transformadas cámara -> frames de destino (el que no exista, p. ej. map sin
        # localización, simplemente no sale)
        transformadas = {}
        for frame in p['frames_destino']:
            if esperar(nodo, lambda f=frame: buffer.can_transform(f, frame_camara, Time()),
                       p['espera_tf_s']):
                t = buffer.lookup_transform(frame, frame_camara, Time()).transform
                transformadas[frame] = ((t.translation.x, t.translation.y, t.translation.z),
                                        (t.rotation.x, t.rotation.y, t.rotation.z, t.rotation.w))

        alto, ancho = imagen.shape[:2]
        alto_p, ancho_p = profundidad.shape[:2]
        objetos = []
        for d in detecciones:
            caja_p = escalar_caja(d.caja, (ancho, alto), (ancho_p, alto_p))
            z = profundidad_caja(profundidad, caja_p, p['fraccion_centro_caja'])
            fiable = math.isfinite(z) and p['distancia_min_m'] <= z <= p['distancia_max_m']
            posiciones = {}
            if fiable:
                u = (caja_p[0] + caja_p[2]) / 2.0
                v = (caja_p[1] + caja_p[3]) / 2.0
                punto = pixel_a_3d(u, v, z, info.k)
                posiciones = {f: aplicar_transformada(tr, rot, punto)
                              for f, (tr, rot) in transformadas.items()}
            objeto = {'objeto': d.objeto, 'confianza': d.confianza, 'caja': list(d.caja),
                      'distancia_m': z if fiable else None, 'posiciones': posiciones,
                      'radio_m': None, 'alto_m': None, 'base_z_m': None}
            if fiable and 'base_footprint' in transformadas:
                objeto.update(self._medidas(profundidad, caja_p, z, info.k,
                                            transformadas['base_footprint'], p))
            objetos.append(objeto)

        ruta_png = self.ruta if cv2.imwrite(self.ruta, dibujar(imagen, objetos)) else None
        datos = {'ruta': ruta_png, 'objetos': objetos}
        # La última detección queda guardada: coger.py la usa por número de caja
        guardar_json(p['fichero_ultima'], {'instante': time.time(),
                                           'objetos_pedidos': list(self.objetos),
                                           'modelo': self.modelo, 'objetos': objetos})
        imagen_txt = f'; imagen: {ruta_png}' if ruta_png else ''
        if not objetos:
            return ok(f'no se ve ningún {", ".join(self.objetos)} '
                      f'(confianza >= {p["confianza_min"]:.2f}){imagen_txt}', datos)
        lista = '; '.join(f'{i}) {describir(o)}' for i, o in enumerate(objetos, 1))
        return ok(f'{len(objetos)} detección(es): {lista}{imagen_txt}', datos)

    @staticmethod
    def _medidas(profundidad, caja_p, z: float, k, transformada, p: dict) -> dict:
        """Radio, altura y altura de la base del objeto (base_footprint), si se pueden medir.

        Ancho: de la caja y la distancia. Arriba y abajo: un punto 3D cerca del borde de
        arriba y otro cerca del de abajo de la caja; la diferencia de z es la altura y el
        de abajo da la altura de la mesa. Aproximado: suficiente para la pinza y la escena.
        """
        tr, rot = transformada
        u = (caja_p[0] + caja_p[2]) / 2.0
        alturas = []
        for fila in (p['fila_arriba'], p['fila_abajo']):
            zf = profundidad_fila(profundidad, caja_p, fila, p['fraccion_centro_caja'])
            if not (math.isfinite(zf) and p['distancia_min_m'] <= zf <= p['distancia_max_m']):
                return {}
            v = caja_p[1] + (caja_p[3] - caja_p[1]) * fila
            alturas.append(aplicar_transformada(tr, rot, pixel_a_3d(u, v, zf, k))[2])
        arriba, abajo = alturas
        if arriba <= abajo:
            return {}
        return {'radio_m': ancho_metrico(caja_p[2] - caja_p[0], z, k[0]) / 2.0,
                'alto_m': arriba - abajo, 'base_z_m': abajo}


# --- Primitiva ------------------------------------------------------------------------

def argumentos(parser):
    parser.add_argument('objetos', help='qué buscar, en inglés; varios separados por comas')
    parser.add_argument('--modelo', choices=['yolo_world', 'yolo'], default=None,
                        help='detector (por defecto, el de primitivas.yaml)')
    parser.add_argument('--salida', default=None, help='ruta del PNG con las cajas')


def preparar(args, config):
    p = config['percepcion']
    objetos = parsear_objetos(args.objetos, p['max_objetos'], p['max_caracteres'])
    modelo = getattr(args, 'modelo', None) or p['modelo']
    if modelo not in p['pesos']:
        raise ErrorLimite(f'modelo "{modelo}" desconocido. Modelos: ' + ', '.join(p['pesos']))
    nombre = time.strftime('deteccion_%Y%m%d_%H%M%S.png')
    ruta = getattr(args, 'salida', None) or os.path.join(config['camara']['carpeta_fotos'],
                                                         nombre)
    return OrdenDetectar(tuple(objetos), modelo, os.path.abspath(ruta),
                         f'detectar {", ".join(objetos)}')


if __name__ == '__main__':
    raise SystemExit(ejecutar_primitiva('Busca objetos con la cámara y los sitúa en 3D',
                                        argumentos, preparar))
