"""
Pruebas para la logica de Policia.

Autor(es): Juan Manuel Mena Hernández (jmmh0005@red.ujaen.es), Mario Guijarro Navío (mgn00034@red.ujaen.es), Víctor Jiménez Martos (vjm00012@red.ujaen.es)
Grupo: LosXMPP
"""

import importlib
import inspect
import ast

# ___ HITO 1 (T3) ___

def test_modulo_existe_y_tiene_funcion_publica() -> None:
    modulo = importlib.import_module("logica.logica_policia")
    funciones_publicas = [n for n, v in inspect.getmembers(modulo, inspect.isfunction) if not n.startswith("_")]
    assert funciones_publicas

def test_procesar_alerta_devuelve_informe() -> None:
    modulo = importlib.import_module("logica.logica_policia")
    informe = modulo.procesar_alerta({"id_emergencia": "INC-001", "tipo_emergencia": "accidente_trafico"})
    assert informe.get("tipo_mensaje") == "informe_actuacion"

def test_procesar_alerta_estado_inicial() -> None:
    modulo = importlib.import_module("logica.logica_policia")
    informe = modulo.procesar_alerta({"tipo_emergencia": "incendio"})
    assert informe.get("estado") == "en_camino"

def test_procesar_alerta_con_datos_incompletos() -> None:
    modulo = importlib.import_module("logica.logica_policia")
    informe = modulo.procesar_alerta({"prioridad": "alta"})
    assert informe.get("estado") == "requiere_apoyo"

# ___ HITO 4 (T9) ___

def test_modulo_logica_sin_imports_spade():
    modulo = importlib.import_module("logica.logica_policia")
    codigo = inspect.getsource(modulo)
    assert "import spade" not in codigo
    assert "from spade" not in codigo

# ___ HITO 6 (T13) ___

def test_cobertura_caminos_correctos():
    modulo = importlib.import_module("logica.logica_policia")
    resp = modulo.decidir_respuesta_solicitud_perimetro("establecer_perimetro", False)
    assert resp["resultado"] == "agree_done"
    retirar, estado, _ = modulo.decidir_estado_retirada_perimetro(True, True, False)
    assert retirar is True and estado == "finalizado"

def test_cobertura_casos_limite():
    modulo = importlib.import_module("logica.logica_policia")
    resp = modulo.decidir_respuesta_solicitud_perimetro("accion_desconocida", False)
    assert resp["resultado"] == "failure"
    retirar, estado, _ = modulo.decidir_estado_retirada_perimetro(False, False, True)
    assert retirar is False and estado is None

def test_typing_hints_presentes():
    modulo = importlib.import_module("logica.logica_policia")
    funciones = [v for n, v in inspect.getmembers(modulo, inspect.isfunction) if not n.startswith("_")]
    for func in funciones:
        assert func.__annotations__
        assert 'return' in func.__annotations__

def test_docstrings_presentes():
    modulo = importlib.import_module("logica.logica_policia")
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
    archivo_logica = "logica/logica_policia.py"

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