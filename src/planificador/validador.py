"""Validador de seguridad entre el LLM y las skills.

Nada de lo que pide el LLM llega al robot sin pasar por aquí:
1. La skill debe estar en la LISTA BLANCA (planificador.yaml) y existir.
2. La entrada debe cumplir el esquema de la skill (campos, tipos, sin extras).
   La API ya lo fuerza con strict, pero el validador no se fía: es la última
   barrera antes del robot.
3. Si la skill mueve el robot, una persona debe confirmarlo en ese momento.

Lógica pura: no depende de ROS ni de la API (se puede probar sin robot).
"""

from dataclasses import dataclass
from typing import Callable, Iterable, Mapping, Optional

_TIPOS = {'string': str, 'boolean': bool, 'object': dict, 'array': list}


@dataclass(frozen=True)
class Decision:
    permitido: bool
    motivo: str = ''


def _comprobar_esquema(entrada, esquema: dict) -> Optional[str]:
    """Comprobación sencilla de esquemas planos (object con propiedades simples)."""
    if not isinstance(entrada, dict):
        return 'la entrada no es un objeto'
    propiedades = esquema.get('properties', {})
    for campo in esquema.get('required', []):
        if campo not in entrada:
            return f'falta el campo obligatorio "{campo}"'
    for campo, valor in entrada.items():
        if campo not in propiedades:
            return f'campo no permitido "{campo}"'
        tipo = propiedades[campo].get('type')
        if tipo == 'number':
            if isinstance(valor, bool) or not isinstance(valor, (int, float)):
                return f'"{campo}" debe ser un número'
        elif tipo == 'integer':
            if isinstance(valor, bool) or not isinstance(valor, int):
                return f'"{campo}" debe ser un entero'
        elif tipo in _TIPOS and not isinstance(valor, _TIPOS[tipo]):
            return f'"{campo}" debe ser de tipo {tipo}'
        if 'enum' in propiedades[campo] and valor not in propiedades[campo]['enum']:
            return f'"{campo}" debe ser uno de {propiedades[campo]["enum"]}'
    return None


class Validador:
    def __init__(self, permitidas: Iterable[str], skills: Mapping[str, object],
                 confirmar: Callable[[str], bool]):
        """confirmar(pregunta) -> True si una persona lo aprueba."""
        self.permitidas = frozenset(permitidas)
        self.skills = skills
        self.confirmar = confirmar

    def herramientas(self) -> list:
        """Solo las skills permitidas se le enseñan al LLM (orden estable: caché)."""
        return [self.skills[n].como_herramienta()
                for n in sorted(self.permitidas) if n in self.skills]

    def revisar(self, nombre: str, entrada) -> Decision:
        if nombre not in self.permitidas:
            return Decision(False, f'la skill "{nombre}" no está permitida')
        skill = self.skills.get(nombre)
        if skill is None:
            return Decision(False, f'la skill "{nombre}" no existe')
        problema = _comprobar_esquema(entrada, skill.esquema)
        if problema:
            return Decision(False, f'entrada inválida para "{nombre}": {problema}')
        if skill.mueve_robot and not self.confirmar(f'¿Ejecutar {nombre}({entrada})?'):
            return Decision(False, 'la persona junto al robot no lo ha confirmado')
        return Decision(True)
