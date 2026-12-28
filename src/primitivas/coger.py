"""Primitiva: coger con la pinza un objeto que detectar.py ya ha visto (MoveIt 2).

    python3 detectar.py "can, bottle"     # guarda la última detección (cajas numeradas)
    python3 coger.py 1                     # coge el objeto de la caja 1

Agarre LATERAL con la pinza horizontal, pensado para objetos de pie, estrechos y
altos (latas, botes). Secuencia (se aborta en el primer fallo):
1. vuelve a detectar y busca la misma caja (el objeto puede haberse movido),
2. escena de MoveIt: losa de mesa bajo el objeto, los otros objetos y el objetivo,
3. abre la pinza,
4. busca un ángulo de llegada: planifica el pre-agarre (20 cm antes, SIN moverse) y
   comprueba que desde ahí la aproximación en línea recta sale entera,
5. va al pre-agarre, quita el objetivo de la escena y se acerca en línea recta,
6. cierra suave (diámetro - 1 cm) y mira los dedos: si llegan a lo ordenado, no hay nada,
7. si lo tiene: lo adjunta a la pinza en la escena y lo levanta 10 cm.
   Si no: abre, se retira en línea recta y devuelve FALLO.

Todo a velocidad reducida (manipulacion.escalado_velocidad). El brazo acaba
extendido: NO navegar sin "postura.py home" antes (navegacion ya lo exige).
"""

from dataclasses import dataclass
import json
import math
import os
import time
from types import SimpleNamespace
from typing import List, Optional, Sequence, Tuple

from nucleo import (FALLO, LIMITE, SIN_ESTADO, SIN_SERVIDOR, TIMEOUT, ErrorLimite, Resultado,
                    ejecutar_primitiva, enviar_accion, error, esperar, leer_articulaciones,
                    mantener_posicion, ok, validar_rango)
import detectar
import pinza

Punto = Tuple[float, float, float]
MOVEIT_OK = 1   # moveit_msgs/MoveItErrorCodes.SUCCESS


# --- Lógica pura (sin ROS) ----------------------------------------------------------

@dataclass(frozen=True)
class Objetivo:
    """Objeto a coger en base_footprint: centro del cilindro y medidas."""

    centro: Punto
    radio: float
    alto: float
    base_z: float


def leer_deteccion(ruta: str) -> dict:
    """La última detección que guardó detectar.py."""
    try:
        with open(ruta, encoding='utf-8') as f:
            return json.load(f)
    except FileNotFoundError:
        raise ErrorLimite('no hay ninguna detección: usa antes detectar')
    except (OSError, ValueError) as e:
        raise ErrorLimite(f'no se puede leer la última detección ({e})')


def elegir_detectado(deteccion: dict, numero: int, ahora: float, edad_max_s: float) -> dict:
    """El objeto número `numero` (empieza en 1, como en la imagen) de la detección."""
    objetos = deteccion.get('objetos') or []
    if not objetos:
        raise ErrorLimite('la última detección no encontró nada')
    edad = ahora - float(deteccion.get('instante', 0.0))
    if edad > edad_max_s:
        raise ErrorLimite(f'la última detección es de hace {edad:.0f} s: vuelve a detectar')
    if isinstance(numero, bool) or not isinstance(numero, int):
        raise ErrorLimite('el número de caja debe ser un entero')
    if not 1 <= numero <= len(objetos):
        raise ErrorLimite(f'no hay caja {numero}: la última detección tiene {len(objetos)}')
    return objetos[numero - 1]


def centro_objeto(superficie: Sequence[float], radio: float) -> Tuple[float, float]:
    """La cámara ve la cara delantera: el eje del cilindro está un radio más lejos.

    Se aleja en la dirección base -> objeto (la cámara está casi encima del origen
    de la base: el error es de milímetros).
    """
    x, y = superficie[0], superficie[1]
    d = math.hypot(x, y)
    if d < 1e-6:
        return x, y
    return x + radio * x / d, y + radio * y / d


