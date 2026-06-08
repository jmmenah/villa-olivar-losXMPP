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
    heridos = int(heridos_estimados) if heridos_estimados else 0

    if tipo == "derrame_quimico":
        return "critica" if "toxico" in texto or "amoniaco" in texto else "alta"

    if tipo == "incendio":
        return "alta" if heridos <= 0 else "critica"

    if tipo == "accidente_trafico":
        return "baja" if heridos <= 0 else "media"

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


def determinar_destinatarios_disponibles(
    servicios_disponibles: dict[str, list[str]],
    servicios_objetivo: tuple[str, ...],
) -> list[tuple[str, str]]:
    """Selecciona un JID destino por cada servicio objetivo disponible."""
    resultado: list[tuple[str, str]] = []
    for servicio in servicios_objetivo:
        candidatos = servicios_disponibles.get(servicio) or []
        if candidatos:
            resultado.append((servicio, candidatos[0]))
    return resultado


def todos_agentes_finalizados(estados_agentes: dict[str, str], destinatarios: list[str]) -> bool:
    """Comprueba si todos los destinatarios despachados han finalizado."""
    if not destinatarios:
        return False

    for jid_destino in destinatarios:
        if estados_agentes.get(jid_destino) != "finalizado":
            return False
    return True


def debe_forzar_cierre_por_timeout(inicio_seguimiento: float | None, ahora: float, timeout_segundos: float) -> bool:
    """Indica si el seguimiento ha excedido el timeout de cierre."""
    if inicio_seguimiento is None:
        return False

    return (ahora - inicio_seguimiento) >= timeout_segundos


def generar_id_emergencia(secuencial: int, fecha: datetime | None = None) -> str:
    """Genera un identificador con formato INC-AAAA-NNN."""
    if isinstance(fecha, str):
        try:
            fecha = datetime.fromisoformat(fecha)
        except (ValueError, TypeError):
            fecha = None
    fecha_base = fecha or datetime.utcnow()
    return f"INC-{fecha_base.year}-{int(secuencial):03d}"
