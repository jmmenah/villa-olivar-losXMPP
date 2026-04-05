"""
Pruebas T3, T9 y T13 para la logica de Sanitario.

Autor(es): Juan Manuel Mena Hernández (jmmh0005@red.ujaen.es) Víctor Jiménez Martos (vjm00012@red.ujaen.es)
Grupo: LosXMPP
"""

import importlib
import inspect

import logica


def test_modulo_existe_y_tiene_funcion_publica() -> None:
    modulo = importlib.import_module("logica.logica_sanitario")

    funciones_publicas = [
        nombre
        for nombre, valor in inspect.getmembers(modulo, inspect.isfunction)
        if not nombre.startswith("_")
    ]

    assert funciones_publicas, "El modulo debe exponer al menos una funcion publica"


def test_procesar_alerta_devuelve_informe() -> None:
    modulo = importlib.import_module("logica.logica_sanitario")
    alerta = {
        "id_emergencia": "INC-2026-001",
        "tipo_emergencia": "accidente_trafico",
        "ubicacion": "Avenida Constitucion 42",
        "prioridad": "alta",
        "descripcion": "Dos heridos",
    }

    informe = modulo.procesar_alerta(alerta)

    assert isinstance(informe, dict)
    assert informe.get("tipo_mensaje") == "informe_actuacion"
    assert {"id_emergencia", "agente_origen", "estado", "detalle"}.issubset(informe.keys())


def test_procesar_alerta_estado_inicial() -> None:
    modulo = importlib.import_module("logica.logica_sanitario")
    alerta = {
        "id_emergencia": "INC-2026-002",
        "tipo_emergencia": "accidente_trafico",
        "ubicacion": "Calle Luna 7",
        "prioridad": "media",
        "descripcion": "Atencion preventiva",
    }

    informe = modulo.procesar_alerta(alerta)

    assert informe.get("estado") in {"recibido", "en_camino"}


def test_procesar_alerta_con_datos_incompletos() -> None:
    modulo = importlib.import_module("logica.logica_sanitario")
    alerta_incompleta = {
        "id_emergencia": "INC-2026-003",
        "tipo_emergencia": "accidente_trafico",
    }

    informe = modulo.procesar_alerta(alerta_incompleta)

    assert isinstance(informe, dict)
    assert informe.get("estado") == "requiere_apoyo"


# ___ HITO 4 ___
def test_modulo_logica_sin_imports():
    """Verifica que el módulo no contiene importaciones de SPADE"""
    modulo = importlib.import_module("logica.logica_sanitario")
    codigo = inspect.getsource(modulo)

    assert "import spade" not in codigo, "El módulo contiene 'import spade' "
    assert "from spade" not in codigo, "El módulo contiene 'from spade'"

def test_logica_evaluacion_zona_segura():
    """La función de lógica de Sanitario evalúa si una zona es segura a partir de la información recibida
        de bomberos"""
    modulo = importlib.import_module("logica.logica_sanitario")
    assert modulo.es_zona_segura_confirmada(True) is True

    # Evaluar decisión, si la zona es segura y no atendida se actua
    actuar, estado, detalle = modulo.decidir_actuacion_sanitaria(zona_segura=True, atencion_realizada=False)

    assert actuar is True
    assert estado == "finalizado"

    # Si la zona no es segura no se actua
    noActuar, _ , _ = modulo.decidir_actuacion_sanitaria(zona_segura=False, atencion_realizada=False)
    assert noActuar is False

# ___ HITO 6 ___
def test_cobertura_caminos_correctos():
    """"Verifica el comportamiento con datos normales"""
    modulo = importlib.import_module("logica.logica_sanitario")
    assert modulo.mapear_urgencia_desde_prioridad("critica") == "inmediata"
    assert modulo.mapear_urgencia_desde_prioridad("alta") == "urgente"
    assert modulo.mapear_urgencia_desde_prioridad("media") == "normal"

    # atencion cuando ya se ha realizado la atención
    actuar, estado, detalle = modulo.decidir_actuacion_sanitaria(zona_segura=True, atencion_realizada=True)
    assert actuar is False

def test_cobertura_casos_limite():
    """Verifica el comportamiento con casos límites"""
    modulo = importlib.import_module("logica.logica_sanitario")
    assert modulo.mapear_urgencia_desde_prioridad(None) == "normal"
    assert modulo.mapear_urgencia_desde_prioridad("") == "normal"
    assert modulo.mapear_urgencia_desde_prioridad("gravisima") == "normal"

    # Alertas incompletas
    resultado = modulo.procesar_alerta({})
    assert resultado["id_emergencia"] == "INC-DESCONOCIDA"
    assert resultado["estado"] == "requiere_apoyo"

def test_typing_hints_presentes():
    """Las funciones públicas incluyen indicaciónes en los parámetros y el retorno"""
    modulo = importlib.import_module("logica.logica_sanitario")
    funciones = [
        modulo.procesar_alerta,
        modulo.mapear_urgencia_desde_prioridad,
        modulo.es_zona_segura_confirmada,
        modulo.decidir_actuacion_sanitaria
    ]

    for func in funciones:
        assert func.__annotations__,f"Faltan anotaciones en los parámetros de la función {func.__name__}"
        assert 'return' in func.__annotations__, f"Falta anotación del retorno de la función {func.__name__}"

def test_docstring_presentes():
    modulo = importlib.import_module("logica.logica_sanitario")
    funciones = [
        modulo.procesar_alerta,
        modulo.mapear_urgencia_desde_prioridad,
        modulo.es_zona_segura_confirmada,
        modulo.decidir_actuacion_sanitaria
    ]

    for func in funciones:
        assert func.__doc__, f"Falta docstring en {func.__name__}"