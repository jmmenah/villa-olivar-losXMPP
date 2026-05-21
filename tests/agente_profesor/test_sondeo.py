"""Tests unitarios del sondeo A2A periódico (fase F2 del plan §12).

Cubren las tres piezas del módulo
``agente_profesor.comportamientos.sondeo``:

1. :class:`ClienteSondeoPublicos` — adaptador HTTP que envía
   ``tasks/send`` con ``ConsultaEstado``. Se prueba con un
   simulador ``httpx.MockTransport`` que escenifica cada uno de
   los caminos del cuerpo de respuesta JSON-RPC (`Task completed`
   con `EstadoAgente` válido, `Task failed`, `DataPart`
   irreconocible, timeout de red, código HTTP distinto de 200).

2. :func:`aplicar_estado_observado` — función pura que vuelca un
   :class:`ResultadoSondeo` al :class:`AgentePublico`. Se verifican
   las reglas de actualización de cada campo en cada uno de los
   cuatro estados observados posibles.

3. :class:`TareaSondeoPeriodico` — bucle ``asyncio`` que combina
   ambas piezas. Se prueba con un *stub* de cliente que cuenta
   llamadas y devuelve resultados predefinidos, sin tocar la red.

El módulo entero respeta la directriz del usuario para F2: las
pruebas que tocan la implementación del agente supervisor usan
**objetos simulados** (``MockTransport`` y *stubs*) en lugar de
hablar con el registro o con Centralitas reales.
"""

from datetime import datetime, timezone
from typing import Any

import httpx
import pytest

from agente_profesor.comportamientos.sondeo import (
    ClienteSondeoPublicos,
    ResultadoSondeo,
    SUFIJO_RUTA_A2A,
    TareaSondeoPeriodico,
    aplicar_estado_observado,
)
from agente_profesor.dominio import (
    AgentePublico,
    EstadoObservado,
    GrupoEvaluado,
    PresenciaRegistro,
)


# ─── Datos compartidos ─────────────────────────────────────────────────────

INSTANTE_T0 = datetime(2026, 5, 30, 17, 32, 11, tzinfo=timezone.utc)
INSTANTE_T1 = datetime(2026, 5, 30, 17, 32, 26, tzinfo=timezone.utc)

URL_AGENTE = "http://192.168.1.11:8110"


def _respuesta_jsonrpc_completed(
    estado: str,
    *,
    rol: str = "centralita",
    emergencia_actual: str | None = None,
) -> dict[str, Any]:
    """Construye una respuesta JSON-RPC con `Task completed` y `EstadoAgente`."""
    datos_estado_agente: dict[str, Any] = {
        "agente_id": "centralita_fenix",
        "rol": rol,
        "estado": estado,
        "momento": INSTANTE_T0.isoformat(),
    }
    if emergencia_actual is not None:
        datos_estado_agente["emergencia_actual"] = emergencia_actual

    return {
        "jsonrpc": "2.0",
        "result": {
            "id": "task-uuid",
            "status": {
                "state": "completed",
                "message": {
                    "role": "agent",
                    "parts": [
                        {"type": "data", "data": datos_estado_agente},
                    ],
                },
            },
        },
        "id": "req-uuid",
    }


def _respuesta_jsonrpc_failed() -> dict[str, Any]:
    """Respuesta JSON-RPC con `Task failed` (la centralita rechaza el sondeo)."""
    return {
        "jsonrpc": "2.0",
        "result": {
            "id": "task-uuid",
            "status": {
                "state": "failed",
                "message": {
                    "role": "agent",
                    "parts": [
                        {"type": "data", "data": {"motivo": "boom"}},
                    ],
                },
            },
        },
        "id": "req-uuid",
    }


def _crear_cliente_con_respuesta(
    respuesta_json: dict[str, Any],
    *,
    codigo_http: int = 200,
) -> ClienteSondeoPublicos:
    """Construye un `ClienteSondeoPublicos` con MockTransport que devuelve `respuesta_json`."""
    def gestor(request: httpx.Request) -> httpx.Response:
        # Verificamos también que la URL incluye el sufijo A2A.
        assert request.url.path.endswith(SUFIJO_RUTA_A2A)
        assert request.method == "POST"
        return httpx.Response(codigo_http, json=respuesta_json)

    transporte = httpx.MockTransport(gestor)
    cliente_http = httpx.AsyncClient(transport=transporte)
    return ClienteSondeoPublicos(cliente_http=cliente_http)


