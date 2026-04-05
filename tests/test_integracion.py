"""
Pruebas de integración T5 y T6.

Requieren servidor XMPP en ejecución y pytest-asyncio.

Autor(es): Juan Manuel Mena Hernández (jmmh0005@red.ujaen.es)
Grupo: LosXMPP
"""

import asyncio
import json
from pathlib import Path
from typing import Any, AsyncGenerator, Callable
from uuid import uuid4

import pytest
import pytest_asyncio
import yaml
from spade.agent import Agent
from spade.behaviour import CyclicBehaviour, OneShotBehaviour
from spade.message import Message

from agentes.agente_bomberos import AgenteBomberos
from agentes.agente_centralita import AgenteCentralita
from agentes.agente_emisorEmergencia import EmisorEmergencia
from agentes.agente_policia import AgentePolicia
from agentes.agente_sanitario import AgenteSanitario
from ontologia.ontologia_emergencia import AlertaEmergencia, SolicitudRecurso, Ubicacion
from ontologia.ontology_manager import OntologyManager


def _cargar_configuracion() -> dict[str, Any]:
    ruta = Path(__file__).resolve().parents[1] / "config.yaml"
    with ruta.open("r", encoding="utf-8") as fichero:
        return yaml.safe_load(fichero)


def _construir_jid(usuario: str, servidor: str) -> str:
    return f"{usuario}@{servidor}"


async def _esperar_hasta(
    condicion: Callable[[], bool],
    timeout_segundos: float,
    intervalo_segundos: float = 0.5,
) -> bool:
    inicio = asyncio.get_running_loop().time()
    while asyncio.get_running_loop().time() - inicio <= timeout_segundos:
        if condicion():
            return True
        await asyncio.sleep(intervalo_segundos)
    return condicion()


def _tiene_informe_recibido(estados_agentes: dict[str, str], clave_servicio: str) -> bool:
    for jid, estado in estados_agentes.items():
        if clave_servicio in str(jid) and estado not in {None, "despachado"}:
            return True
    return False


def _estado_servicio(estados_agentes: dict[str, str], clave_servicio: str) -> str | None:
    for jid, estado in estados_agentes.items():
        if clave_servicio in str(jid):
            return estado
    return None


def _performativas_para_emergencia(recibidos: list[Message], id_emergencia: str) -> list[str]:
    performativas: list[str] = []
    for msg in recibidos:
        if id_emergencia in (msg.body or ""):
            performativas.append((msg.metadata.get("performative") or "").lower())
    return performativas


def _respuesta_json_por_performativa(
    recibidos: list[Message],
    id_emergencia: str,
    performativa_objetivo: str,
) -> dict[str, Any] | None:
    objetivo = performativa_objetivo.lower()
    for msg in recibidos:
        if id_emergencia not in (msg.body or ""):
            continue
        performativa = (msg.metadata.get("performative") or "").lower()
        if performativa != objetivo:
            continue
        try:
            return json.loads(msg.body or "{}")
        except json.JSONDecodeError:
            return None
    return None


class AgenteSondaProtocolo(Agent):
    """Agente auxiliar para enviar solicitudes y capturar respuestas FIPA."""

    def __init__(self, jid: str, password: str, verify_security: bool) -> None:
        super().__init__(jid, password, verify_security=verify_security)
        self.gestor_ontologia = OntologyManager("emergencias-villa-olivar")
        self.recibidos: list[Message] = []

    class Escuchar(CyclicBehaviour):
        async def run(self) -> None:
            msg = await self.receive(timeout=1)
            if msg is not None:
                self.agent.recibidos.append(msg)

    class EnviarSolicitud(OneShotBehaviour):
        def __init__(self, destino: str, solicitud: SolicitudRecurso) -> None:
            super().__init__()
            self.destino = destino
            self.solicitud = solicitud

        async def run(self) -> None:
            msg = Message(to=self.destino)
            msg.set_metadata("performative", "request")
            self.agent.gestor_ontologia.fill_content(msg, self.solicitud)
            await self.send(msg)

    async def setup(self) -> None:
        self.add_behaviour(self.Escuchar())

    async def enviar_solicitud(self, destino: str, solicitud: SolicitudRecurso) -> None:
        self.add_behaviour(self.EnviarSolicitud(destino, solicitud))
        await asyncio.sleep(0.3)


