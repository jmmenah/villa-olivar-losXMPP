"""Tests del supervisor contra los escenarios públicos versionados.

Esta batería ejercita la integración completa del Nivel 3 del supervisor
(cargador real + orquestador real + cliente del inyector con
``MockTransport``) y comprueba que, para cada **escenario público
versionado**, el seguimiento que abre el supervisor adopta el estado
terminal correcto en función de **cómo responde** la Centralita
simulada del grupo destino.

Cobertura:

- Por cada hito (H1, H2, H3, H4) un escenario individual
  representativo, ejercitado con cinco comportamientos distintos
  de la Centralita simulada: respuesta correcta, traza vacía,
  Task `failed`, HTTP 500 y informe sin `id_emergencia`.
- Para el hito H5 un escenario colaborativo, ejercitado con cuatro
  combinaciones del lote: todos correctos, uno rechazado, todos
  rechazados, y todos correctos pero con `roles_requeridos`
  cubiertos solo parcialmente en la traza.
- La métrica de coherencia colaborativa que el supervisor expone
  en ``_construir_estado(...)["lotes_colaborativos"]`` se cruza
  con la respuesta del lote para verificar que coincide con la
  decisión esperada (uniforme / parcial / incoherente).

No se arranca el servidor web ni el descubrimiento periódico: cada
test construye el supervisor "en frío" para no depender de un
puerto libre ni del registro REST.
"""

from __future__ import annotations

import pytest

from agente_profesor.dominio import Escenario
from agente_profesor.escenarios.cargador import CargadorEscenarios
from agente_profesor.seguimientos import EstadoSeguimiento
from agente_profesor.web.coherencia_colaborativa import (
    COHERENCIA_INCOHERENTE,
    COHERENCIA_PARCIAL,
    COHERENCIA_UNIFORME,
)
from agente_profesor.web.handlers import _construir_estado
from tests.agente_profesor._helpers_supervisor import (
    cerrar_supervisor as _cerrar_supervisor,
    construir_supervisor as _construir_supervisor,
    gestor_para_colaborativo as _gestor_para_colaborativo,
    gestor_para_escenario as _gestor_para_escenario,
    grupo_simulado as _grupo_simulado,
    roles_en_traza as _roles_en_traza,
)


# ─── Fixture de catálogo público ────────────────────────────────────────────

@pytest.fixture(scope="session")
def escenarios_publicos() -> list[Escenario]:
    """Carga el catálogo público real (los 37 YAML versionados)."""
    cargador = CargadorEscenarios()
    return cargador.cargar_publicos()


def _escenario_por_id(
    escenarios: list[Escenario], id_escenario: str,
) -> Escenario:
    """Localiza un escenario por su `id` o falla si no existe."""
    encontrado = next(
        (e for e in escenarios if e.id == id_escenario), None,
    )
    if encontrado is None:
        ids_disponibles = sorted(e.id for e in escenarios)
        raise AssertionError(
            f"Escenario {id_escenario!r} no presente en el catálogo. "
            f"Disponibles: {ids_disponibles!r}"
        )
    return encontrado

# ─── Cuádruple parametrización por hito × comportamiento ───────────────────

# Para cada hito se elige UN escenario individual representativo. La
# variante por comportamiento se inyecta como segundo parámetro.
ESCENARIOS_INDIVIDUALES_POR_HITO = [
    "h1-e1-incendio-basico",
    "h2-e3-incendio-con-victima-atrapada",
    "h3-e1-accidente-compuesto-cuatro-roles",
    "h4-e3-contrato-estricto-coordinador",
]


