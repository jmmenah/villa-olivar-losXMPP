"""Tests de los handlers HTTP del panel del supervisor.

Cubren tanto las funciones puras de transformación
(``_resumen_metricas``, ``_percentiles``, generadores CSV) como las
rutas HTTP completas con un cliente aiohttp de pruebas.

Para los tests HTTP no se arranca SPADE: se construye una aplicación
``aiohttp`` con las rutas registradas y un agente simulado inyectado
en ``app['agente']``. El plugin ``pytest-aiohttp`` proporciona la
fixture ``aiohttp_client`` que envía peticiones reales sin abrir un
puerto de red.
"""
from __future__ import annotations

import builtins
import json

import pytest
from aiohttp import web

from agente_profesor.persistencia.almacen_supervisor import (
    AlmacenSupervisor,
)
from datetime import datetime, timedelta, timezone

from agente_profesor.dominio import PROCEDENCIA_PUBLICA
from agente_profesor.seguimientos import Seguimiento
from agente_profesor.web.handlers import (
    BOM_UTF8,
    LIMITE_LOG_RECIENTES,
    TAMANO_COLA_SSE,
    _ahora_aware,
    _almacen_lectura,
    _construir_estado,
    _csv_log,
    _csv_resumen,
    _csv_seguimientos,
    _limite_panel,
    _percentiles,
    _resumen_metricas,
    _respuesta_csv,
    crear_middleware_auth,
    registrar_rutas,
)


# ─── Helpers ───────────────────────────────────────────────────────────────
# Los seguimientos se construyen con el modelo del Nivel 3 (`url_destino`
# en lugar de `jid_destino`, atajos `marcar_*` en lugar del autómata
# agree/inform del N2, una única latencia `latencia_total_ms`).

_INSTANTE_T0 = datetime(2026, 5, 16, 17, 32, 11, tzinfo=timezone.utc)
_INSTANTE_T1 = _INSTANTE_T0 + timedelta(seconds=10)


def _seguimiento_resuelto(id_emergencia: str = "x") -> Seguimiento:
    seguimiento = Seguimiento(
        id_emergencia=id_emergencia,
        grupo="fenix",
        url_destino="http://192.168.1.10:8110/a2a",
        escenario_id="h3-e5-incendio",
        hito_evaluado="H3-E5",
        procedencia_escenario=PROCEDENCIA_PUBLICA,
        tipo_emergencia="incendio",
        prioridad="alta",
        descripcion="Calle Mayor 14",
    )
    seguimiento.marcar_enviado(task_id=f"task-{id_emergencia}",
                               instante=_INSTANTE_T0)
    seguimiento.marcar_resuelto(
        informe={
            "id_emergencia": id_emergencia,
            "tipo_emergencia": "incendio",
            "prioridad": "alta",
            "estado_final": "resuelta",
            "traza_participacion": [{"rol": "bomberos"}],
        },
        instante=_INSTANTE_T1,
    )
    return seguimiento


def _seguimiento_timeout(id_emergencia: str = "y") -> Seguimiento:
    seguimiento = Seguimiento(
        id_emergencia=id_emergencia,
        grupo="olivar42",
        url_destino="http://192.168.1.11:8210/a2a",
        escenario_id="h1-e2-inundacion",
        hito_evaluado="H1-E2",
        procedencia_escenario=PROCEDENCIA_PUBLICA,
        tipo_emergencia="inundacion",
        prioridad="media",
        descripcion="Ribera del Olivar",
    )
    seguimiento.marcar_enviado(task_id=f"task-{id_emergencia}",
                               instante=_INSTANTE_T0)
    seguimiento.marcar_timeout(instante=_INSTANTE_T1)
    return seguimiento


# ─── Funciones puras ───────────────────────────────────────────────────────

class TestResumenMetricas:
    """``_resumen_metricas`` agrega correctamente los seguimientos."""

    def test_lista_vacia_devuelve_ceros(self):
        resumen = _resumen_metricas([])
        assert resumen["total"] == 0
        assert resumen["ok"] == 0
        assert resumen["ko"] == 0
        assert resumen["por_estado"] == {}

    def test_cuenta_ok_y_ko(self):
        seguimientos = [
            _seguimiento_resuelto("a").a_dict(),
            _seguimiento_resuelto("b").a_dict(),
            _seguimiento_timeout("c").a_dict(),
        ]
        resumen = _resumen_metricas(seguimientos)
        assert resumen["total"] == 3
        assert resumen["ok"] == 2
        assert resumen["ko"] == 1

    def test_agrupa_por_grupo(self):
        seguimientos = [
            _seguimiento_resuelto("a").a_dict(),
            _seguimiento_timeout("b").a_dict(),
        ]
        resumen = _resumen_metricas(seguimientos)
        assert resumen["por_grupo"]["fenix"] == 1
        assert resumen["por_grupo"]["olivar42"] == 1


class TestPercentiles:
    """Cálculos puros de mediana, p95 y máximo."""

    def test_lista_vacia(self):
        resultado = _percentiles([])
        assert resultado == {"mediana": 0, "p95": 0, "maximo": 0}

    def test_un_unico_valor(self):
        resultado = _percentiles([100])
        assert resultado["mediana"] == 100
        assert resultado["maximo"] == 100

    def test_secuencia_creciente(self):
        valores = [10, 20, 30, 40, 50, 60, 70, 80, 90, 100]
        resultado = _percentiles(valores)
        # Mediana: posición 5 → 60.
        assert resultado["mediana"] == 60
        assert resultado["maximo"] == 100


class TestGeneradoresCSV:
    """Los CSV emitidos contienen cabeceras y filas correctas."""

    def test_csv_seguimientos_contiene_cabeceras(self):
        contenido = _csv_seguimientos([
            _seguimiento_resuelto().a_dict(),
        ])
        primera_linea = contenido.split("\n")[0]
        assert "id_emergencia" in primera_linea
        assert "grupo" in primera_linea
        assert "estado" in primera_linea

    def test_csv_resumen_contiene_categorias(self):
        contenido = _csv_resumen([
            _seguimiento_resuelto().a_dict(),
            _seguimiento_timeout().a_dict(),
        ])
        assert "totales" in contenido
        assert "por_estado" in contenido
        assert "por_grupo" in contenido

    def test_csv_log_contiene_cabeceras(self):
        eventos = [{
            "ts": "12:00:00", "tipo": "info",
            "de": "supervisor", "detalle": "arranque",
        }]
        contenido = _csv_log(eventos)
        primera_linea = contenido.split("\n")[0]
        assert "timestamp" in primera_linea
        assert "tipo" in primera_linea


