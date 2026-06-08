"""
Razonador LLM — Villa Olivar (Nivel 3).

Encapsula la inicialización y uso del LlmAgent de ADK para los
agentes del sistema. Cada agente crea una instancia en su __init__
y la usa para razonar sobre las alertas recibidas.

Autor(es): Javier Lara Gaitán (jlg00063@ujaen.es)
Grupo: LosXMPP
"""
import json
import logging
import os
from pathlib import Path

from google.adk.runners import Runner
from google.adk.sessions import InMemorySessionService
from google.genai.types import Content, Part

from contrato.informe_actuacion import InformeActuacion
from contrato.tipos import RolEspecialista

logger = logging.getLogger(__name__)


class RazonadorLLM:
    """
    Conecta el LlmAgent de ADK con el resto del agente A2A.

    Se crea en el __init__ de cada agente pasándole la especificación
    del agente (para leer el modelo y el prompt) y las herramientas
    ADK del rol correspondiente.
    """

    def __init__(self, especificacion, herramientas_adk):
        self._especificacion = especificacion
        self._herramientas_adk = herramientas_adk
        config_llm = especificacion.parametros.get("llm") or {}
        base_url = config_llm.get("base_url", "")
        modelo = config_llm.get("modelo", "")
        if base_url and modelo.startswith("ollama/"):
            os.environ["OLLAMA_API_BASE"] = base_url

    def leer_prompt(self, rol):
        """Lee el prompt del fichero prompts/<rol>.txt."""
        try:
            return Path(f"prompts/{rol}.txt").read_text(encoding="utf-8")
        except FileNotFoundError:
            logger.warning(f"[{rol}] No se encontró prompts/{rol}.txt, usando prompt genérico.")
            return f"Eres el agente {rol} de Villa Olivar."

    def configurar_modelo(self):
        """Devuelve el nombre del modelo configurado en agents.yaml."""
        config_llm = self._especificacion.parametros.get("llm") or {}
        modelo = config_llm.get("modelo", "gemini-2.0-flash")

        return modelo

    async def razonar(self, llm_agent, alerta, rol_especialista):
        """
        Ejecuta el LlmAgent de ADK con la alerta recibida y devuelve
        un InformeActuacion con lo que el LLM ha decidido hacer.

        La alerta se serializa al formato JSON que los prompts de cada
        agente esperan según sus ejemplos few-shot.
        """
        session_service = InMemorySessionService()
        session = await session_service.create_session(
            app_name=llm_agent.name,
            user_id=llm_agent.name,
            session_id=f"session_{llm_agent.name}",
        )
        runner = Runner(
            agent=llm_agent,
            app_name=llm_agent.name,
            session_service=session_service,
        )

        mensaje = json.dumps({
            "tipo_mensaje": "alerta_emergencia",
            "id_emergencia": str(alerta.id_emergencia),
            "tipo_emergencia": alerta.texto,
            "ubicacion": alerta.ubicacion.model_dump() if alerta.ubicacion else {},
            "prioridad": "alta",
            "descripcion": alerta.texto,
        }, ensure_ascii=False)

        contenido = Content(role="user", parts=[Part(text=mensaje)])
        respuesta_texto = ""

        async for evento in runner.run_async(
            user_id=llm_agent.name,
            session_id=session.id,
            new_message=contenido,
        ):
            if evento.is_final_response() and evento.content and evento.content.parts:
                respuesta_texto = evento.content.parts[0].text or ""

        logger.info("[%s] Respuesta LLM: %s", llm_agent.name.upper(), respuesta_texto or "(sin respuesta de texto)")

        try:
            texto_limpio = (
                respuesta_texto.strip()
                .removeprefix("```json")
                .removeprefix("```")
                .removesuffix("```")
                .strip()
            )
            datos = json.loads(texto_limpio)
        except Exception:
            logger.warning(f"[{llm_agent.name.upper()}] La respuesta no era JSON válido, usando valores por defecto.")
            datos = {}

        return InformeActuacion(
            rol=rol_especialista or RolEspecialista.MUNICIPAL,
            completado=bool(datos.get("completado", True)),
            acciones_realizadas=datos.get("acciones_realizadas") or [],
            recursos_empleados=datos.get("recursos_empleados") or [],
            observaciones=datos.get("observaciones") or datos.get("detalle") or respuesta_texto,
        )