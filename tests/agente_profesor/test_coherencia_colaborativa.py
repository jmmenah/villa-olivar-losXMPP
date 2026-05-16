"""Tests de la métrica de coherencia colaborativa (fase F5).

Verifican :mod:`agente_profesor.web.coherencia_colaborativa`, que
calcula la métrica de *resolución uniforme* sobre los lotes
colaborativos generados por el orquestador de F3.

Los tests inyectan diccionarios sintéticos con la forma que produce
:meth:`Seguimiento.a_dict`. Como el módulo es puro, los tests pueden
construir los lotes directamente y comparar la salida con literales,
sin invocar al orquestador real.
"""

from __future__ import annotations

import pytest

from agente_profesor.web.coherencia_colaborativa import (
    COHERENCIA_INCOHERENTE,
    COHERENCIA_PARCIAL,
    COHERENCIA_UNIFORME,
    TAMANO_MINIMO_LOTE_COLABORATIVO,
    agrupar_lotes_colaborativos,
    calcular_coherencia_lote,
)


# ─── Fábrica de seguimientos sintéticos ─────────────────────────────────────

def _seguimiento(
    *,
    id_emergencia: str,
    grupo: str,
    estado_final: str = "resuelta",
    estado: str = "RESUELTO",
    es_colaborativo: bool = True,
    roles_traza: tuple[str, ...] = ("bomberos", "sanitario"),
) -> dict:
    traza = [
        {"rol": rol, "accion": "evaluar_situacion"}
        for rol in roles_traza
    ]
    informe = (
        {"estado_final": estado_final} if estado_final is not None else None
    )
    return {
        "id_emergencia": id_emergencia,
        "grupo": grupo,
        "estado": estado,
        "es_colaborativo": es_colaborativo,
        "traza_participacion": traza,
        "informe": informe,
    }


# ─── agrupar_lotes_colaborativos ────────────────────────────────────────────

@pytest.mark.hito_3
class TestAgruparLotes:
    """Verifica `agrupar_lotes_colaborativos`."""

    def test_agrupa_por_id_emergencia(self) -> None:
        seguimientos = [
            _seguimiento(id_emergencia="L1", grupo="fenix"),
            _seguimiento(id_emergencia="L1", grupo="ave"),
            _seguimiento(id_emergencia="L2", grupo="zafir"),
            _seguimiento(id_emergencia="L2", grupo="lince"),
        ]
        lotes = agrupar_lotes_colaborativos(seguimientos)
        assert set(lotes.keys()) == {"L1", "L2"}
        assert {s["grupo"] for s in lotes["L1"]} == {"fenix", "ave"}

    def test_excluye_individuales(self) -> None:
        seguimientos = [
            _seguimiento(
                id_emergencia="A", grupo="fenix",
                es_colaborativo=False,
            ),
            _seguimiento(id_emergencia="B", grupo="fenix"),
            _seguimiento(id_emergencia="B", grupo="ave"),
        ]
        lotes = agrupar_lotes_colaborativos(seguimientos)
        assert set(lotes.keys()) == {"B"}

    def test_descartar_lotes_con_un_solo_seguimiento(self) -> None:
        """Un escenario colaborativo requiere ≥2 destinatarios."""
        seguimientos = [
            _seguimiento(id_emergencia="solo", grupo="fenix"),
        ]
        lotes = agrupar_lotes_colaborativos(seguimientos)
        assert lotes == {}

    def test_constante_minimo_lote(self) -> None:
        assert TAMANO_MINIMO_LOTE_COLABORATIVO == 2


# ─── calcular_coherencia_lote ───────────────────────────────────────────────

@pytest.mark.hito_3
class TestCoherenciaUniforme:
    """Todos los seguimientos del lote terminan aceptados."""

    def test_uniforme_con_todos_resueltos(self) -> None:
        lote = [
            _seguimiento(
                id_emergencia="L", grupo="fenix", estado_final="resuelta",
            ),
            _seguimiento(
                id_emergencia="L", grupo="ave", estado_final="resuelta",
            ),
        ]
        resultado = calcular_coherencia_lote(
            lote,
            estados_finales_aceptables=("resuelta", "parcial"),
            roles_requeridos=("bomberos", "sanitario"),
        )
        assert resultado["total"] == 2
        assert resultado["aceptables"] == 2
        assert resultado["no_aceptables"] == 0
        assert resultado["porcentaje_aceptables"] == 100
        assert resultado["coherencia"] == COHERENCIA_UNIFORME
        assert resultado["cumple_roles"] is True
        assert resultado["roles_no_cubiertos"] == []

    def test_uniforme_pero_roles_incompletos_no_cumple_roles(self) -> None:
        lote = [
            _seguimiento(
                id_emergencia="L", grupo="fenix",
                estado_final="resuelta",
                roles_traza=("bomberos",),  # falta sanitario
            ),
            _seguimiento(
                id_emergencia="L", grupo="ave",
                estado_final="resuelta",
                roles_traza=("bomberos",),
            ),
        ]
        resultado = calcular_coherencia_lote(
            lote,
            estados_finales_aceptables=("resuelta",),
            roles_requeridos=("bomberos", "sanitario"),
        )
        assert resultado["coherencia"] == COHERENCIA_UNIFORME
        assert resultado["cumple_roles"] is False
        assert resultado["roles_no_cubiertos"] == ["sanitario"]


