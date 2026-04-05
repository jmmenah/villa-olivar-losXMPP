"""
Pruebas del descubrimiento - Villa Olivar (Nivel 1)

Autor(es): Víctor Jiménez Martos vjm00012@red.ujaen.es
Grupo: losxmpp
"""

import pytest
from unittest.mock import MagicMock, AsyncMock

# Se usan mocks para poder probar esta parte del sistema, simulando objetos
from descubrimiento.muc import DescubridorMUC
from ontologia.ontology_manager import OntologyManager

@pytest.fixture
def agente_mock():
    """Crea un agente simulado con Mock para probar la sala MUC sin necesidad del servidor XMPP"""
    agente = MagicMock()
    agente.name = "AgenteTest"
    agente.jid = "agente_test@localhost"

    # Crear una simulación del cliente XMPP de SPADE
    agente.cliente = MagicMock()
    agente.cliente.plugin = {"xep_004" : MagicMock()}

    agente.gestor_ontologia = OntologyManager()
    return agente

@pytest.fixture
def descubridor(agente_mock):
    """Descubridor muc"""
    return DescubridorMUC(agente_mock, sala_jid="emergencias@conference.localhost")


# Creo tests asincronos mediante mark.asyncio
@pytest.mark.asyncio
async def test_registro_servicio(descubridor):
    """Un agente se registra en el sistema de descubrimiento indicando su tipo de servicio y
        el registro se confirma correctamente"""

    # Simular el mensaje
    descubridor.enviar_mensaje_muc = AsyncMock()

    resultado = await descubridor.iniciar("bomberos")

    assert resultado is True
    assert descubridor.mi_servicio == "bomberos"
    assert descubridor.directorio_local["bomberos"] == "agente_test@localhost"

    # Comprobar que se intentaraon enviar 2 mensajes, uno a AnuncioServicio y otro a PeticionServicios
    assert descubridor.enviar_mensaje_muc.call_count == 2

def test_busqueda_servicio_existente(descubridor):
    """Tras registrar un servicio, una busqueda por tipo devuelve el JID del agente registrado"""
    # Para probarlo, se añaden al directorio manualmente, simulando que EscuchaBehaviourMUC hubiera recivido
    # un mensaje de AnuncioServicio de otro agente

    descubridor.directorio_local["sanitario"] = "sanitario_losxmpp@localhost"

    encontrados = descubridor.buscar_servicio("sanitario")

    assert isinstance(encontrados,list)
    assert len(encontrados)==1
    assert "sanitario_losxmpp@localhost" in encontrados

def test_busqueda_servicio_inexistente(descubridor):
    """Buscar un servicio inexistente devolverá una lista vacía, no lanzará una excepción"""
    encontrados = descubridor.buscar_servicio("piloto")

    assert isinstance(encontrados,list)
    assert len(encontrados)==0


def test_tolerancia_agente_ausente(descubridor):
    """Al buscar un servicio cuyo agente no esté conectado, en vez de provocar un error fatal,
        el sistema devuelve una indicación de no disponibilidad"""

    try:
        encontrados1 = descubridor.buscar_servicio("policia")
        assert len(encontrados1)==0
    except Exception as e:
        pytest.fail(f"La búsqueda de un agente provocó una excepción {e}")