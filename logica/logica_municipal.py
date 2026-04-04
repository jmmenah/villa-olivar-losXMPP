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


def decidir_solicitud_corte_suministro(
    accion_solicitada: str,
    suministro_cortado: bool,
) -> tuple[bool, str, str, bool]:
    """Decide si procede cortar suministro y el estado operativo asociado."""
    if accion_solicitada == "corte_suministro" and not suministro_cortado:
        return True, "actuando", "Cortando suministros", True

    return False, "en_escena", "Esperando solicitudes", suministro_cortado


def decidir_restauracion_suministro(
    zona_segura_confirmada: bool,
    suministro_cortado: bool,
    trabajo_finalizado: bool,
) -> tuple[bool, str | None, str | None]:
    """Decide si procede restaurar suministro y finalizar la actuacion."""
    if zona_segura_confirmada and suministro_cortado and not trabajo_finalizado:
        return True, "finalizado", "Suministro restaurado"

    return False, None, None
