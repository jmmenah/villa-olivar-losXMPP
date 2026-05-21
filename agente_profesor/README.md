# Agente supervisor del profesor — Villa Olivar (Nivel 3)

**Paquete:** `agente_profesor/`

**Asignatura:** Sistemas Multiagente — Grado en Ingeniería Informática

**Universidad de Jaén — Departamento de Informática**

**Curso:** 2025-2026

**Rama de desarrollo:** `agente-profesor-emergencias-nivel3`

> **Aviso.** Este documento describe el supervisor del Nivel 3
> tras el cierre de la migración (fases F0–F6 del plan). El plan
> operativo completo (qué se cambia, qué se conserva y en qué
> orden) vive en
> [`docs/agente_profesor/plan_adaptacion_nivel3.md`](../docs/agente_profesor/plan_adaptacion_nivel3.md).
> El cliente A2A (descubrimiento, sondeo, inyección individual y
> colaborativa, autómata de seguimientos, catálogos público y de
> examen) está implementado, probado y documentado. La integración
> de las cinco piezas del supervisor en `python profesor_main.py
> --modo activo` se cierra en F6 (commit `5190e0b`): el
> `SupervisorEmergencias` instancia al arrancar el cargador de
> escenarios, el servidor web, el orquestador de inyección, la
> tarea de descubrimiento y la tarea de sondeo, y los cierra en
> orden inverso en la parada.

---

## 1. Propósito

El agente `profesor_emergencias` es el **banco de pruebas** que el
profesor utiliza para corregir las entregas del Nivel 3. Inyecta
incidentes a la Centralita pública de cada grupo, recoge los
informes de resolución y expone una interfaz web (panel) que permite
revisar en tiempo real o a posteriori el comportamiento de cada
grupo.

A diferencia del Nivel 2, donde todos los agentes eran observables
por XMPP/FIPA-ACL, en el Nivel 3 cada grupo expone **tres agentes
públicos** (Centralita + dos especialistas) sobre HTTP/A2A y
mantiene **dos agentes privados** accesibles únicamente a través de
su Centralita. El supervisor descubre los grupos consultando un
**registro central REST** y observa los públicos directamente; los
privados quedan en esta iteración como información de composición,
sin sondeo.

Además, el supervisor del Nivel 3 deja de ser un inyector de
incidentes genéricos y pasa a ser un **banco de pruebas
estructurado sobre los hitos de evaluación**. Mantiene **dos
catálogos disyuntos** (público de hitos + privado de examen) y
admite inyecciones tanto individuales como colaborativas
multi-grupo (plan §8). Todas las inyecciones tienen siempre como
destino las **Centralitas públicas** descubiertas en el registro.

Este documento describe la **implementación objetivo** del agente,
su **funcionamiento** y las **pruebas** que se pueden realizar
sobre él. La parte conceptual del modelo de visibilidad
público/privado y del contrato A2A se documenta en la rama
`desarrollo-nivel3`. Los **modelos Pydantic del contrato externo**
(`AlertaEmergencia`, `InformeResolucion`, `InformeActuacion`,
`EventoTraza`, `ConsultaEstado`, `EstadoAgente`, `AgentCard` y
los enumerados del Nivel 3) viven en
[`contrato/`](../contrato/) de la raíz del proyecto, fusionado
desde la rama `evaluacion-profesor` al cierre de la migración para
que el supervisor disponga localmente de los modelos y para que
los 62 tests del bloque `tests/profesor/modelos/` se ejecuten
dentro de la propia suite del proyecto. El supervisor **usa estos
modelos en las dos fronteras A2A** (commit `3c512f5`): el inyector
(F3) construye `AlertaEmergencia` y valida `InformeResolucion`; el
sondeo (F2) construye `ConsultaEstado` y valida `EstadoAgente`. El
estado interno (`Seguimiento`, persistencia SQLite, JSON del
panel) sigue trabajando con `dict` para no obligar a serializar
modelos en cada salto intermedio.

> **Integración completa del supervisor** (commit `5190e0b`). El
> `SupervisorEmergencias` arranca las **cinco piezas** del Nivel 3
> en el orden: cargador de escenarios → servidor web aiohttp →
> orquestador de inyección → tarea de descubrimiento → tarea de
> sondeo. En modo `activo`, `python profesor_main.py --modo activo`
> rellena la barra lateral con los grupos del registro REST,
> actualiza el estado observado de cada público con la cadencia del
> sondeo, expone los catálogos público y de examen al diálogo
> *"Probar escenario"* y procesa las inyecciones reales contra las
> Centralitas. El cierre ordenado (Ctrl+C o botón *Finalizar*)
> cierra los recursos en orden inverso. En el mismo commit se
> arreglaron dos defectos descubiertos por los tests con
> simuladores: `Seguimiento.marcar_fallido` ahora preserva el
> informe malformado para la auditoría manual; y el atributo
> `SupervisorEmergencias.seguimientos` (y la PK del esquema
> SQLite) pasan a clave compuesta `(id_emergencia, grupo)` para
> que los N seguimientos de un lote colaborativo (§8.2) convivan
> sin sobrescribirse.

El plan de migración está en
[`docs/agente_profesor/plan_adaptacion_nivel3.md`](../docs/agente_profesor/plan_adaptacion_nivel3.md).

---

## 2. Estado de la migración

La migración del Nivel 2 al Nivel 3 se aborda en seis fases
incrementales (véase §11 del plan de adaptación). El estado de
cada una en esta rama:

| Fase | Alcance                                                                                                             | Estado            |
|------|---------------------------------------------------------------------------------------------------------------------|-------------------|
| F0   | Limpieza del Bloque A: eliminar de la rama los artefactos XMPP-only del Nivel 2 que no se reutilizan                | ✅ Completada     |
| F1   | Descubrimiento de grupos vía registro REST con los dos perfiles `docker` / `servidor`                                | ✅ Completada     |
| F2   | Sondeo A2A del estado de los **agentes públicos** descubiertos en el registro                                        | ✅ Completada     |
| F3   | Inyección A2A de alertas con `AlertaEmergencia` y recepción de `InformeResolucion` en el `DataPart` de la respuesta | ✅ Completada     |
| F4   | Refactor del frontend: vista general + filtro por grupo en las cuatro pestañas; cabecera con composición pública    | ✅ Completada     |
| F5   | Modo examen (catálogo privado con clave) y escenarios colaborativos multi-grupo                                      | ✅ Completada     |
| F6   | Suite de pruebas y manual de uso actualizados                                                                        | ✅ Completada     |

> **Nota de alcance.** En el plan original había una fase
> intermedia para inferir el estado de los privados consultando
> al Centralita el extremo `consultar_estado_grupo`. Se ha
> retirado de esta iteración (plan §6.2 y §7.3): los privados se
> conservan únicamente como **información de composición** en la
> cabecera de cada grupo, sin sondeo ni inferencia. La pestaña
> *Estados de agentes* queda reservada a los públicos.

> **Nota sobre el botón del panel.** El botón *"Inyectar
> incidente"* del Nivel 2 se rediseña como **"Probar escenario"**
> en el Nivel 3 (plan §7.5 y §8). El diálogo presenta los **dos
> catálogos** del supervisor — *Hitos públicos* (siempre visible,
> leído de `agente_profesor/escenarios/publicos/`) y *Modo examen*
> (visible solo si `agente_profesor/escenarios/examen/` contiene
> ficheros válidos) — y obliga a elegir uno o varios grupos según
> el escenario sea individual o colaborativo. **No hay clave**: el
> profesor habilita el modo examen copiando los YAML al directorio
> antes de la sesión y lo deshabilita borrándolos al terminar.

