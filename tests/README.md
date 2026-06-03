# Carpeta `tests/` — Serie de validación del agente supervisor

## Propósito

Esta carpeta contiene la serie de validación del **agente supervisor
del profesor** de Villa Olivar (Nivel 3). Permite verificar, antes
de la sesión del examen, que el supervisor descubre los grupos a
través del registro REST, inyecta `AlertaEmergencia` válidas a las
Centralitas públicas, persiste los seguimientos con su
`traza_participacion` y expone el panel web sin errores.

Todas las pruebas se ejecutan con `pytest`. Por diseño, ninguna
prueba **requiere un registro REST real ni Centralitas alcanzables**:
todas usan simuladores (`AgenteSupervisorSimulado`, `httpx.MockTransport`,
fixture `aiohttp_client`). El profesor lanza la suite completa antes
del examen sin necesidad de levantar pila Docker ni grupos.

## Estructura

La suite se divide en dos directorios complementarios:

- **`tests/agente_profesor/`** — 367 tests del supervisor del N3:
  modelos de dominio, cargador de escenarios, autómata de
  seguimientos, sondeo y descubrimiento periódicos, inyector,
  serializadores del panel, métricas, handlers HTTP, integración
  con simuladores y tests del supervisor integrado contra los
  catálogos público y de examen.
- **`tests/profesor/modelos/`** — 62 tests de los modelos Pydantic
  del paquete `contrato/` (fusionado desde la rama
  `evaluacion-profesor`). Verifican las invariantes
  contractuales de `AlertaEmergencia`, `InformeResolucion`,
  `EventoTraza`, `ConsultaEstado`, `EstadoAgente`, `AgentCard`,
  `InformeActuacion` y los enumerados.

**Total: 429 tests; ~40 s en una máquina de desarrollo.**

## Convención de diseño

La serie sigue el modelo pedagógico del supervisor de TicTacToe:

- **`tests/conftest.py`** (raíz) provee la infraestructura común:
  limpieza de residuos SQLite, captura de resultados, tolerancia
  a interrupciones (estado `PEND`) y la **tabla resumen final**
  por bloques con detalle de incidencias y pasos accionables de
  corrección. Funciona aun con cientos de pruebas.
- **`tests/agente_profesor/conftest.py`** provee los simuladores
  comunes (`AgenteSupervisorSimulado`) y fixtures de uso general
  (`agente_simulado`, `db_temporal`, `almacen_temporal`).
- **`tests/agente_profesor/_helpers_supervisor.py`** (módulo
  privado no descubierto por pytest) agrupa las primitivas
  específicas de los tests de integración del supervisor integrado:
  constructor del supervisor en frío (sin servidor web, sin
  descubrimiento, sin sondeo), gestores `MockTransport`
  configurables por comportamiento (correcta / traza_vacia /
  rechazada / fallida_500 / informe_invalido / variante
  colaborativa que despacha por URL), fábrica de grupo simulado y
  helpers de aserción.
- Cada test se nombra en español (`test_descripcion_de_lo_que_verifica`)
  y agrupa sus aserciones por **clases temáticas** (`TestInicializacion`,
  `TestCargadorExamenTolerante`…) para que la tabla resumen final
  destaque qué bloque presenta incidencias.
- Los tests asíncronos llevan `@pytest.mark.asyncio` o usan
  `asyncio_mode = auto`.

## Bloques de pruebas

