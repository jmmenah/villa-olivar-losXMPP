"""Infraestructura común y tabla resumen de la serie de validación del supervisor.

Este conftest se aplica a todos los tests del proyecto Villa Olivar
y cumple dos funciones, replicando el diseño pedagógico aplicado al
supervisor del proyecto TicTacToe (`tests/conftest.py` de esa
práctica):

1. **Higiene de la base de datos de integración.** Elimina, antes de
   cada sesión, los residuos SQLite que una ejecución interrumpida
   de forma brusca pudo dejar a medias (``*.db-journal``,
   ``*.db-wal``, ``*.db-shm``), evitando fallos en cascada como
   ``database is locked``.

2. **Tratamiento de errores y tabla resumen final.** La serie de
   validación del supervisor tiene muchos tests y la salida estándar
   de pytest resulta difícil de interpretar de un vistazo. Estos
   *hooks* añaden:

   * **Tolerancia a la interrupción.** Cada test seleccionado se
     pre-registra en estado ``PEND`` (pendiente) en
     ``pytest_collection_finish``. Si la sesión termina antes de
     tiempo (``Ctrl+C``, error de colección, aborto del intérprete),
     los tests que no llegaron a ejecutarse quedan reflejados como
     ``PEND`` en lugar de desaparecer sin dejar rastro.
   * **Tabla resumen por bloques.** Al cierre de la sesión,
     ``pytest_terminal_summary`` imprime una tabla con una fila por
     **bloque** (cada fichero de test es un bloque) y columnas que
     suman los tests correctos, los que han tenido incidencias y los
     omitidos. Una fila final agrega los totales de la serie.
   * **Indicaciones de corrección.** Si algún bloque presenta
     incidencias, se imprime un detalle por test problemático con
     pasos concretos para diagnosticarlas y resolverlas, adaptados
     a los errores frecuentes del Nivel 3 del supervisor (registro
     REST no accesible, Centralita HTTP no alcanzable, fichero
     SQLite bloqueado, etc.).

Los errores de un test no abortan la sesión: pytest continúa con
el resto y la tabla final recoge todos los resultados.
"""
import os
from dataclasses import dataclass, field
from pathlib import Path

import pytest


# ═══════════════════════════════════════════════════════════════════
#  Higiene de la base de datos de integración
# ═══════════════════════════════════════════════════════════════════
#
# Los tests de integración del supervisor del profesor reutilizan
# un único fichero SQLite bajo ``data/`` para no contaminar las
# bases de datos de producción del modo consulta (``data/supervisor.db``).
# Si una ejecución previa fue interrumpida (por ejemplo con SIGKILL
# o al cerrar el terminal), SQLite puede dejar un fichero
# ``*.db-journal`` con una transacción a medias que bloquea toda
# escritura posterior hasta su eliminación. Este fixture garantiza
# que la sesión arranca siempre desde un estado limpio.

# Ruta del fichero SQLite usado por los tests de integración del
# supervisor. Debe coincidir con la constante que se declare en
# ``tests/agente_profesor/test_integracion_*.py``.
_RUTA_DB_INTEGRACION = "data/integracion.db"


@pytest.fixture(scope="session", autouse=True)
def limpiar_db_integracion_al_inicio():
    """Elimina residuos de la BD de integración antes de cada sesión.

    Solo afecta a los ficheros de tests de integración; las bases
    de datos de producción (``data/supervisor.db``) no se tocan.
    """
    for sufijo in ("", "-journal", "-wal", "-shm"):
        fichero = _RUTA_DB_INTEGRACION + sufijo
        if os.path.exists(fichero):
            try:
                os.remove(fichero)
            except OSError:
                pass
    yield


# ═══════════════════════════════════════════════════════════════════
#  Estado compartido para la tabla resumen final
# ═══════════════════════════════════════════════════════════════════

# Estado de un test que pytest ha seleccionado pero todavía no ha
# llegado a ejecutar. Si la sesión termina antes de emitir su informe,
# el test conserva este estado y queda reflejado como pendiente.
ESTADO_PENDIENTE = "PEND"

