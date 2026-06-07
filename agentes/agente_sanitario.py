"""
Agente Sanitario — Villa Olivar (Nivel 3).

Autor(es): Javier Lara Gaitán (jlg00063@ujaen.es)
Grupo: LosXMPP
"""
import logging
from datetime import datetime, timezone

from google.adk.agents import LlmAgent

from agentes.base_agente_a2a import BaseAgenteA2A, EspecificacionAgente
from agentes.razonador_llm import RazonadorLLM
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
        self._llm = LlmAgent(
            name="sanitario_villa_olivar",
            instruction=self._razonador.leer_prompt("sanitario"),
            tools=herramientas_sanitario,
            model=self._razonador.configurar_modelo(),
        )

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
        actuacion = await self._razonador.razonar(self._llm, alerta, RolEspecialista.SANITARIO)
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