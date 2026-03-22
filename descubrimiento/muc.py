"""
Sistema de descubrimiento - Villa Olivar (Nivel 1).

Autor: Mario Guijarro Navío (mgn00034@red.ujaen.es)
Grupo: LosXMPP
"""

"""
Hemos decidido hacer uso de la sala MUC por el dínamismo que se da a la hora del descubrimiento.
Cada agente tendrá en su diccionario una lista de los servicios disponibles.
Hay un comportamiento que escucha todos los mensajes para la sala MUC con la ontologia descubrimiento-muc,
dependiendo del campo "action" del mensaje se trata de una forma distinta:
si el campo action es: "anuncio", es un anuncio de un nuevo servicio, entonces nuestro agente añade este servicio a su diccionario,
si el campo action es: "peticion", pregunta quién esta en la sala, entonces nuestro agente manda un mensaje de anuncio a la sala,
si el campo action es: "baja", es que ese agente se da de baja por desconexión y nuestro agente borra su servicio de su diccionario.
Cuando se inicializa un agente automáticamente manda un mensaje de servicio que se pasa por parámetro y uno de peticion.
"""

import logging
from typing import List
from spade.agent import Agent
from spade.message import Message
from spade.behaviour import CyclicBehaviour
from spade.template import Template

# Configuramos el sistema de log.
logger = logging.getLogger(__name__)

class EscuchaBehaviourMUC(CyclicBehaviour):

    # Comportamiento cíclico que escucha los anuncios de otros agentes en la sala MUC.

    async def run(self):
        # Gracias a la plantilla solo nos llegarán mensajes con ontologia="descubrimiento_muc".
        # El timeout=2.0 evita que el agente se quede bloqueado para siempre esperando.
        msg = await self.receive(timeout=2.0)

        # Al recibir un mensaje.
        if msg:
            # Obtenemos la acción para saber de qué tipo de mensaje se trata.
            accion = msg.metadata.get("accion")

            if accion == "anuncio":
                # Extraemos qué servicio ofrece el agente (ej: "bomberos") de los metadatos
                servicio = msg.metadata.get("servicio")
                # Extraemos el JID real del agente del cuerpo del mensaje
                jid_real = msg.body

                # Si ambos datos están presentes, lo guardamos en el directorio de la sala MUC.
                if servicio and jid_real:
                    # Actualizamos el directorio local del descubridor.
                    self.agent.descubridor.directorio_local[servicio] = jid_real
                    # Añadimos al log el hecho de que hemos guardado un servicio en nuestro diccionario.
                    logger.debug(f"[{self.agent.name}] Servicio '{servicio}' actualizado: {jid_real}")

            elif accion == "peticion":
                # Alguien nuevo ha entrado y pide saber quién está.
                await self.agent.descubridor.responder_peticion()

            elif accion == "baja":
                # Alguien se desconecta.
                servicio = msg.metadata.get("servicio")
                if servicio and servicio in self.agent.descubridor.directorio_local:
                    # Lo borramos del diccionario local.
                    del self.agent.descubridor.directorio_local[servicio]
                    # Añadimos al log que hemos borrado un servicio
                    logger.debug(f"[{self.agent.name}] Servicio '{servicio}' eliminado por desconexión.")


