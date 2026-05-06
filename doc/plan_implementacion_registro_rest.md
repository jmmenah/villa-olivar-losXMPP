# Plan de implementación — Servicio REST de registro en el contenedor XMPP

> Documento operativo. Enumera los pasos concretos para llegar de **cero** a un servicio REST de registro **funcional dentro del contenedor Docker del servidor XMPP de `sinbad2.ujaen.es`** y verificable de extremo a extremo. Una vez superada la verificación, los mismos pasos se replican en el `docker-compose` local que se entrega con el proyecto del Nivel 3 (ver §8).
>
> El diseño y las decisiones de fondo viven en [`discusion_servicio_registro_rest.md`](discusion_servicio_registro_rest.md). Este documento es el **runbook**.

---

## 0. Decisiones provisionales para la fase de verificación

Para no bloquear la verificación con cuestiones que siguen abiertas en §15 del documento de discusión, esta fase fija las siguientes decisiones **mínimas y reversibles**:

| Cuestión | Decisión | Razón |
|----------|----------|-------|
| Almacenamiento (§10 discusión) | **En memoria** (`dict` del proceso, decisión cerrada). | Cero dependencias; coherente con la recomendación para la prueba evaluativa. |
| Autorización (§6 discusión) | **Autotoken por agente** persistido en `.runtime/tokens/` (decisión cerrada). | Cada agente cierra el pestillo de su propia entrada. Implementar desde el principio para no parchear seguridad después. |
| Supervisor de procesos (§15·3 discusión) | **`s6-overlay`** (decisión cerrada). | Supervisión robusta de Prosody + uvicorn con reinicio individual y *fail-fast* del oneshot que verifica `proyectos.yaml`. ~1 MB añadidos a la imagen. |
| Persistencia entre reinicios (registro) | **No** (decisión cerrada). | Reinicio = catálogo limpio; alta de los agentes al arrancar (recuperando su token persistido en disco). |
| Métricas Prometheus (§11 y §15·2 discusión) | **Pospuesto a fase 7** del roadmap, no bloqueante para verificación inicial. | Logging estructurado basta para el primer corte; las métricas se incorporan tras la verificación funcional. |

Cuando la verificación termine, se reabren con criterio en §8 (replicación local) y, posteriormente, en una segunda iteración del servicio.

---

## 1. Estructura de ficheros del servicio

El código del registro vive en una nueva carpeta `registro/` en la raíz del proyecto. Se mantiene **separado** del código de los agentes para que pueda construirse y desplegarse de forma independiente.

```
VillaOlivar/
├── registro/
│   ├── __init__.py
│   ├── app.py                   # FastAPI: definición de endpoints multi-proyecto
│   ├── modelos.py               # Pydantic: contrato de entrada/salida
│   ├── almacen.py               # Catálogo multi-proyecto en memoria + tarea TTL
│   ├── proyectos.py             # Carga y validación de proyectos.yaml
│   ├── proyectos.yaml           # Configuración del servidor: lista de proyectos
│   ├── requirements.txt         # fastapi, uvicorn, pydantic, pyyaml
│   ├── Dockerfile               # Imagen combinada XMPP + Registro
│   ├── entrypoint.sh            # Lanza Prosody y uvicorn en paralelo
│   └── tests/
│       ├── __init__.py
│       ├── test_app.py          # Pytest sobre el contrato REST multi-proyecto
│       ├── test_almacen.py      # Pytest sobre el almacén y el TTL
│       └── test_proyectos.py    # Pytest sobre la carga de proyectos.yaml
└── (resto del proyecto sin tocar)
```

**Por qué carpeta separada y no submódulo de `agentes/`:** el registro **no es un agente**. Es infraestructura del aula y se despliega por separado. Mezclar su código con `agentes/` introduce un acoplamiento innecesario y entorpece el empaquetado Docker.

**Por qué `proyectos.yaml` está dentro de `registro/`:** es un fichero **de configuración del servidor** (no de los agentes), y en producción se monta como volumen en `/etc/registro/proyectos.yaml` del contenedor (§4.1, §5.3). Conservarlo aquí en el repositorio sirve como valor por defecto y como artefacto versionable; el operador puede sobreescribirlo en despliegue sin reconstruir la imagen.

---

## 2. Implementación del servicio FastAPI

### 2.1. `proyectos.py` — Carga y validación de `proyectos.yaml`

Módulo dedicado a leer la configuración multi-proyecto del servidor. Responsabilidades:

- `cargar_proyectos(ruta) -> dict[str, ConfiguracionProyecto]` — lee el YAML, valida estructura y devuelve un diccionario `{id_proyecto: ConfiguracionProyecto}`.
- Validaciones que tienen que dar **fail-fast** al arrancar:
  - El fichero existe y es legible.
  - La clave raíz `proyectos` está presente y no está vacía.
  - Cada `id_proyecto` cumple `^[a-z][a-z0-9-]{2,40}$`.
  - Cada proyecto tiene `categorias` (lista no vacía de cadenas en minúsculas, sin tildes ni espacios).
  - `categoria_obligatoria`, si está presente, pertenece a `categorias`.
- En cualquier fallo: `raise ConfiguracionProyectosInvalida(mensaje)` con un mensaje útil; `app.py` deja propagar la excepción para que el contenedor caiga.

Constantes simbólicas:

```python
RUTA_PROYECTOS_DEFECTO = "/etc/registro/proyectos.yaml"
PATRON_ID_PROYECTO = r"^[a-z][a-z0-9-]{2,40}$"
PATRON_CATEGORIA = r"^[a-z][a-z0-9_]{1,30}$"
```

`ConfiguracionProyecto` es un modelo Pydantic con `descripcion: str`, `categorias: tuple[str, ...]`, `categoria_obligatoria: str | None`.

