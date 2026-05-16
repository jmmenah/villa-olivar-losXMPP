"""Lanzador independiente del agente supervisor del profesor.

Permite arrancar el banco de pruebas en dos modos:

- ``consulta``: solo dashboard web sobre la BD SQLite del supervisor.
  No conecta a XMPP. Si la BD está vacía, se siembra automáticamente
  con una "ejecución demo" que reproduce el catálogo de muestra
  para que el profesor pueda explorar la interfaz desde el primer
  arranque. Bajo el capó arranca un servidor aiohttp directamente.

- ``activo``: arranca el agente SPADE completo, conecta a XMPP con el
  perfil indicado en ``config.yaml`` del proyecto, crea una nueva
  ejecución en la BD y queda preparado para que los behaviours
  futuros inyecten incidentes a los grupos. En esta primera etapa
  el agente sigue mostrando el dashboard, pero todavía no incorpora
  behaviours de inyección.

Uso::

    python profesor_main.py                       # modo consulta por defecto
    python profesor_main.py --modo activo
    python profesor_main.py --puerto 10100 --no-abrir-navegador

El fichero de configuración del supervisor se lee de
``agente_profesor/config_profesor.yaml``. Los datos de conexión XMPP
se reaprovechan del ``config.yaml`` raíz del proyecto.
"""
import argparse
import asyncio
import logging
import signal
import sys
import webbrowser
from pathlib import Path
from typing import Any

import yaml
from aiohttp import web

from agente_profesor.agente_consulta import AgenteConsulta
from agente_profesor.persistencia import (
    AlmacenSupervisor,
    sembrar_demo_si_vacio,
)
from agente_profesor.web.handlers import (
    cerrar_todas_las_suscripciones_sse,
    crear_middleware_auth,
    registrar_rutas,
)

# Importaciones de SPADE/XMPP (modo activo del Nivel 2). Se aplazan al
# momento de usarse para que el modo consulta funcione tras la limpieza
# del Bloque A del plan de adaptación al Nivel 3, que retira utils.py y
# la pila XMPP de esta rama. El modo activo se reescribirá sobre HTTP/A2A
# durante las fases F1-F3.

# ─── Configuración global del logging ────────────────────────────────────────
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s — %(message)s",
    datefmt="%H:%M:%S",
)
logger = logging.getLogger("profesor_main")


# ─── Constantes simbólicas ──────────────────────────────────────────────────

RUTA_CONFIG_GENERAL_DEFECTO = "config.yaml"
RUTA_CONFIG_PROFESOR_DEFECTO = "agente_profesor/config_profesor.yaml"
PUERTO_WEB_DEFECTO = 10100
URL_DASHBOARD_PATRON = "http://localhost:{puerto}/supervisor"
TIMEOUT_SHUTDOWN_SEGUNDOS = 3.0
RETARDO_APERTURA_NAVEGADOR_SEGUNDOS = 0.6
MODO_CONSULTA = "consulta"
MODO_ACTIVO = "activo"


# ─── Carga de configuraciones ───────────────────────────────────────────────

def cargar_config_profesor(ruta: str) -> dict[str, Any]:
    """Carga el fichero ``config_profesor.yaml``."""
    ruta_path = Path(ruta)
    resultado: dict[str, Any] = {}
    if not ruta_path.exists():
        logger.error(
            "No se encontró el config del supervisor: %s", ruta,
        )
        sys.exit(1)
    with open(ruta_path, "r", encoding="utf-8") as fichero:
        resultado = yaml.safe_load(fichero) or {}
    logger.info("Config del supervisor cargada desde %s", ruta)
    return resultado


# ─── Gestión de señales y apertura del navegador ────────────────────────────

def registrar_senales_parada(
    bucle: asyncio.AbstractEventLoop,
    evento_parada: asyncio.Event,
) -> None:
    """Registra manejadores de SIGINT/SIGTERM multiplataforma."""
    if sys.platform != "win32":
        def _senal_unix() -> None:
            logger.info("Señal de parada recibida.")
            evento_parada.set()

        bucle.add_signal_handler(signal.SIGINT, _senal_unix)
        bucle.add_signal_handler(signal.SIGTERM, _senal_unix)
    else:
        def _senal_windows(_signum: int, _frame: Any) -> None:
            logger.info("Señal de parada recibida.")
            bucle.call_soon_threadsafe(evento_parada.set)

        signal.signal(signal.SIGINT, _senal_windows)


def programar_apertura_navegador(url: str) -> None:
    """Abre el navegador en el dashboard tras un breve retardo.

    El retardo deja tiempo a aiohttp/SPADE para enlazar el puerto:
    abrir antes resultaría en un "conexión rechazada" en el navegador.
    """
    bucle = asyncio.get_running_loop()

    def _abrir() -> None:
        try:
            webbrowser.open(url)
            logger.info("Dashboard abierto en el navegador: %s", url)
        except Exception as error:
            logger.warning(
                "No se pudo abrir el navegador automáticamente: %s",
                error,
            )

    bucle.call_later(RETARDO_APERTURA_NAVEGADOR_SEGUNDOS, _abrir)


