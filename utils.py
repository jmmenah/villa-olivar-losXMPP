"""
Módulo de utilidades para el Sistema de Emergencias — Villa Olivar.

Centraliza funciones comunes (carga de configuración, construcción de JID
y creación/arranque de agentes SPADE) para evitar duplicación entre
main.py y los tests.

En SPADE 4.x los parámetros de conexión se reparten entre el constructor
del agente (port, verify_security) y el método start() (auto_register).
Las funciones factoría de este módulo encapsulan esa separación para que
el código cliente no tenga que recordar estos detalles.

Autor(es): [Nombre del grupo]
Grupo: <denominación del grupo>
"""
import logging
import sys
from pathlib import Path
from typing import Any

import yaml
from spade.agent import Agent

logger = logging.getLogger(__name__)


# ─── Carga de configuración ──────────────────────────────────────────────────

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
        logger.error(
            "No se encontró el fichero de configuración: %s", ruta_config
        )
        sys.exit(1)
    except yaml.YAMLError as error:
        logger.error("Error al parsear %s: %s", ruta_config, error)
        sys.exit(1)
    return resultado


# ─── Construcción de JID ─────────────────────────────────────────────────────

def construir_jid(usuario: str, config_xmpp: dict[str, Any]) -> str:
    """Construye el JID completo a partir del nombre de usuario y el perfil.

    Args:
        usuario: Nombre de usuario del agente.
        config_xmpp: Diccionario con la configuración del perfil XMPP activo.

    Returns:
        JID completo en formato 'usuario@servidor'.
    """
    resultado = f"{usuario}@{config_xmpp['servidor']}"
    return resultado


# ─── Funciones factoría para agentes SPADE ───────────────────────────────────

def crear_agente(
    clase_agente: type[Agent],
    usuario: str,
    contrasena: str,
    config_xmpp: dict[str, Any],
) -> Agent:
    """Crea una instancia de agente SPADE con los parámetros de conexión.

    Construye el JID y pasa al constructor únicamente los parámetros que
    este acepta (port y verify_security).  El parámetro auto_register
    se gestiona aparte en arrancar_agente(), ya que pertenece a start().

    Args:
        clase_agente: Clase (o subclase) de spade.agent.Agent a instanciar.
        usuario: Nombre de usuario del agente (sin dominio).
        contrasena: Contraseña del agente en el servidor XMPP.
        config_xmpp: Diccionario con la configuración del perfil XMPP activo.

    Returns:
        Instancia del agente, lista para ser arrancada con arrancar_agente().
    """
    jid = construir_jid(usuario, config_xmpp)
    resultado = clase_agente(
        jid,
        contrasena,
        port=config_xmpp.get("puerto", 5222),
        verify_security=config_xmpp.get("verificar_seguridad", False),
    )
    return resultado


async def arrancar_agente(
    agente: Agent,
    config_xmpp: dict[str, Any],
) -> None:
    """Arranca un agente SPADE pasando auto_register a start().

    En SPADE 4.x, auto_register es parámetro de start(), no del
    constructor.  Esta función encapsula esa particularidad.

    Args:
        agente: Instancia del agente ya creada con crear_agente().
        config_xmpp: Diccionario con la configuración del perfil XMPP activo.
    """
    auto_registro = config_xmpp.get("registro_automatico", True)
    await agente.start(auto_register=auto_registro)
