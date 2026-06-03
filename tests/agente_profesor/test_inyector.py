"""Tests del inyector A2A de alertas (fase F3 del plan §12).

Cubren las tres piezas del módulo
``agente_profesor.comportamientos.inyector``:

1. :class:`ClienteInyectorAlertas` — adaptador HTTP que envía
   ``tasks/send`` con ``AlertaEmergencia``. Se prueba con
   ``httpx.MockTransport`` para cada uno de los caminos del
   contrato §3.3 (``resuelto``, ``rechazado``, ``incompleto``,
   ``fallido``, ``timeout``).
2. :func:`aplicar_resultado_a_seguimiento` — función pura que
   cierra un :class:`Seguimiento` con el ``ResultadoInyeccion``.
3. :class:`OrquestadorInyeccion` — coordina la inyección
   individual y la colaborativa. Se prueba con un cliente
   *stub* que registra cada inyección y devuelve resultados
   configurables.

Las pruebas respetan la directriz del usuario: simuladores
(``MockTransport``, stubs) en lugar de servicios reales.
"""

from datetime import datetime, timezone
from typing import Any
from uuid import UUID, uuid4

import httpx
import pytest

from agente_profesor.comportamientos.inyector import (
    ClienteInyectorAlertas,
    OrquestadorInyeccion,
    ResultadoInyeccion,
    SUFIJO_RUTA_A2A,
    aplicar_resultado_a_seguimiento,
)
from agente_profesor.dominio import (
    CriterioAceptacion,
    Escenario,
    GrupoEvaluado,
    PresenciaRegistro,
    coordinacion_colaborativa,
    coordinacion_individual,
)
from agente_profesor.seguimientos import (
    EstadoSeguimiento,
    Seguimiento,
)
from contrato.alerta_emergencia import AlertaEmergencia


INSTANTE_T0 = datetime(2026, 5, 30, 17, 32, 11, tzinfo=timezone.utc)
INSTANTE_T1 = datetime(2026, 5, 30, 17, 32, 26, tzinfo=timezone.utc)
URL_CENTRALITA = "http://192.168.1.10:8110"

# UUID estable usado en los mocks para correlacionar AlertaEmergencia e
# InformeResolucion. Las pruebas que necesitan otro UUID lo declaran
# localmente con `uuid4()`.
ID_EMERGENCIA_PRUEBA: UUID = UUID("12345678-1234-5678-1234-567812345678")


# ─── Helpers de construcción ────────────────────────────────────────────────

def _informe_completo(
    *, id_emergencia: UUID = ID_EMERGENCIA_PRUEBA,
) -> dict[str, Any]:
    """`InformeResolucion` mínimo con todos los campos obligatorios.

    El cuerpo cumple el esquema de
    :class:`contrato.informe_resolucion.InformeResolucion` para que
    pase la validación Pydantic del inyector. El ``id_emergencia``
    se inyecta para que coincida con el de la
    ``AlertaEmergencia`` que el test envía (correlación entre
    petición y respuesta).
    """
    return {
        "id_emergencia": str(id_emergencia),
        "tipo_emergencia": "incendio",
        "prioridad": "alta",
        "ubicacion": {"direccion": "Calle Mayor 14"},
        "estado_final": "resuelta",
        "resumen": "Incendio sofocado",
        "informes_especialistas": [
            {"rol": "bomberos", "completado": True},
        ],
        "traza_participacion": [
            {
                "instante": "2026-05-30T17:32:11Z",
                "agente_id": "centralita_fenix",
                "rol": "centralita",
                "visibilidad": "publico",
                "accion": "recibir_alerta",
                "detalle": "alerta recibida",
            },
        ],
    }


def _respuesta_jsonrpc_completed(informe: dict[str, Any]) -> dict[str, Any]:
    """Envoltura JSON-RPC con `Task completed` y el informe en DataPart."""
    return {
        "jsonrpc": "2.0",
        "result": {
            "id": "task-uuid",
            "status": {
                "state": "completed",
                "message": {
                    "role": "agent",
                    "parts": [
                        {"type": "data", "data": informe},
                    ],
                },
            },
        },
        "id": "req-uuid",
    }


