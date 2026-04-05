"""
Pruebas de validación JSON Schema para la Ontología.

Autor(es): Juan Manuel Mena Hernández (jmmh0005@red.ujaen.es), Mario Guijarro Navío (mgn00034@red.ujaen.es)
Grupo: LosXMPP
"""

import json
import pytest
from pathlib import Path
from jsonschema import validate, ValidationError

RUTA_ESQUEMA = Path("ontologia/esquema_emergencias.json")

def cargar_esquema():
    with open(RUTA_ESQUEMA, "r", encoding="utf-8") as f:
        return json.load(f)

# --- Hito 1 (T1) ---

def test_esquema_es_json_valido():
    assert isinstance(cargar_esquema(), dict)

def test_esquema_tiene_definiciones_minimas():
    esquema = cargar_esquema()
    definiciones = esquema.get("definitions", {})
    assert "alerta_emergencia" in definiciones
    assert "informe_actuacion" in definiciones

def test_alerta_valida_contra_esquema():
    esquema = cargar_esquema()
    alerta_valida = {
        "tipo_mensaje": "alerta_emergencia",
        "id_emergencia": "INC-001",
        "tipo_emergencia": "incendio",
        "ubicacion": {"direccion": "Calle Sol"},
        "prioridad": "alta",
        "descripcion": "Fuego",
        "marca_temporal": "2026-01-01T10:00:00Z"
    }
    esquema_temp = {"$ref": "#/definitions/alerta_emergencia", "definitions": esquema["definitions"]}
    validate(instance=alerta_valida, schema=esquema_temp)

def test_alerta_sin_campo_obligatorio_falla():
    esquema = cargar_esquema()
    alerta_invalida = {"tipo_mensaje": "alerta_emergencia", "id_emergencia": "INC-001"}
    esquema_temp = {"$ref": "#/definitions/alerta_emergencia", "definitions": esquema["definitions"]}
    with pytest.raises(ValidationError):
        validate(instance=alerta_invalida, schema=esquema_temp)

def test_informe_valido_contra_esquema():
    esquema = cargar_esquema()
    informe_valido = {
        "tipo_mensaje": "informe_actuacion",
        "id_emergencia": "INC-001",
        "agente_origen": "bomberos",
        "estado": "en_camino",
        "detalle": "Saliendo",
        "marca_temporal": "2026-01-01T10:00:00Z"
    }
    esquema_temp = {"$ref": "#/definitions/informe_actuacion", "definitions": esquema["definitions"]}
    validate(instance=informe_valido, schema=esquema_temp)

# --- Hito 3 (T7) ---

def test_esquema_tiene_cuatro_tipos():
    esquema = cargar_esquema()
    assert len(esquema.get("definitions", {})) >= 4

def test_solicitud_recurso_valida():
    esquema = cargar_esquema()
    solicitud = {
        "tipo_mensaje": "solicitud_recurso",
        "id_emergencia": "INC-001",
        "solicitante": "bomberos",
        "destinatario": "policia",
        "accion_solicitada": "establecer_perimetro",
        "urgencia": "alta",
        "marca_temporal": "2026-01-01T10:00:00Z"
    }
    if "solicitud_recurso" in esquema.get("definitions", {}):
        esquema_temp = {"$ref": "#/definitions/solicitud_recurso", "definitions": esquema["definitions"]}
        validate(instance=solicitud, schema=esquema_temp)

def test_respuesta_recurso_valida():
    esquema = cargar_esquema()
    respuesta = {
        "tipo_mensaje": "respuesta_recurso",
        "id_emergencia": "INC-001",
        "solicitante_original": "bomberos",
        "accion_solicitada": "establecer_perimetro",
        "aceptada": True,
        "marca_temporal": "2026-01-01T10:00:00Z"
    }
    if "respuesta_recurso" in esquema.get("definitions", {}):
        esquema_temp = {"$ref": "#/definitions/respuesta_recurso", "definitions": esquema["definitions"]}
        validate(instance=respuesta, schema=esquema_temp)

# --- Hito 5 (T11) ---

def test_esquema_tiene_seis_tipos():
    esquema = cargar_esquema()
    assert len(esquema.get("definitions", {})) >= 6

def test_todos_los_tipos_tienen_descripcion():
    esquema = cargar_esquema()
    for nombre, definicion in esquema.get("definitions", {}).items():
        assert "description" in definicion

def test_todos_los_tipos_tienen_marca_temporal():
    esquema = cargar_esquema()
    for nombre, definicion in esquema.get("definitions", {}).items():
        propiedades = definicion.get("properties", {})
        assert "marca_temporal" in propiedades