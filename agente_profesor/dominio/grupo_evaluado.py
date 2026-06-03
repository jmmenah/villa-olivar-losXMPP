"""Modelo de dominio ``GrupoEvaluado`` y derivaciones asociadas.

Cada **grupo** que el supervisor descubre en el registro REST se
representa con una instancia de :class:`GrupoEvaluado`. La instancia
recoge la composición pública observada (Centralita + los dos
especialistas que el grupo haya hecho públicos), el estado de
presencia en el registro (regla acumulativa del plan §7.2,
*centrada en la Centralita*) y los instantes que documentan cuándo
se descubrió el grupo por primera vez y cuándo se le vio por
última vez.

El módulo expone también dos funciones puras que el resto del
supervisor invoca:

- :func:`deducir_roles_privados_esperados` calcula los roles
  especialistas que el grupo NO ha hecho públicos a partir de los
  públicos observados. Se usa de forma puramente informativa en la
  cabecera de cada grupo del panel; el supervisor no sondea estos
  privados (decisión cerrada del plan §6.2).
- :func:`determinar_presencia` aplica la regla de presencia
  centrada en la Centralita (plan §7.2) a una vista del registro
  REST para un grupo, devolviendo el valor de
  :class:`PresenciaRegistro` que corresponde.

Ambas funciones son **puras y deterministas**: su única entrada es
el estado observado, y devuelven el resultado sin tocar el reloj
ni el log. Eso facilita los tests y permite reutilizarlas desde el
test de coherencia de los catálogos.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import Optional


# ─── Vocabulario de roles ───────────────────────────────────────────────────

# Rol de la Centralita 112. Aparece como cadena suelta porque se
# usa también desde funciones de comparación con los valores que
# devuelve el registro REST.
ROL_CENTRALITA: str = "centralita"

# Los cuatro roles especialistas reconocidos en el Nivel 3.
# Coinciden literalmente con el catálogo del registro REST
# (doc/registro_rest_para_clientes.md) y con el enum
# ``RolEspecialista`` del paquete ``contrato/`` de la rama
# ``evaluacion-profesor``.
ROLES_ESPECIALISTAS: tuple[str, ...] = (
    "bomberos",
    "sanitario",
    "policia",
    "municipal",
)


class PresenciaRegistro(str, Enum):
    """Estado de presencia del grupo en el registro REST.

    La regla se centra en la Centralita porque el supervisor utiliza
    la visibilidad principalmente para enviar escenarios, y la
    Centralita es el único punto de entrada externo del grupo (plan
    §7.2 y §6.1).
    """

    # La Centralita figura en el registro y todos los especialistas
    # públicos esperados también. Inyectable.
    ACTIVO = "activo"

    # La Centralita figura en el registro, pero falta alguno de los
    # especialistas públicos observados anteriormente. Inyectable
    # (marca informativa en el panel para el rol caído).
    PARCIAL = "parcial"

    # La Centralita no figura en el registro o no responde. El grupo
    # **deja de ser inyectable** mientras la Centralita no reaparezca.
    AUSENTE = "ausente"


class EstadoObservado(str, Enum):
    """Estado observado de un agente público tras sondearlo por A2A.

    Lo materializa la tarea periódica del sondeo (plan §6.3 y
    fase F2 del §12) a partir de la respuesta al `tasks/send` con
    `ConsultaEstado`. Los tres valores capturan las tres
    situaciones que el supervisor distingue en la pestaña
    *Estados de agentes* del panel:

    - **operativo**: el agente respondió a tiempo con un
      `EstadoAgente` parseable. La cadena interna que el grupo
      use para describir su propio estado (`libre`, `ocupado`,
      `esperando_recurso`, …) se conserva en `detalle_estado`
      del :class:`AgentePublico`, pero no afecta a este enum.
    - **degradado**: el agente respondió **dentro del plazo**
      pero la respuesta no es satisfactoria: la `Task` terminó
      en `failed`, el `DataPart` no se pudo interpretar como
      `EstadoAgente`, o la respuesta no encajó con el esquema.
      El agente "está vivo" pero su sondeo no es fiable.
    - **no_responde**: el agente no respondió dentro del
      `timeout_consulta_estado` (5 s por defecto), o la conexión
      HTTP fue rechazada. El panel lo presenta como caído.

    El cuarto valor :data:`EstadoObservado.SIN_SONDEAR` cubre el
    caso en que el agente está descubierto pero todavía no ha
    sido objeto de ningún sondeo (típicamente justo después de
    F1, antes de que la tarea de F2 haya realizado su primera
    ronda). Permite distinguir "no se ha probado aún" de "se
    probó y no respondió".
    """

    OPERATIVO = "operativo"
    DEGRADADO = "degradado"
    NO_RESPONDE = "no_responde"
    SIN_SONDEAR = "sin_sondear"


# ─── Agente público ─────────────────────────────────────────────────────────

@dataclass
class AgentePublico:
    """Un agente público de un grupo descubierto en el registro REST.

    Los campos identificativos (``rol``, ``url_a2a``, ``agente_id``)
    se rellenan en la fase F1 (descubrimiento). Los campos de
    estado (``estado_observado``, ``ultima_observacion``,
    ``detalle_estado`` y ``emergencia_actual``) se actualizan en
    la fase F2 (sondeo A2A) por la tarea periódica del módulo
    :mod:`agente_profesor.comportamientos.sondeo`.
    """

    # Rol del agente. Para la Centralita, vale ``"centralita"``;
    # para los especialistas, uno de :data:`ROLES_ESPECIALISTAS`.
    rol: str

    # URL A2A donde el agente atiende ``POST /a2a``. Es la URL que el
    # supervisor invocará en F2 (sondeo) y en F3 (inyección, solo
    # para la Centralita).
    url_a2a: str

    # Identificador único del agente devuelto por el registro REST
    # en el alta. Sirve como clave estable cuando dos rondas de
    # descubrimiento devuelven el mismo agente.
    agente_id: str

    # Instante (UTC) en que el supervisor vio por primera vez este
    # agente. Útil para depurar reinicios.
    instante_primer_descubrimiento: datetime

    # Instante (UTC) de la última ronda de descubrimiento en la que
    # el agente seguía en el registro. Se compara con la cadencia
    # de redescubrimiento para detectar caídas.
    instante_ultima_presencia: datetime

    # Estado observado tras el último sondeo A2A. Se inicializa a
    # SIN_SONDEAR en el descubrimiento (F1) y la tarea de sondeo
    # (F2) lo actualiza en cada ronda.
    estado_observado: EstadoObservado = EstadoObservado.SIN_SONDEAR

    # Instante (UTC) del último sondeo exitoso. ``None`` mientras el
    # agente esté en :data:`EstadoObservado.SIN_SONDEAR`.
    ultima_observacion: Optional[datetime] = None

    # Cadena libre que el grupo devuelve en el campo ``estado`` del
    # ``EstadoAgente`` (p. ej. ``"libre"``, ``"ocupado"``,
    # ``"esperando_recurso"``). Se preserva para que la pestaña
    # *Estados de agentes* del panel pueda mostrarla tal cual. Vacía
    # mientras el agente no haya sido sondeado o haya respondido
    # con un esquema inválido.
    detalle_estado: str = ""

    # Identificador de la emergencia que el agente está atendiendo,
    # si lo informa en el ``EstadoAgente``. Útil para correlacionar
    # un público "ocupado" con el seguimiento abierto del que se
    # ocupa (F3).
    emergencia_actual: Optional[str] = None


# ─── Grupo evaluado ─────────────────────────────────────────────────────────

@dataclass
class GrupoEvaluado:
    """Estado interno del supervisor para un grupo descubierto.

    El supervisor mantiene un diccionario ``{id_grupo: GrupoEvaluado}``
    que se actualiza en cada ronda de descubrimiento. La regla
    acumulativa del plan §7.2 garantiza que una entrada **nunca se
    elimina** dentro de la misma sesión: si la Centralita cae,
    ``presencia_en_registro`` pasa a :data:`PresenciaRegistro.AUSENTE`,
    pero la entrada sigue siendo seleccionable en la barra lateral
    para consultar los seguimientos acumulados.

    En F1 solo se rellenan los campos identificativos y de presencia.
    Los seguimientos y el log se materializan en F3 y F4
    respectivamente.
    """

    # Identificador del grupo. Coincide literalmente con el campo
    # ``grupo`` del registro REST (común a los tres registros
    # públicos del mismo grupo).
    id_grupo: str

    # Nombre legible del grupo. Por defecto coincide con
    # ``id_grupo`` hasta que el grupo declare uno propio en su
    # Agent Card; F2 podrá refinarlo a partir de la Agent Card de
    # la Centralita.
    nombre: str

    # URL A2A de la Centralita del grupo, replicada también dentro
    # de :attr:`publicos`. Se duplica aquí para que el inyector (F3)
    # acceda a ella sin recorrer la lista de públicos.
    url_centralita: str

    # Estado de presencia del grupo en el registro, calculado por
    # :func:`determinar_presencia` en cada ronda.
    presencia_en_registro: PresenciaRegistro

    # Instante (UTC) en que el supervisor descubrió el grupo por
    # primera vez. Nunca se reescribe una vez fijado (regla
    # acumulativa).
    instante_primer_descubrimiento: datetime

    # Instante (UTC) de la última ronda en la que la Centralita del
    # grupo seguía en el registro. Cuando ``presencia_en_registro``
    # pasa a ``AUSENTE``, conserva el último instante visto para que
    # la cabecera del panel pueda mostrar "caído desde HH:MM:SS".
    instante_ultima_presencia: datetime

    # Agentes públicos descubiertos hasta ahora. Incluye la
    # Centralita (rol ``"centralita"``) y los especialistas públicos
    # que el grupo haya registrado (típicamente dos). Se conserva
    # acumulativamente: si un especialista cae en una ronda, su
    # entrada se mantiene en la lista para que el panel pueda
    # mostrarlo como "no operativo" en F2.
    publicos: list[AgentePublico] = field(default_factory=list)

    # Roles especialistas que el grupo NO ha hecho públicos,
    # deducidos por la combinatoria de §4 del plan. Solo a título
    # informativo: el supervisor no los sondea ni los inyecta.
    roles_privados_esperados: list[str] = field(default_factory=list)


# ─── Funciones de derivación puras ──────────────────────────────────────────

def deducir_roles_privados_esperados(
    roles_publicos_observados: list[str],
) -> list[str]:
    """Calcula los roles especialistas privados deducidos por contrato.

    Args:
        roles_publicos_observados: Lista de roles que el supervisor
            ha visto registrados como públicos para el grupo. Puede
            incluir o no la Centralita; se ignora porque no es un
            especialista.

    Returns:
        Lista ordenada con los roles de :data:`ROLES_ESPECIALISTAS`
        que **no** aparecen en ``roles_publicos_observados``. La
        lista se devuelve en el orden canónico declarado en
        :data:`ROLES_ESPECIALISTAS` (no en el orden de aparición de
        los públicos) para que el panel los muestre siempre igual.

    Notas:
        - La función es pura: no consulta ningún estado externo.
        - El cardinal de la lista resultante es ``4 - N``, donde
          ``N`` es el número de roles distintos de los cuatro
          especialistas que aparecen en
          ``roles_publicos_observados``. En el caso típico del
          Nivel 3 (dos públicos + dos privados), devuelve dos
          elementos.
        - Si el grupo registra de forma incoherente (p. ej. tres
          especialistas públicos), la lista puede tener un solo
          elemento, cero o incluso ser vacía. La decisión sobre qué
          hacer con esa incoherencia es de
          :func:`determinar_presencia` y de §11 D2 del plan: se
          registra en el log, no se excluye al grupo.
    """
    publicos_especialistas = {
        rol for rol in roles_publicos_observados
        if rol in ROLES_ESPECIALISTAS
    }
    privados = [
        rol for rol in ROLES_ESPECIALISTAS
        if rol not in publicos_especialistas
    ]
    return privados


def determinar_presencia(
    centralita_en_registro: bool,
    publicos_esperados_observados: int,
    total_publicos_esperados: int,
) -> PresenciaRegistro:
    """Devuelve la presencia del grupo en el registro según la regla §7.2.

    La regla está **centrada en la Centralita** porque el supervisor
    utiliza la visibilidad principalmente para enviar escenarios y
    algunos pueden resolverse solo con la Centralita y los privados
    del grupo.

    Args:
        centralita_en_registro: ``True`` si la Centralita del grupo
            aparece en la última ronda de descubrimiento (o, en F2,
            si responde al sondeo A2A).
        publicos_esperados_observados: Número de especialistas
            públicos esperados que están en el registro en esta
            ronda. Excluye la Centralita.
        total_publicos_esperados: Número total de especialistas
            públicos que el grupo ha declarado a lo largo de la
            sesión. Excluye la Centralita.

    Returns:
        - :data:`PresenciaRegistro.AUSENTE` si la Centralita no está
          presente (regla absoluta: sin Centralita, el grupo no es
          inyectable).
        - :data:`PresenciaRegistro.ACTIVO` si la Centralita está y
          todos los especialistas públicos esperados también.
        - :data:`PresenciaRegistro.PARCIAL` si la Centralita está
          pero falta alguno de los especialistas públicos esperados.

    Casos límite:
        - Si ``total_publicos_esperados`` es 0 (grupo recién
          descubierto del que solo se ha visto la Centralita), el
          resultado es :data:`PresenciaRegistro.ACTIVO` siempre que
          la Centralita esté presente: hay menos información que
          incoherencia.
    """
    if not centralita_en_registro:
        resultado = PresenciaRegistro.AUSENTE
    elif publicos_esperados_observados >= total_publicos_esperados:
        resultado = PresenciaRegistro.ACTIVO
    else:
        resultado = PresenciaRegistro.PARCIAL
    return resultado
