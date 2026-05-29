"""
Agente Policia - Villa Olivar (Nivel 2).

Autor(es): Juan Manuel Mena Hernández (jmmh0005@red.ujaen.es)
Grupo: LosXMPP
"""
import logging

from spade.message import Message
from spade.behaviour import CyclicBehaviour
from spade.template import Template

from descubrimiento.muc import DescubridorMUC
from agentes.base_agente_llm import AgenteVillaOlivarLLM
from herramientas.herramientas_policia import herramientas_policia
from ontologia.ontology_manager import OntologyManager

logger = logging.getLogger(__name__)


class AgentePolicia(AgenteVillaOlivarLLM):

    def __init__(self, jid, password, config_llm, verify_security, auto_register=True, *args, **kwargs):
        super().__init__(
            jid,
            password,
            rol="policia",
            config_llm=config_llm,
            verify_security=verify_security,
            *args,
            **kwargs
        )
        self.gestor_ontologia = OntologyManager("emergencias-villa-olivar")
        self.auto_register = auto_register
        self.descubridor = None
        self.gestor_ontologia = OntologyManager("emergencias-villa-olivar")

    class AtenderMensajes(CyclicBehaviour):
        """Behaviour ciclico que delega el procesamiento en el LLM."""

        async def run(self):
            msg = await self.receive(timeout=10)
            if msg:
                respuesta_llm = await self.agent.llm_chat(msg.body)
                if not respuesta_llm:
                    logger.warning("[POLICIA] Respuesta LLM vacia.")
                    return

                respuesta = Message(to=str(msg.sender))
                respuesta.set_metadata("performative", "inform")
                respuesta.body = respuesta_llm
                await self.send(respuesta)

    async def setup(self):
        logger.info(f"[{self.name}] Inicializando agente LLM...")
        await super().setup()

        # Construir dinamicamente el JID de la sala MUC.
        servidor = str(self.jid).split("@")[1]
        sala_muc = f"emergencias@conference.{servidor}"

        self.descubridor = DescubridorMUC(self, sala_muc)

        conectado = await self.descubridor.iniciar("policia")

        if conectado:
            logger.info(f"[{self.name}] Sistema de descubrimiento MUC iniciado correctamente.")
        else:
            logger.error(f"[{self.name}] Fallo al iniciar el descubrimiento MUC.")

        herramientas_adaptadas = [
            self.adaptar_herramienta_adk(h) for h in herramientas_policia
        ]
        self.tools = herramientas_adaptadas

        plantilla_request = Template()
        plantilla_request.set_metadata("performative", "request")
        self.add_behaviour(self.AtenderMensajes(), plantilla_request)

        plantilla_inform = Template()
        plantilla_inform.set_metadata("performative", "inform")
        self.add_behaviour(self.AtenderMensajes(), plantilla_inform)

    async def stop(self):
        """Se ejecuta cuando el agente se va a detener."""
        if hasattr(self, "descubridor") and self.is_alive():
            await self.descubridor.dar_baja_servicio()

        await super().stop()