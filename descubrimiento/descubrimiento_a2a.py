"""
Descubrimiento A2A (Nivel 3).

Autor(es): Víctor Jiménez Martos (vjm00012@red.ujaen.es)
Grupo: LosXMPP
"""

import aiohttp
import logging

class DescubridorA2A:
    def __init__(self, registro_url):
        self.registro_url = registro_url

    async def descubrir_especialistas_globales(self,rol_requerido):
        """
        Busca tarjetas de agente en el registro global para interoperar con agentes ya sean los nuestros o los realizados por otros grupos.
        """

        endpoint = f"{self.registro_url}/agents?role={rol_requerido}"

        async with aiohttp.ClientSession() as session:
            try:
                async with session.get(endpoint) as resp:
                    if resp.status == 200:
                        agentes = await resp.json()
                        # Extracción de las url públicas de los agentes descubiertos
                        urls_validas = [ag["endpoint"] for ag in agentes if "endpoint" in ag]
                        return urls_validas
            except Exception as e:
                logging.error(f"Fallo al contactar registro global: {e}")

        return []







