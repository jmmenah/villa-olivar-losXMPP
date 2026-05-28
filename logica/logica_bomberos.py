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


def evaluar_riesgo_alerta(tipo_emergencia: str, prioridad: str) -> tuple[bool, str]:
    """Devuelve (zona_segura, nivel_riesgo) segun tipo y prioridad."""
    tipo = (tipo_emergencia or "").lower()
    prioridad_normalizada = (prioridad or "").lower()

    if tipo == "incendio":
        return False, "critico" if prioridad_normalizada == "critica" else "alto"

    if tipo == "derrame_quimico":
        return False, prioridad_normalizada

    if tipo == "accidente_trafico":
        return True, "critico" if prioridad_normalizada == "critica" else "alto"

    if tipo == "inundacion":
        return False, "critico" if prioridad_normalizada == "critica" else "alto"

    return False, prioridad_normalizada


def determinar_urgencia(nivel_riesgo: str) -> str:
    """Mapea el nivel de riesgo a una urgencia ontologica valida."""
    nivel = (nivel_riesgo or "").lower()
    if nivel == "critico":
        return "inmediata"
    if nivel == "alto":
        return "urgente"
    return "normal"


def calcular_radio_perimetro(nivel_riesgo: str) -> int:
    """Determina el radio del perimetro en metros."""
    nivel = (nivel_riesgo or "").lower()
    return 500 if nivel in {"alto", "critico"} else 200


def zona_segura_coordinada(
    perimetro_confirmado: bool,
    suministro_cortado: bool,
    hay_policia: bool,
    hay_municipal: bool,
) -> bool:
    """Decide si la zona puede declararse segura para terceros."""
    return perimetro_confirmado and suministro_cortado and hay_policia and hay_municipal


def calcular_estado_operativo(
    perimetro_confirmado: bool,
    suministro_cortado: bool,
    solicitudes_enviadas: bool,
) -> tuple[str | None, str | None]:
    """Devuelve el estado operativo recomendado de Bomberos."""
    if perimetro_confirmado and suministro_cortado:
        return "finalizado", "Intervencion finalizada"

    if solicitudes_enviadas:
        return "requiere_apoyo", "Esperando recursos externos"

    return None, None