class DescubridorMUC:
    """
    Clase que maneja la lógica de la sala MUC para un agente.
    Se instancia por cada agente en su método setup().
    """

    def __init__(self, agente: Agent, sala_jid: str = "emergencias@conference.localhost"):

        self.agente = agente               # Guardamos el agente
        self.sala_jid = sala_jid           # Dirección de la sala de chat compartida
        self.sala = None                   # Aquí guardaremos el objeto de la sala MUC a la que nos hemos unido
        self.directorio_local = {}         # Diccionario de los servicios (JID).
        self.agente.descubridor = self     # Añadimos este descubridor dentro del agente para que los comportamientos puedan acceder.
        self.mi_servicio = None            # Guardamos el servicio propio para poder anunciarlo si alguien lo pide.


    async def iniciar(self, tipo_servicio: str) -> bool:
        """
        Une al agente a la sala, configura la escucha, publica su servicio y pide
        los servicios del resto de ocupantes.
        """
        # Usamos el nombre del agente como su apodo en la sala
        nickname = str(self.agente.jid).split('@')[0]

        try:
            # Nos unimos a la sala MUC
            self.sala = await self.agente.muc.join_room(self.sala_jid, nickname)

            # 1. Creamos un filtro para la ontología de descubrimiento.
            plantilla_descubrimiento = Template()
            plantilla_descubrimiento.set_metadata("ontologia", "descubrimiento_muc")

            # 2. Creamos el comportamiento que estará escuchando continuamente
            comportamiento = EscuchaBehaviourMUC()

            # 3. Añadimos el comportamiento al agente, pasándole el Template.
            self.agente.add_behaviour(comportamiento, plantilla_descubrimiento)

            # Añadimos al log que nos hemos unido a la sala MUC
            logger.info(f"[{self.agente.name}] Se ha unido a la MUC '{self.sala_jid}' escuchando anuncios.")

            # 4. Guardamos cuál es nuestro servicio y lo anotamos en el diccionario propio
            self.mi_servicio = tipo_servicio
            self.directorio_local[tipo_servicio] = str(self.agente.jid)

            # 5. Publicamos nuestro servicio (Anuncio)
            msg_anuncio = Message(to=self.sala_jid)
            msg_anuncio.set_metadata("ontologia", "descubrimiento_muc")
            msg_anuncio.set_metadata("accion", "anuncio")
            msg_anuncio.set_metadata("servicio", tipo_servicio)
            msg_anuncio.body = str(self.agente.jid)
            await self.agente.send(msg_anuncio)
            # Añadimos al log que nos hemos publicado en la sala MUC.
            logger.info(f"[{self.agente.name}] Servicio '{tipo_servicio}' publicado en la sala MUC.")

            # 6. Pedimos los servicios de los demás (Petición)
            msg_peticion = Message(to=self.sala_jid)
            msg_peticion.set_metadata("ontologia", "descubrimiento_muc")
            msg_peticion.set_metadata("accion", "peticion")
            await self.agente.send(msg_peticion)
            # Añadimos al log que hemos solicitado los servicios a la sala MUC.
            logger.debug(f"[{self.agente.name}] Petición enviada: solicitando servicios al resto de la sala...")

            return True

        except Exception as error:
            # Si hay algún error lo guardamos en el log
            logger.error(f"[{self.agente.name}] Error al unirse a la MUC: {error}")
            return False

    async def responder_peticion(self):
        """
        Envía el servicio propio.
        """
        if self.mi_servicio:
            msg = Message(to=self.sala_jid)
            msg.set_metadata("ontologia", "descubrimiento_muc")
            msg.set_metadata("accion", "anuncio")
            msg.set_metadata("servicio", self.mi_servicio)
            msg.body = str(self.agente.jid)
            await self.agente.send(msg)
            # Añadimos al log que hemos respondido a una petición de servicio.
            logger.debug(f"[{self.agente.name}] Respondiendo a la petición con el servicio '{self.mi_servicio}'.")

    async def dar_baja_servicio(self):
        """
        Envía un mensaje a la sala indicando que el agente se va.
        """
        if self.mi_servicio:
            msg = Message(to=self.sala_jid)
            msg.set_metadata("ontologia", "descubrimiento_muc")
            msg.set_metadata("accion", "baja")
            msg.set_metadata("servicio", self.mi_servicio)
            await self.agente.send(msg)
            # Añadimos al log que hemos mandado el mensaje de baja.
            logger.info(f"[{self.agente.name}] Enviado aviso de baja para el servicio '{self.mi_servicio}'.")

    def buscar_servicio(self, tipo_servicio: str) -> List[str]:
        """
        Busca un agente que ofrezca el servicio solicitado.
        """
        # Miramos en nuestra libreta local si alguien ofrece ese servicio
        jid_destino = self.directorio_local.get(tipo_servicio)

        # Si lo encontramos, devolvemos una lista con su JID
        if jid_destino:
            return [jid_destino]

        # Si no lo encontramos devolvemos una lista vacía y lo añadimos al log.
        logger.warning(f"[{self.agente.name}] El servicio '{tipo_servicio}' no está disponible actualmente.")
        return []