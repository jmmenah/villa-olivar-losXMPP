# Diseño inicial del agente supervisor del profesor

**Agente:** `profesor_emergencias@<dominio_xmpp>`

**Proyecto:** Villa Olivar — Nivel 2 (SPADE-LLM + ADK)

**Asignatura:** Sistemas Multiagente — Grado en Ingeniería Informática

**Universidad de Jaén — Departamento de Informática**

**Curso:** 2025-2026

**Rama de desarrollo:** `agente-profesor-emergencias`

**Fecha:** 2026-04-14

---

## 1. Propósito del documento

Este documento recoge el **diseño inicial** del agente supervisor que el profesor
desarrolla para evaluar los sistemas multiagente entregados por los grupos en el
Nivel 2. No es una guía de implementación cerrada: es la referencia de partida a
partir de la cual se irán tomando decisiones concretas. Su objetivo es fijar los
conceptos fundamentales (propósito, contrato de interfaz, protocolos y ciclo de
vida del seguimiento de un incidente) antes de escribir la primera línea de código.

El documento se acompaña de cuatro gráficos SVG en `docs/agente_profesor/imagenes/`
que ilustran los conceptos clave desde distintos puntos de vista.

---

## 2. Papel del agente en el sistema

El agente `profesor_emergencias` es un **agente externo al grupo** que actúa como
banco de pruebas. Su función es inyectar incidentes a los grupos, consultar el
estado de sus agentes y recoger los informes de resolución para evaluar la
calidad del sistema entregado.

![Topología del sistema](imagenes/topologia_sistema.svg)

La topología muestra tres ideas importantes:

1. **El supervisor es único**, mientras que los grupos son múltiples. Cada grupo
   despliega los cinco agentes habituales (Centralita, Bomberos, Sanitario,
   Policía, Servicios Municipales) con su sufijo identificador.
2. **El protocolo de inyección de incidentes** tiene como único destinatario a la
   Centralita del grupo. Es la Centralita quien coordina a los especialistas y
   devuelve el informe final (flechas continuas).
3. **El protocolo de consulta de estado** puede dirigirse a cualquier agente del
   sistema: tanto a la Centralita como a cualquier especialista (flechas
   discontinuas).

---

## 3. Principios rectores del diseño

Estos son los compromisos arquitectónicos que guían las decisiones posteriores.
Cada uno lleva una breve justificación.

### 3.1. Determinista, sin LLM

El supervisor es un agente **SPADE puro**, no un `LLMAgent`. No razona con un
modelo de lenguaje ni invoca herramientas ADK. Toda su lógica es explícita:
código Python clásico con variables de control, sin «inteligencia» adicional.

**Razón:** un evaluador debe ser reproducible. Si el supervisor delegase
decisiones a un LLM, dos ejecuciones sobre el mismo sistema podrían dar notas
distintas. El Nivel 2 deja claro que el supervisor «habla FIPA-ACL estándar»
(README §7); esa cláusula se interpreta aquí como ausencia total de LLM en el
supervisor.

### 3.2. Interfaz estable basada en la ontología compartida

El supervisor habla únicamente en los términos definidos por
`ontologia/modelos_compartidos.py`. Los grupos reciben ese fichero como
**solo lectura** (README §5 y §6.6). Esto garantiza que cualquier evolución del
supervisor sea retrocompatible: si los grupos respetan los modelos Pydantic, no
necesitan cambios.

### 3.3. Aislado en su propia rama

El código del supervisor vive en la rama `agente-profesor-emergencias`, no en
`desarrollo-nivel2`. Esto impide que el trabajo del profesor «contamine» el código
base que los grupos consumen y hace explícito qué ficheros son del grupo y
cuáles del profesor.

### 3.4. Observable y trazable

Toda interacción se registra con marca temporal, grupo, identificador de
incidente y latencia observada. El resultado final de cada seguimiento es un
veredicto objetivo sobre el comportamiento del grupo frente al protocolo.

### 3.5. Configurable sin tocar código

Siguiendo la regla de la asignatura, los JIDs objetivo, los tiempos de espera,
el conjunto de escenarios a inyectar y el perfil XMPP se leen de `config.yaml` (o
de un fichero separado `config_profesor.yaml` específico del supervisor). No hay
URLs, puertos ni JIDs literales en el código fuente.

---

## 4. Contrato de interfaz: performativas y modelos

La interfaz pública del supervisor se reduce a **dos protocolos FIPA-ACL** y
**cinco modelos Pydantic**. Los modelos ya existen en el proyecto del grupo y no
se deben modificar.

