"""Handlers HTTP del dashboard del supervisor del profesor.

Replica los patrones del supervisor de TicTacToe (header sticky con
selector de ejecución y reloj, sidebar de unidades, panel central con
pestañas, exportación CSV, eventos SSE, almacén SQLite consultable)
adaptados al dominio Villa Olivar: en lugar de salas MUC se gestionan
grupos de alumnos y en lugar de partidas se gestionan seguimientos
de incidentes.

Endpoints:

- ``GET  /supervisor``                              Plantilla HTML.
- ``GET  /supervisor/api/state``                    Estado JSON en vivo.
- ``GET  /supervisor/api/seguimientos``             Lista de seguimientos.
- ``GET  /supervisor/api/seguimientos/{id}``        Detalle de uno.
- ``GET  /supervisor/api/resumen``                  Métricas agregadas.
- ``GET  /supervisor/api/ejecuciones``              Listado histórico.
- ``GET  /supervisor/api/ejecuciones/{id}``         Detalle histórico.
- ``GET  /supervisor/api/stream``                   SSE en tiempo real.
- ``GET  /supervisor/api/csv/{tipo}``               Exportación CSV en vivo.
- ``GET  /supervisor/api/ejecuciones/{id}/csv/{t}`` Exportación CSV histórica.
- ``POST /supervisor/api/inyectar``                 Inyección manual desde el panel.
- ``POST /supervisor/api/finalizar``                Cierre desde el panel.
- ``GET  /supervisor/static/<fichero>``             Estáticos (CSS/JS).

Los handlers acceden al supervisor mediante ``request.app["agente"]``,
que se inyecta al registrar las rutas.
"""
import asyncio
import base64
import contextlib
import csv
import io
import json
import logging
import os
from datetime import datetime
from pathlib import Path
from typing import Optional

from aiohttp import web

from agente_profesor.persistencia.almacen_supervisor import (
    AlmacenSupervisor,
)
from agente_profesor.web.serializacion_n3 import (
    serializar_grupos_y_estados,
)

logger = logging.getLogger(__name__)


# ─── Constantes simbólicas ──────────────────────────────────────────────────

KEEPALIVE_SSE_SEGUNDOS = 15

# Topes por defecto que actúan de respaldo si el agente no expone los
# atributos correspondientes (caso de tests con un agente simulado o
# de un despliegue sin la sección "panel.limites" del YAML). El valor
# real durante una sesión proviene de ``agente.tamano_cola_sse`` y
# ``agente.limite_log_recientes_panel``.
TAMANO_COLA_SSE = 50
LIMITE_LOG_RECIENTES = 200


def _ahora_aware() -> datetime:
    """Devuelve la marca temporal actual con zona horaria.

    ``datetime.now()`` produce un naive datetime que al serializar a
    ISO 8601 sale sin sufijo de zona, lo que confunde la lectura
    cruzada con grabaciones u otros sistemas (por ejemplo si el reloj
    del servidor está en UTC y el profesor en CET). ``astimezone()``
    sin argumentos adopta la zona local del proceso, así el ISO
    resultante incluye un offset explícito (``+02:00``, ``-05:00``...).
    """
    resultado = datetime.now().astimezone()
    return resultado


def _limite_panel(agente, atributo: str, defecto: int) -> int:
    """Lee un límite configurable del panel desde el agente.

    Si el agente no tiene el atributo (test simulado, agente de
    consulta), cae al valor por defecto del módulo. La conversión a
    ``int`` defiende ante valores leídos del YAML como cadenas.
    """
    valor_crudo = getattr(agente, atributo, defecto)
    try:
        resultado = int(valor_crudo)
    except (TypeError, ValueError):
        resultado = defecto
    return resultado

ESTADOS_OK = frozenset({"RESUELTO"})
ESTADOS_KO = frozenset({
    "RECHAZADO", "TIMEOUT", "FALLIDO", "INCOMPLETO",
})

_TIPOS_CSV_VALIDOS = ("seguimientos", "resumen", "log")

# Marca de orden de bytes UTF-8 (Byte Order Mark). Necesaria como
# prefijo de los CSV exportados para que Excel en Windows detecte la
# codificación y muestre acentos y eñes correctamente; sin BOM, Excel
# interpreta el fichero como ANSI por defecto.
BOM_UTF8 = "\ufeff"

# Subdirectorio (relativo a la carpeta de la BD SQLite) donde se vuelcan
# los CSV automáticos al pulsar Finalizar. Cada finalización crea su
# propia carpeta con marca temporal para no sobrescribir las anteriores.
NOMBRE_CARPETA_EXPORTACIONES = "exportaciones_csv"

# Formato de la marca temporal usada como nombre de la subcarpeta.
FORMATO_MARCA_CARPETA_EXPORT = "%Y%m%d-%H%M%S"

_DIR_WEB = os.path.dirname(os.path.abspath(__file__))
_DIR_TEMPLATES = os.path.join(_DIR_WEB, "templates")
_DIR_STATIC = os.path.join(_DIR_WEB, "static")


# ─── Suscriptores SSE (módulo) ──────────────────────────────────────────────

_suscriptores_sse: list[asyncio.Queue] = []


def notificar_sse(tipo: str, datos: dict) -> None:
    """Deposita un evento en todas las colas SSE activas."""
    evento = {"tipo": tipo, "datos": datos}
    for cola in list(_suscriptores_sse):
        try:
            cola.put_nowait(evento)
        except asyncio.QueueFull:
            # Si la cola está llena, descartamos el evento más reciente
            # antes que bloquear al supervisor. Es preferible perder un
            # tick a frenar la inyección.
            pass


