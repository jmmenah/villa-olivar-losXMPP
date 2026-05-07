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
from agente_profesor.seguimientos import (
    EstadoSeguimiento,
    Seguimiento,
)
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

def _seguimiento_resuelto(id_emergencia: str = "x") -> Seguimiento:
    seguimiento = Seguimiento(
        id_emergencia=id_emergencia,
        grupo="fenix",
        jid_destino="centralita_fenix@localhost",
        tipo_emergencia="incendio",
        prioridad="alta",
        descripcion="Calle Mayor 14",
    )
    seguimiento.registrar_envio()
    seguimiento.registrar_agree()
    seguimiento.registrar_informe({"tipo_mensaje": "informe_resolucion"})
    return seguimiento


def _seguimiento_timeout(id_emergencia: str = "y") -> Seguimiento:
    seguimiento = Seguimiento(
        id_emergencia=id_emergencia,
        grupo="olivar42",
        jid_destino="centralita_olivar42@localhost",
        tipo_emergencia="inundacion",
        prioridad="media",
        descripcion="Ribera del Olivar",
    )
    seguimiento.registrar_envio()
    seguimiento.registrar_error(
        EstadoSeguimiento.TIMEOUT, "No llegó agree",
    )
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


# ─── /supervisor/api/escenarios ────────────────────────────────────────────

class TestHandlerEscenarios:
    """``GET /supervisor/api/escenarios`` lista el catálogo."""

    @pytest.mark.asyncio
    async def test_devuelve_lista_no_vacia(self, cliente_panel):
        resp = await cliente_panel.get("/supervisor/api/escenarios")
        assert resp.status == 200
        datos = await resp.json()
        assert "escenarios" in datos
        assert len(datos["escenarios"]) > 0

    @pytest.mark.asyncio
    async def test_cada_escenario_tiene_campos_completos(
        self, cliente_panel,
    ):
        resp = await cliente_panel.get("/supervisor/api/escenarios")
        datos = await resp.json()
        for esc in datos["escenarios"]:
            for clave in (
                "clave", "tipo_emergencia", "prioridad",
                "ubicacion", "descripcion",
            ):
                assert clave in esc


# ─── /supervisor/api/inyectar ──────────────────────────────────────────────

class TestHandlerInyectar:
    """``POST /supervisor/api/inyectar`` (incluye defensas H6 y H7).

    Cubre tanto la validación clásica de cuerpo y modo del manejador
    como las dos protecciones añadidas durante la auditoría:
    cabecera anti-CSRF (H6) y validación dura de entrada (H7).

    Escenarios cubiertos:

    Validación de cuerpo y modo de operación:

    - ``test_falta_grupo_devuelve_400``: una petición con cuerpo
      JSON sin la clave ``grupo`` se rechaza con 400.
    - ``test_modo_consulta_devuelve_409``: si el supervisor está
      en modo consulta, la inyección se rechaza con 409 porque no
      hay agente activo al que delegar.

    Defensa contra peticiones cruzadas (CSRF, hallazgo H6):

    - ``test_post_sin_cabecera_xhr_devuelve_403``: una petición
      POST sin la cabecera ``X-Requested-With: XMLHttpRequest`` se
      rechaza con 403. Reproduce el escenario clásico de petición
      cruzada (un HTML malicioso desde otra pestaña no puede
      añadir cabeceras propias).
    - ``test_finalizar_sin_cabecera_xhr_devuelve_403``: la misma
      protección se aplica al manejador paralelo
      ``POST /supervisor/api/finalizar``.

    Validación de entrada (hallazgo H7):

    - ``test_grupo_desconocido_devuelve_400_con_mensaje``: un
      ``id_grupo`` que no está en la configuración del supervisor
      se rechaza con 400, y el mensaje de error incluye el
      identificador problemático para orientar al profesor.
    - ``test_clave_escenario_desconocida_devuelve_400``: una clave
      de escenario que no pertenece al catálogo se rechaza con 400
      antes de invocar al comportamiento inyector.
    """

    # La cabecera anti-CSRF que el handler exige a los POST. Sin esto
    # el endpoint responde 403, así que todos los tests de este
    # bloque la incluyen explícitamente.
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

    # ── Defensa anti-CSRF (hallazgo H6) ────────────────────────────

    @pytest.mark.asyncio
    async def test_post_sin_cabecera_xhr_devuelve_403(
        self, cliente_panel,
    ):
        """Un POST sin `X-Requested-With` se rechaza con 403.

        Reproduce el escenario CSRF: un HTML malicioso desde otra
        pestaña no puede enviar cabeceras custom (las CORS-safelisted
        son solo Content-Type/Accept/etc.), así que su POST se
        bloquea aunque las credenciales HTTP Basic estén cacheadas.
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

    # ── Validación de entrada (hallazgo H7) ────────────────────────

    @pytest.mark.asyncio
    async def test_grupo_desconocido_devuelve_400_con_mensaje(
        self, cliente_panel,
    ):
        """Un grupo no configurado se rechaza en el handler con 400."""
        resp = await cliente_panel.post(
            "/supervisor/api/inyectar",
            json={"grupo": "no-existe"},
            headers=self.HEADERS_XHR,
        )
        assert resp.status == 400
        datos = await resp.json()
        assert "Grupo desconocido" in datos["error"]
        assert "no-existe" in datos["error"]

    @pytest.mark.asyncio
    async def test_clave_escenario_desconocida_devuelve_400(
        self, cliente_panel,
    ):
        resp = await cliente_panel.post(
            "/supervisor/api/inyectar",
            json={
                "grupo": "fenix",
                "clave_escenario": "escenario_inventado",
            },
            headers=self.HEADERS_XHR,
        )
        assert resp.status == 400
        datos = await resp.json()
        assert "Escenario desconocido" in datos["error"]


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
