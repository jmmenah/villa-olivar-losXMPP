"""
Agente  Centralita — Villa Olivar (Nivel 2).

Autor(es): Javier Lara Gaitán (jlg00063@ujaen.es), Juan Manuel Mena Hernández (jmmh0005@red.ujaen.es), Víctor Jiménez Martos (vjm00012@red.ujaen.es)
Grupo: LosXMPP
"""

import json
import asyncio
import logging
from typing import Any

from aiohttp import web
import aiohttp
from spade.agent import Agent
from spade.behaviour import FSMBehaviour, State
from spade.message import Message

import herramientas
from agentes.base_agente_llm import AgenteVillaOlivarLLM
from descubrimiento.muc import DescubridorMUC
from logica.logica_centralita import (
    clasificar_emergencia,
    debe_forzar_cierre_por_timeout,
    determinar_destinatarios_disponibles,
    todos_agentes_finalizados,
)
from ontologia.modelos_compartidos import InformeResolucion, RespuestaAgente
from ontologia.ontologia_emergencia import AlertaEmergencia, CierreEmergencia, InformeActuacion
from ontologia.ontology_manager import OntologyManager

from herramientas.herramientas_centralita import herramientas_centralita

logger = logging.getLogger(__name__)


class AgenteCentralita(AgenteVillaOlivarLLM):
    ESTADO_ESPERA = "ESPERA"
    ESTADO_CLASIFICACION = "CLASIFICACION"
    ESTADO_DESPACHO = "DESPACHO"
    ESTADO_SEGUIMIENTO = "SEGUIMIENTO"
    ESTADO_CIERRE = "CIERRE"
    SERVICIOS_OBJETIVO = ("bomberos", "policia", "sanitario", "municipal")

    @staticmethod
    async def redirigir_raiz_web(request):
        """Redirige la raíz del host web al panel de SPADE."""
        raise web.HTTPFound("/spade/trazas/")

    async def ver_trazas_completas_web(self, request):
        """Renderiza la vista live de trazas completas del agente."""
        return {"refresh_ms": 2000}

    async def obtener_trazas_completas_json(self, request) -> dict[str, Any]:
        """Devuelve trazas completas (enviadas y recibidas) en formato JSON."""
        mensajes: list[dict[str, Any]] = []
        for fecha, msg, _ in self.traces.all(limit=200):
            mensajes.append(
                {
                    "fecha": self.web.timeago(fecha),
                    "sender": str(msg.sender) if msg.sender else "",
                    "to": str(msg.to) if msg.to else "",
                    "body": msg.body or "",
                    "sent": bool(getattr(msg, "sent", False)),
                    "metadata": dict(msg.metadata) if msg.metadata else {},
                }
            )

        agentes_conectados: list[dict[str, str]] = []
        if self.descubridor is not None:
            for servicio, jid in sorted(self.descubridor.directorio_local.items()):
                agentes_conectados.append({"servicio": str(servicio), "jid": str(jid)})

        emergencia_actual = {
            "activa": bool(self.hayAlerta and self.alerta is not None),
            "id": self.alerta.id_emergencia if self.alerta else None,
            "tipo": self.alerta.tipo_emergencia if self.alerta else None,
            "prioridad": self.alerta.prioridad if self.alerta else None,
            "estado_fsm": self.estado_fsm,
            "prioridad_operativa": self.prioridad_operativa,
            "destinatarios": len(self.destinatarios_emergencia),
            "informes_recibidos": len(self.estados_agentes),
        }

        return {
            "messages": mensajes,
            "agentes_conectados": agentes_conectados,
            "emergencia_actual": emergencia_actual,
        }

    class GestionEmergenciaFSM(FSMBehaviour):
        async def on_start(self) -> None:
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
                self.agent.jid_supervisor = msg.sender
                self.agent.alerta = contenido
                self.agent.hayAlerta = True
                self.agent.estados_agentes = {}
                self.agent.destinatarios_emergencia = []
                self.agent.inicio_seguimiento = None

                logger.info(f"[CENTRALITA] Alerta recibida: {contenido.id_emergencia}")
                msg_agree = Message(to=str(msg.sender))
                msg_agree.set_metadata("performative", "agree")
                await self.send(msg_agree)
                logger.info("[CENTRALITA][ESPERA] Confirmación 'agree' enviada.")

                self.set_next_state(AgenteCentralita.ESTADO_CLASIFICACION)
                return

            self.set_next_state(AgenteCentralita.ESTADO_ESPERA)

    class EstadoClasificacion(State):
        async def run(self) -> None:
            self.agent.estado_fsm = AgenteCentralita.ESTADO_CLASIFICACION

            consulta = f"Clasifica esta emergencia {self.agent.alerta.tipo_emergencia}, descripción : {self.agent.alerta.descripcion}"
            logger.info("[CENTRALITA][CLASIFICACION] Pidiendo al LLM que evalúe y asigne prioridad...")

            # Petición al LLM
            respuesta_llm = await self.agent.llm_chat(consulta)

            try:
                # Limpieza de la respuesta de que alucine y añada comillas, causado porque intente crear un json en markdown en un bloque json
                texto_limpio = respuesta_llm.strip().removeprefix("```json").removeprefix("```").removesuffix("```").strip()
                datos = json.loads(texto_limpio)

                # Extraigo la prioridad que ha determinado el LLM
                self.agent.prioridad_operativa = datos.get("prioridad", "media").lower()
            except Exception as e:
                logger.error(f"[CENTRALITA][CLASIFICACION] Error al parsear JSON del LLM :{e}. Respuesta cruda :{respuesta_llm}")
                # Prioridad de respaldo segura
                self.agent.prioridad_operativa = "media"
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

            # Consulta al LLM, para que este decida que hacer
            consulta = (
                f"Tenemos una emergencia de tipo '{self.agent.alerta.tipo_emergencia}'."
                f"Basado en tus competencias, dime a qué servicios (bomberos, policía, sanitario, municipal) debo despachar."
                f"Responde únicamente con los nombres separados por comas."
            )
            logger.info("[CENTRALITA][DESPACHO] Consultando al LLM para saber a quién despachar...")

            respuesta_llm = await self.agent.llm_chat(consulta)

            # Obtener resultado determinado por el LLM
            servicios_sugeridos = tuple(
                servicio.strip().lower() for servicio in respuesta_llm.replace('"','').replace('[','').replace(']','').split(',')
            )

            servicios_disponibles = self.agent.descubridor.directorio_local if self.agent.descubridor else []
            destinatarios = determinar_destinatarios_disponibles(servicios_disponibles, servicios_sugeridos)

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


        async def ejecutar_contract_net_a2a(self,especialista_urls, alerta):
            """
            Implementación del flujo Contract Net A2A.

            Args:
                especialista_urls: Lista de URLs descubiertas en el registro
            """

            anuncio = {
                "jsonrpc": "2.0",
                "method": "tasks/send",
                "params": {
                    "task": alerta.model_dump(),
                    "type": "cfp"
                },
                "id": alerta.id_emergencia
            }

            async with aiohttp.ClientSession() as session:
                tareas_cfp = [session.post(url,json=anuncio) for url in especialista_urls]
                respuestas = await asyncio.gather(*tareas_cfp, return_exceptions=True)

                agentes_disponibles = []

                for url, resp in zip(especialista_urls, respuestas):
                    if not isinstance(resp, Exception) and resp.status == 200:
                        data = await resp.json()
                        # Verifica que el agente acepta/puja por la tarea
                        if data.get("result",{}).get("status") == "accepted":
                            agentes_disponibles.append(url)


                if not agentes_disponibles:
                    logging.warning("Ningún agente ha aceptado la tarea. Fallo con Contract Net")
                    return

                # Ahora momento accept/reject, se asigna el mejor y se cancela el resto
                mejor_agente = agentes_disponibles[0]
                otros_agentes = agentes_disponibles[1:]

                logging.info(f"Asignando tarea {alerta.id_emergencia} a {mejor_agente}")

                # Mensaje tasks/cancel para los perdedores que no se les ha dado la tarea
                cancel = {
                    "jsonrpc": "2.0",
                    "method": "tasks/cancel",
                    "params": {"task_id": alerta.id_emergencia},
                    "id": f"cancel_{alerta.id_emergencia}"
                }

                tareas_cancel = [session.post(url,json=cancel) for url in otros_agentes]
                await asyncio.gather(*tareas_cancel)

    class EstadoSeguimiento(State):
        async def run(self) -> None:
            self.agent.estado_fsm = AgenteCentralita.ESTADO_SEGUIMIENTO

            if not self.agent.alerta:
                self.set_next_state(AgenteCentralita.ESTADO_ESPERA)
                return

            msg = await self.receive(timeout=4)
            if msg:
                try:
                    contenido = RespuestaAgente.model_validate_json(msg.body)
                    agente = str(contenido.agente_origen)
                    self.agent.estados_agentes[agente] = contenido.estado.value

                    logger.info(f"[CENTRALITA] Informe recibido de {agente}: {contenido.estado.value} - {contenido.detalle}")

                    if not hasattr(self.agent, "historial_acciones"):
                        self.agent.historial_acciones = []
                    self.agent.historial_acciones.append(f"[{agente}] reportó: {contenido.detalle}")
                except Exception as e:
                    logger.warning(f"[CENTRALITA][SEGUIMIENTO] Mensaje ignorado (no es RespuestaAgente válido):{e}")

            # Si todos los destinatarios estan en estado finalizado
            if todos_agentes_finalizados(self.agent.estados_agentes, self.agent.destinatarios_emergencia):
                logger.info("[CENTRALITA][SEGUIMIENTO] Todos los agentes han finalizado.")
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

            # Toma las acciones de los especialistas guardades en EstadoSeguimiento
            acciones = getattr(self.agent,"historial_acciones", [])
            texto_acciones = "\n".join(acciones) if acciones else "No se registraron acciones detalladas."

            # Prompt a enviar al LLM
            consulta = (
                f"La emergencia {self.agent.alerta.id_emergencia} de tipo {self.agent.alerta.tipo_emergencia} ha finalizado."
                f"Estas son las acciones reportadas por los especialistas : \n{texto_acciones}\n\n"
                f"Basandote en estos datos, genera el InformeResolucion de cierre."
            )

            respuesta_llm = await self.agent.llm_chat(consulta)

            try:
                texto_limpio = respuesta_llm.strip().removeprefix("```json").removeprefix("```").removesuffix("```").strip()

                # Validar repuesta
                informe = InformeResolucion.model_validate_json(texto_limpio)

                jid_supervisor = getattr(self.agent, "jid_supervisor", None)
                msg_supervisor = Message(to=str(jid_supervisor))
                msg_supervisor.set_metadata("performative", "inform")

                msg_supervisor.body = informe.model_dump_json()

                await self.send(msg_supervisor)

                logger.info(f"[CENTRALITA][CIERRE] InformeResolucion enviad con éxito al supervisor {jid_supervisor}.")
            except Exception as e:
                logger.error(f"[CENTRALITA][CIERRE] Error al procesar el InformeResolucion del LLM: {e}. Respuesta :{respuesta_llm}")

            try:
                for jid_destino in getattr(self.agent, "destinatarios_emergencia", []):
                    msg_cierre = Message(to=str(jid_destino))
                    msg_cierre.set_metadata("performative","inform")

                    msg_cierre.body = f'{{"tipo_mensaje": "cierre_interno", "id_emergencia": "{self.agent.alerta.id_emergencia}"}}'
                    await self.send(msg_cierre)

            except Exception as e:
                logger.warning(f"[CENTRALITA][CIERRE] Aviso a especialista falló : {e}")

            if hasattr(self.agent, 'resetear_estado'):
                self.agent.resetear_estado()

            self.agent.historial_acciones = []
            self.agent.jid_supervisor = None

            self.set_next_state(AgenteCentralita.ESTADO_ESPERA)

    def __init__(
        self,
        jid,
        password,
        config_llm,
        verify_security,
        auto_register=True,
        web_habilitada=True,
        web_host="127.0.0.1",
        web_port=10000,
        *args,
        **kwargs
    ):

        """
        Inicializa el agente centralita.

        Args:
            jid: Identificador Jabber (JID) del agente.
            password: Contraseña del agente.
        """
        super().__init__(jid, password, rol="centralita",config_llm=config_llm,verify_security=verify_security,*args,**kwargs)
        self.auto_register = auto_register
        self.descubridor = None
        self.gestor_ontologia = OntologyManager("emergencias-villa-olivar")
        self.web_habilitada = web_habilitada
        self.web_host = web_host
        self.web_port = web_port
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

        await super().setup()

        for herramienta_adk in herramientas_centralita:
            llm_tool = self.adaptar_herramienta_adk(herramienta_adk)

            if hasattr(self, "provider") and self.provider:
                self.add_tool(llm_tool)
                logger.info(f"[{self.name}] Herramienta ADK '{llm_tool.name}' registrada con exito.")

        if self.web_habilitada:
            try:
                self.web.add_get("/", self.redirigir_raiz_web, template=None, raw=True)
                self.web.add_get(
                    "/spade/trazas/",
                    self.ver_trazas_completas_web,
                    template="interfaz/trazas-live.html",
                )
                self.web.add_get(
                    "/spade/trazas/datos/",
                    self.obtener_trazas_completas_json,
                    template=None,
                )
                self.web.add_menu_entry(
                    "Monitor emergencias",
                    "/spade/trazas/",
                    icon="fa fa-envelope",
                )
                self.web.start(hostname=self.web_host, port=self.web_port)
                logger.info(
                    f"[{self.name}] Interfaz web SPADE activa en http://{self.web_host}:{self.web_port}/spade"
                )
            except OSError as error:
                logger.error(
                    f"[{self.name}] No se pudo iniciar la interfaz web SPADE en "
                    f"{self.web_host}:{self.web_port}: {error}"
                )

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