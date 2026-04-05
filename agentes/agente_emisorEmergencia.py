"""
Agente EmisorEmergencia — Villa Olivar (Nivel 1).

Autor(es): Javier Lara Gaitán (jlg00063@ujaen.es)
Grupo: LosXMPP
"""
import spade
from spade.behaviour import OneShotBehaviour
from spade.message import Message
import logging

from ontologia.ontology_manager import OntologyManager

logger = logging.getLogger(__name__)

class EmisorEmergencia(spade.agent.Agent):
    def __init__(self, jid, password, jid_centralita, alerta_a_enviar):
        super().__init__(jid, password)
        self.jid_centralita = jid_centralita
        self.gestor_ontologia = OntologyManager()
        self.alerta_a_enviar = alerta_a_enviar

    class EnviarAlerta(OneShotBehaviour):
        async def run(self):
            logger.info(f"[EMISOR] Preparando envío para {self.agent.jid_centralita}...")

            try:
                msg = Message(to=str(self.agent.jid_centralita))
                msg.set_metadata("performative", "request")
                self.agent.gestor_ontologia.fill_content(msg, self.agent.alerta_a_enviar)

                await self.send(msg)
                logger.info(f"[EMISOR] Alerta '{self.agent.alerta_a_enviar.id_emergencia}' enviada correctamente.")

            except Exception as e:
                logger.error(f"[EMISOR] Error al enviar la alerta: {e}")

    async def setup(self):
        logger.info(f"[EMISOR] Agente emisor arrancando...")
        self.add_behaviour(self.EnviarAlerta())

    async def stop(self):
        """Se ejecuta cuando el agente se va a detener."""
        await super().stop()