"""Tarea periódica de descubrimiento de grupos a través del registro REST.

Este módulo materializa la **fase F1** del plan de adaptación al
Nivel 3 (`docs/agente_profesor/plan_adaptacion_nivel3.md`). Su
responsabilidad es localizar, cada cierto intervalo, qué grupos
están publicando sus agentes en el registro REST del perfil activo
y mantener actualizado el estado interno del supervisor con la
regla acumulativa del §7.2 del plan (los grupos descubiertos no
se eliminan dentro de la misma sesión; solo cambia su indicador
de presencia).

El módulo proporciona dos piezas independientes para que cada una
sea probable por separado:

- :class:`ClienteRegistroSupervisor` — abstracción HTTP sobre el
  registro REST. Hace las consultas necesarias para componer una
  vista de todos los públicos de todos los grupos en un instante
  dado. **No** persiste, no aplica la regla acumulativa: solo lee.

- :func:`actualizar_catalogo_de_grupos` — función pura que toma el
  diccionario actual de grupos descubiertos y la última vista del
  registro y devuelve el nuevo diccionario tras aplicar la regla
  acumulativa. No toca HTTP ni el reloj externo.

- :class:`TareaDescubrimiento` — bucle ``asyncio`` que combina
  ambas piezas: cada ``cadencia`` segundos consulta el registro a
  través del cliente, aplica :func:`actualizar_catalogo_de_grupos`
  al estado compartido y, en una iteración futura, notificará al
  panel para que recargue la barra lateral.

La división en tres piezas refleja la separación clásica entre
adaptador (HTTP), lógica de dominio (pura) y orquestación
asíncrona, y permite que los tests unitarios verifiquen cada nivel
sin depender de los demás.
"""

from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timezone
from typing import Any, Callable, Optional, Protocol

import httpx

from agente_profesor.dominio import (
    AgentePublico,
    GrupoEvaluado,
    PresenciaRegistro,
    ROL_CENTRALITA,
    ROLES_ESPECIALISTAS,
    deducir_roles_privados_esperados,
    determinar_presencia,
)


logger = logging.getLogger(__name__)


# ─── Constantes simbólicas ──────────────────────────────────────────────────

# Roles que el supervisor consulta en el registro REST. Coincide con
# la composición esperada del Nivel 3: Centralita + cuatro
# especialistas (de los que cada grupo expone solo dos). Se
# consultan los cuatro especialistas porque el supervisor descubre
# qué dos ha hecho público cada grupo a partir de lo que ve en el
# registro.
ROLES_A_DESCUBRIR: tuple[str, ...] = (
    ROL_CENTRALITA,
    *ROLES_ESPECIALISTAS,
)

# Cadencia por defecto del re-descubrimiento (segundos). Coincide
# con la propuesta del plan §5.3 y se sobrescribe desde
# config/config.yaml mediante ``cadencias.redescubrimiento``.
CADENCIA_REDESCUBRIMIENTO_SEGUNDOS_DEFECTO: float = 60.0

# Cota máxima de espera por defecto al consultar el registro
# (segundos). Coincide con
# ``perfiles_registro.<perfil>.timeout_descubrimiento`` del
# config/config.yaml.
TIMEOUT_DESCUBRIMIENTO_SEGUNDOS_DEFECTO: float = 5.0


# ─── Cliente HTTP del registro REST ────────────────────────────────────────

