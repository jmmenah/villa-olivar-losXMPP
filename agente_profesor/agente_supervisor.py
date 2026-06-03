"""Agente supervisor del profesor — Villa Olivar (Nivel 3).

El supervisor del Nivel 3 ya no es un agente SPADE: el transporte
del aula es HTTP/A2A (no XMPP), así que el supervisor se reduce a
**cinco piezas** que conviven en el mismo proceso ``asyncio`` y
que se integran en el orden en el que se enumeran:

1. **Almacén SQLite** — persiste cada ejecución para que el modo
   ``consulta`` posterior pueda revisarla.
2. **Servidor web aiohttp** — sirve el panel del supervisor desde
   ``agente_profesor/web/`` y atiende las llamadas del frontend
   (estado, SSE, escenarios, exportaciones CSV).
3. **Cargador de escenarios** (F3) — escanea
   ``agente_profesor/escenarios/{publicos,examen}/`` y materializa
   los catálogos para el diálogo *"Probar escenario"*. Si el
   catálogo público contiene algún YAML inválido, el supervisor
   **aborta el arranque** del modo activo (regla §8.5 del plan).
4. **Orquestador de inyecciones** (F3) — :class:`OrquestadorInyeccion`
   sobre :class:`ClienteInyectorAlertas`; el botón *"Probar
   escenario"* del panel le entrega el escenario seleccionado y la
   lista de grupos destino.
5. **Tarea de descubrimiento periódico** (F1) — consulta el
   registro REST y mantiene el catálogo de grupos del aula en el
   atributo :attr:`registro_grupos_evaluados`.
6. **Tarea de sondeo periódico** (F2) — recorre los públicos
   descubiertos y actualiza ``estado_observado`` con la respuesta a
   ``ConsultaEstado``.

Los cinco componentes son **independientes**: cada uno se construye
con sus dependencias inyectables y se cierra de forma ordenada en
:meth:`detener`. Si un componente fallara durante el arranque
(p. ej. catálogo público inválido), el supervisor se cierra antes
de exponer el panel, dejando un mensaje accionable en el log.
"""
from __future__ import annotations

import asyncio
import logging
import time
from collections import deque
from datetime import datetime
from typing import Optional

import httpx
from aiohttp import web

from agente_profesor.comportamientos.descubrimiento_a2a import (
    ClienteRegistroSupervisor,
    TareaDescubrimiento,
)
from agente_profesor.comportamientos.inyector import (
    ClienteInyectorAlertas,
    OrquestadorInyeccion,
)
from agente_profesor.comportamientos.sondeo import (
    ClienteSondeoPublicos,
    TareaSondeoPeriodico,
)
from agente_profesor.dominio import (
    EstadoObservado,
    GrupoEvaluado,
    PresenciaRegistro,
)
from agente_profesor.escenarios.cargador import (
    CargadorEscenarios,
    CatalogoPublicoInvalido,
)
from agente_profesor.persistencia import AlmacenSupervisor
from agente_profesor.seguimientos import Seguimiento
from agente_profesor.web.handlers import (
    _construir_estado,
    cerrar_todas_las_suscripciones_sse,
    crear_middleware_auth,
    notificar_sse,
    registrar_rutas,
)

logger = logging.getLogger(__name__)


# ─── Constantes simbólicas ──────────────────────────────────────────────────

# Tope de eventos guardados en memoria por defecto (configurable).
LIMITE_LOG_EN_MEMORIA = 500
LIMITE_LOG_RECIENTES_PANEL_DEFECTO = 200
TAMANO_COLA_SSE_DEFECTO = 50

# Cadencia por defecto del descubrimiento periódico cuando la sección
# ``cadencias.redescubrimiento`` del YAML está ausente. El plan §5.3
# fija 60 s como valor conservador.
CADENCIA_REDESCUBRIMIENTO_DEFECTO_SEGUNDOS = 60.0

# Cadencia por defecto del sondeo periódico (segundos). Coincide con
# ``cadencias.sondeo_grupo`` del YAML (15 s por defecto).
CADENCIA_SONDEO_DEFECTO_SEGUNDOS = 15.0

