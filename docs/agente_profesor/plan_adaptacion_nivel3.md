# Plan de adaptación del agente del profesor al Nivel 3

Documento de desarrollo previo a las modificaciones de código.
Establece el alcance de la migración del **agente supervisor del
profesor** desde la arquitectura del Nivel 2 (XMPP/FIPA-ACL) a la
arquitectura del Nivel 3 (HTTP/A2A) y enumera los **escenarios** que
deben quedar contemplados antes de cualquier cambio en el código.

> El propósito de este documento es alinear las decisiones de diseño
> con el profesor antes de empezar a escribir código. Una vez
> validado, será la guía operativa de la migración por fases.

---

## 1. Documentación de referencia

La adaptación se sostiene sobre la documentación de Nivel 3 ya
publicada en la rama `desarrollo-nivel3` y debe ser coherente con
ella. En particular:

- `doc/AGENTES_A2A.md` — modelo de visibilidad pública/privada,
  reparto **3 públicos / 2 privados** por grupo, dependencias entre
  roles.
- `doc/ARQUITECTURA.md` — disposición de red en el aula, registro
  central de agentes (REST), perfiles de conexión y perfiles LLM.
- `doc/PROTOCOLO_A2A.md` — protocolo A2A, ciclo de vida de Tasks,
  esquema de Agent Cards.
- `doc/registro_rest_para_clientes.md` — alta, baja, señal de vida
  (*heartbeat*), descubrimiento por rol.
- `doc/HITOS_EVALUACION.md` — categorías de pruebas que el
  coordinador del profesor ejecuta durante la sesión de evaluación.
- En la rama `evaluacion-profesor`: `doc/PLAN_PRUEBAS.md` y los
  paquetes `contrato/` y `coordinador/` con los modelos Pydantic
  del contrato externo.

Cualquier decisión de diseño en este documento debe ser consistente
con las anteriores; si surge un conflicto, prevalece la
documentación destinada al alumno y se actualiza este plan.

---

## 2. Alcance

### 2.1. Qué cambia

- **Transporte de mensajes**: de XMPP/FIPA-ACL (Nivel 2) a HTTP/A2A
  (Nivel 3).
- **Modelo de visibilidad**: aparece la frontera **público/privado**
  (3 públicos + 2 privados por grupo).
- **Descubrimiento**: deja de basarse en JID conocidos y pasa a
  consultar el **registro central REST** del proyecto. La ubicación
  del servicio es configurable por perfil (local, Docker o servidor
  de la asignatura); el plan operativo de cada perfil queda recogido
  en §5.
- **Sondeo del estado**: deja de ser un `query-ref` FIPA contra
  cada rol y pasa a ser una operación A2A directa sobre los
  agentes públicos descubiertos en el registro REST. En esta
  iteración **no se sondean los privados** (decisión recogida en
  §6.2 y §7.3): la pestaña *Estados de agentes* queda reservada
  para los públicos.
- **Interfaz web**: cada pestaña debe ofrecer una **vista por
  grupo** además de la vista general que ya existe.

### 2.2. Qué permanece

- La **rama `agente-profesor-emergencias`** se conserva intacta
  para mantener la continuidad del Nivel 2; las modificaciones de
  Nivel 3 se realizan en `agente-profesor-emergencias-nivel3`.
- **Persistencia SQLite** (`agente_profesor/persistencia/`) y
  formato de las ejecuciones almacenadas: sin cambios.
- **Catálogo de escenarios** (`agente_profesor/escenarios.py`) y
  estructura de `seguimientos`: se conservan con ajustes mínimos
  en los nombres de campo (Task ID en lugar de `id_emergencia` si
  procede; queda como decisión menor en la fase de implementación).
- **Pestañas existentes**: *Seguimientos*, *Estados de agentes*,
  *Resumen* y *Registro*. Se preservan; cambia su origen de datos
  y se añade un eje de filtrado por grupo.
- **Vista general** del panel: comportamiento actual, agregando
  todos los grupos, se mantiene como modo predeterminado.

---

## 3. Diferencias arquitectónicas Nivel 2 → Nivel 3

| Aspecto | Nivel 2 (rama actual) | Nivel 3 (rama nueva) |
|---|---|---|
| Transporte | XMPP / FIPA-ACL | HTTP / A2A |
| Identificador del agente | JID `<rol>_<grupo>@<dominio>` | URL `http://IP:puerto` |
| Descubrimiento | `jid_centralita` declarado en `config_profesor.yaml` | `GET /agentes` al registro central REST del perfil activo (véase §5) |
| Visibilidad | Todos los agentes accesibles | 3 públicos visibles desde fuera; 2 privados solo a través de la Centralita |
| Sondeo de estado | `query-ref` FIPA cada 15 s a cada rol | Públicos: consulta directa A2A cada 15 s. Privados: no se sondean en esta iteración (§6.2) |
| Inyección de incidentes | Mensaje XMPP `request` | Task A2A `tasks/send` con `AlertaEmergencia` |
| Recepción de informes | FIPA `inform` con contenido JSON | Respuesta A2A con `InformeResolucion` en `DataPart` |
| Configuración de grupos | Lista explícita en `config_profesor.yaml` | Auto-descubrimiento desde el registro central |
| Frontera de seguridad | Inexistente | Privados aislados de la red exterior |

---

## 4. Modelo de datos del agente del profesor

La estructura interna que el supervisor mantiene por grupo en el
estado en memoria:

```text
GrupoEvaluado
├── id_grupo            (cadena, p. ej. "g1")
├── nombre              (cadena legible)
├── url_centralita      (siempre presente; es pública por contrato)
├── presencia_en_registro          (activo | parcial | ausente; véase §7.2)
├── instante_primer_descubrimiento (timestamp; nunca se borra una vez fijado)
├── instante_ultima_presencia      (timestamp de la última ronda en que se vio)
├── publicos: list[AgentePublico]
│   └── AgentePublico
│       ├── rol         ("bomberos" | "sanitario" | "policia" | "servicios_municipales")
│       ├── url
│       ├── estado_observado    (operativo | degradado | no_responde)
│       └── ultima_observacion  (timestamp)
├── roles_privados_esperados: list[str]    (solo informativo: roles deducidos)
├── seguimientos: list[Seguimiento]   (estructura ya existente)
└── log: list[EventoLog]
```

Reglas de derivación:

- Los **dos públicos** del grupo se obtienen filtrando el registro
  central por `id_grupo` y excluyendo el rol `centralita`.
- Los **dos roles privados esperados** son los **dos roles que
  faltan** del conjunto
  `{bomberos, sanitario, policia, servicios_municipales}` tras
  quitar los dos públicos. Se conservan únicamente como
  **información de composición** para la cabecera de cada grupo en
  el panel (saber qué especialistas son privados por contrato),
  **sin consultar su estado** a la Centralita: en esta iteración
  el supervisor no observa ni infiere el estado de los privados.
- Si en un grupo aparecen más o menos de dos públicos en el
  registro central (caso patológico), se anota en el log de la
  sesión y se conserva el conjunto observado tal cual; la lista de
  roles privados esperados queda vacía o se acota a lo que sea
  consistente con la combinatoria.

---

## 5. Configuración del registro central de agentes

El supervisor descubre los grupos consultando el **registro central
REST** documentado en `doc/registro_rest_para_clientes.md`. Igual
que ocurre con la conexión XMPP y con el servidor LLM del `config.yaml`
raíz del proyecto (perfiles `local`, `docker`, `servidor`, `gemini`),
el registro central puede vivir en **tres ubicaciones distintas**
según el entorno en el que el profesor ejecute el supervisor. La
elección se hace cambiando un único campo en
`agente_profesor/config_profesor.yaml`, sin tocar el código.

### 5.1. Perfiles de conexión

| Perfil | Cuándo se usa | URL base por defecto |
|---|---|---|
| `local`    | Servicio REST arrancado directamente en el ordenador del profesor (proceso Python suelto, sin contenedor). | `http://localhost:8020` |
| `docker`   | Servicio REST levantado por la pila Docker de `ssmmaa-infraestructura` (puerto reenviado al anfitrión). | `http://localhost:8020` |
| `servidor` | Servicio REST del laboratorio de la asignatura (Sinbad2), accesible solo desde la red del laboratorio. | `http://sinbad2.ujaen.es:8020` |

Los perfiles `local` y `docker` comparten URL porque, en ambos
casos, el servicio se accede a través de `localhost`. La distinción
es **operativa**, no de configuración de red: qué proceso lo
arranca, dónde se diagnostica un fallo de conexión y qué guion de
verificación aplica. Mantener perfiles separados evita que un
cambio en el puerto del contenedor Docker arrastre al modo local y
permite que la documentación de diagnóstico apunte al lugar
correcto.

### 5.2. Estructura propuesta en `config_profesor.yaml`

```yaml
perfiles_registro:
  local:
    url_base: "http://localhost:8020"
    proyecto: "villa-olivar-n3"
    timeout_descubrimiento: 5      # segundos
  docker:
    url_base: "http://localhost:8020"
    proyecto: "villa-olivar-n3"
    timeout_descubrimiento: 5
  servidor:
    url_base: "http://sinbad2.ujaen.es:8020"
    proyecto: "villa-olivar-n3"
    timeout_descubrimiento: 5

perfil_registro_activo: "docker"
```

- **`url_base`**: raíz del servicio REST. El supervisor compone los
  extremos a partir de ella (`{url_base}/agentes`,
  `{url_base}/agentes/{id}`, …) sin volver a fijar literalmente ninguna URL
  en los módulos Python.
- **`proyecto`**: identificador del proyecto en el registro central.
  Se usa para filtrar los agentes que pertenecen al despliegue
  actual y, además, resuelve la decisión D2 (coexistencia de Nivel
  2 y Nivel 3 en el mismo registro) optando por un sub-proyecto
  diferenciado (`villa-olivar-n3`).
- **`timeout_descubrimiento`**: tiempo máximo de espera de cada
  `GET /agentes`. Por encima de ese plazo, el supervisor asume que
  el registro no responde y conserva la última vista válida hasta
  el siguiente ciclo.

### 5.3. Reglas de uso

- Cambiar de perfil se hace **únicamente** editando
  `perfil_registro_activo` en `config_profesor.yaml`. El supervisor
  lee el valor una sola vez durante el arranque.
- El supervisor **no asume** que el registro central esté disponible
  desde el primer instante: si la primera consulta falla, registra
  el evento en el log de la sesión, deja la barra lateral vacía y
  vuelve a intentarlo en la siguiente ronda de descubrimiento
  (cada 60 s; véase §6.3).
- Los perfiles **no incluyen credenciales**: el servicio REST es
  público en lectura dentro de su red. Si en el futuro se añade
  autenticación, se incorpora un campo análogo a `api_key_env` del
  perfil Gemini de `config.yaml` y se actualiza este documento.
