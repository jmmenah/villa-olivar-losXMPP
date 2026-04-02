"""
Agente Sanitario - Villa Olivar (Nivel 1).

Autor(es): Juan Manuel Mena Hernandez
Grupo: Los XMPP
"""

from __future__ import annotations

import json
import logging
from importlib import import_module
from datetime import datetime, timedelta, timezone
from typing import Any

from spade.agent import Agent
from spade.behaviour import CyclicBehaviour
from spade.message import Message

LOGGER = logging.getLogger(__name__)
ONTOLOGIA_EMERGENCIAS = "emergencias-villa-olivar"
ESPERA_SEGURIDAD_MAX = timedelta(seconds=45)


class AgenteSanitario(Agent):
    """Agente especialista en atencion sanitaria y triaje."""

    def __init__(self, jid: str, password: str, *args: Any, **kwargs: Any) -> None:
        """Inicializa configuracion base del agente (sin operaciones async)."""
        super().__init__(jid, password, *args, **kwargs)
        self.emergencias: dict[str, dict[str, Any]] = {}
        self.descubridor = None

    async def setup(self) -> None:
        """Completa inicializacion asincrona y registra behaviours."""
        await self._iniciar_descubrimiento()
        self.add_behaviour(_ComportamientoSanitario())
        LOGGER.info("[SANITARIO] Agente operativo: %s", self.jid)

    async def _iniciar_descubrimiento(self) -> None:
        """Activa descubrimiento MUC si esta disponible en el repositorio."""
        clase_descubridor = _obtener_descubridor_muc()
        if clase_descubridor is None:
            LOGGER.info("[SANITARIO] Descubridor MUC no disponible. Se usa resolucion por JID.")
            return

        servidor = str(self.jid).split("@")[1].split("/", maxsplit=1)[0]
        sala_muc = f"emergencias@conference.{servidor}"
        self.descubridor = clase_descubridor(self, sala_muc)
        conectado = await self.descubridor.iniciar("sanitario")
        if conectado:
            LOGGER.info("[SANITARIO] Descubrimiento MUC activo en %s", sala_muc)
        else:
            LOGGER.warning("[SANITARIO] No se pudo iniciar descubrimiento MUC.")

    def resolver_jid_rol(self, rol: str) -> str:
        """Resuelve JID por rol usando sufijo y dominio propios."""
        jid_sanitario = str(self.jid).split("/")[0]
        usuario, dominio = jid_sanitario.split("@", maxsplit=1)
        sufijo = usuario.split("_", maxsplit=1)[1] if "_" in usuario else "grupo"
        return f"{rol}_{sufijo}@{dominio}"

    async def resolver_destino_rol(self, rol: str) -> str:
        """Obtiene destino por descubrimiento MUC o fallback por JID derivado."""
        if self.descubridor is not None:
            try:
                encontrado = await self.descubridor.buscar_agente(rol)
                if encontrado:
                    return str(encontrado[0])
            except Exception as error:  # pragma: no cover - depende de plugin externo
                LOGGER.debug("[SANITARIO] Error buscando %s en MUC: %s", rol, error)
        return self.resolver_jid_rol(rol)

    async def stop(self) -> None:
        """Da de baja el servicio MUC al detenerse el agente."""
        if self.descubridor is not None:
            try:
                await self.descubridor.dar_baja_servicio()
            except Exception as error:  # pragma: no cover - depende de plugin externo
                LOGGER.debug("[SANITARIO] Error al dar baja en MUC: %s", error)
        await super().stop()


