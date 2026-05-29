"""
Pruebas para la integración con el LLM

Autor(es): Víctor Jiménez Martos (vjm00012@red.ujaen.es)
Grupo: LosXMPP
"""

import pytest
import yaml
import logging
from spade.message import Message

from agentes.base_agente_llm import AgenteVillaOlivarLLM
from spade_llm import LLMAgent
from pathlib import Path
from agentes.agente_centralita import AgenteCentralita
from agentes.agente_bomberos import AgenteBomberos
from agentes.agente_policia import AgentePolicia
from ontologia.modelos_compartidos import InformeResolucion, DatosEmergencia, TipoEmergencia
from herramientas.herramientas_centralita import herramientas_centralita
import json
import asyncio
import ast

from ontologia.ontologia_emergencia import AlertaEmergencia, Ubicacion
from tests.test_integracion import MockSender

ROLES = ["centralita","bomberos", "policia","sanitario","municipal"]

#-------------------------------------
# ___ TESTS DEL NIVEL 2 ___         |
#-------------------------------------

# ___ HITO 1 ___
def test_config_llm_exists():
    """
    El config.yaml contiene la sección perfiles_llm con al menos el perfil local
    """
    with open("config.yaml", "r") as f:
        config = yaml.safe_load(f)

    assert "perfiles_llm" in config, "Falta la sección perfiles_llm en config.yaml"
    assert "local" in config["perfiles_llm"], "Falta el pefil 'local' en perfiles_llm"


def test_clase_base_hereda_llmagent():
    """
    El AgenteVillaOlivarLLM es subclase de LLMAgent
    """

    assert issubclass(AgenteVillaOlivarLLM, LLMAgent), "El AgenteVillaOlivarLLM no hereda de LLMAgent"


def test_prompt_centralita_existe():
    """
    El fichero prompts/centralita.txt existe y no está vacío
    """
    p = Path("prompts/centralita.txt")
    assert p.exists()
    assert len(p.read_text(encoding="utf-8").strip()) > 0


# ___ HITO 2 ___

def test_tres_agentes_arrancan_con_llm():
    """
    Tres agentes se inician como SPADE-LLM y su LLMProvider etá configurado
    """

    config_mock = {
        "proveedor": "ollama",
        "modelo" : "llama3.2:3b",
        "url_base": "http://localhost:11434"
    }

    centralita = AgenteCentralita("centralita@localhost","pass",config_llm=config_mock,verify_security=False)
    bomberos = AgenteBomberos("bomberos@localhost","pass",config_llm = config_mock,verify_security=False)
    policia = AgentePolicia("policia@localhost","pass",config_llm=config_mock,verify_security=False)

    agentes_a_probar = [ ("Centralita",centralita), ("Policía", policia),("Bomberos",bomberos) ]

    for nombre, agente in agentes_a_probar:
        # Aqui verfica que el agente hereda las propiedades de spade-llm
        assert hasattr(agente, "provider"), f"El agente {nombre} no tiene el atributo provider inicializado"
        # Comprobación de proveedor vacío
        assert agente.provider is not None, f"El agente {nombre} tiene LLMProvider vacío"

        # Toma correctamente el módelo de la configuración
        modelo_configurado = getattr(agente.provider, "model", None)
        assert modelo_configurado == "ollama/llama3.2:3b", f"El modelo en el proveedor de {nombre} no coincide con la configuración."