def cerrar_todas_las_suscripciones_sse() -> None:
    """Manda un evento de cierre a todas las colas SSE.

    Permite al lanzador desbloquear los handlers SSE antes de hacer
    ``runner.cleanup()`` para evitar que el apagado se cuelgue
    esperando al keepalive.

    Si una cola estuviera llena (cliente lento que no consume y
    eventos en backlog), el ``put_nowait`` del cierre fallaría
    silenciosamente y el handler SSE seguiría bloqueado en
    ``cola.get`` hasta el timeout del runner. Para evitarlo, drenamos
    primero los eventos pendientes y dejamos sitio garantizado al
    cierre.
    """
    for cola in list(_suscriptores_sse):
        while not cola.empty():
            try:
                cola.get_nowait()
            except asyncio.QueueEmpty:
                break
        try:
            cola.put_nowait({"tipo": "cierre", "datos": {}})
        except asyncio.QueueFull:
            pass


# ─── Autenticación HTTP Basic opcional ──────────────────────────────────────

def crear_middleware_auth(
    usuario: str, contrasena: str,
) -> web.middleware:
    """Devuelve un middleware aiohttp que exige HTTP Basic.

    Las rutas estáticas se sirven sin autenticación para que el
    navegador pueda cargar CSS y JS antes de mostrar el diálogo.
    """
    credenciales_esperadas = base64.b64encode(
        f"{usuario}:{contrasena}".encode(),
    ).decode()

    @web.middleware
    async def middleware_auth(request, handler):
        ruta = request.path
        es_estatico = ruta.startswith("/supervisor/static")
        autenticado = es_estatico

        if not autenticado:
            cabecera = request.headers.get("Authorization", "")
            if cabecera.startswith("Basic "):
                token = cabecera[6:]
                autenticado = token == credenciales_esperadas

        respuesta: web.StreamResponse
        if autenticado:
            respuesta = await handler(request)
        else:
            respuesta = web.Response(
                text="Autenticación requerida",
                status=401,
            )
            respuesta.headers["WWW-Authenticate"] = (
                'Basic realm="Supervisor Villa Olivar"'
            )

        return respuesta

    return middleware_auth


async def handler_logout(request: web.Request) -> web.Response:
    """Cierra la sesión HTTP Basic invalidando el cache del navegador.

    HTTP Basic no define un mecanismo formal de logout: los navegadores
    cachean las credenciales hasta que se cierra el proceso. Como
    workaround, este endpoint devuelve 401 con un ``realm`` distinto
    al usado para autenticar; los navegadores actuales (Firefox,
    Chrome, Safari) interpretan que las credenciales antiguas ya no
    son válidas y las descartan.

    Si el panel está arrancado sin autenticación, no hay sesión que
    cerrar y respondemos 200 con un mensaje informativo.
    """
    if not request.headers.get("Authorization"):
        return web.Response(
            text=(
                "El panel no tiene autenticación configurada; "
                "no hay sesión que cerrar."
            ),
            content_type="text/plain",
            charset="utf-8",
        )
    respuesta = web.Response(
        text=(
            "Sesión cerrada. Cierra esta pestaña o vuelve a "
            "/supervisor para introducir credenciales nuevas."
        ),
        status=401,
        content_type="text/plain",
        charset="utf-8",
    )
    respuesta.headers["WWW-Authenticate"] = (
        'Basic realm="logout-supervisor"'
    )
    return respuesta


# ─── Construcción del estado público ────────────────────────────────────────

def _seguimientos_como_dicts(agente) -> list[dict]:
    """Devuelve los seguimientos del agente serializados a dict.

    Maneja los dos casos del proyecto: agente vivo (``Seguimiento``
    con método ``a_dict()``) y agente simulado (dicts directamente).
    """
    coleccion = getattr(agente, "seguimientos", {})
    if isinstance(coleccion, dict):
        valores = coleccion.values()
    else:
        valores = coleccion

    resultado = []
    for seguimiento in valores:
        if hasattr(seguimiento, "a_dict"):
            resultado.append(seguimiento.a_dict())
        else:
            resultado.append(seguimiento)
    return resultado


def _resumen_metricas(seguimientos: list[dict]) -> dict:
    """Calcula el resumen agregado a partir de seguimientos en dict.

    En el Nivel 3 el autómata de :class:`Seguimiento` colapsa la fase
    intermedia *agree* del Nivel 2 en un único terminal HTTP. La
    métrica de latencia queda reducida a ``latencia_total_ms``
    (alerta → informe). El cálculo de ``por_estado``, ``por_grupo`` y
    ``por_tipo`` no cambia respecto al N2 porque las claves del dict
    serializado siguen siendo ``estado``, ``grupo`` y
    ``tipo_emergencia``.
    """
    total = len(seguimientos)
    por_estado: dict[str, int] = {}
    por_grupo: dict[str, int] = {}
    por_tipo: dict[str, int] = {}
    latencias_total: list[int] = []
    ok = 0
    ko = 0

    for seguimiento in seguimientos:
        estado = seguimiento.get("estado", "")
        grupo = seguimiento.get("grupo", "")
        tipo = seguimiento.get("tipo_emergencia", "")
        por_estado[estado] = por_estado.get(estado, 0) + 1
        por_grupo[grupo] = por_grupo.get(grupo, 0) + 1
        por_tipo[tipo] = por_tipo.get(tipo, 0) + 1
        if estado in ESTADOS_OK:
            ok += 1
        if estado in ESTADOS_KO:
            ko += 1
        lat_total = seguimiento.get("latencia_total_ms")
        if lat_total is not None:
            latencias_total.append(lat_total)

    resultado = {
        "total": total,
        "ok": ok,
        "ko": ko,
        "por_estado": por_estado,
        "por_grupo": por_grupo,
        "por_tipo": por_tipo,
        "latencia_total_ms": _percentiles(latencias_total),
    }
    return resultado