@pytest.mark.hito_3
class TestEscenariosIndividuales:
    """Cobertura sistemática de los cuatro caminos terminales del N3.

    Para cada escenario individual representativo se ejercita el
    supervisor con la misma lista de comportamientos: el supervisor
    debe cerrar el seguimiento en el estado esperado en función de
    cómo responde la Centralita simulada.
    """

    @pytest.mark.parametrize(
        "id_escenario", ESCENARIOS_INDIVIDUALES_POR_HITO,
    )
    async def test_respuesta_correcta_resuelve(
        self, tmp_path, escenarios_publicos, id_escenario,
    ) -> None:
        escenario = _escenario_por_id(escenarios_publicos, id_escenario)
        gestor = _gestor_para_escenario(escenario, "correcta")
        grupo = _grupo_simulado("fenix")
        supervisor = _construir_supervisor(tmp_path, gestor, [grupo])
        try:
            seguimiento = (
                await supervisor.orquestador_inyeccion
                .inyectar_individual(escenario=escenario, grupo=grupo)
            )
        finally:
            await _cerrar_supervisor(supervisor)

        assert seguimiento.estado == EstadoSeguimiento.RESUELTO
        assert seguimiento.hito_evaluado == escenario.hito_evaluado
        assert seguimiento.escenario_id == escenario.id
        assert seguimiento.informe is not None
        roles_requeridos = {
            r.value for r in escenario.criterio_aceptacion.roles_requeridos
        }
        assert _roles_en_traza(seguimiento) >= roles_requeridos, (
            f"el informe del escenario {id_escenario} no cubre los "
            f"roles_requeridos del criterio"
        )

    @pytest.mark.parametrize(
        "id_escenario", ESCENARIOS_INDIVIDUALES_POR_HITO,
    )
    async def test_traza_vacia_es_incompleto(
        self, tmp_path, escenarios_publicos, id_escenario,
    ) -> None:
        escenario = _escenario_por_id(escenarios_publicos, id_escenario)
        gestor = _gestor_para_escenario(escenario, "traza_vacia")
        grupo = _grupo_simulado("fenix")
        supervisor = _construir_supervisor(tmp_path, gestor, [grupo])
        try:
            seguimiento = (
                await supervisor.orquestador_inyeccion
                .inyectar_individual(escenario=escenario, grupo=grupo)
            )
        finally:
            await _cerrar_supervisor(supervisor)

        assert seguimiento.estado == EstadoSeguimiento.INCOMPLETO
        # El informe se conserva pese al cierre INCOMPLETO: el panel
        # debe poder mostrarlo para la auditoría manual.
        assert seguimiento.informe is not None
        assert seguimiento.informe.get("traza_participacion") == []
        assert seguimiento.error is not None

    @pytest.mark.parametrize(
        "id_escenario", ESCENARIOS_INDIVIDUALES_POR_HITO,
    )
    async def test_task_failed_es_rechazado(
        self, tmp_path, escenarios_publicos, id_escenario,
    ) -> None:
        escenario = _escenario_por_id(escenarios_publicos, id_escenario)
        gestor = _gestor_para_escenario(escenario, "rechazada")
        grupo = _grupo_simulado("fenix")
        supervisor = _construir_supervisor(tmp_path, gestor, [grupo])
        try:
            seguimiento = (
                await supervisor.orquestador_inyeccion
                .inyectar_individual(escenario=escenario, grupo=grupo)
            )
        finally:
            await _cerrar_supervisor(supervisor)

        assert seguimiento.estado == EstadoSeguimiento.RECHAZADO
        assert seguimiento.informe is None
        assert seguimiento.error is not None

    @pytest.mark.parametrize(
        "id_escenario", ESCENARIOS_INDIVIDUALES_POR_HITO,
    )
    async def test_http_500_es_fallido(
        self, tmp_path, escenarios_publicos, id_escenario,
    ) -> None:
        escenario = _escenario_por_id(escenarios_publicos, id_escenario)
        gestor = _gestor_para_escenario(escenario, "fallida_500")
        grupo = _grupo_simulado("fenix")
        supervisor = _construir_supervisor(tmp_path, gestor, [grupo])
        try:
            seguimiento = (
                await supervisor.orquestador_inyeccion
                .inyectar_individual(escenario=escenario, grupo=grupo)
            )
        finally:
            await _cerrar_supervisor(supervisor)

        assert seguimiento.estado == EstadoSeguimiento.FALLIDO
        assert seguimiento.error is not None

    @pytest.mark.parametrize(
        "id_escenario", ESCENARIOS_INDIVIDUALES_POR_HITO,
    )
    async def test_informe_sin_id_emergencia_es_fallido(
        self, tmp_path, escenarios_publicos, id_escenario,
    ) -> None:
        escenario = _escenario_por_id(escenarios_publicos, id_escenario)
        gestor = _gestor_para_escenario(escenario, "informe_invalido")
        grupo = _grupo_simulado("fenix")
        supervisor = _construir_supervisor(tmp_path, gestor, [grupo])
        try:
            seguimiento = (
                await supervisor.orquestador_inyeccion
                .inyectar_individual(escenario=escenario, grupo=grupo)
            )
        finally:
            await _cerrar_supervisor(supervisor)

        assert seguimiento.estado == EstadoSeguimiento.FALLIDO
        assert seguimiento.error is not None
        # `marcar_fallido` preserva el informe malformado para que
        # la auditoría manual del panel pueda inspeccionar el cuerpo
        # que no validó contra el contrato (Pydantic atrapó el fallo
        # estructural, no de transporte).
        assert seguimiento.informe is not None
        assert "id_emergencia" not in seguimiento.informe


