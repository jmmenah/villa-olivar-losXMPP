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
