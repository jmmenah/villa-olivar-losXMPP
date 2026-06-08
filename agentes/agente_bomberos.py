"""
Agente Bomberos — Villa Olivar (Nivel 3).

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
from herramientas.herramientas_bomberos import herramientas_bomberos

logger = logging.getLogger(__name__)


class AgenteBomberos(BaseAgenteA2A):

    def __init__(self, especificacion):
        super().__init__(especificacion)
        self._razonador = RazonadorLLM(especificacion, herramientas_bomberos)
        self._llm: Optional[LlmAgent] = None
        self._cliente_registro: Optional[ClienteRegistro] = None

    def _llm_agente(self) -> LlmAgent:
        if self._llm is None:
            self._llm = LlmAgent(
                name="bomberos_villa_olivar",
                instruction=self._razonador.leer_prompt("bomberos"),
                tools=herramientas_bomberos,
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
                logger.exception("[BOMBEROS] Registro REST no disponible; el agente sigue operativo.")

    async def detener(self) -> None:
        if self._cliente_registro is not None:
            try:
                await self._cliente_registro.parar_heartbeats()
                await self._cliente_registro.baja()
                await self._cliente_registro.aclose()
            except Exception:
                logger.exception("[BOMBEROS] Error al darse de baja del registro REST.")
            self._cliente_registro = None
        await super().detener()

    def construir_agent_card(self):
        return AgentCard(
            name=self.especificacion.identificador,
            description="Agente especialista en extinción de incendios, control de derrames químicos y operaciones de rescate.",
            url=self._url_publica(),
            version="1.0.0",
            skills=[
                Habilidad(
                    id="evaluar_riesgo",
                    name="Evaluación de riesgo",
                    description="Evalúa el nivel de riesgo de un incidente considerando materiales, extensión y proximidad a población.",
                    tags=["emergencia", "riesgo", "evaluacion", "incendio", "derrame"],
                ),
                Habilidad(
                    id="planificar_intervencion",
                    name="Planificación de intervención",
                    description="Diseña un plan de intervención incluyendo recursos, rutas y estrategia de extinción.",
                    tags=["intervencion", "planificacion", "extincion", "contencion"],
                ),
                Habilidad(
                    id="solicitar_recurso",
                    name="Solicitud de recursos",
                    description="Gestiona peticiones de recursos a otros agentes.",
                    tags=["recursos", "coordinacion", "apoyo"],
                ),
            ],
        )

    async def manejar_alerta(self, alerta):
        logger.info("[BOMBEROS] ► Alerta recibida | hito=%s | %s", alerta.hito_evaluado or "-", alerta.texto)
        actuacion = await self._razonador.razonar(self._llm_agente(), alerta, RolEspecialista.BOMBEROS)
        logger.info("[BOMBEROS] ◄ Informe | completado=%s | %s", actuacion.completado, actuacion.observaciones or "")
        return InformeResolucion(
            id_emergencia=alerta.id_emergencia,
            tipo_emergencia=TipoEmergencia.OTRO,
            prioridad=Prioridad.MEDIA,
            ubicacion=alerta.ubicacion,
            informes_especialistas=[actuacion],
            estado_final=EstadoFinal.RESUELTA if actuacion.completado else EstadoFinal.PARCIAL,
            resumen=actuacion.observaciones or "Intervención de bomberos completada.",
            traza_participacion=[
                EventoTraza(
                    instante=datetime.now(timezone.utc),
                    agente_id=self.especificacion.identificador,
                    rol=RolAgente.BOMBEROS,
                    visibilidad=VisibilidadAgente(self.especificacion.visibilidad),
                    accion="manejar_alerta",
                    detalle=f"Emergencia {alerta.id_emergencia} atendida por bomberos.",
                )
            ],
        )