# Contrato del supervisor del profesor

Este documento describe **lo mínimo** que el sistema multiagente del
grupo debe respetar para que el supervisor del profesor lo evalúe
correctamente en el Hito 4. Está dirigido a los grupos: contiene las
performativas FIPA-ACL exactas, los plazos, las cabeceras de los
mensajes y las pruebas que el grupo debe escribir.

> El detalle completo del agente supervisor (motivación, autómata,
> implementación, panel web) lo conserva el profesor en su rama
> interna; aquí solo se publica el **contrato observable**.

---

## 1. Visión general

El supervisor del profesor **es un único agente SPADE**, externo al
grupo, que se conecta al mismo servidor XMPP y se comunica con los
agentes del grupo mediante FIPA-ACL estándar.

Implementa **dos protocolos** y nada más:

1. **Inyección de incidentes** — Único iniciador: el supervisor.
   Único destinatario: la **Centralita** del grupo.
2. **Consulta de estado** — Único iniciador: el supervisor.
   Destinatario: **cualquier agente** del grupo.

Los modelos Pydantic con los datos viajan en
`ontologia/modelos_compartidos.py` (ya disponible en
`desarrollo-nivel2`). Los esquemas JSON equivalentes están en
`ontologia/esquema_supervisor.json`.

Cabeceras FIPA-ACL comunes a ambos protocolos:

| Cabecera         | Valor                                          |
|------------------|------------------------------------------------|
| `language`       | `json-pydantic`                                |
| `ontology`       | `emergencias-villaolivar`                      |
| `protocol`       | `fipa-request` (protocolo 1) o `fipa-query` (protocolo 2) |
| `conversation_id`| Lo fija el supervisor; el grupo lo replica.    |
| `in_reply_to`    | El identificador del mensaje al que se responde. |

El cuerpo de los mensajes viaja **siempre como JSON UTF-8** en el
campo `body` del `Message` de SPADE. El grupo debe interpretarlo
con Pydantic; un cuerpo que no se pueda interpretar (JSON
malformado o campos que no encajan en el modelo) se considera
respuesta inválida.

---

## 2. Protocolo 1 — Inyección de incidentes

Tres mensajes en la frontera supervisor ↔ Centralita, con una fase
intermedia de actuación interna del grupo:

![Protocolo 1: inyección de incidentes](imagenes/contrato_protocolo_inyeccion.svg)

### 2.1. Mensaje (1) — `request` con `DatosEmergencia`

| Cabecera        | Valor                                |
|-----------------|--------------------------------------|
| `performative`  | `request`                            |
| `protocol`      | `fipa-request`                       |
| `to`            | JID de la Centralita del grupo       |
| `sender`        | JID del supervisor                   |
| `conversation_id` | Generado por el supervisor (UUID). |
| `body`          | `DatosEmergencia` serializado a JSON |

Ejemplo de cuerpo:

```json
{
  "tipo_mensaje": "alerta_emergencia",
  "id_emergencia": "2efae4fb-ef5e-5920-989d-957b9a511bff",
  "tipo_emergencia": "incendio",
  "prioridad": "alta",
  "ubicacion": {
    "direccion": "Calle Mayor 14, Villa Olivar",
    "coordenadas": null
  },
  "descripcion": "Humo denso en planta segunda, vecinos evacuados.",
  "marca_temporal": "2026-04-30T17:32:11.142000"
}
```

### 2.2. Mensaje (2) — `agree`

Confirmación inmediata. La Centralita debe enviarla **antes de que
caduque el `timeout_agree` (5 segundos)**.

| Cabecera          | Valor                                |
|-------------------|--------------------------------------|
| `performative`    | `agree`                              |
| `to`              | JID del supervisor                   |
| `conversation_id` | El **mismo** que el del `request`.   |
| `in_reply_to`     | El identificador del `request`.      |
| `body`            | Vacío (`""`).                        |

**Plazo:** ≤ 5 s desde la recepción del `request`.

### 2.3. Mensaje (3) — `inform` con `InformeResolucion`

Tras la actuación interna, la Centralita envía el informe final.

| Cabecera          | Valor                                  |
|-------------------|----------------------------------------|
| `performative`    | `inform`                               |
| `to`              | JID del supervisor                     |
| `conversation_id` | El **mismo** que el del `request`.     |
| `in_reply_to`     | El identificador del `request`.        |
| `body`            | `InformeResolucion` serializado a JSON |

