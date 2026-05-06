# Práctica en Equipo — Nivel 3

## Coordinación de Emergencias en Villa Olivar (ADK + A2A + Ollama)

**Asignatura:** Sistemas Multiagente — Grado en Ingeniería Informática

**Universidad de Jaén — Departamento de Informática**

**Curso:** 2025-2026

**Nivel:** 3 — Coordinación multiagente distribuida con protocolo A2A

**Modalidad:** Grupal (los mismos equipos de los Niveles 1 y 2)

> ⚠️ **ENTREGA OBLIGATORIA — DOCUMENTACIÓN.** Esta práctica del Nivel 3 es de entrega obligatoria para superar la asignatura. La entrega obligatoria es la **memoria documental del proyecto** (Actividad 1, §4). La parte de **implementación** del código es **opcional en profundidad** y se desarrolla en la rama `desarrollo-nivel3`, que contiene su propia evaluación por hitos. Los grupos que no aborden la implementación deben dejar constancia explícita en la memoria y argumentar el diseño que **habrían** seguido.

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

[![License: GPL v3](https://img.shields.io/badge/License-GPLv3-blue.svg)](https://www.gnu.org/licenses/gpl-3.0)

---

## 1. Descripción del problema

El sistema multiagente de Villa Olivar modela la coordinación de emergencias en una localidad ficticia. Cinco agentes especializados cooperan para gestionar incidentes:

- **Centralita 112** — recibe alertas, clasifica y despacha a los especialistas.
- **Bomberos** — extinción de incendios, control de derrames y rescate.
- **Sanitario** — triaje de víctimas, atención sanitaria y evacuación.
- **Policía** — perímetros de seguridad, control de tráfico y orden público.
- **Servicios Municipales** — gestión de suministros, limpieza y apoyo logístico.

A lo largo de la asignatura, este sistema se ha desarrollado en tres niveles que abordan progresivamente los principales paradigmas de los sistemas multiagente:

- **Nivel 1 (FIPA / SPADE)** — agentes con behaviours y mensajes FIPA-ACL sobre XMPP.
- **Nivel 2 (MCP / ADK + SPADE-LLM)** — incorporación de razonamiento LLM con herramientas (FunctionTool) y MCP.
- **Nivel 3 (A2A)** — agentes como servicios HTTP independientes que se descubren mediante tarjetas de agente y se comunican con el protocolo A2A.

La memoria del Nivel 3 debe documentar el proyecto **en su conjunto** (los tres niveles), demostrando la asimilación del arco pedagógico de la asignatura.

---

## 2. Prerrequisitos

El alumno llega a esta práctica habiendo completado:

- **Nivel 1** y **Nivel 2** del proyecto Villa Olivar (al menos su análisis y diseño; la implementación es opcional).
- **Guiones 8 y 9** de prácticas individuales (eco A2A y agente A2A inteligente con ADK).
- **Temas 8 y 9** de clases expositivas. El **Tema 10** corresponde con la documentación de esta misma práctica (este README y los documentos asociados en `doc/`).

---

## 3. Documentos de referencia para la memoria

La carpeta [`doc/`](doc/) contiene la base teórica que el alumno debe estudiar para centrar su documentación. Cada fichero cubre un eje del proyecto y aporta los diagramas que el alumno puede citar y particularizar para su grupo.

| Documento | Eje que cubre | Aportación a la memoria |
|-----------|---------------|--------------------------|
| [`doc/ARQUITECTURA.md`](doc/ARQUITECTURA.md) | Evolución arquitectónica N1 → N2 → N3, decisiones de diseño transversales y patrones de coordinación. | Marco para describir la **evolución del sistema** y las **decisiones de diseño** del grupo. Diagramas de capas, comunicación FIPA, integración ADK, despliegue A2A y flujo de comunicación. |
| [`doc/PROTOCOLO_A2A.md`](doc/PROTOCOLO_A2A.md) | Especificación del protocolo A2A: conceptos (tarjeta de agente, tarea, habilidad), operaciones JSON-RPC, descubrimiento, Contract Net y manejo de errores. | Marco para describir el **protocolo de comunicación del Nivel 3** y su **mapeo con FIPA-ACL** del Nivel 1. |
| [`doc/AGENTES_A2A.md`](doc/AGENTES_A2A.md) | Los cinco agentes del sistema, su contrato (tarjeta de agente, habilidades, herramientas) y la regla de visibilidad pública/privada (Centralita siempre pública, dos especialistas elegidos por el grupo). | Marco para las **fichas de agente** y la **justificación de la decisión pública/privada** del grupo. |
| `docs/contrato_supervisor.md` *(rama `desarrollo-nivel2` y rama `agente-profesor-emergencias`)* | Contrato observable del supervisor del Nivel 2 (performativas, plazos, cabeceras y batería de tests). | Referencia para describir la **interacción con el supervisor** en el Nivel 2. |

> 📖 **Los diagramas SVG de cada documento ya están dentro de cada fichero `.md` correspondiente.** El alumno los cita desde su memoria con referencias del tipo *“ver §4.2 de `doc/ARQUITECTURA.md`”*; este README no los duplica para evitar inconsistencias.

---

## 4. Actividad 1 — Memoria documental del proyecto (OBLIGATORIA)

### 4.1. Descripción

El grupo debe elaborar una **memoria de análisis y diseño** del sistema multiagente Villa Olivar **en su conjunto** (los tres niveles). El documento debe demostrar comprensión de los conceptos de agente, de los protocolos FIPA / MCP / A2A y de las decisiones de diseño multiagente. La memoria es el **artefacto que se evalúa con independencia del alcance de la implementación**.

La memoria se entrega en la rama `documentacion-nivel3` del repositorio del grupo, como conjunto de documentos Markdown bajo `doc/` (más diagramas complementarios si se desea).

### 4.2. Secciones obligatorias del documento

El documento debe contener las siguientes secciones, organizadas en **dos fases** (análisis y diseño) y una fase final de **reflexión y trazabilidad**:

**Fase de Análisis**

1. **Introducción y planteamiento del problema.** Descripción del dominio Villa Olivar, identificación de las entidades autónomas (los cinco agentes y el coordinador del profesor) y justificación del enfoque multiagente (autonomía, descubrimiento, concurrencia, cooperación cruzada).

2. **Identificación de agentes y responsabilidades.** Ficha descriptiva por cada uno de los cinco agentes: nombre, rol, recursos que gestiona, habilidades / herramientas, dependencias con otros agentes y **decisión de visibilidad** (pública u privada en el Nivel 3, con su justificación). Para esta sección, partir de la estructura de fichas de [`doc/AGENTES_A2A.md` §2-§6](doc/AGENTES_A2A.md).

3. **Comportamientos y razonamiento.** Para cada agente, describir cómo razonaba en cada nivel: comportamientos SPADE en N1 (Cyclic / FSM / OneShot), invocación a `llm_chat()` con FunctionTool en N2, y `LlmAgent` con instrucción + FunctionTool en N3. Indicar qué se preservó y qué cambió en cada salto. Marco: [`doc/ARQUITECTURA.md` §2-§4](doc/ARQUITECTURA.md).

**Fase de Diseño**

4. **Arquitectura del sistema en cada nivel.** Diagrama de capas (Comunicación / Razonamiento / Dominio) y diagrama de comunicación correspondiente al nivel: bus XMPP en N1, mismo bus con LLM intermedio en N2 y servidores HTTP independientes con tarjeta de agente en N3. Particularizar para el grupo. Marco: [`doc/ARQUITECTURA.md` §1-§4](doc/ARQUITECTURA.md).

5. **Necesidades de comunicación.** Tabla por nivel: emisor, receptor, contenido, performativa FIPA o tipo de tarea A2A, propósito y protocolo. Particularizar con los flujos del propio grupo. Marco: [`doc/PROTOCOLO_A2A.md` §3](doc/PROTOCOLO_A2A.md) y `docs/contrato_supervisor.md` (rama `desarrollo-nivel2` o `agente-profesor-emergencias`).

6. **Diagramas de secuencia.** Al menos tres flujos:
   - Inyección de incidencia desde el coordinador a la Centralita y resolución completa (N1 con FIPA-Request, N2 con LLM intermedio, N3 con tareas A2A).
   - Contract Net entre la Centralita y dos especialistas para asignar la emergencia.
   - Cooperación cruzada con un agente público de **otro grupo** (en N3, a través del registro central). Marco: [`doc/PROTOCOLO_A2A.md` §5](doc/PROTOCOLO_A2A.md), [`doc/AGENTES_A2A.md` §9](doc/AGENTES_A2A.md).

7. **Ontología y vocabulario compartido.** Inventario de mensajes y modelos del sistema: campos del esquema JSON, modelos Pydantic, correspondencia entre acciones y performativas. Cómo evolucionan los datos en cada salto (FIPA-ACL → JSON-RPC → tareas A2A con `DataPart`). Marco: [`doc/ontologia/`](doc/ontologia/).

8. **Despliegue del Nivel 3 en el laboratorio.** Cómo se reparten los agentes del grupo en los PC del aula, qué visibilidad pública/privada se ha elegido, qué proveedor de LLM (Ollama local, Ollama en `sinbad2ia.ujaen.es` o Gemini) y cómo el grupo se da de alta en el registro central de `sinbad2.ujaen.es`. Marco: [`doc/ARQUITECTURA.md` §5](doc/ARQUITECTURA.md).

9. **Mapeo conceptual transversal FIPA → MCP → A2A.** Tabla de equivalencias entre los conceptos de los tres paradigmas (unidad de funcionalidad, mensaje, intención, descubrimiento, vocabulario, transporte…), particularizada con ejemplos del propio sistema Villa Olivar. Marco: [`doc/ARQUITECTURA.md` §6](doc/ARQUITECTURA.md).

**Fase de Reflexión y Trazabilidad**

10. **Reflexión crítica del grupo.** Lecciones aprendidas, dificultades encontradas, alternativas descartadas y propuestas de mejora a lo largo de los tres niveles.

11. **Trazabilidad con el alcance implementado.** Indicar explícitamente, **para cada uno de los tres niveles**, qué partes ha llegado a implementar el grupo y qué partes de la memoria se sustentan en código real frente a análisis teórico/diseño. Si en el Nivel 3 se ha implementado, indicar hasta qué hito de la rama `desarrollo-nivel3` se ha llegado.

### 4.3. Rúbrica de evaluación — Actividad 1

| Criterio | Peso | 5-6 (Aprobado) | 7-8 (Notable) | 9-10 (Sobresaliente) |
|----------|------|----------------|---------------|---------------------|
| **Análisis del dominio** | 10% | Identifica los agentes y justifica genéricamente el enfoque MAS | Justificación específica al dominio Villa Olivar con análisis de autonomía, descubrimiento y cooperación cruzada | Compara con alternativas centralizadas y argumenta ventajas concretas del enfoque MAS frente a un sistema monolítico |
| **Fichas de agentes** | 15% | Fichas con campos mínimos (rol, dependencias) | Fichas completas con habilidades, herramientas y dependencias bien detalladas | Además incluye **justificación argumentada de la decisión pública/privada** del grupo y análisis de qué información necesita cada agente de los demás |
| **Arquitectura por nivel** | 15% | Diagrama de comunicación de un nivel | Diagrama de capas + diagrama de comunicación para los **tres niveles** | Particularización del despliegue del grupo con asignación de PC, puertos y registro; explicación de qué se preserva, qué se evoluciona y qué se sustituye en cada salto |
| **Comunicación y protocolos** | 15% | Tabla de comunicación básica del Nivel 3 | Tabla completa de los tres niveles + diagramas de secuencia para los tres flujos exigidos en §4.2 punto 6 | Diagramas con escenarios alternativos (timeout, cancelación, rechazo, indisponibilidad de un grupo externo) y cita exacta de los estados del ciclo de vida A2A |
| **Ontología y datos** | 10% | Descripción del inventario de mensajes | Descripción detallada con correspondencia performativa-acción y evolución FIPA → JSON-RPC → DataPart | Análisis de las decisiones de diseño de la ontología, validación con Pydantic y propuesta de pruebas unitarias |
| **Mapeo conceptual FIPA / MCP / A2A** | 10% | Tabla genérica de equivalencias | Tabla particularizada al sistema Villa Olivar con ejemplos concretos | Análisis crítico de qué se gana y qué se pierde en cada salto de paradigma; reflexión sobre la convergencia de FIPA con la web moderna |
| **Despliegue en el laboratorio (Nivel 3)** | 10% | Describe la asignación de PC y puertos del grupo | Además justifica la elección del proveedor de LLM y el flujo de registro | Diagrama propio del despliegue del grupo con ejemplos de cooperación cruzada con grupos vecinos |
| **Reflexión y trazabilidad** | 10% | Reflexión genérica de lecciones aprendidas | Reflexión específica con dificultades concretas y alternativas descartadas; trazabilidad por nivel | Análisis comparativo entre el diseño previsto y el resultado obtenido; propuestas de mejora justificadas |
| **Calidad del documento** | 5% | Estructura aceptable, sin errores graves | Documento bien organizado con terminología correcta y coherente | Redacción profesional, diagramas de calidad propios, referencias cruzadas entre secciones y citas explícitas a los documentos de `doc/` |

### 4.4. Formato y entrega

- **Formato obligatorio: documento Markdown** en la rama `documentacion-nivel3`, **debidamente enlazado** con los documentos de apoyo de `doc/` (`ARQUITECTURA.md`, `PROTOCOLO_A2A.md`, `AGENTES_A2A.md`, etc.) que sirven de marco para las distintas secciones de la memoria. El contrato del supervisor (`docs/contrato_supervisor.md`) reside en las ramas `desarrollo-nivel2` y `agente-profesor-emergencias`; se cita como referencia externa. Las citas a esos documentos deben hacerse mediante **enlaces relativos Markdown** (por ejemplo `[§4.2 de ARQUITECTURA.md](ARQUITECTURA.md#42-arquitectura-interna-de-un-agente)`) y no mediante referencias en prosa sin enlace.
- **Cómo organizar el documento (un único fichero o varios, qué nombres dar a las secciones, cómo intercalar enlaces, qué diagramas embeber, etc.) es responsabilidad del grupo:** parte del criterio *"Calidad del documento"* (§4.3) evalúa precisamente el **estilo, la coherencia y la navegabilidad** que el grupo decide darle a su memoria.
- Los diagramas pueden realizarse con cualquier herramienta (draw.io, PlantUML, Mermaid, SVG a mano o adaptación de los SVG ya existentes en `doc/img/`). Se valoran los diagramas **propios** que particularicen la arquitectura del grupo.
- Entrega a través de **PLATEA** en la actividad correspondiente: subir un **PDF** que contenga el **enlace al repositorio del grupo**.
- **Planificación temporal:** la indicada en la actividad de PLATEA. El plazo **no será ampliable**.
- **Requisito de completitud:** deben completarse **ambas entregas** (PLATEA y repositorio) para considerar la entrega global como realizada.

---

## 5. Flujo de trabajo en equipo con Git

### 5.1. Paso previo: descargar la rama al repositorio del grupo en GitLab

Esta práctica se distribuye desde el repositorio común de la asignatura en el **GitLab institucional** (donde actualmente se encuentra este README). Antes de empezar, **cada grupo debe disponer de la rama `documentacion-nivel3` en su propio repositorio del proyecto** dentro del **mismo GitLab de la asignatura**, no en un servicio externo.

El procedimiento de incorporación es:

1. **Clonar localmente** el repositorio común de la asignatura (si aún no se tiene) y obtener la rama `documentacion-nivel3`:
   ```bash
   git clone <URL_GitLab_asignatura>/villa-olivar.git
   cd villa-olivar
   git fetch origin
   git checkout documentacion-nivel3
   ```

2. **Empujar** la rama `documentacion-nivel3` al **repositorio del grupo** dentro del GitLab de la asignatura (ya creado por el profesor):
   ```bash
   git remote add grupo <URL_GitLab_asignatura>/<grupo>/villa-olivar.git
   git push grupo documentacion-nivel3
   ```

3. A partir de aquí, todo el trabajo de la memoria se hace contra el remoto `grupo` en GitLab. La rama `documentacion-nivel3` queda como **rama de integración** del grupo, donde se hará el *merge* final con la entrega definitiva.

### 5.2. Estructura de ramas dentro del repositorio del grupo

```
main
│
├── desarrollo-nivel1 ·················· (cerrada, entregada)
│
├── desarrollo-nivel2 ·················· (cerrada, entregada)
│
├── documentacion-nivel3 ··············· Rama de integración: aquí se hace el merge
│   │                                    de la entrega definitiva de la memoria.
│   ├── doc-nombre-apellido1 ··········· Rama personal del alumno 1 (su parte de la memoria)
│   ├── doc-nombre-apellido2 ··········· Rama personal del alumno 2
│   ├── doc-nombre-apellido3 ··········· Rama personal del alumno 3
│   └── doc-nombre-apellido4 ··········· Rama personal del alumno 4
│
└── desarrollo-nivel3 ·················· Implementación opcional con sus hitos
    ├── nombre-apellido1
    ├── nombre-apellido2
    ├── nombre-apellido3
    └── nombre-apellido4
```

> 📌 **Cada miembro debe crear su propia rama** colgando de `documentacion-nivel3` (con el prefijo `doc-` para distinguirla claramente de la rama de implementación de ese mismo alumno). Sólo en la rama `documentacion-nivel3` se integra el *merge* con la entrega **definitiva** de la memoria.

### 5.3. Flujo de trabajo

1. **Crear** la rama personal de documentación (una sola vez, partiendo de `documentacion-nivel3`):
   ```bash
   git checkout documentacion-nivel3
   git pull grupo documentacion-nivel3
   git checkout -b doc-nombre-apellido
   git push -u grupo doc-nombre-apellido
   ```

2. **Actualizar** la rama personal con los últimos cambios integrados (en cada sesión de trabajo):
   ```bash
   git checkout doc-nombre-apellido
   git pull grupo documentacion-nivel3
   ```

3. **Desarrollar** en la rama personal:
   ```bash
   git add doc/mi_seccion.md
   git commit -m "Memoria: redactar sección de fichas de agente"
   git push grupo doc-nombre-apellido
   ```

4. **Integrar** en la rama de la actividad cuando la sección esté lista:
   ```bash
   git checkout documentacion-nivel3
   git pull grupo documentacion-nivel3
   git merge doc-nombre-apellido
   git push grupo documentacion-nivel3
   ```

### 5.4. Organización del trabajo en equipo

Cada miembro se encarga de **secciones independientes** de la memoria que abarquen los **tres niveles** (no de un único agente o un único nivel). Esto evita que un miembro se especialice en exclusiva y obliga a todos a comprender el sistema completo.

Sugerencia de reparto (un alumno por bloque):

- **Alumno A:** Análisis (puntos 1-3 de §4.2).
- **Alumno B:** Diseño arquitectónico (puntos 4 y 8 de §4.2).
- **Alumno C:** Comunicación, protocolos y diagramas de secuencia (puntos 5 y 6 de §4.2).
- **Alumno D:** Ontología, mapeo conceptual y reflexión (puntos 7, 9, 10 y 11 de §4.2).

---

## 6. Procedimiento de entrega final

1. **Consolidar la memoria definitiva** en un fichero con un **nombre claramente diferenciado** del resto de documentos de referencia que viven en `doc/`. Recomendación: `doc/MEMORIA_NIVEL3_<grupo>.md` (por ejemplo `doc/MEMORIA_NIVEL3_grupo07.md`). Así se distingue inequívocamente del resto de ficheros de `doc/` (`ARQUITECTURA.md`, `PROTOCOLO_A2A.md`, `AGENTES_A2A.md`, …) que son **material de referencia común** del proyecto, no la memoria del grupo.

2. **Hacer el merge final** de cada rama personal `doc-nombre-apellido` sobre `documentacion-nivel3` y dejar esa rama como la versión definitiva de la entrega:
   ```bash
   git checkout documentacion-nivel3
   git pull grupo documentacion-nivel3
   # merge de cada rama personal pendiente
   git merge doc-nombre-apellido1
   git merge doc-nombre-apellido2
   git merge doc-nombre-apellido3
   git merge doc-nombre-apellido4
   git push grupo documentacion-nivel3
   ```

3. Si se ha abordado la implementación, asegurar también que `desarrollo-nivel3` contiene la versión correspondiente y que sus pruebas pasan.

4. **Etiquetar la entrega** sobre `main`:
   ```bash
   git checkout main
   git pull grupo main
   git merge documentacion-nivel3
   git tag -a entrega-nivel3 -m "Entrega Nivel 3 — Villa Olivar"
   git push grupo main --tags
   ```

5. **Subir a PLATEA** un PDF con: nombres de los miembros, grupo, enlace al **repositorio del grupo en el GitLab de la asignatura** y declaración del alcance implementado (ningún hito si sólo memoria, o hasta qué hito en `desarrollo-nivel3` si se ha implementado).

### 6.1. Presentación final

Cada grupo realiza una **presentación de 3-4 minutos** que cubra el proyecto en su conjunto:

- Arquitectura del sistema en los tres niveles y decisiones de diseño propias.
- Mapeo conceptual FIPA ↔ MCP ↔ A2A aplicado al escenario de Villa Olivar.
- Si se ha implementado: demostración del sistema en funcionamiento sobre el alcance alcanzado.
- Lecciones aprendidas a lo largo de la asignatura.

---

*Sistemas Multiagente — Grado en Ingeniería Informática — Universidad de Jaén — Curso 2025-2026*