# Clasificación de cada estado en una de las tres columnas de la tabla.
#   correctos    → el test pasó.
#   incidencias  → el test falló, dio error de accesorio o no se ejecutó.
#   omitidos     → el test se saltó por una precondición no cumplida.
_ESTADOS_CORRECTOS = frozenset({"PASS"})
_ESTADOS_INCIDENCIA = frozenset({"FAIL", "ERROR", ESTADO_PENDIENTE})
_ESTADOS_OMITIDO = frozenset({"SKIP", "XFAIL"})


@dataclass
class _ResumenTest:
    """Registro de un test para la tabla resumen final.

    El campo ``nombre`` guarda el nodeid de pytest (útil para volver
    a lanzar el test de forma puntual). El campo ``grupo`` identifica
    el bloque temático —el fichero de test— al que pertenece. El
    campo ``motivo`` lleva el tipo de excepción y el mensaje cuando
    hubo incidencia.
    """

    nombre: str
    estado: str
    grupo: str
    motivo: str = ""


@dataclass
class _EstadoSesion:
    """Estado agregado de la sesión de pytest para la tabla resumen.

    Se mantiene como variable a nivel de módulo para que los hooks
    lo consulten y lo actualicen sin pasarlo por argumentos.
    """

    resultados: list = field(default_factory=list)


_ESTADO_SESION = _EstadoSesion()


def _grupo_legible(item) -> str:
    """Devuelve la etiqueta del bloque al que pertenece un test.

    Se construye a partir del nombre del fichero de test: se quita
    el prefijo ``test_``, se sustituyen los guiones bajos por
    espacios y se pone la primera letra en mayúscula. Así la tabla
    agrupa los tests por fichero con un encabezado legible.
    """
    ruta = getattr(item, "fspath", None) or getattr(item, "path", None)
    nombre_fichero = Path(str(ruta)).stem if ruta else "desconocido"
    etiqueta = nombre_fichero
    if etiqueta.startswith("test_"):
        etiqueta = etiqueta[len("test_"):]
    etiqueta = etiqueta.replace("_", " ").strip()
    if etiqueta:
        etiqueta = etiqueta[0].upper() + etiqueta[1:]
    resultado = etiqueta or "Sin grupo"
    return resultado


def _extraer_motivo_skip(report) -> str:
    """Extrae el motivo de un informe ``skipped`` para la tabla.

    El informe de pytest guarda el motivo como tupla
    ``(fichero, línea, motivo)`` o como atributo ``wasxfail``.
    """
    motivo = ""
    if hasattr(report, "wasxfail") and report.wasxfail:
        motivo = str(report.wasxfail)
    elif isinstance(report.longrepr, tuple) and len(report.longrepr) >= 3:
        motivo = str(report.longrepr[2])
    elif report.longrepr is not None:
        motivo = str(report.longrepr).split("\n", 1)[0]
    return motivo


def _registrar_resultado(
    nodeid: str, estado: str, grupo: str, motivo: str,
) -> None:
    """Inserta o actualiza el registro de un test en el estado de sesión.

    Si el test ya estaba registrado (por ejemplo, pre-registrado como
    ``PEND`` o con un fallo previo de accesorio), se actualiza su
    estado y su motivo en lugar de duplicar la entrada.
    """
    existente = next(
        (r for r in _ESTADO_SESION.resultados if r.nombre == nodeid),
        None,
    )
    if existente is None:
        _ESTADO_SESION.resultados.append(
            _ResumenTest(
                nombre=nodeid, estado=estado, grupo=grupo, motivo=motivo,
            ),
        )
    else:
        existente.estado = estado
        if motivo:
            existente.motivo = motivo
        if not existente.grupo:
            existente.grupo = grupo


# ═══════════════════════════════════════════════════════════════════
#  Captura de resultados — hooks de pytest
# ═══════════════════════════════════════════════════════════════════