class ClienteRegistroSupervisor:
    """Cliente HTTP del registro REST adaptado a las necesidades del supervisor.

    El registro REST de Villa Olivar (descrito en
    ``doc/registro_rest_para_clientes.md`` de la rama
    ``desarrollo-nivel3``) expone un endpoint de descubrimiento por
    rol (``GET /proyectos/{proyecto}/agentes/{rol}``). El supervisor
    necesita una **vista por grupo**, así que esta clase consulta
    los cinco roles esperados y agrupa las respuestas por el campo
    ``grupo`` de cada agente.

    A diferencia de ``ClienteRegistro`` (que cada agente público del
    aula usa para darse de alta), este cliente **solo lee**: nunca
    inscribe ni envía heartbeats.
    """

    def __init__(
        self,
        url_base: str,
        proyecto: str,
        *,
        timeout_segundos: float = TIMEOUT_DESCUBRIMIENTO_SEGUNDOS_DEFECTO,
        cliente_http: Optional[httpx.AsyncClient] = None,
    ) -> None:
        """Construye el cliente.

        Args:
            url_base: URL raíz del servicio REST (p. ej.
                ``"http://localhost:8020"``). Se obtiene del perfil
                activo de ``config/config.yaml`` (
                ``perfiles_registro.<perfil>.url_base``).
            proyecto: Nombre del proyecto/namespace en el registro
                (siempre ``"villa-olivar"`` para esta asignatura).
            timeout_segundos: Cota de espera por consulta.
            cliente_http: ``httpx.AsyncClient`` inyectable para los
                tests. Si es ``None``, la clase crea uno propio al
                primer uso y lo cierra en :meth:`aclose`.
        """
        self._url_base: str = url_base.rstrip("/")
        self._proyecto: str = proyecto
        self._timeout_segundos: float = timeout_segundos
        self._cliente_http_inyectado: Optional[httpx.AsyncClient] = cliente_http
        self._cliente_http_propio: Optional[httpx.AsyncClient] = None

    async def descubrir_agentes_por_rol(
        self, rol: str,
    ) -> list[dict[str, Any]]:
        """Devuelve los agentes vivos del proyecto con el rol indicado.

        Devuelve la lista cruda tal cual la entrega el registro,
        sin transformar. Cada elemento es un diccionario con, al
        menos, los campos ``id``, ``grupo``, ``rol``, ``url_a2a`` y
        ``url_agent_card`` (formato documentado en
        ``doc/registro_rest_para_clientes.md``).

        Lanza :class:`httpx.HTTPError` si la consulta falla o si el
        registro devuelve un código distinto de 200.
        """
        cliente_http = await self._obtener_cliente_http()
        ruta = f"/proyectos/{self._proyecto}/agentes/{rol}"
        respuesta = await cliente_http.get(
            ruta, timeout=self._timeout_segundos,
        )
        respuesta.raise_for_status()
        resultado: list[dict[str, Any]] = respuesta.json()
        return resultado

    async def descubrir_grupos(self) -> dict[str, dict[str, list[dict[str, Any]]]]:
        """Devuelve una vista de todos los grupos publicada por el registro.

        Hace una consulta por cada rol de :data:`ROLES_A_DESCUBRIR`,
        agrupa los resultados por el campo ``grupo`` y los organiza
        para que la lógica de aplicación (que se ejecuta en
        :func:`actualizar_catalogo_de_grupos`) pueda combinarlos
        sin volver a tocar HTTP.

        Returns:
            Diccionario con la forma::

                {
                  "<id_grupo>": {
                    "centralita":  [<dict del registro>, ...],
                    "bomberos":    [<dict del registro>, ...],
                    "sanitario":   [...],
                    "policia":     [...],
                    "municipal":   [...],
                  },
                  ...
                }

            Para cada grupo, cada rol contiene la lista (típicamente
            de uno) de inscripciones encontradas. Los roles sin
            inscripciones aparecen con lista vacía.

            En el caso patológico de varias Centralitas para el
            mismo grupo (decisión D2 del plan §11), la lista
            ``centralita`` tendrá más de un elemento. La función
            no decide qué hacer con esa anomalía: solo la transmite
            tal cual a la capa de aplicación, que registrará el
            evento en el log y mantendrá al grupo visible.
        """
        # Estructura agrupada por id_grupo y, dentro, por rol.
        vista: dict[str, dict[str, list[dict[str, Any]]]] = {}

        for rol in ROLES_A_DESCUBRIR:
            try:
                inscripciones = await self.descubrir_agentes_por_rol(rol)
            except httpx.HTTPError as error:
                logger.warning(
                    "Descubrimiento del rol '%s' fallido (%s); "
                    "se omiten sus inscripciones de esta ronda.",
                    rol, error,
                )
                inscripciones = []
            for inscripcion in inscripciones:
                id_grupo = inscripcion.get("grupo", "")
                if not id_grupo:
                    logger.warning(
                        "Inscripción del rol '%s' sin campo 'grupo'; "
                        "se descarta: %r", rol, inscripcion,
                    )
                    continue
                if id_grupo not in vista:
                    vista[id_grupo] = {r: [] for r in ROLES_A_DESCUBRIR}
                vista[id_grupo][rol].append(inscripcion)

        return vista

    async def _obtener_cliente_http(self) -> httpx.AsyncClient:
        """Devuelve el cliente HTTP, creando uno propio si no se inyectó."""
        if self._cliente_http_inyectado is not None:
            resultado = self._cliente_http_inyectado
        else:
            if self._cliente_http_propio is None:
                self._cliente_http_propio = httpx.AsyncClient(
                    base_url=self._url_base,
                )
            resultado = self._cliente_http_propio
        return resultado

    async def aclose(self) -> None:
        """Cierra el cliente HTTP propio si la clase lo creó."""
        if self._cliente_http_propio is not None:
            await self._cliente_http_propio.aclose()
            self._cliente_http_propio = None