def _percentiles(valores: list[int]) -> dict:
    """Devuelve mediana, p95 y máximo de una lista de enteros."""
    resultado = {"mediana": 0, "p95": 0, "maximo": 0}
    if valores:
        ordenados = sorted(valores)
        cantidad = len(ordenados)
        indice_p50 = cantidad // 2
        indice_p95 = max(int(cantidad * 0.95) - 1, 0)
        resultado = {
            "mediana": ordenados[indice_p50],
            "p95": ordenados[indice_p95],
            "maximo": ordenados[-1],
        }
    return resultado


def _construir_estado(agente, modo_app: str = "") -> dict:
    """Construye el JSON de estado completo del supervisor en vivo.

    Para los grupos y los estados de los agentes se aplica el
    serializador del Nivel 3 (``serializar_grupos_y_estados``) cuando
    el agente expone el catálogo N3 (``registro_grupos_evaluados``,
    diccionario ``{id_grupo: GrupoEvaluado}`` mantenido por la tarea
    de descubrimiento de F1 y enriquecido por la de sondeo de F2).
    Cuando ese atributo aún no existe (supervisor del Nivel 2 sin
    cablear el descubrimiento), se cae al formato heredado: la lista
    ``agente.grupos`` se reenvía tal cual y ``estados_agentes`` se
    aplana desde ``agente.estados_agentes`` como hasta ahora.
    """
    seguimientos = _seguimientos_como_dicts(agente)
    tope_log = _limite_panel(
        agente, "limite_log_recientes_panel", LIMITE_LOG_RECIENTES,
    )
    log_eventos = list(getattr(agente, "log_eventos", []))[:tope_log]
    modo_supervisor = getattr(agente, "modo", modo_app or "consulta")

    # En modo consulta no hay un agente vivo emitiendo eventos. El
    # frontend usa este flag para no quedarse esperando datos en
    # vivo y auto-seleccionar la ejecución más reciente del histórico.
    es_consulta = modo_app == "consulta" or not getattr(
        agente, "es_agente_vivo", True,
    )

    catalogo_n3 = getattr(agente, "registro_grupos_evaluados", None)
    if catalogo_n3:
        serializado = serializar_grupos_y_estados(
            catalogo_n3, seguimientos,
        )
        grupos = serializado["grupos"]
        estados_agentes = serializado["estados_agentes"]
    else:
        # Compatibilidad con el supervisor todavía no migrado: el
        # backend produce un sidebar plano sin presencia y la pestaña
        # *Estados de agentes* se alimenta del diccionario heredado.
        grupos = list(getattr(agente, "grupos", []))
        estados_agentes_dict = (
            getattr(agente, "estados_agentes", {}) or {}
        )
        estados_agentes = list(estados_agentes_dict.values())

    ahora = _ahora_aware()
    resultado = {
        "supervisor": {
            "jid": str(getattr(agente, "jid", "profesor_emergencias@—")),
            "modo": modo_supervisor,
            "es_vivo": not es_consulta,
        },
        "grupos": grupos,
        "seguimientos": seguimientos,
        "resumen": _resumen_metricas(seguimientos),
        "estados_agentes": estados_agentes,
        "log": log_eventos,
        # `timestamp` es solo de display (HH:MM:SS) en las tarjetas.
        # `_actualizado_en` lo añade el handler para que el cliente
        # pueda descartar snapshots más antiguos cuando el fetch
        # inicial y el primer evento SSE compiten en paralelo.
        "timestamp": ahora.strftime("%H:%M:%S"),
        "_actualizado_en": ahora.isoformat(),
    }
    return resultado


# ─── Handlers HTTP — estado en vivo ─────────────────────────────────────────

# Caché de la plantilla principal: al primer acceso la leemos del disco
# y la guardamos aquí para no hacer I/O por cada GET. Si el fichero
# desapareciera tras cargarse (despliegue parcial, permisos), la caché
# nos protege; si nunca llegó a cargarse, devolvemos la página de
# recuperación (HTML_RECUPERACION).
_html_principal_cache: Optional[str] = None

