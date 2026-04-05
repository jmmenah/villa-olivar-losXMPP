"""
Pruebas T3 para la logica de Bomberos.

Autor(es): Juan Manuel Mena Hernández (jmmh0005@red.ujaen.es)
Grupo: LosXMPP
"""

import importlib
import inspect


def test_modulo_existe_y_tiene_funcion_publica() -> None:
    modulo = importlib.import_module("logica.logica_bomberos")

    funciones_publicas = [
        nombre
        for nombre, valor in inspect.getmembers(modulo, inspect.isfunction)
        if not nombre.startswith("_")
    ]

    assert funciones_publicas, "El modulo debe exponer al menos una funcion publica"


def test_procesar_alerta_devuelve_informe() -> None:
    modulo = importlib.import_module("logica.logica_bomberos")
    alerta = {
        "id_emergencia": "INC-2026-001",
        "tipo_emergencia": "incendio",
        "ubicacion": "Avenida Constitucion 42",
        "prioridad": "alta",
        "descripcion": "Humo en edificio",
    }

    informe = modulo.procesar_alerta(alerta)

    assert isinstance(informe, dict)
    assert informe.get("tipo_mensaje") == "informe_actuacion"
    assert {"id_emergencia", "agente_origen", "estado", "detalle"}.issubset(informe.keys())


def test_procesar_alerta_estado_inicial() -> None:
    modulo = importlib.import_module("logica.logica_bomberos")
    alerta = {
        "id_emergencia": "INC-2026-002",
        "tipo_emergencia": "incendio",
        "ubicacion": "Calle Mayor 10",
        "prioridad": "media",
        "descripcion": "Conato controlable",
    }

    informe = modulo.procesar_alerta(alerta)

    assert informe.get("estado") in {"recibido", "en_camino"}


def test_procesar_alerta_con_datos_incompletos() -> None:
    modulo = importlib.import_module("logica.logica_bomberos")
    alerta_incompleta = {
        "id_emergencia": "INC-2026-003",
        "prioridad": "alta",
    }

    informe = modulo.procesar_alerta(alerta_incompleta)

    assert isinstance(informe, dict)
    assert informe.get("estado") == "requiere_apoyo"
