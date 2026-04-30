# Agente supervisor del profesor — Villa Olivar (Nivel 2)

**Paquete:** `agente_profesor/`
**Asignatura:** Sistemas Multiagente — Grado en Ingeniería Informática
**Universidad de Jaén — Departamento de Informática**
**Curso:** 2025-2026
**Rama de desarrollo:** `agente-profesor-emergencias`

---

## 1. Propósito

El agente `profesor_emergencias` es el **banco de pruebas** que el
profesor utiliza para corregir las entregas del Nivel 2. Inyecta
incidentes a la Centralita de cada grupo, recoge los informes de
resolución y expone una interfaz web (dashboard) que permite revisar
en tiempo real o a posteriori el comportamiento de cada grupo.

Este documento describe la **implementación actual** del agente, su
**funcionamiento** y las **pruebas** que se pueden realizar sobre él.
La parte conceptual (papel en el sistema, principios rectores,
protocolos FIPA-ACL, autómata) vive en
[`docs/agente_profesor/diseno_inicial.md`](../docs/agente_profesor/diseno_inicial.md).
El contrato observable que los grupos usan para escribir sus tests
está en
[`docs/agente_profesor/caracteristicas_para_tests_grupo.md`](../docs/agente_profesor/caracteristicas_para_tests_grupo.md).

---

## 2. Estado de la implementación

La implementación actual cubre la **primera etapa** del agente:
arrancar el supervisor, exponer el dashboard web y persistir el
estado en SQLite. Los comportamientos SPADE de inyección, recepción
y vigilancia se incorporarán en iteraciones posteriores.

| Pieza                                  | Estado     |
|----------------------------------------|------------|
| Configuración centralizada             | ✅ Implementada |
| Autómata de seguimiento (memoria)      | ✅ Implementado |
| Catálogo determinista de escenarios    | ✅ Implementado |
| Persistencia SQLite multi-ejecución    | ✅ Implementada |
| Sembrado automático con demo           | ✅ Implementado |
| Dashboard web (HTML + CSS + JS)        | ✅ Implementado |
| API JSON estable (`/supervisor/api/*`) | ✅ Implementada |
| Server-Sent Events para vivo           | ✅ Implementados |
| Selector de ejecuciones históricas     | ✅ Implementado |
| Exportación CSV                        | ✅ Implementada |
| Botón Finalizar con cierre limpio      | ✅ Implementado |
| Behaviour de inyección de incidentes   | ⏳ Pendiente |
| Behaviour de recepción de respuestas   | ⏳ Pendiente |
| Behaviour de vigilancia de timeouts    | ⏳ Pendiente |
| Sondeo periódico `ConsultaEstado`      | ⏳ Pendiente |

---

## 3. Estructura de ficheros

```
agente_profesor/
├── README.md                           Este documento
├── __init__.py
├── agente_supervisor.py                Clase SupervisorEmergencias(Agent)
├── seguimientos.py                     Dataclass Seguimiento + autómata
├── escenarios.py                       Catálogo determinista (UUID v5)
├── config_profesor.yaml                Configuración del supervisor
├── persistencia/
│   ├── __init__.py
│   ├── almacen_supervisor.py           AlmacenSupervisor (SQLite)
│   └── semilla_demo.py                 Sembrado de ejecución demo
└── web/
    ├── __init__.py
    ├── handlers.py                     Endpoints HTTP/SSE/CSV
    ├── templates/
    │   └── supervisor.html             Plantilla del dashboard
    └── static/
        ├── supervisor.css              Tema oscuro/claro WCAG AA
        └── supervisor.js               SSE + tabs + modal + selector

profesor_main.py                        Lanzador independiente (raíz)
data/supervisor.db                      BD SQLite (creada al arrancar)
```

---

## 4. Configuración

Toda la configuración del supervisor vive en
`agente_profesor/config_profesor.yaml`. Los datos de conexión XMPP se
reaprovechan del `config.yaml` raíz del proyecto.

```yaml
identidad:
  usuario: "profesor_emergencias"
  contrasena: "profesor_emergencias_pass"

web:
  puerto: 10100
  host: "0.0.0.0"
  abrir_navegador: true
  auth_usuario: ""        # HTTP Basic opcional
  auth_contrasena: ""

persistencia:
  ruta_db: "data/supervisor.db"
  descripcion_sesion: ""

timeouts:
  agree_segundos: 5       # request → agree
  informe_segundos: 90    # agree → inform
  consulta_estado_segundos: 2

inyeccion:
  intervalo_segundos: 30
  automatica: false       # se gobierna desde el dashboard

grupos: []                # lista vacía → modo consulta usa la demo

modo_arranque: "consulta"
```