| Modelo (`ontologia/modelos_compartidos.py`) | Origen        | Destino         | Performativa |
|---------------------------------------------|---------------|-----------------|--------------|
| `DatosEmergencia`                           | Supervisor    | Centralita      | `request`    |
| `RespuestaAgente`                           | Especialista  | Centralita      | `inform`     |
| `InformeResolucion`                         | Centralita    | Supervisor      | `inform`     |
| `ConsultaEstado`                            | Supervisor    | Cualquier agente| `query-ref`  |
| `EstadoAgente`                              | Cualquiera    | Supervisor      | `inform`     |

Los modelos `DatosEmergencia`, `InformeResolucion`, `ConsultaEstado` y
`EstadoAgente` son los únicos que intervienen directamente en la comunicación
supervisor ↔ grupo. El modelo `RespuestaAgente` es interno al grupo (se usa en la
coordinación Centralita ↔ especialistas) y el supervisor no lo manipula.

---

## 5. Protocolo 1: inyección de incidentes

Es el protocolo principal. El supervisor envía un incidente a la Centralita del
grupo, recibe una confirmación inmediata y espera un informe de resolución final.

![Protocolo de inyección de incidentes](imagenes/protocolo_inyeccion.svg)

### 5.1. Mensajes en orden

1. **Supervisor → Centralita** — Performativa `request`. El cuerpo es un objeto
   `DatosEmergencia` serializado como JSON. Debe incluir `id_emergencia` único
   generado por el supervisor y la marca temporal de envío.
2. **Centralita → Supervisor** — Performativa `agree`. Es una confirmación
   rápida de recepción. No obliga a ningún modelo Pydantic concreto; basta con
   que llegue antes del tiempo de espera configurado.
3. **Centralita ↔ especialistas** — Coordinación interna del grupo. El
   supervisor **no observa** este tramo; se incluye en el gráfico solo como
   contexto.
4. **Centralita → Supervisor** — Performativa `inform`. El cuerpo es un
   `InformeResolucion` serializado como JSON. Debe llevar el mismo
   `id_emergencia` recibido en el paso 1.

### 5.2. Identificación y correlación

El supervisor genera el `id_emergencia` con `uuid4` y lo guarda en su estado
interno. El emparejamiento del informe final (`inform`) con el `request`
original se hace por este identificador. Como refuerzo, se puede usar el
metadato `conversation-id` de FIPA-ACL con el mismo valor: SPADE lo propaga
automáticamente si el grupo usa `reply_to()`.

### 5.3. Tiempos de espera

- **`timeout_agree`** (por defecto 5 s) — Si la Centralita no confirma en este
  plazo, el seguimiento pasa a estado `TIMEOUT` (ver §7).
- **`timeout_informe`** (por defecto 180 s) — Tiempo máximo entre recibir el
  `agree` y recibir el `inform` con el informe final. El valor es generoso
  porque la coordinación interna del grupo incluye invocaciones al LLM, que
  son impredecibles: con los modelos que usan los alumnos (Ollama local, gama
  3B–8B) una secuencia de varias llamadas puede acumular fácilmente decenas
  de segundos.

Ambos valores se leen de configuración. Los `180 s` son un punto de partida
holgado para no penalizar a un grupo solo porque su LLM esté lento; se
ajustarán cuando se disponga de medidas reales.

---

## 6. Protocolo 2: consulta de estado

Es un protocolo auxiliar de un solo ida y vuelta. Permite al supervisor
comprobar si un agente concreto está operativo y qué está haciendo en ese
momento.

![Protocolo de consulta de estado](imagenes/protocolo_consulta_estado.svg)

### 6.1. Mensajes en orden

1. **Supervisor → Agente** — Performativa `query-ref`. El cuerpo es un objeto
   `ConsultaEstado` serializado como JSON.
2. **Agente → Supervisor** — Performativa `inform`. El cuerpo es un objeto
   `EstadoAgente` serializado como JSON.

El destinatario puede ser cualquier agente del sistema, no solo la Centralita.
El README indica (§7) que el comportamiento de respuesta se implementa una sola
vez en la clase base `AgenteVillaOlivarLLM` y lo heredan los cinco agentes del
grupo; el supervisor puede asumir que ese comportamiento existe.

### 6.2. Usos previstos

- **Comprobación de vida (*liveness*)** antes de inyectar un incidente.
- **Sondeo durante un incidente**, para verificar que los especialistas pasan
  por los estados esperados (`en_camino`, `en_escena`, `actuando`, `finalizado`)
  mientras la Centralita coordina.
- **Diagnóstico post-mortem**, si el informe final nunca llega.

---

## 7. Ciclo de vida del seguimiento de un incidente

