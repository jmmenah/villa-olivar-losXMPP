"""Agente supervisor del profesor — Villa Olivar (Nivel 2).

Primera etapa: el agente arranca, inicializa su estado interno,
abre el almacén SQLite y expone el dashboard web del banco de
pruebas. Los comportamientos SPADE de inyección, recepción y
vigilancia (descritos en ``docs/agente_profesor/diseno_inicial.md``
§8) se incorporarán en iteraciones posteriores; aquí queda
preparado el esqueleto para que puedan colgarse del estado central
sin tocar la interfaz.

Diseño:

- ``setup()`` lee la configuración, prepara el diccionario de
  seguimientos, registra el log, abre el almacén SQLite (creando
  una nueva ejecución activa) y arranca el servidor web SPADE.
- ``registrar_seguimiento()`` y ``registrar_evento()`` son los
  puntos por los que los futuros behaviours actualizan el estado,
  persisten en SQLite y empujan eventos SSE al dashboard.
"""
import logging
from collections import deque
from datetime import datetime

from spade.agent import Agent

from agente_profesor.persistencia import AlmacenSupervisor
from agente_profesor.seguimientos import Seguimiento
from agente_profesor.web.handlers import (
    crear_middleware_auth,
    notificar_sse,
    registrar_rutas,
)

logger = logging.getLogger(__name__)


# ─── Constantes simbólicas ──────────────────────────────────────────────────

PUERTO_WEB_DEFECTO = 10100
HOST_WEB_DEFECTO = "0.0.0.0"
LIMITE_LOG_EN_MEMORIA = 500
RUTA_DB_DEFECTO = "data/supervisor.db"


# ─── Clase del supervisor ───────────────────────────────────────────────────

class SupervisorEmergencias(Agent):
    """Agente SPADE puro que actúa como banco de pruebas.

    Atributos inyectados antes de ``setup()`` por el lanzador:
        config_supervisor (dict): Bloque del config_profesor.yaml ya
            cargado (identidad, web, timeouts, grupos, modo_arranque,
            persistencia).
    """

    async def setup(self) -> None:
        """Inicializa estado interno y arranca el dashboard web."""

        config = getattr(self, "config_supervisor", {})

        # ── Estado interno público (consumido por web/handlers.py) ───
        self.modo: str = config.get("modo_arranque", "activo")
        self.es_agente_vivo: bool = True
        self.grupos: list[dict] = list(config.get("grupos", []))
        self.timeouts: dict = config.get("timeouts", {})
        self.seguimientos: dict[str, Seguimiento] = {}
        self.log_eventos: deque[dict] = deque(maxlen=LIMITE_LOG_EN_MEMORIA)

        # ── Persistencia SQLite ───────────────────────────────────────
        ruta_db = config.get("persistencia", {}).get(
            "ruta_db", RUTA_DB_DEFECTO,
        )
        self.almacen = AlmacenSupervisor(ruta_db)
        self.almacen.crear_ejecucion(
            modo=self.modo,
            grupos=self.grupos,
            descripcion=config.get(
                "persistencia", {},
            ).get("descripcion_sesion", ""),
        )
        self.registrar_evento(
            "info", "supervisor",
            f"Ejecución iniciada (modo {self.modo})",
        )

        # ── Servidor web SPADE ────────────────────────────────────────
        config_web = config.get("web", {})
        puerto = config_web.get("puerto", PUERTO_WEB_DEFECTO)
        host = config_web.get("host", HOST_WEB_DEFECTO)
        auth_usuario = config_web.get("auth_usuario", "")
        auth_contrasena = config_web.get("auth_contrasena", "")

        if auth_usuario and auth_contrasena:
            middleware = crear_middleware_auth(
                auth_usuario, auth_contrasena,
            )
            self.web.app.middlewares.append(middleware)
            logger.info(
                "Autenticación HTTP Basic activada (usuario: %s)",
                auth_usuario,
            )

        self.web.start(hostname=host, port=puerto)
        registrar_rutas(self.web.app)
        self.web.app["agente"] = self
        self.web.app["modo"] = self.modo

        logger.info(
            "Supervisor del profesor disponible en "
            "http://localhost:%d/supervisor (modo: %s, grupos: %d, "
            "BD: %s)",
            puerto, self.modo, len(self.grupos), ruta_db,
        )

    # ── API para los futuros behaviours ─────────────────────────────────

    def registrar_seguimiento(self, seguimiento: Seguimiento) -> None:
        """Inserta o actualiza un seguimiento, lo persiste y notifica."""
        self.seguimientos[seguimiento.id_emergencia] = seguimiento
        datos = seguimiento.a_dict()
        if self.almacen is not None:
            self.almacen.guardar_seguimiento(datos)
        notificar_sse("seguimiento", datos)

    def registrar_evento(
        self, tipo: str, origen: str, detalle: str,
    ) -> None:
        """Añade un evento al log, lo persiste y lo empuja por SSE."""
        evento = {
            "ts": datetime.now().strftime("%H:%M:%S"),
            "tipo": tipo,
            "de": origen,
            "detalle": detalle,
        }
        self.log_eventos.appendleft(evento)
        if self.almacen is not None:
            self.almacen.guardar_evento_log(evento)
        notificar_sse("log", evento)

    # ── Apagado ordenado ────────────────────────────────────────────────

    async def detener(self) -> None:
        """Cierra el supervisor liberando recursos.

        Marca la ejecución como finalizada en la BD, cierra el
        almacén y avisa por SSE para que el dashboard cierre la
        suscripción ordenadamente.
        """
        self.registrar_evento(
            "info", "supervisor",
            "Detención solicitada — apagando supervisor.",
        )
        if self.almacen is not None:
            self.almacen.finalizar_ejecucion()
            self.almacen.cerrar()
            self.almacen = None
        notificar_sse("cierre", {})
