"""
Herramientas ADK - Policia Villa Olivar (Nivel 2).

Autor(es): Juan Manuel Mena Hernández (jmmh0005@red.ujaen.es)
Grupo: LosXMPP

Envuelve las funciones de logica/logica_policia.py como FunctionTool
para que el LLM pueda invocarlas de forma autonoma.
"""
from google.adk.tools import FunctionTool

from logica.logica_policia import (
    procesar_alerta,
    decidir_respuesta_solicitud_perimetro,
    decidir_estado_retirada_perimetro,
)

herramienta_procesar_alerta = FunctionTool(procesar_alerta)
herramienta_responder_perimetro = FunctionTool(decidir_respuesta_solicitud_perimetro)
herramienta_retirar_perimetro = FunctionTool(decidir_estado_retirada_perimetro)

herramientas_policia = [
    herramienta_procesar_alerta,
    herramienta_responder_perimetro,
    herramienta_retirar_perimetro,
]
