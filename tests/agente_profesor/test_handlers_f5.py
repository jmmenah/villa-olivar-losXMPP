"""Tests de los handlers HTTP del Nivel 3 (fase F5).

Cubren los tres endpoints nuevos del bloque del modo examen y los
escenarios colaborativos:

- ``GET  /supervisor/api/catalogo-escenarios`` — diálogo *"Probar
  escenario"*.
- ``POST /supervisor/api/recargar-catalogos`` — botón *"Recargar
  catálogos"* del diálogo.
- ``POST /supervisor/api/probar-escenario`` — lanzamiento de un
  escenario individual o colaborativo.

También se cubre la integración con ``_construir_estado``: la
cabecera ``examen`` y la lista ``lotes_colaborativos`` quedan
materializadas en el JSON que consume el panel.

Se usa el fixture ``aiohttp_client`` (igual que el resto del bloque
``test_handlers.py``) con un agente simulado que expone el catálogo
N3 (``cargador_escenarios``, ``orquestador_inyeccion``) en lugar de
:class:`SupervisorEmergencias`, en línea con la decisión de F4
(frontend N3 + serializador, sin integrar al supervisor).
"""

from __future__ import annotations

from datetime import datetime, timezone

import pytest
from aiohttp import web

from agente_profesor.dominio import (
    AgentePublico,
    CriterioAceptacion,
    Escenario,
    EstadoObservado,
    GrupoEvaluado,
    PresenciaRegistro,
    ROL_CENTRALITA,
    coordinacion_colaborativa,
    coordinacion_individual,
)
from agente_profesor.web.coherencia_colaborativa import (
    COHERENCIA_UNIFORME,
)
from agente_profesor.web.handlers import (
    _construir_estado,
    _contar_grupos_inyectables,
    registrar_rutas,
)


INSTANTE = datetime(2026, 5, 16, 17, 32, 11, tzinfo=timezone.utc)

CABECERAS_XHR = {"X-Requested-With": "XMLHttpRequest"}


# ─── Construcción de objetos sintéticos ─────────────────────────────────────

def _escenario_individual(
    *, id_: str = "h3-e5-incendio",
) -> Escenario:
    return Escenario(
        id=id_,
        hito_evaluado="H3-E5",
        descripcion="Incendio con víctima",
        alerta_emergencia={"texto": "Incendio en la calle Mayor 14"},
        criterio_aceptacion=CriterioAceptacion(
            estados_finales_aceptables=("resuelta",),
            roles_requeridos=("bomberos",),
        ),
        coordinacion_requerida=coordinacion_individual(),
    )


def _escenario_colaborativo(
    *, id_: str = "h5-e1-cooperacion", grupos_minimos: int = 2,
) -> Escenario:
    return Escenario(
        id=id_,
        hito_evaluado="H5-E1",
        descripcion="Cooperación inter-grupo",
        alerta_emergencia={"texto": "Incidente con dos grupos"},
        criterio_aceptacion=CriterioAceptacion(
            estados_finales_aceptables=("resuelta",),
        ),
        coordinacion_requerida=coordinacion_colaborativa(
            grupos_minimos=grupos_minimos, ventana_segundos=5.0,
        ),
    )


def _grupo(
    *, id_grupo: str,
    presencia: PresenciaRegistro = PresenciaRegistro.ACTIVO,
) -> GrupoEvaluado:
    centralita = AgentePublico(
        rol=ROL_CENTRALITA,
        url_a2a=f"http://192.168.1.10:8{id_grupo[:3]}",
        agente_id=f"id-{id_grupo}-centralita",
        instante_primer_descubrimiento=INSTANTE,
        instante_ultima_presencia=INSTANTE,
        estado_observado=EstadoObservado.OPERATIVO,
    )
    return GrupoEvaluado(
        id_grupo=id_grupo,
        nombre=id_grupo.capitalize(),
        url_centralita=f"http://192.168.1.10:8{id_grupo[:3]}",
        presencia_en_registro=presencia,
        instante_primer_descubrimiento=INSTANTE,
        instante_ultima_presencia=INSTANTE,
        publicos=[centralita],
    )