### 2.2. `modelos.py` — Contrato de entrada/salida

Modelos Pydantic que reflejan §4 y §5 del documento de discusión. **El catálogo de roles ya no es un `Literal` fijo**: las categorías válidas dependen del proyecto, así que `app.py` valida el `rol` contra el catálogo del proyecto al recibir la petición y devuelve `400 Bad Request` con la lista válida si no coincide. El modelo Pydantic acepta `rol: str` y delega la validación al endpoint.

Campos a modelar (registro mínimo: identidad y localización; ningún snapshot de capacidades — ver §4 del documento de discusión):
- `AltaAgenteRequest` — campos `grupo: str`, `rol: str`, `url_a2a: str`, `url_agent_card: str`, `token: str` (URL-safe, longitud mínima `LONGITUD_MINIMA_TOKEN`). El token llega en el cuerpo del alta y es lo que el agente usará luego para autenticarse en heartbeat y baja (§6 del documento de discusión).
- `RegistroAgente` — lo que devuelve el registro: incluye `id`, `grupo`, `rol`, `url_a2a`, `url_agent_card`, `alta` (datetime), `ultimo_heartbeat` (datetime). **No expone `token` ni `token_hash`**: son secretos del agente y del registro respectivamente.
- `CatalogoProyecto` — respuesta de `GET /proyectos/{proyecto}/agentes`: dict cuyas claves son las categorías del proyecto y cuyos valores son listas de `RegistroAgente`.
- `ResumenProyecto` — entrada del listado `GET /proyectos`: `id`, `descripcion`, `categorias`.
- `EstadoSalud` — respuesta de `GET /health` con `proyectos_hospedados` y `agentes_por_proyecto`.

Constantes simbólicas del módulo:

```python
LONGITUD_MINIMA_TOKEN = 32          # caracteres URL-safe (≈ 192 bits de entropía)
LONGITUD_MAXIMA_TOKEN = 128         # acotado para evitar payloads anómalos
```

### 2.3. `almacen.py` — Catálogo multi-proyecto en memoria

Clase `AlmacenRegistro` con responsabilidades. **Todas las operaciones llevan ahora `id_proyecto` como primer parámetro**, porque la unicidad de `id_agente` es por proyecto, no global.

- `dar_alta(id_proyecto, grupo, rol, url_a2a, url_agent_card, token) -> RegistroAgente` — genera `id = f"{grupo}.{rol}"`, valida unicidad **dentro del proyecto** (lanza `IdDuplicado` si colisiona dentro de ese proyecto), calcula `token_hash = sha256(token)` y lo guarda como atributo interno de la entrada. El llamador (en `app.py`) ya ha validado que `rol` está en el catálogo del proyecto y que el `token` cumple el formato.
- `verificar_token(id_proyecto, id_agente, token) -> bool` — devuelve `True` si la pareja `(id_proyecto, id_agente)` existe **y** `sha256(token) == token_hash` almacenado. Devuelve `False` en cualquier otro caso. La comparación se hace con `hmac.compare_digest` para evitar *timing attacks*. Lanza `AgenteNoEncontrado` si el id no existe (el llamador traduce a 404 vs 403 según convenga). Ver §6 del documento de discusión.
- `actualizar_heartbeat(id_proyecto, id_agente)` — actualiza `ultimo_heartbeat`; lanza `AgenteNoEncontrado` si la pareja `(id_proyecto, id_agente)` no existe. **No** verifica el token: la verificación se hace en `app.py` antes de llamar a este método (separación de responsabilidades).
- `dar_baja(id_proyecto, id_agente)` — elimina la entrada; lanza `AgenteNoEncontrado` si no existe. Igual que `actualizar_heartbeat`: la verificación del token la hace el llamador.
- `consultar_por_rol(id_proyecto, rol) -> list[RegistroAgente]` — devuelve la lista (posiblemente vacía).
- `consultar_por_id(id_proyecto, id_agente) -> RegistroAgente | None`.
- `catalogo_proyecto(id_proyecto, categorias) -> CatalogoProyecto` — agrupado por las categorías declaradas en el catálogo del proyecto (incluye claves vacías para categorías sin agentes).
- `reset_proyecto(id_proyecto)` — vacía el almacén **del proyecto indicado**; no toca otros proyectos.
- `purgar_caducados()` — elimina entradas con `ultimo_heartbeat < now - TTL` en **todos los proyectos**, devuelve un dict `{id_proyecto: lista_ids_purgados}` para el log.
- `conteo_por_proyecto() -> dict[str, dict[str, int]]` — utilidad para `GET /health`.

La estructura interna es un `dict[str_proyecto, dict[str_id, RegistroAgente]]`. Acceso protegido por `asyncio.Lock` global (un único lock basta porque las operaciones son cortas).

Tarea de fondo:
- `arrancar_purgador(intervalo_segundos)` — `asyncio.create_task` que cada 30 s llama a `purgar_caducados()`.
- `parar_purgador()` — cancelable en `shutdown` de FastAPI.

Constantes simbólicas (a nivel de módulo, en `MAYUSCULAS_CON_GUION_BAJO`):

```python
TTL_SEGUNDOS_DEFECTO = 90
INTERVALO_PURGA_SEGUNDOS = 30
```

`ROLES_VALIDOS` desaparece como constante global: el catálogo válido es el del proyecto, y vive en el resultado de `cargar_proyectos()`.

### 2.4. `app.py` — Endpoints FastAPI

Implementa el contrato multi-proyecto descrito en §5 del documento de discusión:

| Método | Ruta | Estado |
|--------|------|--------|
| `GET` | `/health` | global |
| `GET` | `/proyectos` | listado de proyectos hospedados |
| `POST` | `/proyectos/{proyecto}/agentes` | alta |
| `GET` | `/proyectos/{proyecto}/agentes/{rol}` | descubrimiento por categoría |
| `GET` | `/proyectos/{proyecto}/agentes/id/{id}` | consulta por id |
| `POST` | `/proyectos/{proyecto}/agentes/id/{id}/heartbeat` | heartbeat |
| `DELETE` | `/proyectos/{proyecto}/agentes/id/{id}` | baja |
| `GET` | `/proyectos/{proyecto}/agentes` | catálogo completo del proyecto (admin) |
| `POST` | `/admin/proyectos/{proyecto}/reset` | reset por proyecto (admin) |

Validaciones comunes a todos los endpoints con `{proyecto}`:
- Si `{proyecto}` no aparece en la configuración cargada → `404 Not Found` con `{"detail": "proyecto no hospedado"}` y la lista de proyectos disponibles.
- Si el endpoint recibe `{rol}` y `{rol}` no pertenece al catálogo del proyecto → `400 Bad Request` con el catálogo válido.

**Autorización de heartbeat y baja (§6 discusión).** Los endpoints `POST .../heartbeat` y `DELETE .../id/{id}` declaran una dependencia FastAPI `Depends(autorizar_mutacion)` que extrae el token de la cabecera `Authorization: Bearer <token>` y delega en `almacen.verificar_token(id_proyecto, id_agente, token)`. Comportamiento:
- Cabecera ausente o mal formada → `403 Forbidden` con `{"detail": "Authorization Bearer requerido"}`.
- Id inexistente → `404 Not Found` (la dependencia llama a `almacen.consultar_por_id` antes de comparar el token; si el id no existe, devuelve 404 sin filtrar si el token sería correcto).
- Token incorrecto sobre id existente → `403 Forbidden` con `{"detail": "token inválido"}`.
- Token correcto → la dependencia inyecta el `RegistroAgente` en el endpoint para que opere sin volver a consultar.

**Configuración del logging** desde el arranque: formato JSON estructurado con `timestamp`, `level`, `evento`, `id_proyecto`, `id_agente`, `grupo`, `rol`. Los eventos a registrar son `alta`, `baja`, `heartbeat`, `purga_ttl`, `reset_admin`, `error_validacion`, `error_autorizacion`, `arranque_servicio`, `proyectos_cargados`. **El campo `token` y su hash NUNCA se loguean**; un intento fallido se registra como `error_autorizacion` con `id_proyecto`, `id_agente` y la causa (`cabecera_ausente`, `token_invalido`).

**Hooks del ciclo de vida:**
- `startup`: invoca `cargar_proyectos(RUTA_PROYECTOS)` (la ruta llega por variable de entorno `REGISTRO_RUTA_PROYECTOS`, con defecto `/etc/registro/proyectos.yaml`); si falla, `app.py` no atrapa la excepción y el proceso muere (fail-fast). Si todo va bien, instancia el almacén con la lista de proyectos cargada, arranca el purgador y emite un log `proyectos_cargados` con los identificadores hospedados.
- `shutdown`: cancela el purgador, vacía el almacén (no hay persistencia en esta fase).

### 2.5. `requirements.txt`

```
fastapi>=0.115
uvicorn[standard]>=0.34
pydantic>=2.7
pyyaml>=6.0
```

Sin `aiosqlite` ni `prometheus-client` en la fase de verificación (decisión §0). `pyyaml` se añade para leer `proyectos.yaml`.

---

## 3. Verificación local del servicio (sin Docker)

Antes de empaquetar nada en Docker, el servicio debe estar verde en una ventana de terminal del PC del profesor. Esto desacopla los problemas de **lógica** de los problemas de **empaquetado**.

### 3.1. Arranque directo con uvicorn

```bash
cd registro
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
# Apuntar al proyectos.yaml de la propia carpeta para no depender de /etc/registro.
REGISTRO_RUTA_PROYECTOS=$(pwd)/proyectos.yaml \
    uvicorn app:app --host 0.0.0.0 --port 8020 --reload
```

Comprobaciones manuales:
- `http://localhost:8020/docs` muestra la documentación Swagger autogenerada.
- `curl http://localhost:8020/health` devuelve `200 OK` y enumera `villa-olivar` en `proyectos_hospedados`.
- `curl http://localhost:8020/proyectos` devuelve el catálogo de Villa Olivar con sus cinco categorías.

### 3.2. Suite `pytest`

`registro/tests/test_app.py` debe cubrir, como mínimo (todos los tests usan un fichero `proyectos.yaml` de prueba con uno o dos proyectos ficticios):
- Alta correcta de un agente en `villa-olivar` y verificación de los campos devueltos.
- Alta sin campo `token` → `422 Unprocessable Entity` (validación Pydantic).
- Alta con `token` demasiado corto → `422 Unprocessable Entity`.
- Alta sobre proyecto no hospedado → `404 Not Found`.
- Alta con `rol` fuera del catálogo del proyecto → `400 Bad Request` con la lista válida en el cuerpo.
- Alta con `id` duplicado **dentro del mismo proyecto** → `409 Conflict` (incluso si se envía un token diferente: el id es el "pestillo").
- Alta del mismo `id` en dos proyectos distintos → ambas devuelven `201` (la unicidad es por proyecto).
- `GET /proyectos/villa-olivar/agentes/bomberos` con dos agentes registrados → lista de longitud 2; ningún campo de la respuesta contiene `token` ni `token_hash`.
- `GET /proyectos/villa-olivar/agentes/policia` sin nadie registrado → lista vacía (no `404`).
- `GET /proyectos/desconocido/agentes/bomberos` → `404 Not Found`.
- Heartbeat **sin cabecera Authorization** sobre id existente → `403 Forbidden`.
- Heartbeat con Authorization de un token incorrecto sobre id existente → `403 Forbidden`.
- Heartbeat con Authorization correcto sobre id existente → `204 No Content` y `ultimo_heartbeat` actualizado.
- Heartbeat con Authorization correcto sobre `id` desconocido → `404 Not Found` (no `403`, para no filtrar existencia).
- Baja sin Authorization → `403 Forbidden`; con token incorrecto → `403`; con token correcto → `204` y la entrada desaparece.
- **Aislamiento entre agentes:** dos agentes con tokens distintos en el mismo proyecto; el token del agente A **no** sirve para hacer baja del agente B (`403`).
- `POST /admin/proyectos/villa-olivar/reset` vacía sólo `villa-olivar` y deja intactos los demás proyectos.
- `GET /proyectos` lista todos los proyectos cargados con su descripción y categorías.