Ningún campo de los anteriores está hardcodeado en el código:
cambiar el puerto, los timeouts o la BD no requiere tocar Python.

---

## 5. Modos de ejecución

### 5.1. Modo `consulta` (por defecto)

```bash
python profesor_main.py
# o explícitamente:
python profesor_main.py --modo consulta
```

- **No conecta a XMPP.** Arranca un servidor aiohttp ligero contra la
  BD SQLite del supervisor.
- Si la BD está vacía, se **siembra automáticamente** una ejecución
  demo con 6 seguimientos en estados terminales variados
  (`RESUELTO`, `TIMEOUT`, `FALLIDO`, `ACEPTADO`) repartidos en dos
  grupos ficticios (`g04-fenix`, `g11-olivar42`).
- El navegador se abre solo en `http://localhost:10100/supervisor`.
- El selector de cabecera "Ejecución" lista todas las ejecuciones
  almacenadas; el dashboard auto-selecciona la más reciente.

### 5.2. Modo `activo`

```bash
python profesor_main.py --modo activo
```

- Conecta al servidor XMPP indicado por `perfil_xmpp_activo` del
  `config.yaml` raíz (`local`, `servidor`, …).
- Crea una **nueva ejecución** en la BD; cada `request` enviado o
  `inform` recibido se persiste automáticamente.
- En esta primera etapa no hay aún behaviours de inyección, así que
  el dashboard se queda esperando datos en vivo. Sirve para validar
  que el JID y las credenciales son correctos antes de pasar a la
  siguiente etapa.

### 5.3. Argumentos de la línea de órdenes

| Argumento                  | Default                                | Descripción |
|----------------------------|----------------------------------------|-------------|
| `--modo`                   | `consulta`                             | `consulta` o `activo` |
| `--config`                 | `config.yaml`                          | Config XMPP del proyecto |
| `--config-profesor`        | `agente_profesor/config_profesor.yaml` | Config específica |
| `--puerto`                 | `10100`                                | Puerto del dashboard |
| `--no-abrir-navegador`     | `false`                                | No abrir el navegador |

---

## 6. Dashboard web

El dashboard se sirve en `http://localhost:10100/supervisor` y se
inspira en el supervisor del proyecto `TicTacToe`.

### 6.1. Estructura visual

- **Header sticky** con el JID del supervisor, el modo activo (pill
  superior), un punto verde/gris/rojo (en vivo / histórico /
  finalizado), reloj `HH:MM:SS`, contadores globales, **selector de
  ejecución**, **botón Finalizar** y **toggle tema diurno/nocturno**.
- **Sidebar** con los grupos bajo prueba más una entrada "Vista
  general". Cada grupo muestra contadores `X segs · X OK · X KO`.
- **Panel principal** con seis tarjetas de métricas (totales,
  resueltos, en error, en curso, mediana de latencias) y cuatro
  pestañas: **Seguimientos · Estados de agentes · Resumen · Log**.
- **Modal de detalle** al pulsar una fila de la tabla de
  seguimientos, con la línea de tiempo, el `InformeResolucion`
  recibido (formato JSON legible) y el mensaje de error si el
  estado terminal fue de fallo.
- **Overlay de finalización** que aparece tras pulsar Finalizar para
  dejar claro que el servidor ha cerrado.

### 6.2. Eventos en tiempo real (SSE)

`/supervisor/api/stream` envía eventos:

| Tipo            | Cuándo se emite                                            |
|-----------------|-------------------------------------------------------------|
| `state`         | Conexión inicial — payload completo del estado.             |
| `seguimiento`   | Cada vez que un seguimiento cambia de estado o se crea.     |
| `log`           | Cada nuevo evento del log cronológico.                      |
| `cierre`        | Al pulsar Finalizar; el cliente cierra su `EventSource`.    |

El cliente cierra el SSE cuando:

- el usuario selecciona una ejecución histórica (no hay flujo en vivo),
- el usuario pulsa Finalizar (overlay + dot rojo),
- el servidor envía un evento `cierre`.

### 6.3. Endpoints HTTP

