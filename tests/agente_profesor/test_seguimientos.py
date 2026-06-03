"""Tests del autómata ``Seguimiento`` del Nivel 3 (fase F3).

Cubren las transiciones del autómata simplificado del N3 (sin
fase ``ACEPTADO``), los atajos ``marcar_*`` y los nuevos campos
de trazabilidad (`escenario_id`, `hito_evaluado`,
`procedencia_escenario`, `task_id`, `traza_participacion`).
"""

from datetime import datetime, timedelta, timezone

import pytest

from agente_profesor.dominio import (
    PROCEDENCIA_EXAMEN,
    PROCEDENCIA_PUBLICA,
)
from agente_profesor.seguimientos import (
    ESTADOS_OK,
    ESTADOS_TERMINALES,
    EstadoSeguimiento,
    EventoTimeline,
    Seguimiento,
)


INSTANTE_T0 = datetime(2026, 5, 30, 17, 32, 11, tzinfo=timezone.utc)
INSTANTE_T1 = INSTANTE_T0 + timedelta(seconds=15)


def _crear_seguimiento_preparado(
    *, es_colaborativo: bool = False,
) -> Seguimiento:
    """Construye un seguimiento recién creado, en estado PREPARADO."""
    return Seguimiento(
        id_emergencia="emer-uuid",
        grupo="fenix",
        url_destino="http://192.168.1.10:8110",
        escenario_id="h3-e5-incendio",
        hito_evaluado="H3-E5",
        procedencia_escenario=PROCEDENCIA_PUBLICA,
        descripcion="Incendio con víctima",
        es_colaborativo=es_colaborativo,
    )


@pytest.mark.hito_3
class TestEstadosTerminales:
    """Verifica el conjunto de estados terminales del Nivel 3."""

    def test_los_cinco_terminales_estan_incluidos(self) -> None:
        assert ESTADOS_TERMINALES == frozenset({
            EstadoSeguimiento.RESUELTO,
            EstadoSeguimiento.RECHAZADO,
            EstadoSeguimiento.TIMEOUT,
            EstadoSeguimiento.FALLIDO,
            EstadoSeguimiento.INCOMPLETO,
        })

    def test_solo_resuelto_cuenta_como_ok(self) -> None:
        """`INCOMPLETO` no es OK aunque haya llegado un informe."""
        assert ESTADOS_OK == frozenset({EstadoSeguimiento.RESUELTO})

    def test_aceptado_ya_no_es_un_estado_valido(self) -> None:
        """El N3 colapsa agree/inform: el estado ACEPTADO desaparece."""
        valores = {v.value for v in EstadoSeguimiento}
        assert "ACEPTADO" not in valores


@pytest.mark.hito_3
class TestAutomataTransiciones:
    """Verifica que el autómata solo permite las transiciones legales."""

    def test_preparado_a_enviado(self) -> None:
        seg = _crear_seguimiento_preparado()
        assert seg.transicionar(EstadoSeguimiento.ENVIADO)
        assert seg.estado == EstadoSeguimiento.ENVIADO

    def test_enviado_a_resuelto(self) -> None:
        seg = _crear_seguimiento_preparado()
        seg.transicionar(EstadoSeguimiento.ENVIADO)
        assert seg.transicionar(EstadoSeguimiento.RESUELTO)
        assert seg.es_terminal()

    @pytest.mark.parametrize("destino", [
        EstadoSeguimiento.RECHAZADO,
        EstadoSeguimiento.TIMEOUT,
        EstadoSeguimiento.FALLIDO,
        EstadoSeguimiento.INCOMPLETO,
    ])
    def test_enviado_a_cualquier_terminal_de_error(self, destino) -> None:
        seg = _crear_seguimiento_preparado()
        seg.transicionar(EstadoSeguimiento.ENVIADO)
        assert seg.transicionar(destino)
        assert seg.es_terminal()

    def test_preparado_a_terminal_no_legal_no_transiciona(self) -> None:
        """No se puede ir de PREPARADO a RESUELTO sin pasar por ENVIADO."""
        seg = _crear_seguimiento_preparado()
        assert not seg.transicionar(EstadoSeguimiento.RESUELTO)
        assert seg.estado == EstadoSeguimiento.PREPARADO

    def test_preparado_a_fallido_si_la_inyeccion_nunca_se_emite(self) -> None:
        """Desde PREPARADO sí se permite saltar a FALLIDO (no salió de inyección)."""
        seg = _crear_seguimiento_preparado()
        assert seg.transicionar(EstadoSeguimiento.FALLIDO)
        assert seg.estado == EstadoSeguimiento.FALLIDO

    def test_un_terminal_no_admite_mas_transiciones(self) -> None:
        seg = _crear_seguimiento_preparado()
        seg.transicionar(EstadoSeguimiento.ENVIADO)
        seg.transicionar(EstadoSeguimiento.RESUELTO)
        assert not seg.transicionar(EstadoSeguimiento.FALLIDO)
        assert seg.estado == EstadoSeguimiento.RESUELTO