def pytest_collection_finish(session) -> None:
    """Pre-registra cada test seleccionado en estado ``PEND``.

    Se ejecuta cuando ``session.items`` ya contiene la lista
    definitiva de tests que pytest va a ejecutar (filtrada por
    ``-m``, ``-k`` y rutas). Conforme ``pytest_runtest_makereport``
    recibe los informes, cada registro se actualiza a su estado
    real. Los tests que no lleguen a ejecutarse conservan ``PEND``,
    lo que deja constancia en la tabla resumen de qué quedó sin
    ejecutar.
    """
    for item in session.items:
        ya_registrado = any(
            registro.nombre == item.nodeid
            for registro in _ESTADO_SESION.resultados
        )
        if not ya_registrado:
            _ESTADO_SESION.resultados.append(
                _ResumenTest(
                    nombre=item.nodeid,
                    estado=ESTADO_PENDIENTE,
                    grupo=_grupo_legible(item),
                ),
            )


def pytest_collectreport(report) -> None:
    """Registra como incidencia los ficheros que fallan al recolectarse.

    Si un fichero de test no se puede importar (dependencia ausente,
    error de sintaxis, fallo en el módulo), pytest emite un informe
    de colección con error. Sin este hook, ese fichero no aparecería
    en la tabla resumen. Aquí se registra como un bloque con una
    incidencia de tipo ``ERROR`` para que quede visible.
    """
    if report.failed:
        ruta = str(report.fspath) if report.fspath else report.nodeid
        nombre_fichero = Path(ruta).stem or "desconocido"
        grupo = nombre_fichero
        if grupo.startswith("test_"):
            grupo = grupo[len("test_"):]
        grupo = grupo.replace("_", " ").strip().capitalize() or "Sin grupo"
        motivo = (
            str(report.longrepr).split("\n", 1)[0]
            if report.longrepr else ""
        )
        _registrar_resultado(
            f"{report.nodeid} (colección)", "ERROR", grupo,
            motivo or "Error al recolectar el fichero de test",
        )


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_makereport(item, call):
    """Captura el resultado de cada fase de cada test.

    Es un hook envolvente (``hookwrapper=True``): deja que pytest
    construya el ``TestReport`` con normalidad y luego lo posprocesa
    para actualizar la tabla resumen. Se distinguen las fases:

    * ``setup``  → un fallo aquí es un ``ERROR`` de accesorio; un
      salto es un ``SKIP``.
    * ``call``   → un fallo es ``FAIL``; un salto, ``SKIP`` o
      ``XFAIL``.

    El estado de la fase ``call`` prevalece sobre el de ``setup``
    cuando ambos producen información (un test que pasa el setup y
    luego falla figura como ``FAIL``).
    """
    salida = yield
    report = salida.get_result()

    estado = ""
    motivo = ""

    if report.when == "call":
        if report.passed:
            estado = "PASS"
        elif report.failed:
            estado = "FAIL"
            if call.excinfo is not None:
                motivo = (
                    f"{type(call.excinfo.value).__name__}: "
                    f"{call.excinfo.value}"
                )
        elif report.skipped:
            estado = "XFAIL" if hasattr(report, "wasxfail") else "SKIP"
            motivo = _extraer_motivo_skip(report)
    elif report.when == "setup":
        if report.failed:
            estado = "ERROR"
            if call.excinfo is not None:
                motivo = (
                    f"{type(call.excinfo.value).__name__}: "
                    f"{call.excinfo.value}"
                )
        elif report.skipped:
            estado = "XFAIL" if hasattr(report, "wasxfail") else "SKIP"
            motivo = _extraer_motivo_skip(report)

    if estado != "":
        _registrar_resultado(
            item.nodeid, estado, _grupo_legible(item), motivo,
        )


# ═══════════════════════════════════════════════════════════════════
#  Indicaciones de corrección de incidencias
# ═══════════════════════════════════════════════════════════════════

