"""Tests unitarios de las reglas de coherencia del catálogo (plan §8.5).

Cubren :func:`validar_escenario` para cada una de las reglas
documentadas en el plan y :func:`validar_unicidad_de_ids` para la
validación cruzada. Operan sobre diccionarios ya cargados (no
hablan con el disco) para no acoplarse al cargador.
"""

from copy import deepcopy

import pytest

from agente_profesor.dominio import (
    MODALIDAD_COLABORATIVA,
    PROCEDENCIA_EXAMEN,
    PROCEDENCIA_PUBLICA,
)
from agente_profesor.escenarios.validacion import (
    PATRON_HITO_EVALUADO,
    validar_escenario,
    validar_unicidad_de_ids,
)


# Plantilla mínima válida que las pruebas alteran campo a campo.
ESCENARIO_VALIDO_MINIMO: dict = {
    "id": "h3-e5-incendio",
    "hito_evaluado": "H3-E5",
    "descripcion": "Incendio con víctima",
    "alerta_emergencia": {
        "texto": "Incendio en la calle Mayor 14 con un vecino atrapado",
    },
    "criterio_aceptacion": {
        "estados_finales_aceptables": ["resuelta", "parcial"],
        "roles_requeridos": ["bomberos"],
        "acciones_requeridas": ["evaluar_situacion"],
    },
    "coordinacion_requerida": "individual",
}


def _escenario(**overrides) -> dict:
    """Devuelve la plantilla canónica con los overrides aplicados."""
    base = deepcopy(ESCENARIO_VALIDO_MINIMO)
    base.update(overrides)
    return base


@pytest.mark.hito_3
class TestEscenarioValido:
    """Verifica que la plantilla canónica pasa todas las reglas."""

    def test_la_plantilla_canonica_se_carga_sin_errores(self) -> None:
        resultado = validar_escenario(
            _escenario(),
            ruta_fichero="/tmp/h3_e5_incendio_con_victima.yaml",
        )
        assert not resultado.tiene_errores
        assert resultado.escenario is not None
        assert resultado.escenario.id == "h3-e5-incendio"
        assert resultado.escenario.procedencia == PROCEDENCIA_PUBLICA
        assert resultado.escenario.hito_evaluado == "H3-E5"


@pytest.mark.hito_3
class TestReglaIdObligatorio:
    """Regla 1 del §8.5: `id` no vacío."""

    @pytest.mark.parametrize("valor_invalido", [None, "", "   ", 42, []])
    def test_id_invalido_provoca_error_critico(self, valor_invalido) -> None:
        resultado = validar_escenario(
            _escenario(id=valor_invalido),
            ruta_fichero="/tmp/x.yaml",
        )
        assert resultado.tiene_errores
        assert resultado.escenario is None


@pytest.mark.hito_3
class TestReglaHitoEvaluado:
    """Regla 2 del §8.5: `hito_evaluado` respeta el patrón."""

    @pytest.mark.parametrize("valor_valido", ["H1-E1", "H10-E25", "H3-E5"])
    def test_patron_valido_se_acepta(self, valor_valido) -> None:
        resultado = validar_escenario(
            _escenario(hito_evaluado=valor_valido),
            ruta_fichero=f"/tmp/{valor_valido.lower().replace('-', '_')}_x.yaml",
        )
        assert not resultado.tiene_errores

    @pytest.mark.parametrize(
        "valor_invalido", ["", "H-CONC-03", "h3-e5", "Hito3", "H1", "E1"],
    )
    def test_patron_invalido_provoca_error_critico(self, valor_invalido) -> None:
        resultado = validar_escenario(
            _escenario(hito_evaluado=valor_invalido),
            ruta_fichero="/tmp/x.yaml",
        )
        assert resultado.tiene_errores


@pytest.mark.hito_3
class TestReglaDescripcion:
    """Regla 3 del §8.5: descripción no vacía."""

    @pytest.mark.parametrize("valor_invalido", ["", "   ", None])
    def test_descripcion_vacia_provoca_error(self, valor_invalido) -> None:
        resultado = validar_escenario(
            _escenario(descripcion=valor_invalido),
            ruta_fichero="/tmp/h3_e5_x.yaml",
        )
        assert resultado.tiene_errores


@pytest.mark.hito_3
class TestReglaAlertaEmergenciaTexto:
    """Regla 4 del §8.5: texto de la alerta con longitud mínima."""

    def test_texto_corto_provoca_error(self) -> None:
        resultado = validar_escenario(
            _escenario(alerta_emergencia={"texto": "ok"}),
            ruta_fichero="/tmp/h3_e5_x.yaml",
        )
        assert resultado.tiene_errores

    def test_texto_ausente_provoca_error(self) -> None:
        resultado = validar_escenario(
            _escenario(alerta_emergencia={}),
            ruta_fichero="/tmp/h3_e5_x.yaml",
        )
        assert resultado.tiene_errores

    def test_alerta_emergencia_que_no_es_dict_provoca_error(self) -> None:
        resultado = validar_escenario(
            _escenario(alerta_emergencia="no soy un dict"),
            ruta_fichero="/tmp/h3_e5_x.yaml",
        )
        assert resultado.tiene_errores


