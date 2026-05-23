"""
Pruebas de validación JSON Schema para la Ontología.

Autor(es): Juan Manuel Mena Hernández (jmmh0005@red.ujaen.es), Mario Guijarro Navío (mgn00034@red.ujaen.es), Víctor Jiménez Martos (vjm00012@red.ujaen.es)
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

def _obtener_ref(nombre_snake, nombre_pascal, esquema):
    """Obtiene la referencia correcta soportando esquemas generados por Pydantic."""
    if nombre_pascal in esquema.get("definitions", {}):
        return f"#/definitions/{nombre_pascal}"
    return f"#/definitions/{nombre_snake}"

# --- Hito 1 (T1) ---

def test_esquema_es_json_valido():
    assert isinstance(cargar_esquema(), dict)

def test_esquema_tiene_definiciones_minimas():
    esquema = cargar_esquema()
    definiciones = esquema.get("definitions", {})
    assert "AlertaEmergencia" in definiciones or "alerta_emergencia" in definiciones
    assert "InformeActuacion" in definiciones or "informe_actuacion" in definiciones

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
    ref = _obtener_ref("alerta_emergencia", "AlertaEmergencia", esquema)
    esquema_temp = {"$ref": ref, "definitions": esquema["definitions"]}
    validate(instance=alerta_valida, schema=esquema_temp)

def test_alerta_sin_campo_obligatorio_falla():
    esquema = cargar_esquema()
    alerta_invalida = {"tipo_mensaje": "alerta_emergencia", "id_emergencia": "INC-001"}
    ref = _obtener_ref("alerta_emergencia", "AlertaEmergencia", esquema)
    esquema_temp = {"$ref": ref, "definitions": esquema["definitions"]}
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
    ref = _obtener_ref("informe_actuacion", "InformeActuacion", esquema)
    esquema_temp = {"$ref": ref, "definitions": esquema["definitions"]}
    validate(instance=informe_valido, schema=esquema_temp)

# --- Hito 3 (T7) ---

def test_esquema_tiene_cuatro_tipos():
    esquema = cargar_esquema()
    # Filtramos estructuras auxiliares como "Ubicacion"
    tipos = [k for k in esquema.get("definitions", {}).keys() if k != "Ubicacion"]
    assert len(tipos) >= 4

def test_solicitud_recurso_valida():
    esquema = cargar_esquema()
    solicitud = {
        "tipo_mensaje": "solicitud_recurso",
        "id_emergencia": "INC-001",
        "solicitante": "bomberos",
        "destinatario": "policia",
        "accion_solicitada": "establecer_perimetro",
        "urgencia": "urgente",  # CORRECCIÓN: "alta" no es válido, "urgente" sí lo es.
        "marca_temporal": "2026-01-01T10:00:00Z"
    }
    ref = _obtener_ref("solicitud_recurso", "SolicitudRecurso", esquema)
    esquema_temp = {"$ref": ref, "definitions": esquema["definitions"]}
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
    ref = _obtener_ref("respuesta_recurso", "RespuestaRecurso", esquema)
    esquema_temp = {"$ref": ref, "definitions": esquema["definitions"]}
    validate(instance=respuesta, schema=esquema_temp)

# --- Hito 5 (T11) ---

def test_esquema_tiene_seis_tipos():
    esquema = cargar_esquema()
    tipos = [k for k in esquema.get("definitions", {}).keys() if k != "Ubicacion"]
    assert len(tipos) >= 6

def test_todos_los_tipos_tienen_descripcion():
    esquema = cargar_esquema()
    for nombre, definicion in esquema.get("definitions", {}).items():
        if nombre == "Ubicacion":
            continue
        assert "description" in definicion, f"El tipo {nombre} no tiene description"

def test_todos_los_tipos_tienen_marca_temporal():
    esquema = cargar_esquema()
    for nombre, definicion in esquema.get("definitions", {}).items():
        if nombre == "Ubicacion":
            continue
        propiedades = definicion.get("properties", {})
        assert "marca_temporal" in propiedades, f"El tipo {nombre} no tiene marca_temporal"

#-------------------------------------
# ___ TESTS DEL NIVEL 2 ___         |
#-------------------------------------

# ___ HITO 1 ___
def test_modelos_pydantic_importables():
    """
    Test que verifica que los modelos de la ontología compartida se importan sin errores.
    """

    try:
        from ontologia.modelos_compartidos import  (
            DatosEmergencia, RespuestaAgente, InformeResolucion,
            ConsultaEstado, EstadoAgente
        )
    except ImportError as e:
        pytest.fail(f"Fallo al importar los modelos Pydantic : {e}")