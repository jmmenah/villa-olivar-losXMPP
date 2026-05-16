"""Tests unitarios del modelo de dominio ``GrupoEvaluado``.

Verifican el comportamiento de las dos funciones puras del módulo
(:func:`deducir_roles_privados_esperados` y
:func:`determinar_presencia`) y la consistencia de las constantes
del vocabulario de roles, sin tocar HTTP ni el reloj externo.

La cobertura está alineada con la fase **F1** del plan
(`docs/agente_profesor/plan_adaptacion_nivel3.md` §12): el
descubrimiento de grupos se apoya íntegramente en estas funciones
para decidir el indicador de presencia y la composición pública /
privada de cada grupo descubierto.
"""

from datetime import datetime, timezone

import pytest

from agente_profesor.dominio import (
    AgentePublico,
    EstadoObservado,
    GrupoEvaluado,
    PresenciaRegistro,
    ROL_CENTRALITA,
    ROLES_ESPECIALISTAS,
    deducir_roles_privados_esperados,
    determinar_presencia,
)


# Instante fijo reutilizable. Cuando un test necesita varios
# instantes distintos, los construye con timedelta sobre éste.
INSTANTE_FIJO = datetime(2026, 5, 30, 17, 32, 11, tzinfo=timezone.utc)


@pytest.mark.hito_1
class TestVocabularioDeRoles:
    """Verifica las constantes del vocabulario y su coherencia con el contrato."""

    def test_la_centralita_no_aparece_entre_los_especialistas(self) -> None:
        """`ROL_CENTRALITA` se trata aparte de los cuatro especialistas."""
        assert ROL_CENTRALITA not in ROLES_ESPECIALISTAS

    def test_los_cuatro_especialistas_estan_completos(self) -> None:
        """El vocabulario alinea con el catálogo del registro REST."""
        assert set(ROLES_ESPECIALISTAS) == {
            "bomberos", "sanitario", "policia", "municipal",
        }

    def test_los_roles_estan_en_orden_canonico(self) -> None:
        """El orden de `ROLES_ESPECIALISTAS` es estable y pedagógico."""
        # La estabilidad importa porque las trazas y la composición
        # pública usan este orden para listar roles esperados.
        assert ROLES_ESPECIALISTAS == (
            "bomberos", "sanitario", "policia", "municipal",
        )


@pytest.mark.hito_1
class TestPresenciaRegistro:
    """Verifica el enumerado de presencia."""

    def test_los_tres_valores_son_los_esperados(self) -> None:
        """Solo hay tres estados: activo, parcial y ausente."""
        assert {valor.value for valor in PresenciaRegistro} == {
            "activo", "parcial", "ausente",
        }

    def test_el_enum_es_serializable_como_cadena(self) -> None:
        """El enum hereda de `str` para serializarse trivialmente."""
        assert PresenciaRegistro.ACTIVO == "activo"
        assert str(PresenciaRegistro.PARCIAL.value) == "parcial"


@pytest.mark.hito_2
class TestEstadoObservado:
    """Verifica el enumerado de estado observado por el sondeo A2A (F2)."""

    def test_los_cuatro_valores_son_los_esperados(self) -> None:
        """`SIN_SONDEAR` distingue 'no probado aún' de los demás."""
        assert {valor.value for valor in EstadoObservado} == {
            "operativo", "degradado", "no_responde", "sin_sondear",
        }

    def test_el_enum_es_serializable_como_cadena(self) -> None:
        """El enum hereda de `str` para serializarse en JSON sin ceremonia."""
        assert EstadoObservado.OPERATIVO == "operativo"
        assert EstadoObservado.NO_RESPONDE.value == "no_responde"


