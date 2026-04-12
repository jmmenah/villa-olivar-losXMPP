# Hitos de Evaluación — Nivel 3

## Criterios de evaluación del proyecto integrador A2A

---

## 1. Sistema de evaluación

### 1.1. Peso del Nivel 3 en la asignatura

| Componente | Peso global | Nivel |
|------------|-------------|-------|
| Ejercicios Nivel 1 | 15% | 1 |
| Ejercicios Nivel 2 | 15% | 2 |
| Proyecto integrador Nivel 2 | 15% | 2 |
| **Proyecto integrador Nivel 3** | **40%** | **3** |
| Participación y reflexión | 15% | Transversal |

### 1.2. Desglose del Nivel 3

| Componente | Peso en Nivel 3 | Descripción |
|------------|-----------------|-------------|
| Puntuación automática del coordinador | 70% | Métricas objetivas generadas por el coordinador del profesor |
| Calidad de código y documentación | 20% | Estructura del código, pruebas, documentación en `doc/` |
| Presentación e innovación | 10% | Presentación de 3-4 minutos por grupo |

---

## 2. Métricas automáticas del coordinador

El coordinador del profesor ejecuta una batería de pruebas durante la sesión de evaluación:

### 2.1. Consultas de latencia (20 pruebas)

Peticiones simples que miden el tiempo de respuesta:

| Métrica | Descripción | Peso |
|---------|-------------|------|
| Tiempo medio de respuesta | Media de las 20 consultas | Alto |
| Percentil 95 | Tiempo por debajo del cual están el 95% de las respuestas | Medio |
| Tasa de éxito | Porcentaje de consultas que reciben respuesta válida | Alto |

**Umbrales de referencia:**

| Calificación | Tiempo medio | P95 | Tasa de éxito |
|-------------|-------------|-----|---------------|
| Excelente | < 10 s | < 20 s | 100% |
| Bueno | < 20 s | < 40 s | > 90% |
| Aceptable | < 30 s | < 60 s | > 80% |
| Insuficiente | > 30 s | > 60 s | < 80% |

### 2.2. Consultas de completitud (15 pruebas)

Escenarios que requieren coordinación con especialistas:

| Métrica | Descripción | Peso |
|---------|-------------|------|
| Campos presentes | Porcentaje de campos obligatorios de `InformeResolucion` presentes | Alto |
| Agentes participantes | Verificación de que se contactaron los especialistas relevantes | Alto |
| Coherencia | Las respuestas de los especialistas son coherentes con el tipo de emergencia | Medio |

### 2.3. Consultas de precisión (10 pruebas)

Escenarios específicos donde se evalúa la calidad de la respuesta:

| Métrica | Descripción | Peso |
|---------|-------------|------|
| Clasificación correcta | El tipo de emergencia se clasifica correctamente | Alto |
| Prioridad adecuada | La prioridad asignada es razonable | Medio |
| Especialistas correctos | Los especialistas contactados son los relevantes para el tipo de emergencia | Alto |

### 2.4. Peticiones malformadas (5 pruebas)

Verifican el manejo de errores:

| Métrica | Descripción | Peso |
|---------|-------------|------|
| No se cuelga | El agente no se bloquea ante una petición malformada | Alto |
| Task failed | El agente devuelve un Task con estado `failed` y mensaje descriptivo | Medio |
| Registro de error | El agente registra el error en sus logs | Bajo |

### 2.5. Negociación competitiva (3 pruebas)

Contract Net entre agentes:

| Métrica | Descripción | Peso |
|---------|-------------|------|
| Propuesta válida | El agente responde con una propuesta estructurada | Alto |
| Comparación de propuestas | La Centralita selecciona la mejor propuesta | Alto |
| Ejecución del ganador | El agente seleccionado ejecuta la acción y reporta | Medio |

---

## 3. Hitos detallados

### Hito 1 — Infraestructura A2A y primer agente (nota: 5)

**Objetivo:** demostrar que se comprende la infraestructura básica A2A.

**Checklist:**