Cada vez que el supervisor inyecta un incidente, crea internamente una instancia
de seguimiento (*tracker*) que avanza por el autómata de la figura siguiente.

![Ciclo de vida del seguimiento](imagenes/ciclo_vida_seguimiento.svg)

| Estado       | Significado                                                      | Tipo           |
|--------------|------------------------------------------------------------------|----------------|
| `PREPARADO`  | El `DatosEmergencia` está construido, aún no se ha enviado.      | Transitorio    |
| `ENVIADO`    | El `request` se ha enviado, se espera el `agree`.                | Transitorio    |
| `ACEPTADO`   | El `agree` llegó a tiempo; se espera el `InformeResolucion`.     | Transitorio    |
| `RESUELTO`   | Llegó un `InformeResolucion` parseable.                          | Terminal — OK  |
| `RECHAZADO`  | La Centralita respondió `refuse` o `not-understood`.             | Terminal — KO  |
| `TIMEOUT`    | Se agotó `timeout_agree` o `timeout_informe` sin respuesta.      | Terminal — KO  |
| `FALLIDO`    | Llegó un `inform`, pero el cuerpo no es un `InformeResolucion`   | Terminal — KO  |
|              | válido según `model_validate_json()`.                            |                |

El autómata es determinista y local a cada incidente: dos incidentes inyectados
a la vez avanzan en paralelo sin interferir. El supervisor mantiene un
diccionario `seguimientos: dict[str, Seguimiento]` indexado por `id_emergencia`.

---

## 8. Arquitectura interna del agente

El supervisor se organiza en **tres comportamientos** (*behaviours*) SPADE, más
una pequeña capa de estado y otra de configuración. El objetivo es aislar cada
responsabilidad para que se pueda probar por separado.

### 8.1. Capas

1. **Configuración** — Lectura del YAML, validación de JIDs objetivo, carga del
   catálogo de escenarios a inyectar.
2. **Estado** — El diccionario de seguimientos en curso, el registro histórico
   de resultados y un contador para `id_emergencia` (solo para informes
   legibles; el identificador real es un UUID).
3. **Comportamientos SPADE** — Descritos a continuación.

### 8.2. Comportamientos propuestos

- **`InyectorIncidentesBehaviour`** (`PeriodicBehaviour`) — Cada cierto intervalo
  selecciona un escenario del catálogo, construye el `DatosEmergencia`, abre un
  nuevo seguimiento en estado `PREPARADO` y envía el `request` a la Centralita
  de un grupo. Al enviar, transiciona a `ENVIADO`.

- **`ReceptorRespuestasBehaviour`** (`CyclicBehaviour`) — Escucha todos los
  mensajes entrantes con una plantilla FIPA-ACL amplia, los correlaciona por
  `conversation-id` o `id_emergencia`, y avanza el autómata del seguimiento
  correspondiente. Gestiona los tres tipos de mensaje entrantes:
  - `agree` → transición a `ACEPTADO`.
  - `refuse` / `not-understood` → transición a `RECHAZADO`.
  - `inform` con `InformeResolucion` válido → transición a `RESUELTO`.
  - `inform` con cuerpo inválido → transición a `FALLIDO`.

- **`VigilanteTimeoutsBehaviour`** (`PeriodicBehaviour` ligero, cada 1 s) —
  Revisa los seguimientos en estados transitorios. Si han excedido
  `timeout_agree` o `timeout_informe`, los transiciona a `TIMEOUT` y cierra el
  seguimiento.

- **`SondeoEstadoBehaviour`** (`PeriodicBehaviour`, opcional) — Lanza consultas
  de estado (`query-ref`) a los agentes del grupo y almacena las respuestas.
  Este comportamiento es independiente del ciclo de inyección; se puede
  habilitar o deshabilitar desde la configuración.

La respuesta a un `query-ref` la envía cualquier agente del grupo (definido en su
clase base), no el supervisor. El supervisor solo emite la consulta y recoge la
respuesta.

---

## 9. Estructura de ficheros propuesta

Toda la código del supervisor se sitúa en un paquete `agente_profesor/` separado
del código del grupo, dentro de la rama `agente-profesor-emergencias`.

