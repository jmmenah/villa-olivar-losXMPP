"""Agente supervisor del profesor — Villa Olivar (Nivel 3).

El supervisor del Nivel 3 ya no es un agente SPADE: el transporte
del aula es HTTP/A2A (no XMPP), así que el supervisor se reduce a
tres piezas que conviven en el mismo proceso ``asyncio``:

1. **Tarea de descubrimiento periódico** (F1) — consulta el
   registro REST y mantiene el catálogo de grupos del aula en el
   atributo :attr:`registro_grupos_evaluados`. La interfaz web lo
   serializa con :func:`agente_profesor.web.serializacion_n3` y lo
   presenta como barra lateral acumulativa (§7.2 del plan).
2. **Servidor web aiohttp** — sirve el panel del supervisor desde
   ``agente_profesor/web/`` y atiende las llamadas del frontend
   (estado, SSE, escenarios, exportaciones CSV).
3. **Almacén SQLite** — persiste cada ejecución para que el modo
   ``consulta`` posterior pueda revisarla.

Las piezas que **todavía no están cableadas** en esta iteración:

- **Sondeo periódico** (F2) — la tarea
  :class:`TareaSondeoPeriodico` ya existe pero el supervisor la
  arrancará en una fase posterior, cuando se valide el sondeo
  contra Centralitas reales del aula.
- **Cargador de escenarios** (F3) — el panel cae al estado neutro
  hasta que el atributo :attr:`cargador_escenarios` se asigne.
- **Orquestador de inyecciones** (F3) — análogo;
  :attr:`orquestador_inyeccion` queda a ``None``.

Mientras esos atributos sean ``None``, los handlers
``/supervisor/api/catalogo-escenarios`` y
``/supervisor/api/probar-escenario`` devuelven la forma neutra
(catálogo vacío, modo examen inactivo, 409 al probar).
"""
from __future__ import annotations

import asyncio
import logging
import webbrowser
from collections import deque
from datetime import datetime
from typing import Optional

import httpx
from aiohttp import web

from agente_profesor.comportamientos.descubrimiento_a2a import (
    ClienteRegistroSupervisor,
    TareaDescubrimiento,
)
from agente_profesor.dominio import GrupoEvaluado
from agente_profesor.persistencia import AlmacenSupervisor
from agente_profesor.seguimientos import Seguimiento
from agente_profesor.web.handlers import (
    cerrar_todas_las_suscripciones_sse,
    crear_middleware_auth,
    notificar_sse,
    registrar_rutas,
)

logger = logging.getLogger(__name__)


# ─── Constantes simbólicas ──────────────────────────────────────────────────

# Tope de eventos guardados en memoria por defecto (configurable).
LIMITE_LOG_EN_MEMORIA = 500
LIMITE_LOG_RECIENTES_PANEL_DEFECTO = 200
TAMANO_COLA_SSE_DEFECTO = 50

# Cadencia por defecto del descubrimiento periódico cuando la sección
# ``cadencias.redescubrimiento`` del YAML está ausente. El plan §5.3
# fija 60 s como valor conservador.
CADENCIA_REDESCUBRIMIENTO_DEFECTO_SEGUNDOS = 60.0


# ─── Clase del supervisor ───────────────────────────────────────────────────

