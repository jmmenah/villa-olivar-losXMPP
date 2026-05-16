"""Autómata de seguimiento de incidentes del supervisor (Nivel 3).

Cada vez que el supervisor inyecta un escenario a la Centralita de
un grupo, crea una instancia de :class:`Seguimiento` que avanza
por un autómata determinista. Esta pieza es la columna vertebral
del estado del agente y vive en su propio módulo para poder
probarse de forma aislada (tests puros, sin red).

A diferencia del Nivel 2, en el Nivel 3 **no hay fase ``ACEPTADO``**:
la respuesta A2A llega en la propia llamada ``tasks/send``
(contrato §3) y deja de existir el ciclo intermedio ``agree`` /
``inform`` de FIPA. Los estados quedan así:

- ``PREPARADO``  → ``ENVIADO``  → ``RESUELTO``    (OK total o parcial)
                              ↘  ``RECHAZADO``    (Task failed)
                              ↘  ``TIMEOUT``      (sin respuesta a tiempo)
                              ↘  ``FALLIDO``      (informe ilegible o sin traza)

El módulo añade también los campos de trazabilidad que F3 introduce
en el supervisor:

- ``escenario_id``: identificador del escenario del catálogo
  inyectado (publico/examen).
- ``hito_evaluado``: código del hito al que pertenece el escenario.
- ``procedencia_escenario``: ``"publico"`` o ``"examen"`` (plan
  §8.1 y §8.4).
- ``task_id``: UUID de la ``Task`` A2A del ``tasks/send``.
- ``traza_participacion``: lista de eventos del
  ``InformeResolucion`` recibido (contrato §4.2).

Cada transición queda registrada con marca temporal para que la
interfaz web pueda mostrar la línea de tiempo del seguimiento.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import Any, Optional

from agente_profesor.dominio import (
    PROCEDENCIA_PUBLICA,
)


# ─── Enumeración de estados del autómata ────────────────────────────────────

class EstadoSeguimiento(str, Enum):
    """Estados posibles del seguimiento de un incidente del Nivel 3.

    Los valores se almacenan como cadenas en mayúsculas para que se
    serialicen tal cual en la API JSON del panel.
    """
    PREPARADO = "PREPARADO"
    ENVIADO = "ENVIADO"
    RESUELTO = "RESUELTO"
    RECHAZADO = "RECHAZADO"
    TIMEOUT = "TIMEOUT"
    FALLIDO = "FALLIDO"
    INCOMPLETO = "INCOMPLETO"


# Conjunto de estados terminales (no admiten más transiciones).
ESTADOS_TERMINALES: frozenset[EstadoSeguimiento] = frozenset({
    EstadoSeguimiento.RESUELTO,
    EstadoSeguimiento.RECHAZADO,
    EstadoSeguimiento.TIMEOUT,
    EstadoSeguimiento.FALLIDO,
    EstadoSeguimiento.INCOMPLETO,
})

# Estados terminales considerados "OK" en los agregados del panel.
# RESUELTO cuenta como OK; INCOMPLETO no (el informe llegó pero le
# faltaba la traza).
ESTADOS_OK: frozenset[EstadoSeguimiento] = frozenset({
    EstadoSeguimiento.RESUELTO,
})


# ─── Línea de tiempo del seguimiento ────────────────────────────────────────

@dataclass
class EventoTimeline:
    """Una entrada de la línea de tiempo de un seguimiento.

    Cada transición de estado y cada hito relevante se registra
    como un evento con marca temporal absoluta. La interfaz web
    los muestra en el detalle de cada incidente.
    """

    instante: datetime
    tipo: str
    detalle: str

    def a_dict(self) -> dict[str, str]:
        """Serializa el evento para enviarlo al panel."""
        return {
            "instante": self.instante.isoformat(),
            "tipo": self.tipo,
            "detalle": self.detalle,
        }


# ─── Seguimiento — pieza central del autómata ───────────────────────────────

@dataclass
class Seguimiento:
    """Estado de un incidente inyectado por el supervisor.

    Atributos identificativos:
        id_emergencia: UUID v4 generado por el supervisor en el
            momento de la inyección. Coincide con el campo
            ``id_emergencia`` del ``AlertaEmergencia`` enviado y
            con el del ``InformeResolucion`` recibido.
        grupo: Identificador del grupo destino (campo ``grupo`` del
            registro REST).
        url_destino: URL A2A de la Centralita del grupo a la que se
            envió el ``tasks/send`` (sustituye al ``jid_destino``
            del Nivel 2).

    Atributos del escenario inyectado:
        escenario_id: ``id`` del :class:`Escenario` que se inyectó.
        hito_evaluado: Código del hito asociado al escenario.
        procedencia_escenario: ``"publico"`` o ``"examen"``.
        tipo_emergencia: Resultado de la clasificación que devuelva
            la Centralita en el ``InformeResolucion``.
        prioridad: Resultado de la asignación de prioridad de la
            Centralita.
        descripcion: Texto legible del escenario (típicamente la
            ``descripcion`` del YAML, no la clasificación).

    Atributos de transporte A2A:
        task_id: UUID de la ``Task`` A2A del ``tasks/send``.
        es_colaborativo: ``True`` cuando el seguimiento pertenece a
            un lote colaborativo multi-grupo.

    Atributos de estado:
        estado: Estado actual del autómata.
        instante_creacion: Cuando se construyó el seguimiento.
        instante_envio: Cuando se envió el ``tasks/send`` (None si
            todavía no se ha enviado).
        instante_informe: Cuando se recibió el ``InformeResolucion``.
        informe: Cuerpo del ``InformeResolucion`` como dict
            serializable (None si aún no llegó).
        traza_participacion: Lista de eventos extraída del campo
            ``traza_participacion`` del informe (contrato §4.2).
        error: Descripción del error si el estado terminal es
            ``FALLIDO``, ``TIMEOUT``, ``RECHAZADO`` o
            ``INCOMPLETO``.
        eventos: Línea de tiempo del seguimiento.
    """

    # Identificadores
    id_emergencia: str
    grupo: str
    url_destino: str

    # Escenario inyectado
    escenario_id: str
    hito_evaluado: str
    procedencia_escenario: str = PROCEDENCIA_PUBLICA
    tipo_emergencia: str = ""
    prioridad: str = ""
    descripcion: str = ""

    # Transporte A2A
    task_id: str = ""
    es_colaborativo: bool = False

    # Estado
    estado: EstadoSeguimiento = EstadoSeguimiento.PREPARADO
    instante_creacion: datetime = field(default_factory=datetime.now)
    instante_envio: Optional[datetime] = None
    instante_informe: Optional[datetime] = None
    informe: Optional[dict[str, Any]] = None
    traza_participacion: list[dict[str, Any]] = field(default_factory=list)
    error: Optional[str] = None
    eventos: list[EventoTimeline] = field(default_factory=list)

    # ── Transiciones del autómata ───────────────────────────────────────────

    def transicionar(
        self, nuevo_estado: EstadoSeguimiento, detalle: str = "",
    ) -> bool:
        """Aplica una transición al autómata.

        Returns:
            ``True`` si la transición se aplicó, ``False`` si era
            inválida (estado terminal o transición no permitida).
        """
        permitida = (
            self.estado not in ESTADOS_TERMINALES
            and self._transicion_es_valida(nuevo_estado)
        )
        if permitida:
            self.estado = nuevo_estado
            self._registrar(
                f"estado:{nuevo_estado.value}", detalle,
            )
        return permitida

    def _transicion_es_valida(
        self, destino: EstadoSeguimiento,
    ) -> bool:
        """Comprueba si una transición concreta está permitida.

        El autómata del Nivel 3 es lineal con cinco ramas
        terminales: desde ``PREPARADO`` se puede ir a ``ENVIADO``
        o directamente a ``FALLIDO`` (si la inyección no se llega
        a emitir, p. ej. por error de configuración); desde
        ``ENVIADO`` se va a cualquiera de los terminales.
        """
        if self.estado == EstadoSeguimiento.PREPARADO:
            permitidos = {
                EstadoSeguimiento.ENVIADO,
                EstadoSeguimiento.FALLIDO,
            }
            return destino in permitidos
        if self.estado == EstadoSeguimiento.ENVIADO:
            return destino in ESTADOS_TERMINALES
        return False

    # ── Atajos legibles ─────────────────────────────────────────────────────

    def es_terminal(self) -> bool:
        """Atajo para los manejadores: el seguimiento ha cerrado."""
        return self.estado in ESTADOS_TERMINALES

    def marcar_enviado(self, *, task_id: str, instante: datetime) -> bool:
        """Registra el envío del ``tasks/send`` y transiciona a ENVIADO."""
        self.task_id = task_id
        self.instante_envio = instante
        return self.transicionar(
            EstadoSeguimiento.ENVIADO,
            detalle=f"tasks/send id={task_id}",
        )

    def marcar_resuelto(
        self, *, informe: dict[str, Any], instante: datetime,
    ) -> bool:
        """Registra un ``InformeResolucion`` válido y transiciona a RESUELTO."""
        self.informe = dict(informe)
        self.instante_informe = instante
        self.traza_participacion = list(informe.get("traza_participacion", []))
        self.tipo_emergencia = str(informe.get("tipo_emergencia", "")) or self.tipo_emergencia
        self.prioridad = str(informe.get("prioridad", "")) or self.prioridad
        return self.transicionar(
            EstadoSeguimiento.RESUELTO,
            detalle=f"estado_final={informe.get('estado_final', '?')}",
        )

    def marcar_incompleto(
        self, *, informe: dict[str, Any], instante: datetime,
        motivo: str = "traza_participacion ausente o vacía",
    ) -> bool:
        """Informe llegó pero no cumple el contrato: transición a INCOMPLETO."""
        self.informe = dict(informe)
        self.instante_informe = instante
        self.traza_participacion = list(informe.get("traza_participacion", []))
        self.error = motivo
        return self.transicionar(
            EstadoSeguimiento.INCOMPLETO, detalle=motivo,
        )

    def marcar_rechazado(
        self, *, motivo: str, instante: datetime,
    ) -> bool:
        """`Task` terminó en ``failed``: transición a RECHAZADO."""
        self.instante_informe = instante
        self.error = motivo
        return self.transicionar(
            EstadoSeguimiento.RECHAZADO, detalle=motivo,
        )

    def marcar_fallido(
        self, *, motivo: str, instante: datetime,
        informe: Optional[dict[str, Any]] = None,
    ) -> bool:
        """Cuerpo no interpretable o error del cliente: FALLIDO.

        Si el cliente HTTP llegó a recibir un cuerpo (informe
        malformado, validación Pydantic fallida estructuralmente,
        etc.), se conserva en ``self.informe`` para que la
        auditoría manual del panel pueda inspeccionar el cuerpo
        problemático. En los modos en los que no llega cuerpo
        (timeout, conexión cerrada, HTTP 500 sin body),
        ``informe`` queda en ``None``.
        """
        self.instante_informe = instante
        self.error = motivo
        if informe is not None:
            self.informe = dict(informe)
        return self.transicionar(
            EstadoSeguimiento.FALLIDO, detalle=motivo,
        )

    def marcar_timeout(self, *, instante: datetime) -> bool:
        """Sin respuesta dentro del plazo: transición a TIMEOUT."""
        self.error = "timeout sin InformeResolucion"
        return self.transicionar(
            EstadoSeguimiento.TIMEOUT,
            detalle="superado el plazo de espera",
        )

    # ── Métricas ────────────────────────────────────────────────────────────

    @property
    def latencia_total_ms(self) -> Optional[int]:
        """Milisegundos entre el envío y el cierre del seguimiento.

        ``None`` si el seguimiento no se ha enviado todavía o si no
        ha alcanzado un estado terminal.
        """
        if (
            self.instante_envio is None
            or self.instante_informe is None
        ):
            return None
        delta = self.instante_informe - self.instante_envio
        return int(delta.total_seconds() * 1000)

    # ── Serialización ───────────────────────────────────────────────────────

    def a_dict(self) -> dict[str, Any]:
        """Vuelca el seguimiento a un dict serializable para la API JSON."""
        resultado: dict[str, Any] = {
            "id_emergencia": self.id_emergencia,
            "grupo": self.grupo,
            "url_destino": self.url_destino,
            "escenario_id": self.escenario_id,
            "hito_evaluado": self.hito_evaluado,
            "procedencia_escenario": self.procedencia_escenario,
            "tipo_emergencia": self.tipo_emergencia,
            "prioridad": self.prioridad,
            "descripcion": self.descripcion,
            "task_id": self.task_id,
            "es_colaborativo": self.es_colaborativo,
            "estado": self.estado.value,
            "instante_creacion": self.instante_creacion.isoformat(),
            "instante_envio": (
                self.instante_envio.isoformat()
                if self.instante_envio else None
            ),
            "instante_informe": (
                self.instante_informe.isoformat()
                if self.instante_informe else None
            ),
            "latencia_total_ms": self.latencia_total_ms,
            "error": self.error,
            "informe": self.informe,
            "traza_participacion": list(self.traza_participacion),
            "eventos": [evento.a_dict() for evento in self.eventos],
        }
        return resultado

    # ── Auxiliar privada ────────────────────────────────────────────────────

    def _registrar(self, tipo: str, detalle: str) -> None:
        """Añade una entrada a la línea de tiempo."""
        self.eventos.append(EventoTimeline(
            instante=datetime.now(), tipo=tipo, detalle=detalle,
        ))
