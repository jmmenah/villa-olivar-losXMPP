# Discusión — Servicio REST de registro de agentes públicos

> Documento de trabajo para consensuar el diseño y el plan de desarrollo del **servicio REST de registro de agentes** que el profesor debe poner a disposición del aula el día del examen del Nivel 3, y que además debe seguir siendo válido si la prueba se ejecutara con agentes distribuidos por Internet (con IP pública). Sustituye y amplía la breve referencia incluida en [`ARQUITECTURA.md` §5.4](ARQUITECTURA.md).

---

## 1. Contexto y restricciones

| # | Restricción | Implicación |
|---|-------------|-------------|
| R1 | Es un servicio **mantenido por el profesor**, no por los grupos. Los grupos lo consumen como cliente. | Hay que poder hacer despliegue y operación con coste mínimo (un solo proceso, un solo binario / contenedor). |
| R2 | El día del examen vivirá en `sinbad2.ujaen.es` y **todo el aula** lo usará simultáneamente. | Debe soportar carga concurrente de varios grupos (10-20 agentes públicos en simultáneo) sin caerse. |
| R3 | Los grupos también deben poder **probarlo en local** durante el desarrollo, sin acceso al servidor `sinbad2.ujaen.es`. | Se distribuye empaquetado (Docker) y arranca con una sola orden. |
| R4 | El servicio debe ser **válido también** para una prueba distribuida por Internet en la que los agentes tengan IP pública (ningún cambio en el contrato REST). | El esquema de datos no debe asumir red privada del aula; las URL de los agentes son cadenas opacas para el registro. |
| R5 | La cooperación cruzada entre grupos (Hito 5 y Hito 6) se basa exclusivamente en este registro. | El servicio es ruta crítica el día del examen; necesita observabilidad (logs/métricas) para diagnóstico en directo. |
| R6 | El registro **no participa en el plano de datos** de A2A: sólo indica "dónde está cada agente". Las tareas A2A viajan directamente entre agentes. | El servicio puede ser stateless desde el punto de vista del flujo de tareas; sólo guarda el inventario. |
| R7 | El registro **se aloja dentro del mismo contenedor Docker que el servidor XMPP** (Prosody), tanto en `sinbad2.ujaen.es` como en el `docker-compose` que se entrega a los grupos. | Una sola imagen, un solo contenedor por entorno y un solo `docker compose up` arrancan toda la infraestructura del aula (XMPP + registro). Reduce la fricción operativa el día del examen y evita que un grupo tenga que gestionar dos contenedores aislados durante el desarrollo. |
| R8 | La URL del registro es **un parámetro de configuración** que cada agente lee de `config.yaml`, no un valor hardcoded. | Los grupos pueden alternar entre el registro local (perfil de desarrollo) y el del aula (`sinbad2.ujaen.es`) sin tocar el código de los agentes, igual que ya hacen para el perfil XMPP y el perfil LLM. |

---

## 2. Casos de uso funcionales

> 🎯 **Principio rector:** el registro existe para responder a la pregunta *"¿qué agentes hay disponibles para resolver una emergencia de cierto tipo?"*, no para gestionar agentes individuales. **Las consultas son siempre por categoría de agente** (rol funcional), nunca por identificador concreto. Un cliente que necesita Bomberos pregunta *"dame todos los Bomberos disponibles"*; el registro le devuelve la lista, eventualmente vacía.

1. **Alta de un agente público al arrancar.** Un agente público (Centralita o uno de los dos especialistas elegidos por el grupo) se registra al iniciarse, indicando su grupo, **categoría** (rol) y URL.
2. **Heartbeat periódico.** El agente confirma que sigue vivo cada N segundos. Si no lo hace en un plazo configurable, el registro elimina automáticamente la entrada.
3. **Descubrimiento por categoría.** Es **el caso de uso principal**: cualquier cliente A2A pregunta al registro qué agentes hay disponibles para una categoría dada (`bomberos`, `sanitario`, …) y recibe la lista. La respuesta puede ser **vacía** si ningún grupo tiene publicado ese rol; el cliente debe gestionar ese caso con un comportamiento robusto (§13).
4. **Baja explícita al apagarse.** El agente, al detenerse ordenadamente, se da de baja.
5. **Inspección operativa por el profesor.** Durante el examen, el profesor necesita ver en directo qué agentes están vivos (panel sencillo o, al menos, un endpoint de listado completo agrupado por categoría).
6. **Reset entre sesiones.** Al iniciar el examen, el profesor quiere poder limpiar el registro a un estado vacío y empezar de cero.

### 2.1. Garantías de disponibilidad por categoría

| Categoría | Garantía | Razón |
|-----------|----------|-------|
| `centralita` | **Garantizada en todos los grupos.** Todo grupo registrado tiene su Centralita registrada (es la regla de visibilidad obligatoria). | Es la única categoría obligatoriamente pública por la regla del Nivel 3. |
| `bomberos`, `sanitario`, `policia`, `municipal` | **No garantizada.** Cada grupo elige cuáles dos especialistas publica; las otras dos categorías quedan privadas y no aparecen en el registro. Por tanto, una consulta puede devolver **lista vacía** si ningún grupo del aula publicó esa categoría. | La regla "3 públicos por grupo (1 obligatoria + 2 elegidas)" implica que cualquier categoría especialista puede no estar disponible. |

> ⚠️ **Implicación para el cliente:** un sistema robusto debe poder **terminar la tarea adecuadamente** (con éxito parcial o con un fallo informado) cuando el registro le devuelve una lista vacía para una categoría que necesita. Ver §13 (Robustez del cliente frente a categorías ausentes).

---

## 3. Multi-tenencia: el registro hospeda N proyectos

El servicio REST **no es exclusivo de Villa Olivar**: es un registro genérico que hospeda simultáneamente varios proyectos de la asignatura, cada uno con su propia ontología de categorías. Villa Olivar es **el primer proyecto** que se pondrá en producción; el siguiente puede ser un sistema de tres en raya, una subasta cooperativa o cualquier otro escenario multiagente.

### 3.1. Identificador de proyecto

Cada proyecto se identifica con una cadena `kebab-case` ASCII que cumple `^[a-z][a-z0-9-]{2,40}$`. Ejemplos válidos: `villa-olivar`, `tic-tac-toe`, `subasta-cooperativa`. El identificador aparece como segmento de la URL en todos los endpoints sobre agentes (§5) y como campo de configuración en `config.yaml` del agente (§13).

