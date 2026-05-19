"""
Herramientas ADK - Municipal Villa Olivar (Nivel 2).

Autor(es): Juan Manuel Mena Hernández (jmmh0005@red.ujaen.es)
Grupo: LosXMPP

Envuelve las funciones de logica/logica_municipal.py como FunctionTool
para que el LLM pueda invocarlas de forma autonoma.
"""
from google.adk.tools import FunctionTool

from logica.logica_municipal import (
    procesar_alerta,
    decidir_solicitud_corte_suministro,
    decidir_restauracion_suministro,
)

herramienta_procesar_alerta = FunctionTool(procesar_alerta)
herramienta_corte_suministro = FunctionTool(decidir_solicitud_corte_suministro)
herramienta_restaurar_suministro = FunctionTool(decidir_restauracion_suministro)

herramientas_municipal = [
    herramienta_procesar_alerta,
    herramienta_corte_suministro,
    herramienta_restaurar_suministro,
]
