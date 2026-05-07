# Pruebas del agente supervisor del profesor

**Asignatura:** Sistemas Multiagente — Universidad de Jaén

**Paquete probado:** `agente_profesor/`

**Conjunto de pruebas:** `tests/agente_profesor/`

---

## 1. Resumen

El conjunto de pruebas cubre **184 pruebas** organizadas en 11
ficheros que se ejecutan **sin SPADE, sin servidor XMPP y sin red**.
Cada fichero verifica un componente del agente y se puede ejecutar
de forma aislada para acotar el alcance al depurar un fallo.

Este documento sirve como guía pedagógica: para cada fichero se
enumeran las clases de prueba y, dentro de cada clase, se describe
qué escenario verifica cada función de prueba y por qué importa.
Los estudiantes pueden usarlo como mapa para entender qué
contratos de comportamiento debe respetar el código.

> Las pruebas del **agente real de los grupos** (Nivel 2 —
> Centralita y especialistas) viven aparte. Aquí solo se prueba el
> **supervisor del profesor**.

---

## 2. Tipos de prueba

El conjunto combina tres patrones, todos ya validados en el
supervisor gemelo del proyecto TicTacToe:

| Patrón | Cuándo se aplica | Mecanismo |
|--------|------------------|-----------|
| **Funciones puras** | Lógica sin efectos colaterales (`Seguimiento.transicionar`, `_resumen_metricas`, `construir_id_emergencia`, generadores CSV, `_ahora_aware`...) | Llamada directa, aserciones sobre el resultado |
| **Comportamientos simulados** | `InyectorIncidentesBehaviour`, `ReceptorRespuestasBehaviour`, `VigilanteTimeoutsBehaviour`, `SondeoEstadoBehaviour` | `behaviour.agent = AgenteSupervisorSimulado()`; `send`/`receive` sustituidos por simuladores asíncronos (`AsyncMock`) |
| **Cliente HTTP de aiohttp** | Puntos de acceso del panel (`/api/state`, `/api/seguimientos`, `/api/csv/...`, `/api/inyectar`, `/api/escenarios`, etc.) | Accesorio (*fixture*) `aiohttp_client` (de `pytest-aiohttp`) sobre una `web.Application` con las rutas registradas |

---

## 3. `conftest.py` — simuladores y accesorios

### 3.1 `AgenteSupervisorSimulado`

Sustituye al `SupervisorEmergencias` real. Replica la interfaz
pública que consumen los comportamientos y los manejadores
(`seguimientos`, `log_eventos`, `grupos`, `timeouts`,
`consultas_en_curso`, `estados_agentes`, `almacen`, `modo`,
`config_supervisor`, `registrar_seguimiento`, `registrar_evento`).

Cada llamada a `registrar_seguimiento` y `registrar_evento` se
acumula en `llamadas_seguimientos` / `llamadas_eventos` para que
las pruebas puedan inspeccionarlas con aserciones expresivas.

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

Distribución actual de pruebas por fichero (total: **184**):

| Fichero | Pruebas |
|---------|---------|
| `test_seguimientos.py` | 32 |
| `test_handlers.py` | 49 |
| `test_almacen_supervisor.py` | 20 |
| `test_escenarios.py` | 17 |
| `test_inyector.py` | 13 |
| `test_integracion_estados_agentes.py` | 12 |
| `test_agente_supervisor.py` | 11 |
| `test_sondeo.py` | 10 |
| `test_receptor.py` | 9 |
| `test_vigilante.py` | 6 |
| `test_agente_consulta.py` | 5 |

A continuación se describen las clases de cada fichero. Para cada
clase se enumeran las funciones de prueba que contiene y el
escenario que verifica cada una.

### 4.1 `test_seguimientos.py` (32 pruebas)

Verifica el autómata del seguimiento (`agente_profesor/seguimientos.py`):
estados, transiciones, latencias y serialización.

**`TestEstadoInicial`** — un seguimiento recién creado parte de un
estado conocido y sin historia.

- `test_estado_inicial_es_preparado`: el estado tras el constructor
  es `PREPARADO`.
- `test_eventos_iniciales_estan_vacios`: la línea de tiempo arranca
  vacía.
- `test_instantes_arranque_son_none`: las marcas de envío,
  aceptación e informe son `None` hasta que ocurra cada paso.
- `test_no_es_terminal_al_inicio`: `PREPARADO` no es estado
  terminal del autómata.

**`TestTransicionesValidas`** — la columna vertebral del autómata
funciona como contrato.

