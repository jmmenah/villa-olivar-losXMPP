# Arquitectura del Proyecto Villa Olivar

## Evolución Nivel 1 → Nivel 2 → Nivel 3

**Proyecto:** Coordinación de Emergencias en Villa Olivar
**Asignatura:** Sistemas Multiagente — Universidad de Jaén
**Curso:** 2025-2026

---

## 1. Visión general

El sistema multiagente de Villa Olivar modela la coordinación de emergencias en una localidad ficticia. Cinco agentes especializados cooperan para gestionar incidentes: la Centralita 112 recibe y clasifica alertas, despachando a los especialistas (Bomberos, Sanitario, Policía, Servicios Municipales) según el tipo y gravedad de la emergencia.

A lo largo de los tres niveles de la asignatura, la **arquitectura interna** de cada agente ha evolucionado manteniendo una separación en capas que ha permitido reutilizar el trabajo de cada nivel en el siguiente:

```
Nivel 1                    Nivel 2                    Nivel 3
┌─────────────────┐   ┌─────────────────┐   ┌─────────────────┐
│   SPADE/XMPP    │   │   SPADE-LLM     │   │   ADK + A2A     │
│   FIPA-ACL      │   │   FIPA-ACL      │   │   HTTP + SSE    │
│   (Comunicación)│   │   (Comunicación) │   │   (Comunicación)│
├─────────────────┤   ├─────────────────┤   ├─────────────────┤
│   if/elif       │   │   llm_chat()    │   │   LlmAgent ADK  │
│   determinista  │   │   + FunctionTool│   │   + FunctionTool │
│   (Razonam.)    │   │   (Razonam.)    │   │   (Razonam.)     │
├─────────────────┤   ├─────────────────┤   ├─────────────────┤
│   logica/*.py   │   │   logica/*.py   │   │   logica/*.py    │
│   funciones     │   │   preservado    │   │   preservado     │
│   puras         │   │   intacto       │   │   intacto        │
│   (Dominio)     │   │   (Dominio)     │   │   (Dominio)      │
└─────────────────┘   └─────────────────┘   └─────────────────┘
```

---

## 2. Nivel 1 — Agentes FIPA con SPADE

### 2.1. Principio de diseño

El principio fundamental del Nivel 1 es la **separación entre lógica de dominio y plataforma de agentes**. Las funciones puras de `logica/` no importan SPADE ni ningún framework; son funciones Python puras que reciben datos y devuelven resultados. Los agentes SPADE las invocan desde sus behaviours.

### 2.2. Arquitectura de comunicación

```
┌──────────────┐     FIPA-ACL      ┌──────────────┐
│  Centralita  │◄─────────────────►│   Bomberos   │
│  @sinbad2    │     (XMPP)        │  @sinbad2    │
└──────┬───────┘                   └──────────────┘
       │
       │  FIPA-ACL                 ┌──────────────┐
       ├──────────────────────────►│  Sanitario   │
       │                           │  @sinbad2    │
       │                           └──────────────┘
       │  FIPA-ACL                 ┌──────────────┐
       ├──────────────────────────►│   Policía    │
       │                           │  @sinbad2    │
       │                           └──────────────┘
       │  FIPA-ACL                 ┌──────────────┐
       └──────────────────────────►│  Municipal   │
                                   │  @sinbad2    │
                                   └──────────────┘

Servidor XMPP: sinbad2.ujaen.es (compartido entre grupos)
Protocolo: FIPA-ACL sobre XMPP
Descubrimiento: Directory Facilitator + Presencia XMPP + Salas MUC
```

### 2.3. Componentes clave

| Componente | Tecnología | Responsabilidad |
|------------|-----------|-----------------|
| Agentes | `spade.agent.Agent` | Identidad XMPP, ciclo de vida, behaviours |
| Behaviours | `CyclicBehaviour`, `OneShotBehaviour`, `FSMBehaviour` | Lógica de procesamiento de mensajes |
| Mensajes | FIPA-ACL con 12 campos | Comunicación tipada entre agentes |
| Ontología | `esquema_emergencias.json` (JSON Schema) | Vocabulario compartido |
| Descubrimiento | DF + Presencia XMPP + MUC | Localización de agentes |
| Dominio | `logica/*.py` | Funciones puras de dominio |

### 2.4. Flujo de un incidente (Nivel 1)

1. Un agente externo envía un mensaje FIPA-ACL con performativa `request` a la Centralita.
2. La Centralita extrae el contenido JSON y lo valida contra `esquema_emergencias.json`.
3. Un bloque `if/elif` determinista clasifica la emergencia y selecciona el especialista.
4. La Centralita envía un mensaje FIPA-ACL al especialista con performativa `request`.
5. El especialista procesa la petición invocando funciones de `logica/`.
6. El especialista responde con un mensaje FIPA-ACL con performativa `inform`.
7. La Centralita agrega las respuestas y responde al solicitante original.

