"""Inyección A2A de alertas a las Centralitas públicas (fase F3 del plan).

Materializa la **fase F3** del plan §12: el supervisor selecciona
un :class:`~agente_profesor.dominio.Escenario` del catálogo
(público o de examen), construye una ``AlertaEmergencia`` con un
``id_emergencia`` recién generado y la envía como ``tasks/send``
A2A a la Centralita pública de uno o varios grupos. La respuesta
``Task`` se interpreta inmediatamente: el seguimiento abierto se
cierra con el ``InformeResolucion`` recibido o con un error según
las reglas del contrato §3.3.

El módulo separa, igual que F1 y F2, **tres piezas independientes**
para que los tests verifiquen cada una con simuladores:

- :class:`ClienteInyectorAlertas` — adaptador HTTP que envía un
  único ``tasks/send`` con ``AlertaEmergencia`` a una URL A2A y
  devuelve un :class:`ResultadoInyeccion` con el ``InformeResolucion``
  parseado o el motivo del fallo.
- :func:`aplicar_resultado_a_seguimiento` — función pura que vuelca
  el resultado de la inyección al :class:`Seguimiento` correspondiente,
  aplicando las reglas de §3.3 (RESUELTO/RECHAZADO/INCOMPLETO/FALLIDO/TIMEOUT)
  y la regla §4 sobre la presencia obligatoria de ``traza_participacion``.
- :class:`OrquestadorInyeccion` — coordina la inyección individual
  o colaborativa (un escenario, uno o varios grupos destino). En
  el caso colaborativo, lanza los ``tasks/send`` con un
  desplazamiento temporal acotado por
  ``cadencias.ventana_colaborativa`` y abre un seguimiento por
  cada (escenario, grupo destino) marcado como
  ``es_colaborativo=True``.

En F3 el módulo **no se acopla todavía al panel**: devuelve la
lista de :class:`Seguimiento` recién abiertos; el panel los
consume directamente desde el catálogo del supervisor cuando se
introduzca el refactor del frontend en F4.
"""

from __future__ import annotations

import asyncio
import json
import logging
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Iterable, Optional

import httpx

from agente_profesor.dominio import (
    Escenario,
    GrupoEvaluado,
    MODALIDAD_COLABORATIVA,
)
from agente_profesor.seguimientos import (
    EstadoSeguimiento,
    Seguimiento,
)


logger = logging.getLogger(__name__)


# ─── Constantes simbólicas ──────────────────────────────────────────────────

# Tiempo máximo (segundos) por inyección individual. Coincide con
# ``cadencias.timeout_inyeccion`` del ``config_profesor.yaml``.
TIMEOUT_INYECCION_SEGUNDOS_DEFECTO: float = 180.0

# Tiempo máximo (segundos) por inyección colaborativa (un poco
# mayor; cooperación inter-grupo añade carga al LLM). Coincide
# con ``cadencias.timeout_inyeccion_colaborativa``.
TIMEOUT_INYECCION_COLABORATIVA_SEGUNDOS_DEFECTO: float = 240.0

# Ventana temporal por defecto entre los ``tasks/send`` de un
# lote colaborativo. Política conservadora (decisión D7 del plan
# §11): se prefiere el funcionamiento sobre la simulación
# realista de simultaneidad.
VENTANA_COLABORATIVA_SEGUNDOS_DEFECTO: float = 10.0

# Sufijo del endpoint A2A del agente, igual que en sondeo (§3.1
# del contrato).
SUFIJO_RUTA_A2A: str = "/a2a"

# Método JSON-RPC del protocolo A2A.
METODO_JSONRPC_TASKS_SEND: str = "tasks/send"


# ─── Resultado de una inyección ─────────────────────────────────────────────

@dataclass(frozen=True)
class ResultadoInyeccion:
    """Resultado de enviar un ``tasks/send`` con ``AlertaEmergencia``.

    Atributos:
        estado_final: Cadena con el estado terminal que debe
            adoptar el seguimiento (``"resuelto"``, ``"rechazado"``,
            ``"incompleto"``, ``"fallido"`` o ``"timeout"``).
            Coincide con los terminales de
            :class:`agente_profesor.seguimientos.EstadoSeguimiento`
            en minúsculas, salvo ``"resuelto"`` que se traduce a
            ``RESUELTO`` y ``"incompleto"`` a ``INCOMPLETO``.
        task_id: UUID de la ``Task`` A2A enviada (siempre presente,
            aunque el resultado sea timeout o error).
        informe: Cuerpo del ``InformeResolucion`` ya parseado, si
            llegó; ``None`` en los casos de timeout o de cuerpo
            inválido.
        motivo: Texto descriptivo del problema cuando el estado
            no es ``"resuelto"``. Vacío en caso de éxito.
    """

    estado_final: str
    task_id: str
    informe: Optional[dict[str, Any]] = None
    motivo: str = ""