def _pasos_recuperacion(estado: str, motivo: str) -> list:
    """Devuelve los pasos sugeridos para diagnosticar una incidencia.

    El estado y el motivo se inspeccionan con coincidencias textuales
    sobre los errores frecuentes de este proyecto en el Nivel 3
    (registro REST no accesible, Centralita HTTP no alcanzable, base
    de datos bloqueada, puerto ocupado, dependencias ausentes, etc.).
    Cada rama devuelve una lista de pasos accionables que se imprimen
    bajo el test en el bloque «Detalle de incidencias».
    """
    texto = (motivo or "").lower()
    pasos: list = []

    if estado == ESTADO_PENDIENTE:
        pasos = [
            "El test estaba seleccionado pero nunca llegó a ejecutarse.",
            "Causa habitual: la sesión se interrumpió (Ctrl+C) o un "
            "fallo previo abortó el intérprete.",
            "Para aislarlo, relanzarlo por su nodeid: "
            "pytest <ruta>::<Clase>::<test> -v",
        ]
    elif "database is locked" in texto or "db-journal" in texto:
        pasos = [
            "La base de datos SQLite quedó bloqueada por una sesión "
            "anterior interrumpida.",
            "Eliminar los ficheros residuales: "
            "rm -f data/*.db data/*.db-*",
            "Volver a lanzar la serie de validación: el fixture de "
            "sesión limpia data/integracion.db automáticamente al "
            "arrancar.",
        ]
    elif "errno 48" in texto or "address already in use" in texto:
        pasos = [
            "Un proceso anterior sigue escuchando en el puerto del "
            "panel web del supervisor (10100 por defecto).",
            "Identificarlo: lsof -nP -iTCP:10100 -sTCP:LISTEN",
            "Terminarlo: kill -9 <PID> y relanzar la serie de "
            "validación.",
        ]
    elif "modulenotfounderror" in texto or "importerror" in texto:
        pasos = [
            "Falta una dependencia o pytest no se ejecuta desde la "
            "raíz del proyecto.",
            "Reinstalar dependencias: pip install -r requirements.txt",
            "Comprobar que pytest se lanza desde el directorio que "
            "contiene agente_profesor/, profesor_main.py y config.yaml.",
            "Si el test importa de `contrato/`, asegurarse de que la "
            "rama `evaluacion-profesor` está fusionada en tu árbol.",
        ]
    elif (
        "registro rest" in texto
        and ("no accesible" in texto or "no responde" in texto)
    ):
        pasos = [
            "El test necesita el registro REST de agentes y el del "
            "perfil activo no respondió, así que se ha omitido.",
            "Perfil 'local' o 'docker': levantar la pila Docker del "
            "repositorio ssmmaa-infraestructura (registro REST en "
            "el puerto declarado por config.yaml).",
            "Perfil 'servidor': comprobar conectividad con la red "
            "del laboratorio o VPN.",
            "Si no se necesita ejecutar integración, esta omisión "
            "es esperada: usar pytest -m \"not integration\".",
        ]
    elif (
        "centralita" in texto
        and ("no alcanzable" in texto or "no responde" in texto)
    ):
        pasos = [
            "El test esperaba alcanzar la Centralita pública A2A de "
            "un grupo y no la encontró.",
            "Verificar que el grupo está registrado en el registro "
            "REST con url_a2a apuntando a un servidor HTTP en marcha.",
            "Comprobar manualmente: "
            "curl -s http://<ip>:<puerto>/.well-known/agent.json",
        ]
    elif (
        "task" in texto
        and ("failed" in texto or "rejected" in texto)
    ):
        pasos = [
            "Una Task A2A terminó en estado 'failed' o 'rejected' "
            "cuando se esperaba 'completed'.",
            "Revisar el log del agente que procesó la Task para ver "
            "el motivo (clasificación errónea, esquema inválido, etc.).",
            "Relanzar el test aislado con traza completa: "
            "pytest --tb=long <ruta>::<Clase>::<test>",
        ]
    elif "connection refused" in texto or "connectionrefusederror" in texto:
        pasos = [
            "No se pudo conectar con un servicio HTTP (registro REST, "
            "Centralita o panel del supervisor).",
            "Verificar el perfil activo en config_profesor.yaml "
            "(registro.perfil_activo) y la disponibilidad real del "
            "servicio en la URL declarada por ese perfil.",
        ]
    elif "timeout" in texto or "timed out" in texto:
        pasos = [
            "Una operación superó el tiempo de espera configurado.",
            "Si es un test de integración, el servidor A2A puede "
            "estar lento o saturado: reintentar la prueba aislada.",
            "Relanzar con traza completa para ver dónde se bloquea: "
            "pytest --tb=long <ruta>::<Clase>::<test>",
        ]
    elif estado == "ERROR":
        pasos = [
            "El fallo se produjo en la fase de preparación "
            "(accesorio), no en el cuerpo del test.",
            "Revisar el accesorio implicado y los ficheros que "
            "carga (config.yaml, config_profesor.yaml, ficheros "
            "del catálogo).",
            "Relanzar el bloque aislado con traza completa: "
            "pytest --tb=long <ruta_del_fichero>",
        ]
    elif estado == "SKIP":
        pasos = _pasos_recuperacion_omitido(motivo)
    else:
        pasos = [
            "Relanzar este test aislado con traza completa para ver "
            "el punto exacto del fallo: "
            "pytest --tb=long <ruta>::<Clase>::<test>",
            "Comprobar que la configuración de config_profesor.yaml "
            "es coherente con el entorno (perfil activo del registro "
            "REST).",
        ]

    return pasos


