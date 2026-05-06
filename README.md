# Práctica en Equipo — Nivel 2

## Coordinación de Emergencias en Villa Olivar (SPADE-LLM + ADK)

**Asignatura:** Sistemas Multiagente — Grado en Ingeniería Informática
**Universidad de Jaén — Departamento de Informática**
**Curso:** 2025-2026
**Nivel:** 2 — Agentes LLM con SPADE-LLM y ADK
**Modalidad:** Grupal (los mismos equipos del Nivel 1) · Opcional

[![License: GPL v3](https://img.shields.io/badge/License-GPLv3-blue.svg)](https://www.gnu.org/licenses/gpl-3.0)

---

> ## Infraestructura Docker en rama aparte
>
> El `docker-compose.yml` y la configuración de Prosody (`xmpp/`) **ya
> no viven en esta rama**. Toda la pila local — contenedor Prosody +
> servicio REST de registro + Ollama — se mantiene en la rama
> `infraestructura-registro-rest`, que es la **fuente única de verdad**
> para todas las ramas cliente. Antes se duplicaba en cada rama y
> divergía con el tiempo.
>
> Para levantarla en local crea un *worktree* paralelo apuntando a esa
> rama (una sola vez):
>
> ```bash
> git worktree add ../villa-infra infraestructura-registro-rest
> cd ../villa-infra
> docker build -t ssmmaa/xmpp-registro:0.1 -f registro/Dockerfile registro/
> docker compose up -d
> docker compose exec ollama ollama pull llama3.2:3b
> ```
>
> A partir de aquí los agentes de esta rama conectan a `localhost:5222`
> (XMPP), `localhost:8020` (registro REST) y `localhost:11434` (LLM)
> sin más configuración. Detalles completos en el README de la rama
> `infraestructura-registro-rest`.

---

> ## ⚠ Antes de empezar: verifica los servicios
>
> La **inmensa mayoría** de los problemas que los grupos informan al
> arrancar el Nivel 2 (agentes que se cierran sin error, autenticación
> rechazada con `not-authorized`, herramientas ADK que se cuelgan al
> primer mensaje, respuestas LLM vacías) **no son fallos del código
> (*bugs*)**: son fallos de conexión a los servidores XMPP o LLM.
>
> Antes de programar nada, ejecuta:
>
> ```bash
> python verificar_conexion.py
> ```
>
> El guion (*script*) comprueba en un minuto que el servidor XMPP
> acepta el registro de agentes y la creación de salas MUC, y que el
> servidor LLM (Ollama o Gemini) responde a un mensaje de prueba. Si
> falla, resuelve el problema antes de continuar — la guía completa
> está en
> [`docs/verificacion_servicios.md`](docs/verificacion_servicios.md).
>
> Para **alumnos sin equipo suficiente** para ejecutar Ollama
> localmente (≤ 8 GB de memoria RAM, sin tarjeta gráfica acelerada —
> *GPU*) hay un nuevo **perfil `gemini`** que usa Google AI Studio en
> la nube con cuota gratuita. Configuración en la sección 5 de la
> guía.
>
> ### Si vienes de una versión anterior del proyecto
>
> El contenedor de Prosody se ha actualizado para ofrecer **STARTTLS**
> con un certificado self-signed que se genera al primer arranque.
> Esto sustituye al parche que antes vivía en `utils.py` para que
> slixmpp ≥ 1.12 aceptase SASL sobre TCP plano. Si tu copia local
> arrancaba con la versión anterior:
>
> ```bash
> docker compose down -v        # descarta el volumen antiguo
> docker compose up -d          # regenera el certificado
> ```
>
> Detalles, diagnóstico y *checklist* de verificación en
> [`docs/verificacion_xmpp_tls.md`](docs/verificacion_xmpp_tls.md).

---

## 1. Descripción general

En esta práctica el grupo evoluciona el sistema multiagente de Villa Olivar del Nivel 1 para dotarlo de **razonamiento LLM**. Los cinco agentes (Centralita 112, Bomberos, Sanitario, Policía y Servicios Municipales) mantienen su identidad XMPP, sus comportamientos (*behaviours*) y su comunicación FIPA-ACL, pero ahora delegan la toma de decisiones a un modelo de lenguaje grande (LLM) a través de SPADE-LLM. El principio arquitectónico de la asignatura se aplica de forma literal: **«SPADE como esqueleto, LLM como cerebro»**.

El Nivel 2 integra las dos tecnologías principales trabajadas en los Guiones 5 y 6:

- **Google ADK:** se utiliza como marco integrador (*framework*) para dotar al LLM de herramientas de dominio. Las funciones puras de `logica/` se envuelven como `FunctionTool` de ADK, dando «manos» al cerebro LLM: le permiten ejecutar acciones concretas de dominio (evaluar riesgos, calcular triajes, gestionar perímetros) sin que esas funciones se modifiquen. ADK gestiona la conexión con Ollama a través de LiteLLM y orquesta la invocación de herramientas.
- **SPADE-LLM:** es el elemento integrador que permite que los agentes SPADE del Nivel 1 adquieran capacidades LLM sin perder su infraestructura FIPA. `LLMAgent` hereda de `Agent`, por lo que todo lo que funcionaba en el Nivel 1 (comportamientos, plantillas de filtrado, presencia, salas MUC) sigue funcionando.

La restricción arquitectónica fundamental del Nivel 1 se mantiene y cobra sentido pleno: **los módulos `logica/*.py` no tienen dependencias de SPADE ni de SPADE-LLM**. Son funciones puras de Python que ahora se envuelven como `FunctionTool` de ADK. Quien diseñó bien esta separación en el Nivel 1 ahorra tiempo real en el Nivel 2.

**Importante:** el código de `logica/` que se escribió en el Nivel 1 **no se reescribe**. Se reutiliza tal cual. Lo nuevo es el cerebro LLM que decide cuándo y cómo invocar esa lógica, y las `FunctionTool` de ADK que la exponen como herramientas.

---

## 2. Prerrequisitos

El alumno llega a esta práctica habiendo completado:

- **Nivel 1 completo:** cinco agentes SPADE funcionales con lógica de dominio separada en `logica/`, ontología JSON en `ontologia/esquema_emergencias.json`, sistema de descubrimiento operativo y pruebas automatizadas.
- **Guión 4 (MCP básico):** servidor FastMCP + depuración con MCP Inspector. Los conceptos de MCP se aplican ahora a través de ADK.
- **Guión 5 (ADK):** agente LLM individual + sistema multiagente con transferencias entre agentes (*handoffs*) + integración MCP→ADK.
- **Guión 6 (SPADE-LLM):** agente SPADE-LLM individual + sistema multiagente con coordinador FSMBehaviour.
- **Temas 5, 6 y 7** de clases expositivas completados.

---

## 3. Arquitectura del sistema

### 3.1. Las tres capas de cada agente

Cada agente del Nivel 2 se estructura en tres capas apiladas con responsabilidades claramente separadas:

**Capa de Dominio (inferior):** contiene los módulos `logica/*.py` — funciones puras sin dependencias de SPADE ni del LLM. Son las mismas funciones del Nivel 1: `evaluar_riesgo()`, `clasificar_emergencia()`, `calcular_triaje()`, etc. Esta capa **no se modifica** respecto al Nivel 1.

**Capa LLM (intermedia):** contiene el `LLMProvider` (conexión a Ollama), la indicación de sistema (*system prompt*) de cada agente (en `prompts/{rol}.txt`) y la lógica de invocación de `llm_chat()`. Esta capa **es nueva** en el Nivel 2. Es la que decide cuándo y cómo invocar las funciones de dominio, y la que genera respuestas en lenguaje natural cuando es necesario.

**Capa SPADE (superior):** contiene la identidad XMPP (JID), los comportamientos (*behaviours*), los mensajes FIPA-ACL, la presencia, las salas MUC y el sistema de descubrimiento. Esta capa **se preserva** del Nivel 1, con la única diferencia de que los agentes heredan de `LLMAgent` en lugar de `Agent`.

La inversión que el grupo hace ahora en los prompts y en la lógica de dominio se preserva intacta en el Nivel 3. Solo cambiará la capa de comunicación (SPADE → ADK+A2A).

### 3.2. Integración ADK: las «manos» del LLM

Las funciones de `logica/` se envuelven como `FunctionTool` de ADK, lo que permite al LLM invocarlas autónomamente. Cuando un agente SPADE-LLM recibe un mensaje FIPA-ACL, delega la decisión al LLM a través de `llm_chat()`. El LLM analiza el contexto, lee las descripciones de las herramientas disponibles (las cadenas de documentación —*docstrings*— de las funciones envueltas como `FunctionTool`) y decide autónomamente cuál invocar. El resultado de la herramienta se incorpora a la respuesta del agente.

El flujo completo de un mensaje es:

1. Un agente recibe un mensaje FIPA-ACL (`await self.receive()`) — **capa SPADE**.
2. Extrae el contenido y lo pasa a `llm_chat()` — **capa LLM**.
3. El LLM razona y decide invocar una `FunctionTool` — **capa LLM → ADK**.
4. La `FunctionTool` ejecuta la función de `logica/` — **capa Dominio**.
5. El resultado vuelve al LLM, que genera la respuesta — **capa LLM**.
6. El agente construye un mensaje FIPA-ACL con la respuesta y lo envía — **capa SPADE**.

### 3.3. Convivencia en el servidor XMPP

Todos los grupos comparten el mismo servidor XMPP (`sinbad2.ujaen.es`). Se mantiene la convención de JIDs del Nivel 1: `{rol}_{grupo}@sinbad2.ujaen.es`. Las cinco salas MUC (una por rol: `centralitas@conference.sinbad2.ujaen.es`, `bomberos@conference...`, etc.) permiten la comunicación por difusión cuando sea necesaria.

El agente supervisor del profesor (`profesor_emergencias@sinbad2.ujaen.es`) es un agente SPADE determinista que habla FIPA-ACL estándar. No requiere ningún tratamiento especial por parte de los agentes del grupo: basta con respetar la ontología compartida.

### 3.4. Conexión con el LLM

Los agentes se conectan al proveedor LLM mediante `LLMProvider`. Existen tres perfiles definidos en `config.yaml`:

- **Perfil `local`:** Ollama en Docker (`localhost:11434`) con modelos ligeros (`llama3.2:3b`, `gemma3:4b`). Se usa **siempre** para desarrollo fuera del laboratorio cuando el equipo tenga RAM/CPU suficientes. El fichero `docker-compose.yml` proporcionado levanta el contenedor necesario.
- **Perfil `servidor`:** Ollama en `sinbad2ia.ujaen.es:8050` con modelos de mayor capacidad (`llama3:8b`, `qwen3:32b`). **Solo accesible desde la red del laboratorio.** No es obligatorio que el sistema funcione con este perfil en esta etapa, pero sí es recomendable probarlo en las sesiones presenciales.
- **Perfil `gemini`:** API de Google AI Studio (`gemini-2.5-flash` por defecto) usando una clave de API (*API key*) gratuita. Es la alternativa para alumnos cuyo equipo no puede ejecutar modelos Ollama con fluidez (≤ 8 GB de memoria RAM, sin tarjeta gráfica acelerada — *GPU*) y que están fuera de la red del laboratorio. Requiere registrarse en [aistudio.google.com/apikey](https://aistudio.google.com/apikey) y exportar la clave en `GOOGLE_API_KEY`. Detalles, cuotas y errores típicos en [`docs/verificacion_servicios.md`](docs/verificacion_servicios.md).

La selección del perfil se realiza mediante el campo `perfil_llm_activo` en `config.yaml`. Cuando se usa Ollama con ADK + LiteLLM, los modelos llevan el prefijo `"ollama/"` (por ejemplo, `"ollama/llama3.2:3b"`); para Gemini, ADK lo soporta de forma nativa sin prefijo.

---

## 4. Qué se reutiliza del Nivel 1

| Elemento | Origen | Acción en el Nivel 2 |
|----------|--------|---------------------|
| `logica/*.py` | Nivel 1 | **Se preserva intacto.** Las funciones puras se reutilizan sin modificar. Se envuelven como `FunctionTool` de ADK. |
| `ontologia/esquema_emergencias.json` | Nivel 1 | **Se preserva.** El esquema JSON se reutiliza como referencia. Se complementa con modelos Pydantic. |
| `agentes/*.py` | Nivel 1 | **Se evoluciona.** Se cambia la herencia de `Agent` a `LLMAgent` (o a la clase base del grupo). Se sustituye la lógica condicional `if/elif` por `llm_chat()`. |
| `descubrimiento/` | Nivel 1 | **Se preserva o adapta.** El mecanismo de descubrimiento sigue siendo válido. Se complementa con salas MUC si no se usaban. |
| `config.yaml` | Nivel 1 | **Se extiende.** Se añade la sección de perfiles LLM. Se preservan los perfiles XMPP. |
| `main.py` | Nivel 1 | **Se adapta.** Se añade la inyección de la configuración LLM a los agentes. Se mantiene el `random.shuffle()` y la importación dinámica. |
| `utils.py` | feature/utils-factoria-agentes | **Se preserva.** Las funciones factoría siguen siendo válidas. |
| `tests/` | Nivel 1 | **Se amplía.** Se añaden pruebas para las herramientas ADK, la integración LLM y la comunicación con el supervisor. |
| `ejemplos_nivel2/` | Nivel 1 (referencia) | **Se elimina.** Ya no es un ejemplo: el código real está en `herramientas/` y en los agentes. |

---

## 5. Estructura de ficheros del proyecto

```
villa-olivar/
│
├── README.md ······························ Este fichero
├── config.yaml ···························· Perfiles XMPP + perfiles LLM (extendido)
├── main.py ································ Lanzador adaptado con inyección de config LLM
├── utils.py ······························· Funciones factoría (preservado)
├── requirements.txt ······················· Dependencias del Nivel 2
│
├── ontologia/
│   ├── esquema_emergencias.json ··········· Esquema JSON (preservado del Nivel 1)
│   └── modelos_compartidos.py ············· Modelos Pydantic compartidos (profesor, solo lectura)
│
├── logica/ ································ Módulos PUROS (preservados del Nivel 1, sin cambios)
│   ├── __init__.py
│   ├── logica_centralita.py
│   ├── logica_bomberos.py
│   ├── logica_sanitario.py
│   ├── logica_policia.py
│   └── logica_municipal.py
│
├── agentes/ ······························· Agentes SPADE-LLM (evolucionados desde Nivel 1)
│   ├── __init__.py
│   ├── base_agente_llm.py ················· Clase base AgenteVillaOlivarLLM (nuevo)
│   ├── agente_centralita.py ··············· Hereda de AgenteVillaOlivarLLM
│   ├── agente_bomberos.py
│   ├── agente_sanitario.py
│   ├── agente_policia.py
│   └── agente_municipal.py
│
├── prompts/ ······························· Prompts de sistema para cada agente (nuevo)
│   ├── centralita.txt
│   ├── bomberos.txt
│   ├── sanitario.txt
│   ├── policia.txt
│   └── municipal.txt
│
├── herramientas/ ·························· FunctionTool de ADK (nuevo)
│   ├── __init__.py
│   ├── herramientas_centralita.py ········· Envuelve logica_centralita como FunctionTool
│   ├── herramientas_bomberos.py ··········· Envuelve logica_bomberos como FunctionTool
│   ├── herramientas_sanitario.py
│   ├── herramientas_policia.py
│   └── herramientas_municipal.py
│
├── descubrimiento/ ························ Sistema de descubrimiento (preservado/adaptado)
│   ├── __init__.py
│   └── (df.py | presencia.py | muc.py)
│
├── tests/ ································· Pruebas automatizadas (ampliadas)
│   ├── __init__.py
│   ├── test_ontologia.py ·················· Validación del esquema JSON + modelos Pydantic
│   ├── test_logica_centralita.py ·········· Pruebas de lógica pura (preservadas del Nivel 1)
│   ├── test_logica_bomberos.py
│   ├── test_logica_sanitario.py
│   ├── test_logica_policia.py
│   ├── test_logica_municipal.py
│   ├── test_herramientas_adk.py ··········· Pruebas de herramientas ADK (nuevo)
│   ├── test_integracion_llm.py ············ Pruebas de integración LLM (nuevo)
│   ├── test_descubrimiento.py
│   └── test_integracion.py ················ Pruebas del sistema completo (ampliado)
│
└── ejemplos/
    └── traza_ejecucion_nivel2.txt ········· Salida de consola esperada (orientativa)
```

**Anotaciones sobre el origen de cada directorio:**

- `logica/` → Preservado íntegramente del Nivel 1. No debe contener `import spade`, `import spade_llm` ni `import ollama`.
- `agentes/` → Evolucionado. Los ficheros del Nivel 1 se modifican para heredar de la clase base y usar `llm_chat()`.
- `prompts/` → Nuevo en el Nivel 2. Un fichero de texto plano por cada rol con el prompt de sistema.
- `herramientas/` → Nuevo en el Nivel 2. Un módulo por cada agente que envuelve las funciones de `logica/` como `FunctionTool` de ADK.
- `ontologia/modelos_compartidos.py` → Proporcionado por el profesor (solo lectura). Contiene los modelos Pydantic `DatosEmergencia`, `RespuestaAgente`, `InformeResolucion`, `ConsultaEstado` y `EstadoAgente`.
- La configuración del servidor XMPP local y el `docker-compose.yml` viven en la rama `infraestructura-registro-rest` (ver caja informativa al inicio de este README).

---

## 6. Elementos nuevos que debe implementar el grupo

### 6.1. Fichero `config.yaml` extendido

El fichero `config.yaml` ya incluye la sección de perfiles LLM. Los perfiles XMPP se mantienen intactos del Nivel 1. El grupo debe:

1. Descomentar y personalizar la sección de agentes (igual que en el Nivel 1).
2. Verificar que el perfil `local` apunta al Ollama en Docker (`localhost:11434`).

El lanzador `main.py` debe leer el perfil LLM activo e inyectarlo a cada agente como parámetro `config_llm` del constructor.

### 6.2. Contenedores Docker para desarrollo local (Prosody + Ollama)

El servidor XMPP de la asignatura (`sinbad2.ujaen.es`) es **accesible desde cualquier punto en Internet**, por lo que se puede usar tanto en el laboratorio como desde casa. No obstante, el proyecto incluye un **respaldo local** en forma de contenedor Docker (Prosody) para situaciones sin conectividad o para pruebas aisladas. El servidor LLM (`sinbad2ia.ujaen.es`) **solo es accesible desde la red del laboratorio**; para trabajar fuera del laboratorio es obligatorio usar el contenedor Docker de Ollama. El fichero `docker-compose.yml` incluido en el repositorio levanta **dos servicios**:

- **Prosody** (servidor XMPP) — escucha en `localhost:5222`. Incluye registro automático de cuentas y soporte MUC con dominio de conferencia `conference.localhost`. Los agentes SPADE pueden crear cuentas y salas de descubrimiento al conectarse por primera vez, sin necesidad de ejecutar `spade run`.
- **Ollama** (servidor LLM) — escucha en `localhost:11434`. Permite ejecutar modelos de lenguaje localmente.

La configuración del servidor Prosody está en `xmpp/prosody.cfg.lua` y se monta automáticamente en el contenedor.

**Requisitos previos:**

Necesitas tener **Docker** instalado y en ejecución:

- **Windows / macOS:** [Docker Desktop](https://www.docker.com/products/docker-desktop/) (en Windows requiere WSL2).
  - **Memoria mínima:** Docker Desktop ejecuta los contenedores dentro de una máquina virtual con memoria limitada. Para ejecutar `llama3.2:3b` (~5 GB en RAM) hay que asignar al menos **8 GB** a la VM: **Docker Desktop → Settings → Resources → Memory**.
- **Linux:** [Docker Engine](https://docs.docker.com/engine/install/) con el plugin Compose.

```bash
docker --version
docker compose version
```

**Puesta en marcha de los contenedores:**

```bash
# 1. Arrancar ambos contenedores (desde la raíz del proyecto)
docker compose up -d

# Salida esperada:
# [+] Running 3/3
#  ✔ Network villaolivar_default         Created    0.1s
#  ✔ Container prosody-ssmmaa             Started    0.5s
#  ✔ Container ollama-ssmmaa              Started    0.8s

# 2. Comprobar que Ollama responde
curl http://localhost:11434
# Salida esperada: Ollama is running

# 3. Comprobar que Prosody responde
nc -zv localhost 5222
# Salida esperada: Connection to localhost port 5222 [tcp/*] succeeded!
```

**Descarga de modelos:**

Elige el modelo según tu hardware:

| Modelo | Descarga | RAM necesaria | Equipo mínimo |
|---|---|---|---|
| `llama3.2:3b` | ~2.0 GB | ~5 GB | 8 GB RAM, 4 cores |
| `gemma3:4b` | ~3.3 GB | ~6 GB | 8 GB RAM, 4 cores |
| `llama3:8b` | ~4.7 GB | ~10 GB | 16 GB RAM, 8 cores |

```bash
# Opción recomendada (portátiles con 8 GB RAM)
docker compose exec ollama ollama pull llama3.2:3b

# Opción avanzada (16+ GB RAM, mismo modelo del servidor de la asignatura)
docker compose exec ollama ollama pull llama3:8b

# Verificar modelos instalados
docker compose exec ollama ollama list
```

**Prueba rápida:**

```bash
docker compose exec ollama ollama run llama3.2:3b "Di hola en español en una sola frase"
```

Si obtienes una respuesta coherente en español, la instalación es correcta. Los modelos se descargan una sola vez y se conservan entre reinicios del contenedor (se almacenan en el volumen Docker `ssmmaa-ollama-data`).

**GPU NVIDIA (opcional):**

Si tienes una tarjeta NVIDIA con al menos 4 GB de VRAM (solo Linux y Windows con WSL2):

1. Instala el [NVIDIA Container Toolkit](https://docs.nvidia.com/datacenter/cloud-native/container-toolkit/install-guide.html).
2. Descomenta la sección `deploy` en `docker-compose.yml`.
3. Reinicia el contenedor: `docker compose down && docker compose up -d`.
4. Verifica que Docker detecta la GPU:
   ```bash
   docker run --rm --gpus all nvidia/cuda:12.0.0-base-ubuntu22.04 nvidia-smi
   ```

> **macOS con Apple Silicon (M1/M2/M3/M4):** estas GPU no usan CUDA. Considera instalar [Ollama nativo](https://ollama.com/download/mac) para aprovechar Metal en lugar de la versión Docker.

**Comandos habituales:**

| Acción | Comando |
|---|---|
| Arrancar todo | `docker compose up -d` |
| Parar todo (conserva datos) | `docker compose down` |
| Ver logs de ambos servicios | `docker compose logs -f` |
| Ver logs solo de Prosody | `docker compose logs -f prosody` |
| Ver logs solo de Ollama | `docker compose logs -f ollama` |
| Listar modelos instalados | `docker compose exec ollama ollama list` |
| Descargar nuevo modelo | `docker compose exec ollama ollama pull <modelo>` |
| Eliminar un modelo | `docker compose exec ollama ollama rm <modelo>` |
| Parar y borrar todo | `docker compose down -v` |

> **Consejo:** para los contenedores cuando no estés practicando (`docker compose down`). Esto libera RAM y CPU. Tanto los modelos descargados como las cuentas XMPP registradas se conservan entre reinicios siempre que no uses la opción `-v`.

**Verificación de la conexión con SPADE-LLM:**

```python
# Verificar que LLMProvider puede conectar con el Ollama local
import asyncio
from spade_llm import LLMProvider, ContextManager
from spade_llm.context._types import UserMessage

async def verificar():
    proveedor = LLMProvider.create_ollama(model="llama3.2:3b")
    contexto = ContextManager(system_prompt="Responde en espanol, brevemente.")
    mensaje = UserMessage(role="user", content="Hola, responde con una frase corta.")
    contexto.add_message_dict(mensaje, conversation_id="verificacion")
    contexto.set_current_conversation("verificacion")
    respuesta = await proveedor.get_response(contexto)
    print(respuesta)

asyncio.run(verificar())
```

**Nota:** `create_ollama()` usa por defecto `base_url="http://localhost:11434/v1"` y añade el prefijo `ollama/` al nombre del modelo internamente. Por eso en `config.yaml` el campo `url_base` **no** lleva el sufijo `/v1` (se usa para otros fines) y el campo `modelo` **no** lleva el prefijo `ollama/`.

**Capas de compatibilidad (`utils.py`):**

El módulo `utils.py` aplica dos adaptaciones automáticas al importarse. Ambas se desactivan solas si las versiones futuras de las bibliotecas las hacen innecesarias:

1. **SASL sin TLS (XMPP):** Prosody en Docker no ofrece STARTTLS. Slixmpp rechaza los mecanismos SASL (PLAIN y SCRAM-SHA-1) sobre conexiones sin cifrar por defecto. `utils.py` habilita ambos mecanismos en el cliente XMPP de SPADE para que los agentes puedan autenticarse con Prosody en desarrollo local. Si Prosody se configura con TLS, el parche es inocuo.

2. **Método `llm_chat()` (LLM):** la versión actual de SPADE-LLM no expone `llm_chat()` en `LLMAgent`. `utils.py` lo inyecta automáticamente, encapsulando la API real (`ContextManager` + `LLMProvider.get_llm_response()`) con el ciclo completo de tool calling. Si una versión futura de SPADE-LLM lo añade de forma nativa, la inyección se desactiva automáticamente (comprobación `hasattr`).

> **Patrón idéntico al del Guión 7:** `configuracion.py` del Guión 7 aplica las mismas dos adaptaciones.

**Resolución de problemas:**

| Problema | Solución |
|---|---|
| `docker: command not found` | Docker no está instalado o no está en el PATH. |
| `Cannot connect to the Docker daemon` | Docker Desktop no está en ejecución (Windows/macOS). |
| `Connection refused` en `localhost:11434` | El contenedor de Ollama no está arrancado. Ejecuta `docker compose up -d`. |
| `Connection refused` en `localhost:5222` | El contenedor de Prosody no está arrancado. Ejecuta `docker compose up -d`. |
| `not-authorized` al conectar un agente | Verifica que `allow_registration = true` en `xmpp/prosody.cfg.lua` y que `registro_automatico: true` en `config.yaml`. |
| La descarga del modelo se interrumpe | Vuelve a ejecutar `ollama pull`; continuará donde se quedó. |
| Respuestas muy lentas (>60 s) | Tu equipo no tiene suficiente RAM libre. Cierra aplicaciones o usa un modelo más pequeño. |
| `container name is already in use` | Para los contenedores: `docker compose down` y vuelve a arrancar. |
| El agente no encuentra la sala MUC | Verifica que el componente MUC está activo: las salas se crean en `conference.localhost` (perfil local) o `conference.sinbad2.ujaen.es` (perfil servidor). |

### 6.3. Clase base `agentes/base_agente_llm.py`

Todos los agentes heredan de una clase base que factoriza la configuración común:

- Lectura del perfil LLM desde `config.yaml`.
- Carga de la indicación de sistema (*system prompt*) desde `prompts/{rol}.txt`.
- Configuración del `LLMProvider` con `LLMProvider.create_ollama(model=...)`.
- Registro en la sala MUC correspondiente al rol.
- Comportamiento (*behaviour*) de respuesta a `ConsultaEstado` del supervisor.

Esta clase base hereda de `LLMAgent` (que a su vez hereda de `Agent` de SPADE), por lo que toda la infraestructura del Nivel 1 se preserva automáticamente.

En el Nivel 1 cada agente heredaba directamente de `Agent`. Ahora todos heredan de `AgenteVillaOlivarLLM`, que a su vez hereda de `LLMAgent`. Es una cadena de herencia natural que añade capacidades sin romper nada.

### 6.4. Herramientas ADK con `FunctionTool` (`herramientas/`)

Cada grupo debe implementar al menos **un módulo de herramientas por agente** que envuelva las funciones de `logica/` como `FunctionTool` de ADK. Esto es lo que da «manos» al LLM: le permite ejecutar acciones concretas de dominio sin que las funciones puras se modifiquen.

Ejemplo de estructura de un módulo de herramientas:

```python
"""
Herramientas ADK — Bomberos Villa Olivar (Nivel 2).

Envuelve las funciones de logica/logica_bomberos.py como FunctionTool
de ADK. El LLM del agente Bomberos (vía SPADE-LLM) invocará estas
herramientas cuando razone que son necesarias para resolver un incidente.

Analogía SPADE: cada FunctionTool equivale a un OneShotBehaviour.
La diferencia: en SPADE el programador decide qué comportamiento ejecutar;
con ADK, el LLM lee la cadena de documentación (docstring) y decide autónomamente.
"""
from google.adk.tools import FunctionTool

from logica.logica_bomberos import evaluar_riesgo, planificar_intervencion

# La función pura del Nivel 1 se envuelve como herramienta ADK
# sin cambiar ni una línea de su código interno
herramienta_riesgo = FunctionTool(evaluar_riesgo)
herramienta_intervencion = FunctionTool(planificar_intervencion)

# Lista de herramientas que el agente Bomberos registrará en su setup()
herramientas_bomberos = [herramienta_riesgo, herramienta_intervencion]
```

La clave pedagógica es que la cadena de documentación (*docstring*) de cada función envuelta es información operativa para el LLM, no solo documentación para el programador. ADK utiliza la cadena de documentación y las anotaciones de tipo (*type hints*) de la función para generar la descripción de la herramienta que el LLM lee al decidir cuál invocar. Una buena cadena de documentación produce selecciones de herramienta coherentes; una cadena de documentación pobre genera fallos en la invocación.

Cada agente SPADE-LLM registra sus herramientas durante el `setup()`, pasándolas al `LLMProvider` o al `LlmAgent` de ADK según la estrategia de integración elegida por el grupo.

**Importante — Adaptación `FunctionTool` → `LLMTool`:** El constructor de `LLMAgent` acepta herramientas de tipo `LLMTool` (de `spade_llm.tools.llm_tool`), no directamente `FunctionTool` de ADK. El grupo debe implementar un adaptador que extraiga el nombre, la descripción y el esquema de parámetros de la `FunctionTool` y construya un `LLMTool` equivalente. Se recomienda incluir esta función en la clase base `AgenteVillaOlivarLLM`.

### 6.4.1. Invocación del LLM desde un *behaviour*

En los comportamientos (*behaviours*) de los agentes, el LLM se invoca mediante `llm_chat()`. Este método recibe una consulta en texto libre y devuelve la respuesta del LLM como cadena de texto. Si el agente tiene herramientas registradas, el LLM las invocará automáticamente según considere necesario:

```python
# Dentro de un CyclicBehaviour del agente Bomberos
async def run(self) -> None:
    mensaje = await self.receive(timeout=30)
    if mensaje is not None:
        # El LLM procesa la consulta y puede invocar herramientas
        respuesta_llm = await self.agent.llm_chat(mensaje.body)

        # Construir respuesta FIPA-ACL con el resultado del LLM
        respuesta = Message(to=str(mensaje.sender))
        respuesta.set_metadata("performative", "inform")
        respuesta.body = respuesta_llm
        await self.send(respuesta)
```

Este es el punto donde el Nivel 1 y el Nivel 2 divergen: en el Nivel 1 el comportamiento decidía qué hacer con `if/elif/else`; en el Nivel 2 se delega la decisión al LLM con `llm_chat()`.

### 6.5. Prompts de sistema (`prompts/`)

Cada agente tiene un fichero de prompt separado que define su personalidad, competencias y formato de salida esperado. El prompt es la pieza más sensible de cada agente: un buen prompt produce clasificaciones coherentes; un prompt pobre genera respuestas que no se pueden analizar sintácticamente (*parse*).

Cada prompt debe cubrir al menos estos cinco elementos:

| Elemento | Descripción | Ejemplo (Centralita) |
|----------|-------------|---------------------|
| **Rol** | Qué es y qué hace este agente | «Eres la Centralita 112 del sistema de emergencias de Villa Olivar» |
| **Competencias** | Qué sabe hacer | «Clasificas emergencias, asignas prioridades, despachas a especialistas» |
| **Formato de salida** | Estructura JSON que debe devolver | «Responde siempre con un JSON conforme al modelo InformeResolucion» |
| **Coordinación** | Con qué agentes se comunica y para qué | «Despachas a Bomberos para derrames e incendios, a Sanitario para heridos...» |
| **Ejemplo** | Una interacción completa entrada/salida | Un incidente de ejemplo con la respuesta JSON esperada |

El prompt debe forzar la salida JSON conforme al modelo Pydantic correspondiente para garantizar el análisis sintáctico (*parsing*) posterior. El fichero `prompts/centralita.txt` será típicamente el más extenso (15-20 líneas) porque la Centralita es el coordinador del sistema.

### 6.6. Ontología compartida Pydantic (`ontologia/modelos_compartidos.py`)

El profesor distribuye este fichero como **solo lectura**. Contiene cinco modelos Pydantic que constituyen el contrato de interfaz entre los agentes y el supervisor del profesor:

- `DatosEmergencia` — Lo envía el supervisor al inyectar un incidente. La Centralita lo recibe y procesa.
- `RespuestaAgente` — Lo envían los especialistas para informar de su estado y acciones.
- `InformeResolucion` — Lo envía la Centralita al supervisor cuando el incidente se ha resuelto.
- `ConsultaEstado` — Lo envía el supervisor para preguntar el estado de cualquier agente.
- `EstadoAgente` — Lo devuelve cualquier agente al recibir una `ConsultaEstado`.

Estos modelos no se deben modificar. El grupo puede extenderlos por herencia para añadir campos internos, pero los campos base son obligatorios. El esquema JSON del Nivel 1 (`esquema_emergencias.json`) se mantiene como referencia complementaria.

### 6.7. Migración de los agentes: antes y después

La migración de un agente del Nivel 1 al Nivel 2 afecta a exactamente tres elementos de cada fichero:

**Lo que cambia:**

1. La herencia de la clase: `Agent` → `AgenteVillaOlivarLLM` (que hereda de `LLMAgent`).
2. El constructor: se añaden los parámetros `config_llm` y la carga del prompt.
3. La línea de procesamiento en el comportamiento (*behaviour*): el bloque `if/elif/else` determinista se sustituye por `await self.agent.llm_chat(mensaje)`.

**Lo que NO cambia:**

- Los comportamientos (*behaviours*) (`CyclicBehaviour`, `OneShotBehaviour`, `FSMBehaviour`) se mantienen idénticos.
- Las plantillas de filtrado (*templates*) FIPA-ACL siguen siendo las mismas.
- Los mensajes FIPA (`Message`, `performative`, `ontology`, `conversation-id`) no cambian.
- Las funciones de `logica/` se invocan igual (ahora a través del LLM en lugar de `if/elif`).
- El sistema de descubrimiento funciona exactamente igual.
- La presencia XMPP y las salas MUC no se ven afectadas.

---

## 7. Interacción con el agente supervisor del profesor

El agente supervisor (`profesor_emergencias@sinbad2.ujaen.es`) es un agente SPADE determinista que ejecuta dos protocolos:

**Protocolo de inyección de incidentes:** el supervisor envía un mensaje FIPA-ACL con performativa `request` y contenido JSON conforme al modelo `DatosEmergencia` a la Centralita del grupo. La Centralita debe responder con `agree`, procesar el incidente (coordinando con los especialistas del grupo) y devolver un mensaje con performativa `inform` y contenido conforme a `InformeResolucion`.

**Protocolo de consulta de estado:** el supervisor envía un mensaje con performativa `query-ref` y contenido conforme a `ConsultaEstado` a cualquier agente del grupo. El agente debe responder con un mensaje `inform` con contenido conforme a `EstadoAgente`.

Los agentes del grupo no necesitan nada especial para comunicarse con el supervisor: solo respetar la ontología compartida y las performativas FIPA-ACL estándar. El comportamiento de respuesta a `ConsultaEstado` se implementa en la clase base `AgenteVillaOlivarLLM` para que todos los agentes lo tengan automáticamente.

---

## 8. Flujo de trabajo en equipo con Git

### 8.1. Creación de la rama de desarrollo

La rama `desarrollo-nivel2` parte de la base proporcionada por el profesor. Cada miembro del equipo crea su rama personal a partir de `desarrollo-nivel2`, siguiendo el mismo convenio del Nivel 1:

```
main
│
├── desarrollo-nivel1 ·················· (cerrada, entregada)
│
├── desarrollo-nivel2 ·················· Rama de integración para el Nivel 2
│   ├── nombre-apellido1
│   ├── nombre-apellido2
│   ├── nombre-apellido3
│   └── nombre-apellido4
│
└── desarrollo-nivel3 ·················· (se creará en el Nivel 3)
```

Para crear las ramas personales:

```bash
git checkout desarrollo-nivel2
git checkout -b nombre-apellido
git push -u origin nombre-apellido
```

### 8.2. Flujo de trabajo diario

El ciclo de trabajo es idéntico al del Nivel 1:

1. **Actualizar** la rama personal con los últimos cambios integrados:
   ```bash
   git checkout nombre-apellido
   git pull origin desarrollo-nivel2
   ```

2. **Desarrollar** en la rama personal con confirmaciones (*commits*) descriptivas en español:
   ```bash
   git add herramientas/herramientas_bomberos.py
   git commit -m "Implementar herramientas ADK para Bomberos con FunctionTool"
   ```

3. **Integrar** en la rama de nivel cuando la funcionalidad esté completa y las pruebas pasen (mediante fusión, *merge*):
   ```bash
   git checkout desarrollo-nivel2
   git pull origin desarrollo-nivel2
   git merge nombre-apellido
   git push origin desarrollo-nivel2
   ```

### 8.3. Reglas del equipo

Las mismas reglas del Nivel 1 se aplican: cada miembro hace confirmaciones (*commits*) únicamente en su rama personal; la integración en `desarrollo-nivel2` se hace mediante fusión (*merge*). No se debe fusionar `desarrollo-nivel2` en `main` hasta que la entrega esté completa y etiquetada.

---

## 9. Hitos de evaluación y pruebas automatizadas

La nota depende de la profundidad funcional alcanzada. Cada hito incluye los requisitos funcionales y las pruebas automatizadas que el grupo debe implementar. La nota final corresponde al hito más alto completado íntegramente.

---

### Hito 1 — Infraestructura SPADE-LLM y primer agente migrado (nota: 5)

**Requisitos funcionales:**

- La rama `desarrollo-nivel2` existe en el repositorio y contiene la extensión del `config.yaml` con los perfiles LLM.
- El contenedor Docker de Ollama arranca correctamente y el modelo `llama3.2:3b` está disponible.
- La clase base `AgenteVillaOlivarLLM` está implementada en `agentes/base_agente_llm.py` con lectura de configuración LLM, carga de prompt desde fichero y configuración de `LLMProvider`.
- Al menos **un agente** (se recomienda la Centralita) está migrado a SPADE-LLM: hereda de la clase base, tiene su prompt en `prompts/`, y utiliza `llm_chat()` para procesar mensajes.
- El agente migrado es capaz de recibir un mensaje FIPA-ACL con una descripción de emergencia en lenguaje natural y devolver una clasificación generada por el LLM.
- Al menos **un módulo de herramientas** está implementado en `herramientas/` con al menos dos `FunctionTool` que envuelvan funciones de `logica/`.
- El fichero `ontologia/modelos_compartidos.py` está colocado en su ruta y es importable.

**Pruebas:**

| Prueba | Fichero | Descripción |
|--------|---------|-------------|
| `test_config_llm_existe` | `test_integracion_llm.py` | El `config.yaml` contiene la sección `perfiles_llm` con al menos el perfil `local`. |
| `test_clase_base_hereda_llmagent` | `test_integracion_llm.py` | `AgenteVillaOlivarLLM` es subclase de `LLMAgent`. |
| `test_prompt_centralita_existe` | `test_integracion_llm.py` | El fichero `prompts/centralita.txt` existe y no está vacío. |
| `test_modelos_pydantic_importables` | `test_ontologia.py` | `from ontologia.modelos_compartidos import DatosEmergencia` no lanza excepción. |
| `test_functiontool_tiene_herramientas` | `test_herramientas_adk.py` | El módulo de herramientas expone al menos dos `FunctionTool` invocables. |
| `test_logica_sin_dependencias_spade_ni_llm` | `test_logica_*.py` | Los módulos `logica/` no contienen `import spade`, `import spade_llm` ni `import ollama`. |

---

### Hito 2 — Herramientas ADK completas y tres agentes migrados (nota: 6)

**Requisitos funcionales (acumulativo):**

- Al menos **tres agentes** están migrados a SPADE-LLM con sus respectivos prompts.
- Al menos **tres módulos de herramientas** están implementados en `herramientas/`, cada uno envolviendo las funciones del módulo `logica/` correspondiente como `FunctionTool`.
- Los agentes SPADE-LLM tienen sus `FunctionTool` registradas y el LLM es capaz de invocarlas para resolver consultas.
- La comunicación FIPA-ACL entre los agentes migrados sigue funcionando (el cambio a LLM es transparente para los agentes que envían mensajes).

**Pruebas (adicionales a las del Hito 1):**

| Prueba | Fichero | Descripción |
|--------|---------|-------------|
| `test_tres_modulos_herramientas_operativos` | `test_herramientas_adk.py` | Al menos tres módulos de `herramientas/` exportan `FunctionTool` válidas. |
| `test_functiontool_devuelve_resultado` | `test_herramientas_adk.py` | La invocación de una `FunctionTool` devuelve un resultado conforme al esquema esperado. |
| `test_tres_agentes_arrancan_con_llm` | `test_integracion_llm.py` | Tres agentes se inician como SPADE-LLM y su `LLMProvider` está configurado. |
| `test_agente_usa_llm_para_clasificar` | `test_integracion_llm.py` | La Centralita recibe una descripción en texto libre y devuelve una clasificación (no un error de análisis sintáctico). |

---

### Hito 3 — Los cinco agentes migrados con coordinación LLM (nota: 7)

**Requisitos funcionales (acumulativo):**

- **Los cinco agentes** están migrados a SPADE-LLM con sus prompts y herramientas ADK.
- Los cinco módulos de `herramientas/` están operativos con al menos dos `FunctionTool` cada uno.
- La Centralita es capaz de recibir un `DatosEmergencia` del supervisor, clasificar el incidente con el LLM, despachar a los especialistas y agregar sus respuestas.
- Los especialistas procesan las alertas utilizando el LLM para razonar y las `FunctionTool` para ejecutar acciones de dominio.
- Se ejecuta un escenario completo de principio a fin, análogo al del Nivel 1 pero con razonamiento LLM.

**Pruebas (adicionales):**

| Prueba | Fichero | Descripción |
|--------|---------|-------------|
| `test_cinco_prompts_existen` | `test_integracion_llm.py` | Los cinco ficheros `prompts/{rol}.txt` existen y no están vacíos. |
| `test_cinco_modulos_herramientas` | `test_herramientas_adk.py` | Los cinco módulos de `herramientas/` exportan `FunctionTool` invocables. |
| `test_centralita_clasifica_con_llm` | `test_integracion.py` | La Centralita recibe un `DatosEmergencia`, invoca al LLM y devuelve una clasificación válida. |
| `test_especialista_razona_con_llm` | `test_integracion.py` | Un especialista recibe una alerta y genera un informe de actuación usando el LLM. |
| `test_escenario_completo_con_llm` | `test_integracion.py` | Se ejecuta un incidente completo con los cinco agentes y se verifica que la Centralita cierra la emergencia. |

---

### Hito 4 — Respuesta al supervisor y calidad de prompts (nota: 8)

**Requisitos funcionales (acumulativo):**

- La Centralita responde correctamente al **protocolo de inyección** del supervisor: recibe `DatosEmergencia`, responde `agree`, coordina con los especialistas y devuelve `InformeResolucion`.
- Todos los agentes responden al **protocolo de consulta de estado**: reciben `ConsultaEstado` y devuelven `EstadoAgente`.
- Los prompts están afinados para que el LLM genere salidas JSON parseables con los modelos Pydantic compartidos.
- El sistema tolera la latencia del LLM: los comportamientos no se bloquean esperando respuesta (uso correcto de `async/await`).

**Pruebas (adicionales):**

| Prueba | Fichero | Descripción |
|--------|---------|-------------|
| `test_centralita_protocolo_supervisor` | `test_integracion.py` | Simulación del protocolo: envío de `DatosEmergencia` → recepción de `agree` → recepción de `InformeResolucion`. |
| `test_consulta_estado_todos_agentes` | `test_integracion.py` | Envío de `ConsultaEstado` a cada agente y verificación de que responde con `EstadoAgente` válido. |
| `test_respuesta_llm_parseable_pydantic` | `test_integracion_llm.py` | La respuesta del LLM de la Centralita se puede parsear con `InformeResolucion.model_validate_json()`. |
| `test_behaviours_no_bloqueantes` | `test_integracion_llm.py` | Un agente puede recibir y procesar un segundo mensaje mientras el LLM responde al primero. |

---

### Hito 5 — Escenarios alternativos y calidad de prompts (nota: 9)

**Requisitos funcionales (acumulativo):**

- El sistema incluye al menos un **escenario alternativo** al derrame químico (por ejemplo, incendio forestal, accidente de tráfico múltiple, inundación) que el LLM clasifica y coordina correctamente.
- Los prompts incluyen ejemplos de aprendizaje con pocos ejemplos (*few-shot*) que mejoran la calidad de las respuestas del LLM.
- Las `FunctionTool` de ADK cubren todos los casos de uso del dominio: cada especialista tiene herramientas para los distintos tipos de emergencia que puede recibir.

**Pruebas (adicionales):**

| Prueba | Fichero | Descripción |
|--------|---------|-------------|
| `test_escenario_alternativo` | `test_integracion.py` | Se ejecuta un incidente de tipo distinto al derrame químico y se verifica que se resuelve. |
| `test_prompts_con_ejemplos` | `test_integracion_llm.py` | Los prompts contienen al menos un ejemplo de interacción de entrada/salida. |
| `test_herramientas_cubren_tipos_emergencia` | `test_herramientas_adk.py` | Las herramientas de cada especialista cubren al menos dos tipos de emergencia distintos. |

---

### Hito 6 — Excelencia: sistema robusto con pruebas exhaustivas (nota: 10)

**Requisitos funcionales (acumulativo):**

- El sistema funciona correctamente tanto con el **perfil LLM local** (Docker) como con el **perfil servidor** (Ollama en `sinbad2ia.ujaen.es`).
- Las pruebas cubren los caminos correctos y los casos límite: respuesta vacía del LLM, tiempo de espera (*timeout*) de Ollama, agente no disponible, JSON no analizable (*parseable*) en la respuesta del LLM.
- El código cumple todas las reglas de la asignatura: anotaciones de tipo (*type hints*), cadenas de documentación (*docstrings*) estilo Google, configuración desde `config.yaml`, variable de control en lugar de `break`, punto de retorno único.
- Documentación de los prompts: cada fichero `prompts/{rol}.txt` incluye un comentario inicial explicando la estrategia de prompting elegida.

**Pruebas (adicionales):**

| Prueba | Fichero | Descripción |
|--------|---------|-------------|
| `test_tolerancia_llm_timeout` | `test_integracion_llm.py` | Si el LLM no responde en un tiempo razonable, el agente registra un aviso y no se bloquea indefinidamente. |
| `test_tolerancia_json_invalido` | `test_integracion_llm.py` | Si la respuesta del LLM no es JSON analizable, el agente gestiona el error con registro (*logging*) sin detenerse. |
| `test_typing_hints_agentes` | `test_integracion_llm.py` | Las funciones públicas de los agentes y de la clase base incluyen anotaciones de tipo (*type hints*). |
| `test_docstrings_agentes` | `test_integracion_llm.py` | Las clases y funciones públicas incluyen cadena de documentación (*docstring*) no vacía. |
| `test_config_sin_hardcodear` | `test_integracion_llm.py` | Los ficheros de `agentes/` y `herramientas/` no contienen URLs ni puertos escritos directamente en el código (*hardcoded*). |

---

## 10. Tabla resumen de hitos

| Hito | Nota | Agentes SPADE-LLM | Herramientas ADK | Supervisor | Pruebas nuevas |
|------|------|-------------------|------------------|------------|----------------|
| 1    | 5    | 1 migrado          | 1 módulo         | No         | 6              |
| 2    | 6    | 3 migrados         | 3 módulos        | No         | +4             |
| 3    | 7    | 5 migrados         | 5 módulos        | No         | +5             |
| 4    | 8    | 5 + supervisor     | 5 módulos        | Sí         | +4             |
| 5    | 9    | 5 completos        | 5 + multi-escenario | Sí      | +3             |
| 6    | 10   | 5 completos        | 5 robustos       | Sí         | +5             |

---

## 11. Configuración del entorno

### 11.1. Instalación de dependencias

```bash
# Crear entorno virtual específico para el Nivel 2
python -m venv venv-nivel2
source venv-nivel2/bin/activate        # Linux/macOS
# venv-nivel2\Scripts\activate         # Windows

# Instalar dependencias
pip install -r requirements.txt

# Verificar instalaciones
python -c "from spade_llm import LLMAgent, LLMProvider; print('SPADE-LLM OK')"
python -c "from google.adk.tools import FunctionTool; print('ADK OK')"
python -c "from ontologia.modelos_compartidos import DatosEmergencia; print('Ontología OK')"
```

### 11.2. Puesta en marcha de los contenedores Docker

La sección 6.2 contiene la guía completa de instalación, descarga de modelos, configuración de GPU NVIDIA y resolución de problemas. Aquí se resume el arranque rápido:

```bash
# Arrancar ambos contenedores (Prosody + Ollama)
docker compose up -d

# Verificar que Prosody (XMPP) responde
nc -zv localhost 5222

# Descargar el modelo recomendado para desarrollo
docker compose exec ollama ollama pull llama3.2:3b

# Verificar que Ollama (LLM) responde correctamente
curl http://localhost:11434/api/tags
```

> **Nota:** el servidor XMPP de la asignatura (`sinbad2.ujaen.es`) es accesible desde cualquier punto en Internet, pero el proyecto incluye un respaldo local (Prosody en Docker) para situaciones sin conectividad. El servidor LLM (`sinbad2ia.ujaen.es:8050`) solo es accesible desde la red del laboratorio; fuera del laboratorio, usar **siempre** el perfil `local` de LLM con Docker. El perfil activo se selecciona en `config.yaml` mediante `perfil_xmpp_activo` y `perfil_llm_activo`.

### 11.3. Arranque del sistema

El sistema necesita dos servicios de infraestructura para funcionar: un **servidor XMPP** (para la comunicación entre agentes) y un **servidor LLM** (para el razonamiento). Ambos servicios admiten dos perfiles de conexión, configurables en `config.yaml`:

| Servicio | Perfil `local` (Docker) | Perfil `servidor` (laboratorio) |
|----------|------------------------|--------------------------------|
| **XMPP** | Prosody en Docker (`localhost:5222`) | `sinbad2.ujaen.es:8022` |
| **LLM**  | Ollama en Docker (`localhost:11434`) | `sinbad2ia.ujaen.es:8050` |

El perfil activo se selecciona en `config.yaml` mediante los campos `perfil_xmpp_activo` y `perfil_llm_activo`. **No se deben escribir direcciones ni puertos directamente en el código**: siempre se leen de la configuración.

**Arranque con perfil local (fuera del laboratorio):**

El fichero `docker-compose.yml` levanta ambos servicios (Prosody + Ollama) en contenedores Docker. El servidor Prosody incluido está preconfigurado con registro automático de cuentas y soporte MUC (`conference.localhost`), por lo que los agentes pueden crear sus cuentas y las salas de descubrimiento al conectarse por primera vez.

```bash
# Terminal 1: Arrancar los contenedores (Prosody + Ollama)
docker compose up -d

# Verificar que ambos servicios responden
curl http://localhost:11434          # Ollama: "Ollama is running"
nc -zv localhost 5222                # Prosody: "Connection succeeded"

# Verificación exhaustiva (XMPP + LLM en una sola pasada)
python verificar_conexion.py

# Terminal 2: Ejecutar el sistema de agentes
python main.py
```

> **Recomendado**: ejecuta `python verificar_conexion.py` antes de
> lanzar el sistema cada vez que cambies de red o de perfil. Es
> mucho más rápido que diagnosticar a posteriori por qué un agente
> no responde. Detalles en
> [`docs/verificacion_servicios.md`](docs/verificacion_servicios.md).

> **Nota:** ya no es necesario ejecutar `spade run` para levantar un servidor XMPP local. El contenedor Docker de Prosody lo sustituye.

**Arranque con perfil servidor (en el laboratorio):**

El servidor XMPP de la asignatura (`sinbad2.ujaen.es`) es accesible desde cualquier punto en Internet, por lo que se puede usar el perfil `servidor` para XMPP en cualquier entorno. Además, en el laboratorio se puede usar opcionalmente el servidor LLM (`sinbad2ia.ujaen.es`). Para ello, basta con cambiar los perfiles activos en `config.yaml`:

```yaml
# config.yaml — cambiar según el entorno
perfil_xmpp_activo: "servidor"    # Usar sinbad2.ujaen.es
perfil_llm_activo: "servidor"     # Usar sinbad2ia.ujaen.es (opcional)
```

```bash
# No es necesario Docker en este caso (los servidores son remotos)
python main.py
```

> **Importante:** el servidor LLM de la asignatura (`sinbad2ia.ujaen.es:8050`) solo es accesible desde la red del laboratorio; fuera del laboratorio, usar **siempre** el perfil `local` de LLM con Docker. El servidor XMPP (`sinbad2.ujaen.es:8022`) es accesible desde cualquier punto en Internet, pero el proyecto incluye un respaldo local (Prosody en Docker) para situaciones sin conectividad.

### 11.4. Ejecución de las pruebas

```bash
# Todas las pruebas
pytest tests/ -v

# Solo pruebas de lógica pura (sin XMPP ni LLM)
pytest tests/test_logica_*.py tests/test_ontologia.py -v

# Solo pruebas de herramientas ADK (sin XMPP)
pytest tests/test_herramientas_adk.py -v

# Solo pruebas de integración (requieren XMPP + Ollama en Docker)
pytest tests/test_integracion.py tests/test_integracion_llm.py -v --timeout=60
```

---

## 12. Continuidad con el Nivel 3

Esta práctica está diseñada para que el Nivel 3 parta de este código. Los puntos de enganche concretos son:

- Los **modelos Pydantic** de la ontología compartida se reutilizarán como `DataPart` en las Tasks A2A.
- Las **`FunctionTool` de `herramientas/`** se reutilizan directamente en los `LlmAgent` de ADK del Nivel 3.
- Los **`system_prompt`** de `prompts/` se trasladarán como `instruction` de `LlmAgent` de ADK.
- Las **tarjetas de agente** (*Agent Cards*) del protocolo A2A son el equivalente moderno del Facilitador de Directorios (*Directory Facilitator*) que se usó en el Nivel 1.

Lo que se construye ahora en las capas de Dominio y LLM no se toca en el Nivel 3. Solo evoluciona la capa de comunicación: de SPADE (XMPP + FIPA-ACL) a ADK+A2A (HTTP + SSE).

---

## 13. Entregable y plazo

La entrega se realiza a través de PLATEA. **Solo un miembro del grupo realiza la entrega.**

### 13.1. Documento de verificación

El grupo debe incluir en el repositorio un documento (`docs/guia_verificacion_nivel2.md`) que permita al profesor reproducir la ejecución del sistema. Este documento debe contener **dos secciones claramente diferenciadas**:

**Sección A — Secuencia de ejecución de las pruebas automatizadas:**

Debe detallar, paso a paso, cómo ejecutar la batería de pruebas del proyecto. El objetivo es que el profesor pueda lanzar las pruebas y comprobar los resultados sin ambigüedad. Como mínimo debe incluir:

1. Cómo arrancar el contenedor Docker de Ollama en local (`docker compose up -d`) y qué modelo descargar.
2. El comando exacto para ejecutar las pruebas (por ejemplo, `pytest tests/ -v --timeout=60`).
3. La salida esperada: qué pruebas deben pasar según el hito al que aspira el grupo.

**Sección B — Ejecución de prueba del sistema multiagente:**

Debe describir cómo lanzar una ejecución completa del sistema con los cinco agentes, de forma que el profesor pueda observar el informe de resolución generado. Como mínimo debe incluir:

1. Verificación de que el contenedor Docker de Ollama está activo y el modelo descargado.
2. El comando para arrancar el sistema (`python main.py`).
3. Descripción de lo que el profesor observará en la consola: arranque aleatorio de los agentes (`random.shuffle()`), recepción de la emergencia por la Centralita, coordinación con los especialistas e informe de resolución final.
4. Una traza de ejemplo (orientativa) de la salida esperada.

> **Nota sobre la máxima nota:** para aspirar a la calificación más alta (Hito 6), el sistema debe funcionar también con el **perfil `servidor`** (`sinbad2ia.ujaen.es:8050`), cambiando únicamente el campo `perfil_llm_activo` en `config.yaml`, tal como se describe en la sección 3.4 de este documento. El documento de verificación debe indicar cómo realizar este cambio de perfil.

### 13.2. Procedimiento de entrega

1. Asegurar que la rama `desarrollo-nivel2` contiene la versión final del proyecto.
2. Generar la salida de las pruebas:
   ```bash
   pytest tests/ -v > resultado_tests_nivel2.txt 2>&1
   git add resultado_tests_nivel2.txt
   git commit -m "Añadir resultado de las pruebas del Nivel 2"
   ```
3. Etiquetar la entrega:
   ```bash
   git checkout main
   git merge desarrollo-nivel2
   git tag -a entrega-nivel2 -m "Entrega Nivel 2 — Villa Olivar"
   git push origin main --tags
   ```
4. Subir a PLATEA un fichero **PDF** con: nombres y correos, denominación del grupo, enlace al repositorio.

### 13.3. Contenido obligatorio del repositorio

- Todos los ficheros fuente de `logica/`, `agentes/`, `herramientas/`, `prompts/`, `descubrimiento/` y `tests/`.
- El fichero `ontologia/modelos_compartidos.py` y `ontologia/esquema_emergencias.json`.
- Los ficheros `config.yaml`, `main.py`, `utils.py` y `requirements.txt`. (El `docker-compose.yml` y `xmpp/prosody.cfg.lua` viven en la rama `infraestructura-registro-rest`.)
- El fichero `resultado_tests_nivel2.txt`.
- El documento de verificación (`docs/guia_verificacion_nivel2.md`).

### 13.4. Memoria técnica

**Se requiere adicionalmente** (diferencia con el Nivel 1): una **memoria técnica breve** (máximo 5 páginas) que incluya un diagrama de la arquitectura del sistema, la estrategia de *prompting* elegida para cada agente, y una reflexión comparativa entre los enfoques ADK y SPADE-LLM aplicados al escenario de Villa Olivar.

---

*Sistemas Multiagente — Grado en Ingeniería Informática — Universidad de Jaén — Curso 2025-2026*
