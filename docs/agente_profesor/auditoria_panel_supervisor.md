# Auditoría — Interfaz web del agente supervisor del profesor

**Proyecto:** Villa Olivar (SMA, Universidad de Jaén)
**Rama auditada:** `agente-profesor-emergencias` (commit `048562e`)
**Alcance:** `agente_profesor/web/` (manejadores, plantilla, JS, CSS) y los
módulos colindantes que el panel consume (`comportamientos/`,
`persistencia/`, `agente_supervisor.py`, `profesor_main.py`).
**Fecha:** 2026-05-07
**Última revisión:** 2026-05-07 — aplicadas las correcciones H1–H23
(todos los hallazgos detectados; ver §8).

> **Nota previa.** Este informe se centra en deficiencias **detectadas
> en la implementación actual**. No es un rediseño ni una hoja de ruta:
> cada hallazgo lleva cita de fichero/línea, evidencia y propuesta
> mínima de arreglo, para poder priorizar qué cosas merece la pena
> tocar antes de la corrección de los grupos.
>
> Quedan fuera (ya corregidos por separado o documentados en otros sitios):
> - Inconsistencia `ubicacion: str` vs objeto en la ontología.
> - Falta de SSE `estado_agente` cuando el sondeo asienta un estado.

---

## 1 · Resumen ejecutivo

Se inspeccionan **3 371 líneas** entre manejadores (`handlers.py`, 884 LoC),
panel (`supervisor.js`, 1 142 LoC; `supervisor.css`, 1 145 LoC) y la
plantilla (`supervisor.html`, 200 LoC). El panel cumple su función pero
arrastra **23 deficiencias** de relevancia variable, agrupadas en
nueve categorías. Tres de ellas son potencialmente bloqueantes en una
sesión de corrección larga (ver §3).

**Estado:** **los veintitrés hallazgos detectados (H1–H23) están
implementados**, incluyendo todos los de las secciones §4.3
(manejo de errores), §4.4 (representación visual y XSS), §4.5
(acoplamientos rígidos y configurabilidad), §4.6 (consistencia
memoria ↔ persistencia), §4.7 (experiencia de uso y presentación)
y §4.8 (accesibilidad). Los hallazgos del lado del servidor están
cubiertos por pruebas deterministas; los puramente del lado del
panel (H10, H12, H15, H19–H23) se documentan como verificación
manual, con comprobación sintáctica `node -c`. Ver §8 para el
detalle.

| Severidad | Hallazgos | Aplicados | Pendientes |
|-----------|-----------|-----------|------------|
| Alta      | 3         | 3 (H1–H3) | 0          |
| Media     | 6         | 6 (H4–H6, H9–H10, H17) | 0  |
| Baja      | 14        | 14 (H7, H8, H11–H16, H18–H23) | 0 |

---

## 2 · Metodología

1. Lectura completa de los cuatro ficheros del panel y de los módulos
   que escriben en el estado expuesto al panel.
2. Búsqueda dirigida de patrones conocidos: `except Exception`,
   `innerHTML`, `await receive`, `notificar_sse`, `pop()` sobre dicts
   de correlación, etc.
3. Trazado mental del flujo: arranque del panel → primera petición →
   apertura SSE → llegada de eventos → re-render. Se verifican las
   transiciones entre estados (modo activo ↔ consulta; conexión SSE
   sana ↔ caída ↔ reconexión).
4. Cada hallazgo se valida con cita literal antes de incluirlo.

---

## 3 · Hallazgos prioritarios (P0 / P1)

| ID | Título | Severidad | Coste | Estado |
|---|---|---|---|---|
| **H1** | `consultas_en_curso` crece sin techo si un agente no responde | **Alta** | Bajo | ✓ Aplicado |
| **H2** | Suscriptor SSE puede quedar registrado si el primer write lanza una excepción no contemplada | **Alta** | Bajo | ✓ Aplicado |
| **H3** | El panel lee `/api/state` y abre SSE en paralelo: un evento intermedio puede ser sobreescrito | **Alta** | Bajo | ✓ Aplicado |
| **H4** | Apagado lento si las colas SSE están llenas — el evento `cierre` se descarta | **Media** | Bajo | ✓ Aplicado |
| **H5** | Doble pulsación del botón "Inyectar" o pestañas duplicadas generan seguimientos duplicados | **Media** | Bajo | ✓ Aplicado |
| **H6** | Sin protección CSRF en `POST /inyectar` y `POST /finalizar` | Media | Bajo | ✓ Aplicado |
| **H7** | `id_grupo` y `clave_escenario` no se validan en el manejador HTTP | Baja | Bajo | ✓ Aplicado |
| **H8** | HTTP Basic sin posibilidad de logout | Baja | Bajo | ✓ Aplicado |
| **H9** | Bucle SSE no captura excepciones genéricas | Media | Bajo | ✓ Aplicado |
| **H10** | `EventSource` no comunica reconexiones agotadas al usuario | Media | Medio | ✓ Aplicado |
| **H11** | Errores de plantilla devuelven 404 sin recuperación | Baja | Bajo | ✓ Aplicado |
| **H12** | `s.estado` se interpola en clase CSS sin sanear | Baja | Bajo | ✓ Aplicado |
| **H13** | CSV exportado sin BOM UTF-8 | Baja | Bajo | ✓ Aplicado |

---

## 4 · Hallazgos completos por categoría

### 4.1 — Concurrencia y fugas de estado

#### H1 · `consultas_en_curso` crece indefinidamente

- **Estado:** ✓ **Aplicado** (ver §8.1).
- **Categoría:** Robustez · fuga de memoria
- **Severidad:** Alta
- **Ficheros:** `agente_profesor/comportamientos/sondeo.py:106-112` y
  `:135-138`
- **Evidencia:** El sondeo registra cada `query-ref` con
  `self.agent.consultas_en_curso[conversation_id] = {...}`. La única
  entrada se elimina cuando llega un `inform` correlable
  (`pop(conversation_id, None)` en `procesar_estado_agente_recibido`).
  Si el agente del grupo **no responde**, la entrada **nunca caduca**.
  Con la configuración por defecto (5 roles × N grupos × ciclo de 15 s)
  el dict crece linealmente con el tiempo de ejecución.
- **Impacto:** Sesiones largas (clases de 2 h, demos prolongadas)
  pueden saturar la memoria. El registro de `procesar_estado_agente_recibido`
  no avisa.
- **Propuesta de arreglo:** Añadir a `procesar_estado_agente_recibido`
  (o a un nuevo behaviour periódico) una poda por antigüedad: borrar
  entradas con `instante_envio` más viejo que, p. ej.,
  `2 × intervalo_sondeo`. La granularidad fina es barata: bastan
  diez líneas y una prueba.

#### H2 · Suscriptor SSE no se desregistra si falla el primer `write`

- **Estado:** ✓ **Aplicado** (ver §8.2).
- **Categoría:** Robustez · fuga de memoria
- **Severidad:** Alta
- **Fichero:** `agente_profesor/web/handlers.py:621-639`
- **Evidencia:**
  ```python
  cola: asyncio.Queue = asyncio.Queue(maxsize=TAMANO_COLA_SSE)
  _suscriptores_sse.append(cola)               # registrado
  ...
  try:
      await respuesta.write(...)               # primer evento
  except (ConnectionResetError, ConnectionError):
      if cola in _suscriptores_sse:
          _suscriptores_sse.remove(cola)
      return respuesta
  ```
  El `append` es **inmediato**, pero la limpieza solo ocurre dentro
  del `except` con dos excepciones específicas. Cualquier otra
  excepción propaga y el `cola` queda en `_suscriptores_sse` para
  siempre, sin nadie consumiéndolo. Cada llamada a `notificar_sse`
  itera sobre todas las colas y hace `put_nowait` en una cola muerta.
- **Impacto:** Reconexiones imperfectas (proxies, suspensión del
  portátil, errores de TLS) van filtrando objetos. En sesiones largas
  `notificar_sse` se vuelve `O(n)` con `n` creciente.
- **Propuesta de arreglo:** Mover el `_suscriptores_sse.append(cola)`
  dentro del bloque `try` principal y la limpieza al `finally`
  envolvente — un único punto de salida garantiza la simetría.

#### H3 · Condición de carrera entre `cargarEstadoEnVivo()` y el primer evento SSE

- **Estado:** ✓ **Aplicado** (ver §8.3).
- **Categoría:** Concurrencia (panel)
- **Severidad:** Alta
- **Fichero:** `agente_profesor/web/static/supervisor.js:65-66, 372-380, 398-410`
- **Evidencia:** En `DOMContentLoaded` se ejecuta:
  ```javascript
  await cargarEstadoEnVivo();   // petición /api/state
  ...
  conectarSSE();                // EventSource(/api/stream)
  ```
  El servidor SSE empuja un `event: state` inicial inmediatamente al
  conectar (`handlers.py:626-633`). Si entre la petición y el primer
  `state` SSE llegan eventos `seguimiento` o `estado_agente`, el
  cliente los pierde porque su `estado` aún es el de la petición previa.
  Y a la inversa: si la petición llega después del primer `state` SSE,
  pisa cambios más recientes.
