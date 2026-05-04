# Escenarios candidatos para pruebas de integración

**Asignatura:** Sistemas Multiagente — Universidad de Jaén

**Componente:** Agente supervisor del profesor — Villa Olivar (Nivel 2)

**Estado:** Borrador para revisión por el profesor antes de la
implementación. Ninguna prueba de integración está aún implementada.

---

## 1. Objetivo

Las **142 pruebas unitarias** ya implementadas aíslan cada
componente con simuladores. No cubren las interacciones reales
entre comportamientos (*behaviours*) ni la coherencia *de extremo a
extremo* entre lo que sale de los comportamientos, lo que se
persiste en SQLite y lo que devuelve la API del panel. Este
documento enumera los **escenarios de integración** que tendría
sentido cubrir, con dos objetivos:

1. **Detectar regresiones** que solo aparecen al integrar el
   protocolo completo (por ejemplo, una latencia que se almacena
   bien en memoria pero se pierde al pasar por SQLite).
2. **Validar la persistencia como fuente de verdad** del sistema:
   simular un protocolo, dejar que escriba en la base de datos,
   cerrar el supervisor y abrir uno nuevo en modo consulta; el
   panel histórico debe mostrar exactamente lo ocurrido.

---

## 2. Distinción de niveles de prueba

| Nivel                | Qué prueba                                          | Dependencias       | Tiempo |
|----------------------|-----------------------------------------------------|--------------------|-------:|
| **Unitario** (hoy)   | Una función / un método / un comportamiento (*behaviour*) en aislamiento | Solo Python + SQLite temporal | < 0,5 s total |
| **Integración A**    | Cadena de componentes del supervisor sin SPADE      | Python + SQLite + aiohttp | < 5 s |
| **Integración B**    | Supervisor real + Centralita simulada (SPADE en el mismo proceso) | Python + SPADE + servidor XMPP local | 30 s – 2 min |

La propuesta de este documento se centra en el **nivel A**:
encadenamientos de componentes reales del supervisor, sin Prosody ni
SPADE, donde podemos sustituir el envío XMPP por una "Centralita
guion" que devuelve respuestas predefinidas al `send` del inyector.

El **nivel B** existe en TicTacToe (`test_integracion_supervisor.py`,
23 pruebas) y se podría replicar más adelante; tiene mayor coste de
mantenimiento porque requiere un Prosody arrancado en la
integración continua (*continuous integration*, CI).

---

## 3. Patrón base propuesto (Integración A)

Auxiliar común en `tests/agente_profesor/integracion/conftest.py`:

```python
class CentralitaGuion:
    """Centralita simulada con respuestas programadas por escenario.

    Sustituye la salida XMPP: cuando el inyector llama a `send`,
    intercepta el mensaje, identifica el `conversation_id` y devuelve
    la respuesta correspondiente al guion ('agree' tras X ms,
    'inform' tras Y ms, o silencio para forzar un timeout).
    """
    def __init__(self, guion: dict[str, list[Respuesta]]): ...
    async def encolar_respuestas(self, supervisor): ...
```

El supervisor real (`SupervisorEmergencias` instanciado sin pasar
por `Agent.start()`) se construye con su almacén SQLite real
apuntando a un fichero temporal y con sus cuatro comportamientos.
Cada respuesta del guion se entrega al receptor a través de
`behaviour._receive` o inyectándola directamente en la cola. La
prueba verifica al final tres cosas:

1. El estado en memoria del supervisor (seguimientos, registro
   cronológico, métricas).
2. Lo persistido en SQLite (consultable con `obtener_ejecucion`).
3. Lo que devuelve la API HTTP del panel sobre ese mismo agente.

---

## 4. Catálogo de escenarios candidatos

Numerados del **E1** al **E14**. Los marcados con (★) son los que
se recomienda cubrir en una primera tanda; el resto pueden esperar
a una segunda iteración.

### E1 (★) — Recorrido sin incidencias (camino feliz)

**Acciones:**
1. Inyectar 1 incidente al grupo `fenix` con escenario `incendio_alta`.
2. La Centralita guion responde `agree` a 200 ms y `inform` válido a 12 s.
3. Esperar a que el receptor procese ambas respuestas.