# HTML mínimo y autocontenido que se devuelve cuando la plantilla
# principal no se encuentra. No depende del CSS ni del JS estáticos —
# si la plantilla falta, lo más probable es que /static también esté
# roto. Da un mensaje claro al profesor para diagnosticar el despliegue.
HTML_RECUPERACION = """<!DOCTYPE html>
<html lang="es">
<head>
<meta charset="utf-8">
<title>Supervisor Villa Olivar — error de plantilla</title>
<style>
 body { font-family: system-ui, sans-serif; padding: 2rem;
        max-width: 720px; margin: 0 auto; color: #1a1a1a; }
 h1 { font-size: 1.4rem; margin-bottom: 0.5rem; }
 .err { background: #fdecec; border: 1px solid #d44; padding: 1rem;
        border-radius: 6px; }
 code { background: #eee; padding: 2px 4px; border-radius: 3px; }
</style>
</head>
<body>
<h1>El panel del supervisor no puede cargar su plantilla principal</h1>
<div class="err">
<p>El servidor está vivo pero no encuentra el fichero
<code>agente_profesor/web/templates/supervisor.html</code>.</p>
<p>Pasos sugeridos:</p>
<ol>
 <li>Comprueba que el despliegue incluyó el directorio
     <code>agente_profesor/web/templates/</code>.</li>
 <li>Verifica los permisos de lectura del proceso del supervisor.</li>
 <li>Reinicia el supervisor: <code>python profesor_main.py</code>.</li>
</ol>
<p>Mientras tanto, el resto de endpoints
(<code>/supervisor/api/state</code>, <code>/api/stream</code>, etc.)
sí pueden funcionar — el problema afecta solo a la página HTML.</p>
</div>
</body>
</html>
"""


async def handler_index(request: web.Request) -> web.Response:
    """Sirve la plantilla HTML principal del dashboard.

    Cachea el contenido en memoria al primer acceso para evitar I/O
    por cada GET. Si la plantilla no se encuentra ni en cache ni en
    disco, devuelve una página de recuperación con instrucciones
    (status 503) en lugar de un texto plano 404 inutilizable.
    """
    global _html_principal_cache

    if _html_principal_cache is None:
        ruta_html = os.path.join(_DIR_TEMPLATES, "supervisor.html")
        try:
            with open(ruta_html, "r", encoding="utf-8") as fichero:
                _html_principal_cache = fichero.read()
        except FileNotFoundError:
            logger.error("No se encontró la plantilla: %s", ruta_html)
            respuesta = web.Response(
                text=HTML_RECUPERACION,
                status=503,
                content_type="text/html",
                charset="utf-8",
            )
            return respuesta

    respuesta = web.Response(
        text=_html_principal_cache,
        status=200,
        content_type="text/html",
        charset="utf-8",
    )
    return respuesta


async def handler_state(request: web.Request) -> web.Response:
    """Devuelve el estado completo del supervisor como JSON."""
    agente = request.app["agente"]
    modo_app = request.app.get("modo", "")
    estado = _construir_estado(agente, modo_app=modo_app)
    respuesta = web.json_response(estado)
    return respuesta


async def handler_lista_seguimientos(
    request: web.Request,
) -> web.Response:
    """Lista todos los seguimientos serializados en vivo."""
    agente = request.app["agente"]
    cuerpo = {"seguimientos": _seguimientos_como_dicts(agente)}
    respuesta = web.json_response(cuerpo)
    return respuesta


async def handler_detalle_seguimiento(
    request: web.Request,
) -> web.Response:
    """Devuelve un único seguimiento por ``id_emergencia``."""
    agente = request.app["agente"]
    id_emergencia = request.match_info.get("id", "")

    encontrado: Optional[dict] = None
    for seguimiento in _seguimientos_como_dicts(agente):
        if seguimiento.get("id_emergencia") == id_emergencia:
            encontrado = seguimiento

    respuesta: web.Response
    if encontrado is None:
        respuesta = web.json_response(
            {"error": f"Seguimiento '{id_emergencia}' no encontrado"},
            status=404,
        )
    else:
        respuesta = web.json_response(encontrado)
    return respuesta


async def handler_resumen(request: web.Request) -> web.Response:
    """Devuelve solo las métricas agregadas en vivo."""
    agente = request.app["agente"]
    seguimientos = _seguimientos_como_dicts(agente)
    respuesta = web.json_response(_resumen_metricas(seguimientos))
    return respuesta


# ─── Handlers HTTP — ejecuciones históricas ─────────────────────────────────

def _almacen_de(agente):
    """Devuelve el almacén SQLite del agente, o None si no hay."""
    resultado = getattr(agente, "almacen", None)
    return resultado


@contextlib.contextmanager
def _almacen_lectura(agente):
    """Devuelve un almacén apto para operaciones de solo lectura.

    Si el agente conserva un almacén abierto se reutiliza tal cual y
    no se cierra al salir del bloque ``with``. Si el almacén principal
    ya se ha cerrado (por ejemplo tras pulsar Finalizar pero el panel
    sigue abierto en el navegador), se abre una conexión transitoria
    contra ``agente.ruta_db`` que se cierra al finalizar el bloque.
    De este modo los endpoints de consulta histórica siguen
    funcionando sin alterar la semántica del apagado ordenado.

    Patrón tomado del supervisor de TicTacToe
    (``web/supervisor_handlers.py::_almacen_lectura``).
    """
    almacen_vivo = getattr(agente, "almacen", None)
    almacen_transitorio: Optional[AlmacenSupervisor] = None
    try:
        if almacen_vivo is not None:
            yield almacen_vivo
        else:
            ruta_db = getattr(agente, "ruta_db", "")
            if ruta_db and os.path.exists(ruta_db):
                almacen_transitorio = AlmacenSupervisor(ruta_db)
                yield almacen_transitorio
            else:
                yield None
    finally:
        if almacen_transitorio is not None:
            almacen_transitorio.cerrar()


