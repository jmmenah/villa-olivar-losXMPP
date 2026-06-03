# Documento de Análisis y Diseño: Sistema Multiagente Villa Olivar (Nivel 3 A2A)

## FASE DE ANÁLISIS

### 1. Estado Actual y Componentes Heredados (Punto de Partida)

Antes de abordar la nueva arquitectura del Nivel 3, es fundamental analizar los componentes del sistema desarrollados en los Niveles 1 y 2 que actúan como núcleo fundacional y se mantienen intactos. El diseño actual capitaliza la separación de responsabilidades aislando la lógica de negocio de la capa de comunicaciones:

* **Lógica de Dominio Pura (`logica/`):** Contiene las funciones de Python independientes de cualquier framework de agentes o LLM. Aquí residen los algoritmos y reglas de negocio para evaluar emergencias, asignar recursos (ej. enviar ambulancias, apagar incendios) y coordinar intervenciones.
* **Herramientas ADK (`herramientas/`):** Envoltorios (*wrappers*) que transforman las funciones de la capa lógica en objetos `FunctionTool` compatibles con el Agent Development Kit (ADK) de Google, permitiendo que los LLMs interactúen con el entorno.
* **Instrucciones de Sistema (`prompts/`):** Archivos de texto plano que definen el rol, la personalidad, las restricciones y el formato de salida para cada agente (Centralita y los cuatro especialistas).
* **Ontología y Modelos (`ontologia/`):** Esquemas JSON y clases Pydantic (`modelos_compartidos.py`) que estandarizan el vocabulario del dominio (alertas, incidencias, recursos), garantizando que la información extraída por los LLMs tenga una estructura predecible y fuertemente tipada.

### 2. Limitaciones de la Arquitectura Previa (Niveles 1 y 2)

El sistema en sus iteraciones anteriores operaba sobre el framework SPADE, utilizando un servidor XMPP (Prosody) como bus de mensajes y el estándar FIPA-ACL. Aunque funcional para entornos controlados, este enfoque presenta limitaciones críticas que motivan el salto al Nivel 3:
* **Cuello de botella centralizado:** La dependencia de un único servidor XMPP (Prosody) crea un punto único de fallo y dificulta la escalabilidad masiva.
* **Rigidez en la interoperabilidad:** SPADE y XMPP complican la federación fluida con agentes de otros grupos de desarrollo en redes externas.
* **Incompatibilidad con paradigmas asíncronos modernos:** Los comportamientos cíclicos y de máquina de estados (`FSMBehaviour`) de SPADE resultan excesivamente verbosos y menos eficientes para orquestar llamadas asíncronas de larga duración a APIs de LLMs en comparación con el ecosistema HTTP/REST nativo.

---

### 3. Introducción y planteamiento del problema

El problema aborda la creación de un sistema de coordinación de emergencias para una ciudad inteligente (Villa Olivar), donde agentes de software autónomos impulsados por Modelos de Lenguaje (LLMs como Gemini u Ollama) gestionan incidencias. La evolución hacia una arquitectura A2A (Agent-to-Agent) sobre HTTP es lo mejor por tres razones:
* **Autonomía y Razonamiento:** Cada agente (Centralita y Especialistas) implementa su propia lógica de decisión mediante *prompts* específicos y herramientas (ADK `FunctionTool`), actuando y razonando sobre las emergencias de forma independiente.
* **Descubrimiento dinámico:** A diferencia de arquitecturas monolíticas, los agentes se descubren en tiempo real consultando un registro centralizado REST en `sinbad2.ujaen.es` (Páginas Amarillas), lo que permite interoperabilidad entre grupos.
* **Descentralización y Concurrencia:** La arquitectura A2A mediante servidores HTTP integrados (`aiohttp`) permite un esquema asíncrono y distribuido (3 agentes públicos y 2 privados), evitando bloqueos durante la delegación de tareas (Contract Net) o la inferencia de los LLM.

**Comparativa con alternativas centralizadas:** En un enfoque tradicional, un controlador estático guía cada paso, siendo un cuello de botella frente a imprevistos. En este enfoque A2A, el registro central sirve solo para el descubrimiento; la coordinación operativa (mediante JSON-RPC) es punto a punto entre la Centralita y los Especialistas. Esto otorga alta robustez, permitiendo incluso cascadas de peticiones entre especialistas sin depender de XMPP.

---

### 4. Identificación de agentes y responsabilidades