def objetivo_desde(obj: dict, frame: str) -> Objetivo:
    """Detección de detectar.py -> Objetivo. Exige posición y medidas."""
    posicion = (obj.get('posiciones') or {}).get(frame)
    if posicion is None:
        raise ErrorLimite(f'el objeto no tiene posición en {frame} (¿fuera del rango de '
                          'la cámara de profundidad?)')
    medidas = [obj.get(k) for k in ('radio_m', 'alto_m', 'base_z_m')]
    if any(v is None for v in medidas):
        raise ErrorLimite('no se ha podido medir el objeto (tamaño o mesa): mira de frente '
                          'con la cabeza inclinada y vuelve a detectar')
    radio, alto, base_z = (float(v) for v in medidas)
    for nombre, v in (('posición', posicion[0]), ('posición', posicion[1]),
                      ('radio', radio), ('alto', alto), ('base', base_z)):
        if not math.isfinite(v):
            raise ErrorLimite(f'{nombre} del objeto no válido')
    cx, cy = centro_objeto(posicion, radio)
    return Objetivo((cx, cy, base_z + alto / 2.0), radio, alto, base_z)


def altura_agarre(o: Objetivo, margen_mesa: float, margen_arriba: float) -> float:
    """A media altura, pero nunca tan bajo que la palma toque la mesa."""
    z = max(o.centro[2], o.base_z + margen_mesa)
    tope = o.base_z + o.alto - margen_arriba
    if z > tope:
        raise ErrorLimite(f'objeto demasiado bajo para el agarre lateral ({o.alto * 100:.0f} cm;'
                          f' mínimo {(margen_mesa + margen_arriba) * 100:.1f} cm)')
    return z


def validar_objetivo(o: Objetivo, m: dict, apertura_max: float) -> Punto:
    """Comprueba tamaño y alcance. Devuelve el punto de agarre."""
    diametro_max = apertura_max - m['holgura_pinza_m']
    if 2 * o.radio > diametro_max:
        raise ErrorLimite(f'objeto demasiado ancho para la pinza ({o.radio * 200:.1f} cm > '
                          f'{diametro_max * 100:.1f} cm)')
    z = altura_agarre(o, m['margen_mesa_m'], m['margen_arriba_m'])
    a = m['alcance']
    validar_rango('x del objeto', o.centro[0], *a['x'], ' m')
    validar_rango('y del objeto', o.centro[1], *a['y'], ' m')
    validar_rango('altura de agarre', z, *a['z'], ' m')
    return (o.centro[0], o.centro[1], z)


def reencontrar(objetos: Sequence[dict], xy: Sequence[float], frame: str,
                tolerancia: float) -> Optional[int]:
    """Índice del objeto nuevo más cercano a la posición anterior (o None)."""
    mejor, distancia = None, tolerancia
    for i, obj in enumerate(objetos):
        p = (obj.get('posiciones') or {}).get(frame)
        if p is None:
            continue
        d = math.hypot(p[0] - xy[0], p[1] - xy[1])
        if d <= distancia:
            mejor, distancia = i, d
    return mejor


def q_yaw(yaw: float) -> Tuple[float, float, float, float]:
    """Cuaternión (x, y, z, w) de un giro yaw: pinza horizontal apuntando a ese ángulo."""
    return (0.0, 0.0, math.sin(yaw / 2.0), math.cos(yaw / 2.0))


def punto_pre_agarre(agarre: Punto, yaw: float, distancia: float) -> Punto:
    """`distancia` antes del agarre, en la dirección de llegada."""
    return (agarre[0] - distancia * math.cos(yaw), agarre[1] - distancia * math.sin(yaw),
            agarre[2])


def punto_agarre(centro: Punto, yaw: float, radio: float, palma: float,
                 holgura: float) -> Punto:
    """Punto al que se lleva gripper_grasping_frame para que el objeto quede entre las yemas.

    Ese frame está `palma` por delante de la palma, no en el centro de las yemas: se
    para antes del centro del objeto para que entre la palma y el objeto quede `holgura`.
    """
    return punto_pre_agarre(centro, yaw, radio + holgura - palma)


def apertura_cierre(radio: float, margen: float) -> float:
    """Cerrar un poco menos que el diámetro: aprieta sin estrujar (en Gazebo sale volando)."""
    return max(0.0, 2.0 * radio - margen)