### 3.2. Configuración multi-proyecto del servidor

El servidor conoce los proyectos hospedados a través de un **fichero `proyectos.yaml` montado como volumen** en el contenedor Docker (ruta interna `/etc/registro/proyectos.yaml`). El fichero vive **fuera de la imagen**, lo que permite añadir un proyecto nuevo sin reconstruirla: edita el YAML y reinicia el contenedor (R7 sigue cumpliéndose porque la imagen sigue siendo la misma para todos los entornos).

Estructura del fichero:

```yaml
proyectos:
  villa-olivar:
    descripcion: "Sistema multiagente de respuesta a emergencias en Villa Olivar"
    categorias:
      - centralita
      - bomberos
      - sanitario
      - policia
      - municipal
    categoria_obligatoria: centralita     # opcional, sólo informativa
  # Plantilla para añadir un nuevo proyecto:
  # tic-tac-toe:
  #   descripcion: "Sistema multiagente para jugar al 3 en raya"
  #   categorias: [arbitro, jugador_x, jugador_o]
  #   categoria_obligatoria: arbitro
```

**Reglas:**

- El servicio carga `proyectos.yaml` **al arrancar**. No hay recarga en caliente: añadir o cambiar un proyecto exige reiniciar el contenedor (decisión deliberada para mantener la operación simple).
- Si el fichero falta, está mal formado o no define ningún proyecto, el contenedor termina con error en el arranque (fail-fast). Esto evita que un servicio "vivo pero sin proyectos" pase la verificación de salud.
- La lista de `categorias` de cada proyecto es **cerrada por proyecto**: cualquier `rol` que no aparezca en ese catálogo se rechaza con `400 Bad Request` (§5).
- `categoria_obligatoria` es informativa; el registro no fuerza que esa categoría esté siempre presente, sólo la documenta para el panel del profesor.

### 3.3. Catálogo del proyecto Villa Olivar

Para Villa Olivar se mantiene la ontología ya documentada en [`AGENTES_A2A.md`](AGENTES_A2A.md):

| Categoría (`rol`) | Descripción funcional | Habilidades típicas (no exhaustivas) |
|-------------------|------------------------|---------------------------------------|
| `centralita` | Coordinador del grupo. Recibe incidencias, clasifica y orquesta. **Siempre pública.** | `clasificar_emergencia`, `coordinar_respuesta`, `consultar_estado` |
| `bomberos` | Extinción de incendios, control de derrames químicos, rescate. | `evaluar_riesgo`, `planificar_intervencion`, `solicitar_recurso` |
| `sanitario` | Triaje, atención sanitaria, evacuación a hospitales. | `calcular_triaje`, `gestionar_evacuacion`, `evaluar_riesgo_sanitario` |
| `policia` | Perímetros, control de tráfico, evacuación civil. | `establecer_perimetro`, `gestionar_trafico`, `coordinar_evacuacion_civil` |
| `municipal` | Suministros, limpieza, apoyo logístico, restauración de servicios. | `gestionar_suministros`, `planificar_limpieza`, `apoyo_logistico` |

**Reglas estrictas para el campo `rol` en alta dentro del proyecto Villa Olivar:**

- Sólo se aceptan los cinco valores anteriores. Cualquier otro valor en `POST /proyectos/villa-olivar/agentes` se rechaza con `400 Bad Request` y mensaje claro que enumera el catálogo válido.
- El valor es siempre en minúsculas, sin tildes y sin espacios.
- Las categorías son cerradas: no se introducen categorías nuevas en este nivel sin un acuerdo previo del profesor (lo que requiere editar `proyectos.yaml` del servidor).

**Lo que define la categoría no son las habilidades.** Dos agentes de categoría `bomberos` pueden declarar habilidades distintas en su tarjeta (uno hace `evaluar_riesgo`, otro no), pero ambos comparten la categoría funcional. La granularidad fina (qué habilidades concretas tiene cada uno) está en la tarjeta de agente publicada en `/.well-known/agent.json`, no en el registro: el cliente que necesita una habilidad específica primero consulta el registro por categoría y luego revisa las tarjetas de los candidatos.

---

## 4. Modelo de datos propuesto

El proyecto al que pertenece el agente queda **implícito en la URL**: cualquier endpoint sobre agentes cuelga de `/proyectos/{proyecto}/...` (§5). Por tanto el registro de un agente no necesita repetir `proyecto` como campo del payload — se infiere del path del endpoint que lo creó.

Un registro mínimo por agente:

```json
{
  "id": "g1.bomberos",
  "grupo": "g1",
  "rol": "bomberos",
  "url_a2a": "http://192.168.1.11:8111",
  "url_agent_card": "http://192.168.1.11:8111/.well-known/agent.json",
  "alta": "2026-05-12T10:24:18Z",
  "ultimo_heartbeat": "2026-05-12T10:25:48Z"
}
```

**Decisiones tomadas:**

- **El `id` lo propone el agente** con la forma `<grupo>.<rol>` y el registro lo valida. La unicidad se exige **dentro del proyecto**, no globalmente: dos agentes con el mismo `id` (`g1.bomberos`) en proyectos distintos coexisten sin conflicto. Si dos agentes intentan registrarse con el mismo `id` **dentro del mismo proyecto**, el segundo recibe `409 Conflict`.
- **La `url_a2a` es opaca** para el registro: puede ser pública (`http://sinbad2.ujaen.es:...`) o privada (`http://192.168.1.11:8111`); el registro guarda la cadena tal cual la entrega el agente. Cumple R4.
- **El registro guarda sólo identidad y localización**, nunca capacidades. Los campos del registro se limitan a `id`, `grupo`, `rol`, `url_a2a`, `url_agent_card`, `alta` y `ultimo_heartbeat`. Cualquier consulta sobre habilidades, estado o cualquier otro detalle del dominio se hace **directamente al agente** vía A2A (descargando su `/.well-known/agent.json` desde `url_agent_card`). El registro **no** actúa como caché de información del dominio. Esto evita inconsistencias entre lo que el registro recuerda y lo que el agente realmente expone, a costa de una llamada adicional cuando el cliente necesita filtrar por habilidad. La decisión cierra el debate sobre `metadata.tarjeta_resumen`: no se incluye.
- **Junto al registro hay un campo interno `token_hash`** (SHA-256 del token autoenviado por el agente en el alta — ver §6) que el registro guarda en memoria pero **nunca devuelve en ninguna respuesta REST**. No aparece en el JSON de §5, ni en el listado administrativo, ni en los logs. Sirve sólo para autorizar `heartbeat` y `baja` del propio agente.

