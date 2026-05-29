"""
Herramientas Sanitario - Villa Olivar (Nivel 2).

Envuelve las funciones de logica/logica_sanitario.py como FunctionTool de ADK.

Autor(es): Javier Lara Gaitán (jlg00063@red.ujaen.es)
Grupo: LosXMPP
"""
from google.adk.tools import FunctionTool
from logica.logica_sanitario import (
    mapear_urgencia_desde_prioridad,
    es_zona_segura_confirmada,
    decidir_actuacion_sanitaria,
)

herramienta_mapear_urgencia = FunctionTool(mapear_urgencia_desde_prioridad)
herramienta_zona_segura = FunctionTool(es_zona_segura_confirmada)
herramienta_actuar = FunctionTool(decidir_actuacion_sanitaria)

herramientas_sanitario = [
    herramienta_mapear_urgencia,
    herramienta_zona_segura,
    herramienta_actuar,
]