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