def _crear_publico_recien_descubierto(
    *, rol: str = "centralita", url: str = URL_AGENTE,
) -> AgentePublico:
    """Construye un `AgentePublico` recién descubierto (sin sondear)."""
    return AgentePublico(
        rol=rol,
        url_a2a=url,
        agente_id=f"{rol}-fenix-1",
        instante_primer_descubrimiento=INSTANTE_T0,
        instante_ultima_presencia=INSTANTE_T0,
    )


# ═══════════════════════════════════════════════════════════════════
#  ClienteSondeoPublicos — adaptador HTTP
# ═══════════════════════════════════════════════════════════════════

@pytest.mark.hito_2
@pytest.mark.asyncio
class TestClienteSondeoTaskCompleted:
    """Verifica el camino feliz: `Task completed` con `EstadoAgente` válido."""

    async def test_devuelve_operativo_y_conserva_el_detalle(self) -> None:
        """Respuesta válida → OPERATIVO con la cadena 'estado' que envió el grupo."""
        cliente = _crear_cliente_con_respuesta(
            _respuesta_jsonrpc_completed("libre"),
        )
        try:
            resultado = await cliente.sondear_publico(
                URL_AGENTE, rol="centralita",
            )
        finally:
            await cliente.aclose()
        assert resultado.estado_observado is EstadoObservado.OPERATIVO
        assert resultado.detalle_estado == "libre"
        assert resultado.emergencia_actual is None

    async def test_conserva_emergencia_actual_cuando_el_grupo_la_informa(self) -> None:
        """Si el `EstadoAgente` trae `emergencia_actual`, se conserva en el resultado."""
        cliente = _crear_cliente_con_respuesta(
            _respuesta_jsonrpc_completed(
                "ocupado",
                emergencia_actual="2efae4fb-ef5e-5920-989d-957b9a511bff",
            ),
        )
        try:
            resultado = await cliente.sondear_publico(
                URL_AGENTE, rol="centralita",
            )
        finally:
            await cliente.aclose()
        assert resultado.estado_observado is EstadoObservado.OPERATIVO
        assert resultado.detalle_estado == "ocupado"
        assert resultado.emergencia_actual == "2efae4fb-ef5e-5920-989d-957b9a511bff"

    async def test_post_se_envia_a_la_url_con_sufijo_a2a(self) -> None:
        """Confirmamos que el cliente añade `/a2a` a la URL base del agente."""
        urls_invocadas: list[str] = []

        def gestor(request: httpx.Request) -> httpx.Response:
            urls_invocadas.append(str(request.url))
            return httpx.Response(
                200, json=_respuesta_jsonrpc_completed("libre"),
            )

        cliente_http = httpx.AsyncClient(transport=httpx.MockTransport(gestor))
        cliente = ClienteSondeoPublicos(cliente_http=cliente_http)
        try:
            await cliente.sondear_publico(URL_AGENTE, rol="centralita")
        finally:
            await cliente.aclose()
        assert len(urls_invocadas) == 1
        assert urls_invocadas[0] == f"{URL_AGENTE}{SUFIJO_RUTA_A2A}"