def hay_agarre(dedos: Sequence[float], apertura_ordenada: float, umbral: float) -> bool:
    """Si la pinza llega a lo ordenado no hay nada entre los dedos; con un objeto se queda
    en su diámetro. Se mira la SUMA: los dedos son independientes y con el objeto
    descentrado uno llega a su posición y el otro no."""
    return sum(dedos) > apertura_ordenada + umbral


def estirar_tiempos(tiempos: Sequence[float], velocidades: Sequence[Sequence[float]],
                    escala: float) -> Tuple[List[float], List[List[float]]]:
    """compute_cartesian_path devuelve el camino a velocidad máxima: tiempos / escala y
    velocidades * escala."""
    if not 0.0 < escala <= 1.0:
        raise ValueError('la escala debe estar en (0, 1]')
    return ([t / escala for t in tiempos],
            [[v * escala for v in vs] for vs in velocidades])


def losa_mesa(o: Objetivo, mesa: dict) -> Tuple[Punto, Tuple[float, float, float]]:
    """Caja (centro, medidas x, y, z) que hace de mesa bajo el objeto: su cara de arriba
    está en la base del objeto. La mesa real no se ve entera; esto evita que MoveIt
    meta el brazo por debajo."""
    largo = mesa['delante_m'] + mesa['detras_m']
    cx = o.centro[0] - mesa['delante_m'] + largo / 2.0
    return ((cx, o.centro[1], o.base_z - mesa['grosor_m'] / 2.0),
            (largo, mesa['ancho_m'], mesa['grosor_m']))


def vecinos(objetos: Sequence[dict], indice_objetivo: int, frame: str,
            por_defecto: dict) -> List[Tuple[Punto, float, float]]:
    """Los demás objetos detectados como cilindros (centro, alto, radio) para la escena."""
    salida = []
    for i, obj in enumerate(objetos):
        p = (obj.get('posiciones') or {}).get(frame)
        if i == indice_objetivo or p is None:
            continue
        radio = obj.get('radio_m') or por_defecto['radio_m']
        alto = obj.get('alto_m') or por_defecto['alto_m']
        base = obj.get('base_z_m')
        cx, cy = centro_objeto(p, radio)
        cz = base + alto / 2.0 if base is not None else p[2]
        salida.append(((cx, cy, cz), alto, radio))
    return salida


# --- Con ROS ------------------------------------------------------------------------

def revisar_moveit(resultado) -> Optional[str]:
    if resultado.error_code.val != MOVEIT_OK:
        return f'MoveIt error_code {resultado.error_code.val}'
    return None


def _pose(p: Punto, q=(0.0, 0.0, 0.0, 1.0)):
    from geometry_msgs.msg import Pose
    pose = Pose()
    pose.position.x, pose.position.y, pose.position.z = (float(c) for c in p)
    (pose.orientation.x, pose.orientation.y,
     pose.orientation.z, pose.orientation.w) = (float(c) for c in q)
    return pose


def _segundos(d) -> float:
    return d.sec + d.nanosec * 1e-9


