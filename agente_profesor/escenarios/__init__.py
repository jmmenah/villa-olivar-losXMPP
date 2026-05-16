"""Paquete del catálogo de escenarios del supervisor del profesor.

Contiene la **infraestructura** de carga y validación de los YAML
de escenario (plan §8.1 y §8.4). El **contenido** de los
escenarios públicos (los YAML de
``agente_profesor/escenarios/publicos/``) se materializará
después de completar la migración del supervisor; los del
catálogo de examen los aporta el profesor el día de la prueba
copiándolos a ``agente_profesor/escenarios/examen/``.

Las dos piezas del paquete:

- :mod:`agente_profesor.escenarios.validacion` — reglas de
  coherencia del plan §8.5 aplicadas a un único escenario y al
  catálogo agregado.
- :mod:`agente_profesor.escenarios.cargador` — recorre los dos
  subdirectorios y materializa los catálogos en memoria.
"""

from agente_profesor.escenarios.cargador import (
    CargadorEscenarios,
    CatalogoPublicoInvalido,
    ResultadoCarga,
)
from agente_profesor.escenarios.validacion import (
    ProblemaValidacion,
    ResultadoValidacion,
    validar_escenario,
    validar_unicidad_de_ids,
)

__all__ = (
    "CargadorEscenarios",
    "CatalogoPublicoInvalido",
    "ProblemaValidacion",
    "ResultadoCarga",
    "ResultadoValidacion",
    "validar_escenario",
    "validar_unicidad_de_ids",
)