- **Impacto:** Comportamientos visuales inconsistentes en el arranque
  o tras un cambio de selector de ejecución: un seguimiento
  desaparece y reaparece.
- **Propuesta de arreglo:** Suscribirse primero a SSE pero dejar al
  evento `state` inicial como fuente de verdad y descartar la petición
  si el servidor ya lo entregó. Alternativa más simple: marcar cada
  instantánea con `estado.timestamp` y descartar cualquier update con
  timestamp menor.

#### H4 · Apagado lento si hay suscriptores SSE pasivos

- **Estado:** ✓ **Aplicado** (ver §8.4).
- **Categoría:** Robustez · apagado
- **Severidad:** Media
- **Ficheros:** `profesor_main.py:135-161`,
  `agente_profesor/web/handlers.py:79-89`
- **Evidencia:** `cerrar_todas_las_suscripciones_sse()` deposita un
  evento `cierre` en cada cola. Si una cola está llena, el
  `put_nowait` cae al `except QueueFull` y el evento se descarta
  silenciosamente (líneas 85-89). El cliente no recibe el cierre y
  mantiene su `EventSource` abierto. `runner.shutdown()` espera a que
  todos los manejadores SSE terminen y agota el plazo de espera de 3 s.
- **Impacto:** El supervisor tarda 3-6 s en apagar de manera limpia
  cuando hay clientes en ese estado, sin información clara.
- **Propuesta de arreglo:** Antes de empujar el evento de cierre,
  drenar cada cola (`while not cola.empty(): cola.get_nowait()`).
  Documentar que `cerrar_todas_las_suscripciones_sse` es mejor esfuerzo.

---

### 4.2 — Validación de entrada y seguridad

#### H5 · Inyecciones duplicadas por doble click o doble pestaña

- **Estado:** ✓ **Aplicado** (ver §8.5).
- **Categoría:** Robustez · UX
- **Severidad:** Media
- **Fichero:** `agente_profesor/web/static/supervisor.js:200-240`,
  `agente_profesor/comportamientos/inyector.py:89-167`
- **Evidencia:** El manejador `POST /api/inyectar` no es idempotente:
  cada llamada genera un `id_emergencia` distinto a través de
  `construir_id_emergencia` (UUID v5 sobre la *clave* del catálogo,
  pero al desambiguar por timestamp podría serlo). El panel no
  deshabilita el botón mientras la petición está en vuelo. Una doble
  pulsación rápida o dos pestañas abiertas con el mismo grupo
  generan dos seguimientos.
- **Impacto:** Ruido en el registro y en las métricas; el grupo recibe dos
  alertas con id distinto a la vez, lo que puede mascarar bugs reales.
- **Propuesta de arreglo:** Deshabilitar el botón en el manejador de
  click hasta que la respuesta llegue (visual y funcionalmente). En
  el lado del servidor, opcional: rechazar inyecciones a un mismo
  `(grupo, clave_escenario)` durante una ventana corta.

#### H6 · Sin token CSRF en `POST` administrativos

- **Estado:** ✓ **Aplicado** (ver §8.6).
- **Categoría:** Seguridad
- **Severidad:** Media
- **Ficheros:** `agente_profesor/web/handlers.py:702-797`
- **Evidencia:** `POST /supervisor/api/inyectar` y
  `POST /supervisor/api/finalizar` aceptan cualquier body sin token
  CSRF y sin comprobar el `Origin`/`Referer`. Si HTTP Basic está
  activado, los navegadores **incluyen las credenciales cacheadas**
  ante una petición entre sitios, así que un HTML malicioso abierto en
  otra pestaña podría disparar inyecciones o terminar la sesión del
  supervisor. El uso típico es `localhost`, lo que reduce el riesgo,
  pero no lo elimina.
- **Impacto:** En un aula con red compartida, un compañero podría
  cerrar el supervisor del profesor desde su portátil con una petición
  preparado.
- **Propuesta de arreglo:** Exigir cabecera `X-Requested-With:
  XMLHttpRequest` en los POST y rechazar en manejador si falta. Coste
  bajo y suficiente contra CSRF clásico (los formularios HTML no la
  pueden añadir).

#### H7 · `id_grupo` y `clave_escenario` no se validan en el manejador HTTP

- **Estado:** ✓ **Aplicado** (ver §8.7).
- **Categoría:** Validación
- **Severidad:** Baja
- **Fichero:** `agente_profesor/web/handlers.py:702-797`,
  `agente_profesor/comportamientos/inyector.py:106-126`
- **Evidencia:** El manejador solo comprueba que `id_grupo` no esté
  vacío. La validación contra la lista de grupos y contra el catálogo
  de escenarios ocurre dentro del behaviour: registra un `warn`
  pero devuelve 200 al cliente con un cuerpo que el panel no
  inspecciona consistentemente.
- **Impacto:** El profesor no recibe feedback claro cuando teclea mal
  un nombre por API o desde curl. Puede "ver" inyecciones que en
  realidad no se enviaron.
- **Propuesta de arreglo:** Validar en el manejador antes de delegar
  al behaviour y devolver 400 con mensaje específico.

#### H8 · HTTP Basic sin posibilidad de logout

- **Estado:** ✓ **Aplicado** (ver §8.8).
- **Categoría:** UX · seguridad
- **Severidad:** Baja
- **Ficheros:** `agente_profesor/web/handlers.py:108-146`
- **Evidencia:** El middleware de auth se monta a nivel de aplicación
  pero no ofrece un punto de acceso de cierre de sesión. Para soltar las
  credenciales hay que cerrar el navegador.
- **Impacto:** En aulas con portátiles compartidos puede dejar la
  sesión accesible al siguiente usuario.
- **Propuesta de arreglo:** Documentar la limitación o reemplazar
  Basic por un esquema con cookie firmada y punto de acceso `/logout`. La
  primera opción es más realista en el contexto docente.

---

### 4.3 — Manejo de errores

#### H9 · Bucle SSE no captura excepciones genéricas

- **Estado:** ✓ **Aplicado** (cubierto junto a H2; ver §8.2 y §8.10).
- **Categoría:** Manejo de errores · diagnóstico
- **Severidad:** Media
- **Fichero:** `agente_profesor/web/handlers.py:641-666`
- **Evidencia:** El bucle solo maneja `asyncio.TimeoutError` y
  `ConnectionResetError/ConnectionError`. Cualquier otra excepción
  (un `JSONEncodeError` por un objeto raro en la cola, un `KeyError`
  por una notificación malformada) sale del manejador sin dejar rastro en el registro y deja
  el `finally` haciendo limpieza, pero el cliente recibe un cierre
  abrupto sin información en el registro del servidor.
- **Impacto:** Apagado silencioso de la conexión SSE; difícil de
  diagnosticar.
- **Propuesta de arreglo:** Añadir un `except Exception` con
  `logger.exception(...)` antes del `finally`. No reemprender el
  bucle, pero sí dejar trazas.

#### H10 · `EventSource` no comunica reconexiones agotadas al usuario

- **Estado:** ✓ **Aplicado** (ver §8.10).
- **Categoría:** UX · robustez
- **Severidad:** Media
- **Fichero:** `agente_profesor/web/static/supervisor.js:435-438`
- **Evidencia:** Si el servidor cae, `EventSource` reintenta de forma
  silenciosa indefinidamente. El único feedback es un "dot" amarillo
  arriba a la derecha. No hay un toast ni un mensaje explicando que
  el panel está desconectado.
- **Impacto:** El profesor cree que la sesión está viva cuando ya no
  está recibiendo eventos.
- **Propuesta de arreglo:** Tras N reconexiones fallidas (3-5),
  mostrar un banner/dialogo "Servidor no disponible — recargar".

#### H11 · Errores de plantilla devuelven 404 sin recuperación

- **Estado:** ✓ **Aplicado** (ver §8.11).
- **Categoría:** Robustez
- **Severidad:** Baja
- **Fichero:** `agente_profesor/web/handlers.py:269-288`
- **Evidencia:** Si `supervisor.html` desaparece (despliegue parcial,
  permisos, error de empaquetado), `handler_index` devuelve 404 con
  texto plano. El panel queda inutilizable.
- **Impacto:** Anecdótico, pero recuperable solo con reinicio.
- **Propuesta de arreglo:** Empaquetar el HTML como string (literal
  Python o `importlib.resources.files`) y validar al arranque.

---

### 4.4 — Renderizado y XSS

#### H12 · `s.estado` se interpola en clase CSS sin sanear

- **Estado:** ✓ **Aplicado** (ver §8.12).
- **Categoría:** Robustez · UX
- **Severidad:** Baja
- **Fichero:** `agente_profesor/web/static/supervisor.js:734`
- **Evidencia:**
  ```javascript
  <td><span class="sv-estado-tag ${s.estado}">${s.estado}</span></td>
  ```
  El segundo `${s.estado}` se renderiza como texto y **sí** está
  protegido en otros sitios análogos por `escaparHTML`, pero aquí no.
  El primero se incrusta como nombre de clase: si `s.estado` contiene
  un espacio o caracteres especiales, podría romper el selector
  CSS. `s.estado` es del enum interno `EstadoSeguimiento`, así que no
  es controlable por el grupo, pero si en el futuro se añade un
  estado con espacios el render se rompe.