# ─── Cliente aiohttp ───────────────────────────────────────────────────────

@pytest.fixture
async def cliente_panel(aiohttp_client, agente_simulado):
    """Devuelve un cliente HTTP de prueba con las rutas registradas."""
    # Incluimos un seguimiento resuelto y otro timeout para que las
    # respuestas tengan datos representativos.
    a = _seguimiento_resuelto("a")
    b = _seguimiento_timeout("b")
    agente_simulado.seguimientos = {
        "a": a, "b": b,
    }
    agente_simulado.log_eventos.appendleft({
        "ts": "12:00:00", "tipo": "info",
        "de": "supervisor", "detalle": "arranque",
    })

    app = web.Application()
    registrar_rutas(app)
    app["agente"] = agente_simulado
    app["modo"] = "activo"

    return await aiohttp_client(app)


@pytest.fixture
async def cliente_consulta(
    aiohttp_client, agente_simulado, almacen_temporal,
):
    """Cliente con un almacén en modo consulta y una ejecución pasada."""
    ejec_id = almacen_temporal.crear_ejecucion(
        modo="activo", grupos=agente_simulado.grupos,
        descripcion="prueba",
    )
    almacen_temporal.guardar_seguimiento(
        _seguimiento_resuelto("x").a_dict(),
    )
    almacen_temporal.guardar_evento_log({
        "ts": "12:00:00", "tipo": "info",
        "de": "supervisor", "detalle": "arranque",
    })
    almacen_temporal.finalizar_ejecucion()

    agente_simulado.almacen = almacen_temporal
    agente_simulado.modo = "consulta"
    agente_simulado.es_agente_vivo = False
    agente_simulado.seguimientos = {}

    app = web.Application()
    registrar_rutas(app)
    app["agente"] = agente_simulado
    app["modo"] = "consulta"

    # Inyectamos el id de la ejecución antes de arrancar la app para
    # evitar el DeprecationWarning de aiohttp (modificar la app tras
    # iniciarla está desaconsejado).
    app["__ejec_id__"] = ejec_id
    cliente = await aiohttp_client(app)
    return cliente


# ─── /supervisor (HTML) ────────────────────────────────────────────────────

class TestHandlerIndex:
    """``GET /supervisor`` sirve la plantilla HTML."""

    @pytest.mark.asyncio
    async def test_devuelve_html(self, cliente_panel):
        resp = await cliente_panel.get("/supervisor")
        assert resp.status == 200
        contenido = await resp.text()
        assert "<html" in contenido.lower() or "<!doctype" in contenido.lower()


# ─── /supervisor/api/state ─────────────────────────────────────────────────

class TestHandlerState:
    """Esquema estable de ``/api/state``."""

    @pytest.mark.asyncio
    async def test_contiene_claves_esperadas(self, cliente_panel):
        resp = await cliente_panel.get("/supervisor/api/state")
        assert resp.status == 200
        datos = await resp.json()
        for clave in (
            "supervisor", "grupos", "seguimientos",
            "resumen", "log", "timestamp",
        ):
            assert clave in datos

    @pytest.mark.asyncio
    async def test_seguimientos_se_serializan(self, cliente_panel):
        resp = await cliente_panel.get("/supervisor/api/state")
        datos = await resp.json()
        assert len(datos["seguimientos"]) == 2
        ids = {s["id_emergencia"] for s in datos["seguimientos"]}
        assert ids == {"a", "b"}


# ─── /supervisor/api/seguimientos[/{id}] ───────────────────────────────────

class TestHandlerSeguimientos:
    """Listado y detalle de seguimientos."""

    @pytest.mark.asyncio
    async def test_lista_devuelve_los_dos(self, cliente_panel):
        resp = await cliente_panel.get("/supervisor/api/seguimientos")
        datos = await resp.json()
        assert len(datos["seguimientos"]) == 2

    @pytest.mark.asyncio
    async def test_detalle_existente_devuelve_seguimiento(
        self, cliente_panel,
    ):
        resp = await cliente_panel.get("/supervisor/api/seguimientos/a")
        assert resp.status == 200
        datos = await resp.json()
        assert datos["id_emergencia"] == "a"

    @pytest.mark.asyncio
    async def test_detalle_inexistente_devuelve_404(self, cliente_panel):
        resp = await cliente_panel.get(
            "/supervisor/api/seguimientos/no-existe",
        )
        assert resp.status == 404


# ─── /supervisor/api/resumen ───────────────────────────────────────────────

class TestHandlerResumen:
    @pytest.mark.asyncio
    async def test_devuelve_metricas(self, cliente_panel):
        resp = await cliente_panel.get("/supervisor/api/resumen")
        datos = await resp.json()
        assert datos["total"] == 2
        assert datos["ok"] == 1
        assert datos["ko"] == 1


# ─── /supervisor/api/csv/{tipo} ────────────────────────────────────────────

class TestHandlerCSV:
    """Exportación CSV en vivo."""

    @pytest.mark.asyncio
    async def test_csv_seguimientos_se_descarga(self, cliente_panel):
        resp = await cliente_panel.get(
            "/supervisor/api/csv/seguimientos",
        )
        assert resp.status == 200
        assert resp.headers["Content-Type"].startswith("text/csv")
        contenido = await resp.text()
        assert "id_emergencia" in contenido

    @pytest.mark.asyncio
    async def test_csv_resumen_se_descarga(self, cliente_panel):
        resp = await cliente_panel.get("/supervisor/api/csv/resumen")
        assert resp.status == 200

    @pytest.mark.asyncio
    async def test_csv_log_se_descarga(self, cliente_panel):
        resp = await cliente_panel.get("/supervisor/api/csv/log")
        assert resp.status == 200

    @pytest.mark.asyncio
    async def test_tipo_invalido_devuelve_400(self, cliente_panel):
        resp = await cliente_panel.get("/supervisor/api/csv/invento")
        assert resp.status == 400