#### 4.1. Agente Centralita 112
* **Nombre / Identificador:** Definido en `agents.yaml` y la tarjeta del agente (ej. `centralita-grupoXX`). Visibilidad **pública** obligatoria.
* **Propósito:** Actuar como punto de entrada de las alertas ciudadanas y orquestador principal del sistema.
* **Responsabilidades:** Recibir la alerta inicial, analizar su gravedad y tipo mediante el LLM, descubrir a los especialistas aptos para la tarea, delegar las tareas mediante Contract Net, y crear el informe final.
* **Recursos gestionados:** Servidor HTTP A2A, módulo cliente REST para el registro, gestor de ciclo de vida de tareas y herramientas ADK (`herramientas_centralita.py`).
* **Dependencias e Información necesaria:** Depende del registro para localizar especialistas (ej. Bomberos, Sanitario). Necesita recibir resultados de las tareas de los especialistas para dar por cerrada la emergencia.

#### 4.2. Agentes Especialistas (Bomberos, Sanitario, Policía, Servicios Municipales)
* **Nombre / Identificador:** Según su rol y grupo (ej. `bomberos-grupoXX`). Según el diseño, 2 serán **públicos** (accesibles por otros grupos) y 2 **privados**.
* **Propósito:** Ejecutar acciones concretas basadas en su área de especialidad.
* **Responsabilidades:** Exponer sus servicios A2A, evaluar si pueden asumir una tarea solicitada, ejecutar su lógica usando sus herramientas y devolver un informe de intervención.
* **Recursos gestionados:** Lógica de dominio, servidor HTTP (para recibir `tasks/send`), y control de estado de la tarea en ejecución.
* **Dependencias e Información necesaria:** Dependen de la Centralita (u otro especialista público) para recibir la invocación de la tarea con los parámetros de la emergencia.

#### 4.3. Registro Central (Infraestructura, no agente)
* **Propósito:** Actuar como directorio (Páginas Amarillas) en `sinbad2.ujaen.es:8020`.
* **Información necesaria:** Requiere que todos los agentes públicos le envíen peticiones POST para darse de alta (con su tarjeta de agente) y *heartbeats* periódicos para mantener su presencia activa.

---

### 5. Comportamientos asociados a los agentes

| Agente | Nombre del Comportamiento / Endpoint | Patrón A2A / HTTP | Activación / Filtro | Resultado / Acción | Concurrencia | ¿Comunicación? | ¿Etapas/Estados? |
|:---|:---|:---|:---|:---|:---|:---|:---|
| **Todos** | `Registro_Heartbeat` | Tarea de fondo (`asyncio`) | Arranque del agente y *loop* periódico. | POST al Registro REST con la `AgentCard`. | Paralelo. | Sí (HTTP REST) | No |
| **Todos** | `Recepción_Tareas` | Endpoint `POST /tasks/send` | Recepción de petición JSON-RPC. | Inicia procesamiento de tarea / Invoca LLM. | Múltiples peticiones HTTP asíncronas. | Sí (JSON-RPC) | Sí (Ciclo de vida Tarea) |
| **Centralita** | `Orquestación_Emergencia` | Lógica de Control LLM | Tras ingestar alerta y detectar necesidad de ayuda. | Consulta registro y lanza llamadas `tasks/send` a especialistas. | Secuencial por tarea. | Sí (HTTP Cliente) | Sí (Contract Net explícito) |
| **Todos** | `Consulta_Estado` | Endpoint `GET /tasks/get` | Petición de estado por el invocador. | Devuelve estado (`pending`, `completed`...) y/o resultado. | Paralelo. | Sí (JSON-RPC) | No |
| **Especialista**| `Ejecución_Herramienta` | Llamada local ADK | Inferencia del LLM dentro de la tarea. | Ejecuta función de la capa `logica/` (ej. enviar ambulancia). | Interna al hilo de ejecución. | No (Local) | No |

**Justificación de tipos y Concurrencia:**
En la arquitectura A2A del Nivel 3, el patrón de comportamientos cíclicos de SPADE se sustituye por el modelo asíncrono de manejo de peticiones de `aiohttp`. La concurrencia viene garantizada por el bucle de eventos (`asyncio`), permitiendo a la Centralita atender múltiples llamadas HTTP `tasks/get` mientras su LLM sigue procesando la lógica de la emergencia en un hilo o corrutina separada.

---

## FASE DE DISEÑO

### 6. Arquitectura del sistema

La arquitectura transiciona a un modelo federado, con una **Etapa de Descubrimiento (Registro REST)** y una **Etapa de Ejecución (Punto a Punto HTTP)**.

