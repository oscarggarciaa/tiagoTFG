"""Skills: las acciones que el planificador (LLM) puede pedir.

Una skill es una acción con sentido para una persona ("decir algo", "hacer
una foto"); por debajo usa una o varias primitivas. El LLM NUNCA llama a las
primitivas directamente: solo ve las skills de este registro que el validador
deja pasar (lista blanca en planificador.yaml).

Cada skill declara:
- nombre y descripción (lo que lee el LLM para decidir cuándo usarla),
- esquema JSON de la entrada (strict: el modelo no puede inventar campos),
- mueve_robot: si es True, el validador pide confirmación a una persona,
- funcion(entrada) -> ResultadoSkill.
"""

from dataclasses import dataclass
import os
import sys
from typing import Callable, Dict, Optional

# Las primitivas son scripts sueltos (sin paquete ROS): se añade su carpeta.
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                '..', 'primitivas'))

import nucleo  # noqa: E402
import coger as primitiva_coger  # noqa: E402
import talk as primitiva_talk  # noqa: E402
import detectar as primitiva_detectar  # noqa: E402
import foto as primitiva_foto  # noqa: E402
import navegacion as primitiva_navegacion  # noqa: E402
import mirar as primitiva_mirar  # noqa: E402
import pinza as primitiva_pinza  # noqa: E402
import postura as primitiva_postura  # noqa: E402
import torso as primitiva_torso  # noqa: E402

# Límites y nombres: los mismos que usan las primitivas. Las descripciones que
# lee el LLM se generan desde aquí para que nunca digan otra cosa que el YAML.
CONFIG = nucleo.cargar_config()


@dataclass(frozen=True)
class ResultadoSkill:
    exito: bool
    codigo: str
    texto: str                        # lo que se le devuelve al LLM
    imagen_png: Optional[bytes] = None


@dataclass(frozen=True)
class Skill:
    nombre: str
    descripcion: str
    esquema: dict
    mueve_robot: bool
    funcion: Callable[[dict], ResultadoSkill]

    def como_herramienta(self) -> dict:
        """Definición de la herramienta para la API de Claude."""
        return {
            'name': self.nombre,
            'description': self.descripcion,
            'input_schema': self.esquema,
            'strict': True,
        }


def _desde_resultado(r: nucleo.Resultado) -> ResultadoSkill:
    return ResultadoSkill(r.exito, r.codigo, f'[{r.codigo}] {r.mensaje}')


# --- talk -------------------------------------------------------------------------

def _talk(entrada: dict) -> ResultadoSkill:
    return _desde_resultado(nucleo.ejecutar(primitiva_talk.preparar,
                                           texto=entrada['texto'], idioma=None))


TALK = Skill(
    nombre='talk',
    descripcion=(
        'Dice una frase en voz alta por el altavoz del robot (síntesis de voz). '
        'Úsala cuando la persona pida que el robot hable, salude o anuncie algo en voz alta. '
        'Máximo 300 caracteres; frases cortas y naturales. '
        'Devuelve [OK] cuando ha terminado de hablar, o un código de error.'
    ),
    esquema={
        'type': 'object',
        'properties': {
            'texto': {'type': 'string', 'description': 'Frase que dirá el robot.'},
        },
        'required': ['texto'],
        'additionalProperties': False,
    },
    mueve_robot=False,
    funcion=_talk,
)


# --- foto -------------------------------------------------------------------------

def _foto(entrada: dict) -> ResultadoSkill:
    r = nucleo.ejecutar(primitiva_foto.preparar, salida=None)
    base = _desde_resultado(r)
    if not r.exito:
        return base
    with open(r.datos['ruta'], 'rb') as f:
        imagen = f.read()
    return ResultadoSkill(True, r.codigo, base.texto, imagen)


