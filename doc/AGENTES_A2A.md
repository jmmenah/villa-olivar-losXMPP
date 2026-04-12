# Agentes A2A de Villa Olivar

## Documentación de los cinco agentes de emergencias sobre protocolo A2A

---

## 1. Visión general

El sistema de emergencias de Villa Olivar consta de cinco agentes especializados que cooperan para gestionar incidentes. En el Nivel 3, cada agente se despliega como un **servidor HTTP independiente** con el protocolo A2A, publicando su Agent Card y exponiendo sus capacidades como Skills.

### 1.1. Mapa de agentes

```
┌──────────────────────────────────────────────────────────────┐
│                    VILLA OLIVAR — NIVEL 3                     │
│                                                              │
│  ┌─────────────────────────────────────────────────────┐     │
│  │                  CENTRALITA 112                      │     │
│  │                    (:8010)                            │     │
│  │  Recibe alertas · Clasifica · Coordina · Informa     │     │
│  └──────────┬──────────┬──────────┬──────────┬─────────┘     │
│             │          │          │          │                │
│      ┌──────▼───┐ ┌────▼─────┐ ┌─▼────────┐ ┌▼──────────┐   │
│      │ BOMBEROS │ │SANITARIO │ │ POLICÍA  │ │ MUNICIPAL │   │
│      │  (:8011) │ │ (:8012)  │ │ (:8013)  │ │  (:8014)  │   │
│      │Incendios │ │Heridos   │ │Seguridad │ │Infraestr. │   │
│      │Derrames  │ │Triaje    │ │Perímetro │ │Servicios  │   │
│      │Rescate   │ │Evacuac.  │ │Tráfico   │ │Residuos   │   │
│      └──────────┘ └──────────┘ └──────────┘ └───────────┘   │
│                                                              │
└──────────────────────────────────────────────────────────────┘
```

### 1.2. Dependencias cruzadas

Las dependencias entre agentes son el motor pedagógico del sistema. Cada agente necesita información o acciones de otros para completar su trabajo:

| Agente | Depende de | Para |
|--------|-----------|------|
| Centralita | Todos | Recibir informes de actuación para generar el InformeResolucion |
| Bomberos | Policía | Solicitar perímetro de seguridad antes de intervenir |
| Bomberos | Sanitario | Solicitar asistencia para víctimas localizadas durante el rescate |
| Sanitario | Policía | Solicitar escolta para acceder a zonas peligrosas |
| Sanitario | Municipal | Solicitar ambulancias adicionales o helipuerto |
| Policía | Municipal | Solicitar cortes de tráfico y señalización |
| Municipal | Bomberos | Información sobre zonas afectadas para planificar restauración |

---

## 2. Centralita 112

### 2.1. Descripción

La Centralita 112 es el **agente coordinador** del sistema. Recibe alertas de emergencia del coordinador del profesor (o de otros sistemas), clasifica la emergencia, despacha a los especialistas adecuados y genera un informe de resolución.

### 2.2. Agent Card

```json
{
  "name": "centralita_villa_olivar",
  "description": "Centralita 112 del sistema de emergencias de Villa Olivar. Recibe alertas de emergencia, clasifica según tipo y prioridad, despacha a especialistas y coordina la respuesta multiagente.",
  "url": "http://localhost:8010",
  "version": "1.0.0",
  "capabilities": {
    "streaming": true,
    "pushNotifications": false
  },
  "skills": [
    {
      "id": "clasificar_emergencia",
      "name": "Clasificación de emergencias",
      "description": "Analiza una alerta de emergencia y determina tipo (incendio, derrame, accidente, inundación, derrumbe), prioridad (baja, media, alta, crítica) y especialistas necesarios.",
      "tags": ["emergencia", "clasificacion", "triaje", "prioridad"]
    },
    {
      "id": "coordinar_respuesta",
      "name": "Coordinación de respuesta",
      "description": "Coordina la respuesta de los agentes especializados: envía alertas, recibe informes de actuación, agrega resultados y genera un informe de resolución completo.",
      "tags": ["coordinacion", "despacho", "informe", "resolucion"]
    },
    {
      "id": "consultar_estado",
      "name": "Consulta de estado del sistema",
      "description": "Informa sobre el estado actual del sistema: emergencias activas, agentes disponibles y recursos desplegados.",
      "tags": ["estado", "monitorización", "disponibilidad"]
    }
  ],
  "defaultInputModes": ["application/json", "text/plain"],
  "defaultOutputModes": ["application/json"]
}
```

### 2.3. FunctionTools (del Nivel 2)