class TestLimitesPanelConfigurables:
    """H14 · Los topes del panel se leen del agente con valor de respaldo.

    El profesor puede ajustar tres topes desde
    ``config_profesor.yaml`` (sección ``panel.limites``): cuántos
    eventos guarda en memoria, cuántos envía al panel y el tamaño
    máximo de la cola por suscriptor SSE. La función auxiliar
    ``_limite_panel`` decide de dónde sacar cada valor: del propio
    agente si lo publica, o de la constante del módulo en caso
    contrario.

    Escenarios cubiertos:

    - ``test_devuelve_valor_del_agente_cuando_lo_expone``: si el
      agente publica el atributo (``tamano_cola_sse``,
      ``limite_log_recientes_panel``...), la función auxiliar lo
      utiliza directamente.
    - ``test_cae_al_defecto_si_el_agente_no_lo_expone``: si el
      atributo no existe (agente simulado o configuración antigua
      sin la sección ``panel.limites``), se devuelve el valor de
      respaldo del módulo.
    - ``test_recorta_log_segun_el_limite_del_agente``: prueba de
      integración con ``_construir_estado``. Con diez eventos en
      memoria y un tope explícito de tres, la respuesta enviada al
      panel solo incluye los tres más recientes.
    """

    def test_devuelve_valor_del_agente_cuando_lo_expone(
        self, agente_simulado,
    ):
        agente_simulado.tamano_cola_sse = 25
        valor = _limite_panel(
            agente_simulado, "tamano_cola_sse", TAMANO_COLA_SSE,
        )
        assert valor == 25

    def test_cae_al_defecto_si_el_agente_no_lo_expone(
        self, agente_simulado,
    ):
        # El agente simulado no define limite_log_recientes_panel,
        # así que el helper debe devolver el respaldo del módulo.
        valor = _limite_panel(
            agente_simulado,
            "limite_log_recientes_panel",
            LIMITE_LOG_RECIENTES,
        )
        assert valor == LIMITE_LOG_RECIENTES

    def test_recorta_log_segun_el_limite_del_agente(
        self, agente_simulado,
    ):
        # Inyectamos 10 eventos y un tope explícito de 3.
        for i in range(10):
            agente_simulado.log_eventos.appendleft(
                {"ts": f"12:00:0{i}", "tipo": "info",
                 "de": "supervisor", "detalle": f"e{i}"},
            )
        agente_simulado.limite_log_recientes_panel = 3
        estado_panel = _construir_estado(agente_simulado, modo_app="activo")
        assert len(estado_panel["log"]) == 3


class TestMarcasTemporalesConZona:
    """H16 · Las marcas ISO del panel llevan información de zona horaria.

    Sin zona horaria, una marca como ``2026-05-07T14:32:00`` es
    ambigua: puede ser hora local del servidor, hora del navegador
    o UTC. La función auxiliar ``_ahora_aware`` ancla cada marca a
    la zona local del proceso para que la salida ISO incluya
    siempre un sufijo claro (``+02:00``, ``-05:00``, ``Z``...).

    Escenarios cubiertos:

    - ``test_ahora_aware_devuelve_datetime_con_tz``: la función
      auxiliar produce un ``datetime`` con información de zona
      asociada (``tzinfo`` y ``utcoffset()`` definidos).
    - ``test_actualizado_en_lleva_offset_de_zona``: prueba de
      integración con ``_construir_estado``. El campo
      ``_actualizado_en`` de la respuesta enviada al panel termina
      con un sufijo de zona reconocible (``+HH:MM``, ``-HH:MM`` o
      ``Z``), nunca con una marca ISO sin sufijo.
    """

    def test_ahora_aware_devuelve_datetime_con_tz(self):
        ahora = _ahora_aware()
        # La presencia de tzinfo es lo que distingue un datetime
        # "aware" de uno "naive": ``isoformat`` añade el offset solo
        # cuando hay zona.
        assert ahora.tzinfo is not None
        assert ahora.utcoffset() is not None

    def test_actualizado_en_lleva_offset_de_zona(self, agente_simulado):
        estado_panel = _construir_estado(agente_simulado, modo_app="activo")
        marca = estado_panel["_actualizado_en"]
        # Un ISO con zona termina en "+HH:MM", "-HH:MM" o "Z".
        cierre_valido = (
            marca.endswith("Z")
            or "+" in marca[10:]
            or marca.count("-") >= 3
        )
        assert cierre_valido, f"Marca sin offset de zona: {marca}"


class TestFlagEsVivoSegunModo:
    """`_construir_estado` señala al panel si hay un supervisor vivo.

    El frontend utiliza el flag ``supervisor.es_vivo`` para decidir
    qué controles renderizar. En particular, el botón "⚡ Probar
    escenario" solo tiene sentido cuando hay un agente vivo que
    pueda inyectar el incidente: en modo consulta (lectura de un
    ``.db`` cerrado) ese botón debe ocultarse para que el usuario
    no reciba un 409 al pulsarlo.

    Estas pruebas verifican el contrato del backend que sostiene la
    decisión de visibilidad del botón en el cliente.
    """

    def test_modo_consulta_marca_es_vivo_false(self, agente_simulado):
        """En consulta, ``es_vivo`` siempre vale ``False``."""
        agente_simulado.modo = "consulta"
        agente_simulado.es_agente_vivo = False
        estado_panel = _construir_estado(
            agente_simulado, modo_app="consulta",
        )
        assert estado_panel["supervisor"]["es_vivo"] is False
        assert estado_panel["supervisor"]["modo"] == "consulta"

    def test_modo_activo_con_agente_vivo_marca_es_vivo_true(
        self, agente_simulado,
    ):
        """En activo, con un agente vivo, ``es_vivo`` vale ``True``."""
        agente_simulado.es_agente_vivo = True
        estado_panel = _construir_estado(
            agente_simulado, modo_app="activo",
        )
        assert estado_panel["supervisor"]["es_vivo"] is True

    def test_agente_no_vivo_fuerza_es_vivo_false(self, agente_simulado):
        """Si el agente no está vivo, ``es_vivo`` cae a ``False`` aun en activo.

        Cubre el caso de una sesión de supervisión que arrancó en
        modo activo pero cuyo agente SPADE se ha detenido (sesión
        terminada): el frontend debe ocultar los controles de
        inyección porque ya no hay quien atienda la orden.
        """
        agente_simulado.es_agente_vivo = False
        estado_panel = _construir_estado(
            agente_simulado, modo_app="activo",
        )
        assert estado_panel["supervisor"]["es_vivo"] is False


