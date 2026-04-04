"""
Agente  Centralita — Villa Olivar (Nivel 1).

Autor(es): Javier Lara Gaitán (jlg00063@ujaen.es), Juan Manuel Mena Hernández (jmmh0005@red.ujaen.es)
Grupo: LosXMPP
"""

import asyncio
import logging

from spade.agent import Agent
from spade.behaviour import FSMBehaviour, State
from spade.message import Message

from descubrimiento.muc import DescubridorMUC
from logica.logica_centralita import (
    clasificar_emergencia,
    debe_forzar_cierre_por_timeout,
    determinar_destinatarios_disponibles,
    todos_agentes_finalizados,
)
from ontologia.ontologia_emergencia import AlertaEmergencia, CierreEmergencia, InformeActuacion
from ontologia.ontology_manager import OntologyManager

logger = logging.getLogger(__name__)


class AgenteCentralita(Agent):
    ESTADO_ESPERA = "ESPERA"
    ESTADO_CLASIFICACION = "CLASIFICACION"
    ESTADO_DESPACHO = "DESPACHO"
    ESTADO_SEGUIMIENTO = "SEGUIMIENTO"
    ESTADO_CIERRE = "CIERRE"
    SERVICIOS_OBJETIVO = ("bomberos", "policia", "sanitario", "municipal")

    class GestionEmergenciaFSM(FSMBehaviour):
        def setup(self) -> None:
            self.add_state(name=AgenteCentralita.ESTADO_ESPERA, state=AgenteCentralita.EstadoEspera(), initial=True)
            self.add_state(name=AgenteCentralita.ESTADO_CLASIFICACION, state=AgenteCentralita.EstadoClasificacion())
            self.add_state(name=AgenteCentralita.ESTADO_DESPACHO, state=AgenteCentralita.EstadoDespacho())
            self.add_state(name=AgenteCentralita.ESTADO_SEGUIMIENTO, state=AgenteCentralita.EstadoSeguimiento())
            self.add_state(name=AgenteCentralita.ESTADO_CIERRE, state=AgenteCentralita.EstadoCierre())

            self.add_transition(source=AgenteCentralita.ESTADO_ESPERA, dest=AgenteCentralita.ESTADO_ESPERA)
            self.add_transition(source=AgenteCentralita.ESTADO_ESPERA, dest=AgenteCentralita.ESTADO_CLASIFICACION)
            self.add_transition(source=AgenteCentralita.ESTADO_CLASIFICACION, dest=AgenteCentralita.ESTADO_DESPACHO)
            self.add_transition(source=AgenteCentralita.ESTADO_DESPACHO, dest=AgenteCentralita.ESTADO_SEGUIMIENTO)
            self.add_transition(source=AgenteCentralita.ESTADO_DESPACHO, dest=AgenteCentralita.ESTADO_CIERRE)
            self.add_transition(source=AgenteCentralita.ESTADO_SEGUIMIENTO, dest=AgenteCentralita.ESTADO_SEGUIMIENTO)
            self.add_transition(source=AgenteCentralita.ESTADO_SEGUIMIENTO, dest=AgenteCentralita.ESTADO_CIERRE)
            self.add_transition(source=AgenteCentralita.ESTADO_CIERRE, dest=AgenteCentralita.ESTADO_ESPERA)

    class EstadoEspera(State):
        async def run(self) -> None:
            self.agent.estado_fsm = AgenteCentralita.ESTADO_ESPERA
            msg = await self.receive(timeout=5)

            if not msg:
                logger.info("[CENTRALITA][ESPERA] Esperando alertas...")
                self.set_next_state(AgenteCentralita.ESTADO_ESPERA)
                return

            contenido = self.agent.gestor_ontologia.extract_content(msg)
            if isinstance(contenido, AlertaEmergencia):
                self.agent.alerta = contenido
                self.agent.hayAlerta = True
                self.agent.estados_agentes = {}
                self.agent.destinatarios_emergencia = []
                self.agent.inicio_seguimiento = None

                logger.info(f"[CENTRALITA] Alerta recibida: {contenido.id_emergencia}")
                self.set_next_state(AgenteCentralita.ESTADO_CLASIFICACION)
                return

            self.set_next_state(AgenteCentralita.ESTADO_ESPERA)

    class EstadoClasificacion(State):
        async def run(self) -> None:
            self.agent.estado_fsm = AgenteCentralita.ESTADO_CLASIFICACION

            if not self.agent.alerta:
                self.set_next_state(AgenteCentralita.ESTADO_ESPERA)
                return

            self.agent.prioridad_operativa = clasificar_emergencia(
                self.agent.alerta.tipo_emergencia,
                self.agent.alerta.descripcion,
                getattr(self.agent.alerta, "heridos_estimados", 0),
            )

            logger.info(
                f"[CENTRALITA][CLASIFICACION] Emergencia {self.agent.alerta.id_emergencia} "
                f"clasificada operativamente como '{self.agent.prioridad_operativa}'."
            )
            self.set_next_state(AgenteCentralita.ESTADO_DESPACHO)

    class EstadoDespacho(State):
        async def run(self) -> None:
            self.agent.estado_fsm = AgenteCentralita.ESTADO_DESPACHO

            if not self.agent.alerta:
                self.set_next_state(AgenteCentralita.ESTADO_ESPERA)
                return

            destinatarios = self.agent.resolver_destinatarios()

            if not destinatarios:
                logger.warning(
                    "[CENTRALITA][DESPACHO] No hay especialistas disponibles para el despacho."
                )
                self.set_next_state(AgenteCentralita.ESTADO_CIERRE)
                return

            self.agent.destinatarios_emergencia = []
            self.agent.estados_agentes = {}

            for servicio, jid_destino in destinatarios:
                msg = Message(to=jid_destino)
                msg.set_metadata("performative", "request")
                self.agent.gestor_ontologia.fill_content(msg, self.agent.alerta)
                await self.send(msg)

                self.agent.destinatarios_emergencia.append(jid_destino)
                self.agent.estados_agentes[jid_destino] = "despachado"

                logger.info(f"[CENTRALITA] Alerta distribuida al agente {jid_destino} ({servicio})")

            self.agent.inicio_seguimiento = asyncio.get_running_loop().time()
            self.set_next_state(AgenteCentralita.ESTADO_SEGUIMIENTO)

    class EstadoSeguimiento(State):
        async def run(self) -> None:
            self.agent.estado_fsm = AgenteCentralita.ESTADO_SEGUIMIENTO

            if not self.agent.alerta:
                self.set_next_state(AgenteCentralita.ESTADO_ESPERA)
                return

            msg = await self.receive(timeout=4)
            if msg:
                contenido = self.agent.gestor_ontologia.extract_content(msg)
                if isinstance(contenido, InformeActuacion):
                    agente = str(contenido.agente_origen)
                    self.agent.estados_agentes[agente] = contenido.estado
                    logger.info(f"[CENTRALITA] Informe recibido de {agente}: {contenido.estado}")

            if self.agent.todos_finalizados():
                self.set_next_state(AgenteCentralita.ESTADO_CIERRE)
                return

            # Evita seguimientos indefinidos si algún informe no llega.
            if self.agent.inicio_seguimiento is not None:
                ahora = asyncio.get_running_loop().time()
                if debe_forzar_cierre_por_timeout(
                    self.agent.inicio_seguimiento,
                    ahora,
                    self.agent.timeout_cierre_segundos,
                ):
                    logger.warning(
                        "[CENTRALITA][SEGUIMIENTO] Timeout de seguimiento alcanzado. Forzando cierre."
                    )
                    self.set_next_state(AgenteCentralita.ESTADO_CIERRE)
                    return

            self.set_next_state(AgenteCentralita.ESTADO_SEGUIMIENTO)

    class EstadoCierre(State):
        async def run(self) -> None:
            self.agent.estado_fsm = AgenteCentralita.ESTADO_CIERRE

            if not self.agent.alerta:
                self.set_next_state(AgenteCentralita.ESTADO_ESPERA)
                return

            logger.info(f"[CENTRALITA] Emergencia {self.agent.alerta.id_emergencia} finalizada")

            cierre = CierreEmergencia(
                id_emergencia=self.agent.alerta.id_emergencia,
                motivo_cierre="Todos los agentes han finalizado. La emergencia finalizó"
            )

            for jid_destino in self.agent.obtener_destinatarios_cierre():
                msg = Message(to=jid_destino)
                msg.set_metadata("performative", "inform")
                self.agent.gestor_ontologia.fill_content(msg, cierre)
                await self.send(msg)

            self.agent.resetear_estado()
            self.set_next_state(AgenteCentralita.ESTADO_ESPERA)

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
        self.destinatarios_emergencia = []
        self.estado_fsm = self.ESTADO_ESPERA
        self.inicio_seguimiento = None
        self.prioridad_operativa = None
        self.timeout_cierre_segundos = 120.0

    def resetear_estado(self):
        """Reinicia los atributos para poder recibir otra emergencia"""
        self.hayAlerta = False
        self.alerta = None
        self.estados_agentes = {}
        self.prioridad_operativa = None

    def resolver_destinatarios(self):
        """Obtiene los destinatarios disponibles para el despacho inicial."""
        servicios_disponibles = {}
        for servicio in self.SERVICIOS_OBJETIVO:
            servicios_disponibles[servicio] = self.descubridor.buscar_servicio(servicio)

        return determinar_destinatarios_disponibles(servicios_disponibles, self.SERVICIOS_OBJETIVO)

    def todos_finalizados(self) -> bool:
        """Comprueba si todos los especialistas despachados marcaron estado finalizado."""
        return todos_agentes_finalizados(self.estados_agentes, self.destinatarios_emergencia)

    def obtener_destinatarios_cierre(self):
        """Devuelve la lista de destinatarios a los que se notifica el cierre."""
        if self.destinatarios_emergencia:
            return list(dict.fromkeys(self.destinatarios_emergencia))

        resultado = []
        for _, jid_destino in self.resolver_destinatarios():
            resultado.append(jid_destino)
        return list(dict.fromkeys(resultado))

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

        fsm = self.GestionEmergenciaFSM()
        self.add_behaviour(fsm)


    async def stop(self):
        """Se ejecuta cuando el agente se va a detener."""
        # Avisamos a la sala de que nos vamos para que nos borren de sus diccionarios
        if hasattr(self, 'descubridor') and self.is_alive():
            await self.descubridor.dar_baja_servicio()

        await super().stop()