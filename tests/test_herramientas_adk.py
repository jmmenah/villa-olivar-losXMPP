"""
Pruebas para las herramientas adk.

Autor(es): Víctor Jiménez Martos (vjm00012@red.ujaen.es)
Grupo: LosXMPP
"""

import pytest
import importlib
from pathlib import Path
from google.adk.tools import FunctionTool
import inspect


MODULOS_HERRAMIENTAS = [p.stem for p in Path("herramientas").glob("herramientas_*.py") if "init" not in p.stem]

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


# ___ HITO 2 ___
def test_tres_modulos_herramientas_operativas():
    """
    Al menos tres módulos de herramientas exportan FunctionTool válidas
    """

    archivos = Path("herramientas").glob("herramientas_*.py")
    nombres_modulos = [p.stem for p in archivos if not p.name.startswith("__")]

    # Que existan tres módulos de herramientas
    assert len(nombres_modulos) >= 3, f"solo se han encontrado {len(nombres_modulos)} archivos de herramientas"

    modulos_validos = 0

    for nombre in nombres_modulos:
        modulo = importlib.import_module(f"herramientas.{nombre}")
        modulo_tiene_herramienta = False

        for atributo in vars(modulo).values():
            # Herramienta expuesta
            if isinstance(atributo, FunctionTool):
                modulo_tiene_herramienta = True
                break
            # Tiene un listado con herramientas
            elif isinstance(atributo, list):
                if any(isinstance(item,FunctionTool) for item in atributo):
                    modulo_tiene_herramienta = True
                    break

        if modulo_tiene_herramienta:
            modulos_validos += 1

    assert modulos_validos >=3, f"Tienen que exponer por lo menos 3 módulos de herramientas FunctionTools, solo {modulos_validos} lo hacen."



def test_functiontool_devuelve_resultado():
    """
    La invocación de una FunctionTool devuelve un resultado conforme al esquema esperado.
    """
    import herramientas.herramientas_centralita as hc

    herramienta = hc.herramientas_centralita[0]
    resultado = herramienta.func(tipo_emergencia="incendio",descripcion="Fuego masivo")
    assert isinstance(resultado,str) and len(resultado) > 0


# ___ HITO 3 ___

def test_cinco_modulos_herramientas():
    """
    Los cinco módulos de herramientas exportan FunctionTool invocables
    """
    assert len(MODULOS_HERRAMIENTAS) >= 5, "Faltan módulos de herramientas (debe haber 5)."
    for modulo_nombre in MODULOS_HERRAMIENTAS:
        modulo = importlib.import_module(f"herramientas.{modulo_nombre}")
        # Ahora encontrar cualquier lista exportada que contenga un FunctionTool
        lista_tools = [v for k, v in vars(modulo).items() if isinstance(v,list) and len(v) > 0 and isinstance(v[0],FunctionTool)]
        assert len(lista_tools) > 0, f"El módulo {modulo_nombre} no exporta en una lista sus herramientas FunctionTools."


# ___ HITO 5 ___

def test_herramientas_cubren_tipos_emergencia():
    """
    Las herramientas de cada especialista cubren al menos dos tipos de emergencia distintos.
    """

    tipos_emergencia = ["incendio", "derrame_quimico", "accidente_trafico", "inundacion", "derrumbe"]

    menciones =set()

    for nombre_modulo in MODULOS_HERRAMIENTAS:
        # La centralita no es un especialista asi que no se toma en cuenta
        if "centralita" in nombre_modulo:
            continue

        modulo = importlib.import_module(f"herramientas.{nombre_modulo}")

        for atributo in vars(modulo).values():
            if isinstance(atributo, list) and len(atributo) > 0 and isinstance(atributo[0],FunctionTool):
                for tool in atributo:
                    try:
                        modulo_logica = inspect.getmodule(tool.func)

                        codigo_logica = inspect.getsource(modulo_logica).lower()

                        for tipo in tipos_emergencia:
                            if f'"{tipo}"' in codigo_logica or f"'{tipo}'" in codigo_logica:
                                menciones.add(tipo)

                    except Exception:

                        pass
    # Comprobacion

    assert len(menciones) >= 2, f"Las herramientas de los especialistas deben documentar al menos 2 tipos de emergencias. Solo se han encontrado menciones a :{list(menciones) if menciones else 'Ninguna' }"
