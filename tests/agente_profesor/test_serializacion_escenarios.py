"""Tests del serializador del catálogo de escenarios (fase F5).

Verifican :mod:`agente_profesor.web.serializacion_escenarios`, que
traduce las dos listas mantenidas por
:class:`CargadorEscenarios` (``escenarios_publicos`` y
``escenarios_examen``) al diccionario que consume el diálogo *"Probar
escenario"* del panel.

El serializador es puro: los tests inyectan listas sintéticas con la
forma del dominio (``Escenario``, ``CoordinacionRequerida``,
``CriterioAceptacion``) y comparan la salida con literales.
"""

from __future__ import annotations

import pytest

from agente_profesor.dominio import (
    CoordinacionRequerida,
    CriterioAceptacion,
    Escenario,
    MODALIDAD_COLABORATIVA,
    MODALIDAD_INDIVIDUAL,
    PROCEDENCIA_EXAMEN,
    PROCEDENCIA_PUBLICA,
    coordinacion_colaborativa,
    coordinacion_individual,
)
from agente_profesor.web.serializacion_escenarios import (
    LONGITUD_PREVISUALIZACION_ALERTA,
    es_escenario_colaborativo,
    resolver_escenario_por_id,
    serializar_catalogos,
    serializar_escenario,
)


# ─── Fábricas de datos sintéticos ───────────────────────────────────────────

def _criterio(estados=("resuelta",), roles=()):
    return CriterioAceptacion(
        estados_finales_aceptables=tuple(estados),
        roles_requeridos=tuple(roles),
    )


def _escenario_individual(
    *, id_: str = "h3-e5-incendio",
    hito: str = "H3-E5",
    descripcion: str = "Incendio con víctima",
    alerta: str | None = None,
    procedencia: str = PROCEDENCIA_PUBLICA,
) -> Escenario:
    texto = alerta or "Incendio en la calle Mayor 14 con un vecino atrapado"
    return Escenario(
        id=id_,
        hito_evaluado=hito,
        descripcion=descripcion,
        alerta_emergencia={"texto": texto},
        criterio_aceptacion=_criterio(
            estados=("resuelta", "parcial"),
            roles=("bomberos", "sanitario"),
        ),
        coordinacion_requerida=coordinacion_individual(),
        procedencia=procedencia,
    )


def _escenario_colaborativo(
    *, id_: str = "h5-e1-cooperacion",
    hito: str = "H5-E1",
    grupos_minimos: int = 2,
    ventana_segundos: float | None = 5.0,
) -> Escenario:
    return Escenario(
        id=id_,
        hito_evaluado=hito,
        descripcion="Cooperación inter-grupo",
        alerta_emergencia={
            "texto": "Incidente que requiere coordinación entre dos grupos",
        },
        criterio_aceptacion=_criterio(
            estados=("resuelta",),
            roles=("bomberos", "sanitario", "policia"),
        ),
        coordinacion_requerida=coordinacion_colaborativa(
            grupos_minimos=grupos_minimos,
            ventana_segundos=ventana_segundos,
        ),
    )


# ─── serializar_escenario ───────────────────────────────────────────────────

@pytest.mark.hito_3
class TestSerializarEscenario:
    """Verifica el serializador de un :class:`Escenario` aislado."""

    def test_individual_publico(self) -> None:
        escenario = _escenario_individual()
        resultado = serializar_escenario(escenario)
        assert resultado["id"] == "h3-e5-incendio"
        assert resultado["hito_evaluado"] == "H3-E5"
        assert resultado["modalidad"] == MODALIDAD_INDIVIDUAL
        assert resultado["es_colaborativo"] is False
        assert resultado["grupos_minimos"] == 1
        assert resultado["ventana_segundos"] is None
        assert resultado["procedencia"] == PROCEDENCIA_PUBLICA
        assert resultado["roles_requeridos"] == ["bomberos", "sanitario"]
        assert resultado["estados_finales_aceptables"] == [
            "resuelta", "parcial",
        ]

    def test_colaborativo(self) -> None:
        escenario = _escenario_colaborativo(
            grupos_minimos=3, ventana_segundos=8.0,
        )
        resultado = serializar_escenario(escenario)
        assert resultado["modalidad"] == MODALIDAD_COLABORATIVA
        assert resultado["es_colaborativo"] is True
        assert resultado["grupos_minimos"] == 3
        assert resultado["ventana_segundos"] == 8.0

    def test_texto_largo_se_recorta_con_elipsis(self) -> None:
        texto = "x" * (LONGITUD_PREVISUALIZACION_ALERTA + 50)
        escenario = _escenario_individual(alerta=texto)
        resultado = serializar_escenario(escenario)
        # El texto recortado debe terminar en "…" y la longitud
        # incluido el carácter de elipsis debe ser
        # LONGITUD_PREVISUALIZACION_ALERTA + 1.
        assert resultado["alerta_texto"].endswith("…")
        assert (
            len(resultado["alerta_texto"])
            == LONGITUD_PREVISUALIZACION_ALERTA + 1
        )

    def test_procedencia_examen_se_preserva(self) -> None:
        escenario = _escenario_individual(procedencia=PROCEDENCIA_EXAMEN)
        resultado = serializar_escenario(escenario)
        assert resultado["procedencia"] == PROCEDENCIA_EXAMEN


