"""
Herramientas ADK - Centralita Villa Olivar (Nivel 2)

Envuelve las funciones sobre la lógica de la centralita, como FunctionTool de ADK, para que así,
el LLM pueda invocarlas de forma autónoma.

Autor(es): Víctor Jiménez Martos (vjm00012@red.ujaen.es)
Grupo: LosXMPP
"""

from google.adk.tools import FunctionTool

from logica.logica_centralita import (
    clasificar_emergencia,
    determinar_destinatarios,
    generar_id_emergencia
)

herramienta_clasificar = FunctionTool(clasificar_emergencia)
herramienta_destinatarios = FunctionTool(determinar_destinatarios)
herramienta_id = FunctionTool(generar_id_emergencia)

# Lista de las herramientas que el agente Centralita registra al iniciarse
herramientas_centralita = [
    herramienta_clasificar,
    herramienta_destinatarios,
    herramienta_id
]