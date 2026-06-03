"""Sondeo A2A periódico del estado de los agentes públicos descubiertos.

Materializa la **fase F2** del plan de adaptación al Nivel 3
(`docs/agente_profesor/plan_adaptacion_nivel3.md` §12, §6.2 y §6.3).
Cada ``cadencia`` segundos, el supervisor envía un mensaje
JSON-RPC ``tasks/send`` con un cuerpo ``ConsultaEstado`` a cada
agente público del catálogo (Centralita + los dos especialistas
públicos descubiertos por F1). La respuesta ``Task`` contiene un
``EstadoAgente`` en el ``DataPart``; el supervisor actualiza con él
los campos ``estado_observado``, ``ultima_observacion``,
``detalle_estado`` y ``emergencia_actual`` del
:class:`AgentePublico` correspondiente.

El módulo respeta la decisión de diseño del plan §6.2: **solo se
sondean los públicos**, no se solicita información sobre los
privados. Por tanto, los grupos descubiertos en F1 sólo se
recorren a través de su lista ``publicos``; los
``roles_privados_esperados`` no participan en el sondeo.

Las tres piezas del módulo, igual que en F1, se separan para que
los tests las verifiquen por separado:

- :class:`ClienteSondeoPublicos` — adaptador HTTP que envía una
  ``ConsultaEstado`` a una URL A2A y devuelve el estado observado
  + los campos derivados. **No** lee ni modifica el catálogo:
  solo habla con un agente.

- :func:`aplicar_estado_observado` — función pura que aplica el
  resultado de un sondeo a un :class:`AgentePublico` concreto del
  catálogo. Recibe el instante explícitamente para que los tests
  puedan inyectar tiempos deterministas.

- :class:`TareaSondeoPeriodico` — bucle ``asyncio`` que combina
  ambas piezas: cada ``cadencia`` segundos recorre todos los
  públicos de todos los grupos y aplica el resultado al catálogo.
  En una iteración futura notificará al panel para refrescar la
  pestaña *Estados de agentes*.
"""

from __future__ import annotations

import asyncio
import json
import logging
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Callable, Optional

import httpx
from pydantic import ValidationError

from agente_profesor.dominio import (
    AgentePublico,
    EstadoObservado,
    GrupoEvaluado,
)
from contrato.consulta_estado import ConsultaEstado
from contrato.estado_agente import EstadoAgente


logger = logging.getLogger(__name__)


# ─── Constantes simbólicas ──────────────────────────────────────────────────

# Cadencia por defecto del sondeo (segundos). Coincide con la
# propuesta del plan §6.3 y se sobrescribe desde
# ``config/config.yaml`` mediante ``cadencias.sondeo_grupo``.
CADENCIA_SONDEO_SEGUNDOS_DEFECTO: float = 15.0

# Tiempo máximo de espera por sondeo individual (segundos).
# Coincide con ``cadencias.timeout_consulta_estado`` del config.
TIMEOUT_SONDEO_SEGUNDOS_DEFECTO: float = 5.0

# Ruta del endpoint A2A relativa a la ``url_a2a`` del agente
# publicada en el registro REST. El contrato §3.1 documenta
# ``POST {url_a2a}/a2a``; si la convención cambiase, basta con
# editar esta constante.
SUFIJO_RUTA_A2A: str = "/a2a"

# Identificador interno de la operación que viaja en el cuerpo de
# la consulta de estado. Coincide con
# ``contrato.consulta_estado.OPERACION_CONSULTAR_ESTADO`` y se
# mantiene como módulo-local para que los tests que no quieran
# importar el paquete del contrato puedan seguir usándolo.
OPERACION_CONSULTAR_ESTADO: str = "consultar_estado"

# Método JSON-RPC del protocolo A2A.
METODO_JSONRPC_TASKS_SEND: str = "tasks/send"


# ─── Resultado de un sondeo ────────────────────────────────────────────────