- `test_preparado_a_enviado`: `registrar_envio` lleva a `ENVIADO`.
- `test_enviado_a_aceptado`: `registrar_agree` lleva a `ACEPTADO`.
- `test_aceptado_a_resuelto`: `registrar_informe` con un cuerpo
  válido lleva a `RESUELTO`.
- `test_secuencia_completa_genera_eventos_timeline`: la secuencia
  completa deja eventos `request`, `agree` e `inform` en la línea
  de tiempo, en ese orden.

**`TestTransicionesAError`** — cualquier estado intermedio puede
abortar a un terminal de error (parametrizado con `pytest.mark.parametrize`).

- `test_desde_preparado_a_error`: desde `PREPARADO` se puede ir a
  `TIMEOUT`, `RECHAZADO` o `FALLIDO`.
- `test_desde_enviado_a_error`: ídem desde `ENVIADO`.
- `test_desde_aceptado_a_error`: ídem desde `ACEPTADO`.

**`TestTransicionesInvalidas`** — el autómata rechaza saltos no
contemplados.

- `test_estado_terminal_no_admite_transicion`: un seguimiento
  `RESUELTO` no puede volver a transicionar.
- `test_no_se_puede_saltar_de_preparado_a_resuelto`: saltarse
  pasos lanza excepción (no se permite cortar la cadena causal).
- `test_no_se_puede_saltar_de_preparado_a_aceptado`: análogo.
- `test_no_se_puede_saltar_de_enviado_a_resuelto`: análogo.

**`TestLatencias`** — cálculo de latencias de aceptación y de
informe, incluyendo el caso "aún no ha llegado".

- `test_latencia_agree_es_none_sin_agree`: sin marca de aceptación
  no hay latencia que calcular.
- `test_latencia_agree_se_calcula_correctamente`: con marcas de
  envío y aceptación, la latencia es la diferencia en milisegundos.
- `test_latencia_informe_es_none_sin_informe`: análogo para el
  informe.
- `test_latencia_informe_se_calcula_desde_agree`: la latencia del
  informe se mide desde la aceptación, no desde el envío.

**`TestConjuntosEstados`** — los conjuntos `ESTADOS_TERMINALES` y
`ESTADOS_OK` son coherentes con el grafo del autómata.

- `test_terminales_incluyen_los_cuatro_finales`: `RESUELTO`,
  `TIMEOUT`, `RECHAZADO` y `FALLIDO`.
- `test_estados_ok_solo_contiene_resuelto`: el único final exitoso
  es `RESUELTO`.
- `test_es_terminal_marca_correctamente_los_estados_finales`:
  helper `es_terminal` consistente con `ESTADOS_TERMINALES`.

**`TestSerializacion`** — `Seguimiento.a_dict()` produce el esquema
documentado en `caracteristicas_para_tests_grupo.md §7.6`.

- `test_a_dict_contiene_campos_obligatorios`: todos los campos del
  contrato están presentes.
- `test_estado_se_serializa_como_string`: el estado se exporta
  como cadena, no como objeto enum.
- `test_eventos_se_serializan_como_lista`: la línea de tiempo es
  una lista ordenada.
- `test_a_dict_serializa_instantes_como_iso`: las marcas
  temporales se exportan en formato ISO 8601.

### 4.2 `test_escenarios.py` (17 pruebas)

Catálogo de escenarios y construcción de identificadores
deterministas.

**`TestUUIDsDeterministas`** — el identificador de cada emergencia
se deriva de la clave del catálogo con UUID v5; misma clave →
mismo identificador.

- `test_misma_clave_produce_mismo_uuid`: dos llamadas con la
  misma clave devuelven el mismo identificador.
- `test_claves_distintas_producen_uuids_distintos`: identificadores
  distintos para escenarios distintos.
- `test_uuid_v5_tiene_36_caracteres`: el formato resultante es el
  estándar UUID en cadena.

**`TestCatalogo`** — invariantes que el catálogo cargado del YAML
debe cumplir.

- `test_catalogo_no_esta_vacio`: hay al menos un escenario.
- `test_claves_son_unicas`: ninguna clave se repite.
- `test_claves_estan_en_snake_case`: convención uniforme.
- `test_orden_de_claves_es_estable_entre_llamadas`: el orden no
  depende de iteración de diccionarios; es reproducible.
- `test_definiciones_tienen_5_campos`: cada escenario expone los
  cinco campos esperados (descripción, tipo, prioridad...).

**`TestSeguimientosDemo`** — el constructor `construir_seguimientos_demo`
genera un dataset reproducible para el modo de demostración.

- `test_demo_es_reproducible`: dos invocaciones devuelven el mismo
  resultado.
- `test_demo_genera_seis_seguimientos`: cantidad fija para que el
  panel tenga datos representativos.
