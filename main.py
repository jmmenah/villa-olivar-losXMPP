"""
Lanzador principal del Sistema de Emergencias — Villa Olivar (Nivel 1).

Lee la configuración desde config.yaml, importa dinámicamente las clases
de los agentes y los arranca en el servidor XMPP configurado.

Autor(es): Javier Lara Gaitán (jlg00063@ujaen.es), Juan Manuel Mena Hernández (jmmh0005@red.ujaen.es),
Mario Guijarro Navío (mgn00034@red.ujaen.es), Víctor Jiménez Martos (vjm00012@red.ujaen.es).

Grupo: LosXMPP
"""
import asyncio
import importlib
import logging
import sys
import socket
from pathlib import Path
from typing import Any
import random

import yaml
from spade.agent import Agent

from agentes.agente_emisorEmergencia import EmisorEmergencia
from ontologia.ontologia_emergencia import AlertaEmergencia, Ubicacion


# ─── Configuración del registro de trazas ────────────────────────────────────
from agentes.agente_emisorEmergencia import EmisorEmergencia
from ontologia.ontologia_emergencia import AlertaEmergencia, Ubicacion

_original_getaddrinfo = socket.getaddrinfo

def parche_dns_windows(host, port, family=0, type=0, proto=0, flags=0):
    if host == 'localhost':
        host = '127.0.0.1'
    return _original_getaddrinfo(host, port, family, type, proto, flags)

socket.getaddrinfo = parche_dns_windows
# ─────────────────────────────────────────────────────────────────────────────

logging.basicConfig(
    level=logging.INFO,
    format="[%(levelname)s] %(message)s"
)
logger = logging.getLogger(__name__)

logging.getLogger("spade").setLevel(logging.WARNING)
logging.getLogger("aiohttp").setLevel(logging.WARNING)
logging.getLogger("slixmpp").setLevel(logging.WARNING)


def cargar_configuracion(ruta: str = "config.yaml") -> dict[str, Any]:
    """Carga la configuración completa desde el fichero YAML."""
    ruta_config = Path(ruta)
    resultado = {}

    try:
        with open(ruta_config, "r", encoding="utf-8") as fichero:
            resultado = yaml.safe_load(fichero)
        logger.info("Configuración cargada desde %s", ruta_config)
    except FileNotFoundError:
        logger.error("No se encontró el fichero de configuración: %s", ruta_config)
        sys.exit(1)
    except yaml.YAMLError as error:
        logger.error("Error al parsear %s: %s", ruta_config, error)
        sys.exit(1)
    return resultado


def construir_jid(usuario: str, config_xmpp: dict[str, Any]) -> str:
    """Construye el JID completo a partir del nombre de usuario y el perfil XMPP."""
    resultado = f"{usuario}@{config_xmpp['servidor']}"
    return resultado