class TestEndpointsBasesDeDatos:
    """Endpoints del selector de archivo de persistencia (modo consulta).

    El panel del modo consulta ofrece, en una segunda fila del header,
    un selector que permite cambiar el ``.db`` activo en caliente para
    explorar otras sesiones sin reiniciar el supervisor. Estos tests
    cubren tanto la enumeración (``GET /api/bases-de-datos``) como el
    cambio en caliente (``POST /api/seleccionar-bd``), con énfasis en
    las protecciones contra path traversal y contra el cambio en modo
    activo (donde un agente vivo estaría escribiendo en el almacén).
    """

    @pytest.mark.asyncio
    async def test_lista_devuelve_los_db_de_la_carpeta(
        self, cliente_consulta, tmp_path, monkeypatch,
    ):
        """Solo aparecen los ficheros ``.db`` reales de la carpeta."""
        from agente_profesor.web import handlers as mod
        monkeypatch.setattr(mod, "DIR_BASES_DE_DATOS", str(tmp_path))
        (tmp_path / "alfa.db").write_bytes(b"contenido")
        (tmp_path / "beta.db").write_bytes(b"contenido")
        (tmp_path / "ruido.txt").write_text("no es una bd")

        resp = await cliente_consulta.get(
            "/supervisor/api/bases-de-datos",
        )
        assert resp.status == 200
        datos = await resp.json()
        nombres = {bd["nombre"] for bd in datos["bases_de_datos"]}
        # El cliente_consulta crea su propio `supervisor.db` en el
        # mismo `tmp_path` que estoy compartiendo. Comprobamos que
        # mis dos ficheros aparecen y que el fichero ruido.txt no.
        assert {"alfa.db", "beta.db"}.issubset(nombres)
        assert "ruido.txt" not in nombres

    @pytest.mark.asyncio
    async def test_seleccionar_db_valido_cambia_almacen(
        self, cliente_consulta, tmp_path, monkeypatch,
    ):
        """El POST cambia ``agente.almacen`` al fichero solicitado."""
        from agente_profesor.web import handlers as mod
        from agente_profesor.persistencia.almacen_supervisor import (
            AlmacenSupervisor,
        )

        # Creamos un fichero .db real con una ejecución para
        # comprobar que el almacén nuevo es funcional, no un mock.
        ruta_bd = tmp_path / "alterno.db"
        almacen_previo = AlmacenSupervisor(str(ruta_bd))
        almacen_previo.crear_ejecucion(
            modo="activo", grupos=[], descripcion="alterna",
        )
        almacen_previo.finalizar_ejecucion()
        almacen_previo.cerrar()

        monkeypatch.setattr(mod, "DIR_BASES_DE_DATOS", str(tmp_path))

        resp = await cliente_consulta.post(
            "/supervisor/api/seleccionar-bd",
            json={"nombre": "alterno.db"},
        )
        assert resp.status == 200
        datos = await resp.json()
        assert datos["ruta"].endswith("alterno.db")
        assert len(datos["ejecuciones"]) == 1

    @pytest.mark.asyncio
    async def test_seleccionar_rechaza_path_traversal(
        self, cliente_consulta, tmp_path, monkeypatch,
    ):
        """Una ruta con ``../`` que escape la carpeta es rechazada."""
        from agente_profesor.web import handlers as mod
        monkeypatch.setattr(mod, "DIR_BASES_DE_DATOS", str(tmp_path))

        resp = await cliente_consulta.post(
            "/supervisor/api/seleccionar-bd",
            json={"nombre": "../../../etc/passwd.db"},
        )
        assert resp.status == 400

    @pytest.mark.asyncio
    async def test_seleccionar_rechaza_extension_no_db(
        self, cliente_consulta, tmp_path, monkeypatch,
    ):
        """Un fichero existente sin extensión ``.db`` se rechaza."""
        from agente_profesor.web import handlers as mod
        monkeypatch.setattr(mod, "DIR_BASES_DE_DATOS", str(tmp_path))
        (tmp_path / "supervisor.txt").write_text("no es una bd")

        resp = await cliente_consulta.post(
            "/supervisor/api/seleccionar-bd",
            json={"nombre": "supervisor.txt"},
        )
        assert resp.status == 400

    @pytest.mark.asyncio
    async def test_seleccionar_rechaza_en_modo_activo(
        self, cliente_panel,
    ):
        """En modo activo el cambio de BD se rechaza con 409.

        En activo hay un agente SPADE escribiendo en el almacén; un
        ``almacen.cerrar`` por debajo le dejaría las consultas en
        curso colgadas de un handle huérfano.
        """
        resp = await cliente_panel.post(
            "/supervisor/api/seleccionar-bd",
            json={"nombre": "supervisor.db"},
        )
        assert resp.status == 409


