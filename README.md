# Práctica Voluntaria en Equipo — Nivel 1

## Coordinación de Emergencias en Villa Olivar (SPADE)

**Asignatura:** Sistemas Multiagente — Grado en Ingeniería Informática  
**Universidad de Jaén — Departamento de Informática**  
**Curso:** 2025-2026  
**Nivel:** 1 — Agentes FIPA con SPADE  
**Modalidad:** Grupal (2 a 4 personas) · Voluntaria

[![License: GPL v3](https://img.shields.io/badge/License-GPLv3-blue.svg)](https://www.gnu.org/licenses/gpl-3.0)
---

## 1. Descripción general

En esta práctica el grupo implementa de forma colaborativa el sistema multiagente completo de coordinación de emergencias de Villa Olivar. El sistema se compone de **cinco agentes**: la Centralita 112, Bomberos, Sanitario, Policía y Servicios Municipales. Todos los grupos, independientemente de su tamaño, deben implementar los cinco agentes, ya que esta práctica es el punto de partida de la práctica final (Nivel 2) donde todos ellos deberán estar operativos. En esta práctica solo es necesario ejecutar **una instancia de cada agente**; el reparto del trabajo de desarrollo entre los miembros del grupo es una decisión interna del equipo.

Los agentes se comunican mediante mensajes FIPA-ACL sobre la plataforma SPADE, comparten una ontología definida por el grupo como esquema JSON, y se descubren mutuamente mediante el mecanismo que el grupo elija (Directory Facilitator propio, presencia XMPP, sala MUC o combinación de varios).

La práctica tiene una restricción arquitectónica deliberada: **la lógica de dominio de cada agente debe residir en un módulo Python independiente, sin dependencias de SPADE**. Esta separación no es caprichosa: en la práctica de Nivel 2 esas mismas funciones se envolverán directamente como herramientas de ADK (`FunctionTool`) o de MCP (`@mcp.tool()`), sin reescribir la lógica. Quien diseñe bien esta separación ahora ahorrará tiempo en la siguiente práctica.

Lo que diferencia la nota no es cuántos agentes se implementan (los cinco son obligatorios), sino la **profundidad de la comunicación, los protocolos utilizados y la calidad del código**. Los hitos de evaluación (sección 7) gradúan esta complejidad desde una comunicación básica entre dos agentes hasta un sistema completo con máquina de estados, interfaz web y pruebas exhaustivas.

**Importante — Esta práctica no requiere documentación de análisis y diseño.** Solo se entrega código funcional, la ontología y las pruebas automatizadas.

---

## 2. Escenario de referencia

El escenario base es el descrito en el documento *Coordinación de Emergencias en Villa Olivar*: un accidente con derrame químico en la Avenida Constitución nº 42 (cisterna de amoniaco, riesgo alto). Este escenario es rico porque involucra a múltiples cuerpos con dependencias cruzadas:

- **Bomberos** necesita que Policía establezca un perímetro antes de actuar en la zona.
- **Sanitario** necesita saber si la zona es segura (información de Bomberos) antes de atender heridos.
- **Policía** necesita la localización exacta (información de Centralita) para desviar el tráfico.
- **Servicios Municipales** corta suministros de gas y agua a petición de Bomberos.

Los grupos pueden definir variantes del escenario (incendio forestal, inundación, accidente de tráfico múltiple) siempre que mantengan la estructura de coordinación entre cuerpos.

---

## 3. Formación de grupos y reparto del trabajo

Los grupos tienen un máximo de 4 componentes. Todos los grupos implementan los **cinco agentes** (Centralita, Bomberos, Sanitario, Policía y Servicios Municipales), ya que la práctica final del Nivel 2 parte de este código. **No existe una correspondencia obligatoria entre miembros del grupo y agentes**: el equipo decide internamente cómo se reparte el trabajo de desarrollo. Por ejemplo, un miembro puede encargarse de la ontología y las pruebas, otro del sistema de descubrimiento, y los restantes de los agentes y la lógica de dominio. Lo importante es que el resultado final funcione como un sistema integrado.

La nota no depende del número de agentes (los cinco son obligatorios) sino de la profundidad de los hitos alcanzados. El tamaño del grupo afecta a la carga de trabajo por persona, no a los requisitos del sistema:

| Tamaño del grupo | Hitos cómodos | Observación |
|------------------|---------------|-------------|
| 2 personas       | Hitos 1-3 (nota hasta 7) | Mayor esfuerzo por persona; llegar a hitos superiores es posible pero exigente |
| 3 personas       | Hitos 1-4 (nota hasta 8) | Reparto equilibrado para cubrir agentes, descubrimiento y pruebas |
| 4 personas       | Hitos 1-6 (nota hasta 10) | Permite cubrir todos los hitos con reparto cómodo |

Cada miembro debe incluir una **cabecera de autoría** en los ficheros en cuyo desarrollo haya participado, siguiendo esta convención:

```python
"""
Agente Bomberos — Villa Olivar (Nivel 1).

Autor(es): Nombre Apellido (usuario@ujaen.es)
Grupo: <denominación del grupo>
"""
```

---

## 4. Flujo de trabajo en equipo con Git

El proyecto se gestiona con Git siguiendo una estrategia de ramas que permite identificar la contribución de cada miembro del equipo y separar las entregas de cada nivel.

### 4.1. Obtención del proyecto y puesta en marcha del repositorio

El proyecto base está publicado en el repositorio de la asignatura en GitLab:

```
https://gitlab.com/ssmmaa/curso2025-26/villa-olivar-nivel1
```

Un miembro del equipo (y solo uno) se encarga de la puesta en marcha inicial del repositorio del grupo. Los pasos son los siguientes:

1. **Clonar el proyecto base** desde GitLab:
   ```bash
   git clone https://gitlab.com/ssmmaa/curso2025-26/villa-olivar-nivel1.git
   cd villa-olivar-nivel1
   ```

2. **Crear un proyecto nuevo** en el servidor GitLab de la asignatura (`suleiman.ujaen.es:8011`) y enlazar el repositorio local con él. El nombre del proyecto debe incluir la denominación del grupo (por ejemplo, `villa-olivar-nivel1-fenix`):
   ```bash
   git remote set-url origin https://suleiman.ujaen.es:8011/<usuario>/villa-olivar-nivel1-<grupo>.git
   git push -u origin main
   ```

3. **Añadir a los compañeros de equipo** como integrantes del proyecto en `suleiman.ujaen.es:8011`, con rol de *Developer* o superior, para que puedan subir sus contribuciones. **No es necesario añadir al profesor**: el profesorado dispone de acceso de administrador en el servidor de la asignatura y puede acceder a todos los repositorios directamente.

4. **Crear la rama de integración** y las ramas personales:
   ```bash
   git checkout -b desarrollo-nivel1
   git push -u origin desarrollo-nivel1
   ```
   A continuación, cada miembro del equipo clona el repositorio del grupo y crea su rama personal a partir de `desarrollo-nivel1` (véase la subsección 4.3).

### 4.2. Estructura de ramas

El repositorio debe organizarse con las siguientes ramas:

```
main
│
├── desarrollo-nivel1 ·················· Rama de integración para la entrega del Nivel 1
│   │
│   ├── nombre-apellido1 ··············· Rama personal del primer miembro
│   ├── nombre-apellido2 ··············· Rama personal del segundo miembro
│   ├── nombre-apellido3 ··············· (si aplica)
│   └── nombre-apellido4 ··············· (si aplica)
│
├── desarrollo-nivel2 ·················· (se creará cuando se abra la entrega del Nivel 2)
│   ├── ...
│
└── desarrollo-nivel3 ·················· (se creará cuando se abra la entrega del Nivel 3)
    ├── ...
```

La rama `main` contiene únicamente versiones estables y entregadas. La rama `desarrollo-nivel1` es la rama de integración donde se fusiona el trabajo de todos los miembros para esta entrega. Cada miembro del equipo trabaja en su rama personal, que parte de `desarrollo-nivel1` y se fusiona de vuelta a ella cuando la funcionalidad está lista. Cuando se abran las prácticas de los niveles 2 y 3, se crearán ramas `desarrollo-nivel2` y `desarrollo-nivel3` respectivamente, de modo que cada entrega queda aislada y no hay riesgo de confusión entre niveles.

### 4.3. Convenio de nombres para las ramas personales

Las ramas personales siguen el formato `nombre-apellido` en minúsculas, sin tildes y separando con guiones. Por ejemplo, un equipo de tres personas tendría las ramas `ana-garcia`, `pedro-lopez` y `maria-ruiz`. Si dos miembros comparten apellido, se añade el segundo apellido para distinguirlos.

### 4.4. Flujo de trabajo diario

El ciclo de trabajo de cada miembro sigue estos pasos:

1. **Actualizar** la rama personal con los últimos cambios integrados en `desarrollo-nivel1`:
   ```bash
   git checkout nombre-apellido
   git pull origin desarrollo-nivel1
   ```

2. **Desarrollar** en la rama personal, haciendo commits que reflejen avances reales en el proyecto (una función implementada, una prueba que pasa, un error corregido). Cada commit debe representar un progreso concreto, no una mera interacción con el repositorio. Los mensajes deben ser descriptivos y estar en español:
   ```bash
   git add logica/logica_bomberos.py
   git commit -m "Implementar función evaluar_riesgo_quimico en lógica de Bomberos"
   ```

3. **Integrar** el trabajo en la rama de nivel cuando la funcionalidad esté completa y las pruebas pasen:
   ```bash
   git checkout desarrollo-nivel1
   git pull origin desarrollo-nivel1
   git merge nombre-apellido
   git push origin desarrollo-nivel1
   ```

4. **Resolver conflictos** de forma conjunta si el merge produce conflictos. Es responsabilidad del miembro que integra asegurar que las pruebas siguen pasando después de la fusión.

### 4.5. Reglas del equipo

Cada miembro hace commits únicamente en su rama personal; nadie hace commits directamente en `desarrollo-nivel1` ni en `main`. La integración en `desarrollo-nivel1` se hace siempre mediante merge desde una rama personal, lo que garantiza que toda contribución queda identificada con su autor. La rama `main` solo se actualiza desde `desarrollo-nivel1` cuando el equipo decide que tiene una versión estable lista para entregar.

### 4.6. Preparación de la entrega

Cuando el equipo considere que el trabajo del Nivel 1 está completo, se fusiona `desarrollo-nivel1` en `main` y se etiqueta la versión:

```bash
git checkout main
git merge desarrollo-nivel1
git tag -a entrega-nivel1 -m "Entrega Nivel 1 — Villa Olivar"
git push origin main --tags
```

Esta etiqueta permite localizar con precisión el estado del código en el momento de la entrega, lo que resulta especialmente útil cuando más adelante se trabaje en los niveles 2 y 3 sobre la misma base de código.

> **Nota importante:** Si el equipo no va a crear la etiqueta `entrega-nivel1`, entonces **no debe fusionar `desarrollo-nivel1` en `main`**. Una rama `main` que contiene código sin etiquetar dificulta la corrección porque no queda claro qué versión es la entregada. En ese caso es preferible dejar `main` intacta: el profesor buscará directamente el último estado de la rama `desarrollo-nivel1` para evaluar el trabajo. En resumen, el merge a `main` solo tiene sentido si va acompañado de su etiqueta; de lo contrario, se complica innecesariamente la tarea de corrección.

---

## 5. Ontología compartida — Esqueleto mínimo obligatorio

Todos los grupos deben definir su ontología en el fichero [`ontologia/esquema_emergencias.json`](ontologia/esquema_emergencias.json). El fichero proporcionado en el proyecto contiene el **esqueleto mínimo obligatorio** con cuatro tipos de mensaje: `alerta_emergencia`, `informe_actuacion`, `solicitud_recurso` y `respuesta_recurso`. Los grupos pueden ampliarlo con campos adicionales, nuevos tipos de mensaje o estructuras más elaboradas, pero deben respetar estos campos base para garantizar una definición común.

El campo `tipo_mensaje` actúa como discriminador: permite que un mismo filtro (`Template`) con la ontología `"emergencias-villa-olivar"` pueda distinguir los distintos tipos de contenido leyendo este campo del cuerpo JSON.

Los grupos pueden (y se les anima a) añadir nuevos tipos de mensaje a las `definitions` para cubrir las necesidades de su escenario particular (por ejemplo, `evaluacion_riesgo`, `parte_heridos`, `cierre_emergencia`).

---

## 6. Estructura de ficheros del proyecto

El proyecto PyCharm se entrega con la siguiente estructura. Los directorios `logica/`, `agentes/`, `descubrimiento/` y `tests/` están vacíos (salvo el `__init__.py`): es el grupo quien los rellena. Los ficheros de configuración, ontología, plantilla del lanzador y ejemplos ya están en su sitio.

```
villa-olivar-nivel1/
│
├── README.md ······························ Este fichero
├── config.yaml ···························· Perfiles XMPP (local / servidor)
├── main.py ································ Lanzador: lee config.yaml, arranca agentes
├── utils.py ······························· Funciones factoría y utilidades comunes
│
├── docs/
│   └── guia_utils_y_test_conexion.md ····· Guía detallada de utils.py y test de conexión
│
├── ontologia/
│   └── esquema_emergencias.json ··········· Esquema JSON de la ontología (esqueleto mínimo)
│
├── logica/ ································ Módulos PUROS (sin dependencias de SPADE)
│   ├── __init__.py                          → Se reutilizan directamente en el Nivel 2
│   ├── logica_centralita.py ··············· Clasificación, despacho, prioridades
│   ├── logica_bomberos.py ················· Evaluación de riesgo, protocolos NBQR
│   ├── logica_sanitario.py ················ Triaje, asignación de ambulancias
│   ├── logica_policia.py ·················· Perímetros, evacuación, desvíos
│   └── logica_municipal.py ················ Cortes de suministro, limpieza
│
├── agentes/ ······························· Agentes SPADE (comportamientos + mensajería)
│   ├── __init__.py
│   ├── agente_centralita.py
│   ├── agente_bomberos.py
│   ├── agente_sanitario.py
│   ├── agente_policia.py
│   └── agente_municipal.py
│
├── descubrimiento/ ························ Sistema de descubrimiento elegido por el grupo
│   ├── __init__.py
│   └── (df.py | presencia.py | muc.py) ··· Según la elección del grupo
│
├── tests/ ································· Pruebas automatizadas con pytest
│   ├── __init__.py
│   ├── test_ontologia.py ·················· Validación del esquema JSON
│   ├── test_logica_centralita.py ·········· Pruebas de lógica pura (sin SPADE)
│   ├── test_logica_bomberos.py
│   ├── test_logica_sanitario.py
│   ├── test_logica_policia.py
│   ├── test_logica_municipal.py
│   ├── test_descubrimiento.py ············· Pruebas del sistema de descubrimiento
│   └── test_integracion.py ················ Pruebas con agentes SPADE reales
│
├── ejemplos/
│   └── traza_ejecucion_referencia.txt ····· Salida de consola esperada (orientativa)
│
└── ejemplos_nivel2/ ······················· Referencia: cómo se reutiliza el código en Nivel 2
    ├── __init__.py
    ├── ejemplo_adk.py ····················· Migración logica/ → FunctionTool de ADK
    └── ejemplo_mcp.py ····················· Migración logica/ → herramienta MCP
```

---

## 7. Sistema de descubrimiento

El grupo elige libremente el mecanismo mediante el cual los agentes se localizan mutuamente. Las tres opciones principales, que se han estudiado en las prácticas del Nivel 1, son:

**Opción A — Directory Facilitator (DF) propio:** Un agente adicional que mantiene un registro de servicios. Los especialistas se registran al arrancar enviando un mensaje con la ontología `"df-register"` y buscan servicios con `"df-search"`. Es la opción más fiel al estándar FIPA.

**Opción B — Presencia XMPP:** Los agentes se suscriben mutuamente a la presencia mediante `self.presence.subscribe()` y reaccionan a los eventos `on_available` / `on_unavailable`. Es la opción más sencilla pero requiere conocer los JID de antemano (pueden leerse de `config.yaml`).

**Opción C — Sala MUC (Multi-User Chat):** Los agentes se unen a una sala compartida (por ejemplo, `emergencias@conference.localhost`) y descubren a los demás ocupantes. Es la opción que ofrece descubrimiento más dinámico sin necesidad de un agente intermediario.

Se admiten combinaciones (por ejemplo, DF para registro de servicios + presencia para detección de caídas). La elección debe justificarse brevemente en un comentario al inicio del módulo correspondiente.

---

## 8. Hitos de evaluación y pruebas automatizadas

Todos los grupos entregan los **cinco agentes** implementados. La nota depende de la profundidad funcional del sistema: cuántos agentes participan activamente en el escenario, qué protocolos se utilizan y con qué calidad se ha desarrollado el código. Cada hito incluye los requisitos funcionales y las **pruebas automatizadas** que el grupo debe implementar. Las pruebas se organizan en **grupos de pruebas** (clases `pytest`) y dentro de cada grupo se enumeran las **pruebas concretas** que deben existir.

Todas las pruebas de los módulos `logica/` son pruebas síncronas estándar de `pytest` (no necesitan servidor XMPP). Las pruebas de agentes SPADE requieren `pytest-asyncio` y un servidor XMPP en ejecución.

La nota final corresponde al hito más alto que se haya completado **íntegramente** (todos los requisitos y todas las pruebas del hito deben pasar).

---

### Hito 1 — Base funcional (nota: 5)

**Requisitos funcionales:**

- Los cinco agentes (Centralita, Bomberos, Sanitario, Policía y Servicios Municipales) están implementados y arrancan sin errores. Los cinco módulos de lógica de dominio (`logica/logica_*.py`) existen con al menos una función pública cada uno.
- De los cinco agentes, al menos **dos se comunican activamente**: la Centralita y un especialista. Los tres agentes restantes arrancan y quedan a la espera (su funcionalidad se activará en hitos posteriores).
- Ontología definida en `esquema_emergencias.json` con al menos los tipos `alerta_emergencia` e `informe_actuacion` del esqueleto mínimo.
- Comunicación FIPA-ACL con las performativas `request` e `inform`.
- Un escenario de emergencia simple ejecutable de principio a fin: la Centralita recibe una alerta, la clasifica, la envía al especialista, y este responde con su actuación.
- Los JID pueden estar escritos directamente en el código en esta fase (el descubrimiento dinámico se exige a partir del hito 2).

**Grupo de pruebas T1: Validación de la ontología**  
Fichero: `tests/test_ontologia.py`

| Prueba | Descripción |
|--------|-------------|
| `test_esquema_es_json_valido` | El fichero `esquema_emergencias.json` se carga sin errores con `json.load()`. |
| `test_esquema_tiene_definiciones_minimas` | El esquema contiene al menos las claves `alerta_emergencia` e `informe_actuacion` dentro de `definitions`. |
| `test_alerta_valida_contra_esquema` | Un mensaje de ejemplo de tipo `alerta_emergencia` con todos los campos obligatorios se valida correctamente contra el esquema usando `jsonschema.validate()`. |
| `test_alerta_sin_campo_obligatorio_falla` | Un mensaje de tipo `alerta_emergencia` al que le falta un campo obligatorio (por ejemplo, `prioridad`) produce un error de validación. |
| `test_informe_valido_contra_esquema` | Un mensaje de ejemplo de tipo `informe_actuacion` con todos los campos obligatorios se valida correctamente. |

**Grupo de pruebas T2: Lógica de la Centralita**  
Fichero: `tests/test_logica_centralita.py`

| Prueba | Descripción |
|--------|-------------|
| `test_clasificar_emergencia_derrame` | La función de clasificación recibe datos de un derrame químico y devuelve prioridad `"alta"` o `"critica"`. |
| `test_clasificar_emergencia_accidente_leve` | La función de clasificación recibe un accidente de tráfico sin heridos y devuelve prioridad `"baja"` o `"media"`. |
| `test_determinar_destinatarios` | Dada una alerta clasificada como `"derrame_quimico"`, la función de despacho devuelve una lista que incluye `"bomberos"` como destinatario. |
| `test_generar_id_emergencia_formato` | El identificador generado sigue el formato `"INC-AAAA-NNN"` (año + número secuencial). |

**Grupo de pruebas T3: Lógica de los especialistas**  
Fichero: `tests/test_logica_<especialista>.py` (un fichero por cada uno de los cuatro especialistas)

| Prueba | Descripción |
|--------|-------------|
| `test_modulo_existe_y_tiene_funcion_publica` | Cada uno de los cuatro módulos (`logica_bomberos.py`, `logica_sanitario.py`, `logica_policia.py`, `logica_municipal.py`) existe y contiene al menos una función pública invocable. |
| `test_procesar_alerta_devuelve_informe` | La función principal del especialista activo recibe los datos de una alerta y devuelve un diccionario con las claves del tipo `informe_actuacion`. |
| `test_procesar_alerta_estado_inicial` | El estado del informe devuelto en la primera actuación es `"recibido"` o `"en_camino"`. |
| `test_procesar_alerta_con_datos_incompletos` | Si faltan datos en la alerta, la función no lanza una excepción no controlada sino que devuelve un informe con estado `"requiere_apoyo"` o similar. |

---

### Hito 2 — Descubrimiento dinámico y segundo especialista (nota: 6)

**Requisitos funcionales (acumulativo, incluye todo lo del hito 1):**

- Sistema de descubrimiento funcional implementado en el directorio `descubrimiento/`.
- Los agentes se localizan dinámicamente: la comunicación operativa no utiliza JID escritos directamente en el código (se obtienen del mecanismo de descubrimiento).
- Al menos **tres agentes participan activamente** en el escenario: la Centralita y dos especialistas.
- El descubrimiento tolera la ausencia de un agente: si un especialista no está disponible, el sistema registra un aviso en el registro de trazas (`logging`) en lugar de detenerse con un error.

**Grupo de pruebas T4: Sistema de descubrimiento**  
Fichero: `tests/test_descubrimiento.py`

| Prueba | Descripción |
|--------|-------------|
| `test_registro_servicio` | Un agente se registra en el sistema de descubrimiento indicando su tipo de servicio (por ejemplo, `"bomberos"`) y el registro se confirma correctamente. |
| `test_busqueda_servicio_existente` | Tras registrar un servicio, una búsqueda por tipo devuelve el JID del agente registrado. |
| `test_busqueda_servicio_inexistente` | Una búsqueda de un tipo de servicio que no está registrado devuelve una lista vacía (no lanza excepción). |
| `test_tolerancia_agente_ausente` | Si se busca un servicio cuyo agente no está conectado, el sistema devuelve una indicación de no disponibilidad sin provocar un error fatal. |

**Grupo de pruebas T5: Segundo especialista activo**  
Fichero: `tests/test_integracion.py` (requiere `pytest-asyncio` y servidor XMPP)

| Prueba | Descripción |
|--------|-------------|
| `test_centralita_despacha_a_dos_especialistas` | La Centralita envía la alerta a dos especialistas distintos y recibe un `informe_actuacion` de cada uno. |
| `test_segundo_especialista_responde` | El segundo especialista recibe la alerta, la procesa con su lógica de dominio y envía una respuesta válida. |

> **Nota sobre las pruebas de descubrimiento:** Dependiendo del mecanismo elegido, estas pruebas pueden ser síncronas (si el DF es un diccionario en memoria) o asíncronas (si usan presencia XMPP o sala MUC). El grupo debe elegir el enfoque de pruebas coherente con su implementación.

---

### Hito 3 — Protocolo completo y tercer especialista (nota: 7)

**Requisitos funcionales (acumulativo):**

- Al menos **cuatro agentes participan activamente**: la Centralita y tres especialistas.
- Protocolo FIPA-Request completo implementado en al menos una interacción: `request` → `agree`/`refuse` → `inform-done`/`failure`.
- Uso de `conversation-id` en los metadatos para correlacionar todos los mensajes de una misma emergencia.
- Ontología ampliada a al menos 4 tipos de mensaje distintos dentro de `definitions`.

**Grupo de pruebas T6: Protocolo FIPA-Request**  
Fichero: `tests/test_integracion.py` (ampliar)

| Prueba | Descripción |
|--------|-------------|
| `test_flujo_request_agree_inform` | La Centralita envía un `request` al especialista, este responde con `agree`, ejecuta la acción y envía `inform-done`. Se verifica que las tres performativas aparecen en la secuencia correcta. |
| `test_flujo_request_refuse` | El especialista recibe un `request` para una acción que no puede ejecutar (por ejemplo, recursos agotados) y responde con `refuse` incluyendo el motivo. |
| `test_conversation_id_consistente` | Todos los mensajes intercambiados durante una misma emergencia comparten el mismo `conversation-id`. |
| `test_tercer_especialista_activo` | El tercer especialista participa en el escenario: recibe alerta, responde con el protocolo FIPA-Request y envía informe. |

**Grupo de pruebas T7: Ontología ampliada**  
Fichero: `tests/test_ontologia.py` (ampliar el grupo T1)

| Prueba | Descripción |
|--------|-------------|
| `test_esquema_tiene_cuatro_tipos` | El esquema JSON contiene al menos 4 definiciones de tipos de mensaje en `definitions`. |
| `test_solicitud_recurso_valida` | Un mensaje de tipo `solicitud_recurso` con todos los campos obligatorios se valida contra el esquema. |
| `test_respuesta_recurso_valida` | Un mensaje de tipo `respuesta_recurso` con todos los campos obligatorios se valida contra el esquema. |

---

### Hito 4 — Los cinco agentes activos y coordinación lateral (nota: 8)

**Requisitos funcionales (acumulativo):**

- **Los cinco agentes participan activamente** en el escenario de emergencia. Este es el hito que garantiza que el sistema está completo y listo para servir de base al Nivel 2.
- Comunicación lateral entre especialistas: no solo Centralita↔Especialista, sino también Especialista↔Especialista (por ejemplo, Bomberos solicita a Policía que establezca un perímetro, o Sanitario pregunta a Bomberos si la zona es segura).
- Escenario de emergencia con al menos 2 fases: notificación inicial (Centralita despacha a todos) y coordinación entre cuerpos (los especialistas se comunican entre sí).
- **Lógica de dominio separada:** todas las funciones de cálculo y decisión están en los módulos `logica/`, sin importaciones de SPADE. Los comportamientos de los agentes en `agentes/` solo orquestan: reciben mensaje, extraen datos, invocan a la lógica, construyen respuesta, envían.

**Grupo de pruebas T8: Cinco agentes activos**  
Fichero: `tests/test_integracion.py` (ampliar)

| Prueba | Descripción |
|--------|-------------|
| `test_cinco_agentes_arrancan` | Los cinco agentes se inician, se registran en el sistema de descubrimiento y están operativos. |
| `test_centralita_despacha_a_cuatro_especialistas` | La Centralita envía la alerta a los cuatro especialistas y recibe al menos un mensaje de respuesta de cada uno. |
| `test_cuarto_especialista_activo` | El cuarto especialista (Servicios Municipales u otro) recibe una solicitud, la procesa y responde correctamente. |

**Grupo de pruebas T9: Comunicación lateral y separación de lógica**  
Fichero: `tests/test_integracion.py` + `tests/test_logica_<especialista>.py`

| Prueba | Descripción |
|--------|-------------|
| `test_solicitud_entre_especialistas` | Un especialista envía una `solicitud_recurso` a otro especialista (sin pasar por la Centralita) y recibe una `respuesta_recurso`. |
| `test_escenario_dos_fases` | Se ejecuta un escenario completo donde: (1) la Centralita despacha la alerta a los especialistas, y (2) al menos dos especialistas se coordinan entre sí. Se verifica que ambas fases se completan. |
| `test_coordinacion_con_dependencia` | Un especialista espera una confirmación de otro antes de cambiar su estado a `"actuando"` (por ejemplo, Sanitario espera a que Bomberos confirme que la zona es segura). |
| `test_modulo_logica_sin_imports_spade` | Se verifica mediante inspección del código fuente (o importación en un entorno sin SPADE) que los módulos `logica_*.py` no contienen `import spade` ni `from spade`. |
| `test_logica_solicitud_perimetro` | La función de lógica de Bomberos genera correctamente una solicitud de perímetro dado un radio de evacuación y una ubicación. |
| `test_logica_evaluacion_zona_segura` | La función de lógica de Sanitario evalúa si una zona es segura a partir de la información recibida de Bomberos (nivel de riesgo + confirmación de neutralización). |

---

### Hito 5 — Máquina de estados y escenario completo (nota: 9)

**Requisitos funcionales (acumulativo):**

- `FSMBehaviour` en al menos un agente (se recomienda la Centralita) para modelar el ciclo de vida completo de una emergencia con estados definidos. Ejemplo de estados para la Centralita: `ESPERA` → `CLASIFICACION` → `DESPACHO` → `SEGUIMIENTO` → `CIERRE`.
- Escenario completo de principio a fin donde los cinco agentes participan en todas las fases: desde la recepción de la alerta hasta el cierre de la emergencia.
- Ontología extendida a al menos 6 tipos de mensaje con documentación del propósito de cada uno en el campo `description` del esquema JSON.

**Grupo de pruebas T10: Máquina de estados**  
Fichero: `tests/test_integracion.py` (ampliar)

| Prueba | Descripción |
|--------|-------------|
| `test_fsm_transicion_espera_a_clasificacion` | El agente con FSM comienza en estado `ESPERA` y transiciona a `CLASIFICACION` al recibir una alerta. |
| `test_fsm_transicion_despacho_a_seguimiento` | Tras despachar la alerta a los especialistas, el agente transiciona al estado `SEGUIMIENTO`. |
| `test_fsm_cierre_emergencia` | Cuando todos los especialistas informan de `estado: "finalizado"`, el agente transiciona al estado `CIERRE`. |
| `test_escenario_completo_cinco_agentes` | Se ejecuta el escenario de emergencia de principio a fin con los cinco agentes y se verifica que la emergencia se cierra correctamente. |

**Grupo de pruebas T11: Ontología completa**  
Fichero: `tests/test_ontologia.py` (ampliar)

| Prueba | Descripción |
|--------|-------------|
| `test_esquema_tiene_seis_tipos` | El esquema contiene al menos 6 definiciones de tipos de mensaje. |
| `test_todos_los_tipos_tienen_descripcion` | Cada definición en el esquema incluye un campo `description` no vacío. |
| `test_todos_los_tipos_tienen_marca_temporal` | Todos los tipos de mensaje incluyen el campo `marca_temporal` como obligatorio. |

---

### Hito 6 — Excelencia: interfaz web de monitorización (nota: 10)

**Requisitos funcionales (acumulativo):**

- Al menos un agente activa la interfaz web de SPADE (`self.web.start(hostname="127.0.0.1", port=10000)`) para poder monitorizar su estado desde el navegador. Se recomienda que sea la Centralita, ya que es el nodo central del sistema.
- La interfaz web muestra información útil: estado actual de la emergencia, agentes conectados, mensajes intercambiados (a través de los datos que SPADE expone automáticamente en su panel web).
- **Pruebas automatizadas (`pytest`) para todos los módulos `logica/`**, con una cobertura que cubra tanto los caminos correctos como los casos límite.
- El código cumple todas las reglas de la asignatura: indicaciones de tipo en parámetros y retorno de todas las funciones, cadenas de documentación en formato Google en todas las clases y funciones públicas, lectura de configuración desde `config.yaml` sin valores escritos directamente en el código, variable de control booleana en lugar de `break` en bucles, y punto de retorno único por función.

**Grupo de pruebas T12: Interfaz web**  
Fichero: `tests/test_integracion.py` (ampliar)

| Prueba | Descripción |
|--------|-------------|
| `test_interfaz_web_arranca` | El agente con interfaz web se inicia correctamente y el puerto configurado responde a una petición HTTP (código de estado 200). |
| `test_interfaz_web_muestra_datos` | La respuesta HTTP de la interfaz web contiene información sobre el agente (nombre, estado o similar). |

**Grupo de pruebas T13: Calidad y cobertura de pruebas**  
Fichero: todos los ficheros `tests/test_logica_*.py`

| Prueba | Descripción |
|--------|-------------|
| `test_cobertura_caminos_correctos` | Cada función pública del módulo `logica/` tiene al menos una prueba que verifica su comportamiento con datos válidos. |
| `test_cobertura_casos_limite` | Cada función pública tiene al menos una prueba de caso límite: datos vacíos, valores fuera de rango, tipos incorrectos. |
| `test_typing_hints_presentes` | Las funciones públicas de los módulos `logica/` incluyen indicaciones de tipo en sus parámetros y en el valor de retorno (verificable por inspección o con `mypy`). |
| `test_docstrings_presentes` | Las funciones y clases públicas incluyen cadena de documentación no vacía (verificable con `__doc__`). |

---

## 9. Tabla resumen: relación entre tamaño del grupo y nota alcanzable

Todos los grupos implementan los cinco agentes. La diferencia está en cuántos hitos se alcanzan, lo que depende del esfuerzo disponible. Esta tabla orienta sobre la carga de trabajo esperada según el tamaño del grupo.

| Tamaño | Nota cómoda | Nota posible con esfuerzo extra | Nota máxima teórica |
|--------|-------------|--------------------------------|---------------------|
| 2 personas | 7 (hitos 1-3) | 8 (si logran que los 5 agentes se coordinen lateralmente) | 10 (requiere completar todos los hitos) |
| 3 personas | 8 (hitos 1-4) | 9 (si un miembro asume la máquina de estados) | 10 |
| 4 personas | 9 (hitos 1-5) | 10 (si completan la interfaz web + pruebas + calidad) | 10 |

**Regla fundamental:** Solo se puede obtener la puntuación máxima (10) realizando todo el trabajo propuesto, independientemente del tamaño real del grupo.

---

## 10. Continuidad con el Nivel 2

Esta práctica está diseñada para que la siguiente (Nivel 2) **parta de este código** en lugar de empezar desde cero. Al completar esta práctica, el grupo dispondrá de los cinco agentes con su lógica de dominio separada, lo que constituye la base directa sobre la que se construirá el sistema con agentes LLM. Los puntos de enganche concretos son los siguientes.

**Los módulos `logica/*.py` se convierten en herramientas del Nivel 2.** Como no dependen de SPADE, se pueden envolver directamente. Los ficheros [`ejemplos_nivel2/ejemplo_adk.py`](ejemplos_nivel2/ejemplo_adk.py) y [`ejemplos_nivel2/ejemplo_mcp.py`](ejemplos_nivel2/ejemplo_mcp.py) muestran exactamente cómo se hace esta migración para la función `evaluar_riesgo()` de Bomberos. Conviene revisar esos ficheros para entender por qué es tan importante que los módulos `logica/` no importen nada de SPADE.

**El esquema JSON de la ontología se reutiliza como esquema de las herramientas MCP**, ya que el Protocolo de Contexto de Modelo usa JSON Schema de forma nativa para validar parámetros de entrada y salida.

**La estructura de `config.yaml` se extiende** añadiendo la sección de perfiles LLM (modelo Ollama, dirección del servidor), manteniendo intactos los perfiles XMPP que ya existen.

**Los agentes SPADE pueden migrar a SPADE-LLM** (añadiendo un proveedor de LLM al agente existente) o reimplementarse como agentes ADK, según la ruta que elija el grupo en el Nivel 2.

---

## 11. Configuración del entorno

### 11.1. Fichero de configuración

La configuración centralizada está en [`config.yaml`](config.yaml). Contiene los perfiles de conexión XMPP (local y servidor) y la definición de los cinco agentes. **Los agentes vienen comentados de inicio**: el primer paso del grupo es descomentar la sección de agentes y sustituir `MIGRUPO` por la denominación que el grupo elija.

Cada grupo elige libremente su denominación: un nombre, un acrónimo o cualquier identificador breve, en minúsculas y sin espacios ni caracteres especiales. Este paso es obligatorio porque todos los grupos comparten el mismo servidor XMPP del laboratorio (`sinbad2.ujaen.es`). Si dos grupos usasen el mismo nombre de usuario, sus agentes entrarían en conflicto. El formato de nombrado es `<rol>_<denominacion>`, de modo que un grupo que se llame «fenix» tendría `centralita_fenix`, `bomberos_fenix`, etc. y sus JID completos serían `centralita_fenix@sinbad2.ujaen.es` en el servidor o `centralita_fenix@localhost` en local.

### 11.2. Módulo de utilidades (`utils.py`)

El fichero [`utils.py`](utils.py) centraliza las funciones comunes que usan tanto `main.py` como los tests: carga de configuración, construcción de JID y funciones factoría para crear y arrancar agentes SPADE de forma correcta. En SPADE 4.x, los parámetros de conexión se reparten entre el constructor del agente (`port`, `verify_security`) y el método `start()` (`auto_register`); las funciones factoría encapsulan esta separación para evitar errores. Consultar la [guía detallada de `utils.py` y el test de conexión](docs/guia_utils_y_test_conexion.md) para más información.

### 11.3. Lanzador principal

El fichero [`main.py`](main.py) es el lanzador del sistema. Lee la configuración, importa dinámicamente las clases de los agentes y los arranca en el servidor XMPP mediante las funciones factoría de `utils.py`. El orden de arranque es aleatorio de forma deliberada (mediante `random.shuffle()`): esto fuerza a que el sistema sea tolerante a la ausencia temporal de cualquier agente. El grupo debe completar la sección marcada con `TODO` para inyectar la emergencia inicial en el sistema.

### 11.4. Test de conexión XMPP

Antes de desarrollar los agentes, se recomienda ejecutar el test de conexión para verificar que el servidor XMPP es alcanzable y que un agente puede registrarse correctamente:

```bash
# Probar contra el servidor de la asignatura
python -m tests.test_conexion_xmpp servidor

# Probar contra localhost (requiere 'spade run' en otra terminal)
python -m tests.test_conexion_xmpp local
```

Consultar la [guía detallada](docs/guia_utils_y_test_conexion.md) para la interpretación de resultados y las opciones disponibles.

### 11.5. Arranque del sistema

```bash
# Terminal 1: Arrancar el servidor XMPP integrado de SPADE
spade run

# Terminal 2: Ejecutar el sistema de agentes
cd villa-olivar-nivel1/
python main.py
```

### 11.6. Ejecución de las pruebas

```bash
# Ejecutar todas las pruebas
cd villa-olivar-nivel1/
pytest tests/ -v

# Ejecutar solo las pruebas de lógica (no necesitan servidor XMPP)
pytest tests/test_logica_*.py tests/test_ontologia.py -v

# Ejecutar solo las pruebas de integración (necesitan servidor XMPP arrancado)
pytest tests/test_integracion.py tests/test_descubrimiento.py -v --timeout=30

# Ver el detalle de las pruebas que fallan
pytest tests/ -v --tb=short
```

---

## 12. Ejemplo de ejecución

El fichero [`ejemplos/traza_ejecucion_referencia.txt`](ejemplos/traza_ejecucion_referencia.txt) contiene la traza de consola esperada para un escenario completo con los cinco agentes. Esta traza es orientativa: los mensajes reales dependerán de la implementación de cada grupo, pero debe servir como referencia del flujo de comunicación que se espera en un sistema bien coordinado.

---

## 13. Entregable y plazo

La entrega se realiza a través de PLATEA, donde habrá una actividad específica con el plazo temporal definido. **Solo un miembro del grupo realiza la entrega**, pero el documento entregado debe identificar a todos los integrantes del equipo.

**Procedimiento de entrega:**

1. Asegurar que la rama `main` del repositorio en `suleiman.ujaen.es:8011` contiene la versión final del proyecto, fusionada desde `desarrollo-nivel1` y etiquetada como se describe en la sección 4.6.
2. Generar la salida de las pruebas y guardarla en el repositorio:
   ```bash
   pytest tests/ -v > resultado_tests.txt 2>&1
   git add resultado_tests.txt
   git commit -m "Añadir resultado de las pruebas automatizadas"
   ```
3. Subir a PLATEA un único fichero **PDF** que contenga:
   - Los **nombres completos y correos institucionales** de todos los miembros del grupo.
   - La **denominación del grupo** (la misma utilizada en los JID de los agentes y en el nombre del repositorio).
   - El **enlace al repositorio** del grupo en `suleiman.ujaen.es:8011` (por ejemplo: `https://suleiman.ujaen.es:8011/usuario/villa-olivar-nivel1-fenix`).

**Contenido obligatorio del repositorio en el momento de la entrega:**

- Todos los ficheros fuente (`.py`) de los directorios `logica/`, `agentes/`, `descubrimiento/` y `tests/`.
- El fichero `ontologia/esquema_emergencias.json`.
- El fichero `config.yaml`.
- El fichero `main.py`.
- El fichero `resultado_tests.txt` con la salida de `pytest tests/ -v`.

**No se requiere:** documentación de análisis, diagramas de diseño ni memoria. El código y las pruebas hablan por sí mismos.

---

## 14. Resumen de grupos de pruebas por hito

| Hito | Nota | Grupos de pruebas | Nº mínimo de pruebas |
|------|------|-------------------|----------------------|
| 1    | 5    | T1 (ontología) + T2 (lógica Centralita) + T3 (lógica especialistas) | 13 |
| 2    | 6    | + T4 (descubrimiento) + T5 (segundo especialista) | 19 |
| 3    | 7    | + T6 (protocolo FIPA-Request) + T7 (ontología ampliada) | 26 |
| 4    | 8    | + T8 (cinco agentes activos) + T9 (comunicación lateral y separación) | 35 |
| 5    | 9    | + T10 (máquina de estados) + T11 (ontología completa) | 42 |
| 6    | 10   | + T12 (interfaz web) + T13 (calidad y cobertura) | 48 |

---

*Sistemas Multiagente — Grado en Ingeniería Informática — Universidad de Jaén — Curso 2025-2026*