**Verificaciones:**
- El seguimiento queda en estado `RESUELTO`.
- `latencia_agree_ms ≈ 200` y `latencia_informe_ms ≈ 12000` con
  margen razonable (±50 ms).
- En SQLite: `seguimientos.estado = "RESUELTO"`, `informe_json`
  interpretable como `InformeResolucion`, `eventos_json` con la
  línea temporal completa
  (PREPARADO → ENVIADO → ACEPTADO → RESUELTO).
- En `/supervisor/api/state`: el seguimiento aparece con esos campos.
- En `/supervisor/api/csv/seguimientos`: la fila incluye las dos
  latencias.

### E2 (★) — Plazo (*timeout*) sin `agree`

**Acciones:**
1. Inyectar 1 incidente con `agree_segundos: 1` (configuración
   reducida).
2. La Centralita guion **no responde**.
3. Esperar más de 1 s.

**Verificaciones:**
- El vigilante transiciona el seguimiento a `TIMEOUT`.
- El campo `error` empieza por «No llegó agree».
- SQLite refleja el `TIMEOUT` y el evento `timeout` en
  `log_eventos`.
- `/api/resumen` devuelve `ko = 1`.

### E3 (★) — Plazo sin informe (`agree` sí llegó)

**Acciones:**
1. Inyectar con `informe_segundos: 1`.
2. La Centralita guion responde `agree` a 100 ms y luego nada más.
3. Esperar más de 1 s.

**Verificaciones:**
- Estado final `TIMEOUT` con `error` que mencione
  «InformeResolucion».
- `latencia_agree_ms` se conserva (no se pierde por el plazo
  vencido).
- En SQLite la línea temporal incluye `estado:ACEPTADO` antes del
  `TIMEOUT`.

### E4 (★) — Rechazo (`refuse`)

**Acciones:**
1. Inyectar 1 incidente.
2. La Centralita guion responde `refuse` a 100 ms.

**Verificaciones:**
- Estado `RECHAZADO`, `error` menciona «refuse».
- Nunca se invoca el vigilante para este seguimiento.
- En SQLite: `eventos_json` tiene la transición `estado:RECHAZADO`
  pero **no** `estado:ACEPTADO`.

### E5 (★) — `inform` con cuerpo no interpretable → FALLIDO

**Acciones:**
1. Inyectar 1 incidente.
2. La Centralita guion responde `agree` y luego `inform` con cuerpo
   `"{esto no es json"`.

**Verificaciones:**
- Estado `FALLIDO`, `error` menciona «no interpretable».
- En `/api/resumen`: `por_estado.FALLIDO == 1`.

### E6 (★) — `inform` incoherente → FALLIDO

**Acciones:**
1. Inyectar `incendio/alta`.
2. La Centralita responde `agree` + `inform` válido pero con
   `tipo_emergencia: "inundacion"`.

**Verificaciones:**
- Estado `FALLIDO` con `error` «InformeResolucion incoherente con
  el request».
- El informe no válido **no** se guarda en `informe_json` (campo
  `null`).

### E7 — Inyección automática con rotación cíclica (*round-robin*) sobre 3 grupos

**Acciones:**
1. Configurar 3 grupos (`fenix`, `olivar42`, `quercus`) con
   `inyeccion.automatica: true` e intervalo de 100 ms.
2. La Centralita guion responde correctamente a cada grupo.
3. Dejar correr 350 ms.

**Verificaciones:**
- Se han generado al menos 3 seguimientos.
- Los grupos están repartidos entre los 3 grupos (rotación
  cíclica).
- En `/api/resumen.por_grupo` cada grupo aparece con recuento ≥ 1.

### E8 — Inyección manual desde el panel

**Acciones:**
1. Modo activo, intervalo automático = ∞ (no dispara).
2. Petición `POST` a `/supervisor/api/inyectar` con
   `{"grupo": "fenix", "clave_escenario": "incendio_alta"}`.
3. La Centralita guion responde con el camino feliz.