`registro/tests/test_almacen.py` cubre:
- TTL: una entrada con heartbeat antiguo se purga al ejecutar `purgar_caducados()`.
- TTL: una entrada con heartbeat reciente **no** se purga.
- TTL: la purga afecta sólo a las entradas caducadas, sin tocar otros proyectos.
- `verificar_token` devuelve `True` con el token original y `False` con cualquier otro.
- `verificar_token` usa `hmac.compare_digest` (verificable inspeccionando el código; el test puede al menos comprobar que la comparación es estable en tiempo midiendo varios casos).
- Concurrencia básica: 50 altas concurrentes en el mismo proyecto con `asyncio.gather` no producen ids colisionantes ni excepciones.

`registro/tests/test_proyectos.py` cubre la carga del fichero:
- Fichero válido con un proyecto → carga correcta.
- Fichero válido con dos proyectos → ambos disponibles.
- Fichero inexistente → `ConfiguracionProyectosInvalida`.
- Fichero con `proyectos:` vacío o ausente → `ConfiguracionProyectosInvalida`.
- Identificador de proyecto que no cumple el patrón → error.
- `categoria_obligatoria` que no está en `categorias` → error.

Criterio de paso de fase: `pytest -v` con todo en verde.

---

## 4. Construcción de la imagen Docker combinada XMPP + Registro

Con el servicio funcionando aislado (§3), procedemos al empaquetado.

### 4.1. `registro/Dockerfile`

Estrategia: **extender `prosody/prosody:latest`** (la imagen ya usada en `docker-compose.yml`) añadiendo Python + dependencias del registro + el código del servicio + `s6-overlay` como supervisor de procesos. **El fichero `proyectos.yaml` NO se hornea en la imagen**: se monta como volumen en `/etc/registro/proyectos.yaml` desde el `docker-compose` (§5.3 y §8). Así, añadir un proyecto nuevo es editar el YAML del host y reiniciar el contenedor — nunca rebuild.

Capas a definir:
1. `FROM prosody/prosody:latest`.
2. **Asegurar Python 3.12+** (decisión §9 del documento de discusión: coherencia con la versión validada por SPADE en la primera parte de la asignatura). Estrategia recomendada:
   - Si la imagen base de Prosody (Debian Trixie a fecha de 2026) trae Python 3.12 nativo: `RUN apt-get update && apt-get install -y python3 python3-pip python3-venv && rm -rf /var/lib/apt/lists/*` y verificar con `RUN python3 --version` que es ≥ 3.12.
   - Si la base sólo ofrece 3.11 o anterior: usar el repositorio oficial `deb.python.org` de Debian Trixie / instalar `python3.12` desde `apt`, o cambiar la imagen base por una variante de Prosody más reciente. **Esto es una verificación obligatoria al construir la imagen** (`RUN python3 --version | grep -E '3\\.(1[2-9]|[2-9][0-9])'` falla el build si no se cumple).
3. **Instalar `s6-overlay` v3** (decisión §15·3 de la discusión, cerrada). Descargar los tarballs `s6-overlay-noarch.tar.xz` y `s6-overlay-x86_64.tar.xz` (ARG `S6_OVERLAY_VERSION` declarable en el `Dockerfile`) desde la *release* oficial de `just-containers/s6-overlay` y extraerlos sobre `/`. `xz-utils` debe estar disponible (forma parte del paquete base habitualmente). Variable de entorno recomendada: `ENV S6_BEHAVIOUR_IF_STAGE2_FAILS=2` para que un fallo de la oneshot de verificación de `proyectos.yaml` termine el contenedor (fail-fast, decisión coherente con §3.2 del documento de discusión).
4. Crear venv en `/opt/registro/.venv` (aislar Python del sistema base).
5. Copiar `requirements.txt` e instalar dentro del venv.
6. Copiar el código del registro a `/opt/registro/` (todos los `.py`, **excluyendo** `proyectos.yaml`).
7. `RUN mkdir -p /etc/registro` para crear el punto de montaje (si el host no monta nada, la oneshot de verificación cae al arrancar — es lo que queremos).
8. Copiar las definiciones de servicio de `s6-overlay` desde `registro/s6/` a `/etc/s6-overlay/s6-rc.d/` (estructura detallada en §4.2).
9. `ENV REGISTRO_RUTA_PROYECTOS=/etc/registro/proyectos.yaml`.
10. Exponer puertos 5222, 5269 y 8020.
11. `ENTRYPOINT ["/init"]` (binario de `s6-overlay`).

`.dockerignore` en la carpeta `registro/` excluye `proyectos.yaml`, `.venv/`, `tests/` y `__pycache__/` para que el `COPY` del paso 6 no acabe metiendo el YAML por accidente.

> **Nota.** El antiguo `entrypoint.sh` con wrapper `bash` y `wait -n` queda **descartado**. La generación del certificado self-signed para STARTTLS, que antes vivía en ese entrypoint, pasa a ser una *oneshot* dentro de `s6-overlay` (ver §4.2).

