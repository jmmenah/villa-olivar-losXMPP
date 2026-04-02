"""
Agente Centralita - Villa Olivar (Nivel 1).

Autor(es): Juan Manuel Mena Hernandez
Grupo: Los XMPP
"""

from __future__ import annotations

import json
import logging
from importlib import import_module
from datetime import datetime, timezone
from typing import Any
from uuid import uuid4

from spade.agent import Agent
from spade.behaviour import CyclicBehaviour
from spade.message import Message

LOGGER = logging.getLogger(__name__)
ONTOLOGIA_EMERGENCIAS = "emergencias-villa-olivar"
ROLES_ESPECIALISTAS = ("bomberos", "sanitario", "policia", "municipal")
TIPOS_EMERGENCIA = (
    "incendio",
    "derrame_quimico",
    "accidente_trafico",
    "inundacion",
    "derrumbe",
    "otro",
)


class AgenteCentralita(Agent):
    """Agente que orquesta la recepcion y coordinacion de emergencias."""

    def __init__(self, jid: str, password: str, *args: Any, **kwargs: Any) -> None:
        """Inicializa configuracion base del agente (sin operaciones async)."""
        super().__init__(jid, password, *args, **kwargs)
        self.estado_emergencias: dict[str, dict[str, Any]] = {}
        self.conversacion_a_emergencia: dict[str, str] = {}
        self.descubridor = None

    async def setup(self) -> None:
        """Completa inicializacion asincrona y registra behaviours."""
        await self._iniciar_descubrimiento()
        self.add_behaviour(_ComportamientoCentralita())
        LOGGER.info("[CENTRALITA] Lista para recibir alertas: %s", self.jid)

    async def _iniciar_descubrimiento(self) -> None:
        """Activa MUC si la implementacion esta disponible en el proyecto."""
        clase_descubridor = _obtener_descubridor_muc()
        if clase_descubridor is None:
            LOGGER.info("[CENTRALITA] Descubridor MUC no disponible. Se usa resolucion por JID.")
            return

        servidor = str(self.jid).split("@")[1].split("/", maxsplit=1)[0]
        sala_muc = f"emergencias@conference.{servidor}"
        self.descubridor = clase_descubridor(self, sala_muc)
        conectado = await self.descubridor.iniciar("centralita")
        if conectado:
            LOGGER.info("[CENTRALITA] Descubrimiento MUC activo en %s", sala_muc)
        else:
            LOGGER.warning("[CENTRALITA] No se pudo iniciar descubrimiento MUC.")

    def resolver_jid_rol(self, rol: str) -> str:
        """Resuelve el JID de un rol usando sufijo y dominio de la Centralita."""
        jid_centralita = str(self.jid).split("/")[0]
        usuario, dominio = jid_centralita.split("@", maxsplit=1)
        sufijo = usuario.split("_", maxsplit=1)[1] if "_" in usuario else "grupo"
        return f"{rol}_{sufijo}@{dominio}"

    async def resolver_destino_rol(self, rol: str) -> str:
        """Obtiene el destino por descubrimiento MUC o fallback por sufijo."""
        if self.descubridor is not None:
            try:
                encontrado = await self.descubridor.buscar_agente(rol)
                if encontrado:
                    return str(encontrado[0])
            except Exception as error:  # pragma: no cover - depende de plugin externo
                LOGGER.debug("[CENTRALITA] Error buscando %s en MUC: %s", rol, error)
        return self.resolver_jid_rol(rol)

    async def stop(self) -> None:
        """Da de baja el servicio del descubridor al detener el agente."""
        if self.descubridor is not None:
            try:
                await self.descubridor.dar_baja_servicio()
            except Exception as error:  # pragma: no cover - depende de plugin externo
                LOGGER.debug("[CENTRALITA] Error al dar baja en MUC: %s", error)
        await super().stop()