class Manipulador:
    """Escena, planificación y ejecución con MoveIt. Todas las esperas con esperar()
    (Ctrl+C atendido); nunca spin_until_future_complete."""

    def __init__(self, nodo, config: dict):
        self.nodo, self.config = nodo, config
        self.m = config['manipulacion']
        self.escala = self.m['escalado_velocidad']

    def log(self, texto: str) -> None:
        self.nodo.get_logger().info(texto)

    # Servicios ------------------------------------------------------------------
    def servicio(self, tipo, nombre: str, peticion, tiempo_s: float = 30.0):
        cliente = self.nodo.create_client(tipo, nombre)
        try:
            if not cliente.wait_for_service(timeout_sec=self.config['espera_servidor_s']):
                raise _Aborto(error(SIN_SERVIDOR, f'el servicio {nombre} no está disponible'))
            futuro = cliente.call_async(peticion)
            if not esperar(self.nodo, futuro.done, tiempo_s):
                raise _Aborto(error(TIMEOUT, f'{nombre} no responde'))
            return futuro.result()
        finally:
            self.nodo.destroy_client(cliente)

    # Escena -----------------------------------------------------------------------
    def _id(self, nombre: str) -> str:
        return self.m['prefijo_escena'] + nombre

    def cilindro(self, nombre: str, centro: Punto, alto: float, radio: float, quitar=False):
        return self._objeto(nombre, 'CYLINDER', [alto, radio], centro, quitar)

    def caja(self, nombre: str, centro: Punto, medidas, quitar=False):
        return self._objeto(nombre, 'BOX', list(medidas), centro, quitar)

    def _objeto(self, nombre, tipo, medidas, centro, quitar):
        from moveit_msgs.msg import CollisionObject
        from shape_msgs.msg import SolidPrimitive
        o = CollisionObject(id=self._id(nombre),
                            operation=CollisionObject.REMOVE if quitar else CollisionObject.ADD)
        o.header.frame_id = self.m['frame']
        if not quitar:
            o.primitives = [SolidPrimitive(type=getattr(SolidPrimitive, tipo),
                                           dimensions=[float(d) for d in medidas])]
            o.primitive_poses = [_pose(centro)]
        return o

    def aplicar(self, objetos=(), adjuntos=()) -> None:
        from moveit_msgs.msg import PlanningScene, RobotState
        from moveit_msgs.srv import ApplyPlanningScene
        escena = PlanningScene(is_diff=True)
        escena.world.collision_objects = list(objetos)
        escena.robot_state = RobotState(is_diff=True, attached_collision_objects=list(adjuntos))
        r = self.servicio(ApplyPlanningScene, self.m['servicio_escena'],
                          ApplyPlanningScene.Request(scene=escena))
        if not r.success:
            raise _Aborto(error(FALLO, 'MoveIt no acepta los cambios de la escena'))

    def adjuntar(self, objeto) -> None:
        from moveit_msgs.msg import AttachedCollisionObject
        self.aplicar(adjuntos=[AttachedCollisionObject(
            link_name=self.m['link'], object=objeto, touch_links=list(self.m['touch_links']))])

    def limpiar(self, conservar_adjuntos: bool = False) -> None:
        """Quita de la escena todo lo que puso coger (los ids con el prefijo)."""
        from moveit_msgs.msg import (AttachedCollisionObject, CollisionObject,
                                     PlanningSceneComponents)
        from moveit_msgs.srv import GetPlanningScene
        componentes = PlanningSceneComponents.WORLD_OBJECT_NAMES
        if not conservar_adjuntos:
            componentes |= PlanningSceneComponents.ROBOT_STATE_ATTACHED_OBJECTS
        r = self.servicio(GetPlanningScene, self.m['servicio_leer_escena'],
                          GetPlanningScene.Request(components=PlanningSceneComponents(
                              components=componentes)))
        prefijo = self.m['prefijo_escena']
        mundo = [o.id for o in r.scene.world.collision_objects if o.id.startswith(prefijo)]
        adjuntos = [] if conservar_adjuntos else [
            a.object.id for a in r.scene.robot_state.attached_collision_objects
            if a.object.id.startswith(prefijo)]
        if not mundo and not adjuntos:
            return
        quitar = lambda i: CollisionObject(id=i, operation=CollisionObject.REMOVE)  # noqa: E731
        # Soltar un adjunto lo devuelve al mundo: se suelta y se borra a la vez
        self.aplicar([quitar(i) for i in set(mundo) | set(adjuntos)],
                     [AttachedCollisionObject(link_name=self.m['link'], object=quitar(i))
                      for i in adjuntos])

    # Planificar y mover ------------------------------------------------------------
    def planificar(self, punto: Punto, yaw: float):
        """Plan (sin moverse) hasta el punto con la pinza horizontal a ese yaw, o None."""
        from moveit_msgs.action import MoveGroup
        from moveit_msgs.msg import (BoundingVolume, Constraints, MotionPlanRequest,
                                     OrientationConstraint, PlanningOptions, PositionConstraint)
        from shape_msgs.msg import SolidPrimitive
        m = self.m
        objetivo = _pose(punto, q_yaw(yaw))
        pc = PositionConstraint(link_name=m['link'], weight=1.0)
        pc.header.frame_id = m['frame']
        pc.constraint_region = BoundingVolume(
            primitives=[SolidPrimitive(type=SolidPrimitive.SPHERE,
                                       dimensions=[m['tolerancia_posicion_m']])],
            primitive_poses=[objetivo])
        t = m['tolerancia_orientacion_rad']
        oc = OrientationConstraint(link_name=m['link'], orientation=objetivo.orientation,
                                   absolute_x_axis_tolerance=t, absolute_y_axis_tolerance=t,
                                   absolute_z_axis_tolerance=t, weight=1.0)
        oc.header.frame_id = m['frame']
        req = MotionPlanRequest(group_name=m['grupo'],
                                num_planning_attempts=m['intentos_planificador'],
                                allowed_planning_time=float(m['tiempo_planificacion_s']),
                                max_velocity_scaling_factor=self.escala,
                                max_acceleration_scaling_factor=self.escala)
        req.goal_constraints = [Constraints(position_constraints=[pc],
                                            orientation_constraints=[oc])]
        goal = MoveGroup.Goal(request=req, planning_options=PlanningOptions(plan_only=True))
        r = enviar_accion(self.nodo, self.config, MoveGroup, m['accion_planificar'], goal,
                          m['tiempo_planificacion_s'] + self.config['tiempo_extra_s'],
                          f'planificar pre-agarre a {math.degrees(yaw):+.0f}°', revisar_moveit)
        if r.codigo == SIN_SERVIDOR:
            raise _Aborto(r)
        return r.datos['resultado'].planned_trajectory if r.exito else None

    def recta(self, punto: Punto, yaw: float, inicio=None):
        """Camino recto de la pinza hasta el punto (desde `inicio` o desde donde está).
        Devuelve (fracción conseguida, trayectoria ya ralentizada)."""
        from moveit_msgs.srv import GetCartesianPath
        m = self.m
        req = GetCartesianPath.Request(group_name=m['grupo'], link_name=m['link'],
                                       waypoints=[_pose(punto, q_yaw(yaw))],
                                       max_step=float(m['paso_cartesiano_m']),
                                       avoid_collisions=True)
        req.header.frame_id = m['frame']
        if inicio is not None:
            req.start_state = inicio
        r = self.servicio(GetCartesianPath, m['servicio_cartesiano'], req)
        self._ralentizar(r.solution)
        return r.fraction, r.solution

    def _ralentizar(self, tray) -> None:
        from builtin_interfaces.msg import Duration
        puntos = tray.joint_trajectory.points
        tiempos, vels = estirar_tiempos([_segundos(p.time_from_start) for p in puntos],
                                        [list(p.velocities) for p in puntos], self.escala)
        for p, t, v in zip(puntos, tiempos, vels):
            p.time_from_start = Duration(sec=int(t), nanosec=int((t - int(t)) * 1e9))
            p.velocities = v
            p.accelerations = []

    @staticmethod
    def estado_final(tray):
        """Estado del robot al acabar la trayectoria (para planificar lo siguiente)."""
        from moveit_msgs.msg import RobotState
        from sensor_msgs.msg import JointState
        jt = tray.joint_trajectory
        return RobotState(is_diff=True, joint_state=JointState(
            name=list(jt.joint_names), position=list(jt.points[-1].positions)))

    def ejecutar(self, tray, descripcion: str) -> Resultado:
        from moveit_msgs.action import ExecuteTrajectory
        puntos = tray.joint_trajectory.points
        duracion = _segundos(puntos[-1].time_from_start) if puntos else 0.0
        controladores = self.config['postura']['controladores']
        return enviar_accion(self.nodo, self.config, ExecuteTrajectory, self.m['accion_ejecutar'],
                             ExecuteTrajectory.Goal(trajectory=tray),
                             duracion * self.m['factor_tiempo'] + self.config['tiempo_extra_s'],
                             f'{descripcion} ({duracion:.0f} s)', revisar_moveit,
                             al_cancelar=lambda n: mantener_posicion(n, self.config,
                                                                     controladores))

    def pinza(self, apertura: str) -> Resultado:
        orden = pinza.preparar(SimpleNamespace(apertura=apertura, velocidad=None), self.config)
        return orden.ejecutar(self.nodo, self.config)

    def dedos(self) -> Optional[List[float]]:
        arts = self.config['pinza']['articulaciones']
        estado = leer_articulaciones(self.nodo, self.config, arts)
        return None if estado is None else [estado[a] for a in arts]