---

## 3. Nivel 2 — Agentes LLM con SPADE-LLM y ADK

### 3.1. Principio de diseño

**«SPADE como esqueleto, LLM como cerebro».** Los agentes mantienen su infraestructura XMPP/FIPA-ACL del Nivel 1, pero sustituyen la lógica condicional `if/elif` por razonamiento LLM. Las funciones de `logica/` se envuelven como `FunctionTool` de Google ADK, dando «manos» al cerebro LLM.

### 3.2. Arquitectura interna de un agente

```
┌─────────────────────────────────────────────────┐
│              Agente SPADE-LLM                    │
│                                                  │
│  ┌──────────────────────────────────────────┐    │
│  │         Capa SPADE (superior)            │    │
│  │  - Identidad XMPP (JID)                 │    │
│  │  - Behaviours (Cyclic, FSM, OneShot)     │    │
│  │  - Mensajes FIPA-ACL                     │    │
│  │  - Templates de filtrado                 │    │
│  │  - Presencia XMPP + Salas MUC           │    │
│  └──────────────────┬───────────────────────┘    │
│                     │ llm_chat()                  │
│  ┌──────────────────▼───────────────────────┐    │
│  │         Capa LLM (intermedia)            │    │
│  │  - LLMProvider → Ollama                  │    │
│  │  - System prompt (prompts/{rol}.txt)     │    │
│  │  - FunctionTool ADK                      │    │
│  │  - Selección autónoma de herramientas    │    │
│  └──────────────────┬───────────────────────┘    │
│                     │ invocación                  │
│  ┌──────────────────▼───────────────────────┐    │
│  │        Capa Dominio (inferior)           │    │
│  │  - logica/*.py (funciones puras)         │    │
│  │  - Sin dependencias de SPADE ni LLM      │    │
│  └──────────────────────────────────────────┘    │
└─────────────────────────────────────────────────┘
```

### 3.3. Integración ADK

Las funciones puras de `logica/` se envuelven como `FunctionTool` de ADK sin modificar su código:

```
logica/logica_bomberos.py          herramientas/herramientas_bomberos.py
┌───────────────────────┐          ┌─────────────────────────────┐
│ def evaluar_riesgo(): │ ──wrap──►│ FunctionTool(evaluar_riesgo)│
│ def planificar():     │ ──wrap──►│ FunctionTool(planificar)    │
└───────────────────────┘          └─────────────────────────────┘
         (Nivel 1)                         (Nivel 2)
```

El LLM lee los docstrings de las funciones envueltas para decidir autónomamente cuál invocar ante cada situación.

### 3.4. Flujo de un incidente (Nivel 2)

1. Un agente recibe un mensaje FIPA-ACL — **capa SPADE**.
2. Extrae el contenido y lo pasa a `llm_chat()` — **capa LLM**.
3. El LLM razona y decide invocar una `FunctionTool` — **capa LLM → ADK**.
4. La `FunctionTool` ejecuta la función de `logica/` — **capa Dominio**.
5. El resultado vuelve al LLM, que genera la respuesta — **capa LLM**.
6. El agente construye un mensaje FIPA-ACL y lo envía — **capa SPADE**.

---

## 4. Nivel 3 — Coordinación A2A con ADK

### 4.1. Principio de diseño

Los agentes se convierten en **servicios HTTP independientes** comunicados vía el protocolo A2A. Se abandona XMPP/FIPA-ACL y se adopta HTTP + JSON-RPC + SSE. Las capas de Dominio y Razonamiento se preservan; solo cambia la capa de Comunicación.

### 4.2. Arquitectura interna de un agente

```
┌─────────────────────────────────────────────────┐
│              Agente A2A                          │
│                                                  │
│  ┌──────────────────────────────────────────┐    │
│  │     Capa Transporte (superior)           │    │
│  │  - A2AStarletteApplication + uvicorn     │    │
│  │  - Agent Card en /.well-known/agent.json │    │
│  │  - JSON-RPC 2.0 (tasks/send, tasks/get)  │    │
│  │  - SSE para streaming                    │    │
│  └──────────────────┬───────────────────────┘    │
│                     │ Task A2A                    │
│  ┌──────────────────▼───────────────────────┐    │
│  │     Capa Ejecución (intermedia-sup.)     │    │
│  │  - AgentExecutor                         │    │
│  │  - Traduce Tasks A2A ↔ Sesiones ADK      │    │
│  └──────────────────┬───────────────────────┘    │
│                     │                             │
│  ┌──────────────────▼───────────────────────┐    │
│  │     Capa Razonamiento (intermedia)       │    │
│  │  - LlmAgent de ADK                      │    │
│  │  - instruction (del prompt del Nivel 2)  │    │
│  │  - FunctionTool (del Nivel 2)            │    │
│  │  - Ollama vía LiteLLM                    │    │
│  └──────────────────┬───────────────────────┘    │
│                     │ invocación                  │
│  ┌──────────────────▼───────────────────────┐    │
│  │        Capa Dominio (inferior)           │    │
│  │  - logica/*.py (funciones puras)         │    │
│  │  - Sin dependencias de frameworks        │    │
│  └──────────────────────────────────────────┘    │
└─────────────────────────────────────────────────┘
```