@pytest.mark.hito_3
class TestReglaCoordinacionRequerida:
    """Regla 5 del §8.5: coordinación individual vs colaborativa coherente."""

    def test_individual_explicito_se_acepta(self) -> None:
        resultado = validar_escenario(
            _escenario(coordinacion_requerida="individual"),
            ruta_fichero="/tmp/h3_e5_x.yaml",
        )
        assert not resultado.tiene_errores

    def test_colaborativa_canonica_se_acepta(self) -> None:
        resultado = validar_escenario(
            _escenario(coordinacion_requerida={
                "modalidad": MODALIDAD_COLABORATIVA,
                "grupos_minimos": 2,
                "ventana_segundos": 10,
            }),
            ruta_fichero="/tmp/h5_e1_x.yaml",
        )
        assert not resultado.tiene_errores
        assert resultado.escenario is not None
        assert resultado.escenario.coordinacion_requerida.es_colaborativa
        assert resultado.escenario.coordinacion_requerida.grupos_minimos == 2

    def test_colaborativa_con_un_solo_grupo_minimo_es_error(self) -> None:
        resultado = validar_escenario(
            _escenario(coordinacion_requerida={
                "modalidad": MODALIDAD_COLABORATIVA,
                "grupos_minimos": 1,
                "ventana_segundos": 5,
            }),
            ruta_fichero="/tmp/h5_e1_x.yaml",
        )
        assert resultado.tiene_errores

    def test_ventana_fuera_de_rango_es_error(self) -> None:
        resultado = validar_escenario(
            _escenario(coordinacion_requerida={
                "modalidad": MODALIDAD_COLABORATIVA,
                "grupos_minimos": 2,
                "ventana_segundos": 120,  # > 60 s
            }),
            ruta_fichero="/tmp/h5_e1_x.yaml",
        )
        assert resultado.tiene_errores

    def test_modalidad_inventada_es_error(self) -> None:
        resultado = validar_escenario(
            _escenario(coordinacion_requerida={"modalidad": "mixta"}),
            ruta_fichero="/tmp/h3_e5_x.yaml",
        )
        assert resultado.tiene_errores


@pytest.mark.hito_3
class TestReglaCriterioAceptacion:
    """Regla 6 del §8.5: criterio aplicable y consistente."""

    def test_estados_finales_aceptables_no_vacios(self) -> None:
        resultado = validar_escenario(
            _escenario(criterio_aceptacion={
                "estados_finales_aceptables": [],
            }),
            ruta_fichero="/tmp/h3_e5_x.yaml",
        )
        assert resultado.tiene_errores

    def test_estado_final_inventado_es_error(self) -> None:
        resultado = validar_escenario(
            _escenario(criterio_aceptacion={
                "estados_finales_aceptables": ["resuelta_a_medias"],
            }),
            ruta_fichero="/tmp/h3_e5_x.yaml",
        )
        assert resultado.tiene_errores

    def test_rol_invalido_en_criterio_es_error(self) -> None:
        resultado = validar_escenario(
            _escenario(criterio_aceptacion={
                "estados_finales_aceptables": ["resuelta"],
                "roles_requeridos": ["guardia_civil"],
            }),
            ruta_fichero="/tmp/h3_e5_x.yaml",
        )
        assert resultado.tiene_errores

    def test_accion_que_no_es_snake_case_es_error(self) -> None:
        resultado = validar_escenario(
            _escenario(criterio_aceptacion={
                "estados_finales_aceptables": ["resuelta"],
                "acciones_requeridas": ["EvaluarSituacion"],
            }),
            ruta_fichero="/tmp/h3_e5_x.yaml",
        )
        assert resultado.tiene_errores


@pytest.mark.hito_3
class TestReglaConvencionNombreFichero:
    """Regla 7a del §8.5: el aviso (no crítico) si no se respeta la convención."""

    def test_nombre_fichero_canonico_no_produce_avisos(self) -> None:
        resultado = validar_escenario(
            _escenario(),
            ruta_fichero="/tmp/h3_e5_incendio_con_victima.yaml",
        )
        assert resultado.avisos == []

    def test_nombre_fichero_sin_convencion_produce_un_aviso_no_critico(self) -> None:
        resultado = validar_escenario(
            _escenario(),
            ruta_fichero="/tmp/incendio.yaml",
        )
        # No es error crítico:
        assert not resultado.tiene_errores
        assert resultado.escenario is not None
        # Pero sí aviso:
        assert len(resultado.avisos) == 1
        assert "convención" in resultado.avisos[0].mensaje or \
               "convencion" in resultado.avisos[0].mensaje.lower()


@pytest.mark.hito_3
class TestProcedencia:
    """Verifica que el cargador puede marcar la procedencia."""

    def test_marcar_procedencia_examen(self) -> None:
        resultado = validar_escenario(
            _escenario(),
            ruta_fichero="/tmp/h3_e5_x.yaml",
            procedencia=PROCEDENCIA_EXAMEN,
        )
        assert resultado.escenario is not None
        assert resultado.escenario.procedencia == PROCEDENCIA_EXAMEN


@pytest.mark.hito_3
class TestValidarUnicidadDeIds:
    """Validación cruzada: dos escenarios con el mismo `id` chocan."""

    def test_ids_unicos_no_producen_problemas(self) -> None:
        e1 = validar_escenario(
            _escenario(id="a"),
            ruta_fichero="/tmp/a.yaml",
        ).escenario
        e2 = validar_escenario(
            _escenario(id="b"),
            ruta_fichero="/tmp/b.yaml",
        ).escenario
        assert e1 is not None and e2 is not None
        problemas = validar_unicidad_de_ids([e1, e2])
        assert problemas == []

    def test_id_duplicado_produce_un_problema_critico(self) -> None:
        e1 = validar_escenario(
            _escenario(id="x"),
            ruta_fichero="/tmp/a.yaml",
        ).escenario
        e2 = validar_escenario(
            _escenario(id="x"),
            ruta_fichero="/tmp/b.yaml",
        ).escenario
        assert e1 is not None and e2 is not None
        problemas = validar_unicidad_de_ids([e1, e2])
        assert len(problemas) == 1
        assert problemas[0].critico
        assert "/tmp/b.yaml" == problemas[0].fichero  # el segundo es el descartado
