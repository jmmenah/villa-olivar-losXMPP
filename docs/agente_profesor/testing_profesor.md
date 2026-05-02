# Pruebas del agente supervisor del profesor

**Asignatura:** Sistemas Multiagente — Universidad de Jaén

**Paquete probado:** `agente_profesor/`

**Conjunto de pruebas (*test suite*):** `tests/agente_profesor/`

---

## 1. Resumen

El conjunto de pruebas cubre **142 pruebas** organizadas en 9
ficheros que se ejecutan **sin SPADE, sin servidor XMPP y sin red**.
Cada fichero verifica un componente del agente y se puede ejecutar
de forma aislada para acotar el alcance al depurar un fallo.

![Estructura del directorio tests/agente_profesor/](imagenes/estructura_tests_unitarios.svg)

*Fuente: [`imagenes/estructura_tests_unitarios.svg`](imagenes/estructura_tests_unitarios.svg).*

> Las pruebas del **agente real de los grupos** (Nivel 2 —
> Centralita y especialistas) viven aparte. Aquí solo se prueba el
> **supervisor del profesor**.

---

## 2. Tipos de prueba

El conjunto combina tres patrones, todos ya validados en el
supervisor gemelo del proyecto TicTacToe:

| Patrón | Cuándo se aplica | Mecanismo |
|--------|------------------|-----------|
| **Funciones puras** | Lógica sin efectos colaterales (`Seguimiento.transicionar`, `_resumen_metricas`, `construir_id_emergencia`, generadores CSV…) | Llamada directa, aserciones sobre el resultado |
| **Comportamientos simulados** | `InyectorIncidentesBehaviour`, `ReceptorRespuestasBehaviour`, `VigilanteTimeoutsBehaviour`, `SondeoEstadoBehaviour` | `behaviour.agent = AgenteSupervisorSimulado()`; `send`/`receive` sustituidos por simuladores asíncronos (`AsyncMock`) |
| **Cliente HTTP de aiohttp** | Puntos de acceso (*endpoints*) del panel (`/api/state`, `/api/seguimientos`, `/api/csv/...`, `/api/inyectar`, `/api/escenarios`, etc.) | Accesorio (*fixture*) `aiohttp_client` (de `pytest-aiohttp`) sobre una `web.Application` con las rutas registradas |

---

## 3. `conftest.py` — simuladores y accesorios

### 3.1 `AgenteSupervisorSimulado`

Sustituye al `SupervisorEmergencias` real. Replica la interfaz
pública que consumen los comportamientos y los manejadores
(*handlers*) (`seguimientos`, `log_eventos`, `grupos`, `timeouts`,
`consultas_en_curso`, `estados_agentes`, `almacen`, `modo`,
`config_supervisor`, `registrar_seguimiento`, `registrar_evento`).

Cada llamada a `registrar_seguimiento` y `registrar_evento` se
acumula en `llamadas_seguimientos` / `llamadas_eventos` para que las
pruebas puedan inspeccionarlas con aserciones expresivas.

### 3.2 Accesorios principales (*fixtures*)

| Accesorio            | Devuelve                                       |
|----------------------|------------------------------------------------|
| `agente_simulado`    | `AgenteSupervisorSimulado` con dos grupos y los plazos del contrato |
| `db_temporal`        | Ruta a un fichero SQLite temporal único por prueba |
| `almacen_temporal`   | `AlmacenSupervisor` abierto sobre `db_temporal`, cerrado al finalizar |
| `cliente_panel`      | Cliente aiohttp con las rutas registradas y un agente simulado en modo activo (datos cargados) |
| `cliente_consulta`   | Cliente aiohttp con almacén SQLite y una ejecución pasada (modo consulta) |

### 3.3 `MensajeSimulado`

Sustituto mínimo de `spade.message.Message` que cumple la interfaz
`get_metadata` / `set_metadata` y expone `body`. Se usa en las
pruebas del receptor para construir mensajes con la performativa y
el identificador de conversación deseados sin arrastrar SPADE.

---

## 4. Detalle por fichero

### 4.1 `test_seguimientos.py` (32 pruebas)

