# Comportamientos del agente supervisor del profesor

**Asignatura:** Sistemas Multiagente — Universidad de Jaén

**Paquete:** `agente_profesor.comportamientos`

---

## 1. Visión general

El supervisor del profesor utiliza **cuatro comportamientos** (en
inglés *behaviours*) de SPADE que cooperan a través del estado
interno del agente (`self.agent.seguimientos`,
`self.agent.estados_agentes`, `self.agent.consultas_en_curso`):

| Comportamiento (*behaviour*)       | Tipo                      | Periodo / Activación             | Responsabilidad |
|------------------------------------|---------------------------|----------------------------------|-----------------|
| `InyectorIncidentesBehaviour`      | Periódico                 | `inyeccion.intervalo_segundos`   | Selecciona escenarios y envía una solicitud (*request*) a la Centralita |
| `ReceptorRespuestasBehaviour`      | Cíclico                   | Cada vez que llega un mensaje    | Correlaciona respuestas y avanza el autómata del seguimiento |
| `VigilanteTimeoutsBehaviour`       | Periódico                 | `1.0 s` (granularidad fina)      | Caduca seguimientos cuyo plazo ha vencido |
| `SondeoEstadoBehaviour`            | Periódico                 | `sondeo.intervalo_segundos`      | Telemetría — consulta (*query-ref*) periódica a cada agente del grupo |

Los cuatro se enlazan en `agente_supervisor.py::setup()` **solo en
modo `activo`**. En modo `consulta` el supervisor no se conecta a
XMPP y los comportamientos no tienen sentido (no hay grupos vivos).

El esquema general de comunicación entre los comportamientos es el
clásico de productor/consumidor: el inyector y el sondeo emiten
mensajes; el receptor los consume y avanza el estado; el vigilante
actúa como guardián temporal independiente. El estado compartido
reside en el agente (es mutable y se accede sin cerrojos
—en inglés *locks*— porque SPADE serializa los comportamientos en un
único bucle de eventos *asyncio*).

---

## 2. `InyectorIncidentesBehaviour`

**Fichero:** `agente_profesor/comportamientos/inyector.py`

### 2.1 Responsabilidad

Selecciona un escenario del catálogo determinista
(`agente_profesor.escenarios._DEFINICIONES_ESCENARIOS`) y envía un
mensaje FIPA-ACL de tipo solicitud (*request*) con el cuerpo
serializado a la Centralita del grupo. Crea el `Seguimiento`
correspondiente, lo transiciona al estado `ENVIADO` y lo persiste a
través de `agent.registrar_seguimiento`.

### 2.2 Cabeceras FIPA-ACL fijas

Definidas como constantes simbólicas en el módulo:

| Constante                  | Valor                          |
|----------------------------|--------------------------------|
| `ONTOLOGIA_EMERGENCIAS`    | `"emergencias-villaolivar"`    |
| `LENGUAJE_PYDANTIC`        | `"json-pydantic"`              |
| `PROTOCOLO_INYECCION`      | `"fipa-request"`               |
| `TIPO_MENSAJE_INYECCION`   | `"alerta_emergencia"`          |

El identificador de conversación (*conversation_id*) del mensaje
**es** el `id_emergencia` (reproducible mediante UUID v5 a partir de
la clave del catálogo). De este modo el receptor puede correlacionar
las respuestas sin necesidad de tablas auxiliares.

### 2.3 Modo automático y modo manual

| Indicador                            | Comportamiento de `run()` |
|--------------------------------------|---------------------------|
| `inyeccion.automatica: true` (yaml)  | Cada activación elige un grupo en **rotación cíclica** (*round-robin*) y un escenario aleatorio del catálogo |
| `inyeccion.automatica: false` (yaml) | `run()` no actúa; el panel dispara las inyecciones llamando a `inyectar_a_grupo()` desde `POST /supervisor/api/inyectar` |

`inyectar_a_grupo(id_grupo, clave_escenario)` es el punto de entrada
público. Devuelve el `Seguimiento` creado, o `None` si el grupo es
desconocido o el escenario no está en el catálogo.

