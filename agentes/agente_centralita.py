"""
Agente Centralita — Villa Olivar (Nivel 3).

Autor(es): Javier Lara Gaitán (jlg00063@ujaen.es), Juan Manuel Mena Hernández (jmmh0005@red.ujaen.es)
Grupo: LosXMPP
"""
import asyncio
import json
import logging
from datetime import datetime, timezone
from typing import Optional

import aiohttp
from google.adk.agents import LlmAgent

from agentes.base_agente_a2a import BaseAgenteA2A, EspecificacionAgente
from agentes.razonador_llm import RazonadorLLM
from descubrimiento.cliente_registro import ClienteRegistro
from contrato.agent_card import AgentCard, Habilidad
from contrato.alerta_emergencia import AlertaEmergencia
from contrato.informe_actuacion import InformeActuacion
from contrato.informe_resolucion import InformeResolucion
from contrato.traza import EventoTraza, RolAgente, VisibilidadAgente
from contrato.tipos import EstadoFinal, Prioridad, RolEspecialista, TipoEmergencia
from herramientas.herramientas_centralita import herramientas_centralita

logger = logging.getLogger(__name__)


class AgenteCentralita(BaseAgenteA2A):

    def __init__(self, especificacion):
        super().__init__(especificacion)
        self._razonador = RazonadorLLM(especificacion, herramientas_centralita)
        self._llm: Optional[LlmAgent] = None
        self._urls_privados: dict = especificacion.parametros.get("privados") or {}
        self._urls_publicos: dict = especificacion.parametros.get("publicos_propios") or {}
        self._cliente_registro: Optional[ClienteRegistro] = None

    def _llm_agente(self) -> LlmAgent:
        if self._llm is None:
            self._llm = LlmAgent(
                name="centralita_villa_olivar",
                instruction=self._razonador.leer_prompt("centralita"),
                tools=herramientas_centralita,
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
                logger.exception("[CENTRALITA] Registro REST no disponible; el agente sigue operativo.")

    async def detener(self) -> None:
        if self._cliente_registro is not None:
            try:
                await self._cliente_registro.parar_heartbeats()
                await self._cliente_registro.baja()
                await self._cliente_registro.aclose()
            except Exception:
                logger.exception("[CENTRALITA] Error al darse de baja del registro REST.")
            self._cliente_registro = None
        await super().detener()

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

        logger.info(
            "[CENTRALITA] ► Alerta recibida | hito=%s | %s",
            alerta.hito_evaluado or "-",
            alerta.texto,
        )

        traza.append(EventoTraza(
            instante=ahora(),
            agente_id=self.especificacion.identificador,
            rol=RolAgente.CENTRALITA,
            visibilidad=VisibilidadAgente.PUBLICO,
            accion="recibir_alerta",
            detalle=f"Alerta recibida: {alerta.texto}",
        ))

        # Pedimos al LLM que clasifique la emergencia y decida a qué servicios avisar
        clasificacion = await self._razonador.razonar(self._llm_agente(), alerta, None)
        respuesta_texto = clasificacion.observaciones or ""

        try:
            datos_clas = json.loads(respuesta_texto)
        except Exception:
            datos_clas = {
                "tipo_emergencia": "otro",
                "prioridad": "media",
                "servicios": list({**self._urls_privados, **self._urls_publicos}.keys()),
            }

        try:
            tipo_emergencia = TipoEmergencia(datos_clas.get("tipo_emergencia", "otro"))
        except ValueError:
            tipo_emergencia = TipoEmergencia.OTRO

        try:
            prioridad = Prioridad(datos_clas.get("prioridad", "media"))
        except ValueError:
            prioridad = Prioridad.MEDIA

        servicios = datos_clas.get("servicios") or list({**self._urls_privados, **self._urls_publicos}.keys())

        logger.info(
            "[CENTRALITA] ◆ Clasificación | tipo=%s | prioridad=%s | servicios=%s",
            tipo_emergencia.value,
            prioridad.value,
            servicios,
        )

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

        tareas = []
        for servicio in servicios:
            url = await self._url_para_rol(servicio)
            if url:
                tareas.append(self._enviar_tarea_a2a(servicio, url, payload, traza))
            else:
                logger.warning("[CENTRALITA] No se encontró URL para el servicio '%s'; se omite.", servicio)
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

        logger.info(
            "[CENTRALITA] ◄ Resolución | estado=%s | especialistas=%d | %s",
            estado_final.value,
            len(informes),
            resumen,
        )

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

    async def _url_para_rol(self, rol: str) -> Optional[str]:
        """Resuelve la URL HTTP de un especialista según el rol.

        Orden de búsqueda:
          1. Agentes privados propios  (agents.yaml → parametros.privados)
          2. Agentes públicos propios  (agents.yaml → parametros.publicos_propios)
          3. Registro REST             (descubrir(rol), excluyendo el grupo propio)
        """
        url = self._urls_privados.get(rol) or self._urls_publicos.get(rol)
        if url:
            return url

        if self._cliente_registro is not None:
            cfg = self.especificacion.parametros.get("registro") or {}
            grupo_propio = cfg.get("grupo", "")
            try:
                agentes = await self._cliente_registro.descubrir(rol=rol)
                externos = [a for a in agentes if a.get("grupo") != grupo_propio]
                if externos:
                    url_ext = externos[0]["url_a2a"]
                    logger.info("[CENTRALITA] '%s' descubierto vía registro: %s", rol, url_ext)
                    return url_ext
            except Exception:
                logger.warning("[CENTRALITA] Fallo al consultar el registro para '%s'.", rol)

        return None

    async def _enviar_tarea_a2a(self, servicio, url, payload, traza):
        """Manda una tarea A2A a un especialista y devuelve su InformeActuacion."""
        logger.info("[CENTRALITA] → Despachando a '%s' en %s", servicio, url)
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
                    datos_parte = parte["data"]
                    try:
                        resolucion = InformeResolucion.model_validate(datos_parte)
                        if resolucion.informes_especialistas:
                            informe = resolucion.informes_especialistas[0]
                        else:
                            rol = RolEspecialista(servicio) if servicio in [e.value for e in RolEspecialista] else RolEspecialista.MUNICIPAL
                            informe = InformeActuacion(
                                rol=rol,
                                completado=resolucion.estado_final == EstadoFinal.RESUELTA,
                                observaciones=resolucion.resumen,
                            )
                    except Exception:
                        informe = InformeActuacion.model_validate(datos_parte)
                    logger.info(
                        "[CENTRALITA] ← %s respondió | completado=%s | %s",
                        servicio,
                        informe.completado,
                        informe.observaciones or "",
                    )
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