| Herramienta | Función de `logica/` | Descripción |
|-------------|---------------------|-------------|
| `clasificar_emergencia` | `logica_centralita.clasificar_emergencia()` | Determina tipo, prioridad y especialistas |
| `generar_informe` | `logica_centralita.generar_informe()` | Agrega informes parciales en InformeResolucion |

### 2.4. Prompt de sistema

El prompt de la Centralita (en `prompts/centralita.txt`, trasladado como `instruction` del `LlmAgent`) define:

- **Rol:** "Eres la Centralita 112 del sistema de emergencias de Villa Olivar."
- **Competencias:** clasificar emergencias, asignar prioridades, despachar a especialistas.
- **Formato de salida:** JSON conforme al modelo `InformeResolucion`.
- **Coordinación:** con quién se comunica y para qué.
- **Ejemplos:** interacciones completas entrada/salida.

### 2.5. Flujo de procesamiento

```
Coordinador (profesor)              Centralita 112
        │                               │
        │  tasks/send                   │
        │  {DatosEmergencia}            │
        │──────────────────────────────►│
        │                               │ 1. LlmAgent analiza la emergencia
        │                               │ 2. FunctionTool: clasificar_emergencia()
        │                               │ 3. Determina especialistas necesarios
        │                               │ 4. Descubre Agent Cards
        │                               │ 5. Envía Tasks A2A a especialistas
        │                               │ 6. Recibe informes de actuación
        │                               │ 7. FunctionTool: generar_informe()
        │  Task: completed              │
        │  {InformeResolucion}          │
        │◄──────────────────────────────│
        │                               │
```

---

## 3. Bomberos

### 3.1. Descripción

El agente Bomberos es el especialista en **extinción de incendios, control de derrames químicos y rescate**. Evalúa riesgos, planifica intervenciones y coordina recursos de extinción.

### 3.2. Agent Card

```json
{
  "name": "bomberos_villa_olivar",
  "description": "Agente especialista en extinción de incendios, control de derrames químicos y operaciones de rescate del sistema de emergencias de Villa Olivar.",
  "url": "http://localhost:8011",
  "version": "1.0.0",
  "capabilities": {
    "streaming": true,
    "pushNotifications": false
  },
  "skills": [
    {
      "id": "evaluar_riesgo",
      "name": "Evaluación de riesgo",
      "description": "Evalúa el nivel de riesgo de un incidente (incendio, derrame, derrumbe) considerando materiales, extensión y proximidad a población.",
      "tags": ["emergencia", "riesgo", "evaluacion", "incendio", "derrame"]
    },
    {
      "id": "planificar_intervencion",
      "name": "Planificación de intervención",
      "description": "Diseña un plan de intervención incluyendo recursos necesarios, rutas de acceso, puntos de agua y estrategia de extinción o contención.",
      "tags": ["intervencion", "planificacion", "extincion", "contencion"]
    },
    {
      "id": "solicitar_recurso",
      "name": "Solicitud de recursos",
      "description": "Gestiona peticiones de recursos a otros agentes: perímetro de seguridad a Policía, asistencia sanitaria para víctimas encontradas durante rescate.",
      "tags": ["recursos", "coordinacion", "apoyo"]
    }
  ],
  "defaultInputModes": ["application/json", "text/plain"],
  "defaultOutputModes": ["application/json"]
}
```

### 3.3. FunctionTools

| Herramienta | Función de `logica/` | Descripción |
|-------------|---------------------|-------------|
| `evaluar_riesgo` | `logica_bomberos.evaluar_riesgo()` | Evalúa nivel de riesgo del incidente |
| `planificar_intervencion` | `logica_bomberos.planificar_intervencion()` | Diseña plan de intervención |

### 3.4. Tipos de emergencia

| Tipo | Acciones principales | Dependencias cruzadas |
|------|---------------------|----------------------|
| Incendio | Extinción, ventilación, rescate | Policía (perímetro), Sanitario (víctimas) |
| Derrame químico | Contención, neutralización, descontaminación | Policía (perímetro amplio), Sanitario (intoxicados) |
| Derrumbe | Apuntalamiento, rescate entre escombros | Sanitario (heridos), Municipal (maquinaria pesada) |

---

## 4. Sanitario

### 4.1. Descripción

El agente Sanitario es el especialista en **atención sanitaria de emergencias**. Realiza triaje de víctimas, gestiona evacuaciones y coordina recursos médicos.

### 4.2. Agent Card

