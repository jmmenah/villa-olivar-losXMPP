"""
Pruebas de la ontología de emergencias - Villa Olivar (Nivel 1)

Autor(es): Víctor Jiménez Martos vjm00012@red.ujaen.es
Grupo: losxmpp
"""

import json
from pathlib import Path
import pytest
import jsonschema


ruta_esquema = Path(__file__).parent / ".."/"ontologia" / "esquema_emergencias.json"

# Contexto para los tests
@pytest.fixture
def esquema_json():
    """Cargar el esquema json solo una vez para pasarlo a las pruebas"""
    with open(ruta_esquema, "r", encoding="utf-8") as f:
        return json.load(f)


# ___ HITO 1 ___

def test_esquema_es_json_valido():
    """El fichero esquema_emergencias.json se carga sin problemas"""
    try:
        with open(ruta_esquema, "r", encoding="utf-8") as f:
            esquema = json.load(f)
        # Realizar comprobación
        assert isinstance(esquema, dict)
    except Exception as e:
        # Falla el test si no es capaz de verificar que el archivo esta cargado con isIstance
        pytest.fail(f"ERROR No se ha podido cargar JSON: {e}")


def test_esquema_tiene_definiciones_minimas(esquema_json):
    """En el esquema están definidas alerta_emergencia e informe actuacion"""
    definiciones = esquema_json.get("definitions" ,{})
    assert "AlertaEmergencia" in definiciones
    assert "InformeActuacion" in definiciones

def test_alerta_valida_contra_esquema(esquema_json):
    """Un mensaje de alerta_emergencia se valida correctamente"""
    # Mensaje de prueba
    mensaje_alerta = {
        "tipo_mensaje": "alerta_emergencia",
        "id_emergencia": "INC-2026-042",
        "tipo_emergencia": "derrame_quimico",
        "ubicacion": {
            "direccion": "Av. Constitución 42"
        },
        "prioridad": "alta",
        "descripcion": "Cisterna de amoniaco volcada.",
        "marca_temporal": "2026-04-04T12:00:00Z"
    }

    # Con jsonschema.validate, si es válido el mensaje, no devuelve nada, en caso contrario, lanza una excepción
    esquema_alerta = {
        "$schema" : esquema_json.get("$schema"),
        "definitions" : esquema_json.get("definitions"),
        "$ref" : "#/definitions/AlertaEmergencia",
    }
    jsonschema.validate(mensaje_alerta, esquema_alerta)


def test_alerta_sin_campo_obligatorio_falla(esquema_json):
    """Un mensaje alerta_emergencia sin un campo obligatorio falla"""
    mensaje_incompleto = {
        "tipo_mensaje": "alerta_emergencia",
        "id_emergencia": "INC-2026-042",
        # Falta 'tipo_emergencia', 'ubicacion'.
        "prioridad": "alta",
        "descripcion": "Cisterna de amoniaco volcada."
    }

    esquema_alerta = {
        "$schema": esquema_json.get("$schema"),
        "definitions": esquema_json.get("definitions"),
        "$ref": "#/definitions/AlertaEmergencia"
    }

    # Con pytest raise para asegurarse de que la validación falla
    with pytest.raises(jsonschema.ValidationError):
        jsonschema.validate(mensaje_incompleto, esquema_alerta)


def test_informe_valido_contra_esquema(esquema_json):
    """Un mensaje de tipo informe actuación con todos los campos obligatorios se valida
       correctamente"""

    mensaje_informe = {
        "tipo_mensaje": "informe_actuacion",
        "id_emergencia": "INC-2026-042",
        "agente_origen": "bomberos_fenix",
        "estado": "en_camino",
        "detalle": "Saliendo del parque.",
        "marca_temporal": "2026-04-04T12:05:00Z"
    }

    esquema_informe = {
        "$schema": esquema_json.get("$schema"),
        "definitions": esquema_json.get("definitions"),
        "$ref": "#/definitions/InformeActuacion"
    }

    jsonschema.validate(mensaje_informe, esquema_informe)


# ___ HITO 3 ___

def test_esquema_tiene_cuatro_tipos(esquema_json):
    """El esquema contiene tiene cuatro tipos de mensajes"""

    definiciones = esquema_json.get("definitions" ,{})
    assert len(definiciones) >=4

def test_solicitud_recurso_validada(esquema_json):
    """Un mensaje de tipo solicitud_recurso con todos los campos obligatorios se valida"""
    mensaje_solicitud = {
        "tipo_mensaje": "solicitud_recurso",
        "id_emergencia": "INC-2026-042",
        "solicitante": "bomberos_fenix",
        "destinatario": "policia_fenix",
        "accion_solicitada": "establecer_perimetro",
        "urgencia": "urgente",
        "marca_temporal": "2026-04-04T12:06:00Z"
    }
    esquema_solicitud = {
        "$schema": esquema_json.get("$schema"),
        "definitions": esquema_json.get("definitions"),
        "$ref": "#/definitions/SolicitudRecurso"
    }
    jsonschema.validate(mensaje_solicitud, esquema_solicitud)


def test_respuesta_recurso_valida(esquema_json):
    """Un mensaje de tipo respuesta_recurso con todos los campos obligarios se valida"""
    mensaje_respuesta = {
        "tipo_mensaje": "respuesta_recurso",
        "id_emergencia": "INC-2026-042",
        "solicitante_original": "bomberos_fenix",
        "accion_solicitada": "establecer_perimetro",
        "aceptada": True,
        "marca_temporal": "2026-04-04T12:07:00Z"
    }
    esquema_respuesta = {
        "$schema": esquema_json.get("$schema"),
        "definitions": esquema_json.get("definitions"),
        "$ref": "#/definitions/RespuestaRecurso"
    }

    jsonschema.validate(mensaje_respuesta, esquema_respuesta)

# ___ HITO 5 ___

def test_esquema_tiene_seis_tipos(esquema_json):
    """El esquema tiene al menos 6 tipos de mensaje"""
    definiciones = esquema_json.get("definitions" ,{})
    assert len(definiciones) >=6

def test_todos_los_tipos_tienen_descripcion(esquema_json):
    """Cada definicion en el esquema incluye un campo descripcion"""
    definiciones = esquema_json.get("definitions" ,{})

    assert "description" in definiciones.get("AnuncioServicio", {})
    assert "description" in definiciones.get("PeticionServicios", {})
    assert "description" in definiciones.get("BajaServicio", {})

def test_todos_los_tipos_tienen_marca_temporal(esquema_json):
    """Todos los tipos de mensaje incluyen el campo marca temporal"""

    definiciones = esquema_json.get("definitions" ,{})

    for nombre_clase, definicion in definiciones.items():

        if nombre_clase == "Ubicacion":
            continue

        propiedades = definicion.get("properties", {})
        assert "marca_temporal" in propiedades, f"La clase {nombre_clase} no tiene un marca temporal"