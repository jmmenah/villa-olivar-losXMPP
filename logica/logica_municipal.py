"""
Logica Municipal — Villa Olivar (Nivel 1).

Autor(es): Juan Manuel Mena Hernández (jmmh0005@red.ujaen.es)
Grupo: LosXMPP
"""
from typing import Any


def procesar_alerta(alerta: dict[str, Any]) -> dict[str, Any]:
    """Genera un informe de actuacion inicial para Servicios Municipales."""
    id_emergencia = alerta.get("id_emergencia", "INC-DESCONOCIDA")

    if alerta.get("tipo_emergencia") == "derrame_quimico":
        estado = "en_camino"
        detalle = "Equipo de corte de suministros movilizado"
    elif alerta.get("tipo_emergencia"):
        estado = "recibido"
        detalle = "Servicio en espera de instrucciones"
    else:
        estado = "requiere_apoyo"
        detalle = "Alerta incompleta para planificar actuacion"

    return {
        "tipo_mensaje": "informe_actuacion",
        "id_emergencia": id_emergencia,
        "agente_origen": "municipal",
        "estado": estado,
        "detalle": detalle,
        "recursos_desplegados": 1,
    }
