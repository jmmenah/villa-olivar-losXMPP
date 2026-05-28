"""
Pruebas T3, T9, y T13 para la logica de Servicios Municipales.

Autor(es): Juan Manuel Mena Hernández (jmmh0005@red.ujaen.es), Víctor Jiménez Martos (vjm00012@red.ujaen.es)
Grupo: LosXMPP
"""

import importlib
import inspect
import ast


def test_modulo_existe_y_tiene_funcion_publica() -> None:
    modulo = importlib.import_module("logica.logica_municipal")

    funciones_publicas = [
        nombre
        for nombre, valor in inspect.getmembers(modulo, inspect.isfunction)
        if not nombre.startswith("_")
    ]

    assert funciones_publicas, "El modulo debe exponer al menos una funcion publica"


def test_procesar_alerta_devuelve_informe() -> None:
    modulo = importlib.import_module("logica.logica_municipal")
    alerta = {
        "id_emergencia": "INC-2026-001",
        "tipo_emergencia": "derrame_quimico",
        "ubicacion": "Avenida Constitucion 42",
        "prioridad": "alta",
        "descripcion": "Corte preventivo de suministros",
    }

    informe = modulo.procesar_alerta(alerta)

    assert isinstance(informe, dict)
    assert informe.get("tipo_mensaje") == "informe_actuacion"
    assert {"id_emergencia", "agente_origen", "estado", "detalle"}.issubset(informe.keys())


def test_procesar_alerta_estado_inicial() -> None:
    modulo = importlib.import_module("logica.logica_municipal")
    alerta = {
        "id_emergencia": "INC-2026-002",
        "tipo_emergencia": "inundacion",
        "ubicacion": "Calle Rio 5",
        "prioridad": "media",
        "descripcion": "Apoyo logistico",
    }

    informe = modulo.procesar_alerta(alerta)

    assert informe.get("estado") in {"recibido", "en_camino"}


def test_procesar_alerta_con_datos_incompletos() -> None:
    modulo = importlib.import_module("logica.logica_municipal")
    alerta_incompleta = {
        "id_emergencia": "INC-2026-003",
        "prioridad": "alta",
    }

    informe = modulo.procesar_alerta(alerta_incompleta)

    assert isinstance(informe, dict)
    assert informe.get("estado") == "requiere_apoyo"

# ___ HITO 4 ___

def test_modulo_logica_sin_imports_spade():
    """Verifica que el módulo no contiene importaciones de SPADE"""
    modulo = importlib.import_module("logica.logica_municipal")
    codigo = inspect.getsource(modulo)

    assert "import spade" not in codigo, "El módulo contiene 'import spade' "
    assert "from spade" not in codigo, "El módulo contiene 'from spade'"

# ___ HITO 6 ___

def test_cobertura_caminos_correctos():
    """Verifica comportamientos con datos normales"""
    modulo = importlib.import_module("logica.logica_municipal")
    procede, estado, _, cortado = modulo.decidir_solicitud_corte_suministro("corte_suministro", True)
    assert procede is False
    assert cortado is True

    # Restaurar una vez ha finalizado el trabajo
    procede_fin, _, _ = modulo.decidir_restauracion_suministro(True,True,True)
    assert procede_fin is False

def test_cobertura_casos_limite():
    """Verifica el comportamiento con casos límite"""

    modulo = importlib.import_module("logica.logica_municipal")

    # Cadena vacías
    procede, _, _, _ = modulo.decidir_solicitud_corte_suministro("",False)
    assert procede is False

    # Restauracion cuando no se había realizado ningún corte
    procede_restauracion, _, _ = modulo.decidir_restauracion_suministro(zona_segura_confirmada=True,
                                                                        suministro_cortado=False,
                                                                        trabajo_finalizado=False)
    assert procede_restauracion is False


def test_typing_hints_presentes():
        """Las funciones públicas incluyen indicaciónes en los parámetros y el retorno"""
        modulo = importlib.import_module("logica.logica_municipal")
        funciones = [
            modulo.procesar_alerta,
            modulo.decidir_solicitud_corte_suministro,
            modulo.decidir_restauracion_suministro
        ]

        for func in funciones:
            assert func.__annotations__, f"Faltan anotaciones en los parámetros de la función {func.__name__}"
            assert 'return' in func.__annotations__, f"Falta anotación del retorno de la función {func.__name__}"


def test_docstrings_presentes():
    """Las funciones públicas incluyen indicaciónes en los parámetros y el retorno"""
    modulo = importlib.import_module("logica.logica_municipal")
    funciones = [
        modulo.procesar_alerta,
        modulo.decidir_solicitud_corte_suministro,
        modulo.decidir_restauracion_suministro
    ]

    for func in funciones:
        assert func.__doc__, f"Falta docstring en {func.__name__}"


#-------------------------------------
# ___ TESTS DEL NIVEL 2 ___         |
#-------------------------------------

# ___ HITO 1 ___
def test_logica_sin_dependencias_spade_ni_llm():
    """
    Este test verifica que los módulos en lógica centralita sean funciones puras sin SPADE, ni otras
    dependencias de un LLM
    """
    archivo_logica = "logica/logica_municipal.py"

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