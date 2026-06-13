import asyncio
import json
import logging
from datetime import datetime, timezone
from typing import Any, Optional
import aiohttp

from google.adk.agents import LlmAgent
from google.adk.runners import Runner
from google.adk.sessions import InMemorySessionService
from google.genai.types import Content, Part

from factoria.agente_a2a import AgenteA2A, EspecificacionAgente
from descubrimiento.descubrimiento_a2a import DescubridorA2A

from contrato.agent_card import AgentCard, Habilidad, Capacidades
from contrato.alerta_emergencia import AlertaEmergencia
from contrato.informe_actuacion import InformeActuacion
from contrato.informe_resolucion import InformeResolucion
from contrato.estado_agente import EstadoAgente
from contrato.consulta_estado import ConsultaEstado
from contrato.tipos import EstadoFinal, Prioridad, RolEspecialista, TipoEmergencia
from contrato.traza import EventoTraza, RolAgente, VisibilidadAgente

from herramientas.herramientas_centralita import herramientas_centralita

logger = logging.getLogger(__name__)

class AgenteCentralita(AgenteA2A):
    def __init__(self, especificacion: EspecificacionAgente):
        super().__init__(especificacion)
        self._llm: Optional[LlmAgent] = None
        self._session_service = InMemorySessionService()
        self._estado_interno = "libre"
        self._emergencia_actual = None

        # Iniciar descubridor
        url_registro = self.especificacion.parametros.get("registro", {}).get("base_url", "http://localhost:8020")
        self._descubridor = DescubridorA2A(registro_url=url_registro)

    def _obtener_modelo(self) -> str:
        config_llm = self.especificacion.parametros.get("llm", {})
        perfil_activo = config_llm.get("perfil_activo", "gemini")
        return config_llm.get("perfiles", {}).get(perfil_activo, {}).get("modelo", "gemini/gemini-2.5-flash")

    def _llm_agente(self) -> LlmAgent:
        if self._llm is None:
            self._llm = LlmAgent(
                name="centralita_villa_olivar",
                instruction="Eres la Centralita 112. Devuelve un JSON con 'tipo_emergencia', 'prioridad' y una lista de 'servicios' necesarios.",
                tools=herramientas_centralita,
                model=self._obtener_modelo(),
            )
        return self._llm

    async def _razonar(self, alerta: AlertaEmergencia) -> dict:
        agent = self._llm_agente()
        runner = Runner(agent=agent, session_service=self._session_service)
        mensaje = f"Alerta recibida:\n{alerta.texto}"
        contenido = Content(role="user", parts=[Part(text=mensaje)])
        respuesta_texto = ""

        try:
            async for evento in runner.run_async(user_id="centralita_user", session_id=str(alerta.id_emergencia), new_message=contenido):
                if hasattr(evento, "is_final_response") and evento.is_final_response():
                    if evento.content and evento.content.parts:
                        respuesta_texto = evento.content.parts[0].text or ""

            texto_limpio = respuesta_texto.strip().removeprefix("```json").removeprefix("```").removesuffix("```").strip()
            return json.loads(texto_limpio)
        except Exception as e:
            return {"tipo_emergencia": "otro", "prioridad": "media", "servicios": []}

    def get_agent_card(self) -> AgentCard:
        host = self.especificacion.parametros.get("host", "127.0.0.1")
        puerto = self.especificacion.parametros.get("puerto", 8110)
        return AgentCard(
            name=self.especificacion.identificador,
            description="Centralita 112 del sistema Villa Olivar",
            url=f"http://{host}:{puerto}",
            version="1.0.0",
            capabilities=Capacidades(),
            skills=[Habilidad(id="clasificar", name="Clasificación", description="Despacha alertas mediante Contract Net")]
        )


    async def _procesar_tasks_send(self, parametros: dict[str, Any], id_jsonrpc: Any) -> dict[str, Any]:
        try:
            parte_datos = parametros.get("message", {}).get("parts", [])[0].get("data", {})
            alerta = AlertaEmergencia.model_validate(parte_datos)

            self._estado_interno = "ocupado"
            self._emergencia_actual = alerta.id_emergencia
            traza = []
            ahora = lambda: datetime.now(timezone.utc)

            traza.append(EventoTraza(
                instante=ahora(), agente_id=self.especificacion.identificador, rol=RolAgente.CENTRALITA,
                visibilidad=VisibilidadAgente(self.especificacion.visibilidad), accion="recibir_alerta", detalle=f"Alerta recibida: {alerta.texto}"
            ))

            datos_clas = await self._razonar(alerta)

            try: tipo_em = TipoEmergencia(datos_clas.get("tipo_emergencia", "otro"))
            except ValueError: tipo_em = TipoEmergencia.OTRO
            try: prioridad = Prioridad(datos_clas.get("prioridad", "media"))
            except ValueError: prioridad = Prioridad.MEDIA

            servicios_necesarios = datos_clas.get("servicios", [])

            traza.append(EventoTraza(
                instante=ahora(), agente_id=self.especificacion.identificador, rol=RolAgente.CENTRALITA,
                visibilidad=VisibilidadAgente(self.especificacion.visibilidad), accion="clasificar_emergencia",
                detalle=f"Tipo: {tipo_em.value}, Prioridad: {prioridad.value}, Servicios: {servicios_necesarios}"
            ))

            payload_base = {"message": {"parts": [{"type": "data", "data": alerta.model_dump(mode="json")}]}}

            # Contract Net para todos los servicios
            tareas_despacho = [self._ejecutar_contract_net(servicio, alerta, payload_base, traza) for servicio in servicios_necesarios]
            resultados = await asyncio.gather(*tareas_despacho, return_exceptions=True)
            informes_especialistas = [r for r in resultados if isinstance(r, InformeActuacion)]

            estado_final = EstadoFinal.RESUELTA if informes_especialistas and all(i.completado for i in informes_especialistas) else EstadoFinal.PARCIAL if informes_especialistas else EstadoFinal.NO_RESUELTA
            resumen = "; ".join(f"{inf.rol.value}: {'OK' if inf.completado else 'FALLO'}" for inf in informes_especialistas) or "Sin informes de especialistas."

            traza.append(EventoTraza(
                instante=ahora(), agente_id=self.especificacion.identificador, rol=RolAgente.CENTRALITA,
                visibilidad=VisibilidadAgente(self.especificacion.visibilidad), accion="cerrar_emergencia", detalle=f"Estado final: {estado_final.value}"
            ))

            informe_resolucion = InformeResolucion(
                id_emergencia=alerta.id_emergencia, tipo_emergencia=tipo_em, prioridad=prioridad,
                ubicacion=alerta.ubicacion, informes_especialistas=informes_especialistas,
                estado_final=estado_final, resumen=resumen, traza_participacion=traza
            )

            self._estado_interno = "libre"
            self._emergencia_actual = None

            return self._cuerpo_jsonrpc_completado(id_jsonrpc, str(alerta.id_emergencia), informe_resolucion)

        except Exception as e:
            self._estado_interno = "libre"
            self._emergencia_actual = None
            return self._cuerpo_jsonrpc_failed(id_jsonrpc, "desconocida", f"Error interno: {str(e)}")


    async def _ejecutar_contract_net(self, servicio: str, alerta: AlertaEmergencia, payload_base: dict, traza: list):
        ahora = lambda: datetime.now(timezone.utc)
        urls_candidatas = []

        urls_locales = self.especificacion.parametros.get("privados", {})
        urls_publicas = self.especificacion.parametros.get("publicos_propios", {})

        if servicio in urls_locales: urls_candidatas.append(urls_locales[servicio])
        elif servicio in urls_publicas: urls_candidatas.append(urls_publicas[servicio])

        try:
            urls_descubiertas = await self._descubridor.descubrir_especialistas_globales(servicio)
            for u in urls_descubiertas:
                if u not in urls_candidatas: urls_candidatas.append(u)
        except Exception:
            pass

        if not urls_candidatas:
            return None

        payload_cfp = dict(payload_base)
        payload_cfp["type"] = "cfp"

        cuerpo_rpc = {"jsonrpc": "2.0", "id": f"cfp_{servicio}_{alerta.id_emergencia}", "method": "tasks/send", "params": payload_cfp}

        async def _enviar_cfp(url):
            try:
                async with aiohttp.ClientSession() as session:
                    async with session.post(url, json=cuerpo_rpc, timeout=aiohttp.ClientTimeout(total=400)) as resp:
                        if resp.status == 200:
                            return url, await resp.json()
            except Exception: pass
            return url, None

        resultados_cfp = await asyncio.gather(*[_enviar_cfp(u) for u in urls_candidatas])
        candidatos_validos = [(u, d) for u, d in resultados_cfp if d and "error" not in d]

        if not candidatos_validos: return None

        ganador_url, ganador_data = candidatos_validos[0]
        perdedores_urls = [u for u, _ in candidatos_validos[1:]]

        traza.append(EventoTraza(
            instante=ahora(), agente_id=self.especificacion.identificador, rol=RolAgente.CENTRALITA,
            visibilidad=VisibilidadAgente(self.especificacion.visibilidad), accion="adjudicar_contract_net",
            detalle=f"Asignado a {ganador_url}. Descartados: {len(perdedores_urls)}"
        ))

        if perdedores_urls:
            cuerpo_cancel = {"jsonrpc": "2.0", "id": f"cancel_{servicio}", "method": "tasks/cancel", "params": {"task_id": str(alerta.id_emergencia)}}
            async def _enviar_cancel(url):
                try:
                    async with aiohttp.ClientSession() as session:
                        await session.post(url, json=cuerpo_cancel, timeout=10)
                except Exception: pass
            await asyncio.gather(*[_enviar_cancel(u) for u in perdedores_urls])

        artifacts = ganador_data.get("result", {}).get("artifacts", [])
        informe = None
        if artifacts:
            parte = next((p for p in artifacts[0].get("parts", []) if p.get("type") == "data"), None)
            if parte:
                try: informe = InformeActuacion.model_validate(parte["data"])
                except Exception: pass

        if not informe:
            rol_enum = RolEspecialista(servicio) if servicio in [e.value for e in RolEspecialista] else RolEspecialista.MUNICIPAL
            informe = InformeActuacion(rol=rol_enum, completado=True, observaciones=f"Completado por {ganador_url}")

        return informe


    async def _procesar_consulta_estado(self, parametros: dict[str, Any], id_jsonrpc: Any) -> dict[str, Any]:
        estado = EstadoAgente(
            agente_id=self.especificacion.identificador, rol=RolAgente.CENTRALITA,
            estado=self._estado_interno, emergencia_actual=self._emergencia_actual, momento=datetime.now(timezone.utc)
        )
        return {"jsonrpc": "2.0", "id": id_jsonrpc, "result": estado.model_dump(mode="json")}