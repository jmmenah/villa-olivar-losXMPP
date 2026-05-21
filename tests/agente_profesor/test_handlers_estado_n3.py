"""Tests del puente entre ``_construir_estado`` y el serializador N3.

Verifican la integración mínima del frontend N3 (fase F4): cuando el
agente expone el catálogo ``registro_grupos_evaluados`` del Nivel 3,
``_construir_estado`` invoca al serializador
:mod:`agente_profesor.web.serializacion_n3` y devuelve la nueva forma
del JSON; cuando no lo expone (supervisor del Nivel 2 sin integrar el
descubrimiento), cae al formato heredado.

Se usa un agente simulado en lugar de :class:`SupervisorEmergencias`
para no arrastrar SPADE ni HTTP a estos tests.
"""

from __future__ import annotations

from datetime import datetime, timezone

import pytest

from agente_profesor.dominio import (
    AgentePublico,
    EstadoObservado,
    GrupoEvaluado,
    PresenciaRegistro,
    ROL_CENTRALITA,
)
from agente_profesor.web.handlers import _construir_estado


INSTANTE_T0 = datetime(2026, 5, 16, 17, 32, 11, tzinfo=timezone.utc)


class _AgenteN3Simulado:
    """Imita el supervisor del Nivel 3 con catálogo y seguimientos.

    Solo expone los atributos que ``_construir_estado`` consulta. Se
    deja deliberadamente sin métodos para que el test falle de manera
    obvia si el handler intentara invocar comportamientos del agente.
    """

    def __init__(
        self, catalogo: dict[str, GrupoEvaluado],
        seguimientos: list[dict],
    ) -> None:
        self.registro_grupos_evaluados = catalogo
        self.seguimientos = seguimientos
        self.log_eventos: list[dict] = []
        self.modo = "activo"
        self.jid = "profesor_emergencias@sinbad2.ujaen.es"

    @property
    def es_agente_vivo(self) -> bool:
        return True


class _AgenteLegacySimulado:
    """Agente del Nivel 2 sin migrar: solo expone la lista plana."""

    def __init__(
        self, grupos_legacy: list[dict],
    ) -> None:
        self.grupos = grupos_legacy
        self.seguimientos: list[dict] = []
        self.estados_agentes: dict[str, dict] = {}
        self.log_eventos: list[dict] = []
        self.modo = "activo"
        self.jid = "profesor_emergencias@—"


def _grupo_n3(
    *, id_grupo: str = "fenix",
    presencia: PresenciaRegistro = PresenciaRegistro.ACTIVO,
) -> GrupoEvaluado:
    publico_centralita = AgentePublico(
        rol=ROL_CENTRALITA,
        url_a2a="http://192.168.1.10:8110",
        agente_id=f"id-{id_grupo}-centralita",
        instante_primer_descubrimiento=INSTANTE_T0,
        instante_ultima_presencia=INSTANTE_T0,
        estado_observado=EstadoObservado.OPERATIVO,
        ultima_observacion=INSTANTE_T0,
        detalle_estado="libre",
    )
    return GrupoEvaluado(
        id_grupo=id_grupo,
        nombre=id_grupo.capitalize(),
        url_centralita="http://192.168.1.10:8110",
        presencia_en_registro=presencia,
        instante_primer_descubrimiento=INSTANTE_T0,
        instante_ultima_presencia=INSTANTE_T0,
        publicos=[publico_centralita],
        roles_privados_esperados=[],
    )


