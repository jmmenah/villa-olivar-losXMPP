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
  del servicio es configurable por perfil (Docker o servidor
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

El supervisor combina **dos capas** de modelos:

- Los **modelos vinculantes del contrato externo**, que viajan
  en los `DataPart` de las llamadas A2A entre el supervisor y los
  agentes públicos del grupo: `AlertaEmergencia`,
  `InformeResolucion`, `InformeActuacion`, `EventoTraza`,
  `ConsultaEstado`, `EstadoAgente` y `AgentCard`. La rama origen
  es `evaluacion-profesor`; en esta rama
  (`agente-profesor-emergencias-nivel3`) el paquete `contrato/`
  está **fusionado en la raíz del proyecto** para que el
  supervisor disponga localmente de los modelos al validar las
  ``AlertaEmergencia`` que emite y los ``InformeResolucion`` que
  recibe, y para que los 62 tests del bloque
  `tests/profesor/modelos/` se ejecuten dentro de la propia suite.
  Los grupos los reciben mediante la misma fusión desde
  `evaluacion-profesor`. El detalle observable por el alumno está
  en `docs/contrato_supervisor_nivel3.md`. Esta sección **no
  redefine esos modelos**: los referencia.
- La **estructura interna** que el supervisor mantiene por grupo
  en memoria a partir del registro REST y de las respuestas A2A
  acumuladas; es estado privado del supervisor y no se publica al
  alumno.

Estructura interna por grupo:

```text
GrupoEvaluado
├── id_grupo            (cadena; coincide literalmente con el campo `grupo` del registro REST)
├── nombre              (cadena legible)
├── url_centralita      (siempre presente; es pública por contrato)
├── presencia_en_registro          (activo | parcial | ausente; véase §7.2)
├── instante_primer_descubrimiento (timestamp; nunca se borra una vez fijado)
├── instante_ultima_presencia      (timestamp de la última ronda en que se vio)
├── publicos: list[AgentePublico]
│   └── AgentePublico
│       ├── rol         ("bomberos" | "sanitario" | "policia" | "municipal")
│       ├── url
│       ├── estado_observado    (operativo | degradado | no_responde)
│       └── ultima_observacion  (timestamp)
├── roles_privados_esperados: list[str]    (solo informativo: roles deducidos)
├── seguimientos: list[Seguimiento]   (estructura ya existente; cada uno encapsula la AlertaEmergencia enviada, el InformeResolucion recibido y los EventoTraza extraídos)
└── log: list[EventoLog]
```

Reglas de derivación:

- Los **dos públicos** del grupo se obtienen filtrando el registro
  central por el campo `grupo` y excluyendo el rol `centralita`.
- Los **dos roles privados esperados** son los **dos roles que
  faltan** del conjunto
  `{bomberos, sanitario, policia, municipal}` tras quitar los
  dos públicos. Se conservan únicamente como **información de
  composición** para la cabecera de cada grupo en el panel (saber
  qué especialistas son privados por contrato), **sin consultar
  su estado** a la Centralita: en esta iteración el supervisor no
  observa ni infiere el estado de los privados; lo único que el
  supervisor llega a saber de un privado es lo que aparece en la
  `traza_participacion` del `InformeResolucion` que devuelva la
  Centralita.
- Si en un grupo aparecen más o menos de dos públicos en el
  registro central (caso patológico), se anota en el log de la
  sesión y se conserva el conjunto observado tal cual; la lista
  de roles privados esperados queda vacía o se acota a lo que sea
  consistente con la combinatoria.

> **Nota sobre la AlertaEmergencia.** El supervisor envía
> `AlertaEmergencia` con un único campo de contenido obligatorio
> (`texto`) y deja a la Centralita la responsabilidad de
> clasificar (`tipo_emergencia`, `prioridad`). Por tanto, la
> clasificación no entra como dato de entrada del supervisor, sino
> que aparece como dato observado en el `InformeResolucion`
> resultante. El catálogo de escenarios (§8) sí construye y
> serializa instancias de `AlertaEmergencia`, pero su rol es el
> de **generador de inyecciones**, no el de pre-clasificador.

---

## 5. Configuración del registro central de agentes

El supervisor descubre los grupos consultando el **registro central
REST** documentado en `doc/registro_rest_para_clientes.md`. Igual
que ocurre con la conexión XMPP y con el servidor LLM del `config.yaml`
raíz del proyecto (perfiles análogos a los del bloque XMPP/LLM del Nivel 2),
el registro central puede vivir en **tres ubicaciones distintas**
según el entorno en el que el profesor ejecute el supervisor. La
elección se hace cambiando un único campo en
`agente_profesor/config_profesor.yaml`, sin tocar el código.

### 5.1. Perfiles de conexión

Para no multiplicar configuraciones operativas, el supervisor
mantiene **dos perfiles** del registro REST: el habitual en
desarrollo y autoevaluación, y el del laboratorio docente para el
día del examen.

| Perfil | Cuándo se usa | URL base por defecto |
|---|---|---|
| `docker`   | Servicio REST levantado por la pila Docker de `ssmmaa-infraestructura` en el ordenador del profesor (puerto reenviado al anfitrión). Es el perfil de autoevaluación y desarrollo. | `http://localhost:8020` |
| `servidor` | Servicio REST del laboratorio docente (Sinbad2), accesible solo desde la red del laboratorio. **Único perfil utilizado el día del examen.** | `http://sinbad2.ujaen.es:8020` |

El supervisor **no** ofrece un perfil para un servicio REST
arrancado a mano fuera de Docker. La pila `ssmmaa-infraestructura`
cubre tanto el laboratorio del profesor como cualquier portátil
con Docker disponible, sin pasos manuales adicionales.

### 5.2. Estructura propuesta en `config_profesor.yaml`

```yaml
perfiles_registro:
  docker:
    url_base: "http://localhost:8020"
    proyecto: "villa-olivar"
    timeout_descubrimiento: 5      # segundos
  servidor:
    url_base: "http://sinbad2.ujaen.es:8020"
    proyecto: "villa-olivar"
    timeout_descubrimiento: 5

perfil_registro_activo: "docker"
```

- **`url_base`**: raíz del servicio REST. El supervisor compone los
  extremos a partir de ella (`{url_base}/agentes`,
  `{url_base}/agentes/{id}`, …) sin volver a fijar literalmente ninguna URL
  en los módulos Python.
- **`proyecto`**: identificador del proyecto (en inglés
  *namespace*) en el catálogo del registro central. Para esta
  asignatura el catálogo declarado en `sinbad2.ujaen.es:8020` es
  `villa-olivar` (valor único; no hay sufijo `-n3`). La
  coexistencia con sesiones del Nivel 2 no se modela en este
  registro porque el N2 utiliza XMPP y no se inscribe aquí; por
  tanto, el filtrado por `proyecto` basta para acotar los agentes
  del despliegue.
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
serializada. El modelo Pydantic vinculante es
`AlertaEmergencia` del paquete `contrato/` (rama
`evaluacion-profesor`, fichero `contrato/alerta_emergencia.py`)
y se publica al alumno en
`docs/contrato_supervisor_nivel3.md` §3.

**Centralita clasifica.** El único campo de contenido
obligatorio de `AlertaEmergencia` es `texto` (descripción libre
del incidente). El supervisor **no preasigna**
`tipo_emergencia` ni `prioridad`: es la Centralita la que
clasifica a partir del texto, y la clasificación aparece como
dato observado en el `InformeResolucion` resultante. Esta
decisión es consistente con la filosofía A2A (la Centralita es
el agente experto en clasificar) y con el catálogo de
escenarios del supervisor (§8), que genera instancias de
`AlertaEmergencia` con `texto` y, opcionalmente,
`hito_evaluado` y `coordinacion`.

**Destino único.** Todas las inyecciones del supervisor van a
las **Centralitas públicas** descubiertas en el registro REST.
La Centralita es el único punto de entrada externo del grupo en
el Nivel 3: los especialistas públicos no reciben inyecciones
directas. Esta regla simplifica el contrato externo y se respeta
tanto en los escenarios del catálogo público como en los del
catálogo privado de examen (§8).

El supervisor espera una respuesta con `Task` en estado
`completed` o `failed` y, en el primer caso, un `InformeResolucion`
en el `DataPart` de la respuesta. El `InformeResolucion`
(modelo `contrato/informe_resolucion.py`) lleva, además de la
clasificación y los `informes_especialistas`, una
`traza_participacion` obligatoria que es la evidencia que el
supervisor cruza con `doc/HITOS_EVALUACION.md` para validar
cada hito (véase contrato §4 y §7).

**Reglas de comportamiento esperado de la Centralita ante una
inyección.** El supervisor no juzga *a priori* la disposición de
los agentes del grupo; juzga *a posteriori* lo que la Centralita
entrega:

- **No se admite el rechazo directo del escenario.** Ante una
  `AlertaEmergencia` válida, la Centralita **nunca debe terminar
  la `Task` en `failed` ni dejarla sin respuesta**. Si carece de
  los recursos óptimos para atenderla, debe ofrecer la **mejor
  solución posible con lo que tenga a su disposición**, aunque
  ese resultado sea parcial o sub-óptimo. Esta entrega
  best-effort se persiste con su `estado_final` correspondiente
  (`parcial` o, en último caso, `no_resuelta`) y se evalúa contra
  los criterios del hito asociado.
- **Colaboración autónoma con otros grupos.** Aunque el escenario
  inyectado sea individual (`coordinacion_requerida = "individual"`,
  §8.2), la Centralita **puede decidir colaborar autónomamente
  con la Centralita de otro grupo** si sus propios especialistas
  —públicos o privados— no están disponibles o no son los
  adecuados para la emergencia. El supervisor no impone esta
  cooperación, pero la admite y la valora positivamente cuando se
  refleja en la `traza_participacion` con el campo `grupo_externo`
  (§4 del contrato). El destino sigue siendo siempre la
  Centralita pública del otro grupo, descubierta por la
  Centralita iniciadora en el mismo registro REST que usa el
  supervisor.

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
ronda de descubrimiento. La regla es **centrada en la Centralita**:
el supervisor utiliza la visibilidad principalmente para **enviar
escenarios**, y la Centralita es el único punto de entrada de las
inyecciones (§6.1); además, **algunos escenarios pueden resolverse
solo con la Centralita y los agentes privados del grupo**, sin
necesidad de que los especialistas públicos estén registrados. Por
tanto:

- **Activo.** La **Centralita del grupo figura en el registro REST
  y responde al sondeo A2A**, sea cual sea el número de
  especialistas públicos presentes (cero, uno o los dos
  esperados). El grupo es **inyectable**: el diálogo *"Probar
  escenario"* lo ofrece como destino para todos los escenarios
  del catálogo; los que solo necesiten Centralita + privados se
  resuelven íntegramente, y los que requieran un especialista
  público concreto reflejarán su ausencia en la traza si ese rol
  no estaba registrado. Color normal y contadores actualizados.
- **Parcial.** La Centralita está activa pero **falta alguno de
  los especialistas públicos esperados** (TTL caducado de un solo
  agente; el grupo declaró dos especialistas públicos en su
  Agent Card pero solo uno responde). Color de aviso y marca
  textual del rol caído. El grupo **sigue siendo inyectable** y
  el comportamiento es idéntico al estado *Activo* desde el punto
  de vista del envío; la marca es informativa para el profesor.
- **Ausente.** La **Centralita ya no figura en el registro** (o no
  responde al sondeo). El grupo **deja de ser inyectable**: el
  diálogo *"Probar escenario"* lo muestra deshabilitado con la
  leyenda *"Centralita caída desde HH:MM:SS"*. La entrada
  **sigue siendo seleccionable** para consultar los seguimientos
  y trazas acumulados; cuando la Centralita vuelva a aparecer en
  el registro (típicamente tras un reinicio del grupo), el
  indicador retoma *Activo* o *Parcial* automáticamente.

La consecuencia operativa de esta regla es que un grupo con dos o
incluso los tres especialistas públicos caídos **sigue siendo
evaluable** mientras su Centralita responda. Esto se alinea con el
modelo de visibilidad del Nivel 3 (la Centralita es el único punto
de entrada externo) y con la decisión D2 (§11): cualquier
inconsistencia en la inscripción se registra en el log y se
valida al ejecutar los escenarios, no por exclusión preventiva.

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
- **Pestaña *Modo examen*** (oculta por defecto). Se **muestra
  únicamente si el directorio `agente_profesor/escenarios/examen/`
  contiene ficheros `.yaml` válidos** en el momento del último
  escaneo (§8.3). No hay clave: el profesor habilita la pestaña
  copiando los YAML a la carpeta antes de la sesión y la
  deshabilita borrándolos al terminar. Mientras la pestaña esté
  visible, un banner *"Modo examen activo — N escenarios
  cargados"* aparece en la cabecera del panel.
- En vista por grupo, el selector de grupo aparece pre-rellenado
  con el grupo activo cuando el escenario es individual; cuando
  es colaborativo, el grupo activo entra como una de las
  selecciones obligatorias y el diálogo pide los demás.

### 7.6. Selector de fichero de persistencia (modo consulta)

En **modo consulta** la cabecera del panel incorpora una **segunda
fila** con un selector desplegable que lista todos los ficheros
SQLite presentes bajo `data/`. La mejora replica la implementada
en el supervisor del proyecto TicTacToe
(`web/supervisor_handlers.py` de la práctica
`TicTacToe`) y persigue el mismo objetivo pedagógico: que el
profesor pueda **cambiar de fichero `.db` sin reiniciar el
proceso** del supervisor.

Comportamiento:

- **Visibilidad.** El selector aparece **únicamente** cuando
  `app["modo"] == "consulta"`. En modo activo (cliente A2A
  conectado al registro REST y emitiendo `tasks/send`) está
  oculto: el fichero `.db` lo crea y mantiene el propio agente al
  arrancar.
- **Listado.** El extremo `GET /supervisor/api/consulta/bases-datos`
  recorre `data/` y devuelve los ficheros `.db` ordenados por
  *mtime* (más reciente primero). Para cada uno se devuelven
  `ruta`, `nombre`, `tamano_bytes`, `mtime` y `num_ejecuciones`
  (calculado abriendo el almacén; un `-1` indica que el fichero no
  es interpretable como almacén del supervisor y se mostrará
  deshabilitado en el selector).
- **Carga.** Pulsar una entrada del selector lanza
  `POST /supervisor/api/consulta/cargar` con `{"ruta": "data/…/<fichero>.db"}`.
  El extremo **valida** que la ruta resuelve dentro del directorio
  `data/` del proyecto (rechazo de *path traversal* con 400),
  cierra el almacén actual y abre el nuevo. El panel recarga el
  estado y el selector de ejecución se rellena con las del nuevo
  fichero.
- **Marca del fichero activo.** El listado incluye un campo
  `activa` que el frontend usa para destacar visualmente la
  entrada del fichero cargado en este momento.
- **Sin estado en vivo.** Como solo opera en consulta, la
  conmutación no afecta a ningún flujo SSE: el supervisor
  histórico no emite eventos. El selector de ejecución de la
  cabecera primaria sigue funcionando dentro del fichero activo;
  el selector de fichero conmuta entre ficheros distintos.

Esta separación —**selector de fichero** (segunda fila, modo
consulta) sobre **selector de ejecución** (primera fila, ambos
modos)— evita confundir las dos dimensiones: el fichero define
qué BD se consulta, la ejecución selecciona una sesión dentro de
esa BD.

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

### 8.1. Dos catálogos disyuntos, mismo formato y misma ubicación

El supervisor mantiene **dos catálogos** que el alumno puede o no
conocer según corresponda, pero **comparten formato y ubicación
dentro del proyecto**. La diferencia operativa es únicamente en
qué subdirectorio vive cada uno y cuándo aparece allí:

```text
agente_profesor/escenarios/
├── publicos/          versionado en git; transparente al alumno
│   ├── h1_e2_incendio_simple.yaml
│   ├── h3_e5_incendio_con_victima.yaml
│   └── ...
└── examen/            vacío salvo el día del examen
    └── .gitkeep        (el .gitignore excluye los .yaml de esta carpeta)
```

| Catálogo | Subdirectorio | Visibilidad para el alumno | Cuándo se carga |
|---|---|---|---|
| **Público** | `agente_profesor/escenarios/publicos/` | Visible en el panel y en el repositorio; el alumno puede leer cada fichero. | En cuanto los `.yaml` están en el directorio (siempre, por defecto). |
| **De examen** | `agente_profesor/escenarios/examen/` | No visible: la carpeta está vacía hasta el día del examen. | Solo si el profesor copia los `.yaml` a la carpeta antes de la sesión. |

**Estado actual del catálogo (versionado en esta rama):**

| Hito | Escenarios públicos | Modalidad |
|---|---|---|
| H1 — Infraestructura A2A + Centralita      | **9** (E1–E9)   | individuales |
| H2 — Tres agentes con comunicación         | **8** (E1–E8)   | individuales |
| H3 — Cinco agentes con coordinación        | **5** (E1–E5)   | individuales |
| H4 — Contract Net y respuesta al coordinador | **5** (E1–E5) | individuales |
| H5 — Interoperabilidad y cascada           | **5** (E1–E5)   | colaborativos (`grupos_minimos: 2`–`3`, `ventana_segundos: 5`–`8`) |
| H6 — Excelencia y robustez                 | **5** (E1–E5)   | 3 individuales + 2 colaborativos |
| **Total públicos**                         | **37**          | 30 individuales + 7 colaborativos |

Cada YAML del catálogo público lleva una cabecera de comentario
pedagógico que enumera los escenarios numerados del documento
`doc/HITOS_EVALUACION.md` (rama `desarrollo-nivel3`) que cubre, qué
demuestra el grupo si la prueba cierra correctamente y qué errores
típicos ayuda a detectar (sobre-despacho, sesgo de clasificación,
sub-priorización, ausencia de trazabilidad, etc.).

El **catálogo de examen** del profesor materializa adicionalmente las
**53 pruebas no anunciadas** del §2 del documento de hitos (20 de
latencia, 15 de completitud, 10 de precisión, 5 de malformadas, 3 de
negociación) en el directorio local
`agente_profesor/escenarios/examen/`. Estos YAML **no se versionan**
(`.gitignore` con `examen/*.yaml`, §8.3) y comparten formato con los
públicos, por lo que el cargador los procesa con la misma
implementación.

**Cada escenario es un fichero YAML autocontenido** que se carga
directamente en la interfaz del supervisor sin compilación ni
generación previa. El esquema (que el modelo
`contrato.escenario.Escenario` valida) recoge los mismos campos
para ambos catálogos:

```yaml
# agente_profesor/escenarios/publicos/h3_e5_incendio_con_victima.yaml
id: "h3-e5-incendio-con-victima"
hito_evaluado: "H3-E5"
descripcion: |
  Incendio en planta segunda con un vecino inconsciente atrapado.
  Exige coordinación entre Bomberos (extinción y rescate) y
  Sanitario (atención del herido).

alerta_emergencia:                              # → contrato.AlertaEmergencia
  texto: "Incendio en planta segunda con un vecino inconsciente atrapado en la calle Mayor 14"
  ubicacion:
    direccion: "Calle Mayor 14, Villa Olivar"
    latitud: null
    longitud: null
  informador: "coordinador-profesor"

criterio_aceptacion:                            # se evalúa sobre el InformeResolucion
  estados_finales_aceptables: ["resuelta", "parcial"]
  roles_requeridos: ["bomberos", "sanitario"]
  acciones_requeridas: ["evaluar_situacion", "atender_evacuados"]

coordinacion_requerida: "individual"            # o el bloque colaborativo de §8.2
```

Cuando el supervisor arranca, **recorre los dos subdirectorios**,
valida cada `.yaml` contra `contrato.escenario.Escenario` y lo
carga en memoria. Los ficheros mal formados se omiten con una
entrada en el log de la sesión. La validación incluye que `id`
sea único en toda la sesión: si dos ficheros declaran el mismo
`id`, el segundo se rechaza y el primero gana, con aviso en el log.

El supervisor genera el `id_emergencia` (UUID v4) en el momento de
la inyección y lo combina con los campos del YAML para construir
una instancia válida de `AlertaEmergencia`. Así el mismo escenario
puede inyectarse varias veces sin colisionar.

### 8.2. Escenarios individuales y escenarios colaborativos

El campo `coordinacion_requerida` clasifica el escenario desde
**la perspectiva del supervisor** (cuántas Centralitas debe
inyectar y bajo qué patrón temporal). **No restringe** la
estrategia que la Centralita receptora decida adoptar para
resolverlo (véase la nota *"Colaboración autónoma"* al final).

Dentro de cualquiera de los dos catálogos pueden coexistir dos
modalidades de inyección:

- **Individual.** El supervisor inyecta el escenario a la
  Centralita pública de **un único grupo**. El supervisor abre
  **un seguimiento** por inyección. Lo que la Centralita haga
  para resolverlo —recurrir solo a sus propios agentes o pedir
  ayuda a otro grupo— es **decisión autónoma del grupo**.
- **Colaborativa.** El supervisor inyecta el mismo escenario "a
  la vez" a las Centralitas públicas de **dos o más grupos**,
  dentro de una ventana temporal acotada (configurable; valor
  conservador por defecto 10 s, véase §11 D7). El éxito requiere
  que los grupos cooperen (reparto de recursos, intercambio de
  información de cobertura, etc.). El supervisor abre **un
  seguimiento por (escenario, grupo destino)** y, en la pestaña
  *Resumen*, presenta una vista agregada del escenario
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

> **Colaboración autónoma de la Centralita en escenarios
> individuales.** Que el supervisor inyecte un escenario como
> *individual* (única Centralita destinataria) **no impide** que
> esa Centralita decida cooperar con otra Centralita del aula si
> entiende que sus propios especialistas —públicos o privados— no
> bastan para atender la emergencia. La cooperación voluntaria es
> una respuesta válida y se valora positivamente cuando se
> documenta en la `traza_participacion` con el campo
> `grupo_externo` (§4 del contrato del supervisor). Es decir:
>
> - El **supervisor** clasifica el escenario y elige a quién lo
>   envía: una sola Centralita en *individual*, varias en
>   *colaborativa*.
> - La **Centralita** elige cómo resolverlo: intra-grupo,
>   inter-grupo, o mixto. La decisión es del grupo y aparece como
>   evidencia en la traza.
>
> Esta separación es coherente con la decisión D2 (§11): el
> supervisor no juzga preventivamente la disposición de los
> agentes, sino el resultado que la Centralita entrega.

### 8.3. Modo examen — flujo basado en presencia de ficheros

El **modo examen** del supervisor **no usa clave**: la disponibilidad
del catálogo de examen depende exclusivamente de **qué ficheros
contiene** `agente_profesor/escenarios/examen/`. Esto simplifica la
operativa y elimina secretos almacenados en variables de entorno o
en configuración.

Flujo operativo:

1. **Antes del día del examen.** La carpeta `escenarios/examen/`
   está vacía (solo el marcador `.gitkeep`). En cuanto el
   profesor o cualquier alumno arranca el supervisor, el catálogo
   de examen carga **cero escenarios** y la pestaña *Modo examen*
   del diálogo *"Probar escenario"* (§7.5) está **oculta**.
2. **El día del examen.** El profesor **copia o
   descomprime los ficheros `.yaml`** del catálogo de examen en
   `agente_profesor/escenarios/examen/` (típicamente desde un
   archivo cifrado o desde una memoria USB del profesor). Al
   arrancar el supervisor (o al pulsar *"Recargar catálogos"* en
   el panel), el escaneo recoge los nuevos ficheros, los valida
   y los carga.
3. **Durante el examen.** La pestaña *Modo examen* del diálogo
   pasa a estar **visible** y lista los escenarios cargados. Un
   banner *"Modo examen activo — N escenarios cargados"* aparece
   en la cabecera del panel para que el profesor identifique de
   un vistazo que el catálogo de examen está presente.
4. **Después del examen.** El profesor **borra los ficheros `.yaml`**
   de `escenarios/examen/` (o ejecuta `git clean -f -X
   agente_profesor/escenarios/examen/`, que respeta el
   `.gitignore`). Tras la siguiente recarga, la pestaña *Modo
   examen* vuelve a ocultarse y el catálogo queda inaccesible.
5. **Persistencia.** Los seguimientos inyectados desde el modo
   examen se persisten en la BD igual que los del catálogo
   público, marcados con `procedencia_escenario = "examen"` para
   poder agregarlos y separarlos a posteriori en el modo consulta.
   El contenido del YAML del escenario **no se persiste** en la BD
   más allá del `hito_evaluado` y la `AlertaEmergencia` enviada,
   de modo que borrar el fichero del directorio el día siguiente
   no compromete la confidencialidad del enunciado.

> **Seguridad operativa.** La confidencialidad del catálogo de
> examen recae en la **ausencia física del fichero** del directorio
> hasta el momento del examen. No hay clave ni autenticación que
> proteja el catálogo: si los `.yaml` están presentes, cualquier
> usuario con acceso al panel puede inyectarlos. Por tanto:
>
> - El profesor mantiene los `.yaml` del examen **fuera del
>   repositorio** hasta el día.
> - El `.gitignore` excluye `agente_profesor/escenarios/examen/*.yaml`
>   para evitar commits accidentales si un fichero se queda en la
>   carpeta tras la sesión.
> - El supervisor no expone los YAML por HTTP; solo enumera sus
>   metadatos (`id`, `hito_evaluado`, `descripcion`) en el diálogo
>   de inyección.

### 8.4. Almacenamiento y formato

- **Ubicación única.** Ambos catálogos viven en
  `agente_profesor/escenarios/{publicos,examen}/`. No hay
  catálogos externos al repositorio. El profesor maneja una
  carpeta del repositorio que vacía/rellena según convenga.
- **Un YAML por escenario** validado contra
  `contrato.escenario.Escenario`. El nombre del fichero es libre
  pero, por convención, se usa la plantilla
  `{hito_minusculas}_{secuencia}_{slug}.yaml`
  (p. ej. `h3_e5_incendio_con_victima.yaml`) para que el listado
  ordenado por nombre agrupe los escenarios por hito.
- **Sin generación de código.** El alumno (en el catálogo público)
  o el profesor (en el catálogo de examen) editan los YAML
  directamente. La carga en la interfaz es una operación de
  lectura: no hay paso de compilación ni de migración.
- **Carga inicial al arrancar.** El supervisor recorre los dos
  subdirectorios al iniciar el modo activo; el resultado queda en
  memoria. La interfaz expone un botón *"Recargar catálogos"* que
  vuelve a escanear ambos subdirectorios sin reiniciar el proceso.
- **En la BD SQLite**, cada seguimiento añade los campos
  `hito_evaluado` (cadena, posible nulo en sesiones anteriores) y
  `procedencia_escenario` (`"publico"` | `"examen"`) para permitir
  agregados por hito y separar las inyecciones del día del examen
  de las de calibración. El `id` del escenario también se persiste
  para correlacionar varios seguimientos de la misma plantilla.

### 8.5. Coherencia de los catálogos — validación previa al arranque

Antes de aceptar una inyección, el supervisor debe estar seguro de
que **todos los escenarios cargados son coherentes**: un YAML mal
formado o con incoherencias semánticas no debe inyectarse y, sobre
todo, no debe descubrirse a mitad de un examen. El proyecto incluye
por tanto **dos niveles de verificación**:

1. **Validación al arrancar del supervisor.** El cargador
   (`escenarios/cargador.py`) recorre los dos subdirectorios y
   aplica todas las reglas listadas más abajo. Si alguna falla:
   - en `escenarios/publicos/`, el supervisor **rechaza el
     arranque** del modo activo con un mensaje de error que indica
     el fichero y la regla incumplida;
   - en `escenarios/examen/`, el cargador descarta el fichero
     defectuoso, registra una entrada de error en el log de la
     sesión y continúa con los válidos, para no bloquear la
     sesión del examen entera por culpa de un solo YAML.
2. **Test de coherencia (`tests/agente_profesor/test_escenarios_coherencia.py`).**
   Un test específico parametrizado por fichero recorre los
   `.yaml` de los dos subdirectorios y aplica las mismas reglas
   fuera del proceso del supervisor. Se ejecuta como parte de la
   batería habitual y, por contrato del proyecto, debe pasar
   antes de cualquier sesión real. El test sirve además como
   ejemplo ejecutable de qué se considera un escenario válido.

Reglas de coherencia que ambas verificaciones aplican:

- **Sintaxis YAML válida.** El fichero abre con `yaml.safe_load`
  sin excepciones.
- **Esquema Pydantic.** El cuerpo valida frente a
  `contrato.escenario.Escenario` (`model_validate`).
- **`id` único.** Dentro del conjunto cargado (público + examen),
  no se repite ningún `id`.
- **`hito_evaluado` reconocible.** El código del hito sigue el
  patrón `^H\d+-E\d+$` (p. ej. `"H3-E5"`) y existe en la lista
  declarada en `doc/HITOS_EVALUACION.md` (cargada como tabla de
  referencia en tiempo de validación).
- **`alerta_emergencia.texto`** no vacío y de longitud ≥ 3
  caracteres (mismo límite que el modelo `AlertaEmergencia`).
- **`coordinacion_requerida` coherente.** Si es `"individual"`,
  no aparecen los campos del bloque colaborativo. Si es el bloque
  colaborativo, `grupos_minimos` es ≥ 2 y `ventana_segundos` está
  entre 1 y 30.
- **`criterio_aceptacion` aplicable.** Los `estados_finales_aceptables`
  son un subconjunto no vacío de `{resuelta, parcial, no_resuelta}`;
  los `roles_requeridos` son un subconjunto no vacío de
  `{centralita, bomberos, sanitario, policia, municipal}`; las
  `acciones_requeridas`, si las hay, respetan el patrón
  `snake_case` del campo `accion` de `EventoTraza`.
- **Coincidencia con el nombre del fichero.** Por convención, el
  nombre del fichero comienza con el `hito_evaluado` en minúsculas
  con guion bajo (p. ej. `h3_e5_*.yaml` para `H3-E5`). El test
  emite un aviso (no error) si la convención no se cumple.

Las dos verificaciones comparten implementación en un módulo
`agente_profesor/escenarios/validacion.py` para evitar
duplicación: el cargador y el test importan las mismas funciones
de validación.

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
| `agente_profesor/comportamientos/inyector.py` | Cambiar `request` FIPA por `tasks/send` A2A; serializar la `AlertaEmergencia` (modelo de `contrato/alerta_emergencia.py`). Aceptar **lotes colaborativos** (varios `tasks/send` dentro de la ventana de §8.2) y registrar el `hito_evaluado` + `procedencia_escenario` de cada inyección. |
| `agente_profesor/comportamientos/receptor.py` | Eliminar (la respuesta llega ya en la propia llamada A2A). |
| `agente_profesor/comportamientos/vigilante.py` | Adaptar tiempos de espera y semántica al ciclo A2A. |
| `agente_profesor/escenarios.py` | **Sustituido por el directorio** `agente_profesor/escenarios/` con dos subcarpetas `publicos/` y `examen/`, cada una con un YAML por escenario (§8.4). El módulo Python se reemplaza por un cargador que recorre los `.yaml` y los valida contra `contrato.escenario.Escenario`. |
| `agente_profesor/web/handlers.py` | Añadir parámetro de filtrado por grupo en cada extremo (`/api/state`, `/api/seguimientos`, `/api/resumen`, …); estructurar el JSON de salida con la composición de cada grupo. Nuevos extremos para listar el catálogo público por hito y listar el catálogo de examen **solo si la carpeta `escenarios/examen/` contiene ficheros** (§8.3). Nuevo extremo `POST /supervisor/api/recargar-catalogos` que vuelve a escanear ambas subcarpetas sin reiniciar el supervisor. Nuevos extremos del selector de fichero de persistencia (§7.6): `GET /supervisor/api/consulta/bases-datos` (lista los `.db` bajo `data/` con `nombre`, `tamano_bytes`, `mtime`, `num_ejecuciones` y marca el activo) y `POST /supervisor/api/consulta/cargar` (cierra el almacén actual y abre otro fichero, con validación de pertenencia a `data/` para rechazar *path traversal* con 400). Ambos solo disponibles en `app["modo"] == "consulta"`; en modo activo devuelven 404. |
| `agente_profesor/web/templates/supervisor.html` | Sin cambios estructurales; ampliar la cabecera de cada grupo con la composición pública/privada. |
| `agente_profesor/web/static/supervisor.js` | Conmutación de vista general/por grupo con el `grupoActivo` ya existente; renderizado por pestaña con el filtro aplicado. Diálogo del botón **"Probar escenario"** con sus dos pestañas (*Hitos públicos* y *Modo examen*); la pestaña *Modo examen* aparece o desaparece según la presencia de ficheros en `escenarios/examen/` (§7.5, §8.3), sin clave. Botón *"Recargar catálogos"* que invoca `POST /supervisor/api/recargar-catalogos`. |
| `agente_profesor/web/static/supervisor.css` | Estilos para la cabecera de composición pública/privada por grupo y para el banner *"Modo examen activo"*. |
| `agente_profesor/config_profesor.yaml` | Reemplazar la lista de grupos por el bloque `perfiles_registro` (docker/servidor) y el campo `perfil_registro_activo` definidos en §5. **No** se añade ninguna ruta de catálogo ni clave de examen: ambos catálogos viven en `agente_profesor/escenarios/{publicos,examen}/` por convención fija (§8.4). |

### 9.2. Archivos nuevos

| Archivo | Propósito |
|---|---|
| `agente_profesor/comportamientos/descubrimiento_a2a.py` | Consulta periódica al registro central (`GET /proyectos/villa-olivar/agentes`) y agrupación por el campo `grupo` que devuelve cada entrada. |
| `agente_profesor/dominio/grupo_evaluado.py` | Modelo de datos `GrupoEvaluado`, `AgentePublico` y `roles_privados_esperados` (puede vivir en un módulo `dominio/` nuevo dentro de `agente_profesor/`). |
| `agente_profesor/dominio/escenario.py` | Modelo de datos `Escenario` (Pydantic) con `id`, `hito_evaluado`, `descripcion`, `alerta_emergencia`, `criterio_aceptacion`, `coordinacion_requerida` y `criterio_coherencia_colaborativa` (§8.1). Compartido por el catálogo público y el de examen; validador de unicidad del campo `id` dentro del catálogo. |
| `agente_profesor/escenarios/` | **Directorio nuevo** con dos subcarpetas `publicos/` (versionada) y `examen/` (vacía salvo `.gitkeep`; los `.yaml` excluidos por `.gitignore`). Cada fichero `.yaml` describe un escenario independiente (§8.1, §8.4). |
| `agente_profesor/escenarios/cargador.py` | Recorre los dos subdirectorios al arrancar, valida cada YAML contra `Escenario` aplicando las reglas de coherencia de §8.5 y mantiene en memoria los dos catálogos. Expone también `recargar()` para que el botón *"Recargar catálogos"* del panel pueda forzar un nuevo escaneo sin reiniciar. Rechaza el arranque del modo activo si el catálogo público presenta errores. |
| `agente_profesor/escenarios/validacion.py` | Conjunto de funciones puras que aplican las reglas de coherencia de §8.5 a un escenario individual o a una colección. Compartido por el cargador y por el test de coherencia para evitar duplicación. |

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
4. **Caída de un grupo en mitad de la sesión.** La **Centralita
   del grupo desaparece del registro central** (heartbeat
   caducado tras 90 s). El supervisor **no** quita al grupo de la
   barra lateral: la entrada permanece visible con el indicador
   *Ausente* y la leyenda *"Centralita caída desde HH:MM:SS"*
   (§7.2), y el diálogo *"Probar escenario"* la muestra
   deshabilitada. Los seguimientos, eventos y trazas acumulados
   siguen siendo consultables. Si la Centralita reaparece en el
   registro (típicamente tras un reinicio del grupo), la entrada
   retoma *Activo* o *Parcial* automáticamente y vuelve a ser
   inyectable, sin perder el histórico acumulado.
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
    ni a la inyección. La barra lateral marca el grupo en estado
    *Ausente* (rojo) y el diálogo *"Probar escenario"* lo muestra
    **deshabilitado** con la leyenda *"Centralita caída desde
    HH:MM:SS"* (§7.2): mientras la Centralita no responda, el
    grupo deja de ser inyectable. El estado de los demás públicos
    del grupo se sigue reportando con normalidad mientras sus URL
    respondan, pero el grupo no acepta nuevos escenarios hasta
    que la Centralita reaparezca.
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
21. **Conmutación entre ficheros de persistencia sin
    reiniciar.** Con varios `.db` bajo `data/` (p. ej.
    `correccion_20260530.db` y `correccion_20260606.db`), el
    profesor selecciona uno distinto en el desplegable de la
    segunda fila de la cabecera (§7.6). El supervisor cierra el
    almacén activo, abre el nuevo, y el panel completo se rellena
    con su contenido (barra lateral, selector de ejecuciones,
    pestañas) sin reiniciar el proceso. El selector marca el
    fichero activo de forma visualmente distinta.
22. **Rechazo de ruta fuera de `data/`.** Una petición
    `POST /supervisor/api/consulta/cargar` con una ruta que
    apunta fuera del directorio `data/` del proyecto
    (p. ej. `../etc/passwd` o una ruta absoluta arbitraria)
    devuelve **HTTP 400** y el almacén activo no cambia. El
    selector solo ofrece ficheros listados por
    `GET /supervisor/api/consulta/bases-datos`, todos validados
    contra `data/`, así que el rechazo aplica únicamente cuando se
    invoca el extremo directamente desde fuera del panel.
23. **Endpoint solo disponible en modo consulta.** Una
    petición a `GET /supervisor/api/consulta/bases-datos` o a
    `POST /supervisor/api/consulta/cargar` durante el modo activo
    devuelve **HTTP 404** con un mensaje descriptivo. El selector
    de ficheros no aparece en la cabecera mientras el supervisor
    esté conectado al registro REST.

### 10.6. Escenarios de catálogo público y modo examen

24. **Inyección desde el catálogo público.** El profesor abre el
    diálogo *"Probar escenario"* en la pestaña *Hitos públicos*,
    selecciona un hito y un escenario, y lo inyecta a un grupo.
    El seguimiento queda marcado con
    `procedencia_escenario = "publico"` y `hito_evaluado = "..."`,
    de modo que la pestaña *Resumen* puede agregar los resultados
    por hito.
25. **Modo examen — carpeta vacía.** La carpeta
    `agente_profesor/escenarios/examen/` solo contiene `.gitkeep`.
    Al arrancar el supervisor (o tras *"Recargar catálogos"*) el
    cargador encuentra cero escenarios de examen y la pestaña
    *Modo examen* del diálogo *"Probar escenario"* permanece
    **oculta**. El banner *"Modo examen activo"* tampoco aparece
    en la cabecera. El log registra una entrada informativa
    "catálogo de examen: 0 escenarios".
26. **Modo examen — ficheros añadidos en caliente.** El profesor
    copia varios `.yaml` válidos a
    `agente_profesor/escenarios/examen/` mientras el supervisor
    está corriendo y pulsa *"Recargar catálogos"*. El cargador
    detecta los ficheros nuevos, los valida y los carga; la
    pestaña *Modo examen* aparece con los escenarios listados, y
    el banner *"Modo examen activo — N escenarios cargados"* se
    activa en la cabecera. Borrar los ficheros y volver a
    recargar deja la pestaña oculta otra vez.
27. **Inyección colaborativa con grupos suficientes.** El
    profesor selecciona un escenario colaborativo que requiere
    dos grupos. El registro REST tiene tres grupos descubiertos;
    el diálogo obliga a elegir dos. El supervisor abre dos
    seguimientos (uno por grupo) marcados con el mismo
    `escenario_id`, los inyecta dentro de la ventana declarada y
    presenta en *Resumen* el indicador de coherencia colaborativa
    según `criterio_coherencia_colaborativa`.
28. **Inyección colaborativa con grupos insuficientes.** El
    profesor selecciona un escenario que requiere tres grupos,
    pero el registro REST solo expone dos. El escenario aparece
    deshabilitado en el diálogo con la leyenda *"Requiere 3
    grupos públicos descubiertos"*; no es inyectable hasta que el
    descubrimiento liste al menos tres grupos.

### 10.7. Escenarios de coherencia de los catálogos

29. **Escenario público inválido bloquea el arranque del modo
    activo.** Uno de los ficheros de
    `agente_profesor/escenarios/publicos/` viola alguna regla de
    coherencia (§8.5): YAML mal formado, `id` duplicado,
    `hito_evaluado` con patrón incorrecto, `texto` vacío, etc. Al
    arrancar `profesor_main.py --modo activo`, el supervisor
    **rechaza el arranque** con un mensaje que identifica el
    fichero y la regla incumplida, y no inicia el cliente A2A. El
    test `test_escenarios_coherencia.py` ya hubiera detectado el
    mismo error antes de la sesión.
30. **Escenario de examen inválido se descarta sin bloquear.**
    Uno de los ficheros de `escenarios/examen/` viola una regla
    de coherencia. El cargador descarta ese fichero, registra una
    entrada de error en el log de la sesión con el motivo y carga
    el resto. La pestaña *Modo examen* aparece con los escenarios
    válidos y el profesor puede usarlos. Esta tolerancia evita que
    un error en un único YAML invalide la sesión del examen
    entera.
31. **Test de coherencia obligatorio antes del examen.** El
    profesor ejecuta `pytest tests/agente_profesor/test_escenarios_coherencia.py -v`
    antes de comenzar la sesión del examen. El test recorre los
    `.yaml` de los dos subdirectorios, aplica las mismas reglas
    de §8.5 que el cargador y falla con detalle si alguno no
    cumple. Es un paso del guion de verificación del día del
    examen.
32. **Recarga en caliente conserva la validación.** Al pulsar
    *"Recargar catálogos"* en el panel, el cargador vuelve a
    aplicar las reglas de coherencia a los ficheros recién
    añadidos o modificados; los inválidos se rechazan sin tocar
    el conjunto ya cargado, de modo que la sesión no se rompe
    parcialmente.

---

## 11. Decisiones de diseño cerradas

A lo largo de las iteraciones del plan se han ido cerrando todas
las decisiones inicialmente abiertas. Se conservan aquí como
trazabilidad del diseño y para que cualquier reapertura futura
pueda contrastarse con el razonamiento original.

- **D1**. ~~Coexistencia de entradas N2 y N3 en el registro
  central.~~ **Resuelta.** El registro REST de la asignatura
  expone un único catálogo `villa-olivar` y el Nivel 2 utiliza
  XMPP, no este registro, así que no hay coexistencia real de
  entradas. El campo `proyecto = "villa-olivar"` (§5) basta como
  filtro de los agentes que pertenecen al despliegue actual del
  Nivel 3.
- **D2**. ~~Política ante grupos con composición pública
  inconsistente (p. ej. tres públicos pero dos centralitas).~~
  **Resuelta.** Cualquier inconsistencia detectada en los agentes
  públicos de un grupo (más o menos de tres registros, dos
  centralitas, roles repetidos, URL no alcanzable, etc.) se
  **registra como evento en el log de la sesión** del supervisor
  y el grupo se mantiene en la barra lateral con el indicador de
  presencia (*activo* / *parcial* / *ausente*) que corresponda.
  **No se excluye al grupo de la lista descubierta**. La
  validación efectiva del comportamiento del grupo se produce
  cuando el profesor ejecuta un escenario contra él: el resultado
  de la tarea inyectada (`InformeResolucion` recibido, su
  `traza_participacion`, los plazos cumplidos o no) es la
  evidencia que se cruza con los hitos para evaluar al grupo
  (§7.2 y §6.2). De este modo el supervisor no juzga
  preventivamente la inscripción, sino la respuesta observada.
- **D3**. ~~Reutilizar o no el cliente del coordinador
  publicado en `evaluacion-profesor:coordinador/cliente.py`.~~
  **Resuelta.** La reutilización **se llevará a cabo en una
  iteración posterior**, una vez verificado el supervisor en esta
  rama (`agente-profesor-emergencias-nivel3`). El flujo previsto:
  1) cerrar la implementación y validación del supervisor aquí;
  2) actualizar la rama `evaluacion-profesor` para incorporar
  todo lo necesario para la sesión del examen, incluyendo —si
  procede— la unificación del cliente A2A en `coordinador/` para
  evitar duplicación entre el supervisor y la batería de pruebas
  del 25 %. Hasta esa segunda iteración, el supervisor del Nivel
  3 puede mantener su propio cliente HTTP basado en `httpx` sin
  importar de `coordinador/`.