# Mapeo del estado_final del ResultadoInyeccion al EstadoSeguimiento.
_MAPEO_ESTADO_TERMINAL: dict[str, EstadoSeguimiento] = {
    "resuelto": EstadoSeguimiento.RESUELTO,
    "rechazado": EstadoSeguimiento.RECHAZADO,
    "incompleto": EstadoSeguimiento.INCOMPLETO,
    "fallido": EstadoSeguimiento.FALLIDO,
    "timeout": EstadoSeguimiento.TIMEOUT,
}


# ─── Cliente HTTP del inyector ──────────────────────────────────────────────

class ClienteInyectorAlertas:
    """Cliente A2A que envía ``tasks/send`` con ``AlertaEmergencia``.

    Igual que :class:`agente_profesor.comportamientos.ClienteSondeoPublicos`,
    es independiente del catálogo y de los seguimientos: solo sabe
    enviar una alerta concreta a una URL concreta y traducir la
    respuesta a un :class:`ResultadoInyeccion`. Inyectable con
    ``httpx.AsyncClient`` para tests con ``MockTransport``.
    """

    def __init__(
        self,
        *,
        timeout_inyeccion_segundos: float = TIMEOUT_INYECCION_SEGUNDOS_DEFECTO,
        timeout_colaborativa_segundos: float = (
            TIMEOUT_INYECCION_COLABORATIVA_SEGUNDOS_DEFECTO
        ),
        cliente_http: Optional[httpx.AsyncClient] = None,
    ) -> None:
        self._timeout_individual: float = timeout_inyeccion_segundos
        self._timeout_colaborativa: float = timeout_colaborativa_segundos
        self._cliente_http_inyectado: Optional[httpx.AsyncClient] = cliente_http
        self._cliente_http_propio: Optional[httpx.AsyncClient] = None

    async def inyectar_alerta(
        self,
        *,
        url_a2a: str,
        alerta: dict[str, Any],
        es_colaborativa: bool = False,
    ) -> ResultadoInyeccion:
        """Envía una ``AlertaEmergencia`` a una Centralita y devuelve el resultado.

        Args:
            url_a2a: URL base A2A de la Centralita destinataria
                (la registrada por F1 en el catálogo).
            alerta: Cuerpo ``AlertaEmergencia`` ya construido (con
                ``id_emergencia``, ``texto`` y, opcionalmente,
                ``hito_evaluado`` y ``coordinacion``).
            es_colaborativa: Cuando es ``True``, se aplica el
                timeout ampliado del plan §6.3.

        Returns:
            :class:`ResultadoInyeccion` con el estado terminal,
            el ``task_id``, el ``InformeResolucion`` parseado (si
            llegó) y el motivo en caso de problema. Nunca lanza
            excepciones: cualquier fallo de red, timeout o
            parsing se traduce al ``estado_final`` apropiado.
        """
        task_id = str(uuid.uuid4())
        payload = self._construir_payload(task_id=task_id, alerta=alerta)
        url_endpoint = url_a2a.rstrip("/") + SUFIJO_RUTA_A2A
        timeout_segundos = (
            self._timeout_colaborativa
            if es_colaborativa
            else self._timeout_individual
        )

        try:
            cliente_http = await self._obtener_cliente_http()
            respuesta = await cliente_http.post(
                url_endpoint,
                json=payload,
                timeout=timeout_segundos,
            )
        except httpx.TimeoutException as error:
            logger.debug(
                "Inyección a %s superó el plazo (%.1f s): %s",
                url_endpoint, timeout_segundos, error,
            )
            return ResultadoInyeccion(
                estado_final="timeout",
                task_id=task_id,
                motivo=f"sin respuesta antes del plazo de {timeout_segundos:.0f} s",
            )
        except httpx.HTTPError as error:
            logger.debug(
                "Inyección a %s falló al nivel HTTP: %s",
                url_endpoint, error,
            )
            return ResultadoInyeccion(
                estado_final="fallido",
                task_id=task_id,
                motivo=f"error HTTP del cliente: {error}",
            )

        if respuesta.status_code != 200:
            return ResultadoInyeccion(
                estado_final="fallido",
                task_id=task_id,
                motivo=f"código HTTP inesperado: {respuesta.status_code}",
            )
        try:
            cuerpo = respuesta.json()
        except (json.JSONDecodeError, ValueError) as error:
            return ResultadoInyeccion(
                estado_final="fallido",
                task_id=task_id,
                motivo=f"respuesta no es JSON: {error}",
            )

        return _interpretar_respuesta(cuerpo, task_id=task_id)

    @staticmethod
    def _construir_payload(
        *, task_id: str, alerta: dict[str, Any],
    ) -> dict[str, Any]:
        """Envoltura JSON-RPC ``tasks/send`` con la alerta en el DataPart."""
        identificador_peticion = str(uuid.uuid4())
        payload = {
            "jsonrpc": "2.0",
            "method": METODO_JSONRPC_TASKS_SEND,
            "params": {
                "id": task_id,
                "message": {
                    "role": "user",
                    "parts": [
                        {"type": "data", "data": dict(alerta)},
                    ],
                },
            },
            "id": identificador_peticion,
        }
        return payload

    async def _obtener_cliente_http(self) -> httpx.AsyncClient:
        if self._cliente_http_inyectado is not None:
            return self._cliente_http_inyectado
        if self._cliente_http_propio is None:
            self._cliente_http_propio = httpx.AsyncClient()
        return self._cliente_http_propio

    async def aclose(self) -> None:
        if self._cliente_http_propio is not None:
            await self._cliente_http_propio.aclose()
            self._cliente_http_propio = None


