# Memoria Técnica - Nivel 2: Coordinación de Emergencias en Villa Olivar

## 1. Arquitectura del Sistema

La arquitectura del sistema multiagente (Nivel 2) se estructura en tres capas con responsabilidades separadas, siguiendo el principio: **«SPADE como esqueleto, LLM como cerebro»**.

```mermaid
graph TD
    subgraph Capa SPADE Superior
        A[Mensaje FIPA-ACL] --> B(Recepción en Behaviour)
        B --> C{Agente SPADE-LLM}
    end
    subgraph Capa LLM Intermedia
        C -->|llm_chat| D[LLM / Ollama]
        D -->|Razonamiento y Decisión| E[Invocación de Herramienta]
    end
    subgraph Capa de Dominio Inferior
        E -->|Google ADK - FunctionTool| F[Lógica Pura de Dominio]
        F -->|Resultado| D
    end
    D -->|Respuesta JSON| C
    C -->|Respuesta FIPA-ACL| G[Envío de Mensaje]
```

* **Capa de Dominio (inferior):** Contiene las funciones puras (`logica/*.py`) del Nivel 1. No tiene dependencias de SPADE ni de LLMs.
* **Capa LLM (intermedia):** Gestiona la conexión con el modelo (Ollama/Gemini mediante `LLMProvider`), el prompt de sistema y la toma de decisiones autónoma mediante `llm_chat()`. Esta capa delega la ejecución de herramientas a ADK.
* **Capa SPADE (superior):** Mantiene la identidad XMPP, los comportamientos (*behaviours*), la comunicación FIPA-ACL y el sistema de descubrimiento (salas MUC).

## 2. Estrategia de Prompting por Agente

La estrategia de *prompting* para cada agente se ha diseñado basándose en cinco elementos clave: rol, competencias, formato de salida, coordinación y ejemplos (*few-shot*).

* **Agente Centralita:**
    * *Estrategia:* Prompt exhaustivo enfocado en la coordinación. Se le instruye para recibir los `DatosEmergencia` del supervisor, delegar tareas a los especialistas correspondientes según la naturaleza del incidente (derrames, heridos, tráfico) y agregar sus respuestas. Se fuerza una salida estricta en JSON conforme al modelo `InformeResolucion`.
* **Agente Bomberos:**
    * *Estrategia:* Prompt especialista instruido para comprender incidentes de rescate, incendios y riesgos químicos. Tiene acceso a herramientas ADK (como evaluar riesgo) y devuelve sus informes de actuación en formato JSON según el modelo `RespuestaAgente`.
* **Agente Sanitario:**
    * *Estrategia:* Prompt centrado en la evaluación de pacientes y priorización médica (triaje). Se le orienta para invocar herramientas de cálculo de estado de heridos. Salida forzada a `RespuestaAgente`.
* **Agente Policía:**
    * *Estrategia:* Prompt orientado a asegurar zonas de emergencia, control de multitudes y gestión del tráfico o perímetros de seguridad. Salida forzada a `RespuestaAgente`.
* **Agente Servicios Municipales:**
    * *Estrategia:* Prompt enfocado en tareas de infraestructura urbana, cortes de suministro, contención física de derrames y limpieza post-incidente. Salida forzada a `RespuestaAgente`.

## 3. Reflexión Comparativa: Enfoques ADK y SPADE-LLM

La aplicación conjunta de ADK y SPADE-LLM en el escenario de Villa Olivar evidencia una sinergia clara entre las arquitecturas de agentes tradicionales y los agentes basados en grandes modelos de lenguaje:

* **SPADE-LLM (El Esqueleto):** Aporta la infraestructura de red robusta. Garantiza que la comunicación entre entidades distribuidas siga un estándar interoperable (XMPP + FIPA-ACL), manteniendo las ventajas de los comportamientos concurrentes y la gestión de presencia (MUC). Resuelve "cómo" se comunican y descubren los agentes.
* **Google ADK (El Cerebro y las Manos):** Proporciona la flexibilidad cognitiva. Transforma el paradigma determinista (árboles `if/elif/else` del Nivel 1) en un sistema de razonamiento semántico. Al envolver las funciones puras en `FunctionTool`, ADK permite que el LLM lea las cadenas de documentación (*docstrings*) e invoque código Python real basándose en su interpretación del contexto.
* **Conclusión:** Mientras SPADE aporta el marco social y de comunicación estructurada, ADK actúa como el traductor que conecta el razonamiento fluido del LLM con las acciones concretas del dominio de emergencias. El resultado es un sistema que no solo reacciona, sino que comprende, planifica y delega tareas complejas de manera autónoma.