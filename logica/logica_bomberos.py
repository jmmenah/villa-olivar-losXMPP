"""
Logica Bomberos — Villa Olivar (Nivel 1).

Autor(es): Juan Manuel Mena Hernández (jmmh0005@red.ujaen.es)
Grupo: LosXMPP
"""
from typing import Any


def procesar_alerta(alerta: dict[str, Any]) -> dict[str, Any]:
    """Genera un informe de actuacion inicial para Bomberos."""
    id_emergencia = alerta.get("id_emergencia", "INC-DESCONOCIDA")
    prioridad = (alerta.get("prioridad") or "media").lower()

    if "tipo_emergencia" not in alerta:
        estado = "requiere_apoyo"
        detalle = "Faltan datos para evaluar la emergencia"
    elif prioridad in {"alta", "critica"}:
        estado = "en_camino"
        detalle = "Movilizando dotacion de primera respuesta"
    else:
        estado = "recibido"
        detalle = "Alerta recibida y pendiente de confirmacion"

    return {
        "tipo_mensaje": "informe_actuacion",
        "id_emergencia": id_emergencia,
        "agente_origen": "bomberos",
        "estado": estado,
        "detalle": detalle,
        "recursos_desplegados": 1,
    }