- `test_demo_incluye_dos_grupos_distintos`: cubre el escenario
  multi-grupo del modo consulta.
- `test_demo_incluye_estados_terminales_variados`: mezcla casos
  correctos y de error para mostrar la paleta completa del panel.
- `test_seguimientos_resueltos_tienen_informe`: cada `RESUELTO`
  trae su informe asociado.
- `test_seguimientos_ko_tienen_mensaje_de_error`: cada terminal de
  error trae mensaje explicativo.

**`TestGruposDemo`** — los dos grupos del modo demostración tienen
JID y metadatos bien formados.

- `test_grupos_demo_son_dos`: cantidad estable.
- `test_grupos_demo_tienen_jid_centralita`: cada grupo expone el
  JID de su centralita.
- `test_ids_grupos_demo_son_los_constantes`: los identificadores
  coinciden con las constantes del módulo.

### 4.3 `test_almacen_supervisor.py` (20 pruebas)

Persistencia SQLite del supervisor.

**`TestInicializacion`** — el constructor del almacén crea la base
de datos si no existe.

- `test_constructor_crea_fichero_si_no_existe`: el fichero SQLite
  se materializa al instanciar.
- `test_constructor_crea_directorio_padre`: si el directorio
  destino no existe, también se crea.
- `test_listar_ejecuciones_en_db_recien_creada_devuelve_vacio`:
  base recién creada sin ejecuciones.
- `test_hay_ejecuciones_es_falso_en_db_recien_creada`: el helper
  `hay_ejecuciones()` refleja el estado vacío.

**`TestCrearEjecucion`** — alta de una nueva ejecución.

- `test_devuelve_id_positivo`: el identificador es `int > 0`.
- `test_ids_son_incrementales`: ejecuciones sucesivas reciben
  identificadores crecientes.
- `test_grupos_se_persisten`: los grupos asociados a la ejecución
  quedan guardados con ella.

**`TestGuardarSeguimiento`** — persistencia y recuperación de
seguimientos.

- `test_seguimiento_se_recupera_con_los_mismos_datos`: ida y
  vuelta sin pérdida.
- `test_actualizar_seguimiento_no_genera_duplicados`: el segundo
  guardado actualiza la fila existente, no crea otra.
- `test_guardar_sin_ejecucion_activa_no_falla`: defensa ante una
  llamada accidental sin ejecución abierta.
- `test_seguimientos_de_distintas_ejecuciones_se_aislan`: los
  datos de cada ejecución viven en su propio espacio.

**`TestLogEventos`** — registro cronológico.

- `test_evento_se_recupera`: ida y vuelta sin pérdida.
- `test_eventos_se_devuelven_de_mas_reciente_a_mas_antiguo`: orden
  cronológico inverso, como espera el panel.

**`TestFinalizarEjecucion`** — cierre formal de una ejecución.

- `test_finalizar_marca_fin_no_nulo`: tras finalizar, el campo
  `fin` queda con marca temporal.
- `test_finalizar_sin_ejecucion_activa_no_lanza`: la operación es
  segura aunque no haya nada que finalizar.

**`TestListarEjecuciones`** — listado para el selector del panel.

- `test_ejecuciones_se_ordenan_descendentemente`: la más reciente
  primero.
- `test_etiqueta_legible_incluye_id_y_modo`: la cadena que ve el
  profesor incluye identificador, modo y descripción.

**`TestSembradoDemo`** — `sembrar_demo_si_vacio` arranca con datos
solo cuando la base está vacía.

- `test_siembra_si_db_vacia`: primera invocación carga el catálogo
  de demostración.
- `test_no_siembra_dos_veces`: invocaciones siguientes no añaden
  duplicados (la operación es idempotente).
- `test_demo_genera_seis_seguimientos`: la siembra coincide con el
  número esperado de seguimientos del catálogo.

### 4.4 `test_inyector.py` (13 pruebas)

Comportamiento `InyectorIncidentesBehaviour`: inyección manual y
modo automático con rotación cíclica.

**`TestInyeccionManual`** — `inyectar_a_grupo` envía un mensaje
FIPA-ACL bien formado y crea un seguimiento.

- `test_envia_request_al_jid_de_la_centralita`: el destino es la
  centralita del grupo, no otro rol.
- `test_metadatos_fipa_acl_son_los_esperados`: cabeceras
  `performative=request`, `protocol=fipa-request`,
  `ontology=emergencias-villaolivar`, `language=json-pydantic`.
- `test_conversation_id_es_el_id_emergencia`: facilita la
  correlación entre solicitud y respuesta.
- `test_cuerpo_del_request_es_json_valido`: el cuerpo es JSON
  parseable con los campos esperados.