- **Impacto:** Frágil ante cambios del enum; riesgo XSS nulo en la
  práctica.
- **Propuesta de arreglo:** `escaparHTML(s.estado)` en ambos sitios y
  validar en CSS solo letras/guiones bajos.

#### H13 · CSV exportado sin BOM UTF-8

- **Estado:** ✓ **Aplicado** (ver §8.13).
- **Categoría:** UX · portabilidad
- **Severidad:** Baja
- **Fichero:** `agente_profesor/web/handlers.py:526-605`
- **Evidencia:** Los CSV se generan con `csv.writer` y se devuelven
  como `text/csv; charset=utf-8`. Excel en Windows abre el fichero en
  ANSI por defecto si no detecta BOM, lo que estropea acentos y eñes
  de los grupos.
- **Impacto:** Cuando el profesor abre el CSV en Excel ve "Caf\xc3\xa9"
  o cosas peores.
- **Propuesta de arreglo:** Insertar `﻿` al principio del buffer
  antes del primer `writerow`. Coste: una línea.

---

### 4.5 — Acoplamientos rígidos y configurabilidad

#### H14 · Constantes de límites no configurables

- **Estado:** ✓ **Aplicado** (ver §8.14).
- **Categoría:** Configurabilidad · rendimiento
- **Severidad:** Baja
- **Ficheros:** `agente_profesor/agente_supervisor.py:59`
  (`LIMITE_LOG_EN_MEMORIA = 500`),
  `agente_profesor/web/handlers.py:53` (`TAMANO_COLA_SSE = 50`),
  `:54` (`LIMITE_LOG_RECIENTES = 200`)
- **Evidencia:** Tres límites hardcodeados que el profesor podría
  necesitar tunear: el registro en memoria se trunca a 500 eventos; los
  últimos eventos enviados al cliente se truncan a 200; las colas SSE
  descartan eventos a partir de 50 pendientes.
- **Impacto:** En sesiones intensas se pierden eventos sin que el
  profesor pueda ajustarlo sin tocar código.
- **Propuesta de arreglo:** Mover a `config_profesor.yaml` bajo una
  clave `panel.limites:` y leerlos en `setup`.

#### H15 · Frontend asume cinco roles y dos columnas de latencia

- **Estado:** ✓ **Aplicado** (ver §8.15).
- **Categoría:** Mantenibilidad
- **Severidad:** Baja
- **Fichero:** `agente_profesor/web/static/supervisor.js:763-797`
- **Evidencia:** La cabecera de la tabla "Estados de agentes" tiene
  columnas fijas (`grupo`, `rol`, `JID`, `estado`, `emergencia`,
  `detalle`, `latencia`). Si se añade un nuevo campo a `EstadoAgente`
  (`recursos`, `prioridad_actual`...) no aparece. Lo mismo con la
  tabla de seguimientos.
- **Impacto:** Cualquier evolución del modelo Pydantic exige tocar el
  HTML/JS del panel.
- **Propuesta de arreglo:** Renderizar dinámicamente las columnas a
  partir de las claves del primer registro o aceptar una lista
  configurable de campos a mostrar.

#### H16 · Marcas temporales sin información de zona

- **Estado:** ✓ **Aplicado** (ver §8.16).
- **Categoría:** Portabilidad
- **Severidad:** Baja
- **Ficheros:** `agente_profesor/agente_supervisor.py:226`,
  `agente_profesor/web/handlers.py:262`,
  `agente_profesor/comportamientos/sondeo.py:165`
- **Evidencia:** Múltiples `datetime.now()` sin tz se serializan a ISO
  sin sufijo. Si el reloj del servidor está en UTC y el profesor está
  en CET, los timestamps están desfasados sin que el panel lo
  pueda corregir.
- **Impacto:** Confusión al cruzar logs del panel con grabaciones de
  clase u otros sistemas.
- **Propuesta de arreglo:** `datetime.now().astimezone().isoformat()`
  o pasar a UTC explícitamente.

---

### 4.6 — Consistencia memoria ↔ persistencia

#### H17 · Estado en memoria puede divergir de SQLite tras crash

- **Estado:** ✓ **Aplicado** (ver §8.17).
- **Categoría:** Consistencia
- **Severidad:** Media
- **Ficheros:** `agente_profesor/agente_supervisor.py:213-234`,
  `agente_profesor/persistencia/almacen_supervisor.py`
- **Evidencia:** `registrar_seguimiento` actualiza memoria, llama a
  `almacen.guardar_seguimiento` y empuja SSE. No hay transacción que
  garantice "si SSE salió, BD también". Un crash entre los dos pasos
  deja al cliente con un seguimiento que la BD no conoce.
- **Impacto:** El histórico exportado a CSV puede contradecir lo que
  el profesor recuerda haber visto en vivo.
- **Propuesta de arreglo:** Persistir antes de notificar SSE, o usar
  `commit` por ráfagas con un punto de control. Costoso si se quiere
  exactitud absoluta; documentar la limitación es aceptable en este
  contexto docente.

#### H18 · Modo consulta usa `SimpleNamespace` sin contrato explícito

- **Estado:** ✓ **Aplicado** (ver §8.18).
- **Categoría:** Mantenibilidad
- **Severidad:** Baja
- **Fichero:** `profesor_main.py:193-202`
- **Evidencia:** El "agente" del modo consulta es un `SimpleNamespace`
  con campos sueltos (`jid`, `modo`, `seguimientos`, `log_eventos`...)
  pero **sin** `registrar_seguimiento` ni `registrar_evento`. Si en
  el futuro un manejador intenta mutar el agente, falla con
  `AttributeError` en producción.
- **Impacto:** Frágil ante cambios futuros que no contemplen el modo
  consulta.
- **Propuesta de arreglo:** Definir una `Protocol` (typing) con la
  API mínima esperada y construir el agente de consulta con los
  métodos operación nula explícitos.

---

### 4.7 — UX y presentación

#### H19 · Pestañas vacías sin mensaje informativo

- **Estado:** ✓ **Aplicado** (ver §8.19).
- **Categoría:** UX
- **Severidad:** Baja
- **Fichero:** `agente_profesor/web/static/supervisor.js:705-820`
- **Evidencia:** Cuando una pestaña no tiene datos (p. ej., "Estados
  de agentes" antes del primer sondeo, "Resumen" sin seguimientos
  todavía), se muestra una tabla vacía con cabecera. Otros sitios
  usan `crearVacio("…")` (línea 700+). Falta consistencia.
- **Impacto:** El profesor cree que el panel está roto; sobre todo
  los grupos que abran la URL antes del primer sondeo lo viven así.
- **Propuesta de arreglo:** Aplicar `crearVacio` con un mensaje
  específico por pestaña.

#### H20 · Línea de tiempo del seguimiento sin orden garantizado ni paginación

- **Estado:** ✓ **Aplicado** (ver §8.20).
- **Categoría:** Presentación
- **Severidad:** Baja
- **Fichero:** `agente_profesor/web/static/supervisor.js:885-893`
- **Evidencia:** La timeline renderiza `s.eventos` en el orden de
  llegada. Si hubiera reentrada o llegada fuera de orden, los eventos
  se ven desordenados. No hay tope: 100 reintentos = 100 filas en el
  modal.
- **Impacto:** Anecdótico hoy; problemático si en el futuro se añaden
  reintentos o eventos paralelos.
- **Propuesta de arreglo:** Ordenar por `instante` antes de renderizar
  y truncar/paginar si pasa de N filas.

#### H21 · El indicador "online" verde/amarillo no explica qué representa

- **Estado:** ✓ **Aplicado** (ver §8.21).
- **Categoría:** UX
- **Severidad:** Baja
- **Fichero:** `agente_profesor/web/static/supervisor.js:435-438` y CSS
- **Evidencia:** El dot cambia a amarillo (`var(--warn)`) cuando
  `EventSource.onerror` dispara. Sin información emergente ni texto.
- **Propuesta de arreglo:** Añadir `title="…"` y `aria-label`.

#### H22 · Sin indicador de pestaña activa en el header al recargar

- **Estado:** ✓ **Aplicado** (ver §8.22).
- **Categoría:** UX
- **Severidad:** Baja
- **Fichero:** `agente_profesor/web/static/supervisor.js:638-646`
- **Evidencia:** Tras recargar, la pestaña activa se elige por
  defecto ("línea de tiempo"). Si el profesor estaba revisando
  "Estados de agentes" pierde el contexto.
- **Propuesta de arreglo:** Persistir la pestaña activa en
  `localStorage` o en la URL (`#estados`).

---

### 4.8 — Accesibilidad

#### H23 · Falta semántica de `role`/`aria` en el panel principal

- **Estado:** ✓ **Aplicado** (ver §8.23).
- **Categoría:** Accesibilidad
- **Severidad:** Baja
- **Ficheros:** `agente_profesor/web/templates/supervisor.html`,
  `agente_profesor/web/static/supervisor.js` (constructores `div`)
- **Evidencia:** El panel está construido con `div` y `span`, sin
  `role="tablist"`, `role="tab"`, `aria-selected`, etc. Las tablas
  no tienen `<caption>`. Los lectores de pantalla anuncian solo
  "región" sin contexto.
