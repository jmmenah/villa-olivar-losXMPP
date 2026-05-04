"""
Clase base para los agentes A2A del Nivel 3 — Villa Olivar.

Este módulo agrupa la infraestructura común que comparten los cinco agentes
del sistema (Centralita, Bomberos, Sanitario, Policía, Servicios Municipales).
Es el ESQUELETO de la composición ADK + A2A descrita en doc/ARQUITECTURA.md §4.2:

    ┌──────────────────────────────────────┐
    │   Capa Transporte                    │   A2AStarletteApplication + uvicorn
    │   Capa Ejecución                     │   AgentExecutor (ADK ↔ A2A)
    │   Capa Razonamiento (preservada N2)  │   LlmAgent + FunctionTool + LLM
    │   Capa Dominio (preservada N1)       │   logica/*.py
    └──────────────────────────────────────┘

Autor(es): [Nombre del grupo]
Grupo: <denominación del grupo>
"""
from __future__ import annotations

import logging
import os
from pathlib import Path
from typing import Any

# NOTA: las importaciones reales de a2a-sdk y google-adk están comentadas
# para que el esqueleto no falle al importarse en una instalación incompleta.
# El grupo debe descomentarlas y completar la implementación.
#
# from a2a.server.apps import A2AStarletteApplication
# from a2a.server.executors import AgentExecutor
# from a2a.types import AgentCard
# from google.adk.agents import LlmAgent
# from google.adk.tools import FunctionTool

logger = logging.getLogger(__name__)


class BaseAgenteA2A:
    """Plantilla común a los cinco agentes A2A del sistema.

    Encapsula la composición LlmAgent (ADK) + AgentExecutor (puente ADK↔A2A)
    + A2AStarletteApplication (servidor HTTP). Cada agente concreto hereda
    de esta clase y aporta:
      • el rol (centralita, bomberos, sanitario, policia, municipal),
      • la lista de FunctionTool de su dominio (módulo herramientas/),
      • la instrucción de sistema (fichero prompts/{rol}.txt).

    Args:
        rol: identificador del agente (centralita | bomberos | …).
        host: IP donde escucha el servidor HTTP (IP del PC del aula
              para públicos, "127.0.0.1" para privados).
        puerto: puerto del agente dentro del bloque del grupo.
        ruta_card: ruta al fichero JSON de la tarjeta de agente
                   (None si el agente es privado y no se publica).
        config_llm: diccionario con `base_url` o `api_key_env` y `modelo`
                    del proveedor de LLM activo.

    Documentación de referencia:
        - doc/AGENTES_A2A.md §2-§6 — fichas de los cinco agentes.
        - doc/PROTOCOLO_A2A.md §2-§3 — operaciones JSON-RPC y ciclo de vida.
    """

    def __init__(
        self,
        rol: str,
        host: str,
        puerto: int,
        ruta_card: str | None,
        config_llm: dict[str, Any],
    ) -> None:
        self.rol = rol
        self.host = host
        self.puerto = puerto
        self.ruta_card = ruta_card
        self.config_llm = config_llm

        # TODO: cargar la instrucción de sistema desde prompts/{rol}.txt.
        # self.instruction = self._cargar_instruccion()

        # TODO: cargar las FunctionTool del módulo herramientas/{rol}.py.
        # self.tools = self._cargar_herramientas()

        # TODO: instanciar el LlmAgent (ADK).
        # self.llm_agent = LlmAgent(
        #     name=f"{rol}_villa_olivar",
        #     instruction=self.instruction,
        #     tools=self.tools,
        #     model=self._configurar_modelo(),
        # )

        # TODO: instanciar el AgentExecutor que traduce Tasks A2A ↔ Sesiones ADK.
        # self.executor = AgentExecutor(self.llm_agent)

        # TODO: cargar la tarjeta de agente (sólo si el agente es público).
        # self.agent_card = self._cargar_card() if ruta_card else None

        # TODO: construir el A2AStarletteApplication.
        # self.app = A2AStarletteApplication(
        #     executor=self.executor,
        #     agent_card=self.agent_card,
        # )

    # -------------------------------------------------------------------------
    # Métodos auxiliares (esqueleto — el grupo los implementa)
    # -------------------------------------------------------------------------

    def _cargar_instruccion(self) -> str:
        """Carga el fichero `prompts/{rol}.txt` como instruction del LlmAgent."""
        ruta = Path(f"prompts/{self.rol}.txt")
        contenido = ""
        if ruta.is_file():
            contenido = ruta.read_text(encoding="utf-8")
        return contenido

    def _cargar_card(self) -> dict[str, Any] | None:
        """Carga la tarjeta de agente desde el fichero JSON indicado."""
        # TODO: leer self.ruta_card como JSON y validar campos obligatorios
        # (name, description, url, version, capabilities, skills).
        resultado: dict[str, Any] | None = None
        return resultado

    def _configurar_modelo(self):
        """Configura el modelo LLM a partir de self.config_llm.

        Soporta los tres perfiles documentados en doc/ARQUITECTURA.md §5.3:
        - ollama_local      → http://localhost:11434
        - ollama_servidor   → http://sinbad2ia.ujaen.es:8050
        - gemini            → API de Gemini (requiere variable de entorno)
        """
        # TODO: instanciar el modelo a partir de self.config_llm.
        # Para Gemini, comprobar que existe la variable de entorno indicada
        # en api_key_env y abortar con mensaje claro si no se encuentra.
        modelo = None
        if "api_key_env" in self.config_llm:
            nombre_var = self.config_llm["api_key_env"]
            clave = os.environ.get(nombre_var, "")
            if not clave:
                raise RuntimeError(
                    f"Variable de entorno '{nombre_var}' no definida. "
                    f"Configura la clave de API antes de arrancar el agente."
                )
        return modelo

    # -------------------------------------------------------------------------
    # Ciclo de vida del agente
    # -------------------------------------------------------------------------

    async def arrancar(self) -> None:
        """Arranca el servidor HTTP A2A y, si es público, da de alta en el registro."""
        # TODO: lanzar uvicorn con self.app sobre (self.host, self.puerto).
        # TODO: si la visibilidad es pública, invocar al cliente del registro
        #       (descubrimiento/descubrimiento_a2a.py) para hacer POST /agentes
        #       y arrancar la tarea de heartbeat periódico.
        logger.info("Agente '%s' arrancado en %s:%d", self.rol, self.host, self.puerto)

    async def detener(self) -> None:
        """Detiene ordenadamente el agente y se da de baja del registro si procede."""
        # TODO: si la visibilidad es pública, invocar DELETE /agentes/{id}.
        # TODO: cerrar el servidor uvicorn limpiamente.
        logger.info("Agente '%s' detenido", self.rol)
