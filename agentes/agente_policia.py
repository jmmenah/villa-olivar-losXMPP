"""
Agente Policia - Villa Olivar (Nivel 1).

Autor(es): Juan Manuel Mena Hernandez
Grupo: Los XMPP
"""

from __future__ import annotations

import json
import logging
from importlib import import_module
from datetime import datetime, timezone
from typing import Any

from spade.agent import Agent
from spade.behaviour import CyclicBehaviour
from spade.message import Message

LOGGER = logging.getLogger(__name__)
ONTOLOGIA_EMERGENCIAS = "emergencias-villa-olivar"
ACCIONES_SOPORTADAS = {
    "establecer_perimetro",
    "desviar_trafico",
    "control_acceso",
    "corte_via",
    "evacuar_zona",
}


class AgentePolicia(Agent):
    """Agente especialista en control de perimetro y trafico."""

    def __init__(self, jid: str, password: str, *args: Any, **kwargs: Any) -> None:
        """Inicializa configuracion base del agente (sin operaciones async)."""
        super().__init__(jid, password, *args, **kwargs)
        self.estado_emergencias: dict[str, str] = {}
        self.contexto_emergencias: dict[str, dict[str, str]] = {}
        self.descubridor = None

    async def setup(self) -> None:
        """Completa inicializacion asincrona y registra behaviours."""
        await self._iniciar_descubrimiento()
        self.add_behaviour(_ComportamientoPolicia())
        LOGGER.info("[POLICIA] Agente operativo: %s", self.jid)

    async def _iniciar_descubrimiento(self) -> None:
        """Activa descubrimiento MUC si esta disponible en el repositorio."""
        clase_descubridor = _obtener_descubridor_muc()
        if clase_descubridor is None:
            LOGGER.info("[POLICIA] Descubridor MUC no disponible. Se mantiene modo directo.")
            return

        servidor = str(self.jid).split("@")[1].split("/", maxsplit=1)[0]
        sala_muc = f"emergencias@conference.{servidor}"
        self.descubridor = clase_descubridor(self, sala_muc)
        conectado = await self.descubridor.iniciar("policia")
        if conectado:
            LOGGER.info("[POLICIA] Descubrimiento MUC activo en %s", sala_muc)
        else:
            LOGGER.warning("[POLICIA] No se pudo iniciar descubrimiento MUC.")

    async def stop(self) -> None:
        """Da de baja el servicio MUC al detenerse el agente."""
        if self.descubridor is not None:
            try:
                await self.descubridor.dar_baja_servicio()
            except Exception as error:  # pragma: no cover - depende de plugin externo
                LOGGER.debug("[POLICIA] Error al dar baja en MUC: %s", error)
        await super().stop()


