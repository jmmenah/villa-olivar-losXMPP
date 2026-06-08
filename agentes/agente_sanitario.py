"""
Agente Sanitario — Villa Olivar (Nivel 3).

Autor(es): Javier Lara Gaitán (jlg00063@ujaen.es), Juan Manuel Mena Hernández (jmmh0005@red.ujaen.es)
Grupo: LosXMPP
"""
import asyncio
import logging
from datetime import datetime, timezone
from typing import Optional

from google.adk.agents import LlmAgent

from agentes.base_agente_a2a import BaseAgenteA2A, EspecificacionAgente
from agentes.razonador_llm import RazonadorLLM
from descubrimiento.cliente_registro import ClienteRegistro
from contrato.agent_card import AgentCard, Habilidad
from contrato.alerta_emergencia import AlertaEmergencia
from contrato.informe_resolucion import InformeResolucion
from contrato.tipos import RolEspecialista, EstadoFinal, TipoEmergencia, Prioridad
from contrato.traza import EventoTraza, RolAgente, VisibilidadAgente
from herramientas.herramientas_sanitario import herramientas_sanitario

logger = logging.getLogger(__name__)


class AgenteSanitario(BaseAgenteA2A):

    def __init__(self, especificacion):
        super().__init__(especificacion)
        self._razonador = RazonadorLLM(especificacion, herramientas_sanitario)
        self._llm: Optional[LlmAgent] = None
        self._cliente_registro: Optional[ClienteRegistro] = None

    def _llm_agente(self) -> LlmAgent:
        if self._llm is None:
            self._llm = LlmAgent(
                name="sanitario_villa_olivar",
                instruction=self._razonador.leer_prompt("sanitario"),
                tools=herramientas_sanitario,
                model=self._razonador.configurar_modelo(),
            )
        return self._llm

    async def arrancar(self) -> None:
        await super().arrancar()
        cfg = self.especificacion.parametros.get("registro") or {}
        if cfg.get("base_url"):
            self._cliente_registro = ClienteRegistro(
                base_url=cfg["base_url"],
                proyecto=cfg.get("proyecto", ""),
                nombre_agente=self.especificacion.identificador,
                heartbeat_segundos=cfg.get("heartbeat_segundos", 30),
                timeout_segundos=cfg.get("tiempo_espera_segundos", 5),
            )
            try:
                url = self._url_publica()
                await self._cliente_registro.alta(
                    grupo=cfg.get("grupo", ""),
                    rol=self.especificacion.rol,
                    url_a2a=url,
                    url_agent_card=f"{url}/.well-known/agent.json",
                )
                await self._cliente_registro.arrancar_heartbeats()
            except asyncio.CancelledError:
                raise
            except Exception:
                logger.exception("[SANITARIO] Registro REST no disponible; el agente sigue operativo.")

    async def detener(self) -> None:
        if self._cliente_registro is not None:
            try:
                await self._cliente_registro.parar_heartbeats()
                await self._cliente_registro.baja()
                await self._cliente_registro.aclose()
            except Exception:
                logger.exception("[SANITARIO] Error al darse de baja del registro REST.")
            self._cliente_registro = None
        await super().detener()

    def construir_agent_card(self):
        return AgentCard(
            name=self.especificacion.identificador,
            description="Agente especialista en atención sanitaria: triaje de víctimas, atención in situ, evacuación y coordinación de recursos médicos.",
            url=self._url_publica(),
            version="1.0.0",
            skills=[
                Habilidad(
                    id="calcular_triaje",
                    name="Triaje de víctimas",
                    description="Clasifica víctimas según gravedad y prioriza la atención médica.",
                    tags=["sanitario", "triaje", "victimas", "clasificacion"],
                ),
                Habilidad(
                    id="gestionar_evacuacion",
                    name="Gestión de evacuación sanitaria",
                    description="Planifica la evacuación de heridos: ambulancias, hospitales y rutas.",
                    tags=["evacuacion", "ambulancia", "hospital", "transporte"],
                ),
                Habilidad(
                    id="evaluar_riesgo_sanitario",
                    name="Evaluación de riesgo sanitario",
                    description="Evalúa riesgos sanitarios derivados de la emergencia.",
                    tags=["riesgo", "sanitario", "toxico", "descontaminacion"],
                ),
            ],
        )

    async def manejar_alerta(self, alerta):
        logger.info("[SANITARIO] ► Alerta recibida | hito=%s | %s", alerta.hito_evaluado or "-", alerta.texto)
        actuacion = await self._razonador.razonar(self._llm_agente(), alerta, RolEspecialista.SANITARIO)
        logger.info("[SANITARIO] ◄ Informe | completado=%s | %s", actuacion.completado, actuacion.observaciones or "")
        return InformeResolucion(
            id_emergencia=alerta.id_emergencia,
            tipo_emergencia=TipoEmergencia.OTRO,
            prioridad=Prioridad.MEDIA,
            ubicacion=alerta.ubicacion,
            informes_especialistas=[actuacion],
            estado_final=EstadoFinal.RESUELTA if actuacion.completado else EstadoFinal.PARCIAL,
            resumen=actuacion.observaciones or "Atención sanitaria completada.",
            traza_participacion=[
                EventoTraza(
                    instante=datetime.now(timezone.utc),
                    agente_id=self.especificacion.identificador,
                    rol=RolAgente.SANITARIO,
                    visibilidad=VisibilidadAgente(self.especificacion.visibilidad),
                    accion="manejar_alerta",
                    detalle=f"Emergencia {alerta.id_emergencia} atendida por sanitario.",
                )
            ],
        )