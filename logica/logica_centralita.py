"""
Logica Centralita — Villa Olivar (Nivel 1).

Autor(es): Juan Manuel Mena Hernández (jmmh0005@red.ujaen.es)
Grupo: LosXMPP
"""
from datetime import datetime
from typing import Any


def clasificar_emergencia(tipo_emergencia: str, descripcion: str = "", heridos_estimados: int = 0) -> str:
    """Clasifica la prioridad de la emergencia en funcion de su tipo y contexto."""
    tipo = (tipo_emergencia or "").strip().lower()
    texto = (descripcion or "").lower()

    if tipo == "derrame_quimico":
        return "critica" if "toxico" in texto or "amoniaco" in texto else "alta"

    if tipo == "incendio":
        return "alta" if heridos_estimados <= 0 else "critica"

    if tipo == "accidente_trafico":
        return "baja" if heridos_estimados <= 0 else "media"

    if tipo in {"inundacion", "derrumbe"}:
        return "alta"

    return "media"


def determinar_destinatarios(tipo_emergencia: str) -> list[str]:
    """Devuelve destinatarios iniciales recomendados para el primer despacho."""
    tipo = (tipo_emergencia or "").strip().lower()
    if tipo == "derrame_quimico":
        return ["bomberos"]
    if tipo == "incendio":
        return ["bomberos"]
    if tipo == "accidente_trafico":
        return ["policia"]
    return ["bomberos"]


def generar_id_emergencia(secuencial: int, fecha: datetime | None = None) -> str:
    """Genera un identificador con formato INC-AAAA-NNN."""
    fecha_base = fecha or datetime.utcnow()
    return f"INC-{fecha_base.year}-{secuencial:03d}"