@pytest.mark.hito_2
@pytest.mark.asyncio
class TestClienteSondeoCasosDegradados:
    """Verifica las respuestas que el sondeo marca como DEGRADADO."""

    async def test_task_failed_es_degradado(self) -> None:
        """El agente responde pero la `Task` termina en `failed`."""
        cliente = _crear_cliente_con_respuesta(_respuesta_jsonrpc_failed())
        try:
            resultado = await cliente.sondear_publico(
                URL_AGENTE, rol="centralita",
            )
        finally:
            await cliente.aclose()
        assert resultado.estado_observado is EstadoObservado.DEGRADADO

    async def test_data_part_sin_estado_es_degradado(self) -> None:
        """Si el `EstadoAgente` no trae el campo `estado`, es degradado."""
        respuesta = _respuesta_jsonrpc_completed("libre")
        # Eliminamos el campo `estado` del data part.
        respuesta["result"]["status"]["message"]["parts"][0]["data"].pop(
            "estado",
        )
        cliente = _crear_cliente_con_respuesta(respuesta)
        try:
            resultado = await cliente.sondear_publico(
                URL_AGENTE, rol="centralita",
            )
        finally:
            await cliente.aclose()
        assert resultado.estado_observado is EstadoObservado.DEGRADADO

    async def test_rol_devuelto_distinto_del_esperado_es_degradado(self) -> None:
        """Incoherencia menor: el agente devuelve otro rol del esperado."""
        cliente = _crear_cliente_con_respuesta(
            _respuesta_jsonrpc_completed("libre", rol="bomberos"),
        )
        try:
            resultado = await cliente.sondear_publico(
                URL_AGENTE, rol="centralita",
            )
        finally:
            await cliente.aclose()
        assert resultado.estado_observado is EstadoObservado.DEGRADADO

    async def test_jsonrpc_con_error_es_degradado(self) -> None:
        """JSON-RPC con campo `error` (sin `result`) es degradado."""
        cliente = _crear_cliente_con_respuesta({
            "jsonrpc": "2.0",
            "error": {"code": -32601, "message": "Method not found"},
            "id": "req-uuid",
        })
        try:
            resultado = await cliente.sondear_publico(
                URL_AGENTE, rol="centralita",
            )
        finally:
            await cliente.aclose()
        assert resultado.estado_observado is EstadoObservado.DEGRADADO

    async def test_cuerpo_no_json_es_degradado(self) -> None:
        """Si la respuesta no es JSON parseable, el cliente marca degradado."""
        def gestor(request: httpx.Request) -> httpx.Response:
            return httpx.Response(
                200, text="no soy json", headers={"content-type": "text/plain"},
            )
        cliente_http = httpx.AsyncClient(transport=httpx.MockTransport(gestor))
        cliente = ClienteSondeoPublicos(cliente_http=cliente_http)
        try:
            resultado = await cliente.sondear_publico(
                URL_AGENTE, rol="centralita",
            )
        finally:
            await cliente.aclose()
        assert resultado.estado_observado is EstadoObservado.DEGRADADO


@pytest.mark.hito_2
@pytest.mark.asyncio
class TestClienteSondeoCasosNoResponde:
    """Verifica las respuestas que el sondeo marca como NO_RESPONDE."""

    async def test_timeout_de_red_es_no_responde(self) -> None:
        """Un `TimeoutException` del cliente HTTP se traduce a NO_RESPONDE."""
        def gestor(request: httpx.Request) -> httpx.Response:
            raise httpx.TimeoutException(
                "demasiado tiempo", request=request,
            )
        cliente_http = httpx.AsyncClient(transport=httpx.MockTransport(gestor))
        cliente = ClienteSondeoPublicos(cliente_http=cliente_http)
        try:
            resultado = await cliente.sondear_publico(
                URL_AGENTE, rol="centralita",
            )
        finally:
            await cliente.aclose()
        assert resultado.estado_observado is EstadoObservado.NO_RESPONDE

    async def test_conexion_rechazada_es_no_responde(self) -> None:
        """Un `ConnectError` del cliente HTTP se traduce a NO_RESPONDE."""
        def gestor(request: httpx.Request) -> httpx.Response:
            raise httpx.ConnectError("conexion rechazada")
        cliente_http = httpx.AsyncClient(transport=httpx.MockTransport(gestor))
        cliente = ClienteSondeoPublicos(cliente_http=cliente_http)
        try:
            resultado = await cliente.sondear_publico(
                URL_AGENTE, rol="centralita",
            )
        finally:
            await cliente.aclose()
        assert resultado.estado_observado is EstadoObservado.NO_RESPONDE

    async def test_codigo_http_distinto_de_200_es_no_responde(self) -> None:
        """HTTP 503 → NO_RESPONDE (el agente no devuelve `Task` válida)."""
        cliente = _crear_cliente_con_respuesta(
            _respuesta_jsonrpc_completed("libre"),
            codigo_http=503,
        )
        try:
            resultado = await cliente.sondear_publico(
                URL_AGENTE, rol="centralita",
            )
        finally:
            await cliente.aclose()
        assert resultado.estado_observado is EstadoObservado.NO_RESPONDE


