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


def decidir_respuesta_solicitud_perimetro(accion_solicitada: str, perimetro_establecido: bool) -> dict[str, Any]:
    """Decide la respuesta FIPA para solicitudes dirigidas a Policia."""
    if accion_solicitada != "establecer_perimetro":
        return {
            "resultado": "failure",
            "aceptada": False,
            "motivo": f"Accion no soportada: {accion_solicitada}",
        }

    if perimetro_establecido:
        return {
            "resultado": "refuse",
            "aceptada": False,
            "motivo": "Perimetro ya establecido",
        }

    return {
        "resultado": "agree_done",
        "aceptada": True,
        "motivo": "Solicitud aceptada",
        "estado": "actuando",
        "detalle": "Estableciendo perimetro",
    }


def decidir_estado_retirada_perimetro(
    zona_segura_confirmada: bool,
    perimetro_establecido: bool,
    trabajo_finalizado: bool,
) -> tuple[bool, str | None, str | None]:
    """Decide si procede retirar el perimetro y finalizar la intervencion."""
    if zona_segura_confirmada and perimetro_establecido and not trabajo_finalizado:
        return True, "finalizado", "Perimetro retirado"

    return False, None, None