FOTO = Skill(
    nombre='foto',
    descripcion=(
        'Hace una foto con la cámara de la cabeza del robot y te la devuelve como imagen, '
        'junto con la distancia en metros a lo que hay en el centro de la imagen '
        '(fiable entre 0,4 y 2 m). No mueve nada. '
        'Úsala cuando necesites ver lo que hay delante del robot, por ejemplo si te '
        'preguntan qué ve, qué hay en una mesa o si hay alguien delante. '
        'Describe solo lo que se vea en la imagen; no inventes.'
    ),
    esquema={
        'type': 'object',
        'properties': {},
        'required': [],
        'additionalProperties': False,
    },
    mueve_robot=False,
    funcion=_foto,
)


# --- detectar ---------------------------------------------------------------------

_PERCEPCION = CONFIG['percepcion']


def _detectar(entrada: dict) -> ResultadoSkill:
    r = nucleo.ejecutar(primitiva_detectar.preparar, objetos=entrada['objetos'], modelo=None,
                       salida=None)
    base = _desde_resultado(r)
    if not r.exito or not r.datos.get('ruta'):
        return base
    with open(r.datos['ruta'], 'rb') as f:
        imagen = f.read()
    return ResultadoSkill(True, r.codigo, base.texto, imagen)


DETECTAR = Skill(
    nombre='detectar',
    descripcion=(
        'Busca objetos con la cámara de la cabeza y te dice dónde están en 3D. No mueve nada. '
        'En "objetos" pon qué buscar EN INGLÉS y con palabras generales ("can", "box", '
        '"bottle", "cup"); hasta '
        f'{_PERCEPCION["max_objetos"]} separados por comas. '
        'Para cada detección devuelve la confianza (0-1), la distancia y la posición en metros '
        'en base_footprint (x hacia delante, y a la izquierda, z hacia arriba, desde el suelo '
        'bajo el robot) y en map si el robot está localizado; y la imagen con las cajas '
        'numeradas. '
        'IMPORTANTE: las posiciones son fiables, las ETIQUETAS NO: el detector suele poner la '
        'palabra pedida al objeto más llamativo aunque sea otra cosa (p. ej. llama "red mug" a '
        'un bote de patatas), incluso con confianza alta. Decide qué es cada caja mirando la '
        'imagen y refiérete a ella por su número; si ninguna es lo que buscan, dilo. '
        'Los nombres muy concretos ("chips can") a menudo no encuentran nada: usa uno general. '
        f'Solo mide distancias entre {_PERCEPCION["distancia_min_m"]} y '
        f'{_PERCEPCION["distancia_max_m"]} m. '
        'Si no ve nada, prueba a mirar hacia otro lado (p. ej. hacia abajo si está en una '
        'mesa) y vuelve a buscar.'
    ),
    esquema={
        'type': 'object',
        'properties': {
            'objetos': {'type': 'string',
                        'description': 'Qué buscar, en inglés; varios separados por comas.'},
        },
        'required': ['objetos'],
        'additionalProperties': False,
    },
    mueve_robot=False,
    funcion=_detectar,
)


# --- Skills que mueven el robot ------------------------------------------------------
# Todas con mueve_robot=True: el validador pide confirmación a la persona antes de
# ejecutarlas. Ninguna expone la velocidad: se usa siempre la máxima del YAML (lenta).
# Los rangos los vuelve a comprobar la primitiva ([LIMITE]): el esquema no se fía
# del LLM y la primitiva no se fía de nadie.

_CABEZA = CONFIG['cabeza']
_TORSO = CONFIG['torso']
_POSTURAS = list(CONFIG['postura']['permitidas'])


def _objeto(propiedades: dict) -> dict:
    """Esquema de objeto plano con todos los campos obligatorios (strict)."""
    return {
        'type': 'object',
        'properties': propiedades,
        'required': list(propiedades),
        'additionalProperties': False,
    }


# --- mirar ------------------------------------------------------------------------

def _mirar(entrada: dict) -> ResultadoSkill:
    return _desde_resultado(nucleo.ejecutar(primitiva_mirar.preparar, config=CONFIG,
                                           pan=entrada['pan'], tilt=entrada['tilt'],
                                           velocidad=None))