- [ ] Rama `desarrollo-nivel3` existe con `config.yaml` extendido.
- [ ] SDK A2A instalado y verificable.
- [ ] Un agente desplegado como servidor HTTP con `uvicorn`.
- [ ] Agent Card publicada en `/.well-known/agent.json`.
- [ ] `AgentExecutor` conectado a `LlmAgent` de ADK con Ollama.
- [ ] `FunctionTool` del Nivel 2 integradas.
- [ ] El agente responde a `tasks/send` con Task `completed`.
- [ ] 5 pruebas nuevas pasan.

**Pruebas requeridas:**

```
tests/test_agent_cards.py::test_agent_card_centralita_valida        PASS
tests/test_agente_a2a.py::test_servidor_a2a_responde                PASS
tests/test_agente_a2a.py::test_task_send_devuelve_completed         PASS
tests/test_herramientas_adk.py::test_functiontools_integradas       PASS
tests/test_logica_centralita.py::test_logica_sin_dependencias       PASS
```

---

### Hito 2 — Tres agentes con comunicación (nota: 6)

**Objetivo:** demostrar comunicación A2A entre agentes del grupo.

**Checklist (acumulativo):**

- [ ] Tres agentes desplegados como servidores HTTP.
- [ ] Tres Agent Cards válidas con skills declaradas.
- [ ] La Centralita descubre las Agent Cards de los especialistas.
- [ ] La Centralita envía Tasks A2A a especialistas y recibe respuestas.
- [ ] Los datos se serializan como `DataPart` con modelos Pydantic.
- [ ] 4 pruebas adicionales pasan.

**Pruebas adicionales requeridas:**

```
tests/test_agent_cards.py::test_tres_agent_cards_validas            PASS
tests/test_agente_a2a.py::test_descubrimiento_agent_cards           PASS
tests/test_integracion_a2a.py::test_centralita_envia_task_a_esp.    PASS
tests/test_integracion_a2a.py::test_datapart_con_pydantic           PASS
```

---

### Hito 3 — Cinco agentes con coordinación completa (nota: 7)

**Objetivo:** sistema de emergencias completo sobre A2A.

**Checklist (acumulativo):**

- [ ] Los cinco agentes desplegados como servidores HTTP.
- [ ] Las cinco Agent Cards son válidas y tienen skills coherentes.
- [ ] La Centralita coordina un escenario completo de emergencia.
- [ ] Todos los especialistas procesan peticiones con LLM + FunctionTool.
- [ ] Se ejecuta un escenario de principio a fin sobre A2A.
- [ ] 3 pruebas adicionales pasan.

**Pruebas adicionales requeridas:**

```
tests/test_agent_cards.py::test_cinco_agent_cards                   PASS
tests/test_integracion_a2a.py::test_escenario_completo_a2a          PASS
tests/test_integracion_a2a.py::test_centralita_coordina_esp.        PASS
```

---

### Hito 4 — Contract Net y respuesta al coordinador (nota: 8)

**Objetivo:** negociación entre agentes y compatibilidad con el coordinador del profesor.

**Checklist (acumulativo):**

- [ ] Patrón Contract Net implementado sobre A2A.
- [ ] La Centralita solicita propuestas a especialistas, compara y asigna.
- [ ] Los agentes responden correctamente al coordinador del profesor.
- [ ] Manejo correcto del ciclo de vida de Tasks (submitted → working → completed/failed).
- [ ] Estado `input-required` implementado para solicitar más información.
- [ ] 4 pruebas adicionales pasan.

**Pruebas adicionales requeridas:**

```
tests/test_negociacion_a2a.py::test_contract_net_a2a                PASS
tests/test_integracion_a2a.py::test_respuesta_coordinador           PASS
tests/test_agente_a2a.py::test_ciclo_vida_task                      PASS
tests/test_agente_a2a.py::test_input_required                       PASS
```

---

### Hito 5 — Interoperabilidad y cascada (nota: 9)

**Objetivo:** comunicación con agentes de otros grupos y escenarios complejos.

**Checklist (acumulativo):**

- [ ] Comunicación funcional con agentes de otros grupos vía A2A.
- [ ] Escenario de cascada: eventos propagados entre 3+ agentes.
- [ ] Manejo de indisponibilidad de agentes externos (timeout, fallback).
- [ ] Agent Cards con metadata suficiente para descubrimiento cross-group.
- [ ] 3 pruebas adicionales pasan.