class TestStreamSSEEnModoConsulta:
    """El endpoint SSE responde sin error en modo consulta.

    El frontend del modo consulta no abre el SSE (la guardia
    ``conectarSSE`` se salta cuando ``es_vivo`` es ``false``). Pero
    si una pestaña antigua reabre el panel mientras hay otra activa
    en modo consulta, el navegador puede pedir ``/api/stream``
    igualmente. El endpoint debe responder limpiamente con el primer
    evento ``state`` y no provocar excepciones del servidor, para
    que el JS pueda determinar el modo y aplicar su guardia.
    """

    @pytest.mark.asyncio
    async def test_responde_con_evento_state_y_es_vivo_false(
        self, cliente_consulta,
    ):
        """El primer evento del stream lleva ``es_vivo: false``."""
        import asyncio
        resp = await cliente_consulta.get("/supervisor/api/stream")
        assert resp.status == 200
        assert resp.content_type == "text/event-stream"

        # Leemos el primer fragmento del stream con timeout corto:
        # el endpoint envía inmediatamente el evento ``state`` antes
        # de quedarse esperando notificaciones. No queremos colgar
        # el test esperando eventos que en consulta nunca llegan.
        try:
            chunk = await asyncio.wait_for(
                resp.content.read(4096), timeout=2.0,
            )
        finally:
            resp.close()

        texto = chunk.decode("utf-8")
        assert "event: state" in texto
        assert "\"es_vivo\": false" in texto


class TestCierreLimpioSSE:
    """``cerrar_todas_las_suscripciones_sse`` desbloquea el stream.

    Diagnóstico del aviso espurio *"Conexión con el supervisor
    perdida"*: la causa típica era una carrera en el momento del
    apagado. El backend debe emitir un ``event: cierre`` por el
    stream antes de cerrar el socket, para que el cliente sepa que
    el cierre es intencionado y no lo cuente como un fallo de
    conexión que dispare el banner.

    Estos tests fijan el contrato del lado servidor:

    - Tras llamar a ``cerrar_todas_las_suscripciones_sse``, el
      siguiente fragmento del stream contiene ``event: cierre``.
    - Tras ese evento, el handler SSE termina el bucle de envío y
      la conexión se cierra de forma ordenada, en lugar de quedarse
      bloqueada esperando keepalives.
    """

    @pytest.mark.asyncio
    async def test_publica_event_cierre_y_finaliza_el_stream(
        self, cliente_consulta,
    ):
        """El cierre limpio del servidor llega al cliente como ``event: cierre``."""
        import asyncio
        from agente_profesor.web.handlers import (
            cerrar_todas_las_suscripciones_sse,
        )

        resp = await cliente_consulta.get("/supervisor/api/stream")
        assert resp.status == 200

        try:
            # Drenamos el evento ``state`` inicial leyendo hasta el
            # delimitador SSE (``\n\n``) en lugar de pedir N bytes:
            # con ``read(N)`` aiohttp puede devolver el evento entero
            # en un único chunk y dejar el siguiente ``read`` sin
            # nada nuevo todavía.
            inicial = b""
            while b"\n\n" not in inicial:
                trozo = await asyncio.wait_for(
                    resp.content.read(256), timeout=2.0,
                )
                if not trozo:
                    break
                inicial += trozo
            assert b"event: state" in inicial

            # Disparamos el apagado: equivale a pulsar "Finalizar"
            # en el panel desde el punto de vista del SSE. Cedemos
            # el control al loop para que el handler SSE drene la
            # cola y escriba el evento de cierre en la respuesta.
            cerrar_todas_las_suscripciones_sse()
            await asyncio.sleep(0)

            # Leemos en bucle hasta encontrar ``event: cierre`` o
            # agotar el plazo: sin el cierre limpio el handler se
            # quedaría esperando el siguiente keepalive (~15 s) y
            # el test colgaría 15 segundos antes de fallar.
            sobrante = inicial.split(b"\n\n", 1)[1] if b"\n\n" in inicial else b""
            siguiente = sobrante
            loop = asyncio.get_event_loop()
            marca = loop.time()
            while (
                b"event: cierre" not in siguiente
                and loop.time() - marca < 2.0
            ):
                try:
                    trozo = await asyncio.wait_for(
                        resp.content.read(256), timeout=0.5,
                    )
                except asyncio.TimeoutError:
                    continue
                if not trozo:
                    break
                siguiente += trozo
            texto = siguiente.decode("utf-8")
            assert "event: cierre" in texto
        finally:
            resp.close()

    @pytest.mark.asyncio
    async def test_keepalive_contra_cliente_cerrado_no_lanza(
        self, cliente_consulta, monkeypatch,
    ):
        """Si la write del keepalive falla, no se propaga al runner.

        Reproduce la condición que generaba un
        ``ClientConnectionResetError`` con traceback en el log: el
        cliente cierra justo cuando el handler intenta escribir el
        keepalive. El handler debe atrapar la excepción y salir del
        bucle de forma ordenada, sin que la excepción burbujee y
        ensucie el log.
        """
        import asyncio
        from aiohttp.web import StreamResponse
        from agente_profesor.web import handlers as mod

        # Forzamos un keepalive inmediato: con 0.05 s de timeout, el
        # handler entra en el except TimeoutError en la primera
        # iteración del bucle y trata de escribir el keepalive.
        monkeypatch.setattr(mod, "KEEPALIVE_SSE_SEGUNDOS", 0.05)

        # Hacemos que cualquier write a la respuesta lance la misma
        # excepción que aiohttp genera cuando el transporte ya se
        # está cerrando. Si el handler no la captura, el test falla
        # por excepción no atrapada.
        write_original = StreamResponse.write

        async def write_que_resetea(self, data):
            if b"keepalive" in data:
                raise ConnectionResetError(
                    "Cannot write to closing transport",
                )
            await write_original(self, data)

        monkeypatch.setattr(
            StreamResponse, "write", write_que_resetea,
        )

        resp = await cliente_consulta.get("/supervisor/api/stream")
        assert resp.status == 200

        try:
            # Drenamos lo que el servidor consigue mandar antes del
            # primer fallo. El handler debe terminar el bucle de
            # forma ordenada (no colgar) en cuanto la write del
            # keepalive lance la excepción simulada.
            await asyncio.wait_for(
                resp.content.read(8192), timeout=2.0,
            )
        except asyncio.TimeoutError:
            pass
        finally:
            resp.close()