@pytest_asyncio.fixture
async def entorno_t5() -> AsyncGenerator[dict[str, Any], None]:
    config = _cargar_configuracion()
    perfil_activo = config["perfil_xmpp_activo"]
    config_xmpp = config["perfiles_xmpp"][perfil_activo]
    servidor = config_xmpp["servidor"]
    verify_security = config_xmpp.get("verificar_seguridad", False)
    auto_register = config_xmpp.get("registro_automatico", True)

    sufijo = uuid4().hex[:8]
    jid_centralita = _construir_jid(f"it_centralita_{sufijo}", servidor)
    jid_bomberos = _construir_jid(f"it_bomberos_{sufijo}", servidor)
    jid_sanitario = _construir_jid(f"it_sanitario_{sufijo}", servidor)

    centralita = AgenteCentralita(
        jid_centralita,
        "pass",
        verify_security=verify_security,
        auto_register=auto_register,
        web_habilitada=False,
    )
    bomberos = AgenteBomberos(
        jid_bomberos,
        "pass",
        verify_security=verify_security,
        auto_register=auto_register,
    )
    sanitario = AgenteSanitario(
        jid_sanitario,
        "pass",
        verify_security=verify_security,
        auto_register=auto_register,
    )

    agentes = [centralita, bomberos, sanitario]
    emisor: EmisorEmergencia | None = None

    async def _inyectar_alerta() -> None:
        nonlocal emisor
        alerta = AlertaEmergencia(
            id_emergencia=f"EMG-IT-{sufijo}",
            tipo_emergencia="incendio",
            prioridad="alta",
            ubicacion=Ubicacion(direccion="Zona de prueba", coordenadas={"x": 37.7, "y": -3.7}),
            descripcion="Prueba de integración T5",
        )
        jid_emisor = _construir_jid(f"it_emisor_{sufijo}", servidor)
        emisor = EmisorEmergencia(jid_emisor, "pass", centralita.jid, alerta)
        await emisor.start(auto_register=auto_register)

    try:
        for agente in agentes:
            await agente.start(auto_register=auto_register)

        # Bootstrap local del descubrimiento para evitar dependencia de MUC en la prueba.
        directorio = {
            "centralita": str(centralita.jid),
            "bomberos": str(bomberos.jid),
            "sanitario": str(sanitario.jid),
        }
        for agente in agentes:
            agente.descubridor.directorio_local.update(directorio)

        await asyncio.sleep(1.0)

    except Exception as error:
        for agente in reversed(agentes):
            if agente.is_alive():
                await agente.stop()
        pytest.skip(f"No se pudo preparar entorno XMPP para T5: {error}")

    datos = {
        "centralita": centralita,
        "bomberos": bomberos,
        "sanitario": sanitario,
        "inyectar_alerta": _inyectar_alerta,
    }

    yield datos

    if emisor and emisor.is_alive():
        await emisor.stop()
    for agente in reversed(agentes):
        if agente.is_alive():
            await agente.stop()