**Pruebas adicionales requeridas:**

```
tests/test_interoperabilidad.py::test_consulta_agente_externo       PASS
tests/test_interoperabilidad.py::test_timeout_agente_no_disponible  PASS
tests/test_integracion_a2a.py::test_escenario_cascada               PASS
```

---

### Hito 6 — Excelencia (nota: 10)

**Objetivo:** sistema robusto que supera la batería completa del coordinador.

**Checklist (acumulativo):**

- [ ] Supera la batería automática completa del coordinador.
- [ ] Funciona con perfil servidor (Ollama en `sinbad2ia.ujaen.es`).
- [ ] Streaming SSE implementado (`tasks/sendSubscribe`).
- [ ] Código limpio: sin URLs hardcodeadas, type hints, docstrings.
- [ ] Documentación completa en `doc/`.
- [ ] 4 pruebas adicionales pasan.

**Pruebas adicionales requeridas:**

```
tests/test_agente_a2a.py::test_peticion_malformada                  PASS
tests/test_agente_a2a.py::test_streaming_sse                        PASS
tests/test_integracion_a2a.py::test_latencia_aceptable              PASS
tests/test_agente_a2a.py::test_config_sin_hardcodear                PASS
```

---

## 4. Resumen de pruebas por hito

| Hito | Nota | Pruebas nuevas | Total acumulado | Componentes clave |
|------|------|----------------|-----------------|-------------------|
| 1 | 5 | 5 | 5 | 1 agente A2A, 1 Agent Card |
| 2 | 6 | +4 | 9 | 3 agentes, comunicación A2A |
| 3 | 7 | +3 | 12 | 5 agentes, escenario completo |
| 4 | 8 | +4 | 16 | Contract Net, coordinador |
| 5 | 9 | +3 | 19 | Interoperabilidad, cascada |
| 6 | 10 | +4 | 23 | Robustez, streaming, excelencia |

---

## 5. Presentación final

### 5.1. Formato

- **Duración:** 3-4 minutos por grupo.
- **Formato:** presentación libre (diapositivas, demo en vivo, o combinación).

### 5.2. Contenido esperado

| Sección | Duración sugerida | Contenido |
|---------|-------------------|-----------|
| Arquitectura | 1 min | Diagrama del sistema, decisiones de diseño, estructura de capas |
| Mapeo FIPA ↔ A2A | 1 min | Correspondencias concretas aplicadas a Villa Olivar |
| Demostración | 1 min | Ejecución de un escenario de emergencia sobre A2A |
| Lecciones | 30 s | Qué fue difícil, qué se aprendió, qué se haría diferente |

### 5.3. Criterios de evaluación de la presentación

| Criterio | Peso | Descripción |
|----------|------|-------------|
| Claridad | 30% | Explicación comprensible de la arquitectura y decisiones |
| Profundidad técnica | 30% | Demuestra comprensión del protocolo A2A y su relación con FIPA |
| Demostración | 25% | El sistema funciona en vivo (o se muestra evidencia convincente) |
| Innovación | 15% | Soluciones creativas, mejoras más allá de lo pedido |

---

## 6. Calidad de código y documentación (20%)

### 6.1. Código

| Criterio | Descripción |
|----------|-------------|
| Separación de capas | `logica/` sin dependencias, `herramientas/` con FunctionTool, `agentes/` con A2A |
| Configuración | Todo se lee de `config.yaml`, sin URLs ni puertos hardcodeados |
| Pruebas | Pruebas que pasan para el hito declarado |
| Convenciones | Type hints, docstrings, nombres descriptivos |
| Manejo de errores | Timeouts, agentes no disponibles, JSON malformado |

### 6.2. Documentación

| Criterio | Descripción |
|----------|-------------|
| Completitud | Cubre la evolución Nivel 1 → 2 → 3 |
| Coherencia | Narrativa clara que conecta FIPA → MCP → A2A |
| Diagramas | Arquitectura, flujo de datos, protocolos |
| Decisiones | Justificación de las decisiones técnicas |
| Calidad | Redacción clara, formato consistente |

---

*Hitos de evaluación — Proyecto Villa Olivar — Sistemas Multiagente — Universidad de Jaén*