class _CargadorSimulado:
    """Simulador de :class:`CargadorEscenarios` para los tests."""

    def __init__(self, publicos, examen) -> None:
        self.escenarios_publicos = list(publicos)
        self.escenarios_examen = list(examen)
        self.recargas: list[tuple[list, list]] = []
        self.proximo_publicos = list(publicos)
        self.proximo_examen = list(examen)

    def recargar(self):
        self.recargas.append(
            (list(self.proximo_publicos), list(self.proximo_examen)),
        )
        self.escenarios_publicos = list(self.proximo_publicos)
        self.escenarios_examen = list(self.proximo_examen)


class _OrquestadorSimulado:
    """Simulador del :class:`OrquestadorInyeccion` de F3.

    Reproduce la firma real del orquestador (recibe ``GrupoEvaluado``,
    no ids sueltos) para que los tests detecten las mismas
    inconsistencias que la integración produciría en tiempo real.
    """

    def __init__(self) -> None:
        self.individual_calls: list[tuple[str, str]] = []
        self.colaborativo_calls: list[tuple[str, list[str]]] = []

    async def inyectar_individual(self, *, escenario, grupo):
        self.individual_calls.append((escenario.id, grupo.id_grupo))
        return _FakeSeguimiento(
            id_emergencia="emer-1", grupo=grupo.id_grupo, task_id="t-1",
        )

    async def inyectar_colaborativo(self, *, escenario, grupos):
        ids = [g.id_grupo for g in grupos]
        self.colaborativo_calls.append((escenario.id, list(ids)))
        return [
            _FakeSeguimiento(
                id_emergencia="emer-col-1",
                grupo=id_grupo,
                task_id=f"t-{i}",
            )
            for i, id_grupo in enumerate(ids, start=1)
        ]


class _FakeSeguimiento:
    """Mini DTO devuelto por el orquestador simulado."""

    def __init__(self, *, id_emergencia, grupo, task_id) -> None:
        self.id_emergencia = id_emergencia
        self.grupo = grupo
        self.task_id = task_id


class _AgenteSimulado:
    """Agente que expone los atributos consumidos por los handlers N3."""

    def __init__(
        self,
        *,
        catalogo_grupos: dict[str, GrupoEvaluado] | None = None,
        cargador: _CargadorSimulado | None = None,
        orquestador: _OrquestadorSimulado | None = None,
        modo: str = "activo",
        seguimientos: list | None = None,
    ) -> None:
        self.registro_grupos_evaluados = catalogo_grupos or {}
        self.cargador_escenarios = cargador
        self.orquestador_inyeccion = orquestador
        self.modo = modo
        self.seguimientos = seguimientos or []
        self.log_eventos: list = []
        self.jid = "profesor_emergencias@—"
        # Seguimientos registrados por el handler tras inyectar; permite
        # verificar que la inyección se refleja en el panel.
        self.seguimientos_registrados: list = []

    def registrar_seguimiento(self, seguimiento) -> None:
        """Registra un seguimiento (doble del método real del supervisor)."""
        self.seguimientos_registrados.append(seguimiento)


def _construir_cliente_factory():
    """Helper de fábrica: devuelve `(crear_cliente, agente_inyectable)`.

    Cada test instancia su agente, lo asigna y arranca el cliente.
    """
    async def crear_cliente(aiohttp_client, agente):
        app = web.Application()
        registrar_rutas(app)
        app["agente"] = agente
        return await aiohttp_client(app)
    return crear_cliente


# ─── handler_catalogo_escenarios ────────────────────────────────────────────

