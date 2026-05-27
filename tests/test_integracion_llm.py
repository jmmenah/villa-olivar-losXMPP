"""
Pruebas para la integración con el LLM

Autor(es): Víctor Jiménez Martos (vjm00012@red.ujaen.es)
Grupo: LosXMPP
"""

import pytest
import yaml
from agentes.base_agente_llm import AgenteVillaOlivarLLM
from spade_llm import LLMAgent
from pathlib import Path
from agentes.agente_centralita import AgenteCentralita
from agentes.agente_bomberos import AgenteBomberos
from agentes.agente_policia import AgentePolicia
from ontologia.modelos_compartidos import InformeResolucion
from herramientas.herramientas_centralita import herramientas_centralita
import json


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
        "url": "http://localhost:11434"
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
        "url": "http://localhost:11434"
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

