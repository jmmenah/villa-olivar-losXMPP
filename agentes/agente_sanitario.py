"""
Agente Sanitario — Villa Olivar (Nivel 1).

Autor(es): Javier Lara Gaitán (jlg00063@ujaen.es)
Grupo: LosXMPP
"""
import asyncio
import logging
from spade.agent import Agent
from spade.message import Message

from descubrimiento.muc import DescubridorMUC
from logica.logica_sanitario import (
    decidir_actuacion_sanitaria,
    es_zona_segura_confirmada,
    mapear_urgencia_desde_prioridad,
)
from spade.behaviour import CyclicBehaviour, OneShotBehaviour, PeriodicBehaviour

from ontologia.ontologia_emergencia import AlertaEmergencia, EvaluacionRiesgo, SolicitudRecurso, RespuestaRecurso, \
    InformeActuacion, CierreEmergencia
from ontologia.ontology_manager import OntologyManager

logger = logging.getLogger(__name__)


class AgenteSanitario(Agent):

    def __init__(self, jid, password, verify_security, auto_register=True):

        """
        Inicializa el agente sanitario.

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
        self.estado = None
        self.detalle_estado = None
        self.zona_segura = False
        self.atencion_realizada = False

    def resetear_estado(self):
        """Reinicia los atributos para poder recibir otra emergencia"""
        self.hayAlerta = False
        self.alerta = None
        self.estado = None
        self.detalle_estado = None
        self.zona_segura = False
        self.atencion_realizada = False

    class EscucharAlertas(CyclicBehaviour):
        """Behaviour cíclico que escucha alertas entrantes."""

        async def run(self):
            """Espera y procesa una alerta entrante."""
            if not self.agent.hayAlerta:
                # Esperar alerta con timeout de 10 segundos
                alerta = await self.receive(timeout=10)

                if alerta:
                    alerta = self.agent.gestor_ontologia.extract_content(alerta)
                    if isinstance(alerta, AlertaEmergencia):
                        logger.info(f"[SANITARIO] Alerta recibida: {alerta.id_emergencia} ({alerta.tipo_emergencia}, {alerta.prioridad})")
                        self.agent.hayAlerta = True
                        self.agent.alerta = alerta
                        self.agent.estado="recibido"
                        self.agent.detalle_estado = "Alerta recibida"

                        self.agent.estado = "en_camino"
                        self.agent.detalle_estado = "En camino a la emergencia"

                        logger.info(f"[SANITARIO] En escena, esperando a que la zona sea segura")

                        self.agent.estado = "en_escena"
                        self.agent.detalle_estado = "Evaluando situación y coordinando"
                else:
                    logger.info("[SANITARIO] Esperando alertas...")

    class SolicitarZonaSegura(PeriodicBehaviour):
        """Behaviour periódico que envía mensajes a Bomberos para conocer
        si la zona es segura para asi poder intervenir"""
        async def run(self):

            if self.agent.hayAlerta and not self.agent.zona_segura:
                bomberos_jid = self.agent.descubridor.buscar_servicio("bomberos")

                if bomberos_jid:
                    urgencia_mapeada = mapear_urgencia_desde_prioridad(self.agent.alerta.prioridad)

                    solicitud = SolicitudRecurso(
                        id_emergencia=self.agent.alerta.id_emergencia,
                        solicitante=str(self.agent.jid),
                        destinatario=bomberos_jid[0],
                        accion_solicitada="consulta_zona_segura",
                        urgencia=urgencia_mapeada
                    )

                    msg = Message(to=bomberos_jid[0])
                    msg.set_metadata("performative", "request")
                    self.agent.gestor_ontologia.fill_content(msg, solicitud)
                    await self.send(msg)
                    logger.info(f"[SANITARIO] Solicitud de zona segura enviada a {bomberos_jid[0]} para alerta {self.agent.alerta.id_emergencia}")
                else:
                    logger.info(f"[SANITARIO] No se encontraron los bomberos")


    class EscucharRespuestas(CyclicBehaviour):
        """Behaviour cíclico que está a la escucha de mensajes para conocer
                si la zona es segura para asi poder intervenir"""
        async def run(self):
            msg = await self.receive(timeout=4)
            if msg is not None:
                contenido = self.agent.gestor_ontologia.extract_content(msg)
                if isinstance(contenido, RespuestaRecurso):
                    if contenido.accion_solicitada == "consulta_zona_segura":
                        if es_zona_segura_confirmada(contenido.aceptada):
                            self.agent.zona_segura = True
                            logger.info(f"[SANITARIO] Zona segura confirmada por Bomberos para alerta {contenido.id_emergencia}.")
                        else:
                            logger.info(f"[SANITARIO] Zona no segura todavía para alerta {contenido.id_emergencia}.")

                # Si llega un cierre de emergencia desde centralita
                elif isinstance(contenido, CierreEmergencia):
                    logger.info(f"[SANITARIO] Emergencia {contenido.id_emergencia} finalizada. Reseteando estado interno.")
                    self.agent.resetear_estado()

    class ActuarSanitario(CyclicBehaviour):
        """Behaviour que ejecuta la atención sanitaria
        una vez que la zona es segura."""
        async def run(self):
            if self.agent.hayAlerta:
                debe_actuar, estado_final, detalle_final = decidir_actuacion_sanitaria(
                    self.agent.zona_segura,
                    self.agent.atencion_realizada,
                )
                if debe_actuar:
                    self.agent.estado = "actuando"
                    self.agent.detalle_estado = "Atendiendo heridos"

                    logger.info("[SANITARIO] Atendiendo heridos...")

                    self.agent.estado = estado_final
                    self.agent.detalle_estado = detalle_final

                    self.agent.atencion_realizada = True

                    logger.info("[SANITARIO] Atención finalizada")


    class InformarEstado(PeriodicBehaviour):
        """Behaviour periódico que informa a la centralita del estado del agente en ese momento cada cierto tiempo."""
        async def run(self):
            if self.agent.hayAlerta:
                centralita_jid = self.agent.descubridor.buscar_servicio("centralita")
                if centralita_jid:

                    informe = InformeActuacion(
                        id_emergencia=self.agent.alerta.id_emergencia,
                        agente_origen=str(self.agent.jid),
                        estado=self.agent.estado,
                        detalle=self.agent.detalle_estado
                    )

                    msg = Message(to=centralita_jid[0])
                    msg.set_metadata("performative", "inform")
                    self.agent.gestor_ontologia.fill_content(msg, informe)
                    await self.send(msg)

                    logger.info(f"[SANITARIO] Enviando informe de estado a centralita (estado: {self.agent.estado})")
                else:
                    logger.warning("[SANITARIO] No se encontró la centralita")



    async def setup(self):
        logger.info(f"[{self.name}] Inicializando agente...")

        # 1. Construir dinámicamente el JID de la sala MUC.
        # Extraemos el servidor (ej: localhost o sinbad2.ujaen.es) de nuestro propio JID.
        servidor = str(self.jid).split('@')[1]
        sala_muc = f"emergencias@conference.{servidor}"

        # 2. Instanciar el descubridor
        self.descubridor = DescubridorMUC(self, sala_muc)

        # 3. Conectarse a la sala, publicar que somos "sanitario" y pedir el resto de servicios
        conectado = await self.descubridor.iniciar("sanitario")

        if conectado:
           logger.info(f"[{self.name}] Sistema de descubrimiento MUC iniciado correctamente.")
        else:
           logger.error(f"[{self.name}] Fallo al iniciar el descubrimiento MUC.")

        escuchar = self.EscucharAlertas()
        self.add_behaviour(escuchar)
        solicitar = self.SolicitarZonaSegura(period=2)
        self.add_behaviour(solicitar)
        escucharRespuestas = self.EscucharRespuestas()
        self.add_behaviour(escucharRespuestas)
        actuar = self.ActuarSanitario()
        self.add_behaviour(actuar)
        informe = self.InformarEstado(period=5)
        self.add_behaviour(informe)


    async def stop(self):
        """Se ejecuta cuando el agente se va a detener."""
        # Avisamos a la sala de que nos vamos para que nos borren de sus diccionarios
        if hasattr(self, 'descubridor') and self.is_alive():
            await self.descubridor.dar_baja_servicio()

        await super().stop()