@pytest.mark.hito_3
class TestHandlerCatalogoEscenarios:
    """`handler_catalogo_escenarios` expone el catálogo cargado."""

    async def test_sin_cargador_devuelve_forma_neutra(
        self, aiohttp_client,
    ) -> None:
        crear = _construir_cliente_factory()
        cliente = await crear(aiohttp_client, _AgenteSimulado())
        resp = await cliente.get("/supervisor/api/catalogo-escenarios")
        assert resp.status == 200
        cuerpo = await resp.json()
        assert cuerpo == {
            "publicos": {"total": 0, "por_hito": {}},
            "examen": {"total": 0, "por_hito": {}},
            "modo_examen_activo": False,
            "grupos_publicos_inyectables": 0,
        }

    async def test_con_cargador_devuelve_catalogo_serializado(
        self, aiohttp_client,
    ) -> None:
        cargador = _CargadorSimulado(
            publicos=[
                _escenario_individual(id_="h1-e1"),
                _escenario_colaborativo(id_="h5-e1"),
            ],
            examen=[],
        )
        agente = _AgenteSimulado(
            catalogo_grupos={
                "fenix": _grupo(id_grupo="fenix"),
                "ave": _grupo(id_grupo="ave"),
            },
            cargador=cargador,
        )
        cliente = await _construir_cliente_factory()(aiohttp_client, agente)
        resp = await cliente.get("/supervisor/api/catalogo-escenarios")
        cuerpo = await resp.json()
        assert cuerpo["publicos"]["total"] == 2
        assert cuerpo["examen"]["total"] == 0
        assert cuerpo["modo_examen_activo"] is False
        assert cuerpo["grupos_publicos_inyectables"] == 2

    async def test_modo_examen_activo_si_hay_yaml_en_examen(
        self, aiohttp_client,
    ) -> None:
        cargador = _CargadorSimulado(
            publicos=[],
            examen=[_escenario_individual(id_="h5-e1-secreto")],
        )
        cliente = await _construir_cliente_factory()(
            aiohttp_client, _AgenteSimulado(cargador=cargador),
        )
        resp = await cliente.get("/supervisor/api/catalogo-escenarios")
        cuerpo = await resp.json()
        assert cuerpo["modo_examen_activo"] is True
        assert cuerpo["examen"]["total"] == 1


# ─── handler_recargar_catalogos ─────────────────────────────────────────────

@pytest.mark.hito_3
class TestHandlerRecargarCatalogos:
    """`handler_recargar_catalogos` invoca al cargador."""

    async def test_sin_cabecera_xhr_devuelve_403(
        self, aiohttp_client,
    ) -> None:
        cliente = await _construir_cliente_factory()(
            aiohttp_client, _AgenteSimulado(),
        )
        resp = await cliente.post(
            "/supervisor/api/recargar-catalogos", json={},
        )
        assert resp.status == 403

    async def test_sin_cargador_devuelve_409(
        self, aiohttp_client,
    ) -> None:
        cliente = await _construir_cliente_factory()(
            aiohttp_client, _AgenteSimulado(),
        )
        resp = await cliente.post(
            "/supervisor/api/recargar-catalogos",
            json={}, headers=CABECERAS_XHR,
        )
        assert resp.status == 409

    async def test_recarga_satisfactoria_devuelve_catalogo(
        self, aiohttp_client,
    ) -> None:
        cargador = _CargadorSimulado(
            publicos=[_escenario_individual(id_="h1-e1")],
            examen=[],
        )
        cargador.proximo_publicos = [_escenario_individual(id_="h1-e1")]
        cargador.proximo_examen = [_escenario_individual(id_="h5-e1-secreto")]
        cliente = await _construir_cliente_factory()(
            aiohttp_client, _AgenteSimulado(cargador=cargador),
        )
        resp = await cliente.post(
            "/supervisor/api/recargar-catalogos",
            json={}, headers=CABECERAS_XHR,
        )
        assert resp.status == 200
        cuerpo = await resp.json()
        assert cuerpo["estado"] == "recargado"
        assert cuerpo["modo_examen_activo"] is True
        assert cuerpo["examen"]["total"] == 1
        assert len(cargador.recargas) == 1


# ─── handler_probar_escenario ──────────────────────────────────────────────

def _agente_listo_para_probar(*, escenarios=None, grupos=None):
    if escenarios is None:
        escenarios = [_escenario_individual()]
    cargador = _CargadorSimulado(publicos=escenarios, examen=[])
    return _AgenteSimulado(
        catalogo_grupos=grupos or {
            "fenix": _grupo(id_grupo="fenix"),
            "ave": _grupo(id_grupo="ave"),
        },
        cargador=cargador,
        orquestador=_OrquestadorSimulado(),
    )


