"""
Agente Emisor de Emergencias — Villa Olivar (Nivel 3).

Genera alertas de emergencia periódicamente y las envía a la Centralita
vía A2A (POST /a2a, método tasks/send), simulando el rol del supervisor
del profesor durante las pruebas locales.

Adaptado del Nivel 1 (SPADE/XMPP) al Nivel 3 (HTTP/A2A).

Autor(es): Juan Manuel Mena Hernández (jmmh0005@red.ujaen.es)
Grupo: LosXMPP
"""
import asyncio
import logging
import uuid
from datetime import datetime, timezone
from typing import Any

import aiohttp

from agentes.base_agente_a2a import BaseAgenteA2A, EspecificacionAgente
from contrato.agent_card import AgentCard, Habilidad
from contrato.alerta_emergencia import AlertaEmergencia
from contrato.informe_resolucion import InformeResolucion
from contrato.tipos import EstadoFinal, Prioridad, TipoEmergencia
from contrato.traza import EventoTraza, RolAgente, VisibilidadAgente

logger = logging.getLogger(__name__)

ESCENARIOS: list[dict[str, str]] = [
    {
        "texto": "Incendio en la tercera planta del bloque 7 de la Calle Mayor. "
                 "Hay vecinos atrapados y mucho humo negro. Se requiere evacuación urgente.",
        "ubicacion": "Calle Mayor 7, Villa Olivar",
        "hito": "H3-E1",
    },
    {
        "texto": "Accidente múltiple en la rotonda de la avenida principal. "
                 "Cuatro vehículos implicados, dos personas atrapadas, posible derrame de combustible.",
        "ubicacion": "Rotonda Avenida Central, Villa Olivar",
        "hito": "H3-E2",
    },
    {
        "texto": "Rotura de tubería en la plaza del mercado. El agua ha anegado los locales "
                 "comerciales y está cortando el suministro eléctrico. Riesgo de electrocución.",
        "ubicacion": "Plaza del Mercado, Villa Olivar",
        "hito": "H3-E3",
    },
    {
        "texto": "Fuga de gas tóxico en la nave 12 del polígono industrial sur. "
                 "El viento dispersa la nube hacia zonas residenciales. Dos obreros con síntomas.",
        "ubicacion": "Polígono Industrial Sur, Nave 12, Villa Olivar",
        "hito": "H3-E4",
    },
    {
        "texto": "Derrumbe parcial en obra de construcción de la calle Olmo. "
                 "Tres trabajadores sepultados bajo los escombros. Se escuchan voces.",
        "ubicacion": "Calle Olmo 23, Villa Olivar",
        "hito": "H3-E5",
    },
]


