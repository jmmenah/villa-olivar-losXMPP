"""Agente "fantasma" para el modo consulta del panel del profesor.

En modo consulta el panel se monta sobre la BD SQLite sin conectarse
a XMPP: no hay un agente SPADE vivo emitiendo eventos, pero los
handlers HTTP siguen necesitando un objeto con la API mínima del
supervisor (atributos como ``jid``, ``modo``, ``seguimientos``,
``log_eventos`` y los métodos ``registrar_seguimiento`` /
``registrar_evento``). Antes este objeto era un ``SimpleNamespace``
con campos sueltos pero sin métodos: si un handler intentara mutar
el agente — algo que no debería ocurrir en consulta, pero podría
introducirse por error en una iteración futura — fallaba con
``AttributeError`` en producción.

Este módulo formaliza el contrato:

- ``AgenteSupervisorPanel`` es un ``Protocol`` (``typing``) que
  documenta los atributos y métodos que cualquier agente expuesto
  al panel debe ofrecer. Tanto ``SupervisorEmergencias`` (modo
  activo) como ``AgenteConsulta`` (modo consulta) lo cumplen.
- ``AgenteConsulta`` es la clase concreta que sustituye al
  ``SimpleNamespace``. Sus métodos de mutación son **no-op
  deliberados**: registran un aviso a nivel ``DEBUG`` y no propagan
  errores. Los handlers que solo leen funcionan igual; los que
  escribieran por accidente quedan documentados sin romper la
  sesión del profesor.
"""
from __future__ import annotations

import logging
from collections import deque
from typing import Any, Optional, Protocol, runtime_checkable

logger = logging.getLogger(__name__)


# ─── Constantes simbólicas ──────────────────────────────────────────────────

LIMITE_LOG_CONSULTA = 200
JID_FANTASMA_CONSULTA = "profesor_emergencias@(consulta)"
MODO_CONSULTA = "consulta"


# ─── Protocolo (contrato esperado por los handlers HTTP) ───────────────────

@runtime_checkable
class AgenteSupervisorPanel(Protocol):
    """Contrato mínimo que el panel exige al objeto ``app["agente"]``.

    Documenta de manera explícita lo que ``handlers.py`` espera de
    cualquier agente: atributos para construir el snapshot de estado
    y métodos para registrar mutaciones (los handlers POST los usan
    cuando el modo es ``activo``). Marcar el protocolo como
    ``runtime_checkable`` permite usar ``isinstance(x, ...)`` en
    tests para verificar que una implementación lo cumple.
    """

    jid: Any
    modo: str
    es_agente_vivo: bool
    grupos: list[dict]
    seguimientos: dict
    log_eventos: deque
    timeouts: dict
    almacen: Optional[Any]

    def registrar_seguimiento(self, seguimiento: Any) -> None: ...

    def registrar_evento(
        self, tipo: str, origen: str, detalle: str,
    ) -> None: ...


# ─── Implementación concreta para modo consulta ────────────────────────────

class AgenteConsulta:
    """Agente fantasma que solo sirve el panel sobre SQLite.

    No conecta a XMPP, no transiciona seguimientos. Sus métodos de
    mutación son no-op explícitos: si un handler intenta escribir
    por error, queda documentado sin abortar la sesión.
    """

    def __init__(
        self,
        almacen: Any,
        grupos: Optional[list[dict]] = None,
        timeouts: Optional[dict] = None,
        jid: str = JID_FANTASMA_CONSULTA,
        limite_log: int = LIMITE_LOG_CONSULTA,
    ) -> None:
        self.jid: str = jid
        self.modo: str = MODO_CONSULTA
        self.es_agente_vivo: bool = False
        self.grupos: list[dict] = list(grupos or [])
        self.seguimientos: dict = {}
        self.log_eventos: deque = deque(maxlen=limite_log)
        self.timeouts: dict = dict(timeouts or {})
        self.almacen: Optional[Any] = almacen

    def registrar_seguimiento(self, seguimiento: Any) -> None:
        """No-op. En modo consulta no se mutan seguimientos.

        Si un handler llega aquí, registra un aviso para que sea
        fácil detectar el bug en los logs (un handler de mutación
        no debería estar registrado bajo el modo ``consulta``).
        """
        logger.debug(
            "AgenteConsulta.registrar_seguimiento ignorado "
            "(modo consulta): %s",
            getattr(seguimiento, "id_emergencia", "?"),
        )

    def registrar_evento(
        self, tipo: str, origen: str, detalle: str,
    ) -> None:
        """No-op. En modo consulta no se mutan eventos."""
        logger.debug(
            "AgenteConsulta.registrar_evento ignorado "
            "(modo consulta): %s/%s — %s",
            tipo, origen, detalle,
        )
