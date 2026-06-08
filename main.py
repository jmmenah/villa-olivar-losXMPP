"""
Lanzador principal del Sistema de Emergencias — Villa Olivar (Nivel 3).

Orquesta el arranque de los agentes A2A del sistema. La secuencia es:

  1. Lee `config.yaml` (perfiles de red, A2A y modelo de lenguaje).
  2. Lee `agents.yaml` (definición de los cinco agentes) y conserva solo
     los marcados como activos.
  3. Construye una `EspecificacionAgente` por agente: resuelve el host
     según la visibilidad e inyecta en `parametros` el perfil de modelo
     de lenguaje activo y la configuración del registro REST.
  4. Importa dinámicamente cada clase concreta con `importlib`.
  5. Baraja el orden de arranque (si está configurado) y arranca cada
     agente con una pausa entre arranques.
  6. Mantiene el sistema activo hasta recibir Ctrl+C (SIGINT/SIGTERM).
  7. Detiene los agentes en orden inverso al de arranque.

Este lanzador sustituye al del Nivel 1 (XMPP/SPADE): en el Nivel 3 la
comunicación entre agentes es HTTP/A2A, no XMPP. Su estructura sigue la
del lanzador de referencia `factoria/lanzador.py` de la rama
`examen-alumno`, de modo que el mismo `agents.yaml` sirve para las dos
ramas.

Uso:
    python main.py

Autor(es): Javier Lara Gaitán (jlg00063@ujaen.es), Juan Manuel Mena Hernández (jmmh0005@red.ujaen.es),
Mario Guijarro Navío (mgn00034@red.ujaen.es), Víctor Jiménez Martos (vjm00012@red.ujaen.es).

Grupo: LosXMPP
"""
from __future__ import annotations

import asyncio
import importlib
import logging
import random
import signal
import sys
from pathlib import Path
from typing import Any

import yaml

from agentes.base_agente_a2a import BaseAgenteA2A, EspecificacionAgente

# ─── Constantes del lanzador ─────────────────────────────────────────────────

# Ruta del fichero de configuración de conexiones.
RUTA_CONFIG = "config.yaml"

# Nombre del fichero de agentes por defecto (si no lo fija config.yaml).
ARCHIVO_AGENTES_POR_DEFECTO = "agents.yaml"

# Código de salida cuando la configuración es inválida o falta un fichero.
CODIGO_ERROR_CONFIGURACION = 2

# Valor del campo `visibilidad` que identifica a un agente privado.
VISIBILIDAD_PRIVADO = "privado"

# Host de reserva si la sección `a2a` de config.yaml no lo define.
HOST_LOCAL = "127.0.0.1"

# Señales del sistema operativo que provocan el apagado ordenado.
SENALES_PARADA = (signal.SIGINT, signal.SIGTERM)

logging.basicConfig(level=logging.INFO, format="[%(levelname)s] %(message)s")
logger = logging.getLogger("main")

logging.getLogger("spade").setLevel(logging.WARNING)
logging.getLogger("aiohttp").setLevel(logging.WARNING)
logging.getLogger("slixmpp").setLevel(logging.WARNING)
logging.getLogger("LiteLLM").setLevel(logging.WARNING)
logging.getLogger("httpx").setLevel(logging.WARNING)


def cargar_yaml(ruta: Path) -> dict[str, Any]:
    """Lee un fichero YAML y lo devuelve como diccionario.

    Args:
        ruta: Ruta del fichero YAML que se quiere leer.

    Returns:
        El contenido del fichero como diccionario. Si el fichero no
        contiene un objeto YAML, devuelve el diccionario vacío.

    Raises:
        SystemExit: Si el fichero no existe.
    """
    if not ruta.is_file():
        logger.critical("No se encuentra el fichero de configuración '%s'.", ruta)
        raise SystemExit(CODIGO_ERROR_CONFIGURACION)
    with ruta.open(encoding="utf-8") as origen:
        cargado = yaml.safe_load(origen)
    contenido = cargado if isinstance(cargado, dict) else {}
    return contenido


def configurar_nivel_log(config: dict[str, Any]) -> None:
    """Ajusta el nivel del registro de trazas según `config.yaml`."""
    nivel = (config.get("sistema") or {}).get("nivel_log", "INFO")
    logging.getLogger().setLevel(nivel)