```json
{
  "name": "sanitario_villa_olivar",
  "description": "Agente especialista en atención sanitaria de emergencias: triaje de víctimas, atención in situ, evacuación y coordinación de recursos médicos.",
  "url": "http://localhost:8012",
  "version": "1.0.0",
  "capabilities": {
    "streaming": true,
    "pushNotifications": false
  },
  "skills": [
    {
      "id": "calcular_triaje",
      "name": "Triaje de víctimas",
      "description": "Clasifica víctimas según gravedad (verde, amarillo, rojo, negro) y prioriza la atención médica.",
      "tags": ["sanitario", "triaje", "victimas", "clasificacion"]
    },
    {
      "id": "gestionar_evacuacion",
      "name": "Gestión de evacuación sanitaria",
      "description": "Planifica la evacuación de heridos: asignación de ambulancias, hospitales de destino y rutas de evacuación.",
      "tags": ["evacuacion", "ambulancia", "hospital", "transporte"]
    },
    {
      "id": "evaluar_riesgo_sanitario",
      "name": "Evaluación de riesgo sanitario",
      "description": "Evalúa riesgos sanitarios derivados de la emergencia: exposición a sustancias tóxicas, riesgo de epidemia, necesidad de descontaminación.",
      "tags": ["riesgo", "sanitario", "toxico", "descontaminacion"]
    }
  ],
  "defaultInputModes": ["application/json", "text/plain"],
  "defaultOutputModes": ["application/json"]
}
```

### 4.3. FunctionTools

| Herramienta | Función de `logica/` | Descripción |
|-------------|---------------------|-------------|
| `calcular_triaje` | `logica_sanitario.calcular_triaje()` | Clasifica víctimas por gravedad |
| `gestionar_evacuacion` | `logica_sanitario.gestionar_evacuacion()` | Planifica evacuación de heridos |

---

## 5. Policía

### 5.1. Descripción

El agente Policía es el especialista en **seguridad, control de accesos y gestión del tráfico**. Establece perímetros de seguridad, gestiona evacuaciones de la zona y controla el acceso de vehículos de emergencia.

### 5.2. Agent Card

```json
{
  "name": "policia_villa_olivar",
  "description": "Agente especialista en seguridad pública: establecimiento de perímetros, control de accesos, gestión de tráfico y protección de la zona de emergencia.",
  "url": "http://localhost:8013",
  "version": "1.0.0",
  "capabilities": {
    "streaming": true,
    "pushNotifications": false
  },
  "skills": [
    {
      "id": "establecer_perimetro",
      "name": "Establecimiento de perímetro",
      "description": "Define y establece un perímetro de seguridad alrededor de la zona de emergencia, con puntos de control de acceso.",
      "tags": ["seguridad", "perimetro", "control", "acceso"]
    },
    {
      "id": "gestionar_trafico",
      "name": "Gestión de tráfico",
      "description": "Planifica desvíos de tráfico, rutas alternativas y carriles de emergencia para facilitar el acceso de vehículos de emergencia.",
      "tags": ["trafico", "desvio", "ruta", "emergencia"]
    },
    {
      "id": "coordinar_evacuacion_civil",
      "name": "Evacuación civil",
      "description": "Coordina la evacuación de civiles de la zona afectada: puntos de reunión, rutas de evacuación y recuento de personas.",
      "tags": ["evacuacion", "civiles", "reunion", "seguridad"]
    }
  ],
  "defaultInputModes": ["application/json", "text/plain"],
  "defaultOutputModes": ["application/json"]
}
```

### 5.3. FunctionTools

| Herramienta | Función de `logica/` | Descripción |
|-------------|---------------------|-------------|
| `establecer_perimetro` | `logica_policia.establecer_perimetro()` | Define perímetro de seguridad |
| `gestionar_trafico` | `logica_policia.gestionar_trafico()` | Planifica desvíos de tráfico |

---

## 6. Servicios Municipales

### 6.1. Descripción

El agente de Servicios Municipales es el especialista en **infraestructuras, servicios públicos y restauración**. Gestiona cortes de suministros, limpieza de zonas afectadas y restauración de servicios.

### 6.2. Agent Card

```json
{
  "name": "municipal_villa_olivar",
  "description": "Agente de Servicios Municipales: gestión de infraestructuras, cortes de suministros, limpieza de zonas afectadas, restauración de servicios públicos y apoyo logístico.",
  "url": "http://localhost:8014",
  "version": "1.0.0",
  "capabilities": {
    "streaming": true,
    "pushNotifications": false
  },
  "skills": [
    {
      "id": "gestionar_suministros",
      "name": "Gestión de suministros",
      "description": "Coordina cortes y restauración de suministros (agua, gas, electricidad) en la zona afectada.",
      "tags": ["suministros", "agua", "gas", "electricidad", "corte"]
    },
    {
      "id": "planificar_limpieza",
      "name": "Planificación de limpieza",
      "description": "Planifica la limpieza y descontaminación de la zona afectada tras la emergencia, incluyendo gestión de residuos peligrosos.",
      "tags": ["limpieza", "descontaminacion", "residuos", "restauracion"]
    },
    {
      "id": "apoyo_logistico",
      "name": "Apoyo logístico",
      "description": "Proporciona apoyo logístico: maquinaria pesada, señalización temporal, alumbrado de emergencia y refugio temporal para evacuados.",
      "tags": ["logistica", "maquinaria", "señalizacion", "refugio"]
    }
  ],
  "defaultInputModes": ["application/json", "text/plain"],
  "defaultOutputModes": ["application/json"]
}
```