> **Estado del catálogo.** El catálogo público está **materializado**
> con **37 escenarios YAML** versionados que cubren los seis hitos
> del documento `doc/HITOS_EVALUACION.md` (9 H1 + 8 H2 + 5 H3 +
> 5 H4 + 5 H5 + 5 H6; 30 individuales + 7 colaborativos). Cada
> escenario lleva un comentario pedagógico que explica qué demuestra
> el grupo si la prueba pasa y qué errores típicos detecta. El
> catálogo de examen local del profesor contiene además las
> **53 pruebas no anunciadas** del §2 del documento de hitos
> (20 latencia + 15 completitud + 10 precisión + 5 malformadas +
> 3 negociación); estos YAML viven en `escenarios/examen/` y
> **no se versionan** (`.gitignore` con `examen/*.yaml`).

Componentes que se **conservan** del Nivel 2 con cambios menores
(plan §8.3): persistencia SQLite (`persistencia/`), autómata de
seguimientos (`seguimientos.py`), catálogo determinista
(`escenarios.py`), plantilla del panel (`web/templates/`) y, en
gran medida, la API JSON pública.

Componentes que se **eliminan** definitivamente: el receptor de
respuestas (en Nivel 3 la respuesta llega ya en la propia llamada
A2A) y los guiones de verificación de la pila XMPP. El receptor
ya se ha retirado en F0; los guiones también.

---

## 3. Estructura de ficheros (objetivo al cierre de F6)

```
agente_profesor/
├── README.md                                Este documento
├── __init__.py
├── agente_supervisor.py                     Cliente A2A asíncrono (httpx) 🔄 F2/F3
├── seguimientos.py                          Dataclass Seguimiento + autómata (con hito_evaluado 🔄 F3)
├── dominio/                                 🔄 F1 (paquete nuevo)
│   ├── __init__.py
│   ├── grupo_evaluado.py                    GrupoEvaluado, AgentePublico, roles_privados_esperados
│   └── escenario.py                         Modelo Escenario (Pydantic) compartido por ambos catálogos 🔄 F3
├── escenarios/                              🔄 F3/F5 (directorio nuevo; reemplaza a escenarios.py del N2)
│   ├── cargador.py                          Escanea publicos/ y examen/, valida cada YAML contra Escenario
│   ├── publicos/                            Catálogo público versionado en git; transparente al alumno
│   │   ├── h1_e2_incendio_simple.yaml
│   │   ├── h3_e5_incendio_con_victima.yaml
│   │   └── ...
│   └── examen/                              Vacío salvo .gitkeep; el profesor copia los YAML el día del examen
│       └── .gitkeep                         (los .yaml de esta carpeta están en .gitignore)
├── comportamientos/                         Tareas periódicas del cliente
│   ├── __init__.py
│   ├── descubrimiento_a2a.py                Re-descubrimiento periódico 🔄 F1
│   ├── inyector.py                          tasks/send con AlertaEmergencia 🔄 F3
│   ├── sondeo.py                            Sondeo A2A de **públicos** 🔄 F2
│   └── vigilante.py                         Vigilancia de plazos A2A 🔄 F2
├── persistencia/
│   ├── __init__.py
│   ├── almacen_supervisor.py                AlmacenSupervisor (SQLite)
│   └── semilla_demo.py                      Sembrado de ejecución demo
└── web/
    ├── __init__.py
    ├── handlers.py                          Manejadores HTTP/SSE/CSV con filtro de grupo 🔄 F4
    ├── templates/
    │   └── supervisor.html                  Plantilla del panel
    └── static/
        ├── supervisor.css                   Tema oscuro/claro WCAG AA 🔄 F4
        └── supervisor.js                    SSE + pestañas + vista general/por grupo 🔄 F4

profesor_main.py                             Lanzador del cliente A2A (raíz) 🔄 F1
config/config.yaml                           Configuración unificada del proyecto
data/supervisor.db                           BD SQLite (creada al arrancar)
```

El módulo `comportamientos/` se mantiene como nombre por
continuidad pedagógica con el Nivel 2, aunque en el Nivel 3 sus
clases dejan de ser *behaviours* SPADE y pasan a ser tareas
periódicas asíncronas del propio cliente A2A
(`asyncio.create_task` con bucles temporizados).

---

## 4. Configuración

Toda la configuración del proyecto vive en un **único fichero
unificado**, `config/config.yaml`. El supervisor del Nivel 3 no
necesita perfil XMPP ni perfil LLM (no invoca al LLM por sí mismo;
solo consulta las API A2A de los grupos), de modo que ese fichero
no incluye esos bloques.

```yaml
identidad:
  nombre_visible: "profesor_emergencias"

web:
  puerto: 8000
  host: "0.0.0.0"
  abrir_navegador: true
  auth_usuario: ""        # HTTP Basic opcional
  auth_contrasena: ""

persistencia:
  ruta_db: "data/supervisor.db"
  descripcion_sesion: ""

# ─── Perfiles del registro central REST (véase §5 del plan §) ────────────
perfiles_registro:
  local:
    url_base: "http://localhost:8020"
    proyecto: "villa-olivar-n3"
    timeout_descubrimiento: 5
  docker:
    url_base: "http://localhost:8020"
    proyecto: "villa-olivar-n3"
    timeout_descubrimiento: 5
  servidor:
    url_base: "http://sinbad2.ujaen.es:8020"
    proyecto: "villa-olivar-n3"
    timeout_descubrimiento: 5

perfil_registro_activo: "docker"

# ─── Cadencia de las tareas periódicas (segundos) ────────────────────────
cadencias:
  redescubrimiento: 60        # GET /agentes al registro central
  sondeo_grupo: 15            # Públicos directos + sondeo a la Centralita
  timeout_consulta_estado: 5  # Por consulta A2A de estado
  timeout_inyeccion: 180      # tasks/send de AlertaEmergencia

# ─── Inyección automática (opcional, gobernable desde el panel) ──────────
inyeccion:
  intervalo_segundos: 30
  automatica: false

modo_arranque: "consulta"
```

Ningún campo de los anteriores está fijado en el código: cambiar el
puerto, el perfil del registro, los plazos (*timeouts*) o la base
de datos no requiere tocar Python. La sección `grupos:` del Nivel 2
**desaparece**: los grupos se descubren consultando el registro REST
en cada ronda de descubrimiento (cada `cadencias.redescubrimiento`
segundos).

### 4.1. Conmutación entre perfiles del registro REST

El registro central REST puede vivir en tres ubicaciones distintas
(§5 del plan de adaptación). La elección se hace cambiando una
sola línea en `config/config.yaml`:

| Perfil     | Cuándo se usa                                                                                                        | URL base por defecto              |
|------------|----------------------------------------------------------------------------------------------------------------------|-----------------------------------|
| `docker`   | Servicio REST levantado por la pila Docker de `ssmmaa-infraestructura` (puerto reenviado al anfitrión). Es el perfil de autoevaluación y desarrollo. | `http://localhost:8020`           |
| `servidor` | Servicio REST del laboratorio de la asignatura (Sinbad2), accesible solo desde la red del laboratorio. **Único perfil utilizado el día del examen.** | `http://sinbad2.ujaen.es:8020`    |

