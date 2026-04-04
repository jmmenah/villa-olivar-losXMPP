import json
from spade.message import Message
from pydantic import BaseModel
from ontologia.ontologia_emergencia import (
    AlertaEmergencia, InformeActuacion, SolicitudRecurso,
    RespuestaRecurso,  EvaluacionRiesgo, CierreEmergencia,
    AnuncioServicio, PeticionServicios, BajaServicio,
    Predicate, AgentAction
)

# Reglas semánticas FIPA
PERFORMATIVE_RULES = {
    "inform" : Predicate,
    "request": AgentAction,
    "agree": Predicate,
    "refuse": Predicate
}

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
            # Nuevas clases MUC
            "anuncio_servicio": AnuncioServicio,
            "peticion_servicios": PeticionServicios,
            "baja_servicio": BajaServicio
        }

    def validate_semantics(self, performative: str, content: BaseModel):
        """Valida que la performativa coincida con el tipo de contenido (FIPA)"""
        expected = PERFORMATIVE_RULES.get(performative)
        if expected and not isinstance(content,expected):
            raise ValueError(f"La performativa '{performative}' requiere {expected,__name__}.")


    def fill_content(self,msg: Message, content: BaseModel):
        """Serializa el modelo PyDantic al cuerpo del mensaje SPADE"""
        performative = msg.metadata.get("performative")
        if performative:
            self.validate_semantics(performative, content)

        msg.body = content.model_dump_json()
        msg.set_metadata("ontology", self.ontology_name)
        msg.set_metadata("language", "JSON")

    def extract_content(self,msg: Message)-> BaseModel:

        """Desarializa y valida el cuerpo del mensaje a un objeto PyDantic"""
        if msg.metadata.get("ontology") != self.ontology_name:
            raise ValueError("Ontología incorrecta en el mensaje.")

        data = json.loads(msg.body)
        tipo = data.get("tipo_mensaje")

        if tipo not in self._registry:
            raise ValueError(f"Tipo de mensaje `{tipo}` desconocido")

        return self._registry[tipo](**data)