- El nombre del perfil activo aparece en la cabecera de la interfaz
  web del supervisor, junto al indicador de modo (activo/consulta),
  para que el profesor identifique de un vistazo contra qué
  registro está trabajando.

---

## 6. Comunicación con la Centralita del grupo

### 6.1. Inyección de alertas (incidente entrante)

Reutiliza la operación A2A estándar `tasks/send` con un cuerpo
JSON-RPC 2.0 cuyo `DataPart` contiene una `AlertaEmergencia`
serializada (modelo definido en
`evaluacion-profesor:contrato/alerta_emergencia.py`).

**Destino único.** Todas las inyecciones del supervisor van a
las **Centralitas públicas** descubiertas en el registro REST.
La Centralita es el único punto de entrada externo del grupo en
el Nivel 3: los especialistas públicos no reciben inyecciones
directas. Esta regla simplifica el contrato externo y se respeta
tanto en los escenarios del catálogo público como en los del
catálogo privado de examen (§8).

El supervisor espera una respuesta con `Task` en estado
`completed` o `failed` y, en el primer caso, un `InformeResolucion`
en el `DataPart` de la respuesta.

### 6.2. Sondeo del estado de los públicos del grupo

El supervisor sondea **únicamente los agentes públicos** mediante
llamadas A2A directas a sus URL (la propia Centralita y los dos
especialistas públicos de cada grupo). En esta iteración **no se
solicita a la Centralita información sobre los privados**: el
supervisor no observa ni infiere su estado. La pestaña *Estados
de agentes* del panel queda reservada para los públicos.

Esta decisión simplifica el contrato externo (la Centralita no
tiene que exponer un extremo `consultar_estado_grupo`) y mantiene
nítida la frontera de visibilidad: los privados existen como
información de composición (§4), pero permanecen opacos al
supervisor. Una futura iteración podrá extender el modelo
añadiendo el extremo de inferencia sin invalidar lo construido
ahora.

### 6.3. Frecuencia y tiempos de espera

- Sondeo del estado de los públicos: cada **15 s** (mismo
  intervalo que el Nivel 2).
- Tiempo de espera por consulta de estado a un público: **5 s**.
- Inyección de alerta: a demanda desde el panel, con tiempo de
  espera de **180 s** para la respuesta de `InformeResolucion`.
- Re-descubrimiento del registro central: cada **60 s**, para
  detectar grupos que se incorporan o desaparecen sin reiniciar el
  supervisor.

---

## 7. Diseño de la interfaz web

### 7.1. Principio rector

La interfaz mantiene la **vista general unificada** que existe en
el Nivel 2 y añade un **eje de filtrado por grupo** que afecta a
**todas las pestañas**. La selección del grupo se realiza desde la
**barra lateral izquierda**, donde la entrada *"Vista general"*
sigue siendo la opción predeterminada.

### 7.2. Barra lateral

La barra lateral **no se reconstruye desde cero** en cada ronda de
descubrimiento. Funciona como un **registro acumulativo de la
sesión**: una vez que un grupo se descubre en el registro REST,
se incorpora a la barra lateral y **permanece visible hasta el
final de la sesión** (o de la consulta histórica), aunque más
adelante desaparezca del registro central.

La razón es doble:

- **Trazas y seguimientos.** Un grupo que ha sido descubierto ya
  puede haber generado seguimientos, eventos del log y muestras de
  estado de sus públicos. Esa información se debe poder consultar
  desde su entrada de la barra lateral durante el resto de la
  sesión, sin depender de que el registro central lo siga
  exponiendo en ese instante.
- **Robustez ante reinicios.** Es habitual que durante el examen
  algún grupo reinicie sus agentes (un fallo, un cambio de
  configuración). Mientras los agentes vuelven a registrarse, el
  grupo desaparece transitoriamente del registro REST. Quitarlo de
  la barra lateral haría perder el contexto al profesor. La regla
  acumulativa absorbe este escenario sin intervención manual.

Por contrato, cualquier grupo descubierto al menos una vez en la
sesión activa **se persiste en la BD SQLite** (tabla `grupos`,
§9.x): el modo consulta posterior reconstruye la barra lateral con
exactamente los mismos grupos que el profesor vio en vivo, incluso
si su Centralita estaba caída al cerrar el supervisor.

| Entrada | Comportamiento |
|---|---|
| **Vista general** (predeterminada) | Lista agregada de **todos los agentes públicos descubiertos** en algún momento de la sesión. Las pestañas muestran el agregado de todos los grupos. |
| **Grupo X** (uno por cada grupo descubierto al menos una vez en la sesión) | Agrupación dinámica de los agentes públicos del grupo X (Centralita + dos especialistas públicos). Filtra las cuatro pestañas a la información de ese grupo. La entrada **no desaparece** si el grupo deja de estar en el registro. |

Cada entrada de la barra lateral lleva un **indicador de
presencia en el registro REST** que refleja el estado de la última
ronda de descubrimiento:

- **Activo.** El grupo figura en el registro REST con sus tres
  públicos. Color normal y contadores actualizados.
- **Parcial.** El grupo figura, pero alguno de sus tres públicos
  no aparece (TTL caducado de un solo agente). Color de aviso y
  marca textual del rol caído.
- **Ausente.** El grupo ya no figura en el registro (todos sus
  públicos han desaparecido). Color atenuado y leyenda *"caído
  desde HH:MM:SS"*. La entrada **sigue siendo seleccionable** para
  consultar los seguimientos y trazas acumulados; cuando vuelva a
  aparecer en el registro (típicamente tras un reinicio del grupo),
  el indicador retoma *Activo* automáticamente.

