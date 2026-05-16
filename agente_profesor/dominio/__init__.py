"""Modelos de dominio internos del agente supervisor del profesor.

Este paquete contiene los modelos de estado que el supervisor mantiene
**en memoria** para gobernar su comportamiento (lista de grupos
descubiertos, presencia en el registro REST, composición pública
observada, etc.). Son distintos de los modelos vinculantes del
contrato externo, que viven en el paquete ``contrato/`` de la rama
``evaluacion-profesor`` (`AlertaEmergencia`, `InformeResolucion`,
`EventoTraza`…) y se incorporan al árbol del supervisor mediante
fusión cuando se reescribe el inyector (fase F3 del plan).

Los modelos de este paquete se implementan con ``dataclasses`` (no
con Pydantic) porque:

- No salen al exterior por A2A: no hay necesidad de validar entradas
  externas.
- Son estado mutable del supervisor; ``dataclasses`` lo hace
  explícito y ligero.
- Los tests pueden inspeccionar y modificar sus atributos sin la
  ceremonia de los modelos Pydantic.
"""

from agente_profesor.dominio.escenario import (
    CoordinacionRequerida,
    CriterioAceptacion,
    ESTADOS_FINALES_VALIDOS,
    Escenario,
    MODALIDAD_COLABORATIVA,
    MODALIDAD_INDIVIDUAL,
    PROCEDENCIA_EXAMEN,
    PROCEDENCIA_PUBLICA,
    coordinacion_colaborativa,
    coordinacion_individual,
)
from agente_profesor.dominio.grupo_evaluado import (
    AgentePublico,
    EstadoObservado,
    GrupoEvaluado,
    PresenciaRegistro,
    ROLES_ESPECIALISTAS,
    ROL_CENTRALITA,
    deducir_roles_privados_esperados,
    determinar_presencia,
)

__all__ = (
    "AgentePublico",
    "CoordinacionRequerida",
    "CriterioAceptacion",
    "ESTADOS_FINALES_VALIDOS",
    "Escenario",
    "EstadoObservado",
    "GrupoEvaluado",
    "MODALIDAD_COLABORATIVA",
    "MODALIDAD_INDIVIDUAL",
    "PROCEDENCIA_EXAMEN",
    "PROCEDENCIA_PUBLICA",
    "PresenciaRegistro",
    "ROLES_ESPECIALISTAS",
    "ROL_CENTRALITA",
    "coordinacion_colaborativa",
    "coordinacion_individual",
    "deducir_roles_privados_esperados",
    "determinar_presencia",
)
