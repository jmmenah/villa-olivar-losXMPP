"""
Logica Policia — Villa Olivar (Nivel 1).

Autor(es): Juan Manuel Mena Hernández (jmmh0005@red.ujaen.es)
Grupo: LosXMPP
"""
from typing import Any


def procesar_alerta(alerta: dict[str, Any]) -> dict[str, Any]:
    """Genera un informe de actuacion inicial para Policia."""
    id_emergencia = alerta.get("id_emergencia", "INC-DESCONOCIDA")

    if not alerta.get("tipo_emergencia"):
        estado = "requiere_apoyo"
        detalle = "Tipo de emergencia no indicado"
    else:
        estado = "en_camino"
        detalle = "Patrullas movilizadas para control de acceso"

    return {
        "tipo_mensaje": "informe_actuacion",
        "id_emergencia": id_emergencia,
        "agente_origen": "policia",
        "estado": estado,
        "detalle": detalle,
        "recursos_desplegados": 1,
    }