MIRAR = Skill(
    nombre='mirar',
    descripcion=(
        'Orienta la cabeza del robot (y con ella la cámara) a unos ángulos absolutos en grados, '
        'medidos desde mirar al frente. '
        f'pan: giro horizontal, positivo = izquierda, negativo = derecha, entre '
        f'{_CABEZA["pan_deg"][0]:.0f} y {_CABEZA["pan_deg"][1]:.0f}. '
        f'tilt: inclinación, positivo = arriba, negativo = abajo, entre '
        f'{_CABEZA["tilt_deg"][0]:.0f} y {_CABEZA["tilt_deg"][1]:.0f}. '
        'pan 0 y tilt 0 = mirar al frente; tilt -40 aprox. = mirar una mesa cercana. '
        'Úsala antes de foto cuando haya que mirar en otra dirección. '
        'Mueve el robot: una persona debe confirmarlo.'
    ),
    esquema=_objeto({
        'pan': {'type': 'number', 'description': 'Grados. + izquierda, - derecha.'},
        'tilt': {'type': 'number', 'description': 'Grados. + arriba, - abajo.'},
    }),
    mueve_robot=True,
    funcion=_mirar,
)


# --- torso ------------------------------------------------------------------------

def _torso(entrada: dict) -> ResultadoSkill:
    return _desde_resultado(nucleo.ejecutar(primitiva_torso.preparar, config=CONFIG,
                                           altura=entrada['altura'], velocidad=None))


TORSO = Skill(
    nombre='torso',
    descripcion=(
        'Sube o baja el torso del robot a una altura absoluta en metros, entre '
        f'{_TORSO["minimo"]:.2f} (abajo del todo) y {_TORSO["maximo"]:.2f} (arriba del todo). '
        'Sirve para ver o alcanzar cosas más altas o más bajas. Es lento (unos centímetros '
        'por segundo). Mueve el robot: una persona debe confirmarlo.'
    ),
    esquema=_objeto({
        'altura': {'type': 'number', 'description': 'Altura del torso en metros.'},
    }),
    mueve_robot=True,
    funcion=_torso,
)


# --- pinza ------------------------------------------------------------------------

def _pinza(entrada: dict) -> ResultadoSkill:
    return _desde_resultado(nucleo.ejecutar(primitiva_pinza.preparar, config=CONFIG,
                                           apertura=entrada['accion'], velocidad=None))


PINZA = Skill(
    nombre='pinza',
    descripcion=(
        'Abre o cierra la pinza (mano de dos dedos) del robot. '
        'Al cerrar sobre un objeto, los dedos se quedan donde topan y no se considera error. '
        'Mueve el robot: una persona debe confirmarlo.'
    ),
    esquema=_objeto({
        'accion': {'type': 'string', 'enum': ['abrir', 'cerrar']},
    }),
    mueve_robot=True,
    funcion=_pinza,
)


# --- postura ----------------------------------------------------------------------

def _postura(entrada: dict) -> ResultadoSkill:
    return _desde_resultado(nucleo.ejecutar(primitiva_postura.preparar, config=CONFIG,
                                           nombre=entrada['nombre'], lista=False))


POSTURA = Skill(
    nombre='postura',
    descripcion=(
        'Lleva el brazo (y a veces el torso y la cabeza) a una postura predefinida y segura. '
        'Posturas: home = brazo recogido junto al cuerpo (la postura de reposo y la única '
        'con la que el robot puede desplazarse); offer = brazo extendido al frente para '
        'ofrecer algo; prepare_grasp = brazo delante preparado para coger; unfold_arm = '
        'despliega el brazo; wave = saluda con la mano; head_front = cabeza al frente; '
        'head_down = cabeza mirando abajo. '
        'Puede tardar varios segundos. Mueve el robot: una persona debe confirmarlo.'
    ),
    esquema=_objeto({
        'nombre': {'type': 'string', 'enum': _POSTURAS},
    }),
    mueve_robot=True,
    funcion=_postura,
)


