"""
Sistema de descubrimiento - Villa Olivar (Nivel 1).

Autor: Mario Guijarro Navío (mgn00034@red.ujaen.es)
Grupo: LosXMPP
"""

"""
Hemos decidido hacer uso de la sala MUC por el dinamismo que se da a la hora del descubrimiento.
Cada agente tendrá en su diccionario una lista de los servicios disponibles.
Hay un comportamiento que escucha todos los mensajes de la sala MUC filtrados por el metadato 'conversation-id' (con valor 'descubrimiento_muc').
Dependiendo del tipo de objeto de nuestra ontología recibido, se trata de una forma distinta:
- Si es un AnuncioServicio: es un anuncio de un nuevo servicio, entonces nuestro agente añade este servicio a su diccionario.
- Si es una PeticionServicios: pregunta quién está en la sala, entonces nuestro agente manda un mensaje de anuncio a la sala.
- Si es un BajaServicio: es que ese agente se da de baja por desconexión y nuestro agente borra su servicio de su diccionario.
Cuando se inicializa un agente automáticamente manda un mensaje de anuncio de su servicio y una petición.
"""

import asyncio
import logging
from typing import List
from spade.agent import Agent
from spade.message import Message
from spade.behaviour import CyclicBehaviour

from ontologia.ontologia_emergencia import (
 AnuncioServicio, PeticionServicios, BajaServicio
)
from ontologia.ontology_manager import OntologyManager

logger = logging.getLogger(__name__)


class EscuchaBehaviourMUC(CyclicBehaviour):
    """Comportamiento cíclico que escucha los anuncios de otros agentes en la sala MUC."""

    async def run(self):
        # El timeout=2.0 evita que el agente se quede bloqueado.
        msg = await self.receive(timeout=2.0)

        if msg:
            if msg.get_metadata("conversation-id") != "descubrimiento_muc":
                return
            try:
                # 1. Usamos tu gestor de ontología para extraer y validar el mensaje
                contenido = self.agent.gestor_ontologia.extract_content(msg)

                # 2. Actuamos en base al TIPO DE CLASE PyDantic que nos ha devuelto
                if isinstance(contenido, AnuncioServicio):
                    # Actualizamos el directorio local del descubridor.
                    self.agent.descubridor.directorio_local[contenido.servicio] = contenido.jid_agente
                    # Añadimos al log que hemos registrado un nuevo servicio.
                    logger.debug(f"[{self.agent.name}] Servicio '{contenido.servicio}' actualizado: {contenido.jid_agente}")

                elif isinstance(contenido, PeticionServicios):
                    # Alguien nuevo ha entrado y pide saber quién está.
                    await self.agent.descubridor.responder_peticion()

                elif isinstance(contenido, BajaServicio):
                    # Alguien se desconecta.
                    if contenido.servicio in self.agent.descubridor.directorio_local:
                        del self.agent.descubridor.directorio_local[contenido.servicio]
                        # Añadimos al log que hemos borrado un servicio.
                        logger.debug(f"[{self.agent.name}] Servicio '{contenido.servicio}' eliminado por desconexión.")

            except Exception as e:
                # Si hay algún error se guarda en el log.
                logger.error(f"[{self.agent.name}] Error procesando mensaje MUC de descubrimiento: {e}")