class _Aborto(Exception):
    """Para cortar la secuencia con un Resultado de error."""

    def __init__(self, resultado: Resultado):
        super().__init__(resultado.mensaje)
        self.resultado = resultado


def _exigir(resultado: Resultado) -> Resultado:
    if not resultado.exito:
        raise _Aborto(resultado)
    return resultado


@dataclass(frozen=True)
class OrdenCoger:
    numero: int
    visto_xy: Tuple[float, float]    # cara vista en la última detección (base_footprint)
    objetos_pedidos: Tuple[str, ...]
    modelo: str
    ruta_imagen: str
    descripcion: str

    def ejecutar(self, nodo, config: dict) -> Resultado:
        mov = Manipulador(nodo, config)
        try:
            mov.limpiar()                       # restos de un coger anterior
            return self._secuencia(mov, nodo, config)
        except _Aborto as e:
            return e.resultado
        finally:
            try:
                mov.limpiar(conservar_adjuntos=True)
            except _Aborto as e:
                nodo.get_logger().error(f'no se pudo limpiar la escena: {e}')

    def _secuencia(self, mov: Manipulador, nodo, config: dict) -> Resultado:
        m = config['manipulacion']
        frame = m['frame']

        # 1. Volver a mirar: si el objeto se ha movido, se coge donde está ahora
        mov.log('volviendo a detectar el objeto')
        vista = detectar.OrdenDetectar(self.objetos_pedidos, self.modelo, self.ruta_imagen,
                                       'volver a detectar').ejecutar(nodo, config)
        _exigir(vista)
        objetos = vista.datos['objetos']
        indice = reencontrar(objetos, self.visto_xy, frame, m['tolerancia_reencontrar_m'])
        if indice is None:
            return error(FALLO, f'la caja {self.numero} ya no está donde estaba: vuelve a detectar')
        try:
            objetivo = objetivo_desde(objetos[indice], frame)
            agarre = validar_objetivo(objetivo, m, config['pinza']['apertura_max'])
        except ErrorLimite as e:
            return error(LIMITE, f'al volver a detectar: {e}')
        mov.log(f'objetivo en ({agarre[0]:.3f}, {agarre[1]:.3f}), agarre a z {agarre[2]:.3f}; '
                f'radio {objetivo.radio * 100:.1f} cm, alto {objetivo.alto * 100:.1f} cm')

        # 2. Escena
        cilindro = mov.cilindro('objetivo', objetivo.centro, objetivo.alto, objetivo.radio)
        centro_losa, medidas_losa = losa_mesa(objetivo, m['mesa'])
        escena = [mov.caja('mesa', centro_losa, medidas_losa), cilindro]
        escena += [mov.cilindro(f'vecino_{i}', c, h, r) for i, (c, h, r) in
                   enumerate(vecinos(objetos, indice, frame, m['vecino_por_defecto']))]
        mov.aplicar(escena)

        # 3. Abrir
        _exigir(mov.pinza('abrir'))

        # 4. Ángulo de llegada: pre-agarre planificado + recta comprobada desde su final
        quitar_objetivo = mov.cilindro('objetivo', objetivo.centro, 0, 0, quitar=True)
        elegido = None
        for grados in m['yaws_deg']:
            yaw = math.radians(grados)
            pre = punto_pre_agarre(agarre, yaw, m['distancia_pre_agarre_m'])
            for intento in range(m['intentos_por_yaw']):
                plan = mov.planificar(pre, yaw)
                if plan is None:
                    break                     # este ángulo no tiene pre-agarre
                mov.aplicar([quitar_objetivo])   # al acercarse ya no estará en la escena
                destino = punto_agarre(agarre, yaw, objetivo.radio, m['palma_m'],
                                       m['holgura_palma_m'])
                fraccion, aprox = mov.recta(destino, yaw, mov.estado_final(plan))
                mov.aplicar([cilindro])
                mov.log(f'yaw {grados:+d}° intento {intento + 1}: recta {fraccion:.0%}')
                if fraccion >= m['fraccion_recta_min']:
                    elegido = (yaw, plan, aprox, destino)
                    break
            if elegido:
                break
        if elegido is None:
            return error(FALLO, 'no hay forma de llegar al objeto (ningún ángulo con '
                                'pre-agarre y aproximación recta)')
        yaw, plan, aprox, destino = elegido

        # 5. Pre-agarre y aproximación (la recta YA comprobada desde el final del plan)
        _exigir(mov.ejecutar(plan, 'ir al pre-agarre'))
        mov.aplicar([quitar_objetivo])
        _exigir(mov.ejecutar(aprox, 'acercarse en línea recta'))

        # 6. Cerrar y comprobar
        cierre = apertura_cierre(objetivo.radio, m['margen_cierre_m'])
        _exigir(mov.pinza(f'{cierre:.4f}'))
        dedos = mov.dedos()
        if dedos is None:
            return error(SIN_ESTADO, 'no llega la posición de los dedos')
        pre = punto_pre_agarre(agarre, yaw, m['distancia_pre_agarre_m'])
        if not hay_agarre(dedos, cierre, m['umbral_agarre_m']):
            mov.log(f'dedos en {dedos}: no hay nada entre ellos')
            mov.pinza('abrir')
            fraccion, retirada = mov.recta(pre, yaw)
            mov.log(f'retirada en línea recta posible: {fraccion:.0%}')
            # Un tramo parcial también vale: el camino ya está libre de colisiones
            if fraccion >= m['fraccion_retirada_min'] and mov.ejecutar(
                    retirada, 'retirarse en línea recta').exito:
                donde = f'se ha retirado ({fraccion:.0%} del camino al pre-agarre)'
            else:
                donde = 'no ha podido retirarse: brazo junto a la mesa'
            return error(FALLO, f'no lo ha cogido (la pinza se cerró sin nada); {donde}. '
                                'Vuelve a detectar y prueba otra vez')

        # 7. Adjuntar y levantar
        mov.adjuntar(cilindro)
        arriba = (destino[0], destino[1], destino[2] + m['elevacion_m'])
        fraccion, subida = mov.recta(arriba, yaw)
        if fraccion < m['fraccion_recta_min']:
            return error(FALLO, f'lo tiene en la pinza pero no puede levantarlo en línea recta '
                                f'({fraccion:.0%}); brazo extendido')
        _exigir(mov.ejecutar(subida, f'levantar {m["elevacion_m"] * 100:.0f} cm'))
        dedos = mov.dedos()
        if dedos is not None and not hay_agarre(dedos, cierre, m['umbral_agarre_m']):
            return error(FALLO, 'se le ha caído al levantarlo; brazo extendido')
        return ok(f'{self.descripcion}: cogido y levantado {m["elevacion_m"] * 100:.0f} cm '
                  f'(llegada a {math.degrees(yaw):+.0f}°, dedos a '
                  f'{sum(dedos or [0]) * 100:.1f} cm). Brazo extendido: "postura home" antes '
                  'de navegar', {'yaw_deg': math.degrees(yaw), 'dedos': dedos,
                                 'agarre': agarre})


