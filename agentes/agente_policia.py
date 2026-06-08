"""
Agente Policía — Villa Olivar (Nivel 3).

Autor(es): Javier Lara Gaitán (jlg00063@red.ujaen.es)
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
from herramientas.herramientas_policia import herramientas_policia

logger = logging.getLogger(__name__)


class AgentePolicia(BaseAgenteA2A):

    def __init__(self, especificacion):
        super().__init__(especificacion)
        self._razonador = RazonadorLLM(especificacion, herramientas_policia)
        self._llm: Optional[LlmAgent] = None

    def _llm_agente(self) -> LlmAgent:
        if self._llm is None:
            self._llm = LlmAgent(
                name="policia_villa_olivar",
                instruction=self._razonador.leer_prompt("policia"),
                tools=herramientas_policia,
                model=self._razonador.configurar_modelo(),
            )
        return self._llm

    def construir_agent_card(self):
        return AgentCard(
            name=self.especificacion.identificador,
            description="Agente especialista en seguridad pública: establecimiento de perímetros, control de accesos, gestión de tráfico y protección de la zona de emergencia.",
            url=self._url_publica(),
            version="1.0.0",
            skills=[
                Habilidad(
                    id="establecer_perimetro",
                    name="Establecimiento de perímetro",
                    description="Define y establece un perímetro de seguridad alrededor de la zona de emergencia.",
                    tags=["seguridad", "perimetro", "control", "acceso"],
                ),
                Habilidad(
                    id="gestionar_trafico",
                    name="Gestión de tráfico",
                    description="Planifica desvíos de tráfico y carriles de emergencia.",
                    tags=["trafico", "desvio", "ruta", "emergencia"],
                ),
                Habilidad(
                    id="coordinar_evacuacion_civil",
                    name="Evacuación civil",
                    description="Coordina la evacuación de civiles de la zona afectada.",
                    tags=["evacuacion", "civiles", "reunion", "seguridad"],
                ),
            ],
        )

    async def manejar_alerta(self, alerta):
        logger.info("[POLICIA] ► Alerta recibida | hito=%s | %s", alerta.hito_evaluado or "-", alerta.texto)
        actuacion = await self._razonador.razonar(self._llm_agente(), alerta, RolEspecialista.POLICIA)
        logger.info("[POLICIA] ◄ Informe | completado=%s | %s", actuacion.completado, actuacion.observaciones or "")
        return InformeResolucion(
            id_emergencia=alerta.id_emergencia,
            tipo_emergencia=TipoEmergencia.OTRO,
            prioridad=Prioridad.MEDIA,
            ubicacion=alerta.ubicacion,
            informes_especialistas=[actuacion],
            estado_final=EstadoFinal.RESUELTA if actuacion.completado else EstadoFinal.PARCIAL,
            resumen=actuacion.observaciones or "Intervención policial completada.",
            traza_participacion=[
                EventoTraza(
                    instante=datetime.now(timezone.utc),
                    agente_id=self.especificacion.identificador,
                    rol=RolAgente.POLICIA,
                    visibilidad=VisibilidadAgente(self.especificacion.visibilidad),
                    accion="manejar_alerta",
                    detalle=f"Emergencia {alerta.id_emergencia} atendida por policía.",
                )
            ],
        )