| Clase                          | Verifica |
|--------------------------------|----------|
| `TestEstadoInicial`            | El seguimiento arranca en `PREPARADO`, sin eventos ni marcas temporales |
| `TestTransicionesValidas`      | Cada transición de la columna vertebral del autómata (`PREPARADO → ENVIADO → ACEPTADO → RESUELTO`) y los eventos de la línea temporal asociados |
| `TestTransicionesAError`       | Cada estado transitorio puede ir a `TIMEOUT`, `RECHAZADO` o `FALLIDO` (parametrizado con `pytest.mark.parametrize`) |
| `TestTransicionesInvalidas`    | El autómata rechaza saltos no contemplados y los estados terminales no admiten más transiciones |
| `TestLatencias`                | Cálculo de `latencia_agree_ms` y `latencia_informe_ms` (incluyendo el caso `None`) |
| `TestConjuntosEstados`         | `ESTADOS_TERMINALES` y `ESTADOS_OK` son coherentes con el grafo |
| `TestSerializacion`            | `Seguimiento.a_dict()` produce el esquema documentado en `caracteristicas_para_tests_grupo.md §7.6` |

### 4.2 `test_escenarios.py` (17 pruebas)

| Clase                          | Verifica |
|--------------------------------|----------|
| `TestUUIDsDeterministas`       | La misma clave produce el mismo `id_emergencia` (UUID v5 con espacio de nombres fijo) |
| `TestCatalogo`                 | El catálogo cargado del YAML cumple las invariantes (no vacío, claves únicas, `snake_case`, orden estable, 5 campos) |
| `TestSeguimientosDemo`         | `construir_seguimientos_demo()` es reproducible, devuelve 6 seguimientos en 2 grupos, con casos correctos y de error mezclados, informes para los `RESUELTO` y mensaje de error para los demás |
| `TestGruposDemo`               | `grupos_demo()` devuelve los dos grupos del modo demostración con JID bien formados |

### 4.3 `test_almacen_supervisor.py` (21 pruebas)

| Clase                          | Verifica |
|--------------------------------|----------|
| `TestInicializacion`           | El constructor crea el fichero (y los directorios padres si faltan); la base de datos recién creada está vacía |
| `TestCrearEjecucion`           | Devuelve un identificador positivo e incremental; persiste los grupos asociados a la ejecución |
| `TestGuardarSeguimiento`       | El seguimiento se recupera con los mismos datos; actualizar no genera duplicados; los seguimientos de distintas ejecuciones quedan aislados |
| `TestLogEventos`               | El registro cronológico (*log*) se persiste y se devuelve en orden cronológico inverso |
| `TestFinalizarEjecucion`       | `finalizar_ejecucion` rellena el campo `fin`; finalizar sin ejecución activa no lanza excepciones |
| `TestListarEjecuciones`        | Las ejecuciones se ordenan por identificador descendente y la `etiqueta` legible incluye identificador, modo y descripción |
| `TestSembradoDemo`             | `sembrar_demo_si_vacio` siembra exactamente una vez (es idempotente) |

### 4.4 `test_inyector.py` (11 pruebas)

| Clase                       | Verifica |
|-----------------------------|----------|
| `TestInyeccionManual`       | El mensaje sale al JID de la Centralita correcto, con las metadatas FIPA-ACL del contrato (`performative=request`, `protocol=fipa-request`, `ontology=emergencias-villaolivar`, `language=json-pydantic`), `conversation_id` igual al `id_emergencia`, cuerpo JSON válido, seguimiento en `ENVIADO` y un evento `request` registrado |
| `TestValidacionesError`     | Grupo o escenario desconocido devuelve `None` y no envía mensaje |
| `TestModoAutomatico`        | En modo manual `run()` no inyecta; en modo automático recorre los grupos en rotación cíclica (*round-robin*); sin grupos `run()` no inyecta |

### 4.5 `test_receptor.py` (11 pruebas)

| Clase                          | Verifica |
|--------------------------------|----------|
| `TestAgree`                    | `agree` lleva de `ENVIADO` a `ACEPTADO` |
| `TestInformValido`             | `inform` con `InformeResolucion` válido y coherente lleva a `RESUELTO` y guarda el informe |
| `TestInformInvalido`           | JSON no interpretable o `InformeResolucion` incoherente con la solicitud lleva a `FALLIDO` |
| `TestRechazo`                  | `refuse` y `not-understood` llevan a `RECHAZADO` (parametrizado) |
| `TestMensajesIgnorados`        | Sin mensaje, identificador de conversación desconocido o performativa inesperada no rompen el bucle (solo registran un aviso) |

### 4.6 `test_vigilante.py` (6 pruebas)

| Clase                          | Verifica |
|--------------------------------|----------|
| `TestTimeoutAgree`             | Un envío con plazo vencido pasa a `TIMEOUT`; dentro de plazo permanece `ENVIADO` |
| `TestTimeoutInforme`           | Un `ACEPTADO` con plazo vencido pasa a `TIMEOUT`; dentro de plazo permanece `ACEPTADO` |
| `TestEstadoTerminal`           | El vigilante no modifica seguimientos en estado terminal y no falla con un diccionario vacío |

