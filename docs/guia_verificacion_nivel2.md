# Guía de Verificación — Nivel 2

**Proyecto:** Sistema de Emergencias Villa Olivar — SPADE-LLM + ADK  
**Grupo:** LosXMPP  
**Asignatura:** Sistemas Multiagente — Grado en Ingeniería Informática — Universidad de Jaén  
**Curso:** 2025-2026  
**Hito al que aspira el grupo:** Hito 3 (nota 7)

---

## Sección A — Ejecución de las pruebas automatizadas

### A.1. Requisitos previos

- Python 3.12
- Docker en ejecución
- Entorno virtual `venv-nivel2` creado e instalado con `requirements.txt`

Activar el entorno virtual:

```bash
# Windows (PowerShell)
.\venv-nivel2\Scripts\Activate.ps1

# Windows (cmd)
venv-nivel2\Scripts\activate.bat
```

### A.2. Arrancar el contenedor Docker de Ollama

Las pruebas de lógica pura, ontología y herramientas ADK **no** requieren Ollama ni Prosody. Las pruebas de integración (`test_integracion.py`) utilizan mocks y tampoco requieren conexión real.

Para las pruebas que sí necesiten el LLM en ejecuciones futuras:

```bash
docker compose up -d
docker compose exec ollama ollama pull llama3.2:3b
```

Verificar que Ollama responde:

```bash
curl http://localhost:11434
# Salida esperada: Ollama is running
```

### A.3. Ejecutar la batería de pruebas

**Pruebas sin dependencias externas (lógica pura + ontología + herramientas + integración con mocks):**

```bash
pytest tests/ -v --timeout=60
```

**Solo las pruebas que no requieren XMPP ni LLM:**

```bash
pytest tests/test_logica_bomberos.py tests/test_logica_sanitario.py \
       tests/test_logica_policia.py tests/test_logica_municipal.py \
       tests/test_logica_centralita.py tests/test_ontologia.py \
       tests/test_herramientas_adk.py tests/test_integracion.py -v
```

### A.4. Pruebas

A continuación se listan todas las pruebas:

#### Hito 1 — Infraestructura base

| Prueba | Fichero |
|--------|---------|
| `test_esquema_es_json_valido` | `test_ontologia.py` |
| `test_esquema_tiene_definiciones_minimas` | `test_ontologia.py` |
| `test_alerta_valida_contra_esquema` | `test_ontologia.py` |
| `test_alerta_sin_campo_obligatorio_falla` | `test_ontologia.py` |
| `test_informe_valido_contra_esquema` | `test_ontologia.py` |
| `test_modelos_pydantic_importables` | `test_ontologia.py` |
| `test_functiontool_tiene_herramientas` | `test_herramientas_adk.py` |
| `test_functiontool_devuelve_resultado` | `test_herramientas_adk.py` |

#### Hito 2 — Tres módulos de herramientas

| Prueba | Fichero |
|--------|---------|
| `test_tres_modulos_herramientas_operativas` | `test_herramientas_adk.py` |

#### Hito 3 — Cinco agentes migrados

| Prueba | Fichero |
|--------|---------|
| `test_cinco_modulos_herramientas` | `test_herramientas_adk.py` |
| `test_esquema_tiene_cuatro_tipos` | `test_ontologia.py` |
| `test_solicitud_recurso_valida` | `test_ontologia.py` |
| `test_respuesta_recurso_valida` | `test_ontologia.py` |

#### Lógica pura (todos los hitos)

Todas las pruebas de `test_logica_bomberos.py`, `test_logica_sanitario.py`, `test_logica_policia.py`, `test_logica_municipal.py` y `test_logica_centralita.py` deben pasar. Estas pruebas verifican que los módulos `logica/` no tienen dependencias de SPADE ni de LLM.

### A.5. Salida esperada

```
collected XX items

tests/test_logica_bomberos.py      PASSED  [ ... ]
tests/test_logica_sanitario.py     PASSED  [ ... ]
tests/test_logica_policia.py       PASSED  [ ... ]
tests/test_logica_municipal.py     PASSED  [ ... ]
tests/test_logica_centralita.py    PASSED  [ ... ]
tests/test_ontologia.py            PASSED  [ ... ]
tests/test_herramientas_adk.py     PASSED  [ ... ]
tests/test_integracion.py          PASSED  [ ... ]

================ X passed in X.XXs ================
```

---

## Sección B — Ejecución de prueba del sistema multiagente

### B.1. Requisitos previos

1. Entorno virtual `venv-nivel2` activado.
2. Contenedores Docker levantados y modelo descargado:

```bash
docker compose up -d
docker compose exec ollama ollama pull llama3.2:3b
```

3. Verificación de la pila completa (XMPP + LLM):

```bash
python verificar_conexion.py
```

La salida debe indicar que Prosody acepta conexiones en `localhost:5222` y que Ollama responde en `localhost:11434`.

4. `config.yaml` con perfil local activo (configuración por defecto del repositorio):

```yaml
perfil_xmpp_activo: "local"
perfil_llm_activo: "local"
```

### B.2. Arranque del sistema

En una terminal con el entorno activado, desde la raíz del proyecto:

```bash
python main.py
```

### B.3. Información de la ejecución

El sistema arranca los cinco agentes en **orden aleatorio** (comportamiento deliberado de `random.shuffle()` para forzar tolerancia a la ausencia temporal de servicios). A continuación se describen las fases visibles en el log:

**Fase 1 — Carga de configuración:**
```
[INFO] Configuración cargada desde config.yaml
[INFO] Perfil XMPP activo: local (localhost:5222)
[INFO] Perfil LLM activo: local (llama3.2:3b)
[INFO] Método llm_chat() inyectado en LLMAgent (compatibilidad).
```

**Fase 2 — Registro XMPP y descubrimiento MUC:**  
Cada agente se conecta a Prosody, crea su cuenta (registro automático) y se anuncia en la sala MUC `emergencias@conference.localhost`. El orden es aleatorio:
```
[INFO] Agente 'bomberos' iniciado con JID: bomberos_losxmpp@localhost
[INFO] [BOMBEROS] Se ha unido a la MUC 'emergencias@conference.localhost' ...
[INFO] Agente 'centralita' iniciado con JID: centralita_losxmpp@localhost
[INFO] [CENTRALITA] Se ha unido a la MUC 'emergencias@conference.localhost' ...
... (resto de agentes en orden aleatorio)
[INFO] Agentes activos: centralita_losxmpp@localhost, bomberos_losxmpp@localhost, ...
```

**Fase 3 — Espera de la emergencia:**  
La centralita entra en `EstadoEspera` y el agente emisor inyecta una alerta de prueba:
```
[INFO] [CENTRALITA][ESPERA] Esperando alertas...
[INFO] [EMISOR] Alerta 'EMG-UJA-001' enviada correctamente.
[INFO] [CENTRALITA] Alerta recibida: EMG-UJA-001
```

**Fase 4 — Clasificación con LLM:**  
La centralita consulta al LLM para evaluar el tipo y prioridad:
```
[INFO] [CENTRALITA][CLASIFICACION] Pidiendo al LLM que evalúe y asigne prioridad...
[INFO] Sending prompt to Ollama (ollama/llama3.2:3b)
[INFO] Received text response from Ollama: {"tipo_emergencia": "incendio", "prioridad": "alta"}
[INFO] [CENTRALITA][CLASIFICACION] Emergencia EMG-UJA-001 clasificada operativamente como 'alta'.
```

**Fase 5 — Despacho a especialistas:**  
La centralita consulta al LLM qué servicios desplegar y les envía la alerta:
```
[INFO] [CENTRALITA][DESPACHO] Consultando al LLM para saber a quién despachar...
[INFO] [CENTRALITA] Alerta distribuida al agente bomberos_losxmpp@localhost (bomberos)
[INFO] [CENTRALITA] Alerta distribuida al agente policia_losxmpp@localhost (policia)
[INFO] [CENTRALITA] Alerta distribuida al agente sanitario_losxmpp@localhost (sanitario)
[INFO] [CENTRALITA] Alerta distribuida al agente municipal_losxmpp@localhost (municipal)
```

**Fase 6 — Respuestas de los especialistas (LLM + herramientas ADK):**  
Cada agente especialista recibe la alerta, invoca al LLM (que puede usar sus `FunctionTool` para razonar) y devuelve un informe:
```
[INFO] [BOMBEROS] Mensaje recibido de centralita_losxmpp@localhost
[INFO] Sending prompt to Ollama (ollama/llama3.2:3b)
[INFO] [BOMBEROS] Respuesta LLM: {"tipo_mensaje":"informe_actuacion","id_emergencia":"EMG-UJA-001",
       "agente_origen":"bomberos","estado":"en_camino","detalle":"Dotacion movilizada...","recursos_desplegados":[...]}
[INFO] [CENTRALITA] Informe recibido de bomberos: en_camino - Dotacion movilizada...
... (informes de policia, sanitario, municipal)
```

