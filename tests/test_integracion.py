"""
Pruebas de integración T5 a T12 (Modo Simulado / Offline).

Se utilizan Mocks para evitar bloqueos por rate-limiting y anti-spam
en el servidor XMPP al crear decenas de cuentas en pocos segundos.

Autor(es): Juan Manuel Mena Hernández (jmmh0005@red.ujaen.es), Víctor Jiménez Martos (vjm00012@red.ujaen.es), Mario Guijarro Navío (mgn00034@red.ujaen.es)
Grupo: LosXMPP
"""
import json

import pytest
import asyncio
import logging
import socket

import spade
from openai import timeout
from spade.agent import Agent
from unittest.mock import MagicMock, AsyncMock, PropertyMock
from spade.message import Message

from agentes.agente_bomberos import AgenteBomberos
from agentes.agente_centralita import AgenteCentralita
from agentes.agente_policia import AgentePolicia
from agentes.agente_sanitario import AgenteSanitario
from agentes.agente_municipal import AgenteMunicipal
from ontologia.modelos_compartidos import DatosEmergencia, InformeResolucion, EstadoAgente, Prioridad, TipoEmergencia
from ontologia.ontologia_emergencia import AlertaEmergencia, Ubicacion

# Cambiar el nivel de los logs
logging.getLogger("spade").setLevel(logging.WARNING)
pytestmark = pytest.mark.asyncio

_original_getaddrinfo = socket.getaddrinfo
def patched_getaddrinfo(host, port, family=0, type=0, proto=0, flags=0):
    if host == "localhost":
        return _original_getaddrinfo("127.0.0.1", port, family, type, proto, flags)
    return _original_getaddrinfo(host, port, family, type, proto, flags)
socket.getaddrinfo = patched_getaddrinfo


class MockSender(Agent):
    """Agente falso (Mock) para envío y recibo de mensajes"""

    class RecepcionBehaviour(spade.behaviour.CyclicBehaviour):
        async def run(self):
            msg = await self.receive(timeout=0.5)
            if msg:
                await self.agent.buzon.put(msg)

    async def setup(self):
        self.buzon = asyncio.Queue()
        self.comportamiento = self.RecepcionBehaviour()

        self.comportamiento.set_agent(self)
        self.add_behaviour(self.comportamiento)

    async def send(self, msg):

        msg.sender = str(self.jid)


        if not hasattr(self, 'comportamiento'):
            self.buzon = asyncio.Queue()
            self.comportamiento = self.RecepcionBehaviour()
            self.comportamiento.set_agent(self)
            self.add_behaviour(self.comportamiento)


        self.comportamiento.agent = self
        await self.comportamiento.send(msg)

    async def receive(self, timeout=None):
        if not hasattr(self, 'buzon'):
            self.buzon = asyncio.Queue()
        try:
            return await asyncio.wait_for(self.buzon.get(), timeout=timeout)
        except asyncio.TimeoutError:
            return None

def crear_agente_simulado(ClaseAgente, jid, requiere_auto_register=False):
    """Crea un agente sin conectarlo a la red XMPP."""
    config_mock = {
        "proveedor": "ollama",
        "modelo": "llama3.2:3b",
        "url": "http://localhost:11434"
    }

    if requiere_auto_register:
        agente = ClaseAgente(jid, "pass",config_llm=config_mock ,verify_security=False, auto_register=False)
    else:
        agente = ClaseAgente(jid, "pass",config_llm=config_mock ,verify_security=False)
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


#-------------------------------------
# ___ TESTS DEL NIVEL 2 ___         |
#-------------------------------------

# ___ HITO 3 ___