---

## 5. Endpoints REST propuestos

Todas las operaciones sobre agentes viven bajo el namespace `/proyectos/{proyecto}/...`. El núcleo del contrato son **dos rutas: alta por agente y consulta por categoría**, ambas dentro de un proyecto. El resto son operaciones de mantenimiento o de descubrimiento global del propio servicio.

### 5.1. Endpoint principal de descubrimiento

| Método | Ruta | Propósito | Respuesta |
|--------|------|-----------|-----------|
| `GET` | `/proyectos/{proyecto}/agentes/{rol}` | Devuelve la **lista** de agentes públicos vivos del proyecto cuya categoría es `{rol}`. El catálogo válido de `{rol}` lo define `proyectos.yaml` (§3.2). | `200 OK` con un *array* JSON (posiblemente vacío) de registros de agente. Si `{proyecto}` no está hospedado, `404 Not Found`. Si `{rol}` no es una categoría válida del proyecto, `400 Bad Request` con la lista de categorías válidas. |

Ejemplo de respuesta a `GET /proyectos/villa-olivar/agentes/bomberos`:

```json
[
  {"id": "g1.bomberos", "grupo": "g1", "rol": "bomberos", "url_a2a": "http://192.168.1.11:8111", ...},
  {"id": "g4.bomberos", "grupo": "g4", "rol": "bomberos", "url_a2a": "http://192.168.1.17:8141", ...}
]
```

Y a `GET /proyectos/villa-olivar/agentes/policia` cuando ningún grupo del aula publicó `policia`:

```json
[]
```

> 🎯 **Diseño deliberadamente orientado a categoría.** El cliente no pregunta por un agente concreto, pregunta por *"alguno de la categoría X dentro del proyecto Y"*. El registro responde con todos los disponibles (ver §14 para el comportamiento del cliente cuando la lista es vacía).

### 5.2. Consulta secundaria por id (re-lectura tras descubrimiento)

Una vez que un cliente ha hecho `GET /proyectos/{proyecto}/agentes/{rol}` y ha obtenido una lista de candidatos, **puede usar el `id` devuelto** para consultar a uno de ellos en concreto si lo necesita más tarde (por ejemplo, para refrescar su información sin reconsultar toda la lista, o para confirmar que sigue vivo antes de invocarlo). Esta consulta es **siempre secundaria** a una consulta previa por categoría.

| Método | Ruta | Propósito | Respuesta |
|--------|------|-----------|-----------|
| `GET` | `/proyectos/{proyecto}/agentes/id/{id}` | Devuelve un único registro del proyecto a partir del `id` que el cliente ya conoce (porque vino de un descubrimiento previo por categoría). | `200 OK` con el registro o `404` si el proyecto no está hospedado o el agente ya no existe (caducó o se dio de baja). |

> ⚠️ **Por qué la ruta es `.../agentes/id/{id}` y no `.../agentes/{id}`.** En §5.1 el segmento `{rol}` ya está usando esa posición para descubrimiento por categoría. Insertar `id/` evita la ambigüedad entre "categoría" e "identificador" y deja el contrato sin solapamientos dentro de cada proyecto.

### 5.3. Resto de endpoints (mantenimiento, administración, descubrimiento global y salud)

| Método | Ruta | Propósito | Cuerpo | Respuesta |
|--------|------|-----------|--------|-----------|
| `POST` | `/proyectos/{proyecto}/agentes` | Alta de un agente público dentro del proyecto. | JSON con `grupo`, `rol` (categoría del catálogo del proyecto), `url_a2a`, `url_agent_card` y `token` (cadena URL-safe ≥ 32 caracteres, autogenerada por el agente; ver §6). | `201 Created` con el registro completo (incluido `id`, sin `token` ni `token_hash`). `404` si el proyecto no existe; `400` si `rol` no está en su catálogo o `token` no cumple el formato; `409` si `id` ya estaba registrado en ese proyecto. |
| `POST` | `/proyectos/{proyecto}/agentes/id/{id}/heartbeat` | Confirmar que el agente sigue vivo. **Requiere cabecera** `Authorization: Bearer <token>` con el token suministrado en el alta (§6). | (vacío o JSON mínimo con la marca de tiempo del cliente) | `204 No Content`. `403 Forbidden` si la cabecera falta o el token no coincide. `404` si el id no existe. |
| `DELETE` | `/proyectos/{proyecto}/agentes/id/{id}` | Baja explícita. **Requiere cabecera** `Authorization: Bearer <token>` con el token del alta. | — | `204 No Content`. `403 Forbidden` si la cabecera falta o el token no coincide. `404` si el id no existe. |
| `GET` | `/proyectos/{proyecto}/agentes` | Listado completo del catálogo del proyecto, **agrupado por categoría**, sólo con fines administrativos del profesor. | — | `200 OK` con `{ "centralita": [...], "bomberos": [...], ... }` con las claves del catálogo del proyecto. |
| `GET` | `/proyectos` | Listado de los proyectos hospedados con su descripción y catálogo de categorías. Útil para descubrir qué hospeda el servidor sin tener que conocer los identificadores de antemano. | — | `200 OK` con un objeto `{ "proyectos": [{"id": "villa-olivar", "descripcion": "...", "categorias": ["centralita", ...]}] }`. |
| `POST` | `/admin/proyectos/{proyecto}/reset` | Vaciar el catálogo de **un proyecto concreto** (operación administrativa, sólo profesor). El reset no toca otros proyectos. | — | `204 No Content`. |
| `GET` | `/health` | Endpoint de comprobación de salud global. | — | `200 OK` con `{ "status": "ok", "proyectos_hospedados": ["villa-olivar"], "agentes_por_proyecto": { "villa-olivar": { "centralita": N, "bomberos": M, ... } } }`. |

**Resumen del contrato.** El descubrimiento se hace **siempre primero por categoría dentro de un proyecto** (§5.1); el `id` que devuelve esa consulta puede reutilizarse después por id concreto (§5.2) o quedarse como simple identificador para que el propio agente envíe heartbeats y se dé de baja (§5.3). Los grupos no deberían "memorizar ids ajenos" para invocar a otros directamente: si el agente cae y vuelve, su id puede cambiar; lo estable entre sesiones es la pareja (proyecto, categoría).