El perfil activo aparece en la cabecera del panel para que la
procedencia de los datos sea inequívoca.

### 4.2. Escenarios de uso

El supervisor del Nivel 3 se ejecuta en **dos contextos
distintos**, ambos cubiertos por el mismo binario y la misma
configuración: lo único que cambia es el **perfil del registro**
activo y, eventualmente, el filtro `proyecto`.

#### Escenario A — Alumno autoevaluándose

Cada grupo arranca la pila Docker de `ssmmaa-infraestructura`
(registro REST + LLM) y registra en él sus tres agentes públicos.
El supervisor se lanza apuntando al registro Docker local:

```yaml
perfil_registro_activo: "docker"
```

```bash
python profesor_main.py --modo activo
```

El navegador se abre en `http://localhost:8000/supervisor` y la
barra lateral lista únicamente los grupos visibles en el registro
local; típicamente, **solo el del propio alumno**. Este es el modo
natural para validar durante el desarrollo que la Centralita acepta
las inyecciones del supervisor y responde con un
`InformeResolucion` válido.

#### Escenario B — Profesor corrigiendo en el laboratorio

El profesor arranca un único supervisor frente al registro REST del
laboratorio:

```yaml
perfil_registro_activo: "servidor"
```

```bash
python profesor_main.py --modo activo
```

La barra lateral lista **todos los grupos** dados de alta en el
registro central del proyecto `villa-olivar`. Las inyecciones se
distribuyen entre los grupos descubiertos, los seguimientos se
persisten en SQLite (una ejecución por sesión) y el profesor puede
revisar **a posteriori** cualquier sesión anterior desde el selector
de la cabecera.

#### Diferencias clave entre ambos escenarios

| Aspecto                          | Escenario A (alumno)              | Escenario B (profesor)                |
|----------------------------------|-----------------------------------|---------------------------------------|
| `perfil_registro_activo`         | `docker`                          | `servidor`                            |
| Nº de grupos visibles            | Uno (el suyo)                     | Todos los del proyecto                |
| Objetivo                         | Validar la propia Centralita      | Corregir múltiples entregas           |
| Modo de arranque típico          | `activo`                          | `activo`                              |
| `descripcion_sesion` recomendada | `"autoevaluacion"`                | `"correccion-YYYY-MM-DD"`             |
| Frecuencia de uso                | Durante todo el desarrollo        | Una vez por sesión de corrección      |

En ambos escenarios el resto del fichero (`identidad`, `web`,
`persistencia`, `cadencias`, `inyeccion`, `modo_arranque`) se
mantiene idéntico. Solo cambia `perfil_registro_activo`.

---

## 5. Modos de ejecución

### 5.1. Modo `consulta` (por defecto)

```bash
python profesor_main.py
# o explícitamente:
python profesor_main.py --modo consulta
```

- **No conecta al registro REST ni a ninguna Centralita.** Arranca
  un servidor aiohttp ligero contra la BD SQLite del supervisor.
- Si la BD está vacía, se **siembra automáticamente** una ejecución
  demo con seguimientos en estados terminales variados, repartidos
  en grupos ficticios. La semilla del Nivel 2 sigue siendo válida
  como dato de demostración; en F6 se enriquece con la composición
  pública/privada por grupo para que el panel muestre las marcas de
  visibilidad incluso en modo consulta.
- El navegador se abre solo en `http://localhost:8000/supervisor`.
- El selector de cabecera "Ejecución" lista todas las ejecuciones
  almacenadas; el panel selecciona automáticamente la más reciente.

### 5.2. Modo `activo`

```bash
python profesor_main.py --modo activo
```

- Lee `perfil_registro_activo` del `config/config.yaml` y consulta
  el registro REST del perfil correspondiente (§4.1).
- Crea una **nueva ejecución** en la base de datos; cada `tasks/send`
  enviado o `InformeResolucion` recibido se persiste automáticamente.
- Arranca cuatro tareas periódicas asíncronas: descubrimiento,
  inyector, vigilante y sondeo. El inyector arranca en modo
  automático o manual según `inyeccion.automatica` del YAML; el
  resto siempre activos.
- El panel refleja en tiempo real, mediante eventos del servidor
  (*Server-Sent Events*, SSE), los seguimientos que generan las
  inyecciones y los estados de agente que llegan del sondeo
  periódico.

### 5.3. Argumentos de la línea de órdenes

| Argumento                  | Valor por defecto                      | Descripción                                              |
|----------------------------|----------------------------------------|----------------------------------------------------------|
| `--modo`                   | `consulta`                             | `consulta` o `activo`                                    |
| `--config`                 | `config/config.yaml`                   | Ruta al fichero de configuración unificado del proyecto  |
| `--perfil-registro`        | (el del YAML)                          | Sobrescribe `perfil_registro_activo` para esa ejecución  |
| `--puerto`                 | `8000`                                 | Puerto del panel                                         |
| `--no-abrir-navegador`     | `false`                                | No abrir el navegador                                    |

La unificación de la configuración retiró el doble fichero del
Nivel 2 —`config.yaml` raíz (perfiles XMPP/LLM) y
`config_profesor.yaml` específico del supervisor—: ahora `--config`
apunta a un único `config/config.yaml`.

---

## 6. Panel web

El panel se sirve en `http://localhost:8000/supervisor` y mantiene
la disposición visual del Nivel 2, ampliada con el **eje de
filtrado por grupo** y una **cabecera de composición** que indica
qué especialistas son públicos por grupo (§7 del plan de
adaptación). Los privados se conservan únicamente como
información de composición; no se sondea su estado.

### 6.1. Estructura visual

- **Cabecera fija** con el nombre del supervisor, el modo activo
  (etiqueta superior), el **perfil del registro REST activo**, un
  punto verde/gris/rojo (en vivo / histórico / finalizado), reloj
  `HH:MM:SS`, contadores globales, **selector de ejecución**,
  **botón Finalizar** y **conmutador de tema diurno/nocturno**.
  En **modo consulta** la cabecera incorpora una **segunda fila**
  con un **selector desplegable de fichero de persistencia**
  (`.db` bajo `data/`) que permite cambiar de fichero sin
  reiniciar el supervisor (véase plan §7.6). Cada entrada lista
  `nombre.db · X ejecuciones · DD/MM HH:MM`; al elegir un
  fichero distinto, el panel se rellena con su contenido (barra
  lateral, selector de ejecución, pestañas). En modo activo esta
  fila está oculta.
- **Barra lateral** poblada de forma acumulativa desde el registro
  REST (plan §7.2): una entrada *Vista general* (predeterminada,
  agrega todos los públicos descubiertos en la sesión) más una
  entrada por cada grupo descubierto **al menos una vez**. La
  regla de presencia se centra en la **Centralita** porque es el
  único destinatario de las inyecciones (algunos escenarios se
  resuelven solo con la Centralita y los privados del grupo):
  - **Activo** si la Centralita responde, sea cual sea el número
    de especialistas públicos registrados. El grupo es
    inyectable.
  - **Parcial** si la Centralita responde pero falta alguno de
    los especialistas públicos esperados. Igualmente inyectable
    (con marca informativa del rol caído).
  - **Ausente** si la Centralita deja de responder. El grupo
    **deja de ser inyectable** y el diálogo *"Probar escenario"*
    lo muestra deshabilitado con la leyenda *"Centralita caída
    desde HH:MM:SS"*. Sigue siendo seleccionable para consultar
    seguimientos y trazas acumulados; cuando la Centralita
    vuelve, el indicador retoma *Activo* o *Parcial* y vuelve a
    ser inyectable.

  Junto al nombre del grupo se muestra la composición pública
  observada (p. ej. *"Centralita + Bomberos + Sanitario"*), los
  roles privados esperados a título informativo y los contadores
  `X segs · X OK · X KO · N públicos operativos`.