@dataclass(frozen=True)
class ResultadoSondeo:
    """Resultado de aplicar un sondeo A2A a un único agente público.

    Es el valor devuelto por
    :meth:`ClienteSondeoPublicos.sondear_publico`. Encapsula tanto
    la conclusión binaria (``estado_observado``) como los detalles
    que el grupo haya devuelto en su ``EstadoAgente`` (cadena
    interna del estado, ``id_emergencia`` que esté atendiendo, si
    procede). Inmutable para que los tests lo comparen por valor
    sin sorpresas.
    """

    estado_observado: EstadoObservado
    detalle_estado: str = ""
    emergencia_actual: Optional[str] = None


# ─── Cliente HTTP del sondeo ────────────────────────────────────────────────

class ClienteSondeoPublicos:
    """Cliente A2A que envía ``tasks/send`` con ``ConsultaEstado`` a un agente.

    El cliente es **independiente del catálogo**: solo sabe enviar
    una consulta a una URL y traducir la respuesta a un
    :class:`ResultadoSondeo`. La tarea periódica lo invoca una vez
    por público en cada ronda.

    Se le puede inyectar un ``httpx.AsyncClient`` para los tests
    (usando ``httpx.MockTransport``). Si no se inyecta, crea uno
    propio al primer uso y lo cierra en :meth:`aclose`.
    """

    def __init__(
        self,
        *,
        timeout_segundos: float = TIMEOUT_SONDEO_SEGUNDOS_DEFECTO,
        cliente_http: Optional[httpx.AsyncClient] = None,
    ) -> None:
        """Construye el cliente.

        Args:
            timeout_segundos: Cota de espera por consulta. Coincide
                con ``cadencias.timeout_consulta_estado`` del
                ``config/config.yaml``.
            cliente_http: Cliente HTTP inyectable. Si es ``None``,
                la clase crea uno propio.
        """
        self._timeout_segundos: float = timeout_segundos
        self._cliente_http_inyectado: Optional[httpx.AsyncClient] = cliente_http
        self._cliente_http_propio: Optional[httpx.AsyncClient] = None

    async def sondear_publico(
        self, url_a2a: str, rol: str,
    ) -> ResultadoSondeo:
        """Sondea un agente público y devuelve el estado observado.

        Args:
            url_a2a: URL base A2A del agente (la que el registro
                devuelve en el campo ``url_a2a``). El cliente
                completa la ruta con :data:`SUFIJO_RUTA_A2A`.
            rol: Rol del agente al que se dirige la consulta. Solo
                se usa como comprobación de coherencia para el
                propio agente; el destino real lo determina la
                ``url_a2a``.

        Returns:
            :class:`ResultadoSondeo` con el estado observado y los
            detalles. Nunca lanza excepciones: cualquier fallo de
            red, timeout o parsing se traduce a un
            :class:`ResultadoSondeo` con
            ``EstadoObservado.NO_RESPONDE`` o
            ``EstadoObservado.DEGRADADO`` según corresponda.
        """
        cuerpo_jsonrpc = self._construir_payload_consulta(rol)
        url_endpoint = url_a2a.rstrip("/") + SUFIJO_RUTA_A2A

        try:
            cliente_http = await self._obtener_cliente_http()
            respuesta = await cliente_http.post(
                url_endpoint,
                json=cuerpo_jsonrpc,
                timeout=self._timeout_segundos,
            )
        except (httpx.TimeoutException, httpx.ConnectError) as error:
            logger.debug(
                "Sondeo a %s (%s) no respondió: %s",
                url_endpoint, rol, error,
            )
            return ResultadoSondeo(
                estado_observado=EstadoObservado.NO_RESPONDE,
            )
        except httpx.HTTPError as error:
            logger.debug(
                "Sondeo a %s (%s) falló al nivel HTTP: %s",
                url_endpoint, rol, error,
            )
            return ResultadoSondeo(
                estado_observado=EstadoObservado.NO_RESPONDE,
            )

        if respuesta.status_code != 200:
            logger.debug(
                "Sondeo a %s (%s) devolvió HTTP %d",
                url_endpoint, rol, respuesta.status_code,
            )
            return ResultadoSondeo(
                estado_observado=EstadoObservado.NO_RESPONDE,
            )

        try:
            cuerpo_respuesta = respuesta.json()
        except (json.JSONDecodeError, ValueError) as error:
            logger.debug(
                "Sondeo a %s (%s): respuesta no es JSON: %s",
                url_endpoint, rol, error,
            )
            return ResultadoSondeo(
                estado_observado=EstadoObservado.DEGRADADO,
            )

        return _interpretar_respuesta_jsonrpc(cuerpo_respuesta, rol=rol)

    @staticmethod
    def _construir_payload_consulta(rol: str) -> dict[str, Any]:
        """Construye el cuerpo JSON-RPC ``tasks/send`` con la ConsultaEstado.

        El cuerpo ``ConsultaEstado`` se materializa con el modelo
        Pydantic del contrato y se serializa con
        ``model_dump(mode="json", exclude_none=True)`` para que el
        ``DataPart`` cumpla literalmente el §5.1 del contrato.
        """
        identificador_tarea = str(uuid.uuid4())
        identificador_peticion = str(uuid.uuid4())
        consulta = ConsultaEstado(
            operacion=OPERACION_CONSULTAR_ESTADO,
            rol_destino=rol,
            momento=datetime.now(timezone.utc),
        )
        payload = {
            "jsonrpc": "2.0",
            "method": METODO_JSONRPC_TASKS_SEND,
            "params": {
                "id": identificador_tarea,
                "message": {
                    "role": "user",
                    "parts": [
                        {
                            "type": "data",
                            "data": consulta.model_dump(
                                mode="json", exclude_none=True,
                            ),
                        },
                    ],
                },
            },
            "id": identificador_peticion,
        }
        return payload

    async def _obtener_cliente_http(self) -> httpx.AsyncClient:
        """Devuelve el cliente HTTP, creando uno propio si no se inyectó."""
        if self._cliente_http_inyectado is not None:
            resultado = self._cliente_http_inyectado
        else:
            if self._cliente_http_propio is None:
                self._cliente_http_propio = httpx.AsyncClient()
            resultado = self._cliente_http_propio
        return resultado

    async def aclose(self) -> None:
        """Cierra el cliente HTTP propio si la clase lo creó."""
        if self._cliente_http_propio is not None:
            await self._cliente_http_propio.aclose()
            self._cliente_http_propio = None


