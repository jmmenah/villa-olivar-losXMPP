"""
Agente Bomberos — Villa Olivar (Nivel 1).

Autor(es): Javier Lara Gaitán (jlg00063@ujaen.es)
Grupo: LosXMPP
"""
import asyncio
import logging
from spade.agent import Agent
from spade.message import Message

from descubrimiento.muc import DescubridorMUC
from spade.behaviour import CyclicBehaviour, OneShotBehaviour, PeriodicBehaviour

from ontologia.ontologia_emergencia import AlertaEmergencia, EvaluacionRiesgo, SolicitudRecurso, RespuestaRecurso, \
    InformeActuacion, CierreEmergencia
from ontologia.ontology_manager import OntologyManager

logger = logging.getLogger(__name__)


class AgenteBomberos(Agent):

    def __init__(self, jid, password, verify_security, auto_register=True):

        """
        Inicializa el agente bomberos.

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
        self.evaluacion = None
        self.estado = None
        self.detalle_estado = None
        self.coordinacion_enviada = False
        self.perimetro_solicitado = False
        self.corte_suministros_solicitado = False
        self.zona_segura_informada = False
        self.solicitudes_enviadas = False
        self.perimetro_confirmado = False
        self.suministro_cortado = False

    def resetear_estado(self):
        """Reinicia los atributos para poder recibir otra emergencia"""
        self.hayAlerta = False
        self.alerta = None
        self.evaluacion = None
        self.estado = None
        self.detalle_estado = None
        self.coordinacion_enviada = False
        self.perimetro_solicitado = False
        self.corte_suministros_solicitado = False
        self.zona_segura_informada = False
        self.solicitudes_enviadas = False
        self.perimetro_confirmado = False
        self.suministro_cortado = False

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
                        logger.info(f"[BOMBEROS] Alerta recibida: {alerta.id_emergencia} ({alerta.tipo_emergencia}, {alerta.prioridad})")
                        self.agent.hayAlerta = True
                        self.agent.alerta = alerta
                        self.agent.estado="recibido"
                        self.agent.detalle_estado = "Alerta recibida"

                else:
                    logger.info("[BOMBEROS] Esperando alertas...")

    class EvaluarRiesgo(CyclicBehaviour):
        """Behaviour que evalúa la alerta entrante y lo notifica a la centralita."""

        async def run(self):
            if self.agent.hayAlerta and self.agent.evaluacion is None:

                self.agent.estado = "en_camino"
                self.agent.detalle_estado = "En camino a la emergencia"

                logger.info(f"[BOMBEROS] Evaluando riesgo: alerta {self.agent.alerta.id_emergencia}")

                self.agent.estado = "en_escena"
                self.agent.detalle_estado = "Evaluando situación y coordinando"

                if self.agent.alerta.tipo_emergencia == "incendio":
                    zona_segura = False
                    if self.agent.alerta.prioridad == "critica":
                        nivel_riesgo = "critico"
                    else:
                        nivel_riesgo = "alto"

                elif self.agent.alerta.tipo_emergencia == "derrame_quimico":
                    zona_segura = False
                    nivel_riesgo = self.agent.alerta.prioridad

                elif self.agent.alerta.tipo_emergencia == "accidente_trafico":
                    zona_segura = True
                    if self.agent.alerta.prioridad == "critica":
                        nivel_riesgo = "critico"
                    else:
                        nivel_riesgo = "alto"

                elif self.agent.alerta.tipo_emergencia == "inundacion":
                    zona_segura = False
                    if self.agent.alerta.prioridad == "critica":
                        nivel_riesgo = "critico"
                    else:
                        nivel_riesgo = "alto"

                else:
                    zona_segura = False
                    nivel_riesgo = self.agent.alerta.prioridad

                #Notificar a la centralita acerca de la evaluación
                evaluacion = EvaluacionRiesgo(id_emergencia=self.agent.alerta.id_emergencia,zona_segura=zona_segura,nivel_riesgo=nivel_riesgo)
                jid_centralita = self.agent.descubridor.buscar_servicio("centralita")

                if jid_centralita:
                    msg = Message(to=jid_centralita[0])
                    msg.set_metadata("performative", "inform")

                    self.agent.gestor_ontologia.fill_content(msg, evaluacion)

                    await self.send(msg)

                    logger.info(f"[BOMBEROS] Evaluación enviada a centralita")

                else:
                    logger.warning("[BOMBEROS] No hay centralita disponible")

                self.agent.evaluacion = evaluacion

    class CoordinarConOtrosAgentes(CyclicBehaviour):
        """Behaviour cíclico que solicita recursos y responde solicitudes de otros agentes."""

        async def run(self):
            if self.agent.hayAlerta and self.agent.evaluacion is not None:

                alerta = self.agent.alerta
                logger.info(f"[BOMBEROS] Coordinando con otros agentes para alerta {alerta.id_emergencia}")

                # Buscar agentes
                policia_jid = self.agent.descubridor.buscar_servicio("policia")
                municipal_jid = self.agent.descubridor.buscar_servicio("municipal")

                if not self.agent.solicitudes_enviadas:

                    # Determinar urgencia
                    if self.agent.evaluacion.nivel_riesgo == "critico":
                        urgencia_determinada = "inmediata"
                    elif self.agent.evaluacion.nivel_riesgo == "alto":
                        urgencia_determinada = "urgente"
                    else:
                        urgencia_determinada = "normal"

                    # Solicitud a Policía: establecer perímetro
                    if policia_jid:
                        if self.agent.evaluacion.nivel_riesgo == "alto" or self.agent.evaluacion.nivel_riesgo == "critico":
                            radio_perimetro = 500
                        else:
                            radio_perimetro = 200

                        solicitud_policia = SolicitudRecurso(
                            id_emergencia=alerta.id_emergencia,
                            solicitante=str(self.agent.jid),
                            destinatario=policia_jid[0],
                            accion_solicitada="establecer_perimetro",
                            parametros={
                                "radio_m": radio_perimetro,
                                "ubicacion": alerta.ubicacion.dict()
                            },
                            urgencia=urgencia_determinada
                        )

                        msg_policia = Message(to=policia_jid[0])
                        msg_policia.set_metadata("performative", "request")
                        self.agent.gestor_ontologia.fill_content(msg_policia, solicitud_policia)
                        await self.send(msg_policia)
                        logger.info(
                            f"[BOMBEROS] Solicitud enviada a Policía - establecer perímetro para alerta {alerta.id_emergencia}"
                        )

                    # Solicitud a Municipal: corte de suministros
                    if municipal_jid:
                        solicitud_municipal = SolicitudRecurso(
                            id_emergencia=alerta.id_emergencia,
                            solicitante=str(self.agent.jid),
                            destinatario=municipal_jid[0],
                            accion_solicitada="corte_suministro",
                            parametros={
                                "ubicacion": alerta.ubicacion.dict()
                            },
                            urgencia=urgencia_determinada
                        )

                        msg_municipal = Message(to=municipal_jid[0])
                        msg_municipal.set_metadata("performative", "request")
                        self.agent.gestor_ontologia.fill_content(msg_municipal, solicitud_municipal)
                        await self.send(msg_municipal)
                        logger.info(
                            f"[BOMBEROS] Solicitud enviada a Municipal - corte de suministros para alerta {alerta.id_emergencia}"
                        )

                    # Marcar solicitudes enviadas
                    self.agent.solicitudes_enviadas = True

                # Escuchar confirmaciones y peticiones por parte de otros agentes
                msg = await self.receive(timeout=5)
                if msg is not None:
                    contenido = self.agent.gestor_ontologia.extract_content(msg)
                    performative = (msg.metadata.get("performative") or "").lower()

                    if isinstance(contenido, RespuestaRecurso):
                        # Respuesta por parte de Policía a la solicitud de establecer perímetro
                        if contenido.accion_solicitada == "establecer_perimetro":
                            if performative == "agree":
                                logger.info(
                                    f"[BOMBEROS] Policía aceptó la solicitud de perímetro ({contenido.id_emergencia})"
                                )
                            elif performative in {"inform-done", "inform"}:
                                if contenido.aceptada:
                                    self.agent.perimetro_confirmado = True
                                    logger.info(
                                        f"[BOMBEROS] Perímetro confirmado por Policía ({contenido.id_emergencia})"
                                    )
                                else:
                                    self.agent.perimetro_confirmado = False
                                    logger.warning(
                                        f"[BOMBEROS] Policía no confirmó perímetro ({contenido.id_emergencia})"
                                    )
                            elif performative in {"refuse", "failure"}:
                                self.agent.perimetro_confirmado = False
                                logger.warning(
                                    f"[BOMBEROS] Policía rechazó la solicitud de perímetro ({contenido.id_emergencia})"
                                )
                            else:
                                if contenido.aceptada:
                                    self.agent.perimetro_confirmado = True
                                else:
                                    self.agent.perimetro_confirmado = False

                        # Respuesta por parte de Municipales a la solicitud de cortar los suministros
                        elif contenido.accion_solicitada == "corte_suministro":
                            if contenido.aceptada:
                                self.agent.suministro_cortado = True
                                logger.info(
                                    f"[BOMBEROS] Corte de suministros confirmado por Municipal ({contenido.id_emergencia})"
                                )
                            else:
                                self.agent.suministro_cortado = False
                                logger.warning(
                                    f"[BOMBEROS] Municipal rechazó la solicitud de corte de suministros ({contenido.id_emergencia})"
                                )

                    elif isinstance(contenido, SolicitudRecurso):
                        #Solicitud de estado de zona por parte de sanitarios
                        if contenido.accion_solicitada == "consulta_zona_segura" and not self.agent.zona_segura_informada:

                            if self.agent.perimetro_confirmado and self.agent.suministro_cortado and policia_jid and municipal_jid:
                                acept=True
                                estado_zona = "Segura"

                                informacionZona = RespuestaRecurso(
                                    id_emergencia=alerta.id_emergencia,
                                    solicitante_original=str(self.agent.jid),
                                    accion_solicitada=contenido.accion_solicitada,
                                    aceptada=acept,
                                    motivo=None
                                )
                                msg_policia = Message(to=policia_jid[0])
                                msg_policia.set_metadata("performative", "inform")
                                self.agent.gestor_ontologia.fill_content(msg_policia, informacionZona)
                                await self.send(msg_policia)

                                msg_municipal = Message(to=municipal_jid[0])
                                msg_municipal.set_metadata("performative", "inform")
                                self.agent.gestor_ontologia.fill_content(msg_municipal, informacionZona)
                                await self.send(msg_municipal)
                                self.agent.zona_segura_informada = True
                                logger.info(
                                    f"[BOMBEROS] Información enviada a Policia y Municipal sobre seguridad de la zona para alerta ({alerta.id_emergencia}). Zona: {estado_zona}")

                            else:
                                acept=False
                                estado_zona = "No segura"

                            respuesta = RespuestaRecurso(
                                id_emergencia=alerta.id_emergencia,
                                solicitante_original=str(self.agent.jid),
                                accion_solicitada=contenido.accion_solicitada,
                                aceptada=acept,
                                motivo=None
                            )
                            msg = Message(to=contenido.solicitante)
                            msg.set_metadata("performative", "inform")
                            self.agent.gestor_ontologia.fill_content(msg, respuesta)
                            await self.send(msg)

                            logger.info(f"[BOMBEROS] Información enviada a Sanitario sobre seguridad de la zona para alerta ({alerta.id_emergencia}). Zona: {estado_zona}")

                    # Si llega un cierre de emergencia desde centralita
                    elif isinstance(contenido, CierreEmergencia):
                        logger.info(f"[BOMBEROS] Emergencia {contenido.id_emergencia} finalizada. Reseteando estado interno.")
                        self.agent.resetear_estado()

                if self.agent.perimetro_confirmado and self.agent.suministro_cortado:
                    self.agent.estado = "actuando"
                    self.agent.detalle_estado = "Interviniendo en la emergencia"

                    self.agent.estado = "finalizado"
                    self.agent.detalle_estado = "Intervención finalizada"

                elif self.agent.solicitudes_enviadas:
                     self.agent.estado = "requiere_apoyo"
                     self.agent.detalle_estado = "Esperando recursos externos"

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

                    logger.info(f"[BOMBEROS] Enviando informe de estado a centralita (estado: {self.agent.estado})")

                else:
                    logger.warning("[BOMBEROS] No se encontró la centralita")



    async def setup(self):
        logger.info(f"[{self.name}] Inicializando agente...")

        # 1. Construir dinámicamente el JID de la sala MUC.
        # Extraemos el servidor (ej: localhost o sinbad2.ujaen.es) de nuestro propio JID.
        servidor = str(self.jid).split('@')[1]
        sala_muc = f"emergencias@conference.{servidor}"

        # 2. Instanciar el descubridor
        self.descubridor = DescubridorMUC(self, sala_muc)

        # 3. Conectarse a la sala, publicar que somos "bomberos" y pedir el resto de servicios
        conectado = await self.descubridor.iniciar("bomberos")

        if conectado:
            logger.info(f"[{self.name}] Sistema de descubrimiento MUC iniciado correctamente.")
        else:
            logger.error(f"[{self.name}] Fallo al iniciar el descubrimiento MUC.")

        escuchar = self.EscucharAlertas()
        self.add_behaviour(escuchar)
        evaluar = self.EvaluarRiesgo()
        self.add_behaviour(evaluar)
        coordinar = self.CoordinarConOtrosAgentes()
        self.add_behaviour(coordinar)
        informe = self.InformarEstado(period=5)
        self.add_behaviour(informe)


    async def stop(self):
        """Se ejecuta cuando el agente se va a detener."""
        # Avisamos a la sala de que nos vamos para que nos borren de sus diccionarios
        if hasattr(self, 'descubridor') and self.is_alive():
            await self.descubridor.dar_baja_servicio()

        await super().stop()