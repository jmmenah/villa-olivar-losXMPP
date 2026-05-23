"""
Pruebas para las herramientas adk.

Autor(es): Víctor Jiménez Martos (vjm00012@red.ujaen.es)
Grupo: LosXMPP
"""

import pytest
import importlib
from pathlib import Path
from google.adk.tools import FunctionTool


#-------------------------------------
# ___ TESTS DEL NIVEL 2 ___         |
#-------------------------------------

# ___ HITO 1 ___
def test_functiontool_tiene_herramientas():
    """
    Comprueba que el módulo de herramientas exponga al menos dos FunctionTool invocables
    """
    archivos = Path("herramientas").glob("herramientas_*.py")
    nombres_modulos = [p.stem for p in archivos if not p.name.startswith("__")]

    herramientas_unicas = set()

    # Buscar en cada módulo de herrameintas FunctionTools
    for nombre in nombres_modulos:
        modulo = importlib.import_module(f"herramientas.{nombre}")

        for atributo in vars(modulo).values():
            # Comprueba que la variable sea una FunctionTool
            if isinstance(atributo, FunctionTool):
                herramientas_unicas.add(id(atributo))
            elif isinstance(atributo, list):
                for item in atributo:
                    if isinstance(item, FunctionTool):
                        herramientas_unicas.add(id(item))

    total_herramientas = len(herramientas_unicas)

    # Después de obtener el número de herramientas, que por lo menos existan 2
    assert total_herramientas >=2, f"Deben existir al menos 2 FunctionTool invocables en total en las herramientas, pero solo se encontraron {total_herramientas}"