# ─── Interpretación de la respuesta A2A ────────────────────────────────────

def _interpretar_respuesta(
    cuerpo: dict[str, Any], *, task_id: str,
) -> ResultadoInyeccion:
    """Traduce la respuesta JSON-RPC a un :class:`ResultadoInyeccion`.

    Reglas (contrato §3.3 y §4):

    - ``error`` JSON-RPC o sin ``result`` → ``fallido``.
    - ``Task`` en ``failed`` → ``rechazado``.
    - ``Task`` en ``completed`` con ``DataPart`` no interpretable
      como ``InformeResolucion`` → ``fallido``.
    - ``InformeResolucion`` sin ``traza_participacion`` o con lista
      vacía → ``incompleto`` (plan §4.3 regla 1).
    - ``InformeResolucion`` válido → ``resuelto``.
    """
    if "error" in cuerpo or "result" not in cuerpo:
        return ResultadoInyeccion(
            estado_final="fallido",
            task_id=task_id,
            motivo="JSON-RPC con 'error' o sin 'result'",
        )

    resultado_task = cuerpo.get("result") or {}
    estado_task = (
        resultado_task.get("status") or {}
    ).get("state", "")
    if estado_task == "failed":
        return ResultadoInyeccion(
            estado_final="rechazado",
            task_id=task_id,
            motivo="Task terminó en 'failed'",
        )
    if estado_task != "completed":
        return ResultadoInyeccion(
            estado_final="fallido",
            task_id=task_id,
            motivo=f"Task en estado inesperado: {estado_task!r}",
        )

    mensaje = (resultado_task.get("status") or {}).get("message") or {}
    partes = mensaje.get("parts") or []
    if not partes:
        return ResultadoInyeccion(
            estado_final="fallido",
            task_id=task_id,
            motivo="Task 'completed' sin 'parts' en la respuesta",
        )
    primera = partes[0]
    if primera.get("type") != "data":
        return ResultadoInyeccion(
            estado_final="fallido",
            task_id=task_id,
            motivo=f"part principal con type={primera.get('type')!r}",
        )
    informe = primera.get("data") or {}
    if not isinstance(informe, dict):
        return ResultadoInyeccion(
            estado_final="fallido",
            task_id=task_id,
            motivo="DataPart no es un objeto JSON",
        )

    # InformeResolucion mínimo: id_emergencia + traza_participacion no vacía.
    if "id_emergencia" not in informe:
        return ResultadoInyeccion(
            estado_final="fallido",
            task_id=task_id,
            informe=informe,
            motivo="InformeResolucion sin 'id_emergencia'",
        )
    traza = informe.get("traza_participacion") or []
    if not isinstance(traza, list) or len(traza) == 0:
        return ResultadoInyeccion(
            estado_final="incompleto",
            task_id=task_id,
            informe=informe,
            motivo="InformeResolucion sin 'traza_participacion' o con lista vacía",
        )

    return ResultadoInyeccion(
        estado_final="resuelto",
        task_id=task_id,
        informe=informe,
    )