```mermaid
graph TD
    subgraph RC ["Registro Central"]
        R(("Directorio REST<br>sinbad2.ujaen.es:8020"))
    end
    
    subgraph GL ["Grupo Local (Host A2A)"]
        C[Agente Centralita<br>PÚBLICO]
        E1[Especialista 1: Bomberos<br>PÚBLICO]
        E2[Especialista 2: Policía<br>PRIVADO]
    end

    subgraph GE ["Grupo Externo"]
        CE[Centralita Externa]
    end

    %% Descubrimiento
    C -.->|1. Alta y Heartbeats| R
    E1 -.->|1. Alta y Heartbeats| R
    
    %% Búsqueda
    C -.->|2. GET /agents| R
    CE -.->|Búsqueda federada| R

    %% Juego/Ejecución (Mensajes Directos)
    C <-->|3. JSON-RPC Contract Net| E1
    C <-->|3. JSON-RPC Delegacion Interna| E2
    CE <-->|JSON-RPC Federado| E1

    classDef reg fill:#F9A825,stroke:#8B6914,stroke-width:2px;
    classDef pub fill:#0072B2,stroke:#005A8C,stroke-width:2px,color:#fff;
    classDef priv fill:#1B5E20,stroke:#0D2E10,stroke-width:2px,color:#fff;
    
    class R reg;
    class C,E1,CE pub;
    class E2 priv;
```

---

### 7. Necesidades de comunicación

La comunicación en la etapa de ejecución abandona XMPP/FIPA-ACL por el **Protocolo A2A basado en JSON-RPC sobre HTTP**. 

#### Interacciones divididas por protocolo:

**Protocolo de Descubrimiento (REST)**
| Emisor | Receptor | Método HTTP | Ruta | Propósito |
|:---|:---|:---|:---|:---|
| **Agente (Público)**| **Registro** | `POST` | `/agents` | Publicar la Tarjeta de Agente (`AgentCard`). |
| **Agente (Público)**| **Registro** | `POST` | `/agents/<id>/heartbeat` | Mantener la presencia viva (cada X segundos). |
| **Centralita** | **Registro** | `GET` | `/agents` | Obtener lista de especialistas disponibles (Filtrar por *skills*). |

**Protocolo de Tareas A2A (JSON-RPC)**
| Emisor (Invocador) | Receptor (Ejecutor)| Método A2A | Contenido JSON (Parámetros) | Propósito |
|:---|:---|:---|:---|:---|
| **Centralita** | **Especialista** | `tasks/send` | `{"task": {"name": "apagar_incendio", "inputs": {...}}}` | Inyectar una tarea a ejecutar (Operación asíncrona). Devuelve `task_id`. |
| **Centralita** | **Especialista** | `tasks/get` | `{"task_id": "12345"}` | Consultar el estado y/o resultado de la tarea (`pending`, `completed`). |
| **Centralita** | **Especialista** | `tasks/sendSubscribe` | `{"task": {...}, "webhook": "url_centralita"}` | Delegar tarea y suscribirse a notificaciones de finalización. |
| **Centralita** | **Especialista** | `tasks/cancel` | `{"task_id": "12345"}` | Abortar una emergencia en curso. |

---

### 8. Diagramas de secuencia

#### 8.1. Protocolo de Descubrimiento y Mantenimiento
Este diagrama muestra cómo los agentes públicos se anuncian para ser descubribles.

```mermaid
sequenceDiagram
    participant B as Bomberos (Público)
    participant C as Centralita
    participant R as Registro REST

    Note over B, R: PASO 0 - Arranque del sistema
    B->>R: POST /agents (AgentCard con roles y puerto)
    R-->>B: 201 Created
    
    loop Cada 30 segundos
        B->>R: POST /agents/{bomberos_id}/heartbeat
        R-->>B: 200 OK
    end
    
    Note over C, R: PASO 1 - Centralita necesita ayuda
    C->>R: GET /agents
    R-->>C: 200 OK (Lista de AgentCards públicas)
    C->>C: Filtra por skill/role para hallar a Bomberos
```

#### 8.2. Ciclo de Contract Net en A2A (Asignación de Tarea)
Muestra el flujo de coordinación para una emergencia usando `tasks/send` y `tasks/get`.

```mermaid
sequenceDiagram
    participant C as Centralita
    participant B1 as Bomberos Grupo 1
    participant B2 as Bomberos Grupo 2

    Note over C: Evalúa emergencia: Necesita extinción
    
    C->>B1: POST (tasks/send) {"task": "evaluar_fuego"}
    C->>B2: POST (tasks/send) {"task": "evaluar_fuego"}
    
    B1-->>C: 200 OK (task_id: T-01)
    B2-->>C: 200 OK (task_id: T-02)
    
    Note over C, B2: ⏱ Polling asíncrono
    
    loop Hasta que devuelvan completado
        C->>B1: POST (tasks/get) {"task_id": "T-01"}
        B1-->>C: {"status": "completed", "result": {"disponibilidad": "alta"}}
        
        C->>B2: POST (tasks/get) {"task_id": "T-02"}
        B2-->>C: {"status": "completed", "result": {"disponibilidad": "baja"}}
    end
    
    Note over C: Centralita selecciona al mejor candidato (B1)
    
    C->>B1: POST (tasks/send) {"task": "extinguir_fuego", "inputs": {...}}
    B1-->>C: 200 OK (task_id: T-03, status: accepted)
    
    Note over B1: B1 ejecuta lógica ADK y LLM
```