**Códigos de error contemplados:** `400` (cuerpo mal formado, `rol` no pertenece al catálogo del proyecto, `token` con formato inválido), `403` (token ausente o incorrecto en heartbeat o baja sobre id existente), `404` (proyecto no hospedado, o id inexistente en consulta secundaria, heartbeat o baja), `409` (id duplicado en alta dentro del mismo proyecto), `429` (cuota de heartbeat excesiva), `500` (error interno).

---

## 6. Identidad y autorización

### 6.1. Modelo elegido: autotoken por agente, persistente en disco

El registro **no exige autenticación pre-compartida** (ningún token entregado por el profesor antes del examen): cualquier agente puede darse de alta libremente. **Pero cada agente "cierra el pestillo" de su propia entrada en el momento del alta**, generando localmente un token aleatorio que vincula a su id en el registro. A partir de ese momento, sólo el agente que conoce el token puede modificar o eliminar esa entrada.

Esto cubre el modelo de amenaza relevante en el aula: un alumno **no puede alterar ni dar de baja agentes que no ha creado él**, aunque conozca su `id` (que es público en cualquier `GET /agentes/{rol}`). La protección es por agente, no por grupo, lo que **favorece la ejecución distribuida**: cada agente público (Centralita y los dos especialistas) gestiona el suyo de forma independiente y, si cada uno corre en una máquina distinta, no necesitan compartir secretos.

#### Generación y almacenamiento del token (lado agente)

- **Generación.** En la inicialización del agente: `secrets.token_urlsafe(32)` (256 bits de entropía, formato URL-safe).
- **Persistencia local.** Fichero `.runtime/tokens/{nombre_agente}.token` en el directorio del proyecto (la ruta exacta vive en `cliente_registro.py`). El fichero se crea la primera vez que el agente arranca y se reutiliza en arranques posteriores. Esto permite que un reinicio del propio agente conserve el control sobre su entrada en el registro (puede dar baja o continuar con heartbeats).
- **Limpieza voluntaria.** Si el alumno quiere "empezar de cero", borra `.runtime/tokens/`. La carpeta `.runtime/` está en el `.gitignore` para evitar publicar tokens al repositorio.
- **Por agente, no por grupo.** Cada agente público tiene su propio fichero de token. La Centralita, el Bombero y el Sanitario de un mismo grupo no comparten credenciales.

#### Vinculación con el registro (lado servidor)

- **Alta.** El agente envía el token en el cuerpo de `POST /proyectos/{proyecto}/agentes` (campo `token`). El registro **guarda sólo el hash SHA-256** del token, nunca el valor en claro. Los logs y los listados administrativos pueden mencionar el id del agente pero nunca filtran credenciales.
- **Operaciones autenticadas.** El agente envía la cabecera `Authorization: Bearer <token>` en:
  - `POST /proyectos/{proyecto}/agentes/id/{id}/heartbeat`
  - `DELETE /proyectos/{proyecto}/agentes/id/{id}`
- **Operaciones abiertas.** Las consultas de lectura (`GET /agentes/{rol}`, `GET /agentes/id/{id}`, `GET /proyectos`, `GET /agentes`, `GET /health`) son públicas: el registro es un directorio cuyo contenido se quiere descubrible.
- **Reset administrativo.** `POST /admin/proyectos/{proyecto}/reset` se sigue tratando como operación del profesor (su autorización es independiente — ver §15·3).

#### Códigos de error

- Cabecera `Authorization` ausente, mal formada o token incorrecto sobre un id existente → `403 Forbidden`.
- Token bien formado y el `id` no existe → `404 Not Found` (no `403`, para no filtrar la existencia del id a un atacante).
- Alta repetida del mismo `id` (con cualquier token) → `409 Conflict`. La forma legítima de cambiar de token es `DELETE` (autenticado) seguido de `POST` (con el token nuevo).

#### Persistencia del registro (lado servidor)

El `token_hash` vive en memoria junto al `RegistroAgente`. Cuando el contenedor del registro se reinicia (decisión §0: almacenamiento en memoria), todos los hashes desaparecen y los agentes se vuelven a dar de alta enviando su token persistido. La ventana de vulnerabilidad — "otro cliente podría hacerse pasar por mi agente entre el reinicio del registro y el momento en que mi agente vuelve a darse de alta" — es de segundos y la aceptamos: añadir persistencia para cerrarla viola §0 y obliga al servicio a gestionar credenciales en disco.

### 6.2. Alternativas valoradas y descartadas

| Opción | Por qué se descarta |
|--------|---------------------|
| **Sin autenticación.** Cualquiera puede mutar cualquier entrada. | Demasiado frágil incluso en el aula: una baja accidental durante el examen requeriría restaurar manualmente. |
| **Token compartido por grupo entregado por el profesor.** Más simple en lectura, pero exige distribución previa de tokens. | Coste operativo el día del examen (generar, distribuir, gestionar pérdidas) y peor para ejecución distribuida (3 agentes públicos comparten secreto). |
| **JWT firmado por el profesor.** Cripto fuerte. | Sobredimensionado para un servicio CRUD docente; introduce gestión de claves públicas/privadas que el alumno no necesita. |

> 🔑 **Lo que esto NO hace.** El token autenticado **sólo protege la mutación de la entrada del agente en el registro**. Las comunicaciones A2A entre agentes (envío de tareas, respuestas) tienen su propio modelo de autenticación basado en tarjetas y `agent.json`, fuera del alcance del registro REST.

---

## 7. Estrategia de heartbeat y TTL

Propuesta inicial coherente con [`ARQUITECTURA.md` §5.4](ARQUITECTURA.md):

- **Heartbeat:** cada **30 s** desde el agente.
- **TTL (tiempo de vida sin heartbeat antes de baja automática):** **90 s** (3 × heartbeat). Esto da margen para una pérdida ocasional de un heartbeat sin penalizar al agente.
- **Tarea de limpieza:** un *job* periódico interno del servicio que recorre el catálogo cada 30 s y elimina entradas con `ultimo_heartbeat` más antiguo que `now - TTL`.

**Decisión cerrada — el heartbeat es sólo señal de vida.** El `POST .../heartbeat` no actualiza ningún otro campo: sólo `ultimo_heartbeat`. Si un agente necesita reflejar un cambio en `url_a2a`, `url_agent_card` o cualquier otro campo de identidad/localización, **debe darse de baja y volver a darse de alta**. Esta regla mantiene el contrato simple (un endpoint, una responsabilidad) y evita la clase de bugs en los que el registro y los clientes quedan con visiones divergentes porque un heartbeat introdujo un cambio parcial.