# ─── serializar_catalogos (agrupación por hito + cabecera del diálogo) ──────

@pytest.mark.hito_3
class TestSerializarCatalogos:
    """Verifica el serializador raíz del catálogo para el diálogo."""

    def test_estructura_basica_con_dos_catalogos(self) -> None:
        publicos = [
            _escenario_individual(
                id_="h1-e1-incendio-simple", hito="H1-E1",
            ),
            _escenario_individual(
                id_="h3-e5-incendio", hito="H3-E5",
            ),
        ]
        examen = [
            _escenario_individual(
                id_="h5-e1-secreto", hito="H5-E1",
                procedencia=PROCEDENCIA_EXAMEN,
            ),
        ]
        resultado = serializar_catalogos(
            escenarios_publicos=publicos,
            escenarios_examen=examen,
            grupos_publicos_inyectables=4,
        )
        assert resultado["publicos"]["total"] == 2
        assert resultado["examen"]["total"] == 1
        # El catálogo de examen no está vacío → la pestaña Modo
        # examen debe mostrarse en el frontend.
        assert resultado["modo_examen_activo"] is True
        assert resultado["grupos_publicos_inyectables"] == 4

    def test_modo_examen_inactivo_si_examen_vacio(self) -> None:
        resultado = serializar_catalogos(
            escenarios_publicos=[_escenario_individual()],
            escenarios_examen=[],
            grupos_publicos_inyectables=1,
        )
        assert resultado["modo_examen_activo"] is False
        assert resultado["examen"]["total"] == 0
        # El campo por_hito existe y está vacío para que el frontend
        # no tenga que comprobar la presencia de la clave.
        assert resultado["examen"]["por_hito"] == {}

    def test_agrupacion_por_hito_en_orden_lexicografico(self) -> None:
        publicos = [
            _escenario_individual(
                id_="h3-e5-incendio", hito="H3-E5",
            ),
            _escenario_individual(
                id_="h1-e2-inundacion", hito="H1-E2",
            ),
            _escenario_individual(
                id_="h1-e1-simple", hito="H1-E1",
            ),
        ]
        resultado = serializar_catalogos(
            escenarios_publicos=publicos,
            escenarios_examen=[],
            grupos_publicos_inyectables=1,
        )
        hitos = list(resultado["publicos"]["por_hito"].keys())
        assert hitos == ["H1-E1", "H1-E2", "H3-E5"]

    def test_dentro_de_cada_hito_los_escenarios_se_ordenan_por_id(self) -> None:
        publicos = [
            _escenario_individual(id_="b", hito="H1-E1"),
            _escenario_individual(id_="a", hito="H1-E1"),
            _escenario_individual(id_="c", hito="H1-E1"),
        ]
        resultado = serializar_catalogos(
            escenarios_publicos=publicos,
            escenarios_examen=[],
            grupos_publicos_inyectables=1,
        )
        ids = [e["id"] for e in resultado["publicos"]["por_hito"]["H1-E1"]]
        assert ids == ["a", "b", "c"]


# ─── resolver_escenario_por_id ──────────────────────────────────────────────

@pytest.mark.hito_3
class TestResolverEscenarioPorId:
    """`resolver_escenario_por_id` busca un escenario en una colección."""

    def test_devuelve_el_escenario_si_existe(self) -> None:
        e1 = _escenario_individual(id_="a")
        e2 = _escenario_individual(id_="b")
        encontrado = resolver_escenario_por_id([e1, e2], "b")
        assert encontrado is e2

    def test_devuelve_none_si_no_existe(self) -> None:
        encontrado = resolver_escenario_por_id(
            [_escenario_individual(id_="a")], "x",
        )
        assert encontrado is None


# ─── es_escenario_colaborativo ──────────────────────────────────────────────

@pytest.mark.hito_3
def test_es_escenario_colaborativo_detecta_la_modalidad() -> None:
    assert es_escenario_colaborativo(_escenario_colaborativo()) is True
    assert es_escenario_colaborativo(_escenario_individual()) is False