### 6.3. FunctionTools

| Herramienta | Función de `logica/` | Descripción |
|-------------|---------------------|-------------|
| `gestionar_suministros` | `logica_municipal.gestionar_suministros()` | Coordina cortes y restauración |
| `planificar_limpieza` | `logica_municipal.planificar_limpieza()` | Planifica limpieza post-emergencia |

---

## 7. Evolución de los agentes a través de los niveles

### 7.1. Tabla comparativa

| Aspecto | Nivel 1 | Nivel 2 | Nivel 3 |
|---------|---------|---------|---------|
| **Clase base** | `spade.agent.Agent` | `AgenteVillaOlivarLLM` (→ `LLMAgent`) | `LlmAgent` ADK + `AgentExecutor` |
| **Identidad** | JID XMPP | JID XMPP | URL HTTP + Agent Card |
| **Razonamiento** | `if/elif` determinista | `llm_chat()` con LLM | `LlmAgent` con `instruction` |
| **Herramientas** | Behaviours SPADE | `FunctionTool` ADK | `FunctionTool` ADK (preservadas) |
| **Comunicación** | FIPA-ACL sobre XMPP | FIPA-ACL sobre XMPP | Tasks A2A sobre HTTP |
| **Descubrimiento** | DF + MUC | DF + MUC | Agent Cards |
| **Despliegue** | Proceso compartido | Proceso compartido | Servidor HTTP por agente |

### 7.2. Lo que se reutiliza de cada nivel

```
Nivel 1 ──────────► logica/*.py (funciones puras)
                     ontologia/esquema_emergencias.json

Nivel 2 ──────────► herramientas/*.py (FunctionTool ADK)
                     prompts/*.txt (→ instruction de LlmAgent)
                     ontologia/modelos_compartidos.py (→ DataPart)

Nivel 3 ──────────► agent_cards/*.json (nuevo)
                     agentes/base_agente_a2a.py (nuevo)
                     descubrimiento/descubrimiento_a2a.py (nuevo)
```

---

## 8. Escenarios de prueba

### 8.1. Escenario básico: derrame químico

Un escenario completo que involucra a todos los agentes:

1. El coordinador envía `DatosEmergencia` con `tipo_emergencia: "derrame_quimico"` a la Centralita.
2. La Centralita clasifica como prioridad "crítica" y despacha a Bomberos, Sanitario, Policía y Municipal.
3. Bomberos evalúa el riesgo y planifica la contención del derrame.
4. Bomberos solicita a Policía el establecimiento de perímetro amplio.
5. Sanitario evalúa el riesgo de intoxicación y prepara triaje.
6. Policía establece perímetro y desvía tráfico.
7. Municipal corta suministro de agua en la zona y prepara equipos de limpieza.
8. Cada especialista envía su informe de actuación a la Centralita.
9. La Centralita genera `InformeResolucion` y lo envía al coordinador.

### 8.2. Escenario de cascada: incendio con propagación

Un escenario que prueba la comunicación entre múltiples agentes:

1. Incendio declarado en una nave industrial.
2. Bomberos detecta víctimas atrapadas → solicita a Sanitario.
3. El fuego se propaga a la calle → Policía amplía perímetro.
4. Se detecta que la nave almacena productos químicos → Bomberos actualiza a derrame.
5. Municipal corta gas y electricidad en la zona.
6. Sanitario solicita ambulancias adicionales a Municipal.
7. Todos los agentes actualizan sus informes a la Centralita.

### 8.3. Escenario de interoperabilidad

Un escenario que involucra agentes de otros grupos:

1. La emergencia requiere recursos que el grupo no tiene (ej: helicóptero).
2. La Centralita descubre Agent Cards de agentes de otros grupos.
3. La Centralita envía Tasks A2A a agentes externos solicitando apoyo.
4. Los agentes externos responden según su disponibilidad.
5. La Centralita agrega todas las respuestas (propias y externas).

---

*Documentación de agentes A2A — Proyecto Villa Olivar — Sistemas Multiagente — Universidad de Jaén*
