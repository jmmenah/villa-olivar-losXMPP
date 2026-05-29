"""
Pruebas para la logica de Bomberos.

Autor(es): Juan Manuel Mena Hernández (jmmh0005@red.ujaen.es), Mario Guijarro Navío (mgn00034@red.ujaen.es), Víctor Jiménez Martos (vjm00012@red.ujaen.es)
Grupo: LosXMPP
"""

import importlib
import inspect
import ast

# ___ HITO 1 (T3) ___

def test_modulo_existe_y_tiene_funcion_publica() -> None:
    modulo = importlib.import_module("logica.logica_bomberos")
    funciones_publicas = [n for n, v in inspect.getmembers(modulo, inspect.isfunction) if not n.startswith("_")]
    assert funciones_publicas, "El modulo debe exponer al menos una funcion publica"

def test_procesar_alerta_devuelve_informe() -> None:
    modulo = importlib.import_module("logica.logica_bomberos")
    alerta = {"id_emergencia": "INC-2026-001", "tipo_emergencia": "incendio", "prioridad": "alta"}
    informe = modulo.procesar_alerta(alerta)
    assert isinstance(informe, dict)
    assert informe.get("tipo_mensaje") == "informe_actuacion"

def test_procesar_alerta_estado_inicial() -> None:
    modulo = importlib.import_module("logica.logica_bomberos")
    informe = modulo.procesar_alerta({"tipo_emergencia": "incendio", "prioridad": "media"})
    assert informe.get("estado") in {"recibido", "en_camino"}

def test_procesar_alerta_con_datos_incompletos() -> None:
    modulo = importlib.import_module("logica.logica_bomberos")
    informe = modulo.procesar_alerta({"prioridad": "alta"})
    assert informe.get("estado") == "requiere_apoyo"

# ___ HITO 4 (T9) ___

def test_modulo_logica_sin_imports_spade():
    modulo = importlib.import_module("logica.logica_bomberos")
    codigo = inspect.getsource(modulo)
    assert "import spade" not in codigo
    assert "from spade" not in codigo

def test_logica_solicitud_perimetro():
    modulo = importlib.import_module("logica.logica_bomberos")
    assert modulo.calcular_radio_perimetro("critico") == 500
    assert modulo.calcular_radio_perimetro("media") == 200

# ___ HITO 6 (T13) ___

def test_cobertura_caminos_correctos():
    modulo = importlib.import_module("logica.logica_bomberos")
    segura, riesgo = modulo.evaluar_riesgo_alerta("incendio", "critica")
    assert segura is False and riesgo == "critico"
    assert modulo.determinar_urgencia("alto") == "urgente"
    assert modulo.zona_segura_coordinada(True, True, True, True) is True
    estado, _ = modulo.calcular_estado_operativo(True, True, False)
    assert estado == "finalizado"

def test_cobertura_casos_limite():
    modulo = importlib.import_module("logica.logica_bomberos")
    assert modulo.determinar_urgencia(None) == "normal"
    assert modulo.calcular_radio_perimetro("") == 200
    segura, riesgo = modulo.evaluar_riesgo_alerta(None, None)
    assert segura is False and riesgo == ""
    estado, _ = modulo.calcular_estado_operativo(False, False, False)
    assert estado is None

def test_typing_hints_presentes():
    modulo = importlib.import_module("logica.logica_bomberos")
    funciones = [v for n, v in inspect.getmembers(modulo, inspect.isfunction) if not n.startswith("_")]
    for func in funciones:
        assert func.__annotations__
        assert 'return' in func.__annotations__

def test_docstrings_presentes():
    modulo = importlib.import_module("logica.logica_bomberos")
    funciones = [v for n, v in inspect.getmembers(modulo, inspect.isfunction) if not n.startswith("_")]
    for func in funciones:
        assert func.__doc__


#-------------------------------------
# ___ TESTS DEL NIVEL 2 ___         |
#-------------------------------------

# ___ HITO 1 ___
def test_logica_sin_dependencias_spade_ni_llm():
    """
    Este test verifica que los módulos en lógica centralita sean funciones puras sin SPADE, ni otras
    dependencias de un LLM
    """
    archivo_logica = "logica/logica_bomberos.py"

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