@pytest_asyncio.fixture
async def entorno_t6() -> AsyncGenerator[dict[str, Any], None]:
    config = _cargar_configuracion()
    perfil_activo = config["perfil_xmpp_activo"]
    config_xmpp = config["perfiles_xmpp"][perfil_activo]
    servidor = config_xmpp["servidor"]
    verify_security = config_xmpp.get("verificar_seguridad", False)
    auto_register = config_xmpp.get("registro_automatico", True)

    sufijo = uuid4().hex[:8]
    jid_centralita = _construir_jid(f"it_centralita_{sufijo}", servidor)
    jid_bomberos = _construir_jid(f"it_bomberos_{sufijo}", servidor)
    jid_sanitario = _construir_jid(f"it_sanitario_{sufijo}", servidor)
    jid_policia = _construir_jid(f"it_policia_{sufijo}", servidor)

    centralita = AgenteCentralita(
        jid_centralita,
        "pass",
        verify_security=verify_security,
        auto_register=auto_register,
        web_habilitada=False,
    )
    bomberos = AgenteBomberos(
        jid_bomberos,
        "pass",
        verify_security=verify_security,
        auto_register=auto_register,
    )
    sanitario = AgenteSanitario(
        jid_sanitario,
        "pass",
        verify_security=verify_security,
        auto_register=auto_register,
    )
    policia = AgentePolicia(
        jid_policia,
        "pass",
        verify_security=verify_security,
        auto_register=auto_register,
    )

    agentes = [centralita, bomberos, sanitario, policia]
    emisores: list[EmisorEmergencia] = []

    async def _inyectar_alerta() -> str:
        id_emergencia = f"EMG-T6-{uuid4().hex[:6]}"
        alerta = AlertaEmergencia(
            id_emergencia=id_emergencia,
            tipo_emergencia="incendio",
            prioridad="alta",
            ubicacion=Ubicacion(direccion="Zona de prueba T6", coordenadas={"x": 37.7, "y": -3.7}),
            descripcion="Prueba de integración T6",
        )
        jid_emisor = _construir_jid(f"it_emisor_{uuid4().hex[:6]}", servidor)
        emisor = EmisorEmergencia(jid_emisor, "pass", centralita.jid, alerta)
        await emisor.start(auto_register=auto_register)
        emisores.append(emisor)
        return id_emergencia

    try:
        for agente in agentes:
            await agente.start(auto_register=auto_register)

        directorio = {
            "centralita": str(centralita.jid),
            "bomberos": str(bomberos.jid),
            "sanitario": str(sanitario.jid),
            "policia": str(policia.jid),
        }
        for agente in agentes:
            agente.descubridor.directorio_local.update(directorio)

        await asyncio.sleep(1.0)

    except Exception as error:
        for agente in reversed(agentes):
            if agente.is_alive():
                await agente.stop()
        pytest.skip(f"No se pudo preparar entorno XMPP para T6: {error}")

    yield {
        "centralita": centralita,
        "bomberos": bomberos,
        "sanitario": sanitario,
        "policia": policia,
        "inyectar_alerta": _inyectar_alerta,
    }

    for emisor in emisores:
        if emisor.is_alive():
            await emisor.stop()
    for agente in reversed(agentes):
        if agente.is_alive():
            await agente.stop()


@pytest_asyncio.fixture
async def entorno_protocolo_policia() -> AsyncGenerator[dict[str, Any], None]:
    config = _cargar_configuracion()
    perfil_activo = config["perfil_xmpp_activo"]
    config_xmpp = config["perfiles_xmpp"][perfil_activo]
    servidor = config_xmpp["servidor"]
    verify_security = config_xmpp.get("verificar_seguridad", False)
    auto_register = config_xmpp.get("registro_automatico", True)

    sufijo = uuid4().hex[:8]
    jid_policia = _construir_jid(f"it_policia_proto_{sufijo}", servidor)
    jid_sonda = _construir_jid(f"it_centralita_sonda_{sufijo}", servidor)

    policia = AgentePolicia(
        jid_policia,
        "pass",
        verify_security=verify_security,
        auto_register=auto_register,
    )
    sonda = AgenteSondaProtocolo(jid_sonda, "pass", verify_security=verify_security)

    try:
        await policia.start(auto_register=auto_register)
        await sonda.start(auto_register=auto_register)

        policia.descubridor.directorio_local.update(
            {
                "policia": str(policia.jid),
                "centralita": str(sonda.jid),
            }
        )

        await asyncio.sleep(1.0)

    except Exception as error:
        if sonda.is_alive():
            await sonda.stop()
        if policia.is_alive():
            await policia.stop()
        pytest.skip(f"No se pudo preparar entorno de protocolo FIPA: {error}")

    yield {"policia": policia, "sonda": sonda}

    if sonda.is_alive():
        await sonda.stop()
    if policia.is_alive():
        await policia.stop()