### 4.7 `test_sondeo.py` (6 pruebas)

| Clase                          | Verifica |
|--------------------------------|----------|
| `TestDisparoPeriodico`         | Cada activación emite (grupos × roles) mensajes; el JID de destino sigue la convención `<rol>_<id_grupo>@<dominio>`; cada consulta queda registrada en `consultas_en_curso` |
| `TestProcesarEstado`           | Un `EstadoAgente` válido queda asentado en `estados_agentes`; un identificador de conversación no abierto devuelve `False`; un cuerpo no válido se consume pero no se almacena |

### 4.8 `test_handlers.py` (32 pruebas)

Cubre tanto las funciones puras (`_resumen_metricas`,
`_percentiles`, generadores CSV) como las rutas HTTP completas con
cliente aiohttp:

| Clase                          | Punto de acceso (*endpoint*) o unidad                  |
|--------------------------------|--------------------------------------------------------|
| `TestResumenMetricas`          | `_resumen_metricas` (función pura)                     |
| `TestPercentiles`              | `_percentiles` (función pura)                          |
| `TestGeneradoresCSV`           | `_csv_seguimientos`, `_csv_resumen`, `_csv_log`        |
| `TestHandlerIndex`             | `GET /supervisor`                                      |
| `TestHandlerState`             | `GET /supervisor/api/state` (esquema estable)          |
| `TestHandlerSeguimientos`      | `GET /supervisor/api/seguimientos[/{id}]` (incluye 404)|
| `TestHandlerResumen`           | `GET /supervisor/api/resumen`                          |
| `TestHandlerCSV`               | `GET /supervisor/api/csv/{tipo}` (incluye 400)         |
| `TestHandlerEjecuciones`       | `GET /supervisor/api/ejecuciones[/{id}]` (incluye 404) |
| `TestHandlerEscenarios`        | `GET /supervisor/api/escenarios` (catálogo del panel)  |
| `TestHandlerInyectar`          | `POST /supervisor/api/inyectar` (400 sin grupo, 409 en consulta) |
| `TestAlmacenLectura`           | Gestor de contexto `_almacen_lectura` (almacén vivo, transitorio tras cierre, sin ruta) |
| `TestMiddlewareAuth`           | Autenticación HTTP Basic — 401 sin credenciales, 200 con credenciales válidas |

### 4.9 `test_agente_supervisor.py` (9 pruebas)

| Clase                          | Verifica |
|--------------------------------|----------|
| `TestRegistrarSeguimiento`     | Inserta/actualiza el diccionario y persiste en SQLite si el almacén está disponible |
| `TestRegistrarEvento`          | Inserta el evento al principio (orden cronológico inverso), incluye marca `HH:MM:SS`, persiste en SQLite |
| `TestInyectarManualmente`      | Modo `consulta` o sin inyector → `None`; modo `activo` con inyector → delega correctamente |

Las pruebas de este fichero crean el agente con `object.__new__` y
le inyectan los atributos necesarios (sin pasar por SPADE).

---

## 5. Cómo ejecutar el conjunto de pruebas

Desde la raíz del proyecto, con el entorno virtual activado:

```bash
# Todo el conjunto
pytest tests/agente_profesor/ -v

# Un único fichero
pytest tests/agente_profesor/test_seguimientos.py -v

# Una clase concreta
pytest tests/agente_profesor/test_inyector.py::TestInyeccionManual -v

# Una única prueba
pytest tests/agente_profesor/test_seguimientos.py::TestLatencias::test_latencia_agree_se_calcula_correctamente -v
```

El fichero `pytest.ini` de la raíz fija `asyncio_mode = auto` para
que las pruebas asíncronas no necesiten decorarse una por una con
`@pytest.mark.asyncio` (aunque varias lo siguen haciendo
explícitamente para que el lector vea la categoría).

---

## 6. Dependencias

El paquete `pytest-aiohttp` es necesario para las pruebas HTTP del
panel. Está añadido a `requirements.txt`:

```
pytest
pytest-asyncio
pytest-timeout
pytest-aiohttp
```

No se necesita servidor XMPP, ni Prosody, ni red. El conjunto
completo tarda **menos de 0,5 s** en ejecutarse.

---

## 7. Resultado esperado

```
$ pytest tests/agente_profesor/ -q
............................................................
............................................................
......................
142 passed in 0.36s
```

Si alguna prueba falla, la salida de `pytest` apunta directamente a
la aserción y al contexto. El patrón es siempre el mismo:
**corrige el código del agente o del comportamiento**, no la
prueba (las pruebas son el contrato observable).
