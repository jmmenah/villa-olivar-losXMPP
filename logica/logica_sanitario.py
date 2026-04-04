"""
Logica Sanitario — Villa Olivar (Nivel 1).

Autor(es): Juan Manuel Mena Hernández (jmmh0005@red.ujaen.es)
Grupo: LosXMPP
"""
from typing import Any


def procesar_alerta(alerta: dict[str, Any]) -> dict[str, Any]:
    """Genera un informe de actuacion inicial para el servicio sanitario."""
    id_emergencia = alerta.get("id_emergencia", "INC-DESCONOCIDA")

    estado = "en_camino" if alerta.get("prioridad") in {"alta", "critica"} else "recibido"
    detalle = "Equipo sanitario movilizado" if estado == "en_camino" else "Alerta recibida"

    if not alerta.get("ubicacion"):
        estado = "requiere_apoyo"
        detalle = "Sin ubicacion precisa para despliegue"

    return {
        "tipo_mensaje": "informe_actuacion",
        "id_emergencia": id_emergencia,
        "agente_origen": "sanitario",
        "estado": estado,
        "detalle": detalle,
        "recursos_desplegados": 1,
    }


def mapear_urgencia_desde_prioridad(prioridad: str) -> str:
    """Mapea prioridad de alerta a urgencia valida de solicitud de recurso."""
    prioridad_normalizada = (prioridad or "").lower()
    mapeo = {
        "critica": "inmediata",
        "alta": "urgente",
        "media": "normal",
        "baja": "normal",
    }
    return mapeo.get(prioridad_normalizada, "normal")


def es_zona_segura_confirmada(aceptada: bool) -> bool:
    """Normaliza la confirmacion de seguridad de zona."""
    return bool(aceptada)


def decidir_actuacion_sanitaria(zona_segura: bool, atencion_realizada: bool) -> tuple[bool, str | None, str | None]:
    """Indica si procede actuar y cual debe ser el estado final."""
    if zona_segura and not atencion_realizada:
        return True, "finalizado", "Traslado completado"

    return False, None, None