**Verificaciones:**
- La respuesta de la petición tiene un `id_emergencia` que coincide
  con el devuelto por `construir_id_emergencia("incendio_alta")`.
- El seguimiento llega a `RESUELTO`.
- La petición con grupo desconocido devuelve 400 sin afectar al
  estado.

### E9 (★) — Persistencia entre arranques (modo consulta)

**Acciones:**
1. Arrancar supervisor en modo activo, inyectar 3 incidentes y
   completarlos (1 RESUELTO, 1 TIMEOUT, 1 FALLIDO).
2. Llamar a `agente.detener()` (cierra el almacén).
3. Construir un **nuevo** supervisor en modo consulta apuntando al
   mismo fichero SQLite.
4. Llamar a `/supervisor/api/ejecuciones` y
   `/supervisor/api/ejecuciones/{id}`.

**Verificaciones:**
- El listado contiene la ejecución cerrada.
- El detalle reproduce los 3 seguimientos con los mismos estados,
  latencias y línea temporal.
- `/api/resumen` calcula las mismas métricas a partir de SQLite.
- Este es el **escenario clave** que valida la persistencia como
  fuente de verdad del sistema.

### E10 (★) — `_almacen_lectura` tras Finalizar

**Acciones:**
1. Arrancar supervisor en modo activo con datos.
2. Petición `POST` a `/supervisor/api/finalizar` (cierra el almacén
   pero el servidor web sigue vivo).
3. Petición `GET` a `/supervisor/api/ejecuciones/{id}` y a
   `/supervisor/api/ejecuciones/{id}/csv/seguimientos`.

**Verificaciones:**
- Las consultas históricas siguen funcionando mediante
  `_almacen_lectura` (almacén transitorio).
- La sesión recién finalizada aparece en el listado.
- El CSV tiene las filas correctas.

### E11 — Sondeo periódico y correlación

**Acciones:**
1. Configurar 1 grupo, 2 roles (`bomberos`, `sanitario`), intervalo
   de 100 ms.
2. La Centralita guion intercepta `query-ref` y responde `inform`
   con un `EstadoAgente` distinto para cada rol.
3. Dejar correr 250 ms.

**Verificaciones:**
- `agente.estados_agentes` tiene las dos entradas
  (`(grupo, rol_x)`).
- Cada entrada tiene `latencia_ms` ≥ 0.
- El receptor **no** transiciona ningún seguimiento del protocolo
  principal a partir de estos `inform` (la delegación a
  `procesar_estado_agente_recibido` debe ser limpia).

### E12 — Concurrencia: dos inyecciones en curso simultáneas

**Acciones:**
1. Inyectar 2 incidentes a 2 grupos casi simultáneamente.
2. La Centralita guion responde a uno antes que al otro.

**Verificaciones:**
- Los dos seguimientos llegan a `RESUELTO`.
- No hay interferencia: cada `conversation_id` se correlaciona con
  el seguimiento correcto.
- En SQLite los dos seguimientos quedan bien aislados.

### E13 — Performativa huérfana sin seguimiento abierto

**Acciones:**
1. Sin inyectar nada previamente.
2. La Centralita guion envía un `inform` con `conversation_id`
   aleatorio.

**Verificaciones:**
- El receptor registra un aviso (*warn*) pero no falla.
- No se crea ningún seguimiento.
- El supervisor sigue procesando inyecciones posteriores con
  normalidad.

### E14 — Reentrada del catálogo (`id_emergencia` repetido)

**Acciones:**
1. Inyectar dos veces el mismo escenario al mismo grupo (mismo
   `id_emergencia` por UUID v5).
2. La Centralita guion responde a la primera con el camino feliz; la
   segunda llega cuando la primera ya está `RESUELTO`.

**Verificaciones:**
- Decisión de diseño pendiente:
  - Opción A — el seguimiento se sobrescribe en memoria pero la
    base de datos conserva el último (comportamiento actual por
    `INSERT OR REPLACE`).
  - Opción B — el receptor detecta el conflicto y abre un
    seguimiento nuevo con sufijo.