| Método | Ruta                                              | Descripción |
|--------|---------------------------------------------------|-------------|
| GET    | `/supervisor`                                     | Dashboard HTML |
| GET    | `/supervisor/api/state`                           | Estado en vivo |
| GET    | `/supervisor/api/seguimientos`                    | Lista en vivo |
| GET    | `/supervisor/api/seguimientos/{id}`               | Detalle en vivo |
| GET    | `/supervisor/api/resumen`                         | Métricas en vivo |
| GET    | `/supervisor/api/ejecuciones`                     | Listado histórico |
| GET    | `/supervisor/api/ejecuciones/{id}`                | Detalle histórico |
| GET    | `/supervisor/api/stream`                          | SSE en tiempo real |
| GET    | `/supervisor/api/csv/{seguimientos\|resumen\|log}`| CSV en vivo |
| GET    | `/supervisor/api/ejecuciones/{id}/csv/{tipo}`     | CSV histórico |
| POST   | `/supervisor/api/finalizar`                       | Cierre ordenado |
| GET    | `/supervisor/static/...`                          | CSS/JS |

El esquema de respuesta es estable y forma parte del contrato
público del supervisor (ver `caracteristicas_para_tests_grupo.md` §7.6).

---

## 7. Persistencia SQLite

### 7.1. Esquema

```
ejecuciones      (id, modo, inicio, fin, descripcion)
grupos           (ejecucion_id, grupo_id, nombre, jid_centralita, descripcion)
seguimientos     (ejecucion_id, id_emergencia, grupo, jid_destino,
                  tipo_emergencia, prioridad, descripcion, estado,
                  instante_creacion, instante_envio, instante_agree,
                  instante_informe, latencia_agree_ms,
                  latencia_informe_ms, error, informe_json, eventos_json)
log_eventos      (id, ejecucion_id, ts, tipo, origen, detalle)
```

Los `informe_json` y `eventos_json` son JSON serializados en línea.
El esquema se crea de forma idempotente al abrir la BD.

### 7.2. Ciclo de vida

- **Modo activo:** `setup()` del agente llama a `crear_ejecucion()`,
  cada `registrar_seguimiento()` y `registrar_evento()` persiste en
  la BD, y `detener()` llama a `finalizar_ejecucion()` + `cerrar()`.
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

### 8.1. Validar que la interfaz arranca y muestra datos

```bash
rm -f data/supervisor.db
python profesor_main.py --modo consulta --no-abrir-navegador
```

Salida esperada (resumida):

```
Almacén SQLite abierto en data/supervisor.db
Ejecución #1 sembrada (6 seguimientos, 12 eventos)
BD vacía → sembrada con ejecución demo (6 seguimientos, 2 grupos)
Modo CONSULTA — dashboard disponible en http://localhost:10100/supervisor
```

Abrir manualmente `http://localhost:10100/supervisor`. Comprobar:

- El selector de cabecera muestra "En vivo" + la ejecución demo.
- La sidebar lista los dos grupos demo con sus contadores.
- La pestaña **Seguimientos** muestra una tabla con 6 filas.
- Pulsar una fila abre el modal con la línea de tiempo + JSON.
- Las pestañas **Resumen** y **Log** se rellenan con datos coherentes.
- Cambiar el toggle de tema diurno/nocturno persiste tras recarga.

### 8.2. Validar que el botón Finalizar funciona

Estando el servidor en marcha, pulsar **⏹ Finalizar** en la cabecera.
Aparece un `confirm()`; tras aceptar:

- El botón se deshabilita (`Finalizando…`).
- El punto de la cabecera pasa a rojo.
- Aparece el overlay "Supervisor finalizado".
- El proceso termina en ≤ 3 s.
- El puerto queda liberado.

Verificar desde otra terminal:

```bash
curl -s -o /dev/null -w "%{http_code}\n" http://localhost:10100/supervisor
# debería devolver 000 (puerto cerrado)
```

### 8.3. Validar API con curl

```bash
# Estado actual
curl -s http://localhost:10100/supervisor/api/state | jq .

# Listado de ejecuciones
curl -s http://localhost:10100/supervisor/api/ejecuciones | jq .

# Detalle de la ejecución #1
curl -s http://localhost:10100/supervisor/api/ejecuciones/1 | jq '.resumen'

# Exportar CSV
curl -s http://localhost:10100/supervisor/api/csv/seguimientos > segs.csv
curl -s http://localhost:10100/supervisor/api/ejecuciones/1/csv/log > log_e1.csv

# Finalizar
curl -s -X POST http://localhost:10100/supervisor/api/finalizar
```