@pytest.mark.asyncio
async def test_agente_usa_llm_para_clasificar():
    """
    La Centralita recibe una descripción en texto libre y devuelve una clasificación (no un error de análisis sintáctico),
    """

    # Con mock se simula un perfil local de LLM
    config_mock = {
        "proveedor": "ollama",
        "modelo" : "llama3.2:3b",
        "url_base": "http://localhost:11434"
    }

    # Creación del agente Centralita
    agente = AgenteCentralita("centralita@localhost","pass",config_llm=config_mock,verify_security=False)

    for herramienta in herramientas_centralita:
        llm_tool = agente.adaptar_herramienta_adk(herramienta)
        agente.add_tool(llm_tool)

    consulta_texto_libre = (
        "Clasifica esta emergencia: Ha habido una explosión en el laboratorio de química "
        "del instituto. Hay humo tóxico, fuego y al menos tres estudiantes heridos por los cristales. "
    )

    respuesta_llm = await agente.llm_chat(consulta_texto_libre)

    assert respuesta_llm is not None, "No se ha obtenido respuesta del LLM"
    assert  isinstance(respuesta_llm, str), "La respuesta del LLM no es una cadena de texto"

    try:
        texto_limpio = respuesta_llm.strip().removeprefix("```json").removeprefix("```").removesuffix("```").strip()

        datos = json.loads(texto_limpio)

        # Verificaciones
        assert "prioridad" in datos, "El LLM no asignó ninguna prioridad a la emergencia."
        # Cambiar el formato en que indica la prioridad, para evitar cualquier posible error
        prioridad = datos["prioridad"].lower().replace("í","i")

        assert prioridad in ["baja","alta","critica"], f"El LLM se ha inventado una prioridad: {prioridad}"

    except Exception as e:
        # Cuando el LLM falla con el formato de la respuesta
        pytest.fail(f"El LLM no ha devuelto un JSON válido: {e}. Respuesta del LLM : {respuesta_llm}.")


# ___ HITO 3 ___

def test_cinco_prompts_existen():
    """
    Los cinco ficheros prompts/{rol}.txt existen y no están vacíos.
    """

    for rol in ROLES:
        p = Path(f"prompts/{rol}.txt")
        assert p.exists(), f"Falta el prompt para {rol}"
        assert len(p.read_text(encoding="utf-8").strip()) > 0


# ___ HITO 4 ___

@pytest.mark.asyncio
async def test_respuesta_llm_parseable_pydantic():
    """
     La respuesta del LLM de la Centralita se puede parsear con InformeResolucion.model_validate_json
    """

    config_mock = {
        "proveedor": "ollama",
        "modelo": "llama3.2:3b",
        "url_base": "http://localhost:11434"
    }

    centralita = AgenteCentralita("centralita@localhost","paass",config_llm=config_mock,verify_security=False,auto_register=False)

    consulta = (
        "La emergencia EMG-TEST-001 de tipo 'incendio' ha finalizado. "
        "Estas son las acciones reportadas por los especialistas:\n"
        "[bomberos@localhost] reportó: Fuego extinguido por completo.\n"
        "[sanitario@localhost] reportó: Dos heridos leves atendidos.\n\n"
        "Basándote en estos datos, genera el InformeResolucion de cierre en formato JSON."
    )

    respuesta_completa = await centralita.llm_chat(consulta)

    texto_limpio = respuesta_completa.strip().removeprefix("```json").removeprefix("```").removesuffix("```").strip()

    try:
        informe = InformeResolucion.model_validate_json(texto_limpio)
    except Exception as e:
        pytest.fail(
            f"El LLM generó un JSON inválido o que incumple la ontología.\n"
            f"Error de Pydantic: {e}\n"
            f"Respuesta cruda del LLM:\n{respuesta_completa}"
        )

    assert informe.id_emergencia == "EMG-TEST-001", "El LLM alucinó un ID de emergencia distinto."
    assert informe.prioridad.value in ["baja", "media", "alta", "critica"], "Prioridad fuera de la ontología."

    assert len(informe.resumen) > 5, "El LLM devolvió un resumen de actuaciones vacío o deficiente."



