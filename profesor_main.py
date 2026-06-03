"""Lanzador independiente del agente supervisor del profesor.

Permite arrancar el banco de pruebas en dos modos:

- ``consulta``: solo dashboard web sobre la BD SQLite del supervisor.
  Si la BD está vacía, se siembra automáticamente con una "ejecución
  demo" que reproduce el catálogo de muestra para que el profesor
  pueda explorar la interfaz desde el primer arranque.

- ``activo``: arranca el supervisor completo sobre HTTP/A2A —panel
  web, descubrimiento periódico contra el registro central REST,
  sondeo e inyección de escenarios—, crea una nueva ejecución en la
  BD y queda preparado para evaluar a los grupos descubiertos.

Uso::

    python profesor_main.py                       # modo consulta por defecto
    python profesor_main.py --modo activo
    python profesor_main.py --puerto 8000 --no-abrir-navegador

Toda la configuración se lee del fichero unificado del proyecto,
``config/config.yaml``.
"""
import argparse
import asyncio
import logging
import os
import signal
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
import webbrowser
from pathlib import Path
from typing import Any, Optional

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

# La importación del supervisor (modo activo) se aplaza hasta
# ``ejecutar_modo_activo`` para que el modo consulta no cargue las
# dependencias del transporte HTTP/A2A si no se van a usar.

# ─── Configuración global del logging ────────────────────────────────────────
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s — %(message)s",
    datefmt="%H:%M:%S",
)
logger = logging.getLogger("profesor_main")


# ─── Constantes simbólicas ──────────────────────────────────────────────────

RUTA_CONFIG_DEFECTO = "config/config.yaml"
PUERTO_WEB_DEFECTO = 8000
URL_DASHBOARD_PATRON = "http://localhost:{puerto}/supervisor"
TIMEOUT_SHUTDOWN_SEGUNDOS = 3.0
RETARDO_APERTURA_NAVEGADOR_SEGUNDOS = 0.6
MODO_CONSULTA = "consulta"
MODO_ACTIVO = "activo"


# ─── Carga de la configuración ──────────────────────────────────────────────

def cargar_config(ruta: str) -> dict[str, Any]:
    """Carga el fichero de configuración unificado del proyecto.

    Si el fichero falta, se aborta con un mensaje claro en lugar de
    propagar un ``FileNotFoundError`` sin contexto.
    """
    ruta_path = Path(ruta)
    resultado: dict[str, Any] = {}
    if not ruta_path.exists():
        logger.error("No se encontró el fichero de configuración: %s", ruta)
        sys.exit(1)
    with open(ruta_path, "r", encoding="utf-8") as fichero:
        resultado = yaml.safe_load(fichero) or {}
    logger.info("Configuración cargada desde %s", ruta)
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
    config: dict[str, Any],
    puerto: int,
    abrir_navegador: bool,
) -> None:
    """Arranca el dashboard sobre la BD SQLite, sin descubrimiento A2A.

    Si la BD está vacía, se siembra una ejecución demo para que el
    profesor pueda explorar la interfaz desde el primer arranque.
    """
    ruta_db = config.get("persistencia", {}).get(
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
        timeouts=config.get("timeouts", {}),
    )

    config_web = config.get("web", {})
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
    config: dict[str, Any],
    puerto: int,
    abrir_navegador: bool,
) -> None:
    """Arranca el supervisor del Nivel 3 (HTTP/A2A, sin XMPP).

    El supervisor del N3 ya no es un agente SPADE: levanta el
    servidor aiohttp del panel y la tarea de descubrimiento periódico
    contra el registro REST del perfil activo. El sondeo y la
    inyección viven en módulos puros listos para cablearse en una
    fase posterior; mientras tanto, el panel muestra la sidebar
    acumulativa con los grupos descubiertos.
    """
    # Forzamos puerto del CLI sobre el del YAML para facilitar pruebas.
    config_web = dict(config.get("web", {}))
    config_web["puerto"] = puerto
    config_supervisor = dict(config)
    config_supervisor["web"] = config_web
    config_supervisor["modo_arranque"] = MODO_ACTIVO

    perfil_registro = config_supervisor.get(
        "perfil_registro_activo", "docker",
    )
    perfil_info = (
        config_supervisor.get("perfiles_registro", {})
        .get(perfil_registro, {})
    )
    logger.info(
        "Modo ACTIVO — perfil de registro '%s' (URL: %s)",
        perfil_registro, perfil_info.get("url_base", "—"),
    )

    from agente_profesor.agente_supervisor import SupervisorEmergencias

    supervisor = SupervisorEmergencias(config_supervisor)
    # Creamos el evento antes de arrancar y se lo pasamos al
    # supervisor para que lo inyecte en ``app[...]`` antes de
    # ``runner.setup()``; modificarlo después dispara el
    # ``DeprecationWarning`` de aiohttp.
    evento_parada = asyncio.Event()
    await supervisor.arrancar(evento_parada=evento_parada)

    url = URL_DASHBOARD_PATRON.format(puerto=puerto)
    logger.info(
        "Supervisor arrancado — dashboard en %s", url,
    )

    bucle = asyncio.get_running_loop()
    registrar_senales_parada(bucle, evento_parada)

    if abrir_navegador:
        programar_apertura_navegador(url)

    logger.info("Pulsa Ctrl+C o el botón Finalizar para detener.")
    await evento_parada.wait()

    await supervisor.detener()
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
            "  consulta  Dashboard sobre la BD SQLite (sin descubrimiento)\n"
            "  activo    Supervisor completo sobre HTTP/A2A\n"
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
        default=RUTA_CONFIG_DEFECTO,
        help=(
            "Ruta al fichero de configuración unificado del proyecto "
            f"(default: {RUTA_CONFIG_DEFECTO})"
        ),
    )
    parser.add_argument(
        "--perfil-registro",
        default=None,
        help=(
            "Perfil del registro REST (p. ej. 'docker' o 'servidor'). "
            "Sobrescribe perfil_registro_activo de config/config.yaml "
            "para esta ejecución; solo tiene efecto en modo activo."
        ),
    )
    parser.add_argument(
        "--puerto",
        type=int,
        default=None,
        help=(
            "Puerto del dashboard. Si se omite, se toma de "
            "config/config.yaml (web.puerto). Si tampoco está, "
            f"se usa {PUERTO_WEB_DEFECTO}."
        ),
    )
    parser.add_argument(
        "--no-abrir-navegador",
        action="store_true",
        help="No abrir el dashboard automáticamente en el navegador",
    )
    resultado = parser.parse_args()
    return resultado


