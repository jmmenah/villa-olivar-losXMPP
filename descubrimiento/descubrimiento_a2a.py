"""
Cliente del registro REST de agentes públicos — Villa Olivar (Nivel 3).

Cada agente público del grupo se da de alta en el registro REST hospedado
en sinbad2.ujaen.es al arrancar, mantiene un heartbeat periódico y se da
de baja al apagarse. La Centralita (y, eventualmente, agentes de otros
grupos) consultan el registro para descubrir las URL de los públicos
vigentes en cada momento.

Documentación de referencia:
    - doc/ARQUITECTURA.md §5.4 — flujo del registro central.
    - doc/PROTOCOLO_A2A.md §4 — descubrimiento de agentes A2A.

Endpoints del servicio REST:
    POST   /agentes          — alta de un agente (devuelve id)
    GET    /agentes          — lista de agentes vigentes
    DELETE /agentes/{id}     — baja explícita del agente

Esquema mínimo de un registro (ver ARQUITECTURA.md §5.4):

    {
      "id": "g1.bomberos",
      "grupo": 1,
      "rol": "bomberos",
      "url": "http://192.168.1.11:8111",
      "agent_card": "http://192.168.1.11:8111/.well-known/agent.json",
      "alta": "2026-05-12T10:24:18Z"
    }

Autor(es): [Nombre del grupo]
Grupo: <denominación del grupo>
"""
from __future__ import annotations

import asyncio
import logging
from typing import Any

# import httpx          # Cliente HTTP asíncrono — descomentar al implementar

logger = logging.getLogger(__name__)


class ClienteRegistro:
    """Cliente HTTP del servicio REST de registro de agentes públicos.

    Args:
        base_url: URL base del registro (por ejemplo, "http://sinbad2.ujaen.es:8200").
        heartbeat_segundos: frecuencia del heartbeat (debe ser ≤ ttl/3).
    """

    def __init__(self, base_url: str, heartbeat_segundos: int = 30) -> None:
        self.base_url = base_url.rstrip("/")
        self.heartbeat_segundos = heartbeat_segundos
        self._tarea_heartbeat: asyncio.Task | None = None
        self._id_registrado: str | None = None

    # -------------------------------------------------------------------------
    # Operaciones REST (esqueleto — el grupo las implementa)
    # -------------------------------------------------------------------------

    async def alta(
        self,
        grupo: int,
        rol: str,
        url_agente: str,
        url_card: str,
    ) -> str:
        """Da de alta un agente público enviando POST /agentes.

        Returns:
            El identificador devuelto por el registro (por ejemplo "g1.bomberos").
        """
        # TODO: hacer POST /agentes con el JSON descrito en el docstring del módulo.
        # TODO: capturar el id devuelto por el registro y guardarlo en self._id_registrado.
        # TODO: arrancar la tarea periódica de heartbeat con asyncio.create_task().
        identificador = f"g{grupo}.{rol}"
        self._id_registrado = identificador
        logger.info("Agente registrado en %s con id=%s", self.base_url, identificador)
        return identificador

    async def descubrir(self, rol: str | None = None) -> list[dict[str, Any]]:
        """Consulta GET /agentes para obtener la lista vigente de agentes públicos.

        Args:
            rol: si se indica, filtra por rol (bomberos, sanitario, ...).

        Returns:
            Lista de diccionarios con los campos del registro (id, grupo, rol, url, ...).
        """
        # TODO: hacer GET /agentes con httpx.AsyncClient.
        # TODO: si rol es no nulo, filtrar la respuesta por ese rol.
        resultado: list[dict[str, Any]] = []
        return resultado

    async def baja(self) -> None:
        """Da de baja al agente con DELETE /agentes/{id}."""
        # TODO: hacer DELETE /agentes/{self._id_registrado} si está registrado.
        # TODO: detener la tarea de heartbeat.
        if self._tarea_heartbeat is not None:
            self._tarea_heartbeat.cancel()
            self._tarea_heartbeat = None
        if self._id_registrado is not None:
            logger.info("Agente %s dado de baja del registro", self._id_registrado)
            self._id_registrado = None

    # -------------------------------------------------------------------------
    # Heartbeat periódico
    # -------------------------------------------------------------------------

    async def _bucle_heartbeat(self) -> None:
        """Bucle interno que envía un heartbeat cada `heartbeat_segundos`."""
        # TODO: bucle while True que envíe POST /agentes/{id}/heartbeat (o el
        # endpoint que el profesor publique en el contrato del registro) y
        # haga await asyncio.sleep(self.heartbeat_segundos).
        ejecucion_activa = True
        while ejecucion_activa:
            await asyncio.sleep(self.heartbeat_segundos)
            # TODO: enviar el heartbeat al registro