def resolver_host(visibilidad: str, config_a2a: dict[str, Any]) -> str:
    """Determina el host de escucha de un agente según su visibilidad.

    Los agentes privados escuchan en `host_privados` (solo accesibles
    desde el propio PC); los públicos, en `host_por_defecto`.

    Args:
        visibilidad: Valor del campo `visibilidad` del agente.
        config_a2a: Sección `a2a` de `config.yaml`.

    Returns:
        Host en el que el agente debe escuchar.
    """
    if visibilidad == VISIBILIDAD_PRIVADO:
        host = config_a2a.get("host_privados") or HOST_LOCAL
    else:
        host = config_a2a.get("host_por_defecto") or HOST_LOCAL
    return host


def obtener_perfil_llm(config: dict[str, Any]) -> dict[str, Any]:
    """Devuelve el perfil de modelo de lenguaje activo de `config.yaml`.

    Raises:
        SystemExit: Si el perfil activo no está definido.
    """
    bloque_llm = config.get("llm") or {}
    nombre_perfil = bloque_llm.get("perfil_activo", "")
    perfil = (bloque_llm.get("perfiles") or {}).get(nombre_perfil) or {}
    if not perfil:
        logger.critical(
            "El perfil LLM activo '%s' no está definido en config.yaml.",
            nombre_perfil,
        )
        raise SystemExit(CODIGO_ERROR_CONFIGURACION)
    return perfil


def obtener_config_registro(config: dict[str, Any]) -> dict[str, Any]:
    """Compone la configuración del registro REST a partir del perfil activo.

    Devuelve un diccionario plano que el lanzador inyecta en los agentes
    públicos para que se inscriban en el directorio del aula.
    """
    bloque_red = config.get("red") or {}
    nombre_perfil = bloque_red.get("perfil_activo", "")
    perfil = (bloque_red.get("perfiles") or {}).get(nombre_perfil) or {}
    config_registro = {
        "base_url": perfil.get("registro_central", ""),
        "proyecto": bloque_red.get("proyecto", ""),
        "grupo": bloque_red.get("grupo", ""),
        "heartbeat_segundos": bloque_red.get("heartbeat_segundos", 30),
        "ttl_segundos": bloque_red.get("ttl_segundos", 90),
        "tiempo_espera_segundos": perfil.get("tiempo_espera_segundos", 30),
    }
    return config_registro


def construir_especificaciones(
    agentes_brutos: list[dict[str, Any]],
    config: dict[str, Any],
) -> list[EspecificacionAgente]:
    """Construye la lista de `EspecificacionAgente` de los agentes activos.

    Inyecta en `parametros` el perfil de modelo de lenguaje activo (clave
    `llm`) y la configuración del registro REST (clave `registro`), de
    modo que cada subclase los lea de su especificación sin volver a abrir
    `config.yaml`.

    Args:
        agentes_brutos: Lista de diccionarios leída de `agents.yaml`.
        config: Configuración completa leída de `config.yaml`.

    Returns:
        Especificaciones de los agentes marcados como activos.
    """
    config_a2a = config.get("a2a") or {}
    perfil_llm = obtener_perfil_llm(config)
    config_registro = obtener_config_registro(config)
    especificaciones: list[EspecificacionAgente] = []
    for bruto in agentes_brutos:
        if bruto.get("activo", True):
            visibilidad = bruto["visibilidad"]
            # `parametros` parte de lo declarado en agents.yaml y se
            # enriquece con la configuración que la subclase necesita.
            parametros = dict(bruto.get("parametros") or {})
            parametros["llm"] = perfil_llm
            parametros["registro"] = config_registro
            especificacion = EspecificacionAgente(
                identificador=bruto["identificador"],
                rol=bruto["rol"],
                visibilidad=visibilidad,
                puerto=int(bruto["puerto"]),
                host=bruto.get("host") or resolver_host(visibilidad, config_a2a),
                modulo=bruto["modulo"],
                clase=bruto["clase"],
                parametros=parametros,
            )
            especificaciones.append(especificacion)
    return especificaciones