# ═══════════════════════════════════════════════════════════════════
#  aplicar_estado_observado — función pura
# ═══════════════════════════════════════════════════════════════════

@pytest.mark.hito_2
class TestAplicarEstadoObservado:
    """Verifica las reglas de actualización del AgentePublico tras un sondeo."""

    def test_resultado_operativo_actualiza_todos_los_campos(self) -> None:
        """OPERATIVO: estado, ultima_observacion, detalle y emergencia_actual."""
        agente = _crear_publico_recien_descubierto()
        resultado = ResultadoSondeo(
            estado_observado=EstadoObservado.OPERATIVO,
            detalle_estado="ocupado",
            emergencia_actual="emer-1",
        )
        aplicar_estado_observado(agente, resultado, instante=INSTANTE_T1)
        assert agente.estado_observado is EstadoObservado.OPERATIVO
        assert agente.ultima_observacion == INSTANTE_T1
        assert agente.detalle_estado == "ocupado"
        assert agente.emergencia_actual == "emer-1"

    def test_resultado_degradado_vacia_detalle_pero_avanza_observacion(self) -> None:
        """DEGRADADO: el agente respondió, así que `ultima_observacion` avanza."""
        agente = _crear_publico_recien_descubierto()
        # Estado previo: el agente había sido operativo en algún
        # momento, así que conserva detalle_estado.
        agente.detalle_estado = "libre"
        agente.ultima_observacion = INSTANTE_T0
        resultado = ResultadoSondeo(
            estado_observado=EstadoObservado.DEGRADADO,
        )
        aplicar_estado_observado(agente, resultado, instante=INSTANTE_T1)
        assert agente.estado_observado is EstadoObservado.DEGRADADO
        # ultima_observacion avanza porque hubo respuesta:
        assert agente.ultima_observacion == INSTANTE_T1
        # detalle se vacía para no mostrar información obsoleta:
        assert agente.detalle_estado == ""
        assert agente.emergencia_actual is None

    def test_resultado_no_responde_conserva_ultima_observacion(self) -> None:
        """NO_RESPONDE: conserva el último instante en que el agente sí respondió."""
        agente = _crear_publico_recien_descubierto()
        agente.ultima_observacion = INSTANTE_T0
        agente.detalle_estado = "libre"
        resultado = ResultadoSondeo(
            estado_observado=EstadoObservado.NO_RESPONDE,
        )
        aplicar_estado_observado(agente, resultado, instante=INSTANTE_T1)
        assert agente.estado_observado is EstadoObservado.NO_RESPONDE
        # ultima_observacion NO avanza: documenta cuándo respondió la
        # última vez.
        assert agente.ultima_observacion == INSTANTE_T0
        assert agente.detalle_estado == ""
        assert agente.emergencia_actual is None


# ═══════════════════════════════════════════════════════════════════
#  TareaSondeoPeriodico — bucle asíncrono
# ═══════════════════════════════════════════════════════════════════

class _ClienteSondeoStub:
    """Simulador de `ClienteSondeoPublicos` para los tests del bucle.

    Devuelve un resultado configurable por (rol, url) y cuenta las
    llamadas para que los tests verifiquen el orden y la cantidad.
    """

    def __init__(self, por_defecto: ResultadoSondeo) -> None:
        self._por_defecto = por_defecto
        self.respuestas: dict[tuple[str, str], ResultadoSondeo] = {}
        self.llamadas: list[tuple[str, str]] = []

    def cuando(
        self, rol: str, url: str, devuelve: ResultadoSondeo,
    ) -> None:
        self.respuestas[(rol, url)] = devuelve

    async def sondear_publico(
        self, url_a2a: str, rol: str,
    ) -> ResultadoSondeo:
        self.llamadas.append((rol, url_a2a))
        return self.respuestas.get((rol, url_a2a), self._por_defecto)

    async def aclose(self) -> None:
        return None


