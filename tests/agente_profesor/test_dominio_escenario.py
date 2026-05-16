"""Tests unitarios del modelo `Escenario` y dataclasses auxiliares (fase F3).

Verifican la construcción canónica de :class:`CoordinacionRequerida`,
:class:`CriterioAceptacion` y :class:`Escenario` y los atajos
:func:`coordinacion_individual` / :func:`coordinacion_colaborativa`.
La validación contra el esquema YAML se prueba en
``test_escenarios_validacion.py``; aquí solo se cubre el modelo
puro.
"""

import pytest

from agente_profesor.dominio import (
    CoordinacionRequerida,
    CriterioAceptacion,
    ESTADOS_FINALES_VALIDOS,
    Escenario,
    MODALIDAD_COLABORATIVA,
    MODALIDAD_INDIVIDUAL,
    PROCEDENCIA_EXAMEN,
    PROCEDENCIA_PUBLICA,
    coordinacion_colaborativa,
    coordinacion_individual,
)


@pytest.mark.hito_3
class TestCoordinacionRequerida:
    """Verifica las dos formas canónicas de coordinación."""

    def test_individual_es_la_modalidad_por_defecto(self) -> None:
        coord = CoordinacionRequerida()
        assert coord.modalidad == MODALIDAD_INDIVIDUAL
        assert coord.grupos_minimos == 1
        assert coord.ventana_segundos is None
        assert not coord.es_colaborativa

    def test_constructor_individual_funciona(self) -> None:
        coord = coordinacion_individual()
        assert coord.modalidad == MODALIDAD_INDIVIDUAL
        assert not coord.es_colaborativa

    def test_constructor_colaborativa_admite_dos_o_mas_grupos(self) -> None:
        coord = coordinacion_colaborativa(
            grupos_minimos=3, ventana_segundos=15.0,
        )
        assert coord.modalidad == MODALIDAD_COLABORATIVA
        assert coord.grupos_minimos == 3
        assert coord.ventana_segundos == 15.0
        assert coord.es_colaborativa

    def test_colaborativa_acepta_ventana_none_para_usar_la_del_config(self) -> None:
        """Ventana ausente → el supervisor aplicará el default del config."""
        coord = coordinacion_colaborativa(grupos_minimos=2)
        assert coord.ventana_segundos is None
        assert coord.es_colaborativa


@pytest.mark.hito_3
class TestCriterioAceptacion:
    """Verifica la dataclass del criterio de aceptación."""

    def test_solo_estados_finales_aceptables_es_suficiente(self) -> None:
        criterio = CriterioAceptacion(
            estados_finales_aceptables=("resuelta",),
        )
        assert criterio.estados_finales_aceptables == ("resuelta",)
        assert criterio.roles_requeridos == ()
        assert criterio.acciones_requeridas == ()

    def test_admite_los_tres_estados_finales_validos(self) -> None:
        criterio = CriterioAceptacion(
            estados_finales_aceptables=("resuelta", "parcial", "no_resuelta"),
        )
        assert set(criterio.estados_finales_aceptables) == ESTADOS_FINALES_VALIDOS


@pytest.mark.hito_3
class TestEscenario:
    """Verifica la dataclass principal y su procedencia."""

    def test_se_construye_con_campos_obligatorios(self) -> None:
        escenario = Escenario(
            id="h3-e5-incendio",
            hito_evaluado="H3-E5",
            descripcion="Incendio en planta segunda",
            alerta_emergencia={"texto": "Incendio en planta segunda"},
            criterio_aceptacion=CriterioAceptacion(
                estados_finales_aceptables=("resuelta",),
            ),
        )
        assert escenario.id == "h3-e5-incendio"
        assert escenario.coordinacion_requerida.modalidad == MODALIDAD_INDIVIDUAL
        assert escenario.procedencia == PROCEDENCIA_PUBLICA
        assert escenario.ruta_fichero == ""

    def test_la_procedencia_de_examen_se_distingue(self) -> None:
        escenario = Escenario(
            id="h5-e1-colaborativo",
            hito_evaluado="H5-E1",
            descripcion="Escenario colaborativo",
            alerta_emergencia={"texto": "Emergencia compleja"},
            criterio_aceptacion=CriterioAceptacion(
                estados_finales_aceptables=("resuelta",),
            ),
            coordinacion_requerida=coordinacion_colaborativa(
                grupos_minimos=2,
            ),
            procedencia=PROCEDENCIA_EXAMEN,
        )
        assert escenario.procedencia == PROCEDENCIA_EXAMEN
        assert escenario.coordinacion_requerida.es_colaborativa

    def test_dos_escenarios_son_iguales_si_todos_sus_campos_lo_son(self) -> None:
        """Las dataclasses inmutables se comparan por valor."""
        e1 = Escenario(
            id="x", hito_evaluado="H1-E1", descripcion="x",
            alerta_emergencia={"texto": "xxxxx"},
            criterio_aceptacion=CriterioAceptacion(
                estados_finales_aceptables=("resuelta",),
            ),
        )
        e2 = Escenario(
            id="x", hito_evaluado="H1-E1", descripcion="x",
            alerta_emergencia={"texto": "xxxxx"},
            criterio_aceptacion=CriterioAceptacion(
                estados_finales_aceptables=("resuelta",),
            ),
        )
        assert e1 == e2

    def test_los_escenarios_son_inmutables(self) -> None:
        """`frozen=True` impide modificar campos tras la construcción."""
        escenario = Escenario(
            id="x", hito_evaluado="H1-E1", descripcion="x",
            alerta_emergencia={"texto": "xxxxx"},
            criterio_aceptacion=CriterioAceptacion(
                estados_finales_aceptables=("resuelta",),
            ),
        )
        with pytest.raises(Exception):
            escenario.id = "y"  # type: ignore[misc]