@pytest.mark.asyncio
async def test_behaviours_no_bloqueantes():
    """
    Un agente puede recibir y procesar un segundo mensaje mientras el LLM responde al primero.
    """

    config_mock = {
        "proveedor": "ollama",
        "modelo": "llama3.2:3b",
        "url_base": "http://localhost:11434"
    }

    centralita = AgenteCentralita("centralita@localhost", "centralita", config_llm=config_mock, verify_security=False)
    auditor = MockSender("policia@localhost", "policia", verify_security=False)

    await centralita.start(auto_register=False)
    await auditor.start(auto_register=False)

    try:
        await asyncio.sleep(1)

        emergencia = AlertaEmergencia(
            id_emergencia="EMG-CONCURRENCIA-01",
            tipo_emergencia="derrumbe",
            descripcion="Terremoto grave, necesitamos que el LLM piense un buen rato para darnos tiempo a probar la concurrencia asíncrona.",
            ubicacion=Ubicacion(direccion="Centro de la ciudad"),
            prioridad="alta"
        )

        msg_emergencia = Message(to="centralita@localhost")
        msg_emergencia.set_metadata("performative", "request")
        msg_emergencia.body = emergencia.model_dump_json()

        await auditor.send(msg_emergencia)

        await asyncio.sleep(1)

        assert centralita.estado_fsm == "CLASIFICACION", "La Centralita no ha entrado en la fase del LLM."
        assert centralita.prioridad_operativa is None, "El LLM es demasiado rápido, no nos da tiempo a probar la concurrencia."

        # Segundo mensaje mientras LLM decide
        msg_ping = Message(to="centralita@localhost")
        msg_ping.set_metadata("performative", "query-ref")
        msg_ping.body = json.dumps({"tipo_mensaje": "consulta_estado"})
        await auditor.send(msg_ping)

        respuesta_ping = await auditor.receive(timeout=3.0)

        # Comprobaciones
        assert respuesta_ping is not None, "FALLO: El agente se quedó 'congelado' por culpa del LLM y no respondió al ping."
        assert respuesta_ping.get_metadata("performative") == "inform", "El agente respondió, pero no con el protocolo de estado."

        assert centralita.estado_fsm == "CLASIFICACION", "La FSM avanzó, invalidando la prueba de concurrencia."

        # Aqui se espera a que ollama termine de ejecutar
        for _ in range(20):
            await asyncio.sleep(1)
            if centralita.prioridad_operativa is not None:
                break
    finally:
        await auditor.stop()
        await centralita.stop()



# ___ HITO 5 ___

def test_prompts_con_ejemplos():
    """
     Los prompts contienen al menos un ejemplo de interacción de entrada/salida.
    """

    for rol in ROLES:
        p = Path(f"prompts/{rol}.txt")
        contenido = p.read_text(encoding="utf-8").lower()
        assert "ejemplo" in contenido or "{" in contenido, f"El prompt de {rol} no incluye un ejemplo"


# ___ HITO 6 ___
@pytest.mark.asyncio
async def test_tolerancia_llm_timeout(caplog):
    """
    Si el LLM no responde en un tiempo razonable, el agente registra un aviso y no se bloquea indefinidamente
    """
    config_mock = {
        "proveedor": "ollama",
        "modelo": "llama3.2:3b",
        "url_base": "http://localhost:11434"
    }

    centralita = AgenteCentralita(
        "centralita_timeout@localhost", "pass",
        config_llm=config_mock, verify_security=False, auto_register=False
    )

    async def mock_get_response_colgado(*args, **kwargs):
        await asyncio.sleep(9999)
        return "Demasiado tiempo"

    # Aqui se inserta la trampa para simular un cuelgue del llm
    centralita.provider.get_response = mock_get_response_colgado

    caplog.set_level(logging.WARNING)

    try:
        respuesta = await asyncio.wait_for(
            centralita.llm_chat("Hola Ollama, ¿estás ahí?",timeout_segundos=2.0),
            timeout=5.0
        )
        assert isinstance(respuesta,str), "El agente debería devolver un string de respaldo ."

        logs_peligro = [record for record in caplog.records if record.levelno >= logging.WARNING]
        assert len(logs_peligro) > 0, "FALLO: El agente cortó la conexión pero no dejó ningún aviso en los logs."
    except asyncio.TimeoutError:
        pytest.fail("El agente no tiene un timeout interno implementado. El LLM se colgó y el agente se quedó bloqueado indefinidamente.")



