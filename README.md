# Práctica en Equipo — Nivel 3

## Coordinación de Emergencias en Villa Olivar (ADK + A2A + Ollama)

**Asignatura:** Sistemas Multiagente — Grado en Ingeniería Informática
**Universidad de Jaén — Departamento de Informática**
**Curso:** 2025-2026
**Nivel:** 3 — Coordinación multiagente distribuida con protocolo A2A
**Modalidad:** Grupal (los mismos equipos de los Niveles 1 y 2)

[![License: GPL v3](https://img.shields.io/badge/License-GPLv3-blue.svg)](https://www.gnu.org/licenses/gpl-3.0)

---

## 1. Descripción general

En esta práctica el grupo completa la evolución del sistema multiagente de Villa Olivar llevándolo al estándar industrial **A2A (Agent-to-Agent Protocol)**. Los cinco agentes de emergencias (Centralita 112, Bomberos, Sanitario, Policía y Servicios Municipales) abandonan la infraestructura XMPP/FIPA-ACL de los Niveles 1 y 2 y se convierten en **servicios A2A independientes**, cada uno con su propio servidor HTTP, su **Agent Card** publicada y su ciclo de vida de **Tasks**.

El Nivel 3 cierra el arco pedagógico de la asignatura: los estudiantes aplican todo lo aprendido en los niveles anteriores para construir un sistema multiagente distribuido real donde múltiples agentes, desarrollados por diferentes equipos de trabajo, se comunican y coordinan mediante el protocolo A2A. Los patrones que se reconocen de FIPA (descubrimiento, negociación, Contract Net) se reimplementan sobre infraestructura web moderna.

### 1.1. Continuidad con los niveles anteriores

La pila tecnológica de cada agente se estructura en **tres capas** que han evolucionado a lo largo de la asignatura:

| Capa | Nivel 1 (FIPA/SPADE) | Nivel 2 (SPADE-LLM + ADK) | Nivel 3 (ADK + A2A) |
|------|----------------------|---------------------------|----------------------|
| **Dominio** (inferior) | `logica/*.py` — funciones puras | `logica/*.py` — preservado intacto | `logica/*.py` — preservado intacto |
| **Razonamiento** (intermedia) | `if/elif` determinista | `llm_chat()` + `FunctionTool` ADK | `LlmAgent` ADK + `FunctionTool` |
| **Comunicación** (superior) | XMPP + FIPA-ACL (SPADE) | XMPP + FIPA-ACL (SPADE-LLM) | **HTTP + A2A** (ADK + `a2a-sdk`) |

**Lo que se preserva intacto:**
- Las funciones puras de `logica/` (capa de Dominio).
- Las `FunctionTool` de `herramientas/` (capa de Razonamiento).
- Los prompts de `prompts/` (se trasladan como `instruction` de `LlmAgent`).
- Los modelos Pydantic de `ontologia/modelos_compartidos.py` (se reutilizan como `DataPart` en Tasks A2A).

**Lo que cambia:**
- La capa de comunicación: de SPADE (XMPP + FIPA-ACL) a ADK+A2A (HTTP + JSON-RPC + SSE).
- Los agentes ya no heredan de `LLMAgent` de SPADE-LLM, sino que se construyen como `LlmAgent` de Google ADK.
- El descubrimiento pasa del Directory Facilitator / salas MUC a **Agent Cards** publicadas en `/.well-known/agent.json`.
- Cada agente se despliega como un servidor HTTP independiente (con `uvicorn`).

---

## 2. Prerrequisitos

El alumno llega a esta práctica habiendo completado:

- **Nivel 1 completo:** cinco agentes SPADE funcionales con lógica de dominio separada, ontología JSON y sistema de descubrimiento.
- **Nivel 2 completo:** cinco agentes SPADE-LLM con `FunctionTool` ADK, prompts de sistema y comunicación con el supervisor.
- **Guión 8 (A2A básico):** agente echo A2A funcional con Agent Card publicada, siguiendo el tutorial oficial de A2A.
- **Guión 9 (ADK + Ollama + A2A):** agente A2A inteligente con `LlmAgent` de ADK y herramientas de dominio.
- **Temas 8, 9 y 10** de clases expositivas completados.

---

## 3. El protocolo A2A

### 3.1. Qué es A2A

El protocolo **A2A (Agent-to-Agent)**, creado por Google en abril de 2025 y donado a la Linux Foundation, estandariza cómo agentes de IA independientes se descubren, comunican y coordinan entre sí. Con más de 150 organizaciones respaldándolo, A2A representa el estándar emergente que estos futuros ingenieros encontrarán en la industria.

A2A es complementario a MCP: mientras **MCP** conecta un agente con sus herramientas (agente → herramienta), **A2A** conecta agentes entre sí (agente ↔ agente). En el Nivel 2, los agentes usaban MCP/ADK para acceder a herramientas; en el Nivel 3, usan A2A para comunicarse entre ellos.

### 3.2. Conceptos fundamentales

| Concepto A2A | Equivalente FIPA (Nivel 1) | Descripción |
|--------------|---------------------------|-------------|
| **Agent Card** | Directory Facilitator (DF) | Documento JSON publicado en `/.well-known/agent.json` que describe identidad, capacidades (skills) y endpoint del agente |
| **Task** | Mensaje FIPA-ACL | Unidad de trabajo con ciclo de vida: `submitted` → `working` → `input-required` → `completed` / `failed` / `canceled` |
| **Skill** | Behaviour | Capacidad declarada por un agente en su Agent Card |
| **DataPart** | Contenido del mensaje ACL | Datos estructurados (JSON) o no estructurados (texto) dentro de un Task |
| **Message** | Performativa + contenido | Comunicación dentro de un Task, con roles `user` (quien pide) y `agent` (quien ejecuta) |

### 3.3. Ciclo de vida de un Task

```
submitted ──► working ──► completed
                │              
                ▼              
          input-required       
                │              
                ▼              
             working ──► failed
                           │
                           ▼
                        canceled
```

Un Task A2A pasa por estados bien definidos:

1. **submitted:** el cliente envía una petición al agente.
2. **working:** el agente está procesando la petición.
3. **input-required:** el agente necesita información adicional del cliente.
4. **completed:** el agente ha terminado y devuelve el resultado.
5. **failed:** la petición ha fallado.
6. **canceled:** la petición fue cancelada.

Este ciclo de vida es el equivalente moderno de las performativas FIPA-ACL: `submitted` equivale a `request`, `working` a `agree`, `completed` a `inform` y `failed` a `failure`.

### 3.4. Arquitectura de tres capas A2A

Cada agente A2A se estructura internamente en tres capas:

**Capa de razonamiento:** un `LlmAgent` de Google ADK con Ollama como motor LLM. Contiene el prompt de sistema (`instruction`), las `FunctionTool` de dominio y la lógica de selección de herramientas. Esta capa se hereda directamente del Nivel 2.

**Capa de ejecución:** el `AgentExecutor` que conecta ADK con A2A. Traduce los Tasks A2A entrantes en interacciones ADK (sesiones del Runner) y convierte las respuestas ADK en actualizaciones de Task A2A.

**Capa de transporte:** `A2AStarletteApplication` + `uvicorn` que expone el agente como un servidor HTTP. Publica la Agent Card en `/.well-known/agent.json` y gestiona las peticiones JSON-RPC entrantes.

---

## 4. Arquitectura del sistema Villa Olivar — Nivel 3

### 4.1. Visión general

En el Nivel 3, cada agente de Villa Olivar es un **servidor HTTP independiente** que escucha en su propio puerto. El agente coordinador del profesor descubre las Agent Cards de todos los grupos, inyecta escenarios de emergencia y evalúa las respuestas.

```
┌─────────────────────────────────────────────────────────┐
│                   Red del laboratorio                    │
│                                                          │
│  ┌──────────────┐  ┌──────────────┐  ┌──────────────┐   │
│  │ Centralita   │  │  Bomberos    │  │  Sanitario   │   │
│  │  :8001       │  │   :8002      │  │   :8003      │   │
│  │ Agent Card   │  │ Agent Card   │  │ Agent Card   │   │
│  └──────┬───────┘  └──────┬───────┘  └──────┬───────┘   │
│         │                 │                 │            │
│         └────────┬────────┴────────┬────────┘            │
│                  │    HTTP/A2A     │                      │
│         ┌────────┴────────┬────────┴────────┐            │
│  ┌──────┴───────┐  ┌──────┴───────┐  ┌──────┴───────┐   │
│  │   Policía    │  │  Municipal   │  │ Coordinador  │   │
│  │    :8004     │  │   :8005      │  │  (profesor)  │   │
│  │ Agent Card   │  │ Agent Card   │  │   :8000      │   │
│  └──────────────┘  └──────────────┘  └──────────────┘   │
│                                                          │
│  ┌──────────────────────────────────────────────────┐    │
│  │            Ollama (sinbad2ia.ujaen.es)           │    │
│  │              o Docker local (:11434)              │    │
│  └──────────────────────────────────────────────────┘    │
└─────────────────────────────────────────────────────────┘
```

### 4.2. Puertos y convenciones

Cada grupo recibe un rango de puertos dentro del rango 8000-8100 asignado por el profesor. La convención de nombres sigue el patrón de los niveles anteriores:

| Agente | Puerto (ejemplo grupo 1) | Endpoint Agent Card |
|--------|--------------------------|---------------------|
| Centralita | 8010 | `http://localhost:8010/.well-known/agent.json` |
| Bomberos | 8011 | `http://localhost:8011/.well-known/agent.json` |
| Sanitario | 8012 | `http://localhost:8012/.well-known/agent.json` |
| Policía | 8013 | `http://localhost:8013/.well-known/agent.json` |
| Municipal | 8014 | `http://localhost:8014/.well-known/agent.json` |

### 4.3. Descubrimiento de agentes: de DF a Agent Cards

En el Nivel 1, los agentes se descubrían mediante el Directory Facilitator (DF) y la presencia XMPP en salas MUC. En el Nivel 3, el descubrimiento se realiza mediante **Agent Cards**: documentos JSON publicados en una URL conocida (`/.well-known/agent.json`) que describen la identidad, capacidades y endpoint de cada agente.

Ejemplo de Agent Card para el agente Bomberos:

```json
{
  "name": "bomberos_villa_olivar",
  "description": "Agente especialista en extinción de incendios, derrames químicos y rescate del sistema de emergencias de Villa Olivar",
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
      "description": "Evalúa el nivel de riesgo de un incidente para determinar los recursos necesarios",
      "tags": ["emergencia", "riesgo", "evaluacion"]
    },
    {
      "id": "planificar_intervencion",
      "name": "Planificación de intervención",
      "description": "Diseña un plan de intervención para el incidente reportado",
      "tags": ["emergencia", "intervencion", "planificacion"]
    }
  ],
  "defaultInputModes": ["application/json", "text/plain"],
  "defaultOutputModes": ["application/json"]
}
```

Las **skills** de la Agent Card son el equivalente moderno de los behaviours SPADE del Nivel 1 y de las `FunctionTool` ADK del Nivel 2. Describen qué sabe hacer el agente para que otros agentes (o el coordinador) puedan descubrirlo y decidir a quién dirigirse.

### 4.4. Comunicación entre agentes: de FIPA-ACL a Tasks A2A

La comunicación que en el Nivel 1 se realizaba mediante mensajes FIPA-ACL y en el Nivel 2 mediante `llm_chat()` sobre FIPA-ACL, ahora se realiza mediante **Tasks A2A** sobre HTTP.

| Operación | Nivel 1 (FIPA-ACL) | Nivel 3 (A2A) |
|-----------|---------------------|---------------|
| Enviar petición | `msg.set_metadata("performative", "request")` | `POST /` con `tasks/send` (JSON-RPC) |
| Recibir respuesta | `await self.receive()` con template | Respuesta JSON-RPC con Task actualizado |
| Streaming | No disponible | `POST /` con `tasks/sendSubscribe` + SSE |
| Cancelar | No estándar | `POST /` con `tasks/cancel` |
| Consultar estado | `query-ref` | `POST /` con `tasks/get` |

### 4.5. Negociación y Contract Net sobre A2A

El patrón Contract Net de FIPA se reimplementa sobre A2A. A diferencia de FIPA, A2A no tiene multicast nativo, por lo que el coordinador (Centralita) contacta individualmente a cada agente especialista:

1. La Centralita recibe un `DatosEmergencia` del coordinador del profesor (Task A2A).
2. La Centralita consulta las Agent Cards de los especialistas disponibles.
3. La Centralita envía un Task A2A a cada especialista relevante solicitando una propuesta.
4. Los especialistas responden con propuestas que incluyen recursos, tiempo estimado y disponibilidad.
5. La Centralita compara las propuestas y asigna la emergencia al especialista más adecuado.
6. La Centralita responde al coordinador con un `InformeResolucion`.

### 4.6. Interoperabilidad entre grupos

En el Nivel 3, los agentes de **diferentes grupos** deben poder comunicarse entre sí. Esto es posible porque todos comparten:

- La misma **ontología** (modelos Pydantic de `ontologia/modelos_compartidos.py`).
- El mismo **esquema JSON** (`ontologia/esquema_emergencias.json`).
- El mismo **protocolo** (A2A).
- El mismo formato de **Agent Cards**.

Las dependencias cruzadas entre agentes de distintos grupos son el motor pedagógico del sistema: si un agente de transporte del grupo A necesita datos meteorológicos del grupo B, los estudiantes experimentan en primera persona la necesidad de interoperabilidad.

---

## 5. Estructura de ficheros del proyecto

```
villa-olivar/
│
├── README.md ······························ Este fichero
├── config.yaml ···························· Perfiles XMPP + LLM + A2A (extendido)
├── docker-compose.yml ····················· Contenedores Docker (Prosody + Ollama)
├── main.py ································ Lanzador de agentes A2A (adaptado)
├── utils.py ······························· Funciones factoría (preservado)
├── requirements.txt ······················· Dependencias del Nivel 3
│
├── ontologia/
│   ├── esquema_emergencias.json ··········· Esquema JSON (preservado)
│   └── modelos_compartidos.py ············· Modelos Pydantic compartidos (profesor, solo lectura)
│
├── logica/ ································ Módulos PUROS (preservados, sin cambios)
│   ├── __init__.py
│   ├── logica_centralita.py
│   ├── logica_bomberos.py
│   ├── logica_sanitario.py
│   ├── logica_policia.py
│   └── logica_municipal.py
│
├── agentes/ ······························· Agentes ADK + A2A (evolucionados desde Nivel 2)
│   ├── __init__.py
│   ├── base_agente_a2a.py ················· Clase base con AgentExecutor + A2A (nuevo)
│   ├── agente_centralita.py ··············· LlmAgent ADK con A2A
│   ├── agente_bomberos.py
│   ├── agente_sanitario.py
│   ├── agente_policia.py
│   └── agente_municipal.py
│
├── prompts/ ······························· Prompts → instruction de LlmAgent (preservados)
│   ├── centralita.txt
│   ├── bomberos.txt
│   ├── sanitario.txt
│   ├── policia.txt
│   └── municipal.txt
│
├── herramientas/ ·························· FunctionTool de ADK (preservadas del Nivel 2)
│   ├── __init__.py
│   ├── herramientas_centralita.py
│   ├── herramientas_bomberos.py
│   ├── herramientas_sanitario.py
│   ├── herramientas_policia.py
│   └── herramientas_municipal.py
│
├── agent_cards/ ··························· Agent Cards A2A (nuevo)
│   ├── __init__.py
│   ├── card_centralita.json
│   ├── card_bomberos.json
│   ├── card_sanitario.json
│   ├── card_policia.json
│   └── card_municipal.json
│
├── descubrimiento/ ························ Descubrimiento A2A (evolucionado)
│   ├── __init__.py
│   └── descubrimiento_a2a.py ·············· Cliente para descubrir Agent Cards
│
├── tests/ ································· Pruebas automatizadas (ampliadas)
│   ├── __init__.py
│   ├── test_ontologia.py
│   ├── test_logica_centralita.py
│   ├── test_logica_bomberos.py
│   ├── test_logica_sanitario.py
│   ├── test_logica_policia.py
│   ├── test_logica_municipal.py
│   ├── test_herramientas_adk.py
│   ├── test_agent_cards.py ················ Validación de Agent Cards (nuevo)
│   ├── test_agente_a2a.py ················· Pruebas de agentes A2A (nuevo)
│   ├── test_integracion_a2a.py ············ Pruebas de integración A2A (nuevo)
│   ├── test_negociacion_a2a.py ············ Pruebas de Contract Net sobre A2A (nuevo)
│   └── test_interoperabilidad.py ·········· Pruebas cross-domain (nuevo)
│
├── xmpp/ ·································· (preservado para referencia, no se usa en Nivel 3)
│   └── prosody.cfg.lua
│
├── doc/ ··································· Documentación del proyecto (nuevo)
│   ├── ARQUITECTURA.md ···················· Evolución arquitectónica Nivel 1 → 2 → 3
│   ├── PROTOCOLO_A2A.md ·················· Documentación del protocolo A2A
│   ├── AGENTES_A2A.md ···················· Documentación de los agentes A2A
│   └── HITOS_EVALUACION.md ··············· Criterios de evaluación del Nivel 3
│
├── docs/
│   ├── guia_actualizacion_nivel2.md ······· Guía de actualización al Nivel 2 (referencia)
│   └── guia_actualizacion_nivel3.md ······· Guía de actualización al Nivel 3 (nuevo)
│
└── ejemplos/
    └── traza_ejecucion_nivel3.txt ········· Salida de consola esperada (orientativa)
```

**Anotaciones sobre el origen de cada directorio:**

- `logica/` → Preservado íntegramente desde el Nivel 1. No debe contener dependencias de SPADE, SPADE-LLM, ADK ni A2A.
- `herramientas/` → Preservado del Nivel 2. Las `FunctionTool` se reutilizan directamente en los `LlmAgent` de ADK.
- `prompts/` → Preservado del Nivel 2. El contenido se traslada como `instruction` del `LlmAgent` de ADK.
- `agentes/` → Evolucionado. Los agentes SPADE-LLM del Nivel 2 se reescriben como `LlmAgent` de ADK con transporte A2A.
- `agent_cards/` → Nuevo en el Nivel 3. Contiene las Agent Cards JSON de cada agente.
- `descubrimiento/` → Evolucionado. El descubrimiento por DF/MUC se sustituye por descubrimiento de Agent Cards.
- `doc/` → Nuevo en el Nivel 3. Documentación exhaustiva del proyecto completo.

---

## 6. Elementos nuevos que debe implementar el grupo

### 6.1. Fichero `config.yaml` extendido

El fichero `config.yaml` se extiende con una sección de configuración A2A:

```yaml
# Sección A2A (nueva en el Nivel 3)
perfiles_a2a:
  local:
    host: "localhost"
    puerto_base: 8010          # Se asigna por grupo
    ollama_url: "http://localhost:11434"
    modelo: "ollama/llama3.2:3b"
  servidor:
    host: "0.0.0.0"            # Accesible desde la red del laboratorio
    puerto_base: 8010
    ollama_url: "http://sinbad2ia.ujaen.es:8050"
    modelo: "ollama/llama3:8b"

perfil_a2a_activo: "local"

# Asignación de puertos por agente (offset desde puerto_base)
agentes_a2a:
  centralita:
    puerto_offset: 0           # puerto_base + 0 = 8010
    card: "agent_cards/card_centralita.json"
  bomberos:
    puerto_offset: 1           # puerto_base + 1 = 8011
    card: "agent_cards/card_bomberos.json"
  sanitario:
    puerto_offset: 2
    card: "agent_cards/card_sanitario.json"
  policia:
    puerto_offset: 3
    card: "agent_cards/card_policia.json"
  municipal:
    puerto_offset: 4
    card: "agent_cards/card_municipal.json"
```

### 6.2. Clase base `agentes/base_agente_a2a.py`

La clase base del Nivel 3 factoriza la infraestructura A2A común a todos los agentes:

- Creación del `LlmAgent` de ADK con el prompt de `prompts/{rol}.txt` como `instruction`.
- Registro de las `FunctionTool` del módulo `herramientas/{rol}.py`.
- Implementación del `AgentExecutor` que conecta ADK con A2A.
- Configuración de `A2AStarletteApplication` con `uvicorn`.
- Publicación de la Agent Card en `/.well-known/agent.json`.
- Conexión a Ollama (local o servidor) vía LiteLLM.

La cadena de herencia del Nivel 2 (`Agent` → `LLMAgent` → `AgenteVillaOlivarLLM`) se sustituye por la composición ADK+A2A. Ya no se usa herencia de clases SPADE; en su lugar, cada agente es una composición de `LlmAgent` (ADK) + `AgentExecutor` (A2A) + `A2AStarletteApplication` (transporte).

### 6.3. Agent Cards (`agent_cards/`)

Cada agente debe tener su Agent Card en formato JSON. La Agent Card es el contrato público que describe qué sabe hacer el agente. Las skills declaradas en la card deben corresponder a las `FunctionTool` implementadas en `herramientas/`.

Las Agent Cards se publican automáticamente en `/.well-known/agent.json` cuando el agente arranca. El coordinador del profesor las descubre para saber qué agentes están disponibles y qué capacidades tienen.

### 6.4. Migración de los agentes: Nivel 2 → Nivel 3

La migración de un agente del Nivel 2 al Nivel 3 afecta a la capa de comunicación:

**Lo que cambia:**

1. La clase del agente: de `AgenteVillaOlivarLLM` (SPADE-LLM) a composición `LlmAgent` + `AgentExecutor` + `A2AStarletteApplication`.
2. La comunicación: de mensajes FIPA-ACL sobre XMPP a Tasks A2A sobre HTTP.
3. El descubrimiento: de DF/MUC a Agent Cards.
4. El despliegue: de un proceso SPADE a un servidor HTTP independiente por agente.

**Lo que NO cambia:**

- Las funciones de `logica/` (capa de Dominio).
- Las `FunctionTool` de `herramientas/` (se reutilizan directamente).
- Los prompts de `prompts/` (se trasladan como `instruction`).
- Los modelos Pydantic de `ontologia/modelos_compartidos.py`.
- La lógica de razonamiento del LLM.

### 6.5. Lanzador `main.py` adaptado

El `main.py` del Nivel 3 arranca cada agente como un servidor HTTP independiente. A diferencia de los niveles anteriores, donde todos los agentes corrían en el mismo proceso, en el Nivel 3 cada agente es un servicio independiente.

```python
# Ejemplo conceptual del lanzador Nivel 3
import asyncio
import uvicorn

async def main():
    # Cargar configuración
    config = cargar_configuracion("config.yaml")
    perfil = config["perfiles_a2a"][config["perfil_a2a_activo"]]

    # Crear y arrancar cada agente en su puerto
    servidores = []
    for nombre, agente_config in config["agentes_a2a"].items():
        puerto = perfil["puerto_base"] + agente_config["puerto_offset"]
        servidor = crear_servidor_a2a(nombre, puerto, perfil)
        servidores.append(servidor)

    # Ejecutar todos los servidores concurrentemente
    await asyncio.gather(*[s.serve() for s in servidores])
```

### 6.6. Descubrimiento A2A (`descubrimiento/descubrimiento_a2a.py`)

El módulo de descubrimiento del Nivel 3 sustituye al del Nivel 1 (DF/MUC). Su función es localizar Agent Cards de otros agentes (del mismo grupo o de otros grupos) mediante peticiones HTTP:

```python
import httpx

async def descubrir_agente(url_base: str) -> dict:
    """Descubre un agente A2A leyendo su Agent Card."""
    async with httpx.AsyncClient() as client:
        respuesta = await client.get(f"{url_base}/.well-known/agent.json")
        return respuesta.json()

async def descubrir_agentes_grupo(puerto_base: int, num_agentes: int = 5) -> list:
    """Descubre todos los agentes de un grupo dado su puerto base."""
    agentes = []
    for offset in range(num_agentes):
        card = await descubrir_agente(f"http://localhost:{puerto_base + offset}")
        agentes.append(card)
    return agentes
```

---

## 7. Interacción con el agente coordinador del profesor

El agente coordinador del profesor es un agente A2A que ejecuta dos funciones principales:

### 7.1. Inyección de escenarios

El coordinador envía Tasks A2A a la Centralita de cada grupo con escenarios de emergencia:

1. **Consultas de latencia** (20): peticiones simples para medir el tiempo de respuesta.
2. **Consultas de completitud** (15): escenarios que requieren coordinación con especialistas.
3. **Consultas de precisión** (10): escenarios específicos donde se evalúa la calidad de la respuesta del LLM.
4. **Peticiones malformadas** (5): para verificar el manejo de errores.
5. **Negociación competitiva** (3): Contract Net entre agentes de diferentes grupos.

### 7.2. Evaluación automática

El coordinador genera métricas objetivas para cada grupo:

- **Latencia:** tiempo desde el envío del Task hasta la recepción de la respuesta.
- **Completitud:** porcentaje de campos obligatorios presentes en la respuesta.
- **Precisión:** corrección del contenido respecto al escenario planteado.
- **Robustez:** manejo correcto de peticiones malformadas y timeouts.

---

## 8. Flujo de trabajo en equipo con Git

### 8.1. Estructura de ramas

```
main
│
├── desarrollo-nivel1 ·················· (cerrada, entregada)
│
├── desarrollo-nivel2 ·················· (cerrada, entregada)
│
├── documentacion-nivel3 ··············· Documentación completa del proyecto
│
├── desarrollo-nivel3 ·················· Rama de integración para el Nivel 3
│   ├── nombre-apellido1
│   ├── nombre-apellido2
│   ├── nombre-apellido3
│   └── nombre-apellido4
```

### 8.2. Flujo de trabajo

El ciclo de trabajo es idéntico al de los niveles anteriores:

1. **Actualizar** la rama personal con los últimos cambios integrados:
   ```bash
   git checkout nombre-apellido
   git pull origin desarrollo-nivel3
   ```

2. **Desarrollar** en la rama personal:
   ```bash
   git add agentes/agente_bomberos.py agent_cards/card_bomberos.json
   git commit -m "Implementar agente Bomberos como servidor A2A con Agent Card"
   ```

3. **Integrar** en la rama de nivel:
   ```bash
   git checkout desarrollo-nivel3
   git pull origin desarrollo-nivel3
   git merge nombre-apellido
   git push origin desarrollo-nivel3
   ```

### 8.3. Organización del trabajo en equipo

Se enfatiza que cada miembro se encarga de **tareas independientes que abarcan múltiples agentes**, en lugar de que cada persona sea responsable de un único agente. Esto evita bloqueos y fomenta que todos comprendan el sistema completo.

---

## 9. Hitos de evaluación

La nota depende de la profundidad funcional alcanzada. Cada hito incluye los requisitos funcionales y las pruebas automatizadas que el grupo debe implementar.

---

### Hito 1 — Infraestructura A2A y primer agente desplegado (nota: 5)

**Requisitos funcionales:**

- La rama `desarrollo-nivel3` existe y contiene la extensión del `config.yaml` con la sección A2A.
- El SDK A2A está instalado (`pip install "a2a-sdk[http-server]"`).
- Al menos **un agente** (se recomienda la Centralita) está desplegado como servidor A2A con:
  - Agent Card publicada en `/.well-known/agent.json`.
  - `AgentExecutor` implementado con `LlmAgent` de ADK.
  - Servidor HTTP activo con `uvicorn`.
- El agente responde a peticiones `tasks/send` con un Task en estado `completed`.
- Las `FunctionTool` del Nivel 2 están integradas en el `LlmAgent`.

**Pruebas:**

| Prueba | Fichero | Descripción |
|--------|---------|-------------|
| `test_agent_card_centralita_valida` | `test_agent_cards.py` | La Agent Card de la Centralita es JSON válido y contiene los campos obligatorios. |
| `test_servidor_a2a_responde` | `test_agente_a2a.py` | El servidor A2A de la Centralita responde a `GET /.well-known/agent.json`. |
| `test_task_send_devuelve_completed` | `test_agente_a2a.py` | Un Task enviado con `tasks/send` devuelve un Task con estado `completed`. |
| `test_functiontools_integradas` | `test_herramientas_adk.py` | Las herramientas del Nivel 2 están registradas en el `LlmAgent`. |
| `test_logica_sin_dependencias` | `test_logica_*.py` | Los módulos `logica/` no contienen dependencias de frameworks. |

---

### Hito 2 — Tres agentes A2A con comunicación (nota: 6)

**Requisitos funcionales (acumulativo):**

- Al menos **tres agentes** están desplegados como servidores A2A con Agent Cards.
- La Centralita puede descubrir las Agent Cards de los especialistas.
- La Centralita puede enviar Tasks A2A a los especialistas y recibir respuestas.
- Los agentes utilizan los modelos Pydantic como `DataPart` en los Tasks.

**Pruebas (adicionales):**

| Prueba | Fichero | Descripción |
|--------|---------|-------------|
| `test_tres_agent_cards_validas` | `test_agent_cards.py` | Tres Agent Cards son JSON válido con skills declaradas. |
| `test_descubrimiento_agent_cards` | `test_agente_a2a.py` | La Centralita descubre las Agent Cards de dos especialistas. |
| `test_centralita_envia_task_a_especialista` | `test_integracion_a2a.py` | La Centralita envía un Task a Bomberos y recibe respuesta `completed`. |
| `test_datapart_con_pydantic` | `test_integracion_a2a.py` | Los datos del Task se deserializan con los modelos Pydantic compartidos. |

---

### Hito 3 — Los cinco agentes A2A con coordinación completa (nota: 7)

**Requisitos funcionales (acumulativo):**

- **Los cinco agentes** están desplegados como servidores A2A.
- La Centralita coordina un escenario completo: recibe `DatosEmergencia`, despacha a especialistas vía A2A, agrega respuestas y devuelve `InformeResolucion`.
- Todos los agentes publican Agent Cards con skills correctas.
- Se ejecuta un escenario de emergencia de principio a fin sobre A2A.

**Pruebas (adicionales):**

| Prueba | Fichero | Descripción |
|--------|---------|-------------|
| `test_cinco_agent_cards` | `test_agent_cards.py` | Las cinco Agent Cards son válidas y tienen skills coherentes. |
| `test_escenario_completo_a2a` | `test_integracion_a2a.py` | Un escenario de emergencia se resuelve completamente sobre A2A. |
| `test_centralita_coordina_especialistas` | `test_integracion_a2a.py` | La Centralita contacta a los especialistas relevantes según el tipo de emergencia. |

---

### Hito 4 — Contract Net sobre A2A y respuesta al coordinador (nota: 8)

**Requisitos funcionales (acumulativo):**

- El patrón **Contract Net** está implementado sobre A2A: la Centralita solicita propuestas a especialistas, compara y asigna.
- Los agentes responden correctamente a las peticiones del **coordinador del profesor**.
- El sistema maneja correctamente los estados del ciclo de vida A2A (`submitted` → `working` → `completed`/`failed`).
- Los agentes gestionan el estado `input-required` cuando necesitan más información.

**Pruebas (adicionales):**

| Prueba | Fichero | Descripción |
|--------|---------|-------------|
| `test_contract_net_a2a` | `test_negociacion_a2a.py` | La Centralita solicita propuestas a dos especialistas y selecciona la mejor. |
| `test_respuesta_coordinador` | `test_integracion_a2a.py` | El sistema responde al protocolo completo del coordinador del profesor. |
| `test_ciclo_vida_task` | `test_agente_a2a.py` | Un Task pasa por los estados `submitted` → `working` → `completed`. |
| `test_input_required` | `test_agente_a2a.py` | Un agente solicita información adicional con estado `input-required`. |

---

### Hito 5 — Interoperabilidad entre grupos y escenarios de cascada (nota: 9)

**Requisitos funcionales (acumulativo):**

- Los agentes del grupo pueden comunicarse con agentes de **otros grupos** vía A2A.
- El sistema funciona en un **escenario de cascada**: una cadena de eventos que se propaga entre al menos seis agentes (propios y de otros grupos).
- Los agentes manejan correctamente la indisponibilidad de agentes externos (timeout, fallback).
- Las Agent Cards incluyen metadata suficiente para que cualquier grupo pueda descubrir y usar los agentes.

**Pruebas (adicionales):**

| Prueba | Fichero | Descripción |
|--------|---------|-------------|
| `test_consulta_agente_externo` | `test_interoperabilidad.py` | Un agente consulta a un agente de otro grupo y recibe respuesta válida. |
| `test_timeout_agente_no_disponible` | `test_interoperabilidad.py` | El sistema gestiona gracefully un agente externo que no responde. |
| `test_escenario_cascada` | `test_integracion_a2a.py` | Un evento se propaga entre al menos tres agentes con respuestas coherentes. |

---

### Hito 6 — Excelencia: sistema robusto con evaluación automática (nota: 10)

**Requisitos funcionales (acumulativo):**

- El sistema supera la **batería automática** del coordinador: 20 consultas de latencia, 15 de completitud, 10 de precisión, 5 malformadas y 3 de negociación competitiva.
- El sistema funciona con el **perfil servidor** (Ollama en `sinbad2ia.ujaen.es`).
- El código cumple todas las reglas de la asignatura.
- La documentación del proyecto es completa y coherente.
- Los agentes soportan streaming SSE (`tasks/sendSubscribe`).

**Pruebas (adicionales):**

| Prueba | Fichero | Descripción |
|--------|---------|-------------|
| `test_peticion_malformada` | `test_agente_a2a.py` | Un Task con formato incorrecto devuelve estado `failed` con mensaje descriptivo. |
| `test_streaming_sse` | `test_agente_a2a.py` | El agente soporta `tasks/sendSubscribe` con actualizaciones SSE. |
| `test_latencia_aceptable` | `test_integracion_a2a.py` | El tiempo de respuesta medio es inferior a 30 segundos. |
| `test_config_sin_hardcodear` | `test_agente_a2a.py` | Los ficheros de `agentes/` no contienen URLs ni puertos escritos directamente. |

---

## 10. Tabla resumen de hitos

| Hito | Nota | Agentes A2A | Agent Cards | Contract Net | Interoperabilidad | Pruebas nuevas |
|------|------|-------------|-------------|--------------|-------------------|----------------|
| 1    | 5    | 1 desplegado | 1           | No           | No                | 5              |
| 2    | 6    | 3 desplegados | 3          | No           | No                | +4             |
| 3    | 7    | 5 desplegados | 5          | No           | No                | +3             |
| 4    | 8    | 5 completos  | 5           | Sí           | No                | +4             |
| 5    | 9    | 5 completos  | 5           | Sí           | Sí                | +3             |
| 6    | 10   | 5 robustos   | 5           | Sí           | Sí + streaming    | +4             |

---

## 11. Configuración del entorno

### 11.1. Instalación de dependencias

```bash
# Crear entorno virtual específico para el Nivel 3
python -m venv venv-nivel3
source venv-nivel3/bin/activate        # Linux/macOS
# venv-nivel3\Scripts\activate         # Windows

# Instalar dependencias
pip install -r requirements.txt

# Verificar instalaciones
python -c "from a2a.server.apps import A2AStarletteApplication; print('A2A SDK OK')"
python -c "from google.adk.agents import LlmAgent; print('ADK OK')"
python -c "from ontologia.modelos_compartidos import DatosEmergencia; print('Ontología OK')"
```

### 11.2. Arranque del sistema

**Perfil local (fuera del laboratorio):**

```bash
# Terminal 1: Arrancar Ollama en Docker
docker compose up -d ollama
docker exec ollama-villa-olivar ollama pull llama3.2:3b

# Terminal 2: Arrancar los agentes A2A
python main.py

# Verificar que los agentes responden
curl http://localhost:8010/.well-known/agent.json  # Centralita
curl http://localhost:8011/.well-known/agent.json  # Bomberos
```

**Perfil servidor (en el laboratorio):**

```yaml
# config.yaml — cambiar perfil
perfil_a2a_activo: "servidor"
```

```bash
python main.py
```

> **Nota:** en el Nivel 3 el servidor XMPP (Prosody) ya **no es necesario**. La comunicación entre agentes se realiza vía HTTP/A2A. Solo se necesita Ollama como motor LLM.

### 11.3. Ejecución de las pruebas

```bash
# Todas las pruebas
pytest tests/ -v

# Solo pruebas de lógica pura (sin red ni LLM)
pytest tests/test_logica_*.py tests/test_ontologia.py -v

# Solo pruebas de Agent Cards (sin servidor)
pytest tests/test_agent_cards.py -v

# Solo pruebas de agentes A2A (requieren Ollama)
pytest tests/test_agente_a2a.py -v --timeout=60

# Solo pruebas de integración A2A (requieren todos los agentes activos)
pytest tests/test_integracion_a2a.py -v --timeout=120
```

---

## 12. Evaluación del Nivel 3

| Componente | Peso | Descripción |
|------------|------|-------------|
| Puntuación automática del coordinador | 70% | Métricas de latencia, completitud, precisión, robustez y negociación |
| Calidad de código y documentación | 20% | Estructura del código, pruebas, documentación en `doc/` |
| Presentación e innovación | 10% | Presentación de 3-4 minutos: arquitectura, decisiones, mapeo FIPA↔A2A, lecciones |

---

## 13. Mapeo conceptual transversal: FIPA → MCP → A2A

Esta tabla resume la continuidad conceptual que vertebra los tres niveles de la asignatura:

| Concepto fundamental | Nivel 1 (FIPA/SPADE) | Nivel 2 (MCP/ADK) | Nivel 3 (A2A) |
|----------------------|----------------------|-------------------|---------------|
| **Unidad de funcionalidad** | Behaviour | Tool (`@mcp.tool()`) / FunctionTool | Skill (en Agent Card) |
| **Mensaje** | FIPA-ACL (12 campos) | JSON-RPC 2.0 | Task (ciclo de vida A2A) |
| **Intención comunicativa** | Performativa (request, inform...) | `tools/call` → result | Task states (submitted → completed) |
| **Descubrimiento** | Directory Facilitator (DF) | `tools/list` | Agent Cards (`/.well-known/agent.json`) |
| **Vocabulario compartido** | Ontología FIPA | JSON Schema | Skills + DataPart + JSON Schema |
| **Protocolo de interacción** | FIPA-Request, Contract Net | Ciclo call→result | Task lifecycle + negociación |
| **Gestión de plataforma** | AMS (Agent Management System) | Servidor MCP | Infraestructura (Docker, K8s) |
| **Transporte** | XMPP | stdio / HTTP (JSON-RPC) | HTTP + SSE (streaming) |
| **Interfaz de depuración** | `agent.web` (SPADE) | MCP Inspector | `adk web` |
| **Presencia** | Presencia XMPP (online/offline) | Disponibilidad HTTP | Endpoint accesible + Agent Card |

---

## 14. Entregable y plazo

### 14.1. Actividad de documentación

El grupo debe entregar una **documentación completa y coherente** del proyecto en la rama `documentacion-nivel3`. Esta documentación debe cubrir:

1. **Evolución arquitectónica:** cómo el sistema ha evolucionado del Nivel 1 al Nivel 3.
2. **Mapeo conceptual:** correspondencias entre FIPA, MCP y A2A aplicadas al escenario de Villa Olivar.
3. **Decisiones de diseño:** justificación de las decisiones técnicas tomadas en cada nivel.
4. **Diagramas:** arquitectura, flujo de datos, protocolos de comunicación.

### 14.2. Actividad de implementación

La implementación definitiva se realiza en la rama `desarrollo-nivel3`. Incluye:

1. Los cinco agentes A2A funcionales con Agent Cards.
2. La integración con el coordinador del profesor.
3. Las pruebas automatizadas.
4. El documento de verificación (`docs/guia_verificacion_nivel3.md`).

### 14.3. Procedimiento de entrega

1. Asegurar que `desarrollo-nivel3` contiene la versión final de la implementación.
2. Asegurar que `documentacion-nivel3` contiene la documentación completa.
3. Generar la salida de las pruebas:
   ```bash
   pytest tests/ -v > resultado_tests_nivel3.txt 2>&1
   ```
4. Etiquetar la entrega:
   ```bash
   git checkout main
   git merge desarrollo-nivel3
   git tag -a entrega-nivel3 -m "Entrega Nivel 3 — Villa Olivar"
   git push origin main --tags
   ```
5. Subir a PLATEA el PDF con: nombres, grupo, enlace al repositorio, hito máximo alcanzado.

### 14.4. Presentación final

Cada grupo realiza una **presentación de 3-4 minutos** que cubra:

- Arquitectura del sistema y decisiones de diseño.
- Mapeo FIPA ↔ A2A aplicado al escenario de Villa Olivar.
- Demostración del sistema en funcionamiento.
- Lecciones aprendidas.

---

*Sistemas Multiagente — Grado en Ingeniería Informática — Universidad de Jaén — Curso 2025-2026*
