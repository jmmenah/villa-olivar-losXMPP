"""Tests del serializador del estado N3 para el panel (fase F4).

Verifican :mod:`agente_profesor.web.serializacion_n3`, que traduce el
catálogo ``dict[str, GrupoEvaluado]`` del supervisor a la estructura
plana que la barra lateral, la cabecera de cada grupo y la pestaña
*Estados de agentes* consumen.

El serializador es **puro** (sin HTTP ni reloj), así que los tests
inyectan datos sintéticos y comparan la salida con literales.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from agente_profesor.dominio import (
    AgentePublico,
    EstadoObservado,
    GrupoEvaluado,
    PresenciaRegistro,
    ROL_CENTRALITA,
)
from agente_profesor.web.serializacion_n3 import (
    ESTADOS_SEGUIMIENTO_KO,
    ESTADOS_SEGUIMIENTO_OK,
    TOTAL_PUBLICOS_ESPERADOS_POR_GRUPO,
    serializar_grupo,
    serializar_grupos_y_estados,
    serializar_publico,
)


# ─── Datos sintéticos reutilizables ─────────────────────────────────────────

INSTANTE_T0 = datetime(2026, 5, 16, 17, 32, 11, tzinfo=timezone.utc)
INSTANTE_T1 = INSTANTE_T0 + timedelta(seconds=30)


def _construir_publico(
    *,
    rol: str,
    agente_id: str = "id-fenix-centralita",
    url: str = "http://192.168.1.10:8110",
    estado: EstadoObservado = EstadoObservado.OPERATIVO,
    detalle: str = "libre",
    emergencia: str | None = None,
    instante_primer: datetime = INSTANTE_T0,
    instante_ultima: datetime = INSTANTE_T1,
) -> AgentePublico:
    return AgentePublico(
        rol=rol,
        url_a2a=url,
        agente_id=agente_id,
        instante_primer_descubrimiento=instante_primer,
        instante_ultima_presencia=instante_ultima,
        estado_observado=estado,
        ultima_observacion=instante_ultima,
        detalle_estado=detalle,
        emergencia_actual=emergencia,
    )


def _construir_grupo_completo(
    *,
    id_grupo: str = "fenix",
    nombre: str = "Fenix",
    presencia: PresenciaRegistro = PresenciaRegistro.ACTIVO,
    publicos: list[AgentePublico] | None = None,
) -> GrupoEvaluado:
    if publicos is None:
        publicos = [
            _construir_publico(rol=ROL_CENTRALITA),
            _construir_publico(
                rol="bomberos", agente_id="id-fenix-bomberos",
                url="http://192.168.1.10:8111",
            ),
            _construir_publico(
                rol="sanitario", agente_id="id-fenix-sanitario",
                url="http://192.168.1.10:8112",
            ),
        ]
    return GrupoEvaluado(
        id_grupo=id_grupo,
        nombre=nombre,
        url_centralita="http://192.168.1.10:8110",
        presencia_en_registro=presencia,
        instante_primer_descubrimiento=INSTANTE_T0,
        instante_ultima_presencia=INSTANTE_T1,
        publicos=publicos,
        roles_privados_esperados=["policia", "municipal"],
    )


# ─── serializar_publico ─────────────────────────────────────────────────────

@pytest.mark.hito_3
class TestSerializarPublico:
    """Verifica el serializador de un :class:`AgentePublico` solo."""

    def test_centralita_operativa(self) -> None:
        publico = _construir_publico(rol=ROL_CENTRALITA)
        resultado = serializar_publico("fenix", publico)
        assert resultado["grupo"] == "fenix"
        assert resultado["rol"] == "centralita"
        assert resultado["agente_id"] == "id-fenix-centralita"
        assert resultado["url_a2a"] == "http://192.168.1.10:8110"
        assert resultado["estado_observado"] == "operativo"
        assert resultado["detalle_estado"] == "libre"
        assert resultado["emergencia_actual"] is None
        assert resultado["ultima_observacion"] == INSTANTE_T1.isoformat()

    def test_publico_sin_sondear_no_tiene_ultima_observacion(self) -> None:
        publico = AgentePublico(
            rol="bomberos",
            url_a2a="http://x",
            agente_id="id-x",
            instante_primer_descubrimiento=INSTANTE_T0,
            instante_ultima_presencia=INSTANTE_T0,
            estado_observado=EstadoObservado.SIN_SONDEAR,
            ultima_observacion=None,
            detalle_estado="",
        )
        resultado = serializar_publico("fenix", publico)
        assert resultado["estado_observado"] == "sin_sondear"
        assert resultado["ultima_observacion"] == ""


# ─── serializar_grupo ───────────────────────────────────────────────────────

@pytest.mark.hito_3
class TestSerializarGrupo:
    """Verifica el serializador de un :class:`GrupoEvaluado` con seguimientos."""

    def test_grupo_activo_es_inyectable(self) -> None:
        grupo = _construir_grupo_completo()
        resultado = serializar_grupo(grupo, seguimientos=[])
        assert resultado["id"] == "fenix"
        assert resultado["nombre"] == "Fenix"
        assert resultado["presencia"] == "activo"
        assert resultado["inyectable"] is True
        assert resultado["rol_caido"] is None

    def test_grupo_ausente_no_es_inyectable(self) -> None:
        grupo = _construir_grupo_completo(
            presencia=PresenciaRegistro.AUSENTE,
        )
        resultado = serializar_grupo(grupo, seguimientos=[])
        assert resultado["presencia"] == "ausente"
        assert resultado["inyectable"] is False

    def test_grupo_parcial_sigue_siendo_inyectable(self) -> None:
        grupo = _construir_grupo_completo(
            presencia=PresenciaRegistro.PARCIAL,
        )
        resultado = serializar_grupo(grupo, seguimientos=[])
        assert resultado["presencia"] == "parcial"
        assert resultado["inyectable"] is True

    def test_composicion_publica_observada_ordenada(self) -> None:
        publicos = [
            _construir_publico(rol="sanitario"),
            _construir_publico(rol=ROL_CENTRALITA),
            _construir_publico(rol="bomberos"),
        ]
        grupo = _construir_grupo_completo(publicos=publicos)
        resultado = serializar_grupo(grupo, seguimientos=[])
        assert resultado["composicion_publica_observada"] == [
            "centralita", "bomberos", "sanitario",
        ]

    def test_roles_privados_esperados_son_los_no_publicos(self) -> None:
        grupo = _construir_grupo_completo()  # publicos: centralita+bomberos+sanitario
        resultado = serializar_grupo(grupo, seguimientos=[])
        # Los privados esperados son los dos especialistas que faltan:
        assert resultado["roles_privados_esperados"] == [
            "policia", "municipal",
        ]

    def test_contadores_de_publicos(self) -> None:
        publicos = [
            _construir_publico(
                rol=ROL_CENTRALITA, estado=EstadoObservado.OPERATIVO,
            ),
            _construir_publico(
                rol="bomberos", estado=EstadoObservado.OPERATIVO,
            ),
            _construir_publico(
                rol="sanitario", estado=EstadoObservado.NO_RESPONDE,
            ),
        ]
        grupo = _construir_grupo_completo(publicos=publicos)
        resultado = serializar_grupo(grupo, seguimientos=[])
        assert resultado["publicos_descubiertos"] == 3
        assert resultado["publicos_operativos"] == 2
        assert resultado["publicos_esperados"] == (
            TOTAL_PUBLICOS_ESPERADOS_POR_GRUPO
        )

    def test_rol_caido_se_detecta_si_es_un_unico_especialista(self) -> None:
        publicos = [
            _construir_publico(
                rol=ROL_CENTRALITA, estado=EstadoObservado.OPERATIVO,
            ),
            _construir_publico(
                rol="bomberos", estado=EstadoObservado.OPERATIVO,
            ),
            _construir_publico(
                rol="sanitario", estado=EstadoObservado.NO_RESPONDE,
            ),
        ]
        grupo = _construir_grupo_completo(
            presencia=PresenciaRegistro.PARCIAL, publicos=publicos,
        )
        resultado = serializar_grupo(grupo, seguimientos=[])
        assert resultado["rol_caido"] == "sanitario"

    def test_rol_caido_no_aplica_si_la_presencia_es_activa(self) -> None:
        grupo = _construir_grupo_completo(
            presencia=PresenciaRegistro.ACTIVO,
        )
        resultado = serializar_grupo(grupo, seguimientos=[])
        assert resultado["rol_caido"] is None

    def test_rol_caido_es_none_si_caen_varios(self) -> None:
        publicos = [
            _construir_publico(rol=ROL_CENTRALITA),
            _construir_publico(
                rol="bomberos", estado=EstadoObservado.NO_RESPONDE,
            ),
            _construir_publico(
                rol="sanitario", estado=EstadoObservado.NO_RESPONDE,
            ),
        ]
        grupo = _construir_grupo_completo(
            presencia=PresenciaRegistro.PARCIAL, publicos=publicos,
        )
        resultado = serializar_grupo(grupo, seguimientos=[])
        assert resultado["rol_caido"] is None


# ─── Contadores de seguimientos ─────────────────────────────────────────────

@pytest.mark.hito_3
class TestContadoresSeguimientos:
    """`serializar_grupo` cuenta seguimientos del grupo activo."""

    def _segs(
        self, grupo: str, estados: list[str],
    ) -> list[dict]:
        return [
            {"id_emergencia": f"e{i}", "grupo": grupo, "estado": estado}
            for i, estado in enumerate(estados)
        ]

    def test_cuenta_total_ok_y_ko_de_los_seguimientos_del_grupo(
        self,
    ) -> None:
        grupo = _construir_grupo_completo(id_grupo="fenix")
        seguimientos = (
            self._segs("fenix", ["RESUELTO", "RESUELTO", "TIMEOUT"])
            + self._segs("ave", ["RESUELTO"])  # Estos no cuentan
        )
        resultado = serializar_grupo(grupo, seguimientos)
        assert resultado["seguimientos_total"] == 3
        assert resultado["seguimientos_ok"] == 2
        assert resultado["seguimientos_ko"] == 1

    def test_incompleto_cuenta_como_ko(self) -> None:
        grupo = _construir_grupo_completo(id_grupo="fenix")
        seguimientos = self._segs("fenix", ["INCOMPLETO"])
        resultado = serializar_grupo(grupo, seguimientos)
        assert resultado["seguimientos_ok"] == 0
        assert resultado["seguimientos_ko"] == 1

    def test_estados_constantes_no_se_solapan(self) -> None:
        """OK y KO deben ser disyuntos: ningún estado cuenta dos veces."""
        assert ESTADOS_SEGUIMIENTO_OK.isdisjoint(ESTADOS_SEGUIMIENTO_KO)


# ─── serializar_grupos_y_estados ────────────────────────────────────────────

@pytest.mark.hito_3
class TestSerializarGruposYEstados:
    """Verifica el serializador raíz que el handler invoca."""

    def test_grupos_en_orden_lexicografico_por_id(self) -> None:
        catalogo = {
            "zafir": _construir_grupo_completo(
                id_grupo="zafir", nombre="Zafir",
            ),
            "ave": _construir_grupo_completo(
                id_grupo="ave", nombre="Ave",
            ),
            "fenix": _construir_grupo_completo(
                id_grupo="fenix", nombre="Fenix",
            ),
        }
        resultado = serializar_grupos_y_estados(catalogo, seguimientos=[])
        ids = [grupo["id"] for grupo in resultado["grupos"]]
        assert ids == ["ave", "fenix", "zafir"]

    def test_estados_agentes_incluye_solo_publicos_y_en_orden(self) -> None:
        catalogo = {"fenix": _construir_grupo_completo()}
        resultado = serializar_grupos_y_estados(catalogo, seguimientos=[])
        roles = [e["rol"] for e in resultado["estados_agentes"]]
        # Primero la Centralita, luego bomberos y sanitario en orden canónico:
        assert roles == ["centralita", "bomberos", "sanitario"]
        # Todos los registros enlazan al grupo correcto:
        for entrada in resultado["estados_agentes"]:
            assert entrada["grupo"] == "fenix"

    def test_estados_agentes_no_incluye_privados(self) -> None:
        """Los roles privados solo viven en la cabecera, no en *Estados*."""
        catalogo = {"fenix": _construir_grupo_completo()}
        resultado = serializar_grupos_y_estados(catalogo, seguimientos=[])
        roles = {e["rol"] for e in resultado["estados_agentes"]}
        # Aunque el grupo declara privados esperados (policia, municipal),
        # no aparecen en `estados_agentes` porque solo se sondean los públicos.
        assert "policia" not in roles
        assert "municipal" not in roles

    def test_grupos_ausentes_se_conservan_en_la_salida(self) -> None:
        """La regla acumulativa del §7.2: AUSENTE no se borra del sidebar."""
        catalogo = {
            "fenix": _construir_grupo_completo(
                presencia=PresenciaRegistro.AUSENTE, publicos=[],
            ),
        }
        resultado = serializar_grupos_y_estados(catalogo, seguimientos=[])
        assert len(resultado["grupos"]) == 1
        assert resultado["grupos"][0]["presencia"] == "ausente"
        assert resultado["grupos"][0]["inyectable"] is False

    def test_es_pura_dos_llamadas_misma_entrada_misma_salida(self) -> None:
        catalogo = {"fenix": _construir_grupo_completo()}
        primera = serializar_grupos_y_estados(catalogo, seguimientos=[])
        segunda = serializar_grupos_y_estados(catalogo, seguimientos=[])
        assert primera == segunda
