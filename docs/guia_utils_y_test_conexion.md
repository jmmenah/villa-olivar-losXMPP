# Guía: Módulo de utilidades (`utils.py`) y test de conexión XMPP

**Asignatura:** Sistemas Multiagente — Grado en Ingeniería Informática
**Universidad de Jaén — Departamento de Informática**

---

## 1. Motivación

En SPADE 4.x los parámetros de conexión de un agente se reparten entre **dos
puntos distintos** de la API:

| Parámetro | ¿Dónde se pasa? | Descripción |
|-----------|-----------------|-------------|
| `port` | Constructor del agente | Puerto TCP del servidor XMPP |
| `verify_security` | Constructor del agente | Si se verifica el certificado TLS |
| `auto_register` | Método `start()` | Si el agente se auto-registra en el servidor |

Si se pasa `auto_register` al constructor (error muy frecuente), Python lanza
un `TypeError` porque el constructor no reconoce ese parámetro. Para evitar que
los alumnos tengan que recordar esta separación, el módulo `utils.py`
proporciona **funciones factoría** que encapsulan la creación y el arranque de
agentes de forma correcta.

Además, la función `cargar_configuracion()` estaba duplicada en `main.py` y en
`tests/test_conexion_xmpp.py`. Ahora existe una única versión centralizada en
`utils.py`.

---

## 2. Contenido de `utils.py`

El módulo exporta cuatro funciones:

### 2.1. `cargar_configuracion(ruta)`

```python
def cargar_configuracion(ruta: str = "config.yaml") -> dict[str, Any]:
```

Carga y devuelve el contenido completo del fichero YAML de configuración. Si el
fichero no existe o tiene errores de sintaxis, muestra un mensaje de error
descriptivo y termina la ejecución con `sys.exit(1)`.

**Parámetros:**
- `ruta` — Ruta al fichero YAML (por defecto `"config.yaml"`).

**Ejemplo de uso:**

```python
from utils import cargar_configuracion

config = cargar_configuracion()
perfil_activo = config["perfil_xmpp_activo"]
config_xmpp = config["perfiles_xmpp"][perfil_activo]
```

### 2.2. `construir_jid(usuario, config_xmpp)`

```python
def construir_jid(usuario: str, config_xmpp: dict[str, Any]) -> str:
```

Construye el JID completo (`usuario@servidor`) a partir del nombre de usuario y
la configuración del perfil XMPP activo. Se evita así que cada módulo tenga que
concatenar manualmente estas cadenas.

**Parámetros:**
- `usuario` — Nombre del agente sin dominio (por ejemplo, `"bomberos_fenix"`).
- `config_xmpp` — Diccionario con la configuración del perfil XMPP (debe
  contener la clave `"servidor"`).

**Ejemplo de uso:**

```python
from utils import construir_jid

jid = construir_jid("bomberos_fenix", config_xmpp)
# Resultado: "bomberos_fenix@localhost" o "bomberos_fenix@sinbad2.ujaen.es"
```

### 2.3. `crear_agente(clase_agente, usuario, contrasena, config_xmpp)`

```python
def crear_agente(
    clase_agente: type[Agent],
    usuario: str,
    contrasena: str,
    config_xmpp: dict[str, Any],
) -> Agent:
```

Función factoría que instancia un agente SPADE. Internamente:

1. Construye el JID llamando a `construir_jid()`.
2. Pasa al constructor **solo** los parámetros que acepta: `port` y
   `verify_security`.
3. **No** pasa `auto_register` al constructor (eso lo hace `arrancar_agente()`).

**Parámetros:**
- `clase_agente` — La clase del agente a instanciar (por ejemplo,
  `AgenteBomberos` o `Agent` para pruebas).
- `usuario` — Nombre de usuario sin dominio.
- `contrasena` — Contraseña del agente en el servidor XMPP.
- `config_xmpp` — Diccionario del perfil XMPP activo (con claves `"servidor"`,
  `"puerto"`, `"verificar_seguridad"`).

**Ejemplo de uso:**

```python
from utils import crear_agente
from agentes.agente_bomberos import AgenteBomberos

agente = crear_agente(AgenteBomberos, "bomberos_fenix", "pass123", config_xmpp)
```

### 2.4. `arrancar_agente(agente, config_xmpp)`

```python
async def arrancar_agente(
    agente: Agent,
    config_xmpp: dict[str, Any],
) -> None:
```

Arranca un agente ya creado pasando `auto_register` al método `start()`, que es
donde SPADE 4.x espera recibirlo. Esta función es `async` y debe invocarse con
`await`.

**Parámetros:**
- `agente` — Instancia del agente (creada previamente con `crear_agente()`).
- `config_xmpp` — Diccionario del perfil XMPP activo (con la clave
  `"registro_automatico"`).

**Ejemplo de uso:**

```python
from utils import crear_agente, arrancar_agente

agente = crear_agente(AgenteBomberos, "bomberos_fenix", "pass123", config_xmpp)
await arrancar_agente(agente, config_xmpp)
```

---

## 3. Correspondencia con `config.yaml`

Las funciones factoría leen las siguientes claves del diccionario `config_xmpp`
(un perfil concreto dentro de `perfiles_xmpp`):

| Clave en `config.yaml` | Función que la usa | Parámetro SPADE |
|-------------------------|--------------------|-----------------|
| `servidor` | `construir_jid()` | Parte del JID |
| `puerto` | `crear_agente()` | `port` (constructor) |
| `verificar_seguridad` | `crear_agente()` | `verify_security` (constructor) |
| `registro_automatico` | `arrancar_agente()` | `auto_register` (start) |