- `test_seguimiento_creado_queda_en_envio`: el autómata avanza a
  `ENVIADO` tras la inyección.
- `test_evento_request_se_registra_en_log`: el log del supervisor
  recoge el evento de inyección.

**`TestValidacionesError`** — entradas no válidas no propagan
excepciones; devuelven `None` y no envían mensaje.

- `test_grupo_desconocido_devuelve_none`: grupo no configurado.
- `test_escenario_desconocido_devuelve_none`: clave de escenario
  fuera del catálogo.

**`TestModoAutomatico`** — comportamiento periódico cuando la
inyección está configurada como automática.

- `test_run_en_modo_manual_no_inyecta`: en manual, `run` no
  dispara nada (la inyección viene del panel).
- `test_round_robin_recorre_los_grupos`: cada activación inyecta a
  un grupo distinto en rotación cíclica.
- `test_run_sin_grupos_no_inyecta`: defensa ante configuración
  vacía.

**`TestIdempotenciaInyeccion`** (hallazgo H5) — una segunda
inyección con el mismo escenario activo no se reenvía al grupo.

- `test_segunda_inyeccion_misma_clave_no_reenvia_al_grupo`: dos
  llamadas seguidas con la misma clave producen un único mensaje
  XMPP y un único seguimiento; el log recoge un aviso "duplicada".
- `test_reinyeccion_tras_estado_terminal_si_se_permite`: si el
  seguimiento previo está cerrado (`RESUELTO`), una segunda
  inyección sí se procesa porque el escenario puede repetirse
  legítimamente.

### 4.5 `test_receptor.py` (9 pruebas)

Comportamiento `ReceptorRespuestasBehaviour`: recibe respuestas y
hace avanzar el autómata.

**`TestAgree`** — la performativa `agree` lleva un seguimiento
`ENVIADO` a `ACEPTADO`.

- `test_agree_transiciona_a_aceptado`: caso nominal.

**`TestInformValido`** — un `inform` con `InformeResolucion`
coherente con la solicitud lleva a `RESUELTO`.

- `test_inform_valido_transiciona_a_resuelto`: caso nominal,
  guarda también el informe.

**`TestInformInvalido`** — un `inform` mal formado o incoherente
lleva a `FALLIDO`.

- `test_json_no_parseable_lleva_a_fallido`: cuerpo no es JSON.
- `test_informe_incoherente_lleva_a_fallido`: el informe no
  encaja con la solicitud (otro identificador, por ejemplo).

**`TestRechazo`** — performativas de rechazo llevan a `RECHAZADO`.

- `test_rechazo_lleva_a_rechazado`: parametrizado para `refuse` y
  `not-understood` (mismo destino).

**`TestMensajesIgnorados`** — el receptor no rompe el bucle ante
mensajes irrelevantes.

- `test_sin_mensaje_no_falla`: si `receive` agota el plazo, no
  hay error.
- `test_conversation_id_desconocido_genera_warn`: mensaje correlable
  con un seguimiento que no existe → solo aviso.
- `test_performativa_extranya_genera_warn`: performativa fuera del
  protocolo → solo aviso.

### 4.6 `test_vigilante.py` (6 pruebas)

Comportamiento `VigilanteTimeoutsBehaviour`: caduca seguimientos
que han superado los plazos del contrato.

**`TestTimeoutAgree`** — vigilancia del plazo de aceptación.

- `test_envio_caducado_va_a_timeout`: un envío con marca de envío
  anterior al plazo `agree_segundos` pasa a `TIMEOUT`.
- `test_envio_dentro_de_plazo_no_caduca`: dentro del plazo,
  permanece `ENVIADO`.

**`TestTimeoutInforme`** — vigilancia del plazo de informe (mucho
más generoso porque los agentes con LLM tardan más).

- `test_aceptado_caducado_va_a_timeout`: un `ACEPTADO` con plazo
  vencido pasa a `TIMEOUT`.
- `test_aceptado_dentro_de_plazo_no_caduca`: dentro del plazo
  permanece `ACEPTADO`.

**`TestEstadoTerminal`** — el vigilante respeta los seguimientos
ya cerrados.

- `test_no_modifica_resueltos`: un `RESUELTO` no se vuelve a
  tocar aunque el plazo esté vencido (ya estaba cerrado a tiempo).
- `test_diccionario_vacio_no_falla`: defensa ante un supervisor
  recién arrancado sin seguimientos.

### 4.7 `test_sondeo.py` (10 pruebas)

Comportamiento `SondeoEstadoBehaviour`: telemetría periódica del
estado de los agentes del grupo.

