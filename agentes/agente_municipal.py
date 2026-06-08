"""
Agente Municipal — Villa Olivar (Nivel 3).

Autor(es): Javier Lara Gaitán (jlg00063@ujaen.es)
Grupo: LosXMPP
"""
import logging
from datetime import datetime, timezone
from typing import Optional

from google.adk.agents import LlmAgent

from agentes.base_agente_a2a import BaseAgenteA2A, EspecificacionAgente
from agentes.razonador_llm import RazonadorLLM
from contrato.agent_card import AgentCard, Habilidad
from contrato.alerta_emergencia import AlertaEmergencia
from contrato.informe_resolucion import InformeResolucion
from contrato.tipos import RolEspecialista, EstadoFinal, TipoEmergencia, Prioridad
from contrato.traza import EventoTraza, RolAgente, VisibilidadAgente
from herramientas.herramientas_municipal import herramientas_municipal

logger = logging.getLogger(__name__)


class AgenteMunicipal(BaseAgenteA2A):

    def __init__(self, especificacion):
        super().__init__(especificacion)
        self._razonador = RazonadorLLM(especificacion, herramientas_municipal)
        self._llm: Optional[LlmAgent] = None

    def _llm_agente(self) -> LlmAgent:
        if self._llm is None:
            self._llm = LlmAgent(
                name="municipal_villa_olivar",
                instruction=self._razonador.leer_prompt("municipal"),
                tools=herramientas_municipal,
                model=self._razonador.configurar_modelo(),
            )
        return self._llm

    def construir_agent_card(self):
        return AgentCard(
            name=self.especificacion.identificador,
            description="Agente de Servicios Municipales: gestión de infraestructuras, cortes de suministros, limpieza de zonas afectadas y apoyo logístico.",
            url=self._url_publica(),
            version="1.0.0",
            skills=[
                Habilidad(
                    id="gestionar_suministros",
                    name="Gestión de suministros",
                    description="Coordina cortes y restauración de suministros en la zona afectada.",
                    tags=["suministros", "agua", "gas", "electricidad", "corte"],
                ),
                Habilidad(
                    id="planificar_limpieza",
                    name="Planificación de limpieza",
                    description="Planifica la limpieza y descontaminación de la zona afectada.",
                    tags=["limpieza", "descontaminacion", "residuos", "restauracion"],
                ),
                Habilidad(
                    id="apoyo_logistico",
                    name="Apoyo logístico",
                    description="Proporciona maquinaria pesada, señalización y refugio temporal.",
                    tags=["logistica", "maquinaria", "señalizacion", "refugio"],
                ),
            ],
        )

    async def manejar_alerta(self, alerta):
        logger.info("[MUNICIPAL] ► Alerta recibida | hito=%s | %s", alerta.hito_evaluado or "-", alerta.texto)
        actuacion = await self._razonador.razonar(self._llm_agente(), alerta, RolEspecialista.MUNICIPAL)
        logger.info("[MUNICIPAL] ◄ Informe | completado=%s | %s", actuacion.completado, actuacion.observaciones or "")
        return InformeResolucion(
            id_emergencia=alerta.id_emergencia,
            tipo_emergencia=TipoEmergencia.OTRO,
            prioridad=Prioridad.MEDIA,
            ubicacion=alerta.ubicacion,
            informes_especialistas=[actuacion],
            estado_final=EstadoFinal.RESUELTA if actuacion.completado else EstadoFinal.PARCIAL,
            resumen=actuacion.observaciones or "Servicios municipales completados.",
            traza_participacion=[
                EventoTraza(
                    instante=datetime.now(timezone.utc),
                    agente_id=self.especificacion.identificador,
                    rol=RolAgente.MUNICIPAL,
                    visibilidad=VisibilidadAgente(self.especificacion.visibilidad),
                    accion="manejar_alerta",
                    detalle=f"Emergencia {alerta.id_emergencia} atendida por municipal.",
                )
            ],
        )