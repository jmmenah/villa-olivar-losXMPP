"""
Agente Bomberos — Villa Olivar (Nivel 2).

Autor(es): Javier Lara Gaitán (jlg00063@ujaen.es)
Grupo: LosXMPP
"""

from spade.message import Message
from spade.template import Template

from agentes.base_agente_llm import AgenteVillaOlivarLLM
from herramientas.herramientas_bomberos import herramientas_bomberos
from descubrimiento.muc import DescubridorMUC
from spade.behaviour import CyclicBehaviour

from ontologia.ontology_manager import OntologyManager
import logging

from ontologia.ontology_manager import OntologyManager

logger = logging.getLogger(__name__)


class AgenteBomberos(AgenteVillaOlivarLLM):

    def __init__(self, jid, password, config_llm, verify_security, auto_register=True, *args, **kwargs):

        """
        Inicializa el agente bomberos.

        Args:
            jid: Identificador Jabber (JID) del agente.
            password: Contraseña del agente.
            config_llm: Diccionario con configuración del LLM (modelo, url).
                        La clase base lo usa para arrancar Ollama y cargar
                        prompts/bomberos.txt como system prompt.
            verify_security: Verificación TLS del servidor XMPP.
            auto_register: Registro automático de cuenta XMPP al conectar.

        """
        super().__init__(jid, password, rol="bomberos", config_llm=config_llm, verify_security=verify_security, *args,
                         **kwargs)
        self.gestor_ontologia = OntologyManager("emergencias-villa-olivar")
        self.auto_register = auto_register
        self.descubridor= None
        self.gestor_ontologia = OntologyManager("emergencias-villa-olivar")

    class ComportamientoAtencionEmergencias(CyclicBehaviour):

        """
        Behaviour que escucha mensajes FIPA-ACL entrantes (performativa request o inform),
        pasa el contenido al LLM mediante llm_chat() y envía la respuesta
        generada de vuelta al remitente. El LLM decide qué
        FunctionTool invocar basándose en el prompt de sistema y el mensaje.

        """

        async def run(self):

            msg = await self.receive(timeout=10)

            if msg:

                logger.info(f"[BOMBEROS] Mensaje recibido de {msg.sender}")

                respuesta_llm = await self.agent.llm_chat(msg.body)

                if respuesta_llm:

                    logger.info(f"[BOMBEROS] Respuesta LLM: {respuesta_llm}")

                    respuesta = Message(to=str(msg.sender))
                    respuesta.set_metadata("performative", "inform")
                    respuesta.body = respuesta_llm

                    await self.send(respuesta)

                else:

                    logger.warning("[BOMBEROS] Respuesta LLM vacía.")


    async def setup(self):
        """
        Inicializa el agente: clase base, descubrimiento MUC,
        herramientas ADK y behaviours de escucha.

        """

        logger.info(f"[{self.name}] Inicializando agente Bomberos LLM...")

        await super().setup()

        servidor = str(self.jid).split('@')[1]
        sala_muc = f"emergencias@conference.{servidor}"

        self.descubridor = DescubridorMUC(self, sala_muc)

        conectado = await self.descubridor.iniciar("bomberos")

        if conectado:
            logger.info(f"[{self.name}] Sistema de descubrimiento MUC iniciado correctamente.")
        else:
            logger.error(f"[{self.name}] Fallo al iniciar el descubrimiento MUC.")

        herramientas_adaptadas = [
            self.adaptar_herramienta_adk(h) for h in herramientas_bomberos
        ]

        self.tools = herramientas_adaptadas

        logger.info(f"[BOMBEROS] Herramientas registradas: {len(self.tools)}")

        plantilla_request = Template()
        plantilla_request.set_metadata("performative", "request")
        self.add_behaviour(self.ComportamientoAtencionEmergencias(), plantilla_request)

        plantilla_inform = Template()
        plantilla_inform.set_metadata("performative", "inform")
        self.add_behaviour(self.ComportamientoAtencionEmergencias(), plantilla_inform)


    async def stop(self):
        """Se ejecuta cuando el agente se va a detener."""
        if hasattr(self, 'descubridor') and self.is_alive():
            await self.descubridor.dar_baja_servicio()

        await super().stop()