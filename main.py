"""
Lanzador principal del Sistema de Emergencias — Villa Olivar (Nivel 1).

Lee la configuración desde config.yaml, importa dinámicamente las clases
de los agentes y los arranca en el servidor XMPP configurado.

Autor(es): [Nombre del grupo]
Grupo: <denominación del grupo>
"""
import asyncio
import importlib
import logging
import random
import sys
from pathlib import Path
from typing import Any

import yaml
from spade.agent import Agent

# ─── Configuración del registro de trazas ────────────────────────────────────
logging.basicConfig(
    level=logging.INFO,
    format="[%(levelname)s] %(message)s"
)
logger = logging.getLogger(__name__)


def cargar_configuracion(ruta: str = "config.yaml") -> dict[str, Any]:
    """Carga la configuración completa desde el fichero YAML.

    Args:
        ruta: Ruta al fichero de configuración.

    Returns:
        Diccionario con toda la configuración del sistema.
    """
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
    """Construye el JID completo a partir del nombre de usuario y el perfil XMPP.

    Args:
        usuario: Nombre de usuario del agente.
        config_xmpp: Diccionario con la configuración del perfil XMPP activo.

    Returns:
        JID completo en formato 'usuario@servidor'.
    """
    resultado = f"{usuario}@{config_xmpp['servidor']}"
    return resultado


async def main() -> None:
    """Función principal: carga configuración, crea agentes y los ejecuta."""
    # ── Cargar configuración ──
    config = cargar_configuracion()
    perfil_activo = config["perfil_xmpp_activo"]
    config_xmpp = config["perfiles_xmpp"][perfil_activo]
    logger.info("Perfil XMPP activo: %s (%s:%d)",
                perfil_activo, config_xmpp["servidor"], config_xmpp["puerto"])

    # ── Crear agentes dinámicamente ──
    agentes_vivos: list[Agent] = []
    agentes_config = config["agentes"]

    # Orden aleatorio deliberado: fuerza tolerancia a la ausencia temporal
    nombres_agentes = list(agentes_config.keys())
    random.shuffle(nombres_agentes)

    for nombre in nombres_agentes:
        datos = agentes_config[nombre]
        if not datos.get("activo", False):
            logger.info("Agente '%s' marcado como inactivo. Omitiendo.", nombre)
            continue

        # Importar dinámicamente la clase del agente
        try:
            modulo = importlib.import_module(datos["modulo"])
            clase_agente = getattr(modulo, datos["clase"])
        except (ImportError, AttributeError) as error:
            logger.error("No se pudo cargar el agente '%s': %s", nombre, error)
            continue

        # Construir JID y crear instancia
        jid = construir_jid(datos["usuario"], config_xmpp)
        agente = clase_agente(
            jid,
            datos["contrasena"],
            verify_security=config_xmpp.get("verificar_seguridad", False),
            auto_register=config_xmpp.get("registro_automatico", True)
        )

        await agente.start()
        agentes_vivos.append(agente)
        logger.info("Agente '%s' iniciado con JID: %s", nombre, jid)

    logger.info("Agentes activos: %s",
                ", ".join(a.name for a in agentes_vivos))

    # ── Mantener agentes en ejecución ──
    # TODO: Aquí el grupo debe añadir la lógica para inyectar
    # la emergencia inicial (o leerla de un fichero de escenario).
    try:
        ejecucion_activa = True
        while ejecucion_activa:
            await asyncio.sleep(1)
            # Comprobar si todos los agentes siguen vivos
            alguno_vivo = any(a.is_alive() for a in agentes_vivos)
            if not alguno_vivo:
                ejecucion_activa = False
    except KeyboardInterrupt:
        logger.info("Interrupción recibida. Deteniendo agentes...")

    # ── Detener agentes ──
    for agente in agentes_vivos:
        if agente.is_alive():
            await agente.stop()
            logger.info("Agente '%s' detenido.", agente.name)

    logger.info("Sistema finalizado.")


if __name__ == "__main__":
    asyncio.run(main())