class _ComportamientoSanitario(CyclicBehaviour):
    """Gestiona solicitudes de emergencia y coordinacion con Bomberos."""

    async def run(self) -> None:
        """Procesa mensajes pendientes y revisa expiracion de esperas."""
        mensaje = await self.receive(timeout=1)
        if mensaje is not None:
            await self._procesar_mensaje(mensaje)

        await self._gestionar_expiraciones()

    async def _procesar_mensaje(self, mensaje: Message) -> None:
        """Enruta mensajes por performativa y tipo de payload."""
        payload = _cargar_json(mensaje.body)
        performative = mensaje.get_metadata("performative") or ""
        tipo_mensaje = payload.get("tipo_mensaje")

        if performative == "request" and tipo_mensaje == "alerta_emergencia":
            await self._atender_alerta(mensaje, payload)
            return

        if performative == "request" and tipo_mensaje == "solicitud_recurso":
            await self._atender_solicitud_recurso(mensaje, payload)
            return

        if tipo_mensaje in {"respuesta_recurso", "informe_actuacion"}:
            await self._procesar_confirmacion_seguridad(mensaje, payload)
            return

        LOGGER.warning(
            "[SANITARIO] Mensaje no manejado de %s: performative=%s tipo=%s",
            mensaje.sender,
            performative,
            tipo_mensaje,
        )

    async def _atender_alerta(self, mensaje: Message, payload: dict[str, Any]) -> None:
        """Procesa una alerta de la Centralita con protocolo request completo."""
        id_emergencia = payload.get("id_emergencia")
        if not id_emergencia:
            await self._enviar_refuse(
                destino=str(mensaje.sender).split("/")[0],
                conversation_id=mensaje.get_metadata("conversation-id") or "",
                motivo="falta id_emergencia",
            )
            return

        conversation_id = mensaje.get_metadata("conversation-id") or f"conv-{id_emergencia}"
        centralita_jid = str(mensaje.sender).split("/")[0] if mensaje.sender else ""
        tipo_emergencia = _normalizar_tipo_emergencia(payload.get("tipo_emergencia"))
        prioridad = _normalizar_prioridad(payload.get("prioridad"))
        plan = _plan_sanitario_por_incidente(tipo_emergencia, prioridad)

        await self._enviar_agree(centralita_jid, conversation_id, id_emergencia)

        self.agent.emergencias[id_emergencia] = {
            "conversation_id": conversation_id,
            "centralita_jid": centralita_jid,
            "tipo_emergencia": tipo_emergencia,
            "prioridad": prioridad,
            "estado": "recibido",
            "esperando_confirmacion": False,
            "inicio_espera": None,
        }

        if plan["requiere_zona_segura"]:
            self.agent.emergencias[id_emergencia]["estado"] = "esperando_dependencia"
            self.agent.emergencias[id_emergencia]["esperando_confirmacion"] = True
            self.agent.emergencias[id_emergencia]["inicio_espera"] = datetime.now(timezone.utc)

            await self._enviar_informe(
                destino=centralita_jid,
                performative="inform",
                id_emergencia=id_emergencia,
                conversation_id=conversation_id,
                estado="esperando_dependencia",
                detalle=plan["detalle_espera"],
            )
            await self._solicitar_confirmacion_bomberos(
                id_emergencia=id_emergencia,
                conversation_id=conversation_id,
                urgencia=plan["urgencia_solicitud"],
            )
            return

        self.agent.emergencias[id_emergencia]["estado"] = "en_camino"
        await self._enviar_informe(
            destino=centralita_jid,
            performative="inform",
            id_emergencia=id_emergencia,
            conversation_id=conversation_id,
            estado="en_camino",
            detalle=plan["detalle_en_camino"],
        )

        await self._enviar_informe(
            destino=centralita_jid,
            performative="inform-done",
            id_emergencia=id_emergencia,
            conversation_id=conversation_id,
            estado="finalizado",
            detalle=plan["detalle_finalizado"],
        )
        self.agent.emergencias[id_emergencia]["estado"] = "finalizado"

    async def _atender_solicitud_recurso(self, mensaje: Message, payload: dict[str, Any]) -> None:
        """Responde a solicitudes laterales de otros especialistas."""
        id_emergencia = payload.get("id_emergencia", "desconocida")
        conversation_id = mensaje.get_metadata("conversation-id") or f"conv-{id_emergencia}"
        remitente = str(mensaje.sender).split("/")[0] if mensaje.sender else ""
        accion = str(payload.get("accion_solicitada", "")).strip().lower()
        tipo_emergencia = str(
            self.agent.emergencias.get(id_emergencia, {}).get("tipo_emergencia", "otro")
        )

        acciones_soportadas = _acciones_soportadas_sanitario(tipo_emergencia)
        aceptada = bool(accion) and accion in acciones_soportadas
        respuesta = {
            "tipo_mensaje": "respuesta_recurso",
            "id_emergencia": id_emergencia,
            "solicitante_original": payload.get("solicitante", _extraer_rol(remitente)),
            "accion_solicitada": accion,
            "aceptada": aceptada,
            "motivo": "solicitud aceptada" if aceptada else "accion_solicitada no soportada",
            "tiempo_estimado_minutos": _eta_sanitario_por_accion(accion) if aceptada else 0,
            "marca_temporal": _ahora_iso(),
        }

        perf = "inform" if aceptada else "failure"
        await self._enviar_json(
            destino=remitente,
            performative=perf,
            conversation_id=conversation_id,
            payload=respuesta,
        )

    async def _procesar_confirmacion_seguridad(
        self,
        mensaje: Message,
        payload: dict[str, Any],
    ) -> None:
        """Consume confirmaciones de Bomberos para desbloquear actuacion."""
        id_emergencia = payload.get("id_emergencia")
        if not id_emergencia or id_emergencia not in self.agent.emergencias:
            return

        registro = self.agent.emergencias[id_emergencia]
        if not registro.get("esperando_confirmacion"):
            return

        conversation_id = registro["conversation_id"]
        centralita_jid = registro["centralita_jid"]
        remitente = str(mensaje.sender).split("/")[0] if mensaje.sender else ""

        if not _es_mensaje_bomberos(remitente, payload):
            return

        confirmada = _zona_segura_confirmada(payload)
        tipo_emergencia = str(registro.get("tipo_emergencia", "otro"))
        if confirmada:
            registro["estado"] = "finalizado"
            registro["esperando_confirmacion"] = False
            await self._enviar_informe(
                destino=centralita_jid,
                performative="inform-done",
                id_emergencia=id_emergencia,
                conversation_id=conversation_id,
                estado="finalizado",
                detalle=_detalle_finalizado_por_tipo(tipo_emergencia),
            )
            return

        registro["estado"] = "requiere_apoyo"
        registro["esperando_confirmacion"] = False
        await self._enviar_informe(
            destino=centralita_jid,
            performative="failure",
            id_emergencia=id_emergencia,
            conversation_id=conversation_id,
            estado="requiere_apoyo",
            detalle="No se confirma zona segura. Intervencion sanitaria aplazada.",
        )

    async def _gestionar_expiraciones(self) -> None:
        """Marca fallos si no llega confirmacion de seguridad en tiempo."""
        ahora = datetime.now(timezone.utc)
        for id_emergencia, registro in list(self.agent.emergencias.items()):
            if not registro.get("esperando_confirmacion"):
                continue

            inicio = registro.get("inicio_espera")
            if not isinstance(inicio, datetime):
                continue

            if ahora - inicio <= ESPERA_SEGURIDAD_MAX:
                continue

            registro["esperando_confirmacion"] = False
            registro["estado"] = "requiere_apoyo"
            await self._enviar_informe(
                destino=registro["centralita_jid"],
                performative="failure",
                id_emergencia=id_emergencia,
                conversation_id=registro["conversation_id"],
                estado="requiere_apoyo",
                detalle="Timeout esperando confirmacion de zona segura.",
            )

    async def _solicitar_confirmacion_bomberos(
        self,
        id_emergencia: str,
        conversation_id: str,
        urgencia: str,
    ) -> None:
        """Solicita a Bomberos confirmacion de seguridad para actuar."""
        destino = await self.agent.resolver_destino_rol("bomberos")
        solicitud = {
            "tipo_mensaje": "solicitud_recurso",
            "id_emergencia": id_emergencia,
            "solicitante": "sanitario",
            "destinatario": "bomberos",
            "accion_solicitada": "consulta_zona_segura",
            "parametros": {"motivo": "inicio de triaje"},
            "urgencia": urgencia,
            "marca_temporal": _ahora_iso(),
        }

        await self._enviar_json(
            destino=destino,
            performative="request",
            conversation_id=conversation_id,
            payload=solicitud,
        )

    async def _enviar_agree(self, destino: str, conversation_id: str, id_emergencia: str) -> None:
        """Envia confirmacion de aceptacion de request."""
        payload = {
            "tipo_mensaje": "informe_actuacion",
            "id_emergencia": id_emergencia,
            "agente_origen": "sanitario",
            "estado": "recibido",
            "detalle": "Solicitud recibida por Sanitario.",
            "marca_temporal": _ahora_iso(),
        }
        await self._enviar_json(destino, "agree", conversation_id, payload)

    async def _enviar_refuse(self, destino: str, conversation_id: str, motivo: str) -> None:
        """Rechaza solicitudes mal formadas."""
        payload = {
            "tipo_mensaje": "informe_actuacion",
            "id_emergencia": "desconocida",
            "agente_origen": "sanitario",
            "estado": "requiere_apoyo",
            "detalle": f"Solicitud rechazada: {motivo}.",
            "marca_temporal": _ahora_iso(),
        }
        await self._enviar_json(destino, "refuse", conversation_id, payload)

    async def _enviar_informe(
        self,
        destino: str,
        performative: str,
        id_emergencia: str,
        conversation_id: str,
        estado: str,
        detalle: str,
    ) -> None:
        """Envia informe de actuacion a Centralita."""
        payload = {
            "tipo_mensaje": "informe_actuacion",
            "id_emergencia": str(id_emergencia),
            "agente_origen": "sanitario",
            "estado": estado,
            "detalle": detalle,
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
        """Construye y envia un mensaje JSON con metadatos comunes."""
        mensaje = Message(to=destino)
        mensaje.set_metadata("performative", performative)
        mensaje.set_metadata("ontology", ONTOLOGIA_EMERGENCIAS)
        if conversation_id:
            mensaje.set_metadata("conversation-id", conversation_id)
        mensaje.body = json.dumps(payload, ensure_ascii=True)
        await self.send(mensaje)


def _cargar_json(body: str | None) -> dict[str, Any]:
    """Parsea body JSON o devuelve diccionario vacio."""
    if not body:
        return {}
    try:
        data = json.loads(body)
    except json.JSONDecodeError:
        return {}
    return data if isinstance(data, dict) else {}


def _requiere_zona_segura(tipo_emergencia: str, prioridad: str) -> bool:
    """Define para que emergencias Sanitario debe esperar confirmacion."""
    if tipo_emergencia in {"derrame_quimico", "incendio", "derrumbe", "inundacion"}:
        return True
    if tipo_emergencia == "otro" and prioridad in {"alta", "critica"}:
        return True
    return False


def _es_mensaje_bomberos(remitente_jid: str, payload: dict[str, Any]) -> bool:
    """Valida que la confirmacion venga de Bomberos por rol o payload."""
    rol_sender = _extraer_rol(remitente_jid)
    rol_payload = str(payload.get("agente_origen", "")).lower()
    rol_solicitante = str(payload.get("solicitante_original", "")).lower()
    return "bomberos" in {rol_sender, rol_payload, rol_solicitante}


def _zona_segura_confirmada(payload: dict[str, Any]) -> bool:
    """Interpreta varias formas de confirmacion de zona segura."""
    tipo = payload.get("tipo_mensaje")

    if tipo == "validacion_zona":
        return bool(payload.get("zona_segura"))

    if tipo == "respuesta_recurso":
        accion = str(payload.get("accion_solicitada", "")).lower()
        aceptada = bool(payload.get("aceptada"))
        return aceptada and "zona" in accion and "segura" in accion

    if tipo == "informe_actuacion":
        detalle = str(payload.get("detalle", "")).lower()
        return "zona segura" in detalle

    return False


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
    """Ajusta el tipo de emergencia al enum definido en la ontologia."""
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
    """Normaliza prioridad segun valores del esquema de ontologia."""
    if not isinstance(prioridad, str):
        return "media"
    normalizada = prioridad.strip().lower()
    if normalizada in {"baja", "media", "alta", "critica"}:
        return normalizada
    return "media"


def _urgencia_por_prioridad(prioridad: str) -> str:
    """Traduce prioridad a urgencia de solicitud de recurso."""
    if prioridad == "critica":
        return "inmediata"
    if prioridad == "alta":
        return "urgente"
    return "normal"


def _plan_sanitario_por_incidente(tipo_emergencia: str, prioridad: str) -> dict[str, str | bool]:
    """Define comportamiento sanitario por tipo de incidente."""
    requiere_seguridad = _requiere_zona_segura(tipo_emergencia, prioridad)
    detalle_espera = "Sanitario espera confirmacion de zona segura de Bomberos."
    detalle_en_camino = "Equipos sanitarios en camino para triaje inicial."
    detalle_finalizado = "Triaje inicial completado y heridos estabilizados."

    if tipo_emergencia == "accidente_trafico":
        detalle_en_camino = "Ambulancias movilizadas para accidente de trafico."
        detalle_finalizado = "Victimas evaluadas y traslado sanitario coordinado."
    elif tipo_emergencia == "incendio":
        detalle_espera = "Sanitario en espera de perimetro y control de humo para acceso seguro."
        detalle_finalizado = "Atencion a afectados por humo y quemaduras completada."
    elif tipo_emergencia == "derrame_quimico":
        detalle_espera = "Sanitario en espera de descontaminacion y validacion de zona segura."
        detalle_finalizado = "Triaje toxicologico y evacuacion sanitaria completados."
    elif tipo_emergencia == "inundacion":
        detalle_espera = "Sanitario en espera de acceso seguro en zona inundada."
        detalle_finalizado = "Atencion sanitaria en punto de evacuacion finalizada."
    elif tipo_emergencia == "derrumbe":
        detalle_espera = "Sanitario en espera de estabilizacion estructural por Bomberos."
        detalle_finalizado = "Rescate sanitario y atencion de heridos completados."

    return {
        "requiere_zona_segura": requiere_seguridad,
        "detalle_espera": detalle_espera,
        "detalle_en_camino": detalle_en_camino,
        "detalle_finalizado": detalle_finalizado,
        "urgencia_solicitud": _urgencia_por_prioridad(prioridad),
    }


def _acciones_soportadas_sanitario(tipo_emergencia: str) -> set[str]:
    """Lista de solicitudes laterales que Sanitario acepta por incidente."""
    comunes = {"apoyo_triaje", "evacuar_heridos", "consulta_disponibilidad_ambulancias"}
    if tipo_emergencia == "derrame_quimico":
        return comunes | {"activar_protocolo_descontaminacion"}
    if tipo_emergencia == "inundacion":
        return comunes | {"asistencia_evacuacion"}
    return comunes


def _eta_sanitario_por_accion(accion: str) -> int:
    """Calcula tiempo estimado de respuesta sanitaria por accion."""
    if accion == "evacuar_heridos":
        return 6
    if accion == "activar_protocolo_descontaminacion":
        return 10
    if accion == "asistencia_evacuacion":
        return 12
    return 8


def _detalle_finalizado_por_tipo(tipo_emergencia: str) -> str:
    """Detalle final de actuacion sanitaria segun tipo de emergencia."""
    if tipo_emergencia == "incendio":
        return "Zona segura confirmada por Bomberos. Atencion por inhalacion de humo finalizada."
    if tipo_emergencia == "derrame_quimico":
        return "Zona segura confirmada por Bomberos. Protocolo toxicologico completado."
    if tipo_emergencia == "inundacion":
        return "Zona segura confirmada por Bomberos. Atencion en evacuacion finalizada."
    if tipo_emergencia == "derrumbe":
        return "Zona segura confirmada por Bomberos. Atencion a atrapados finalizada."
    return "Zona segura confirmada por Bomberos. Triaje finalizado."
