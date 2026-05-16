# Carpeta `tests/` — Serie de validación del agente supervisor

## Propósito

Esta carpeta contiene la serie de validación del **agente
supervisor del profesor** de Villa Olivar. Permite verificar, antes
de la sesión del examen, que el supervisor descubre los grupos a
través del registro REST, inyecta `AlertaEmergencia` válidas a las
Centralitas públicas, persiste los seguimientos con su
`traza_participacion` y expone el panel web sin errores.

Todas las pruebas se ejecutan con `pytest`. La mayoría **no
requieren un registro REST real ni Centralitas alcanzables** porque
usan simuladores (`tests/agente_profesor/conftest.py`); las que sí
los necesitan están claramente separadas con la etiqueta
`integration` (véase el último apartado).

> **Estado de la suite (rama `agente-profesor-emergencias-nivel3`).**
> Los ficheros listados a continuación se heredaron del Nivel 2
> (transporte XMPP/FIPA-ACL) y están en proceso de migración al
> Nivel 3 (HTTP/A2A) según las fases F1–F6 del plan
> ([`docs/agente_profesor/plan_adaptacion_nivel3.md`](../docs/agente_profesor/plan_adaptacion_nivel3.md)).
> Mientras la migración no esté completa, parte de la suite no
> compila en esta rama por la limpieza F0 del Bloque A
> (eliminación de `utils.py`, `receptor.py`, etc.). El plan §F6
> los reescribe sobre los modelos del paquete `contrato/` (rama
> `evaluacion-profesor`).

## Convención de diseño

La serie sigue el mismo modelo pedagógico del supervisor de
TicTacToe (`tests/conftest.py` de esa práctica):

- **`tests/conftest.py`** (a nivel raíz) provee la infraestructura
  común: limpieza de residuos SQLite, captura de resultados,
  tolerancia a interrupciones (estado `PEND`) y la **tabla resumen
  final** por bloques con detalle de incidencias y pasos de
  corrección. Se aplica a toda la serie y produce una salida
  legible incluso con muchas pruebas.
- **`tests/agente_profesor/conftest.py`** provee los **simuladores
  específicos** del supervisor (`AgenteSupervisorSimulado`,
  `MensajeSimulado`) y fixtures de uso común
  (`agente_simulado`, `db_temporal`, `almacen_temporal`).
- Cada test se nombra en español (`test_descripcion_de_lo_que_verifica`)
  y agrupa sus aserciones por **clases temáticas** (`TestInicializacion`,
  `TestCrearEjecucion`…) para que la tabla resumen final destaque
  qué bloque presenta incidencias.
- Los tests asíncronos llevan `@pytest.mark.asyncio`
  (`asyncio_mode = auto` lo añade automáticamente cuando hace
  falta).

## Ficheros de prueba

| Fichero                                                   | Pruebas | Componente verificado                                                                                |
|-----------------------------------------------------------|--------:|------------------------------------------------------------------------------------------------------|
| `agente_profesor/test_seguimientos.py`                    | 26      | Autómata de `Seguimiento`: transiciones, latencias, serialización.                                   |
| `agente_profesor/test_almacen_supervisor.py`              | 20      | Persistencia SQLite (`AlmacenSupervisor`): ciclo de vida, aislamiento por ejecución, commits.        |
| `agente_profesor/test_escenarios.py`                      | 17      | Catálogo determinista (UUID v5), modo demostración, generación reproducible.                         |
| `agente_profesor/test_handlers.py`                        | 49      | Manejadores HTTP (`/api/state`, ejecuciones, CSV, autenticación, `_almacen_lectura`).                |
| `agente_profesor/test_inyector.py`                        | 13      | `InyectorIncidentesBehaviour`: inyección manual y rotación cíclica (*round-robin*). 🔄 F3.           |
| `agente_profesor/test_sondeo.py`                          | 10      | `SondeoEstadoBehaviour` y `procesar_estado_agente_recibido`. 🔄 F2.                                  |
| `agente_profesor/test_vigilante.py`                       | 6       | `VigilanteTimeoutsBehaviour`: plazos del ciclo. 🔄 F2.                                               |
| `agente_profesor/test_agente_supervisor.py`               | 11      | API pública: `registrar_seguimiento`, `registrar_evento`, `inyectar_manualmente`. 🔄 F2/F3.          |
| `agente_profesor/test_agente_consulta.py`                 | 5       | Modo consulta: apertura de BD en lectura, sembrado idempotente.                                      |
| `agente_profesor/test_integracion_estados_agentes.py`     | 12      | Integración del sondeo de estados con el panel (solo públicos en el Nivel 3). 🔄 F2.                 |
| `agente_profesor/test_escenarios_coherencia.py`           | 🔄 F3   | **Test parametrizado** que recorre `agente_profesor/escenarios/{publicos,examen}/`, valida cada `.yaml` contra `contrato.escenario.Escenario` y aplica las reglas del plan §8.5 (id único, hito reconocible, criterio aplicable, etc.). El supervisor también ejecuta estas validaciones al arrancar (rechaza arranque si el catálogo público es inválido). Forma parte del guion de verificación previo al examen. |