Ejemplo de cuerpo:

```json
{
  "tipo_mensaje": "informe_resolucion",
  "id_emergencia": "2efae4fb-ef5e-5920-989d-957b9a511bff",
  "tipo_emergencia": "incendio",
  "prioridad": "alta",
  "estado_final": "resuelto",
  "resumen": "Incendio sofocado, vecinos retornaron a sus viviendas.",
  "agentes_participantes": [
    "bomberos@grupo.localhost",
    "sanitario@grupo.localhost"
  ],
  "acciones_realizadas": [
    "Despliegue de unidad de bomberos",
    "Evaluación sanitaria de los vecinos",
    "Cierre coordinado del incidente"
  ],
  "marca_temporal": "2026-04-30T17:32:34.871000"
}
```

Restricciones del cuerpo (validación Pydantic):

1. `id_emergencia` debe ser **idéntico** al del `request` original.
2. `tipo_emergencia` y `prioridad` deben coincidir con los del `request`.

Restricciones adicionales para la **corrección** (no para la
validación del modelo):

3. `agentes_participantes` debería ser una lista **no vacía**: el
   modelo Pydantic acepta lista vacía, pero el supervisor lo
   penaliza como informe pobre.
4. `acciones_realizadas` debería ser una lista **no vacía**: misma
   observación.
5. `estado_final` y `resumen` deben ser cadenas significativas
   (no `""`).

Si el cuerpo no se puede interpretar como `InformeResolucion`
(p. ej. falta `id_emergencia`, o `tipo_emergencia` no es uno de
los seis valores válidos), el supervisor marca el seguimiento
como `FALLIDO`.

**Plazo:** ≤ 180 s desde el envío del `agree`. El plazo es generoso a propósito: los agentes del grupo razonan con un LLM local, y una secuencia de varias llamadas al modelo puede acumular fácilmente decenas de segundos.

### 2.4. Variantes negativas (no recomendadas)

El supervisor admite, pero penaliza en la corrección:

| Performativa     | Significado                                  | Estado en el supervisor |
|------------------|----------------------------------------------|--------------------------|
| `refuse`         | La Centralita rechaza el incidente.          | `RECHAZADO`              |
| `not-understood` | La Centralita no interpreta el `request`.    | `RECHAZADO`              |

Ante un `request` válido, una Centralita correcta **nunca** envía
`refuse` ni `not-understood`. Si llega un `inform` cuyo cuerpo no
se puede interpretar como `InformeResolucion`, el supervisor lo
marca como `FALLIDO`. Si no llega ninguna respuesta dentro del
plazo, lo marca como `TIMEOUT`.

---

## 3. Protocolo 2 — Consulta de estado

Solo dos mensajes, dirigidos a **cualquiera** de los cinco roles
del grupo (Centralita, Bomberos, Sanitario, Policía, Municipal):

![Protocolo 2: consulta de estado](imagenes/contrato_protocolo_consulta_estado.svg)

### 3.1. Mensaje (1) — `query-ref` con `ConsultaEstado`

| Cabecera          | Valor                                  |
|-------------------|----------------------------------------|
| `performative`    | `query-ref`                            |
| `protocol`        | `fipa-query`                           |
| `to`              | JID de **cualquier** agente del grupo  |
| `conversation_id` | Generado por el supervisor (UUID).     |
| `body`            | `ConsultaEstado` serializado a JSON    |

Ejemplo de cuerpo:

```json
{
  "tipo_mensaje": "consulta_estado",
  "agente_destino": "bomberos@grupo.localhost",
  "marca_temporal": "2026-04-30T17:32:50.000000"
}
```

El campo `agente_destino` lo rellena el supervisor con el JID o el
rol del agente al que va dirigida la consulta. Para correlacionar
la respuesta, el grupo debe usar las cabeceras FIPA-ACL
(`conversation_id` y `in_reply_to`); el cuerpo no lleva un
identificador de consulta.

### 3.2. Mensaje (2) — `inform` con `EstadoAgente`

| Cabecera          | Valor                                  |
|-------------------|----------------------------------------|
| `performative`    | `inform`                               |
| `to`              | JID del supervisor                     |
| `conversation_id` | El **mismo** que el del `query-ref`.   |
| `in_reply_to`     | El identificador del `query-ref`.      |
| `body`            | `EstadoAgente` serializado a JSON      |