class _ComportamientoPolicia(CyclicBehaviour):
    """Atiende requests de Centralita y solicitudes laterales."""

    async def run(self) -> None:
        """Procesa mensajes entrantes en la cola del agente."""
        mensaje = await self.receive(timeout=1)
        if mensaje is None:
            return

        payload = _cargar_json(mensaje.body)
        performative = mensaje.get_metadata("performative") or ""
        tipo_mensaje = payload.get("tipo_mensaje")

        if performative != "request":
            LOGGER.warning(
                "[POLICIA] Mensaje no request ignorado de %s (performative=%s)",
                mensaje.sender,
                performative,
            )
            return

        if tipo_mensaje == "alerta_emergencia":
            await self._atender_alerta(mensaje, payload)
            return

        if tipo_mensaje == "solicitud_recurso":
            await self._atender_solicitud_recurso(mensaje, payload)
            return

        await self._enviar_refuse(
            destino=str(mensaje.sender).split("/")[0],
            conversation_id=mensaje.get_metadata("conversation-id") or "",
            id_emergencia=payload.get("id_emergencia", "desconocida"),
            motivo=f"tipo_mensaje no soportado: {tipo_mensaje}",
        )

    async def _atender_alerta(self, mensaje: Message, payload: dict[str, Any]) -> None:
        """Gestiona request de Centralita y responde con inform-done."""
        id_emergencia = payload.get("id_emergencia")
        conversation_id = mensaje.get_metadata("conversation-id") or f"conv-{id_emergencia}"
        destino = str(mensaje.sender).split("/")[0] if mensaje.sender else ""
        tipo_emergencia = _normalizar_tipo_emergencia(payload.get("tipo_emergencia"))
        prioridad = _normalizar_prioridad(payload.get("prioridad"))
        plan = _plan_policia_por_incidente(tipo_emergencia, prioridad)

        if not id_emergencia:
            await self._enviar_refuse(destino, conversation_id, "desconocida", "falta id_emergencia")
            return

        self.agent.contexto_emergencias[id_emergencia] = {
            "tipo_emergencia": tipo_emergencia,
            "prioridad": prioridad,
        }

        self.agent.estado_emergencias[id_emergencia] = "recibido"
        await self._enviar_informe(destino, "agree", id_emergencia, conversation_id, "recibido", "Policia confirma recepcion.")

        self.agent.estado_emergencias[id_emergencia] = "actuando"
        await self._enviar_informe(
            destino,
            "inform",
            id_emergencia,
            conversation_id,
            "actuando",
            plan["detalle_actuando"],
        )

        await self._enviar_informe(
            destino,
            "inform-done",
            id_emergencia,
            conversation_id,
            "finalizado",
            plan["detalle_finalizado"],
        )
        self.agent.estado_emergencias[id_emergencia] = "finalizado"

    async def _atender_solicitud_recurso(self, mensaje: Message, payload: dict[str, Any]) -> None:
        """Gestiona coordinacion lateral, principalmente con Bomberos."""
        id_emergencia = payload.get("id_emergencia", "desconocida")
        conversation_id = mensaje.get_metadata("conversation-id") or f"conv-{id_emergencia}"
        destino = str(mensaje.sender).split("/")[0] if mensaje.sender else ""
        accion = str(payload.get("accion_solicitada", "")).strip().lower()
        urgencia = _normalizar_urgencia(payload.get("urgencia"))
        tipo_emergencia = self.agent.contexto_emergencias.get(id_emergencia, {}).get("tipo_emergencia", "otro")
        prioridad = self.agent.contexto_emergencias.get(id_emergencia, {}).get("prioridad", "media")

        soportadas_incidente = _acciones_soportadas_por_incidente(tipo_emergencia)
        accion_permitida = accion in ACCIONES_SOPORTADAS and accion in soportadas_incidente

        if not accion_permitida:
            await self._enviar_respuesta_recurso(
                destino=destino,
                performative="failure",
                conversation_id=conversation_id,
                id_emergencia=id_emergencia,
                solicitante_original=payload.get("solicitante", _extraer_rol(destino)),
                accion_solicitada=accion or "desconocida",
                aceptada=False,
                motivo=f"accion no soportada por Policia para incidente {tipo_emergencia}",
                tiempo_estimado_minutos=0,
            )
            return

        await self._enviar_respuesta_recurso(
            destino=destino,
            performative="inform",
            conversation_id=conversation_id,
            id_emergencia=id_emergencia,
            solicitante_original=payload.get("solicitante", _extraer_rol(destino)),
            accion_solicitada=accion,
            aceptada=True,
            motivo=f"solicitud aceptada para incidente {tipo_emergencia} ({prioridad})",
            tiempo_estimado_minutos=_eta_policia(accion, urgencia, prioridad),
        )

    async def _enviar_refuse(
        self,
        destino: str,
        conversation_id: str,
        id_emergencia: str,
        motivo: str,
    ) -> None:
        """Rechaza requests no validas."""
        await self._enviar_informe(
            destino=destino,
            performative="refuse",
            id_emergencia=id_emergencia,
            conversation_id=conversation_id,
            estado="requiere_apoyo",
            detalle=f"Policia rechaza solicitud: {motivo}.",
        )

    async def _enviar_informe(
        self,
        destino: str,
        performative: str,
        id_emergencia: str,
        conversation_id: str,
        estado: str,
        detalle: str,
    ) -> None:
        """Envia informe_actuacion siguiendo la ontologia del proyecto."""
        payload = {
            "tipo_mensaje": "informe_actuacion",
            "id_emergencia": str(id_emergencia),
            "agente_origen": "policia",
            "estado": estado,
            "detalle": detalle,
            "marca_temporal": _ahora_iso(),
        }
        await self._enviar_json(destino, performative, conversation_id, payload)

    async def _enviar_respuesta_recurso(
        self,
        destino: str,
        performative: str,
        conversation_id: str,
        id_emergencia: str,
        solicitante_original: str,
        accion_solicitada: str,
        aceptada: bool,
        motivo: str,
        tiempo_estimado_minutos: int,
    ) -> None:
        """Devuelve respuesta_recurso para solicitudes laterales."""
        payload = {
            "tipo_mensaje": "respuesta_recurso",
            "id_emergencia": str(id_emergencia),
            "solicitante_original": str(solicitante_original),
            "accion_solicitada": str(accion_solicitada),
            "aceptada": bool(aceptada),
            "motivo": str(motivo),
            "tiempo_estimado_minutos": int(max(0, tiempo_estimado_minutos)),
            "marca_temporal": _ahora_iso(),
        }
        await self._enviar_json(destino, performative, conversation_id, payload)

    async def _enviar_json(
        self,
        destino: str,
        performative: str,
        conversation_id: str,
        payload: dict[str, Any],
    ) -> None:
        """Envia un mensaje JSON con metadatos comunes."""
        mensaje = Message(to=destino)
        mensaje.set_metadata("performative", performative)
        mensaje.set_metadata("ontology", ONTOLOGIA_EMERGENCIAS)
        if conversation_id:
            mensaje.set_metadata("conversation-id", conversation_id)
        mensaje.body = json.dumps(payload, ensure_ascii=True)
        await self.send(mensaje)


