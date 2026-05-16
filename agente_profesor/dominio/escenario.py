"""Modelo de dominio ``Escenario`` y dataclasses auxiliares.

Cada **escenario de prueba** del supervisor (catálogo público
versionado en `agente_profesor/escenarios/publicos/` o catálogo
de examen añadido a `escenarios/examen/` el día de la prueba) se
representa internamente con una instancia de :class:`Escenario`.
El módulo declara también las dos estructuras anidadas que
acompañan al escenario:

- :class:`CoordinacionRequerida` — distingue escenarios
  individuales de colaborativos (plan §8.2).
- :class:`CriterioAceptacion` — predicado declarativo sobre el
  ``InformeResolucion`` que el supervisor cruzará con
  ``doc/HITOS_EVALUACION.md`` para decidir si una inyección
  supera el hito asociado (plan §8.1).

Como en F1/F2, los modelos son **dataclasses** ligeras (no
Pydantic) porque viven únicamente dentro del supervisor. La
validación contra el esquema —el bloque YAML por escenario— se
hace en :mod:`agente_profesor.escenarios.validacion` para que el
modelo siga siendo trivial y reutilizable desde los tests.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Optional

from contrato.tipos import EstadoFinal
from contrato.traza import RolAgente


# ─── Constantes del catálogo ────────────────────────────────────────────────

# Valores admitidos en el campo ``estado_final`` del
# ``InformeResolucion`` (contrato §4.1). El criterio de aceptación
# de un escenario solo puede listar un subconjunto no vacío de los
# valores del enum :class:`contrato.tipos.EstadoFinal`. Se mantiene
# como ``frozenset[str]`` para que las comparaciones existentes con
# cadenas literales (en YAML, en los serializadores y en la
# coherencia colaborativa) sigan funcionando: ``EstadoFinal`` hereda
# de ``str`` y ``EstadoFinal.RESUELTA == "resuelta"``.
ESTADOS_FINALES_VALIDOS: frozenset[str] = frozenset(
    estado.value for estado in EstadoFinal
)

# Valores admitidos en el campo ``modalidad`` de
# :class:`CoordinacionRequerida` cuando es colaborativa.
MODALIDAD_INDIVIDUAL: str = "individual"
MODALIDAD_COLABORATIVA: str = "colaborativa"

# Procedencia del catálogo del que sale un escenario. Coincide con
# el valor del campo ``procedencia_escenario`` del seguimiento (F3)
# y permite separar inyecciones del catálogo público de las del
# catálogo de examen en la BD SQLite.
PROCEDENCIA_PUBLICA: str = "publico"
PROCEDENCIA_EXAMEN: str = "examen"


# ─── Estructuras anidadas ───────────────────────────────────────────────────

@dataclass(frozen=True)
class CoordinacionRequerida:
    """Modalidad de inyección que el supervisor aplica al escenario.

    Refleja el campo ``coordinacion_requerida`` del YAML, que puede
    declararse de dos formas (plan §8.2):

    - ``coordinacion_requerida: "individual"`` → única Centralita
      destinataria.
    - Bloque colaborativo con
      ``{modalidad: "colaborativa", grupos_minimos: N, ventana_segundos: S}``.

    La función :func:`coordinacion_individual` y la función
    :func:`coordinacion_colaborativa` son las dos formas naturales
    de construir esta dataclass en código (y desde el cargador).
    """

    modalidad: str = MODALIDAD_INDIVIDUAL
    grupos_minimos: int = 1
    ventana_segundos: Optional[float] = None

    @property
    def es_colaborativa(self) -> bool:
        """Atajo legible para los manejadores."""
        return self.modalidad == MODALIDAD_COLABORATIVA


def coordinacion_individual() -> CoordinacionRequerida:
    """Construye la coordinación canónica para un escenario individual."""
    return CoordinacionRequerida(
        modalidad=MODALIDAD_INDIVIDUAL,
        grupos_minimos=1,
        ventana_segundos=None,
    )


def coordinacion_colaborativa(
    *, grupos_minimos: int, ventana_segundos: Optional[float] = None,
) -> CoordinacionRequerida:
    """Construye la coordinación colaborativa con la modalidad fijada.

    Args:
        grupos_minimos: Número mínimo de grupos públicos que el
            profesor debe seleccionar antes de inyectar el
            escenario. Debe ser ≥ 2.
        ventana_segundos: Ventana temporal entre los ``tasks/send``
            del lote colaborativo. Si es ``None``, el supervisor
            aplicará el valor por defecto del
            ``config_profesor.yaml`` (``cadencias.ventana_colaborativa``,
            10 s por defecto; plan §11 D7).
    """
    return CoordinacionRequerida(
        modalidad=MODALIDAD_COLABORATIVA,
        grupos_minimos=grupos_minimos,
        ventana_segundos=ventana_segundos,
    )


@dataclass(frozen=True)
class CriterioAceptacion:
    """Predicado declarativo aplicado al ``InformeResolucion`` recibido.

    Los tres campos describen las condiciones mínimas que el
    informe debe satisfacer para que el seguimiento se considere
    superado. El supervisor evalúa cada campo de forma
    independiente: el seguimiento se acepta solo si los tres
    pasan. La política completa de evaluación está en el contrato
    §7.2.

    Atributos:
        estados_finales_aceptables: Valores de ``estado_final`` del
            informe que se admiten como superación del hito. Debe
            ser un subconjunto no vacío de
            :data:`ESTADOS_FINALES_VALIDOS`.
        roles_requeridos: Conjunto de roles (Centralita y/o
            especialistas) que deben aparecer en la
            ``traza_participacion`` del informe. Subconjunto de
            ``{centralita, bomberos, sanitario, policia, municipal}``.
            Lista vacía = no se exige ningún rol concreto.
        acciones_requeridas: Acciones (cadenas ``snake_case`` del
            campo ``accion`` de ``EventoTraza``) que deben aparecer
            al menos una vez en la traza. Lista vacía = no se
            exige ninguna acción concreta.
    """

    estados_finales_aceptables: tuple[EstadoFinal, ...]
    roles_requeridos: tuple[RolAgente, ...] = ()
    acciones_requeridas: tuple[str, ...] = ()


# ─── Escenario ──────────────────────────────────────────────────────────────

@dataclass(frozen=True)
class Escenario:
    """Una entrada del catálogo de escenarios del supervisor.

    Las instancias son **inmutables**: el cargador las construye
    una vez al arrancar (o al recargar) y el supervisor las
    consume sin modificarlas. Cada inyección al panel deriva del
    escenario una nueva ``AlertaEmergencia`` con un
    ``id_emergencia`` distinto (UUID v4 generado en el momento de
    la inyección) para que un mismo escenario pueda probarse
    varias veces sin colisionar.

    Atributos:
        id: Identificador estable del escenario dentro del catálogo
            cargado. Debe ser único; las reglas de coherencia (plan
            §8.5) lo verifican.
        hito_evaluado: Código del hito al que pertenece el
            escenario (p. ej. ``"H3-E5"``). El supervisor lo
            propaga al seguimiento para que la pestaña *Resumen*
            pueda agregar por hito.
        descripcion: Texto legible para el panel; típicamente la
            primera línea del bloque ``descripcion`` del YAML.
        alerta_emergencia: Plantilla del cuerpo de
            ``AlertaEmergencia`` que el supervisor enviará al
            inyectar el escenario. Es un dict con los campos del
            contrato §3.1 (``texto`` obligatorio; ``ubicacion``,
            ``momento``, ``informador`` opcionales); el supervisor
            añade ``id_emergencia``, ``hito_evaluado`` y
            ``coordinacion`` al construir la alerta concreta.
        criterio_aceptacion: Predicado declarativo aplicado al
            informe de retorno.
        coordinacion_requerida: Modalidad de inyección.
        procedencia: ``"publico"`` o ``"examen"`` según de qué
            subdirectorio se cargó el YAML. Lo asigna el cargador,
            no el alumno.
        ruta_fichero: Ruta absoluta del YAML del que se cargó el
            escenario, útil para los mensajes de error y para el
            log de la sesión. Lo asigna el cargador.
    """

    id: str
    hito_evaluado: str
    descripcion: str
    alerta_emergencia: dict[str, Any]
    criterio_aceptacion: CriterioAceptacion
    coordinacion_requerida: CoordinacionRequerida = field(
        default_factory=coordinacion_individual,
    )
    procedencia: str = PROCEDENCIA_PUBLICA
    ruta_fichero: str = ""
