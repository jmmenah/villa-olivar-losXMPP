"""
Agente  Centralita — Villa Olivar (Nivel 1).

Autor(es): Javier Lara Gaitán (jlg00063@ujaen.es), Juan Manuel Mena Hernández (jmmh0005@red.ujaen.es)
Grupo: LosXMPP
"""

import logging
from spade.agent import Agent
from spade.message import Message
import asyncio

from descubrimiento.muc import DescubridorMUC
from spade.behaviour import CyclicBehaviour, OneShotBehaviour, PeriodicBehaviour

from ontologia.ontologia_emergencia import AlertaEmergencia, EvaluacionRiesgo, SolicitudRecurso, RespuestaRecurso, \
    InformeActuacion, CierreEmergencia
from ontologia.ontology_manager import OntologyManager

logger = logging.getLogger(__name__)


class AgenteCentralita(Agent):

    def __init__(self, jid, password, verify_security, auto_register=True):

        """
        Inicializa el agente centralita.

        Args:
            jid: Identificador Jabber (JID) del agente.
            password: Contraseña del agente.
        """
        super().__init__(jid, password, verify_security=verify_security)
        self.auto_register = auto_register
        self.descubridor= None
        self.gestor_ontologia = OntologyManager("emergencias-villa-olivar")
        self.hayAlerta = False
        self.alerta = None
        self.estados_agentes = {}

    def resetear_estado(self):
        """Reinicia los atributos para poder recibir otra emergencia"""
        self.hayAlerta = False
        self.alerta = None
        self.estados_agentes = {}

    class EscucharAlertasExternas(CyclicBehaviour):
        """Behaviour cíclico que escucha alertas entrantes."""

        async def run(self):
            """Espera y procesa una alerta entrante."""
            if not self.agent.hayAlerta:
                # Esperar alerta con timeout de 10 segundos
                msg = await self.receive(timeout=10)

                if msg:
                    contenido = self.agent.gestor_ontologia.extract_content(msg)

                    if isinstance(contenido, AlertaEmergencia):
                        self.agent.alerta = contenido
                        self.agent.hayAlerta = True

                        logger.info(f"[CENTRALITA] Alerta recibida: {contenido.id_emergencia}")

                        # Lanzar envío a agentes
                        bomberos_jid = self.agent.descubridor.buscar_servicio("bomberos")
                        policia_jid = self.agent.descubridor.buscar_servicio("policia")
                        sanitario_jid = self.agent.descubridor.buscar_servicio("sanitario")
                        municipal_jid = self.agent.descubridor.buscar_servicio("municipal")

                        agentes = [bomberos_jid, policia_jid, sanitario_jid, municipal_jid]

                        for ag in agentes:
                            if ag:
                                msg = Message(to=ag[0])
                                msg.set_metadata("performative", "request")
                                self.agent.gestor_ontologia.fill_content(msg, self.agent.alerta)
                                await self.send(msg)
                                logger.info(f"[CENTRALITA] Alerta distribuida al agente {ag[0]}")

                else:
                    logger.info("[CENTRALITA] Esperando alertas...")



    class RecibirInformes(CyclicBehaviour):

        async def run(self):
            msg = await self.receive(timeout=5)

            if msg:
                contenido = self.agent.gestor_ontologia.extract_content(msg)

                if isinstance(contenido, InformeActuacion):
                    agente = str(contenido.agente_origen)

                    self.agent.estados_agentes[agente] = contenido.estado

                    logger.info(f"[CENTRALITA] Informe recibido de {agente}: {contenido.estado}")

    class CerrarEmergencia(PeriodicBehaviour):
            async def run(self):

              if self.agent.hayAlerta and self.agent.estados_agentes:

                # Comprobar si todos están finalizados
                todos_finalizados = True

                for estado in self.agent.estados_agentes.values():
                    if estado != "finalizado":
                        todos_finalizados = False
                        break

                if todos_finalizados:

                    logger.info(f"[CENTRALITA] Emergencia {self.agent.alerta.id_emergencia} finalizada")

                    cierre = CierreEmergencia(
                        id_emergencia=self.agent.alerta.id_emergencia,
                        motivo_cierre="Todos los agentes han finalizado. La emergencia finalizó"
                    )

                    # Enviar cierre a todos
                    bomberos_jid = self.agent.descubridor.buscar_servicio("bomberos")
                    policia_jid = self.agent.descubridor.buscar_servicio("policia")
                    sanitario_jid = self.agent.descubridor.buscar_servicio("sanitario")
                    municipal_jid = self.agent.descubridor.buscar_servicio("municipal")

                    agentes = [bomberos_jid, policia_jid, sanitario_jid, municipal_jid]

                    for ag in agentes:
                        if ag:
                            msg = Message(to=ag[0])
                            msg.set_metadata("performative", "inform")
                            self.agent.gestor_ontologia.fill_content(msg, cierre)

                            await self.send(msg)

                    self.agent.resetear_estado()

    async def setup(self):
        logger.info(f"[{self.name}] Inicializando agente...")

        # 1. Construir dinámicamente el JID de la sala MUC.
        # Extraemos el servidor (ej: localhost o sinbad2.ujaen.es) de nuestro propio JID.
        servidor = str(self.jid).split('@')[1]
        sala_muc = f"emergencias@conference.{servidor}"

        # 2. Instanciar el descubridor
        self.descubridor = DescubridorMUC(self, sala_muc)

        # 3. Conectarse a la sala, publicar que somos "centralita" y pedir el resto de servicios
        conectado = await self.descubridor.iniciar("centralita")

        if conectado:
           logger.info(f"[{self.name}] Sistema de descubrimiento MUC iniciado correctamente.")
        else:
           logger.error(f"[{self.name}] Fallo al iniciar el descubrimiento MUC.")

        escuchar = self.EscucharAlertasExternas()
        self.add_behaviour(escuchar)
        cerrar = self.CerrarEmergencia(period=5)
        self.add_behaviour(cerrar)
        recibirInforme = self.RecibirInformes()
        self.add_behaviour(recibirInforme)


    async def stop(self):
        """Se ejecuta cuando el agente se va a detener."""
        # Avisamos a la sala de que nos vamos para que nos borren de sus diccionarios
        if hasattr(self, 'descubridor') and self.is_alive():
            await self.descubridor.dar_baja_servicio()

        await super().stop()