@pytest.mark.asyncio
async def test_centralita_despacha_a_dos_especialistas(entorno_t5: dict[str, Any]) -> None:
    centralita = entorno_t5["centralita"]
    bomberos = entorno_t5["bomberos"]
    sanitario = entorno_t5["sanitario"]
    inyectar_alerta = entorno_t5["inyectar_alerta"]

    await inyectar_alerta()

    despachado = await _esperar_hasta(
        lambda: len(centralita.destinatarios_emergencia) >= 2,
        timeout_segundos=25,
    )
    assert despachado, "La centralita no llegó a despachar a dos especialistas"

    destinatarios = set(centralita.destinatarios_emergencia)
    assert str(bomberos.jid) in destinatarios
    assert str(sanitario.jid) in destinatarios

    informes_recibidos = await _esperar_hasta(
        lambda: _tiene_informe_recibido(centralita.estados_agentes, "bomberos")
        and _tiene_informe_recibido(centralita.estados_agentes, "sanitario"),
        timeout_segundos=35,
    )
    assert informes_recibidos, "No se recibieron informes válidos de ambos especialistas"


@pytest.mark.asyncio
async def test_segundo_especialista_responde(entorno_t5: dict[str, Any]) -> None:
    centralita = entorno_t5["centralita"]
    sanitario = entorno_t5["sanitario"]
    inyectar_alerta = entorno_t5["inyectar_alerta"]

    await inyectar_alerta()

    recibio_alerta = await _esperar_hasta(
        lambda: sanitario.hayAlerta,
        timeout_segundos=25,
    )
    assert recibio_alerta, "El segundo especialista no recibió la alerta"

    respondio = await _esperar_hasta(
        lambda: _tiene_informe_recibido(centralita.estados_agentes, "sanitario"),
        timeout_segundos=35,
    )
    assert respondio, "El segundo especialista no envió informe de actuación"

    estado_sanitario = _estado_servicio(centralita.estados_agentes, "sanitario")
    assert estado_sanitario in {
        "recibido",
        "en_camino",
        "en_escena",
        "actuando",
        "finalizado",
        "requiere_apoyo",
    }


@pytest.mark.asyncio
async def test_flujo_request_agree_inform(entorno_protocolo_policia: dict[str, Any]) -> None:
    policia = entorno_protocolo_policia["policia"]
    sonda = entorno_protocolo_policia["sonda"]

    id_emergencia = f"EMG-T6-AGREE-{uuid4().hex[:6]}"
    solicitud = SolicitudRecurso(
        id_emergencia=id_emergencia,
        solicitante=str(sonda.jid),
        destinatario=str(policia.jid),
        accion_solicitada="establecer_perimetro",
        parametros={"radio_m": 200},
        urgencia="urgente",
    )

    await sonda.enviar_solicitud(str(policia.jid), solicitud)

    secuencia_disponible = await _esperar_hasta(
        lambda: len(_performativas_para_emergencia(sonda.recibidos, id_emergencia)) >= 2,
        timeout_segundos=20,
    )
    assert secuencia_disponible, "No se recibió la secuencia esperada de respuestas FIPA"

    performativas = _performativas_para_emergencia(sonda.recibidos, id_emergencia)
    assert "agree" in performativas
    assert "inform-done" in performativas
    assert performativas.index("agree") < performativas.index("inform-done")


