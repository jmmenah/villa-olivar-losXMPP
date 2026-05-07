# Características del agente supervisor para las pruebas de integración del grupo

**Agente:** `profesor_emergencias@<dominio_xmpp>`
**Proyecto:** Villa Olivar — Nivel 2 (SPADE-LLM + ADK)
**Asignatura:** Sistemas Multiagente — Grado en Ingeniería Informática
**Universidad de Jaén — Departamento de Informática**
**Curso:** 2025-2026
**Documento complementario a:** `docs/agente_profesor/diseno_inicial.md`
**Fecha:** 2026-04-30

---

## 1. Propósito del documento

El diseño inicial del agente supervisor (`diseno_inicial.md`)
describe **qué hace el supervisor por dentro**. Este documento
describe **qué contrato externo expone**, con el detalle suficiente
para que los grupos puedan **escribir pruebas que verifiquen la
integración de su sistema con el supervisor sin necesidad de
disponer del supervisor real**.

Es decir, este documento responde a tres preguntas:

1. **Identidad y conexión.** ¿Cómo se identifica el supervisor en
   la red XMPP y qué configuración necesita el grupo para hablar
   con él?
2. **Contrato observable.** ¿Qué mensajes envía exactamente, con
   qué metadatos FIPA-ACL y con qué cuerpo JSON? ¿Qué espera
   recibir y en qué plazo?
3. **Interfaz visual y trazas.** ¿Qué muestra el supervisor en
   pantalla y en sus ficheros de salida? Esto es importante porque
   las pruebas del grupo pueden inspeccionar esas trazas para
   validar comportamientos que no son directamente observables
   desde sus propios agentes.

El documento se organiza alrededor del Hito 4 del Nivel 2 (README
§608–§623), en el que los grupos deben escribir, entre otras, las
pruebas `test_centralita_protocolo_supervisor` y
`test_consulta_estado_todos_agentes`.

---

## 2. Modos de uso del supervisor desde las pruebas del grupo

El supervisor se puede usar en las pruebas del grupo en **dos
modos**, que cubren distintos niveles de la pirámide de pruebas.
Los grupos deben emplear el modo adecuado a cada prueba.

### 2.1. Modo accesorio (*fixture*) — sin red, sin XMPP

Es el modo recomendado para las pruebas del Hito 4. El grupo
importa un módulo ligero distribuido junto con la ontología:

```python
from ontologia.fixtures_supervisor import (
    construir_datos_emergencia,
    construir_consulta_estado,
    parsear_informe_resolucion,
    parsear_estado_agente,
)
```

Estos auxiliares (en inglés *helpers*) construyen y validan los
modelos Pydantic exactamente como lo haría el supervisor real, pero
**sin necesidad de Prosody, sin red y sin agentes vivos**. Las
pruebas instancian sus propios agentes con `aioxmpp` o con el bus
de mensajes simulado de SPADE y verifican que el comportamiento
coincide con el contrato.

El módulo `fixtures_supervisor` se distribuye como **solo lectura**,
igual que `modelos_compartidos.py`. Garantiza que las pruebas del
grupo se mantengan estables aunque el supervisor real evolucione.

### 2.2. Modo banco de pruebas (con XMPP real)

Es el modo que el profesor usa para corregir y el que los grupos
pueden emplear opcionalmente para pruebas de extremo a extremo
(en inglés *end-to-end*). Requiere arrancar el supervisor real
contra el Prosody local de `docker-compose.yml`. Se marca con
`@pytest.mark.integration` para poder excluirlo del lote rápido.

Los grupos no necesitan este modo para superar el Hito 4: basta
con el modo accesorio (*fixture*). El supervisor real no se
distribuye con el código del grupo.

---

## 3. Identidad y configuración pública del supervisor

### 3.1. JID y dominio

El supervisor se identifica siempre con un JID de la forma
`profesor_emergencias@<dominio_xmpp>`. El dominio depende del perfil activo
en el `config.yaml` del grupo:

| Perfil       | Dominio                | JID resultante                          |
|--------------|------------------------|------------------------------------------|
| `local`      | `localhost`            | `profesor_emergencias@localhost`         |
| `docker`     | `localhost`            | `profesor_emergencias@localhost`         |
| `servidor`   | `sinbad2.ujaen.es`     | `profesor_emergencias@sinbad2.ujaen.es`  |