def _respuesta_jsonrpc_failed() -> dict[str, Any]:
    """`Task failed` (centralita rechaza la alerta)."""
    return {
        "jsonrpc": "2.0",
        "result": {
            "id": "task-uuid",
            "status": {
                "state": "failed",
                "message": {"role": "agent", "parts": []},
            },
        },
        "id": "req-uuid",
    }


def _cliente_que_responde(
    cuerpo: dict[str, Any], *, codigo_http: int = 200,
) -> ClienteInyectorAlertas:
    """Construye un ClienteInyectorAlertas con MockTransport predefinido."""
    def gestor(request: httpx.Request) -> httpx.Response:
        assert request.url.path.endswith(SUFIJO_RUTA_A2A)
        assert request.method == "POST"
        return httpx.Response(codigo_http, json=cuerpo)
    transporte = httpx.MockTransport(gestor)
    cliente_http = httpx.AsyncClient(transport=transporte)
    return ClienteInyectorAlertas(cliente_http=cliente_http)


def _alerta_minima(
    *, id_emergencia: UUID = ID_EMERGENCIA_PRUEBA,
) -> AlertaEmergencia:
    """`AlertaEmergencia` Pydantic con solo los campos obligatorios.

    El inyector exige ahora una instancia ya validada (no un dict
    suelto), lo que garantiza que cualquier defecto de la plantilla
    se detecta en el momento de la construcción y no en la red.
    """
    return AlertaEmergencia(
        id_emergencia=id_emergencia,
        texto="Incendio en la calle Mayor 14",
    )


def _crear_escenario(
    *, colaborativo: bool = False, grupos_minimos: int = 2,
) -> Escenario:
    return Escenario(
        id="h3-e5-incendio",
        hito_evaluado="H3-E5",
        descripcion="Incendio con víctima",
        alerta_emergencia={"texto": "Incendio en la calle Mayor 14"},
        criterio_aceptacion=CriterioAceptacion(
            estados_finales_aceptables=("resuelta",),
        ),
        coordinacion_requerida=(
            coordinacion_colaborativa(
                grupos_minimos=grupos_minimos, ventana_segundos=0.1,
            )
            if colaborativo else coordinacion_individual()
        ),
    )


def _crear_grupo(id_grupo: str, *, puerto: int = 8110) -> GrupoEvaluado:
    return GrupoEvaluado(
        id_grupo=id_grupo,
        nombre=f"Equipo {id_grupo.title()}",
        url_centralita=f"http://10.0.0.1:{puerto}",
        presencia_en_registro=PresenciaRegistro.ACTIVO,
        instante_primer_descubrimiento=INSTANTE_T0,
        instante_ultima_presencia=INSTANTE_T0,
    )


# ═══════════════════════════════════════════════════════════════════
#  ClienteInyectorAlertas — adaptador HTTP
# ═══════════════════════════════════════════════════════════════════

@pytest.mark.hito_3
@pytest.mark.asyncio
class TestClienteInyectorTaskCompleted:
    """`Task completed` con `InformeResolucion` válido → resuelto."""

    async def test_inyeccion_satisfactoria_devuelve_resuelto(self) -> None:
        cliente = _cliente_que_responde(
            _respuesta_jsonrpc_completed(_informe_completo()),
        )
        try:
            resultado = await cliente.inyectar_alerta(
                url_a2a=URL_CENTRALITA, alerta=_alerta_minima(),
            )
        finally:
            await cliente.aclose()
        assert resultado.estado_final == "resuelto"
        assert resultado.informe is not None
        assert resultado.task_id  # se generó un UUID

    async def test_post_se_envia_a_endpoint_con_sufijo_a2a(self) -> None:
        urls: list[str] = []
        def gestor(request: httpx.Request) -> httpx.Response:
            urls.append(str(request.url))
            return httpx.Response(200, json=_respuesta_jsonrpc_completed(
                _informe_completo(),
            ))
        cliente_http = httpx.AsyncClient(transport=httpx.MockTransport(gestor))
        cliente = ClienteInyectorAlertas(cliente_http=cliente_http)
        try:
            await cliente.inyectar_alerta(
                url_a2a=URL_CENTRALITA, alerta=_alerta_minima(),
            )
        finally:
            await cliente.aclose()
        assert urls == [f"{URL_CENTRALITA}{SUFIJO_RUTA_A2A}"]