- **D4**. ~~Estrategia ante el cambio de visibilidad en mitad
  de una sesión activa.~~ **Resuelta.** Mantiene la propuesta
  por defecto: el supervisor **ignora cualquier cambio de
  composición pública dentro de una sesión activa** y lo aplica
  únicamente en la siguiente ronda de re-descubrimiento (§5.3,
  cada 60 s). El cambio queda registrado en el log para
  trazabilidad, pero no afecta a los seguimientos en curso. El
  alumno que reinicia sus agentes durante la sesión recupera la
  visibilidad anterior si la nueva inscripción es coherente con
  la previa; los seguimientos abiertos no se invalidan.
- **D5**. ~~Origen del catálogo público.~~ **Resuelta.** Ambos
  catálogos (público y de examen) viven en
  `agente_profesor/escenarios/{publicos,examen}/` como ficheros
  YAML autocontenidos validados contra `contrato.escenario.Escenario`
  (§8.4). El catálogo público está versionado; el de examen lo
  rellena el profesor el día de la prueba.
- **D6**. ~~Ubicación y formato del catálogo privado de examen.~~
  **Resuelta.** Vive dentro del repositorio en
  `agente_profesor/escenarios/examen/`, con `.gitignore` que
  excluye los `.yaml` para evitar commits accidentales. Sin clave
  ni fichero cifrado: la confidencialidad recae en la **ausencia
  del fichero** hasta el día del examen (§8.3). Mismo formato y
  esquema que el catálogo público.
