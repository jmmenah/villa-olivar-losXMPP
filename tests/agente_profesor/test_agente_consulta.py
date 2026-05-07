"""Pruebas del módulo ``agente_profesor.agente_consulta``.

Cubren el hallazgo H18 de la auditoría: el modo consulta del panel
ya no se monta sobre un ``SimpleNamespace`` con campos sueltos,
sino sobre una clase concreta (``AgenteConsulta``) que cumple el
contrato declarado por el protocolo ``AgenteSupervisorPanel``. Los
métodos de cambio de estado son operaciones nulas deliberadas (no
se debería escribir desde el modo consulta), pero **están
definidos**: los manejadores no fallan con ``AttributeError`` si
por error invocan alguno.
"""
from __future__ import annotations

from collections import deque

from agente_profesor.agente_consulta import (
    AgenteConsulta,
    AgenteSupervisorPanel,
    JID_FANTASMA_CONSULTA,
    LIMITE_LOG_CONSULTA,
    MODO_CONSULTA,
)


class TestAgenteConsultaContrato:
    """``AgenteConsulta`` expone los atributos que el panel necesita.

    Verifica que la clase concreta que sustituye al antiguo
    ``SimpleNamespace`` cumple con el contrato esperado por los
    manejadores HTTP, tanto en sus atributos por defecto como en
    su conformidad con el protocolo ``AgenteSupervisorPanel``.

    Escenarios cubiertos:

    - ``test_atributos_basicos_inicializados``: el constructor
      mínimo (``AgenteConsulta(almacen=...)``) inicializa los
      ocho atributos exigidos por el panel (``jid``, ``modo``,
      ``es_agente_vivo``, ``grupos``, ``seguimientos``,
      ``log_eventos`` con tope de tamaño correcto, ``timeouts``
      y ``almacen``) con valores razonables.
    - ``test_acepta_grupos_y_timeouts_iniciales``: cuando se
      pasan ``grupos`` y ``timeouts``, el constructor los copia
      para evitar acoplamientos si el código que los proporciona
      modifica después las estructuras originales.
    - ``test_cumple_el_protocolo_runtime``:
      ``isinstance(agente, AgenteSupervisorPanel)`` devuelve
      ``True`` gracias a la marca ``runtime_checkable`` del
      protocolo. Cualquier omisión futura de un atributo o
      método del contrato fallaría aquí, antes de llegar a los
      manejadores en producción.
    """

    def test_atributos_basicos_inicializados(self):
        almacen_falso = object()
        agente = AgenteConsulta(almacen=almacen_falso)
        assert agente.jid == JID_FANTASMA_CONSULTA
        assert agente.modo == MODO_CONSULTA
        assert agente.es_agente_vivo is False
        assert agente.grupos == []
        assert agente.seguimientos == {}
        assert isinstance(agente.log_eventos, deque)
        assert agente.log_eventos.maxlen == LIMITE_LOG_CONSULTA
        assert agente.timeouts == {}
        assert agente.almacen is almacen_falso

    def test_acepta_grupos_y_timeouts_iniciales(self):
        grupos = [{"id": "fenix", "nombre": "Fénix"}]
        timeouts = {"agree_segundos": 5}
        agente = AgenteConsulta(
            almacen=None, grupos=grupos, timeouts=timeouts,
        )
        # Se copian para evitar acoplamientos si el caller muta luego
        # la lista o el dict originales.
        assert agente.grupos == grupos
        assert agente.grupos is not grupos
        assert agente.timeouts == timeouts
        assert agente.timeouts is not timeouts

    def test_cumple_el_protocolo_runtime(self):
        # ``AgenteSupervisorPanel`` está marcado como
        # ``runtime_checkable``, así que ``isinstance`` verifica que
        # la implementación tiene los atributos y métodos esperados.
        agente = AgenteConsulta(almacen=None)
        assert isinstance(agente, AgenteSupervisorPanel)


class TestAgenteConsultaMutacionesNoOp:
    """Los métodos de cambio de estado no rompen la sesión.

    En modo consulta el agente solo lee de la base de datos: nadie
    debería intentar modificar su estado. Aun así, los métodos
    ``registrar_seguimiento`` y ``registrar_evento`` están definidos
    como operaciones nulas (no hacen nada) para evitar que un fallo
    accidental detenga la sesión del profesor.

    Escenarios cubiertos:

    - ``test_registrar_seguimiento_no_modifica_estado``: invocar
      el método con un seguimiento simulado no lanza excepciones
      y deja ``agente.seguimientos`` tal y como estaba.
    - ``test_registrar_evento_no_modifica_log``: invocar el método
      con cualquier mensaje no añade nada al registro de eventos.
    """

    def test_registrar_seguimiento_no_modifica_estado(self):
        agente = AgenteConsulta(almacen=None)
        seguimiento_falso = type(
            "SeguimientoSimulado", (), {"id_emergencia": "abc"},
        )()
        # No-op: no lanza, no muta.
        agente.registrar_seguimiento(seguimiento_falso)
        assert agente.seguimientos == {}

    def test_registrar_evento_no_modifica_log(self):
        agente = AgenteConsulta(almacen=None)
        agente.registrar_evento("info", "supervisor", "x")
        assert len(agente.log_eventos) == 0