Las pruebas del grupo **no deben fijar el JID directamente en el
código** (en inglés *hardcode*). Lo deben construir leyendo el
dominio del perfil XMPP activo, igual que se hace para los agentes
del grupo (regla universal de `~/.claude/templates/sma-python.md`).

### 3.2. Variables de configuración relevantes para el grupo

El grupo no necesita ningún campo adicional en su `config.yaml`
para hablar con el supervisor. Sí se le permite añadir,
opcionalmente, un bloque de constantes simbólicas para sus pruebas:

```yaml
supervisor:
  jid_local: "profesor_emergencias@localhost"
  timeout_agree_segundos: 5
  timeout_informe_segundos: 180
```

Estos valores **reflejan** los del supervisor (sección 5.4) y
permiten al grupo elegir umbrales de prueba sin acoplarse al
fichero de configuración interno del profesor.

---

## 4. Contrato del Protocolo 1 — Inyección de incidentes

El protocolo principal. Lo que el grupo debe verificar en sus
pruebas es que la **Centralita responde correctamente** a un
`request` de inyección.

### 4.1. Mensaje entrante (Supervisor → Centralita)

Campos FIPA-ACL fijados por el supervisor:

| Campo           | Valor                                            |
|-----------------|--------------------------------------------------|
| `to`            | JID de la Centralita del grupo (configurado).    |
| `sender`        | JID del supervisor (`profesor_emergencias@...`). |
| `performative`  | `request`                                        |
| `ontology`      | `villa_olivar_emergencias`                       |
| `language`      | `application/json`                               |
| `protocol`      | `fipa-request`                                   |
| `conversation_id` | UUID v4. **Mismo valor durante todo el seguimiento.** |
| `body`          | JSON serializado del modelo `DatosEmergencia`.   |

Cuerpo JSON garantizado. El supervisor siempre rellena los siete campos del
modelo; los grupos no deben asumir valores por defecto:

```json
{
  "tipo_mensaje": "alerta_emergencia",
  "id_emergencia": "8d3f1a2e-4b7c-4d2e-9a11-...",
  "tipo_emergencia": "incendio",
  "ubicacion": {
    "direccion": "Calle Mayor 14, Villa Olivar",
    "coordenadas": null
  },
  "prioridad": "alta",
  "descripcion": "Humo denso en planta segunda...",
  "marca_temporal": "2026-04-30T17:32:11.142000"
}
```

**Invariantes que las pruebas pueden y deben verificar:**

1. `id_emergencia` es un UUID v4 sintácticamente válido.
2. `tipo_emergencia` pertenece al enum `TipoEmergencia`.
3. `prioridad` pertenece al enum `Prioridad`.
4. `marca_temporal` es ISO-8601 parseable por `datetime.fromisoformat`.
5. `DatosEmergencia.model_validate_json(body)` no lanza `ValidationError`.

### 4.2. Confirmación esperada (Centralita → Supervisor)

| Campo           | Valor exigido                                        |
|-----------------|------------------------------------------------------|
| `to`            | JID del supervisor.                                  |
| `performative`  | `agree`                                              |
| `conversation_id` | El mismo que el del `request` recibido.            |
| `in_reply_to`   | El identificador del `request` recibido.             |
| `body`          | Vacío o cadena corta ignorable.                      |
| **Plazo**       | ≤ 5 s desde la recepción del `request`.              |

La prueba típica del grupo (`test_centralita_protocolo_supervisor`)
verifica que la Centralita produce un `agree` con esos metadatos
antes del plazo (*timeout*).

### 4.3. Informe final esperado (Centralita → Supervisor)

| Campo           | Valor exigido                                        |
|-----------------|------------------------------------------------------|
| `to`            | JID del supervisor.                                  |
| `performative`  | `inform`                                             |
| `ontology`      | `villa_olivar_emergencias`                           |
| `language`      | `application/json`                                   |
| `conversation_id` | El mismo que el del `request` recibido.            |
| `body`          | JSON serializado del modelo `InformeResolucion`.     |
| **Plazo**       | ≤ 180 s desde el envío del `agree`.                  |

El cuerpo del informe debe satisfacer:

1. `id_emergencia` es **idéntico** al del `request` original.
2. `tipo_emergencia` y `prioridad` coinciden con los del `request`.
3. `agentes_participantes` es una lista no vacía con los JIDs (o roles) de los
   especialistas que intervinieron.
4. `acciones_realizadas` es una lista no vacía de cadenas legibles.
5. `InformeResolucion.model_validate_json(body)` no lanza `ValidationError`.

### 4.4. Respuestas alternativas reconocidas

El supervisor reconoce dos respuestas alternativas como cierre legítimo del
protocolo (aunque puntúan negativamente en la corrección):

- `refuse` — La Centralita rechaza el incidente (por ejemplo, formato no
  reconocido). El supervisor cierra el seguimiento en estado `RECHAZADO`.
- `not-understood` — La Centralita declara no entender el contenido. Mismo
  efecto que `refuse`.

Los grupos pueden incluir pruebas negativas que comprueben que su Centralita
**nunca** envía estas dos performativas frente a un `DatosEmergencia` válido.

---

## 5. Contrato del Protocolo 2 — Consulta de estado

### 5.1. Mensaje entrante (Supervisor → Agente cualquiera)

| Campo           | Valor                                            |
|-----------------|--------------------------------------------------|
| `to`            | JID del agente consultado (Centralita o especialista). |
| `sender`        | JID del supervisor.                              |
| `performative`  | `query-ref`                                      |
| `ontology`      | `villa_olivar_emergencias`                       |
| `language`      | `application/json`                               |
| `body`          | JSON serializado de `ConsultaEstado`.            |

### 5.2. Respuesta esperada (Agente → Supervisor)

| Campo           | Valor exigido                                        |
|-----------------|------------------------------------------------------|
| `performative`  | `inform`                                             |
| `body`          | JSON serializado de `EstadoAgente`.                  |
| **Plazo**       | ≤ 2 s desde la recepción del `query-ref`.            |

Invariantes verificables:

1. `agente` coincide con el JID o rol del agente que responde.
2. `estado` es una cadena no vacía.
3. Si el agente está atendiendo un incidente, `emergencia_actual` contiene un
   `id_emergencia` previamente recibido.
4. `EstadoAgente.model_validate_json(body)` no lanza `ValidationError`.

La prueba `test_consulta_estado_todos_agentes` (README §622) recorre los cinco
agentes del grupo y verifica las cuatro invariantes en cada uno.

---

## 6. Catálogo de escenarios deterministas para las pruebas

El supervisor expone un catálogo cerrado y reproducible de escenarios. Los
las pruebas del grupo lo importan así:

```python
from ontologia.fixtures_supervisor import escenarios_referencia

datos = escenarios_referencia["incendio_alta"]
assert isinstance(datos, DatosEmergencia)
```

Catálogo mínimo garantizado (al menos un escenario por cada tipo de
emergencia, dos para los más frecuentes):

| Clave del catálogo            | `tipo_emergencia`      | `prioridad`  |
|-------------------------------|------------------------|--------------|
| `incendio_alta`               | `incendio`             | `alta`       |
| `incendio_critica`            | `incendio`             | `critica`    |
| `derrame_quimico_media`       | `derrame_quimico`      | `media`      |
| `accidente_trafico_media`     | `accidente_trafico`    | `media`      |
| `accidente_trafico_alta`      | `accidente_trafico`    | `alta`       |
| `inundacion_alta`             | `inundacion`           | `alta`       |
| `derrumbe_critica`            | `derrumbe`             | `critica`    |
| `otro_baja`                   | `otro`                 | `baja`       |

**Determinismo:** todos los escenarios devueltos por el catálogo tienen
`id_emergencia` y `marca_temporal` reproducibles a partir de la clave (UUID v5
con un espacio de nombres (*namespace*) fijo). Eso permite usar `pytest.mark.parametrize` sin
introducir dependencias temporales.

---

## 7. Interfaz visual del supervisor

El supervisor expone una interfaz web ligera basada en **`spade.web`** (la
misma que arrancan los agentes del grupo cuando llaman a
`agent.web.start()`). Se sirve por defecto en `http://localhost:10100/` y
está disponible mientras el supervisor está vivo.

La interfaz cumple un doble papel:

- Para el profesor, es el cuadro de mando de la corrección.
- Para el grupo, es **un oráculo legible** que las pruebas pueden usar como
  fuente de verdad cuando necesiten verificar comportamientos no observables
  desde sus propios agentes (por ejemplo, qué llegó al supervisor y en qué
  plazo).

### 7.1. Páginas y puntos de acceso (*endpoints*) obligatorios

La interfaz expone cuatro páginas y tres puntos de acceso
(*endpoints*) JSON estables. Los puntos de acceso son los que las
pruebas del grupo pueden consumir.

| Ruta                                | Tipo  | Contenido                                       |
|-------------------------------------|-------|--------------------------------------------------|
| `/`                                 | HTML  | Resumen de la sesión: número de incidentes, repartos por estado terminal, latencias medias. |
| `/seguimientos`                     | HTML  | Tabla de todos los seguimientos abiertos y cerrados. |
| `/seguimientos/<id_emergencia>`     | HTML  | Detalle de un seguimiento concreto, con su línea de tiempo. |
| `/agentes`                          | HTML  | Última respuesta de `EstadoAgente` por agente sondeado. |
| `/api/seguimientos`                 | JSON  | Lista de seguimientos serializados.              |
| `/api/seguimientos/<id_emergencia>` | JSON  | Un único seguimiento serializado.                |
| `/api/resumen`                      | JSON  | Métricas agregadas de la sesión.                 |

### 7.2. Visualización del listado de seguimientos

La página `/seguimientos` muestra una tabla con una fila por incidente
inyectado y las columnas siguientes:

1. `id_emergencia` (UUID corto, las primeras 8 cifras hexadecimales).
2. `grupo` destino (etiqueta legible, no el JID completo).
3. `tipo_emergencia` y `prioridad`.
4. `estado` actual del autómata (`PREPARADO`, `ENVIADO`, `ACEPTADO`,
   `RESUELTO`, `RECHAZADO`, `TIMEOUT`, `FALLIDO`).
5. `latencia_agree_ms` — Tiempo entre `request` y `agree`. Vacío si aún no se
   recibió el `agree` o si el seguimiento terminó en `TIMEOUT` antes.
6. `latencia_informe_ms` — Tiempo entre `agree` y `inform`. Vacío análogo.
7. Marca temporal de inicio del seguimiento.

Cada fila es un enlace al detalle (`/seguimientos/<id>`).

### 7.3. Visualización del detalle de un seguimiento

La página `/seguimientos/<id_emergencia>` muestra:

1. Cabecera con `id_emergencia` completo, grupo, tipo, prioridad y estado.
2. **Línea de tiempo** vertical con las transiciones del autómata, anotando
   la marca temporal absoluta y el delta respecto al evento anterior.
3. **Cuerpo del `request` enviado**, formateado como JSON legible.
4. **Cuerpo del `inform` recibido** (si existe), formateado como JSON legible.
5. Si el estado terminal es `FALLIDO`, el cuerpo bruto recibido y el mensaje
   de error de `model_validate_json()`.

### 7.4. Visualización del resumen de sesión

La página `/` (y el punto de acceso `/api/resumen`) muestran:

1. Número total de incidentes inyectados.
2. Reparto por estado terminal (`RESUELTO`, `RECHAZADO`, `TIMEOUT`, `FALLIDO`).
3. Latencia mediana y p95 de `agree` e `inform`.
4. Reparto por `tipo_emergencia`.
5. Reparto por grupo destino.

### 7.5. Visualización del estado de los agentes

La página `/agentes` lista, por cada agente sondeado, la **última**
respuesta `EstadoAgente` recibida y la marca temporal de la consulta. Permite
detectar de un vistazo qué agentes no han contestado nunca.

### 7.6. Compromiso de estabilidad de los puntos de acceso JSON

La forma de los tres puntos de acceso JSON (`/api/seguimientos`,
`/api/seguimientos/<id>`, `/api/resumen`) se considera parte del contrato
público del supervisor. Su esquema solo cambiará por **versión mayor** y se
documentará en `diseno_inicial.md`. Las pruebas del grupo pueden consumirlos
con confianza desde `httpx` o `requests` sin acoplarse a la representación
HTML.

Esquema mínimo de un seguimiento serializado:

```json
{
  "id_emergencia": "8d3f1a2e-4b7c-4d2e-9a11-...",
  "grupo": "g04",
  "estado": "RESUELTO",
  "tipo_emergencia": "incendio",
  "prioridad": "alta",
  "instante_envio": "2026-04-30T17:32:11.142000",
  "instante_agree": "2026-04-30T17:32:11.520000",
  "instante_informe": "2026-04-30T17:32:34.871000",
  "latencia_agree_ms": 378,
  "latencia_informe_ms": 23351,
  "informe": { "...": "InformeResolucion serializado o null" },
  "error": null
}
```

---

## 8. Trazas y ficheros de salida

Independientemente de la interfaz web, el supervisor escribe dos clases de
artefactos en disco. Las pruebas del grupo pueden inspeccionarlos.

### 8.1. Log estructurado

Fichero `logs/supervisor_<YYYYMMDD-HHMMSS>.jsonl` con una línea JSON por
evento. Esquema mínimo de cada línea:

```json
{
  "timestamp": "2026-04-30T17:32:11.142000",
  "evento": "request_enviado",
  "id_emergencia": "...",
  "grupo": "g04",
  "detalle": { "...": "..." }
}
```

Eventos garantizados: `request_enviado`, `agree_recibido`, `inform_recibido`,
`refuse_recibido`, `not_understood_recibido`, `timeout_agree`,
`timeout_informe`, `parseo_fallido`, `query_ref_enviado`,
`estado_agente_recibido`.

### 8.2. Volcado final de sesión

Fichero `resultados/sesion_<YYYYMMDD-HHMMSS>.json` que contiene la lista
completa de seguimientos cerrados al apagar el supervisor (Ctrl+C). Mismo
esquema que `/api/seguimientos`.

---

## 9. API programática para las pruebas del grupo

El módulo `ontologia/fixtures_supervisor.py` (solo lectura) expone
una API mínima pensada para las pruebas del Hito 4. No requiere
XMPP ni red.

```python
from ontologia.fixtures_supervisor import (
    construir_datos_emergencia,
    construir_consulta_estado,
    parsear_informe_resolucion,
    parsear_estado_agente,
    escenarios_referencia,
    JID_SUPERVISOR_LOCAL,
)
```

Funciones disponibles:

- `construir_datos_emergencia(clave: str) -> DatosEmergencia` — Devuelve un
  escenario del catálogo (sección 6) por su clave.
- `construir_consulta_estado(jid_destino: str) -> ConsultaEstado` — Crea un
  modelo `ConsultaEstado` válido apuntando al JID indicado.
- `parsear_informe_resolucion(body: str) -> InformeResolucion` — Atajo
  defensivo equivalente a `InformeResolucion.model_validate_json(body)`,
  con un mensaje de error en español si falla.
- `parsear_estado_agente(body: str) -> EstadoAgente` — Análogo para
  `EstadoAgente`.
- `escenarios_referencia: dict[str, DatosEmergencia]` — Catálogo completo.
- `JID_SUPERVISOR_LOCAL: str` — Constante simbólica
  `"profesor_emergencias@localhost"`, útil como `to`/`sender`
  simulado en pruebas con `aioxmpp.Message` o `spade.message.Message`.

Estas piezas son intencionadamente pequeñas: el grupo construye el
resto de la prueba usando las herramientas estándar de SPADE
(mensajes, plantillas y comportamientos —en inglés *behaviours*—).

---

## 10. Plantilla de pruebas del grupo

Las plantillas siguientes ilustran cómo las características anteriores se
traducen en código `pytest`. **No son código del supervisor**, son
código que el grupo añade en `tests/test_integracion.py`.

### 10.1. `test_centralita_protocolo_supervisor`

```python
import pytest
from spade.message import Message
from ontologia.modelos_compartidos import InformeResolucion
from ontologia.fixtures_supervisor import (
    construir_datos_emergencia,
    JID_SUPERVISOR_LOCAL,
)

@pytest.mark.asyncio
async def test_centralita_protocolo_supervisor(centralita_arrancada):
    """La Centralita debe responder con `agree` en ≤ 5 s y con un
    `inform` que contenga un InformeResolucion válido en ≤ 180 s."""
    datos = construir_datos_emergencia("incendio_alta")

    mensaje = Message(to=str(centralita_arrancada.jid), sender=JID_SUPERVISOR_LOCAL)
    mensaje.set_metadata("performative", "request")
    mensaje.set_metadata("ontology", "villa_olivar_emergencias")
    mensaje.set_metadata("language", "application/json")
    mensaje.set_metadata("conversation-id", datos.id_emergencia)
    mensaje.body = datos.model_dump_json()

    agree = await enviar_y_esperar(mensaje, performativa="agree", timeout=5)
    assert agree.get_metadata("conversation-id") == datos.id_emergencia

    informe_msg = await esperar_mensaje(performativa="inform", timeout=90)
    informe = InformeResolucion.model_validate_json(informe_msg.body)
    assert informe.id_emergencia == datos.id_emergencia
    assert informe.tipo_emergencia == datos.tipo_emergencia
    assert informe.agentes_participantes
    assert informe.acciones_realizadas
```