- **D7**. ~~Política de tiempo de la **ventana colaborativa**
  (§8.2): valor por defecto y forma de configurarlo.~~
  **Resuelta — política conservadora.** Se prioriza la
  **probabilidad de éxito funcional** del escenario colaborativo
  sobre la simulación realista de simultaneidad. Valores fijados:
  - **`ventana_segundos` por defecto: 10 s** (en lugar de los 2 s
    que se proponían inicialmente). Con un margen amplio, todas
    las Centralitas tienen tiempo suficiente para recibir la
    `AlertaEmergencia` aunque alguna esté momentáneamente lenta
    (LLM cargado, GC, latencia de red del aula).
  - **Sobrescribible por escenario** mediante
    `coordinacion_requerida.ventana_segundos`, con valores
    permitidos entre 1 y 60 s.
  - **`timeout_informe` colaborativo**: 240 s (un 33 % más que el
    valor individual de §6.3 — 180 s), porque la cooperación
    inter-grupo añade carga conversacional adicional al LLM.
  Estos valores podrán afinarse al alza si las primeras sesiones
  reales muestran tasas de fallo por tiempo; nunca a la baja sin
  validación empírica previa.

> **Decisión cerrada en esta iteración.** La pregunta sobre el
> extremo *consultar_estado_grupo* (presente en versiones
> anteriores del plan) **se descarta**: esta iteración no observa
> ni infiere el estado de los privados, de modo que la Centralita
> no tiene que exponer ningún extremo adicional sobre ellos
> (§6.2). Una iteración futura podrá reabrirla si se decide
> ampliar el alcance.