class DescubridorMUC:
    """Clase que maneja la lógica de la sala MUC para un agente."""

    def __init__(self, agente: Agent, sala_jid: str = "emergencias@conference.localhost"):

        self.agente = agente            # Guardamos el agente
        self.sala_jid = sala_jid        # Dirección de la sala de chat compartida
        self.sala = None                # Aquí guardaremos el objeto de la sala MUC a la que nos hemos unido
        self.directorio_local = {}      # Diccionario de los servicios (JID).
        self.agente.descubridor = self  # Añadimos este descubridor dentro del agente para que los comportamientos puedan acceder.
        self.mi_servicio = None         # Guardamos el servicio propio para poder anunciarlo si alguien lo pide.


    async def iniciar(self, tipo_servicio: str) -> bool:
        """Une al agente a la sala, configura la escucha, y gestiona anuncios."""
        nickname = str(self.agente.jid).split('@')[0]

        try:

            self.agente.client.register_plugin('xep_0045')

            self.sala = self.agente.client.plugin['xep_0045'].join_muc(self.sala_jid, nickname)

            comportamiento = EscuchaBehaviourMUC()
            # En MUC/groupchat los metadatos SPADE pueden no viajar en todos los servidores,
            # por eso escuchamos sin plantilla y filtramos por tipo de contenido en el behaviour.
            self.agente.add_behaviour(comportamiento)
            # Añadimos al log que un agente se ha unido a la sala MUC.
            logger.info(f"[{self.agente.name}] Se ha unido a la MUC '{self.sala_jid}' escuchando anuncios.")

            # 2. Guardamos nuestro servicio localmente
            self.mi_servicio = tipo_servicio
            self.directorio_local[tipo_servicio] = str(self.agente.jid)

            # 3. Publicamos nuestro servicio
            await self.enviar_mensaje_muc(
                performative="inform",
                contenido=AnuncioServicio(servicio=tipo_servicio, jid_agente=str(self.agente.jid))
            )
            # Añadimos al log que hemos publicado nuestro servicio en la sala MUC.
            logger.info(f"[{self.agente.name}] Servicio '{tipo_servicio}' publicado en la sala MUC.")

            # 4. Pedimos los servicios de los demás
            await self.enviar_mensaje_muc(
                performative="request",
                contenido=PeticionServicios()
            )
            # Añadimos al log que hemos pedido los servicios.
            logger.debug(f"[{self.agente.name}] Petición enviada: solicitando servicios al resto...")

            return True

        except Exception as error:
            # Si hay error a la hora de unirse a la sala MUC lo guardamos en el log.
            logger.error(f"[{self.agente.name}] Error al unirse a la MUC: {error}")
            return False

    async def responder_peticion(self):
        """Envía el servicio propio ante una petición."""
        if self.mi_servicio:
            await self.enviar_mensaje_muc(
                performative="inform",
                contenido=AnuncioServicio(servicio=self.mi_servicio, jid_agente=str(self.agente.jid))
            )
            logger.debug(
                # Añade al log que hemos respondido a una petición de servicio
                f"[{self.agente.name}] Respondiendo a la petición con el servicio '{self.mi_servicio}'.")

    async def dar_baja_servicio(self):
        """Envía el aviso de que el agente se desconecta."""
        if self.mi_servicio:
            await self.enviar_mensaje_muc(
                performative="inform",
                contenido=BajaServicio(servicio=self.mi_servicio, jid_agente=str(self.agente.jid))
            )
            # Añade al log que hemos mandado el mensaje para salir de la sala MUC.
            logger.info(f"[{self.agente.name}] Enviado aviso de baja para el servicio '{self.mi_servicio}'.")

    async def enviar_mensaje_muc(self, performative: str, contenido):

        msg = Message(to=self.sala_jid)
        msg.set_metadata("performative", performative)
        msg.set_metadata("conversation-id", "descubrimiento_muc")  # Fundamental para enrutar según FIPA

        # Validamos semántica e inyectamos el JSON al body usando el gestor de ontología
        self.agente.gestor_ontologia.fill_content(msg, contenido)

        self.agente.client.send_message(
            mto=self.sala_jid,
            mbody=msg.body,
            mtype="groupchat"
        )

    def buscar_servicio(self, tipo_servicio: str) -> List[str]:
        """Busca un agente que ofrezca el servicio solicitado en la memoria local."""
        jid_destino = self.directorio_local.get(tipo_servicio)
        if jid_destino:
            return [jid_destino]
        # Añadimos al log que no hemos encontrado el servicio buscado.
        logger.warning(f"[{self.agente.name}] El servicio '{tipo_servicio}' no está disponible actualmente.")
        return []