async def main() -> None:
    """Función principal: carga configuración, crea agentes y los ejecuta."""
    config = cargar_configuracion()
    perfil_activo = config["perfil_xmpp_activo"]
    config_xmpp = config["perfiles_xmpp"][perfil_activo]
    perfil_llm_activo = config.get("perfil_llm_activo", "local")
    config_llm = config.get("perfiles_llm", {}).get(perfil_llm_activo, {})

    if "puerto" not in config_xmpp:
        logger.error("El perfil XMPP '%s' no define 'puerto' en config.yaml", perfil_activo)
        sys.exit(1)

    puerto_xmpp = config_xmpp["puerto"]

    logger.info("Perfil XMPP activo: %s (%s:%d)",
                perfil_activo, config_xmpp["servidor"], puerto_xmpp)
    logger.info("Perfil LLM activo: %s", perfil_llm_activo)

    # ── Crear agentes dinámicamente ──
    agentes_vivos: list[Agent] = []
    directorio_servicios: dict[str, str] = {}
    agentes_config = config["agentes"]
    config_web = config.get("monitorizacion_web", {})

    # Orden aleatorio deliberado: fuerza tolerancia a la ausencia temporal
    nombres_agentes = list(agentes_config.keys())
    random.shuffle(nombres_agentes)

    for nombre in nombres_agentes:
        datos = agentes_config[nombre]
        if not datos.get("activo", False):
            logger.info("Agente '%s' marcado como inactivo. Omitiendo.", nombre)
            continue

        try:
            modulo = importlib.import_module(datos["modulo"])
            clase_agente = getattr(modulo, datos["clase"])
        except (ImportError, AttributeError) as error:
            logger.error("No se pudo cargar el agente '%s': %s", nombre, error)
            continue

        jid = construir_jid(datos["usuario"], config_xmpp)

        kwargs_agente = {
            "verify_security": config_xmpp.get("verificar_seguridad", False),
            "auto_register": config_xmpp.get("registro_automatico", True),
            "config_llm": config_llm,
        }

        if nombre == "centralita":
            kwargs_agente.update(
                {
                    "web_habilitada": config_web.get("habilitada", True),
                    "web_host": config_web.get("hostname", "127.0.0.1"),
                    "web_port": config_web.get("puerto", 10000),
                }
            )

        agente = clase_agente(
            jid,
            datos["contrasena"],
            **kwargs_agente,
        )

        agente.xmpp_port = puerto_xmpp

        await agente.start()
        agentes_vivos.append(agente)
        directorio_servicios[nombre] = jid
        logger.info("Agente '%s' iniciado con JID: %s", nombre, jid)

    for agente in agentes_vivos:
        descubridor = getattr(agente, "descubridor", None)
        if descubridor is not None:
            descubridor.directorio_local.update(directorio_servicios)

        # Construir JID y crear instancia
        jid = construir_jid(datos["usuario"], config_xmpp)

        kwargs_agente = {
            "verify_security": config_xmpp.get("verificar_seguridad", False),
            "auto_register": config_xmpp.get("registro_automatico", True),
        }

        if nombre == "centralita":
            kwargs_agente.update(
                {
                    "web_habilitada": config_web.get("habilitada", True),
                    "web_host": config_web.get("hostname", "127.0.0.1"),
                    "web_port": config_web.get("puerto", 10000),
                }
            )

        agente = clase_agente(
            jid,
            datos["contrasena"],
            **kwargs_agente,
        )

        agente.xmpp_port = puerto_xmpp

        await agente.start()
        agentes_vivos.append(agente)
        directorio_servicios[nombre] = jid
        logger.info("Agente '%s' iniciado con JID: %s", nombre, jid)

    # Bootstrap local: compartir un directorio inicial entre agentes arrancados
    # en este mismo proceso para no depender del retardo (o ausencia) de MUC.
    for agente in agentes_vivos:
        descubridor = getattr(agente, "descubridor", None)
        if descubridor is not None:
            descubridor.directorio_local.update(directorio_servicios)

    logger.info("Agentes activos: %s",
                ", ".join(a.name for a in agentes_vivos))
    print("--------------------------------------------------------------------------------------------------")

    emisor = None
    try:
        await asyncio.sleep(5)

        centralita = None
        for a in agentes_vivos:
            if "centralita" in a.name:
                centralita = a
                break

        if centralita:
            logger.info("[SISTEMA] ¡EMERGENCIA: INCENDIO EN SECTOR 7!")

            alerta = AlertaEmergencia(
                id_emergencia="EMG-UJA-001",
                tipo_emergencia="incendio",
                prioridad="alta",
                ubicacion=Ubicacion(direccion="Sector 7, planta 2", coordenadas={"x": 37.7, "y": -3.7}),
                descripcion="Fuego detectado en el laboratorio. Se requiere intervención."
            )

            servidor = config_xmpp["servidor"]
            emisor = EmisorEmergencia(
                f"emisor@{servidor}",
                "password",
                centralita.jid,
                alerta
            )

            emisor.xmpp_port = puerto_xmpp

            await emisor.start(auto_register=config_xmpp.get("registro_automatico", True))

        ejecucion_activa = True

        while ejecucion_activa:
            await asyncio.sleep(1)
            # Comprobar si todos los agentes siguen vivos
            alguno_vivo = any(a.is_alive() for a in agentes_vivos)
            if not alguno_vivo:
                ejecucion_activa = False

    except Exception as e:
        logger.error("Error durante la inyección de la alerta:")
        logger.error(e)

    except KeyboardInterrupt:
        logger.info("Interrupción recibida. Deteniendo agentes...")

    if emisor and emisor.is_alive():
        await emisor.stop()

    for agente in agentes_vivos:
        if agente.is_alive():
            await agente.stop()
            logger.info("Agente '%s' detenido.", agente.name)

    logger.info("Sistema finalizado.")


if __name__ == "__main__":
    if sys.platform == 'win32':
        asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())
    asyncio.run(main())