class SupervisorEmergencias:
    """Banco de pruebas del profesor — servidor HTTP + tareas asíncronas.

    No hereda de ``spade.agent.Agent``: el supervisor del Nivel 3 no
    necesita XMPP. El lanzador construye una instancia, le inyecta
    ``config_supervisor`` (ya cargado del YAML) y llama a
    :meth:`arrancar`. El cierre ordenado se hace con :meth:`detener`.
    """

    def __init__(self, config_supervisor: dict) -> None:
        self.config_supervisor: dict = config_supervisor

        # ── Estado expuesto al panel ─────────────────────────────────
        # Los handlers de :mod:`agente_profesor.web.handlers` consultan
        # estos atributos para construir el JSON del panel y los
        # eventos SSE. Los nombres son contractuales: cambiar uno aquí
        # obliga a actualizar el handler correspondiente.
        self.modo: str = config_supervisor.get("modo_arranque", "activo")
        self.es_agente_vivo: bool = True
        self.timeouts: dict = config_supervisor.get("cadencias", {})
        self.seguimientos: dict[str, Seguimiento] = {}
        self.estados_agentes: dict = {}

        # Catálogo N3 del descubrimiento (F1). Se mantiene actualizado
        # por la tarea :class:`TareaDescubrimiento` mientras está
        # arrancada. El serializador `web.serializacion_n3` lo traduce
        # al sidebar acumulativo del panel (§7.2 del plan).
        self.registro_grupos_evaluados: dict[str, GrupoEvaluado] = {}

        # Cargador y orquestador del N3: se cablearán en una fase
        # posterior. Los handlers tratan ``None`` como "no disponible"
        # y caen a la forma neutra.
        self.cargador_escenarios = None
        self.orquestador_inyeccion = None

        # Compatibilidad con handlers legacy del Nivel 2: ``grupos``
        # se sigue exponiendo (vacío en N3) para que el fallback del
        # `_construir_estado` no falle si el N3 no estuviera disponible.
        self.grupos: list[dict] = []

        # Límites configurables del panel.
        limites_panel = config_supervisor.get("panel", {}).get(
            "limites", {},
        )
        self.limite_log_en_memoria: int = int(
            limites_panel.get("log_en_memoria", LIMITE_LOG_EN_MEMORIA),
        )
        self.limite_log_recientes_panel: int = int(
            limites_panel.get(
                "log_recientes_panel",
                LIMITE_LOG_RECIENTES_PANEL_DEFECTO,
            ),
        )
        self.tamano_cola_sse: int = int(
            limites_panel.get("cola_sse", TAMANO_COLA_SSE_DEFECTO),
        )
        self.log_eventos: deque[dict] = deque(
            maxlen=self.limite_log_en_memoria,
        )

        # ── Persistencia ────────────────────────────────────────────
        ruta_db = config_supervisor["persistencia"]["ruta_db"]
        self.ruta_db: str = ruta_db
        self.almacen: Optional[AlmacenSupervisor] = AlmacenSupervisor(
            ruta_db,
        )
        self.almacen.crear_ejecucion(
            modo=self.modo,
            grupos=[],
            descripcion=config_supervisor.get(
                "persistencia", {},
            ).get("descripcion_sesion", ""),
        )

        # ── Identidad cosmética ──────────────────────────────────────
        identidad = config_supervisor.get("identidad", {}) or {}
        self.jid = identidad.get(
            "nombre_visible", "profesor_emergencias",
        )

        # ── Recursos transitorios ───────────────────────────────────
        # Cliente HTTP del registro y tarea de descubrimiento: se
        # crean al arrancar y se cierran al detener. ``app_web`` es
        # la app aiohttp; ``runner_web`` y ``sitio_web`` son sus
        # primitivas de servicio (runner.cleanup en detener).
        self._cliente_registro_http: Optional[httpx.AsyncClient] = None
        self._cliente_registro: Optional[ClienteRegistroSupervisor] = None
        self._tarea_descubrimiento: Optional[TareaDescubrimiento] = None
        self._runner_web: Optional[web.AppRunner] = None
        self._sitio_web: Optional[web.TCPSite] = None

    # ── Arranque y parada ───────────────────────────────────────────────

    async def arrancar(self) -> None:
        """Inicializa el panel HTTP y, en modo activo, el descubrimiento."""
        self.registrar_evento(
            "info", "supervisor",
            f"Ejecución iniciada (modo {self.modo})",
        )
        await self._arrancar_servidor_web()
        if self.modo == "activo":
            self._arrancar_descubrimiento()
            self.registrar_evento(
                "info", "supervisor",
                "Tarea de descubrimiento periódico arrancada.",
            )

    async def detener(self) -> None:
        """Cierra recursos en orden inverso al arranque."""
        self.registrar_evento(
            "info", "supervisor",
            "Detención solicitada — apagando supervisor.",
        )

        if self._tarea_descubrimiento is not None:
            await self._tarea_descubrimiento.detener()
            self._tarea_descubrimiento = None
        if self._cliente_registro is not None:
            await self._cliente_registro.aclose()
            self._cliente_registro = None
        if self._cliente_registro_http is not None:
            await self._cliente_registro_http.aclose()
            self._cliente_registro_http = None

        if self.almacen is not None:
            self.almacen.finalizar_ejecucion()
            self.almacen.cerrar()
            self.almacen = None

        cerrar_todas_las_suscripciones_sse()
        notificar_sse("cierre", {})

        if self._sitio_web is not None:
            await self._sitio_web.stop()
            self._sitio_web = None
        if self._runner_web is not None:
            await self._runner_web.cleanup()
            self._runner_web = None

        self.es_agente_vivo = False

    # ── API consumida por los handlers HTTP ─────────────────────────────

    def registrar_seguimiento(self, seguimiento: Seguimiento) -> None:
        """Persiste un seguimiento, lo guarda en memoria y notifica SSE."""
        datos = seguimiento.a_dict()
        if self.almacen is not None:
            self.almacen.guardar_seguimiento(datos)
        self.seguimientos[seguimiento.id_emergencia] = seguimiento
        notificar_sse("seguimiento", datos)

    def registrar_evento(
        self, tipo: str, origen: str, detalle: str,
    ) -> None:
        """Persiste un evento del log, lo guarda en memoria y notifica."""
        ahora = datetime.now().astimezone()
        evento = {
            "ts": ahora.strftime("%H:%M:%S"),
            "ts_iso": ahora.isoformat(),
            "tipo": tipo,
            "de": origen,
            "detalle": detalle,
        }
        if self.almacen is not None:
            self.almacen.guardar_evento_log(evento)
        self.log_eventos.appendleft(evento)
        notificar_sse("log", evento)

    # ── Punto de entrada del botón "Inyectar incidente" (legacy N2) ─────

    async def inyectar_manualmente(
        self, id_grupo: str, clave_escenario: Optional[str] = None,
    ) -> None:
        """Inyección manual del Nivel 2: ya no aplica.

        El diálogo del Nivel 3 (*"Probar escenario"*) usa el endpoint
        :func:`agente_profesor.web.handlers.handler_probar_escenario`,
        que delega en el orquestador A2A. Este atajo se conserva
        solo por compatibilidad con tests del Nivel 2.
        """
        return None

    # ── Construcción interna del servidor y la tarea de descubrimiento ──

    async def _arrancar_servidor_web(self) -> None:
        config_web = self.config_supervisor["web"]
        puerto = int(config_web["puerto"])
        host = config_web["host"]
        auth_usuario = config_web.get("auth_usuario", "")
        auth_contrasena = config_web.get("auth_contrasena", "")
        abrir_navegador = bool(config_web.get("abrir_navegador", False))

        app = web.Application()
        if auth_usuario and auth_contrasena:
            app.middlewares.append(
                crear_middleware_auth(auth_usuario, auth_contrasena),
            )
            logger.info(
                "Autenticación HTTP Basic activada (usuario: %s)",
                auth_usuario,
            )
        registrar_rutas(app)
        app["agente"] = self
        app["modo"] = self.modo

        runner = web.AppRunner(app)
        await runner.setup()
        sitio = web.TCPSite(runner, host=host, port=puerto)
        await sitio.start()
        self._runner_web = runner
        self._sitio_web = sitio

        logger.info(
            "Supervisor del profesor disponible en "
            "http://localhost:%d/supervisor (modo: %s, BD: %s)",
            puerto, self.modo, self.ruta_db,
        )
        if abrir_navegador:
            try:
                webbrowser.open(f"http://localhost:{puerto}/supervisor")
            except OSError as error:
                logger.debug(
                    "No se pudo abrir el navegador automáticamente: %s",
                    error,
                )

    def _arrancar_descubrimiento(self) -> None:
        perfil_activo = self.config_supervisor.get(
            "perfil_registro_activo", "docker",
        )
        perfiles = self.config_supervisor.get(
            "perfiles_registro", {},
        )
        if perfil_activo not in perfiles:
            logger.warning(
                "Perfil de registro '%s' no encontrado; descubrimiento "
                "desactivado para esta sesión.",
                perfil_activo,
            )
            return

        perfil = perfiles[perfil_activo]
        cadencia = float(
            self.config_supervisor.get("cadencias", {}).get(
                "redescubrimiento",
                CADENCIA_REDESCUBRIMIENTO_DEFECTO_SEGUNDOS,
            ),
        )
        timeout = float(
            perfil.get("timeout_descubrimiento", 5),
        )

        self._cliente_registro_http = httpx.AsyncClient(
            base_url=perfil["url_base"], timeout=timeout,
        )
        self._cliente_registro = ClienteRegistroSupervisor(
            url_base=perfil["url_base"],
            proyecto=perfil["proyecto"],
            timeout_segundos=timeout,
            cliente_http=self._cliente_registro_http,
        )
        self._tarea_descubrimiento = TareaDescubrimiento(
            cliente=self._cliente_registro,
            catalogo_de_grupos=self.registro_grupos_evaluados,
            cadencia_segundos=cadencia,
        )
        loop = asyncio.get_event_loop()
        loop.create_task(self._tarea_descubrimiento.arrancar())
        logger.info(
            "Descubrimiento periódico arrancado: perfil '%s' "
            "(URL: %s, cadencia: %.0f s).",
            perfil_activo, perfil["url_base"], cadencia,
        )