### 2.4 Diagrama de flujo

![Flujo del InyectorIncidentesBehaviour](imagenes/inyector_flujo.svg)

*Fuente: [`imagenes/inyector_flujo.svg`](imagenes/inyector_flujo.svg).*

---

## 3. `ReceptorRespuestasBehaviour`

**Fichero:** `agente_profesor/comportamientos/receptor.py`

### 3.1 Responsabilidad

Recibe **todos** los mensajes destinados al supervisor que cumplen
la plantilla (`Template`) con `ontology = emergencias-villaolivar`
y los despacha según la performativa:

| Performativa entrante  | Acción                                                             | Estado destino |
|------------------------|--------------------------------------------------------------------|----------------|
| `agree`                | `Seguimiento.registrar_agree()`                                    | `ACEPTADO`     |
| `inform` *(válido)*    | `Seguimiento.registrar_informe(InformeResolucion.model_dump())`    | `RESUELTO`     |
| `inform` *(inválido)*  | `Seguimiento.registrar_error(FALLIDO, ...)`                        | `FALLIDO`      |
| `refuse`               | `Seguimiento.registrar_error(RECHAZADO, ...)`                      | `RECHAZADO`    |
| `not-understood`       | `Seguimiento.registrar_error(RECHAZADO, ...)`                      | `RECHAZADO`    |
| Otra cualquiera        | `registrar_evento("warn", ...)` (no se transiciona)                | (sin cambio)   |

### 3.2 Validación del cuerpo de `inform`

Los mensajes `inform` se interpretan como `InformeResolucion`
(modelo Pydantic). Para que un informe sea válido **y coherente**
se exigen tres igualdades con el seguimiento original:

```python
informe.id_emergencia == seguimiento.id_emergencia
informe.tipo_emergencia.value == seguimiento.tipo_emergencia
informe.prioridad.value == seguimiento.prioridad
```

Cualquier discrepancia se considera incoherencia del grupo y el
seguimiento pasa a `FALLIDO` con `error="InformeResolucion
incoherente con el request."`.

### 3.3 Delegación al sondeo

Antes de buscar un seguimiento abierto, el receptor pregunta a
`procesar_estado_agente_recibido()` si el identificador de
conversación del mensaje pertenece a una consulta de telemetría en
curso. Si la respuesta es `True`, el mensaje se ha consumido y el
receptor termina sin más procesamiento (los estados de telemetría
tienen su propio circuito y nunca modifican seguimientos del
protocolo principal).

### 3.4 Mensajes huérfanos

Un mensaje `inform` cuyo identificador de conversación no
corresponde ni a un seguimiento abierto ni a una consulta de sondeo
se registra como aviso (*warn*) y se descarta. No es un error
fatal: puede ocurrir si el grupo reenvía un informe tardío después
de que el vigilante haya caducado el seguimiento.

---

## 4. `VigilanteTimeoutsBehaviour`

**Fichero:** `agente_profesor/comportamientos/vigilante.py`

### 4.1 Responsabilidad

Recorre cada segundo todos los seguimientos no terminales y aplica
las dos reglas de plazo (*timeout*) del contrato:

- Si `estado == ENVIADO` y `(ahora - instante_envio) > agree_segundos`:
  → `TIMEOUT` con motivo `"No llegó agree en N s"`.
- Si `estado == ACEPTADO` y `(ahora - instante_agree) > informe_segundos`:
  → `TIMEOUT` con motivo `"No llegó InformeResolucion en N s"`.

### 4.2 Por qué un periodo de 1 s

El periodo es deliberadamente fino (`PERIODO_VIGILANTE_S = 1.0` en
`agente_supervisor.py`) para que ningún seguimiento sobrepase su
plazo más de un segundo. Los plazos del contrato (5 s para `agree`
y 180 s para `informe`) toleran sobradamente esta granularidad.

### 4.3 Iteración segura