# Timeout por defecto de cada consulta de estado A2A (segundos).
# Coincide con ``cadencias.timeout_consulta_estado`` del YAML.
TIMEOUT_CONSULTA_ESTADO_DEFECTO_SEGUNDOS = 5.0

# Timeout por defecto de cada inyección individual (segundos).
# Coincide con ``cadencias.timeout_inyeccion`` del YAML.
TIMEOUT_INYECCION_DEFECTO_SEGUNDOS = 180.0

# Timeout por defecto de cada inyección colaborativa (segundos).
# Coincide con ``cadencias.timeout_inyeccion_colaborativa`` del YAML.
TIMEOUT_INYECCION_COLABORATIVA_DEFECTO_SEGUNDOS = 240.0

# Ventana temporal por defecto entre los ``tasks/send`` de un lote
# colaborativo (segundos). Coincide con
# ``cadencias.ventana_colaborativa`` del YAML.
VENTANA_COLABORATIVA_DEFECTO_SEGUNDOS = 10.0


# ─── Clase del supervisor ───────────────────────────────────────────────────

class SupervisorEmergencias:
    """Banco de pruebas del profesor — servidor HTTP + tareas asíncronas.

    No hereda de ``spade.agent.Agent``: el supervisor del Nivel 3 no
    necesita XMPP. El lanzador construye una instancia, le inyecta
    ``config_supervisor`` (ya cargado del YAML) y llama a
    :meth:`arrancar`. El cierre ordenado se hace con :meth:`detener`.
    """

    def __init__(self, config_supervisor: dict) -> None:
        self.config_supervisor: dict = config_supervisor

        # ── Estado expuesto al panel ─────────────────────────────────
        # Los handlers de :mod:`agente_profesor.web.handlers` consultan
        # estos atributos para construir el JSON del panel y los
        # eventos SSE. Los nombres son contractuales: cambiar uno aquí
        # obliga a actualizar el handler correspondiente.
        self.modo: str = config_supervisor.get("modo_arranque", "activo")
        self.es_agente_vivo: bool = True
        self.timeouts: dict = config_supervisor.get("cadencias", {})
        # Diccionario de seguimientos en memoria, indexado por la
        # **clave compuesta** ``(id_emergencia, grupo)`` para
        # soportar los lotes colaborativos del §8.2 del plan: las N
        # Centralitas que reciben el mismo escenario colaborativo
        # comparten ``id_emergencia`` (es el correlador del lote)
        # pero abren un ``Seguimiento`` cada una. Indexar solo por
        # ``id_emergencia`` sobrescribiría los seguimientos del
        # mismo lote.
        self.seguimientos: dict[tuple[str, str], Seguimiento] = {}
        self.estados_agentes: dict = {}

        # Catálogo N3 del descubrimiento (F1). Se mantiene actualizado
        # por la tarea :class:`TareaDescubrimiento` mientras está
        # arrancada. El serializador `web.serializacion_n3` lo traduce
        # al sidebar acumulativo del panel (§7.2 del plan).
        self.registro_grupos_evaluados: dict[str, GrupoEvaluado] = {}

        # Localización del registro REST que el supervisor explora en
        # modo activo. La fija :meth:`_arrancar_descubrimiento` con el
        # perfil, la URL y el proyecto efectivos; la cabecera del panel
        # la muestra para que el profesor vea de un vistazo contra qué
        # servicio trabaja. Queda a ``None`` en modo consulta, donde no
        # se contacta con ningún registro.
        self.info_registro: Optional[dict] = None

        # Instantáneas para detectar novedades entre rondas de las
        # tareas periódicas: la presencia conocida de cada grupo y el
        # estado observado de cada público. Permiten que los callbacks
        # de fin de ronda anoten en el log solo los cambios reales, sin
        # repetir una línea idéntica en cada ciclo.
        self._presencia_conocida: dict[str, PresenciaRegistro] = {}
        self._estado_publico_conocido: dict[
            tuple[str, str], EstadoObservado
        ] = {}

        # Cargador y orquestador del N3: se construyen en
        # :meth:`arrancar` cuando el modo es ``"activo"``. En modo
        # ``"consulta"`` quedan a ``None`` y los handlers caen a la
        # forma neutra (catálogo vacío, 409 al probar escenario).
        self.cargador_escenarios: Optional[CargadorEscenarios] = None
        self.orquestador_inyeccion: Optional[OrquestadorInyeccion] = None

        # Compatibilidad con handlers legacy del Nivel 2: ``grupos``
        # se sigue exponiendo (vacío en N3) para que el fallback del
        # `_construir_estado` no falle si el N3 no estuviera disponible.
        self.grupos: list[dict] = []

        # Límites configurables del panel.
        limites_panel = config_supervisor.get("panel", {}).get(
            "limites", {},
        )
        self.limite_log_en_memoria: int = int(
            limites_panel.get("log_en_memoria", LIMITE_LOG_EN_MEMORIA),
        )
        self.limite_log_recientes_panel: int = int(
            limites_panel.get(
                "log_recientes_panel",
                LIMITE_LOG_RECIENTES_PANEL_DEFECTO,
            ),
        )
        self.tamano_cola_sse: int = int(
            limites_panel.get("cola_sse", TAMANO_COLA_SSE_DEFECTO),
        )
        self.log_eventos: deque[dict] = deque(
            maxlen=self.limite_log_en_memoria,
        )

        # ── Persistencia ────────────────────────────────────────────
        ruta_db = config_supervisor["persistencia"]["ruta_db"]
        self.ruta_db: str = ruta_db
        self.almacen: Optional[AlmacenSupervisor] = AlmacenSupervisor(
            ruta_db,
        )
        # Antes de crear la ejecución de esta sesión, cerramos las
        # que un cierre brusco previo pudo dejar abiertas. Si no se
        # hace, el panel mostraría varias ejecuciones "en curso"
        # simultáneas (imposible) y cualquier consumidor que filtre
        # por ``fin IS NULL`` se confundiría.
        self.almacen.cerrar_ejecuciones_huerfanas()
        self.almacen.crear_ejecucion(
            modo=self.modo,
            grupos=[],
            descripcion=config_supervisor.get(
                "persistencia", {},
            ).get("descripcion_sesion", ""),
        )

        # ── Identidad cosmética ──────────────────────────────────────
        identidad = config_supervisor.get("identidad", {}) or {}
        self.jid = identidad.get(
            "nombre_visible", "profesor_emergencias",
        )

        # ── Recursos transitorios ───────────────────────────────────
        # Cliente HTTP del registro y tarea de descubrimiento: se
        # crean al arrancar y se cierran al detener. ``app_web`` es
        # la app aiohttp; ``runner_web`` y ``sitio_web`` son sus
        # primitivas de servicio (runner.cleanup en detener).
        self._cliente_registro_http: Optional[httpx.AsyncClient] = None
        self._cliente_registro: Optional[ClienteRegistroSupervisor] = None
        self._tarea_descubrimiento: Optional[TareaDescubrimiento] = None
        self._cliente_sondeo: Optional[ClienteSondeoPublicos] = None
        self._tarea_sondeo: Optional[TareaSondeoPeriodico] = None
        self._cliente_inyector: Optional[ClienteInyectorAlertas] = None
        self._runner_web: Optional[web.AppRunner] = None
        self._sitio_web: Optional[web.TCPSite] = None

    # ── Arranque y parada ───────────────────────────────────────────────

    async def arrancar(
        self, evento_parada: Optional[asyncio.Event] = None,
    ) -> None:
        """Inicializa el panel HTTP y, en modo activo, las cinco piezas.

        Args:
            evento_parada: ``asyncio.Event`` que el lanzador usará
                para despertar al bucle principal al finalizar. Si
                se pasa aquí, lo inyectamos en ``app[...]`` antes de
                ``runner.setup()`` para evitar el ``DeprecationWarning``
                de aiohttp ("Changing state of started or joined
                application is deprecated") que aparecía cuando el
                lanzador lo asignaba después del arranque.

        Orden de integración en modo ``"activo"``:

        1. **Cargador de escenarios** — antes del servidor web: si
           el catálogo público es inválido, abortar aquí evita
           publicar un panel que el profesor no podría usar para
           lanzar escenarios (regla §8.5 del plan).
        2. **Servidor web aiohttp** — abre el puerto y registra las
           rutas; a partir de este punto el navegador puede
           conectarse.
        3. **Orquestador de inyección** — instancia el cliente
           A2A y el orquestador; el botón *"Probar escenario"*
           ya puede enviar alertas.
        4. **Tarea de descubrimiento periódico** — lanza la primera
           ronda de inmediato; el sidebar se rellena en segundos.
        5. **Tarea de sondeo periódico** — depende del mismo
           catálogo que escribe el descubrimiento; arranca después
           para no sondear un catálogo vacío en la primera ronda.

        En modo ``"consulta"`` solo se arranca el servidor web; el
        resto de piezas quedan a ``None`` y los handlers degradan
        al estado neutro.
        """
        # Marca temporal monotónica del arranque del panel. La
        # cabecera del dashboard la usa para mostrar el cronómetro de
        # tiempo activo del supervisor. Se usa `time.monotonic` (no
        # `datetime.now`) porque no se ve afectado por ajustes del
        # reloj del sistema durante la sesión.
        self.inicio_monotonic: float = time.monotonic()

        self.registrar_evento(
            "info", "supervisor",
            f"Ejecución iniciada (modo {self.modo})",
        )

        if self.modo == "activo":
            self._cargar_catalogo_escenarios()

        await self._arrancar_servidor_web(evento_parada=evento_parada)

        if self.modo == "activo":
            self._arrancar_orquestador_inyeccion()
            self._arrancar_descubrimiento()
            self._arrancar_sondeo()
            self.registrar_evento(
                "info", "supervisor",
                "Cinco componentes del Nivel 3 integrados en el supervisor.",
            )

    async def detener(self) -> None:
        """Cierra recursos en orden inverso al arranque.

        Las tareas asíncronas se paran antes de cerrar sus clientes
        HTTP (no se cierra un cliente del que aún cuelga una
        ``Task``). El almacén SQLite se cierra después de las tareas
        para que cualquier ``registrar_*`` pendiente alcance la BD,
        y antes del servidor web para que los suscriptores SSE no
        intenten leer una cola ya destruida.
        """
        self.registrar_evento(
            "info", "supervisor",
            "Detención solicitada — apagando supervisor.",
        )

        # Tareas asíncronas: parar antes de cerrar sus clientes HTTP.
        if self._tarea_sondeo is not None:
            await self._tarea_sondeo.detener()
            self._tarea_sondeo = None
        if self._tarea_descubrimiento is not None:
            await self._tarea_descubrimiento.detener()
            self._tarea_descubrimiento = None

        # Clientes HTTP de los componentes A2A.
        if self._cliente_sondeo is not None:
            await self._cliente_sondeo.aclose()
            self._cliente_sondeo = None
        if self._cliente_inyector is not None:
            await self._cliente_inyector.aclose()
            self._cliente_inyector = None
        if self._cliente_registro is not None:
            await self._cliente_registro.aclose()
            self._cliente_registro = None
        if self._cliente_registro_http is not None:
            await self._cliente_registro_http.aclose()
            self._cliente_registro_http = None

        # El orquestador no posee recursos propios (solo referencia
        # al cliente que ya cerramos). Se desreferencia para que el
        # handler `_resumen_modo_examen` reporte estado neutro tras
        # el cierre.
        self.orquestador_inyeccion = None
        # Análogo para el cargador: tras cerrar, el panel no debe
        # ofrecer catálogo cargado.
        self.cargador_escenarios = None

        if self.almacen is not None:
            self.almacen.finalizar_ejecucion()
            self.almacen.cerrar()
            self.almacen = None

        cerrar_todas_las_suscripciones_sse()
        notificar_sse("cierre", {})

        if self._sitio_web is not None:
            await self._sitio_web.stop()
            self._sitio_web = None
        if self._runner_web is not None:
            await self._runner_web.cleanup()
            self._runner_web = None

        self.es_agente_vivo = False

    # ── API consumida por los handlers HTTP ─────────────────────────────

    def registrar_seguimiento(self, seguimiento: Seguimiento) -> None:
        """Persiste un seguimiento, lo guarda en memoria y notifica SSE.

        Indexa el seguimiento con la clave compuesta
        ``(id_emergencia, grupo)``. En los individuales (un único
        grupo) la clave es única; en los colaborativos los N
        seguimientos del lote conviven en el diccionario sin
        sobrescribirse (§8.2 del plan).
        """
        datos = seguimiento.a_dict()
        if self.almacen is not None:
            self.almacen.guardar_seguimiento(datos)
        self.seguimientos[
            (seguimiento.id_emergencia, seguimiento.grupo)
        ] = seguimiento
        notificar_sse("seguimiento", datos)

    def registrar_evento(
        self, tipo: str, origen: str, detalle: str,
    ) -> None:
        """Persiste un evento del log, lo guarda en memoria y notifica."""
        ahora = datetime.now().astimezone()
        evento = {
            "ts": ahora.strftime("%H:%M:%S"),
            "ts_iso": ahora.isoformat(),
            "tipo": tipo,
            "de": origen,
            "detalle": detalle,
        }
        if self.almacen is not None:
            self.almacen.guardar_evento_log(evento)
        self.log_eventos.appendleft(evento)
        notificar_sse("log", evento)

    # ── Punto de entrada del botón "Inyectar incidente" (legacy N2) ─────

    async def inyectar_manualmente(
        self, id_grupo: str, clave_escenario: Optional[str] = None,
    ) -> None:
        """Inyección manual del Nivel 2: ya no aplica.

        El diálogo del Nivel 3 (*"Probar escenario"*) usa el endpoint
        :func:`agente_profesor.web.handlers.handler_probar_escenario`,
        que delega en el orquestador A2A. Este atajo se conserva
        solo por compatibilidad con tests del Nivel 2.
        """
        return None

    # ── Construcción interna del servidor y la tarea de descubrimiento ──

    async def _arrancar_servidor_web(
        self, evento_parada: Optional[asyncio.Event] = None,
    ) -> None:
        config_web = self.config_supervisor["web"]
        puerto = int(config_web["puerto"])
        host = config_web["host"]
        auth_usuario = config_web.get("auth_usuario", "")
        auth_contrasena = config_web.get("auth_contrasena", "")

        app = web.Application()
        if auth_usuario and auth_contrasena:
            app.middlewares.append(
                crear_middleware_auth(auth_usuario, auth_contrasena),
            )
            logger.info(
                "Autenticación HTTP Basic activada (usuario: %s)",
                auth_usuario,
            )
        registrar_rutas(app)
        app["agente"] = self
        app["modo"] = self.modo
        if evento_parada is not None:
            app["evento_parada"] = evento_parada

        runner = web.AppRunner(app)
        await runner.setup()
        sitio = web.TCPSite(runner, host=host, port=puerto)
        await sitio.start()
        self._runner_web = runner
        self._sitio_web = sitio

        logger.info(
            "Supervisor del profesor disponible en "
            "http://localhost:%d/supervisor (modo: %s, BD: %s)",
            puerto, self.modo, self.ruta_db,
        )
        # La apertura del navegador la gestiona en exclusiva el
        # lanzador (``profesor_main.programar_apertura_navegador``),
        # que combina la preferencia del YAML con el flag CLI
        # ``--no-abrir-navegador``. Si el supervisor también la
        # invocara aquí, en modo activo se abrirían dos pestañas:
        # una desde aquí y otra desde el lanzador.

    def _arrancar_descubrimiento(self) -> None:
        perfil_activo = self.config_supervisor.get(
            "perfil_registro_activo", "docker",
        )
        perfiles = self.config_supervisor.get(
            "perfiles_registro", {},
        )
        if perfil_activo not in perfiles:
            # Dejamos constancia del perfil mal escrito para que la
            # cabecera del panel lo muestre y el profesor localice la
            # errata en config/config.yaml, en lugar de no ver nada.
            self.info_registro = {
                "perfil": perfil_activo, "url_base": "", "proyecto": "",
            }
            logger.warning(
                "Perfil de registro '%s' no encontrado; descubrimiento "
                "desactivado para esta sesión.",
                perfil_activo,
            )
            return

        perfil = perfiles[perfil_activo]
        # Publicamos la localización del registro REST en exploración
        # para que la cabecera del panel la muestre en modo activo.
        self.info_registro = {
            "perfil": perfil_activo,
            "url_base": perfil["url_base"],
            "proyecto": perfil["proyecto"],
        }
        cadencia = float(
            self.config_supervisor.get("cadencias", {}).get(
                "redescubrimiento",
                CADENCIA_REDESCUBRIMIENTO_DEFECTO_SEGUNDOS,
            ),
        )
        timeout = float(
            perfil.get("timeout_descubrimiento", 5),
        )

        self._cliente_registro_http = httpx.AsyncClient(
            base_url=perfil["url_base"], timeout=timeout,
        )
        self._cliente_registro = ClienteRegistroSupervisor(
            url_base=perfil["url_base"],
            proyecto=perfil["proyecto"],
            timeout_segundos=timeout,
            cliente_http=self._cliente_registro_http,
        )
        self._tarea_descubrimiento = TareaDescubrimiento(
            cliente=self._cliente_registro,
            catalogo_de_grupos=self.registro_grupos_evaluados,
            cadencia_segundos=cadencia,
            al_terminar_ronda=self._refrescar_panel_descubrimiento,
        )
        loop = asyncio.get_event_loop()
        loop.create_task(self._tarea_descubrimiento.arrancar())
        logger.info(
            "Descubrimiento periódico arrancado: perfil '%s' "
            "(URL: %s, cadencia: %.0f s).",
            perfil_activo, perfil["url_base"], cadencia,
        )

    def _cargar_catalogo_escenarios(self) -> None:
        """Construye :attr:`cargador_escenarios` y carga ambos catálogos.

        El catálogo público se carga **estricto** (cualquier YAML
        inválido propaga :class:`CatalogoPublicoInvalido` para que
        el lanzador aborte el arranque, regla §8.5 del plan); el
        catálogo de examen se carga **tolerante** (los YAML
        inválidos individuales se descartan con aviso en el log).
        """
        cargador = CargadorEscenarios()
        try:
            publicos = cargador.cargar_publicos()
        except CatalogoPublicoInvalido as error:
            self.registrar_evento(
                "error", "supervisor",
                (
                    "Catálogo público inválido — arranque abortado. "
                    f"{len(error.problemas)} problema(s) crítico(s): "
                    + "; ".join(
                        f"{p.fichero}: {p.mensaje}"
                        for p in error.problemas[:3]
                    )
                ),
            )
            raise

        resultado_examen = cargador.cargar_examen()
        self.cargador_escenarios = cargador
        self.registrar_evento(
            "info", "supervisor",
            (
                f"Catálogos cargados: {len(publicos)} públicos, "
                f"{len(resultado_examen.escenarios)} de examen "
                f"({len(resultado_examen.problemas)} aviso(s))."
            ),
        )

    def _arrancar_orquestador_inyeccion(self) -> None:
        """Construye el cliente y el orquestador del inyector.

        Las cadencias se leen de la sección ``cadencias`` del YAML;
        si faltan, se aplican los valores conservadores del plan §6.3
        replicados como constantes del módulo. El orquestador queda
        listo para que el handler ``probar_escenario`` lo invoque.
        """
        cadencias = self.config_supervisor.get("cadencias", {}) or {}
        timeout_individual = float(
            cadencias.get(
                "timeout_inyeccion",
                TIMEOUT_INYECCION_DEFECTO_SEGUNDOS,
            ),
        )
        timeout_colaborativa = float(
            cadencias.get(
                "timeout_inyeccion_colaborativa",
                TIMEOUT_INYECCION_COLABORATIVA_DEFECTO_SEGUNDOS,
            ),
        )
        ventana = float(
            cadencias.get(
                "ventana_colaborativa",
                VENTANA_COLABORATIVA_DEFECTO_SEGUNDOS,
            ),
        )
        self._cliente_inyector = ClienteInyectorAlertas(
            timeout_inyeccion_segundos=timeout_individual,
            timeout_colaborativa_segundos=timeout_colaborativa,
        )
        self.orquestador_inyeccion = OrquestadorInyeccion(
            self._cliente_inyector,
            ventana_colaborativa_segundos=ventana,
        )
        logger.info(
            "Inyector A2A integrado: timeout individual %.0f s, "
            "colaborativo %.0f s, ventana colaborativa %.0f s.",
            timeout_individual, timeout_colaborativa, ventana,
        )

    def _arrancar_sondeo(self) -> None:
        """Construye el cliente y la tarea periódica del sondeo.

        Comparte el diccionario :attr:`registro_grupos_evaluados`
        con la tarea de descubrimiento (escribe ahí los
        ``estado_observado`` de cada público). El sondeo arranca con
        una primera ronda inmediata; si el descubrimiento aún no ha
        poblado el catálogo, la ronda no hace nada y la siguiente
        encontrará grupos.
        """
        cadencias = self.config_supervisor.get("cadencias", {}) or {}
        cadencia = float(
            cadencias.get(
                "sondeo_grupo", CADENCIA_SONDEO_DEFECTO_SEGUNDOS,
            ),
        )
        timeout = float(
            cadencias.get(
                "timeout_consulta_estado",
                TIMEOUT_CONSULTA_ESTADO_DEFECTO_SEGUNDOS,
            ),
        )
        self._cliente_sondeo = ClienteSondeoPublicos(
            timeout_segundos=timeout,
        )
        self._tarea_sondeo = TareaSondeoPeriodico(
            cliente=self._cliente_sondeo,
            catalogo_de_grupos=self.registro_grupos_evaluados,
            cadencia_segundos=cadencia,
            al_terminar_ronda=self._refrescar_panel_sondeo,
        )
        loop = asyncio.get_event_loop()
        loop.create_task(self._tarea_sondeo.arrancar())
        logger.info(
            "Sondeo periódico arrancado: cadencia %.0f s, "
            "timeout por consulta %.0f s.",
            cadencia, timeout,
        )

    # ── Refresco del panel desde las tareas periódicas ──────────────────

    def _refrescar_panel_descubrimiento(self) -> None:
        """Callback de fin de ronda de descubrimiento.

        Anota en el log los grupos nuevos y los cambios de presencia, y
        empuja el estado completo por SSE (evento ``state``) para que la
        barra lateral del panel se actualice en vivo, sin que el
        profesor tenga que recargar la página.
        """
        for id_grupo, grupo in self.registro_grupos_evaluados.items():
            presencia = grupo.presencia_en_registro
            presencia_anterior = self._presencia_conocida.get(id_grupo)
            if presencia_anterior is None:
                self.registrar_evento(
                    "info", "descubrimiento",
                    f"Grupo '{id_grupo}' descubierto: "
                    f"{len(grupo.publicos)} agente(s) público(s).",
                )
            elif presencia_anterior != presencia:
                self.registrar_evento(
                    "info", "descubrimiento",
                    f"Grupo '{id_grupo}': presencia "
                    f"«{presencia_anterior.value}» → «{presencia.value}».",
                )
            self._presencia_conocida[id_grupo] = presencia
        notificar_sse("state", _construir_estado(self))

    def _refrescar_panel_sondeo(self) -> None:
        """Callback de fin de ronda de sondeo.

        Anota en el log las transiciones del ``estado_observado`` de
        cada agente público y empuja el estado completo por SSE para que
        la pestaña *Estados de agentes* se actualice en vivo.
        """
        for id_grupo, grupo in self.registro_grupos_evaluados.items():
            for publico in grupo.publicos:
                clave = (id_grupo, publico.rol)
                estado = publico.estado_observado
                estado_anterior = self._estado_publico_conocido.get(clave)
                if estado_anterior is None:
                    self.registrar_evento(
                        "info", "sondeo",
                        f"Público '{id_grupo}/{publico.rol}': estado "
                        f"inicial observado «{estado.value}».",
                    )
                elif estado_anterior != estado:
                    self.registrar_evento(
                        "info", "sondeo",
                        f"Público '{id_grupo}/{publico.rol}': estado "
                        f"«{estado_anterior.value}» → «{estado.value}».",
                    )
                self._estado_publico_conocido[clave] = estado
        notificar_sse("state", _construir_estado(self))