@pytest.mark.hito_3
class TestHandlerProbarEscenario:
    """`handler_probar_escenario` valida cuerpo, catálogo y grupos."""

    async def test_modo_consulta_devuelve_409(
        self, aiohttp_client,
    ) -> None:
        agente = _agente_listo_para_probar()
        agente.modo = "consulta"
        cliente = await _construir_cliente_factory()(aiohttp_client, agente)
        resp = await cliente.post(
            "/supervisor/api/probar-escenario",
            json={"escenario_id": "h3-e5-incendio", "grupos": ["fenix"]},
            headers=CABECERAS_XHR,
        )
        assert resp.status == 409

    async def test_individual_correcto_invoca_orquestador(
        self, aiohttp_client,
    ) -> None:
        agente = _agente_listo_para_probar()
        cliente = await _construir_cliente_factory()(aiohttp_client, agente)
        resp = await cliente.post(
            "/supervisor/api/probar-escenario",
            json={"escenario_id": "h3-e5-incendio", "grupos": ["fenix"]},
            headers=CABECERAS_XHR,
        )
        assert resp.status == 200
        cuerpo = await resp.json()
        assert cuerpo["estado"] == "lanzado"
        assert cuerpo["es_colaborativo"] is False
        assert cuerpo["grupos"] == ["fenix"]
        assert (
            agente.orquestador_inyeccion.individual_calls
            == [("h3-e5-incendio", "fenix")]
        )
        # El seguimiento se registra para que aparezca en el panel.
        assert len(agente.seguimientos_registrados) == 1

    async def test_colaborativo_correcto_invoca_orquestador(
        self, aiohttp_client,
    ) -> None:
        agente = _agente_listo_para_probar(
            escenarios=[_escenario_colaborativo(grupos_minimos=2)],
        )
        cliente = await _construir_cliente_factory()(aiohttp_client, agente)
        resp = await cliente.post(
            "/supervisor/api/probar-escenario",
            json={
                "escenario_id": "h5-e1-cooperacion",
                "grupos": ["fenix", "ave"],
            },
            headers=CABECERAS_XHR,
        )
        assert resp.status == 200
        cuerpo = await resp.json()
        assert cuerpo["es_colaborativo"] is True
        assert cuerpo["grupos"] == ["fenix", "ave"]
        assert (
            agente.orquestador_inyeccion.colaborativo_calls
            == [("h5-e1-cooperacion", ["fenix", "ave"])]
        )
        # Un seguimiento registrado por cada grupo del lote colaborativo.
        assert len(agente.seguimientos_registrados) == 2

    async def test_escenario_inexistente_400(
        self, aiohttp_client,
    ) -> None:
        agente = _agente_listo_para_probar()
        cliente = await _construir_cliente_factory()(aiohttp_client, agente)
        resp = await cliente.post(
            "/supervisor/api/probar-escenario",
            json={"escenario_id": "fantasma", "grupos": ["fenix"]},
            headers=CABECERAS_XHR,
        )
        assert resp.status == 400

    async def test_colaborativo_sin_grupos_suficientes_400(
        self, aiohttp_client,
    ) -> None:
        agente = _agente_listo_para_probar(
            escenarios=[_escenario_colaborativo(grupos_minimos=3)],
        )
        cliente = await _construir_cliente_factory()(aiohttp_client, agente)
        resp = await cliente.post(
            "/supervisor/api/probar-escenario",
            json={
                "escenario_id": "h5-e1-cooperacion",
                "grupos": ["fenix", "ave"],
            },
            headers=CABECERAS_XHR,
        )
        assert resp.status == 400

    async def test_individual_con_varios_grupos_400(
        self, aiohttp_client,
    ) -> None:
        agente = _agente_listo_para_probar()
        cliente = await _construir_cliente_factory()(aiohttp_client, agente)
        resp = await cliente.post(
            "/supervisor/api/probar-escenario",
            json={
                "escenario_id": "h3-e5-incendio",
                "grupos": ["fenix", "ave"],
            },
            headers=CABECERAS_XHR,
        )
        assert resp.status == 400

    async def test_grupo_ausente_no_es_inyectable_400(
        self, aiohttp_client,
    ) -> None:
        grupos = {
            "fenix": _grupo(
                id_grupo="fenix", presencia=PresenciaRegistro.AUSENTE,
            ),
        }
        agente = _agente_listo_para_probar(grupos=grupos)
        cliente = await _construir_cliente_factory()(aiohttp_client, agente)
        resp = await cliente.post(
            "/supervisor/api/probar-escenario",
            json={"escenario_id": "h3-e5-incendio", "grupos": ["fenix"]},
            headers=CABECERAS_XHR,
        )
        assert resp.status == 400


# ─── Integración con _construir_estado ──────────────────────────────────────