---

## 8. Dos modos de despliegue

El servicio es **el mismo** en los dos modos; sólo cambia dónde se aloja y cómo se direcciona. En ambos casos el servicio REST se ejecuta **dentro del mismo contenedor Docker que el servidor XMPP** (Prosody): hay un único contenedor que expone simultáneamente el puerto XMPP (5222 / 8022) y el puerto del registro (8020). La justificación está en R7 (§1) y los detalles de empaquetado en §12 y §13.

### 8.1. Modo aula (día del examen)

- **Hospedaje:** instancia única en `sinbad2.ujaen.es:8020`, **co-alojada con el servidor XMPP** del aula. El contenedor Docker del Prosody de `sinbad2.ujaen.es` se extiende para arrancar también el proceso `uvicorn` del registro (ver §12).
- **Direccionamiento:** los agentes y el coordinador del profesor apuntan a `http://sinbad2.ujaen.es:8020` para el registro y a `sinbad2.ujaen.es:8022` para XMPP. Ambos endpoints viven en el mismo host y el mismo contenedor.
- **Las URL de los agentes registrados** son IP privadas del aula (`192.168.1.X:81YY`), porque la red del aula es privada.
- **Topología:** todos los grupos y el profesor están en la misma red, por lo que las URL `192.168.1.X` son alcanzables entre ellos.

### 8.2. Modo Internet distribuido (escenario alternativo)

- **Hospedaje:** mismo servicio y mismo contenedor (XMPP + registro), instancia única en `sinbad2.ujaen.es:8020` o cualquier otro host con IP pública que ejecute la misma imagen.
- **Direccionamiento:** los agentes y los clientes apuntan a la URL pública del registro.
- **Las URL de los agentes registrados** son **direcciones públicas alcanzables desde Internet** (ya sea porque el agente vive en una máquina con IP pública, o porque se ha expuesto mediante un *reverse proxy* o un servicio tipo `ngrok`/`cloudflared`).
- **Topología:** los agentes y los clientes pueden estar en cualquier punto de Internet; el registro actúa como directorio universal.

> 📍 **Variante: red local de un grupo.** Si el contenedor combinado se despliega en una máquina del propio grupo (por ejemplo, un PC que actúa de "servidor" en una red doméstica o de laboratorio) en vez de en `sinbad2.ujaen.es`, la URL del registro tiene la forma `http://<ip-privada>:8020` y **sólo es alcanzable desde otras máquinas conectadas a esa misma red local**. El modelo de operación es idéntico al del modo distribuido por Internet, sólo que con alcance limitado a la LAN. Útil para que un grupo experimente la coordinación distribuida entre 2-3 máquinas (varios portátiles del grupo, sobremesa + portátil, etc.) sin depender de `sinbad2.ujaen.es` ni exponer nada a Internet. Las URL de los agentes registrados son también IP privadas de la misma LAN. Coste a documentar: en redes con cortafuegos restrictivos o aislamiento entre clientes, los agentes deben estar en el mismo segmento de red.

> 🔑 **Clave del diseño:** el campo `url_a2a` es una **cadena opaca** para el registro. No interpreta si es IP privada o pública: simplemente guarda lo que el agente le entrega y lo devuelve a quien consulte. Esto hace que el mismo servicio soporte ambos modos sin cambios de código.

### 8.3. Comparativa rápida

| Aspecto | Modo aula | Modo Internet distribuido |
|---------|-----------|----------------------------|
| Visibilidad entre agentes | Red privada del aula | Internet con IP pública |
| URL del registro | `http://sinbad2.ujaen.es:8020` | misma o cualquier otra pública |
| Contenedor que aloja el registro | Mismo contenedor Prosody (sinbad2) | Mismo contenedor Prosody (sinbad2 u otro host) |
| URL típica del agente | `http://192.168.1.X:81YY` | `http://<dominio_publico>:81YY` o tunelizada |
| Latencia esperada de A2A | < 50 ms (LAN) | 50-300 ms (Internet) |
| Cuota de Gemini | Compartida por todo el aula | Por grupo (cuotas independientes) |
| Cambios en el servicio REST | Ninguno | Ninguno |

---

## 9. Pila tecnológica propuesta

Recomendación inicial pensada para minimizar fricción tanto en el servidor `sinbad2.ujaen.es` como en el contenedor de pruebas locales:

- **Lenguaje:** Python 3.12+. La elección no es por requisito técnico del registro (no usa SPADE), sino por **coherencia con el resto del proyecto**: la primera parte de la asignatura está validada con Python 3.12 sobre la versión actual de SPADE, y mantener la misma versión en el registro evita venvs distintos en el mismo repositorio y discrepancias entre tests locales del registro y tests de los agentes.
- **Framework HTTP:** **FastAPI** + **uvicorn**. Justificación: tipado fuerte (Pydantic), generación automática de documentación OpenAPI/Swagger en `/docs`, arranque ligero, ecosistema asíncrono.
- **Validación:** Pydantic 2.x — los mismos modelos que ya usan los agentes en `ontologia/modelos_compartidos.py` (coherencia con el contrato A2A).
- **Almacenamiento:** ver §9.
- **Observabilidad:** *logging* estándar de Python configurado con formato JSON estructurado (compatible con `journalctl` y con `docker logs`). Métricas opcionales con `prometheus-client` para `/metrics`.
- **Empaquetado:** imagen Docker con `python:3.11-slim` como base. Tamaño objetivo < 100 MB.

**Alternativas evaluadas y descartadas:**

- *Flask*: síncrono, peor para concurrencia.
- *aiohttp*: viable, pero menos ergonómico que FastAPI para CRUD declarativo.
- *Node.js / Go*: introducirían un lenguaje nuevo en el ecosistema de la asignatura sin beneficio claro.

---

## 10. Almacenamiento

Tres opciones, ordenadas de menor a mayor robustez:

| Opción | Descripción | Pros | Contras |
|--------|-------------|------|---------|
| **A. En memoria** (`dict` en proceso) | Catálogo en una estructura del proceso. | Cero dependencias, latencia mínima. | Se pierde al reiniciar el servicio. |
| **B. SQLite con `aiosqlite`** | Fichero `registro.db` adjunto al proceso. | Persistencia tras reinicio. Sin servicio externo. | Concurrencia limitada (escrituras serializadas). |
| **C. PostgreSQL / Redis** | Base de datos externa. | Concurrencia y robustez plenas. | Despliegue más complejo, exige otro contenedor. |

