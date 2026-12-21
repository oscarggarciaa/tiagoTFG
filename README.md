# tiagoTFG

**Robot de servicio controlado por lenguaje natural: un planificador LLM para tareas de manipulación con TIAGo.**

Trabajo de Fin de Grado — Ingeniería Informática, La Salle (Universitat Ramon Llull).

El robot recibe órdenes por voz (*"tráeme la taza de la mesa 1"*), un LLM las convierte en un plan de *skills*, y el robot navega, detecta el objeto, lo coge y lo entrega. Pregunta cuando la orden es ambigua y se recupera de fallos.

## Arquitectura

```
Voz → STT → Planificador LLM → Validador de seguridad → Ejecutor ROS 2 (skills)
                 ▲                                              │
      Mapa semántico + memoria de objetos ◄── Percepción ◄──────┘
```

- **Skills** (actions de ROS 2): `navigate_to`, `look_at`, `detect`, `pick`, `place`, `say`, `ask_user`.
- El LLM **nunca** mueve motores directamente: solo compone skills validadas.

## Plataforma

- TIAGo (PAL Robotics), PAL OS 25.01, ROS 2 Humble.
- Desarrollo y simulación (Gazebo) con el Docker de desarrollo de PAL dentro de una VM Ubuntu.

## Estado

🚧 En desarrollo.