```
agente_profesor/
├── __init__.py
├── agente_supervisor.py ············· Clase SupervisorEmergencias(Agent)
├── seguimientos.py ·················· dataclass Seguimiento + estados
├── escenarios.py ···················· Catálogo de DatosEmergencia de prueba
├── config_profesor.yaml ············· Configuración específica del supervisor
├── comportamientos/
│   ├── __init__.py
│   ├── inyector.py ·················· InyectorIncidentesBehaviour
│   ├── receptor.py ·················· ReceptorRespuestasBehaviour
│   ├── vigilante.py ················· VigilanteTimeoutsBehaviour
│   └── sondeo.py ···················· SondeoEstadoBehaviour (opcional)
└── tests/
    ├── __init__.py
    ├── test_seguimientos.py ········· Pruebas del autómata (puras)
    ├── test_parseo_respuestas.py ···· Pruebas de parseo Pydantic
    └── test_supervisor_integracion.py Pruebas con Prosody local (marcadas)

docs/agente_profesor/
├── diseno_inicial.md ················ Este documento
└── imagenes/
    ├── topologia_sistema.svg
    ├── protocolo_inyeccion.svg
    ├── protocolo_consulta_estado.svg
    └── ciclo_vida_seguimiento.svg
```

Las pruebas se separan en dos niveles:

- **Puras** (`test_seguimientos.py`, `test_parseo_respuestas.py`)
  — No requieren servidor XMPP ni red. Se ejecutan siempre.
- **Integración** (`test_supervisor_integracion.py`) — Arrancan
  Prosody en Docker y uno o dos agentes ficticios que simulan un
  grupo. Se marcan con `@pytest.mark.integration` para poder
  excluirlas cuando no hay Docker.

---

## 10. Decisiones abiertas

Las siguientes cuestiones quedan intencionadamente sin resolver en este
documento inicial. Se decidirán durante la implementación o después de las
primeras ejecuciones reales.

1. **Orquestación de múltiples grupos en paralelo.** ¿El supervisor
   inyecta a todos los grupos por rotación cíclica (*round-robin*),
   por lotes, o permite inyecciones simultáneas con control de
   contención? La primera versión usará rotación cíclica simple para
   simplificar el diagnóstico.

2. **Persistencia de los resultados.** ¿Se vuelcan los seguimientos cerrados a
   un fichero JSON, a una base de datos SQLite o a un simple CSV? Un fichero
   JSON por sesión de ejecución es suficiente para el primer iteración.

3. **Cobertura del catálogo de escenarios.** La ontología define seis tipos de
   emergencia (`incendio`, `derrame_quimico`, `accidente_trafico`, `inundacion`,
   `derrumbe`, `otro`). El catálogo inicial cubrirá al menos dos por cada tipo
   para poder verificar el Hito 5 del Nivel 2 (README §9).

4. **Política frente a respuestas mal formadas.** Cuando llegue un `inform` no
   parseable, el estado `FALLIDO` registra el cuerpo original. Queda
   por decidir si además se envía al grupo una `not-understood` (útil
   pedagógicamente) o se limita a anotar el fallo en el registro
   cronológico (*log*) (más neutro como banco de pruebas).

5. **Modo de ejecución de las consultas de estado.** La versión inicial deja el
   sondeo como comportamiento opcional, desactivado por defecto, para evitar
   introducir carga extra sobre los grupos durante la corrección.

---

## 11. Relación con el trabajo del grupo

Aunque el código del supervisor vive en una rama separada, su diseño afecta de
manera directa al trabajo de los grupos. Conviene recordar dos puntos clave del
README del Nivel 2 (§7):

- Los agentes del grupo **no necesitan nada especial** para hablar con el
  supervisor. Basta con respetar los modelos Pydantic compartidos y las
  performativas FIPA-ACL estándar.
- El comportamiento de respuesta a `ConsultaEstado` se implementa en la clase
  base `AgenteVillaOlivarLLM`, por lo que todos los agentes del grupo lo
  heredan automáticamente.

En otras palabras: si un grupo sigue la guía del Nivel 2 y mantiene la ontología
compartida intacta, su sistema será compatible con el supervisor por
construcción. El supervisor **no es un adversario**: es un banco de pruebas
previsible cuyo contrato está publicado.

---

## 12. Próximos pasos

1. Implementar `seguimientos.py` con el autómata de la figura 4 y
   sus pruebas puras. Es la pieza central y no depende de SPADE.
2. Definir `config_profesor.yaml` con un único grupo de prueba y un escenario
   inicial (`derrame_quimico`).
3. Implementar `SupervisorEmergencias` con los comportamientos `Inyector`,
   `Receptor` y `Vigilante`. Dejar el `SondeoEstado` para una segunda iteración.
4. Crear una prueba de integración con un grupo ficticio simulado, arrancada sobre
   el Prosody local del `docker-compose.yml` del proyecto.
5. Revisar el documento tras la primera ejecución real y consolidar las
   decisiones abiertas de la sección §10.

---

*Documento inicial del agente supervisor — Villa Olivar — Nivel 2*