# --- Primitiva ------------------------------------------------------------------------

def argumentos(parser):
    parser.add_argument('numero', type=int, help='número de caja de la última detección')


def preparar(args, config):
    m = config['manipulacion']
    p = config['percepcion']
    deteccion = leer_deteccion(p['fichero_ultima'])
    obj = elegir_detectado(deteccion, args.numero, time.time(), m['edad_max_deteccion_s'])
    objetivo = objetivo_desde(obj, m['frame'])
    validar_objetivo(objetivo, m, config['pinza']['apertura_max'])
    pedidos = tuple(deteccion.get('objetos_pedidos') or ())
    modelo = deteccion.get('modelo') or p['modelo']
    if not pedidos or modelo not in p['pesos']:
        raise ErrorLimite('la última detección está incompleta: vuelve a detectar')
    ruta = os.path.join(config['camara']['carpeta_fotos'],
                        time.strftime('coger_%Y%m%d_%H%M%S.png'))
    visto = obj['posiciones'][m['frame']]
    return OrdenCoger(args.numero, (float(visto[0]), float(visto[1])), pedidos, modelo, ruta,
                      f'coger caja {args.numero} ("{obj.get("objeto", "?")}")')


if __name__ == '__main__':
    raise SystemExit(ejecutar_primitiva('Coge con la pinza un objeto ya detectado',
                                        argumentos, preparar))