- **Panel principal** con seis tarjetas de métricas (totales,
  resueltos, en error, en curso, mediana de latencias) y cuatro
  pestañas: **Seguimientos · Estados de agentes · Resumen ·
  Registro**. La selección de un grupo en la barra lateral filtra
  **las cuatro pestañas** sin perder la pestaña activa.
- **Ventana de detalle** al pulsar una fila de la tabla de
  seguimientos, con la línea temporal, el `InformeResolucion`
  recibido (presentado como ficha legible) y el mensaje de error si
  el estado terminal fue de fallo.
- **Capa superpuesta** (en inglés *overlay*) de finalización que
  aparece tras pulsar Finalizar para dejar claro que el servidor ha
  cerrado.
- **Pestaña *Estados de agentes* reservada para los públicos**:
  filas con color según el estado observado vía A2A (operativo /
  degradado / no responde) para la Centralita y los dos
  especialistas públicos de cada grupo. Los roles privados
  esperados se muestran únicamente en la cabecera del grupo
  (etiqueta textual), sin fila propia ni estado.

### 6.2. Eventos en tiempo real (*Server-Sent Events*, SSE)

`/supervisor/api/stream` envía eventos:

| Tipo            | Cuándo se emite                                                          |
|-----------------|---------------------------------------------------------------------------|
| `state`         | Conexión inicial — contenido completo del estado, agrupado por grupo.    |
| `seguimiento`   | Cada vez que un seguimiento cambia de estado o se crea.                  |
| `grupo`         | Cuando un grupo aparece o desaparece del registro central.               |
| `log`           | Cada nuevo evento del registro cronológico.                              |
| `cierre`        | Al pulsar Finalizar; el cliente cierra su `EventSource`.                 |

El cliente cierra la conexión SSE cuando:

- el usuario selecciona una ejecución histórica (no hay flujo en vivo),
- el usuario pulsa Finalizar (capa superpuesta y punto rojo),
- el servidor envía un evento `cierre`.

### 6.3. Puntos de acceso (*endpoints*) HTTP

| Método | Ruta                                              | Descripción                                                                |
|--------|---------------------------------------------------|----------------------------------------------------------------------------|
| GET    | `/supervisor`                                     | Panel HTML                                                                 |
| GET    | `/supervisor/api/state`                           | Estado en vivo (acepta `?grupo=` para filtrar)                             |
| GET    | `/supervisor/api/grupos`                          | Lista de grupos descubiertos con su composición pública/privada            |
| GET    | `/supervisor/api/seguimientos`                    | Lista en vivo (acepta `?grupo=` para filtrar)                              |
| GET    | `/supervisor/api/seguimientos/{id}`               | Detalle en vivo                                                            |
| GET    | `/supervisor/api/resumen`                         | Métricas en vivo (acepta `?grupo=` para filtrar)                           |
| GET    | `/supervisor/api/ejecuciones`                     | Listado histórico                                                          |
| GET    | `/supervisor/api/ejecuciones/{id}`                | Detalle histórico                                                          |
| GET    | `/supervisor/api/escenarios`                      | Catálogo del formulario de inyección                                       |
| GET    | `/supervisor/api/stream`                          | SSE en tiempo real                                                         |
| GET    | `/supervisor/api/csv/{seguimientos\|resumen\|log}`| CSV en vivo (acepta `?grupo=` para filtrar)                                |
| GET    | `/supervisor/api/ejecuciones/{id}/csv/{tipo}`     | CSV histórico                                                              |
| GET    | `/supervisor/api/consulta/bases-datos`            | Solo en modo consulta: lista los `.db` bajo `data/` con `nombre`, `tamano_bytes`, `mtime`, `num_ejecuciones` y `activa`. En modo activo devuelve 404. |
| POST   | `/supervisor/api/consulta/cargar`                 | Solo en modo consulta: cierra el almacén actual y abre el `.db` indicado en `{"ruta": "data/…/<fichero>.db"}`. Rechaza con 400 cualquier ruta fuera de `data/`. En modo activo devuelve 404. |
| POST   | `/supervisor/api/inyectar`                        | Inyección manual desde el panel (acepta `grupo` en el cuerpo)              |
| POST   | `/supervisor/api/finalizar`                       | Cierre ordenado                                                            |
| GET    | `/supervisor/static/...`                          | CSS/JS                                                                     |

El parámetro `?grupo=` es opcional en todos los extremos donde
aparece: si se omite, el extremo devuelve el agregado de todos los
grupos (vista general).

Las consultas históricas (`/api/ejecuciones[/...]` y los CSV
asociados) usan el auxiliar `_almacen_lectura`, que abre una
conexión SQLite **transitoria** si el almacén principal ya se cerró
tras pulsar Finalizar. Esto permite seguir consultando la sesión
recién finalizada sin reiniciar el supervisor.

El esquema de respuesta es estable y forma parte del contrato
público del supervisor, materializado en el paquete
[`contrato/`](../contrato/) de la raíz del proyecto.

---

## 7. Persistencia SQLite

### 7.1. Esquema

```
ejecuciones      (id, modo, inicio, fin, descripcion, perfil_registro)
grupos           (ejecucion_id, grupo_id, nombre, url_centralita,
                  publicos_json, roles_privados_esperados_json,
                  presencia_en_registro,
                  instante_primer_descubrimiento,
                  instante_ultima_presencia,
                  descripcion)
seguimientos     (ejecucion_id, task_id, grupo, url_destino,
                  tipo_emergencia, prioridad, descripcion, estado,
                  instante_creacion, instante_envio, instante_completed,
                  latencia_total_ms, error, informe_json, eventos_json)
log_eventos      (id, ejecucion_id, ts, tipo, origen, detalle)
```

Cambios respecto al Nivel 2: la tabla `ejecuciones` añade
`perfil_registro` para que el modo consulta indique contra qué
registro se grabó la sesión; la tabla `grupos` sustituye
`jid_centralita` por `url_centralita`, añade `publicos_json` con
los públicos observados (Centralita + dos especialistas),
`roles_privados_esperados_json` con los roles deducidos por
contrato (sin estado, solo composición) y los tres campos de
**presencia acumulativa** (`presencia_en_registro`,
`instante_primer_descubrimiento`, `instante_ultima_presencia`)
que materializan la regla de §7.2 del plan: un grupo descubierto
al menos una vez se persiste con su histórico aunque haya dejado
de figurar en el registro REST al cierre de la sesión. La tabla
`seguimientos` sustituye `id_emergencia` por `task_id`
(identificador A2A) y compacta las latencias en `latencia_total_ms`
(ya no hay fase `agree` independiente de `inform`).

Los `informe_json`, `eventos_json`, `publicos_json` y
`roles_privados_esperados_json` son JSON serializados en línea.
El esquema se crea de forma idempotente al abrir la BD.