def _pasos_recuperacion_omitido(motivo: str) -> list:
    """Devuelve los pasos sugeridos para reactivar una prueba que se
    ha omitido por una precondición no cumplida.

    La función se invoca tanto desde ``_pasos_recuperacion`` (para
    omitidos individuales) como desde el bloque «Detalle de pruebas
    omitidas» del resumen final, que agrupa por motivo. Los textos
    son acciones concretas que dependen del motivo concreto del
    ``skipif``: registro REST no accesible, configuración inválida,
    clave del modo examen ausente, etc.
    """
    texto = (motivo or "").lower()
    pasos: list = []

    if "no se pudo cargar la configuración" in texto:
        pasos = [
            "El YAML de configuración no se ha podido cargar: "
            "revisar 'registro.perfil_activo' en "
            "agente_profesor/config_profesor.yaml.",
            "El perfil activo debe coincidir exactamente con uno de "
            "los nombres definidos en 'registro.perfiles' "
            "(típicamente 'local', 'docker' o 'servidor'); cualquier "
            "otro valor aborta la carga.",
            "Tras corregir el fichero, volver a lanzar la batería de "
            "tests; no es necesario reiniciar nada.",
        ]
    elif (
        "registro rest" in texto
        and ("no accesible" in texto or "no disponible" in texto)
    ):
        pasos = [
            "Las pruebas necesitan el registro REST en marcha y el "
            "del perfil activo no respondió.",
            "Perfil 'local' o 'docker': arrancar la pila Docker del "
            "repositorio ssmmaa-infraestructura.",
            "Perfil 'servidor': comprobar conectividad con la red "
            "del laboratorio o VPN.",
        ]
    elif "supervisor_clave_examen" in texto:
        pasos = [
            "Las pruebas del modo examen exigen la clave del profesor "
            "en la variable de entorno SUPERVISOR_CLAVE_EXAMEN.",
            "Para ejecutar las pruebas del catálogo privado: "
            "export SUPERVISOR_CLAVE_EXAMEN='clave_fuerte' antes de "
            "lanzar pytest.",
            "Los alumnos no tienen acceso al catálogo privado; estas "
            "pruebas se omiten en su entorno y es comportamiento "
            "esperado.",
        ]
    elif "contrato" in texto and (
        "no integrado" in texto or "no fusionado" in texto
        or "modulenotfounderror" in texto
    ):
        pasos = [
            "Los tests requieren el paquete `contrato/` (rama "
            "`evaluacion-profesor`) y no está integrado en tu árbol.",
            "Fusionar la rama evaluacion-profesor: "
            "git merge evaluacion-profesor",
            "Verificar el import: python -c "
            "'from contrato.alerta_emergencia import AlertaEmergencia; "
            "print(\"OK\")'",
        ]
    else:
        pasos = [
            "Precondición declarada explícitamente con "
            "pytest.mark.skipif; el motivo (línea anterior) indica "
            "cuál es.",
            "Revisar la sección correspondiente del tests/README.md "
            "para reactivar las pruebas (integración, modo examen, "
            "etc.).",
        ]
    return pasos