async def handler_lista_ejecuciones(
    request: web.Request,
) -> web.Response:
    """Lista todas las ejecuciones almacenadas."""
    agente = request.app["agente"]

    cuerpo: dict
    with _almacen_lectura(agente) as almacen:
        if almacen is None:
            cuerpo = {"ejecuciones": []}
        else:
            cuerpo = {"ejecuciones": almacen.listar_ejecuciones()}

    respuesta = web.json_response(cuerpo)
    return respuesta


async def handler_detalle_ejecucion(
    request: web.Request,
) -> web.Response:
    """Devuelve el contenido completo de una ejecución pasada.

    El JSON tiene la misma forma que ``/api/state`` para que el
    frontend lo represente sin cambios.
    """
    agente = request.app["agente"]
    id_texto = request.match_info.get("id", "")

    respuesta: web.Response
    if not id_texto.isdigit():
        respuesta = web.json_response(
            {"error": "Ejecución no disponible"}, status=404,
        )
        return respuesta

    with _almacen_lectura(agente) as almacen:
        if almacen is None:
            respuesta = web.json_response(
                {"error": "Ejecución no disponible"}, status=404,
            )
        else:
            ejec_id = int(id_texto)
            datos = almacen.obtener_ejecucion(ejec_id)
            if not datos.get("metadatos"):
                respuesta = web.json_response(
                    {"error": f"Ejecución #{ejec_id} no encontrada"},
                    status=404,
                )
            else:
                cuerpo = {
                    "supervisor": {
                        "jid": "profesor_emergencias@(histórico)",
                        "modo": datos["metadatos"].get("modo", ""),
                        "es_vivo": False,
                        "ejecucion": datos["metadatos"],
                    },
                    "grupos": datos["grupos"],
                    "seguimientos": datos["seguimientos"],
                    "resumen": _resumen_metricas(datos["seguimientos"]),
                    "log": datos["log"],
                    "timestamp": _ahora_aware().strftime("%H:%M:%S"),
                }
                respuesta = web.json_response(cuerpo)
    return respuesta


# ─── Exportación CSV ────────────────────────────────────────────────────────

def _csv_seguimientos(seguimientos: list[dict]) -> str:
    """Genera el CSV de la tabla de seguimientos.

    El conjunto de columnas corresponde al autómata del Nivel 3: el
    seguimiento expone un único instante de cierre (``instante_informe``)
    y una única latencia (``latencia_total_ms``). Las columnas de
    trazabilidad al hito evaluado (``escenario_id``, ``hito_evaluado``)
    permiten al profesor cruzar el CSV con la rúbrica.
    """
    salida = io.StringIO()
    escritor = csv.writer(salida)
    escritor.writerow([
        "id_emergencia", "grupo", "estado", "escenario_id",
        "hito_evaluado", "procedencia_escenario", "tipo_emergencia",
        "prioridad", "instante_envio", "instante_informe",
        "latencia_total_ms", "error",
    ])
    for s in seguimientos:
        escritor.writerow([
            s.get("id_emergencia", ""),
            s.get("grupo", ""),
            s.get("estado", ""),
            s.get("escenario_id", ""),
            s.get("hito_evaluado", ""),
            s.get("procedencia_escenario", ""),
            s.get("tipo_emergencia", ""),
            s.get("prioridad", ""),
            s.get("instante_envio") or "",
            s.get("instante_informe") or "",
            s.get("latencia_total_ms") or "",
            s.get("error") or "",
        ])
    resultado = salida.getvalue()
    return resultado


def _csv_resumen(seguimientos: list[dict]) -> str:
    """Genera un CSV con el reparto por estado, grupo y tipo."""
    metricas = _resumen_metricas(seguimientos)

    salida = io.StringIO()
    escritor = csv.writer(salida)
    escritor.writerow(["categoria", "clave", "valor"])
    escritor.writerow(["totales", "total", metricas["total"]])
    escritor.writerow(["totales", "ok", metricas["ok"]])
    escritor.writerow(["totales", "ko", metricas["ko"]])
    for clave, valor in metricas["por_estado"].items():
        escritor.writerow(["por_estado", clave, valor])
    for clave, valor in metricas["por_grupo"].items():
        escritor.writerow(["por_grupo", clave, valor])
    for clave, valor in metricas["por_tipo"].items():
        escritor.writerow(["por_tipo", clave, valor])
    resultado = salida.getvalue()
    return resultado


def _csv_log(eventos: list[dict]) -> str:
    """Genera un CSV con el log cronológico."""
    salida = io.StringIO()
    escritor = csv.writer(salida)
    escritor.writerow(["timestamp", "tipo", "origen", "detalle"])
    for evento in eventos:
        escritor.writerow([
            evento.get("ts", ""),
            evento.get("tipo", ""),
            evento.get("de", ""),
            evento.get("detalle", ""),
        ])
    resultado = salida.getvalue()
    return resultado


def _respuesta_csv(contenido: str, nombre: str) -> web.Response:
    """Construye una respuesta CSV con cabeceras de descarga.

    Antepone el BOM UTF-8 al cuerpo para que Excel reconozca la
    codificación y respete acentos y eñes al abrir el fichero. El BOM
    solo se añade cuando aún no está presente, así la función es
    idempotente si la cadena ya lo trae.
    """
    if not contenido.startswith(BOM_UTF8):
        contenido = BOM_UTF8 + contenido
    respuesta = web.Response(
        text=contenido,
        content_type="text/csv",
        charset="utf-8",
    )
    respuesta.headers["Content-Disposition"] = (
        f'attachment; filename="{nombre}"'
    )
    return respuesta


