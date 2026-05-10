# Actividad — Proyecto integrador Nivel 3 (Villa Olivar)

*Descripción para publicar en Platea (Moodle) como descripción de la
actividad de desarrollo.*

---

## 1. Descripción de la actividad

El proyecto integrador del **Nivel 3** consiste en evolucionar el
sistema multiagente Villa Olivar desarrollado en los Niveles 1 y 2
hacia una arquitectura **A2A (Agent-to-Agent)** que sustituye al bus
XMPP utilizado en niveles previos. Cada grupo desarrolla los cinco
agentes del sistema —Centralita 112, Bomberos, Sanitario, Policía y
Servicios Municipales— y los integra en una infraestructura de
servidores HTTP federada con el resto de grupos a través del
**registro central** alojado en `sinbad2.ujaen.es`.

El criterio de evaluación, los hitos asociados a cada calificación y
las pruebas que se ejecutarán durante la sesión de evaluación se
detallan en el documento **`doc/HITOS_EVALUACION.md`** del repositorio
del grupo. Esa referencia es de lectura obligatoria antes de iniciar
el desarrollo.

---

## 2. Condiciones de la rama de trabajo

### 2.1. Rama principal de desarrollo

- Todo el desarrollo se realiza en la rama **`desarrollo-nivel3`** del
  repositorio GitLab del grupo.
- La rama parte de la versión final del Nivel 2 y se mantiene activa
  hasta el día de la sesión de evaluación.
- Ningún miembro del grupo trabaja directamente sobre `main` para esta
  actividad.

### 2.2. Ramas auxiliares por integrante

- Cada integrante trabaja en **ramas personales** derivadas de
  `desarrollo-nivel3`, con el patrón de nombre:
  `nivel3/<nombre-integrante>/<descripcion-corta-tarea>`.
- La integración de una rama personal a `desarrollo-nivel3` se realiza
  mediante *merge request* (solicitud de fusión) en GitLab,
  **revisado por al menos otro miembro del grupo** distinto del autor.
- Una rama personal no debe acumular más de unos pocos días de trabajo
  sin integrarse, para evitar conflictos de fusión costosos.

### 2.3. Integración de la rama del profesor

- El profesor publica en el repositorio una rama
  **`evaluacion-profesor`** con un conjunto de pruebas y los modelos
  Pydantic que el coordinador externo emplea durante la sesión de
  evaluación. Esta rama corresponde al **25% de la batería automática**
  descrito en § 1 de `doc/HITOS_EVALUACION.md`.
- Cada grupo debe **fusionar** (no copiar manualmente) la rama
  `evaluacion-profesor` en su `desarrollo-nivel3` y conseguir que las
  pruebas integradas pasen sobre su implementación.
- No se aceptan modificaciones del contenido de las pruebas del
  profesor: el grupo adapta su implementación a ese contrato, no al
  revés.
- La rama del profesor se publica en la **última sesión de prácticas**
  de la asignatura. A partir de ese momento, el grupo dispone del tiempo
  restante hasta la entrega para fusionarla y conseguir que las pruebas
  integradas pasen sobre su implementación.

### 2.4. Convenciones de commit

- Mensajes de commit redactados en **español**, en imperativo y
  describiendo el *qué* del cambio.
- Sin líneas de coautoría automática (`Co-Authored-By:`).
- *Commits* atómicos: cada uno representa una unidad de cambio
  comprensible y revisable.

---

## 3. Organización del trabajo en equipo

### 3.1. Reparto de responsabilidades

El **reparto concreto del trabajo es responsabilidad de cada grupo**:
el grupo decide cómo organizarse y debe documentar en la memoria quién
ha asumido cada parte. La única exigencia es que **todos los miembros
del grupo realicen aportaciones equilibradas** tanto en cantidad de
trabajo como en variedad de tareas (código, pruebas, documentación,
depuración, integración).

A modo de *orientación*, se ofrece la siguiente distribución de
referencia para un grupo de cinco integrantes. No es prescriptiva:
cada grupo puede adoptarla, modificarla o sustituirla por completo
siempre que se respete el principio de equilibrio:

| Rol del agente | Responsable principal (sugerencia) | Apoyo (sugerencia) |
|----------------|------------------------------------|--------------------|
| Centralita 112 | Integrante 1 | Todo el grupo (revisión cruzada) |
| Bomberos | Integrante 2 | Integrante 4 |
| Sanitario | Integrante 3 | Integrante 5 |
| Policía | Integrante 4 | Integrante 2 |
| Servicios Municipales | Integrante 5 | Integrante 3 |

La **Centralita** conviene que sea responsabilidad compartida del
grupo, ya que orquesta al resto de agentes y es la única entrada
pública obligatoria, por lo que sus decisiones de diseño afectan a
todos los demás roles.

Sea cual sea el reparto adoptado, en la memoria del proyecto debe
constar de forma explícita qué partes ha desarrollado cada integrante
y cómo se ha verificado el equilibrio de las aportaciones.

### 3.2. Decisión de visibilidad

La elección de los **dos especialistas públicos** (frente a los dos
privados) se acuerda al comienzo del proyecto, se justifica en la
memoria y se refleja en `config.yaml`. Esta decisión condiciona los
escenarios de despliegue y la forma en que el grupo participa en la
modalidad B (cooperación entre grupos) descrita en § 2.3 de
`doc/HITOS_EVALUACION.md`.

### 3.3. Revisión cruzada y trazabilidad

- Toda integración a `desarrollo-nivel3` requiere **al menos una
  revisión** por un miembro del grupo distinto del autor del cambio.