**`TestDisparoPeriodico`** — cada activación emite un mensaje
`query-ref` por cada combinación (grupo, rol).

- `test_envia_un_mensaje_por_rol_y_grupo`: con dos grupos y cinco
  roles, salen diez mensajes por ciclo.
- `test_jid_destino_sigue_la_convencion`: el destino respeta el
  patrón `<rol>_<id_grupo>@<dominio>`.
- `test_consulta_se_registra_en_consultas_en_curso`: cada consulta
  abierta queda anotada para correlacionar la respuesta.

**`TestProcesarEstado`** — `procesar_estado_agente_recibido`
asienta el estado recibido en `estados_agentes`.

- `test_estado_valido_se_almacena`: respuesta válida → el panel ve
  el estado actualizado.
- `test_conversation_id_no_abierto_devuelve_falso`: respuesta sin
  consulta abierta correspondiente → la función devuelve `False`
  para que el receptor general sepa que no es para él.
- `test_estado_invalido_consume_pero_no_almacena`: respuesta con
  cuerpo inválido se consume (sale de `consultas_en_curso`) pero
  no se almacena como estado.

**`TestNotificacionSSE`** — el sondeo empuja el evento
`estado_agente` al panel para que la pestaña se actualice sin
recargar.

- `test_estado_valido_emite_evento_estado_agente`: el evento sale
  por SSE con los datos del estado.
- `test_estado_invalido_no_emite_evento_estado_agente`: si el
  cuerpo no se pudo interpretar, no se emite evento (no se
  inventan datos).

**`TestPurgaConsultasCaducadas`** (hallazgo H1) — las consultas
sin respuesta no se acumulan en memoria.

- `test_consultas_viejas_se_purgan_en_proximo_run`: con un
  período de 10 segundos y una consulta inyectada con marca de
  envío de hace 40 segundos, el siguiente ciclo la elimina y
  registra un aviso.
- `test_consultas_recientes_no_se_purgan`: una consulta dentro
  del plazo sobrevive al ciclo de limpieza (evita falsos
  positivos).

### 4.8 `test_handlers.py` (49 pruebas)

Funciones puras del módulo `handlers` y rutas HTTP completas con
cliente aiohttp.

**`TestResumenMetricas`** — agregación de métricas de
seguimientos.

- `test_lista_vacia_devuelve_ceros`: defensa ante 0 seguimientos.
- `test_cuenta_ok_y_ko`: separa correctamente `RESUELTO` de los
  terminales de error.
- `test_agrupa_por_grupo`: la métrica `por_grupo` cuenta los
  seguimientos de cada grupo.

**`TestPercentiles`** — cálculo puro de mediana, P95 y máximo.

- `test_lista_vacia`: lista vacía devuelve ceros, no `None`.
- `test_un_unico_valor`: con un solo dato, mediana y máximo
  coinciden con ese valor.
- `test_secuencia_creciente`: para 10..100, la mediana es 60 y el
  máximo es 100.

**`TestGeneradoresCSV`** — los CSV emitidos contienen cabeceras y
filas correctas.

- `test_csv_seguimientos_contiene_cabeceras`: la primera línea
  trae las columnas esperadas.
- `test_csv_resumen_contiene_categorias`: el CSV de resumen
  desglosa por categorías (`totales`, `por_estado`, `por_grupo`).
- `test_csv_log_contiene_cabeceras`: cabecera estándar para el
  CSV del registro.

**`TestHandlerIndex`** — `GET /supervisor` sirve el HTML
principal.

- `test_devuelve_html`: la respuesta empieza por `<!doctype` o
  `<html`.

**`TestHandlerState`** — `GET /supervisor/api/state` expone un
esquema estable.

- `test_contiene_claves_esperadas`: claves `supervisor`, `grupos`,
  `seguimientos`, `resumen`, `log`, `timestamp`.
- `test_seguimientos_se_serializan`: los seguimientos del agente
  llegan al cliente con los identificadores correctos.

**`TestHandlerSeguimientos`** — listado y detalle de seguimientos.

- `test_lista_devuelve_los_dos`: el listado incluye los dos
  seguimientos del fixture.
- `test_detalle_existente_devuelve_seguimiento`: detalle por
  identificador.
- `test_detalle_inexistente_devuelve_404`: identificador
  desconocido → 404.

**`TestHandlerResumen`** — `GET /supervisor/api/resumen` devuelve
las métricas agregadas.

- `test_devuelve_metricas`: todas las claves del resumen están
  presentes con tipos coherentes.

**`TestHandlerCSV`** — exportación CSV en vivo.

- `test_csv_seguimientos_se_descarga`: respuesta 200 con tipo
  `text/csv` y cabeceras esperadas.