async def handler_csv(request: web.Request) -> web.Response:
    """Exporta seguimientos, resumen o log en vivo como CSV."""
    agente = request.app["agente"]
    tipo = request.match_info.get("tipo", "")

    respuesta: web.Response
    if tipo not in _TIPOS_CSV_VALIDOS:
        respuesta = web.Response(
            text=f"Tipo '{tipo}' no válido. "
            f"Tipos: {', '.join(_TIPOS_CSV_VALIDOS)}",
            status=400,
        )
    else:
        seguimientos = _seguimientos_como_dicts(agente)
        log_eventos = list(getattr(agente, "log_eventos", []))

        if tipo == "seguimientos":
            contenido = _csv_seguimientos(seguimientos)
        elif tipo == "resumen":
            contenido = _csv_resumen(seguimientos)
        else:
            contenido = _csv_log(log_eventos)

        respuesta = _respuesta_csv(
            contenido, f"supervisor_{tipo}.csv",
        )
    return respuesta


async def handler_csv_ejecucion(request: web.Request) -> web.Response:
    """Exporta seguimientos/resumen/log de una ejecución pasada."""
    agente = request.app["agente"]
    id_texto = request.match_info.get("id", "")
    tipo = request.match_info.get("tipo", "")

    respuesta: web.Response
    if tipo not in _TIPOS_CSV_VALIDOS:
        respuesta = web.Response(
            text=f"Tipo '{tipo}' no válido", status=400,
        )
        return respuesta
    if not id_texto.isdigit():
        respuesta = web.Response(
            text="Ejecución no disponible", status=404,
        )
        return respuesta

    with _almacen_lectura(agente) as almacen:
        if almacen is None:
            respuesta = web.Response(
                text="Ejecución no disponible", status=404,
            )
        else:
            ejec_id = int(id_texto)
            datos = almacen.obtener_ejecucion(ejec_id)
            if not datos.get("metadatos"):
                respuesta = web.Response(
                    text=f"Ejecución #{ejec_id} no encontrada",
                    status=404,
                )
            else:
                seguimientos = datos["seguimientos"]
                log_eventos = datos["log"]

                if tipo == "seguimientos":
                    contenido = _csv_seguimientos(seguimientos)
                elif tipo == "resumen":
                    contenido = _csv_resumen(seguimientos)
                else:
                    contenido = _csv_log(log_eventos)

                respuesta = _respuesta_csv(
                    contenido,
                    f"supervisor_ejec{ejec_id}_{tipo}.csv",
                )
    return respuesta


# ─── Server-Sent Events ─────────────────────────────────────────────────────

async def handler_sse(request: web.Request) -> web.StreamResponse:
    """Mantiene una conexión SSE con el dashboard.

    El primer evento es el estado completo. A partir de ahí, cada vez
    que el supervisor llama a ``notificar_sse`` el evento se reenvía
    por aquí. Si pasan más de ``KEEPALIVE_SSE_SEGUNDOS`` sin tráfico,
    se envía un comentario de keepalive para que los proxies no
    cierren la conexión.
    """
    respuesta = web.StreamResponse()
    respuesta.content_type = "text/event-stream"
    respuesta.headers["Cache-Control"] = "no-cache"
    respuesta.headers["X-Accel-Buffering"] = "no"
    await respuesta.prepare(request)

    tope_cola = _limite_panel(
        request.app.get("agente"), "tamano_cola_sse", TAMANO_COLA_SSE,
    )
    cola: asyncio.Queue = asyncio.Queue(maxsize=tope_cola)
    # Un único `try/finally` cubre el ciclo de vida completo del
    # suscriptor: si cualquier paso entre el alta y el cierre lanza
    # una excepción inesperada, la limpieza sigue ejecutándose. Sin
    # esta simetría, un fallo durante el primer write dejaría la cola
    # huérfana en `_suscriptores_sse` y `notificar_sse` perdería
    # tiempo depositando eventos en una cola que nadie consume.
    _suscriptores_sse.append(cola)
    try:
        agente = request.app["agente"]
        modo_app = request.app.get("modo", "")
        estado_inicial = json.dumps(
            _construir_estado(agente, modo_app=modo_app),
            ensure_ascii=False,
        )
        try:
            await respuesta.write(
                f"event: state\ndata: {estado_inicial}\n\n".encode("utf-8"),
            )
        except (ConnectionResetError, ConnectionError):
            return respuesta

        activo = True
        while activo:
            try:
                evento = await asyncio.wait_for(
                    cola.get(), timeout=KEEPALIVE_SSE_SEGUNDOS,
                )
                tipo = evento.get("tipo", "state")
                if tipo == "cierre":
                    activo = False
                else:
                    datos = json.dumps(
                        evento.get("datos", {}),
                        ensure_ascii=False,
                    )
                    linea = f"event: {tipo}\ndata: {datos}\n\n"
                    await respuesta.write(linea.encode("utf-8"))
            except asyncio.TimeoutError:
                await respuesta.write(b": keepalive\n\n")
            except (ConnectionResetError, ConnectionError):
                activo = False
            except Exception:
                # Cualquier otra excepción (encoder de JSON, errores
                # del transporte, etc.) la dejamos en el log con
                # traceback completo y damos por terminada la
                # suscripción de forma controlada.
                logger.exception(
                    "Fallo inesperado en handler_sse; cerrando "
                    "suscriptor.",
                )
                activo = False
    finally:
        if cola in _suscriptores_sse:
            _suscriptores_sse.remove(cola)

    return respuesta