**Decisión cerrada — opción A (en memoria) sin persistencia opcional.** El día del examen el servicio se levanta limpio y las sesiones son cortas (< 4 h); si el contenedor cae, el profesor lo reinicia y los grupos vuelven a hacer alta (los agentes recuperan su token persistido en `.runtime/tokens/`, así que el re-alta es transparente para el alumno). Esta postura es **además** coherente con §0 del plan de implementación, donde la persistencia se descarta para no complicar la verificación inicial.

Si en sesiones futuras se observa que la falta de persistencia molesta durante el desarrollo (p. ej. los grupos pierden mucho tiempo re-arrancando agentes tras reinicios del registro local), se reabrirá la cuestión y se considerará la opción B con un *flag* `--persistente`. Para producción real fuera del aula, opción C.

---

## 11. Robustez y observabilidad del servicio

**Resiliencia:**

- *Health check* (`GET /health`) consultable por el coordinador del profesor antes de empezar la prueba.
- *Graceful shutdown*: ante `SIGTERM`, el servicio termina los heartbeats en curso y persiste el catálogo si la opción de persistencia está activada.
- *Rate limiting* en `POST /agentes/{id}/heartbeat` para evitar que un agente mal programado sature el servicio (máximo 10 req/min por id).

**Observabilidad operativa:**

- *Logging* de todas las altas, bajas y limpiezas por TTL, con marca temporal y identificación del grupo.
- Endpoint `GET /admin/log-recientes?n=100` (sólo profesor) que devuelve los últimos eventos.
- Endpoint `GET /metrics` (formato Prometheus) con: total de altas, total de bajas, agentes activos por grupo, agentes por rol, latencia P95 de las operaciones REST.

**Pruebas:**

- Suite `pytest` con cobertura de los siete endpoints.
- Una prueba de integración que arranca el servicio, registra 20 agentes simulados, ejecuta heartbeats durante 90 s y verifica que ninguno cae por TTL.
- Una prueba de carga (con `locust` o `vegeta`) que reproduce 10 grupos × 3 agentes públicos × 1 heartbeat / 30 s + 5 consultas / 30 s.

---

## 12. Distribución a los grupos para pruebas locales

El profesor publica el servicio empaquetado para que cada grupo pueda probarlo localmente sin acceso a `sinbad2.ujaen.es`. La distribución cumple R7 (§1): **una sola imagen Docker integra Prosody + registro REST**, y es **la misma imagen** que se despliega en `sinbad2.ujaen.es` y en el aula. No hay "imagen del registro" separada.

### 12.1. Imagen integrada XMPP + Registro

- **Base de la imagen:** se extiende la imagen `prosody/prosody:latest` ya usada en el `docker-compose.yml` del proyecto.
- **Capas adicionales:** instalación de Python 3.11 + dependencias del registro (`fastapi`, `uvicorn`, `pydantic`, `aiosqlite` si se opta por persistencia).
- **Código del registro:** copiado a `/opt/registro/` dentro de la imagen.
- **Punto de entrada:** un script (`entrypoint.sh`) que arranca **dos procesos** dentro del contenedor:
  1. `prosody` en primer plano (proceso principal, sin daemonizar — coherente con la configuración actual `daemonize = false` documentada en [`verificacion_xmpp_tls.md`](verificacion_xmpp_tls.md)).
  2. `uvicorn registro.app:app --host 0.0.0.0 --port 8020` en segundo plano.
- **Gestión de procesos:** se usa una herramienta sencilla tipo `s6-overlay` o un wrapper `bash` con `wait -n` para que la caída de cualquiera de los dos procesos detenga el contenedor (failure-fast). Decisión a confirmar en §15: `s6-overlay` añade ~1 MB pero da una supervisión limpia; el wrapper bash es cero dependencias pero menos robusto.
- **Etiqueta:** `ssmmaa/xmpp-registro:0.1`. Sustituye a la imagen base de Prosody en el `docker-compose.yml` del proyecto del Nivel 3.

### 12.2. Cambios en el `docker-compose.yml` del proyecto

El `docker-compose.yml` que se entrega a los grupos en el Nivel 3 mantiene la estructura actual (servicios `prosody` y `ollama`), pero el servicio `prosody` se reemplaza por el contenedor combinado:

```yaml
services:
  prosody:
    image: ssmmaa/xmpp-registro:0.1
    container_name: prosody-ssmmaa
    ports:
      - "5222:5222"     # XMPP c2s
      - "5269:5269"     # XMPP s2s
      - "8020:8020"     # Registro REST
    volumes:
      - ./xmpp/prosody.cfg.lua:/etc/prosody/prosody.cfg.lua:ro
      - prosody_data:/var/lib/prosody
    environment:
      - REGISTRO_TTL_SEGUNDOS=90
      - REGISTRO_HEARTBEAT_RATE_LIMIT=10/min
      - REGISTRO_TOKEN_PROFESOR=${REGISTRO_TOKEN_PROFESOR:-cambiar-en-produccion}
    restart: unless-stopped
```

El servicio `ollama` no cambia. Tras `docker compose up -d`, el alumno tiene en una sola orden:

- `localhost:5222` — XMPP (Prosody).
- `localhost:8020` — Registro REST. La documentación interactiva queda en `http://localhost:8020/docs`.
- `localhost:11434` — Ollama (sin cambios).

### 12.3. Variables de entorno del registro

- `REGISTRO_TTL_SEGUNDOS` (por defecto 90).
- `REGISTRO_HEARTBEAT_RATE_LIMIT` (por defecto 10/min).
- `REGISTRO_TOKEN_PROFESOR` para `/admin/reset` y `/admin/log-recientes`.
- `REGISTRO_PUERTO` (por defecto 8020) — útil sólo si un alumno tiene el 8020 ocupado en su máquina y quiere remapearlo.

### 12.4. Coherencia entre aula y desarrollo local

Como `sinbad2.ujaen.es` y el contenedor del alumno ejecutan la **misma imagen Docker**, el comportamiento es idéntico salvo en el direccionamiento (la URL pública vs. `localhost`). Esto elimina la clase de errores "me funciona en local pero no en el aula" derivados de discrepancias entre el servicio del profesor y el que cada grupo prueba en su PC.

