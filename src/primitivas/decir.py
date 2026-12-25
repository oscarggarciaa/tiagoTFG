"""Primitiva: decir una frase por el altavoz (síntesis de voz de PAL).

    python3 decir.py "Hola, soy TIAGo"
    python3 decir.py "Hello" --idioma en_US

Espera a que termine de hablar. En simulación hay que arrancar antes el
motor de voz (no viene con Gazebo):
    ros2 launch tts_engine tts_engine.launch.py
"""

from comun import ErrorLimite, OrdenAccion, ejecutar_primitiva


def validar_texto(texto: str, max_caracteres: int) -> str:
    texto = texto.strip()
    if not texto:
        raise ErrorLimite('el texto está vacío')
    if len(texto) > max_caracteres:
        raise ErrorLimite(f'texto de {len(texto)} caracteres; máximo {max_caracteres}')
    return texto


def argumentos(parser):
    parser.add_argument('texto', help='frase a decir (entre comillas)')
    parser.add_argument('--idioma', default=None, help='p. ej. es_ES, en_US')


def preparar(args, config):
    from tts_msgs.action import TTS
    c = config['voz']
    texto = validar_texto(args.texto, c['max_caracteres'])
    idioma = args.idioma if args.idioma is not None else c['idioma']
    goal = TTS.Goal(input=texto, locale=idioma)
    tiempo = len(texto) * c['segundos_por_caracter'] + config['tiempo_extra_s']
    return OrdenAccion(TTS, c['accion'], goal, tiempo, f'decir "{texto}"',
                       revisar=lambda r: r.error_msg or None)


if __name__ == '__main__':
    raise SystemExit(ejecutar_primitiva('Dice una frase en voz alta', argumentos, preparar))