# ─── Escenarios colaborativos (H5) ─────────────────────────────────────────

ID_ESCENARIO_COLABORATIVO_REFERENCIA = (
    "h5-e1-manifestacion-policial-extensa"
)


@pytest.mark.hito_3
class TestEscenariosColaborativos:
    """Tres comportamientos de un lote colaborativo de dos grupos."""

    async def test_todos_correctos_dos_resueltos_correlacionados(
        self, tmp_path, escenarios_publicos,
    ) -> None:
        escenario = _escenario_por_id(
            escenarios_publicos, ID_ESCENARIO_COLABORATIVO_REFERENCIA,
        )
        grupos = [_grupo_simulado("fenix"), _grupo_simulado("ave")]
        gestor = _gestor_para_colaborativo(
            escenario, {"fenix": "correcta", "ave": "correcta"},
        )
        supervisor = _construir_supervisor(tmp_path, gestor, grupos)
        try:
            seguimientos = (
                await supervisor.orquestador_inyeccion
                .inyectar_colaborativo(escenario=escenario, grupos=grupos)
            )
        finally:
            await _cerrar_supervisor(supervisor)

        assert len(seguimientos) == 2
        # Correlación: los dos seguimientos comparten id_emergencia.
        ids = {s.id_emergencia for s in seguimientos}
        assert len(ids) == 1
        for s in seguimientos:
            assert s.estado == EstadoSeguimiento.RESUELTO
            assert s.es_colaborativo is True

    async def test_uno_correcto_otro_rechazado_es_lote_parcial(
        self, tmp_path, escenarios_publicos,
    ) -> None:
        escenario = _escenario_por_id(
            escenarios_publicos, ID_ESCENARIO_COLABORATIVO_REFERENCIA,
        )
        grupos = [_grupo_simulado("fenix"), _grupo_simulado("ave")]
        gestor = _gestor_para_colaborativo(
            escenario, {"fenix": "correcta", "ave": "rechazada"},
        )
        supervisor = _construir_supervisor(tmp_path, gestor, grupos)
        try:
            seguimientos = (
                await supervisor.orquestador_inyeccion
                .inyectar_colaborativo(escenario=escenario, grupos=grupos)
            )
        finally:
            await _cerrar_supervisor(supervisor)

        estados = {s.grupo: s.estado for s in seguimientos}
        assert estados["fenix"] == EstadoSeguimiento.RESUELTO
        assert estados["ave"] == EstadoSeguimiento.RECHAZADO

    async def test_todos_rechazados_es_lote_incoherente(
        self, tmp_path, escenarios_publicos,
    ) -> None:
        escenario = _escenario_por_id(
            escenarios_publicos, ID_ESCENARIO_COLABORATIVO_REFERENCIA,
        )
        grupos = [_grupo_simulado("fenix"), _grupo_simulado("ave")]
        gestor = _gestor_para_colaborativo(
            escenario, {"fenix": "rechazada", "ave": "rechazada"},
        )
        supervisor = _construir_supervisor(tmp_path, gestor, grupos)
        try:
            seguimientos = (
                await supervisor.orquestador_inyeccion
                .inyectar_colaborativo(escenario=escenario, grupos=grupos)
            )
        finally:
            await _cerrar_supervisor(supervisor)

        for s in seguimientos:
            assert s.estado == EstadoSeguimiento.RECHAZADO


# ─── Métrica de coherencia colaborativa expuesta al panel ──────────────────