- El uso de *issues* y *merge requests* en GitLab es la herramienta
  preferida para mantener la trazabilidad de las decisiones de diseño
  y de los problemas detectados.
- Cada hito alcanzado se marca con una etiqueta Git (`tag`) en el
  repositorio: `nivel3-hito-1`, `nivel3-hito-2`, …, `nivel3-hito-6`.
  Estas etiquetas permiten al grupo y al profesor reconstruir el
  progreso.

### 3.4. Bitácora del proyecto

Se mantiene una bitácora bajo `doc/BITACORA.md` con entradas datadas
que registren:

- Decisiones técnicas relevantes y su justificación.
- Bloqueos encontrados y cómo se resolvieron.
- Reparto de tareas en cada periodo del desarrollo.

La bitácora forma parte del material valorado en el apartado de
calidad de la documentación.

---

## 4. Entrega en GitLab

El día establecido como cierre del desarrollo, la rama
`desarrollo-nivel3` debe contener todo lo siguiente:

- [ ] **`config.yaml`** y **`agents.yaml`** declarando el perfil LLM
  activo, los agentes operativos, la visibilidad de los cinco roles
  (públicos vs privados) y la URL del registro central.
- [ ] **`main.py`**: lanzador centralizado del sistema.
- [ ] **`requirements.txt`** con las dependencias actualizadas para el
  Nivel 3.
- [ ] Código fuente bajo **`src/`**, organizado en las capas
  `logica/`, `herramientas/` y `agentes/`.
- [ ] Pruebas bajo **`tests/`**, separadas en **unitarias**, **de
  integración** y **de despliegue** según se describe en § 3 de
  `doc/HITOS_EVALUACION.md`.
- [ ] **`doc/`** con la documentación: arquitectura del sistema,
  decisión de visibilidad, mapeo FIPA ↔ A2A, README de ejecución y
  bitácora.
- [ ] **`README.md`** con instrucciones reproducibles para arrancar el
  sistema en los ordenadores del aula con el perfil Gemini activo y
  para conmutar al perfil de respaldo Ollama servidor.
- [ ] La rama `evaluacion-profesor` **ya fusionada** en
  `desarrollo-nivel3`, con todas sus pruebas en verde sobre la
  implementación del grupo.
- [ ] **Etiqueta Git** `entrega-nivel3` apuntando al commit final que
  el grupo presenta a evaluación.

---

## 5. Entrega en Platea

A través de la actividad de Platea, cada grupo entrega:

1. **Enlace al repositorio GitLab** del grupo, indicando explícitamente:
   - URL del repositorio.
   - Nombre de la rama (`desarrollo-nivel3`).
   - Etiqueta de entrega (`entrega-nivel3`).
2. **Memoria del proyecto** en formato **PDF** que incluya:
   - Composición del grupo y reparto de responsabilidades.
   - Justificación de la **decisión de visibilidad** (qué dos
     especialistas son públicos y por qué).
   - Justificación de las decisiones técnicas relevantes: criterio de
     selección en Contract Net (red de contratos), mecanismo de
     invocación de los agentes privados, perfil LLM elegido.
   - Diagramas de arquitectura, despliegue y secuencia de un escenario
     completo.
   - Hito alcanzado al cierre del desarrollo y resumen de las pruebas
     superadas.
   - Lecciones aprendidas y propuestas de mejora.
3. **Direcciones declaradas para la sesión de evaluación**: tabla
   `IP:puerto` de los tres agentes públicos del grupo, indicando
   también el ordenador del aula sobre el que se ejecutarán. Esta
   información permite al profesor comprobar el alta de los agentes
   en el registro central antes de la sesión.

La entrega en Platea cierra en la fecha indicada en el calendario de
la asignatura. La **sesión de evaluación** se realiza en los
**ordenadores del aula** con el perfil Gemini activo y siguiendo el
procedimiento descrito en § 2 de `doc/HITOS_EVALUACION.md`.

---

## 6. Sistema de evaluación

La evaluación del proyecto integrador Nivel 3 se rige por el documento
**`doc/HITOS_EVALUACION.md`** del repositorio del grupo. Resumen de
los componentes:

| Componente | Peso interno |
|------------|--------------|
| Batería automática de pruebas | 70% |
| &nbsp;&nbsp;&nbsp;&nbsp;· Pruebas redactadas por el grupo | 25% |
| &nbsp;&nbsp;&nbsp;&nbsp;· Pruebas integradas desde la rama del profesor | 25% |
| &nbsp;&nbsp;&nbsp;&nbsp;· Pruebas no anunciadas el día de la evaluación | 20% |
| Calidad de código y documentación | 20% |
| Presentación e innovación | 10% |

La progresión de hitos y los escenarios concretos a verificar para
cada calificación se describen en § 3 de ese mismo documento.

---

## 7. Resumen de plazos

| Hito del calendario | Acción del grupo |
|---------------------|------------------|
| Inicio de la actividad | Crear la rama `desarrollo-nivel3` a partir del último commit del Nivel 2. |
| Última sesión de prácticas de la asignatura: publicación de `evaluacion-profesor` | Fusionar la rama del profesor y comenzar a integrar sus pruebas en el tiempo restante hasta la entrega. |
| Cierre de la entrega en Platea | Etiqueta `entrega-nivel3` creada, memoria subida y direcciones declaradas. |
| Sesión de evaluación en el aula | Sistema arrancado en el ordenador del aula con perfil Gemini activo y agentes públicos registrados en `sinbad2.ujaen.es`. |

Las fechas concretas se publican en el calendario de la asignatura en
Platea.

---

*Actividad de desarrollo — Proyecto Villa Olivar — Nivel 3 — Sistemas
Multiagente — Universidad de Jaén*