### 4.2. Definiciones de servicio para `s6-overlay`

Sustituye al antiguo `entrypoint.sh`. La estructura de ficheros bajo `registro/s6/` (que se copia a `/etc/s6-overlay/s6-rc.d/` durante el build) es:

```
registro/s6/
├── verificar-proyectos-yaml/   # oneshot — falla si /etc/registro/proyectos.yaml no existe
│   ├── type                    # contenido: "oneshot"
│   ├── up                      # script que sale ≠ 0 si falla la verificación
│   └── dependencies.d/
│       └── base
├── generar-cert-prosody/       # oneshot — genera el self-signed para STARTTLS
│   ├── type                    # contenido: "oneshot"
│   ├── up
│   └── dependencies.d/
│       └── base
├── prosody/                    # longrun
│   ├── type                    # contenido: "longrun"
│   ├── run                     # exec del binario de Prosody en primer plano
│   └── dependencies.d/
│       └── generar-cert-prosody
├── registro/                   # longrun
│   ├── type                    # contenido: "longrun"
│   ├── run                     # exec de uvicorn en primer plano
│   └── dependencies.d/
│       └── verificar-proyectos-yaml
└── user/contents.d/            # ficheros vacíos que activan los servicios en el bundle por defecto
    ├── verificar-proyectos-yaml
    ├── generar-cert-prosody
    ├── prosody
    └── registro
```

**Contenidos clave:**

`verificar-proyectos-yaml/up` (oneshot, falla cierra el contenedor por `S6_BEHAVIOUR_IF_STAGE2_FAILS=2`):
```sh
#!/command/with-contenv sh
RUTA_PROYECTOS="${REGISTRO_RUTA_PROYECTOS:-/etc/registro/proyectos.yaml}"
if [ ! -f "$RUTA_PROYECTOS" ]; then
    echo "[verificar-proyectos-yaml] ERROR: $RUTA_PROYECTOS no existe."
    echo "[verificar-proyectos-yaml] Monte un proyectos.yaml válido en /etc/registro/ desde el docker-compose."
    exit 1
fi
echo "[verificar-proyectos-yaml] OK: $RUTA_PROYECTOS presente."
exit 0
```

`generar-cert-prosody/up` (oneshot, idempotente):
```sh
#!/command/with-contenv sh
if [ ! -f /etc/prosody/certs/localhost.crt ]; then
    mkdir -p /etc/prosody/certs
    openssl req -x509 -newkey rsa:2048 -nodes -days 3650 \
        -subj "/CN=localhost" \
        -keyout /etc/prosody/certs/localhost.key \
        -out /etc/prosody/certs/localhost.crt
fi
chown -R prosody:prosody /etc/prosody/certs
chmod 644 /etc/prosody/certs/localhost.crt
chmod 640 /etc/prosody/certs/localhost.key
exit 0
```

`prosody/run`:
```sh
#!/command/execlineb -P
/entrypoint.sh prosody
```

`registro/run`:
```sh
#!/command/with-contenv sh
exec /opt/registro/.venv/bin/uvicorn \
    --app-dir /opt/registro \
    app:app \
    --host 0.0.0.0 \
    --port 8020 \
    --log-config /opt/registro/log_config.json
```

**Por qué esta estructura.**
- `s6-overlay` arranca primero las *oneshots* (`verificar-proyectos-yaml`, `generar-cert-prosody`) y, sólo cuando han terminado con éxito, levanta los *longruns* (`prosody`, `registro`). Si la verificación falla, `S6_BEHAVIOUR_IF_STAGE2_FAILS=2` aborta el contenedor: equivalente al fail-fast del antiguo `entrypoint.sh`.
- Las dependencias se declaran en `dependencies.d/` con ficheros vacíos cuyo nombre es el servicio del que se depende. Esto es contrato de `s6-overlay` v3.
- Cada longrun se reinicia individualmente si cae (comportamiento por defecto de `s6-overlay`); el contenedor sólo termina si la caída es repetida o si se le envía `SIGTERM`. Esto es mejor que el `wait -n` antiguo, que tiraba todo el contenedor ante cualquier caída transitoria.

### 4.3. Construcción y prueba en local

```bash
cd VillaOlivar
docker build -t ssmmaa/xmpp-registro:0.1 -f registro/Dockerfile registro/
docker run --rm -p 5222:5222 -p 8020:8020 \
    -v $(pwd)/xmpp/prosody.cfg.lua:/etc/prosody/prosody.cfg.lua:ro \
    -v $(pwd)/registro/proyectos.yaml:/etc/registro/proyectos.yaml:ro \
    ssmmaa/xmpp-registro:0.1
```

Verificaciones (en otra terminal):
- `nc -zv localhost 5222` — XMPP arriba.
- `curl http://localhost:8020/health` — registro arriba; el JSON debe enumerar `villa-olivar` en `proyectos_hospedados`.
- `curl http://localhost:8020/proyectos` — devuelve el catálogo cargado desde `proyectos.yaml`.
- Arranque sin montar `proyectos.yaml` (`docker run` sin la segunda `-v`) — el contenedor debe terminar inmediatamente con el mensaje `[verificar-proyectos-yaml] ERROR: ... no existe.` y código de salida ≠ 0 (verifica que `S6_BEHAVIOUR_IF_STAGE2_FAILS=2` está activo y la oneshot abortó el contenedor).
- Matar el proceso uvicorn dentro del contenedor (`docker exec ... pkill -f uvicorn`) debe provocar que `s6-overlay` lo **reinicie automáticamente** (visible en logs) sin tirar Prosody ni cerrar el contenedor; comportamiento opuesto al antiguo wrapper `wait -n`.
- Matar el proceso prosody (`docker exec ... pkill -f prosody`) debe provocar también el reinicio individual del servicio sin afectar al uvicorn.
- Reinicio repetido del mismo proceso en bucle (forzar caída 5 veces seguidas) — `s6-overlay` aplica *backoff* y, si pasa cierto umbral, deja el servicio en *down*; el contenedor sigue vivo y `GET /health` puede usarse para diagnosticar.