Ejemplo de cuerpo:

```json
{
  "tipo_mensaje": "estado_agente",
  "agente": "bomberos@grupo.localhost",
  "estado": "ocupado",
  "emergencia_actual": "2efae4fb-ef5e-5920-989d-957b9a511bff",
  "detalle": "Unidad 2 desplazada al lugar del incendio.",
  "marca_temporal": "2026-04-30T17:32:50.180000"
}
```

Notas sobre los campos:

- `agente`: JID o rol del agente que responde.
- `estado`: cadena libre acordada por el grupo (`libre`, `ocupado`,
  `esperando_recurso`, etc.).
- `emergencia_actual`: `id_emergencia` que está atendiendo, o
  `null` si está libre.
- `detalle`: texto adicional opcional (default `""`).

**Plazo:** ≤ 2 s desde la recepción del `query-ref`.

Cada uno de los **cinco roles** (Centralita, Bomberos, Sanitario,
Policía, Municipal) debe atender este protocolo. La forma natural
es centralizarlo en una clase base (`base_agente_llm.py`) para que
todos hereden la misma respuesta.

---

## 4. Plazos resumidos

| Variable                  | Valor por defecto | Significado                                   |
|---------------------------|-------------------|-----------------------------------------------|
| `timeout_agree`           | **5 s**           | `request` → `agree`                           |
| `timeout_informe`         | **180 s**         | `agree` → `inform` (`InformeResolucion`)      |
| `timeout_consulta_estado` | **2 s**           | `query-ref` → `inform` (`EstadoAgente`)       |

El grupo **no debe acoplarse** a estos valores literalmente: si los
necesita en sus tests, debe leerlos de un fichero de configuración
o usarlos como constantes simbólicas. El profesor se reserva
ajustarlos ligeramente entre sesiones (siempre con margen suficiente).

---

## 5. Pruebas obligatorias del grupo

El grupo debe escribir, como mínimo, dos pruebas automáticas que
verifiquen el cumplimiento del contrato sin necesidad de tener al
supervisor real en ejecución. La idea es **simular** los mensajes
del supervisor y comprobar que la Centralita y el resto de agentes
responden como deben.

### 5.1. `tests/test_centralita_protocolo_supervisor.py`

```python
# Verifica el protocolo 1 completo:
# - La Centralita responde con 'agree' antes de timeout_agree.
# - La Centralita envía un 'inform' con InformeResolucion válido
#   antes de timeout_informe.
# - El conversation_id se preserva en agree e inform.
# - id_emergencia, tipo_emergencia y prioridad coinciden con los
#   del request original.
```

### 5.2. `tests/test_consulta_estado_todos_agentes.py`

```python
# Verifica el protocolo 2 para los CINCO roles:
# - Cada agente responde con 'inform' antes de timeout_consulta_estado.
# - El cuerpo es un EstadoAgente válido (parsea con Pydantic).
# - El conversation_id e in_reply_to se preservan respecto al
#   query-ref recibido.
# - El campo 'agente' del cuerpo identifica correctamente al
#   agente que responde.
```

Ambas pruebas pueden usar el auxiliar (en inglés *helper*)
recomendado de SPADE (`spade.behaviour.OneShotBehaviour` simulando
al supervisor) o `unittest.mock` para inyectar los mensajes
directamente. Lo importante es que **no requieran al supervisor
real**: deben pasar con `pytest tests/ -v` antes de la entrega.

---

## 6. Cómo probarlo "de verdad" antes de entregar

El profesor proporciona un binario del supervisor (`profesor_main.py`)
para que cada grupo pueda **autoevaluarse** dentro de su propio
proyecto. La integración se documenta aparte (ver `README.md`
sección "Escenarios de uso" cuando esté disponible). Como avance:

1. Cada grupo arranca su Prosody local y registra a su Centralita
   con un JID predecible (`centralita_<id_grupo>@localhost`).
2. Arranca el supervisor del profesor en modo activo apuntando a
   ese JID.
3. Abre `http://localhost:10100/supervisor` para ver, en tiempo
   real, cómo su sistema responde a las inyecciones.

Si el grupo respeta este contrato, su sistema pasará la corrección
del Hito 4 sin sorpresas.