### 10.2. `test_consulta_estado_todos_agentes`

```python
import pytest
from ontologia.fixtures_supervisor import (
    construir_consulta_estado,
    parsear_estado_agente,
)

@pytest.mark.asyncio
@pytest.mark.parametrize("rol", [
    "centralita", "bomberos", "sanitario", "policia", "servicios",
])
async def test_consulta_estado_todos_agentes(sistema_arrancado, rol):
    """Todos los agentes del sistema deben responder a `query-ref` con un
    `EstadoAgente` válido en ≤ 2 s."""
    jid = sistema_arrancado.jid_de(rol)
    consulta = construir_consulta_estado(jid)

    respuesta = await sistema_arrancado.consultar_estado(jid, consulta, timeout=2)
    estado = parsear_estado_agente(respuesta.body)
    assert estado.agente
    assert estado.estado
```

### 10.3. Verificación opcional de la interfaz web

Prueba marcada como `integration`, que el grupo solo ejecuta cuando el
supervisor real está vivo:

```python
import httpx
import pytest

@pytest.mark.integration
def test_endpoint_resumen_es_estable():
    """La forma del endpoint /api/resumen no debe romperse."""
    datos = httpx.get("http://localhost:10100/api/resumen", timeout=2).json()
    assert {"total", "por_estado", "latencia_agree_ms", "latencia_informe_ms"} <= datos.keys()
```

---

## 11. Compromiso de estabilidad

Para que las pruebas del grupo se mantengan estables a lo largo
del curso, el supervisor garantiza que **no cambiará** los
siguientes puntos sin avisar con una versión mayor:

1. La forma de los modelos en `ontologia/modelos_compartidos.py`.
2. Las claves del catálogo en `escenarios_referencia` (sección 6).
3. Las performativas FIPA-ACL y los nombres de metadatos
   (`ontology`, `language`, `conversation-id`).
4. El esquema mínimo de los puntos de acceso (*endpoints*) JSON
   (sección 7.6).
5. El esquema mínimo del registro cronológico (*log*) estructurado
   (sección 8.1).

Lo que sí puede cambiar sin previo aviso:

- El aspecto visual de las páginas HTML (no su semántica).
- El catálogo *interno* del profesor para corregir, distinto del catálogo
  público de referencia.
- Los tiempos `timeout_agree` y `timeout_informe` exactos. Los grupos deben
  leerlos de su propia configuración (sección 3.2), no asumir 5 s y 180 s
  literales en sus aserciones.

---

## 12. Resumen para el grupo

Si el grupo quiere superar el Hito 4 con seguridad, debe asegurarse
de que sus pruebas verifican, como mínimo, los siguientes puntos:

1. La Centralita responde con `agree` a un `DatosEmergencia` válido,
   propagando el `conversation-id`.
2. La Centralita responde después con un `inform` cuyo cuerpo es un
   `InformeResolucion` parseable, con el mismo `id_emergencia`, una lista
   no vacía de agentes participantes y una lista no vacía de acciones.
3. Los cinco agentes responden a `ConsultaEstado` con un `EstadoAgente`
   parseable.
4. Las latencias se mantienen dentro de los plazos de la sección 3.2,
   leídos de configuración.
5. La Centralita **nunca** responde con `refuse` o `not-understood` a un
   `DatosEmergencia` válido del catálogo de referencia.

Si los cinco puntos pasan en modo accesorio (*fixture*), el sistema
del grupo será compatible con el supervisor real por construcción.

---

*Documento de características del supervisor para las pruebas del
grupo — Villa Olivar — Nivel 2*
