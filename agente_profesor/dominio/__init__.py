"""Modelos de dominio internos del agente supervisor del profesor.

Este paquete contiene los modelos de estado que el supervisor mantiene
**en memoria** para gobernar su comportamiento (lista de grupos
descubiertos, presencia en el registro REST, composición pública
observada, etc.). Son distintos de los modelos vinculantes del
**contrato externo** del Nivel 3 (`AlertaEmergencia`,
`InformeResolucion`, `EventoTraza`, `ConsultaEstado`, `EstadoAgente`,
`AgentCard`…) que viven en el paquete :mod:`contrato` de la raíz
del proyecto (fusión desde la rama ``evaluacion-profesor`` al cierre
de la migración del N3).

Los modelos de este paquete se implementan con ``dataclasses`` (no
con Pydantic) porque:

- No viajan por A2A: las entradas externas son los modelos del
  paquete :mod:`contrato`; estos son solo estado interno del
  supervisor.
- Son estado mutable del proceso; ``dataclasses`` lo hace
  explícito y ligero, sin la ceremonia de los modelos Pydantic.
- Los tests pueden inspeccionar y modificar sus atributos sin
  serializar/deserializar.

Convivencia con :mod:`contrato`:

- El inyector (:mod:`agente_profesor.comportamientos.inyector`)
  construye la ``AlertaEmergencia`` con
  ``contrato.alerta_emergencia.AlertaEmergencia`` antes de enviarla
  (validación Pydantic en el momento de la construcción) y valida
  el ``InformeResolucion`` recibido con
  ``contrato.informe_resolucion.InformeResolucion`` antes de
  guardarlo en el seguimiento.
- El sondeo (:mod:`agente_profesor.comportamientos.sondeo`) usa
  ``contrato.consulta_estado.ConsultaEstado`` para serializar la
  consulta y ``contrato.estado_agente.EstadoAgente`` para validar
  la respuesta del público sondeado.
- :class:`CriterioAceptacion` tipa sus colecciones con los
  enumerados del contrato (``EstadoFinal``, ``RolAgente``); como
  todos heredan de ``str``, los serializadores del panel y la
  métrica de coherencia colaborativa los manejan transparentemente.
- El estado interno del supervisor (``Seguimiento``, almacenamiento
  SQLite, JSON del panel) sigue trabajando con ``dict`` para no
  obligar a serializar/deserializar modelos Pydantic en cada salto
  intermedio.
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