### 4.3. Arquitectura distribuida

A diferencia de los niveles anteriores donde todos los agentes corrían en un mismo proceso Python compartiendo un servidor XMPP, en el Nivel 3 cada agente es un servidor HTTP independiente:

```
Proceso 1 (:8010)     Proceso 2 (:8011)     Proceso 3 (:8012)
┌───────────────┐     ┌───────────────┐     ┌───────────────┐
│  Centralita   │     │   Bomberos    │     │  Sanitario    │
│  LlmAgent     │     │  LlmAgent    │     │  LlmAgent     │
│  AgentExec    │     │  AgentExec   │     │  AgentExec    │
│  uvicorn      │     │  uvicorn     │     │  uvicorn      │
└───────┬───────┘     └───────┬───────┘     └───────┬───────┘
        │                     │                     │
        └─────────┬───────────┴─────────┬───────────┘
                  │     HTTP / A2A      │
        ┌─────────┴───────────┬─────────┴───────────┐
        │                     │                     │
┌───────┴───────┐     ┌───────┴───────┐     ┌───────┴───────┐
│   Policía     │     │  Municipal    │     │ Coordinador   │
│   :8013       │     │   :8014       │     │  (profesor)   │
└───────────────┘     └───────────────┘     └───────────────┘
```

### 4.4. Flujo de un incidente (Nivel 3)

1. El coordinador del profesor envía un Task A2A (`tasks/send`) a la Centralita.
2. La Centralita actualiza el Task a `working`.
3. El `AgentExecutor` traduce el Task en una sesión del Runner de ADK.
4. El `LlmAgent` razona sobre la emergencia y decide qué especialistas contactar.
5. La Centralita descubre las Agent Cards de los especialistas relevantes.
6. La Centralita envía Tasks A2A a cada especialista.
7. Los especialistas procesan las peticiones con sus `LlmAgent` + `FunctionTool`.
8. Los especialistas responden con Tasks en estado `completed`.
9. La Centralita agrega las respuestas y actualiza el Task original a `completed`.
10. El coordinador recibe el `InformeResolucion` como `DataPart` del Task.

### 4.5. Flujo de comunicación A2A (detalle)

```
Coordinador                Centralita                 Bomberos
    │                          │                          │
    │  tasks/send              │                          │
    │  {DatosEmergencia}       │                          │
    │─────────────────────────►│                          │
    │                          │                          │
    │  Task: working           │                          │
    │◄─────────────────────────│                          │
    │                          │                          │
    │                          │  GET /.well-known/       │
    │                          │  agent.json              │
    │                          │─────────────────────────►│
    │                          │                          │
    │                          │  Agent Card              │
    │                          │◄─────────────────────────│
    │                          │                          │
    │                          │  tasks/send              │
    │                          │  {alerta_emergencia}     │
    │                          │─────────────────────────►│
    │                          │                          │
    │                          │  Task: completed         │
    │                          │  {informe_actuacion}     │
    │                          │◄─────────────────────────│
    │                          │                          │
    │  Task: completed         │                          │
    │  {InformeResolucion}     │                          │
    │◄─────────────────────────│                          │
    │                          │                          │
```

---

## 5. Comparación de arquitecturas

### 5.1. Tabla comparativa por nivel

| Aspecto | Nivel 1 | Nivel 2 | Nivel 3 |
|---------|---------|---------|---------|
| **Framework** | SPADE 4.1.2 | SPADE-LLM + ADK | ADK + a2a-sdk |
| **Transporte** | XMPP (puerto 5222/8022) | XMPP (puerto 5222/8022) | HTTP (puertos 8000-8100) |
| **Protocolo** | FIPA-ACL | FIPA-ACL | A2A (JSON-RPC 2.0) |
| **Descubrimiento** | DF + MUC | DF + MUC | Agent Cards |
| **Razonamiento** | Determinista (if/elif) | LLM (Ollama) | LLM (Ollama) |
| **Herramientas** | Behaviours | FunctionTool ADK | FunctionTool ADK |
| **Despliegue** | Proceso único | Proceso único | Servidor HTTP por agente |
| **Streaming** | No | No | SSE |
| **Interoperabilidad** | Mismo servidor XMPP | Mismo servidor XMPP | HTTP estándar (cross-group) |
| **Estándar** | IEEE FIPA (2005) | MCP (Anthropic, 2024) | A2A (Google/LF, 2025) |