- `test_csv_resumen_se_descarga`: análogo para el CSV de resumen.
- `test_csv_log_se_descarga`: análogo para el CSV de registro.
- `test_tipo_invalido_devuelve_400`: `tipo` desconocido → 400.

**`TestLimitesPanelConfigurables`** (hallazgo H14) — los topes del
panel se leen del agente con valor de respaldo. *Ver el docstring
de la clase para el detalle de cada escenario.*

- `test_devuelve_valor_del_agente_cuando_lo_expone`.
- `test_cae_al_defecto_si_el_agente_no_lo_expone`.
- `test_recorta_log_segun_el_limite_del_agente`.

**`TestMarcasTemporalesConZona`** (hallazgo H16) — las marcas ISO
del panel llevan información de zona horaria.

- `test_ahora_aware_devuelve_datetime_con_tz`: el helper auxiliar
  produce un `datetime` con zona asociada.
- `test_actualizado_en_lleva_offset_de_zona`: el campo
  `_actualizado_en` del estado termina con un sufijo de zona
  reconocible (`+HH:MM`, `-HH:MM` o `Z`).

**`TestBomUtf8EnCsv`** (hallazgo H13) — el CSV exportado empieza
con la marca de orden de bytes UTF-8 para que Excel respete
acentos y eñes.

- `test_respuesta_csv_antepone_bom_si_falta`: la función auxiliar
  añade la marca al principio.
- `test_respuesta_csv_no_duplica_bom`: si la cadena ya la lleva,
  no se duplica.
- `test_csv_descargado_empieza_por_bom`: prueba de extremo a
  extremo: los bytes crudos del cuerpo HTTP empiezan por
  `EF BB BF`.

**`TestHandlerEjecuciones`** — puntos de acceso del histórico (modo
consulta sobre la base SQLite).

- `test_listado_devuelve_la_ejecucion`: la ejecución de
  demostración aparece en el listado.
- `test_detalle_devuelve_seguimientos`: el detalle de una
  ejecución incluye sus seguimientos.
- `test_detalle_inexistente_devuelve_404`: identificador no
  encontrado → 404.

**`TestHandlerEscenarios`** — `GET /supervisor/api/escenarios`
devuelve el catálogo para los selectores del panel.

- `test_devuelve_lista_no_vacia`: el catálogo trae al menos un
  escenario.
- `test_cada_escenario_tiene_campos_completos`: cada entrada
  expone descripción, tipo y prioridad.

**`TestHandlerInyectar`** (hallazgos H6 y H7) — `POST
/supervisor/api/inyectar` con validación de cuerpo, defensa
anti-CSRF y validación dura de entrada.

- `test_falta_grupo_devuelve_400`: cuerpo sin clave `grupo`.
- `test_modo_consulta_devuelve_409`: el punto de acceso en modo consulta
  rechaza con 409.
- `test_post_sin_cabecera_xhr_devuelve_403`: defensa anti-CSRF
  (H6); falta de `X-Requested-With` → 403.
- `test_finalizar_sin_cabecera_xhr_devuelve_403`: la misma
  defensa aplica al punto de acceso paralelo de finalización.
- `test_grupo_desconocido_devuelve_400_con_mensaje`: validación
  H7 — grupo no configurado → 400.
- `test_clave_escenario_desconocida_devuelve_400`: validación
  H7 — clave fuera del catálogo → 400.

**`TestHandlerIndexCacheado`** (hallazgo H11) — `GET /supervisor`
cachea la plantilla y degrada con elegancia.

- `test_devuelve_html_principal_con_200`: primera petición sirve
  el HTML y deja la copia en memoria preparada.
- `test_segunda_peticion_se_sirve_desde_cache`: la segunda
  petición no toca el disco.
- `test_plantilla_ausente_devuelve_pagina_de_recuperacion`: si la
  plantilla desaparece, se devuelve 503 con un HTML autocontenido
  que orienta al profesor (no 404).

**`TestHandlerLogout`** (hallazgo H8) — `GET /supervisor/logout`
invalida las credenciales HTTP Basic guardadas en el navegador.

- `test_logout_sin_credenciales_responde_200_informativo`: sin
  cabecera `Authorization`, mensaje "no hay sesión".
- `test_logout_con_credenciales_devuelve_401_realm_distinto`: con
  cabecera `Authorization`, 401 con un realm distinto al usado
  para autenticar; el navegador descarta las credenciales
  antiguas.

**`TestAlmacenLectura`** — gestor de contexto `_almacen_lectura`
que tolera el cierre del almacén principal.

- `test_devuelve_almacen_vivo_si_existe`: si el agente tiene un
  almacén abierto, lo reutiliza.