@pytest.mark.hito_3
class TestCoherenciaParcial:
    """Al menos uno acepta y al menos otro no."""

    def test_dos_grupos_uno_resuelto_otro_no(self) -> None:
        lote = [
            _seguimiento(
                id_emergencia="L", grupo="fenix",
                estado_final="resuelta",
            ),
            _seguimiento(
                id_emergencia="L", grupo="ave",
                estado_final="no_resuelta",
            ),
        ]
        resultado = calcular_coherencia_lote(
            lote, estados_finales_aceptables=("resuelta",),
        )
        assert resultado["coherencia"] == COHERENCIA_PARCIAL
        assert resultado["aceptables"] == 1
        assert resultado["no_aceptables"] == 1
        assert resultado["porcentaje_aceptables"] == 50

    def test_estado_final_no_admitido_cuenta_como_no_aceptable(self) -> None:
        """Aunque `parcial` sea un estado válido del informe, si el
        criterio solo admite `resuelta`, debe contar como no aceptable.
        """
        lote = [
            _seguimiento(
                id_emergencia="L", grupo="fenix",
                estado_final="resuelta",
            ),
            _seguimiento(
                id_emergencia="L", grupo="ave",
                estado_final="parcial",
            ),
        ]
        resultado = calcular_coherencia_lote(
            lote, estados_finales_aceptables=("resuelta",),
        )
        assert resultado["coherencia"] == COHERENCIA_PARCIAL


@pytest.mark.hito_3
class TestCoherenciaIncoherente:
    """Ninguno acepta."""

    def test_ningun_aceptable(self) -> None:
        lote = [
            _seguimiento(
                id_emergencia="L", grupo="fenix",
                estado_final="no_resuelta",
            ),
            _seguimiento(
                id_emergencia="L", grupo="ave",
                estado_final="no_resuelta",
            ),
        ]
        resultado = calcular_coherencia_lote(
            lote, estados_finales_aceptables=("resuelta", "parcial"),
        )
        assert resultado["coherencia"] == COHERENCIA_INCOHERENTE
        assert resultado["aceptables"] == 0
        assert resultado["cumple_roles"] is False

    def test_seguimiento_sin_informe_cuenta_como_no_aceptable(self) -> None:
        """Un seguimiento que aún no tiene informe (timeout, rechazo)
        no puede aceptarse: cuenta automáticamente como no aceptable.
        """
        lote_con_informe = _seguimiento(
            id_emergencia="L", grupo="fenix", estado_final="resuelta",
        )
        lote_sin_informe = {
            "id_emergencia": "L",
            "grupo": "ave",
            "estado": "TIMEOUT",
            "es_colaborativo": True,
            "informe": None,
            "traza_participacion": [],
        }
        resultado = calcular_coherencia_lote(
            [lote_con_informe, lote_sin_informe],
            estados_finales_aceptables=("resuelta",),
        )
        assert resultado["coherencia"] == COHERENCIA_PARCIAL
        assert resultado["no_aceptables"] == 1


# ─── Tabla por grupo ────────────────────────────────────────────────────────

@pytest.mark.hito_3
class TestTablaPorGrupo:
    """La métrica incluye una fila por grupo para mostrar en el Resumen."""

    def test_filas_ordenadas_por_grupo(self) -> None:
        lote = [
            _seguimiento(
                id_emergencia="L", grupo="zafir",
                estado_final="resuelta",
            ),
            _seguimiento(
                id_emergencia="L", grupo="ave",
                estado_final="parcial",
            ),
        ]
        resultado = calcular_coherencia_lote(
            lote, estados_finales_aceptables=("resuelta",),
        )
        grupos = [fila["grupo"] for fila in resultado["tabla_por_grupo"]]
        assert grupos == ["ave", "zafir"]
        ave_fila = next(
            f for f in resultado["tabla_por_grupo"] if f["grupo"] == "ave"
        )
        assert ave_fila["aceptado"] is False
        assert ave_fila["estado_final"] == "parcial"