### 7.2. Ciclo de vida

- **Modo activo:** el arranque del cliente A2A llama a
  `crear_ejecucion()`, cada `registrar_seguimiento()` y
  `registrar_evento()` persiste en la BD, y la rutina de apagado
  llama a `finalizar_ejecucion()` + `cerrar()`.
- **Modo consulta:** se abre la BD en lectura, no se crea ninguna
  ejecución nueva, y el almacén se cierra al finalizar.
- **Sembrado:** `sembrar_demo_si_vacio()` solo escribe si la tabla
  `ejecuciones` está vacía. Es seguro llamarla en cada arranque.

### 7.3. Borrar la BD para reiniciar

```bash
rm data/supervisor.db
python profesor_main.py            # vuelve a sembrar la demo
```

---

## 8. Pruebas manuales

> 🔄 Los procedimientos de esta sección se completan en F6.
> Mientras tanto, las pruebas manuales del Nivel 2 que dependen de
> XMPP no aplican; las pruebas del modo consulta y de la API HTTP
> siguen siendo válidas con los ajustes que se indican.

### 8.1. Validar que la interfaz arranca y muestra datos

```bash
rm -f data/supervisor.db
python profesor_main.py --modo consulta --no-abrir-navegador
```

Salida esperada (resumida):

```
Almacén SQLite abierto en data/supervisor.db
BD vacía → sembrada con ejecución demo (composición pública/privada incluida)
Modo CONSULTA — panel disponible en http://localhost:8000/supervisor
```

Abrir manualmente `http://localhost:8000/supervisor`. Comprobar:

- El selector de cabecera muestra "En vivo" + la ejecución de muestra.
- La cabecera indica el perfil del registro REST (en modo consulta, *"sin registro"*).
- La barra lateral lista los grupos de muestra con su composición pública/privada.
- La pestaña **Seguimientos** muestra la tabla de la vista general.
- Pulsar un grupo en la barra lateral filtra las cuatro pestañas a ese grupo sin perder la pestaña activa.
- Pulsar una fila abre la ventana de detalle con la línea de tiempo y la ficha del informe de resolución.
- Las pestañas **Resumen** y **Registro** se rellenan con datos coherentes y reflejan el filtro de grupo.
- Cambiar el conmutador de tema diurno/nocturno persiste tras recarga.

### 8.2. Validar que el botón Finalizar funciona

Estando el servidor en marcha, pulsar **⏹ Finalizar** en la cabecera.
Aparece un `confirm()`; tras aceptar:

- El botón se deshabilita (`Finalizando…`).
- El punto de la cabecera pasa a rojo.
- Aparece la capa superpuesta «Supervisor finalizado».
- El proceso termina en ≤ 3 s.
- El puerto queda liberado.

Verificar desde otra terminal:

```bash
curl -s -o /dev/null -w "%{http_code}\n" http://localhost:8000/supervisor
# debería devolver 000 (puerto cerrado)
```

### 8.3. Validar API con curl

```bash
# Estado actual (vista general)
curl -s http://localhost:8000/supervisor/api/state | jq .

# Estado del grupo "fenix"
curl -s "http://localhost:8000/supervisor/api/state?grupo=fenix" | jq .

# Grupos descubiertos con su composición pública/privada
curl -s http://localhost:8000/supervisor/api/grupos | jq .

# Listado de ejecuciones
curl -s http://localhost:8000/supervisor/api/ejecuciones | jq .

# Detalle de la ejecución #1
curl -s http://localhost:8000/supervisor/api/ejecuciones/1 | jq '.resumen'

# Exportar CSV de los seguimientos del grupo "fenix"
curl -s "http://localhost:8000/supervisor/api/csv/seguimientos?grupo=fenix" > segs_fenix.csv

# Finalizar
curl -s -X POST http://localhost:8000/supervisor/api/finalizar
```

### 8.4. Validar eventos del servidor (SSE)

```bash
curl -N http://localhost:8000/supervisor/api/stream
```

Debe imprimirse de inmediato un evento `state` con el JSON
agregado por grupos, y a partir de ahí líneas `: keepalive` cada
15 s. Tras un `POST /api/finalizar` desde otra terminal aparece un
evento `cierre` y la conexión se cierra.

### 8.5. Validar el modo activo contra el registro REST

Con la pila `ssmmaa-infraestructura` levantada (perfil `docker`):

```bash
# En el repositorio de infraestructura:
make up                                          # arranca registro REST en :8020

# En este repositorio:
python profesor_main.py --modo activo --no-abrir-navegador
```

Salida esperada:

```
Modo ACTIVO — perfil registro 'docker' (http://localhost:8020, proyecto: villa-olivar-n3)
Ejecución #N creada (modo=activo, grupos descubiertos=0)
Supervisor arrancado — panel en http://localhost:8000/supervisor
```

A medida que los grupos van registrándose en el servicio REST,
aparecen en la barra lateral sin reiniciar el supervisor. Al
detener con Ctrl+C, abrir el panel en modo consulta:

```bash
python profesor_main.py --modo consulta --no-abrir-navegador
```