@pytest.mark.hito_3
@pytest.mark.asyncio
class TestClienteInyectorCasosNegativos:
    """Variantes negativas del contrato §3.3."""

    async def test_task_failed_es_rechazado(self) -> None:
        cliente = _cliente_que_responde(_respuesta_jsonrpc_failed())
        try:
            resultado = await cliente.inyectar_alerta(
                url_a2a=URL_CENTRALITA, alerta=_alerta_minima(),
            )
        finally:
            await cliente.aclose()
        assert resultado.estado_final == "rechazado"

    async def test_informe_sin_traza_es_incompleto(self) -> None:
        informe = _informe_completo()
        informe["traza_participacion"] = []
        cliente = _cliente_que_responde(
            _respuesta_jsonrpc_completed(informe),
        )
        try:
            resultado = await cliente.inyectar_alerta(
                url_a2a=URL_CENTRALITA, alerta=_alerta_minima(),
            )
        finally:
            await cliente.aclose()
        assert resultado.estado_final == "incompleto"

    async def test_informe_sin_id_emergencia_es_fallido(self) -> None:
        informe = _informe_completo()
        informe.pop("id_emergencia")
        cliente = _cliente_que_responde(
            _respuesta_jsonrpc_completed(informe),
        )
        try:
            resultado = await cliente.inyectar_alerta(
                url_a2a=URL_CENTRALITA, alerta=_alerta_minima(),
            )
        finally:
            await cliente.aclose()
        assert resultado.estado_final == "fallido"

    async def test_jsonrpc_con_error_es_fallido(self) -> None:
        cliente = _cliente_que_responde({
            "jsonrpc": "2.0",
            "error": {"code": -32601, "message": "Method not found"},
            "id": "req-uuid",
        })
        try:
            resultado = await cliente.inyectar_alerta(
                url_a2a=URL_CENTRALITA, alerta=_alerta_minima(),
            )
        finally:
            await cliente.aclose()
        assert resultado.estado_final == "fallido"

    async def test_timeout_de_red_es_timeout(self) -> None:
        def gestor(request: httpx.Request) -> httpx.Response:
            raise httpx.TimeoutException("muy lento", request=request)
        cliente_http = httpx.AsyncClient(transport=httpx.MockTransport(gestor))
        cliente = ClienteInyectorAlertas(cliente_http=cliente_http)
        try:
            resultado = await cliente.inyectar_alerta(
                url_a2a=URL_CENTRALITA, alerta=_alerta_minima(),
            )
        finally:
            await cliente.aclose()
        assert resultado.estado_final == "timeout"

    async def test_http_500_es_fallido(self) -> None:
        cliente = _cliente_que_responde(
            _respuesta_jsonrpc_completed(_informe_completo()),
            codigo_http=500,
        )
        try:
            resultado = await cliente.inyectar_alerta(
                url_a2a=URL_CENTRALITA, alerta=_alerta_minima(),
            )
        finally:
            await cliente.aclose()
        assert resultado.estado_final == "fallido"


# ═══════════════════════════════════════════════════════════════════
#  aplicar_resultado_a_seguimiento — función pura
# ═══════════════════════════════════════════════════════════════════

