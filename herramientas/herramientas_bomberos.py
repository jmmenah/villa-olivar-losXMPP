"""
Herramientas Bomberos - Villa Olivar (Nivel 2).

Envuelve las funciones de logica/logica_bomberos.py como FunctionTool de ADK.

Autor(es): Javier Lara Gaitán (jlg00063@red.ujaen.es)
Grupo: LosXMPP
"""
from google.adk.tools import FunctionTool
from logica.logica_bomberos import (
    evaluar_riesgo_alerta,
    determinar_urgencia,
    calcular_radio_perimetro,
    zona_segura_coordinada,
    calcular_estado_operativo,
)

herramienta_evaluar_riesgo = FunctionTool(evaluar_riesgo_alerta)
herramienta_urgencia = FunctionTool(determinar_urgencia)
herramienta_radio_perimetro = FunctionTool(calcular_radio_perimetro)
herramienta_zona_segura = FunctionTool(zona_segura_coordinada)
herramienta_estado_operativo = FunctionTool(calcular_estado_operativo)

herramientas_bomberos = [
    herramienta_evaluar_riesgo,
    herramienta_urgencia,
    herramienta_radio_perimetro,
    herramienta_zona_segura,
    herramienta_estado_operativo,
]