- `test_abre_transitorio_si_almacen_cerrado`: si el almacén está
  cerrado pero hay ruta a la base, abre uno transitorio.
- `test_devuelve_none_si_no_hay_ruta`: defensa ante un agente sin
  ruta declarada.

**`TestMiddlewareAuth`** — autenticación HTTP Basic configurable
desde `config_profesor.yaml`.

- `test_sin_credenciales_devuelve_401`: el filtro intermedio
  rechaza peticiones sin `Authorization`.
- `test_credenciales_validas_dejan_pasar`: con credenciales
  correctas, la petición continúa al manejador.

### 4.9 `test_integracion_estados_agentes.py` (12 pruebas)

Pruebas de integración del sondeo: del `query-ref` emitido al
estado visible en la pestaña "Estados de agentes" del panel,
pasando por el receptor y el manejador HTTP.

**`TestFlujoCompleto`** — un sondeo bien correlacionado pinta el
estado en el panel.

- `test_estado_aparece_en_endpoint_tras_respuesta_valida`: tras
  emitir el `query-ref` y procesar el `inform` correlable, el
  punto de acceso `/api/state` lo expone.
- `test_marca_temporal_es_iso8601_parseable`: el panel recibe la
  marca temporal en formato ISO 8601 reconocible.

**`TestRespuestaSinConsultaAbierta`** — un `inform` que no
corresponde a ninguna consulta abierta no contamina el estado.

- `test_inform_con_cid_no_registrado_no_aparece`: identificador
  de conversación desconocido → no se asienta nada.
- `test_inform_con_cid_de_otro_sondeo_finalizado`: identificador
  de un sondeo ya cerrado → no se asienta nada (la respuesta
  llega tarde).

**`TestVariosRolesPorGrupo`** — el panel agrega correctamente
varios roles del mismo grupo.

- `test_cuatro_roles_responden_y_aparecen_los_cuatro`: las
  respuestas de bomberos, sanitario, policía y municipal del
  mismo grupo aparecen como cuatro filas distintas.

**`TestSobrescrituraEntreSondeos`** — la última respuesta de un
mismo (grupo, rol) sustituye a la anterior.

- `test_segundo_estado_sustituye_al_primero`: dos sondeos
  consecutivos al mismo destino dejan en el panel el estado más
  reciente.

**`TestCuerpoEstadoInvalido`** — los cuerpos malformados se
descartan sin contaminar el panel.

- `test_json_no_parseable_no_asienta_estado`: cuerpo no JSON →
  no se asienta.
- `test_falta_campo_required_no_asienta_estado`: cuerpo JSON
  válido pero sin un campo obligatorio → no se asienta.

**`TestAislamientoEntreGrupos`** — agentes del mismo rol pero de
distintos grupos no se confunden.

- `test_bomberos_de_dos_grupos_coexisten`: bomberos del grupo
  Fénix y bomberos del grupo Olivar 42 aparecen como entradas
  distintas.

**`TestNotificacionSSEEnVivo`** — el flujo SSE entrega los
eventos `estado_agente` a un cliente conectado en vivo.

- `test_evento_estado_agente_llega_al_stream`: un cliente abierto
  en `/api/stream` recibe el evento cuando el sondeo asienta un
  estado.
- `test_estado_invalido_no_emite_estado_agente_en_stream`: si el
  cuerpo se descarta, no se emite evento al stream (no se
  inventan datos en el panel).

**`TestLimpiezaSuscriptorSSE`** (hallazgo H2) — el manejador SSE
retira siempre la cola, incluso si el primer envío lanza una
excepción no contemplada.

- `test_excepcion_inesperada_no_deja_cola_huerfana`: forzando un
  `RuntimeError` en el primer envío, la lista de suscriptores
  queda vacía al cerrar la conexión.

### 4.10 `test_agente_supervisor.py` (11 pruebas)

Métodos del agente que pueden probarse sin arrancar SPADE
(`object.__new__` para evitar el ciclo de vida del agente real).

**`TestRegistrarSeguimiento`** — inserta o actualiza el
diccionario y persiste en SQLite cuando el almacén está
disponible.

- `test_inserta_en_diccionario`: caso nominal con un seguimiento
  nuevo.
- `test_actualiza_si_ya_existe`: una segunda llamada con el
  mismo identificador actualiza la entrada (no crea otra).
- `test_persiste_en_almacen_si_disponible`: cuando el agente
  tiene un almacén configurado, el seguimiento se guarda en
  SQLite.

**`TestRegistrarEvento`** — añade el evento al registro con
marca temporal.