@pytest.mark.hito_3
class TestConstruirEstadoF5:
    """`_construir_estado` propaga el banner y los lotes colaborativos."""

    def test_examen_activo_se_propaga_al_state(self) -> None:
        cargador = _CargadorSimulado(
            publicos=[],
            examen=[_escenario_individual(id_="h5-secreto")],
        )
        agente = _AgenteSimulado(cargador=cargador)
        estado = _construir_estado(agente, modo_app="activo")
        assert estado["examen"] == {
            "activo": True, "total": 1, "publicos": 0,
        }

    def test_examen_inactivo_si_no_hay_cargador(self) -> None:
        estado = _construir_estado(_AgenteSimulado(), modo_app="activo")
        assert estado["examen"] == {
            "activo": False, "total": 0, "publicos": 0,
        }

    def test_resumen_incluye_conteo_de_publicos(self) -> None:
        """El resumen lleva los públicos para que el banner los muestre.

        El frontend usa ``examen.publicos`` junto a ``examen.total``
        para pintar "N públicos + M de examen (N+M en total)". Sin
        este conteo el banner solo podría mostrar el catálogo de
        examen y daría una falsa impresión de que solo hay 53
        escenarios cuando en realidad están cargados también los
        37 públicos.
        """
        cargador = _CargadorSimulado(
            publicos=[
                _escenario_individual(id_="h1-1"),
                _escenario_individual(id_="h1-2"),
                _escenario_individual(id_="h1-3"),
            ],
            examen=[_escenario_individual(id_="h5-secreto")],
        )
        agente = _AgenteSimulado(cargador=cargador)
        estado = _construir_estado(agente, modo_app="activo")
        assert estado["examen"]["publicos"] == 3
        assert estado["examen"]["total"] == 1

    def test_lote_colaborativo_aparece_con_metrica_uniforme(self) -> None:
        cargador = _CargadorSimulado(
            publicos=[_escenario_colaborativo(grupos_minimos=2)],
            examen=[],
        )
        seguimientos = [
            {
                "id_emergencia": "emer-1",
                "escenario_id": "h5-e1-cooperacion",
                "hito_evaluado": "H5-E1",
                "grupo": "fenix",
                "es_colaborativo": True,
                "estado": "RESUELTO",
                "informe": {"estado_final": "resuelta"},
                "traza_participacion": [{"rol": "bomberos"}],
            },
            {
                "id_emergencia": "emer-1",
                "escenario_id": "h5-e1-cooperacion",
                "hito_evaluado": "H5-E1",
                "grupo": "ave",
                "es_colaborativo": True,
                "estado": "RESUELTO",
                "informe": {"estado_final": "resuelta"},
                "traza_participacion": [{"rol": "sanitario"}],
            },
        ]
        agente = _AgenteSimulado(
            cargador=cargador, seguimientos=seguimientos,
        )
        estado = _construir_estado(agente, modo_app="activo")
        assert len(estado["lotes_colaborativos"]) == 1
        lote = estado["lotes_colaborativos"][0]
        assert lote["id_emergencia"] == "emer-1"
        assert lote["coherencia"] == COHERENCIA_UNIFORME
        assert lote["escenario_id"] == "h5-e1-cooperacion"
        assert lote["hito_evaluado"] == "H5-E1"


# ─── _contar_grupos_inyectables ─────────────────────────────────────────────

@pytest.mark.hito_3
class TestContarGruposInyectables:
    """Cubre la heurística del recuento de grupos disponibles."""

    def test_cuenta_grupos_activos_y_parciales(self) -> None:
        grupos = {
            "fenix": _grupo(
                id_grupo="fenix", presencia=PresenciaRegistro.ACTIVO,
            ),
            "ave": _grupo(
                id_grupo="ave", presencia=PresenciaRegistro.PARCIAL,
            ),
            "zafir": _grupo(
                id_grupo="zafir", presencia=PresenciaRegistro.AUSENTE,
            ),
        }
        agente = _AgenteSimulado(catalogo_grupos=grupos)
        assert _contar_grupos_inyectables(agente) == 2

    def test_sin_catalogo_devuelve_cero(self) -> None:
        agente = _AgenteSimulado()
        agente.registro_grupos_evaluados = None
        assert _contar_grupos_inyectables(agente) == 0
