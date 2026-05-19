# Pruebas del Sistema de Emergencias — Villa Olivar

## Estructura de pruebas por nivel

El sistema de pruebas se ha ampliado en cada nivel, manteniendo las pruebas
anteriores para verificar que la base de codigo sigue funcionando:

| Nivel | Pruebas | Dependencias |
|-------|---------|--------------|
| 1 | Logica pura, ontologia, conexion XMPP | Ninguna (funciones puras) / SPADE + XMPP |
| 2 | Herramientas ADK | ADK + Ollama |
| 3 | Agent Cards, agentes A2A, integracion, negociacion, interoperabilidad | aiohttp + ADK + Ollama |

---

## Clasificacion de pruebas del Nivel 3

### Pruebas sin dependencias externas (offline)

Estas pruebas no necesitan Ollama, ni servidores A2A, ni conexion de red.
Se pueden ejecutar en cualquier momento:

| Fichero | Que verifica |
|---------|-------------|
| `test_ontologia/` (paquete) | Los modelos Pydantic y los esquemas JSON de `ontologia/`. Contiene `test_enumeraciones.py`, `test_modelos.py` y `test_interop_supervisor.py`, que validan respectivamente los enumerados, la construccion/serializacion de los modelos Pydantic y la compatibilidad con los esquemas JSON. |
| `test_cliente_registro.py` | El cliente del registro REST (`descubrimiento/cliente_registro.py`): autotoken, alta/baja y descubrimiento de agentes contra un mock del servicio. |
| `test_logica_centralita.py` | Funciones puras de `logica/logica_centralita.py`. |
| `test_logica_bomberos.py` | Funciones puras de `logica/logica_bomberos.py`. |
| `test_logica_sanitario.py` | Funciones puras de `logica/logica_sanitario.py`. |
| `test_logica_policia.py` | Funciones puras de `logica/logica_policia.py`. |
| `test_logica_municipal.py` | Funciones puras de `logica/logica_municipal.py`. |
| `test_agent_cards.py` | La tarjeta de agente que compone `construir_agent_card` es valida y trae los campos obligatorios (`name`, `description`, `url`, `version`, `capabilities`, `skills`). |

```bash
# Ejecutar solo pruebas offline
pytest tests/test_logica_*.py tests/test_ontologia/ tests/test_cliente_registro.py tests/test_agent_cards.py -v
```

### Pruebas con Ollama (requieren LLM activo)

Estas pruebas necesitan que Ollama este arrancado con un modelo descargado:

| Fichero | Que verifica |
|---------|-------------|
| `test_herramientas_adk.py` | Las `FunctionTool` del Nivel 2 estan registradas en los `LlmAgent` y producen resultados validos. |
| `test_agente_a2a.py` | Cada agente A2A arranca, publica su Agent Card y responde a Tasks `tasks/send` con estado `completed`. Tambien verifica el ciclo de vida (`submitted` -> `working` -> `completed`/`failed`) y el manejo de peticiones malformadas. |

```bash
# Arrancar Ollama antes de ejecutar
docker compose up -d ollama

# Ejecutar pruebas con LLM
pytest tests/test_herramientas_adk.py tests/test_agente_a2a.py -v --timeout=60
```

### Pruebas de integracion (requieren todos los agentes activos)

Estas pruebas necesitan que los cinco agentes A2A esten arrancados
(ejecutar `python main.py` en otra terminal):

| Fichero | Que verifica |
|---------|-------------|
| `test_integracion_a2a.py` | Escenarios completos de emergencia sobre A2A: la Centralita recibe, clasifica, despacha a especialistas y devuelve `InformeResolucion`. Verifica `DataPart` con modelos Pydantic. |
| `test_negociacion_a2a.py` | El patron Contract Net sobre A2A: la Centralita solicita propuestas a especialistas, compara y asigna la emergencia. |

```bash
# Terminal 1: Arrancar agentes
python main.py

# Terminal 2: Ejecutar pruebas de integracion
pytest tests/test_integracion_a2a.py tests/test_negociacion_a2a.py -v --timeout=120
```

### Pruebas de interoperabilidad (requieren agentes de otros grupos)

Estas pruebas solo se pueden ejecutar en el laboratorio con agentes
de otros grupos activos en la red:

| Fichero | Que verifica |
|---------|-------------|
| `test_interoperabilidad.py` | Comunicacion cross-domain: un agente consulta a un agente de otro grupo, gestiona timeouts y fallbacks cuando un agente externo no esta disponible. |

```bash
# Solo en el laboratorio, con agentes de otros grupos activos
pytest tests/test_interoperabilidad.py -v --timeout=120
```

---

## Ejecucion completa

```bash
# 1. Arrancar Ollama
docker compose up -d ollama

# 2. Arrancar los agentes (en otra terminal)
python main.py

# 3. Ejecutar todas las pruebas
pytest tests/ -v --timeout=120

# 4. Guardar resultado para la entrega
pytest tests/ -v > resultado_tests_nivel3.txt 2>&1
```

---

## Correspondencia con los hitos de evaluacion

| Hito | Nota | Pruebas que deben pasar |
|------|------|------------------------|
| 1 | 5 | `test_logica_*`, `test_ontologia/`, `test_cliente_registro`, `test_agent_cards` (1 card), `test_agente_a2a` (1 agente), `test_herramientas_adk` |
| 2 | 6 | Hito 1 + `test_agent_cards` (3 cards), `test_agente_a2a` (3 agentes), `test_integracion_a2a` (basico) |
| 3 | 7 | Hito 2 + `test_agent_cards` (5 cards), `test_integracion_a2a` (escenario completo) |
| 4 | 8 | Hito 3 + `test_negociacion_a2a`, `test_agente_a2a` (ciclo de vida + input-required) |
| 5 | 9 | Hito 4 + `test_interoperabilidad` |
| 6 | 10 | Hito 5 + `test_agente_a2a` (malformadas + SSE), `test_integracion_a2a` (latencia) |

---

## Resolucion de problemas

| Problema | Causa probable | Solucion |
|----------|---------------|----------|
| `ModuleNotFoundError` (aiohttp, contrato) | Dependencias o paquete del contrato sin instalar | `pip install -r requirements.txt` e integrar el paquete `contrato/` |
| Timeout en pruebas A2A | Ollama lento o no arrancado | Verificar con `curl http://localhost:11434` |
| `Connection refused` en integracion | Agentes no arrancados | Ejecutar `python main.py` en otra terminal |
| Agent Card no valida | `construir_agent_card` incompleta | Revisar que devuelve un `AgentCard` con todos los campos del contrato |
| Tests de interoperabilidad fallan | No hay agentes de otros grupos | Solo ejecutar en el laboratorio |

---

*Pruebas del Nivel 3 — Proyecto Villa Olivar — Sistemas Multiagente — Universidad de Jaen*
