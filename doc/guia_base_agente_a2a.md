# Guía de uso de `agentes/base_agente_a2a.py`

## Cómo construir los cinco agentes A2A del Nivel 3 sobre el esqueleto común

Esta guía describe cómo el alumno debe **completar el esqueleto
`agentes/base_agente_a2a.py`** de la rama `desarrollo-nivel3` y
cómo **derivar de él los cinco agentes** del sistema Villa Olivar
(Centralita, Bomberos, Sanitario, Policía y Servicios
Municipales) para que **procesen correctamente las tareas A2A**
que les llegan del supervisor del profesor y de otras Centralitas.

La guía también fija **convenciones de nombres y firmas** que
hacen que, llegado el examen, la adaptación al esqueleto
alternativo `factoria.AgenteA2A` de la rama `examen-alumno` sea
**mecánica** (cambiar la clase base y poco más). Ese camino corto
está descrito en
[`doc/GUIA_FACTORIA_NIVEL3.md`](GUIA_FACTORIA_NIVEL3.md) de la
rama `examen-alumno`.

---

## 1. Papel del esqueleto en la arquitectura

`BaseAgenteA2A` ocupa el lugar marcado en el §4.2 de
[`ARQUITECTURA.md`](ARQUITECTURA.md): la **composición ADK + A2A**
que es común a los cinco agentes. Sobre la pila documentada allí:

![Arquitectura interna de un agente del Nivel 3 — cuatro capas (Transporte, Ejecución, Razonamiento, Dominio)](img/arquitectura_nivel3_capas.svg)

`BaseAgenteA2A` cubre las **dos capas superiores** (Transporte y
Ejecución) y deja a cada subclase la responsabilidad de **aportar
su Razonamiento**: el `LlmAgent`, sus `FunctionTool`, su prompt y
el método de entrada que orquesta la respuesta a una alerta.

Esta separación es la razón por la que la migración a la factoría
es trivial: si el alumno respeta la frontera (Transporte/Ejecución
en la base, Razonamiento/Dominio en la subclase), basta sustituir
la clase base para cambiar de infraestructura sin tocar la
lógica.

---

## 2. Qué hace el esqueleto y qué tienes que escribir tú

### 2.1. Lo que asume la base (rellenando los `TODO`)

Cuando termines de implementar `agentes/base_agente_a2a.py`, la
clase `BaseAgenteA2A` deberá ocuparse de:

- Construir el `LlmAgent` de ADK con la instrucción de
  `prompts/{rol}.txt` y las `FunctionTool` de
  `herramientas/{rol}.py`.
- Construir el `AgentExecutor` que traduce `Task` A2A a sesiones
  ADK y viceversa.
- Construir el `A2AStarletteApplication` que expone el extremo
  HTTP (`POST /a2a`) y la Agent Card en
  `GET /.well-known/agent.json`.
- Cargar la Agent Card desde la `EspecificacionAgente` (no desde
  un JSON suelto: ver §6).
- Configurar el modelo LLM a partir del perfil activo de
  `config.yaml` (Ollama local, Ollama servidor o Gemini).
- Arrancar `uvicorn` sobre `host:puerto` cuando se invoca
  `arrancar()` y apagarlo limpiamente en `detener()`.
- Si el agente es público, dar de alta en el registro REST,
  mantener el *heartbeat* y dar de baja al cerrar (§9).

### 2.2. Lo que aporta cada subclase

Cada agente concreto (Centralita, Bomberos, …) escribe:

1. Su `__init__`, que invoca al de la base y construye el
   `LlmAgent` específico del rol (tools + prompt).
2. El método `manejar_alerta(self, alerta: AlertaEmergencia)
   -> InformeResolucion`, que es **el único punto de entrada
   funcional** del agente.
3. Opcionalmente, *handlers* para métodos JSON-RPC ajenos al
   núcleo A2A (Contract Net en el Hito 4 — ver §8).
4. Opcionalmente, una sobreescritura de `construir_agent_card`
   para enriquecer las habilidades publicadas.

Todo lo demás (servidor, dispatcher, traducción de la `Task`,
respuesta JSON-RPC) lo pone la base.

---

## 3. Convenciones que preservan la migración futura

La rama `examen-alumno` impone unos nombres y firmas en su
factoría. Si tu esqueleto del Nivel 3 los respeta, **el día del
examen solo cambiarás la línea de la clase base**. Las
convenciones obligatorias son:

| Pieza                            | Convención obligatoria                                                           |
|----------------------------------|----------------------------------------------------------------------------------|
| Método de entrada del agente     | `async def manejar_alerta(self, alerta: AlertaEmergencia) -> InformeResolucion` |
| Tipo de la entrada               | Instancia validada de `contrato.alerta_emergencia.AlertaEmergencia`              |
| Tipo de la salida                | Instancia validada de `contrato.informe_resolucion.InformeResolucion`            |
| Registro de handlers extra       | `self.registrar_handler("contract_net/cfp", self._handler_cfp)`                  |
| Ciclo de vida                    | `async def arrancar(self)` y `async def detener(self)`, con `await super().…`    |
| Composición de la Agent Card     | `def construir_agent_card(self) -> AgentCard` (subclase la sobrescribe)          |
| Configuración por agente         | Se inyecta como `EspecificacionAgente` leída de `config/agents.yaml`             |

> **Importante.** Dentro de la subclase, **nunca devuelvas un
> `dict`** desde `manejar_alerta`: devuelve una instancia del
> modelo Pydantic `InformeResolucion`. La validación impide que
> un campo mal escrito viaje al supervisor y se contabilice como
> tarea fallida.

---

## 4. Implementar el esqueleto: del `TODO` al método operativo

El fichero `agentes/base_agente_a2a.py` ya contiene la
**estructura** del `__init__` con los pasos marcados como `TODO`.
Esta sección guía la implementación de cada uno **manteniendo
visible la frontera entre lo común y lo específico del rol**.

### 4.1. `__init__` — composición de la pila ADK + A2A

```python
def __init__(self, especificacion: EspecificacionAgente) -> None:
    self.especificacion = especificacion
    self.rol = especificacion.rol
    self.host = especificacion.host
    self.puerto = especificacion.puerto

    self.instruction = self._cargar_instruccion()
    self.tools = self._cargar_herramientas()
    self.llm_agent = LlmAgent(
        name=f"{self.rol}_villa_olivar",
        instruction=self.instruction,
        tools=self.tools,
        model=self._configurar_modelo(),
    )
    self.executor = AgentExecutor(self.llm_agent)
    self.agent_card = self.construir_agent_card()
    self.app = A2AStarletteApplication(
        executor=self.executor,
        agent_card=self.agent_card,
    )
    self._handlers_extra: dict[str, Callable] = {}
```

Conviene **separar en métodos privados** las cuatro
operaciones de carga (`_cargar_instruccion`,
`_cargar_herramientas`, `_configurar_modelo`,
`construir_agent_card`). Así una subclase puede sobrescribir
cualquiera de ellas sin tocar el `__init__`.

### 4.2. `_cargar_instruccion` y `_cargar_herramientas`

Estas dos cargas son **idénticas para los cinco agentes** y
deben vivir en la base:

```python
def _cargar_instruccion(self) -> str:
    ruta = Path(f"prompts/{self.rol}.txt")
    if not ruta.is_file():
        raise FileNotFoundError(
            f"Falta el prompt del rol '{self.rol}' en {ruta}."
        )
    return ruta.read_text(encoding="utf-8")


def _cargar_herramientas(self) -> list[FunctionTool]:
    # Convención: cada rol expone una función `herramientas_<rol>()`
    # en herramientas/{rol}.py que devuelve la lista de FunctionTool.
    modulo = importlib.import_module(f"herramientas.{self.rol}")
    constructor = getattr(modulo, f"herramientas_{self.rol}")
    return constructor()
```

### 4.3. `_configurar_modelo` — perfiles Ollama y Gemini

Selecciona el modelo según `self.config_llm` (perfil activo de
`config/config.yaml`). Si el perfil exige una clave de API, se
valida la variable de entorno **antes** de arrancar el agente:

```python
def _configurar_modelo(self) -> Any:
    if "api_key_env" in self.config_llm:
        nombre_var = self.config_llm["api_key_env"]
        if not os.environ.get(nombre_var):
            raise RuntimeError(
                f"Variable de entorno '{nombre_var}' no definida. "
                f"Configura la clave de API antes de arrancar el agente."
            )
        return Gemini(model=self.config_llm["modelo"])
    # Ollama (local o servidor): se diferencia por base_url.
    return LiteLlm(
        model=self.config_llm["modelo"],
        base_url=self.config_llm["base_url"],
    )
```