# ─── Lógica de aplicación: regla acumulativa ────────────────────────────────

def actualizar_catalogo_de_grupos(
    catalogo_actual: dict[str, GrupoEvaluado],
    vista_registro: dict[str, dict[str, list[dict[str, Any]]]],
    *,
    instante: datetime,
) -> dict[str, GrupoEvaluado]:
    """Aplica la regla acumulativa del plan §7.2 al estado del supervisor.

    Esta función es **pura** (no toca HTTP ni el reloj del sistema):
    su entrada es el estado actual de los grupos descubiertos y la
    nueva vista del registro; su salida es el nuevo estado tras la
    ronda de descubrimiento. Acepta el ``instante`` como argumento
    explícito para que los tests puedan inyectar tiempos
    deterministas.

    Reglas que aplica:

    1. **Grupo nuevo (id_grupo desconocido):** se crea una nueva
       entrada :class:`GrupoEvaluado` con los públicos observados,
       ``instante_primer_descubrimiento`` igual a ``instante``,
       y la presencia calculada por
       :func:`agente_profesor.dominio.determinar_presencia`.
    2. **Grupo ya conocido:** la entrada existente se actualiza:
       a) Si la Centralita aparece en la nueva vista, se actualiza
          ``instante_ultima_presencia`` y la ``url_centralita``.
       b) Cualquier público nuevo (rol no visto antes) se añade a
          la lista ``publicos`` y se incluye en el cómputo
          posterior. La regla acumulativa garantiza que un público
          observado antes **no se elimina** aunque desaparezca de
          la vista actual; lo que cambia es su presencia.
       c) Se recalcula ``presencia_en_registro`` con la regla
          centrada en la Centralita
          (:func:`agente_profesor.dominio.determinar_presencia`).
       d) Se recalcula ``roles_privados_esperados`` con
          :func:`agente_profesor.dominio.deducir_roles_privados_esperados`.
    3. **Grupo conocido pero no presente en la nueva vista:** la
       entrada se conserva (regla acumulativa); la presencia pasa
       a :data:`PresenciaRegistro.AUSENTE` y
       ``instante_ultima_presencia`` conserva el valor de la última
       ronda en que la Centralita sí apareció.

    Args:
        catalogo_actual: Diccionario ``{id_grupo: GrupoEvaluado}``
            tal y como está al inicio de la ronda. La función NO lo
            modifica in situ: devuelve un diccionario nuevo.
        vista_registro: Resultado de
            :meth:`ClienteRegistroSupervisor.descubrir_grupos`.
        instante: Marca temporal (UTC) que se asignará a los
            descubrimientos y observaciones de esta ronda.

    Returns:
        Diccionario nuevo con el estado actualizado. Conserva todas
        las entradas existentes (regla acumulativa) y añade las
        nuevas detectadas en ``vista_registro``.
    """
    catalogo_actualizado: dict[str, GrupoEvaluado] = {
        id_grupo: _clonar_grupo(grupo)
        for id_grupo, grupo in catalogo_actual.items()
    }

    # 1) Procesar los grupos que aparecen en la nueva vista del registro.
    for id_grupo, inscripciones_por_rol in vista_registro.items():
        if id_grupo in catalogo_actualizado:
            _aplicar_actualizacion_a_grupo_existente(
                catalogo_actualizado[id_grupo],
                inscripciones_por_rol,
                instante=instante,
            )
        else:
            grupo_nuevo = _construir_grupo_nuevo(
                id_grupo, inscripciones_por_rol, instante=instante,
            )
            if grupo_nuevo is not None:
                catalogo_actualizado[id_grupo] = grupo_nuevo

    # 2) Procesar los grupos del catálogo que NO aparecen en la nueva
    # vista: la regla acumulativa los conserva con presencia AUSENTE.
    ids_grupos_vistos = set(vista_registro.keys())
    for id_grupo, grupo in catalogo_actualizado.items():
        if id_grupo not in ids_grupos_vistos:
            grupo.presencia_en_registro = PresenciaRegistro.AUSENTE

    return catalogo_actualizado


