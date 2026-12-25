"""Planificador LLM: de una orden en lenguaje natural a skills del robot.

    python3 planificador.py           # continúa la conversación guardada
    python3 planificador.py --nueva   # empieza una conversación desde cero

Bucle: la persona escribe una orden -> Claude decide qué skills usar -> el
validador las revisa (lista blanca, esquema, confirmación si mueven el robot)
-> se ejecutan -> el resultado vuelve a Claude -> Claude responde.

El bucle de herramientas es propio (no el tool runner del SDK) porque entre
"el LLM pide" y "el robot hace" tiene que estar SIEMPRE el validador.

Credenciales: ANTHROPIC_API_KEY en el entorno, o en el fichero .env de la raíz
del repositorio (ignorado por git). Nunca en el código ni en el YAML.
"""

import argparse
import base64
import json
import os
import sys
from typing import Callable, List, Optional

import yaml

DIRECTORIO = os.path.dirname(os.path.abspath(__file__))
RUTA_CONFIG = os.path.join(DIRECTORIO, 'planificador.yaml')
RUTA_ENV = os.path.join(DIRECTORIO, '..', '..', '.env')


def cargar_config(ruta: str = RUTA_CONFIG) -> dict:
    with open(ruta, encoding='utf-8') as f:
        return yaml.safe_load(f)


def cargar_env(ruta: str = RUTA_ENV) -> None:
    """Lee VARIABLE=valor del .env sin pisar lo que ya haya en el entorno."""
    if not os.path.isfile(ruta):
        return
    with open(ruta, encoding='utf-8') as f:
        for linea in f:
            linea = linea.strip()
            if not linea or linea.startswith('#') or '=' not in linea:
                continue
            clave, valor = linea.split('=', 1)
            os.environ.setdefault(clave.strip(), valor.strip().strip('"').strip("'"))


# --- Construcción de mensajes (lógica pura) ---------------------------------------

def bloque_resultado(id_herramienta: str, texto: str, exito: bool,
                     imagen_png: Optional[bytes] = None) -> dict:
    """tool_result para la API. La foto viaja como imagen para que Claude la vea."""
    contenido: list = []
    if imagen_png is not None:
        contenido.append({'type': 'image', 'source': {
            'type': 'base64', 'media_type': 'image/png',
            'data': base64.standard_b64encode(imagen_png).decode('ascii')}})
    contenido.append({'type': 'text', 'text': texto})
    bloque = {'type': 'tool_result', 'tool_use_id': id_herramienta, 'content': contenido}
    if not exito:
        bloque['is_error'] = True
    return bloque


def textos(contenido) -> List[str]:
    return [b.text for b in contenido if getattr(b, 'type', None) == 'text' and b.text]


def a_json(valor):
    """Historial -> datos JSON. Los bloques del SDK se guardan tal cual con to_dict()
    (incluida la firma de los bloques de razonamiento, que la API exige intacta)."""
    if hasattr(valor, 'to_dict'):
        return valor.to_dict()
    if isinstance(valor, list):
        return [a_json(v) for v in valor]
    if isinstance(valor, dict):
        return {k: a_json(v) for k, v in valor.items()}
    return valor


# --- Memoria entre sesiones -------------------------------------------------------
# Se guarda la conversación ENTERA: no se puede recortar ni resumir a mano,
# porque la API rechaza (400) un historial editado cuando lleva razonamiento
# del modelo. Para olvidar: --nueva.

def guardar_memoria(ruta: str, mensajes: list) -> None:
    os.makedirs(os.path.dirname(ruta), exist_ok=True)
    temporal = ruta + '.tmp'
    with open(temporal, 'w', encoding='utf-8') as f:
        json.dump(a_json(mensajes), f, ensure_ascii=False)
    os.replace(temporal, ruta)   # atómico: un corte a medias no corrompe la memoria


def cargar_memoria(ruta: str) -> list:
    if not os.path.isfile(ruta):
        return []
    with open(ruta, encoding='utf-8') as f:
        return json.load(f)