Esto permite que los grupos integren el cliente del registro (`descubrimiento/descubrimiento_a2a.py`) y verifiquen el flujo completo Alta → Heartbeat → Descubrimiento → Baja **sin necesidad de conexión a Internet**.

---

## 13. Configuración del registro en `config.yaml`

R8 (§1) exige que la URL del registro sea un parámetro de configuración, no un literal en el código. Como el servicio es ahora multi-proyecto (§3), el agente necesita además un campo `proyecto` para construir el namespace correcto en cada llamada al registro. La sección `registro` de `config.yaml` se amplía a:

```yaml
# ─── 5. Servicio REST de registro de agentes ─────────────────────────────────
# El registro vive dentro del mismo contenedor Docker que el servidor XMPP,
# tanto en sinbad2.ujaen.es como en el docker-compose local. Cambiar
# perfil_activo para alternar entre el registro local (desarrollo) y el del
# aula (sinbad2.ujaen.es) sin tocar código.
#
# El campo "proyecto" identifica el namespace al que pertenecen los agentes
# de este config.yaml. Debe coincidir con una de las claves declaradas en
# proyectos.yaml del servidor (§3.2).
registro:
  perfil_activo: "servidor"         # "local" | "servidor"
  proyecto: "villa-olivar"          # namespace dentro del servidor multi-proyecto
  perfiles:
    local:
      base_url: "http://localhost:8020"
    servidor:
      base_url: "http://sinbad2.ujaen.es:8020"
  heartbeat_segundos: 30            # frecuencia de los heartbeats
  ttl_segundos: 90                  # TTL antes de baja automática (3 × heartbeat)
  timeout_segundos: 5               # timeout HTTP de las llamadas al registro
```

**Reglas de uso:**

- Los agentes **nunca** referencian `http://sinbad2.ujaen.es:8020` ni `http://localhost:8020` en el código fuente: leen siempre `config["registro"]["perfiles"][config["registro"]["perfil_activo"]]["base_url"]`. La regla es paralela a la ya establecida para XMPP y LLM (ver `~/.claude/templates/sma-python.md`).
- El cliente del registro construye sus URLs como `f"{base_url}/proyectos/{proyecto}/agentes/..."`, donde `proyecto` se toma también de `config.yaml`. Cambiar de proyecto = cambiar una sola línea del fichero, sin tocar código.
- `main.py` inyecta el perfil de registro activo y el proyecto en cada agente (igual que ya hace con `agente.config_llm`), por ejemplo como `agente.config_registro`. El cliente del registro (`descubrimiento/cliente_registro.py`) recibe la URL base y el identificador de proyecto por inyección, no por import.
- Cambiar de modo desarrollo a modo aula el día del examen es una sola edición: `perfil_activo: "servidor"`.

**Coherencia con el resto de la configuración.** Tras esta ampliación, `config.yaml` tiene tres bloques de perfiles paralelos: XMPP (heredado del Nivel 1-2), LLM y registro. Los tres siguen el mismo patrón `perfil_activo` + `perfiles.{nombre}.*`, lo que reduce la carga cognitiva del alumno. El campo `proyecto` es específico del bloque de registro porque ni XMPP ni LLM tienen multi-tenencia.

---

## 14. Robustez del cliente frente a categorías ausentes

Como se explica en §2.1, el registro **no garantiza** que haya agentes para todas las categorías especialistas: cada grupo elige cuáles dos publica, y las restantes quedan como privadas (no aparecen en el registro). Por tanto, una consulta `GET /proyectos/villa-olivar/agentes/policia` puede devolver legítimamente una lista vacía si ningún grupo del aula publicó esa categoría como pública.

> 🛡️ **Principio:** la ausencia de agentes para una categoría **no debe impedir que la tarea termine**. El cliente debe terminarla **adecuadamente**, sea con éxito parcial o con un fallo informado, pero nunca colgándose ni devolviendo `failed` por causa "interna" cuando lo que ocurre es que el sistema multiagente no dispone de ese recurso en ese momento.

### 12.1. Patrones de comportamiento robusto

Cuando la Centralita necesita una categoría y el registro la devuelve vacía, son aceptables estos patrones (en orden de preferencia):

1. **Vía alternativa funcional.** El razonamiento del LLM busca una alternativa funcionalmente equivalente. Por ejemplo, si no hay `policia` para establecer perímetro, la Centralita puede pedir a sus propios `municipal` (privados) que coloquen señalización de emergencia y barreras como medida sustitutiva, dejando constancia en el informe.
2. **Éxito parcial declarado.** La tarea termina en `completed`, pero el `InformeResolucion` enumera de forma explícita qué actuaciones no se pudieron ejecutar y por qué (no había agente disponible de la categoría requerida). El coordinador del profesor recibe un informe coherente y comprueba si las restantes actuaciones cubren los criterios de completitud (§2.2 de [`HITOS_EVALUACION.md`](HITOS_EVALUACION.md)).
3. **Fallo informado y limpio.** Si la incidencia es inviable sin el recurso ausente (por ejemplo, sólo Bomberos puede abordar un derrame químico crítico y no hay ningún Bomberos en el registro), la tarea termina en `failed` con un mensaje del estilo *"sin recursos disponibles para la categoría 'bomberos' en el sistema multiagente"*. **Nunca** termina en `failed` por timeout silencioso ni se queda en `working` indefinidamente.

### 12.2. Lo que NO es comportamiento robusto

- ❌ La tarea queda en `working` esperando indefinidamente a que aparezca un agente.
- ❌ La Centralita lanza una excepción no controlada (`KeyError`, `IndexError`) al intentar acceder al primer elemento de una lista vacía.
- ❌ La Centralita reintenta sin descanso `GET /proyectos/villa-olivar/agentes/{rol}` saturando al registro.
- ❌ La Centralita devuelve `failed` sin explicar la causa o con un mensaje genérico tipo *"error interno"*.

### 12.3. Implicaciones de prueba

El grupo debe tener **al menos un test específico** que verifique este comportamiento. Sugerencia:

- `test_categoria_ausente_termina_limpio` (en `tests/test_robustez.py`): se simula que `GET /proyectos/villa-olivar/agentes/policia` devuelve `[]` y se envía a la Centralita una incidencia que normalmente requeriría a Policía. Se verifica que la tarea termina (no se queda en `working`) con uno de los tres patrones de §14.1, y que el `InformeResolucion` o el mensaje de `failed` describe explícitamente la ausencia.

