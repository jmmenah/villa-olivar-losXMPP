"""
Script de verificación de los servicios LLM de Villa Olivar (Nivel 3).

Comprueba, en este orden:
  1. **LLM — listado de modelos**: se interroga al proveedor activo
     (Ollama o Gemini) para ver qué modelos están realmente disponibles.
  2. **LLM — generación**: se envía un mensaje de prueba y se imprime la
     respuesta para comprobar que la pila completa funciona.

Nota: En el Nivel 3, las pruebas de XMPP y SPADE han sido eliminadas,
ya que la arquitectura utiliza A2A sobre HTTP.

Uso:
    python verificar_conexion.py            # Verifica el perfil activo
    python verificar_conexion.py <perfil>   # Fuerza un perfil específico (ej. ollama_local)
"""
import asyncio
import logging
import os
import sys
from pathlib import Path
from typing import Any

import httpx
import yaml

# ─── Configuración del registro de trazas ────────────────────────────────────
logging.basicConfig(
    level=logging.INFO,
    format="[%(levelname)s] %(message)s",
)
logger = logging.getLogger(__name__)
logging.getLogger("httpx").setLevel(logging.WARNING)
logging.getLogger("httpcore").setLevel(logging.WARNING)

# ─── Constantes ──────────────────────────────────────────────────────────────
TIMEOUT_LLM_HTTP = 10.0
TIMEOUT_LLM_GENERACION = 180.0

TABLA_CUOTAS_GEMINI: dict = {
    "gemini-2.0-flash-lite": {"gratis": (30, 200), "pago": (4000, 0)},
    "gemini-2.0-flash":      {"gratis": (15, 200), "pago": (2000, 0)},
    "gemini-2.5-flash-lite": {"gratis": (15, 1000), "pago": (4000, 0)},
    "gemini-2.5-flash":      {"gratis": (10, 250), "pago": (1000, 0)},
    "gemini-2.5-pro":        {"gratis": (5, 100), "pago": (1000, 0)},
    "gemini-3-flash":        {"gratis": (5, 20), "pago": (1000, 0)},
    "gemini-3-pro":          {"gratis": None, "pago": (150, 0)},
    "gemma-3":               {"gratis": (30, 14400), "pago": None},
    "gemma-3n":              {"gratis": (30, 14400), "pago": None},
}
URL_LIMITES_GEMINI = "https://ai.google.dev/gemini-api/docs/rate-limits"
URL_API_GEMINI_LIST = "https://generativelanguage.googleapis.com/v1beta/models"
URL_API_GEMINI_GEN = (
    "https://generativelanguage.googleapis.com/v1beta/models/"
    "{modelo}:generateContent"
)


# =============================================================================
# Carga de Configuración Nivel 3
# =============================================================================

def cargar_yaml(ruta: str = "config.yaml") -> dict[str, Any]:
    ruta_archivo = Path(ruta)
    if not ruta_archivo.is_file():
        logger.error("No se encuentra el fichero de configuración '%s'.", ruta)
        sys.exit(1)
    with ruta_archivo.open(encoding="utf-8") as f:
        return yaml.safe_load(f) or {}


def _obtener_perfil_llm(config: dict[str, Any], nombre_perfil: str) -> dict[str, Any]:
    """Obtiene el bloque de configuración del perfil LLM indicado (Formato Nivel 3)."""
    bloque_llm = config.get("llm", {})
    perfiles = bloque_llm.get("perfiles", {})
    if nombre_perfil not in perfiles:
        raise RuntimeError(
            f"El perfil LLM '{nombre_perfil}' no existe en config.yaml. "
            f"Perfiles disponibles: {list(perfiles.keys())}"
        )
    return perfiles[nombre_perfil]


# =============================================================================
# Verificación LLM
# =============================================================================

def _formato_cuota(valor: int | None, ancho: int) -> str:
    if valor is None:
        return f"{'—':>{ancho}}"
    elif valor == 0:
        return f"{'ilim.':>{ancho}}"
    return f"{str(valor):>{ancho}}"