# ═══════════════════════════════════════════════════════════════════
#  Tabla resumen final — hook terminal_summary
# ═══════════════════════════════════════════════════════════════════

_ANCHO_BLOQUE = 26
_ANCHO_NUMERO = 11
_LIMITE_MOTIVO = 200


def _clasificar(estado: str) -> str:
    """Clasifica un estado en su columna de la tabla resumen."""
    if estado in _ESTADOS_CORRECTOS:
        columna = "correctos"
    elif estado in _ESTADOS_INCIDENCIA:
        columna = "incidencias"
    else:
        columna = "omitidos"
    return columna


def _fila_tabla(
    bloque: str, correctos: int, incidencias: int,
    omitidos: int, total: int,
) -> str:
    """Compone una fila de la tabla resumen con el formato de columnas fijo."""
    fila = (
        f"│ {bloque:<{_ANCHO_BLOQUE}} "
        f"│ {correctos:>{_ANCHO_NUMERO}} "
        f"│ {incidencias:>{_ANCHO_NUMERO}} "
        f"│ {omitidos:>{_ANCHO_NUMERO}} "
        f"│ {total:>{_ANCHO_NUMERO}} │"
    )
    return fila


def pytest_terminal_summary(terminalreporter, exitstatus) -> None:
    """Imprime la tabla resumen por bloques al final de la sesión.

    La tabla muestra una fila por **bloque** (fichero de test) con
    cuatro columnas numéricas: tests correctos, tests con incidencia
    (fallos, errores de accesorio y pruebas que no se ejecutaron),
    tests omitidos y total del bloque. Una fila final agrega los
    totales de toda la serie.

    Si algún bloque tiene incidencias, debajo de la tabla se imprime
    un detalle por test problemático con su motivo y una lista de
    pasos concretos para corregirlo.
    """
    # En una recolección en seco ('pytest --collect-only') no se
    # ejecuta ningún test: todos quedarían en estado PEND y la tabla
    # daría una imagen engañosa. En ese caso no se imprime el resumen.
    if terminalreporter.config.getoption("collectonly", default=False):
        return

    resultados = _ESTADO_SESION.resultados

    terminalreporter.write_sep(
        "=", "Tabla resumen de la serie de validación del supervisor",
    )

    if not resultados:
        terminalreporter.write_line(
            "No hay resultados que mostrar: la sesión terminó antes "
            "de seleccionar tests, o el filtro aplicado (-m, -k, "
            "rutas) dejó la serie vacía.",
        )
        return

    # Agrupar por bloque, preservando el orden de primera aparición.
    bloques_ordenados: list = []
    conteo_por_bloque: dict = {}
    for resultado in resultados:
        if resultado.grupo not in conteo_por_bloque:
            bloques_ordenados.append(resultado.grupo)
            conteo_por_bloque[resultado.grupo] = {
                "correctos": 0, "incidencias": 0, "omitidos": 0,
            }
        conteo_por_bloque[resultado.grupo][_clasificar(resultado.estado)] += 1

    # Bordes de la tabla, ajustados a los anchos de columna fijos.
    ancho_num = _ANCHO_NUMERO + 2
    borde_sup = (
        "┌" + "─" * (_ANCHO_BLOQUE + 2)
        + ("┬" + "─" * ancho_num) * 4 + "┐"
    )
    borde_med = (
        "├" + "─" * (_ANCHO_BLOQUE + 2)
        + ("┼" + "─" * ancho_num) * 4 + "┤"
    )
    borde_inf = (
        "└" + "─" * (_ANCHO_BLOQUE + 2)
        + ("┴" + "─" * ancho_num) * 4 + "┘"
    )

    terminalreporter.write_line(borde_sup)
    terminalreporter.write_line(
        f"│ {'Bloque de tests':<{_ANCHO_BLOQUE}} "
        f"│ {'Correctos':>{_ANCHO_NUMERO}} "
        f"│ {'Incidencia':>{_ANCHO_NUMERO}} "
        f"│ {'Omitidos':>{_ANCHO_NUMERO}} "
        f"│ {'Total':>{_ANCHO_NUMERO}} │",
    )
    terminalreporter.write_line(borde_med)

    total_correctos = 0
    total_incidencias = 0
    total_omitidos = 0
    for bloque in bloques_ordenados:
        conteo = conteo_por_bloque[bloque]
        correctos = conteo["correctos"]
        incidencias = conteo["incidencias"]
        omitidos = conteo["omitidos"]
        total_bloque = correctos + incidencias + omitidos
        total_correctos += correctos
        total_incidencias += incidencias
        total_omitidos += omitidos
        nombre_bloque = bloque
        if len(nombre_bloque) > _ANCHO_BLOQUE:
            nombre_bloque = nombre_bloque[: _ANCHO_BLOQUE - 1] + "…"
        terminalreporter.write_line(
            _fila_tabla(
                nombre_bloque, correctos, incidencias, omitidos,
                total_bloque,
            ),
        )

    terminalreporter.write_line(borde_med)
    total_general = total_correctos + total_incidencias + total_omitidos
    terminalreporter.write_line(
        _fila_tabla(
            "TOTAL", total_correctos, total_incidencias,
            total_omitidos, total_general,
        ),
    )
    terminalreporter.write_line(borde_inf)

    # Veredicto de una línea: la serie es satisfactoria si no hay
    # ningún test con incidencia (los omitidos son precondiciones no
    # cumplidas, no fallos del supervisor).
    if total_incidencias == 0:
        terminalreporter.write_line(
            f"Veredicto: OK — {total_correctos} test(s) correctos, "
            f"{total_omitidos} omitido(s), 0 incidencias.",
        )
    else:
        terminalreporter.write_line(
            f"Veredicto: REVISAR — {total_incidencias} test(s) con "
            f"incidencia sobre {total_general}. Ver el detalle más "
            "abajo.",
        )

    # Detalle de incidencias con pasos de corrección.
    incidencias = [
        r for r in resultados if r.estado in _ESTADOS_INCIDENCIA
    ]
    if incidencias:
        terminalreporter.write_sep(
            "-", "Detalle de incidencias y cómo corregirlas",
        )
        for resultado in incidencias:
            mensaje = resultado.motivo or "(sin motivo registrado)"
            if len(mensaje) > _LIMITE_MOTIVO:
                mensaje = mensaje[: _LIMITE_MOTIVO - 3] + "..."
            terminalreporter.write_line(
                f"[{resultado.estado}] {resultado.nombre}\n"
                f"        → {mensaje}",
            )
            for paso in _pasos_recuperacion(
                resultado.estado, resultado.motivo,
            ):
                terminalreporter.write_line(f"          • {paso}")

    # Detalle de omisiones agrupado por motivo. Cuando un módulo
    # entero se omite con un mismo ``skipif`` (caso típico de las
    # baterías 'integration' cuando el registro REST no está activo),
    # todos los tests del módulo comparten motivo: mostrarlo una sola
    # vez con el listado de tests afectados es mucho más legible que
    # repetirlo línea a línea.
    omitidos = [
        r for r in resultados if r.estado in _ESTADOS_OMITIDO
    ]
    if omitidos:
        terminalreporter.write_sep(
            "-", "Detalle de pruebas omitidas y cómo activarlas",
        )
        agrupadas: dict[str, list] = {}
        orden: list = []
        for resultado in omitidos:
            clave = resultado.motivo or "(sin motivo registrado)"
            if clave not in agrupadas:
                agrupadas[clave] = []
                orden.append(clave)
            agrupadas[clave].append(resultado)

        for clave in orden:
            mensaje = clave
            if len(mensaje) > _LIMITE_MOTIVO:
                mensaje = mensaje[: _LIMITE_MOTIVO - 3] + "..."
            grupo = agrupadas[clave]
            terminalreporter.write_line(
                f"[SKIP] Motivo: {mensaje}",
            )
            terminalreporter.write_line(
                f"        Afecta a {len(grupo)} prueba(s):",
            )
            for resultado in grupo:
                terminalreporter.write_line(
                    f"          - {resultado.nombre}",
                )
            for paso in _pasos_recuperacion_omitido(clave):
                terminalreporter.write_line(f"          • {paso}")