class TestBomUtf8EnCsv:
    """H13 · El CSV exportado empieza con marca de orden de bytes UTF-8.

    Excel para Windows abre un CSV en codificación ANSI por
    defecto a menos que detecte la marca de orden de bytes (BOM)
    al principio del fichero. Sin esa marca, los acentos y las
    eñes salen rotos al abrir la exportación. Por eso la función
    auxiliar ``_respuesta_csv`` antepone esos tres bytes
    (``EF BB BF``) al cuerpo de cada CSV que sirve el panel.

    Escenarios cubiertos:

    - ``test_respuesta_csv_antepone_bom_si_falta``: la función
      añade la marca al principio del cuerpo cuando la cadena de
      entrada no la lleva.
    - ``test_respuesta_csv_no_duplica_bom``: si la cadena ya
      empieza por la marca, no se añade dos veces (la función es
      idempotente).
    - ``test_csv_descargado_empieza_por_bom``: prueba de extremo a
      extremo. Una petición real a
      ``GET /supervisor/api/csv/seguimientos`` devuelve un cuerpo
      cuyos primeros tres bytes son la secuencia ``EF BB BF`` que
      Excel reconoce.
    """

    def test_respuesta_csv_antepone_bom_si_falta(self):
        contenido_sin_bom = "cabecera\nvalor con eñe\n"
        respuesta = _respuesta_csv(contenido_sin_bom, "prueba.csv")
        # ``web.Response.text`` devuelve el cuerpo decodificado, así
        # que el primer carácter debe ser el BOM (﻿).
        assert respuesta.text.startswith(BOM_UTF8)

    def test_respuesta_csv_no_duplica_bom(self):
        contenido_con_bom = BOM_UTF8 + "cabecera\nvalor\n"
        respuesta = _respuesta_csv(contenido_con_bom, "prueba.csv")
        # El BOM no se duplica: solo aparece una vez al inicio.
        assert respuesta.text.startswith(BOM_UTF8)
        assert not respuesta.text.startswith(BOM_UTF8 + BOM_UTF8)

    @pytest.mark.asyncio
    async def test_csv_descargado_empieza_por_bom(self, cliente_panel):
        resp = await cliente_panel.get(
            "/supervisor/api/csv/seguimientos",
        )
        # ``read()`` devuelve los bytes crudos del cuerpo: el BOM en
        # UTF-8 son tres bytes (EF BB BF) al inicio del fichero.
        bytes_csv = await resp.read()
        assert bytes_csv.startswith(b"\xef\xbb\xbf")


# ─── /supervisor/api/ejecuciones ───────────────────────────────────────────

class TestHandlerEjecuciones:
    """Endpoints de histórico (modo consulta con almacén persistido)."""

    @pytest.mark.asyncio
    async def test_listado_devuelve_la_ejecucion(self, cliente_consulta):
        resp = await cliente_consulta.get(
            "/supervisor/api/ejecuciones",
        )
        datos = await resp.json()
        assert len(datos["ejecuciones"]) == 1

    @pytest.mark.asyncio
    async def test_detalle_devuelve_seguimientos(self, cliente_consulta):
        ejec_id = cliente_consulta.app["__ejec_id__"]
        resp = await cliente_consulta.get(
            f"/supervisor/api/ejecuciones/{ejec_id}",
        )
        datos = await resp.json()
        assert len(datos["seguimientos"]) == 1

    @pytest.mark.asyncio
    async def test_detalle_inexistente_devuelve_404(
        self, cliente_consulta,
    ):
        resp = await cliente_consulta.get(
            "/supervisor/api/ejecuciones/9999",
        )
        assert resp.status == 404


# ─── /supervisor/api/escenarios — endpoint heredado del N2 ─────────────────
# El endpoint sigue registrado por compatibilidad con tests externos pero
# devuelve la lista vacía tras la migración a Nivel 3 (el catálogo legacy
# `agente_profesor.escenarios._DEFINICIONES_ESCENARIOS` ya no existe). El
# diálogo "Probar escenario" del Nivel 3 consume
# `/supervisor/api/catalogo-escenarios` (cubierto en `test_handlers_f5.py`).

class TestHandlerEscenariosLegacy:
    """El endpoint legacy responde 200 con lista vacía tras la migración."""

    @pytest.mark.asyncio
    async def test_devuelve_lista_vacia(self, cliente_panel):
        resp = await cliente_panel.get("/supervisor/api/escenarios")
        assert resp.status == 200
        datos = await resp.json()
        assert datos == {"escenarios": []}


# ─── /supervisor/api/inyectar — endpoint heredado del N2 ───────────────────
# El handler sigue registrado pero el catálogo demo del Nivel 2 ya no
# existe, así que toda inyección con clave concreta se rechaza por
# "Escenario desconocido". El Nivel 3 expone
# `/supervisor/api/probar-escenario` (cubierto en `test_handlers_f5.py`).
# Aquí solo se prueban las defensas comunes (modo, CSRF) y el rechazo
# del cuerpo malformado, que siguen aplicando.

class TestHandlerInyectarLegacy:
    """Validaciones de cuerpo, modo y defensa CSRF del endpoint heredado."""

    HEADERS_XHR = {"X-Requested-With": "XMLHttpRequest"}

    @pytest.mark.asyncio
    async def test_falta_grupo_devuelve_400(self, cliente_panel):
        resp = await cliente_panel.post(
            "/supervisor/api/inyectar", json={},
            headers=self.HEADERS_XHR,
        )
        assert resp.status == 400

    @pytest.mark.asyncio
    async def test_modo_consulta_devuelve_409(self, cliente_consulta):
        resp = await cliente_consulta.post(
            "/supervisor/api/inyectar", json={"grupo": "fenix"},
            headers=self.HEADERS_XHR,
        )
        assert resp.status == 409

    @pytest.mark.asyncio
    async def test_post_sin_cabecera_xhr_devuelve_403(
        self, cliente_panel,
    ):
        """Un POST sin `X-Requested-With` se rechaza con 403 (defensa CSRF).

        Reproduce el escenario: un HTML malicioso desde otra pestaña no
        puede enviar cabeceras custom, así que su POST se bloquea aunque
        las credenciales HTTP Basic estén cacheadas en el navegador.
        """
        resp = await cliente_panel.post(
            "/supervisor/api/inyectar",
            json={"grupo": "fenix"},
        )
        assert resp.status == 403
        datos = await resp.json()
        assert "X-Requested-With" in datos["error"]

    @pytest.mark.asyncio
    async def test_finalizar_sin_cabecera_xhr_devuelve_403(
        self, cliente_panel,
    ):
        resp = await cliente_panel.post("/supervisor/api/finalizar")
        assert resp.status == 403