El selector de ejecuciones debe mostrar tanto la ejecución demo (#1)
como la nueva (#N), con el perfil del registro grabado en la
cabecera de cada una.

### 8.6. Validar la conmutación entre perfiles del registro

Repetir §8.5 cambiando `perfil_registro_activo` en
`config/config.yaml` (`docker` → `servidor`) o usando
el sobrescritor de línea de órdenes `--perfil-registro`. La
cabecera del panel debe reflejar el perfil activo; la barra lateral
debe listar los grupos del registro nuevo, sin arrastrar los del
perfil anterior.

### 8.7. Validar el selector de fichero de persistencia (modo consulta)

Disponer de al menos dos ficheros `.db` bajo `data/`
(p. ej. `data/supervisor.db` y
`data/correccion_20260606.db`) y arrancar en modo consulta:

```bash
python profesor_main.py --modo consulta --no-abrir-navegador
```

Comprobaciones:

- La cabecera del panel muestra una **segunda fila** con un
  selector desplegable; el listado coincide con los ficheros
  `.db` encontrados bajo `data/`, ordenados por *mtime*
  descendente. El fichero activo aparece destacado.
- El extremo `GET /supervisor/api/consulta/bases-datos` devuelve
  el mismo listado en formato JSON, con `nombre`, `tamano_bytes`,
  `mtime`, `num_ejecuciones` y `activa`.
- Seleccionar un fichero distinto en el desplegable lanza
  `POST /supervisor/api/consulta/cargar` con la nueva ruta. El
  panel se recarga: la barra lateral, el selector de ejecución y
  las pestañas reflejan el contenido del nuevo `.db`. **No** hace
  falta reiniciar el supervisor.
- Una llamada directa a `POST /supervisor/api/consulta/cargar`
  con una ruta fuera de `data/` (p. ej. `../etc/passwd`) devuelve
  **HTTP 400** y no cambia el almacén activo:

  ```bash
  curl -s -o /dev/null -w "%{http_code}\n" \
       -X POST -H 'Content-Type: application/json' \
       -d '{"ruta": "../etc/passwd"}' \
       http://localhost:8000/supervisor/api/consulta/cargar
  # debería devolver 400
  ```

- Repetir el arranque en modo activo: el extremo
  `GET /supervisor/api/consulta/bases-datos` debe devolver
  **HTTP 404** ("Endpoint no disponible fuera del modo consulta")
  y la segunda fila de la cabecera no aparece.

---

## 9. Pruebas automáticas

Tras el cierre de la migración (F6), el conjunto de pruebas vive
en dos directorios complementarios y se ejecuta sin servidor REST
real, sin Centralitas reales y sin red:

```bash
pytest tests/ -v
# 429 tests pasan en ~40 s
```

### 9.1. `tests/agente_profesor/` — supervisor del profesor (367 tests)

Cubre el supervisor del Nivel 3 con simuladores (`AgenteSupervisorSimulado`,
`httpx.MockTransport`, fixture `aiohttp_client`):

| Fichero | Componente | Tests |
|---|---|---|
| `test_seguimientos.py`                   | Autómata `Seguimiento` N3 (sin fase `ACEPTADO`, terminales `RESUELTO/RECHAZADO/TIMEOUT/FALLIDO/INCOMPLETO`)   | 19 |
| `test_almacen_supervisor.py`             | Persistencia SQLite (ciclo de vida, aislamiento)                                                              | 19 |
| `test_descubrimiento_a2a.py`             | Re-descubrimiento periódico, regla acumulativa §7.2                                                            | 25 |
| `test_sondeo.py`                         | Sondeo A2A de los públicos descubiertos                                                                       | 21 |
| `test_vigilante.py`                      | Vigilancia de plazos del autómata N3                                                                          | 8  |
| `test_inyector.py`                       | Inyector A2A (`tasks/send` con `AlertaEmergencia`) + orquestador individual/colaborativo                      | 17 |
| `test_dominio_grupo_evaluado.py`         | `GrupoEvaluado`, `AgentePublico`, regla de presencia centrada en la Centralita                                | 23 |
| `test_dominio_escenario.py`              | `Escenario`, `CoordinacionRequerida`, `CriterioAceptacion`                                                    | 10 |
| `test_escenarios_validacion.py`          | Reglas de coherencia §8.5                                                                                     | 35 |
| `test_escenarios_cargador.py`            | Cargador público estricto / examen tolerante / recarga en caliente                                            | 13 |
| `test_serializacion_n3.py`               | Serializador del estado N3 al JSON del panel (sidebar + estados de agentes)                                   | 19 |
| `test_serializacion_escenarios.py`       | Serializador del catálogo para el diálogo *Probar escenario*                                                  | 11 |
| `test_coherencia_colaborativa.py`        | Métrica de resolución uniforme + cobertura de roles                                                           | 11 |
| `test_handlers.py`                       | Manejadores HTTP (state, seguimientos, CSV, ejecuciones, logout, middleware auth)                             | 46 |
| `test_handlers_estado_n3.py`             | Puente `_construir_estado` ↔ serializador N3                                                                  | 5  |
| `test_handlers_f5.py`                    | Endpoints del catálogo y `probar-escenario` (individual + colaborativo)                                       | 18 |
| `test_integracion_n3.py`                 | Integración F1+F2+F3 con `MockTransport` (descubrimiento → sondeo → inyección, individual y colaborativa)     | 4  |
| `test_supervisor_contra_escenarios_publicos.py` | Tests del supervisor integrado contra los 37 escenarios públicos versionados (parametrizado por hito × comportamiento) | 31 |
| `test_supervisor_contra_escenarios_examen.py` | Tests del supervisor integrado contra el catálogo de examen (catálogo sintético en `tmp_path` + bloque opcional sobre el catálogo local del profesor) | 27 |
| `test_agente_consulta.py`                | Modo consulta (BD en lectura, sembrado desactivado)                                                            | 5  |
|                                          | **Subtotal**                                                                                                  | **367** |

> El módulo privado `_helpers_supervisor.py` (no descubierto por
> pytest porque empieza por `_`) agrupa las primitivas comunes a
> los dos archivos `test_supervisor_contra_escenarios_*`:
> construcción del supervisor en frío sin servidor web ni tareas
> asíncronas, gestores `MockTransport` configurables por
> comportamiento (correcta / traza_vacia / rechazada / fallida_500 /
> informe_invalido) y fábrica de grupo simulado.

### 9.2. `tests/profesor/modelos/` — contrato externo (62 tests)

Verifica los modelos Pydantic del paquete [`contrato/`](../contrato/)
de la raíz del proyecto (fusionado desde la rama
`evaluacion-profesor`). Cubre la validación de los `DataPart` que
viajan por A2A entre el supervisor del profesor y las Centralitas
de los grupos:

| Fichero | Modelo Pydantic | Tests |
|---|---|---|
| `test_alerta_emergencia.py`  | `AlertaEmergencia`, `Ubicacion`                                                       | 12 |
| `test_informe_resolucion.py` | `InformeResolucion`                                                                   | 8  |
| `test_informe_actuacion.py`  | `InformeActuacion`                                                                    | 5  |
| `test_traza.py`              | `EventoTraza`, `VisibilidadAgente`, `RolAgente`                                       | 9  |
| `test_consulta_estado.py`    | `ConsultaEstado`                                                                      | 4  |
| `test_estado_agente.py`      | `EstadoAgente`                                                                        | 6  |
| `test_agent_card.py`         | `AgentCard`, `Capacidades`, `Habilidad`                                               | 10 |
| `test_tipos.py`              | Enumerados (`TipoEmergencia`, `Prioridad`, `RolEspecialista`, `EstadoFinal`, `EstadoTask`) | 8  |
|                              | **Subtotal**                                                                          | **62** |

Patrón común para las tareas periódicas: simulador del cliente A2A
en `conftest.py` y `httpx.MockTransport` para los `AsyncClient`.
Las pruebas HTTP usan el cliente de pruebas de `pytest-aiohttp`
(incluido en `requirements.txt`). Las pruebas del contrato usan
`pydantic >= 2.0` (también en `requirements.txt`).

Documentación detallada del conjunto de pruebas en
[`docs/agente_profesor/testing_profesor.md`](../docs/agente_profesor/testing_profesor.md).
Ficha técnica de cada tarea periódica en
[`docs/agente_profesor/behaviours_profesor.md`](../docs/agente_profesor/behaviours_profesor.md).

---

## 10. Plan de trabajo pendiente

El detalle del plan de migración está en
[`docs/agente_profesor/plan_adaptacion_nivel3.md`](../docs/agente_profesor/plan_adaptacion_nivel3.md).
Resumen de fases por orden de ejecución:

1. **F1 — Descubrimiento.** Cargar `perfiles_registro`, implementar
   la tarea periódica `descubrimiento_a2a`, materializar
   `dominio/grupo_evaluado.py` (con `roles_privados_esperados`
   como información de composición) y validar la conmutación entre
   los tres perfiles.
2. **F2 — Sondeo A2A de públicos.** Reescribir `sondeo.py` sobre
   `httpx.AsyncClient` para cubrir únicamente los agentes públicos
   descubiertos en el registro REST; adaptar `vigilante.py` a los
   plazos del ciclo A2A.
3. **F3 — Inyección A2A y catálogo público.** Reescribir
   `inyector.py` para emitir `tasks/send` con `AlertaEmergencia` e
   interpretar el `InformeResolucion`. Materializar el directorio
   `agente_profesor/escenarios/` con `publicos/`, `examen/`,
   `cargador.py` y `validacion.py` (plan §8.1 y §8.4). Cada
   escenario es un YAML autocontenido. Añadir el test de
   coherencia `tests/agente_profesor/test_escenarios_coherencia.py`
   que aplica las reglas de §8.5 a los `.yaml` de ambos
   subdirectorios; el supervisor rechaza el arranque del modo
   activo si el catálogo público contiene algún escenario inválido.
   El botón del panel queda como **"Probar escenario"** con la
   pestaña *Hitos públicos*; los seguimientos se marcan con
   `procedencia_escenario = "publico"` y el `hito_evaluado`
   asociado.
4. **F4 — Frontend.** Filtro por grupo transversal a las cuatro
   pestañas, cabecera de grupo con la composición pública
   observada y los roles privados esperados (informativos),
   perfil del registro en la cabecera global.
5. **F5 — Modo examen y colaborativos.** El cargador
   (`escenarios/cargador.py`) atiende también `escenarios/examen/`;
   la pestaña *Modo examen* del diálogo aparece **solo si la
   carpeta contiene ficheros válidos** (plan §8.3, sin clave) y se
   acompaña del banner *"Modo examen activo — N escenarios
   cargados"* en la cabecera. Nuevo extremo
   `POST /supervisor/api/recargar-catalogos` para reescanear sin
   reiniciar. Inyector capaz de **lotes colaborativos** que abren
   un seguimiento por grupo dentro de la ventana definida en
   `coordinacion_requerida` (plan §8.2); la pestaña *Resumen*
   añade la métrica de coherencia colaborativa.
6. **F6 — Cierre.** Suite de pruebas automáticas migrada, manual
   de uso actualizado y guion de verificación equivalente al
   `verificar_conexion.py` del Nivel 2, adaptado al registro REST.

> La fase intermedia *Inferencia de privados* del plan original se
> ha retirado de esta iteración (véase el aviso de §2 y el plan
> §6.2 / §7.3). El supervisor no consulta a la Centralita el
> estado de los privados; estos quedan exclusivamente como
> información de composición en la cabecera del grupo.

Mejoras opcionales identificadas pero no críticas para la
corrección:

1. Indicador de "obsolescencia" (verde/ámbar/rojo) en la pestaña
   *Estados de agentes* según la antigüedad de la última respuesta
   de sondeo o de la última inferencia vía Centralita.
2. Filtros de la lista de seguimientos por estado directamente
   desde la cabecera de la tabla, en complemento al filtro por
   grupo de la barra lateral.
3. Pruebas de integración con un registro REST real y una
   Centralita simulada: pruebas rápidas de validación (en inglés
   *smoke tests*) que cubran el flujo descubrimiento → sondeo →
   inyección → informe de extremo a extremo.

---

## 11. Manual de uso del Nivel 3

Esta sección consolida los flujos del profesor durante una sesión
real con la migración cerrada (fases F0–F6). El supervisor del N3
se opera desde el navegador; las únicas decisiones operativas en
la línea de órdenes son el modo de arranque y, si procede, la
ruta al fichero de configuración.

### 11.1. Arranque

Dos modos, ambos sin XMPP:

```bash
# Modo activo: arranca el servidor web del panel y la tarea
# periódica de descubrimiento contra el registro REST del perfil
# `perfil_registro_activo` de `config/config.yaml`.
python profesor_main.py --modo activo

# Modo consulta: el panel apunta a una BD SQLite preexistente para
# revisar sesiones pasadas (no descubre, no sondea, no inyecta).
python profesor_main.py --modo consulta
```

Cambiar entre los perfiles `docker` y `servidor` del registro REST
se hace editando `perfil_registro_activo` en `config/config.yaml`
o pasando `--perfil-registro <perfil>` en la línea de órdenes para
una ejecución concreta sin tocar el fichero.

### 11.2. Interpretación de la barra lateral

La barra lateral es **acumulativa** (§7.2 del plan): un grupo
descubierto al menos una vez en la sesión queda visible hasta el
final aunque deje de figurar en el registro. Cada entrada lleva un
dot de presencia centrado en la Centralita:

| Color | Estado | Significado | Inyectable |
|---|---|---|---|
| Verde  | `activo`   | Centralita en el registro y todos los públicos esperados también. | Sí |
| Ámbar  | `parcial`  | Centralita presente pero falta algún especialista público. | Sí (con marca textual del rol caído) |
| Rojo   | `ausente`  | Centralita no figura en el registro o no responde. | No (leyenda *"Centralita caída desde HH:MM:SS"*) |

El recuento al pie de cada entrada (`X segs · X OK · X KO ·
N púb. op.`) se actualiza con cada snapshot SSE.

### 11.3. Diálogo *"Probar escenario"*

Pulsando ⚡ *Probar escenario* en la cabecera se abre el diálogo
con dos pestañas:

- **Hitos públicos.** Visible siempre. Lista los escenarios del
  catálogo público (`agente_profesor/escenarios/publicos/*.yaml`)
  agrupados por hito (`H1-E1`, `H1-E2`, …, `H6-E3`).
- **Modo examen.** **Visible solo** si la carpeta
  `agente_profesor/escenarios/examen/` contiene escenarios
  válidos. El indicador del modo examen aparece también como
  banner *"Modo examen activo — N escenarios cargados"* bajo la
  cabecera del panel.

Cada escenario lleva:

- `id` único en el catálogo cargado, `hito_evaluado` (p. ej.
  `H3-E5`), descripción breve y previsualización del texto de la
  alerta.
- Modalidad: `Individual` (un grupo destino) o
  `Colaborativa (≥ N grupos)` con marca ámbar `colab.×N`.

Al seleccionar un escenario aparece la ficha de detalle (criterio
de aceptación, roles requeridos) y el selector de grupos:

- En **individuales**, un único `<select>` con los grupos
  inyectables; los AUSENTES aparecen deshabilitados con la marca
  *"Centralita caída"*.
- En **colaborativos**, una lista de *checkboxes* — el botón
  *Lanzar* se deshabilita con un aviso si no hay suficientes
  grupos inyectables para alcanzar el `grupos_minimos` del
  escenario.

El botón *↻ Recargar catálogos* de la cabecera del diálogo invoca
`POST /supervisor/api/recargar-catalogos` y vuelve a escanear los
dos subdirectorios sin reiniciar el supervisor. Si el catálogo
público se rompe (un YAML inválido), la respuesta es 422 con la
lista de problemas y los catálogos en memoria no cambian; el
panel los presenta al profesor.

### 11.4. Modo examen — flujo del día de la prueba

El modo examen del N3 **no usa clave** (plan §8.3): la
confidencialidad del catálogo recae en la **ausencia física** de
los ficheros hasta el momento del examen.

1. **Antes del examen.** La carpeta `escenarios/examen/` está
   vacía (solo `.gitkeep`). El `.gitignore` excluye los `.yaml`
   para evitar commits accidentales.
2. **Al iniciar el examen.** El profesor copia los `.yaml` del
   examen a `agente_profesor/escenarios/examen/` (desde un
   archivo cifrado o una memoria USB). En el panel pulsa
   *Recargar catálogos*: el banner aparece y la pestaña *Modo
   examen* se hace visible con los nuevos escenarios.
3. **Durante el examen.** El profesor lanza escenarios desde la
   pestaña *Modo examen*; cada seguimiento se marca con
   `procedencia_escenario = "examen"` para poder separarlos a
   posteriori en el modo consulta.
4. **Al finalizar.** El profesor borra los `.yaml` de
   `escenarios/examen/` (o ejecuta `git clean -f -X
   agente_profesor/escenarios/examen/`). La siguiente recarga
   oculta la pestaña y deshabilita el banner.

### 11.5. Escenarios colaborativos y coherencia

Un escenario colaborativo (`coordinacion_requerida.modalidad ==
"colaborativa"`) se inyecta a varias Centralitas dentro de una
ventana acotada (`ventana_segundos`, plan §11 D7). Los N
seguimientos comparten el mismo `id_emergencia` para correlacionar
el lote.

La pestaña *Resumen* del panel incluye una tabla *Coherencia
colaborativa* con una fila por lote:

| Columna | Significado |
|---|---|
| ID | Primer fragmento del `id_emergencia` compartido |
| Hito | `hito_evaluado` del escenario |
| Escenario | `id` del escenario inyectado |
| Grupos | Número de Centralitas del lote |
| Coherencia | `uniforme` (todos aceptados según el criterio del escenario), `parcial` (alguno sí y alguno no) o `incoherente` (ninguno aceptado), con `(aceptables/total, %)` al lado |
| Roles cubiertos | Unión de los roles que aparecen en la `traza_participacion` de los seguimientos del lote |
| Roles que faltan | `roles_requeridos` del criterio que no aparecen en la unión |

### 11.6. Las cuatro pestañas del panel

- **Seguimientos.** Una fila por inyección con
  `ID/Grupo/Hito/Escenario/Tipo/Prioridad/Estado/Latencia total`.
  Al pulsar una fila se abre la ventana de detalle con el informe
  completo y la línea de tiempo. En vista por grupo, solo los del
  grupo seleccionado.
- **Estados de agentes.** Una fila por **agente público**
  (Centralita + dos especialistas públicos) con
  `Rol/URL A2A/Estado observado/Detalle/Emergencia actual/Último
  sondeo`. Los privados no aparecen aquí (§7.3): sus roles solo
  se anuncian en la cabecera del grupo como "privados
  esperados".
- **Resumen.** Métricas agregadas, reparto por estado/grupo/tipo
  y la tabla de coherencia colaborativa de §11.5.
- **Registro.** Log cronológico de eventos (arranque,
  inyecciones, respuestas, avisos) filtrable por grupo.

### 11.7. Modo consulta y CSV

Al pulsar ⏹ *Finalizar* en la cabecera, el supervisor vuelca
automáticamente tres CSV (`seguimientos.csv`, `resumen.csv`,
`log.csv`) en una subcarpeta con marca temporal junto a la BD
SQLite. La misma BD se puede revisar después con `--modo
consulta`. Los botones *⤓ CSV ...* de cada pestaña permiten
descargar las tablas a la carta sin esperar al cierre.

### 11.8. Solución de problemas

| Síntoma | Diagnóstico habitual |
|---|---|
| La barra lateral está vacía | El registro REST del perfil activo no es accesible. Comprueba `url_base` del perfil y la conectividad. |
| Un grupo aparece AUSENTE constantemente | La Centralita del grupo no se inscribe en el registro o ha caído. Revisa el log del grupo y los heartbeats. |
| El botón *Lanzar* está deshabilitado en un colaborativo | No hay suficientes grupos inyectables (presencia ≠ AUSENTE) para alcanzar `grupos_minimos`. |
| La pestaña *Modo examen* no aparece | La carpeta `escenarios/examen/` está vacía o los YAML son inválidos. Pulsa *Recargar catálogos* para forzar el escaneo. |
| *Recargar catálogos* responde 422 | Algún YAML del catálogo público es inválido. La respuesta lista los problemas; corrige el fichero indicado. |

### 11.9. Catálogo de escenarios disponibles

El catálogo público está materializado y se carga automáticamente
desde `agente_profesor/escenarios/publicos/`. Cada YAML incluye una
cabecera con comentario pedagógico que enumera el escenario del
documento `doc/HITOS_EVALUACION.md` (rama `desarrollo-nivel3`) al
que corresponde, qué demuestra el grupo si la prueba cierra
correctamente y qué errores típicos detecta.

**Resumen por hito** (37 escenarios públicos):

| Hito | Escenarios | Modalidad | Ejemplos representativos |
|------|------------|-----------|--------------------------|
| H1 — Infraestructura A2A + Centralita        | 9 (E1–E9) | individuales | Incendio básico, accidente leve, derrame químico, inundación, entrada degenerada, derrumbe, alarma sin confirmar, alerta breve tras error, dos emergencias en un texto |
| H2 — Tres agentes con comunicación           | 8 (E1–E8) | individuales | Envío a un único especialista (Bomberos, Sanitario, Municipal), cadena con dependencia (Bomberos→Sanitario), paralelo sin dependencia, robo sin heridos (NO Sanitario), validación Pydantic, fallo localizado |
| H3 — Cinco agentes con coordinación          | 5 (E1–E5) | individuales | Cuatro roles (accidente compuesto), dos roles (robo con herido), los cinco roles (concentración multitudinaria), resolución sin registro, privado indispensable |
| H4 — Contract Net y respuesta al coordinador | 5 (E1–E5) | individuales | CFP entre unidades de Bomberos, `input-required` por datos faltantes, contrato estricto, reintento del ganador, ciclo de vida observable |
| H5 — Interoperabilidad y cascada             | 5 (E1–E5) | colaborativos (`grupos_minimos: 2`–`3`) | Despliegue policial extenso, emergencia sanitaria masiva, cascada química con víctimas, selección entre proveedores externos, compatibilidad inversa entre vecinos |
| H6 — Excelencia y robustez                   | 5 (E1–E5) | 3 individuales + 2 colaborativos | Petición degenerada, modalidad A+B mixta (colab.), streaming SSE en Task larga, caída de socio externo (colab.), latencia bajo umbrales |

**Catálogo de examen del profesor** (53 escenarios locales, no
versionados): vive en `agente_profesor/escenarios/examen/` y
materializa las cinco categorías de pruebas no anunciadas del §2
del documento de hitos:

| Categoría del documento | Pruebas | Hito asociado | Qué mide |
|---|---|---|---|
| §2.5 Latencia      | 20 | H6-E50..E69 | Tiempo medio, P95 y tasa de éxito sobre peticiones simples variadas (todos los tipos del catálogo) |
| §2.6 Completitud   | 15 | H3-E50..E64 | Campos obligatorios del informe, agentes participantes, coherencia subtarea↔rol |
| §2.7 Precisión     | 10 | H1-E50..E59 | Clasificación correcta, prioridad adecuada, especialistas correctos sin sobre-despacho |
| §2.8 Malformadas   |  5 | H6-E70..E74 | Estabilidad del agente, Task `failed` con mensaje, registro de error tras petición hostil |
| §2.9 Negociación   |  3 | H4-E50..E52 | Propuesta válida, comparación de propuestas, ejecución del ganador (Contract Net) |

El profesor copia los 53 YAML a la carpeta `examen/` antes de la
sesión real y los borra al terminar; mientras estén presentes, el
banner *"Modo examen activo"* y la pestaña *Modo examen* del diálogo
los expondrán automáticamente.

---

*Documento del agente supervisor del profesor — Villa Olivar — Nivel 3*
