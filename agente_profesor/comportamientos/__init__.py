"""Comportamientos SPADE del supervisor del profesor.

Cada behaviour vive en su propio módulo para poder probarse de forma
aislada y para que la lectura del agente principal sea sencilla. Los
behaviours del Nivel 2 que se conservan en esta rama como punto de
partida para la migración al Nivel 3 son:

- ``InyectorIncidentesBehaviour`` — Selecciona escenarios del catálogo
  y envía ``request`` con ``DatosEmergencia`` a la Centralita.
- ``VigilanteTimeoutsBehaviour`` — Detecta seguimientos cuyo plazo
  ha caducado y los lleva a estado ``TIMEOUT``.
- ``SondeoEstadoBehaviour`` — Envía periódicamente ``query-ref`` a
  los agentes de cada grupo y registra los ``EstadoAgente``
  recibidos en la pestaña "Estados de agentes" del panel.

El antiguo ``ReceptorRespuestasBehaviour`` se ha eliminado: en el
Nivel 3 la respuesta de la Centralita llega en la propia llamada
A2A y deja de existir un receptor independiente (véase
``docs/agente_profesor/plan_adaptacion_nivel3.md`` §9.3).
"""
from agente_profesor.comportamientos.inyector import (
    InyectorIncidentesBehaviour,
)
from agente_profesor.comportamientos.sondeo import (
    SondeoEstadoBehaviour,
)
from agente_profesor.comportamientos.vigilante import (
    VigilanteTimeoutsBehaviour,
)

__all__ = (
    "InyectorIncidentesBehaviour",
    "SondeoEstadoBehaviour",
    "VigilanteTimeoutsBehaviour",
)