@pytest.mark.hito_3
class TestAtajosMarcar:
    """Verifica los atajos `marcar_*` que el inyector y el vigilante usan."""

    def test_marcar_enviado_avanza_estado_y_anota_task_id(self) -> None:
        seg = _crear_seguimiento_preparado()
        ok = seg.marcar_enviado(task_id="task-1", instante=INSTANTE_T0)
        assert ok and seg.estado == EstadoSeguimiento.ENVIADO
        assert seg.task_id == "task-1"
        assert seg.instante_envio == INSTANTE_T0

    def test_marcar_resuelto_actualiza_traza_clasificacion_y_latencia(self) -> None:
        seg = _crear_seguimiento_preparado()
        seg.marcar_enviado(task_id="task-1", instante=INSTANTE_T0)
        informe = {
            "id_emergencia": "emer-uuid",
            "tipo_emergencia": "incendio",
            "prioridad": "alta",
            "estado_final": "resuelta",
            "traza_participacion": [
                {"agente_id": "x", "accion": "recibir_alerta"},
                {"agente_id": "y", "accion": "evaluar_situacion"},
            ],
        }
        ok = seg.marcar_resuelto(informe=informe, instante=INSTANTE_T1)
        assert ok and seg.estado == EstadoSeguimiento.RESUELTO
        assert seg.tipo_emergencia == "incendio"
        assert seg.prioridad == "alta"
        assert len(seg.traza_participacion) == 2
        assert seg.latencia_total_ms == 15000  # 15 s

    def test_marcar_incompleto_conserva_informe_pero_marca_motivo(self) -> None:
        seg = _crear_seguimiento_preparado()
        seg.marcar_enviado(task_id="t", instante=INSTANTE_T0)
        informe = {
            "id_emergencia": "emer-uuid",
            "tipo_emergencia": "incendio",
            "prioridad": "alta",
            "estado_final": "resuelta",
            "traza_participacion": [],
        }
        seg.marcar_incompleto(
            informe=informe, instante=INSTANTE_T1,
            motivo="traza_participacion vacía",
        )
        assert seg.estado == EstadoSeguimiento.INCOMPLETO
        assert seg.error == "traza_participacion vacía"
        assert seg.informe is not None

    def test_marcar_rechazado_pone_motivo_y_no_informe(self) -> None:
        seg = _crear_seguimiento_preparado()
        seg.marcar_enviado(task_id="t", instante=INSTANTE_T0)
        seg.marcar_rechazado(motivo="Task failed", instante=INSTANTE_T1)
        assert seg.estado == EstadoSeguimiento.RECHAZADO
        assert seg.error == "Task failed"
        assert seg.informe is None

    def test_marcar_timeout_pone_error_y_avanza_al_terminal(self) -> None:
        seg = _crear_seguimiento_preparado()
        seg.marcar_enviado(task_id="t", instante=INSTANTE_T0)
        seg.marcar_timeout(instante=INSTANTE_T1)
        assert seg.estado == EstadoSeguimiento.TIMEOUT
        assert seg.error is not None and "timeout" in seg.error.lower()


@pytest.mark.hito_3
class TestSerializacion:
    """`a_dict()` exporta el seguimiento al panel."""

    def test_serializa_todos_los_campos_de_trazabilidad_n3(self) -> None:
        seg = _crear_seguimiento_preparado()
        seg.marcar_enviado(task_id="t", instante=INSTANTE_T0)
        seg.marcar_resuelto(
            informe={
                "id_emergencia": "emer-uuid",
                "tipo_emergencia": "incendio",
                "prioridad": "alta",
                "estado_final": "resuelta",
                "traza_participacion": [{"accion": "x"}],
            },
            instante=INSTANTE_T1,
        )
        snapshot = seg.a_dict()
        assert snapshot["escenario_id"] == "h3-e5-incendio"
        assert snapshot["hito_evaluado"] == "H3-E5"
        assert snapshot["procedencia_escenario"] == PROCEDENCIA_PUBLICA
        assert snapshot["task_id"] == "t"
        assert snapshot["es_colaborativo"] is False
        assert snapshot["latencia_total_ms"] == 15000
        assert snapshot["traza_participacion"] == [{"accion": "x"}]

    def test_diferencia_procedencia_examen(self) -> None:
        seg = Seguimiento(
            id_emergencia="x", grupo="g", url_destino="http://x",
            escenario_id="e", hito_evaluado="H5-E1",
            procedencia_escenario=PROCEDENCIA_EXAMEN,
        )
        assert seg.a_dict()["procedencia_escenario"] == PROCEDENCIA_EXAMEN