### 4.4. `construir_agent_card` — Agent Card por código

La Agent Card **no se mantiene como JSON suelto** en
`agent_cards/`. Se construye en código a partir de la
`EspecificacionAgente` para que cambiar el host o el puerto en
`config/agents.yaml` baste sin tocar nada más:

```python
def construir_agent_card(self) -> AgentCard:
    return AgentCard(
        name=f"{self.rol}_villa_olivar",
        description=self.especificacion.descripcion,
        url=f"http://{self.host}:{self.puerto}",
        version="1.0.0",
        capabilities=Capacidades(streaming=True, pushNotifications=False),
        skills=self._habilidades_por_defecto(),
    )
```

Una subclase que quiera publicar habilidades específicas
sobrescribe `construir_agent_card` y añade su propia lista de
`Habilidad`. La base no impone una lista mínima más allá de los
campos del contrato (§2 de [`PROTOCOLO_A2A.md`](PROTOCOLO_A2A.md)).

### 4.5. Despacho de métodos: el extremo `POST /a2a`

El `AgentExecutor` que construye la base recibe la `Task`,
extrae el `DataPart`, lo valida contra
`contrato.alerta_emergencia.AlertaEmergencia` y delega en
`self.manejar_alerta(alerta)`. La forma estándar del despacho
en el `execute()` del executor es:

```python
async def execute(self, context: RequestContext, queue: EventQueue) -> None:
    # 1. Extraer el payload del primer mensaje de la Task.
    payload = context.message.parts[0].root.data
    # 2. Validar con Pydantic — punto único de fallo controlado.
    alerta = AlertaEmergencia.model_validate(payload)
    # 3. Delegar en la subclase: la única línea específica del rol.
    informe = await self._agente.manejar_alerta(alerta)
    # 4. Empaquetar el InformeResolucion como artefacto `data`
    #    y cerrar la Task con estado `completed`.
    await self._emitir_completado(queue, informe)
```

Mantener el `try/except` que traduce **cualquier excepción no
controlada** a una `Task` con estado `failed` y `error.message`
descriptivo es responsabilidad de la base: la subclase no debe
tener que envolver su `manejar_alerta` en *try/except* defensivos.

---

## 5. Crear un agente especialista — ejemplo Bomberos

Con la base ya operativa, **cada especialista cabe en una clase
corta**. La separación de responsabilidades es estricta: el
agente concreto **no toca el servidor, el dispatcher ni la
Agent Card**; solo aporta su `LlmAgent` y su `manejar_alerta`.

```python
# agentes/agente_bomberos.py
from agentes.base_agente_a2a import BaseAgenteA2A
from contrato.alerta_emergencia import AlertaEmergencia
from contrato.informe_actuacion import InformeActuacion
from contrato.informe_resolucion import InformeResolucion


class AgenteBomberos(BaseAgenteA2A):
    """Especialista de extinción y rescate."""

    async def manejar_alerta(
        self,
        alerta: AlertaEmergencia,
    ) -> InformeResolucion:
        # 1. El LlmAgent (ya construido por la base) decide la
        #    actuación a partir de la alerta y de sus FunctionTool.
        respuesta = await self.llm_agent.run_async(
            alerta.model_dump_json(),
        )
        # 2. Validar la salida del LLM en el modelo del contrato.
        #    Si el LLM ha devuelto algo no conforme, Pydantic lo
        #    detecta aquí: la base traducirá la excepción a
        #    `failed` con un mensaje claro.
        actuacion = InformeActuacion.model_validate_json(respuesta.text)
        # 3. Devolver siempre un InformeResolucion validado.
        return InformeResolucion(
            id_emergencia=alerta.id_emergencia,
            estado_final="resuelta",
            informes_especialistas=[actuacion],
        )
```

Tres observaciones importantes para que la migración al esquema
de la factoría sea trivial:

- **No hay** `if __name__ == "__main__":` ni `uvicorn.run(...)`
  dentro del módulo del agente. El arranque lo orquesta
  `main.py` a partir de `config/agents.yaml`.
- **No hay** `A2AStarletteApplication` ni `AgentExecutor` en
  esta clase: pertenecen a la base.
- La salida es **una instancia** de `InformeResolucion`, no un
  `dict`. Devolver un diccionario "que parece" un informe es la
  primera causa de fallos en los tests del profesor.