async def cerrar_runner_con_timeout(runner: web.AppRunner) -> None:
    """Cierra el runner aiohttp con un tope para no quedarse colgado.

    Sin timeout, una conexión SSE pendiente puede mantener
    ``runner.cleanup()`` bloqueado indefinidamente. Avisamos antes a
    los suscriptores SSE para que cierren su bucle, y luego forzamos
    el cierre con un timeout duro.
    """
    cerrar_todas_las_suscripciones_sse()
    try:
        await asyncio.wait_for(
            runner.shutdown(), timeout=TIMEOUT_SHUTDOWN_SEGUNDOS,
        )
    except asyncio.TimeoutError:
        logger.warning(
            "runner.shutdown() superó %.1fs — forzando cleanup",
            TIMEOUT_SHUTDOWN_SEGUNDOS,
        )
    try:
        await asyncio.wait_for(
            runner.cleanup(), timeout=TIMEOUT_SHUTDOWN_SEGUNDOS,
        )
    except asyncio.TimeoutError:
        logger.warning(
            "runner.cleanup() superó %.1fs — saliendo de todos modos",
            TIMEOUT_SHUTDOWN_SEGUNDOS,
        )


# ─── Modo consulta (sin XMPP, sobre la BD SQLite) ───────────────────────────

async def ejecutar_modo_consulta(
    config_profesor: dict[str, Any],
    puerto: int,
    abrir_navegador: bool,
) -> None:
    """Arranca el dashboard sobre la BD SQLite, sin XMPP.

    Si la BD está vacía, se siembra una ejecución demo para que el
    profesor pueda explorar la interfaz desde el primer arranque.
    """
    ruta_db = config_profesor.get("persistencia", {}).get(
        "ruta_db", "data/supervisor.db",
    )
    almacen = AlmacenSupervisor(ruta_db)
    sembrar_demo_si_vacio(almacen)

    grupos_iniciales = []
    try:
        ejecuciones = almacen.listar_ejecuciones()
        if ejecuciones:
            primera = almacen.obtener_ejecucion(ejecuciones[0]["id"])
            grupos_iniciales = primera.get("grupos", [])
    except Exception as error:
        logger.warning(
            "No se pudo precargar la última ejecución: %s", error,
        )

    agente_simulado = AgenteConsulta(
        almacen=almacen,
        grupos=grupos_iniciales,
        timeouts=config_profesor.get("timeouts", {}),
    )

    config_web = config_profesor.get("web", {})
    auth_usuario = config_web.get("auth_usuario", "")
    auth_contrasena = config_web.get("auth_contrasena", "")

    middlewares = []
    if auth_usuario and auth_contrasena:
        middlewares.append(
            crear_middleware_auth(auth_usuario, auth_contrasena),
        )
        logger.info(
            "Autenticación HTTP Basic activada (usuario: %s)",
            auth_usuario,
        )

    app = web.Application(middlewares=middlewares)
    registrar_rutas(app)
    app["agente"] = agente_simulado
    app["modo"] = MODO_CONSULTA

    evento_parada = asyncio.Event()
    app["evento_parada"] = evento_parada

    runner = web.AppRunner(app)
    await runner.setup()
    sitio = web.TCPSite(runner, "0.0.0.0", puerto)
    await sitio.start()

    url = URL_DASHBOARD_PATRON.format(puerto=puerto)
    logger.info(
        "Modo CONSULTA — dashboard disponible en %s "
        "(BD: %s, ejecuciones: %d)",
        url, ruta_db, len(almacen.listar_ejecuciones()),
    )
    logger.info("Pulsa Ctrl+C o el botón Finalizar para detener.")

    bucle = asyncio.get_running_loop()
    registrar_senales_parada(bucle, evento_parada)

    if abrir_navegador:
        programar_apertura_navegador(url)

    await evento_parada.wait()

    almacen.cerrar()
    await cerrar_runner_con_timeout(runner)
    logger.info("Modo consulta finalizado.")


# ─── Modo activo (con XMPP) ─────────────────────────────────────────────────