# --- Planificador -----------------------------------------------------------------

class Planificador:
    """Conversación con Claude. Si hay ruta_memoria, la recuerda entre sesiones."""

    def __init__(self, cliente, config: dict, validador, skills: dict,
                 mostrar: Callable[[str], None] = print,
                 ruta_memoria: Optional[str] = None):
        self.cliente = cliente
        self.config = config
        self.validador = validador
        self.skills = skills
        self.mostrar = mostrar
        self.ruta_memoria = ruta_memoria
        # Historial SOLO se añade (nunca se edita): el modelo conserva su
        # razonamiento entre turnos y la caché del prompt sigue valiendo.
        self.mensajes: list = cargar_memoria(ruta_memoria) if ruta_memoria else []

    @property
    def ordenes_recordadas(self) -> int:
        return sum(1 for m in self.mensajes
                   if m['role'] == 'user' and isinstance(m['content'], str))

    def _pedir(self):
        c = self.config
        # Razonamiento guardado que ya no encaja (prompt o herramientas cambiados):
        # se descarta en vez de fallar con 400. Ver planificador.yaml.
        betas = [c['beta_razonamiento']]
        extra = {}
        if c.get('fallbacks'):   # no todos los modelos lo admiten (Haiku 5.5 no)
            betas.append(c['beta_fallbacks'])
            extra = {'fallbacks': c['fallbacks']}
        return self.cliente.beta.messages.create(
            model=c['modelo'],
            max_tokens=c['max_tokens'],
            system=c['prompt_sistema'],
            tools=self.validador.herramientas(),
            messages=self.mensajes,
            thinking={'type': 'adaptive', 'block_binding': {
                'prefix_mismatch_behavior': c['razonamiento_desajustado']}},
            output_config={'effort': c['esfuerzo']},
            cache_control={'type': 'ephemeral'},   # system + tools se reutilizan
            betas=betas,
            **extra,
        )

    def _ejecutar_herramientas(self, contenido) -> list:
        resultados = []
        for bloque in contenido:
            if getattr(bloque, 'type', None) != 'tool_use':
                continue
            decision = self.validador.revisar(bloque.name, bloque.input)
            if not decision.permitido:
                self.mostrar(f'  [validador] rechazado {bloque.name}: {decision.motivo}')
                resultados.append(bloque_resultado(
                    bloque.id, f'[RECHAZADO] {decision.motivo}', False))
                continue
            self.mostrar(f'  [skill] {bloque.name}({bloque.input})')
            r = self.skills[bloque.name].funcion(bloque.input)
            self.mostrar(f'  [skill] -> {r.texto}')
            resultados.append(bloque_resultado(bloque.id, r.texto, r.exito, r.imagen_png))
        return resultados

    def orden(self, texto: str) -> None:
        """Procesa una orden de la persona hasta que Claude termina de responder.

        Si se interrumpe (Ctrl+C) o falla la API a medias, el historial vuelve
        a como estaba antes de la orden: un tool_use sin su tool_result haría
        fallar todas las peticiones siguientes.
        """
        inicio = len(self.mensajes)
        try:
            self._orden(texto)
        except BaseException:
            del self.mensajes[inicio:]
            raise
        if self.ruta_memoria:
            guardar_memoria(self.ruta_memoria, self.mensajes)

    def _orden(self, texto: str) -> None:
        self.mensajes.append({'role': 'user', 'content': texto})
        reintentos_esquema = 1
        for _ in range(self.config['max_pasos_por_orden']):
            respuesta = self._pedir()
            motivo = respuesta.stop_reason

            if motivo == 'schema_enforcement_failed' and reintentos_esquema > 0:
                # La salida no cumplió el esquema: se descarta entera (no se
                # ejecuta nada) y se vuelve a pedir.
                reintentos_esquema -= 1
                continue

            self.mensajes.append({'role': 'assistant', 'content': respuesta.content})
            for t in textos(respuesta.content):
                self.mostrar(f'robot> {t}')

            if motivo == 'tool_use':
                self.mensajes.append({'role': 'user',
                                      'content': self._ejecutar_herramientas(respuesta.content)})
                continue
            if motivo == 'pause_turn':
                continue
            if motivo == 'refusal':
                self.mostrar('robot> (el modelo ha rechazado esta petición)')
            elif motivo == 'max_tokens':
                self.mostrar('  [aviso] respuesta cortada por max_tokens')
            elif motivo == 'schema_enforcement_failed':
                self.mostrar('  [aviso] el modelo no generó una llamada válida; no se ejecuta nada')
            return
        self.mostrar(f'  [aviso] se alcanzó el máximo de {self.config["max_pasos_por_orden"]} '
                     'pasos para esta orden')