---

## 6. Crear la Centralita — orquestación de especialistas

La Centralita es **ligeramente distinta** porque su
`manejar_alerta` no resuelve la emergencia por sí sola: clasifica
la alerta y reparte subtareas entre los especialistas
correspondientes (propios y, en los Hitos 5-6, de otros grupos).

```python
# agentes/agente_centralita.py
from agentes.base_agente_a2a import BaseAgenteA2A
from contrato.alerta_emergencia import AlertaEmergencia
from contrato.informe_resolucion import InformeResolucion
from cliente_pruebas.cliente_a2a import ClienteA2A


class AgenteCentralita(BaseAgenteA2A):
    """Coordinador del grupo: recibe alertas y distribuye subtareas."""

    def __init__(self, especificacion):
        super().__init__(especificacion)
        # Las URL de los especialistas privados se declaran en
        # config/agents.yaml dentro del bloque parametros.privados,
        # de modo que cambiar de perfil de red (local → aula) no
        # obliga a tocar el código del agente.
        self._privados: dict[str, str] = especificacion.parametros.get(
            "privados", {},
        )

    async def manejar_alerta(
        self,
        alerta: AlertaEmergencia,
    ) -> InformeResolucion:
        # 1. Clasificar con el LlmAgent (ya construido por la base).
        clasificacion = await self.llm_agent.run_async(
            alerta.model_dump_json(),
        )
        especialistas = self._extraer_especialistas(clasificacion.text)

        # 2. Convocar a cada especialista por A2A.
        informes = []
        for rol in especialistas:
            url = self._url_para_rol(rol)
            async with ClienteA2A(url_base=url) as cliente:
                respuesta = await cliente.enviar_tarea(alerta=alerta)
                informes.append(respuesta.informe_actuacion)

        # 3. Agregar y devolver el InformeResolucion único.
        return InformeResolucion(
            id_emergencia=alerta.id_emergencia,
            estado_final="resuelta",
            informes_especialistas=informes,
        )

    def _url_para_rol(self, rol: str) -> str:
        if rol in self._privados:
            return self._privados[rol]
        # Públicos del grupo o de otros grupos: descubrir en el
        # registro REST (Hitos 5-6, ver §9).
        return self._descubrir_publico(rol)
```

El bloque correspondiente en `config/agents.yaml` declara
las URL privadas en `parametros`:

```yaml
- identificador: "centralita"
  rol: "centralita"
  visibilidad: "publico"
  modulo: "agentes.agente_centralita"
  clase: "AgenteCentralita"
  host: "0.0.0.0"
  puerto: 8110
  activo: true
  parametros:
    privados:
      policia:   "http://localhost:8140"
      municipal: "http://localhost:8150"
```

---

## 7. Procesar la `Task` A2A: del JSON-RPC al `manejar_alerta`

Aunque la subclase no ve el detalle del transporte, conviene
tener claro **el viaje completo** del primer mensaje del
supervisor hasta `manejar_alerta`. El siguiente flujo lo asume y
lo implementa la base (§4.5):

1. El supervisor envía `POST /a2a` con cuerpo JSON-RPC
   (`method: "tasks/send"`, `params.task.id: <uuid>`,
   `params.message.parts[0].kind: "data"`).
2. El `A2AStarletteApplication` valida la envoltura JSON-RPC:
   - JSON mal formado → `-32700`.
   - Falta `method` o `params` → `-32600`.
   - `method` desconocido y sin handler registrado → `-32601`.
3. El executor extrae el `DataPart` del primer mensaje y lo
   valida contra el modelo `AlertaEmergencia` del contrato.
4. La base invoca `await self.manejar_alerta(alerta)`.
5. La respuesta se empaqueta:
   - Éxito → `Task` con `status: completed`, artefacto `data`
     conteniendo el `InformeResolucion` serializado.
   - Excepción no controlada → `Task` con `status: failed`,
     `error.code: -32000` y `error.message` con la excepción.
6. El supervisor recibe la `Task` final como respuesta JSON-RPC
   (modo síncrono `tasks/send`) o como stream SSE (modo
   `tasks/sendSubscribe`, ver §10).

Lo único que la subclase aporta a este flujo es el **paso 4**;
todo lo demás vive en la base.

---

## 8. Métodos JSON-RPC extra: Contract Net (Hito 4)