@pytest.mark.asyncio
async def test_flujo_request_refuse(entorno_protocolo_policia: dict[str, Any]) -> None:
    policia = entorno_protocolo_policia["policia"]
    sonda = entorno_protocolo_policia["sonda"]

    id_primera = f"EMG-T6-REF-A-{uuid4().hex[:6]}"
    solicitud_primera = SolicitudRecurso(
        id_emergencia=id_primera,
        solicitante=str(sonda.jid),
        destinatario=str(policia.jid),
        accion_solicitada="establecer_perimetro",
        parametros={"radio_m": 150},
        urgencia="urgente",
    )
    await sonda.enviar_solicitud(str(policia.jid), solicitud_primera)

    primera_finalizada = await _esperar_hasta(
        lambda: "inform-done" in _performativas_para_emergencia(sonda.recibidos, id_primera),
        timeout_segundos=20,
    )
    assert primera_finalizada, "La primera solicitud no finalizó como inform-done"

    id_segunda = f"EMG-T6-REF-B-{uuid4().hex[:6]}"
    solicitud_segunda = SolicitudRecurso(
        id_emergencia=id_segunda,
        solicitante=str(sonda.jid),
        destinatario=str(policia.jid),
        accion_solicitada="establecer_perimetro",
        parametros={"radio_m": 150},
        urgencia="urgente",
    )
    await sonda.enviar_solicitud(str(policia.jid), solicitud_segunda)

    refuse_recibido = await _esperar_hasta(
        lambda: "refuse" in _performativas_para_emergencia(sonda.recibidos, id_segunda),
        timeout_segundos=20,
    )
    assert refuse_recibido, "No se recibió la respuesta refuse ante una acción no ejecutable"

    cuerpo_refuse = _respuesta_json_por_performativa(sonda.recibidos, id_segunda, "refuse")
    assert cuerpo_refuse is not None
    assert cuerpo_refuse.get("motivo")


@pytest.mark.asyncio
async def test_conversation_id_consistente(entorno_t6: dict[str, Any]) -> None:
    centralita = entorno_t6["centralita"]
    inyectar_alerta = entorno_t6["inyectar_alerta"]

    id_emergencia = await inyectar_alerta()

    actividad = await _esperar_hasta(
        lambda: len(centralita.destinatarios_emergencia) >= 3 and len(centralita.estados_agentes) >= 2,
        timeout_segundos=35,
    )
    assert actividad, "No hubo actividad suficiente para validar conversation-id"

    mensajes_relacionados = [
        msg
        for _, msg, _ in centralita.traces.all(limit=500)
        if id_emergencia in (msg.body or "")
    ]
    assert len(mensajes_relacionados) >= 3

    conversation_ids = {msg.metadata.get("conversation-id") for msg in mensajes_relacionados}
    assert None not in conversation_ids
    assert conversation_ids == {id_emergencia}


@pytest.mark.asyncio
async def test_tercer_especialista_activo(entorno_t6: dict[str, Any]) -> None:
    centralita = entorno_t6["centralita"]
    policia = entorno_t6["policia"]
    inyectar_alerta = entorno_t6["inyectar_alerta"]

    await inyectar_alerta()

    despachado_a_policia = await _esperar_hasta(
        lambda: str(policia.jid) in set(centralita.destinatarios_emergencia),
        timeout_segundos=25,
    )
    assert despachado_a_policia, "La centralita no despachó al tercer especialista"

    policia_recibio_alerta = await _esperar_hasta(
        lambda: policia.hayAlerta,
        timeout_segundos=25,
    )
    assert policia_recibio_alerta, "El tercer especialista no recibió la alerta"

    policia_respondio = await _esperar_hasta(
        lambda: _tiene_informe_recibido(centralita.estados_agentes, "policia"),
        timeout_segundos=35,
    )
    assert policia_respondio, "El tercer especialista no respondió con su protocolo"