El vigilante itera sobre `list(self.agent.seguimientos.values())`
para no exponerse a modificaciones concurrentes desde el receptor:
el diccionario subyacente puede crecer si llega una respuesta
durante el barrido, pero la lista materializada al inicio del
método `run` permanece estable.

---

## 5. `SondeoEstadoBehaviour`

**Fichero:** `agente_profesor/comportamientos/sondeo.py`

### 5.1 Responsabilidad

Telemetría auxiliar. Cada activación envía una consulta
(*query-ref*) con un `ConsultaEstado` a cada par **(grupo, rol)**
del sistema y guarda en `self.agent.estados_agentes` el
`EstadoAgente` recibido como respuesta. La pestaña *Estados de
agentes* del panel consume directamente esta tabla.

### 5.2 Convención del JID de destino

```
<rol>_<id_grupo>@<dominio_del_jid_centralita>
```

El dominio se extrae partiendo `grupo["jid_centralita"]` por `@`. Así,
si la Centralita del grupo `fenix` es `centralita_fenix@localhost`,
el sondeo enviará la consulta a `bomberos_fenix@localhost`,
`sanitario_fenix@localhost`, etc.

### 5.3 Roles por defecto

Si la configuración no define `sondeo.roles`, se usan:

```
("centralita", "bomberos", "sanitario", "policia", "municipal")
```

### 5.4 Función pura `procesar_estado_agente_recibido`

Reside en el mismo módulo. La invoca el receptor general antes de
buscar el seguimiento. Devuelve:

- `True`  si el identificador de conversación corresponde a una
  consulta abierta (mensaje consumido por el sondeo; la transición
  no se aplica al protocolo principal);
- `False` en caso contrario.

La latencia del sondeo se calcula al recibir la respuesta y se
publica como `latencia_ms` en cada entrada de `estados_agentes`.

### 5.5 Aislamiento del protocolo principal

El sondeo es **independiente** del protocolo de inyección: no
transiciona seguimientos ni dispara plazos. Se usa exclusivamente
para que el profesor vea, durante la corrección, el estado vivo de
los agentes del grupo (libre / ocupado / con qué emergencia).

---

## 6. Cómo se enlazan al agente

`agente_supervisor.py::_enganchar_comportamientos()` se llama desde
`setup()` solo en modo `activo`:

```python
self.inyector = InyectorIncidentesBehaviour(period=intervalo_iny)
self.add_behaviour(self.inyector)

plantilla = Template()
plantilla.set_metadata("ontology", "emergencias-villaolivar")
self.add_behaviour(ReceptorRespuestasBehaviour(), plantilla)

self.add_behaviour(VigilanteTimeoutsBehaviour(period=1.0))
self.add_behaviour(SondeoEstadoBehaviour(period=intervalo_sondeo))
```

El receptor **se filtra mediante una plantilla** (`Template`) para
que los mensajes ajenos al sistema (por ejemplo, los de la propia
mensajería interna de los agentes) no entren al `receive()` y
bloqueen el bucle.

---

## 7. Cobertura de pruebas

Cada comportamiento tiene su fichero de pruebas en
`tests/agente_profesor/`:

| Comportamiento                  | Fichero de pruebas         | Nº de pruebas |
|---------------------------------|----------------------------|--------------:|
| `InyectorIncidentesBehaviour`   | `test_inyector.py`         | 11            |
| `ReceptorRespuestasBehaviour`   | `test_receptor.py`         | 11            |
| `VigilanteTimeoutsBehaviour`    | `test_vigilante.py`        |  6            |
| `SondeoEstadoBehaviour`         | `test_sondeo.py`           |  6            |

Patrón común: instanciar el comportamiento, asignarle un agente
simulado (`AgenteSupervisorSimulado` en `conftest.py`) y sustituir
los métodos `send` / `receive` por simuladores asíncronos
(`AsyncMock`). No requiere SPADE ni servidor XMPP.

Detalles en [`testing_profesor.md`](testing_profesor.md).