# --- navegacion ----------------------------------------------------------------------

_ZONAS = primitiva_navegacion.cargar_zonas(CONFIG)


def _navegacion(entrada: dict) -> ResultadoSkill:
    return _desde_resultado(nucleo.ejecutar(primitiva_navegacion.preparar, config=CONFIG,
                                           zona=entrada['zona'], lista=False))


NAVEGACION = Skill(
    nombre='navegacion',
    descripcion=(
        'Desplaza el robot por el mapa hasta una zona con nombre; Nav2 calcula la ruta y '
        'esquiva obstáculos. Zonas: '
        + '; '.join(f'{n} = {z["descripcion"]}' for n, z in _ZONAS.items()) + '. '
        'Va despacio (unos 0,15 m/s): un trayecto puede tardar uno o varios minutos. '
        'Se da por llegado a menos de '
        f'{CONFIG["base"]["navegacion"]["tolerancia_llegada_m"] * 100:.0f} cm '
        'del punto de la zona. '
        'Precondición: el brazo debe estar recogido (postura home); si no lo está, devuelve '
        'BRAZO_NO_RECOGIDO y no se mueve. Mueve el robot: una persona debe confirmarlo.'
    ),
    esquema=_objeto({
        'zona': {'type': 'string', 'enum': list(_ZONAS)},
    }),
    mueve_robot=True,
    funcion=_navegacion,
)


# --- coger -----------------------------------------------------------------------------

_MANIPULACION = CONFIG['manipulacion']


def _coger(entrada: dict) -> ResultadoSkill:
    return _desde_resultado(nucleo.ejecutar(primitiva_coger.preparar, config=CONFIG,
                                           numero=entrada['numero']))


_DIAMETRO_MAX = CONFIG['pinza']['apertura_max'] - _MANIPULACION['holgura_pinza_m']

COGER = Skill(
    nombre='coger',
    descripcion=(
        'Coge con la pinza un objeto de la ÚLTIMA detección: numero es el número de su caja '
        'en la imagen de detectar (empieza en 1). Úsala justo después de detectar, mirando '
        'la imagen para elegir la caja correcta; si el robot o el objeto se han movido, '
        'vuelve a detectar antes. Vuelve a mirar por su cuenta y coge el objeto donde esté '
        'ahora. Agarre lateral con la pinza horizontal: solo objetos de pie, de como mucho '
        f'{_DIAMETRO_MAX * 100:.0f} cm de ancho y unos '
        f'{(_MANIPULACION["margen_mesa_m"] + _MANIPULACION["margen_arriba_m"]) * 100:.0f} cm '
        'de alto o más (latas, botes, botellas), a entre '
        f'{_MANIPULACION["alcance"]["x"][0]:.2f} y {_MANIPULACION["alcance"]["x"][1]:.2f} m '
        'delante del robot. Si es demasiado ancho, bajo o lejano, devuelve LIMITE sin '
        'moverse. Si lo coge, lo deja levantado '
        f'{_MANIPULACION["elevacion_m"] * 100:.0f} cm con el brazo extendido: antes de '
        'navegar hay que llevar el brazo a home (postura). Si falla (FALLO), no repitas sin '
        'volver a detectar. Va muy despacio: puede tardar uno o dos minutos. Mueve el robot: '
        'una persona debe confirmarlo.'
    ),
    esquema=_objeto({
        # enum y no minimum/maximum: los esquemas estrictos no admiten límites numéricos
        'numero': {'type': 'integer',
                   'enum': list(range(1, CONFIG['percepcion']['max_detecciones'] + 1))},
    }),
    mueve_robot=True,
    funcion=_coger,
)


# Registro de todas las skills que existen. Cuáles puede usar el LLM lo decide
# la lista blanca de planificador.yaml (el validador), no este registro.
REGISTRO: Dict[str, Skill] = {s.nombre: s for s in (TALK, FOTO, DETECTAR, MIRAR, TORSO, PINZA,
                                                    POSTURA, NAVEGACION, COGER)}