# ─── Bucle asíncrono de descubrimiento ──────────────────────────────────────

class TareaDescubrimiento:
    """Bucle ``asyncio`` que ejecuta el descubrimiento periódico.

    Mantiene el estado compartido del supervisor —el diccionario
    ``catalogo_de_grupos``— actualizado en cada ronda. La tarea
    arranca con :meth:`arrancar` (típicamente desde el ``setup``
    del agente supervisor en modo activo) y se detiene con
    :meth:`detener` al apagar el supervisor.

    La tarea no conoce el panel: el acoplamiento con la capa de
    aplicación es un **callback opcional** (``al_terminar_ronda``). Si
    se inyecta, la tarea lo invoca al final de cada ronda; el
    supervisor lo usa para anotar la actividad en el log y refrescar
    el panel por SSE. Sin callback (por defecto, como en los tests) la
    tarea se limita a mantener el catálogo en memoria.
    """

    def __init__(
        self,
        cliente: ClienteRegistroSupervisor,
        catalogo_de_grupos: dict[str, GrupoEvaluado],
        *,
        cadencia_segundos: float = CADENCIA_REDESCUBRIMIENTO_SEGUNDOS_DEFECTO,
        al_terminar_ronda: Optional[Callable[[], None]] = None,
    ) -> None:
        """Construye la tarea.

        Args:
            cliente: Cliente HTTP del registro.
            catalogo_de_grupos: Diccionario compartido que la tarea
                mantiene actualizado. El supervisor lee de él para
                construir la barra lateral; la tarea escribe.
            cadencia_segundos: Intervalo entre rondas de
                descubrimiento. Por defecto el valor del plan §5.3
                (60 s); los tests inyectan valores mucho más
                pequeños para no esperar.
            al_terminar_ronda: Callback opcional sin argumentos que la
                tarea invoca al final de cada ronda (incluida la
                inmediata del arranque). El supervisor lo usa para
                refrescar el panel; si es ``None`` la tarea no
                notifica a nadie.
        """
        self._cliente: ClienteRegistroSupervisor = cliente
        self._catalogo: dict[str, GrupoEvaluado] = catalogo_de_grupos
        self._cadencia_segundos: float = cadencia_segundos
        self._al_terminar_ronda: Optional[Callable[[], None]] = (
            al_terminar_ronda
        )
        self._tarea: Optional[asyncio.Task] = None
        self._evento_parada: asyncio.Event = asyncio.Event()

    def esta_corriendo(self) -> bool:
        """Indica si el bucle está activo."""
        return self._tarea is not None and not self._tarea.done()

    async def arrancar(self) -> None:
        """Arranca el bucle de descubrimiento en segundo plano.

        La función realiza una primera ronda **inmediata** antes de
        programar las siguientes para que el panel disponga del
        catálogo desde el primer instante, sin esperar la cadencia
        completa.
        """
        if self.esta_corriendo():
            return
        await self.ronda_descubrimiento()
        self._evento_parada.clear()
        self._tarea = asyncio.create_task(self._bucle_periodico())

    async def detener(self) -> None:
        """Detiene el bucle ordenadamente."""
        if not self.esta_corriendo():
            return
        self._evento_parada.set()
        if self._tarea is not None:
            try:
                await self._tarea
            except asyncio.CancelledError:
                pass
        self._tarea = None

    async def ronda_descubrimiento(self) -> None:
        """Ejecuta una sola ronda: consulta + actualización del catálogo.

        Pública (no privada) para que los tests puedan invocarla
        directamente sin tener que orquestar el bucle.
        """
        try:
            vista = await self._cliente.descubrir_grupos()
        except httpx.HTTPError as error:
            logger.warning(
                "Ronda de descubrimiento fallida (%s); el catálogo "
                "conserva el estado anterior.", error,
            )
            return
        instante = datetime.now(timezone.utc)
        nuevo_catalogo = actualizar_catalogo_de_grupos(
            self._catalogo, vista, instante=instante,
        )
        # Reemplazamos el contenido del catálogo in situ para que
        # los lectores que tengan referencia al dict compartido
        # vean los cambios sin recargar.
        self._catalogo.clear()
        self._catalogo.update(nuevo_catalogo)
        self._notificar_fin_de_ronda()

    def _notificar_fin_de_ronda(self) -> None:
        """Invoca el callback de fin de ronda si se inyectó uno.

        El callback es el único punto de acoplamiento con la capa de
        aplicación. Se protege con ``try/except`` para que un fallo en
        esa capa (por ejemplo, al refrescar el panel) no derribe el
        bucle de descubrimiento.
        """
        if self._al_terminar_ronda is None:
            return
        try:
            self._al_terminar_ronda()
        except Exception:  # noqa: BLE001 — el bucle no debe morir por el callback
            logger.exception(
                "El callback de fin de ronda de descubrimiento falló; "
                "el bucle continúa.",
            )

    async def _bucle_periodico(self) -> None:
        """Bucle interno: espera la cadencia y vuelve a descubrir."""
        bucle_activo = True
        while bucle_activo:
            try:
                await asyncio.wait_for(
                    self._evento_parada.wait(),
                    timeout=self._cadencia_segundos,
                )
                # Si llegamos aquí, alguien pidió detener.
                bucle_activo = False
            except asyncio.TimeoutError:
                # Caso normal: cadencia agotada, toca otra ronda.
                await self.ronda_descubrimiento()