Junto al nombre del grupo se muestra un **resumen de
composición**: la combinación pública observada (por ejemplo,
*"Centralita + Bomberos + Sanitario"*) y, **a título informativo**,
los dos roles privados esperados deducidos por contrato (§4). Los
contadores acompañan al nombre: `X segs · X OK · X KO ·
N públicos operativos`. No se muestran contadores de estado de
privados porque no se sondean.

### 7.3. Pestañas afectadas

Las cuatro pestañas existentes se conservan. La conmutación entre
vista general y vista por grupo es transversal a todas ellas: al
cambiar de grupo en la barra lateral, **las cuatro pestañas se
reajustan** sin perder la pestaña activa.

| Pestaña | Vista general | Vista por grupo |
|---|---|---|
| **Seguimientos** | Todos los seguimientos de todos los grupos, ordenados por timestamp. Conducta actual. | Solo seguimientos del grupo seleccionado. Cabecera con el nombre del grupo y la composición pública observada. |
| **Estados de agentes** | Tabla con **todos los agentes públicos descubiertos**, agrupados por grupo. | Tres filas por grupo: la Centralita y los dos especialistas públicos, todas con estado observado vía A2A. |
| **Resumen** | Métricas globales (totales, OK/KO, latencias agregadas). | Métricas restringidas al grupo: número de incidentes inyectados, OK/KO del grupo, latencia media y tasa de respuesta de los públicos al sondeo. |
| **Registro** | Log de eventos de todos los grupos, en orden cronológico. | Log filtrado al grupo, con la misma cronología. |

La pestaña **Estados de agentes** queda **reservada para los
agentes públicos**. Los privados se reflejan únicamente en la
cabecera de cada grupo como roles esperados (información de
composición), sin estado asociado.

### 7.4. Indicadores visuales

- **Agentes públicos**: filas con color según el estado observado
  (operativo / degradado / no responde).