- `test_evento_se_inserta_al_principio`: el evento más reciente
  va al principio (orden cronológico inverso, como espera el
  panel).
- `test_evento_incluye_marca_temporal`: el campo `ts` tiene
  formato `HH:MM:SS`.
- `test_evento_persiste_si_almacen_disponible`: el evento se
  guarda en SQLite cuando hay almacén.

**`TestConsistenciaMemoriaPersistencia`** (hallazgo H17) — si la
base de datos falla, la memoria no se desincroniza.

- `test_seguimiento_no_entra_en_memoria_si_falla_la_bd`: con un
  almacén que lanza `OSError`, la excepción propaga y el
  diccionario `agente.seguimientos` no contiene el seguimiento
  rechazado.
- `test_evento_no_entra_en_log_si_falla_la_bd`: análogo para
  `registrar_evento`.

**`TestInyectarManualmente`** — delegación de la inyección manual
del panel al inyector.

- `test_modo_consulta_devuelve_none`: en modo consulta no hay
  inyector activo → devuelve `None`.
- `test_sin_inyector_devuelve_none`: defensa por si el agente
  está en modo activo pero el inyector no se ha enganchado.
- `test_delega_en_inyector_si_modo_activo`: caso nominal — la
  llamada llega al método correcto del inyector con los
  parámetros correctos.

### 4.11 `test_agente_consulta.py` (5 pruebas)

Cubre el hallazgo H18: el modo consulta del panel ya no se monta
sobre un `SimpleNamespace` con campos sueltos, sino sobre una
clase concreta (`AgenteConsulta`) que cumple el protocolo
`AgenteSupervisorPanel`.

**`TestAgenteConsultaContrato`** — la clase expone los atributos
y satisface el protocolo.

- `test_atributos_basicos_inicializados`: el constructor mínimo
  inicializa los ocho atributos exigidos por el panel.
- `test_acepta_grupos_y_timeouts_iniciales`: las estructuras
  recibidas por el constructor se copian para evitar
  acoplamientos.
- `test_cumple_el_protocolo_runtime`: `isinstance(agente,
  AgenteSupervisorPanel)` devuelve `True` gracias a la marca
  `runtime_checkable`.

**`TestAgenteConsultaMutacionesNoOp`** — los métodos de cambio de
estado son operaciones nulas que no rompen la sesión.

- `test_registrar_seguimiento_no_modifica_estado`: invocar el
  método con un seguimiento simulado no lanza excepciones y
  deja el diccionario tal y como estaba.
- `test_registrar_evento_no_modifica_log`: invocar el método con
  cualquier mensaje no añade nada al registro.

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
completo tarda **alrededor de 1 segundo** en ejecutarse.

---

## 7. Resultado esperado

```
$ pytest tests/agente_profesor/ -q
............................................................
............................................................
............................................................
............
184 passed in 1.07s
```

Si alguna prueba falla, la salida de `pytest` apunta directamente
a la aserción y al contexto. El patrón es siempre el mismo:
**corrige el código del agente o del comportamiento**, no la
prueba (las pruebas son el contrato observable).

---

## 8. Mapa de pruebas que documentan los arreglos de la auditoría

La auditoría `auditoria_panel_supervisor.md` recogió 23 hallazgos
y todos están cerrados. La tabla siguiente cruza cada hallazgo
lado del servidor con la clase de prueba que lo blinda. Los hallazgos
exclusivamente de la cara visible (H10, H12, H15, H19–H23) no se
recogen aquí porque su validación es manual (revisión con lector
de pantalla, comprobación con `node -c`).

| Hallazgo | Clase de prueba                                            |
|----------|------------------------------------------------------------|
| H1       | `test_sondeo.py::TestPurgaConsultasCaducadas`              |
| H2       | `test_integracion_estados_agentes.py::TestLimpiezaSuscriptorSSE` |
| H5       | `test_inyector.py::TestIdempotenciaInyeccion`              |
| H6       | `test_handlers.py::TestHandlerInyectar` (escenarios CSRF)  |
| H7       | `test_handlers.py::TestHandlerInyectar` (escenarios validación) |
| H8       | `test_handlers.py::TestHandlerLogout`                      |
| H11      | `test_handlers.py::TestHandlerIndexCacheado`               |
| H13      | `test_handlers.py::TestBomUtf8EnCsv`                       |
| H14      | `test_handlers.py::TestLimitesPanelConfigurables`          |
| H16      | `test_handlers.py::TestMarcasTemporalesConZona`            |
| H17      | `test_agente_supervisor.py::TestConsistenciaMemoriaPersistencia` |
| H18      | `test_agente_consulta.py` (las dos clases del fichero)     |
