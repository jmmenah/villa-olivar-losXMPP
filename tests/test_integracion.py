"""
Pruebas de integración T5 — Segundo especialista activo.

Requieren servidor XMPP en ejecución y pytest-asyncio.

Autor(es): Juan Manuel Mena Hernández (jmmh0005@red.ujaen.es)
Grupo: LosXMPP
"""

import asyncio
from pathlib import Path
from typing import Any, AsyncGenerator, Callable
from uuid import uuid4

import pytest
import pytest_asyncio
import yaml

from agentes.agente_bomberos import AgenteBomberos
from agentes.agente_centralita import AgenteCentralita
from agentes.agente_emisorEmergencia import EmisorEmergencia
from agentes.agente_sanitario import AgenteSanitario
from ontologia.ontologia_emergencia import AlertaEmergencia, Ubicacion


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