### 5.2. Qué se preserva en cada transición

| Transición | Se preserva | Se modifica | Se añade |
|------------|-------------|-------------|----------|
| **Nivel 1 → 2** | `logica/*.py`, ontología JSON, behaviours, templates FIPA, descubrimiento | Herencia de agentes (`Agent` → `LLMAgent`), procesamiento de mensajes | `prompts/`, `herramientas/`, `LLMProvider`, Ollama, Docker |
| **Nivel 2 → 3** | `logica/*.py`, `herramientas/*.py`, `prompts/*.txt`, ontología Pydantic | Agentes (SPADE-LLM → ADK), comunicación (FIPA → A2A), descubrimiento (DF → Cards) | `agent_cards/`, `AgentExecutor`, `A2AStarletteApplication`, `uvicorn` |

---

## 6. Decisiones de diseño transversales

### 6.1. Separación de capas

La decisión arquitectónica más importante del proyecto es la **separación estricta entre lógica de dominio y plataforma**. Las funciones de `logica/` no contienen `import spade`, `import spade_llm`, `import google.adk` ni `import a2a`. Son funciones Python puras que:

- Reciben datos nativos (strings, dicts, listas).
- Devuelven resultados nativos.
- No tienen efectos secundarios sobre la red ni el sistema de archivos.
- Son testables de forma unitaria sin levantar infraestructura.

Esta separación ha demostrado su valor en cada transición de nivel: el código de dominio se ha reutilizado intacto tres veces.

### 6.2. Ontología compartida

La ontología del sistema ha evolucionado en formato pero no en semántica:

| Nivel | Formato | Fichero |
|-------|---------|---------|
| 1 | JSON Schema | `ontologia/esquema_emergencias.json` |
| 2 | JSON Schema + Pydantic | `esquema_emergencias.json` + `modelos_compartidos.py` |
| 3 | Pydantic → DataPart A2A | `modelos_compartidos.py` como DataPart en Tasks |

Los tipos de mensaje (alerta, informe, solicitud, respuesta) se mantienen a través de los tres niveles. Solo cambia el formato de serialización: de campos FIPA-ACL a JSON-RPC a DataPart.

### 6.3. Configuración centralizada

El fichero `config.yaml` ha crecido en cada nivel, pero siempre manteniendo la misma estructura de perfiles:

- **Nivel 1:** perfiles XMPP (local vs. servidor).
- **Nivel 2:** perfiles XMPP + perfiles LLM.
- **Nivel 3:** perfiles XMPP (referencia) + perfiles LLM + perfiles A2A.

La regla de oro se mantiene: **ningún agente debe contener URLs ni puertos escritos directamente en el código**. Todo se lee de `config.yaml`.

---

## 7. Patrones de coordinación

### 7.1. Patrón de despacho (Dispatch)

La Centralita actúa como coordinador central que recibe emergencias y las despacha al especialista adecuado:

| Nivel | Implementación |
|-------|---------------|
| 1 | `if tipo == "incendio": enviar_a(bomberos)` |
| 2 | El LLM decide a quién despachar basándose en el prompt y las FunctionTool |
| 3 | La Centralita descubre Agent Cards y envía Tasks A2A al especialista con skills relevantes |

### 7.2. Patrón Contract Net

La negociación entre agentes se ha implementado de forma progresiva:

| Nivel | Implementación |
|-------|---------------|
| 1 | FSMBehaviour con estados de propuesta/aceptación/rechazo sobre FIPA-ACL |
| 2 | El LLM genera propuestas y evalúa respuestas de otros agentes |
| 3 | Tasks A2A individuales a cada especialista, comparación de propuestas por la Centralita |

### 7.3. Patrón de consulta de estado

El supervisor/coordinador puede consultar el estado de cualquier agente:

| Nivel | Implementación |
|-------|---------------|
| 1 | Mensaje FIPA-ACL con performativa `query-ref` |
| 2 | Mensaje FIPA-ACL con modelo Pydantic `ConsultaEstado` / `EstadoAgente` |
| 3 | Task A2A con `tasks/get` para consultar estado del Task |

---

*Documento de arquitectura — Proyecto Villa Olivar — Sistemas Multiagente — Universidad de Jaén*