# ─── Auxiliares privadas (no exportadas) ────────────────────────────────────

def _clonar_grupo(grupo: GrupoEvaluado) -> GrupoEvaluado:
    """Clona superficialmente un ``GrupoEvaluado`` para no mutarlo in situ."""
    clon = GrupoEvaluado(
        id_grupo=grupo.id_grupo,
        nombre=grupo.nombre,
        url_centralita=grupo.url_centralita,
        presencia_en_registro=grupo.presencia_en_registro,
        instante_primer_descubrimiento=grupo.instante_primer_descubrimiento,
        instante_ultima_presencia=grupo.instante_ultima_presencia,
        publicos=list(grupo.publicos),
        roles_privados_esperados=list(grupo.roles_privados_esperados),
    )
    return clon


def _construir_grupo_nuevo(
    id_grupo: str,
    inscripciones_por_rol: dict[str, list[dict[str, Any]]],
    *,
    instante: datetime,
) -> Optional[GrupoEvaluado]:
    """Construye un ``GrupoEvaluado`` a partir de una vista nueva.

    Devuelve ``None`` si la vista no contiene información mínima
    para construir un grupo (sin Centralita y sin públicos: nada
    que mostrar). El comportamiento ante incoherencias menores
    (varias Centralitas, ningún público) sigue la decisión D2:
    se construye el grupo igualmente y se registra la anomalía en
    el log; la entrada queda visible en el panel.
    """
    inscripciones_centralita = inscripciones_por_rol.get(ROL_CENTRALITA, [])
    publicos: list[AgentePublico] = []

    if inscripciones_centralita:
        if len(inscripciones_centralita) > 1:
            logger.warning(
                "Grupo '%s': se han registrado %d Centralitas distintas "
                "(D2 del plan); se conserva la primera vista.",
                id_grupo, len(inscripciones_centralita),
            )
        publicos.append(_construir_agente_publico(
            ROL_CENTRALITA, inscripciones_centralita[0], instante=instante,
        ))

    for rol in ROLES_ESPECIALISTAS:
        for inscripcion in inscripciones_por_rol.get(rol, []):
            publicos.append(_construir_agente_publico(
                rol, inscripcion, instante=instante,
            ))

    if not publicos:
        return None

    url_centralita = (
        publicos[0].url_a2a
        if publicos[0].rol == ROL_CENTRALITA
        else ""
    )
    roles_publicos_observados = [agente.rol for agente in publicos]
    publicos_esperados_observados = sum(
        1 for rol in roles_publicos_observados
        if rol in ROLES_ESPECIALISTAS
    )

    grupo = GrupoEvaluado(
        id_grupo=id_grupo,
        nombre=id_grupo,
        url_centralita=url_centralita,
        presencia_en_registro=determinar_presencia(
            centralita_en_registro=bool(inscripciones_centralita),
            publicos_esperados_observados=publicos_esperados_observados,
            total_publicos_esperados=publicos_esperados_observados,
        ),
        instante_primer_descubrimiento=instante,
        instante_ultima_presencia=instante,
        publicos=publicos,
        roles_privados_esperados=deducir_roles_privados_esperados(
            roles_publicos_observados,
        ),
    )
    return grupo


