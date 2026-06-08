# -*- coding: utf-8 -*-
"""
Tests del lanzador principal (main.py).

Cubren:
  - Construcción de las 5 EspecificacionAgente desde agents.yaml + config.yaml.
  - Resolución de host según visibilidad (publico / privado).
  - Inyección de las secciones 'registro' y 'llm' en cada especificación.
  - Importación dinámica de las 5 clases concretas.
  - Arranque y parada de los 5 servidores HTTP: /.well-known/agent.json
    accesible y responde con el nombre correcto del agente.
"""
from __future__ import annotations

from pathlib import Path

import aiohttp
import pytest

from agentes.base_agente_a2a import BaseAgenteA2A
from main import (
    cargar_yaml,
    construir_especificaciones,
    importar_clase,
    obtener_config_registro,
    obtener_perfil_llm,
    resolver_host,
)

# ─── Fixtures ────────────────────────────────────────────────────────────────

@pytest.fixture(scope="module")
def config():
    return cargar_yaml(Path("config.yaml"))


@pytest.fixture(scope="module")
def agentes_brutos(config):
    archivo = (config.get("lanzamiento") or {}).get("archivo_agentes", "agents.yaml")
    contenido = cargar_yaml(Path(archivo))
    return contenido.get("agentes") or []


@pytest.fixture(scope="module")
def especificaciones(config, agentes_brutos):
    return construir_especificaciones(agentes_brutos, config)


# ─── Construcción de especificaciones ────────────────────────────────────────

def test_construye_cinco_especificaciones(especificaciones):
    # el emisor local (puerto 8160) se añade para pruebas; el core son 5 + 1
    ids_core = {"centralita", "bomberos", "sanitario", "policia", "municipal"}
    ids_activos = {e.identificador for e in especificaciones}
    assert ids_core.issubset(ids_activos)


def test_identificadores_esperados(especificaciones):
    ids = {e.identificador for e in especificaciones}
    assert {"centralita", "bomberos", "sanitario", "policia", "municipal"}.issubset(ids)


@pytest.mark.parametrize("identificador,puerto", [
    ("centralita", 8110),
    ("bomberos",   8120),
    ("sanitario",  8130),
    ("policia",    8140),
    ("municipal",  8150),
])
def test_puertos_correctos(especificaciones, identificador, puerto):
    spec = next(e for e in especificaciones if e.identificador == identificador)
    assert spec.puerto == puerto


@pytest.mark.parametrize("identificador,visibilidad", [
    ("centralita", "publico"),
    ("bomberos",   "publico"),
    ("sanitario",  "publico"),
    ("policia",    "privado"),
    ("municipal",  "privado"),
])
def test_visibilidad_correcta(especificaciones, identificador, visibilidad):
    spec = next(e for e in especificaciones if e.identificador == identificador)
    assert spec.visibilidad == visibilidad


# ─── Inyección de configuración ──────────────────────────────────────────────

def test_config_registro_inyectada_en_todos(especificaciones):
    for spec in especificaciones:
        assert "registro" in spec.parametros, f"{spec.identificador} no tiene 'registro'"
        cfg = spec.parametros["registro"]
        assert "base_url" in cfg
        assert "proyecto" in cfg
        assert "grupo" in cfg


def test_config_registro_tiene_grupo_losxmpp(especificaciones, config):
    grupo_esperado = (config.get("red") or {}).get("grupo", "")
    for spec in especificaciones:
        assert spec.parametros["registro"]["grupo"] == grupo_esperado


def test_config_llm_inyectada_en_todos(especificaciones):
    for spec in especificaciones:
        assert "llm" in spec.parametros, f"{spec.identificador} no tiene 'llm'"
        assert "modelo" in spec.parametros["llm"]


# ─── Resolución de host ───────────────────────────────────────────────────────

def test_resolver_host_publico_devuelve_host_por_defecto(config):
    config_a2a = config.get("a2a") or {}
    host = resolver_host("publico", config_a2a)
    assert host == config_a2a.get("host_por_defecto", "127.0.0.1")


def test_resolver_host_privado_devuelve_host_privados(config):
    config_a2a = config.get("a2a") or {}
    host = resolver_host("privado", config_a2a)
    assert host == config_a2a.get("host_privados", "127.0.0.1")


# ─── Importación dinámica de clases ──────────────────────────────────────────

@pytest.mark.parametrize("modulo,clase", [
    ("agentes.agente_centralita",       "AgenteCentralita"),
    ("agentes.agente_bomberos",         "AgenteBomberos"),
    ("agentes.agente_sanitario",        "AgenteSanitario"),
    ("agentes.agente_policia",          "AgentePolicia"),
    ("agentes.agente_municipal",        "AgenteMunicipal"),
    ("agentes.agente_emisorEmergencia", "EmisorEmergencia"),
])
def test_importar_clase_es_subclase_de_base(modulo, clase):
    cls = importar_clase(modulo, clase)
    assert issubclass(cls, BaseAgenteA2A)


# ─── Arranque y parada de los agentes HTTP ───────────────────────────────────

@pytest.mark.asyncio
async def test_cinco_servidores_responden_agent_card(especificaciones):
    """Levanta todos los agentes activos y verifica que /.well-known/agent.json responde."""
    agentes: list[BaseAgenteA2A] = []
    for spec in especificaciones:
        cls = importar_clase(spec.modulo, spec.clase)
        agentes.append(cls(spec))

    for agente in agentes:
        await agente.arrancar()

    try:
        async with aiohttp.ClientSession() as session:
            for spec in especificaciones:
                url = f"http://127.0.0.1:{spec.puerto}/.well-known/agent.json"
                async with session.get(
                    url, timeout=aiohttp.ClientTimeout(total=5)
                ) as resp:
                    assert resp.status == 200, (
                        f"Agent Card de '{spec.identificador}' devolvió {resp.status}"
                    )
                    datos = await resp.json()
                    assert datos.get("name") == spec.identificador, (
                        f"Agent Card de '{spec.identificador}' tiene name='{datos.get('name')}'"
                    )
    finally:
        for agente in reversed(agentes):
            await agente.detener()