def _catalogo_con_un_grupo_de_tres_publicos() -> dict[str, GrupoEvaluado]:
    """Catálogo con un grupo y sus tres públicos (Centralita + 2 especialistas)."""
    centralita = _crear_publico_recien_descubierto(
        rol="centralita", url="http://10.0.0.1:8110",
    )
    bomberos = _crear_publico_recien_descubierto(
        rol="bomberos", url="http://10.0.0.1:8111",
    )
    sanitario = _crear_publico_recien_descubierto(
        rol="sanitario", url="http://10.0.0.1:8112",
    )
    grupo = GrupoEvaluado(
        id_grupo="fenix",
        nombre="Equipo Fénix",
        url_centralita=centralita.url_a2a,
        presencia_en_registro=PresenciaRegistro.ACTIVO,
        instante_primer_descubrimiento=INSTANTE_T0,
        instante_ultima_presencia=INSTANTE_T0,
        publicos=[centralita, bomberos, sanitario],
    )
    return {"fenix": grupo}


@pytest.mark.hito_2
@pytest.mark.asyncio
class TestTareaSondeoPeriodico:
    """Verifica el bucle periódico de sondeo (sin red)."""

    async def test_ronda_sondea_todos_los_publicos(self) -> None:
        """Una ronda invoca al cliente una vez por cada público del catálogo."""
        catalogo = _catalogo_con_un_grupo_de_tres_publicos()
        stub = _ClienteSondeoStub(
            por_defecto=ResultadoSondeo(
                estado_observado=EstadoObservado.OPERATIVO,
                detalle_estado="libre",
            ),
        )
        tarea = TareaSondeoPeriodico(stub, catalogo, cadencia_segundos=3600)
        await tarea.ronda_sondeo()

        roles_sondeados = sorted(rol for rol, _ in stub.llamadas)
        assert roles_sondeados == ["bomberos", "centralita", "sanitario"]

    async def test_invoca_el_callback_de_fin_de_ronda(self) -> None:
        """Si se inyecta `al_terminar_ronda`, la tarea lo llama tras cada ronda."""
        catalogo = _catalogo_con_un_grupo_de_tres_publicos()
        stub = _ClienteSondeoStub(
            por_defecto=ResultadoSondeo(
                estado_observado=EstadoObservado.OPERATIVO,
                detalle_estado="libre",
            ),
        )
        llamadas: list[int] = []
        tarea = TareaSondeoPeriodico(
            stub, catalogo, cadencia_segundos=3600,
            al_terminar_ronda=lambda: llamadas.append(1),
        )
        await tarea.ronda_sondeo()
        assert llamadas == [1]

    async def test_un_callback_que_falla_no_aborta_la_ronda(self) -> None:
        """Una excepción del callback se contiene: el sondeo se aplica igual."""
        catalogo = _catalogo_con_un_grupo_de_tres_publicos()
        stub = _ClienteSondeoStub(
            por_defecto=ResultadoSondeo(
                estado_observado=EstadoObservado.OPERATIVO,
                detalle_estado="libre",
            ),
        )

        def _callback_que_falla() -> None:
            raise RuntimeError("fallo simulado al refrescar el panel")

        tarea = TareaSondeoPeriodico(
            stub, catalogo, cadencia_segundos=3600,
            al_terminar_ronda=_callback_que_falla,
        )
        await tarea.ronda_sondeo()
        # El estado observado se aplicó a los públicos pese al fallo.
        publicos = catalogo["fenix"].publicos
        assert all(
            p.estado_observado == EstadoObservado.OPERATIVO
            for p in publicos
        )

    async def test_ronda_actualiza_el_estado_de_cada_publico(self) -> None:
        """Tras una ronda, todos los públicos pasan de SIN_SONDEAR a OPERATIVO."""
        catalogo = _catalogo_con_un_grupo_de_tres_publicos()
        stub = _ClienteSondeoStub(
            por_defecto=ResultadoSondeo(
                estado_observado=EstadoObservado.OPERATIVO,
                detalle_estado="libre",
            ),
        )
        tarea = TareaSondeoPeriodico(stub, catalogo, cadencia_segundos=3600)
        await tarea.ronda_sondeo()

        for agente in catalogo["fenix"].publicos:
            assert agente.estado_observado is EstadoObservado.OPERATIVO
            assert agente.detalle_estado == "libre"
            assert agente.ultima_observacion is not None

    async def test_un_publico_no_responde_los_demas_se_actualizan(self) -> None:
        """Un fallo aislado de un público no impide actualizar al resto."""
        catalogo = _catalogo_con_un_grupo_de_tres_publicos()
        stub = _ClienteSondeoStub(
            por_defecto=ResultadoSondeo(
                estado_observado=EstadoObservado.OPERATIVO,
                detalle_estado="libre",
            ),
        )
        stub.cuando(
            rol="bomberos", url="http://10.0.0.1:8111",
            devuelve=ResultadoSondeo(
                estado_observado=EstadoObservado.NO_RESPONDE,
            ),
        )
        tarea = TareaSondeoPeriodico(stub, catalogo, cadencia_segundos=3600)
        await tarea.ronda_sondeo()

        por_rol = {a.rol: a for a in catalogo["fenix"].publicos}
        assert por_rol["centralita"].estado_observado is EstadoObservado.OPERATIVO
        assert por_rol["bomberos"].estado_observado is EstadoObservado.NO_RESPONDE
        assert por_rol["sanitario"].estado_observado is EstadoObservado.OPERATIVO

    async def test_excepcion_inesperada_de_un_sondeo_no_aborta_la_ronda(self) -> None:
        """Cualquier excepción inesperada se convierte en NO_RESPONDE."""
        class _ClienteQueLanza:
            async def sondear_publico(
                self, url_a2a: str, rol: str,
            ) -> ResultadoSondeo:
                if rol == "bomberos":
                    raise RuntimeError("bug inesperado")
                return ResultadoSondeo(
                    estado_observado=EstadoObservado.OPERATIVO,
                    detalle_estado="libre",
                )
            async def aclose(self) -> None:
                return None

        catalogo = _catalogo_con_un_grupo_de_tres_publicos()
        tarea = TareaSondeoPeriodico(
            _ClienteQueLanza(), catalogo, cadencia_segundos=3600,
        )
        await tarea.ronda_sondeo()

        por_rol = {a.rol: a for a in catalogo["fenix"].publicos}
        assert por_rol["bomberos"].estado_observado is EstadoObservado.NO_RESPONDE
        assert por_rol["centralita"].estado_observado is EstadoObservado.OPERATIVO

    async def test_catalogo_vacio_no_hace_llamadas_y_no_lanza(self) -> None:
        """Sin grupos descubiertos, la ronda termina sin invocar al cliente."""
        stub = _ClienteSondeoStub(
            por_defecto=ResultadoSondeo(
                estado_observado=EstadoObservado.OPERATIVO,
            ),
        )
        tarea = TareaSondeoPeriodico(stub, {}, cadencia_segundos=3600)
        await tarea.ronda_sondeo()
        assert stub.llamadas == []

    async def test_arrancar_realiza_una_primera_ronda_inmediata(self) -> None:
        """Como en F1, la primera ronda no espera la cadencia."""
        catalogo = _catalogo_con_un_grupo_de_tres_publicos()
        stub = _ClienteSondeoStub(
            por_defecto=ResultadoSondeo(
                estado_observado=EstadoObservado.OPERATIVO,
                detalle_estado="libre",
            ),
        )
        tarea = TareaSondeoPeriodico(stub, catalogo, cadencia_segundos=3600)
        try:
            await tarea.arrancar()
            # 3 públicos sondeados ya en la ronda inicial.
            assert len(stub.llamadas) == 3
        finally:
            await tarea.detener()

    async def test_detener_finaliza_el_bucle_sin_error(self) -> None:
        """`detener()` cancela el bucle limpiamente."""
        stub = _ClienteSondeoStub(
            por_defecto=ResultadoSondeo(
                estado_observado=EstadoObservado.OPERATIVO,
            ),
        )
        tarea = TareaSondeoPeriodico(stub, {}, cadencia_segundos=3600)
        await tarea.arrancar()
        assert tarea.esta_corriendo()
        await tarea.detener()
        assert not tarea.esta_corriendo()