@pytest.mark.hito_3
class TestAplicarResultadoASeguimiento:
    """Verifica el mapeo del estado_final al EstadoSeguimiento."""

    def _seguimiento(self) -> Seguimiento:
        return Seguimiento(
            id_emergencia="emer-1",
            grupo="fenix",
            url_destino=URL_CENTRALITA,
            escenario_id="h3-e5-incendio",
            hito_evaluado="H3-E5",
        )

    def test_resuelto_cierra_con_informe_y_traza(self) -> None:
        seg = self._seguimiento()
        resultado = ResultadoInyeccion(
            estado_final="resuelto", task_id="t",
            informe=_informe_completo(),
        )
        aplicar_resultado_a_seguimiento(
            seg, resultado, instante=INSTANTE_T0,
        )
        assert seg.estado == EstadoSeguimiento.RESUELTO
        assert seg.tipo_emergencia == "incendio"
        assert len(seg.traza_participacion) == 1

    def test_incompleto_conserva_informe_pero_marca_motivo(self) -> None:
        seg = self._seguimiento()
        resultado = ResultadoInyeccion(
            estado_final="incompleto", task_id="t",
            informe={"id_emergencia": "emer-1", "traza_participacion": []},
            motivo="traza vacía",
        )
        aplicar_resultado_a_seguimiento(
            seg, resultado, instante=INSTANTE_T0,
        )
        assert seg.estado == EstadoSeguimiento.INCOMPLETO
        assert seg.error == "traza vacía"

    def test_rechazado_pone_motivo_y_no_informe(self) -> None:
        seg = self._seguimiento()
        resultado = ResultadoInyeccion(
            estado_final="rechazado", task_id="t",
            motivo="Task failed",
        )
        aplicar_resultado_a_seguimiento(
            seg, resultado, instante=INSTANTE_T0,
        )
        assert seg.estado == EstadoSeguimiento.RECHAZADO
        assert seg.error == "Task failed"

    def test_timeout_marca_estado_y_error(self) -> None:
        seg = self._seguimiento()
        resultado = ResultadoInyeccion(
            estado_final="timeout", task_id="t",
            motivo="sin respuesta",
        )
        aplicar_resultado_a_seguimiento(
            seg, resultado, instante=INSTANTE_T0,
        )
        assert seg.estado == EstadoSeguimiento.TIMEOUT


# ═══════════════════════════════════════════════════════════════════
#  OrquestadorInyeccion — individual y colaborativo
# ═══════════════════════════════════════════════════════════════════

class _ClienteInyectorStub:
    """Simulador del cliente que registra llamadas y devuelve respuestas.

    Cada llamada recibe un `task_id` distinto generado por el stub
    (`stub-1`, `stub-2`, ...) para que las pruebas puedan
    distinguir las inyecciones entre sí sin acoplarse al UUID que
    el cliente real generaría.
    """

    def __init__(self, resultado_por_defecto: ResultadoInyeccion) -> None:
        self._resultado_plantilla = resultado_por_defecto
        self.llamadas: list[dict[str, Any]] = []

    async def inyectar_alerta(
        self,
        *,
        url_a2a: str,
        alerta: dict[str, Any],
        es_colaborativa: bool = False,
    ) -> ResultadoInyeccion:
        numero_llamada = len(self.llamadas) + 1
        self.llamadas.append({
            "url_a2a": url_a2a,
            "alerta": dict(alerta),
            "es_colaborativa": es_colaborativa,
        })
        # Devolvemos una copia del resultado plantilla con un
        # task_id único por llamada, para que las pruebas vean
        # task_ids distintos cuando hay varias inyecciones.
        return ResultadoInyeccion(
            estado_final=self._resultado_plantilla.estado_final,
            task_id=f"stub-{numero_llamada}",
            informe=self._resultado_plantilla.informe,
            motivo=self._resultado_plantilla.motivo,
        )

    async def aclose(self) -> None:
        return None