class _ComportamientoCentralita(CyclicBehaviour):
    """Gestiona alertas nuevas y respuestas de especialistas."""

    async def run(self) -> None:
        """Procesa el siguiente mensaje disponible en la cola."""
        mensaje = await self.receive(timeout=1)
        if mensaje is None:
            return

        payload = _cargar_json(mensaje.body)
        performative = mensaje.get_metadata("performative") or ""
        tipo_mensaje = payload.get("tipo_mensaje")

        if tipo_mensaje == "alerta_emergencia":
            await self._procesar_alerta(mensaje, payload)
            return

        if performative in {"agree", "refuse", "inform", "inform-done", "failure"}:
            await self._procesar_respuesta_especialista(mensaje, payload, performative)
            return

        LOGGER.warning(
            "[CENTRALITA] Mensaje ignorado de %s: performative=%s tipo=%s",
            mensaje.sender,
            performative,
            tipo_mensaje,
        )

    async def _procesar_alerta(self, mensaje: Message, payload: dict[str, Any]) -> None:
        """Recibe alerta inicial, prepara estado y despacha solicitudes."""
        id_emergencia = payload.get("id_emergencia") or _generar_id_emergencia()
        conversation_id = mensaje.get_metadata("conversation-id") or f"conv-{id_emergencia}"
        tipo_emergencia = _normalizar_tipo_emergencia(payload.get("tipo_emergencia"))
        prioridad = _prioridad_por_tipo(tipo_emergencia, payload.get("prioridad"))

        payload["id_emergencia"] = id_emergencia
        payload["tipo_emergencia"] = tipo_emergencia
        payload["prioridad"] = prioridad
        payload["ubicacion"] = _normalizar_ubicacion(payload.get("ubicacion"))
        payload.setdefault("marca_temporal", _ahora_iso())
        payload.setdefault("descripcion", _descripcion_por_defecto(tipo_emergencia))

        destinatarios = _resolver_destinatarios(
            tipo_emergencia=tipo_emergencia,
            destinatarios_solicitados=payload.get("destinatarios"),
        )

        estado_por_rol = {
            rol: "pendiente"
            for rol in destinatarios
            if rol in ROLES_ESPECIALISTAS
        }

        self.agent.estado_emergencias[id_emergencia] = {
            "conversation_id": conversation_id,
            "origen": str(mensaje.sender).split("/")[0] if mensaje.sender else "externo",
            "estado_por_rol": estado_por_rol,
            "ultima_actualizacion": _ahora_iso(),
        }
        self.agent.conversacion_a_emergencia[conversation_id] = id_emergencia

        LOGGER.info(
            "[CENTRALITA] Emergencia %s (%s/%s) recibida. Despacho a: %s",
            id_emergencia,
            tipo_emergencia,
            prioridad,
            ", ".join(estado_por_rol.keys()) or "sin destinatarios",
        )

        for rol in estado_por_rol:
            await self._enviar_request_alerta(rol, payload, conversation_id)
            estado_por_rol[rol] = "request_enviado"

    async def _enviar_request_alerta(
        self,
        rol_destino: str,
        payload_alerta: dict[str, Any],
        conversation_id: str,
    ) -> None:
        """Envia request de alerta a un especialista."""
        destino = await self.agent.resolver_destino_rol(rol_destino)
        msg = Message(to=destino)
        msg.set_metadata("performative", "request")
        msg.set_metadata("ontology", ONTOLOGIA_EMERGENCIAS)
        msg.set_metadata("conversation-id", conversation_id)
        msg.body = json.dumps(payload_alerta, ensure_ascii=True)
        await self.send(msg)
        LOGGER.info("[CENTRALITA] Request enviada a %s (%s)", rol_destino, destino)

    async def _procesar_respuesta_especialista(
        self,
        mensaje: Message,
        payload: dict[str, Any],
        performative: str,
    ) -> None:
        """Registra respuestas de especialistas y cierra emergencia si procede."""
        conversation_id = mensaje.get_metadata("conversation-id") or ""
        id_emergencia = payload.get("id_emergencia")
        if not id_emergencia:
            id_emergencia = self.agent.conversacion_a_emergencia.get(conversation_id)

        if not id_emergencia or id_emergencia not in self.agent.estado_emergencias:
            LOGGER.warning(
                "[CENTRALITA] Respuesta sin emergencia conocida de %s (conv=%s)",
                mensaje.sender,
                conversation_id,
            )
            return

        rol = _normalizar_rol(payload.get("agente_origen"), mensaje.sender)
        estado = _mapear_estado(performative, payload)

        registro = self.agent.estado_emergencias[id_emergencia]
        estado_por_rol = registro["estado_por_rol"]
        if rol in estado_por_rol:
            estado_por_rol[rol] = estado
        else:
            estado_por_rol[rol] = estado

        registro["ultima_actualizacion"] = _ahora_iso()
        LOGGER.info(
            "[CENTRALITA] Emergencia %s -> %s: %s",
            id_emergencia,
            rol,
            estado,
        )

        if _todos_terminales(estado_por_rol):
            LOGGER.info(
                "[CENTRALITA] Emergencia %s marcada como completada: %s",
                id_emergencia,
                estado_por_rol,
            )


def _todos_terminales(estado_por_rol: dict[str, str]) -> bool:
    """Indica si no quedan especialistas en estados transitorios."""
    estados_transitorios = {
        "pendiente",
        "request_enviado",
        "agree",
        "en_camino",
        "en_escena",
        "actuando",
        "esperando_dependencia",
    }
    return all(estado not in estados_transitorios for estado in estado_por_rol.values())


def _mapear_estado(performative: str, payload: dict[str, Any]) -> str:
    """Normaliza estado operacional segun performativa y contenido."""
    if performative == "agree":
        return "agree"
    if performative == "refuse":
        return "refuse"
    if performative == "failure":
        return "failure"

    estado_payload = payload.get("estado")
    if isinstance(estado_payload, str) and estado_payload:
        return estado_payload

    if performative == "inform-done":
        return "finalizado"
    return "inform"


def _extraer_rol_desde_jid(sender: Any) -> str:
    """Obtiene el rol a partir del usuario JID (antes del sufijo de grupo)."""
    if sender is None:
        return "desconocido"

    jid = str(sender).split("/")[0]
    usuario = jid.split("@", maxsplit=1)[0]
    return usuario.split("_", maxsplit=1)[0].lower()