# ─── Interpretación de la respuesta JSON-RPC ────────────────────────────────

def _interpretar_respuesta_jsonrpc(
    cuerpo: dict[str, Any], *, rol: str,
) -> ResultadoSondeo:
    """Traduce una respuesta JSON-RPC del agente a un :class:`ResultadoSondeo`.

    Reglas (alineadas con el plan §6.2 y el contrato §5.2):

    - Si el JSON-RPC trae ``error`` o no trae ``result``, el agente
      respondió pero el cuerpo no encaja con el contrato: degradado.
    - Si la ``Task`` no terminó en ``completed`` (`failed`,
      `working`, `submitted`, …), el agente está vivo pero su
      sondeo no es fiable: degradado.
    - Si la ``Task`` está ``completed`` pero el ``DataPart`` no
      valida contra :class:`contrato.estado_agente.EstadoAgente`
      (campos obligatorios ausentes, tipo erróneo, enumerado fuera
      de rango…), también degradado.
    - Si el ``EstadoAgente`` declarado por el agente tiene un
      ``rol`` distinto del esperado, es una incoherencia que se
      reporta como degradación (el panel la destaca).
    - Si todo encaja, el resultado es operativo con los detalles
      que el agente haya devuelto.
    """
    if "error" in cuerpo or "result" not in cuerpo:
        return ResultadoSondeo(estado_observado=EstadoObservado.DEGRADADO)

    resultado_task = cuerpo.get("result") or {}
    estado_task = (
        resultado_task.get("status") or {}
    ).get("state", "")
    if estado_task != "completed":
        return ResultadoSondeo(estado_observado=EstadoObservado.DEGRADADO)

    mensaje = (resultado_task.get("status") or {}).get("message") or {}
    partes = mensaje.get("parts") or []
    if not partes:
        return ResultadoSondeo(estado_observado=EstadoObservado.DEGRADADO)

    primera_parte = partes[0]
    if primera_parte.get("type") != "data":
        return ResultadoSondeo(estado_observado=EstadoObservado.DEGRADADO)

    datos = primera_parte.get("data") or {}
    if not isinstance(datos, dict):
        return ResultadoSondeo(estado_observado=EstadoObservado.DEGRADADO)

    try:
        estado_agente = EstadoAgente.model_validate(datos)
    except ValidationError as error:
        logger.debug(
            "Sondeo a rol '%s': EstadoAgente no valida contra el "
            "contrato (%d error(es) Pydantic): %s",
            rol, error.error_count(), error.errors(),
        )
        return ResultadoSondeo(estado_observado=EstadoObservado.DEGRADADO)

    # Comprobación adicional (no estructural): el rol declarado por el
    # agente debe coincidir con el rol esperado por el supervisor. El
    # esquema lo admite siempre porque `RolAgente` cubre todos los
    # valores; aquí se detecta una incoherencia menor de configuración.
    if estado_agente.rol.value != rol:
        logger.warning(
            "Sondeo a rol '%s' devolvió un EstadoAgente con rol='%s'",
            rol, estado_agente.rol.value,
        )
        return ResultadoSondeo(estado_observado=EstadoObservado.DEGRADADO)

    emergencia_actual = (
        str(estado_agente.emergencia_actual)
        if estado_agente.emergencia_actual is not None
        else None
    )

    return ResultadoSondeo(
        estado_observado=EstadoObservado.OPERATIVO,
        detalle_estado=estado_agente.estado,
        emergencia_actual=emergencia_actual,
    )