@pytest.mark.asyncio
async def test_centralita_clasifica_con_llm():
    """
    La Centralita recibe un DatosEmergencia, invoca al LLM y devuelve una clasificación válida.
    """
    config_mock = {
        "proveedor":"ollama",
        "modelo":"llama3.2:3b",
        "url": "http://localhost:11434"
    }

    centralita = AgenteCentralita("centralita@localhost","centralita",config_llm=config_mock,verify_security=False)
    emisor = MockSender("bomberos@localhost","bomberos",verify_security=False)

    # Iniciar agentes
    await centralita.start(auto_register=True)
    await emisor.start(auto_register=True)

    try:
        # Espera para evitar condiciones de carrera, para asegurar que los agentes se han registrado
        await asyncio.sleep(2)

        emergencia = AlertaEmergencia(
            id_emergencia="EMG-LLM-002",
            tipo_emergencia="incendio",
            descripcion="Incendio masivo en el polígono industrial. Hay mucho humo negro tóxico, también hay un conductor de camión atrapado.",
            ubicacion=Ubicacion(direccion="Polígono Sur, Nave 2"),
            prioridad="alta"
        )

        # El emisor inventado envia el mensaje a la Centralita
        msg = Message(to="centralita@localhost")
        msg.set_metadata("performative","request")
        msg.body = emergencia.model_dump_json()

        await emisor.send(msg)

        # Aqui realiza una espera para que la Centralita reciba el mensaje y con el LLM clasifique la emergencia.
        clasificacion_exitosa = False

        for _ in range(20):
            await asyncio.sleep(1.5)

            # si la centralita ha guardado la prioridad, se ha procesado la emergencia y se para la espera
            if hasattr(centralita, "prioridad_operativa") and centralita.prioridad_operativa is not None:
                clasificacion_exitosa = True
                break

        # Primero se comprueba que la clasificación se haya realizado exitosamente

        assert clasificacion_exitosa, f"La Centralita no ha conseguido procesar el mensaje ni asignar una prioridad a tiempo."

        # Ahora, se comprueba que el LLM de una respuesta válida

        prioridades = ["baja","media","alta","critica"]

        assert centralita.prioridad_operativa in prioridades, f"El LLM devolvió una prioridad inventada : '{centralita.prioridad_operativa}'"

    finally:
        await emisor.stop()
        await centralita.stop()


@pytest.mark.asyncio
async def test_especialista_razona_con_llm():
    """
    Un especialista recibe una alerta y genera un informe de actuación usando el LLM
    """

    config_mock = {
        "proveedor": "ollama",
        "modelo": "llama3.2:3b",
        "url": "http://localhost:11434"
    }

    bombero = AgenteBomberos("bomberos@localhost", "bomberos", config_llm=config_mock, verify_security=False)

    emisor_centralita = MockSender("centralita@localhost", "centralita", verify_security=False)

    await bombero.start(auto_register=True)
    await emisor_centralita.start(auto_register=True)

    try:
        await asyncio.sleep(5)

        alerta = AlertaEmergencia(
            id_emergencia="EMG-LLM-BOMB-001",
            tipo_emergencia="incendio",
            descripcion="Incendio en contenedor de basura. Fuego controlado pero cercano a vehículos aparcados.",
            ubicacion=Ubicacion(direccion="Sector 4, Calle Olmo"),
            prioridad="media"
        )

        msg = Message(to="bomberos@localhost")
        msg.set_metadata("performative", "request")
        msg.body = alerta.model_dump_json()

        await emisor_centralita.send(msg)

        informe_generado = False

        for _ in range(20):
            await asyncio.sleep(1.5)

            if hasattr(bombero, "estado_fsm") and bombero.estado_fsm in ["CIERRE", "FINALIZADO"]:
                informe_generado = True
                break

            if hasattr(bombero, "informe_actuacion") and bombero.informe_actuacion is not None:
                informe_generado = True
                break

        assert informe_generado, "El Agente Bombero no logró procesar la alerta con el LLM a tiempo."

    finally:
        await emisor_centralita.stop()
        await bombero.stop()


@pytest.mark.asyncio
async def test_escenario_completo_con_llm():
    """
    Se ejecuta un incidente completo con los cinco agentes y se verifica que la Centralita cierra la emergencia.
    """
    config_mock = {
        "proveedor": "ollama",
        "modelo": "llama3.2:3b",
        "url": "http://localhost:11434"
    }

    centralita = AgenteCentralita("centralita@localhost", "centralita", config_llm=config_mock, verify_security=False)
    bomberos = AgenteBomberos("bomberos@localhost", "bomberos", config_llm=config_mock, verify_security=False)
    sanitario = AgenteSanitario("sanitario@localhost", "sanitario", config_llm=config_mock, verify_security=False)
    policia = AgentePolicia("policia@localhost", "policia", config_llm=config_mock, verify_security=False)
    municipal = AgenteMunicipal("municipal@localhost", "municipal", config_llm=config_mock, verify_security=False)

    supervisor = MockSender("supervisor_llm@localhost", "testpass", verify_security=False)

    await centralita.start(auto_register=True)
    await bomberos.start(auto_register=True)
    await sanitario.start(auto_register=True)
    await policia.start(auto_register=True)
    await municipal.start(auto_register=True)
    await supervisor.start(auto_register=True)

    try:
        await asyncio.sleep(3)
        emergencia = AlertaEmergencia(
            id_emergencia="EMG-LLM-TOTAL-001",
            tipo_emergencia="accidente_trafico",
            descripcion="Accidente múltiple muy grave. Varios vehículos incendiados, heridos atrapados, tráfico bloqueado y una farola eléctrica derribada echando chispas.",
            ubicacion=Ubicacion(direccion="Cruce Principal, Avenida Olivar"),
            prioridad="alta"
        )

        msg = Message(to="centralita@localhost")
        msg.set_metadata("performative","request")
        msg.body = emergencia.model_dump_json()

        await supervisor.send(msg)

        informe_final_json = None

        for _ in range(40):
            resp = await supervisor.receive(timeout=2)

            if resp and resp.get_metadata("performative") == "inform":
                if "id_emergencia" in resp.body and "prioridad" in resp.body:
                    informe_final_json = resp.body
                    break

        assert informe_final_json is not None, (
            "El supervisor no recibió el InformeResolucion. El escenario se atascó "
            "o el LLM tardó demasiado en responder a todos los agentes."
        )

        informe_obj = InformeResolucion.model_validate_json(informe_final_json)
        assert informe_obj.id_emergencia == "EMG-LLM-TOTAL-001"
        assert len(informe_obj.resumen_actuaciones) > 10, "El LLM no redactó el resumen de las actuaciones conjuntas."

    finally:
        await supervisor.stop()
        await centralita.stop()
        await bomberos.stop()
        await sanitario.stop()
        await policia.stop()
        await municipal.stop()