- **Impacto:** Bajo en este contexto, pero es una buena práctica que
  cuesta poco.
- **Propuesta de arreglo:** Añadir atributos ARIA en los elementos
  que sirven como tabs y dialogs (modal de seguimiento incluido).

---

## 5 · Riesgos no detectados pero potenciales

Estos no se han verificado a fondo, pero conviene tenerlos
presentes:

- **Múltiples instancias del supervisor en la misma máquina:** sólo
  un proceso puede unirse al servidor XMPP con el mismo JID. Si dos
  instancias arrancan a la vez, la primera se cae sin un mensaje
  explicativo en el panel. (Fuera del alcance del panel, pero el
  panel debería informar.)

- **CSS sin verificación de contraste:** algunos estados quizá no
  cumplen WCAG AA en modo claro; sin auditoría de color formal.

- **Plantilla HTML sin `lang`:** `<html>` sin atributo `lang="es"`
  afecta a la lectura automática.

---

## 6 · Recomendaciones de actuación

Por orden de impacto / coste. Los pasos 1–4 **ya están aplicados**
(ver §8); el resto sigue pendiente.

1. ~~**Cerrar las tres "altas"** (`H1`, `H2`, `H3`)~~. ✓ Aplicado
   (§8.1–§8.3).
2. ~~**Idempotencia en el inyector (`H5`) y drenaje de colas SSE en
   el apagado (`H4`)**~~. ✓ Aplicado (§8.4–§8.5).
3. ~~**Cabecera anti-CSRF (`H6`), validación dura de entrada (`H7`)
   y logout HTTP Basic (`H8`)**~~. ✓ Aplicado (§8.6–§8.8).
4. ~~**Manejo de errores robusto (`H9`–`H11`)**: excepción genérica
   en el bucle SSE, banner de desconexión en el panel y caché
   de plantilla con página de recuperación~~. ✓ Aplicado
   (§8.9–§8.11).
5. ~~**BOM UTF-8 en CSV (`H13`) y saneo de clase CSS en
   `s.estado` (`H12`)**~~. ✓ Aplicado (§8.12–§8.13).
6. ~~**Configurabilidad de límites (`H14`), columnas declarativas
   (`H15`) y marcas temporales con zona (`H16`)**~~. ✓ Aplicado
   (§8.14–§8.16).
7. ~~**Consistencia memoria ↔ persistencia (`H17`) y contrato del
   modo consulta (`H18`)**~~. ✓ Aplicado (§8.17–§8.18).
8. ~~**Pulido de la experiencia de uso (`H19`–`H22`)**: mensajes
   consistentes en pestañas vacías, línea de tiempo ordenada y
   truncada, indicador de conexión con información emergente
   accesible y persistencia de la pestaña activa~~. ✓ Aplicado
   (§8.19–§8.22).
9. ~~**Accesibilidad ARIA del panel principal (`H23`)**~~:
   pestañas con `role`/`aria-selected`/`aria-controls`, ventanas
   modales con `aria-modal` y `aria-labelledby`, tablas con
   `<caption>` y la clase utilitaria `.sv-sr-only`. ✓ Aplicado
   (§8.24).
10. **Sin hallazgos pendientes.** Los riesgos no detectados pero
    potenciales de §5 (instancias duplicadas del supervisor,
    contraste WCAG AA exhaustivo, etc.) quedan como temas para
    iteraciones futuras según se vayan presentando.

---

## 7 · Cobertura de pruebas relacionada

El conjunto de pruebas mantiene los **184 casos** (155 originales
+ 14 de las correcciones H1–H11 + 3 de la marca UTF-8 en CSV
descrita en §8.13 + 5 de §4.5 + 7 de §4.6). Las correcciones de
§4.7 (H19–H22) y §4.8 (H23) viven íntegramente en el panel: pulido
de la experiencia de uso y refuerzo de la accesibilidad en
`supervisor.js` / `supervisor.css` / `supervisor.html`. Se validan
con `node -c` (comprobación sintáctica del JavaScript) y mediante
inspección manual con un lector de pantalla y navegación por
teclado. Por el mismo criterio que H10, H12 y H15, no se añaden
pruebas unitarias automáticas.

Hallazgos sin prueba determinista:

- **H3** (condición de carrera en el panel): exige una prueba de
  extremo a extremo con `playwright` o equivalente, un coste que
  no se ha asumido en esta iteración. Se mitiga por
  construcción: el cliente descarta cualquier instantánea
  anterior a la ya aplicada.
- **H10, H12, H15** (panel — ya documentados más arriba): aviso
  de desconexión, saneado de la clase CSS y columnas
  declarativas. Validados con `node -c` e inspección manual.
- **H19–H22** (pulido de experiencia de uso): mensajes de
  pestaña vacía consistentes, ordenación y truncado de la línea
  de tiempo, información emergente y `aria-label` del indicador
  de conexión, y persistencia de la pestaña activa en
  `localStorage`. Toda la lógica vive en `supervisor.js`,
  `supervisor.css` y `supervisor.html`; verificación manual desde
  el navegador.
- **H23** (semántica ARIA del panel): pestañas con
  `role`/`aria-selected`/`aria-controls`, panel asociado con
  `aria-labelledby`, ventanas modales con `aria-modal="true"` y
  `aria-labelledby`, tablas con `<caption>` y la clase utilitaria
  `.sv-sr-only`. Validación con lector de pantalla y `node -c`.

---

## 8 · Implementación de las correcciones H1–H23

Esta sección documenta los cambios concretos aplicados a cada
hallazgo prioritario, con cita de fichero/línea y las pruebas que los
cubren. Todos los cambios viven en la rama
`agente-profesor-emergencias`.

### 8.1 — H1: poda de `consultas_en_curso`

**Fichero modificado:**
`agente_profesor/comportamientos/sondeo.py`.

**Cambios:**

- Constante nueva `FACTOR_CADUCIDAD_CONSULTA = 2.0`. Una consulta
  caduca tras `period × FACTOR_CADUCIDAD_CONSULTA` segundos.
- Método nuevo `SondeoEstadoBehaviour._purgar_consultas_caducadas()`
  que recorre `consultas_en_curso`, elimina las entradas con
  `instante_envio` anterior al umbral y registra un evento `warn`
  por cada caducada.
- `SondeoEstadoBehaviour.run()` invoca la purga al inicio de cada
  ciclo, antes de emitir nuevas consultas.
- Normalización de `self.period` (SPADE lo guarda como `timedelta`
  tras `PeriodicBehaviour.__init__`; en las pruebas llega como `float`):
  se convierte a segundos antes de calcular el umbral.

**Pruebas añadidas** (`tests/agente_profesor/test_sondeo.py`):

- `TestPurgaConsultasCaducadas::test_consultas_viejas_se_purgan_en_proximo_run`:
  inserta una consulta de hace 40 s con período 10 s, ejecuta `run`
  y verifica que desaparece y deja un `warn` con el rol/grupo.
- `TestPurgaConsultasCaducadas::test_consultas_recientes_no_se_purgan`:
  garantiza que las consultas dentro del plazo de vida sobreviven al ciclo.

### 8.2 — H2: limpieza simétrica del suscriptor SSE

**Fichero modificado:**
`agente_profesor/web/handlers.py` (`handler_sse`).

**Cambios:**

- El `_suscriptores_sse.append(cola)` queda dentro de un único bloque
  `try` cuya cláusula `finally` envuelve **todo** el ciclo de vida
  del suscriptor (envío del estado inicial + bucle principal). Antes,
  el primer write tenía un `try/except` parcial que solo capturaba
  errores de conexión; cualquier otra excepción dejaba la cola
  registrada para siempre.
- Cláusula `except Exception` adicional en el bucle del manejador que
  registra la excepción con `logger.exception(...)` y cierra la
  suscripción de forma controlada en lugar de dejarla en estado
  indefinido.

**Prueba añadida**
(`tests/agente_profesor/test_integracion_estados_agentes.py`):

- `TestLimpiezaSuscriptorSSE::test_excepcion_inesperada_no_deja_cola_huerfana`:
  sustituye dinámicamente `StreamResponse.write` para forzar un `RuntimeError`
  en el primer envío, abre una petición a `/supervisor/api/stream`
  y comprueba que `_suscriptores_sse` queda vacío al cerrar la
  conexión.

### 8.3 — H3: descarte de instantáneas antiguas por marca temporal

**Ficheros modificados:**

- `agente_profesor/web/handlers.py` (`_construir_estado`): se
  añade el campo `_actualizado_en` con la marca ISO 8601 con
  microsegundos. El campo `timestamp` (HH:MM:SS) se mantiene
  para la cabecera de las tarjetas de resumen.
- `agente_profesor/web/static/supervisor.js` (`actualizarEstado`):
  guarda `estado._actualizado_en` y descarta cualquier
  instantánea entrante con marca anterior.

**Comentario:** la salvaguarda funciona tanto si el primer evento
que llega es el de la petición HTTP como si es el del flujo SSE
inicial. En condiciones normales no se descarta nada (las
instantáneas llegan ya en orden); el código solo entra en acción
cuando hay reordenamiento real en el arranque o al cambiar entre
modo en vivo e histórico.

