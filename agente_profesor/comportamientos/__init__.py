"""Tareas asíncronas del supervisor del profesor (Nivel 3).

Cada tarea vive en su propio módulo para poder probarse de forma
aislada y para que la lectura del cliente A2A principal sea
sencilla. Las tareas materializadas hasta la fase F2 del plan
(``docs/agente_profesor/plan_adaptacion_nivel3.md`` §12) son:

- :mod:`agente_profesor.comportamientos.descubrimiento_a2a`
  (fase **F1** ✅) — descubre grupos y públicos consultando el
  registro REST del perfil activo.
- :mod:`agente_profesor.comportamientos.sondeo` (fase **F2** ✅) —
  sondea periódicamente los públicos descubiertos enviando
  ``tasks/send`` con ``ConsultaEstado`` y actualiza el estado
  observado de cada uno.
- :mod:`agente_profesor.comportamientos.vigilante` (fase **F2**, ✅
  esqueleto; cuerpo principal en F3) — define las reglas de
  caducidad por plazo de los seguimientos abiertos y el bucle que
  las aplica. La invocación efectiva se completa en F3, cuando
  exista el inyector de alertas A2A.
- ``InyectorIncidentesBehaviour`` (fase **F3**, pendiente) —
  reescribir sobre ``httpx.AsyncClient`` para emitir
  ``tasks/send`` con ``AlertaEmergencia`` desde el catálogo
  público (§8 del plan).

El antiguo ``ReceptorRespuestasBehaviour`` se ha eliminado: en el
Nivel 3 la respuesta de la Centralita llega en la propia llamada
A2A y deja de existir un receptor independiente (véase
``docs/agente_profesor/plan_adaptacion_nivel3.md`` §9.3).
"""

from agente_profesor.comportamientos.descubrimiento_a2a import (
    ClienteRegistroSupervisor,
    TareaDescubrimiento,
    actualizar_catalogo_de_grupos,
)
from agente_profesor.comportamientos.inyector import (
    ClienteInyectorAlertas,
    OrquestadorInyeccion,
    ResultadoInyeccion,
    aplicar_resultado_a_seguimiento,
)
from agente_profesor.comportamientos.sondeo import (
    ClienteSondeoPublicos,
    ResultadoSondeo,
    TareaSondeoPeriodico,
    aplicar_estado_observado,
)
from agente_profesor.comportamientos.vigilante import (
    TareaVigilanciaSeguimientos,
    debe_caducar_seguimiento,
)

__all__ = (
    "ClienteInyectorAlertas",
    "ClienteRegistroSupervisor",
    "ClienteSondeoPublicos",
    "OrquestadorInyeccion",
    "ResultadoInyeccion",
    "ResultadoSondeo",
    "TareaDescubrimiento",
    "TareaSondeoPeriodico",
    "TareaVigilanciaSeguimientos",
    "actualizar_catalogo_de_grupos",
    "aplicar_estado_observado",
    "aplicar_resultado_a_seguimiento",
    "debe_caducar_seguimiento",
)