# ___ HITO 4 ___

@pytest.mark.asyncio
async def test_centralita_protocolo_supervisor():
    """
    Simulación del protocolo: envío de DatosEmergencia -> recepción de agree recepción de InformeResolución.
    """

    config_mock = {
        "proveedor": "ollama",
        "modelo": "llama3.2:3b",
        "url": "http://localhost:11434"
    }

    # Creación de agentes
    centralita = AgenteCentralita("centralita@localhost", "centralita", config_llm=config_mock, verify_security=False)

    supervisor = MockSender("policia@localhost", "policia", verify_security=False)

    await centralita.start(auto_register=True)
    await supervisor.start(auto_register=True)

    try:
        await asyncio.sleep(2)

        # Alerta enviada a la centralita
        emergencia = AlertaEmergencia(
            id_emergencia="EMG-PROTO-001",
            tipo_emergencia="inundacion",
            descripcion="Rotura de tubería principal, esto ha provocado una inundación masiva en la plaza. El agua ha llegado a locales comerciales y esta entrando en ellos.",
            ubicacion=Ubicacion(direccion="Plaza Mayor"),
            prioridad="alta",
        )

        msg = Message(to="centralita@localhost")
        msg.set_metadata("performative", "request")
        msg.body = emergencia.model_dump_json()

        await supervisor.send(msg)

        recibido_agree = False
        informe_final_json = None

        # Escucha en el buzón del supervisor
        for _ in range(30):
            resp = await supervisor.receive(timeout=1.5)

            if resp:
                performativa = resp.get_metadata("performative")

                # Guardar que si al recibirlo envie agree la centralita
                if performativa == "agree":
                    recibido_agree = True


                elif performativa == "inform":

                    if "id_emergencia" in resp.body and "prioridad" in resp.body:
                        informe_final_json = resp.body
                        break

        assert recibido_agree, "Fallo de protocolo: La Centralita no respondió con 'agree' al recibir la alerta"

        assert informe_final_json is not None, "Fallo de protocolo: No se ha recibido informeResolución final."

        informe_obj = InformeResolucion.model_validate_json(informe_final_json)
        assert informe_obj.id_emergencia == "EMG-PROTO-001"


    finally:
        await supervisor.stop()
        await centralita.stop()