def _cargar_json(body: str | None) -> dict[str, Any]:
    """Parsea body JSON o devuelve dict vacio ante error."""
    if not body:
        return {}
    try:
        data = json.loads(body)
    except json.JSONDecodeError:
        return {}
    return data if isinstance(data, dict) else {}


def _extraer_rol(jid: str) -> str:
    """Extrae rol desde usuario JID con formato rol_sufijo@dominio."""
    usuario = jid.split("@", maxsplit=1)[0]
    return usuario.split("_", maxsplit=1)[0].lower()


def _ahora_iso() -> str:
    """Devuelve timestamp UTC en formato ISO 8601."""
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def _obtener_descubridor_muc() -> Any | None:
    """Carga DescubridorMUC dinamicamente si existe en el proyecto."""
    try:
        modulo = import_module("descubrimiento.muc")
    except Exception:
        return None
    return getattr(modulo, "DescubridorMUC", None)


def _normalizar_tipo_emergencia(tipo: Any) -> str:
    """Ajusta el tipo de emergencia al enum definido en el esquema."""
    if not isinstance(tipo, str):
        return "otro"
    normalizado = tipo.strip().lower()
    permitidos = {
        "incendio",
        "derrame_quimico",
        "accidente_trafico",
        "inundacion",
        "derrumbe",
        "otro",
    }
    return normalizado if normalizado in permitidos else "otro"


def _normalizar_prioridad(prioridad: Any) -> str:
    """Normaliza la prioridad segun valores definidos en ontologia."""
    if not isinstance(prioridad, str):
        return "media"
    normalizada = prioridad.strip().lower()
    if normalizada in {"baja", "media", "alta", "critica"}:
        return normalizada
    return "media"


def _normalizar_urgencia(urgencia: Any) -> str:
    """Normaliza urgencia de solicitudes laterales."""
    if not isinstance(urgencia, str):
        return "normal"
    normalizada = urgencia.strip().lower()
    if normalizada in {"normal", "urgente", "inmediata"}:
        return normalizada
    return "normal"


def _plan_policia_por_incidente(tipo_emergencia: str, prioridad: str) -> dict[str, str]:
    """Define actuacion policial segun tipo de incidente y prioridad."""
    if tipo_emergencia == "incendio":
        return {
            "detalle_actuando": "Estableciendo perimetro de seguridad y controlando accesos por incendio.",
            "detalle_finalizado": "Perimetro establecido y vias de acceso de emergencia despejadas.",
        }
    if tipo_emergencia == "derrame_quimico":
        return {
            "detalle_actuando": "Aislando area y evacuando zona por derrame quimico.",
            "detalle_finalizado": "Area perimetrada y trafico desviado por riesgo quimico.",
        }
    if tipo_emergencia == "accidente_trafico":
        return {
            "detalle_actuando": "Regulando trafico y habilitando corredor para ambulancias.",
            "detalle_finalizado": "Desvio de trafico implementado y zona del accidente asegurada.",
        }
    if tipo_emergencia == "inundacion":
        return {
            "detalle_actuando": "Cortando vias inundables y guiando evacuaciones preventivas.",
            "detalle_finalizado": "Accesos a zonas inundables controlados y poblacion redirigida.",
        }
    if tipo_emergencia == "derrumbe":
        return {
            "detalle_actuando": "Acordonando area de derrumbe y gestionando evacuacion de riesgo.",
            "detalle_finalizado": "Zona acordonada y transito restringido hasta estabilizacion.",
        }
    nivel = "reforzada" if prioridad in {"alta", "critica"} else "preventiva"
    return {
        "detalle_actuando": f"Aplicando presencia policial {nivel} en incidente no tipificado.",
        "detalle_finalizado": "Dispositivo policial completado y situacion estabilizada.",
    }


def _acciones_soportadas_por_incidente(tipo_emergencia: str) -> set[str]:
    """Filtra acciones laterales aceptables por tipo de incidente."""
    if tipo_emergencia in {"incendio", "derrame_quimico", "derrumbe"}:
        return {"establecer_perimetro", "control_acceso", "evacuar_zona", "corte_via"}
    if tipo_emergencia == "accidente_trafico":
        return {"desviar_trafico", "control_acceso", "corte_via"}
    if tipo_emergencia == "inundacion":
        return {"evacuar_zona", "desviar_trafico", "corte_via"}
    return {"control_acceso", "desviar_trafico"}


def _eta_policia(accion: str, urgencia: str, prioridad: str) -> int:
    """Estima tiempo de respuesta policial en minutos."""
    base = {
        "establecer_perimetro": 5,
        "desviar_trafico": 4,
        "control_acceso": 3,
        "corte_via": 4,
        "evacuar_zona": 8,
    }.get(accion, 6)

    if urgencia == "inmediata":
        base = max(1, base - 2)
    elif urgencia == "urgente":
        base = max(1, base - 1)

    if prioridad == "critica":
        base = max(1, base - 1)
    return base