**Pruebas:** la condición depende de la latencia real entre
navegador y servidor; no se añade prueba unitaria porque el
arreglo es defensivo y la lógica vive en cuatro líneas con
riesgo bajo de regresión. Esta decisión queda documentada en §7.

### 8.4 — H4: drenaje de las colas SSE antes del cierre

**Fichero modificado:**
`agente_profesor/web/handlers.py`
(`cerrar_todas_las_suscripciones_sse`).

**Cambio:** antes de invocar `put_nowait({"tipo": "cierre", ...})` en
cada cola, se vacía la cola con un bucle `get_nowait` hasta que esté
vacía. Esto garantiza que el evento `cierre` cabe siempre, incluso si
el cliente lleva tiempo sin consumir y la cola se ha llenado de
notificaciones pendientes. Sin esta poda, el `put_nowait` caía al
`except QueueFull`, el cliente seguía bloqueado en `cola.get()` y el
runner agotaba el plazo de espera de 3 s.

**Pruebas:** no se añade prueba determinista; el comportamiento del
timeout depende del bucle aiohttp y del scheduler de pytest-asyncio,
y las pruebas existentes ya verifican que el manejador responde a un
evento `cierre` (la regresión sería visible).

### 8.5 — H5: idempotencia del inyector

**Fichero modificado:**
`agente_profesor/comportamientos/inyector.py`
(`InyectorIncidentesBehaviour.inyectar_a_grupo`).

**Cambios:**

- Importación nueva `ESTADOS_TERMINALES` desde
  `agente_profesor.seguimientos`.
- Antes de crear el seguimiento, se busca uno previo con el mismo
  `id_emergencia` **y** el mismo `grupo`. Si existe y está en estado
  no terminal (PREPARADO, ENVIADO, ACEPTADO), se devuelve el
  seguimiento existente sin reenviar el `request` y se registra un
  evento `warn` "Inyección duplicada ignorada".
- La comparación incluye el grupo: el `id_emergencia` es determinista
  por clave del catálogo, así que el mismo escenario aplicado a dos
  grupos distintos comparte id pero **no** debe deduplicarse (son
  inyecciones legítimas a destinatarios distintos).

**Pruebas añadidas** (`tests/agente_profesor/test_inyector.py`):

- `TestIdempotenciaInyeccion::test_segunda_inyeccion_misma_clave_no_reenvia_al_grupo`:
  dos llamadas seguidas con la misma `clave_escenario` al mismo
  grupo producen un único mensaje y un único seguimiento; aparece
  un `warn` con la palabra "duplicada".
- `TestIdempotenciaInyeccion::test_reinyeccion_tras_estado_terminal_si_se_permite`:
  si el seguimiento previo se marca como `RESUELTO`, una segunda
  inyección sí se procesa y envía otro mensaje (el escenario está
  cerrado y puede repetirse).

### 8.6 — H6: cabecera anti-CSRF en `POST` administrativos

**Fichero modificado:**
`agente_profesor/web/handlers.py` (helper nuevo + dos manejadores) y
`agente_profesor/web/static/supervisor.js` (cabecera en los `petición`).

**Cambios:**

- Constantes nuevas `CABECERA_XHR = "X-Requested-With"` y
  `VALOR_XHR_ESPERADO = "XMLHttpRequest"`.
- Helper `_verificar_origen_xhr(request)` que devuelve un 403 si la
  petición no lleva la cabecera. Devuelve `None` cuando es legítima
  para que el manejador continúe.
- `handler_inyectar` y `handler_finalizar` invocan el helper como
  primera comprobación, antes incluso de leer el cuerpo o el modo.
- En el código del panel (lado navegador), las dos llamadas
  `fetch` (`URL_INYECTAR` y `URL_FINALIZAR`) añaden
  `X-Requested-With: XMLHttpRequest` como cabecera. Los
  formularios HTML clásicos no pueden incluir cabeceras propias,
  así que un sitio externo no podría replicar la petición aunque
  las credenciales HTTP Basic siguieran guardadas.

**Pruebas añadidas** (`tests/agente_profesor/test_handlers.py`):

- `TestHandlerInyectar::test_post_sin_cabecera_xhr_devuelve_403`:
  verifica que el punto de acceso rechaza con 403 los POST sin la cabecera.
- `TestHandlerInyectar::test_finalizar_sin_cabecera_xhr_devuelve_403`:
  análogo para el punto de acceso de finalización.

**Migración de pruebas existentes:** las pruebas previas que hacían POST
sin la cabecera se actualizaron para incluirla (clase atributo
`HEADERS_XHR` en `TestHandlerInyectar`).

### 8.7 — H7: validación de `id_grupo` y `clave_escenario`

**Fichero modificado:**
`agente_profesor/web/handlers.py` (`handler_inyectar`).

**Cambios:**

- Antes de invocar al behaviour, el manejador valida que `id_grupo`
  esté en el conjunto de IDs de `agente.grupos`. Si no, devuelve
  400 con un mensaje específico que incluye los grupos válidos.
- Si `clave_escenario` viene presente, se valida contra
  `claves_escenarios()` del catálogo. Si no es una clave conocida,
  devuelve 400 e indica al cliente que consulte
  `/supervisor/api/escenarios` para ver el catálogo válido.
- Importación local de `claves_escenarios` para no arrastrar la
  dependencia del catálogo en manejadores que no la necesitan (mismo
  patrón que en `handler_escenarios`).

**Pruebas añadidas** (`tests/agente_profesor/test_handlers.py`):

- `TestHandlerInyectar::test_grupo_desconocido_devuelve_400_con_mensaje`:
  verifica el rechazo con mensaje específico.
- `TestHandlerInyectar::test_clave_escenario_desconocida_devuelve_400`:
  análogo para escenario.

### 8.8 — H8: punto de acceso de logout HTTP Basic

**Ficheros modificados:**

- `agente_profesor/web/handlers.py`: manejador nuevo `handler_logout`
  registrado en `GET /supervisor/logout`.
- `agente_profesor/web/templates/supervisor.html`: enlace "Cerrar
  sesión" en la cabecera, junto al toggle de tema.
- `agente_profesor/web/static/supervisor.css`: estilo `.sv-logout-link`
  consistente con los botones del header.

**Cambios:**

- HTTP Basic no define logout formal: los navegadores cachean las
  credenciales hasta cerrar el proceso. El truco habitual es
  responder con un `realm` distinto al usado para autenticar; los
  navegadores actuales lo interpretan como invalidación de las
  credenciales antiguas.
- El manejador distingue dos casos:
  - **Sin `Authorization` en la petición**: el panel está arrancado
    sin auth o la sesión ya está cerrada. Devuelve 200 con un
    mensaje informativo.
  - **Con `Authorization`**: devuelve 401 con
    `WWW-Authenticate: Basic realm="logout-supervisor"`, distinto
    del realm `"Supervisor Villa Olivar"` usado por el middleware.
    El navegador descarta las credenciales cacheadas.

**Pruebas añadidas** (`tests/agente_profesor/test_handlers.py`):

- `TestHandlerLogout::test_logout_sin_credenciales_responde_200_informativo`.
- `TestHandlerLogout::test_logout_con_credenciales_devuelve_401_realm_distinto`:
  verifica el cambio de realm en la cabecera `WWW-Authenticate`.

### 8.9 — H9: bucle SSE captura cualquier excepción

**Fichero modificado:**
`agente_profesor/web/handlers.py` (`handler_sse`).

**Cambio:** la cláusula `except Exception` añadida durante la
implementación de H2 ya cubre este hallazgo. Antes, una
`json.JSONEncodeError` o un `KeyError` propagaba fuera del manejador
sin log; ahora se captura, se registra con `logger.exception(...)`
(traceback completo) y la suscripción se cierra de forma controlada.

**Pruebas:** la regresión la cubre la prueba
`TestLimpiezaSuscriptorSSE::test_excepcion_inesperada_no_deja_cola_huerfana`
(§8.2): si la nueva cláusula no atrapase la excepción, la cola no
se limpiaría y la prueba fallaría.

### 8.10 — H10: aviso de desconexión SSE en el panel

**Ficheros modificados:**

- `agente_profesor/web/templates/supervisor.html`: nuevo banner
  `#sv-banner-desconexion` con icono de alerta, texto explicativo y
  botón "Recargar". Marcado con `role="alert"` y `aria-live="assertive"`
  para lectores de pantalla.
- `agente_profesor/web/static/supervisor.css`: clases
  `.sv-banner-desconexion`, `.sv-banner-icono`, `.sv-banner-texto`,
  `.sv-banner-recargar`.
- `agente_profesor/web/static/supervisor.js`: contador
  `fallosConsecutivosSSE`, constante `LIMITE_FALLOS_SSE = 4`,
  oyente de eventos `addEventListener("open", ...)` que reinicia
  el contador al reconectar, y `onerror` que lo incrementa y
  muestra el aviso al superar el umbral.

**Comportamiento:** EventSource reintenta de forma silenciosa cada
~3 s; con cuatro fallos consecutivos (≈12 s) se considera que la
caída no es transitoria. El banner se muestra hasta que llegue el
siguiente `open` (reconexión exitosa) o el usuario pulse "Recargar".

