# Notas importantes para el Nivel 2

**Fecha de actualizacion:** 2026-04-13

Este fichero documenta aclaraciones sobre la integracion
SPADE-LLM + ADK que los grupos deben tener en cuenta.

---

## 1. Nombre del modelo: sin prefijo `ollama/`

En `config.yaml` el campo `modelo` se indica **sin** prefijo:

```yaml
perfiles_llm:
  local:
    modelo: "llama3.2:3b"       # Correcto
    # modelo: "ollama/llama3.2:3b"  # Incorrecto — doble prefijo
```

`LLMProvider.create_ollama()` añade el prefijo `ollama/`
internamente. Si el campo ya lo incluye, el resultado seria
`ollama/ollama/llama3.2:3b` y la peticion fallaria.

---

## 2. URL base: sin sufijo `/v1`

El campo `url_base` de `config.yaml` se usa **sin** sufijo `/v1`:

```yaml
perfiles_llm:
  local:
    url_base: "http://localhost:11434"     # Sin /v1
```

`LLMProvider.create_ollama()` tiene como valor por defecto
`base_url="http://localhost:11434/v1"`. No es necesario pasar
`base_url` explicitamente: basta con `create_ollama(model=...)`.
El campo `url_base` de `config.yaml` se destina a otros usos
(variable de entorno `OLLAMA_API_BASE`, verificacion de conexion).

---

## 3. Metodo principal: `llm_chat()`

Dentro de un *behaviour*, el LLM se invoca con `llm_chat()`:

```python
async def run(self) -> None:
    mensaje = await self.receive(timeout=30)
    if mensaje is not None:
        respuesta_llm = await self.agent.llm_chat(mensaje.body)
        # respuesta_llm es una cadena de texto con la respuesta del LLM
```

Este es el equivalente SPADE-LLM del bloque `if/elif/else` del
Nivel 1. Si el agente tiene herramientas registradas, el LLM las
invocara automaticamente cuando lo considere necesario.

**Nota sobre compatibilidad:** `utils.py` aplica dos adaptaciones
automaticas al importarse (patron identico al del Guion 7):

1. **SASL sin TLS:** Prosody en Docker no ofrece STARTTLS. Slixmpp
   rechaza SASL sobre conexiones sin cifrar. El parche habilita
   PLAIN y SCRAM-SHA-1 para que los agentes puedan autenticarse.
   Sin este parche, los agentes fallan con
   ``No appropriate login method``.

2. **Metodo `llm_chat()`:** la version actual de spade-llm no lo
   expone en `LLMAgent`. `utils.py` lo inyecta encapsulando la API
   real (`ContextManager` + `get_llm_response()`) con el ciclo
   completo de llamadas a herramientas (en ingles *tool calling*).

Ambas adaptaciones se desactivan automaticamente si versiones
futuras de las bibliotecas las hacen innecesarias.

---

## 4. Creacion del proveedor LLM

El patron estandar (identico al del Guion 7) es:

```python
from spade_llm import LLMAgent, LLMProvider

proveedor = LLMProvider.create_ollama(model="llama3.2:3b")

agente = LLMAgent(
    jid="bomberos_migrupo@localhost",
    password="password",
    provider=proveedor,
    system_prompt="Eres el agente Bomberos...",
)
```

No es necesario pasar `base_url` a `create_ollama()`: usa
`http://localhost:11434/v1` por defecto.

---

## 5. `FunctionTool` (ADK) no es `LLMTool` (SPADE-LLM)

El constructor de `LLMAgent` acepta herramientas de tipo `LLMTool`
(de `spade_llm.tools.llm_tool`), no `FunctionTool` de ADK.

Los grupos deben implementar un **adaptador** que convierta cada
`FunctionTool` en un `LLMTool`. La conversion extrae:
- Nombre (`name`) y descripcion (`description`) de la declaracion ADK.
- Esquema de parametros en formato JSON Schema.
- Referencia a la funcion original (`func`).

Se recomienda incluir esta funcion en `agentes/base_agente_llm.py`.
El README (seccion 6.4) lo explica con mas detalle.

---

## 6. `litellm` no es necesario

La dependencia `litellm` se ha eliminado de `requirements.txt`.
No es necesaria para SPADE-LLM: el `LLMProvider` usa directamente
la libreria `openai` como cliente compatible con Ollama.

`litellm` solo se usaba en ADK (Guion 6) con el prefijo
`ollama_chat/`. En SPADE-LLM ese prefijo no aplica.

---

## 7. `pytest-timeout` para pruebas con LLM

Se ha añadido `pytest-timeout` a `requirements.txt`. Las pruebas
que invocan al LLM pueden tardar mas de lo habitual:

```bash
pytest tests/ -v --timeout=120
```

---

*Notas del Nivel 2 — Proyecto Villa Olivar — Sistemas Multiagente — UJA*