Los archivos del bloque `tests/agente_profesor/` aparecen
detallados con número de tests por archivo y componente verificado
en el [`README.md` del supervisor §9.1](../agente_profesor/README.md#9-pruebas-automáticas).
Resumen de las grandes áreas:

| Área | Archivos | Tests |
|---|---|---|
| Autómata y dominio (Seguimiento, Escenario, GrupoEvaluado) | 4 | 71 |
| Cargador, validación y serializadores de catálogos | 4 | 70 |
| Tareas periódicas (descubrimiento, sondeo, vigilante) | 3 | 54 |
| Inyector y coherencia colaborativa | 2 | 28 |
| Handlers HTTP del panel y serializadores N3 | 4 | 88 |
| Persistencia SQLite y modo consulta | 2 | 24 |
| Integración del supervisor con simuladores | 3 | 62 |
| **Subtotal `tests/agente_profesor/`** | **22** | **367** |
| Modelos Pydantic del contrato (`tests/profesor/modelos/`) | 8 | 62 |
| **Total** | **30** | **429** |

## Etiquetas (markers)

Registradas en `pytest.ini`:

| Etiqueta | Significado |
|---|---|
| `hito_1`–`hito_6` | Asocia cada prueba al hito de `doc/HITOS_EVALUACION.md` que verifica. |
| `integration`    | Prueba que arranca agentes A2A reales contra el registro REST. **No usada actualmente**: la suite del Nivel 3 está completamente cubierta con simuladores. |
| `despliegue`     | Prueba que simula la sesión del día del examen. **No usada actualmente** por la misma razón. |

Ejemplos:

```bash
# Toda la serie:
pytest -v

# Solo las pruebas asociadas al Hito 3:
pytest -m hito_3 -v

# Un fichero concreto con traza completa:
pytest --tb=long tests/agente_profesor/test_seguimientos.py -v

# Solo los tests del supervisor integrado contra escenarios reales:
pytest tests/agente_profesor/test_supervisor_contra_escenarios_publicos.py -v
pytest tests/agente_profesor/test_supervisor_contra_escenarios_examen.py -v
```

## Tabla resumen final

Al terminar cualquier sesión `pytest`, el `conftest.py` raíz imprime
una tabla con una fila por bloque (= fichero) y columnas con tests
correctos, con incidencia y omitidos, y una fila final agregada. Si
hay incidencias, debajo de la tabla aparece un detalle con **pasos
accionables** para cada test problemático (eliminar ficheros
`.db-journal` bloqueados, revisar el catálogo público si el cargador
del supervisor rechaza el arranque, etc.).

Si la sesión se interrumpe (Ctrl+C, error del intérprete), los tests
que no llegaron a ejecutarse aparecen como `PEND` en la tabla, lo
que evita que desaparezcan sin dejar rastro.

## Notas operativas

- Los ficheros SQLite de los tests viven bajo `data/`: el
  `tests/conftest.py` raíz limpia `data/integracion.db` y sus
  auxiliares (`*-journal`, `*-wal`, `*-shm`) al inicio de cada
  sesión para evitar `database is locked`.
- Las bases de datos de producción del modo consulta
  (`data/supervisor.db` u otras) **no se tocan**: solo se elimina
  el fichero declarado por los tests de integración.
- Los tests del supervisor integrado contra escenarios reales
  (`test_supervisor_contra_escenarios_*.py`) construyen un
  `SupervisorEmergencias` "en frío" (sin arrancar servidor web ni
  tareas asíncronas) y le inyectan un `MockTransport` para el
  cliente del inyector. Los grupos se inyectan directamente al
  `registro_grupos_evaluados` sin pasar por el descubrimiento real.

## Guion de verificación previo al examen

Antes de iniciar una sesión real (autoevaluación del alumno o sesión
de evaluación del profesor), el guion recomendado es:

```bash
# 1. Validar la coherencia del catálogo público (37 YAML versionados
#    en agente_profesor/escenarios/publicos/). Incluye las reglas
#    del plan §8.5: id único, hito reconocible, criterio aplicable.
pytest tests/agente_profesor/test_escenarios_validacion.py \
       tests/agente_profesor/test_escenarios_cargador.py -v

# 2. Validar la integración del supervisor contra los escenarios
#    versionados (31 tests parametrizados por hito × comportamiento).
pytest tests/agente_profesor/test_supervisor_contra_escenarios_publicos.py -v

# 3. (Si el profesor ha copiado los YAML del examen) validar
#    también el catálogo de examen y la propagación de la
#    procedencia=examen al seguimiento.
pytest tests/agente_profesor/test_supervisor_contra_escenarios_examen.py -v

# 4. Suite completa (~40 s) como verificación final:
pytest -v
```

El supervisor también ejecuta las mismas reglas de coherencia al
arrancar el modo activo: si el catálogo público es inválido
(`CatalogoPublicoInvalido`), rechaza el arranque y no acepta
inyecciones, evitando así que una sesión de evaluación comience con
escenarios rotos.