**Pruebas:** la lógica del aviso vive íntegramente en el panel y
depende del comportamiento real de `EventSource`. No se añade
prueba unitaria automática porque equivaldría a probar el
simulador en lugar del navegador real; el comportamiento
esperado se documenta para la verificación manual.

### 8.11 — H11: caché de plantilla y página de recuperación

**Fichero modificado:**
`agente_profesor/web/handlers.py` (`handler_index`).

**Cambios:**

- Variable de módulo `_html_principal_cache: Optional[str] = None`.
- Constante `HTML_RECUPERACION` con un HTML autocontenido (~30
  líneas) que **no depende de `/static`**, así sigue siendo legible
  aunque CSS y JS también estén rotos.
- `handler_index` carga la plantilla en la primera petición y la
  guarda en cache. En peticiones posteriores la sirve desde memoria
  sin tocar el disco.
- Si la plantilla no se encuentra en disco, el manejador responde
  **503 Service Unavailable** con `HTML_RECUPERACION` en lugar del
  antiguo "Error: plantilla supervisor.html no encontrada" en
  texto plano con 404. El 503 transmite mejor "estoy vivo pero
  degradado" y la página guía al profesor con pasos concretos
  (verificar despliegue, permisos, reiniciar).

**Pruebas añadidas** (`tests/agente_profesor/test_handlers.py`,
`TestHandlerIndexCacheado`):

- `test_devuelve_html_principal_con_200`: tras vaciar la caché, el
  primer GET devuelve 200, sirve HTML válido y deja la caché poblada.
- `test_segunda_peticion_se_sirve_desde_cache`: sustituye dinámicamente
  `builtins.open` para contar lecturas; tras la segunda petición,
  la plantilla **no** se ha vuelto a leer.
- `test_plantilla_ausente_devuelve_pagina_de_recuperacion`: fuerza
  `FileNotFoundError` y verifica que el manejador responde 503 con un
  HTML que menciona la ruta de la plantilla y los puntos de acceso aún
  vivos.

### 8.12 — H12: saneo de la clase CSS y escapado del estado

**Fichero modificado:**
`agente_profesor/web/static/supervisor.js`.

**Cambios:**

- Función nueva `claseCSSSegura(texto)` que sustituye cualquier
  carácter fuera de `[A-Za-z0-9_-]` por `_`. Defiende ante futuros
  valores de `EstadoSeguimiento` con espacios o caracteres especiales
  que romperían el selector CSS.
- En la fila de la tabla de seguimientos:

  ```javascript
  // antes
  <td><span class="sv-estado-tag ${s.estado}">${s.estado}</span></td>
  // después
  <td><span class="sv-estado-tag ${claseCSSSegura(s.estado)}">${escaparHTML(s.estado)}</span></td>
  ```

- En la cabecera del modal de detalle: misma transformación, con
  `claseCSSSegura` en el atributo `class` y `escaparHTML` en el texto
  visible. Ambos sitios estaban duplicados; ahora son consistentes con
  el resto del archivo.

**Pruebas:** la corrección es exclusivamente JavaScript del navegador.
Como en H10, no se añade prueba unitaria porque sería testear el
mock; la lógica está aislada en una función pura de seis líneas
con riesgo de regresión bajo. La cobertura efectiva la aporta la
restricción del enum `EstadoSeguimiento` en lado del servidor (los valores
permitidos son letras mayúsculas y guion bajo) y la inspección manual
del DOM al abrir el panel.

### 8.13 — H13: BOM UTF-8 en los CSV exportados

**Ficheros modificados:**
`agente_profesor/web/handlers.py` (constante nueva, helper
`_respuesta_csv` y volcado a disco al finalizar).

**Cambios:**

- Constante nueva `BOM_UTF8 = "﻿"`. Se documenta en su comentario
  por qué es necesaria: Excel en Windows interpreta los CSV sin BOM
  como ANSI por defecto y muestra `Caf\xc3\xa9` en lugar de `Café`.
- `_respuesta_csv` antepone el BOM al cuerpo de la respuesta solo si
  no está ya presente (la función queda idempotente). El cambio centra
  la corrección en un único punto: los tres tipos de CSV
  (`seguimientos`, `resumen`, `log`) y los dos contextos (vivo y
  ejecución histórica) lo heredan automáticamente.
- `_volcar_csvs_a_disco` (utilizado al pulsar Finalizar) también
  antepone el BOM antes de escribir cada fichero a disco, para que
  los CSV almacenados en `<dir_db>/exportaciones_csv/<marca>/` se
  abran correctamente al revisarlos a posteriori en Excel.
- Las funciones `_csv_seguimientos`, `_csv_resumen` y `_csv_log` siguen
  produciendo CSV sin BOM. Mantenerlas «limpias» preserva las pruebas
  existentes (`TestGeneradoresCSV`) y permite encadenar el resultado
  con otras herramientas que no esperen BOM.

**Pruebas añadidas** (`tests/agente_profesor/test_handlers.py`,
`TestBomUtf8EnCsv`):

- `test_respuesta_csv_antepone_bom_si_falta`: la respuesta construida
  por `_respuesta_csv` empieza por el carácter `﻿`.
- `test_respuesta_csv_no_duplica_bom`: si la cadena ya viene con BOM,
  no se duplica.
- `test_csv_descargado_empieza_por_bom`: petición HTTP completa al
  punto de acceso `GET /supervisor/api/csv/seguimientos`; los bytes crudos
  del cuerpo empiezan por la secuencia UTF-8 del BOM (`EF BB BF`).

### 8.14 — H14: límites del panel configurables desde YAML

**Ficheros modificados:**

- `agente_profesor/config_profesor.yaml`: nueva sección
  `panel.limites` con tres claves (`log_en_memoria`,
  `log_recientes_panel`, `cola_sse`) y valores por defecto
  documentados.
- `agente_profesor/agente_supervisor.py`: en `setup()`, el agente
  lee la sección y publica tres atributos públicos
  (`limite_log_en_memoria`, `limite_log_recientes_panel`,
  `tamano_cola_sse`). El `deque` de `log_eventos` ya nace con
  `maxlen=self.limite_log_en_memoria`. Si la sección falta, los
  atributos toman los valores históricos (500/200/50) declarados
  como `LIMITE_LOG_EN_MEMORIA`,
  `LIMITE_LOG_RECIENTES_PANEL_DEFECTO` y `TAMANO_COLA_SSE_DEFECTO`.
- `agente_profesor/web/handlers.py`: helper nuevo
  `_limite_panel(agente, atributo, defecto)` que lee el atributo
  del agente y cae al defecto del módulo si no existe (caso de
  pruebas con agente simulado o de despliegues sin la sección
  `panel.limites`). Tanto `_construir_estado` (recorte del registro
  enviado al panel) como `handler_sse` (tamaño máximo de la cola
  por suscriptor) consumen este helper.

**Cambios clave de comportamiento:**

- Para subir el tope del registro en sesiones largas, el profesor solo
  edita el YAML; ningún literal queda en `.py`.
- Las constantes `LIMITE_LOG_RECIENTES` y `TAMANO_COLA_SSE` del
  módulo `manejadores` siguen existiendo como respaldo y como puerta
  de compatibilidad para las pruebas previas.

**Pruebas añadidas** (`tests/agente_profesor/test_handlers.py`,
`TestLimitesPanelConfigurables`):

- `test_devuelve_valor_del_agente_cuando_lo_expone`: verifica que
  `_limite_panel` lee el atributo del agente cuando está presente.
- `test_cae_al_defecto_si_el_agente_no_lo_expone`: agente simulado
  sin el atributo → respaldo del módulo.
- `test_recorta_log_segun_el_limite_del_agente`: con 10 eventos en
  `log_eventos` y `limite_log_recientes_panel = 3`, la instantánea de
  `_construir_estado` solo incluye 3.

### 8.15 — H15: columnas declarativas en las tablas del panel

**Fichero modificado:**
`agente_profesor/web/static/supervisor.js`.

**Cambios:**

- Dos arrays nuevos a nivel de módulo: `COLUMNAS_SEGUIMIENTOS` y
  `COLUMNAS_ESTADOS`. Cada entrada es `{etiqueta, render}`, donde
  `render(registro)` devuelve el HTML ya escapado de la celda.
- Función nueva `construirTabla(filas, columnas, alClicarFila)`
  que genera el `<thead>` a partir de las etiquetas y el `<tbody>`
  iterando los `render`. Si se pasa `alClicarFila`, cada fila
  recibe un listener de click (la tabla de seguimientos abre el
  modal; la de estados no es clicable).
- `crearTablaSeguimientos` y `crearTablaEstados` se reducen a
  comprobar si hay datos y delegar en `construirTabla`. Antes
  ocupaban 50 líneas con HTML duplicado; ahora son 10 líneas cada
  una.

**Cómo se añade un campo nuevo (`recursos`, `prioridad_actual`...):**
basta con sumar una entrada al array correspondiente, p. ej.:

```javascript
{ etiqueta: "Recursos", render: (e) => escaparHTML(e.recursos || "—") },
```

La cabecera y el cuerpo se generan a partir del array sin tocar
ni el HTML ni el resto del archivo.

**Pruebas:** la corrección es exclusivamente JavaScript del
navegador. Como en H10 y H12, no se añade prueba unitaria; la
verificación es la propia validación sintáctica con
`node -c agente_profesor/web/static/supervisor.js` (que pasa) y
la inspección manual del DOM (las tablas siguen renderizándose
con las mismas columnas).