# ─── Aplicación del resultado al seguimiento ───────────────────────────────

def aplicar_resultado_a_seguimiento(
    seguimiento: Seguimiento,
    resultado: ResultadoInyeccion,
    *,
    instante: datetime,
) -> None:
    """Cierra el :class:`Seguimiento` con el resultado de la inyección.

    Función pura sobre el seguimiento (lo modifica in situ): el
    reloj se inyecta para que los tests sean deterministas.
    """
    # Asegurar que el seguimiento ha pasado por ENVIADO (con el
    # task_id efectivo). Si la inyección falló antes de enviarse
    # (no debería ocurrir en F3, pero por robustez), no marcamos
    # ENVIADO y vamos directos al terminal.
    if seguimiento.estado == EstadoSeguimiento.PREPARADO:
        seguimiento.marcar_enviado(
            task_id=resultado.task_id, instante=instante,
        )

    if resultado.estado_final == "resuelto" and resultado.informe is not None:
        seguimiento.marcar_resuelto(
            informe=resultado.informe, instante=instante,
        )
    elif resultado.estado_final == "incompleto" and resultado.informe is not None:
        seguimiento.marcar_incompleto(
            informe=resultado.informe, instante=instante,
            motivo=resultado.motivo,
        )
    elif resultado.estado_final == "rechazado":
        seguimiento.marcar_rechazado(
            motivo=resultado.motivo, instante=instante,
        )
    elif resultado.estado_final == "timeout":
        seguimiento.marcar_timeout(instante=instante)
    else:
        # "fallido" o cualquier estado_final no contemplado se
        # reconducen a FALLIDO con el motivo del resultado.
        seguimiento.marcar_fallido(
            motivo=resultado.motivo or "inyección fallida sin motivo registrado",
            instante=instante,
        )


# ─── Orquestador (individual + colaborativo) ───────────────────────────────

