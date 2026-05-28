"""
Pruebas para la logica de Sanitario.

Autor(es): Juan Manuel Mena Hernández (jmmh0005@red.ujaen.es), Víctor Jiménez Martos (vjm00012@red.ujaen.es), Mario Guijarro Navío (mgn00034@red.ujaen.es)
Grupo: LosXMPP
"""

import importlib
import inspect
import ast

# ___ HITO 1 (T3) ___

def test_modulo_existe_y_tiene_funcion_publica() -> None:
    modulo = importlib.import_module("logica.logica_sanitario")
    funciones_publicas = [n for n, v in inspect.getmembers(modulo, inspect.isfunction) if not n.startswith("_")]
    assert funciones_publicas

def test_procesar_alerta_devuelve_informe() -> None:
    modulo = importlib.import_module("logica.logica_sanitario")
    informe = modulo.procesar_alerta({"id_emergencia": "INC-001", "tipo_emergencia": "accidente", "prioridad": "alta", "ubicacion": "1"})
    assert informe.get("tipo_mensaje") == "informe_actuacion"

def test_procesar_alerta_estado_inicial() -> None:
    modulo = importlib.import_module("logica.logica_sanitario")
    informe = modulo.procesar_alerta({"tipo_emergencia": "accidente_trafico", "prioridad": "media", "ubicacion": "1"})
    assert informe.get("estado") == "recibido"

def test_procesar_alerta_con_datos_incompletos() -> None:
    modulo = importlib.import_module("logica.logica_sanitario")
    informe = modulo.procesar_alerta({"tipo_emergencia": "accidente_trafico"})
    assert informe.get("estado") == "requiere_apoyo"

# ___ HITO 4 (T9) ___

def test_modulo_logica_sin_imports_spade():
    modulo = importlib.import_module("logica.logica_sanitario")
    codigo = inspect.getsource(modulo)
    assert "import spade" not in codigo
    assert "from spade" not in codigo

def test_logica_evaluacion_zona_segura():
    modulo = importlib.import_module("logica.logica_sanitario")
    assert modulo.es_zona_segura_confirmada(True) is True
    actuar, estado, _ = modulo.decidir_actuacion_sanitaria(zona_segura=True, atencion_realizada=False)
    assert actuar is True and estado == "finalizado"

# ___ HITO 6 (T13) ___

def test_cobertura_caminos_correctos():
    modulo = importlib.import_module("logica.logica_sanitario")
    assert modulo.mapear_urgencia_desde_prioridad("critica") == "inmediata"
    assert modulo.mapear_urgencia_desde_prioridad("alta") == "urgente"
    actuar, _, _ = modulo.decidir_actuacion_sanitaria(zona_segura=True, atencion_realizada=True)
    assert actuar is False

def test_cobertura_casos_limite():
    modulo = importlib.import_module("logica.logica_sanitario")
    assert modulo.mapear_urgencia_desde_prioridad(None) == "normal"
    assert modulo.mapear_urgencia_desde_prioridad("gravisima") == "normal"
    resultado = modulo.procesar_alerta({})
    assert resultado["estado"] == "requiere_apoyo"

def test_typing_hints_presentes():
    modulo = importlib.import_module("logica.logica_sanitario")
    funciones = [v for n, v in inspect.getmembers(modulo, inspect.isfunction) if not n.startswith("_")]
    for func in funciones:
        assert func.__annotations__
        assert 'return' in func.__annotations__

def test_docstrings_presentes():
    modulo = importlib.import_module("logica.logica_sanitario")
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
    archivo_logica = "logica/logica_sanitario.py"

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