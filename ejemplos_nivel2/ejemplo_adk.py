"""
Ejemplo de migración a Nivel 2 — Google ADK.

Este fichero NO forma parte de la práctica de Nivel 1.
Muestra cómo los módulos de lógica pura (logica/*.py) se reutilizan
directamente como herramientas (FunctionTool) de ADK sin modificar
la lógica interna.

Requisito: la función evaluar_riesgo() no debe tener ninguna
dependencia de SPADE. Si se diseña bien en el Nivel 1, esta
migración es directa.
"""
from google.adk.tools import FunctionTool

from logica.logica_bomberos import evaluar_riesgo

# La función pura del Nivel 1 se envuelve como herramienta ADK
# sin cambiar ni una línea de su código interno
herramienta_riesgo = FunctionTool(evaluar_riesgo)