### 8.4. Validar eventos SSE

```bash
curl -N http://localhost:10100/supervisor/api/stream
```

Debe imprimirse de inmediato un evento `state` con todo el JSON, y a
partir de ahí líneas `: keepalive` cada 15 s. Tras un `POST
/api/finalizar` desde otra terminal aparece un evento `cierre` y la
conexión se cierra.

### 8.5. Validar persistencia y modo activo

Con Prosody arrancado en Docker:

```bash
docker compose up -d xmpp
python profesor_main.py --modo activo --no-abrir-navegador
```

Salida esperada:

```
Modo ACTIVO — perfil XMPP 'local' (servidor: localhost:5222)
Ejecución #N creada (modo=activo, grupos=0)
Supervisor arrancado (JID: profesor_emergencias@localhost) — dashboard en http://localhost:10100/supervisor
```

Detener con Ctrl+C; abrir el dashboard en modo consulta:

```bash
python profesor_main.py --modo consulta --no-abrir-navegador
```

El selector de ejecuciones debe mostrar tanto la ejecución demo (#1)
como la nueva (#N) con su modo "activo".

---

## 9. Tests automáticos sugeridos

Estos tests no están todavía implementados en el repositorio.
Sirven como guía para la siguiente iteración.

### 9.1. Tests puros (sin red, sin XMPP)

```python
# tests/test_seguimientos.py
def test_transicion_valida_envio_a_aceptado():
    s = Seguimiento(id_emergencia="x", grupo="g", jid_destino="j",
                    tipo_emergencia="incendio", prioridad="alta",
                    descripcion="")
    s.registrar_envio()
    s.registrar_agree()
    assert s.estado == EstadoSeguimiento.ACEPTADO
    assert s.latencia_agree_ms() is not None

def test_estado_terminal_no_admite_transicion():
    s = ...
    s.registrar_error(EstadoSeguimiento.TIMEOUT, "sin agree")
    assert not s.transicionar(EstadoSeguimiento.RESUELTO)
```

### 9.2. Tests del catálogo

```python
# tests/test_escenarios.py
def test_catalogo_es_reproducible():
    a = construir_seguimientos_demo()
    b = construir_seguimientos_demo()
    assert [s.id_emergencia for s in a] == [s.id_emergencia for s in b]
```

### 9.3. Tests de persistencia

```python
# tests/test_almacen_supervisor.py
def test_seed_demo_solo_escribe_si_vacio(tmp_path):
    almacen = AlmacenSupervisor(str(tmp_path / "test.db"))
    assert sembrar_demo_si_vacio(almacen) is True
    assert sembrar_demo_si_vacio(almacen) is False
    assert len(almacen.listar_ejecuciones()) == 1
    almacen.cerrar()
```

### 9.4. Tests de los handlers (con `aiohttp.test_utils`)

```python
# tests/test_handlers.py
async def test_endpoint_state_devuelve_estructura_estable(cliente):
    resp = await cliente.get("/supervisor/api/state")
    datos = await resp.json()
    assert "supervisor" in datos
    assert "seguimientos" in datos
    assert "resumen" in datos
    assert "log" in datos
```

---

## 10. Próximos pasos

1. Implementar `comportamientos/inyector.py` (`PeriodicBehaviour` que
   selecciona escenarios del catálogo y envía `request` a la
   Centralita del grupo).
2. Implementar `comportamientos/receptor.py` (`CyclicBehaviour` que
   correlaciona respuestas por `conversation-id` y avanza el autómata).
3. Implementar `comportamientos/vigilante.py` (`PeriodicBehaviour`
   que detecta seguimientos cuyo timeout ha expirado).
4. Añadir el botón "Inyectar incidente" al dashboard para gobernar
   manualmente las inyecciones desde la web.
5. Cubrir con tests unitarios cada uno de los puntos anteriores.

Cuando se incorporen los behaviours, el dashboard ya está preparado
para reflejar los cambios en tiempo real a través de la API existente
(`registrar_seguimiento` y `registrar_evento` ya empujan eventos SSE).

---

*Documento del agente supervisor del profesor — Villa Olivar — Nivel 2*