Criterio de paso de fase: las seis verificaciones anteriores son satisfactorias.

---

## 5. Despliegue en `sinbad2.ujaen.es`

Esta sección asume:
- Acceso SSH al servidor con permisos para gestionar Docker.
- Ya existe un `docker-compose.yml` en el servidor que arranca Prosody (similar al del proyecto).

### 5.1. Apertura del puerto 8020

Coordinar con el administrador del sistema:
- Apertura de TCP 8020 en el firewall del servidor.
- Confirmar que ningún otro servicio reclama el puerto: `ss -tlnp | grep 8020` debe estar vacío antes del despliegue.

### 5.2. Distribución de la imagen

Dos opciones según infraestructura disponible:
- **Opción 1 — Build remoto.** `git pull` del proyecto en el servidor y `docker build` allí. Más simple si no existe registro Docker privado de la asignatura.
- **Opción 2 — Push a registro privado.** `docker push` desde el PC del profesor a un registro accesible y `docker pull` desde el servidor. Requiere registro configurado (no asumido en esta fase).

Recomendación para la verificación: **opción 1**.

### 5.3. Actualización del `docker-compose.yml` del servidor

El servicio Prosody existente se sustituye por la imagen combinada. **Hay que montar `proyectos.yaml` desde el host** para que el servicio sepa qué proyectos hospeda:

```yaml
services:
  prosody:
    image: ssmmaa/xmpp-registro:0.1
    container_name: prosody-sinbad2
    ports:
      - "8022:5222"     # XMPP c2s expuesto en el 8022 público
      - "5269:5269"
      - "8020:8020"     # Registro REST
    volumes:
      - ./xmpp/prosody.cfg.lua:/etc/prosody/prosody.cfg.lua:ro
      - ./registro/proyectos.yaml:/etc/registro/proyectos.yaml:ro
      - prosody_data:/var/lib/prosody
    restart: unless-stopped

volumes:
  prosody_data:
    name: ssmmaa-prosody-data
```

El fichero `./registro/proyectos.yaml` del host es el que el operador edita cuando quiere añadir un nuevo proyecto al servidor (por ejemplo, `tic-tac-toe`). Tras la edición, basta con `docker compose restart prosody`: la imagen no cambia, sólo se recarga la configuración al arrancar.

> ⚠️ **Cuidado con el volumen `prosody_data`.** Si el servidor ya tenía un volumen con ese nombre y datos previos del Prosody, **no** lo borres durante el despliegue: contiene cuentas registradas in-band. Para regenerar certificado, sí hace falta `docker compose down -v`, asumiendo que las cuentas se vuelven a crear al arrancar los agentes.

### 5.4. Arranque y comprobación inicial

```bash
ssh sinbad2.ujaen.es
cd /ruta/al/compose
docker compose pull           # opcional, si la imagen viene del registro
docker compose up -d
docker compose logs -f --tail=50 prosody
```

En los logs deben aparecer cuatro hitos, en orden:
1. `[verificar-proyectos-yaml] OK:` confirmación de que la oneshot encontró el `proyectos.yaml` montado.
2. La línea de Prosody `Started on listener: tcp ports 5222 5269`.
3. `INFO:     Uvicorn running on http://0.0.0.0:8020` del proceso del registro.
4. Una línea de log JSON con `evento: proyectos_cargados` y la lista de proyectos hospedados (`["villa-olivar"]` en esta primera versión).

Si la oneshot de verificación falla, el contenedor sale con código ≠ 0 (`S6_BEHAVIOUR_IF_STAGE2_FAILS=2`) y los longruns nunca arrancan. Si en cambio uno de los longruns cae después, `s6-overlay` lo reinicia y se ven líneas como `s6-rc: info: starting registro service` en los logs. Diagnóstico: `docker compose logs prosody | tail -200`. La causa más probable de un arranque fallido es que el `proyectos.yaml` montado tenga un fallo de sintaxis o no esté donde se espera.

---

## 6. Verificación funcional end-to-end

Comprobaciones desde una máquina del aula (no desde el propio `sinbad2.ujaen.es`).

### 6.1. Salud y catálogo vacío

```bash
curl http://sinbad2.ujaen.es:8020/health
# → {"status": "ok",
#    "proyectos_hospedados": ["villa-olivar"],
#    "agentes_por_proyecto": {"villa-olivar": {"centralita": 0, ...}}}

curl http://sinbad2.ujaen.es:8020/proyectos
# → {"proyectos": [{"id": "villa-olivar",
#                   "descripcion": "...",
#                   "categorias": ["centralita", "bomberos", ...]}]}

curl http://sinbad2.ujaen.es:8020/proyectos/villa-olivar/agentes
# → {"centralita": [], "bomberos": [], "sanitario": [], "policia": [], "municipal": []}
```

Y como verificación negativa del namespace:

```bash
curl -i http://sinbad2.ujaen.es:8020/proyectos/desconocido/agentes
# → HTTP/1.1 404 Not Found  ("proyecto no hospedado")
```

### 6.2. Flujo Alta → Heartbeat → Descubrimiento → Baja