@pytest.mark.hito_3
class TestConstruirEstadoN3:
    """`_construir_estado` invoca al serializador cuando hay catálogo N3."""

    def test_grupos_llevan_los_campos_del_serializador(self) -> None:
        agente = _AgenteN3Simulado(
            catalogo={"fenix": _grupo_n3()}, seguimientos=[],
        )
        estado = _construir_estado(agente, modo_app="activo")
        assert len(estado["grupos"]) == 1
        grupo = estado["grupos"][0]
        # Marcadores que solo produce el serializador N3:
        assert grupo["id"] == "fenix"
        assert grupo["presencia"] == "activo"
        assert grupo["inyectable"] is True
        assert grupo["composicion_publica_observada"] == ["centralita"]
        assert "publicos_operativos" in grupo

    def test_estados_agentes_se_aplanan_desde_el_catalogo(self) -> None:
        agente = _AgenteN3Simulado(
            catalogo={"fenix": _grupo_n3()}, seguimientos=[],
        )
        estado = _construir_estado(agente, modo_app="activo")
        assert len(estado["estados_agentes"]) == 1
        publico = estado["estados_agentes"][0]
        assert publico["grupo"] == "fenix"
        assert publico["rol"] == "centralita"
        assert publico["estado_observado"] == "operativo"

    def test_grupo_ausente_no_es_inyectable(self) -> None:
        agente = _AgenteN3Simulado(
            catalogo={
                "fenix": _grupo_n3(
                    presencia=PresenciaRegistro.AUSENTE,
                ),
            },
            seguimientos=[],
        )
        estado = _construir_estado(agente, modo_app="activo")
        assert estado["grupos"][0]["inyectable"] is False


@pytest.mark.hito_3
class TestConstruirEstadoRegistro:
    """`_construir_estado` expone la localización del registro REST.

    La cabecera del panel necesita saber, en modo activo, contra qué
    servicio REST está trabajando el supervisor. El handler reenvía el
    atributo ``info_registro`` del agente dentro del bloque
    ``supervisor``; en modo consulta el agente no lo publica y el campo
    viaja como ``None``.
    """

    def test_incluye_perfil_url_y_proyecto_cuando_el_agente_los_publica(
        self,
    ) -> None:
        """El bloque ``supervisor`` lleva la info del registro tal cual."""
        agente = _AgenteN3Simulado(catalogo={}, seguimientos=[])
        agente.info_registro = {
            "perfil": "docker",
            "url_base": "http://localhost:8020",
            "proyecto": "villa-olivar",
        }
        estado = _construir_estado(agente, modo_app="activo")
        assert estado["supervisor"]["registro"] == {
            "perfil": "docker",
            "url_base": "http://localhost:8020",
            "proyecto": "villa-olivar",
        }

    def test_registro_es_none_cuando_el_agente_no_lo_publica(self) -> None:
        """Modo consulta: sin ``info_registro`` el campo es ``None``.

        El agente del modo consulta (``AgenteConsulta``) no contacta
        con ningún registro, así que carece del atributo y el handler
        debe degradar al valor neutro sin fallar.
        """
        agente = _AgenteN3Simulado(catalogo={}, seguimientos=[])
        estado = _construir_estado(agente, modo_app="consulta")
        assert estado["supervisor"]["registro"] is None


@pytest.mark.hito_3
class TestConstruirEstadoFallbackLegacy:
    """Cuando no hay catálogo N3, se conserva la forma del Nivel 2."""

    def test_cae_a_la_lista_plana_de_grupos(self) -> None:
        grupos_legacy = [
            {"id": "fenix", "nombre": "Fenix",
             "jid_centralita": "centralita@fenix"},
        ]
        agente = _AgenteLegacySimulado(grupos_legacy=grupos_legacy)
        estado = _construir_estado(agente, modo_app="activo")
        # Los grupos van tal cual, sin los campos N3:
        assert estado["grupos"] == grupos_legacy
        # Sin catálogo N3, `estados_agentes` se sirve del diccionario
        # heredado del agente legacy (que está vacío en este test).
        assert estado["estados_agentes"] == []

    def test_catalogo_n3_vacio_tambien_cae_a_legacy(self) -> None:
        """Diccionario presente pero vacío equivale a no tener catálogo."""
        agente = _AgenteN3Simulado(catalogo={}, seguimientos=[])
        # `_AgenteN3Simulado` no tiene `grupos` legacy; el handler
        # debe devolver una lista vacía en esa rama también.
        estado = _construir_estado(agente, modo_app="activo")
        assert estado["grupos"] == []
        assert estado["estados_agentes"] == []