class TestFinalizarEnModoConsulta:
    """En modo consulta, finalizar no exporta CSV automáticos.

    El modo consulta sólo lee ejecuciones históricas almacenadas en
    el ``.db`` activo; no produce datos nuevos. Exportar los CSV en
    el cierre añadiría una carpeta nueva en ``data/exportaciones_csv/``
    por cada vez que el profesor pulsa "Finalizar", sin más beneficio
    que duplicar lo que ya está en disco. Estos tests fijan el
    contrato: la respuesta de ``/api/finalizar`` viene con
    ``csv_exportados: false`` y sin carpeta cuando el modo de la app
    es ``consulta``.
    """

    @pytest.mark.asyncio
    async def test_finalizar_en_consulta_no_exporta(
        self, cliente_consulta,
    ):
        """En consulta, el cuerpo declara que no hubo exportación."""
        resp = await cliente_consulta.post(
            "/supervisor/api/finalizar",
            headers={"X-Requested-With": "XMLHttpRequest"},
        )
        assert resp.status == 200
        datos = await resp.json()
        assert datos["estado"] == "finalizando"
        assert datos["csv_exportados"] is False
        assert datos["csv_carpeta"] == ""

    @pytest.mark.asyncio
    async def test_finalizar_en_activo_sigue_exportando(
        self, cliente_panel, tmp_path, monkeypatch,
    ):
        """En activo, el cuerpo declara que sí se intentó la exportación.

        Verifica que el cambio de comportamiento es selectivo al
        modo consulta: el modo activo conserva la exportación.
        """
        agente = cliente_panel.app["agente"]
        agente.ruta_db = str(tmp_path / "supervisor.db")
        # Crear un fichero vacío para que ``_volcar_csvs_a_disco``
        # pueda determinar la carpeta destino sin estar la BD real.
        (tmp_path / "supervisor.db").write_bytes(b"")
        resp = await cliente_panel.post(
            "/supervisor/api/finalizar",
            headers={"X-Requested-With": "XMLHttpRequest"},
        )
        assert resp.status == 200
        datos = await resp.json()
        assert datos["csv_exportados"] is True
        assert datos["csv_carpeta"] != ""


# ─── Logout HTTP Basic (hallazgo H8) ───────────────────────────────────────

# ─── Caché y recuperación de la plantilla principal (hallazgo H11) ────────

class TestHandlerIndexCacheado:
    """H11 · ``GET /supervisor`` cachea la plantilla y degrada con elegancia.

    El manejador del panel guarda la plantilla HTML en memoria tras
    la primera petición para evitar leer el disco en cada visita.
    Si el fichero desapareciera (instalación incompleta, error de
    permisos), el manejador devuelve una página de recuperación
    autocontenida en lugar de un escueto error 404.

    Escenarios cubiertos:

    - ``test_devuelve_html_principal_con_200``: con la plantilla
      disponible, la primera petición GET devuelve 200 con HTML
      válido y deja la copia en memoria preparada para futuras
      peticiones.
    - ``test_segunda_peticion_se_sirve_desde_cache``: tras la
      primera petición, una segunda petición no vuelve a tocar el
      disco. Se cuenta cuántas veces ``builtins.open`` se invoca
      con ``supervisor.html`` y se exige que sea cero.
    - ``test_plantilla_ausente_devuelve_pagina_de_recuperacion``:
      si la plantilla no se encuentra en disco
      (``FileNotFoundError``), el manejador responde **503 Service
      Unavailable** con un HTML mínimo que menciona la ruta del
      fichero ausente y los puntos de acceso aún operativos. Se
      escoge 503 ("servicio degradado") y no 404 ("recurso
      inexistente") porque el resto del servidor sigue operativo.
    """

    @pytest.mark.asyncio
    async def test_devuelve_html_principal_con_200(self, cliente_panel):
        """Con la plantilla en su sitio, sirve 200 y HTML válido."""
        # Aseguramos cache vacía para que el handler la cargue ahora.
        from agente_profesor.web import handlers as _h
        _h._html_principal_cache = None

        resp = await cliente_panel.get("/supervisor")
        assert resp.status == 200
        cuerpo = await resp.text()
        assert "<html" in cuerpo
        assert "Supervisor" in cuerpo
        # La caché queda poblada tras la primera petición.
        assert _h._html_principal_cache is not None

    @pytest.mark.asyncio
    async def test_segunda_peticion_se_sirve_desde_cache(
        self, cliente_panel, monkeypatch,
    ):
        """Tras el primer GET, la plantilla no se vuelve a leer."""
        from agente_profesor.web import handlers as _h
        # Pre-poblamos la caché para inspeccionar que no se vuelve a
        # tocar el filesystem.
        _h._html_principal_cache = "<html>cache de prueba</html>"
        lecturas = {"n": 0}
        open_original = builtins.open

        def _open_contado(*args, **kwargs):
            if args and "supervisor.html" in str(args[0]):
                lecturas["n"] += 1
            return open_original(*args, **kwargs)

        monkeypatch.setattr(builtins, "open", _open_contado)

        resp = await cliente_panel.get("/supervisor")
        cuerpo = await resp.text()
        assert "cache de prueba" in cuerpo
        assert lecturas["n"] == 0

    @pytest.mark.asyncio
    async def test_plantilla_ausente_devuelve_pagina_de_recuperacion(
        self, cliente_panel, monkeypatch,
    ):
        """Si la plantilla no existe, el handler degrada a 503 con
        un HTML autocontenido que orienta al profesor."""
        from agente_profesor.web import handlers as _h
        _h._html_principal_cache = None

        # Forzamos FileNotFoundError al leer la plantilla.
        open_original = builtins.open

        def _open_falla(*args, **kwargs):
            if args and "supervisor.html" in str(args[0]):
                raise FileNotFoundError(args[0])
            return open_original(*args, **kwargs)

        monkeypatch.setattr(builtins, "open", _open_falla)

        resp = await cliente_panel.get("/supervisor")
        # 503 (servicio degradado), no 404 (recurso ausente). El
        # servidor está arriba; falta solo la plantilla.
        assert resp.status == 503
        cuerpo = await resp.text()
        assert "supervisor.html" in cuerpo
        assert "/api/state" in cuerpo  # menciona endpoints aún vivos