---

## 12. Plan de migración por fases

Validados los escenarios de §10 y cerradas las decisiones D1-D7
de §11, la implementación se aborda en seis fases incrementales.
Cada fase deja el supervisor en un estado funcional, lo que
permite probar con grupos reales sin esperar al final de la
migración.

| Fase | Alcance | Comprobación |
|---|---|---|
| **F1** ✅ | Descubrimiento de grupos vía registro central, con los dos perfiles del §5 (`docker` y `servidor`) | Lista de grupos en la barra lateral coincide con `GET /agentes` del perfil activo; cambiar `perfil_registro_activo` y reiniciar produce la lista del perfil nuevo sin tocar código. **Completada**: `agente_profesor/config_profesor.yaml`, `agente_profesor/dominio/grupo_evaluado.py` y `agente_profesor/comportamientos/descubrimiento_a2a.py` materializados; 45 tests unitarios pasan (regla acumulativa, cliente HTTP con `MockTransport`, tarea periódica). |
| **F2** ✅ | Sondeo A2A del estado de los públicos | Pestaña *Estados* muestra los públicos descubiertos con estado real. **Completada**: `agente_profesor/comportamientos/sondeo.py` (cliente JSON-RPC `tasks/send` con `ConsultaEstado`, función pura `aplicar_estado_observado`, bucle `TareaSondeoPeriodico`) y `agente_profesor/comportamientos/vigilante.py` (regla pura `debe_caducar_seguimiento` + esqueleto `TareaVigilanciaSeguimientos` listo para F3); `AgentePublico` ampliado con `EstadoObservado` (`operativo`/`degradado`/`no_responde`/`sin_sondear`); 32 tests unitarios nuevos con simuladores `httpx.MockTransport` (77 totales F1+F2). **Refactor posterior tras la fusión de `contrato/`** (commit `3c512f5`): `_construir_payload_consulta` instancia `contrato.consulta_estado.ConsultaEstado` y serializa con `model_dump(mode="json", exclude_none=True)`; `_interpretar_respuesta_jsonrpc` valida la respuesta del agente con `EstadoAgente.model_validate` y `ValidationError` se traduce a `DEGRADADO`. La comprobación adicional "rol declarado ≠ rol esperado" sigue aplicándose en cascada tras la validación estructural. |
| **F3** ✅ | Inyección A2A de alertas (catálogo público) con `AlertaEmergencia` y trazabilidad al hito evaluado. Incluye la materialización de `agente_profesor/escenarios/publicos/*.yaml` y el cargador `escenarios/cargador.py` (§8.1, §8.4). | El diálogo *"Probar escenario"* presenta los hitos del catálogo público leídos del directorio; al inyectar a una Centralita pública, el seguimiento queda marcado con `hito_evaluado` y `procedencia_escenario = "publico"`. **Completada**: modelo `Escenario` con `CoordinacionRequerida` y `CriterioAceptacion` (`agente_profesor/dominio/escenario.py`); paquete `agente_profesor/escenarios/` con `validacion.py` (reglas del §8.5), `cargador.py` (público estricto + examen tolerante), directorios `publicos/` y `examen/` con `.gitignore`; `seguimientos.py` reescrito para N3 (sin fase `ACEPTADO`, con `escenario_id`, `hito_evaluado`, `procedencia_escenario`, `task_id`, `traza_participacion`); `comportamientos/inyector.py` reescrito sobre `httpx` con `ClienteInyectorAlertas`, `aplicar_resultado_a_seguimiento` y `OrquestadorInyeccion` (individual + colaborativo); 94 tests unitarios nuevos con simuladores `httpx.MockTransport` y stubs (171 totales F1+F2+F3). **Catálogo público materializado tras F6** (commit `44e8f4f`): 37 escenarios YAML versionados en `agente_profesor/escenarios/publicos/` cubriendo los seis hitos según el documento `doc/HITOS_EVALUACION.md` (9 H1 + 8 H2 + 5 H3 + 5 H4 + 5 H5 + 5 H6; 30 individuales + 7 colaborativos). El catálogo de examen (53 pruebas del §2) vive localmente en `escenarios/examen/` sin versionar. **Refactor posterior tras la fusión de `contrato/`** (commit `3c512f5`): `_construir_alerta` devuelve `contrato.alerta_emergencia.AlertaEmergencia` ya validada (errores de plantilla del catálogo se detectan antes de salir a la red); `inyectar_alerta` recibe la `AlertaEmergencia` y la serializa con `model_dump(mode="json", exclude_none=True)`; `_interpretar_respuesta` valida la respuesta con `InformeResolucion.model_validate` y distingue dos modos de fallo Pydantic: cuando todos los errores son sobre `traza_participacion` considerada como un todo (`loc == ("traza_participacion",)`), `INCOMPLETO` (regla §4.3); cualquier otro error de validación, incluidos los `EventoTraza` individuales con `loc` más largo, `FALLIDO`. `CriterioAceptacion` se tipifica con los enumerados del contrato (`tuple[EstadoFinal, ...]` y `tuple[RolAgente, ...]`); como los enums heredan de `str`, los serializadores del panel y la métrica de coherencia colaborativa siguen funcionando sin cambios. |
| **F4** ✅ | Refactor del frontend para vista general + vista por grupo en las cuatro pestañas | Al cambiar de grupo en la barra lateral, las cuatro pestañas filtran correctamente; cabecera del grupo muestra la composición pública observada y los roles privados esperados (solo informativo). **Completada**: serializador puro `agente_profesor/web/serializacion_n3.py` que traduce `dict[str, GrupoEvaluado]` → JSON del panel (sidebar acumulativa, presencia §7.2 centrada en la Centralita con flag `inyectable`, composición pública observada, roles privados esperados informativos, contadores `seguimientos_total/ok/ko` y `publicos_operativos`); `_construir_estado` aplica el serializador si el agente expone `registro_grupos_evaluados` y cae al legacy en caso contrario; `_resumen_metricas` y `_csv_seguimientos` adaptados al autómata N3 (latencia única `latencia_total_ms`, columnas `escenario_id`/`hito_evaluado`/`procedencia_escenario`); frontend refactorizado en `supervisor.js`/`supervisor.css`: barra lateral con indicador de presencia (verde/ámbar/rojo + leyenda *"Centralita caída desde HH:MM:SS"*), cabecera por grupo con composición pública y privados esperados, pestaña *Estados de agentes* reservada a públicos con columnas `Rol`/`URL A2A`/`Estado observado`/`Detalle`/`Emergencia actual`/`Último sondeo`, selector del diálogo *"Probar escenario"* que deshabilita los grupos AUSENTES; 24 tests unitarios nuevos (serializador puro + integración del handler) sobre 195 totales F1+F2+F3+F4. |
| **F5** ✅ | Modo examen y escenarios colaborativos (§8.3, §8.2) | La pestaña *Modo examen* aparece solo si `agente_profesor/escenarios/examen/` contiene ficheros válidos; un escenario colaborativo de N grupos genera N seguimientos correlacionados y la métrica de coherencia colaborativa aparece en *Resumen*. Botón *"Recargar catálogos"* funcional sin reiniciar el supervisor. **Completada**: dos serializadores puros (`web/serializacion_escenarios.py` agrupa los catálogos por hito con la cabecera `modo_examen_activo`/`grupos_publicos_inyectables`; `web/coherencia_colaborativa.py` calcula la *resolución uniforme* sobre cada lote correlacionado por `id_emergencia`, complementada con la cobertura de roles requeridos); tres handlers nuevos en `web/handlers.py` (`GET /supervisor/api/catalogo-escenarios`, `POST /supervisor/api/recargar-catalogos`, `POST /supervisor/api/probar-escenario` con validación de modalidad individual/colaborativa, grupos inyectables y `grupos_minimos`); `_construir_estado` propaga `examen` y `lotes_colaborativos` al JSON del panel; frontend rediseñado (`supervisor.html`/`supervisor.js`/`supervisor.css`): banner *"Modo examen activo — N escenarios cargados"* bajo la cabecera, diálogo *"Probar escenario"* con dos pestañas (*Hitos públicos* / *Modo examen* oculta hasta que la carpeta `examen/` se rellena), selector multi-grupo para colaborativos con deshabilitación cuando faltan Centralitas, botón *"Recargar catálogos"* en la cabecera del diálogo, nueva tabla *Coherencia colaborativa* en el *Resumen* con desglose `aceptables/total`, porcentaje y cobertura de roles; 40 tests unitarios nuevos con simuladores `aiohttp_client` + datos sintéticos (235 totales F1+F2+F3+F4+F5). |
| **F6** ✅ | Pruebas integradas y manual de uso | Suite de pruebas automatizadas y `README.md` actualizado. **Completada**: limpieza de los tests heredados del Nivel 2 (eliminados `test_agente_supervisor.py`, `test_escenarios.py`, `test_integracion_estados_agentes.py`, refactorizados `test_handlers.py` y `test_almacen_supervisor.py` para el autómata N3); test de integración nuevo `test_integracion_n3.py` que ejercita F1 → F2 → F3 con `httpx.MockTransport` (descubrimiento → sondeo → inyección individual y colaborativa, incluyendo casos de fallo y rechazo); **integración mínima** del `SupervisorEmergencias`: se deja de heredar de `spade.agent.Agent`, se elimina la dependencia XMPP y se arranca un servidor `aiohttp` con la `TareaDescubrimiento` (F1) que alimenta `registro_grupos_evaluados` para que `python profesor_main.py --modo activo` muestre la sidebar N3 real contra el registro REST del perfil activo; `profesor_main.py` simplificado para reflejar el nuevo arranque sin XMPP; nuevo capítulo §11 del README (manual de uso del Nivel 3) con arranque, lectura del sidebar, diálogo *"Probar escenario"*, modo examen, escenarios colaborativos, las cuatro pestañas, exportaciones CSV y troubleshooting; **suite completa en 309 tests** (todos pasan en 0.45 s sin `--continue-on-collection-errors`). **Integración completa del supervisor** (commit `5190e0b`): se incorporan al `SupervisorEmergencias` las tres piezas que F6 había dejado a `None` — `CargadorEscenarios` (carga al arranque con política estricta para los públicos y tolerante para examen, regla §8.5), `OrquestadorInyeccion` con `ClienteInyectorAlertas` (timeouts y ventana colaborativa leídos de `cadencias` del YAML) y `TareaSondeoPeriodico` con `ClienteSondeoPublicos` (cadencia y timeout también de `cadencias`); ahora `arrancar()` integra las cinco piezas en orden (cargador → web → orquestador → descubrimiento → sondeo) y `detener()` cierra en orden inverso. **Dos defectos del supervisor arreglados** en el mismo commit, descubiertos por los tests con simuladores: (1) `marcar_fallido` acepta `informe: Optional[dict] = None` y lo asigna a `self.informe` para que la auditoría manual pueda inspeccionar el cuerpo malformado tras un cierre FALLIDO (antes se perdía); (2) `SupervisorEmergencias.seguimientos` cambia de `dict[str, Seguimiento]` a `dict[tuple[str, str], Seguimiento]` con clave compuesta `(id_emergencia, grupo)` para que los N seguimientos de un lote colaborativo (§8.2) convivan en memoria sin sobrescribirse; la PK del esquema SQLite cambia también de `(ejecucion_id, id_emergencia)` a `(ejecucion_id, id_emergencia, grupo)`. **Dos baterías nuevas de tests de integración del supervisor** (commit `5190e0b`): `test_supervisor_contra_escenarios_publicos.py` (31 tests) parametrizado por hito × comportamiento sobre el catálogo público real (los 37 YAML versionados), `test_supervisor_contra_escenarios_examen.py` (27 tests) con un bloque sintético en `tmp_path/examen/` y un bloque sobre el catálogo local del profesor (las 53 pruebas no anunciadas del §2; se omite automáticamente si la carpeta está vacía). El módulo helper compartido `tests/agente_profesor/_helpers_supervisor.py` agrupa las primitivas reusables (construcción del supervisor en frío, gestores `MockTransport` por comportamiento, fábrica de grupo simulado). **Suite final: 429 tests** (309 N3 + 62 contrato + 58 nuevos de integración del supervisor) en ~40 s. |

> En el alcance original había una fase intermedia **F4 — Inferencia
> del estado de los privados a través de la Centralita** (sondeo
> `consultar_estado_grupo`). Se ha retirado de esta iteración por
> decisión de diseño (§6.2 y §7.3): los privados no se sondean ni
> se infieren; la pestaña *Estados de agentes* queda reservada
> para los públicos.

---

*Plan de adaptación del agente del profesor — Proyecto Villa Olivar
— Nivel 3 — Sistemas Multiagente — Universidad de Jaén*