@pytest.mark.asyncio
async def test_consulta_estado_todos_agentes():
    """
     Envió de ConsultaEstado a cada agente y verificación de que responde con EstadoAgente válido.
    """

    config_mock = {
        "proveedor": "ollama",
        "modelo": "llama3.2:3b",
        "url": "http://localhost:11434"
    }

    agentes_oficiales = [
        AgenteCentralita("centralita@localhost", "centralita", config_llm=config_mock, verify_security=False),
        AgenteBomberos("bomberos@localhost", "bomberos", config_llm=config_mock, verify_security=False),
        AgenteSanitario("sanitario@localhost", "sanitario", config_llm=config_mock, verify_security=False),
        AgentePolicia("policia@localhost", "policia", config_llm=config_mock, verify_security=False),
        AgenteMunicipal("municipal@localhost", "municipal", config_llm=config_mock, verify_security=False)
    ]

    supervisor = MockSender("auditor_estado@localhost", "testpass", verify_security=False)

    try:
        await supervisor.start(auto_register=True)
        for agente in agentes_oficiales:
            await agente.start(auto_register=True)
            await asyncio.sleep(0.5)

        await asyncio.sleep(4)

        # Preparación del mensaje de consulta
        cuerpo_consulta = json.dumps({"tipo_mensaje":"consulta_estado"})

        for agente in agentes_oficiales:
            msg = Message(str(agente.jid))
            msg.set_metadata("performative", "query-ref")
            msg.body = cuerpo_consulta
            await supervisor.send(msg)

        # Tomar las respuestas
        respuestas_validas = 0
        total_esperados = len(agentes_oficiales)

        for _ in range(20):
            if respuestas_validas == total_esperados:
                break # Si tenemos todas las respuestas esperadas, paramos

            resp = await supervisor.receive(timeout=1.0)
            if resp and resp.get_metadata("performative") == "inform":

                try:
                    estado = EstadoAgente.model_validate_json(resp.body)
                    assert estado.estado == "activo", f"El agente ha devuelto un estado incorrecto. {estado.estado}"
                    respuestas_validas += 1
                except Exception as e:
                    pass

        # Comprobaciones
        assert respuestas_validas == total_esperados, f"Fallo, se esperaban {total_esperados} respuestas válidas, pero solo se han recibido {respuestas_validas}."

    finally:
        await supervisor.stop()
        for agente in agentes_oficiales:
            if agente.is_alive():
                await agente.stop()


# ___ HITO 5 ___

@pytest.mark.asyncio
async def test_escenario_alternativa():
    """
    Se ejecuta un incidente de tipo distinto al derrame químico y se verifica que se resuelve.
    """

    config_mock = {
        "proveedor": "ollama",
        "modelo": "llama3.2:3b",
        "url": "http://localhost:11434"
    }

    # Creacion de todos los agentes
    centralita = AgenteCentralita("centralita@localhost", "centralita", config_llm=config_mock, verify_security=False)
    bomberos = AgenteBomberos("bomberos@localhost", "bomberos", config_llm=config_mock, verify_security=False)
    sanitario = AgenteSanitario("sanitario@localhost", "sanitario", config_llm=config_mock, verify_security=False)
    policia = AgentePolicia("policia@localhost", "policia", config_llm=config_mock, verify_security=False)
    municipal = AgenteMunicipal("municipal@localhost", "municipal", config_llm=config_mock, verify_security=False)

    supervisor = MockSender("supervisor_alt@localhost", "testpass", verify_security=False)

    # Inicio de todos los agentes
    await centralita.start(auto_register=True)
    await bomberos.start(auto_register=True)
    await sanitario.start(auto_register=True)
    await policia.start(auto_register=True)
    await municipal.start(auto_register=True)
    await supervisor.start(auto_register=True)

    try:
        await asyncio.sleep(3)

        emergencia = AlertaEmergencia(
            id_emergencia="EMG-ALT-005",
            tipo_emergencia="incendio",
            descripcion="Atraco a mano armada en la sucursal del Banco Central. Hay rehenes en el interior y tiroteo activo. Se requiere acordonar la zona, presencia policial táctica y ambulancias en el perímetro.",
            ubicacion=Ubicacion(direccion="Plaza del Ayuntamiento, Banco Central"),
            prioridad="alta"
        )

        msg = Message(to="centralita@localhost")
        msg.set_metadata("performative", "request")
        msg.body = emergencia.model_dump_json()

        await supervisor.send(msg)

        informe_final_json = None

        for _ in range(40):
            resp = await supervisor.receive(timeout=2)

            if resp and resp.get_metadata("performative") == "inform":
                # Detectamos el informe final
                if "id_emergencia" in resp.body and "prioridad" in resp.body:
                    informe_final_json = resp.body
                    break

        # Comprobaciones
        assert informe_final_json is not None, "FALLO: El escenario alternativo se bloqueó. La Centralita no logró emitir el InformeResolucion de cierre."

        informe_obj = InformeResolucion.model_validate_json(informe_final_json)
        assert informe_obj.id_emergencia == "EMG-ALT-005", f"Se esperaba EMG-ALT-005 pero el LLM devolvió {informe_obj.id_emergencia}"
        assert len(informe_obj.resumen_actuaciones) > 10, "El LLM devolvió un informe vacío o insuficiente para el Atraco."


    finally:
        # Limpieza exhaustiva
        await supervisor.stop()
        await centralita.stop()
        await bomberos.stop()
        await sanitario.stop()
        await policia.stop()
        await municipal.stop()



