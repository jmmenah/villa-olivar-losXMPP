"""Tests unitarios del vigilante de plazos del Nivel 3 (fase F2).

Verifican la pieza pura :func:`debe_caducar_seguimiento` y el
esqueleto :class:`TareaVigilanciaSeguimientos`. La materialización
completa del vigilante depende del módulo de seguimientos, que se
reescribe en la fase **F3** del plan §12 (inyección A2A); aquí
basta con verificar que las reglas de caducidad están bien
implementadas y que el bucle invoca el callback con los
seguimientos correctos.

Las pruebas usan dobles muy ligeros (un dataclass mínimo que
implementa :class:`SeguimientoEnCurso`) en lugar de instancias
reales del seguimiento del N2.
"""

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

import pytest

from agente_profesor.comportamientos.vigilante import (
    TareaVigilanciaSeguimientos,
    TIMEOUT_INYECCION_COLABORATIVA_SEGUNDOS_DEFECTO,
    TIMEOUT_INYECCION_SEGUNDOS_DEFECTO,
    debe_caducar_seguimiento,
)


INSTANTE_T0 = datetime(2026, 5, 30, 17, 32, 11, tzinfo=timezone.utc)


@dataclass
class _SeguimientoSimulado:
    """Doble mínimo de un seguimiento abierto, con los campos que el
    vigilante consulta. Equivale a :class:`SeguimientoEnCurso`."""

    id_emergencia: str
    instante_envio: datetime
    es_colaborativo: bool = False
    es_terminal: bool = False


@pytest.mark.hito_2
class TestDebeCaducarSeguimiento:
    """Verifica la regla pura de caducidad por plazo."""

    def test_un_seguimiento_terminal_nunca_caduca(self) -> None:
        """Si el seguimiento ya está cerrado, el vigilante lo ignora."""
        seguimiento = _SeguimientoSimulado(
            id_emergencia="e1",
            instante_envio=INSTANTE_T0,
            es_terminal=True,
        )
        # Aunque haya pasado mucho tiempo:
        instante = INSTANTE_T0 + timedelta(hours=1)
        assert not debe_caducar_seguimiento(seguimiento, instante)

    def test_individual_dentro_del_plazo_no_caduca(self) -> None:
        """El supervisor espera hasta el plazo, no antes."""
        seguimiento = _SeguimientoSimulado(
            id_emergencia="e1", instante_envio=INSTANTE_T0,
        )
        instante = INSTANTE_T0 + timedelta(
            seconds=TIMEOUT_INYECCION_SEGUNDOS_DEFECTO - 1,
        )
        assert not debe_caducar_seguimiento(seguimiento, instante)

    def test_individual_justo_en_el_plazo_caduca(self) -> None:
        """En el instante exacto del plazo, el seguimiento ya caduca."""
        seguimiento = _SeguimientoSimulado(
            id_emergencia="e1", instante_envio=INSTANTE_T0,
        )
        instante = INSTANTE_T0 + timedelta(
            seconds=TIMEOUT_INYECCION_SEGUNDOS_DEFECTO,
        )
        assert debe_caducar_seguimiento(seguimiento, instante)

    def test_colaborativo_usa_el_plazo_ampliado(self) -> None:
        """Un colaborativo dura más que un individual antes de caducar."""
        seguimiento = _SeguimientoSimulado(
            id_emergencia="e1", instante_envio=INSTANTE_T0,
            es_colaborativo=True,
        )
        # Justo al borde del plazo individual: NO debe caducar
        # porque el plazo colaborativo es mayor.
        instante = INSTANTE_T0 + timedelta(
            seconds=TIMEOUT_INYECCION_SEGUNDOS_DEFECTO,
        )
        assert not debe_caducar_seguimiento(seguimiento, instante)
        # Pero al llegar al plazo colaborativo sí caduca.
        instante = INSTANTE_T0 + timedelta(
            seconds=TIMEOUT_INYECCION_COLABORATIVA_SEGUNDOS_DEFECTO,
        )
        assert debe_caducar_seguimiento(seguimiento, instante)

    def test_se_pueden_sobrescribir_los_plazos_desde_el_caller(self) -> None:
        """Los plazos por defecto son sobrescribibles para tests y configs."""
        seguimiento = _SeguimientoSimulado(
            id_emergencia="e1", instante_envio=INSTANTE_T0,
        )
        # Plazo individual reducido a 30 s; con 31 s ya caduca.
        instante = INSTANTE_T0 + timedelta(seconds=31)
        assert debe_caducar_seguimiento(
            seguimiento, instante,
            timeout_individual_segundos=30.0,
        )


@pytest.mark.hito_2
@pytest.mark.asyncio
class TestTareaVigilanciaSeguimientos:
    """Verifica el esqueleto del bucle de vigilancia."""

    async def test_ronda_caduca_los_seguimientos_vencidos(self) -> None:
        """Una ronda invoca el callback con cada seguimiento caducado."""
        seguimiento_vivo = _SeguimientoSimulado(
            id_emergencia="vivo", instante_envio=INSTANTE_T0,
        )
        seguimiento_caducado = _SeguimientoSimulado(
            id_emergencia="caducado",
            instante_envio=INSTANTE_T0 - timedelta(seconds=200),
        )
        caducados: list[_SeguimientoSimulado] = []
        tarea = TareaVigilanciaSeguimientos(
            fuente_de_seguimientos=lambda: [seguimiento_vivo, seguimiento_caducado],
            al_caducar=caducados.append,
        )
        invocaciones = tarea.ronda_revision(INSTANTE_T0)
        assert invocaciones == 1
        assert [s.id_emergencia for s in caducados] == ["caducado"]

    async def test_ronda_no_invoca_callback_para_seguimientos_terminales(self) -> None:
        """Los terminales se ignoran por la regla `debe_caducar_seguimiento`."""
        seguimiento = _SeguimientoSimulado(
            id_emergencia="ya-cerrado",
            instante_envio=INSTANTE_T0 - timedelta(hours=1),
            es_terminal=True,
        )
        caducados: list[_SeguimientoSimulado] = []
        tarea = TareaVigilanciaSeguimientos(
            fuente_de_seguimientos=lambda: [seguimiento],
            al_caducar=caducados.append,
        )
        assert tarea.ronda_revision(INSTANTE_T0) == 0
        assert caducados == []

    async def test_arrancar_y_detener_no_lanzan_errores(self) -> None:
        """El bucle se arranca y se detiene limpiamente sin seguimientos."""
        tarea = TareaVigilanciaSeguimientos(
            fuente_de_seguimientos=lambda: [],
            al_caducar=lambda _seg: None,
            cadencia_segundos=3600,
        )
        await tarea.arrancar()
        assert tarea.esta_corriendo()
        await tarea.detener()
        assert not tarea.esta_corriendo()