**Fase 7 — Cierre y generación del InformeResolucion:**  
Una vez todos los agentes han respondido (o tras el timeout de 120 s), la centralita genera el informe final con el LLM y lo envía al supervisor:
```
[INFO] [CENTRALITA] Emergencia EMG-UJA-001 finalizada
[INFO] Sending prompt to Ollama (ollama/llama3.2:3b)
[INFO] Received text response from Ollama: {"tipo_mensaje":"informe_resolucion","id_emergencia":"EMG-UJA-001",...}
[INFO] [CENTRALITA][CIERRE] InformeResolucion enviado con éxito al supervisor.
[INFO] [EMISOR] InformeResolucion recibido de centralita_losxmpp@localhost
```

### B.4. Traza de ejemplo orientativa

```
[INFO] Configuración cargada desde config.yaml
[INFO] Perfil XMPP activo: local (localhost:5222)
[INFO] Perfil LLM activo: local (llama3.2:3b)
[INFO] Método llm_chat() inyectado en LLMAgent (compatibilidad).
[INFO] Agente 'municipal' iniciado con JID: municipal_losxmpp@localhost
[INFO] Agente 'policia' iniciado con JID: policia_losxmpp@localhost
[INFO] Agente 'bomberos' iniciado con JID: bomberos_losxmpp@localhost
[INFO] Agente 'sanitario' iniciado con JID: sanitario_losxmpp@localhost
[INFO] Agente 'centralita' iniciado con JID: centralita_losxmpp@localhost
[INFO] Agentes activos: municipal_losxmpp@localhost, policia_losxmpp@localhost, ...
[INFO] [CENTRALITA][ESPERA] Esperando alertas...
[INFO] [SISTEMA] ¡EMERGENCIA: INCENDIO EN SECTOR 7!
[INFO] [EMISOR] Alerta 'EMG-UJA-001' enviada correctamente.
[INFO] [CENTRALITA] Alerta recibida: EMG-UJA-001
[INFO] [CENTRALITA][CLASIFICACION] Emergencia EMG-UJA-001 clasificada operativamente como 'alta'.
[INFO] [CENTRALITA] Alerta distribuida al agente bomberos_losxmpp@localhost (bomberos)
[INFO] [CENTRALITA] Alerta distribuida al agente policia_losxmpp@localhost (policia)
[INFO] [CENTRALITA] Alerta distribuida al agente sanitario_losxmpp@localhost (sanitario)
[INFO] [CENTRALITA] Alerta distribuida al agente municipal_losxmpp@localhost (municipal)
[INFO] [CENTRALITA] Informe recibido de bomberos: en_camino - Dotacion movilizada...
[INFO] [CENTRALITA] Informe recibido de policia: en_camino - Patrullas movilizadas...
[INFO] [CENTRALITA] Informe recibido de sanitario: recibido - Equipo sanitario en escena...
[INFO] [CENTRALITA] Informe recibido de municipal: actuando - Equipo de corte movilizado...
[INFO] [CENTRALITA] Emergencia EMG-UJA-001 finalizada
[INFO] [CENTRALITA][CIERRE] InformeResolucion enviado con éxito al supervisor.
[INFO] [EMISOR] InformeResolucion recibido de centralita_losxmpp@localhost:
       {"tipo_mensaje":"informe_resolucion","id_emergencia":"EMG-UJA-001",
        "tipo_emergencia":"incendio","prioridad":"alta","estado_final":"cerrado",
        "resumen":"Incendio controlado con intervención coordinada de todos los servicios.",
        "agentes_participantes":["bomberos_losxmpp@localhost","policia_losxmpp@localhost",...],
        "acciones_realizadas":["Extinción del foco","Control de accesos","Triaje de heridos",...]}
```

### B.5. Detener el sistema

Presionar `Ctrl+C` en la terminal. El sistema detiene todos los agentes limpiamente:

```
[INFO] Sistema interrumpido.
```

Para detener los contenedores Docker:

```bash
docker compose down
```

### B.6. Cambio de perfil

Para ejecutar con el servidor de la asignatura, cambiar en `config.yaml`:

```yaml
perfil_xmpp_activo: "servidor"   # sinbad2.ujaen.es:8022
perfil_llm_activo: "servidor"    # sinbad2ia.ujaen.es:8050 (solo laboratorio)
```

No se necesita Docker con este perfil. El servidor LLM solo es accesible desde la red del laboratorio.

---

*Sistemas Multiagente — Grado en Ingeniería Informática — Universidad de Jaén — Curso 2025-2026*