def importar_clase(modulo: str, clase: str) -> type[BaseAgenteA2A]:
    """Importa dinámicamente la clase concreta de un agente.

    Args:
        modulo: Ruta importable del módulo (por ejemplo,
            `agentes.agente_bomberos`).
        clase: Nombre de la clase dentro de ese módulo.

    Returns:
        La clase del agente, que debe ser subclase de `BaseAgenteA2A`.

    Raises:
        SystemExit: Si el módulo o la clase no existen, o si la clase no
            hereda de `BaseAgenteA2A`.
    """
    try:
        modulo_cargado = importlib.import_module(modulo)
    except ImportError as error:
        logger.critical("No se puede importar el módulo '%s': %s", modulo, error)
        raise SystemExit(CODIGO_ERROR_CONFIGURACION) from error
    if not hasattr(modulo_cargado, clase):
        logger.critical("El módulo '%s' no expone la clase '%s'.", modulo, clase)
        raise SystemExit(CODIGO_ERROR_CONFIGURACION)
    referencia = getattr(modulo_cargado, clase)
    es_agente_valido = isinstance(referencia, type) and issubclass(
        referencia, BaseAgenteA2A
    )
    if not es_agente_valido:
        logger.critical(
            "%s.%s no es una subclase de BaseAgenteA2A.", modulo, clase
        )
        raise SystemExit(CODIGO_ERROR_CONFIGURACION)
    return referencia


async def esperar_senal_parada() -> None:
    """Bloquea hasta que el sistema operativo envía una señal de parada."""
    evento_parada = asyncio.Event()
    bucle = asyncio.get_running_loop()
    for senal in SENALES_PARADA:
        try:
            bucle.add_signal_handler(senal, evento_parada.set)
        except NotImplementedError:
            # Windows no admite add_signal_handler; en ese caso, Ctrl+C
            # interrumpe la espera mediante KeyboardInterrupt.
            pass
    logger.info("Sistema en ejecución. Pulsa Ctrl+C para detener.")
    await evento_parada.wait()


async def arrancar_sistema(
    config: dict[str, Any],
    agentes_brutos: list[dict[str, Any]],
) -> None:
    """Construye, arranca, mantiene y detiene la batería de agentes.

    Args:
        config: Configuración completa leída de `config.yaml`.
        agentes_brutos: Lista de agentes leída de `agents.yaml`.

    Raises:
        SystemExit: Si no hay ningún agente activo que arrancar.
    """
    especificaciones = construir_especificaciones(agentes_brutos, config)
    if not especificaciones:
        logger.critical(
            "No hay agentes activos en agents.yaml. "
            "Marca 'activo: true' en al menos uno."
        )
        raise SystemExit(CODIGO_ERROR_CONFIGURACION)

    lanzamiento = config.get("lanzamiento") or {}
    # El orden de arranque se baraja de forma deliberada: un SMA bien
    # diseñado no debe depender del orden en que arrancan sus agentes.
    if lanzamiento.get("orden_aleatorio", True):
        random.shuffle(especificaciones)
    pausa = float(lanzamiento.get("pausa_entre_agentes", 0))

    agentes: list[BaseAgenteA2A] = []
    for especificacion in especificaciones:
        clase = importar_clase(especificacion.modulo, especificacion.clase)
        agentes.append(clase(especificacion))

    arrancados: list[BaseAgenteA2A] = []
    try:
        for agente in agentes:
            await agente.arrancar()
            arrancados.append(agente)
            await asyncio.sleep(pausa)

        await esperar_senal_parada()
    finally:
        logger.info("Deteniendo el sistema...")
        for agente in reversed(arrancados):
            try:
                await agente.detener()
            except Exception:
                logger.exception("Error al detener el agente '%s'.", agente.especificacion.identificador)
        logger.info("Sistema finalizado.")


async def main() -> None:
    """Punto de entrada: carga la configuración y arranca el sistema."""
    config = cargar_yaml(Path(RUTA_CONFIG))
    configurar_nivel_log(config)
    nombre_archivo_agentes = (config.get("lanzamiento") or {}).get(
        "archivo_agentes", ARCHIVO_AGENTES_POR_DEFECTO
    )
    contenido_agentes = cargar_yaml(Path(nombre_archivo_agentes))
    agentes_brutos = contenido_agentes.get("agentes") or []
    await arrancar_sistema(config, agentes_brutos)


if __name__ == "__main__":
    if sys.platform == 'win32':
        asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())
    asyncio.run(main())