---

### 9. Ontología y validación

El Nivel 3 mantiene la estructura Pydantic de la ontología del Nivel 2 (`modelos_compartidos.py`, `esquema_emergencias.json`), empaquetando estos modelos dentro de las cargas útiles de los mensajes JSON-RPC.

#### 9.1. Inventario de Modelos (Pydantic / JSON Schema)
| Modelo Pydantic | Campos Clave | Propósito en el flujo A2A |
|:---|:---|:---|
| `AgentCard` | `id`, `name`, `roles`, `skills`, `endpoint` | Información de descubrimiento enviada al registro. Permite filtrado inteligente por parte de Centralita. |
| `TaskRequest` | `task_id`, `name`, `inputs` | Modelo estándar A2A para definir los parámetros de entrada cuando se llama a `tasks/send`. |
| `TaskResponse`| `task_id`, `status`, `result`, `error` | Respuesta estandarizada. El `status` guía el FSM del invocador. |
| `Alerta` / `Incidencia` | `gravedad`, `ubicacion`, `tipo` | Inyectado dentro del campo `inputs` del `TaskRequest` para dar contexto de dominio al especialista. |

#### 9.2. Decisiones de diseño y Validación (ADK)
Para garantizar el tipado estricto, especialmente al integrar las respuestas generadas por los LLM (Gemini/Ollama), la capa de validación se delega a **Pydantic**:
1. **Validación Automática HTTP:** La clase base `base_agente_a2a.py` intercepta el JSON entrante y lo valida contra el esquema de A2A antes de pasarlo a la lógica.
2. **Validación LLM (Structured Outputs):** Se fuerza al LLM a devolver un JSON que concuerde exactamente con el esquema de Pydantic correspondiente usando el SDK (`google-generativeai` o `litellm`), evitando inyecciones o alucinaciones en la estructura de los datos de respuesta de la emergencia.

---

### 10. Ciclo de Vida de la Tarea (FSM A2A)

Dado que se ha reemplazado `FSMBehaviour` de SPADE, la máquina de estados se controla mediante el atributo `status` de la especificación de Tareas A2A. Cada vez que se crea un `task_id`, atraviesa las siguientes etapas lógicas internamente en el agente servidor:

```mermaid
stateDiagram-v2
    [*] --> PENDING : Centralita invoca tasks/send
    
    PENDING --> IN_PROGRESS : El LLM del Especialista asume la tarea
    PENDING --> REJECTED : El Especialista rechaza (Falta de recursos o mal formado)
    
    IN_PROGRESS --> COMPLETED : Ejecución exitosa (Herramienta ADK finalizada)
    IN_PROGRESS --> FAILED : Error en lógica o timeout del LLM
    IN_PROGRESS --> CANCELLED : Centralita envía tasks/cancel
    
    COMPLETED --> [*] : Centralita recoge resultado vía tasks/get
    FAILED --> [*]
    REJECTED --> [*]
    CANCELLED --> [*]
```

---

### 11. Interfaz y Ejecución

A diferencia del Nivel 1 donde se usaban interfaces gráficas centralizadas, el Nivel 3 expone su estado puramente a través de los servidores **HTTP** (`aiohttp`) incrustados en cada agente.

#### 11.1. Endpoints expuestos por agente
* **Ruta `/` o `/status`:** Endpoint de diagnóstico básico (estado de salud del agente, métricas del LLM).
* **Rutas JSON-RPC (`/tasks/send`, `/tasks/get`):** Donde sucede la comunicación máquina a máquina.

#### 11.2. Monitorización y Trazabilidad (Trazas Live)
El archivo `trazas-live.html` (o equivalente actualizado en `tests/` o herramientas externas como cURL/Postman) actúa como auditor del sistema. Observa los logs estructurados y permite ver las transiciones del Contract Net, detallando qué LLM tomó cada decisión y qué *AgentCard* se resolvió en la federación. Todo registro de acciones y fallos de validación Pydantic se escribe en el *stream* de consola para su depuración en los laboratorios.