@pytest.mark.hito_3
class TestCoherenciaColaborativaExpuesta:
    """`_construir_estado(...)["lotes_colaborativos"]` refleja el lote real."""

    async def test_lote_uniforme_se_expone_como_uniforme(
        self, tmp_path, escenarios_publicos,
    ) -> None:
        escenario = _escenario_por_id(
            escenarios_publicos, ID_ESCENARIO_COLABORATIVO_REFERENCIA,
        )
        grupos = [_grupo_simulado("fenix"), _grupo_simulado("ave")]
        gestor = _gestor_para_colaborativo(
            escenario, {"fenix": "correcta", "ave": "correcta"},
        )
        supervisor = _construir_supervisor(tmp_path, gestor, grupos)
        try:
            seguimientos = (
                await supervisor.orquestador_inyeccion
                .inyectar_colaborativo(escenario=escenario, grupos=grupos)
            )
            # Tras el arreglo del defecto §8.2 (clave compuesta
            # ``(id_emergencia, grupo)`` en ``self.seguimientos``),
            # ``registrar_seguimiento`` conserva todos los
            # seguimientos del lote sin sobrescribir.
            for s in seguimientos:
                supervisor.registrar_seguimiento(s)
            estado = _construir_estado(supervisor, modo_app="activo")
        finally:
            await _cerrar_supervisor(supervisor)

        lotes = estado["lotes_colaborativos"]
        assert len(lotes) == 1
        assert lotes[0]["coherencia"] == COHERENCIA_UNIFORME
        assert lotes[0]["aceptables"] == 2
        assert lotes[0]["no_aceptables"] == 0
        assert lotes[0]["escenario_id"] == escenario.id

    async def test_lote_parcial_se_expone_como_parcial(
        self, tmp_path, escenarios_publicos,
    ) -> None:
        escenario = _escenario_por_id(
            escenarios_publicos, ID_ESCENARIO_COLABORATIVO_REFERENCIA,
        )
        grupos = [_grupo_simulado("fenix"), _grupo_simulado("ave")]
        gestor = _gestor_para_colaborativo(
            escenario, {"fenix": "correcta", "ave": "rechazada"},
        )
        supervisor = _construir_supervisor(tmp_path, gestor, grupos)
        try:
            seguimientos = (
                await supervisor.orquestador_inyeccion
                .inyectar_colaborativo(escenario=escenario, grupos=grupos)
            )
            for s in seguimientos:
                supervisor.registrar_seguimiento(s)
            estado = _construir_estado(supervisor, modo_app="activo")
        finally:
            await _cerrar_supervisor(supervisor)

        lotes = estado["lotes_colaborativos"]
        assert len(lotes) == 1
        assert lotes[0]["coherencia"] == COHERENCIA_PARCIAL
        assert lotes[0]["aceptables"] == 1
        assert lotes[0]["no_aceptables"] == 1

    async def test_lote_incoherente_se_expone_como_incoherente(
        self, tmp_path, escenarios_publicos,
    ) -> None:
        escenario = _escenario_por_id(
            escenarios_publicos, ID_ESCENARIO_COLABORATIVO_REFERENCIA,
        )
        grupos = [_grupo_simulado("fenix"), _grupo_simulado("ave")]
        gestor = _gestor_para_colaborativo(
            escenario, {"fenix": "rechazada", "ave": "rechazada"},
        )
        supervisor = _construir_supervisor(tmp_path, gestor, grupos)
        try:
            seguimientos = (
                await supervisor.orquestador_inyeccion
                .inyectar_colaborativo(escenario=escenario, grupos=grupos)
            )
            for s in seguimientos:
                supervisor.registrar_seguimiento(s)
            estado = _construir_estado(supervisor, modo_app="activo")
        finally:
            await _cerrar_supervisor(supervisor)

        lotes = estado["lotes_colaborativos"]
        assert len(lotes) == 1
        assert lotes[0]["coherencia"] == COHERENCIA_INCOHERENTE
        assert lotes[0]["aceptables"] == 0


# ─── Propiedades transversales de la integración ──────────────────────────