def decidir_puerto(
    config: dict[str, Any],
    puerto_cli: Optional[int],
) -> int:
    """Combina el puerto del CLI con el del YAML.

    Precedencia (mayor a menor): ``--puerto`` explícito en la línea
    de comandos, ``web.puerto`` del ``config/config.yaml``, valor
    por defecto del módulo. Hacerlo en este orden permite que la
    configuración del proyecto fije el puerto canónico sin tocar
    código, y al mismo tiempo deja al usuario sobrescribirlo de
    forma puntual desde la línea de comandos cuando lo necesite
    (por ejemplo para correr dos instancias en paralelo).
    """
    if puerto_cli is not None:
        resultado = puerto_cli
    else:
        puerto_yaml = config.get("web", {}).get("puerto", None)
        if isinstance(puerto_yaml, int) and puerto_yaml > 0:
            resultado = puerto_yaml
        else:
            resultado = PUERTO_WEB_DEFECTO
    return resultado


def decidir_apertura_navegador(
    config: dict[str, Any],
    flag_cli_no_abrir: bool,
) -> bool:
    """Combina la preferencia del YAML con el flag CLI.

    Apertura por defecto: ``true``. El flag ``--no-abrir-navegador``
    siempre tiene prioridad sobre la preferencia del YAML.
    """
    preferencia_yaml = config.get("web", {}).get(
        "abrir_navegador", True,
    )
    resultado = preferencia_yaml and not flag_cli_no_abrir
    return resultado


def decidir_perfil_registro(
    config: dict[str, Any],
    perfil_cli: Optional[str],
) -> str:
    """Combina el perfil del registro REST del CLI con el del YAML.

    Precedencia (mayor a menor): ``--perfil-registro`` explícito en
    la línea de órdenes y ``perfil_registro_activo`` del
    ``config/config.yaml``. El perfil resultante debe estar definido
    en el bloque ``perfiles_registro``; si no lo está, se aborta con
    un mensaje que enumera los perfiles disponibles, en lugar de
    arrancar el modo activo contra un registro inexistente.
    """
    perfiles_definidos = config.get("perfiles_registro", {})
    perfil_yaml = config.get("perfil_registro_activo")
    if perfil_cli is not None:
        perfil_elegido = perfil_cli
    else:
        perfil_elegido = perfil_yaml
    if perfil_elegido not in perfiles_definidos:
        nombres = ", ".join(sorted(perfiles_definidos))
        disponibles = nombres if nombres else "(ninguno)"
        logger.error(
            "Perfil de registro '%s' desconocido. Perfiles "
            "disponibles en config/config.yaml: %s",
            perfil_elegido, disponibles,
        )
        sys.exit(1)
    if perfil_cli is not None and perfil_cli != perfil_yaml:
        logger.info(
            "Perfil de registro '%s' impuesto por --perfil-registro "
            "(config/config.yaml indicaba '%s').",
            perfil_cli, perfil_yaml,
        )
    return perfil_elegido