```bash
# Generamos un token de prueba (lo que el agente real haría con secrets.token_urlsafe)
TOKEN=$(python -c 'import secrets; print(secrets.token_urlsafe(32))')

# Alta de un agente simulado (grupo g0, rol bomberos) en villa-olivar
curl -X POST http://sinbad2.ujaen.es:8020/proyectos/villa-olivar/agentes \
    -H "Content-Type: application/json" \
    -d "{\"grupo\": \"g0\", \"rol\": \"bomberos\",
         \"url_a2a\": \"http://192.168.1.99:8111\",
         \"url_agent_card\": \"http://192.168.1.99:8111/.well-known/agent.json\",
         \"token\": \"$TOKEN\"}"
# → 201 Created con el registro (incluye "id": "g0.bomberos"; sin token ni token_hash)

# Descubrimiento por categoría (operación abierta, no necesita token)
curl http://sinbad2.ujaen.es:8020/proyectos/villa-olivar/agentes/bomberos
# → [{"id": "g0.bomberos", ...}]

# Heartbeat — exige cabecera Authorization Bearer con el token del alta
curl -X POST http://sinbad2.ujaen.es:8020/proyectos/villa-olivar/agentes/id/g0.bomberos/heartbeat \
    -H "Authorization: Bearer $TOKEN"
# → 204 No Content

# Baja — también con cabecera
curl -X DELETE http://sinbad2.ujaen.es:8020/proyectos/villa-olivar/agentes/id/g0.bomberos \
    -H "Authorization: Bearer $TOKEN"
# → 204 No Content

# Confirmar que ya no aparece
curl http://sinbad2.ujaen.es:8020/proyectos/villa-olivar/agentes/bomberos
# → []
```

Verificaciones negativas — catálogo y autorización:

```bash
# Categoría fuera del catálogo del proyecto
curl -i -X POST http://sinbad2.ujaen.es:8020/proyectos/villa-olivar/agentes \
    -H "Content-Type: application/json" \
    -d "{\"grupo\": \"g0\", \"rol\": \"categoria_inventada\",
         \"url_a2a\": \"http://192.168.1.99:8111\",
         \"url_agent_card\": \"http://192.168.1.99:8111/.well-known/agent.json\",
         \"token\": \"$TOKEN\"}"
# → HTTP/1.1 400 Bad Request  con la lista de categorías válidas en el cuerpo

# Heartbeat sin Authorization sobre un id existente
curl -i -X POST http://sinbad2.ujaen.es:8020/proyectos/villa-olivar/agentes/id/g0.bomberos/heartbeat
# → HTTP/1.1 403 Forbidden  ("Authorization Bearer requerido")

# Heartbeat con un token que no es el del alta (otro alumno intentando alterar el agente ajeno)
curl -i -X POST http://sinbad2.ujaen.es:8020/proyectos/villa-olivar/agentes/id/g0.bomberos/heartbeat \
    -H "Authorization: Bearer token-incorrecto"
# → HTTP/1.1 403 Forbidden  ("token inválido")

# Baja del id ajeno con token incorrecto
curl -i -X DELETE http://sinbad2.ujaen.es:8020/proyectos/villa-olivar/agentes/id/g0.bomberos \
    -H "Authorization: Bearer token-incorrecto"
# → HTTP/1.1 403 Forbidden
```

### 6.3. TTL automático

Repetir la alta de §6.2 pero **sin enviar heartbeats**. Esperar 100 s (TTL = 90 s + margen del purgador) y comprobar que la entrada ha desaparecido:

```bash
curl http://sinbad2.ujaen.es:8020/proyectos/villa-olivar/agentes/bomberos
# → []
```

Y los logs del contenedor deben mostrar un evento `purga_ttl` con `id_proyecto: villa-olivar` e `id_agente: g0.bomberos`.

### 6.4. Reset administrativo

```bash
# Tras varias altas. El reset es operación administrativa global; su autorización
# es independiente del autotoken por agente (cuestión abierta §15·1 del documento
# de discusión). En esta fase de verificación no exige cabecera todavía.
curl -X POST http://sinbad2.ujaen.es:8020/admin/proyectos/villa-olivar/reset
# → 204 No Content
curl http://sinbad2.ujaen.es:8020/proyectos/villa-olivar/agentes
# → catálogo vacío (sólo el de villa-olivar; otros proyectos siguen intactos)
```

### 6.5. Prueba con un agente real del proyecto

Cambiar `perfil_activo: "servidor"` en `config.yaml` (ya es el valor por defecto) y comprobar que `proyecto: "villa-olivar"` está presente en la sección `registro`. Arrancar la Centralita pública del Nivel 3 contra `sinbad2.ujaen.es:8020` y `sinbad2.ujaen.es:8022` y comprobar:
- En el primer arranque se crea `.runtime/tokens/centralita.token` (fichero de 32+ caracteres URL-safe).
- Aparece registrada en `GET /proyectos/villa-olivar/agentes/centralita`.
- Mantiene heartbeats periódicos visibles en los logs (con `id_proyecto: villa-olivar`); todos los heartbeats son `204 No Content`.
- Al pararla con Ctrl+C, desaparece del catálogo (baja explícita autenticada con el token del fichero).
- En un segundo arranque (sin borrar `.runtime/tokens/`), el agente reutiliza el mismo token y vuelve a controlar su entrada con normalidad.
- Si se borra `.runtime/tokens/centralita.token` antes del segundo arranque, el agente genera un token nuevo y, si el TTL aún no ha purgado la entrada anterior, recibe `409 Conflict` en el alta — el alumno debe esperar al TTL o el profesor debe hacer reset administrativo.

---

## 7. Criterios de aceptación de la fase de verificación

La fase termina **sólo si** se cumplen todos:

- [ ] `pytest -v` en `registro/tests/` está en verde, incluida la cobertura multi-proyecto (mismo `id` en proyectos distintos, proyecto desconocido, categoría fuera del catálogo) y la cobertura de autorización (alta sin token, heartbeat sin Authorization, heartbeat con token ajeno, aislamiento entre dos agentes).
- [ ] La imagen `ssmmaa/xmpp-registro:0.1` se construye sin errores.
- [ ] El contenedor cae limpiamente cuando `proyectos.yaml` falta o está mal formado: la oneshot `verificar-proyectos-yaml` deja un mensaje `[verificar-proyectos-yaml] ERROR` en los logs y `s6-overlay` aborta el contenedor (verifica `S6_BEHAVIOUR_IF_STAGE2_FAILS=2`).
- [ ] La caída individual de un longrun (matar `uvicorn` o `prosody` con `pkill`) provoca **reinicio individual del servicio**, no caída del contenedor entero — comportamiento esperado de `s6-overlay`.
- [ ] `docker compose up -d` en `sinbad2.ujaen.es` arranca el contenedor combinado y mantiene XMPP y registro disponibles durante al menos 30 minutos sin caídas.
- [ ] El log JSON del contenedor incluye un evento `proyectos_cargados` al arrancar con `["villa-olivar"]`.
- [ ] Las verificaciones §6.1 a §6.5 pasan desde una máquina del aula, incluidas las verificaciones negativas de autorización (`403` con token ausente o incorrecto).
- [ ] Un agente real del proyecto (Centralita) se da de alta, mantiene heartbeats y se da de baja correctamente contra `sinbad2.ujaen.es:8020` con namespace `/proyectos/villa-olivar/...` y usando su token persistido en `.runtime/tokens/`.
- [ ] El reinicio del agente con `.runtime/tokens/` intacto retoma el control de su entrada; el reinicio con tokens borrados muestra el comportamiento esperado (409 hasta TTL).
- [ ] Los logs del contenedor son legibles (formato JSON estructurado, con `id_proyecto`) y permiten reconstruir el ciclo de vida de un agente; **ningún log contiene tokens en claro ni hashes**.

Mientras alguno falle, **no** pasamos a §8.

---

## 8. Replicación en el `docker-compose` local del proyecto

> Esta sección **no se ejecuta hasta que §7 esté completa.** El objetivo es portar la solución verificada al `docker-compose.yml` que se entrega a los grupos para pruebas locales sin acceso a `sinbad2.ujaen.es`.

Pasos:

1. **Reutilizar la misma imagen Docker.** No se construye una variante: el `docker-compose` local apunta a `ssmmaa/xmpp-registro:0.1`, idéntica a la del servidor (R7 de §1 del documento de discusión).
2. **Sustituir el servicio `prosody`** del `docker-compose.yml` actual del proyecto (heredado del Nivel 2) por el servicio combinado, con los mismos puertos que en §5.3 pero mapeando 5222 a 5222 (no a 8022) porque en local el alumno usa `localhost:5222` para XMPP.
3. **Montar `proyectos.yaml`** con el mismo binding que en el servidor: `./registro/proyectos.yaml:/etc/registro/proyectos.yaml:ro`. El alumno hereda el fichero versionado en el repositorio del proyecto y, si quiere experimentar con un proyecto adicional en local, lo edita y reinicia el contenedor.
4. **Mantener `ollama` sin cambios** como segundo servicio del compose.
5. **Revisar el `config.yaml`** del proyecto: ya tiene el perfil `local` apuntando a `http://localhost:8020` y el campo `proyecto: "villa-olivar"` (sección 5 actualizada). No requiere cambios adicionales.
6. **Documentar el arranque** en el `README.md`: `docker compose up -d` levanta XMPP + Registro + Ollama. La verificación rápida es `curl http://localhost:8020/health` (debe enumerar `villa-olivar` en `proyectos_hospedados`).
7. **Suite mínima de humo** en local que ejecuta los pasos §6.1 a §6.4 contra `localhost:8020` con namespace `/proyectos/villa-olivar/`. Sirve para que los grupos comprueben en 30 segundos que su entorno está bien antes de empezar a integrar.
8. **Cliente del registro en el lado agente.** `descubrimiento/cliente_registro.py` (módulo del proyecto, no del registro) gestiona:
   - **Generación de token** la primera vez con `secrets.token_urlsafe(32)`.
   - **Persistencia** en `.runtime/tokens/{nombre_agente}.token` con permisos `0600` (sólo el usuario lee y escribe).
   - **Reutilización** en arranques posteriores del mismo agente.
   - **Envío** del token en el body de `POST /agentes` (alta) y en la cabecera `Authorization: Bearer <token>` en heartbeat y baja.
   - **Construcción de URLs** con `f"{base_url}/proyectos/{proyecto}/..."` leyendo `base_url` y `proyecto` de `agente.config_registro` (inyectado por `main.py`).
9. **`.gitignore` del proyecto** debe incluir `.runtime/` para que los tokens nunca lleguen al repositorio.

Cambios fuera de alcance de esta fase (se abren después): métricas Prometheus, persistencia SQLite, supervisor `s6-overlay`, autorización del endpoint administrativo `POST /admin/proyectos/{proyecto}/reset`.

---

## 9. Cuestiones que vuelven a abrirse tras la verificación

Una vez §7 esté completa, se reabren con criterio:

1. **Autorización (§6 discusión):** ¿activamos token por grupo antes del examen?
2. **Métricas (§11 discusión):** ¿añadimos `/metrics` Prometheus para vigilar el día del examen, o nos quedamos con `/admin/log-recientes`?
3. **Supervisor de procesos (§15·6 discusión):** si el wrapper `bash` da problemas en operación real (caídas no detectadas, condiciones de carrera al cerrar), migrar a `s6-overlay`.
4. **Persistencia (§10 discusión):** sólo si la operación real revela que perder el catálogo entre reinicios es un problema.

---

*Plan de implementación — Servicio REST de registro · Villa Olivar Nivel 3*