---

## 4. Flujo completo: creación y arranque de un agente

El siguiente diagrama muestra el flujo que siguen `main.py` y el test de
conexión para crear y arrancar un agente:

```
config.yaml
    │
    ▼
cargar_configuracion()
    │
    ├── perfil_xmpp_activo → selecciona el perfil ("local" o "servidor")
    │
    ▼
config_xmpp = config["perfiles_xmpp"][perfil_activo]
    │
    ▼
crear_agente(ClaseAgente, usuario, contraseña, config_xmpp)
    │
    ├── construir_jid(usuario, config_xmpp)  →  "usuario@servidor"
    ├── ClaseAgente(jid, contraseña, port=..., verify_security=...)
    │
    ▼
agente (instancia creada, sin conectar)
    │
    ▼
arrancar_agente(agente, config_xmpp)
    │
    └── agente.start(auto_register=...)
    │
    ▼
agente conectado y operativo
```

---

## 5. Test de conexión XMPP (`tests/test_conexion_xmpp.py`)

Este script permite verificar que el servidor XMPP es accesible y que un agente
SPADE puede registrarse y conectarse correctamente. Es útil como primera
comprobación antes de desarrollar los agentes del proyecto.

### 5.1. Uso desde la línea de comandos

```bash
# Probar solo el perfil local (localhost:5222)
python -m tests.test_conexion_xmpp local

# Probar solo el servidor de la asignatura (sinbad2.ujaen.es:8022)
python -m tests.test_conexion_xmpp servidor

# Probar ambos perfiles (por defecto)
python -m tests.test_conexion_xmpp ambos
```

### 5.2. Qué hace el test

Para cada perfil seleccionado, ejecuta dos pasos:

1. **Verificación de red** — Comprueba que el puerto TCP del servidor XMPP está
   abierto (`verificar_puerto()`). Si no lo está, informa de las posibles causas
   (servidor no arrancado, firewall, nombre de host no resuelto).

2. **Conexión SPADE** — Crea un agente temporal de prueba usando
   `crear_agente()` y lo arranca con `arrancar_agente()`. Tras una breve espera,
   comprueba si el agente está vivo (`is_alive()`). Finalmente, lo detiene de
   forma limpia.

### 5.3. Credenciales del agente de prueba

El test usa unas credenciales genéricas definidas como constantes:

```python
USUARIO_PRUEBA = "prueba_conexion"
CONTRASENA_PRUEBA = "prueba_conexion_pass"
```

Si el perfil tiene `registro_automatico: true` (que es el valor por defecto
en ambos perfiles de `config.yaml`), el agente se registrará automáticamente
en el servidor. Si el grupo prefiere usar credenciales propias, basta con
modificar estas constantes.

### 5.4. Interpretación de resultados

| Resultado | Significado |
|-----------|-------------|
| Paso 1 OK + Paso 2 OK | El servidor XMPP funciona y acepta agentes SPADE |
| Paso 1 OK + Paso 2 FALLO | El puerto está abierto pero el agente no consigue conectarse (posible problema de credenciales o configuración XMPP) |
| Paso 1 FALLO | El servidor no es alcanzable (no arrancado, firewall, DNS) |

### 5.5. Ejemplo de salida exitosa

```
[INFO] Configuración cargada desde config.yaml
============================================================
[INFO] Probando perfil: servidor (sinbad2.ujaen.es:8022)
============================================================
[INFO] [Paso 1] Verificando alcanzabilidad del puerto...
[INFO]   OK: Puerto 8022 abierto en sinbad2.ujaen.es
[INFO] [Paso 2] Conectando agente SPADE de prueba...
[INFO]   Intentando conectar agente: prueba_conexion@sinbad2.ujaen.es (puerto 8022)
[INFO]   ¡Conexión exitosa! El agente prueba_conexion@sinbad2.ujaen.es está vivo.
[INFO]   Agente prueba_conexion@sinbad2.ujaen.es detenido correctamente.
[INFO]   RESULTADO: Perfil 'servidor' → CORRECTO
============================================================
[INFO] RESUMEN DE PRUEBAS DE CONEXIÓN XMPP
============================================================
[INFO]   servidor     → CORRECTO
============================================================
[INFO] Todas las pruebas de conexión superadas.
```

---

## 6. Integración en el proyecto del alumno

Para integrar estos cambios en un proyecto ya iniciado:

1. **Copiar `utils.py`** a la raíz del proyecto (junto a `main.py`).

2. **Actualizar `main.py`** — Sustituir la creación manual de agentes por las
   funciones factoría:

   ```python
   # Antes (incorrecto en SPADE 4.x — produce TypeError):
   agente = ClaseAgente(jid, contrasena,
                        verify_security=False,
                        auto_register=True)     # ← ERROR
   await agente.start()

   # Después (correcto):
   from utils import crear_agente, arrancar_agente

   agente = crear_agente(ClaseAgente, usuario, contrasena, config_xmpp)
   await arrancar_agente(agente, config_xmpp)
   ```

3. **Actualizar los imports** — Eliminar las funciones `cargar_configuracion()`
   y `construir_jid()` locales e importarlas desde `utils`:

   ```python
   from utils import cargar_configuracion, crear_agente, arrancar_agente
   ```

4. **Ejecutar el test de conexión** para verificar que todo funciona:

   ```bash
   python -m tests.test_conexion_xmpp servidor
   ```

---

*Sistemas Multiagente — Grado en Ingeniería Informática — Universidad de Jaén — Curso 2025-2026*