# ─── Aplicación al catálogo ─────────────────────────────────────────────────

def aplicar_estado_observado(
    agente: AgentePublico,
    resultado: ResultadoSondeo,
    *,
    instante: datetime,
) -> None:
    """Vuelca el resultado de un sondeo al :class:`AgentePublico`.

    Función que modifica ``agente`` in situ; el reloj se inyecta
    como argumento para que los tests no dependan del wall-clock.

    Reglas:
        - ``estado_observado`` se actualiza siempre con el valor
          devuelto por el cliente.
        - ``ultima_observacion`` se actualiza con ``instante`` solo
          cuando el resultado es :data:`EstadoObservado.OPERATIVO`
          o :data:`EstadoObservado.DEGRADADO` (es decir, hubo
          respuesta, aunque sea pobre). En
          :data:`EstadoObservado.NO_RESPONDE` conserva el valor
          anterior, que documenta cuándo fue la última vez que el
          agente sí respondió.
        - ``detalle_estado`` se sustituye por el del resultado
          cuando es OPERATIVO. En los demás casos se vacía para no
          presentar al profesor un detalle obsoleto.
        - ``emergencia_actual`` se sustituye por el del resultado
          en OPERATIVO; en los demás casos se pone a ``None``.
    """
    agente.estado_observado = resultado.estado_observado
    if resultado.estado_observado in (
        EstadoObservado.OPERATIVO, EstadoObservado.DEGRADADO,
    ):
        agente.ultima_observacion = instante

    if resultado.estado_observado == EstadoObservado.OPERATIVO:
        agente.detalle_estado = resultado.detalle_estado
        agente.emergencia_actual = resultado.emergencia_actual
    else:
        agente.detalle_estado = ""
        agente.emergencia_actual = None


# ─── Bucle asíncrono del sondeo periódico ───────────────────────────────────

