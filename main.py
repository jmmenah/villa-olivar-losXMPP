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

from spade.agent import Agent

from utils import cargar_configuracion, crear_agente, arrancar_agente

# ─── Configuración del registro de trazas ────────────────────────────────────
logging.basicConfig(
    level=logging.INFO,
    format="[%(levelname)s] %(message)s"
)
logger = logging.getLogger(__name__)


async def main() -> None:
    """Función principal: carga configuración, crea agentes y los ejecuta."""
    # ── Cargar configuración ──
    config = cargar_configuracion()
    perfil_activo = config["perfil_xmpp_activo"]
    config_xmpp = config["perfiles_xmpp"][perfil_activo]
    perfil_llm_activo = config["perfil_llm_activo"]
    config_llm = config["perfiles_llm"][perfil_llm_activo]
    logger.info("Perfil XMPP activo: %s (%s:%d)",
                perfil_activo, config_xmpp["servidor"], config_xmpp["puerto"])
    logger.info("Perfil LLM activo: %s (%s)",
                perfil_llm_activo, config_llm.get("modelo", "sin-modelo"))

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

        # Crear instancia y arrancar el agente usando las funciones factoría
        agente = crear_agente(
            clase_agente,
            datos["usuario"],
            datos["contrasena"],
            config_xmpp,
            config_llm,
        )

        await arrancar_agente(agente, config_xmpp)
        agentes_vivos.append(agente)
        logger.info("Agente '%s' iniciado con JID: %s",
                    nombre, agente.jid)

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