@pytest.mark.hito_1
class TestDeducirRolesPrivadosEsperados:
    """Verifica la deducción de roles privados a partir de la composición observada."""

    def test_composicion_canonica_devuelve_los_dos_restantes(self) -> None:
        """Si el grupo expone Bomberos y Sanitario, los privados son Policía y Municipal."""
        privados = deducir_roles_privados_esperados(
            ["bomberos", "sanitario"],
        )
        assert privados == ["policia", "municipal"]

    def test_orden_canonico_independiente_del_orden_de_entrada(self) -> None:
        """El orden de la lista devuelta es el de `ROLES_ESPECIALISTAS`."""
        privados = deducir_roles_privados_esperados(
            ["sanitario", "bomberos"],
        )
        assert privados == ["policia", "municipal"]

    def test_centralita_en_la_entrada_se_ignora(self) -> None:
        """La Centralita no es especialista y no entra en la deducción."""
        privados = deducir_roles_privados_esperados(
            ["centralita", "bomberos", "sanitario"],
        )
        assert privados == ["policia", "municipal"]

    def test_sin_publicos_devuelve_los_cuatro_roles(self) -> None:
        """Si no se ha observado ningún especialista, los cuatro son candidatos a privados."""
        assert deducir_roles_privados_esperados([]) == list(ROLES_ESPECIALISTAS)

    def test_los_cuatro_publicos_devuelve_lista_vacia(self) -> None:
        """Caso patológico: si los cuatro son públicos, no quedan privados."""
        privados = deducir_roles_privados_esperados(
            list(ROLES_ESPECIALISTAS),
        )
        assert privados == []

    def test_rol_no_canonico_se_ignora(self) -> None:
        """Un rol inventado no afecta a la deducción de privados."""
        privados = deducir_roles_privados_esperados(
            ["bomberos", "rol_inventado"],
        )
        # 'rol_inventado' no está en ROLES_ESPECIALISTAS, así que
        # los restantes son los tres canónicos no observados.
        assert privados == ["sanitario", "policia", "municipal"]


@pytest.mark.hito_1
class TestDeterminarPresencia:
    """Verifica la regla de presencia centrada en la Centralita (plan §7.2)."""

    def test_centralita_ausente_implica_ausente(self) -> None:
        """Sin Centralita, el grupo no es inyectable: AUSENTE absoluto."""
        presencia = determinar_presencia(
            centralita_en_registro=False,
            publicos_esperados_observados=2,
            total_publicos_esperados=2,
        )
        assert presencia == PresenciaRegistro.AUSENTE

    def test_centralita_y_todos_los_publicos_implica_activo(self) -> None:
        """Centralita + todos los especialistas esperados → ACTIVO."""
        presencia = determinar_presencia(
            centralita_en_registro=True,
            publicos_esperados_observados=2,
            total_publicos_esperados=2,
        )
        assert presencia == PresenciaRegistro.ACTIVO

    def test_centralita_pero_un_especialista_caido_implica_parcial(self) -> None:
        """Centralita + algún especialista esperado caído → PARCIAL."""
        presencia = determinar_presencia(
            centralita_en_registro=True,
            publicos_esperados_observados=1,
            total_publicos_esperados=2,
        )
        assert presencia == PresenciaRegistro.PARCIAL

    def test_centralita_pero_dos_especialistas_caidos_implica_parcial(self) -> None:
        """Si la Centralita responde pero faltan los dos especialistas: sigue PARCIAL."""
        # Importante: la regla NO degrada a AUSENTE por falta de
        # especialistas. La Centralita basta para que el grupo sea
        # inyectable.
        presencia = determinar_presencia(
            centralita_en_registro=True,
            publicos_esperados_observados=0,
            total_publicos_esperados=2,
        )
        assert presencia == PresenciaRegistro.PARCIAL

    def test_centralita_y_sin_especialistas_esperados_implica_activo(self) -> None:
        """Grupo recién descubierto sin especialistas declarados aún: ACTIVO."""
        # Caso de la primera ronda en la que solo se ha visto la
        # Centralita y todavía no hay base de comparación.
        presencia = determinar_presencia(
            centralita_en_registro=True,
            publicos_esperados_observados=0,
            total_publicos_esperados=0,
        )
        assert presencia == PresenciaRegistro.ACTIVO

    def test_observados_superior_a_esperados_no_baja_a_parcial(self) -> None:
        """Caso patológico (más públicos de los esperados) no rompe la regla."""
        presencia = determinar_presencia(
            centralita_en_registro=True,
            publicos_esperados_observados=3,
            total_publicos_esperados=2,
        )
        assert presencia == PresenciaRegistro.ACTIVO