# ─── Logout HTTP Basic (hallazgo H8) ───────────────────────────────────────

class TestHandlerLogout:
    """H8 · ``GET /supervisor/logout`` invalida las credenciales guardadas.

    HTTP Basic no define formalmente un cierre de sesión: los
    navegadores guardan las credenciales hasta cerrar el proceso.
    El procedimiento habitual es responder con un *realm* distinto
    al usado para autenticar; los navegadores actuales interpretan
    el cambio de realm como invalidación de las credenciales
    antiguas y vuelven a pedirlas la próxima vez.

    Escenarios cubiertos:

    - ``test_logout_sin_credenciales_responde_200_informativo``:
      si la petición no lleva cabecera ``Authorization`` (panel
      arrancado sin autenticación o sesión ya cerrada), se
      devuelve 200 con un mensaje "no hay sesión".
    - ``test_logout_con_credenciales_devuelve_401_realm_distinto``:
      si la petición lleva cabecera ``Authorization``, se
      devuelve 401 con ``WWW-Authenticate: Basic realm="logout-supervisor"``,
      distinto del realm ``"Supervisor Villa Olivar"`` usado por
      el filtro intermedio (*middleware*). Se comprueban los dos
      extremos: el realm nuevo está presente y el original no.
    """

    @pytest.mark.asyncio
    async def test_logout_sin_credenciales_responde_200_informativo(
        self, cliente_panel,
    ):
        """Sin Authorization, el logout no tiene nada que invalidar."""
        resp = await cliente_panel.get("/supervisor/logout")
        assert resp.status == 200
        texto = await resp.text()
        assert "no hay sesión" in texto.lower()

    @pytest.mark.asyncio
    async def test_logout_con_credenciales_devuelve_401_realm_distinto(
        self, cliente_panel,
    ):
        """Con Authorization presente, devolvemos 401 con realm nuevo
        para que el navegador descarte las credenciales cacheadas."""
        resp = await cliente_panel.get(
            "/supervisor/logout",
            headers={"Authorization": "Basic dXNlcjpwYXNz"},
        )
        assert resp.status == 401
        # El realm DEBE ser distinto del usado para autenticar para
        # que el navegador interprete que las credenciales antiguas
        # ya no son válidas.
        assert "logout-supervisor" in resp.headers["WWW-Authenticate"]
        assert "Supervisor Villa Olivar" not in resp.headers[
            "WWW-Authenticate"
        ]


# ─── _almacen_lectura ──────────────────────────────────────────────────────

class TestAlmacenLectura:
    """Context manager que tolera el cierre del almacén principal.

    Comprueba que el histórico sigue siendo consultable cuando el
    almacén principal del supervisor se ha cerrado tras pulsar
    Finalizar pero el panel sigue abierto en el navegador.
    """

    def test_devuelve_almacen_vivo_si_existe(
        self, agente_simulado, almacen_temporal,
    ):
        agente_simulado.almacen = almacen_temporal
        with _almacen_lectura(agente_simulado) as almacen:
            assert almacen is almacen_temporal
        # No se cierra al salir del bloque.
        assert agente_simulado.almacen is almacen_temporal

    def test_abre_transitorio_si_almacen_cerrado(
        self, agente_simulado, db_temporal,
    ):
        # Sembramos primero el fichero a través de un almacén que
        # cerramos a continuación, simulando el escenario "post
        # finalizar".
        almacen_inicial = AlmacenSupervisor(db_temporal)
        almacen_inicial.crear_ejecucion("activo", [], "histórico")
        almacen_inicial.finalizar_ejecucion()
        almacen_inicial.cerrar()

        agente_simulado.almacen = None
        agente_simulado.ruta_db = db_temporal

        with _almacen_lectura(agente_simulado) as almacen:
            assert almacen is not None
            ejecuciones = almacen.listar_ejecuciones()
            assert len(ejecuciones) == 1

    def test_devuelve_none_si_no_hay_ruta(self, agente_simulado):
        agente_simulado.almacen = None
        agente_simulado.ruta_db = ""
        with _almacen_lectura(agente_simulado) as almacen:
            assert almacen is None


# ─── Middleware HTTP Basic ────────────────────────────────────────────────

class TestMiddlewareAuth:
    """``crear_middleware_auth`` exige cabecera Authorization."""

    @pytest.mark.asyncio
    async def test_sin_credenciales_devuelve_401(
        self, aiohttp_client, agente_simulado,
    ):
        app = web.Application()
        app.middlewares.append(
            crear_middleware_auth("admin", "secreto"),
        )
        registrar_rutas(app)
        app["agente"] = agente_simulado
        app["modo"] = "activo"
        cliente = await aiohttp_client(app)

        resp = await cliente.get("/supervisor/api/state")
        assert resp.status == 401
        assert "WWW-Authenticate" in resp.headers

    @pytest.mark.asyncio
    async def test_credenciales_validas_dejan_pasar(
        self, aiohttp_client, agente_simulado,
    ):
        import base64
        token = base64.b64encode(b"admin:secreto").decode()

        app = web.Application()
        app.middlewares.append(
            crear_middleware_auth("admin", "secreto"),
        )
        registrar_rutas(app)
        app["agente"] = agente_simulado
        app["modo"] = "activo"
        cliente = await aiohttp_client(app)

        resp = await cliente.get(
            "/supervisor/api/state",
            headers={"Authorization": f"Basic {token}"},
        )
        assert resp.status == 200