def _aplicar_actualizacion_a_grupo_existente(
    grupo: GrupoEvaluado,
    inscripciones_por_rol: dict[str, list[dict[str, Any]]],
    *,
    instante: datetime,
) -> None:
    """Actualiza un grupo conocido con la última vista del registro.

    Aplica la regla acumulativa: los públicos observados en rondas
    anteriores se conservan en la lista del grupo; los nuevos se
    añaden; la presencia se recalcula con la regla centrada en la
    Centralita.
    """
    inscripciones_centralita = inscripciones_por_rol.get(ROL_CENTRALITA, [])
    centralita_en_registro = bool(inscripciones_centralita)

    if centralita_en_registro:
        grupo.instante_ultima_presencia = instante
        url_actualizada = inscripciones_centralita[0].get("url_a2a", "")
        if url_actualizada and url_actualizada != grupo.url_centralita:
            grupo.url_centralita = url_actualizada

    # Añadir los públicos que aparecen ahora y no estaban antes.
    roles_ya_conocidos = {agente.rol for agente in grupo.publicos}
    for rol in ROLES_A_DESCUBRIR:
        if rol in roles_ya_conocidos:
            continue
        for inscripcion in inscripciones_por_rol.get(rol, []):
            grupo.publicos.append(_construir_agente_publico(
                rol, inscripcion, instante=instante,
            ))

    # Recalcular roles privados esperados con la composición acumulada.
    roles_publicos_observados = [agente.rol for agente in grupo.publicos]
    grupo.roles_privados_esperados = deducir_roles_privados_esperados(
        roles_publicos_observados,
    )

    # Recalcular presencia con la regla centrada en la Centralita.
    publicos_esperados_total = sum(
        1 for rol in roles_publicos_observados
        if rol in ROLES_ESPECIALISTAS
    )
    publicos_esperados_observados = 0
    for rol in ROLES_ESPECIALISTAS:
        if inscripciones_por_rol.get(rol):
            publicos_esperados_observados += 1
    grupo.presencia_en_registro = determinar_presencia(
        centralita_en_registro=centralita_en_registro,
        publicos_esperados_observados=publicos_esperados_observados,
        total_publicos_esperados=publicos_esperados_total,
    )


def _construir_agente_publico(
    rol: str,
    inscripcion: dict[str, Any],
    *,
    instante: datetime,
) -> AgentePublico:
    """Construye un :class:`AgentePublico` a partir de una inscripción del registro."""
    agente = AgentePublico(
        rol=rol,
        url_a2a=str(inscripcion.get("url_a2a", "")),
        agente_id=str(inscripcion.get("id", "")),
        instante_primer_descubrimiento=instante,
        instante_ultima_presencia=instante,
    )
    return agente