class OrquestadorInyeccion:
    """Coordina la inyección de un escenario a uno o varios grupos.

    El orquestador es la pieza que el panel invocará en F4 cuando
    el profesor pulse *"Probar escenario"*. Recibe el escenario
    seleccionado y la lista de Centralitas destinatarias (una en
    el caso individual, dos o más en el colaborativo) y devuelve
    los seguimientos recién abiertos con sus estados terminales
    ya aplicados.

    Recibe el :class:`ClienteInyectorAlertas` por inyección de
    dependencias para que los tests usen un cliente con
    ``MockTransport``.
    """

    def __init__(
        self,
        cliente: ClienteInyectorAlertas,
        *,
        ventana_colaborativa_segundos: float = (
            VENTANA_COLABORATIVA_SEGUNDOS_DEFECTO
        ),
    ) -> None:
        self._cliente: ClienteInyectorAlertas = cliente
        self._ventana_segundos: float = ventana_colaborativa_segundos

    async def inyectar_individual(
        self,
        *,
        escenario: Escenario,
        grupo: GrupoEvaluado,
    ) -> Seguimiento:
        """Inyecta un escenario individual a una única Centralita.

        Construye el seguimiento, envía el ``tasks/send`` y aplica
        el resultado. Devuelve el seguimiento ya cerrado (estado
        terminal).
        """
        seguimiento = _construir_seguimiento(
            escenario=escenario,
            grupo=grupo,
            es_colaborativo=False,
        )
        alerta = _construir_alerta(
            escenario=escenario,
            id_emergencia=seguimiento.id_emergencia,
            ids_grupos_coordinados=[grupo.id_grupo],
        )
        resultado = await self._cliente.inyectar_alerta(
            url_a2a=grupo.url_centralita,
            alerta=alerta,
            es_colaborativa=False,
        )
        instante = datetime.now(timezone.utc)
        aplicar_resultado_a_seguimiento(
            seguimiento, resultado, instante=instante,
        )
        return seguimiento

    async def inyectar_colaborativo(
        self,
        *,
        escenario: Escenario,
        grupos: list[GrupoEvaluado],
    ) -> list[Seguimiento]:
        """Inyecta un escenario colaborativo a varios grupos en lote.

        Las inyecciones a cada grupo se lanzan **en paralelo** con
        un desplazamiento temporal acotado por
        ``cadencias.ventana_colaborativa`` (10 s por defecto,
        decisión D7 del plan §11). Todos los seguimientos comparten
        el mismo ``id_emergencia`` (correlador del lote) pero cada
        uno tiene su propio ``task_id`` y ``url_destino``.

        Raises:
            ValueError: si la lista de grupos es de longitud
                menor que ``escenario.coordinacion_requerida.grupos_minimos``.
        """
        if escenario.coordinacion_requerida.modalidad != MODALIDAD_COLABORATIVA:
            raise ValueError(
                "el escenario no es colaborativo; usar "
                "inyectar_individual()"
            )
        if len(grupos) < escenario.coordinacion_requerida.grupos_minimos:
            raise ValueError(
                f"escenario colaborativo requiere "
                f"{escenario.coordinacion_requerida.grupos_minimos} "
                f"grupos; se proporcionaron {len(grupos)}"
            )

        id_emergencia_compartido = str(uuid.uuid4())
        ids_grupos = [g.id_grupo for g in grupos]
        seguimientos: list[Seguimiento] = []
        for grupo in grupos:
            seguimientos.append(_construir_seguimiento(
                escenario=escenario,
                grupo=grupo,
                es_colaborativo=True,
                id_emergencia=id_emergencia_compartido,
            ))

        ventana = (
            escenario.coordinacion_requerida.ventana_segundos
            if escenario.coordinacion_requerida.ventana_segundos is not None
            else self._ventana_segundos
        )

        async def _inyectar_uno(
            indice: int,
            grupo: GrupoEvaluado,
            seguimiento: Seguimiento,
        ) -> None:
            # Desplazamiento temporal proporcional al índice del
            # grupo para que las inyecciones no salgan exactamente
            # a la vez. La ventana total es `ventana` segundos.
            if len(grupos) > 1:
                desplazamiento = (ventana / max(len(grupos) - 1, 1)) * indice
                if desplazamiento > 0:
                    await asyncio.sleep(desplazamiento)
            alerta = _construir_alerta(
                escenario=escenario,
                id_emergencia=id_emergencia_compartido,
                ids_grupos_coordinados=ids_grupos,
            )
            resultado = await self._cliente.inyectar_alerta(
                url_a2a=grupo.url_centralita,
                alerta=alerta,
                es_colaborativa=True,
            )
            aplicar_resultado_a_seguimiento(
                seguimiento, resultado,
                instante=datetime.now(timezone.utc),
            )

        await asyncio.gather(*(
            _inyectar_uno(i, g, s)
            for i, (g, s) in enumerate(zip(grupos, seguimientos))
        ))

        return seguimientos


# ─── Auxiliares de construcción ─────────────────────────────────────────────

def _construir_seguimiento(
    *,
    escenario: Escenario,
    grupo: GrupoEvaluado,
    es_colaborativo: bool,
    id_emergencia: Optional[str] = None,
) -> Seguimiento:
    """Crea un seguimiento listo para enviar (en PREPARADO)."""
    return Seguimiento(
        id_emergencia=id_emergencia or str(uuid.uuid4()),
        grupo=grupo.id_grupo,
        url_destino=grupo.url_centralita,
        escenario_id=escenario.id,
        hito_evaluado=escenario.hito_evaluado,
        procedencia_escenario=escenario.procedencia,
        descripcion=escenario.descripcion,
        es_colaborativo=es_colaborativo,
    )


def _construir_alerta(
    *,
    escenario: Escenario,
    id_emergencia: str,
    ids_grupos_coordinados: Iterable[str],
) -> dict[str, Any]:
    """Combina la plantilla del escenario con los campos del runtime.

    Sigue la forma de ``AlertaEmergencia`` (contrato §3.1): copia
    los campos opcionales de la plantilla (``texto``, ``ubicacion``,
    ``momento``, ``informador``) y añade los obligatorios del
    runtime (``id_emergencia``) junto con ``hito_evaluado`` y
    ``coordinacion``.
    """
    alerta = dict(escenario.alerta_emergencia)
    alerta["id_emergencia"] = id_emergencia
    alerta["hito_evaluado"] = escenario.hito_evaluado
    alerta["coordinacion"] = list(ids_grupos_coordinados)
    return alerta