# --- Punto de entrada -------------------------------------------------------------

def confirmar_por_teclado(pregunta: str) -> bool:
    return input(f'  [confirmación] {pregunta} [s/N] ').strip().lower() in ('s', 'si', 'sí')


def main() -> int:
    parser = argparse.ArgumentParser(description='Planificador LLM del TIAGo')
    parser.add_argument('--nueva', action='store_true',
                        help='olvidar la conversación guardada y empezar de cero')
    args = parser.parse_args()
    config = cargar_config()
    ruta_memoria = config['memoria']['fichero']
    if args.nueva and os.path.isfile(ruta_memoria):
        os.replace(ruta_memoria, ruta_memoria + '.anterior')   # una copia, por si acaso
    for ruta in reversed(config.get('rutas_python_extra', [])):
        if os.path.isdir(ruta) and ruta not in sys.path:
            sys.path.insert(0, ruta)
    sys.path.insert(0, os.path.join(DIRECTORIO, '..', 'skills'))

    import anthropic
    from skills import REGISTRO
    from validador import Validador

    cargar_env()
    if not (os.environ.get('ANTHROPIC_API_KEY') or os.environ.get('ANTHROPIC_AUTH_TOKEN')):
        print('Falta la clave de la API: define ANTHROPIC_API_KEY en el entorno o en el '
              '.env de la raíz del repositorio.')
        return 1

    validador = Validador(config['skills_permitidas'], REGISTRO, confirmar_por_teclado)
    planificador = Planificador(anthropic.Anthropic(), config, validador, REGISTRO,
                                ruta_memoria=ruta_memoria)
    print(f'Planificador TIAGo ({config["modelo"]}). Skills: '
          f'{", ".join(sorted(validador.permitidas))}. Escribe "salir" para terminar.')
    if planificador.ordenes_recordadas:
        print(f'(Recuerdo {planificador.ordenes_recordadas} órdenes anteriores; '
              'para empezar de cero: --nueva)')
    while True:
        try:
            texto = input('tú> ').strip()
        except (EOFError, KeyboardInterrupt):
            print()
            return 0
        if texto.lower() in ('salir', 'exit', 'quit'):
            return 0
        if not texto:
            continue
        try:
            planificador.orden(texto)
        except KeyboardInterrupt:
            print('\n  [interrumpido]')
        except anthropic.AuthenticationError:
            print('  [error] clave de la API inválida')
            return 1
        except anthropic.RateLimitError:
            print('  [error] límite de peticiones de la API; espera un poco')
        except anthropic.BadRequestError as e:
            print(f'  [error] petición inválida: {e.message}')
            print('  (si el error es del historial guardado, prueba con --nueva)')
        except anthropic.APIStatusError as e:
            print(f'  [error] API {e.status_code}: {e.message}')
        except anthropic.APIConnectionError as e:
            # El SDK mete aquí cualquier fallo de la capa HTTP, no solo la red:
            # se muestra la causa real (p. ej., un brotli antiguo, ver planificador.yaml).
            print(f'  [error] fallo de conexión con la API: {e.__cause__ or e!r}')


if __name__ == '__main__':
    raise SystemExit(main())