- Este escenario sirve para **decidir** el comportamiento esperado
  antes de probarlo.

---

## 5. Tabla resumen

| Identificador | Nombre corto                                | Persistencia clave   | Prioridad |
|---------------|---------------------------------------------|----------------------|-----------|
| E1            | Camino feliz completo                       | RESUELTO + informe   | ★ Alta    |
| E2            | Plazo sin `agree`                           | TIMEOUT              | ★ Alta    |
| E3            | Plazo sin informe                           | TIMEOUT (con `agree`)| ★ Alta    |
| E4            | Rechazo (`refuse`)                          | RECHAZADO            | ★ Alta    |
| E5            | `inform` no interpretable                   | FALLIDO              | ★ Alta    |
| E6            | `inform` incoherente                        | FALLIDO              | ★ Alta    |
| E7            | Rotación cíclica sobre 3 grupos             | varios grupos        | Media     |
| E8            | Inyección manual desde el panel             | RESUELTO             | Media     |
| E9            | Persistencia entre arranques                | reabrir BD           | ★ Alta    |
| E10           | `_almacen_lectura` tras Finalizar           | almacén transitorio  | ★ Alta    |
| E11           | Sondeo periódico                            | `estados_agentes`    | Media     |
| E12           | Concurrencia 2 inyecciones                  | aislamiento          | Media     |
| E13           | Mensaje huérfano                            | sin efecto           | Baja      |
| E14           | Reentrada del catálogo                      | a decidir            | Baja      |

**Mínimo recomendado (★):** E1, E2, E3, E4, E5, E6, E9, E10. Son
los ocho escenarios que validan los caminos del autómata, los
plazos y la persistencia como fuente de verdad.

---

## 6. Decisiones pendientes para el profesor

Antes de implementar conviene cerrar:

1. **Alcance.** ¿Solo nivel A (sin SPADE) o también nivel B (con
   Prosody local arrancado en CI)? Recomendación: empezar por A.
2. **Conjunto mínimo.** ¿Cubrimos los 8 escenarios marcados con ★ o
   ampliamos a los 14?
3. **Accesorios comunes (*fixtures*).** ¿La `CentralitaGuion` reside
   en `tests/agente_profesor/integracion/conftest.py` o se sube a
   `tests/agente_profesor/conftest.py` para reutilizarla desde el
   conjunto unitario?
4. **Política de tiempos.** Los plazos del supervisor reales son 5 s
   y 180 s. En las pruebas usaremos versiones reducidas (1 s y 2 s)
   inyectadas mediante `config_supervisor`. ¿Se acepta esta
   concesión a cambio de mantener el conjunto de pruebas por debajo
   de los 5 s totales?
5. **Decisión sobre E14.** ¿Qué se considera correcto cuando un
   `id_emergencia` se reutiliza? Opción A (sobrescribir, simple) u
   opción B (sufijo, más robusta pero invasiva).
6. **Cobertura HTTP.** ¿Qué puntos de acceso (*endpoints*) añadir
   al ciclo de verificación en cada escenario? Se propone de forma
   fija: `/api/state`, `/api/seguimientos`, `/api/resumen`,
   `/api/ejecuciones[/{id}]` y los CSV. Los eventos enviados por el
   servidor (*Server-Sent Events*, SSE) quedan para una iteración
   posterior.

---

## 7. Estructura propuesta del directorio

Cuando se confirmen los escenarios:

![Estructura propuesta de tests/agente_profesor/integracion/](imagenes/estructura_tests_integracion.svg)

*Fuente: [`imagenes/estructura_tests_integracion.svg`](imagenes/estructura_tests_integracion.svg).*

Cada prueba seguirá el patrón **Preparar / Ejecutar / Verificar**
(en inglés *Arrange / Act / Assert*) con las tres verificaciones del
§3 (estado en memoria, SQLite, API HTTP) cuando apliquen.

---

## 8. Próximo paso

Cuando se confirme el conjunto de escenarios y las decisiones del §6,
se implementará primero la `CentralitaGuion` y las 8 pruebas
marcadas con ★, dejando las 6 restantes como una segunda fase
opcional.