class TareaSondeoPeriodico:
    """Bucle ``asyncio`` que sondea periódicamente todos los públicos.

    En cada ronda recorre el catálogo compartido de grupos y, para
    cada público de cada grupo, lanza una llamada al
    :class:`ClienteSondeoPublicos`. El resultado se aplica al
    :class:`AgentePublico` con :func:`aplicar_estado_observado`.

    La tarea no conoce el panel: el acoplamiento con la capa de
    aplicación es un **callback opcional** (``al_terminar_ronda``). Si
    se inyecta, la tarea lo invoca al final de cada ronda; el
    supervisor lo usa para anotar los cambios de estado en el log y
    refrescar el panel por SSE. Sin callback (por defecto, como en los
    tests) la tarea se limita a actualizar el catálogo en memoria.
    """

    def __init__(
        self,
        cliente: ClienteSondeoPublicos,
        catalogo_de_grupos: dict[str, GrupoEvaluado],
        *,
        cadencia_segundos: float = CADENCIA_SONDEO_SEGUNDOS_DEFECTO,
        al_terminar_ronda: Optional[Callable[[], None]] = None,
    ) -> None:
        """Construye la tarea.

        Args:
            cliente: Cliente A2A del sondeo (inyectable para tests).
            catalogo_de_grupos: Diccionario compartido que la tarea
                de F1 mantiene; este sondeo lee y actualiza el
                estado observado de los públicos.
            cadencia_segundos: Intervalo entre rondas. Por defecto
                15 s (plan §6.3); los tests inyectan valores
                pequeños para no esperar.
            al_terminar_ronda: Callback opcional sin argumentos que la
                tarea invoca al final de cada ronda (incluida la
                inmediata del arranque). El supervisor lo usa para
                refrescar el panel; si es ``None`` la tarea no
                notifica a nadie.
        """
        self._cliente: ClienteSondeoPublicos = cliente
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
        """Arranca el bucle, con una primera ronda inmediata.

        La ronda inmediata permite que el panel disponga de estados
        observados desde el primer instante, sin esperar la
        cadencia completa.
        """
        if self.esta_corriendo():
            return
        await self.ronda_sondeo()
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

    async def ronda_sondeo(self) -> None:
        """Ejecuta una sola ronda: sondea cada público y aplica el resultado.

        Pública (no privada) para que los tests puedan invocarla
        directamente. Cualquier excepción inesperada en un sondeo
        individual se recoge para que no aborte el resto de la
        ronda; los fallos esperados (timeout, conexión rechazada)
        ya se traducen a :data:`EstadoObservado.NO_RESPONDE` en
        el cliente.
        """
        instante = datetime.now(timezone.utc)
        for grupo in self._catalogo.values():
            for agente in grupo.publicos:
                try:
                    resultado = await self._cliente.sondear_publico(
                        agente.url_a2a, agente.rol,
                    )
                except Exception as error:  # noqa: BLE001
                    logger.warning(
                        "Sondeo a %s (%s/%s) abortó con excepción "
                        "inesperada: %s; se marca como NO_RESPONDE.",
                        agente.url_a2a, grupo.id_grupo, agente.rol,
                        error,
                    )
                    resultado = ResultadoSondeo(
                        estado_observado=EstadoObservado.NO_RESPONDE,
                    )
                aplicar_estado_observado(
                    agente, resultado, instante=instante,
                )
        self._notificar_fin_de_ronda()

    def _notificar_fin_de_ronda(self) -> None:
        """Invoca el callback de fin de ronda si se inyectó uno.

        El callback es el único punto de acoplamiento con la capa de
        aplicación. Se protege con ``try/except`` para que un fallo en
        esa capa (por ejemplo, al refrescar el panel) no derribe el
        bucle de sondeo.
        """
        if self._al_terminar_ronda is None:
            return
        try:
            self._al_terminar_ronda()
        except Exception:  # noqa: BLE001 — el bucle no debe morir por el callback
            logger.exception(
                "El callback de fin de ronda de sondeo falló; "
                "el bucle continúa.",
            )

    async def _bucle_periodico(self) -> None:
        """Bucle interno: espera la cadencia y vuelve a sondear."""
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
                # Cadencia agotada: nueva ronda.
                await self.ronda_sondeo()