async def ejecutar_modo_activo(
    config_general: dict[str, Any],
    config_profesor: dict[str, Any],
    puerto: int,
    abrir_navegador: bool,
) -> None:
    """Arranca el agente SPADE conectado al servidor XMPP del proyecto.

    En esta primera etapa el agente sigue mostrando el dashboard pero
    no añade behaviours de inyección — esos se incorporarán en una
    iteración posterior. La conexión XMPP se establece para verificar
    que el JID y las credenciales son correctos antes de seguir.
    """
    perfil_activo = config_general.get("perfil_xmpp_activo", "local")
    perfiles = config_general.get("perfiles_xmpp", {})
    if perfil_activo not in perfiles:
        logger.error(
            "Perfil XMPP '%s' no encontrado en config.yaml",
            perfil_activo,
        )
        sys.exit(1)
    config_xmpp = perfiles[perfil_activo]

    identidad = config_profesor.get("identidad", {})
    usuario = identidad.get("usuario", "profesor_emergencias")
    contrasena = identidad.get(
        "contrasena", "profesor_emergencias_pass",
    )

    # Forzamos puerto del CLI sobre el del YAML para facilitar pruebas
    config_web = dict(config_profesor.get("web", {}))
    config_web["puerto"] = puerto
    config_supervisor = dict(config_profesor)
    config_supervisor["web"] = config_web
    config_supervisor["modo_arranque"] = MODO_ACTIVO

    logger.info(
        "Modo ACTIVO — perfil XMPP '%s' (servidor: %s:%d)",
        perfil_activo, config_xmpp.get("servidor"),
        config_xmpp.get("puerto"),
    )

    from agente_profesor.agente_supervisor import SupervisorEmergencias
    from utils import arrancar_agente, crear_agente

    agente = crear_agente(
        SupervisorEmergencias, usuario, contrasena, config_xmpp,
    )
    agente.config_supervisor = config_supervisor

    await arrancar_agente(agente, config_xmpp)

    url = URL_DASHBOARD_PATRON.format(puerto=puerto)
    logger.info(
        "Supervisor arrancado (JID: %s) — dashboard en %s",
        agente.jid, url,
    )

    evento_parada = asyncio.Event()
    if hasattr(agente, "web") and hasattr(agente.web, "app"):
        agente.web.app["evento_parada"] = evento_parada
        agente.web.app["modo"] = MODO_ACTIVO

    bucle = asyncio.get_running_loop()
    registrar_senales_parada(bucle, evento_parada)

    if abrir_navegador:
        programar_apertura_navegador(url)

    logger.info("Pulsa Ctrl+C o el botón Finalizar para detener.")
    await evento_parada.wait()

    await agente.detener()
    await agente.stop()
    logger.info("Supervisor detenido correctamente.")


# ─── Punto de entrada ──────────────────────────────────────────────────────

def parsear_argumentos() -> argparse.Namespace:
    """Parsea los argumentos de línea de órdenes."""
    parser = argparse.ArgumentParser(
        description=(
            "Lanzador del agente supervisor del profesor — Villa Olivar"
        ),
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=(
            "Modos disponibles:\n"
            "  consulta  Dashboard sobre BD SQLite (sin XMPP)\n"
            "  activo    Agente SPADE completo conectado a XMPP\n"
        ),
    )
    parser.add_argument(
        "--modo",
        choices=[MODO_CONSULTA, MODO_ACTIVO],
        default=MODO_CONSULTA,
        help=f"Modo de ejecución (default: {MODO_CONSULTA})",
    )
    parser.add_argument(
        "--config",
        default=RUTA_CONFIG_GENERAL_DEFECTO,
        help=(
            "Ruta al config.yaml del proyecto "
            f"(default: {RUTA_CONFIG_GENERAL_DEFECTO})"
        ),
    )
    parser.add_argument(
        "--config-profesor",
        default=RUTA_CONFIG_PROFESOR_DEFECTO,
        help=(
            "Ruta al config_profesor.yaml "
            f"(default: {RUTA_CONFIG_PROFESOR_DEFECTO})"
        ),
    )
    parser.add_argument(
        "--puerto",
        type=int,
        default=PUERTO_WEB_DEFECTO,
        help=f"Puerto del dashboard (default: {PUERTO_WEB_DEFECTO})",
    )
    parser.add_argument(
        "--no-abrir-navegador",
        action="store_true",
        help="No abrir el dashboard automáticamente en el navegador",
    )
    resultado = parser.parse_args()
    return resultado


def decidir_apertura_navegador(
    config_profesor: dict[str, Any],
    flag_cli_no_abrir: bool,
) -> bool:
    """Combina la preferencia del YAML con el flag CLI.

    Apertura por defecto: ``true``. El flag ``--no-abrir-navegador``
    siempre tiene prioridad sobre la preferencia del YAML.
    """
    preferencia_yaml = config_profesor.get("web", {}).get(
        "abrir_navegador", True,
    )
    resultado = preferencia_yaml and not flag_cli_no_abrir
    return resultado


def main() -> None:
    """Punto de entrada principal del lanzador."""
    argumentos = parsear_argumentos()
    config_profesor = cargar_config_profesor(argumentos.config_profesor)
    abrir_navegador = decidir_apertura_navegador(
        config_profesor, argumentos.no_abrir_navegador,
    )

    try:
        if argumentos.modo == MODO_CONSULTA:
            asyncio.run(
                ejecutar_modo_consulta(
                    config_profesor,
                    argumentos.puerto,
                    abrir_navegador,
                ),
            )
        else:
            from utils import cargar_configuracion
            config_general = cargar_configuracion(argumentos.config)
            asyncio.run(
                ejecutar_modo_activo(
                    config_general,
                    config_profesor,
                    argumentos.puerto,
                    abrir_navegador,
                ),
            )
    except KeyboardInterrupt:
        logger.info("Ejecución interrumpida por el usuario.")


if __name__ == "__main__":
    main()
