"""
Ejemplo de migración a Nivel 2 — Servidor MCP con FastMCP.

Este fichero NO forma parte de la práctica de Nivel 1.
Muestra cómo los módulos de lógica pura (logica/*.py) se reutilizan
como herramientas MCP (@mcp.tool()) sin modificar la lógica interna.

El esquema JSON de la ontología (ontologia/esquema_emergencias.json)
también se reutiliza, ya que MCP usa JSON Schema de forma nativa
para validar los parámetros de entrada y salida de las herramientas.
"""
from mcp.server.fastmcp import FastMCP

from logica.logica_bomberos import evaluar_riesgo

mcp = FastMCP("Bomberos Villa Olivar")


@mcp.tool()
def evaluar_riesgo_mcp(sustancia: str) -> dict:
    """Evalúa el nivel de riesgo para una sustancia química.

    Args:
        sustancia: Nombre de la sustancia detectada en el incidente.

    Returns:
        Diccionario con nivel de riesgo, radio de evacuación y sustancia.
    """
    # La función pura del Nivel 1 se invoca sin cambios
    return evaluar_riesgo(sustancia)
