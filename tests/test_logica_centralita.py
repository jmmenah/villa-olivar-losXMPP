"""
Pruebas de la lógica de la centralita - Villa Olivar (Nivel 1)

Autor(es): Víctor Jiménez Martos (vjm00012@red.ujaen.es), Mario Guijarro Navío (mgn00034@red.ujaen.es)
Grupo: losxmpp
"""

import re
import inspect
import importlib

import pytest
import ast
from logica import logica_centralita

# ___ HITO 1 (T2) ___

def test_clasificar_emergencia_derrame():
    prioridad = logica_centralita.clasificar_emergencia(tipo_emergencia="derrame_quimico")
    assert prioridad in ["alta","critica"]
    prioridad_critica = logica_centralita.clasificar_emergencia(tipo_emergencia="derrame_quimico", descripcion="Fuga amoniaco")
    assert prioridad_critica == "critica"
    prioridad_critica2 = logica_centralita.clasificar_emergencia(tipo_emergencia="derrame_quimico", descripcion="Fuga gas toxico")
    assert prioridad_critica2 == "critica"

def test_clasificar_emergencia_accidente_leve():
    prioridad = logica_centralita.clasificar_emergencia(tipo_emergencia="accidente_trafico",heridos_estimados=0)
    assert prioridad in ["baja","media"]

def test_determinar_destinatarios():
    destinatarios = logica_centralita.determinar_destinatarios(tipo_emergencia="derrame_quimico")
    assert "bomberos" in destinatarios

def test_generar_id_emergencia_formato():
    id_generado = logica_centralita.generar_id_emergencia(secuencial=40)
    patron = r"^INC-\d{4}-\d{3}$"
    assert re.match(patron, id_generado) is not None, f"El ID '{id_generado}' no es valido"

# ___ HITO 4 (T9) ___

def test_modulo_logica_sin_imports_spade():
    modulo = importlib.import_module("logica.logica_centralita")
    codigo = inspect.getsource(modulo)
    assert "import spade" not in codigo
    assert "from spade" not in codigo

# ___ HITO 6 (T13) ___

def test_cobertura_caminos_correctos():
    assert logica_centralita.clasificar_emergencia("incendio", heridos_estimados=2) == "critica"
    assert logica_centralita.clasificar_emergencia("inundacion") == "alta"
    servicios = {"bomberos": ["bomb@host"], "policia": ["pol@host1", "pol@host2"]}
    objetivos = ("bomberos", "policia")
    resultado = logica_centralita.determinar_destinatarios_disponibles(servicios, objetivos)
    assert len(resultado) == 2
    assert ("bomberos", "bomb@host") in resultado
    estados = {"bomb@host": "finalizado", "pol@host": "finalizado"}
    destinos = ["bomb@host", "pol@host"]
    assert logica_centralita.todos_agentes_finalizados(estados, destinos) is True
    assert logica_centralita.debe_forzar_cierre_por_timeout(inicio_seguimiento=100.0, ahora=150.0, timeout_segundos=40.0) is True

def test_cobertura_casos_limite():
    assert logica_centralita.clasificar_emergencia("lluvia de meteoritos") == "media"
    assert logica_centralita.determinar_destinatarios("") == ["bomberos"]
    servicios = {"bomberos" : ["bomb@host"]}
    objetivos = ("sanitario",)
    assert logica_centralita.determinar_destinatarios_disponibles(servicios,objetivos) == []
    estados = {"bomb@host": "actuando", "pol@host": "finalizado"}
    assert logica_centralita.todos_agentes_finalizados(estados, ["bomb@host", "pol@host"]) is False
    assert logica_centralita.todos_agentes_finalizados(estados,[]) is False
    assert logica_centralita.debe_forzar_cierre_por_timeout(None,150.0, 40.0) is False
    assert logica_centralita.debe_forzar_cierre_por_timeout(100.0,110.0,40.0) is False

def test_typing_hints_presentes():
    funciones = [logica_centralita.clasificar_emergencia,
                 logica_centralita.determinar_destinatarios,
                 logica_centralita.determinar_destinatarios_disponibles,
                 logica_centralita.todos_agentes_finalizados,
                 logica_centralita.debe_forzar_cierre_por_timeout,
                 logica_centralita.generar_id_emergencia]
    for func in funciones:
        assert func.__annotations__, f"Faltan indicaciones de tipo en {func.__name__}"
        assert 'return' in func.__annotations__, f"Falta indicaciones de retorno en {func.__name__}"

def test_docstrings_presentes():
    funciones = [logica_centralita.clasificar_emergencia,
                 logica_centralita.determinar_destinatarios,
                 logica_centralita.determinar_destinatarios_disponibles,
                 logica_centralita.todos_agentes_finalizados,
                 logica_centralita.debe_forzar_cierre_por_timeout,
                 logica_centralita.generar_id_emergencia]
    for func in funciones:
        assert func.__doc__, f"Falta documentación (docstring) en la funcion {func.__name__}"


#-------------------------------------
# ___ TESTS DEL NIVEL 2 ___         |
#-------------------------------------

# ___ HITO 1 ___
def test_logica_sin_dependencias_spade_ni_llm():
    """
    Este test verifica que los módulos en lógica centralita sean funciones puras sin SPADE, ni otras
    dependencias de un LLM
    """
    archivo_logica = "logica/logica_centralita.py"

    with open(archivo_logica, "r") as archivo:
        arbol = ast.parse(archivo.read(), filename=archivo.name)

        for nodo in ast.walk(arbol):
            if isinstance(nodo, ast.Import):
                for alias in nodo.names:
                    assert "spade" not in alias.name, f"{archivo.name} importa spade"
                    assert "ollama" not in alias.name, f"{archivo.name} importa ollama"
                    assert "spade_llm" not in alias.name, f"{archivo.name} importa spade_llm"
            elif isinstance(nodo, ast.ImportFrom):
                modulo = getattr(nodo, 'modulo', '') or ""
                assert "spade" not in modulo, f"{archivo.name} importa spade"
                assert "ollama" not in modulo, f"{archivo.name} importa ollama"
                assert "spade_llm" not in modulo, f"{archivo.name} importa spade_llm"