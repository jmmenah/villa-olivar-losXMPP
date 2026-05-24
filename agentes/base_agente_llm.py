import json
import logging
from pathlib import Path
from typing import Any

from spade.message import Message
from spade.template import Template
from spade.behaviour import CyclicBehaviour
from spade_llm import LLMAgent, LLMProvider
from spade_llm.tools.llm_tool import LLMTool

from ontologia.modelos_compartidos import EstadoAgente

logger = logging.getLogger(__name__)

class AgenteVillaOlivarLLM(LLMAgent):
    """
    Clase base para todos los agentes del Nivel 2.
    Hereda de LLMAgent (SPADE-LLM) y centraliza la configuración del LLM, 
    los prompts y la comunicación con el supervisor.
    """
    def __init__(self, jid: str, password: str, rol: str, config_llm: dict[str, Any], *args, **kwargs):
        self.rol = rol
        
        ruta_prompt = Path(f"prompts/{self.rol}.txt")
        try:
            system_prompt = ruta_prompt.read_text(encoding="utf-8")
        except FileNotFoundError:
            logger.warning(f"No se encontró el prompt para {self.rol} en {ruta_prompt}.")
            system_prompt = f"Eres el agente {self.rol} de Villa Olivar."

        modelo = config_llm.get("modelo", "llama3.2:3b")
        proveedor = LLMProvider.create_ollama(model=modelo)

        super().__init__(
            jid=jid,
            password=password,
            provider=proveedor,
            system_prompt=system_prompt,
            *args,
            **kwargs
        )

    async def setup(self):
        """Inicialización del agente."""
        logger.info(f"Agente {self.name} (Rol: {self.rol}) iniciando con LLM...")
        
        # 4. Comportamiento para responder a las consultas de estado del supervisor
        plantilla_supervisor = Template()
        plantilla_supervisor.set_metadata("performative", "query-ref")
        self.add_behaviour(self.ResponderSupervisorBehaviour(), plantilla_supervisor)

    async def llm_chat(self, mensaje: str) -> str:
        """
        Envía un texto al LLM y devuelve su respuesta.
        Esta es la función que usarán los comportamientos (behaviours) de los 
        demás agentes para delegar la toma de decisiones.
        """
        if hasattr(self, "prompt"):
            respuesta = await self.prompt(mensaje)
        elif hasattr(self, "chat"):
            respuesta = await self.chat(mensaje)
        elif hasattr(self.provider, "chat"):
            respuesta = await self.provider.chat(mensaje)
        else:
            raise NotImplementedError("No se encontró el método de generación de texto en la versión actual de SPADE-LLM.")
            
        return respuesta

    @staticmethod
    def adaptar_herramienta_adk(herramienta_adk: Any) -> LLMTool:
        """
        Convierte un FunctionTool de ADK en un LLMTool compatible con SPADE-LLM.
        Extrae nombre, descripción, esquema JSON de los parámetros y la función original.
        """
        esquema_parametros = {}
        if hasattr(herramienta_adk, "tool_def"):
            esquema_parametros = herramienta_adk.tool_def.get("function", {}).get("parameters", {})
        elif hasattr(herramienta_adk, "parameters"):
            esquema_parametros = herramienta_adk.parameters

        return LLMTool(
            name=herramienta_adk.name,
            description=herramienta_adk.description,
            parameters=esquema_parametros,
            func=herramienta_adk.func
        )

    class ResponderSupervisorBehaviour(CyclicBehaviour):
        """Comportamiento para responder al protocolo ConsultaEstado del supervisor."""
        async def run(self):
            mensaje = await self.receive(timeout=10)
            if mensaje:
                try:
                    contenido = json.loads(mensaje.body)
                    if contenido.get("tipo_mensaje") == "consulta_estado":
                        
                        estado = EstadoAgente(
                            agente=self.agent.rol,
                            estado="activo",
                            detalle="Agente LLM operativo y a la escucha."
                        )
                        
                        respuesta = Message(to=str(mensaje.sender))
                        respuesta.set_metadata("performative", "inform")
                        respuesta.body = estado.model_dump_json()
                        
                        await self.send(respuesta)
                except json.JSONDecodeError:
                    pass