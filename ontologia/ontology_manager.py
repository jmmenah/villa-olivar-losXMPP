import json
import logging
from spade.message import Message
from pydantic import BaseModel
from ontologia.ontologia_emergencia import (
    AlertaEmergencia, InformeActuacion, SolicitudRecurso,
    RespuestaRecurso,  EvaluacionRiesgo, CierreEmergencia,
    Predicate, AgentAction, AnuncioServicio, PeticionServicios, BajaServicio
)

# Reglas semánticas FIPA
PERFORMATIVE_RULES = {
    "inform" : Predicate,
    "request": AgentAction,
    "agree": Predicate,
    "refuse": Predicate,
    "inform-done": Predicate,
    "failure": Predicate,
}

logger = logging.getLogger(__name__)

class OntologyManager:
    """Gestor de la ontología de emergencias SPADE"""

    def __init__(self,ontology_name: str="emergencias-villa-olivar"):
        self.ontology_name = ontology_name
        # Diccionario para poder asignar el tipo_mensaje a la clase de PyDantic correspondiente
        self._registry = {
            "alerta_emergencia" : AlertaEmergencia,
            "informe_actuacion" : InformeActuacion,
            "solicitud_recurso" : SolicitudRecurso,
            "respuesta_recurso" : RespuestaRecurso,
            "evaluacion_riesgo" : EvaluacionRiesgo,
            "cierre_emergencia" : CierreEmergencia,
            "anuncio_servicio": AnuncioServicio,
            "peticion_servicios": PeticionServicios,
            "baja_servicio": BajaServicio,
        }

    def validate_semantics(self, performative: str, content: BaseModel):
        """Valida que la performativa coincida con el tipo de contenido (FIPA)"""
        expected = PERFORMATIVE_RULES.get(performative)
        if expected and not isinstance(content,expected):
            raise ValueError(f"La performativa '{performative}' requiere {expected.__name__}.")


    def fill_content(self,msg: Message, content: BaseModel):
        """Serializa el modelo PyDantic al cuerpo del mensaje SPADE"""
        performative = msg.metadata.get("performative")
        if performative:
            self.validate_semantics(performative, content)

        # Correlación de mensajes de una misma emergencia (Hito 3)
        if hasattr(content, "id_emergencia") and not msg.metadata.get("conversation-id"):
            id_emergencia = getattr(content, "id_emergencia", None)
            if id_emergencia:
                msg.set_metadata("conversation-id", str(id_emergencia))

        msg.body = content.model_dump_json()
        msg.set_metadata("ontology", self.ontology_name)
        msg.set_metadata("language", "JSON")

    def extract_content(self, msg: Message) -> BaseModel | None:

        """Deserializa el cuerpo del mensaje a un modelo PyDantic, si es compatible.

        Devuelve ``None`` cuando el mensaje no pertenece a esta ontología o no es válido,
        para evitar que los behaviours se detengan por tráfico no relevante.
        """
        metadata_ontology = msg.metadata.get("ontology")
        if metadata_ontology and metadata_ontology != self.ontology_name:
            logger.debug(
                "Mensaje ignorado por ontología distinta: %s", metadata_ontology
            )
            return None

        if not msg.body:
            return None

        try:
            data = json.loads(msg.body)
        except json.JSONDecodeError:
            logger.debug("Mensaje ignorado: cuerpo no JSON.")
            return None

        tipo = data.get("tipo_mensaje")
        model_cls = self._registry.get(tipo)
        if model_cls is None:
            logger.debug("Mensaje ignorado: tipo '%s' no registrado.", tipo)
            return None

        try:
            return model_cls(**data)
        except Exception as error:
            logger.warning("Mensaje descartado por validación ontológica: %s", error)
            return None