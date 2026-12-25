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

import comun  # noqa: E402
import decir as primitiva_decir  # noqa: E402
import foto as primitiva_foto  # noqa: E402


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


def _desde_resultado(r: comun.Resultado) -> ResultadoSkill:
    return ResultadoSkill(r.exito, r.codigo, f'[{r.codigo}] {r.mensaje}')


# --- decir ------------------------------------------------------------------------

def _decir(entrada: dict) -> ResultadoSkill:
    return _desde_resultado(comun.ejecutar(primitiva_decir.preparar,
                                           texto=entrada['texto'], idioma=None))


DECIR = Skill(
    nombre='decir',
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
    funcion=_decir,
)


# --- foto -------------------------------------------------------------------------

def _foto(entrada: dict) -> ResultadoSkill:
    r = comun.ejecutar(primitiva_foto.preparar, salida=None)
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


# Registro de todas las skills que existen. Cuáles puede usar el LLM lo decide
# la lista blanca de planificador.yaml (el validador), no este registro.
REGISTRO: Dict[str, Skill] = {s.nombre: s for s in (DECIR, FOTO)}