# ─── Defensa anti-CSRF para POST administrativos ───────────────────────────

# Nombre y valor de la cabecera que el frontend envía en sus POST.
# Los formularios HTML clásicos no pueden añadir cabeceras custom, así
# que exigirla cierra la vía de ataque CSRF más típica desde otra
# pestaña. El frontend del panel la añade en `fetch` (ver supervisor.js).
CABECERA_XHR = "X-Requested-With"
VALOR_XHR_ESPERADO = "XMLHttpRequest"


def _verificar_origen_xhr(request: web.Request) -> Optional[web.Response]:
    """Devuelve un 403 si la petición no parece de nuestro frontend.

    Comprueba la cabecera ``X-Requested-With``. Si falta o tiene un
    valor inesperado, rechaza la petición. Devuelve ``None`` cuando la
    petición es legítima para que el handler pueda continuar.
    """
    cabecera = request.headers.get(CABECERA_XHR, "")
    resultado: Optional[web.Response] = None
    if cabecera != VALOR_XHR_ESPERADO:
        resultado = web.json_response(
            {
                "error": (
                    f"Petición rechazada: falta la cabecera "
                    f"'{CABECERA_XHR}: {VALOR_XHR_ESPERADO}'. "
                    "Esta protección anti-CSRF solo permite POST "
                    "originados en el panel del supervisor."
                ),
            },
            status=403,
        )
    return resultado


# ─── Inyección manual desde el panel ────────────────────────────────────────

async def handler_escenarios(request: web.Request) -> web.Response:
    """Lista las claves del catálogo de escenarios.

    El panel usa esta lista para alimentar el selector del mini
    formulario que aparece al pulsar "Inyectar incidente". Vive como
    endpoint independiente porque el catálogo es estático en
    ejecución y así evitamos enviarlo en cada ``/api/state``.
    """
    # Importación local: el catálogo se construye al importar
    # agente_profesor.escenarios; mantener el import a nivel de
    # función evita arrastrar la dependencia en tests que no la
    # necesitan (los handlers se importan desde varios sitios).
    from agente_profesor.escenarios import _DEFINICIONES_ESCENARIOS

    cuerpo = {
        "escenarios": [
            {
                "clave": clave,
                "tipo_emergencia": tipo,
                "prioridad": prioridad,
                "ubicacion": ubicacion,
                "descripcion": descripcion,
            }
            for (clave, tipo, prioridad, ubicacion, descripcion)
            in _DEFINICIONES_ESCENARIOS
        ],
    }
    respuesta = web.json_response(cuerpo)
    return respuesta


async def handler_inyectar(request: web.Request) -> web.Response:
    """Dispara una inyección manual a un grupo desde el botón del panel.

    Cuerpo JSON esperado::

        {
          "grupo": "fenix",                  // obligatorio: id del grupo
          "clave_escenario": "incendio_alta" // opcional; si falta, aleatorio
        }
    """
    rechazo = _verificar_origen_xhr(request)
    if rechazo is not None:
        return rechazo

    agente = request.app["agente"]

    if getattr(agente, "modo", "") != "activo":
        respuesta = web.json_response(
            {
                "error": "El supervisor está en modo consulta; "
                         "no se pueden inyectar incidentes.",
            },
            status=409,
        )
        return respuesta

    try:
        cuerpo = await request.json()
    except json.JSONDecodeError:
        cuerpo = {}

    id_grupo = cuerpo.get("grupo", "")
    clave_escenario = cuerpo.get("clave_escenario") or None
    if not id_grupo:
        respuesta = web.json_response(
            {"error": "Falta el campo 'grupo' en el cuerpo JSON."},
            status=400,
        )
        return respuesta

    # Validación de `id_grupo` contra los grupos configurados. Devolver
    # 400 con mensaje específico evita que el cliente vea el
    # comportamiento difuso del behaviour (que solo dejaba un warn en
    # el log y respondía con un 400 genérico al final).
    grupos_validos = {
        g.get("id") for g in getattr(agente, "grupos", [])
    }
    if id_grupo not in grupos_validos:
        respuesta = web.json_response(
            {
                "error": (
                    f"Grupo desconocido: '{id_grupo}'. Grupos "
                    f"configurados: {sorted(grupos_validos)}."
                ),
            },
            status=400,
        )
        return respuesta

    # Validación de `clave_escenario` contra el catálogo. La importación
    # local evita arrastrar la dependencia en handlers/tests que no la
    # necesitan, mismo patrón que en `handler_escenarios`.
    if clave_escenario is not None:
        from agente_profesor.escenarios import claves_escenarios
        claves_validas = set(claves_escenarios())
        if clave_escenario not in claves_validas:
            respuesta = web.json_response(
                {
                    "error": (
                        f"Escenario desconocido: '{clave_escenario}'. "
                        "Consulta /supervisor/api/escenarios para ver "
                        "el catálogo válido."
                    ),
                },
                status=400,
            )
            return respuesta

    seguimiento = await agente.inyectar_manualmente(
        id_grupo=id_grupo, clave_escenario=clave_escenario,
    )
    if seguimiento is None:
        respuesta = web.json_response(
            {
                "error": "No se ha podido inyectar (grupo o "
                         "escenario desconocido).",
            },
            status=400,
        )
    else:
        respuesta = web.json_response({
            "estado": "inyectado",
            "id_emergencia": seguimiento.id_emergencia,
            "grupo": seguimiento.grupo,
            "tipo_emergencia": seguimiento.tipo_emergencia,
            "prioridad": seguimiento.prioridad,
        })
    return respuesta


