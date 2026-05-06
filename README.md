# Práctica en Equipo — Nivel 3 · Implementación A2A

## Coordinación de Emergencias en Villa Olivar (ADK + A2A + Ollama / Gemini)

**Asignatura:** Sistemas Multiagente — Grado en Ingeniería Informática

**Universidad de Jaén — Departamento de Informática**

**Curso:** 2025-2026

**Rama:** `desarrollo-nivel3` — actividad opcional de **implementación**.

[![License: GPL v3](https://img.shields.io/badge/License-GPLv3-blue.svg)](https://www.gnu.org/licenses/gpl-3.0)

---

> ℹ️ **Esta rama contiene la actividad opcional de implementación.** La actividad **obligatoria** es la **memoria documental** del proyecto (los tres niveles), que vive en la rama [`documentacion-nivel3`](../../tree/documentacion-nivel3) y se entrega por separado. Esta rama proporciona la plantilla, la configuración y los esqueletos para que los grupos que decidan implementar el sistema A2A puedan empezar sin partir de cero.

> 📦 **Infraestructura Docker en rama aparte.** El `docker-compose.yml`
> y la configuración de Prosody no viven en esta rama. Toda la pila
> local — Prosody + servicio REST de registro + Ollama — se mantiene
> en la rama [`infraestructura-registro-rest`](../../tree/infraestructura-registro-rest)
> como fuente única de verdad. Para levantarla, crea un *worktree*
> paralelo apuntando a esa rama (una sola vez):
>
> ```bash
> git worktree add ../villa-infra infraestructura-registro-rest
> cd ../villa-infra
> docker build -t ssmmaa/xmpp-registro:0.1 -f registro/Dockerfile registro/
> docker compose up -d
> docker compose exec ollama ollama pull llama3.2:3b
> ```
>
> Desde aquí los agentes conectan a `localhost:5222` (XMPP),
> `localhost:8020` (registro REST) y `localhost:11434` (LLM) sin más
> configuración. Detalles en el README de
> `infraestructura-registro-rest`.

---

## 1. Qué encuentra el alumno en esta rama

| Carpeta / fichero | Para qué sirve |
|-------------------|---------------|
| [`doc/`](doc/) | **Documentación de referencia** del proyecto (arquitectura, protocolo A2A, fichas de los cinco agentes, ontología). Materia prima para implementar — **no editar**, sólo consultar. |
| [`config.yaml`](config.yaml) | Configuración centralizada del sistema: perfiles A2A, agentes con visibilidad pública/privada, perfiles del LLM (Ollama / Gemini) y conexión al registro REST. |
| [`requirements.txt`](requirements.txt) | Dependencias del Nivel 3 (`a2a-sdk`, `google-adk`, `litellm`, `google-generativeai`, `pytest`, …). |
| [`main.py`](main.py) | Lanzador. **El esqueleto actual es del Nivel 1**: el grupo debe reescribirlo siguiendo el patrón descrito en `doc/ARQUITECTURA.md` §5 y §6.1. |
| [`agentes/`](agentes/) | Implementaciones de los cinco agentes A2A. Incluye [`base_agente_a2a.py`](agentes/base_agente_a2a.py) como esqueleto de la composición `LlmAgent` + `AgentExecutor` + `A2AStarletteApplication`. |
| [`agent_cards/`](agent_cards/) | Tarjetas de agente JSON. Sólo se generan **3 tarjetas** por grupo: una para la Centralita (obligatoria) y dos para los especialistas elegidos como públicos. La plantilla [`PLANTILLA_card_especialista.json`](agent_cards/PLANTILLA_card_especialista.json) sirve de punto de partida. |
| [`herramientas/`](herramientas/) | `FunctionTool` ADK que envuelven las funciones puras de `logica/`. Heredadas del Nivel 2. |
| [`logica/`](logica/) | Funciones Python puras de dominio. **Preservadas intactas** desde el Nivel 1 — no deben modificarse en el Nivel 3. |
| [`prompts/`](prompts/) | Instrucciones de sistema (uno por agente, en `prompts/{rol}.txt`). Heredadas del Nivel 2. |
| [`ontologia/`](ontologia/) | Esquema JSON y modelos Pydantic compartidos. Preservados del Nivel 2. |
| [`descubrimiento/`](descubrimiento/) | Cliente del registro REST en `sinbad2.ujaen.es`. Esqueleto en [`descubrimiento_a2a.py`](descubrimiento/descubrimiento_a2a.py). |
| [`tests/`](tests/) | Pruebas automatizadas con `pytest`. El grupo añade aquí las suites por hito. |
| [`ejemplos/`](ejemplos/), [`ejemplos_nivel2/`](ejemplos_nivel2/) | Ejemplos didácticos de los Niveles 2 y 3 (referencia rápida). |

---

## 2. Documentación de apoyo (carpeta `doc/`)

La carpeta `doc/` se ha sincronizado desde la rama `documentacion-nivel3`. Es la **base teórica** que el alumno debe consultar mientras implementa. Los documentos clave son:

- [`doc/ARQUITECTURA.md`](doc/ARQUITECTURA.md) — Evolución arquitectónica N1→N2→N3. **§4** describe la composición interna del agente A2A (cuatro capas), **§5** el despliegue en el laboratorio (topología, LLM, registro), **§6** el mapeo conceptual y **§7** las decisiones transversales.
- [`doc/PROTOCOLO_A2A.md`](doc/PROTOCOLO_A2A.md) — Especificación del protocolo A2A: tarjetas de agente, ciclo de vida de la tarea, operaciones JSON-RPC (`tasks/send`, `tasks/get`, `tasks/cancel`, `tasks/sendSubscribe`), descubrimiento, Contract Net y manejo de errores.
- [`doc/AGENTES_A2A.md`](doc/AGENTES_A2A.md) — **Fichas detalladas** de los cinco agentes (descripción, tarjeta de agente, herramientas, instrucción, flujo). **§1.1** explicita la regla de visibilidad (3 públicos + 2 privados) y **§7** el formato exacto del bloque correspondiente del `config.yaml`.
- [`doc/ontologia/`](doc/ontologia/) — Diseño de la ontología compartida y propuesta de pruebas unitarias.
- [`doc/HITOS_EVALUACION.md`](doc/HITOS_EVALUACION.md) — **Especificación detallada de los hitos** de implementación (Hito 1 → Hito 6) con sus *checklists* accionables, métricas y umbrales.

> 📖 Los diagramas SVG (`doc/img/`) están enlazados desde los respectivos documentos `.md` y se utilizan también desde la memoria de la actividad documental.

---

## 3. Artefactos a implementar (resumen)

Los siete elementos que el grupo debe construir, con sus referencias documentales:

| # | Elemento | Documento de referencia |
|---|----------|--------------------------|
| 1 | **`config.yaml` extendido.** Visibilidad pública/privada por agente, perfiles A2A/LLM y bloque `centralita.privados`. *Ya esqueletado en la raíz, sólo hay que personalizar.* | [`doc/AGENTES_A2A.md` §7](doc/AGENTES_A2A.md), [`doc/ARQUITECTURA.md` §5.3](doc/ARQUITECTURA.md) |
| 2 | **Tarjetas de agente** (`agent_cards/`). Tres ficheros JSON: la Centralita (obligatoria) + los dos especialistas elegidos como públicos. La plantilla [`PLANTILLA_card_especialista.json`](agent_cards/PLANTILLA_card_especialista.json) sirve de partida. | [`doc/AGENTES_A2A.md` §2-§6](doc/AGENTES_A2A.md) |
| 3 | **Clase base `agentes/base_agente_a2a.py`.** Composición `LlmAgent` + `AgentExecutor` + `A2AStarletteApplication`. *Esqueleto provisto.* | [`doc/ARQUITECTURA.md` §4.2](doc/ARQUITECTURA.md) |
| 4 | **Migración de los cinco agentes** (`agentes/agente_*.py`). Reescribir cada agente sobre la nueva clase base. | [`doc/ARQUITECTURA.md` §6.2](doc/ARQUITECTURA.md), [`doc/guia_actualizacion_nivel3.md`](doc/guia_actualizacion_nivel3.md) |
| 5 | **Lanzador `main.py`.** Lee `config.yaml`, monta los cinco agentes y arranca cada uno como servidor HTTP independiente con `uvicorn`. | [`doc/guia_actualizacion_nivel3.md`](doc/guia_actualizacion_nivel3.md) |
| 6 | **Cliente del registro** (`descubrimiento/descubrimiento_a2a.py`). HTTP REST contra `sinbad2.ujaen.es`: alta, heartbeat, descubrimiento, baja. *Esqueleto provisto.* | [`doc/ARQUITECTURA.md` §5.4](doc/ARQUITECTURA.md), [`doc/PROTOCOLO_A2A.md` §4](doc/PROTOCOLO_A2A.md) |
| 7 | **Pruebas automatizadas** (`tests/`). Suites por hito: tarjetas de agente, ciclo de vida, integración A2A intra-grupo, Contract Net, interoperabilidad cruzada. | [`doc/HITOS_EVALUACION.md`](doc/HITOS_EVALUACION.md) |

---

## 4. Hitos de evaluación (resumen)

La nota refleja la profundidad funcional alcanzada. Cada hito es **acumulativo** sobre los anteriores. La especificación detallada de cada hito está en [`doc/HITOS_EVALUACION.md` §3](doc/HITOS_EVALUACION.md).

| Hito | Nota | Objetivo (en una línea) | Pruebas nuevas |
|------|------|-------------------------|----------------|
| **1** | 5  | Infraestructura A2A operativa: la Centralita arranca como servidor HTTP, publica su tarjeta de agente y responde a `tasks/send`. | 5 |
| **2** | 6  | Comunicación A2A intra-grupo: la Centralita descubre tarjetas y envía tareas a especialistas. | +4 |
| **3** | 7  | Sistema completo: la Centralita coordina un escenario de emergencia de principio a fin con sus cinco agentes. | +3 |
| **4** | 8  | Contract Net sobre A2A y respuesta correcta al coordinador del profesor (incluye ciclo `input-required`). | +4 |
| **5** | 9  | Interoperabilidad entre grupos vía registro central y escenarios en cascada (≥ 6 agentes). | +3 |
| **6** | 10 | Sistema robusto: supera la batería automática del coordinador, admite SSE y perfil servidor estable. | +4 |

---

## 5. Configuración del entorno

### 5.1. Instalación de dependencias

```bash
python -m venv venv-nivel3
source venv-nivel3/bin/activate    # Linux/macOS
pip install -r requirements.txt
```

### 5.2. Configurar el LLM

El perfil por defecto del proyecto es **Gemini** (ver `config.yaml`, sección 4). Antes de arrancar los agentes, exportar la variable de entorno con la clave de la API:

```bash
export GOOGLE_API_KEY="<tu_clave_de_Gemini>"
```

Para usar Ollama local en el aula o `sinbad2ia.ujaen.es`, cambiar `perfil_llm_activo` en `config.yaml` a `ollama_local` o `ollama_servidor` respectivamente.

### 5.3. Personalizar `config.yaml`

- Sustituir la IP `192.168.1.11` del perfil `laboratorio` por la IP real del PC del alumno en la red del aula.
- Ajustar `puerto_base` al bloque de 10 puertos asignado al grupo (G1 → 8110, G2 → 8120, …).
- Decidir y reflejar la **elección de los dos especialistas públicos** en el bloque `agentes_a2a` (la Centralita es siempre pública). Justificarlo en la memoria.
- Mantener el bloque `centralita.privados` coherente con los agentes marcados `visibilidad: "privada"`.

### 5.4. Arranque del sistema

```bash
python main.py
```

### 5.5. Ejecución de pruebas

```bash
pytest tests/ -v
```

Para baterías concretas por hito, ver [`doc/HITOS_EVALUACION.md` §4](doc/HITOS_EVALUACION.md).

---

## 6. Flujo de trabajo en equipo con Git

### 6.1. Estructura de ramas

```
main
│
├── desarrollo-nivel1 ·················· (cerrada, entregada)
├── desarrollo-nivel2 ·················· (cerrada, entregada)
│
├── documentacion-nivel3 ··············· Memoria documental obligatoria del proyecto
│   ├── doc-nombre-apellido1
│   ├── doc-nombre-apellido2
│   └── ...
│
└── desarrollo-nivel3 ·················· Implementación A2A (esta rama)
    ├── nombre-apellido1
    ├── nombre-apellido2
    ├── nombre-apellido3
    └── nombre-apellido4
```

### 6.2. Ciclo personal

```bash
# 1. Crear la rama personal de implementación (una sola vez)
git checkout desarrollo-nivel3
git pull grupo desarrollo-nivel3
git checkout -b nombre-apellido
git push -u grupo nombre-apellido

# 2. Desarrollar en la rama personal
git add agentes/agente_bomberos.py agent_cards/card_bomberos.json
git commit -m "Implementar agente Bomberos como servidor A2A con tarjeta de agente"
git push grupo nombre-apellido

# 3. Integrar en la rama de la actividad cuando esté listo
git checkout desarrollo-nivel3
git pull grupo desarrollo-nivel3
git merge nombre-apellido
git push grupo desarrollo-nivel3
```

### 6.3. Reparto del trabajo

Cada miembro se encarga de **tareas independientes que abarcan múltiples agentes**, no de un único agente. Esto evita bloqueos y fomenta que todos comprendan el sistema completo. Ejemplo de reparto:

- **Alumno A** — Configuración (`config.yaml`), lanzador (`main.py`) y clase base.
- **Alumno B** — Migración de los cinco agentes y sus tarjetas.
- **Alumno C** — Cliente del registro REST y pruebas de descubrimiento.
- **Alumno D** — Pruebas automatizadas, Contract Net e interoperabilidad cruzada.

---

## 7. Procedimiento de entrega de la implementación

1. Asegurar que `desarrollo-nivel3` contiene la versión final, que las pruebas pasan (`pytest tests/ -v`) y que `python main.py` arranca el sistema.
2. Generar la salida de pruebas como evidencia:
   ```bash
   pytest tests/ -v > resultado_tests_nivel3.txt 2>&1
   git add resultado_tests_nivel3.txt
   git commit -m "Añadir resultado de pruebas del Nivel 3"
   ```
3. Etiquetar la entrega:
   ```bash
   git checkout main
   git merge desarrollo-nivel3
   git tag -a entrega-nivel3-implementacion -m "Entrega Nivel 3 — Implementación"
   git push grupo main --tags
   ```
4. Subir a PLATEA un PDF con: nombres del grupo, identificador, enlace al repositorio y declaración del **hito máximo alcanzado**.

> ⚠️ La memoria documental (rama `documentacion-nivel3`) tiene su propio procedimiento de entrega; ver el README de esa rama. La entrega obligatoria es la memoria; la implementación es opcional en profundidad y modula la nota de la parte práctica.

---

*Sistemas Multiagente — Grado en Ingeniería Informática — Universidad de Jaén — Curso 2025-2026*