### 8.16 — H16: marcas temporales con zona horaria

**Ficheros modificados:**

- `agente_profesor/web/handlers.py`: helper nuevo `_ahora_aware()`
  que devuelve `datetime.now().astimezone()`. `_construir_estado`
  lo usa para `_actualizado_en`; `handler_ejecucion_detalle` para
  el `timestamp` de display; `_volcar_csvs_a_disco` para el nombre
  de la subcarpeta de exportación; `handler_finalizar` para el
  `ts` del aviso de cierre. Centralizar en un único helper deja la
  intención visible: «esta marca tiene que ser tz-aware».
- `agente_profesor/agente_supervisor.py`: `registrar_evento` ahora
  ancla la marca con `astimezone()` y añade el campo `ts_iso` al
  evento (formato ISO 8601 con offset, p. ej. `+02:00`). El `ts`
  corto (`HH:MM:SS`) se conserva para la columna del panel; el
  `ts_iso` es el que viaja por SSE para correlación con otros
  sistemas. La persistencia (`AlmacenSupervisor.guardar_evento_log`)
  no lee `ts_iso`, así que la BD sigue intacta.
- `agente_profesor/comportamientos/sondeo.py`:
  `procesar_estado_agente_recibido` cambia
  `datetime.now().isoformat()` por
  `datetime.now().astimezone().isoformat()` para `marca_temporal`.

**Por qué solo afecta a la serialización:** `datetime.now()`
devuelve un objeto fecha-hora **sin** zona asociada (el llamado
*naive datetime*); su `isoformat()` no añade sufijo. Con
`astimezone()` ese objeto queda anclado a la zona local del
proceso, y el ISO resultante incluye una marca explícita
(`...+02:00`, `...-05:00`...). No se cambia el reloj físico ni
se asume UTC: simplemente se hace visible la zona que ya
existía implícitamente.

**Pruebas añadidas** (`tests/agente_profesor/test_handlers.py`,
`TestMarcasTemporalesConZona`):

- `test_ahora_aware_devuelve_datetime_con_tz`: `_ahora_aware()`
  produce un datetime con `tzinfo` no nulo y `utcoffset()`
  definido.
- `test_actualizado_en_lleva_offset_de_zona`: la instantánea de
  `_construir_estado` trae `_actualizado_en` con sufijo `+HH:MM`,
  `-HH:MM` o `Z` (las tres formas válidas de cierre ISO con zona).

### 8.17 — H17: orden BD → memoria → SSE en las mutaciones

**Fichero modificado:**
`agente_profesor/agente_supervisor.py`
(`registrar_seguimiento` y `registrar_evento`).

**Cambios:**

- En los dos métodos, la persistencia en SQLite se ejecuta
  **antes** de actualizar la estructura en memoria. Antes, la
  memoria se modificaba primero y luego se llamaba al almacén;
  si la base de datos lanzaba ``OSError`` (disco lleno, fichero
  bloqueado, base corrupta), la memoria quedaba "por delante" y
  una petición a ``GET /api/state`` devolvía un seguimiento que
  la base de datos no conocía.
- El nuevo orden, **base de datos → memoria → SSE**, garantiza
  que la memoria nunca contenga registros que el almacén no haya
  aceptado. Si la persistencia falla, la excepción propaga al
  comportamiento que invocó el método y este decide cómo
  reaccionar.
- Las cadenas de documentación de los métodos recogen
  explícitamente la limitación que queda: la pareja (confirmación
  en la base de datos, evento SSE entregado al cliente) **no es
  atómica**. Si el proceso muere entre esos dos pasos, el cliente
  no recibe ese evento concreto, pero **lo recupera** en la
  siguiente lectura de ``/api/state``: el panel se rehidrata
  desde memoria y base de datos, no solo desde el flujo SSE.
  Documentar la limitación es la actuación recomendada en
  contexto docente, tal como propone el propio §4.6.

**Pruebas añadidas** (`tests/agente_profesor/test_agente_supervisor.py`,
`TestConsistenciaMemoriaPersistencia`):

- `test_seguimiento_no_entra_en_memoria_si_falla_la_bd`: con un
  almacén falso que lanza ``OSError`` en ``guardar_seguimiento``,
  el dict ``seguimientos`` permanece intacto.
- `test_evento_no_entra_en_log_si_falla_la_bd`: análogo para el
  registro de eventos.

### 8.18 — H18: contrato explícito del agente del modo consulta

**Ficheros añadidos / modificados:**

- **Nuevo:** `agente_profesor/agente_consulta.py`, con dos
  piezas:
  - ``AgenteSupervisorPanel``: protocolo de tipado (``typing.Protocol``)
    marcado como ``runtime_checkable``. Documenta los atributos
    (``jid``, ``modo``, ``es_agente_vivo``, ``grupos``,
    ``seguimientos``, ``log_eventos``, ``timeouts``, ``almacen``)
    y los métodos (``registrar_seguimiento``, ``registrar_evento``)
    que cualquier agente expuesto al panel debe ofrecer.
  - ``AgenteConsulta``: clase concreta con esos atributos y con
    los dos métodos de cambio de estado implementados como
    **operaciones nulas deliberadas**: dejan un aviso a nivel
    ``DEBUG`` y no propagan errores. Si un manejador intenta
    escribir desde el modo consulta (algo que no debería ocurrir,
    pero podría introducirse en una iteración futura), el panel
    sigue funcionando en lugar de fallar con ``AttributeError``.
- `profesor_main.py`: el ``SimpleNamespace`` con ocho campos
  sueltos se sustituye por
  ``AgenteConsulta(almacen=..., grupos=..., timeouts=...)``. Se
  eliminan las importaciones de ``deque`` y ``SimpleNamespace``
  que ya no se usan en este fichero.

**Beneficio práctico:** quien lea `profesor_main.py` ya no
necesita adivinar qué interfaz se le exige al "agente" del modo
consulta. La clase concreta y el protocolo sirven de
documentación viva, y `isinstance(x, AgenteSupervisorPanel)` (en
las pruebas) comprueba automáticamente que cualquier
implementación futura cumple con el contrato.

**Pruebas añadidas** (`tests/agente_profesor/test_agente_consulta.py`):

- `TestAgenteConsultaContrato::test_atributos_basicos_inicializados`:
  el constructor inicializa los ocho atributos exigidos por el
  panel con valores razonables por defecto.
- `TestAgenteConsultaContrato::test_acepta_grupos_y_timeouts_iniciales`:
  los argumentos ``grupos`` y ``timeouts`` se copian para evitar
  acoplamientos con las estructuras de quien las pasa.
- `TestAgenteConsultaContrato::test_cumple_el_protocolo_runtime`:
  ``isinstance(agente, AgenteSupervisorPanel)`` devuelve
  ``True``; cualquier omisión accidental futura del contrato
  fallaría aquí.
- `TestAgenteConsultaMutacionesNoOp::test_registrar_seguimiento_no_modifica_estado`:
  la operación nula no propaga excepciones ni modifica
  ``seguimientos``.
- `TestAgenteConsultaMutacionesNoOp::test_registrar_evento_no_modifica_log`:
  análogo para ``log_eventos``.

### 8.19 — H19: mensajes consistentes en pestañas vacías

**Fichero modificado:**
`agente_profesor/web/static/supervisor.js`
(`crearPanelResumen`, `crearPanelLog`).

**Cambios:**

- `crearPanelLog`: la rama de "registro vacío" devolvía un `<div>` con
  estilos en línea (``style="color:var(--muted);padding:14px"``)
  inconsistente con el resto del panel. Ahora usa `crearVacio(...)`
  como las demás pestañas, con un mensaje específico que explica
  qué eventos publica el supervisor.