def _cuota_publicada(nombre_modelo: str, es_gratuito: bool) -> tuple:
    coincidencias = sorted(
        (p for p in TABLA_CUOTAS_GEMINI if nombre_modelo.startswith(p)),
        key=len,
        reverse=True,
    )
    if coincidencias:
        clave = "gratis" if es_gratuito else "pago"
        valor = TABLA_CUOTAS_GEMINI[coincidencias[0]].get(clave)
        if valor is not None:
            return valor
    return (None, None)


def _es_gemini_gratuito(nombre_modelo: str) -> bool:
    prefijos_gratis = (
        "gemini-2.0-flash", "gemini-2.5-flash", "gemini-2.5-pro",
        "gemini-3-flash", "gemma-3",
    )
    return any(nombre_modelo.startswith(p) for p in prefijos_gratis)


def _listar_modelos_ollama(url_base: str) -> list:
    url = f"{url_base}/api/tags"
    respuesta = httpx.get(url, timeout=TIMEOUT_LLM_HTTP)
    respuesta.raise_for_status()
    return [m["name"] for m in respuesta.json().get("models", [])]


def _listar_modelos_gemini(api_key: str) -> list:
    respuesta = httpx.get(
        URL_API_GEMINI_LIST,
        params={"key": api_key},
        timeout=TIMEOUT_LLM_HTTP,
    )
    respuesta.raise_for_status()
    return [
        modelo["name"].removeprefix("models/")
        for modelo in respuesta.json().get("models", [])
        if "generateContent" in modelo.get("supportedGenerationMethods", [])
    ]


def _imprimir_modelos_gemini(modelos: list, modelo_activo: str) -> None:
    gratuitos = [m for m in modelos if _es_gemini_gratuito(m)]
    pago = [m for m in modelos if not _es_gemini_gratuito(m)]
    for nombre in gratuitos + pago:
        marca = "→" if nombre == modelo_activo else " "
        es_gratuito = _es_gemini_gratuito(nombre)
        etiqueta = "[gratis]" if es_gratuito else "[pago] "
        rpm, rpd = _cuota_publicada(nombre, es_gratuito)
        logger.info(
            "  %s %s  %-38s  %s RPM · %s RPD",
            marca, etiqueta, nombre,
            _formato_cuota(rpm, 4), _formato_cuota(rpd, 5),
        )
    logger.info("-" * 70)
    logger.info("  Total: %d gratuitos, %d de pago.", len(gratuitos), len(pago))


def _verificar_generacion_ollama(perfil: dict[str, Any], parametros: dict[str, Any]) -> bool:
    url = f"{perfil.get('url_base', 'http://127.0.0.1:11434')}/api/generate"
    cuerpo = {
        "model": perfil["modelo"],
        "prompt": parametros["mensaje_prueba"],
        "stream": False,
        "options": {
            "temperature": parametros["temperatura"],
            "num_predict": parametros["max_tokens"],
        },
    }
    try:
        respuesta = httpx.post(url, json=cuerpo, timeout=TIMEOUT_LLM_GENERACION)
        respuesta.raise_for_status()
        texto = respuesta.json().get("response", "").strip()
        if texto:
            logger.info("Respuesta del LLM:")
            logger.info("-" * 70)
            logger.info(texto)
            logger.info("-" * 70)
            return True
        logger.error("  El servidor devolvió respuesta vacía.")
    except httpx.HTTPError as error:
        logger.error("  Fallo al llamar al servidor Ollama: %s", error)
    return False


def _verificar_generacion_gemini(perfil: dict[str, Any], parametros: dict[str, Any], api_key: str) -> bool:
    url = URL_API_GEMINI_GEN.format(modelo=perfil["modelo"])
    cuerpo = {
        "contents": [{"parts": [{"text": parametros["mensaje_prueba"]}]}],
        "generationConfig": {
            "temperature": parametros["temperatura"],
            "maxOutputTokens": parametros["max_tokens"],
        },
    }
    try:
        respuesta = httpx.post(
            url,
            params={"key": api_key},
            json=cuerpo,
            timeout=TIMEOUT_LLM_GENERACION,
        )
        if respuesta.status_code == 429:
            logger.error("  Cuota agotada (429). Mensaje: %s",
                         respuesta.json().get("error", {}).get("message", ""))
            return False

        respuesta.raise_for_status()
        datos = respuesta.json()
        partes = datos.get("candidates", [{}])[0].get("content", {}).get("parts", [])
        texto = "".join(p.get("text", "") for p in partes).strip()
        if texto:
            logger.info("Respuesta del LLM:")
            logger.info("-" * 70)
            logger.info(texto)
            logger.info("-" * 70)
            return True

        logger.error("  Respuesta sin texto. Cuerpo: %s", datos)
    except httpx.HTTPError as error:
        logger.error("  Fallo al llamar a Google AI Studio: %s", error)
    return False


