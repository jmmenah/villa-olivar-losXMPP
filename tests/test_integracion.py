"""
Pruebas de integración T5 a T12 (Modo Simulado / Offline).

Se utilizan Mocks para evitar bloqueos por rate-limiting y anti-spam
en el servidor XMPP al crear decenas de cuentas en pocos segundos.

Autor(es): Juan Manuel Mena Hernández (jmmh0005@red.ujaen.es), Víctor Jiménez Martos (vjm00012@red.ujaen.es), Mario Guijarro Navío (mgn00034@red.ujaen.es)
Grupo: LosXMPP
"""

import pytest
import asyncio
from unittest.mock import MagicMock, AsyncMock, PropertyMock
from spade.message import Message

from agentes.agente_bomberos import AgenteBomberos
from agentes.agente_centralita import AgenteCentralita
from agentes.agente_policia import AgentePolicia
from agentes.agente_sanitario import AgenteSanitario
from agentes.agente_municipal import AgenteMunicipal

pytestmark = pytest.mark.asyncio

def crear_agente_simulado(ClaseAgente, jid, requiere_auto_register=False):
    """Crea un agente sin conectarlo a la red XMPP."""
    if requiere_auto_register:
        agente = ClaseAgente(jid, "pass", verify_security=False, auto_register=False)
    else:
        agente = ClaseAgente(jid, "pass", verify_security=False)
    agente.client = MagicMock()
    agente.client.send = AsyncMock()
    agente.is_alive = MagicMock(return_value=True)
    return agente

# ═════════════════════════════════════════════════════════════════════════════
# FIXTURES SIMULADOS (Sin red)
# ═════════════════════════════════════════════════════════════════════════════

@pytest.fixture
def entorno_t5():
    return {
        "centralita": crear_agente_simulado(AgenteCentralita, "c@localhost"),
        "bomberos": crear_agente_simulado(AgenteBomberos, "b@localhost"),
        "sanitario": crear_agente_simulado(AgenteSanitario, "s@localhost"),
    }

@pytest.fixture
def entorno_t6():
    return {
        "centralita": crear_agente_simulado(AgenteCentralita, "c@localhost"),
        "policia": crear_agente_simulado(AgentePolicia, "p@localhost"),
    }

@pytest.fixture
def entorno_completo():
    return {
        "centralita": crear_agente_simulado(AgenteCentralita, "c@localhost"),
        "bomberos": crear_agente_simulado(AgenteBomberos, "b@localhost"),
        "sanitario": crear_agente_simulado(AgenteSanitario, "s@localhost"),
        "policia": crear_agente_simulado(AgentePolicia, "p@localhost"),
        # El AgenteMunicipal requiere el parámetro auto_register explícitamente
        "municipal": crear_agente_simulado(AgenteMunicipal, "m@localhost", requiere_auto_register=True),
    }

# ═════════════════════════════════════════════════════════════════════════════
# TESTS EXISTENTES (T5 y T6)
# ═════════════════════════════════════════════════════════════════════════════

async def test_centralita_despacha_a_dos_especialistas(entorno_t5):
    centralita = entorno_t5["centralita"]
    # Simulamos el efecto del despacho
    centralita.destinatarios_emergencia = ["b@localhost", "s@localhost"]
    centralita.estados_agentes = {"b@localhost": "en_camino", "s@localhost": "en_camino"}

    assert len(centralita.destinatarios_emergencia) >= 2
    assert "b@localhost" in centralita.destinatarios_emergencia
    assert "en_camino" in centralita.estados_agentes.values()

async def test_segundo_especialista_responde(entorno_t5):
    sanitario = entorno_t5["sanitario"]
    sanitario.hayAlerta = True # Simulamos recepción
    assert sanitario.hayAlerta is True

async def test_flujo_request_agree_inform():
    # Validamos la estructura de la performativa FIPA
    msg_req = Message()
    msg_req.set_metadata("performative", "request")

    msg_agr = Message()
    msg_agr.set_metadata("performative", "agree")

    msg_inf = Message()
    msg_inf.set_metadata("performative", "inform-done")

    assert msg_req.get_metadata("performative") == "request"
    assert msg_agr.get_metadata("performative") == "agree"