> Esta prueba es **especialmente relevante** para el día del examen porque el profesor no garantiza que todos los grupos publiquen las mismas categorías: un escenario inyectado puede legítimamente requerir una categoría que ningún grupo presente haya publicado.

---

## 15. Decisiones cerradas tras la primera ronda de discusión

Las cinco cuestiones que aún quedaban abiertas se han resuelto del siguiente modo. Se mantienen como apartado histórico para que un lector futuro entienda por qué el diseño es como es.

1. **Reset entre sesiones (§5 y §11) — se mantiene.** El endpoint `POST /admin/proyectos/{proyecto}/reset` documentado en §5.3 se conserva en el contrato. La invocación explícita la realizará un **agente supervisor del profesor** que se implementará en una fase posterior (ver §16, fase 9). En la fase de verificación inicial el endpoint queda accesible sin token; la autorización del endpoint admin se reabrirá cuando se diseñe el supervisor (ya entonces se decidirá qué credencial usa, dónde se almacena y qué eventos genera).

2. **Métricas Prometheus (§11) — se incorporan.** El servicio expondrá `GET /metrics` en formato Prometheus con: total de altas, total de bajas, total de purgas por TTL, agentes activos por proyecto y categoría, latencia P95 de las operaciones REST y conteo de errores de autorización (`error_autorizacion`). El endpoint es **público** (no requiere token): la información que expone son contadores agregados, no datos sensibles. La fase de verificación inicial (§7 del plan) puede prescindir de `/metrics`; se incorpora como hito posterior y bloqueante para considerar el servicio "listo para examen".

3. **Supervisión de procesos en el contenedor (§12.1) — `s6-overlay`.** Sustituye al wrapper `bash` con `wait -n` que aparecía como solución provisional. La justificación: el supervisor robusto reinicia procesos individuales en vez de tirar todo el contenedor ante una caída transitoria, gestiona limpieza de hijos zombis con `tini`-like behaviour, y permite definir orden de arranque y dependencias entre los procesos (Prosody, uvicorn y la verificación inicial de `proyectos.yaml`). Coste: ~1 MB añadidos a la imagen y un binario adicional (`/init`) en el `ENTRYPOINT`.

4. **Sincronización con la red del aula — sin DNS especial ni alias.** `sinbad2.ujaen.es` es un host alcanzable desde cualquier punto de Internet; los grupos del aula resuelven `http://sinbad2.ujaen.es:8020` con su DNS habitual sin necesidad de configuración adicional. La distinción entre §8.1 (modo aula) y §8.2 (modo Internet distribuido) sigue siendo útil para razonar sobre las URL de los **agentes** (privadas en el aula, públicas en Internet), no sobre la del registro.

5. **Plan de contingencia — reinicio en sesión nueva.** Si el servicio cae o sufre una incidencia grave durante el examen, **se anula la sesión en curso, se reinicia el contenedor desde cero y se inicia una sesión nueva** con todos los grupos volviendo a registrarse. Las pruebas se reanudan desde el principio. El plan de evaluación debe contemplar esta posibilidad: los hitos ya validados antes de la incidencia no se re-evalúan automáticamente — la decisión sobre qué se consolida y qué se repite es del profesor en función del momento del fallo. **Implicación de R7:** el reinicio del contenedor reinicia simultáneamente XMPP y registro, y todos los agentes deben volver a conectarse; los tokens persistidos en `.runtime/tokens/` se reutilizan tras el re-alta, así que la recuperación es transparente para el alumno.

---

## 16. Plan de desarrollo sugerido

| Fase | Hito | Estimación | Entregable |
|------|------|------------|------------|
| 1 | Esqueleto FastAPI multi-proyecto con namespace `/proyectos/{proyecto}/...` y modelo en memoria. Carga de `proyectos.yaml` al arrancar. Autotoken por agente (§6). | 1-2 días | Servicio arrancable con `uvicorn` en `:8020`, `/docs` consultable, `villa-olivar` hospedado, autorización funcionando. |
| 2 | Heartbeat + TTL + tarea de limpieza por proyecto. | 1 día | Registro coherente que purga entradas obsoletas en cada proyecto. |
| 3 | Suite `pytest` de los endpoints + autorización + prueba de integración con 20 agentes simulados en el proyecto `villa-olivar`. | 2 días | Cobertura ≥ 80 %. |
| 4 | **Imagen Docker combinada XMPP + Registro** (`ssmmaa/xmpp-registro:0.1`) sobre `s6-overlay` para supervisión de los dos procesos del contenedor. `docker-compose.yml` actualizado con el volumen `proyectos.yaml` montado en `/etc/registro/`. | 1,5 días | Imagen publicable que arranca Prosody + uvicorn con un solo `docker compose up` y supervisa cada proceso de forma independiente. |
| 5 | Sección `registro` con perfiles y campo `proyecto` en `config.yaml` + cliente `descubrimiento/cliente_registro.py` que construye URLs con el namespace correcto y gestiona el token persistido en `.runtime/tokens/`. | 0,5 días | Agentes capaces de registrarse y consultar sin URLs hardcoded ni tokens compartidos. |
| 6 | *Logging* JSON estructurado + endpoints administrativos (`reset` por proyecto, `log-recientes`). | 1 día | Visibilidad operativa para el día del examen. |
| 7 | **Métricas Prometheus** en `/metrics` (decisión §15·2 cerrada): contadores de altas, bajas, purgas por TTL, errores de autorización; gauges de agentes activos por proyecto y categoría; histogramas de latencia. Sin persistencia SQLite (decisión §10). | 1 día | Servicio observable con dashboards Prometheus/Grafana antes del examen. |
| 8 | Despliegue de la imagen combinada en `sinbad2.ujaen.es:8020` + verificación de conectividad desde el aula (XMPP en 8022 y registro en 8020). | 0,5 días | Servicio disponible la víspera del examen. |
| 9 | **Agente supervisor del profesor** (decisión §15·1 cerrada): utilidad que invoca explícitamente `POST /admin/proyectos/{proyecto}/reset` entre sesiones, consulta `/metrics` y muestra un panel resumido del estado del aula. Esta fase queda planificada para una iteración posterior; el endpoint REST ya estará disponible desde la fase 6. | (a planificar) | Herramienta del profesor para operación durante el examen. |

---

*Documento de discusión — Servicio REST de registro · Villa Olivar Nivel 3*