def _normalizar_rol(agente_origen: Any, sender: Any) -> str:
    """Normaliza el rol recibido en payload, aceptando JID o rol simple."""
    if isinstance(agente_origen, str) and agente_origen:
        if "@" in agente_origen:
            return _extraer_rol_desde_jid(agente_origen)
        return agente_origen.split("_", maxsplit=1)[0].lower()
    return _extraer_rol_desde_jid(sender)


def _cargar_json(body: str | None) -> dict[str, Any]:
    """Parsea un body JSON y devuelve diccionario vacio en caso de error."""
    if not body:
        return {}
    try:
        data = json.loads(body)
    except json.JSONDecodeError:
        return {}
    return data if isinstance(data, dict) else {}


def _ahora_iso() -> str:
    """Devuelve timestamp UTC en formato ISO 8601."""
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def _generar_id_emergencia() -> str:
    """Genera un identificador estable para emergencias sin id previo."""
    anio = datetime.now(timezone.utc).year
    sufijo = uuid4().hex[:3].upper()
    return f"INC-{anio}-{sufijo}"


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
    return normalizado if normalizado in TIPOS_EMERGENCIA else "otro"


def _normalizar_prioridad(prioridad: Any) -> str:
    """Valida prioridad de la ontologia y aplica valor por defecto seguro."""
    if not isinstance(prioridad, str):
        return "media"

    normalizada = prioridad.strip().lower()
    if normalizada in {"baja", "media", "alta", "critica"}:
        return normalizada
    return "media"


def _prioridad_por_tipo(tipo_emergencia: str, prioridad_entrada: Any) -> str:
    """Ajusta prioridad segun el incidente y lo recibido en la alerta."""
    prioridad = _normalizar_prioridad(prioridad_entrada)

    if tipo_emergencia == "derrame_quimico":
        return "critica" if prioridad in {"media", "baja"} else prioridad
    if tipo_emergencia == "incendio":
        return "alta" if prioridad in {"media", "baja"} else prioridad
    if tipo_emergencia in {"inundacion", "derrumbe"}:
        return "alta" if prioridad == "baja" else prioridad
    if tipo_emergencia == "accidente_trafico":
        return prioridad
    return prioridad


def _descripcion_por_defecto(tipo_emergencia: str) -> str:
    """Genera descripcion minima cuando la alerta no la incluye."""
    return f"Incidente de tipo {tipo_emergencia} recibido en Centralita."


def _normalizar_ubicacion(ubicacion: Any) -> dict[str, Any]:
    """Garantiza estructura minima de ubicacion con direccion obligatoria."""
    if not isinstance(ubicacion, dict):
        return {"direccion": "ubicacion_no_disponible"}

    direccion = ubicacion.get("direccion")
    if not isinstance(direccion, str) or not direccion.strip():
        direccion = "ubicacion_no_disponible"

    normalizada: dict[str, Any] = {"direccion": direccion}
    coordenadas = ubicacion.get("coordenadas")
    if isinstance(coordenadas, dict):
        lat = coordenadas.get("latitud")
        lon = coordenadas.get("longitud")
        coord_limpias: dict[str, float] = {}
        if isinstance(lat, (int, float)) and not isinstance(lat, bool):
            coord_limpias["latitud"] = float(lat)
        if isinstance(lon, (int, float)) and not isinstance(lon, bool):
            coord_limpias["longitud"] = float(lon)
        if coord_limpias:
            normalizada["coordenadas"] = coord_limpias
    return normalizada


def _destinatarios_por_tipo(tipo_emergencia: str) -> list[str]:
    """Define despacho minimo recomendado por tipo de incidente."""
    if tipo_emergencia == "incendio":
        return ["bomberos", "policia", "sanitario"]
    if tipo_emergencia == "derrame_quimico":
        return ["bomberos", "policia", "municipal", "sanitario"]
    if tipo_emergencia == "accidente_trafico":
        return ["sanitario", "policia", "bomberos"]
    if tipo_emergencia == "inundacion":
        return ["bomberos", "municipal", "policia", "sanitario"]
    if tipo_emergencia == "derrumbe":
        return ["bomberos", "sanitario", "policia", "municipal"]
    return ["policia", "sanitario"]


def _resolver_destinatarios(tipo_emergencia: str, destinatarios_solicitados: Any) -> list[str]:
    """Combina destinatarios sugeridos por incidente con los solicitados en alerta."""
    sugeridos = _destinatarios_por_tipo(tipo_emergencia)

    if isinstance(destinatarios_solicitados, str):
        solicitados = [destinatarios_solicitados]
    elif isinstance(destinatarios_solicitados, list):
        solicitados = destinatarios_solicitados
    else:
        solicitados = []

    normalizados: list[str] = []
    for rol in solicitados:
        if not isinstance(rol, str):
            continue
        candidato = rol.strip().lower()
        if candidato in ROLES_ESPECIALISTAS and candidato not in normalizados:
            normalizados.append(candidato)

    if not normalizados:
        return sugeridos

    for rol in sugeridos:
        if rol not in normalizados:
            normalizados.append(rol)
    return normalizados