# ─── Finalización desde el panel ────────────────────────────────────────────

def _volcar_csvs_a_disco(agente) -> Optional[Path]:
    """Guarda los tres CSV en disco junto al archivo SQLite.

    Crea una subcarpeta con marca temporal dentro de
    ``<dir_db>/exportaciones_csv/`` y escribe en ella tres ficheros:
    ``seguimientos.csv``, ``resumen.csv`` y ``log.csv``. Devuelve la
    ruta absoluta de la carpeta creada, o ``None`` si el agente no
    tiene una BD configurada (caso defensivo: en operación normal
    siempre la tiene).
    """
    ruta_db = getattr(agente, "ruta_db", "")
    if not ruta_db:
        return None

    seguimientos = _seguimientos_como_dicts(agente)
    log_eventos = list(getattr(agente, "log_eventos", []))

    marca = _ahora_aware().strftime(FORMATO_MARCA_CARPETA_EXPORT)
    carpeta_destino = (
        Path(ruta_db).resolve().parent
        / NOMBRE_CARPETA_EXPORTACIONES
        / marca
    )
    carpeta_destino.mkdir(parents=True, exist_ok=True)

    contenidos = {
        "seguimientos.csv": _csv_seguimientos(seguimientos),
        "resumen.csv":      _csv_resumen(seguimientos),
        "log.csv":          _csv_log(log_eventos),
    }
    for nombre, texto in contenidos.items():
        # Anteponemos el BOM UTF-8 para que Excel en Windows
        # reconozca la codificación al abrir el fichero exportado.
        if not texto.startswith(BOM_UTF8):
            texto = BOM_UTF8 + texto
        (carpeta_destino / nombre).write_text(texto, encoding="utf-8")

    return carpeta_destino


async def handler_finalizar(request: web.Request) -> web.Response:
    """Cierra el supervisor de forma ordenada desde el panel.

    Antes de detener el bucle principal, vuelca a disco los tres CSV
    (seguimientos, resumen, registro) en una subcarpeta junto al
    archivo SQLite, para que la sesión quede archivada aunque el
    profesor no haya descargado los CSV manualmente desde el panel.
    """
    rechazo = _verificar_origen_xhr(request)
    if rechazo is not None:
        return rechazo

    agente = request.app["agente"]
    evento_parada = request.app.get("evento_parada", None)
    ts = _ahora_aware().strftime("%H:%M:%S")

    carpeta_export: Optional[Path] = None
    try:
        carpeta_export = _volcar_csvs_a_disco(agente)
    except OSError as err:
        # No bloqueamos el cierre por un error de E/S al exportar:
        # registramos la incidencia y seguimos finalizando.
        logger.error(
            "No se pudieron volcar los CSV automáticos: %s", err,
        )

    cerrar_todas_las_suscripciones_sse()

    # El retardo cortísimo es suficiente para que la respuesta llegue
    # al navegador antes de que el bucle principal active el apagado.
    if evento_parada is not None:
        loop = asyncio.get_event_loop()
        loop.call_later(0.3, evento_parada.set)

    cuerpo = {
        "estado": "finalizando",
        "timestamp": ts,
        "csv_exportados": carpeta_export is not None,
        "csv_carpeta": str(carpeta_export) if carpeta_export else "",
    }
    if carpeta_export is not None:
        logger.info(
            "CSV automáticos guardados en %s al finalizar el supervisor.",
            carpeta_export,
        )
    respuesta = web.json_response(cuerpo)
    return respuesta


# ─── Registro de rutas ──────────────────────────────────────────────────────

def registrar_rutas(app: web.Application) -> None:
    """Registra todas las rutas del dashboard en una aiohttp app."""
    app.router.add_get("/supervisor", handler_index)
    app.router.add_get("/supervisor/", handler_index)
    app.router.add_get("/supervisor/api/state", handler_state)
    app.router.add_get(
        "/supervisor/api/seguimientos", handler_lista_seguimientos,
    )
    app.router.add_get(
        "/supervisor/api/seguimientos/{id}", handler_detalle_seguimiento,
    )
    app.router.add_get("/supervisor/api/resumen", handler_resumen)
    app.router.add_get(
        "/supervisor/api/ejecuciones", handler_lista_ejecuciones,
    )
    app.router.add_get(
        "/supervisor/api/ejecuciones/{id}", handler_detalle_ejecucion,
    )
    app.router.add_get("/supervisor/api/stream", handler_sse)
    app.router.add_get("/supervisor/api/csv/{tipo}", handler_csv)
    app.router.add_get(
        "/supervisor/api/ejecuciones/{id}/csv/{tipo}",
        handler_csv_ejecucion,
    )
    app.router.add_get(
        "/supervisor/api/escenarios", handler_escenarios,
    )
    app.router.add_post(
        "/supervisor/api/inyectar", handler_inyectar,
    )
    app.router.add_post(
        "/supervisor/api/finalizar", handler_finalizar,
    )
    app.router.add_get("/supervisor/logout", handler_logout)
    app.router.add_static("/supervisor/static", _DIR_STATIC)

    logger.info(
        "Rutas del supervisor registradas en /supervisor* "
        "(estado, seguimientos, resumen, ejecuciones, stream, "
        "csv, finalizar)",
    )