@pytest.mark.asyncio
async def test_tolerancia_json_invalido(caplog):
    """
    Si la respuesta del LLM no es JSON analizable, el agente gestiona el error con registro (logging) sin detenerse.
    """
    config_mock = {
        "proveedor": "ollama",
        "modelo": "llama3.2:3b",
        "url_base": "http://localhost:11434"
    }

    centralita = AgenteCentralita("centralita@localhost", "centralita", config_llm=config_mock, verify_security=False)
    emisor = MockSender("policia@localhost", "policia", verify_security=False)

    # Función para simular una respuesta invalida del LLM
    async def mock_get_response_basura(*args, **kwargs):
        class MockRespuesta:
            content = "¡Hola! Soy un asistente virtual. No me apetece generar JSON hoy, pero te deseo un feliz día."

        return MockRespuesta()

    centralita.provider.get_response = mock_get_response_basura

    caplog.set_level(logging.ERROR)

    await centralita.start(auto_register=False)
    await emisor.start(auto_register=False)

    try:
        await asyncio.sleep(2)

        emergencia = AlertaEmergencia(
            id_emergencia="EMG-JSON-FAIL",
            tipo_emergencia="incendio",
            descripcion="Prueba extrema de tolerancia a texto sin formato JSON",
            ubicacion=Ubicacion(direccion="Servidor de pruebas"),
            prioridad="media"
        )

        msg = Message(to="centralita@localhost")
        msg.set_metadata("performative", "request")
        msg.body = emergencia.model_dump_json()

        await emisor.send(msg)

        agente_sobrevive = False

        for _ in range(15) :
            await asyncio.sleep(1)

            if centralita.estado_fsm == centralita.ESTADO_DESPACHO:
                agente_sobrevive = True
                break

        assert agente_sobrevive, "Fallo, el agente se bloqueo o crasheo al recibir un JSON inválido."
        # Comprobar que se asigna la priordad por defecto en caso de error en el formato del mensaje de respuesta del LLM
        assert centralita.prioridad_operativa == "media", f"El agente sobrevivió, pero no estableció una prioridad por defecto segura (media). Prioridad asignada: {centralita.prioridad_operativa}"

        errores = [record for record in caplog.records
                   if "Error al parsear JSON del LLM" in record.message or "JSON" in record.message]

        assert len(errores) > 0, "El agente sobrevivió en silencio, no registró el fallo (logging.error) para revisión."


    finally:
        await emisor.stop()
        await centralita.stop()


def test_typing_hints_agentes():
    """
    Las funciones públicas de los agentes y de la clase base incluyen anotaciones de tipo (type hints)
    """
    archivo_base = Path("agentes/base_agente_llm.py")

    with open(archivo_base, "r", encoding="utf-8") as f:
        arbol = ast.parse(f.read())
        for nodo in ast.walk(arbol):
            if isinstance(nodo, ast.FunctionDef) and nodo.name != "__init__":
                if nodo.args.args and nodo.args.args[0].arg == "self":
                    continue

                tiene_hints = any(arg.annotation for arg in nodo.args.args) or nodo.returns
                assert tiene_hints, f"La función {nodo.name} carece de type hints"


def test_docstrings_agentes():
    """
    Las clases y funciones públicas incluyen cadena de documentación (docstring) no vacía.
    """

    archivo_base = Path("agentes/base_agente_llm.py")
    with open(archivo_base, "r", encoding="utf-8") as f:
        arbol = ast.parse(f.read())
        for nodo in ast.walk(arbol):
            if isinstance(nodo, (ast.FunctionDef, ast.ClassDef)):
                if not nodo.name.startswith("_"):
                    assert ast.get_docstring(nodo) is not None, f"Falta docstring en {nodo.name}"



def test_config_sin_hardcodear():
    """
    Los ficheros de agentes/ y herramientas/ no contienen URLs ni puertos escritos directamente en el código (hardcoded).
    """

    archivos = list(Path("agentes").glob("*.py")) + list(Path("herramientas").glob("*.py"))
    for archivo in archivos:
        contenido = archivo.read_text(encoding="utf-8")
        assert "http://localhost:" not in contenido, f"URL hardcodeada encontrada en {archivo.name}"
        assert "11434" not in contenido, f"Puerto de Ollama hardcodeado en {archivo.name}"