Contract Net añade `contract_net/cfp` (*Call For Proposal*) y
`contract_net/award` (adjudicación). En lugar de modificar el
dispatcher, la base ofrece un **registro de handlers**:

```python
# En la base
def registrar_handler(
    self,
    metodo: str,
    funcion: Callable[[dict], Awaitable[dict]],
) -> None:
    self._handlers_extra[metodo] = funcion
```

El dispatcher comprueba `self._handlers_extra` antes de
devolver `-32601` para un método desconocido. Una subclase
registra sus handlers en su `__init__`:

```python
class AgenteBomberos(BaseAgenteA2A):

    def __init__(self, especificacion):
        super().__init__(especificacion)
        self.registrar_handler("contract_net/cfp", self._handler_cfp)
        self.registrar_handler("contract_net/award", self._handler_award)

    async def _handler_cfp(self, params: dict) -> dict:
        propuesta = await self._evaluar_cfp(params)
        return {"propuesta": propuesta.model_dump()}

    async def _handler_award(self, params: dict) -> dict:
        await self._aceptar_award(params)
        return {"aceptado": True}
```

La base se encarga de:

- Parsear el JSON-RPC y extraer `params`.
- Invocar al handler con `params` deserializado.
- Envolver el `result` en la respuesta JSON-RPC del cliente.
- Traducir cualquier excepción del handler a `-32000` con el
  mensaje del fallo (HTTP 500).

Esta misma firma (`registrar_handler(metodo, funcion)`) es la
que expone la factoría del examen, así que los handlers de
Contract Net se migran sin cambios.

---

## 9. Ciclo de vida: inscripción REST y *heartbeat*

Los métodos `arrancar` y `detener` de la base ejecutan el ciclo
HTTP. La inscripción del agente público en el registro REST de
Villa Olivar **no es automática**: se incorpora sobrescribiendo
estos métodos en la subclase con la regla del `super()` al
principio (alta tras arrancar HTTP) y al final (baja tras parar
HTTP):

```python
class AgenteBomberos(BaseAgenteA2A):

    async def arrancar(self) -> None:
        await super().arrancar()
        if self.especificacion.visibilidad == "publico":
            await self._registrar_en_directorio()
            self._tarea_heartbeat = asyncio.create_task(self._latir())

    async def detener(self) -> None:
        if self.especificacion.visibilidad == "publico":
            self._tarea_heartbeat.cancel()
            await self._darse_de_baja()
        await super().detener()
```

Los métodos `_registrar_en_directorio`, `_latir` y
`_darse_de_baja` viven en
[`descubrimiento/descubrimiento_a2a.py`](../descubrimiento) y
encapsulan los `POST`, `PUT` y `DELETE` del registro REST
descritos en
[`registro_rest_para_clientes.md`](registro_rest_para_clientes.md).

> Esta misma estructura (`super()` + alta condicionada a
> visibilidad pública) es la que prescribe la factoría del
> examen, así que las dos sobreescrituras viajan sin cambios al
> esqueleto `factoria.AgenteA2A`.

---

## 10. Streaming SSE (Hito 6)

El método `tasks/sendSubscribe` exige una respuesta **Server-Sent
Events** con eventos parciales (`TaskStatusUpdateEvent`,
`TaskArtifactUpdateEvent`) y un evento final con
`final: true`. El esqueleto resuelve el caso síncrono
(`tasks/send`) en el §4.5; la variante con streaming es **una
sobreescritura** en la base que la subclase no necesita tocar:

```python
# En la base
async def _procesar_tasks_send_subscribe(
    self,
    request: Request,
) -> StreamingResponse:
    # Genera eventos SSE conforme el LlmAgent emite outputs.
    ...
```

La subclase sigue exponiendo **el mismo** `manejar_alerta`. Esto
preserva el contrato: el día del examen, el supervisor decide si
invoca `tasks/send` o `tasks/sendSubscribe` y el agente responde
igual de bien con el mismo cuerpo de método de la subclase.

---

## 11. Convenciones que garantizan la migración trivial al examen

Resumen accionable. Si tu código del Nivel 3 cumple estos siete
puntos, **la rama del examen solo te pedirá cambiar la clase
base**:

1. La subclase **deriva de `BaseAgenteA2A`** (esta rama) o de
   `factoria.AgenteA2A` (rama del examen). El resto del cuerpo
   es idéntico.