class EmisorEmergencia(BaseAgenteA2A):
    """Agente que genera alertas de emergencia y las envía a la Centralita.

    Extiende BaseAgenteA2A para integrarse en el lanzador main.py; levanta
    un servidor HTTP mínimo (Agent Card) y ejecuta la lógica de emisión
    como una tarea asyncio de fondo.
    """

    def __init__(self, especificacion: EspecificacionAgente) -> None:
        super().__init__(especificacion)
        cfg = especificacion.parametros.get("emisor") or {}
        self._url_centralita: str = cfg.get("url_centralita", "http://127.0.0.1:8110")
        self._intervalo: float = float(cfg.get("intervalo_segundos", 60))
        self._max_alertas: int = int(cfg.get("max_alertas", 0))  # 0 = sin límite
        self._grupo: str = (especificacion.parametros.get("registro") or {}).get("grupo", "losxmpp")
        self._tarea_emision: asyncio.Task | None = None
        self._contador = 0

    async def arrancar(self) -> None:
        await super().arrancar()
        self._tarea_emision = asyncio.create_task(self._bucle_emision())

    async def detener(self) -> None:
        if self._tarea_emision and not self._tarea_emision.done():
            self._tarea_emision.cancel()
            try:
                await self._tarea_emision
            except asyncio.CancelledError:
                pass
        logger.info("[EMISOR] Detenido tras %d alerta(s) enviada(s).", self._contador)
        await super().detener()

    def construir_agent_card(self) -> AgentCard:
        return AgentCard(
            name=self.especificacion.identificador,
            description="Emisor de emergencias para pruebas locales. Genera alertas A2A hacia la Centralita.",
            url=self._url_publica(),
            version="1.0.0",
            skills=[
                Habilidad(
                    id="generar_alerta",
                    name="Generación de alertas de emergencia",
                    description="Genera y envía alertas de emergencia al sistema para pruebas.",
                    tags=["test", "emisor", "alerta"],
                )
            ],
        )

    async def manejar_alerta(self, alerta: AlertaEmergencia) -> InformeResolucion:
        return InformeResolucion(
            id_emergencia=alerta.id_emergencia,
            tipo_emergencia=TipoEmergencia.OTRO,
            prioridad=Prioridad.BAJA,
            informes_especialistas=[],
            estado_final=EstadoFinal.NO_RESUELTA,
            resumen="El emisor no procesa alertas entrantes.",
            traza_participacion=[
                EventoTraza(
                    instante=datetime.now(timezone.utc),
                    agente_id=self.especificacion.identificador,
                    rol=RolAgente.MUNICIPAL,
                    visibilidad=VisibilidadAgente.PRIVADO,
                    accion="rechazar_alerta",
                    detalle="El emisor no atiende alertas; su rol es generarlas.",
                )
            ],
        )

    async def _esperar_centralita(self, timeout: float = 60.0) -> None:
        """Sondea /.well-known/agent.json hasta que la centralita responda."""
        url_card = f"{self._url_centralita.rstrip('/')}/.well-known/agent.json"
        deadline = asyncio.get_event_loop().time() + timeout
        async with aiohttp.ClientSession() as session:
            while asyncio.get_event_loop().time() < deadline:
                try:
                    async with session.get(url_card, timeout=aiohttp.ClientTimeout(total=2)) as r:
                        if r.status == 200:
                            logger.info("[EMISOR] Centralita lista en %s", self._url_centralita)
                            return
                except Exception:
                    pass
                await asyncio.sleep(1)
        logger.warning("[EMISOR] Centralita no respondió en %.0fs; se intenta enviar igualmente.", timeout)

    async def _bucle_emision(self) -> None:
        await self._esperar_centralita()
        logger.info(
            "[EMISOR] Iniciando bucle: enviará %s alerta(s) con %.0fs de intervalo → %s",
            self._max_alertas if self._max_alertas > 0 else "∞",
            self._intervalo,
            self._url_centralita,
        )
        indice = 0
        while self._max_alertas <= 0 or self._contador < self._max_alertas:
            escenario = ESCENARIOS[indice % len(ESCENARIOS)]
            await self._enviar_alerta(escenario)
            self._contador += 1
            indice += 1
            if self._max_alertas > 0 and self._contador >= self._max_alertas:
                break
            try:
                await asyncio.sleep(self._intervalo)
            except asyncio.CancelledError:
                break
        logger.info("[EMISOR] Ciclo completado (%d alertas enviadas).", self._contador)

    async def _enviar_alerta(self, escenario: dict[str, str]) -> None:
        id_emergencia = str(uuid.uuid4())
        datos_alerta: dict[str, Any] = {
            "id_emergencia": id_emergencia,
            "texto": escenario["texto"],
            "momento": datetime.now(timezone.utc).isoformat(),
            "informador": "emisor_local",
            "hito_evaluado": escenario.get("hito"),
            "coordinacion": [self._grupo],
            "ubicacion": {"direccion": escenario["ubicacion"]},
        }
        payload = {
            "jsonrpc": "2.0",
            "id": f"em-{id_emergencia[:8]}",
            "method": "tasks/send",
            "params": {
                "id": id_emergencia,
                "message": {"parts": [{"type": "data", "data": datos_alerta}]},
            },
        }

        logger.info(
            "[EMISOR] → Alerta #%d | hito=%s | %s",
            self._contador + 1,
            escenario.get("hito", "-"),
            escenario["texto"],
        )

        endpoint = f"{self._url_centralita.rstrip('/')}/"
        async with aiohttp.ClientSession() as session:
            try:
                async with session.post(
                    endpoint,
                    json=payload,
                    timeout=aiohttp.ClientTimeout(total=180),
                ) as resp:
                    if resp.status != 200:
                        logger.warning("[EMISOR] HTTP %d de la centralita.", resp.status)
                        return
                    datos = await resp.json()
                    self._loguear_resultado(datos)
            except aiohttp.ClientConnectorError:
                logger.error("[EMISOR] No se puede conectar a la centralita en %s.", self._url_centralita)
            except asyncio.TimeoutError:
                logger.warning("[EMISOR] Timeout esperando respuesta de la centralita.")
            except asyncio.CancelledError:
                raise
            except Exception:
                logger.exception("[EMISOR] Error inesperado al enviar alerta.")

    def _loguear_resultado(self, datos: dict) -> None:
        resultado = datos.get("result", {})
        artifacts = resultado.get("artifacts", [])
        if artifacts:
            partes = artifacts[0].get("parts", [])
            parte = next((p for p in partes if p.get("type") == "data"), None)
            if parte:
                informe = parte.get("data", {})
                traza = informe.get("traza_participacion", [])
                especialistas = informe.get("informes_especialistas", [])
                logger.info(
                    "[EMISOR] ← Respuesta | estado=%s | tipo=%s | prioridad=%s | "
                    "especialistas=%d | eventos_traza=%d",
                    informe.get("estado_final", "?"),
                    informe.get("tipo_emergencia", "?"),
                    informe.get("prioridad", "?"),
                    len(especialistas),
                    len(traza),
                )
                return
        error = datos.get("error")
        if error:
            logger.warning("[EMISOR] Error JSON-RPC %s: %s", error.get("code"), error.get("message"))
        else:
            status = resultado.get("status", {})
            estado = status.get("state", "?")
            mensaje = status.get("message", "")
            logger.warning(
                "[EMISOR] Respuesta sin InformeResolucion (estado task: %s)%s",
                estado,
                f" — {mensaje}" if mensaje else "",
            )