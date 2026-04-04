from pydantic import BaseModel, Field
from typing import Literal, Optional, Dict, Any
from enum import Enum
from datetime import datetime

# Clases base FIPA
class Concept(BaseModel):
    """Entidad sobre la que razonan los agentes"""
    class Config:
        extra = "forbid"

class AgentAction(BaseModel):
    """Acción ejecutable por un agente ( performativas como propose o request"""
    pass

class Predicate(BaseModel):
    """Proposiciones que pueden ser verdaderas o falsas, usando la preposición inform"""
    pass

#  Ontología

class Ubicacion(Concept):
    direccion: str
    coordenadas: Optional[Dict[str,float]] = None

# --- Mensajes de la ontología

class AlertaEmergencia(AgentAction):
    tipo_mensaje: Literal["alerta_emergencia"] = "alerta_emergencia"
    id_emergencia: str
    tipo_emergencia: Literal["incendio", "derrame_quimico", "accidente_trafico", "inundacion", "derrumbe", "otro"]
    ubicacion: Ubicacion
    prioridad: Literal["baja", "media", "alta", "critica"]
    descripcion: str
    marca_temporal: str = Field(default_factory=lambda: datetime.utcnow().isoformat())


class InformeActuacion(Predicate):
    tipo_mensaje: Literal["informe_actuacion"] = "informe_actuacion"
    id_emergencia: str
    agente_origen: str
    estado:Literal["recibido", "en_camino", "en_escena", "actuando", "finalizado", "requiere_apoyo"]
    detalle: str
    recursos_desplegados: Optional[int] = 0
    marca_temporal: str = Field(default_factory=lambda: datetime.utcnow().isoformat())


class SolicitudRecurso(AgentAction):
    tipo_mensaje: Literal["solicitud_recurso"] = "solicitud_recurso"
    id_emergencia: str
    solicitante: str
    destinatario: str
    accion_solicitada: str
    parametros: Optional[Dict[str, Any]] = None
    urgencia: Literal["normal", "urgente", "inmediata"]
    marca_temporal: str = Field(default_factory=lambda: datetime.utcnow().isoformat())


class RespuestaRecurso(Predicate):
    tipo_mensaje: Literal["respuesta_recurso"] = "respuesta_recurso"
    id_emergencia: str
    solicitante_original: str
    accion_solicitada: str
    aceptada: bool
    motivo: Optional[str] = None
    tiempo_estimado_minutos: Optional[int] = None
    marca_temporal: str = Field(default_factory=lambda: datetime.utcnow().isoformat())


class EvaluacionRiesgo(Predicate):
    tipo_mensaje: Literal["evaluacion_riesgo"] = "evaluacion_riesgo"
    id_emergencia: str
    zona_segura: bool
    nivel_riesgo: str
    marca_temporal: str = Field(default_factory=lambda: datetime.utcnow().isoformat())

class CierreEmergencia(Predicate):
    tipo_mensaje: Literal["cierre_emergencia"] = "cierre_emergencia"
    id_emergencia: str
    motivo_cierre: str
    marca_temporal: str = Field(default_factory=lambda: datetime.utcnow().isoformat())


class AnuncioServicio(Predicate):
    """Mensaje para anunciar que un servicio está disponible en la sala."""
    tipo_mensaje: Literal["anuncio_servicio"] = "anuncio_servicio"
    servicio: str
    jid_agente: str
    marca_temporal: str = Field(default_factory=lambda: datetime.utcnow().isoformat())

class PeticionServicios(AgentAction):
    """Petición para que todos los ocupantes de la sala envíen su anuncio."""
    tipo_mensaje: Literal["peticion_servicios"] = "peticion_servicios"
    marca_temporal: str = Field(default_factory=lambda: datetime.utcnow().isoformat())

class BajaServicio(Predicate):
    """Aviso de que un agente se desconecta y deja de ofrecer su servicio."""
    tipo_mensaje: Literal["baja_servicio"] = "baja_servicio"
    servicio: str
    jid_agente: str
    marca_temporal: str = Field(default_factory=lambda: datetime.utcnow().isoformat())