- `crearPanelResumen`: cuando el total de seguimientos es cero, la
  rejilla se ocultaba detrás de cuatro tarjetas de "0" y los
  repartos vacíos no aparecían. Ahora se devuelve directamente un
  mensaje generado por `crearVacio(...)` con un texto guía ("Inyecta un
  incidente desde el botón de la cabecera o espera a la primera
  respuesta del grupo"). Quita la sensación de "panel roto" que
  los grupos abriendo la URL antes del primer sondeo experimentaban.

**Pruebas:** cambio íntegramente en el panel del navegador.
Validación: `node -c` y verificación manual desde el panel.

### 8.20 — H20: línea de tiempo ordenada y truncada

**Fichero modificado:**
`agente_profesor/web/static/supervisor.js` (`abrirModalSeguimiento`)
y `agente_profesor/web/static/supervisor.css` (clase nueva
`.sv-timeline-truncado`).

**Cambios:**

- Constante nueva `LIMITE_EVENTOS_TIMELINE = 100`. Ningún protocolo
  actual genera tantos eventos por seguimiento; el tope solo entra
  en juego si en el futuro se añaden reintentos o eventos
  paralelos.
- Antes de renderizar, los eventos se **copian** con `slice()` y se
  ordenan ascendentemente por `instante` (ISO 8601 ordena
  lexicográficamente como cronológicamente, así que un `sort` de
  cadenas basta). Después se trunca a `LIMITE_EVENTOS_TIMELINE`. El
  orden por `instante` blinda el modal frente a llegadas fuera de
  orden vía SSE o reentradas del receptor.
- Si la lista se trunca, se añade al final un aviso visible
  ("Mostrando los primeros 100 eventos de N") con un estilo discreto
  (cursiva, borde punteado) que no compite con los eventos pero es
  detectable si el profesor lo busca.

**Pruebas:** cambio íntegramente en el panel del navegador;
misma justificación que H19 (verificación manual y `node -c`).

### 8.21 — H21: indicador de conexión con información emergente y `aria-label`

**Ficheros modificados:**

- `agente_profesor/web/templates/supervisor.html`: el `<div>`
  del punto de conexión añade `role="status"`,
  `aria-live="polite"`, `aria-label` y `title` con el texto
  inicial "comprobando…". Sin estos atributos los lectores de
  pantalla solo anunciaban "región" y los usuarios con ratón no
  veían nada al pasar por encima.
- `agente_profesor/web/static/supervisor.js`: función auxiliar
  nueva `actualizarIndicadorConexion(estadoConexion)` que
  centraliza color (`var(--ok)` / `var(--warn)`), `title` y
  `aria-label` según el estado (`"ok"` / `"warn"`). Los
  manejadores `open` y `onerror` del `EventSource` la invocan
  en lugar de tocar `dot.style.background` directamente: de
  esta forma color y texto no se desincronizan nunca.

**Beneficio:** un usuario con ratón ve "Conexión en tiempo real
activa..." al pasar el cursor; un usuario con lector de pantalla
oye el cambio de estado anunciado gracias a `aria-live="polite"`.

**Pruebas:** cambio íntegramente en el panel del navegador;
misma justificación que H19 (verificación manual y `node -c`).

### 8.22 — H22: pestaña activa persistida en `localStorage`

**Fichero modificado:**
`agente_profesor/web/static/supervisor.js`.

**Cambios:**

- Constante nueva `CLAVE_PESTANA_LS = "sv-pestana-activa"` y
  conjunto `TABS_VALIDAS` con los cuatro identificadores
  conocidos.
- Al iniciarse el panel, `pestanaActiva` se recupera desde
  `localStorage.getItem(CLAVE_PESTANA_LS)`. Si el valor guardado
  no está en `TABS_VALIDAS` (porque una versión futura renombró
  o eliminó esa pestaña), se cae al valor por defecto
  `"seguimientos"`. Esta comprobación defiende ante datos
  almacenados por una versión antigua.
- Cuando el usuario pulsa una pestaña, la elección se guarda en
  `localStorage` antes de redibujar. Tras recargar la página o
  reabrir el panel, el profesor encuentra la pestaña en la que
  estaba revisando.

**Pruebas:** cambio íntegramente en el panel del navegador;
misma justificación que H19 (verificación manual y `node -c`).

### 8.24 — H23: semántica ARIA del panel principal

**Ficheros modificados:**

- `agente_profesor/web/templates/supervisor.html`: refuerzo ARIA
  en los tres diálogos del panel y en el tabpanel.
- `agente_profesor/web/static/supervisor.js`: tabs accesibles,
  ``construirTabla`` con soporte de ``<caption>``, ``crearTablaReparto``
  emite caption oculto, modal de seguimiento enlaza
  ``aria-labelledby`` con un heading dinámico.
- `agente_profesor/web/static/supervisor.css`: utility nueva
  ``.sv-sr-only`` (patrón "visually hidden" recomendado por WAI-ARIA).

**Cambios concretos:**

- **Tabs (patrón "tabs" de WAI-ARIA):**
  - El contenedor `#sv-tabs` ya tenía ``role="tablist"`` y
    ``aria-label="Secciones del panel"``. Cada botón generado por
    ``renderizarTabs`` añade ahora ``id="sv-tab-{id}"``,
    ``role="tab"``, ``aria-selected="true"|"false"``,
    ``aria-controls="sv-panel-content"`` y ``tabindex="0"`` en el
    activo / ``"-1"`` en el resto. El badge numérico recibe
    ``aria-hidden="true"`` para no contaminar la lectura del nombre
    de la pestaña.
  - El tabpanel ``#sv-panel-content`` recibe
    ``aria-labelledby="sv-tab-{activo}"`` al inicializarse y se
    actualiza con cada cambio de pestaña, así el lector anuncia
    "Seguimientos, panel" en lugar de "región".
  - El tabpanel también lleva ``tabindex="0"`` para ser focuseable
    al saltar desde el tablist, lo que permite leer el contenido
    con teclas estándar de lectura por bloque.
- **Tablas:**
  - ``construirTabla(filas, columnas, alClicarFila, caption)``
    acepta un nuevo argumento ``caption``. Cuando está presente,
    se emite ``<caption class="sv-sr-only">…</caption>`` antes del
    ``<thead>``. Las dos tablas dinámicas (seguimientos y estados
    de agentes) reciben textos descriptivos ad-hoc que explican
    columnas y propósito.
  - ``<th>`` lleva ``scope="col"`` para que el lector relacione cada
    celda con su cabecera.
  - ``crearTablaReparto`` emite también ``<caption class="sv-sr-only">``
    reutilizando el ``titulo`` que ya pinta el ``<h3>``.
- **Modales:**
  - ``#inyectar-overlay``: ``aria-modal="true"`` y
    ``aria-labelledby="inyectar-titulo"`` (id añadido al ``<h3>``
    del formulario).
  - ``#modal-overlay`` (detalle de seguimiento):
    ``aria-modal="true"`` y ``aria-labelledby="modal-titulo"``;
    ``abrirModalSeguimiento`` etiqueta ahora el ``<h3>`` con
    ``id="modal-titulo"`` para que el lector anuncie el nombre del
    seguimiento al abrirse el modal.
  - ``#sv-fin-overlay`` (alertdialog de finalización):
    ``aria-modal="true"``, ``aria-labelledby="sv-fin-titulo"`` y
    ``aria-describedby="sv-fin-mensaje"``; el icono decorativo se
    marca con ``aria-hidden="true"``.
- **CSS — utility `.sv-sr-only`:** patrón "visually hidden"
  estándar (clip + position absolute + width/height 1px) para
  contenido que se publica en el árbol de accesibilidad pero no
  ocupa espacio visual. Lo usan los captions y, si en el futuro
  se necesitan más etiquetas semánticas, está disponible.

**Pruebas:** la verificación es manual con un lector de pantalla
(VoiceOver / NVDA) y navegación por teclado. La sintaxis se valida
con ``node -c agente_profesor/web/static/supervisor.js``. Esta
clase de pruebas no se automatiza en la suite por las razones ya
documentadas para H10, H12, H15 y H19–H22.

### 8.25 — Resumen de la suite tras los cambios

```
$ python -m pytest tests/ -q
184 passed in 1.08s
```

Distribución de las pruebas nuevas por hallazgo:

| Hallazgo | Tests nuevos | Fichero                                              |
|----------|--------------|------------------------------------------------------|
| H1       | 2            | `test_sondeo.py::TestPurgaConsultasCaducadas`        |
| H2       | 1            | `test_integracion_estados_agentes.py::TestLimpieza…` |
| H3       | 0            | (no determinista; mitigación documentada)            |
| H4       | 0            | (timing de apagado, no determinista)                 |
| H5       | 2            | `test_inyector.py::TestIdempotenciaInyeccion`        |
| H6       | 2            | `test_handlers.py::TestHandlerInyectar` (CSRF)       |
| H7       | 2            | `test_handlers.py::TestHandlerInyectar` (validación) |
| H8       | 2            | `test_handlers.py::TestHandlerLogout`                |
| H9       | 0            | (cubierto por la prueba de H2)                         |
| H10      | 0            | (panel, sin prueba unitaria fiable)                 |
| H11      | 3            | `test_handlers.py::TestHandlerIndexCacheado`         |
| H12      | 0            | (panel, idéntica justificación que H10)           |
| H13      | 3            | `test_handlers.py::TestBomUtf8EnCsv`                 |
| H14      | 3            | `test_handlers.py::TestLimitesPanelConfigurables`    |
| H15      | 0            | (panel declarativo, validación con `node -c`)     |
| H16      | 2            | `test_handlers.py::TestMarcasTemporalesConZona`      |
| H17      | 2            | `test_agente_supervisor.py::TestConsistenciaMemoria…`|
| H18      | 5            | `test_agente_consulta.py` (contrato + operaciones nulas)        |
| H19–H22  | 0            | (UX íntegramente en el panel, validación con `node -c` y revisión manual)   |
| H23      | 0            | (ARIA íntegramente en el panel, validación con lector de pantalla y revisión manual)|
| **Total**| **29**       |                                                      |

**Cierre.** Todos los hallazgos detectados en la auditoría (H1–H23)
están aplicados y verificados. Los riesgos no detectados pero
potenciales recogidos en §5 (instancias duplicadas del supervisor en
una misma máquina, auditoría exhaustiva de contraste WCAG AA,
añadido de `lang="es"` ya presente al `<html>` desde la versión
inicial) quedan documentados como temas para futuras iteraciones,
no como hallazgos de la auditoría actual.

---

*Fin del informe.*