@pytest.mark.hito_1
class TestConstruccionDeDataclasses:
    """Verifica que las dataclasses respetan sus contratos básicos."""

    def test_agente_publico_admite_los_campos_obligatorios(self) -> None:
        """`AgentePublico` se construye con los cinco campos requeridos."""
        agente = AgentePublico(
            rol="centralita",
            url_a2a="http://192.168.1.10:8110",
            agente_id="centralita-fenix-1",
            instante_primer_descubrimiento=INSTANTE_FIJO,
            instante_ultima_presencia=INSTANTE_FIJO,
        )
        assert agente.rol == "centralita"
        assert agente.url_a2a.endswith(":8110")
        assert agente.agente_id == "centralita-fenix-1"

    def test_agente_publico_arranca_sin_sondear(self) -> None:
        """Al crear un `AgentePublico` solo con campos de F1, `estado_observado` es SIN_SONDEAR."""
        # El bloque de F1 (descubrimiento) crea el agente; la
        # tarea de F2 (sondeo) lo actualiza más tarde. Antes de
        # que F2 haya pasado, el estado debe ser SIN_SONDEAR para
        # que el panel distinga "no probado aún" de "no responde".
        agente = AgentePublico(
            rol="bomberos",
            url_a2a="http://192.168.1.11:8111",
            agente_id="bomberos-fenix-1",
            instante_primer_descubrimiento=INSTANTE_FIJO,
            instante_ultima_presencia=INSTANTE_FIJO,
        )
        assert agente.estado_observado is EstadoObservado.SIN_SONDEAR
        assert agente.ultima_observacion is None
        assert agente.detalle_estado == ""
        assert agente.emergencia_actual is None

    def test_grupo_evaluado_admite_listas_vacias_por_defecto(self) -> None:
        """Los campos `publicos` y `roles_privados_esperados` son `list` vacías."""
        grupo = GrupoEvaluado(
            id_grupo="fenix",
            nombre="Equipo Fénix",
            url_centralita="http://192.168.1.10:8110",
            presencia_en_registro=PresenciaRegistro.ACTIVO,
            instante_primer_descubrimiento=INSTANTE_FIJO,
            instante_ultima_presencia=INSTANTE_FIJO,
        )
        assert grupo.publicos == []
        assert grupo.roles_privados_esperados == []

    def test_dos_grupos_no_comparten_listas_por_defecto(self) -> None:
        """Las listas por defecto son distintas (uso de `default_factory`)."""
        # Si fueran un default mutable compartido entre instancias
        # (clásico antipatrón de Python), añadir a una lo añadiría a
        # la otra. Verificamos que NO ocurre.
        grupo1 = GrupoEvaluado(
            id_grupo="g1", nombre="Grupo 1",
            url_centralita="http://localhost:1",
            presencia_en_registro=PresenciaRegistro.ACTIVO,
            instante_primer_descubrimiento=INSTANTE_FIJO,
            instante_ultima_presencia=INSTANTE_FIJO,
        )
        grupo2 = GrupoEvaluado(
            id_grupo="g2", nombre="Grupo 2",
            url_centralita="http://localhost:2",
            presencia_en_registro=PresenciaRegistro.ACTIVO,
            instante_primer_descubrimiento=INSTANTE_FIJO,
            instante_ultima_presencia=INSTANTE_FIJO,
        )
        grupo1.publicos.append(AgentePublico(
            rol="bomberos", url_a2a="http://x",
            agente_id="b", instante_primer_descubrimiento=INSTANTE_FIJO,
            instante_ultima_presencia=INSTANTE_FIJO,
        ))
        assert grupo2.publicos == []