# ─── Liberación automática del puerto en el arranque ───────────────────────

# Segundos a esperar entre cada comprobación de si el puerto se ha
# liberado tras pedir el cierre limpio o tras un kill. Suficiente para
# que aiohttp termine y el SO marque el socket como reutilizable.
PAUSA_POLL_PUERTO_SEGUNDOS = 0.3

# Tope total de espera tras cada intento (endpoint, kill) antes de
# rendirse. ~3 s cubre cierres ordenados con un poco de margen sin
# alargar mucho el arranque cuando algo va realmente mal.
TIMEOUT_LIBERACION_PUERTO_SEGUNDOS = 3.0


def _puerto_libre(puerto: int) -> bool:
    """Devuelve True si el puerto se puede bindear ahora mismo.

    Usa un socket efímero con ``SO_REUSEADDR`` para reproducir lo
    que hará luego aiohttp: si el bind sale bien y se cierra, el
    puerto está libre. Si falla con EADDRINUSE, está ocupado.
    """
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    libre = False
    try:
        sock.bind(("0.0.0.0", puerto))
        libre = True
    except OSError:
        libre = False
    finally:
        sock.close()
    return libre


def _esperar_a_que_se_libere(puerto: int, timeout: float) -> bool:
    """Polling corto a la espera de que el puerto quede libre."""
    fin = time.monotonic() + timeout
    libre = _puerto_libre(puerto)
    while not libre and time.monotonic() < fin:
        time.sleep(PAUSA_POLL_PUERTO_SEGUNDOS)
        libre = _puerto_libre(puerto)
    return libre


def _intentar_cierre_limpio_via_endpoint(puerto: int) -> bool:
    """Pide a un eventual supervisor previo que se cierre solo.

    El endpoint ``/supervisor/api/finalizar`` exige la cabecera
    ``X-Requested-With: XMLHttpRequest`` (defensa anti-CSRF). Si la
    respuesta es 200, esperamos a que el proceso muera y libere el
    puerto. Si el endpoint no existe (otro proceso ajeno) o la
    conexión falla, devolvemos ``False`` sin ruido.
    """
    url = f"http://localhost:{puerto}/supervisor/api/finalizar"
    peticion = urllib.request.Request(
        url, method="POST",
        headers={"X-Requested-With": "XMLHttpRequest"},
    )
    try:
        with urllib.request.urlopen(peticion, timeout=2.0) as resp:
            cierre_aceptado = resp.status == 200
    except (
        urllib.error.URLError, urllib.error.HTTPError,
        ConnectionError, TimeoutError, OSError,
    ):
        cierre_aceptado = False
    return cierre_aceptado


def _pids_en_puerto(puerto: int) -> list[int]:
    """Devuelve los PIDs que ahora mismo escuchan en ``puerto``.

    Llama a ``lsof -ti :PUERTO`` (presente en macOS y la mayoría de
    distribuciones Linux). Si ``lsof`` no está disponible, devuelve
    una lista vacía y dejamos al usuario el cierre manual.
    """
    pids: list[int] = []
    try:
        salida = subprocess.run(
            ["lsof", "-ti", f":{puerto}"],
            capture_output=True, text=True, timeout=2.0, check=False,
        )
    except (FileNotFoundError, subprocess.TimeoutExpired):
        return pids
    for linea in salida.stdout.splitlines():
        linea = linea.strip()
        if linea.isdigit():
            pids.append(int(linea))
    return pids


def _intentar_kill_de_pids(pids: list[int]) -> None:
    """Manda SIGTERM a cada PID. Errores silenciados a propósito."""
    for pid in pids:
        try:
            os.kill(pid, signal.SIGTERM)
            logger.warning("Enviado SIGTERM al proceso PID %d", pid)
        except (ProcessLookupError, PermissionError) as error:
            logger.warning(
                "No se pudo matar el proceso PID %d: %s", pid, error,
            )


