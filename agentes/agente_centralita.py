"""
Agente Centralita — Villa Olivar (Nivel 3).

Autor(es): Javier Lara Gaitán (jlg00063@ujaen.es)
Grupo: LosXMPP
"""
import asyncio
import json
import logging
from datetime import datetime, timezone

import aiohttp
from google.adk.agents import LlmAgent

from agentes.base_agente_a2a import BaseAgenteA2A, EspecificacionAgente
from agentes.razonador_llm import RazonadorLLM
from contrato.agent_card import AgentCard, Habilidad
from contrato.alerta_emergencia import AlertaEmergencia
from contrato.informe_actuacion import InformeActuacion
from contrato.informe_resolucion import InformeResolucion
from contrato.traza import EventoTraza, RolAgente, VisibilidadAgente
from contrato.tipos import EstadoFinal, Prioridad, TipoEmergencia
from herramientas.herramientas_centralita import herramientas_centralita

logger = logging.getLogger(__name__)


class AgenteCentralita(BaseAgenteA2A):

    def __init__(self, especificacion):
        super().__init__(especificacion)
        self._razonador = RazonadorLLM(especificacion, herramientas_centralita)
        self._llm = LlmAgent(
            name="centralita_villa_olivar",
            instruction=self._razonador.leer_prompt("centralita"),
            tools=herramientas_centralita,
            model=self._razonador.configurar_modelo(),
        )

        self._urls_especialistas = especificacion.parametros.get("privados") or {}

    def construir_agent_card(self):
        return AgentCard(
            name=self.especificacion.identificador,
            description="Centralita 112 del sistema de emergencias de Villa Olivar. Recibe alertas, clasifica según tipo y prioridad, despacha a especialistas y coordina la respuesta multiagente.",
            url=self._url_publica(),
            version="1.0.0",
            skills=[
                Habilidad(
                    id="clasificar_emergencia",
                    name="Clasificación de emergencias",
                    description="Analiza una alerta y determina tipo, prioridad y especialistas necesarios.",
                    tags=["emergencia", "clasificacion", "triaje", "prioridad"],
                ),
                Habilidad(
                    id="coordinar_respuesta",
                    name="Coordinación de respuesta",
                    description="Coordina la respuesta de los agentes especializados y genera el informe de resolución.",
                    tags=["coordinacion", "despacho", "informe", "resolucion"],
                ),
                Habilidad(
                    id="consultar_estado",
                    name="Consulta de estado del sistema",
                    description="Informa sobre el estado actual del sistema.",
                    tags=["estado", "monitorizacion", "disponibilidad"],
                ),
            ],
        )

    async def manejar_alerta(self, alerta):
        traza = []
        ahora = lambda: datetime.now(timezone.utc)

        traza.append(EventoTraza(
            instante=ahora(),
            agente_id=self.especificacion.identificador,
            rol=RolAgente.CENTRALITA,
            visibilidad=VisibilidadAgente.PUBLICO,
            accion="recibir_alerta",
            detalle=f"Alerta recibida: {alerta.texto[:120]}",
        ))

        # Pedimos al LLM que clasifique la emergencia y decida a qué servicios avisar
        clasificacion = await self._razonador.razonar(self._llm, alerta, None)
        respuesta_texto = clasificacion.observaciones or ""

        try:
            datos_clas = json.loads(respuesta_texto)
        except Exception:
            datos_clas = {
                "tipo_emergencia": "otro",
                "prioridad": "media",
                "servicios": list(self._urls_especialistas.keys()),
            }

        try:
            tipo_emergencia = TipoEmergencia(datos_clas.get("tipo_emergencia", "otro"))
        except ValueError:
            tipo_emergencia = TipoEmergencia.OTRO

        try:
            prioridad = Prioridad(datos_clas.get("prioridad", "media"))
        except ValueError:
            prioridad = Prioridad.MEDIA

        servicios = datos_clas.get("servicios") or list(self._urls_especialistas.keys())

        traza.append(EventoTraza(
            instante=ahora(),
            agente_id=self.especificacion.identificador,
            rol=RolAgente.CENTRALITA,
            visibilidad=VisibilidadAgente.PUBLICO,
            accion="clasificar_emergencia",
            detalle=f"Tipo: {tipo_emergencia}, Prioridad: {prioridad}, Servicios: {servicios}",
        ))

        payload = {
            "message": {
                "parts": [{
                    "type": "data",
                    "data": {
                        "id_emergencia": str(alerta.id_emergencia),
                        "texto": alerta.texto,
                        "ubicacion": alerta.ubicacion.model_dump() if alerta.ubicacion else None,
                        "momento": alerta.momento.isoformat() if alerta.momento else None,
                        "hito_evaluado": alerta.hito_evaluado,
                        "coordinacion": alerta.coordinacion,
                    },
                }]
            }
        }

        tareas = [
            self._enviar_tarea_a2a(servicio, payload, traza)
            for servicio in servicios
            if servicio in self._urls_especialistas
        ]
        resultados = await asyncio.gather(*tareas, return_exceptions=True)
        informes = [r for r in resultados if isinstance(r, InformeActuacion)]

        estado_final = (
            EstadoFinal.RESUELTA if informes and all(i.completado for i in informes)
            else EstadoFinal.PARCIAL if informes
            else EstadoFinal.NO_RESUELTA
        )

        resumen = "; ".join(
            f"{inf.rol}: {'OK' if inf.completado else 'FALLO'}"
            for inf in informes
        ) or "Emergencia gestionada sin informes de especialistas."

        traza.append(EventoTraza(
            instante=ahora(),
            agente_id=self.especificacion.identificador,
            rol=RolAgente.CENTRALITA,
            visibilidad=VisibilidadAgente.PUBLICO,
            accion="cerrar_emergencia",
            detalle=f"Estado final: {estado_final}.",
        ))

        return InformeResolucion(
            id_emergencia=alerta.id_emergencia,
            tipo_emergencia=tipo_emergencia,
            prioridad=prioridad,
            ubicacion=alerta.ubicacion,
            informes_especialistas=informes,
            estado_final=estado_final,
            resumen=resumen,
            traza_participacion=traza,
        )

    async def _enviar_tarea_a2a(self, servicio, payload, traza):
        """Manda una tarea A2A a un especialista y devuelve su InformeActuacion."""
        url = self._urls_especialistas[servicio]
        ahora = lambda: datetime.now(timezone.utc)
        cuerpo_rpc = {
            "jsonrpc": "2.0",
            "id": f"tarea_{servicio}",
            "method": "tasks/send",
            "params": payload,
        }
        try:
            async with aiohttp.ClientSession() as session:
                async with session.post(
                    url,
                    json=cuerpo_rpc,
                    timeout=aiohttp.ClientTimeout(total=90),
                ) as resp:
                    datos = await resp.json()

            artifacts = datos.get("result", {}).get("artifacts", [])
            if artifacts:
                parte = next(
                    (p for p in artifacts[0].get("parts", []) if p.get("type") == "data"),
                    None,
                )
                if parte:
                    informe = InformeActuacion.model_validate(parte["data"])
                    traza.append(EventoTraza(
                        instante=ahora(),
                        agente_id=servicio,
                        rol=RolAgente(servicio),
                        visibilidad=VisibilidadAgente.PUBLICO,
                        accion="informe_recibido",
                        detalle=f"{servicio}: completado={informe.completado}",
                    ))
                    return informe

        except Exception as e:
            logger.warning(f"[CENTRALITA] No se pudo contactar con {servicio} en {url}: {e}")
            traza.append(EventoTraza(
                instante=ahora(),
                agente_id=servicio,
                rol=RolAgente(servicio),
                visibilidad=VisibilidadAgente.PUBLICO,
                accion="error_contacto",
                detalle=f"Fallo al contactar con {servicio}: {e}",
            ))

        return None