- **Roles privados esperados**: aparecen únicamente en la cabecera
  del grupo (etiqueta textual del tipo *"privados esperados:
  policía, municipal"*), sin fila propia en la pestaña *Estados de
  agentes* y sin indicador de estado.

### 7.5. Botón "Probar escenario" del panel

El botón actual *"Inyectar incidente"* se rediseña como **"Probar
escenario"** para alinearlo con la función principal del
supervisor del Nivel 3: verificar los hitos de evaluación de los
grupos. El diálogo que abre el botón presenta los **dos catálogos
disyuntos** del §8 (público y privado de examen) y las dos
modalidades de inyección (individual y colaborativa) que cada
catálogo puede contener. La especificación funcional completa de
los catálogos y del flujo del modo examen vive en §8; aquí se
detallan únicamente los elementos de la interfaz:

- **Pestaña *Hitos públicos*** (visible siempre). Selector de
  hito → selector de escenario → previsualización de la
  `AlertaEmergencia` → selector de grupo o grupos destino según
  `coordinacion_requerida`.
- **Pestaña *Modo examen*** (oculta por defecto). Se desbloquea
  introduciendo la **clave de examen** del profesor. Mientras
  esté desbloqueada, un banner *"Modo examen activo"* es visible
  en la cabecera del panel.
- En vista por grupo, el selector de grupo aparece pre-rellenado
  con el grupo activo cuando el escenario es individual; cuando
  es colaborativo, el grupo activo entra como una de las
  selecciones obligatorias y el diálogo pide los demás.

---

## 8. Catálogos de escenarios y forma de inyección

El supervisor del profesor pasa de ser un *inyector de incidentes
genéricos* (rol heredado del Nivel 2) a ser un **banco de pruebas
estructurado** sobre los hitos de evaluación del Nivel 3
(`doc/HITOS_EVALUACION.md` y `doc/PLAN_PRUEBAS.md`). Cada
inyección manual deja de presentarse como "lanzar un incidente
suelto" y pasa a ser **"ejecutar un escenario de prueba"** dirigido
a verificar un hito concreto, con su criterio de aceptación
asociado y su trazabilidad al hito.

Regla común a ambos catálogos: **todas las inyecciones van a las
Centralitas públicas** descubiertas en el registro REST (§6.1).
Los especialistas públicos no reciben inyecciones directas; los
privados, por definición, no son alcanzables.

### 8.1. Dos catálogos disyuntos

El supervisor mantiene dos catálogos independientes que el alumno
puede o no conocer según corresponda:

| Catálogo | Origen | Visibilidad para el alumno | Cuándo se ejecuta |
|---|---|---|---|
| **Público** | Hitos publicados en `doc/HITOS_EVALUACION.md` que el alumno conoce desde el inicio del Nivel 3 | Listado completo, visible en el panel | Durante el desarrollo (autoevaluación) y como calibración previa al examen |
| **Privado de examen** | Hitos reservados para la sesión de evaluación; no se publican al alumno | Oculto en el panel hasta que el profesor activa el modo examen con una clave | Únicamente el día del examen |

Cada escenario, sea cual sea su catálogo, declara los mismos
campos esenciales:

- `id` — identificador estable del escenario (UUID v5, igual que
  el catálogo del Nivel 2).
- `hito_evaluado` — cadena con el código del hito al que
  pertenece (p. ej. `"H-CONC-03"`).
- `descripcion` — texto legible para el panel.
- `alerta_emergencia` — cuerpo de la `AlertaEmergencia` que se
  enviará a la Centralita (modelo del contrato externo).
- `criterio_aceptacion` — predicado sobre el `InformeResolucion`
  recibido que determina si el seguimiento se considera superado
  (operativo / no superado / parcial), independiente de que la
  Centralita haya respondido `completed`.
- `coordinacion_requerida` — declara la modalidad de inyección
  (véase §8.2).

### 8.2. Escenarios individuales y escenarios colaborativos

Dentro de cualquiera de los dos catálogos pueden coexistir dos
modalidades de inyección:

- **Individual.** El escenario se inyecta a la Centralita pública
  de **un único grupo**. El grupo resuelve por sí solo (su
  Centralita coordina a sus especialistas públicos y privados).
  El supervisor abre **un seguimiento** por inyección.
- **Colaborativa.** El mismo escenario se inyecta "a la vez" a las
  Centralitas públicas de **dos o más grupos**, dentro de una
  ventana temporal acotada (configurable; por defecto 2 s). El
  éxito requiere que los grupos cooperen (reparto de recursos,
  intercambio de información de cobertura, etc.). El supervisor
  abre **un seguimiento por (escenario, grupo destino)** y, en la
  pestaña *Resumen*, presenta una vista agregada del escenario
  colaborativo que indica si las respuestas son **coherentes**
  entre sí según un criterio adicional declarado por el escenario
  (`criterio_coherencia_colaborativa`).

El campo `coordinacion_requerida` del escenario lo declara con
una de las dos formas siguientes:

```yaml
coordinacion_requerida: "individual"
# o bien:
coordinacion_requerida:
  modalidad: "colaborativa"
  grupos_minimos: 2
  ventana_segundos: 2
```

Cuando un escenario es colaborativo, el panel obliga al profesor
a elegir N grupos del registro descubierto en lugar de uno solo.
Si en el momento de la inyección el registro REST no contiene N
Centralitas públicas, el escenario se ofrece deshabilitado con la
leyenda *"Requiere N grupos públicos descubiertos"*.

### 8.3. Modo examen — flujo

1. El profesor pulsa **"Probar escenario"** y va a la pestaña
   *Modo examen*.
2. Introduce la **clave de examen**, que el supervisor lee al
   arrancar desde una variable de entorno
   (`SUPERVISOR_CLAVE_EXAMEN`) o desde un campo del
   `config_profesor.yaml` (no recomendado en repositorios
   públicos).
3. Si la clave coincide, el catálogo privado pasa a estar
   disponible: el banner *"Modo examen activo"* es visible en la
   cabecera y un contador muestra cuántos escenarios privados se
   han inyectado en la sesión.
4. Para los escenarios colaborativos, el panel obliga a seleccionar
   los N grupos requeridos por `coordinacion_requerida` y muestra
   un plan previo a la inyección: una llamada `tasks/send` por
   grupo dentro de la ventana definida.
5. Al pulsar **Finalizar** o al cerrar la sesión, el modo examen
   se invalida y la pestaña vuelve a ocultarse. El catálogo
   privado no se persiste fuera de memoria; los seguimientos
   inyectados sí (marcados con `procedencia_escenario = "examen"`
   en la BD).

### 8.4. Almacenamiento de los catálogos

- El **catálogo público** vive en
  `agente_profesor/escenarios.py` (continuidad con el Nivel 2; el
  módulo ya existe) y cada entrada se enriquece con los campos
  `hito_evaluado`, `criterio_aceptacion` y
  `coordinacion_requerida`.
- El **catálogo privado** vive en un fichero **fuera del
  repositorio por defecto** (p. ej.
  `~/.config/villa_olivar/escenarios_examen.yaml`, con ruta
  configurable en `config_profesor.yaml`). El supervisor solo lo
  carga si la clave de examen se valida; mientras tanto, el
  fichero no se lee. La protección operativa del catálogo privado
  recae en el profesor (no debe versionarse junto con el código de
  la asignatura).
- En la BD SQLite, cada seguimiento añade los campos
  `hito_evaluado` (cadena, posible nulo en sesiones anteriores) y
  `procedencia_escenario` (`"publico"` | `"examen"`) para permitir
  agregados por hito y separar las inyecciones del día del examen
  de las de calibración.

---

## 9. Cambios en el código (esquema)

> El detalle de cada cambio se desarrolla en la fase de
> implementación. Esta sección anticipa el reparto entre archivos
> existentes y archivos nuevos para validarlo con el profesor.

### 9.1. Archivos a modificar

| Archivo | Cambio principal |
|---|---|
| `agente_profesor/agente_supervisor.py` | Sustituir el agente SPADE por un cliente A2A asíncrono basado en `httpx`. |
| `agente_profesor/comportamientos/sondeo.py` | Reescribir el sondeo de estado sobre A2A para que cubra **únicamente los agentes públicos** descubiertos en el registro REST (Centralita + dos especialistas por grupo). No hay sondeo de privados ni llamada a `consultar_estado_grupo`. |
| `agente_profesor/comportamientos/inyector.py` | Cambiar `request` FIPA por `tasks/send` A2A; serializar la `AlertaEmergencia`. Aceptar **lotes colaborativos** (varios `tasks/send` dentro de la ventana de §8.2) y registrar el `hito_evaluado` + `procedencia_escenario` de cada inyección. |
| `agente_profesor/comportamientos/receptor.py` | Eliminar (la respuesta llega ya en la propia llamada A2A). |
| `agente_profesor/comportamientos/vigilante.py` | Adaptar tiempos de espera y semántica al ciclo A2A. |
| `agente_profesor/escenarios.py` | Enriquecer cada entrada con `hito_evaluado`, `criterio_aceptacion` y `coordinacion_requerida` (§8.1). |
| `agente_profesor/web/handlers.py` | Añadir parámetro de filtrado por grupo en cada extremo (`/api/state`, `/api/seguimientos`, `/api/resumen`, …); estructurar el JSON de salida con la composición de cada grupo. Nuevos extremos para listar el catálogo público por hito, validar la clave de examen y desbloquear el catálogo privado (§8.3). |
| `agente_profesor/web/templates/supervisor.html` | Sin cambios estructurales; ampliar la cabecera de cada grupo con la composición pública/privada. |
| `agente_profesor/web/static/supervisor.js` | Conmutación de vista general/por grupo con el `grupoActivo` ya existente; renderizado por pestaña con el filtro aplicado. Diálogo del botón **"Probar escenario"** con sus dos pestañas (*Hitos públicos* y *Modo examen*) y desbloqueo del catálogo privado con la clave (§7.5, §8.3). |
| `agente_profesor/web/static/supervisor.css` | Estilos para la cabecera de composición pública/privada por grupo y para el banner *"Modo examen activo"*. |
| `agente_profesor/config_profesor.yaml` | Reemplazar la lista de grupos por el bloque `perfiles_registro` (local/docker/servidor) y el campo `perfil_registro_activo` definidos en §5. Añadir el campo `ruta_catalogo_examen` para la ubicación del catálogo privado (§8.4); la clave de examen se lee de la variable de entorno `SUPERVISOR_CLAVE_EXAMEN`, no del YAML. |

### 9.2. Archivos nuevos

| Archivo | Propósito |
|---|---|
| `agente_profesor/comportamientos/descubrimiento_a2a.py` | Consulta periódica al registro central y agrupación por `id_grupo`. |
| `agente_profesor/dominio/grupo_evaluado.py` | Modelo de datos `GrupoEvaluado`, `AgentePublico` y `roles_privados_esperados` (puede vivir en un módulo `dominio/` nuevo dentro de `agente_profesor/`). |
| `agente_profesor/dominio/escenario.py` | Modelo de datos `Escenario` con `id`, `hito_evaluado`, `descripcion`, `alerta_emergencia`, `criterio_aceptacion`, `coordinacion_requerida` y `criterio_coherencia_colaborativa` (§8.1). Compartido por el catálogo público y por el privado de examen. |
| `agente_profesor/catalogos/cargador_examen.py` | Carga perezosa del catálogo privado desde la ruta de `config_profesor.yaml` solo si la clave `SUPERVISOR_CLAVE_EXAMEN` se valida (§8.4). |

### 9.3. Archivos a eliminar o conservar

- `agente_profesor/comportamientos/receptor.py`: candidato a
  eliminar tras la migración.
- `agente_profesor/persistencia/`, `agente_profesor/escenarios.py`,
  `agente_profesor/seguimientos.py`: se conservan con cambios
  menores.

---

## 10. Escenarios a verificar antes de cerrar la migración

Esta es la sección que el profesor debe validar antes de que se
empiece a escribir código. Cada escenario describe una **situación
observable** y el comportamiento esperado del supervisor.

### 10.1. Escenarios de descubrimiento y arranque

1. **Arranque sin grupos en el registro.** El supervisor arranca,
   consulta el registro y obtiene una lista vacía. La barra
   lateral solo muestra *Vista general*. Se mantiene un sondeo
   periódico al registro hasta que aparezca algún grupo.
2. **Arranque con N grupos heterogéneos.** El supervisor descubre
   N grupos, cada uno con tres registros públicos (Centralita +
   dos especialistas distintos por grupo). La barra lateral lista
   los N grupos con su composición pública correctamente deducida
   y los dos privados también deducidos.
3. **Aparición de un grupo en mitad de la sesión.** Un grupo
   levanta sus servicios después del arranque. El supervisor lo
   detecta en la siguiente ronda de descubrimiento y aparece en la
   barra lateral sin reiniciar el panel.
4. **Caída de un grupo en mitad de la sesión.** Los registros del
   grupo expiran del registro central. El supervisor **no** quita
   al grupo de la barra lateral: la entrada permanece visible con
   el indicador *Ausente* y la leyenda *"caído desde HH:MM:SS"*
   (§7.2). Los seguimientos, eventos y trazas acumulados siguen
   siendo consultables. Si el grupo reaparece en el registro
   (típicamente tras un reinicio de sus agentes), la entrada
   vuelve automáticamente a *Activo* sin perder el histórico
   acumulado.
5. **Cambio de perfil del registro central entre sesiones.**
   El profesor edita `perfil_registro_activo` (por ejemplo, de
   `docker` a `servidor`) y reinicia el supervisor. La barra
   lateral pasa a listar los grupos del nuevo perfil, sin arrastrar
   los del perfil anterior. La cabecera de la interfaz refleja el
   perfil activo para que la procedencia de los datos sea
   inequívoca.
6. **Registro central inalcanzable al arrancar.** El perfil
   activo apunta a una URL que no responde (servicio caído,
   contenedor Docker no levantado, fuera de la red del
   laboratorio). El supervisor arranca, registra el fallo en el
   log de la sesión, deja la barra lateral vacía y reintenta cada
   60 s sin colapsar. Cuando el servicio vuelve a estar disponible,
   los grupos aparecen sin requerir reinicio del supervisor.

### 10.2. Escenarios de visualización por grupo

7. **Vista general por defecto.** Al arrancar, la pestaña activa
   es *Seguimientos* en *Vista general*; la información mostrada
   coincide con la del Nivel 2: agregada de todos los grupos.
8. **Selección de un grupo específico.** El profesor pulsa un
   grupo en la barra lateral. Las cuatro pestañas se reajustan al
   grupo: seguimientos, estados, resumen y registro presentan
   solo la información de ese grupo.
9. **Conmutación entre grupos manteniendo la pestaña.** El
   profesor cambia de grupo X a grupo Y mientras está en la
   pestaña *Resumen*. Sigue en *Resumen*, pero del grupo Y.
10. **Vuelta a la vista general.** La opción *Vista general* en la
   barra lateral devuelve a la conducta agregada sin reiniciar el
   panel ni perder seguimientos.

### 10.3. Escenarios de estado de agentes públicos

11. **Tres públicos operativos en un grupo.** Se observan
    directamente la Centralita y los dos especialistas públicos
    descubiertos en el registro REST. La pestaña *Estados* muestra
    las tres filas con estado *operativo*. La cabecera del grupo
    indica, a título informativo, los dos roles privados esperados
    por contrato, sin fila propia ni estado asociado.
12. **Centralita pública pero un especialista público caído.** El
    especialista público caído desaparece del registro central
    (TTL caducado). Aparece como *no operativo*. La Centralita y
    el otro público del grupo siguen reportando estado normal.
13. **Centralita caída.** La Centralita no responde al sondeo A2A
    ni a la inyección. La barra lateral marca el grupo en rojo. El
    estado de los demás públicos del grupo se sigue reportando con
    normalidad mientras sus URL respondan.
14. **Cambio de visibilidad entre sesiones.** Entre dos sesiones,
    el grupo cambia qué especialistas registra como públicos. El
    supervisor detecta la nueva combinación al rearrancar y
    reordena la pestaña *Estados de agentes*; las sesiones
    históricas conservan la composición que tenían cuando se
    grabaron.

### 10.4. Escenarios de inyección de alertas

15. **Inyección desde la vista general.** El formulario actual se
    mantiene; el profesor elige grupo y escenario, y el supervisor
    envía un `tasks/send` A2A. La respuesta se traduce a un
    seguimiento.
16. **Inyección desde la vista de un grupo.** El formulario
    aparece pre-rellenado con el grupo activo; el profesor solo
    elige el escenario.
17. **Inyección a un grupo cuya Centralita está caída.** El
    `tasks/send` falla por timeout o conexión rechazada. El
    seguimiento queda en estado de error con un mensaje
    descriptivo.
18. **Inyección concurrente a varios grupos.** El profesor lanza
    inyecciones a tres grupos en pocos segundos. Las respuestas
    llegan en cualquier orden y el supervisor compone los
    seguimientos sin entrelazarlos.

### 10.5. Escenarios de la persistencia y modo consulta

19. **Persistencia conservada.** Al apagar el supervisor en modo
    activo, la BD SQLite contiene la sesión completa con la
    composición pública observada de cada grupo y los roles
    privados esperados. Se persiste **cualquier grupo que haya
    sido descubierto al menos una vez** durante la sesión, aunque
    su Centralita estuviera caída en el instante del cierre
    (regla acumulativa de §7.2). El modo consulta posterior
    reconstruye exactamente la misma barra lateral con los mismos
    grupos visibles que vio el profesor en vivo.
20. **Modo consulta sobre sesiones del Nivel 2.** Las ejecuciones
    grabadas con la versión XMPP (sin información pública/privada)
    se siguen pudiendo consultar; el panel oculta la cabecera de
    composición pública/privada para esas ejecuciones, ya que el
    eje de visibilidad no existía en el Nivel 2.

### 10.6. Escenarios de catálogo público y modo examen

21. **Inyección desde el catálogo público.** El profesor abre el
    diálogo *"Probar escenario"* en la pestaña *Hitos públicos*,
    selecciona un hito y un escenario, y lo inyecta a un grupo.
    El seguimiento queda marcado con
    `procedencia_escenario = "publico"` y `hito_evaluado = "..."`,
    de modo que la pestaña *Resumen* puede agregar los resultados
    por hito.
22. **Modo examen — clave incorrecta.** En la pestaña *Modo
    examen*, el profesor introduce una clave que no coincide con
    `SUPERVISOR_CLAVE_EXAMEN`. El catálogo privado permanece
    oculto, no se carga el fichero del catálogo privado y un
    evento del log registra el intento sin exponer el catálogo.
23. **Modo examen — clave correcta.** Tras validar la clave, el
    banner *"Modo examen activo"* aparece en la cabecera, el
    catálogo privado se carga desde la ruta indicada en
    `config_profesor.yaml` (§8.4) y los escenarios privados son
    seleccionables en el diálogo. Pulsar Finalizar invalida el
    modo examen.
24. **Inyección colaborativa con grupos suficientes.** El
    profesor selecciona un escenario colaborativo que requiere
    dos grupos. El registro REST tiene tres grupos descubiertos;
    el diálogo obliga a elegir dos. El supervisor abre dos
    seguimientos (uno por grupo) marcados con el mismo
    `escenario_id`, los inyecta dentro de la ventana declarada y
    presenta en *Resumen* el indicador de coherencia colaborativa
    según `criterio_coherencia_colaborativa`.
25. **Inyección colaborativa con grupos insuficientes.** El
    profesor selecciona un escenario que requiere tres grupos,
    pero el registro REST solo expone dos. El escenario aparece
    deshabilitado en el diálogo con la leyenda *"Requiere 3
    grupos públicos descubiertos"*; no es inyectable hasta que el
    descubrimiento liste al menos tres grupos.

---

## 11. Decisiones pendientes para validar con el profesor

Antes de comenzar la implementación conviene cerrar las siguientes
cuestiones:

- **D1**. Si en el registro central pueden coexistir entradas del
  Nivel 2 y del Nivel 3 (mismo proyecto `villa-olivar` pero
  semántica distinta), cómo distinguirlas. **Propuesta del §5**:
  sub-proyecto diferenciado `villa-olivar-n3` declarado en el
  campo `proyecto` de `perfiles_registro`. Queda pendiente
  validar que el registro central acepta el filtrado por
  `proyecto` en el extremo `GET /agentes`; en caso contrario, se
  recurriría a un filtrado por puerto en el cliente.
- **D2**. Política ante grupos que registran tres públicos pero
  con dos centralitas (caso patológico): aviso en el log y
  exclusión, o tolerancia con desambiguación por la primera vista.
- **D3**. Reutilizar o no el cliente del coordinador del profesor
  publicado en `evaluacion-profesor:coordinador/cliente.py`. La
  reutilización ahorra duplicación pero exige que el supervisor
  importe del paquete `coordinador/`.
- **D4**. Estrategia ante el cambio de visibilidad en mitad de
  una sesión activa (un grupo cambia su composición sin
  reiniciar). Decisión por defecto: ignorar hasta el siguiente
  re-descubrimiento.
- **D5**. Origen exacto del catálogo público de §8: ¿se mantiene
  en `agente_profesor/escenarios.py` como diccionario Python (más
  cómodo para pruebas) o se externaliza a un YAML al lado del
  catálogo de examen para uniformar el formato? Decisión por
  defecto: mantener `escenarios.py` y permitir que el alumno lo
  inspeccione directamente como parte de la documentación de los
  hitos.
- **D6**. Ubicación recomendada y formato del catálogo privado de
  examen (§8.4). Propuesta por defecto:
  `~/.config/villa_olivar/escenarios_examen.yaml`, con cada
  escenario en formato YAML legible. Conviene fijar el esquema
  formal del fichero (idealmente compartido con `escenarios.py`
  mediante un modelo Pydantic en `dominio/escenario.py`) y la
  política de respaldo (no versionar, copia de seguridad cifrada).
- **D7**. Política de tiempo de la **ventana colaborativa**
  (§8.2): valor por defecto y forma de configurarlo. Propuesta:
  2 s por defecto, sobrescribible por el campo
  `coordinacion_requerida.ventana_segundos` de cada escenario.

> **Decisión cerrada en esta iteración.** La pregunta sobre el
> extremo *consultar_estado_grupo* (antes D1) **se descarta**:
> esta iteración no observa ni infiere el estado de los privados,
> de modo que la Centralita no tiene que exponer ningún extremo
> adicional sobre ellos (§6.2). Una iteración futura podrá
> reabrirla si se decide ampliar el alcance.

---

## 12. Plan de migración por fases

Una vez validados los escenarios y las decisiones D1-D7, la
implementación se aborda en seis fases incrementales. Cada fase
deja el supervisor en un estado funcional, lo que permite probar
con grupos reales sin esperar al final de la migración.

| Fase | Alcance | Comprobación |
|---|---|---|
| **F1** | Descubrimiento de grupos vía registro central, con los tres perfiles del §5 (`local`, `docker`, `servidor`) | Lista de grupos en la barra lateral coincide con `GET /agentes` del perfil activo; cambiar `perfil_registro_activo` y reiniciar produce la lista del perfil nuevo sin tocar código. |
| **F2** | Sondeo A2A del estado de los públicos | Pestaña *Estados* muestra los públicos descubiertos con estado real. |
| **F3** | Inyección A2A de alertas (catálogo público) con `AlertaEmergencia` y trazabilidad al hito evaluado | El diálogo *"Probar escenario"* presenta los hitos del catálogo público; al inyectar a una Centralita pública, el seguimiento queda marcado con `hito_evaluado` y `procedencia_escenario = "publico"`. |
| **F4** | Refactor del frontend para vista general + vista por grupo en las cuatro pestañas | Al cambiar de grupo en la barra lateral, las cuatro pestañas filtran correctamente; cabecera del grupo muestra la composición pública observada y los roles privados esperados (solo informativo). |
| **F5** | Modo examen y escenarios colaborativos (§8.3, §8.2) | El catálogo privado solo se desbloquea con la clave correcta; un escenario colaborativo de N grupos genera N seguimientos correlacionados y la métrica de coherencia colaborativa aparece en *Resumen*. |
| **F6** | Pruebas integradas y manual de uso | Suite de pruebas automatizadas y `README.md` actualizado. |

> En el alcance original había una fase intermedia **F4 — Inferencia
> del estado de los privados a través de la Centralita** (sondeo
> `consultar_estado_grupo`). Se ha retirado de esta iteración por
> decisión de diseño (§6.2 y §7.3): los privados no se sondean ni
> se infieren; la pestaña *Estados de agentes* queda reservada
> para los públicos.

---

*Plan de adaptación del agente del profesor — Proyecto Villa Olivar
— Nivel 3 — Sistemas Multiagente — Universidad de Jaén*
