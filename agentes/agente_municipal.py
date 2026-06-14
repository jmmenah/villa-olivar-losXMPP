import json
import logging
from datetime import datetime, timezone
from typing import Any, Optional

from google.adk.agents import LlmAgent
from google.adk.runners import Runner
from google.adk.sessions import InMemorySessionService
from google.genai.types import Content, Part


from factoria.agente_a2a import AgenteA2A, EspecificacionAgente


from contrato.agent_card import AgentCard, Habilidad, Capacidades
from contrato.alerta_emergencia import AlertaEmergencia
from contrato.informe_actuacion import InformeActuacion
from contrato.estado_agente import EstadoAgente
from contrato.tipos import RolEspecialista
from contrato.traza import RolAgente


from herramientas.herramientas_municipal import herramientas_municipal

logger = logging.getLogger(__name__)


class AgenteMunicipal(AgenteA2A):
    def __init__(self, especificacion: EspecificacionAgente):
        super().__init__(especificacion)
        self._llm: Optional[LlmAgent] = None
        self._session_service = InMemorySessionService()

        # Variables de estado
        self._estado_interno = "libre"
        self._emergencia_actual = None

    def _obtener_modelo(self) -> str:
        config_llm = self.especificacion.parametros.get("llm", {})
        perfil_activo = config_llm.get("perfil_activo", "gemini")
        return config_llm.get("perfiles", {}).get(perfil_activo, {}).get("modelo", "gemini/gemini-2.5-flash") # Por defecto gemini si no esta definido

    def _llm_agente(self) -> LlmAgent:
        if self._llm is None:

            try:
                with open("prompts/municipal.txt", "r", encoding="utf-8") as f:
                    prompt = f.read()
            except FileNotFoundError:
                prompt = "Eres el especialista Municipal..." # Prompt en caso de que no se encuentre

            self._llm = LlmAgent(
                name="municipal_villa_olivar",
                instruction=prompt,
                tools=herramientas_municipal,
                model=self._obtener_modelo(),
            )
        return self._llm

    def get_agent_card(self) -> AgentCard:
        host = self.especificacion.parametros.get("host", "127.0.0.1")

        puerto = self.especificacion.parametros.get("puerto", 8150)
        return AgentCard(
            name=self.especificacion.identificador,
            description="Especialista en Servicios Municipales",
            url=f"http://{host}:{puerto}",
            version="1.0.0",
            capabilities=Capacidades(),
            skills=[Habilidad(
                id="infraestructura",
                name="Infraestructura y Logística",
                description="Provee maquinaria pesada, señalización y refugio temporal.",
                tags=["logistica", "maquinaria", "señalizacion", "refugio"]
            )]
        )


    async def _procesar_tasks_send(self, parametros: dict[str, Any], id_jsonrpc: Any) -> dict[str, Any]:
        try:
            # Primero extraer los datos de la subtarea de la centralita
            parte_datos = parametros.get("message", {}).get("parts", [])[0].get("data", {})
            alerta = AlertaEmergencia.model_validate(parte_datos)

            # Bloquear agente para poder consultar el estado
            self._estado_interno = "ocupado"
            self._emergencia_actual = alerta.id_emergencia

            # Con el LLM razona como debe actuar ante la emergencia
            agent = self._llm_agente()
            runner = Runner(agent=agent, session_service=self._session_service)
            mensaje = f"Actúa ante la siguiente emergencia y valora si es necesaria infraestructura o limpieza:\n{alerta.texto}"
            contenido = Content(role="user", parts=[Part(text=mensaje)])
            respuesta_texto = ""

            async for evento in runner.run_async(user_id="municipal_user", session_id=str(alerta.id_emergencia),
                                                 new_message=contenido):
                if hasattr(evento, "is_final_response") and evento.is_final_response():
                    if evento.content and evento.content.parts:
                        respuesta_texto = evento.content.parts[0].text or ""

            # Extraer el json generado por el llm
            try:
                texto_limpio = respuesta_texto.strip().removeprefix("```json").removeprefix("```").removesuffix("```").strip()
                datos = json.loads(texto_limpio)
            except Exception:
                datos = {}

            # Después, crear el informeActuación
            informe = InformeActuacion(
                rol=RolEspecialista.MUNICIPAL,
                completado=bool(datos.get("completado", True)),
                acciones_realizadas=["Intervención de servicios municipales completada"],
                observaciones=datos.get("observaciones", "Sin incidencias adicionales")
            )

            logger.info(f"[MUNICIPAL]  Informe generado, completado={informe.completado}")

            # Liberar agente
            self._estado_interno = "libre"
            self._emergencia_actual = None

            # Devolver usando la factoría
            return self._cuerpo_jsonrpc_completado(id_jsonrpc, str(alerta.id_emergencia), informe)

        except Exception as e:
            logger.error(f"[MUNICIPAL] Error procesando tarea: {e}")
            self._estado_interno = "libre"
            self._emergencia_actual = None
            return self._cuerpo_jsonrpc_failed(id_jsonrpc, "desconocida", str(e))

    # Consultar estado
    async def _procesar_consulta_estado(self, parametros: dict[str, Any], id_jsonrpc: Any) -> dict[str, Any]:
        """Devuelve el estado del agente de manera unificada para el coordinador."""
        estado = EstadoAgente(
            agente_id=self.especificacion.identificador,
            rol=RolAgente.MUNICIPAL,
            estado=self._estado_interno,
            emergencia_actual=self._emergencia_actual,
            momento=datetime.now(timezone.utc)
        )
        return {
            "jsonrpc": "2.0",
            "id": id_jsonrpc,
            "result": estado.model_dump(mode="json")
        }