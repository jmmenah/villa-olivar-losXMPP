"""
Agente Municipal — Villa Olivar (Nivel 1).

Autor(es): Javier Lara Gaitán (jlg00063@ujaen.es)
Grupo: LosXMPP
"""
import asyncio
import logging
from spade.agent import Agent
from spade.message import Message

from descubrimiento.muc import DescubridorMUC
from logica.logica_municipal import (
    decidir_restauracion_suministro,
    decidir_solicitud_corte_suministro,
)
from spade.behaviour import CyclicBehaviour, OneShotBehaviour, PeriodicBehaviour

from ontologia.ontologia_emergencia import AlertaEmergencia, EvaluacionRiesgo, SolicitudRecurso, RespuestaRecurso, \
    InformeActuacion, CierreEmergencia
from ontologia.ontology_manager import OntologyManager

logger = logging.getLogger(__name__)


class AgenteMunicipal(Agent):

    def __init__(self, jid, password, verify_security, auto_register):

        """
        Inicializa el agente municipal.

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
        self.suministro_cortado = False
        self.trabajo_finalizado = False

    def resetear_estado(self):
        """Reinicia los atributos para poder recibir otra emergencia"""
        self.hayAlerta = False
        self.alerta = None
        self.estado = None
        self.detalle_estado = None
        self.suministro_cortado = False
        self.trabajo_finalizado = False

    class EscucharAlertas(CyclicBehaviour):
        """Behaviour cíclico que escucha alertas entrantes."""

        async def run(self):
            """Espera y procesa una alerta entrante."""
            # Esperar alerta con timeout de 10 segundos
            if not self.agent.hayAlerta:
                alerta = await self.receive(timeout=10)

                if alerta:
                    alerta = self.agent.gestor_ontologia.extract_content(alerta)
                    if isinstance(alerta, AlertaEmergencia):
                        logger.info(f"[MUNICIPAL] Alerta recibida: {alerta.id_emergencia} ({alerta.tipo_emergencia}, {alerta.prioridad})")
                        self.agent.hayAlerta = True
                        self.agent.alerta = alerta
                        self.agent.estado="recibido"
                        self.agent.detalle_estado = "Alerta recibida"

                        self.agent.estado = "en_camino"
                        self.agent.detalle_estado = "En camino a la emergencia"

                        logger.info(f"[MUNICIPAL] En escena, esperando solicitudes")

                        self.agent.estado = "en_escena"
                        self.agent.detalle_estado = "Evaluando situación y coordinando"

                else:
                    logger.info("[MUNICIPAL] Esperando alertas...")

    class GestionarSolicitudes(CyclicBehaviour):
        """Behaviour cíclico que está a la escucha de solicitudes por parte
                de los bomberos y responde en consecuencia"""
        async def run(self):
            msg = await self.receive(timeout=5)
            if msg is not None:
                contenido = self.agent.gestor_ontologia.extract_content(msg)
                if self.agent.hayAlerta and isinstance(contenido, SolicitudRecurso):
                    proceder, nuevo_estado, nuevo_detalle, suministro_cortado = decidir_solicitud_corte_suministro(
                        contenido.accion_solicitada,
                        self.agent.suministro_cortado,
                    )
                    if proceder:
                        self.agent.estado = nuevo_estado
                        self.agent.detalle_estado = nuevo_detalle
                        self.agent.suministro_cortado = suministro_cortado

                        logger.info("[MUNICIPAL] Suministro cortado correctamente")

                        # Enviar respuesta a bomberos
                        respuesta = RespuestaRecurso(
                            id_emergencia=contenido.id_emergencia,
                            solicitante_original=str(self.agent.jid),
                            accion_solicitada=contenido.accion_solicitada,
                            aceptada=True,
                            motivo=None
                        )

                        msg_respuesta = Message(to=contenido.solicitante)
                        msg_respuesta.set_metadata("performative", "inform")
                        self.agent.gestor_ontologia.fill_content(msg_respuesta, respuesta)

                        await self.send(msg_respuesta)

                        logger.info(f"[MUNICIPAL] Informando sobre suministro cortado a Bomberos ({contenido.id_emergencia})")

                elif isinstance(contenido, RespuestaRecurso):

                    if contenido.accion_solicitada == "consulta_zona_segura":

                        debe_finalizar, estado_final, detalle_final = decidir_restauracion_suministro(
                            contenido.aceptada,
                            self.agent.suministro_cortado,
                            self.agent.trabajo_finalizado,
                        )
                        if debe_finalizar:
                            logger.info("[MUNICIPAL] Zona segura confirmada por Bomberos. Restaurando suministro.")

                            self.agent.estado = "finalizando"
                            self.agent.detalle_estado = "Restaurando suministro"

                            self.agent.estado = estado_final
                            self.agent.detalle_estado = detalle_final

                            self.agent.trabajo_finalizado = True

                            logger.info("[MUNICIPAL] Suministro restaurado. Intervención finalizada")

                # Si llega un cierre de emergencia desde centralita
                elif isinstance(contenido, CierreEmergencia):
                    logger.info(f"[MUNICIPAL] Emergencia {contenido.id_emergencia} finalizada. Reseteando estado interno.")
                    self.agent.resetear_estado()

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

                    logger.info(f"[MUNICIPAL] Enviando informe de estado a centralita (estado: {self.agent.estado})")
                else:
                    logger.warning("[MUNICIPAL] No se encontró la centralita")


    async def setup(self):
        logger.info(f"[{self.name}] Inicializando agente...")

        # 1. Construir dinámicamente el JID de la sala MUC.
        # Extraemos el servidor (ej: localhost o sinbad2.ujaen.es) de nuestro propio JID.
        servidor = str(self.jid).split('@')[1]
        sala_muc = f"emergencias@conference.{servidor}"

        # 2. Instanciar el descubridor
        self.descubridor = DescubridorMUC(self, sala_muc)

        # 3. Conectarse a la sala, publicar que somos "municipal" y pedir el resto de servicios

        conectado = await self.descubridor.iniciar("municipal")

        if conectado:
            logger.info(f"[{self.name}] Sistema de descubrimiento MUC iniciado correctamente.")
        else:
           logger.error(f"[{self.name}] Fallo al iniciar el descubrimiento MUC.")

        escuchar = self.EscucharAlertas()
        self.add_behaviour(escuchar)
        gestionar = self.GestionarSolicitudes()
        self.add_behaviour(gestionar)
        informe = self.InformarEstado(period=5)
        self.add_behaviour(informe)


    async def stop(self):
        """Se ejecuta cuando el agente se va a detener."""
        # Avisamos a la sala de que nos vamos para que nos borren de sus diccionarios
        if hasattr(self, 'descubridor') and self.is_alive():
            await self.descubridor.dar_baja_servicio()

        await super().stop()