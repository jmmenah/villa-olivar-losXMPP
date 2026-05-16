# Guía de actualización al Nivel 3

## Del Nivel 2 (SPADE-LLM + ADK) al Nivel 3 (ADK + A2A)

---

## 1. Antes de empezar

### 1.1. Requisitos previos

Verifica que tienes completado:

- [ ] Nivel 2 entregado y etiquetado (`entrega-nivel2`).
- [ ] Los cinco agentes SPADE-LLM funcionan con `FunctionTool` ADK.
- [ ] Los prompts de `prompts/` están afinados y producen salidas JSON parseables.
- [ ] Guiones 8 y 9 completados (agente echo A2A + agente inteligente A2A).
- [ ] Temas 8, 9 y 10 de clases expositivas completados.
- [ ] Docker instalado y funcionando.
- [ ] Python 3.12+ disponible.

### 1.2. Software necesario

| Software | Versión mínima | Comando de verificación |
|----------|---------------|------------------------|
| Python | 3.12 | `python --version` |
| Docker | 24.0 | `docker --version` |
| Docker Compose | 2.20 | `docker compose version` |
| Git | 2.40 | `git --version` |
| pip | 23.0 | `pip --version` |

---

## 2. Obtener la rama de desarrollo

### 2.1. Actualizar el repositorio

```bash
# Asegurarse de estar en la rama principal y actualizar
git checkout main
git pull origin main
```

### 2.2. Obtener la rama desarrollo-nivel3

```bash
# Si la rama viene del repositorio upstream (profesor)
git fetch upstream desarrollo-nivel3
git checkout -b desarrollo-nivel3 upstream/desarrollo-nivel3
git push -u origin desarrollo-nivel3

# Si la rama ya existe en local
git checkout desarrollo-nivel3
git pull origin desarrollo-nivel3
```

### 2.3. Crear ramas personales

```bash
# Cada miembro del equipo crea su rama personal
git checkout desarrollo-nivel3
git checkout -b nombre-apellido
git push -u origin nombre-apellido
```

**Estructura de ramas resultante:**

```
main
├── desarrollo-nivel1 (cerrada)
├── desarrollo-nivel2 (cerrada)
├── documentacion-nivel3
└── desarrollo-nivel3
    ├── nombre-apellido1
    ├── nombre-apellido2
    ├── nombre-apellido3
    └── nombre-apellido4
```

---

## 3. Instalar dependencias

### 3.1. Crear nuevo entorno virtual

Se recomienda un entorno virtual específico para el Nivel 3, ya que las dependencias cambian significativamente (se elimina SPADE-LLM y se añade el SDK A2A):

```bash
# Crear entorno virtual nuevo
python -m venv venv-nivel3
source venv-nivel3/bin/activate        # Linux/macOS
# venv-nivel3\Scripts\activate         # Windows

# Instalar dependencias
pip install -r requirements.txt
```

### 3.2. Dependencias nuevas del Nivel 3

```txt
# Preservadas del Nivel 2
google-adk                    # Framework de agentes LLM
ollama                        # Cliente Ollama
httpx                         # Cliente HTTP async
litellm                       # Abstracción multi-LLM
pydantic>=2.0                 # Modelos de datos
pyyaml                        # Configuración YAML
jsonschema                    # Validación JSON Schema

# Nuevas en el Nivel 3
a2a-sdk[http-server]          # SDK del protocolo A2A con servidor HTTP
uvicorn                       # Servidor ASGI para A2A
starlette                     # Framework web (dependencia de a2a-sdk)

# Eliminadas en el Nivel 3
# spade>=4.1.2                # Ya no se usa SPADE
# spade-llm                   # Ya no se usa SPADE-LLM

# Pruebas
pytest
pytest-asyncio
pytest-timeout
```

### 3.3. Verificar instalaciones

```bash
# Verificar SDK A2A
python -c "from a2a.server.apps import A2AStarletteApplication; print('A2A SDK OK')"

# Verificar ADK
python -c "from google.adk.agents import LlmAgent; print('ADK OK')"

# Verificar el paquete del contrato externo (modelos Pydantic del Nivel 3)
python -c "from contrato.alerta_emergencia import AlertaEmergencia; print('Contrato OK')"
# Nota: el paquete contrato/ se integra fusionando la rama
# evaluacion-profesor. Hasta entonces este import fallará.

# Verificar LiteLLM
python -c "import litellm; print('LiteLLM OK')"

# Verificar uvicorn
python -c "import uvicorn; print('uvicorn OK')"
```

---

## 4. Configurar la infraestructura

### 4.1. Docker: solo Ollama

En el Nivel 3, el servidor XMPP (Prosody) ya **no es necesario**. La comunicación entre agentes se realiza vía HTTP/A2A. Solo se necesita Ollama:

```bash
# Arrancar solo Ollama
docker compose up -d ollama

# Verificar que Ollama responde
curl http://localhost:11434
# Salida esperada: Ollama is running

# Descargar modelo (si no está descargado del Nivel 2)
docker exec ollama-ssmmaa ollama pull llama3.2:3b

# Verificar modelo
docker exec ollama-ssmmaa ollama list
```

> **Nota:** si ya tienes el modelo descargado del Nivel 2 en el volumen Docker `ollama_data`, no necesitas descargarlo de nuevo.

### 4.2. Actualizar `config.yaml`

Añadir la sección de configuración A2A al fichero `config.yaml`:

```yaml
# === SECCIÓN A2A (nueva en el Nivel 3) ===

perfiles_a2a:
  local:
    host: "localhost"
    puerto_base: 8010          # Ajustar según asignación del profesor
    ollama_url: "http://localhost:11434"
    modelo: "ollama/llama3.2:3b"
  servidor:
    host: "192.168.1.11"       # IP del PC del alumno en la red del aula
    puerto_base: 8110          # Ajustar según asignación del profesor (rango 8100-8200)
    ollama_url: "http://sinbad2ia.ujaen.es:8050"
    modelo: "ollama/llama3:8b"

perfil_a2a_activo: "local"

agentes_a2a:
  centralita:
    puerto_offset: 0
    card: "agent_cards/card_centralita.json"
  bomberos:
    puerto_offset: 1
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

### 4.3. Puerto base asignado

Cada grupo recibe un **puerto base** del profesor dentro del rango 8000-8100. Los cinco agentes del grupo usan puertos consecutivos a partir de ese base:

| Grupo | Puerto base | Centralita | Bomberos | Sanitario | Policía | Municipal |
|-------|-------------|------------|----------|-----------|---------|-----------|
| Grupo 1 | 8010 | 8010 | 8011 | 8012 | 8013 | 8014 |
| Grupo 2 | 8020 | 8020 | 8021 | 8022 | 8023 | 8024 |
| Grupo 3 | 8030 | 8030 | 8031 | 8032 | 8033 | 8034 |
| ... | ... | ... | ... | ... | ... | ... |

---

## 5. Migración de los agentes

### 5.1. Resumen de cambios por fichero

| Fichero | Acción | Detalle |
|---------|--------|---------|
| `logica/*.py` | **Sin cambios** | Las funciones puras se preservan intactas |
| `herramientas/*.py` | **Sin cambios** | Las `FunctionTool` se reutilizan directamente |
| `prompts/*.txt` | **Sin cambios** | Se trasladan como `instruction` del `LlmAgent` |
| `ontologia/modelos_compartidos.py` | **Dejar de usar** | Modelos del Nivel 2 (FIPA-ACL). En el Nivel 3 el contrato externo vive en el paquete `contrato/` de la rama `evaluacion-profesor` y se integra mediante fusión. |
| `ontologia/esquema_emergencias.json` | **Referencia histórica** | Esquema JSON del Nivel 2. No vinculante en el Nivel 3. |
| `contrato/` (fusionado desde `evaluacion-profesor`) | **Nuevo** | Paquete Pydantic con los modelos vinculantes del Nivel 3 (`AlertaEmergencia`, `InformeResolucion`, `EventoTraza`, `ConsultaEstado`, `EstadoAgente`, `AgentCard`). Se serializa como `DataPart` en los Tasks A2A. |
| `config.yaml` | **Extender** | Añadir sección A2A |
| `requirements.txt` | **Actualizar** | Eliminar SPADE, añadir a2a-sdk |
| `main.py` | **Reescribir** | Lanzador de servidores HTTP |
| `agentes/base_agente_llm.py` | **Reemplazar** | Nueva clase base A2A |
| `agentes/agente_*.py` | **Reescribir** | De SPADE-LLM a LlmAgent ADK |
| `agent_cards/*.json` | **Crear** | Agent Cards para cada agente |
| `descubrimiento/` | **Reescribir** | De DF/MUC a Agent Cards |
| `tests/` | **Ampliar** | Nuevas pruebas A2A |

### 5.2. Paso 1: crear la clase base A2A

Crear `agentes/base_agente_a2a.py` con la infraestructura A2A común:

```python
"""
Clase base para agentes A2A de Villa Olivar (Nivel 3).

Factoriza la configuración común: creación del LlmAgent de ADK,
implementación del AgentExecutor, configuración de A2AStarletteApplication
y publicación de la Agent Card.
"""
import json
from pathlib import Path

from google.adk.agents import LlmAgent
from google.adk.runners import Runner
from a2a.server.apps import A2AStarletteApplication
from a2a.server.agent_execution import AgentExecutor
from a2a.types import AgentCard


def crear_agente_a2a(nombre, prompt_path, herramientas, card_path, config):
    """
    Crea un agente A2A completo con las tres capas:
    razonamiento (LlmAgent), ejecución (AgentExecutor) y
    transporte (A2AStarletteApplication).
    """
    # Capa de razonamiento: LlmAgent de ADK
    instruction = Path(prompt_path).read_text(encoding="utf-8")
    agente_llm = LlmAgent(
        name=nombre,
        model=config["modelo"],
        instruction=instruction,
        tools=herramientas
    )

    # Capa de ejecución: AgentExecutor
    runner = Runner(agent=agente_llm, app_name=nombre)
    executor = AgentExecutor(runner=runner)

    # Capa de transporte: A2AStarletteApplication
    with open(card_path, "r", encoding="utf-8") as f:
        card_data = json.load(f)
    agent_card = AgentCard(**card_data)

    app = A2AStarletteApplication(
        agent_card=agent_card,
        agent_executor=executor
    )

    return app
```

### 5.3. Paso 2: crear las Agent Cards

Crear un fichero JSON por agente en `agent_cards/`:

```bash
mkdir -p agent_cards
```

Cada Agent Card debe contener las skills que corresponden a las `FunctionTool` del agente. Consultar `doc/AGENTES_A2A.md` para ver los ejemplos completos de cada Agent Card.

### 5.4. Paso 3: migrar los agentes

Para cada agente, transformar de SPADE-LLM a ADK+A2A:

**Antes (Nivel 2):**
```python
from agentes.base_agente_llm import AgenteVillaOlivarLLM

class AgenteBomberos(AgenteVillaOlivarLLM):
    async def setup(self):
        await super().setup()
        # Registrar herramientas y behaviours
```

**Después (Nivel 3):**
```python
from agentes.base_agente_a2a import crear_agente_a2a
from herramientas.herramientas_bomberos import herramientas_bomberos

app_bomberos = crear_agente_a2a(
    nombre="bomberos_villa_olivar",
    prompt_path="prompts/bomberos.txt",
    herramientas=herramientas_bomberos,
    card_path="agent_cards/card_bomberos.json",
    config=config_a2a
)
```

### 5.5. Paso 4: actualizar el lanzador

Reescribir `main.py` para arrancar cada agente como servidor HTTP:

```python
import asyncio
import uvicorn
from agentes.base_agente_a2a import crear_agente_a2a
# ... importar herramientas de cada agente ...

async def main():
    config = cargar_configuracion("config.yaml")
    perfil = config["perfiles_a2a"][config["perfil_a2a_activo"]]

    servidores = []
    for nombre, cfg in config["agentes_a2a"].items():
        puerto = perfil["puerto_base"] + cfg["puerto_offset"]
        # Crear app A2A para cada agente
        app = crear_agente_a2a(nombre, ...)
        # Crear configuración uvicorn
        server_config = uvicorn.Config(app, host=perfil["host"], port=puerto)
        server = uvicorn.Server(server_config)
        servidores.append(server.serve())

    await asyncio.gather(*servidores)

if __name__ == "__main__":
    asyncio.run(main())
```

### 5.6. Paso 5: actualizar el descubrimiento

Reescribir `descubrimiento/descubrimiento_a2a.py` para usar Agent Cards:

```python
import httpx

async def descubrir_agente(url_base: str) -> dict:
    """Descubre un agente A2A leyendo su Agent Card."""
    resultado = {}
    async with httpx.AsyncClient(timeout=10) as client:
        respuesta = await client.get(f"{url_base}/.well-known/agent.json")
        resultado = respuesta.json()
    return resultado
```

### 5.7. Paso 6: ampliar las pruebas

Crear los nuevos ficheros de test:

- `tests/test_agent_cards.py` — Validación de Agent Cards.
- `tests/test_agente_a2a.py` — Pruebas de agentes A2A individuales.
- `tests/test_integracion_a2a.py` — Pruebas de integración.
- `tests/test_negociacion_a2a.py` — Pruebas de Contract Net sobre A2A.
- `tests/test_interoperabilidad.py` — Pruebas cross-domain.

---

## 6. Verificación rápida

### 6.1. Verificar un agente individual

```bash
# 1. Arrancar Ollama
docker compose up -d ollama

# 2. Arrancar un solo agente (ej: Centralita en :8010)
python -c "
import uvicorn
from agentes.base_agente_a2a import crear_agente_a2a
# ... crear app_centralita ...
uvicorn.run(app_centralita, host='localhost', port=8010)
"

# 3. Verificar Agent Card
curl http://localhost:8010/.well-known/agent.json

# 4. Enviar un Task de prueba
curl -X POST http://localhost:8010/ \
  -H "Content-Type: application/json" \
  -d '{
    "jsonrpc": "2.0",
    "method": "tasks/send",
    "params": {
      "id": "test-001",
      "message": {
        "role": "user",
        "parts": [{"type": "text", "text": "Estado del sistema"}]
      }
    },
    "id": "1"
  }'
```

### 6.2. Verificar la comunicación entre agentes

```bash
# 1. Arrancar todos los agentes
python main.py

# 2. Verificar que todos responden
for port in 8010 8011 8012 8013 8014; do
  echo "Puerto $port:"
  curl -s http://localhost:$port/.well-known/agent.json | python -m json.tool | head -3
  echo
done

# 3. Ejecutar pruebas de integración
pytest tests/test_integracion_a2a.py -v --timeout=120
```

---

## 7. Elección del modelo LLM

Los modelos disponibles son los mismos del Nivel 2:

| Modelo | Descarga | RAM | Equipo mínimo | Calidad |
|--------|----------|-----|---------------|---------|
| `llama3.2:3b` | ~2.0 GB | ~5 GB | 8 GB RAM, 4 cores | Básica |
| `gemma3:4b` | ~3.3 GB | ~6 GB | 8 GB RAM, 4 cores | Buena |
| `llama3:8b` | ~4.7 GB | ~10 GB | 16 GB RAM, 8 cores | Alta |

> **Nota:** en el Nivel 3, cada agente ejecuta su propio `LlmAgent` pero todos comparten la misma instancia de Ollama. El rendimiento depende de cuántos agentes estén procesando peticiones simultáneamente.

---

## 8. Resolución de problemas

| Problema | Solución |
|----------|----------|
| `ModuleNotFoundError: a2a` | `pip install "a2a-sdk[http-server]"` |
| `Address already in use` en un puerto | Otro proceso ocupa el puerto. Verificar con `lsof -i :8010` y detenerlo. |
| Agent Card no accesible | Verificar que el servidor uvicorn está activo y el puerto es correcto. |
| Task devuelve `failed` | Revisar logs de uvicorn. Probablemente el LLM no está disponible. |
| Timeout al contactar otro agente | Verificar que el agente destino está activo. Aumentar timeout en `httpx`. |
| Ollama lento con 5 agentes | Reducir modelo a `llama3.2:3b` o aumentar RAM asignada a Docker. |
| `Connection refused` a Ollama | `docker compose up -d ollama` y verificar con `curl http://localhost:11434`. |

---

## 9. Entrega

### 9.1. Documento de verificación

El grupo debe incluir `doc/guia_verificacion_nivel3.md` con:

**Sección A — Pruebas automatizadas:**
1. Cómo arrancar Ollama y descargar el modelo.
2. Comando exacto para ejecutar las pruebas.
3. Salida esperada según el hito al que aspira el grupo.

**Sección B — Ejecución de prueba del sistema:**
1. Cómo arrancar los cinco agentes A2A.
2. Cómo verificar que las Agent Cards son accesibles.
3. Cómo enviar un escenario de emergencia con `curl`.
4. Traza de ejemplo de la salida esperada.

### 9.2. Procedimiento de entrega

```bash
# 1. Generar resultado de pruebas
pytest tests/ -v > resultado_tests_nivel3.txt 2>&1
git add resultado_tests_nivel3.txt
git commit -m "Añadir resultado de las pruebas del Nivel 3"

# 2. Etiquetar la entrega
git checkout main
git merge desarrollo-nivel3
git tag -a entrega-nivel3 -m "Entrega Nivel 3 — Villa Olivar"
git push origin main --tags
```

### 9.3. Contenido obligatorio

- Todos los ficheros fuente de `logica/`, `agentes/`, `herramientas/`, `prompts/`, `agent_cards/`, `descubrimiento/` y `tests/`.
- El paquete `contrato/` fusionado desde la rama `evaluacion-profesor` (modelos Pydantic vinculantes del Nivel 3).
- El fichero `ontologia/modelos_compartidos.py` y `ontologia/esquema_emergencias.json`, **sin modificar**, como referencia histórica del Nivel 2 (no vinculantes en la evaluación del Nivel 3).
- Los ficheros `config.yaml`, `docker-compose.yml`, `main.py`, `utils.py` y `requirements.txt`.
- El fichero `resultado_tests_nivel3.txt`.
- El documento de verificación (`doc/guia_verificacion_nivel3.md`).
- La documentación del proyecto en `doc/`.

---

*Guía de actualización al Nivel 3 — Proyecto Villa Olivar — Sistemas Multiagente — Universidad de Jaén*