@pytest.mark.hito_3
@pytest.mark.asyncio
class TestOrquestadorIndividual:
    """`inyectar_individual()`: una sola Centralita."""

    async def test_inyeccion_individual_devuelve_seguimiento_resuelto(self) -> None:
        stub = _ClienteInyectorStub(ResultadoInyeccion(
            estado_final="resuelto", task_id="task-1",
            informe=_informe_completo(),
        ))
        orquestador = OrquestadorInyeccion(stub)
        escenario = _crear_escenario(colaborativo=False)
        grupo = _crear_grupo("fenix")
        seguimiento = await orquestador.inyectar_individual(
            escenario=escenario, grupo=grupo,
        )
        assert seguimiento.estado == EstadoSeguimiento.RESUELTO
        assert seguimiento.grupo == "fenix"
        assert seguimiento.hito_evaluado == "H3-E5"
        assert seguimiento.es_colaborativo is False
        assert len(stub.llamadas) == 1
        llamada = stub.llamadas[0]
        assert llamada["url_a2a"] == grupo.url_centralita
        # La alerta lleva los campos del escenario + los del runtime:
        assert llamada["alerta"]["texto"] == "Incendio en la calle Mayor 14"
        assert llamada["alerta"]["hito_evaluado"] == "H3-E5"
        assert llamada["alerta"]["coordinacion"] == ["fenix"]
        assert "id_emergencia" in llamada["alerta"]

    async def test_inyeccion_individual_propaga_estado_terminal(self) -> None:
        stub = _ClienteInyectorStub(ResultadoInyeccion(
            estado_final="rechazado", task_id="task-1",
            motivo="centralita devolvió failed",
        ))
        orquestador = OrquestadorInyeccion(stub)
        seguimiento = await orquestador.inyectar_individual(
            escenario=_crear_escenario(), grupo=_crear_grupo("fenix"),
        )
        assert seguimiento.estado == EstadoSeguimiento.RECHAZADO


@pytest.mark.hito_3
@pytest.mark.asyncio
class TestOrquestadorColaborativo:
    """`inyectar_colaborativo()`: varias Centralitas en lote."""

    async def test_inyeccion_colaborativa_abre_un_seguimiento_por_grupo(self) -> None:
        stub = _ClienteInyectorStub(ResultadoInyeccion(
            estado_final="resuelto", task_id="task-1",
            informe=_informe_completo(),
        ))
        orquestador = OrquestadorInyeccion(stub)
        escenario = _crear_escenario(colaborativo=True, grupos_minimos=2)
        grupos = [_crear_grupo("fenix", puerto=8110),
                  _crear_grupo("quercus", puerto=8120)]
        seguimientos = await orquestador.inyectar_colaborativo(
            escenario=escenario, grupos=grupos,
        )
        assert len(seguimientos) == 2
        # Mismo id_emergencia (correlador del lote), distintos task_id:
        assert seguimientos[0].id_emergencia == seguimientos[1].id_emergencia
        assert seguimientos[0].task_id != seguimientos[1].task_id
        # Todos colaborativos:
        assert all(s.es_colaborativo for s in seguimientos)
        # Una llamada por grupo:
        assert len(stub.llamadas) == 2
        # Cada llamada lleva el campo `coordinacion` con los dos grupos:
        for llamada in stub.llamadas:
            assert set(llamada["alerta"]["coordinacion"]) == {"fenix", "quercus"}
            assert llamada["es_colaborativa"] is True

    async def test_inyeccion_colaborativa_rechaza_grupos_insuficientes(self) -> None:
        stub = _ClienteInyectorStub(ResultadoInyeccion(
            estado_final="resuelto", task_id="task-1",
            informe=_informe_completo(),
        ))
        orquestador = OrquestadorInyeccion(stub)
        escenario = _crear_escenario(colaborativo=True, grupos_minimos=3)
        grupos = [_crear_grupo("fenix")]
        with pytest.raises(ValueError):
            await orquestador.inyectar_colaborativo(
                escenario=escenario, grupos=grupos,
            )

    async def test_inyeccion_colaborativa_rechaza_escenario_individual(self) -> None:
        stub = _ClienteInyectorStub(ResultadoInyeccion(
            estado_final="resuelto", task_id="task-1",
            informe=_informe_completo(),
        ))
        orquestador = OrquestadorInyeccion(stub)
        with pytest.raises(ValueError):
            await orquestador.inyectar_colaborativo(
                escenario=_crear_escenario(colaborativo=False),
                grupos=[_crear_grupo("fenix"), _crear_grupo("quercus")],
            )