async def verificar_llm(nombre_perfil: str, config: dict[str, Any]) -> bool:
    perfil = _obtener_perfil_llm(config, nombre_perfil)
    proveedor = perfil.get("proveedor", "ollama")

    # Valores por defecto para la prueba si no están en config
    parametros = config.get("verificacion", {}).get("llm", {
        "mensaje_prueba": "Responde con una frase corta en español.",
        "temperatura": 0.2,
        "max_tokens": 256,
    })

    logger.info("=" * 70)
    logger.info("Verificación LLM — perfil '%s' (proveedor '%s', modelo '%s')",
                nombre_perfil, proveedor, perfil.get("modelo", "desconocido"))
    logger.info("=" * 70)

    if proveedor == "ollama":
        logger.info("[1/2] Listando modelos descargados en el servidor Ollama...")
        try:
            modelos = _listar_modelos_ollama(perfil.get("url_base", "http://127.0.0.1:11434"))
        except httpx.HTTPError as error:
            logger.error("  FALLO al consultar Ollama: %s", error)
            return False

        if modelos:
            for nombre in modelos:
                marca = "→" if nombre == perfil["modelo"] else " "
                logger.info("  %s %s", marca, nombre)
            logger.info("-" * 70)

            if perfil["modelo"] not in modelos:
                logger.error("  AVISO: el modelo '%s' del perfil NO está descargado.", perfil["modelo"])
                return False

            logger.info("[2/2] Enviando mensaje de prueba al modelo...")
            return _verificar_generacion_ollama(perfil, parametros)

    elif proveedor == "gemini":
        nombre_var = perfil.get("api_key_env", "GOOGLE_API_KEY")
        api_key = os.environ.get(nombre_var, "").strip()

        if not api_key:
            logger.error("  FALLO. La variable de entorno %s no está definida.", nombre_var)
            return False

        logger.info("[1/2] Listando modelos publicados por Google AI Studio...")
        try:
            modelos = _listar_modelos_gemini(api_key)
        except httpx.HTTPError as error:
            logger.error("  FALLO al consultar Google AI Studio: %s", error)
            return False

        if modelos:
            _imprimir_modelos_gemini(modelos, perfil["modelo"])
            if perfil["modelo"] not in modelos:
                logger.error("  AVISO: el modelo '%s' no aparece en el listado.", perfil["modelo"])
            else:
                logger.info("[2/2] Enviando mensaje de prueba al modelo...")
                return _verificar_generacion_gemini(perfil, parametros, api_key)
    else:
        logger.error("Proveedor LLM no soportado: '%s'", proveedor)

    return False


async def main() -> int:
    config = cargar_yaml()
    args = sys.argv[1:]

    bloque_llm = config.get("llm", {})
    perfil_activo = args[0] if args else bloque_llm.get("perfil_activo", "ollama_local")

    resultados: dict[str, bool] = {}

    try:
        resultados[f"llm:{perfil_activo}"] = await verificar_llm(perfil_activo, config)
    except RuntimeError as error:
        logger.error(str(error))
        resultados[f"llm:{perfil_activo}"] = False

    logger.info("")
    logger.info("=" * 70)
    logger.info("RESUMEN")
    logger.info("=" * 70)
    for clave, exito in resultados.items():
        estado = "CORRECTO" if exito else "FALLO"
        logger.info("  %-25s → %s", clave, estado)
    logger.info("=" * 70)

    return 0 if all(resultados.values()) else 1

if __name__ == "__main__":
    sys.exit(asyncio.run(main()))