2. El método de entrada se llama **siempre**
   `async def manejar_alerta(self, alerta: AlertaEmergencia)
   -> InformeResolucion`.
3. La entrada es una instancia validada de `AlertaEmergencia` y
   la salida una instancia validada de `InformeResolucion`.
   **Nunca** un `dict`.
4. Los métodos JSON-RPC extra (Contract Net) se registran con
   `self.registrar_handler(metodo, funcion)` desde el `__init__`.
5. El ciclo de vida usa `arrancar` / `detener` con `super()` y
   condiciona la inscripción REST a
   `self.especificacion.visibilidad == "publico"`.
6. La Agent Card se construye en código sobrescribiendo
   `construir_agent_card`. **No** se mantienen JSON sueltos en
   `agent_cards/`.
7. El arranque del agente está en `main.py` a partir de
   `config/agents.yaml`. **Ningún** módulo de `agentes/`
   contiene `if __name__ == "__main__":` ni `uvicorn.run(...)`.

---

## 12. Errores frecuentes

- **Devolver un `dict` desde `manejar_alerta`.** La validación
  Pydantic es lo único que separa al agente de generar un
  `InformeResolucion` malformado. Si vuelves un `dict`, el
  supervisor lo marcará como tarea inválida.
- **Construir la Agent Card cargando un JSON suelto.** Cualquier
  cambio en `config/agents.yaml` (puerto, host, descripción)
  obliga a editar también el JSON, y `url` en la tarjeta acaba
  difiriendo de la `url_a2a` del registro. El contrato exige
  coincidencia literal (§2 de
  [`contrato_supervisor_nivel3.md`](contrato_supervisor_nivel3.md)).
- **Arrancar `uvicorn` dentro del módulo del agente.** Esto
  invalida la orquestación de `main.py` y, más adelante, impide
  cambiar la clase base por la del examen sin reescribir el
  agente.
- **Omitir la inscripción REST en agentes públicos.** Si la
  sobreescritura de `arrancar` prescinde de
  `_registrar_en_directorio`, el supervisor no descubre al
  agente y los Hitos 5-6 fallan sistemáticamente.
- **Tocar el dispatcher de la base para soportar Contract Net.**
  La extensibilidad está pensada para hacerse desde la subclase
  con `registrar_handler`. Modificar el dispatcher invalida la
  conformidad con la base de la factoría del examen.
- **Mezclar el contrato de `ontologia/modelos_compartidos.py`
  del Nivel 2** con los modelos de `contrato/`. El Nivel 3 usa
  exclusivamente `contrato/`; lo otro pertenece al transporte
  XMPP/FIPA-ACL y es incompatible con A2A.

---

## 13. Lectura complementaria

- [`AGENTES_A2A.md`](AGENTES_A2A.md) — Fichas funcionales de los
  cinco agentes (responsabilidades, herramientas, instrucciones,
  flujos).
- [`ARQUITECTURA.md`](ARQUITECTURA.md) — Composición ADK + A2A
  por capas (§4.2), perfiles LLM (§5.3) y modelo de despliegue.
- [`PROTOCOLO_A2A.md`](PROTOCOLO_A2A.md) — Ciclo de vida de la
  `Task`, JSON-RPC, Agent Card y SSE.
- [`contrato_supervisor_nivel3.md`](contrato_supervisor_nivel3.md)
  — Modelos Pydantic vinculantes (`AlertaEmergencia`,
  `InformeResolucion`, `InformeActuacion`, `AgentCard`).
- [`registro_rest_para_clientes.md`](registro_rest_para_clientes.md)
  — Endpoints del registro REST, *autotoken* y perfiles
  `local` / `servidor`.
- [`HITOS_EVALUACION.md`](HITOS_EVALUACION.md) — Criterios
  observables por hito (qué se exige en cada uno).

En la rama `examen-alumno`, la guía complementaria que cierra el
círculo es
[`GUIA_FACTORIA_NIVEL3.md`](GUIA_FACTORIA_NIVEL3.md): describe
cómo el mismo agente, escrito según las convenciones de esta
guía, se migra al esqueleto `factoria.AgenteA2A` con el cambio
de una sola línea por agente.

---

*Sistemas Multiagente — Grado en Ingeniería Informática —
Universidad de Jaén — Curso 2025-2026*