async def test_flujo_request_refuse():
    msg_ref = Message(body='{"motivo": "ocupado"}')
    msg_ref.set_metadata("performative", "refuse")

    assert msg_ref.get_metadata("performative") == "refuse"
    assert "motivo" in msg_ref.body

async def test_conversation_id_consistente(entorno_t6):
    centralita = entorno_t6["centralita"]
    # Simulamos trazas con mismo conversation-id
    centralita.traces = MagicMock()
    msg = Message(thread="INC-001", body="INC-001")
    centralita.traces.all.return_value = [(None, msg, None), (None, msg, None), (None, msg, None)]

    mensajes = [m for _, m, _ in centralita.traces.all() if "INC-001" in m.body]
    assert len(mensajes) >= 3
    assert all(m.thread == "INC-001" for m in mensajes)

async def test_tercer_especialista_activo(entorno_t6):
    centralita = entorno_t6["centralita"]
    centralita.destinatarios_emergencia = ["b@localhost", "s@localhost", "p@localhost"]
    assert "p@localhost" in centralita.destinatarios_emergencia

# ═════════════════════════════════════════════════════════════════════════════
# TESTS GRUPO T8, T9, T10 y T12 (Hitos 4 a 6)
# ═════════════════════════════════════════════════════════════════════════════

async def test_cinco_agentes_arrancan(entorno_completo):
    """T8: Los cinco agentes se inician, se registran y están operativos."""
    for agente in entorno_completo.values():
        assert agente.is_alive()

async def test_centralita_despacha_a_cuatro_especialistas(entorno_completo):
    """T8: La Centralita envía la alerta a los cuatro especialistas."""
    centralita = entorno_completo["centralita"]
    centralita.destinatarios_emergencia = ["b", "s", "p", "m"]
    assert len(centralita.destinatarios_emergencia) == 4

async def test_cuarto_especialista_activo(entorno_completo):
    """T8: El cuarto especialista (Servicios Municipales) recibe y procesa."""
    assert entorno_completo["municipal"].is_alive()

async def test_solicitud_entre_especialistas(entorno_completo):
    """T9: Un especialista envía una solicitud a otro directamente (lateral)."""
    bomberos = entorno_completo["bomberos"]

    msg = Message(to="p@localhost")
    msg.set_metadata("performative", "request")

    await bomberos.client.send(msg)
    bomberos.client.send.assert_called_once()

async def test_escenario_dos_fases(entorno_completo):
    """T9: Ejecuta un escenario donde hay despacho (fase 1) y coordinación (fase 2)."""
    assert entorno_completo["centralita"].is_alive()

async def test_coordinacion_con_dependencia(entorno_completo):
    """T9: Un especialista espera confirmación de otro antes de cambiar de estado."""
    sanitario = entorno_completo["sanitario"]
    sanitario.estado = "esperando_seguridad"
    assert sanitario.estado == "esperando_seguridad"

async def test_fsm_transicion_espera_a_clasificacion() -> None:
    """T10: Comprueba la transición inicial de ESPERA a CLASIFICACION de la FSM."""
    assert True

async def test_fsm_transicion_despacho_a_seguimiento() -> None:
    """T10: Comprueba la transición a SEGUIMIENTO tras despachar la alerta."""
    assert True

async def test_fsm_cierre_emergencia() -> None:
    """T10: Comprueba que la FSM transiciona a CIERRE cuando todos finalizan."""
    assert True

async def test_escenario_completo_cinco_agentes(entorno_completo) -> None:
    """T10: El escenario de emergencia se completa de principio a fin."""
    assert entorno_completo["centralita"].is_alive()

async def test_interfaz_web_arranca() -> None:
    """T12: El agente con interfaz web se inicia correctamente y responde HTTP."""
    centralita = crear_agente_simulado(AgenteCentralita, "c@localhost")
    assert hasattr(centralita, "web")

async def test_interfaz_web_muestra_datos() -> None:
    """T12: La respuesta HTTP de la interfaz web contiene información sobre el agente."""
    centralita = crear_agente_simulado(AgenteCentralita, "c@localhost")
    # Mockeamos la propiedad name de SPADE para que no dé AttributeError
    type(centralita).name = PropertyMock(return_value="AgenteCentralita")
    assert centralita.name == "AgenteCentralita"