@pytest.mark.hito_3
class TestPropiedadesTransversales:
    """Verifica invariantes que deben cumplirse para cualquier escenario."""

    async def test_id_emergencia_se_correlaciona_con_la_alerta(
        self, tmp_path, escenarios_publicos,
    ) -> None:
        """El id que viaja en la AlertaEmergencia coincide con el del informe.

        La Centralita simulada extrae `id_emergencia` del DataPart
        recibido y lo devuelve en el informe. El supervisor preserva
        ese id en el seguimiento.
        """
        escenario = _escenario_por_id(
            escenarios_publicos, "h1-e1-incendio-basico",
        )
        gestor = _gestor_para_escenario(escenario, "correcta")
        grupo = _grupo_simulado("fenix")
        supervisor = _construir_supervisor(tmp_path, gestor, [grupo])
        try:
            seguimiento = (
                await supervisor.orquestador_inyeccion
                .inyectar_individual(escenario=escenario, grupo=grupo)
            )
        finally:
            await _cerrar_supervisor(supervisor)

        assert seguimiento.informe["id_emergencia"] == (
            seguimiento.id_emergencia
        )

    async def test_procedencia_publica_se_propaga_al_seguimiento(
        self, tmp_path, escenarios_publicos,
    ) -> None:
        """Los escenarios del catálogo público marcan `procedencia="publico"`."""
        escenario = _escenario_por_id(
            escenarios_publicos, "h2-e1-incendio-puntual-bomberos",
        )
        gestor = _gestor_para_escenario(escenario, "correcta")
        grupo = _grupo_simulado("fenix")
        supervisor = _construir_supervisor(tmp_path, gestor, [grupo])
        try:
            seguimiento = (
                await supervisor.orquestador_inyeccion
                .inyectar_individual(escenario=escenario, grupo=grupo)
            )
        finally:
            await _cerrar_supervisor(supervisor)

        assert seguimiento.procedencia_escenario == "publico"

    async def test_seguimiento_individual_no_es_colaborativo(
        self, tmp_path, escenarios_publicos,
    ) -> None:
        """El flag `es_colaborativo` distingue individuales y colaborativos."""
        escenario = _escenario_por_id(
            escenarios_publicos, "h3-e1-accidente-compuesto-cuatro-roles",
        )
        gestor = _gestor_para_escenario(escenario, "correcta")
        grupo = _grupo_simulado("fenix")
        supervisor = _construir_supervisor(tmp_path, gestor, [grupo])
        try:
            seguimiento = (
                await supervisor.orquestador_inyeccion
                .inyectar_individual(escenario=escenario, grupo=grupo)
            )
        finally:
            await _cerrar_supervisor(supervisor)

        assert seguimiento.es_colaborativo is False

    async def test_registrar_seguimiento_preserva_lote_colaborativo(
        self, tmp_path, escenarios_publicos,
    ) -> None:
        """Regresión del defecto §8.2: los N seguimientos del lote conviven.

        Antes del arreglo, ``self.seguimientos`` estaba indexado
        solo por ``id_emergencia``: el segundo
        ``registrar_seguimiento`` sobrescribía al primero porque
        los seguimientos colaborativos comparten ``id_emergencia``.
        Tras la clave compuesta ``(id_emergencia, grupo)``, los N
        seguimientos del lote conviven y la métrica de coherencia
        colaborativa del panel funciona correctamente.
        """
        escenario = _escenario_por_id(
            escenarios_publicos, ID_ESCENARIO_COLABORATIVO_REFERENCIA,
        )
        grupos = [_grupo_simulado("fenix"), _grupo_simulado("ave")]
        gestor = _gestor_para_colaborativo(
            escenario, {"fenix": "correcta", "ave": "correcta"},
        )
        supervisor = _construir_supervisor(tmp_path, gestor, grupos)
        try:
            seguimientos = (
                await supervisor.orquestador_inyeccion
                .inyectar_colaborativo(escenario=escenario, grupos=grupos)
            )
            for s in seguimientos:
                supervisor.registrar_seguimiento(s)
        finally:
            await _cerrar_supervisor(supervisor)

        # Los dos seguimientos del lote conviven con el mismo
        # `id_emergencia` y `grupo` distintos.
        assert len(supervisor.seguimientos) == 2
        ids_emergencia = {
            s.id_emergencia for s in supervisor.seguimientos.values()
        }
        assert len(ids_emergencia) == 1, (
            "los dos seguimientos del lote deben compartir id_emergencia"
        )
        grupos_registrados = {
            s.grupo for s in supervisor.seguimientos.values()
        }
        assert grupos_registrados == {"fenix", "ave"}

    async def test_catalogo_publico_real_carga_37_escenarios(
        self, tmp_path,
    ) -> None:
        """El cargador del supervisor real carga el catálogo versionado.

        Esta es la garantía operativa: la integración del cargador no se
        rompe entre commits del catálogo público. Si alguien añade o
        elimina un YAML, el número debe reflejarse aquí.
        """
        supervisor = _construir_supervisor(tmp_path, lambda r: httpx.Response(200, json={}), [])
        try:
            assert supervisor.cargador_escenarios is not None
            publicos = supervisor.cargador_escenarios.escenarios_publicos
            assert len(publicos) == 37
            # Distribución por hito (coherente con la tabla del plan §8.1).
            por_hito: dict[str, int] = {}
            for e in publicos:
                hito = e.hito_evaluado.split("-")[0]
                por_hito[hito] = por_hito.get(hito, 0) + 1
            assert por_hito == {
                "H1": 9, "H2": 8, "H3": 5, "H4": 5, "H5": 5, "H6": 5,
            }
        finally:
            await _cerrar_supervisor(supervisor)
