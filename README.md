# Agente Supervisor del profesor — Villa Olivar (Nivel 3)

**Asignatura:** Sistemas Multiagente — Grado en Ingeniería
Informática

**Universidad de Jaén** — Departamento de Informática

**Proyecto:** Villa Olivar — Coordinación de Emergencias (Nivel 3,
A2A sobre HTTP)

[![License: GPL v3](https://img.shields.io/badge/License-GPLv3-blue.svg)](https://www.gnu.org/licenses/gpl-3.0)

---

## 1. Qué es esta rama

Esta rama (`agente-profesor-emergencias-nivel3`) es la **rama de
diseño e implementación** del agente Supervisor del profesor para
el Nivel 3 del proyecto Villa Olivar. Reúne:

- El **paquete `agente_profesor/`** con la implementación
  completa del Supervisor (autómata de seguimientos,
  comportamientos asíncronos, persistencia SQLite, panel web
  aiohttp, cargador de escenarios, orquestador de inyección).
- El **lanzador `profesor_main.py`** que arranca el Supervisor
  en uno de sus dos modos (`consulta` y `activo`).
- El **plan de adaptación al Nivel 3** y la documentación de
  diseño en `docs/agente_profesor/`.
- Los **modelos Pydantic del contrato externo** en `contrato/`,
  importados desde la rama del coordinador del profesor para que
  el Supervisor los use en las dos fronteras A2A (inyector y
  sondeo).
- Una **base heredada del Nivel 2** (`agentes/`, `logica/`,
  `herramientas/`, `prompts/`, `descubrimiento/`) que se conserva
  como referencia durante la migración. El lanzador y la
  configuración propios del Nivel 1/2 (`main.py` y `config.yaml`)
  se han retirado: el supervisor del Nivel 3 funciona íntegramente
  sobre HTTP/A2A y toda su configuración vive en un único fichero,
  `config/config.yaml`.

No es una rama operativa para los alumnos. Los dos artefactos
operativos del bloque de evaluación del Nivel 3 viven en ramas
hermanas (ver §5).

---

## 2. Componente principal: el Supervisor

El agente `profesor_emergencias` es el **banco de pruebas** que el
profesor utiliza para corregir las entregas del Nivel 3. Inyecta
incidentes a la Centralita pública de cada grupo, recoge los
informes de resolución y expone una interfaz web (panel) que
permite revisar en tiempo real o a posteriori el comportamiento
de cada grupo.

A diferencia del Nivel 2, donde todos los agentes eran observables
por XMPP/FIPA-ACL, en el Nivel 3 cada grupo expone **tres agentes
públicos** (Centralita + dos especialistas) sobre HTTP/A2A y
mantiene **dos agentes privados** accesibles únicamente a través
de su Centralita. El Supervisor descubre los grupos consultando
un **registro central REST** y observa los públicos directamente;
los privados quedan como información de composición, sin sondeo.

La documentación técnica detallada del paquete (responsabilidades
internas, modelo de datos, flujos) vive en
[`agente_profesor/README.md`](agente_profesor/README.md).

---

## 3. Estructura del repositorio

```
.
├── README.md                              # Este documento
├── profesor_main.py                       # Lanzador del Supervisor
│
├── config/                                # ◆ Configuración unificada del proyecto ◆
│   └── config.yaml                        # Único fichero de configuración
│
├── agente_profesor/                       # ◆ Supervisor del profesor (Nivel 3) ◆
│   ├── README.md
│   ├── agente_supervisor.py               # SupervisorEmergencias (modo activo)
│   ├── agente_consulta.py                 # AgenteConsulta (modo consulta)
│   ├── comportamientos/                   # descubrimiento, inyector, sondeo, vigilante
│   ├── dominio/                           # Escenario, GrupoEvaluado
│   ├── escenarios/                        # Cargador YAML + catálogos público/examen
│   ├── persistencia/                      # AlmacenSupervisor (SQLite)
│   ├── seguimientos.py                    # Autómata de seguimientos
│   └── web/                               # Panel aiohttp (handlers, SSE)
│
├── contrato/                              # Modelos Pydantic compartidos
│   ├── agent_card.py
│   ├── alerta_emergencia.py
│   ├── informe_actuacion.py
│   ├── informe_resolucion.py
│   ├── traza.py
│   └── ...
│
├── coordinador/                           # Cliente A2A (importado desde la rama hermana)
│   └── cliente.py
│
├── docs/agente_profesor/                  # Plan y documentación de diseño
│   ├── plan_adaptacion_nivel3.md
│   ├── diseno_inicial.md
│   ├── auditoria_panel_supervisor.md
│   ├── behaviours_profesor.md
│   ├── caracteristicas_para_tests_grupo.md
│   ├── escenarios_tests_integracion.md
│   └── testing_profesor.md
│
├── tests/                                 # Tests del Supervisor y del contrato
│   ├── agente_profesor/                   # Tests del paquete (escenarios, behaviours, etc.)
│   ├── profesor/                          # Tests del contrato y del cliente A2A
│   └── ...
│
└── (base heredada del Nivel 2)            # No se usa al evaluar; conservada como referencia
    ├── agentes/                           # Agentes SPADE-LLM
    ├── logica/                            # Lógica de dominio pura
    ├── herramientas/                      # FunctionTool de ADK
    ├── prompts/                           # Prompts de sistema de cada rol
    └── descubrimiento/
```

---

## 4. Arranque del Supervisor

### 4.1. Instalación

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
```

### 4.2. Modos del lanzador

El lanzador `profesor_main.py` admite dos modos:

```bash
# Modo CONSULTA (por defecto): solo panel web sobre la BD SQLite,
# sin conexión A2A ni descubrimiento. Si la BD está vacía, se
# siembra automáticamente con una ejecución de demostración para
# explorar la interfaz.
python profesor_main.py

# Modo ACTIVO: arranca las cinco piezas del Supervisor (cargador
# de escenarios, panel web, orquestador de inyección, descubrimiento
# y sondeo). Crea una nueva ejecución en la BD y queda preparado
# para inyectar incidentes a los grupos descubiertos en el registro
# central.
python profesor_main.py --modo activo

# Opciones útiles
python profesor_main.py --puerto 10100 --no-abrir-navegador
```

Toda la configuración del Supervisor vive en el fichero unificado
`config/config.yaml`. Para más detalle, ver
[`agente_profesor/README.md`](agente_profesor/README.md).

### 4.3. Verificación

```bash
# Suite completa (paquete + contrato + cliente A2A)
pytest tests/ -v
```

---

## 5. Ramas hermanas

Esta rama de diseño tiene dos descendientes en producción que se
publican simultáneamente en la última sesión de prácticas:

| Rama | Contenido | Uso |
|------|-----------|-----|
| `coordinador-profesor` | Cliente A2A (`coordinador/`), 118 tests (modelos, cliente, integración caja negra), `coordinador_main.py` (lanzador CLI) y `config/config.yaml` con la lista del aula. | Lo arranca el profesor el día del examen para evaluar a los grupos con la batería de integración. |
| `examen-alumno` | Mismos modelos Pydantic, mismos tests, factoría homogénea de agentes A2A (`factoria/`), lanzador modelo (`main.py`) y configuración con perfil Docker para que el alumno ensaye en casa. | Lo integra cada grupo en su `desarrollo-nivel3` para ajustarse al contrato y verificarse antes del examen. |

Y una rama del alumno separada:

| Rama | Contenido | Uso |
|------|-----------|-----|
| `desarrollo-nivel3` | Rama de trabajo de cada grupo (publicada por el profesor como base inicial; el grupo fusiona después `examen-alumno`). | La trabaja el alumno durante todo el Nivel 3. |

El Supervisor implementado en esta rama **no** se publica al alumno
ni al coordinador: vive aquí como herramienta de diseño y como
referencia de implementación.

---

## 6. Documentación complementaria

### Diseño e implementación del Supervisor

- [`agente_profesor/README.md`](agente_profesor/README.md) —
  README técnico del paquete (responsabilidades internas, modelo
  de datos, flujos).
- [`docs/agente_profesor/plan_adaptacion_nivel3.md`](docs/agente_profesor/plan_adaptacion_nivel3.md) —
  Plan operativo de la migración por fases (F0–F6).
- [`docs/agente_profesor/diseno_inicial.md`](docs/agente_profesor/diseno_inicial.md) —
  Diseño inicial y decisiones de arquitectura.
- [`docs/agente_profesor/behaviours_profesor.md`](docs/agente_profesor/behaviours_profesor.md) —
  Behaviours del Supervisor (descubrimiento, inyector, sondeo,
  vigilante).
- [`docs/agente_profesor/auditoria_panel_supervisor.md`](docs/agente_profesor/auditoria_panel_supervisor.md) —
  Auditoría del panel web.
- [`docs/agente_profesor/testing_profesor.md`](docs/agente_profesor/testing_profesor.md) —
  Estrategia de pruebas del Supervisor.

### Escenarios y tests para los grupos

- [`docs/agente_profesor/caracteristicas_para_tests_grupo.md`](docs/agente_profesor/caracteristicas_para_tests_grupo.md)
- [`docs/agente_profesor/escenarios_tests_integracion.md`](docs/agente_profesor/escenarios_tests_integracion.md)

### Infraestructura compartida

La pila Docker (Prosody + registro REST + Ollama) que el
Supervisor usa para sus ensayos locales se mantiene en el
repositorio externo
[`ssmmaa-infraestructura`](https://gitlab.com/ssmmaa/infraestructurassmmaa/ssmmaa-infraestructura).

---

## 7. Estado de la migración

La migración del Supervisor al Nivel 3 se cerró en el commit
`5190e0b`. Las fases del plan están todas completadas:

- **F0–F4**: planificación, descubrimiento, sondeo, inyección,
  catálogos y orquestación de escenarios.
- **F5**: refactor a Pydantic en las dos fronteras A2A (inyector y
  sondeo).
- **F6**: integración completa de las cinco piezas en
  `python profesor_main.py --modo activo`.

El detalle de qué se hizo en cada fase está en el plan
([`docs/agente_profesor/plan_adaptacion_nivel3.md`](docs/agente_profesor/plan_adaptacion_nivel3.md)).