Los ficheros marcados con **🔄 F2/F3** se reescribirán durante las
fases correspondientes de la migración para usar `httpx.AsyncClient`
y los modelos del paquete `contrato/` en lugar de `slixmpp` y
`ontologia/modelos_compartidos.py`.

## Etiquetas (markers)

Registrados en `pytest.ini`; documentación pedagógica:

| Etiqueta     | Significado                                                                                          |
|--------------|------------------------------------------------------------------------------------------------------|
| `integration`| Prueba que arranca agentes A2A reales contra el registro REST del perfil activo. Omitir con `pytest -m "not integration"` cuando no hay registro disponible. |
| `despliegue` | Prueba que simula la sesión del día del examen (supervisor + Centralitas públicas reales).           |
| `hito_1`–`hito_6` | Asocia cada prueba al hito de `doc/HITOS_EVALUACION.md` que verifica.                           |

Ejemplos:

```bash
# Toda la serie (puede omitir tests que requieren integración):
pytest -v

# Solo los tests rápidos (sin integración):
pytest -m "not integration" -v

# Solo las pruebas asociadas al Hito 3:
pytest -m hito_3 -v

# Un fichero concreto con traza completa:
pytest --tb=long tests/agente_profesor/test_seguimientos.py -v
```

## Tabla resumen final

Al terminar cualquier sesión `pytest`, el `conftest.py` raíz
imprime una tabla con una fila por bloque (= fichero) y columnas
con tests correctos, con incidencia y omitidos, y una fila final
agregada. Si hay incidencias, debajo de la tabla aparece un detalle
con **pasos accionables** para cada test problemático (eliminar
ficheros `.db-journal` bloqueados, levantar la pila Docker del
registro REST, fusionar la rama `evaluacion-profesor` para
disponer del paquete `contrato/`, etc.).

Si la sesión se interrumpe (Ctrl+C, error del intérprete), los
tests que no llegaron a ejecutarse aparecen como `PEND` en la
tabla, lo que evita que desaparezcan sin dejar rastro.

## Orden de ejecución recomendado

1. **Tests unitarios sin integración** (rápidos, sin red):

   ```bash
   pytest -m "not integration" -v
   ```

2. **Tests de integración** (con la pila Docker del registro REST
   levantada):

   ```bash
   # En el repositorio ssmmaa-infraestructura:
   make up

   # En este repositorio:
   pytest -m integration -v
   ```

3. **Tests del modo examen** (solo el profesor, con la clave del
   catálogo privado exportada):

   ```bash
   export SUPERVISOR_CLAVE_EXAMEN='clave_fuerte'
   pytest -m hito_5 -v   # los escenarios colaborativos del modo examen
   ```

## Notas operativas

- Los ficheros SQLite de los tests viven bajo `data/`: el
  `tests/conftest.py` raíz limpia `data/integracion.db` y sus
  ficheros auxiliares (`*-journal`, `*-wal`, `*-shm`) al inicio
  de cada sesión para evitar `database is locked`.
- Las bases de datos de producción del modo consulta
  (`data/supervisor.db` u otras) **no se tocan**: solo se
  elimina el fichero declarado por los tests de integración.
- El simulador `AgenteSupervisorSimulado` evita arrastrar el
  ciclo de vida de un agente A2A real y permite que los tests
  pasen con `pytest tests/ -v` sin red ni Docker.

## Guion de verificación previo al examen

Antes de iniciar una sesión real (autoevaluación del alumno o
sesión de evaluación del profesor), el guion recomendado es:

```bash
# 1. Validar que todos los escenarios de los catálogos son
#    coherentes (plan §8.5). Falla si algún YAML está mal
#    formado, duplica `id`, declara un hito desconocido, etc.
pytest tests/agente_profesor/test_escenarios_coherencia.py -v

# 2. Validar el resto de la lógica del supervisor sin red.
pytest -m "not integration" -v

# 3. (Opcional, día del examen) Validar también la integración.
pytest -m integration -v
```

El supervisor también ejecuta las mismas reglas de coherencia al
arrancar el modo activo: si el catálogo público es inválido,
rechaza el arranque y no acepta inyecciones, evitando así que
una sesión de evaluación comience con escenarios rotos.