def liberar_puerto_si_ocupado(puerto: int) -> bool:
    """Asegura que el puerto está libre antes de arrancar el servidor.

    Estrategia de tres pasos, cada uno más invasivo que el anterior:

    1. **Comprobación rápida.** Si el puerto ya está libre,
       devolvemos ``True`` sin tocar nada.
    2. **Cierre limpio.** Intentamos que un supervisor anterior se
       finalice solo a través de ``/supervisor/api/finalizar``. Si
       responde, esperamos hasta ``TIMEOUT_LIBERACION_PUERTO_SEGUNDOS``
       a que el puerto quede libre.
    3. **Kill duro.** Si el endpoint no responde o el proceso no se
       muere a tiempo, resolvemos los PIDs que escuchan en el
       puerto con ``lsof -ti`` y les enviamos SIGTERM. Esperamos
       de nuevo a que el puerto se libere.

    Devuelve ``True`` si el puerto quedó libre, ``False`` si nada
    funcionó (en cuyo caso el llamante mostrará el diagnóstico
    completo y abortará).
    """
    if _puerto_libre(puerto):
        return True

    logger.warning(
        "Puerto %d ocupado al arrancar; intentando liberarlo "
        "automáticamente.", puerto,
    )

    if _intentar_cierre_limpio_via_endpoint(puerto):
        logger.info(
            "Supervisor previo aceptó el cierre limpio; esperando a "
            "que libere el puerto…",
        )
        if _esperar_a_que_se_libere(
            puerto, TIMEOUT_LIBERACION_PUERTO_SEGUNDOS,
        ):
            return True

    pids = _pids_en_puerto(puerto)
    if pids:
        logger.warning(
            "El puerto %d sigue retenido por PID(s) %s; enviando "
            "SIGTERM.", puerto, ", ".join(str(p) for p in pids),
        )
        _intentar_kill_de_pids(pids)
        if _esperar_a_que_se_libere(
            puerto, TIMEOUT_LIBERACION_PUERTO_SEGUNDOS,
        ):
            return True

    return False


def _diagnosticar_puerto_ocupado(puerto: int) -> None:
    """Imprime un mensaje claro cuando el puerto ya está en uso.

    En vez de propagar un traceback de ``OSError [Errno 48]`` que
    asusta al usuario y oculta la solución, emitimos el mismo
    diagnóstico que daríamos por chat: qué pasa, cómo comprobarlo y
    las dos vías más rápidas para liberar el puerto (cierre limpio
    vía endpoint o ``kill`` del proceso que lo retiene).
    """
    logger.error(
        "No se puede arrancar: el puerto %d ya está ocupado por "
        "otro proceso.", puerto,
    )
    logger.error(
        "  • Para ver quién lo retiene:  lsof -i :%d", puerto,
    )
    logger.error(
        "  • Para cerrarlo limpiamente (si era otro supervisor):  "
        "curl -s -X POST -H 'X-Requested-With: XMLHttpRequest' "
        "http://localhost:%d/supervisor/api/finalizar",
        puerto,
    )
    logger.error(
        "  • Para forzar el cierre del proceso que lo retiene:  "
        "kill $(lsof -ti :%d)",
        puerto,
    )
    logger.error(
        "  • O bien arranca este supervisor en otro puerto:  "
        "python profesor_main.py --modo <modo> --puerto <otro>",
    )


def main() -> None:
    """Punto de entrada principal del lanzador."""
    argumentos = parsear_argumentos()
    config = cargar_config(argumentos.config)
    puerto = decidir_puerto(config, argumentos.puerto)
    abrir_navegador = decidir_apertura_navegador(
        config, argumentos.no_abrir_navegador,
    )

    # El perfil del registro REST solo importa en modo activo; se
    # decide y valida aquí (--perfil-registro tiene prioridad sobre
    # el YAML) para fallar pronto si el perfil es desconocido.
    if argumentos.modo == MODO_ACTIVO:
        config["perfil_registro_activo"] = decidir_perfil_registro(
            config, argumentos.perfil_registro,
        )

    # Liberación automática del puerto antes del arranque: cubre el
    # caso de un supervisor previo que no se cerró bien (Ctrl+C
    # brusco, kill -9, terminal cerrado). Si el puerto sigue
    # ocupado tras los intentos, se muestra el diagnóstico amable y
    # se aborta sin traza.
    if not liberar_puerto_si_ocupado(puerto):
        _diagnosticar_puerto_ocupado(puerto)
        sys.exit(1)

    try:
        if argumentos.modo == MODO_CONSULTA:
            asyncio.run(
                ejecutar_modo_consulta(
                    config,
                    puerto,
                    abrir_navegador,
                ),
            )
        else:
            asyncio.run(
                ejecutar_modo_activo(
                    config,
                    puerto,
                    abrir_navegador,
                ),
            )
    except KeyboardInterrupt:
        logger.info("Ejecución interrumpida por el usuario.")
    except OSError as error:
        # Cinturón de seguridad: si el bind falla pese a haber
        # liberado el puerto (carrera, kernel lento, otro proceso
        # se hizo con él en milisegundos), seguimos mostrando el
        # diagnóstico sin traza en lugar de soltar el OSError.
        import errno as _errno
        if error.errno in (
            _errno.EADDRINUSE, _errno.EACCES, 48, 98,
        ):
            _diagnosticar_puerto_ocupado(puerto)
            sys.exit(1)
        raise


if __name__ == "__main__":
    main()
