"""Reglas de coherencia para los escenarios del catálogo (plan §8.5).

Cada fichero ``.yaml`` del directorio
``agente_profesor/escenarios/{publicos,examen}/`` se valida contra
las reglas declaradas aquí antes de aceptarlo en el catálogo del
supervisor. La misma implementación se usa desde el cargador (que
rechaza el arranque del modo activo si el catálogo público tiene
errores) y desde el test ``tests/agente_profesor/test_escenarios_coherencia.py``,
para que ambos puntos verifiquen exactamente las mismas
condiciones.

Funciones expuestas:

- :func:`validar_escenario` — comprueba un único escenario (en
  forma de dict cargado de YAML) y devuelve un
  :class:`ResultadoValidacion` con la lista de errores y avisos.
  Si todo es correcto, devuelve también la instancia
  :class:`agente_profesor.dominio.Escenario` ya construida.

- :func:`validar_unicidad_de_ids` — verifica que el campo ``id``
  no se repite entre los escenarios cargados de los dos
  subdirectorios; produce un error global por colisión.

Las dos funciones son **puras** (no leen disco, no tocan el log):
reciben los datos ya cargados y devuelven listas de problemas.
Eso facilita los tests y permite reutilizar el módulo desde el
guion de validación previo al examen.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable, Optional

from agente_profesor.dominio import (
    CoordinacionRequerida,
    CriterioAceptacion,
    ESTADOS_FINALES_VALIDOS,
    Escenario,
    MODALIDAD_COLABORATIVA,
    MODALIDAD_INDIVIDUAL,
    PROCEDENCIA_PUBLICA,
    ROLES_ESPECIALISTAS,
    ROL_CENTRALITA,
    coordinacion_colaborativa,
    coordinacion_individual,
)
from contrato.tipos import EstadoFinal
from contrato.traza import RolAgente


# ─── Constantes simbólicas ──────────────────────────────────────────────────

# Patrón obligatorio del campo ``hito_evaluado`` (p. ej. ``H3-E5``).
# El plan §8.5 lo fija como ``^H\d+-E\d+$`` para que el supervisor
# pueda agregar resultados por hito sin ambigüedad.
PATRON_HITO_EVALUADO = re.compile(r"^H\d+-E\d+$")

# Patrón del campo ``accion`` de cada ``EventoTraza`` (contrato
# §4.2). Se replica aquí porque el ``criterio_aceptacion`` lista
# acciones requeridas y deben respetar el mismo formato.
PATRON_ACCION_SNAKE_CASE = re.compile(r"^[a-z_][a-z0-9_]*$")

# Cota inferior del texto de la AlertaEmergencia (contrato §3.1).
LONGITUD_MINIMA_TEXTO_ALERTA = 3

# Cota inferior y superior de la ventana colaborativa (§8.2).
VENTANA_COLABORATIVA_MINIMA_SEGUNDOS = 1.0
VENTANA_COLABORATIVA_MAXIMA_SEGUNDOS = 60.0

# Cota inferior del campo ``grupos_minimos`` en escenarios
# colaborativos. Por debajo de 2 no tiene sentido hablar de
# coordinación.
GRUPOS_MINIMOS_COLABORATIVA: int = 2

# Roles permitidos en ``criterio_aceptacion.roles_requeridos``.
# Incluye la Centralita (no es especialista pero sí participa en
# la traza).
ROLES_VALIDOS_EN_CRITERIO: frozenset[str] = frozenset(
    {ROL_CENTRALITA, *ROLES_ESPECIALISTAS},
)


# ─── Resultado de la validación ─────────────────────────────────────────────

@dataclass
class ProblemaValidacion:
    """Un problema concreto detectado durante la validación.

    El campo ``critico`` distingue **errores** (bloquean la carga
    del escenario o del catálogo público) de **avisos** (se
    registran pero permiten cargar el escenario).
    """

    fichero: str
    mensaje: str
    critico: bool = True


@dataclass
class ResultadoValidacion:
    """Resultado de validar un escenario (o un catálogo entero).

    Si ``escenario`` es ``None``, la validación encontró un error
    crítico y no se pudo construir la instancia. La lista
    ``problemas`` recoge todos los hallazgos (críticos y avisos)
    en el orden en que se descubrieron.
    """

    escenario: Optional[Escenario] = None
    problemas: list[ProblemaValidacion] = field(default_factory=list)

    @property
    def tiene_errores(self) -> bool:
        """``True`` si hay al menos un problema crítico."""
        return any(p.critico for p in self.problemas)

    @property
    def avisos(self) -> list[ProblemaValidacion]:
        """Problemas no críticos (informativos)."""
        return [p for p in self.problemas if not p.critico]


# ─── Validación de un escenario individual ──────────────────────────────────

def validar_escenario(
    datos_yaml: dict[str, Any],
    *,
    ruta_fichero: str,
    procedencia: str = PROCEDENCIA_PUBLICA,
) -> ResultadoValidacion:
    """Valida un escenario cargado desde YAML.

    Aplica las reglas de coherencia del plan §8.5:

    1. ``id`` presente, cadena no vacía (la unicidad se comprueba
       aparte en :func:`validar_unicidad_de_ids`).
    2. ``hito_evaluado`` presente y conforme al patrón
       :data:`PATRON_HITO_EVALUADO`.
    3. ``descripcion`` presente y no vacía.
    4. ``alerta_emergencia.texto`` presente, no vacío y con al
       menos :data:`LONGITUD_MINIMA_TEXTO_ALERTA` caracteres.
    5. ``coordinacion_requerida`` declara individual o
       colaborativa de forma coherente.
    6. ``criterio_aceptacion`` es aplicable
       (estados_finales_aceptables ⊆ válidos y no vacío;
       roles_requeridos ⊆ válidos; acciones_requeridas con patrón
       ``snake_case``).
    7. Avisos:
       a. Si ``hito_evaluado`` no aparece en el nombre del fichero
          como convención ``hN_eM_*.yaml``, se emite un aviso (no
          es crítico).
    """
    resultado = ResultadoValidacion()
    errores_criticos: list[str] = []
    avisos: list[str] = []

    # Regla 1 — id
    id_escenario = datos_yaml.get("id", "")
    if not isinstance(id_escenario, str) or not id_escenario.strip():
        errores_criticos.append("el campo 'id' falta o no es una cadena no vacía")
        # Sin id no merece la pena seguir, el resto de errores se
        # imprimiría con id="" y sería confuso. Devolvemos pronto.
        _completar_problemas(resultado, ruta_fichero, errores_criticos, avisos)
        return resultado

    # Regla 2 — hito_evaluado
    hito_evaluado = datos_yaml.get("hito_evaluado", "")
    if not isinstance(hito_evaluado, str) or not PATRON_HITO_EVALUADO.match(hito_evaluado):
        errores_criticos.append(
            f"el campo 'hito_evaluado' debe coincidir con el patrón "
            f"{PATRON_HITO_EVALUADO.pattern}; se encontró {hito_evaluado!r}"
        )

    # Regla 3 — descripcion
    descripcion = datos_yaml.get("descripcion", "")
    if not isinstance(descripcion, str) or not descripcion.strip():
        errores_criticos.append("el campo 'descripcion' falta o está vacío")

    # Regla 4 — alerta_emergencia.texto
    alerta = datos_yaml.get("alerta_emergencia") or {}
    if not isinstance(alerta, dict):
        errores_criticos.append("el bloque 'alerta_emergencia' debe ser un diccionario")
        alerta = {}
    texto_alerta = alerta.get("texto", "")
    if (
        not isinstance(texto_alerta, str)
        or len(texto_alerta.strip()) < LONGITUD_MINIMA_TEXTO_ALERTA
    ):
        errores_criticos.append(
            f"el campo 'alerta_emergencia.texto' debe tener al menos "
            f"{LONGITUD_MINIMA_TEXTO_ALERTA} caracteres"
        )

    # Regla 5 — coordinacion_requerida
    coordinacion_obj, errores_coord = _construir_coordinacion(
        datos_yaml.get("coordinacion_requerida"),
    )
    errores_criticos.extend(errores_coord)

    # Regla 6 — criterio_aceptacion
    criterio_obj, errores_criterio = _construir_criterio_aceptacion(
        datos_yaml.get("criterio_aceptacion"),
    )
    errores_criticos.extend(errores_criterio)

    # Regla 7a — convención de nombre del fichero (aviso)
    nombre = Path(ruta_fichero).stem.lower()
    if hito_evaluado:
        prefijo_esperado = hito_evaluado.lower().replace("-", "_") + "_"
        if not nombre.startswith(prefijo_esperado):
            avisos.append(
                f"el nombre del fichero no empieza por '{prefijo_esperado}'; "
                "la convención del plan §8.4 facilita la lectura del catálogo"
            )

    if errores_criticos:
        _completar_problemas(resultado, ruta_fichero, errores_criticos, avisos)
        return resultado

    # Si llegamos aquí, podemos construir el Escenario.
    resultado.escenario = Escenario(
        id=id_escenario.strip(),
        hito_evaluado=hito_evaluado,
        descripcion=descripcion.strip(),
        alerta_emergencia=dict(alerta),
        criterio_aceptacion=criterio_obj,
        coordinacion_requerida=coordinacion_obj,
        procedencia=procedencia,
        ruta_fichero=ruta_fichero,
    )
    _completar_problemas(resultado, ruta_fichero, errores_criticos, avisos)
    return resultado


# ─── Validación cruzada del catálogo ────────────────────────────────────────

def validar_unicidad_de_ids(
    escenarios: Iterable[Escenario],
) -> list[ProblemaValidacion]:
    """Detecta ``id`` duplicados entre escenarios cargados.

    Devuelve un :class:`ProblemaValidacion` por cada colisión
    detectada (del segundo escenario en adelante). El cargador
    aplica la política de §8.5: el primer descubrimiento gana, los
    siguientes se rechazan con aviso.
    """
    problemas: list[ProblemaValidacion] = []
    ids_vistos: dict[str, Escenario] = {}
    for escenario in escenarios:
        if escenario.id in ids_vistos:
            primero = ids_vistos[escenario.id]
            problemas.append(ProblemaValidacion(
                fichero=escenario.ruta_fichero,
                mensaje=(
                    f"el id '{escenario.id}' ya aparece en "
                    f"'{primero.ruta_fichero}'; se descarta este fichero"
                ),
                critico=True,
            ))
        else:
            ids_vistos[escenario.id] = escenario
    return problemas


# ─── Auxiliares privadas ────────────────────────────────────────────────────

def _completar_problemas(
    resultado: ResultadoValidacion,
    ruta_fichero: str,
    errores_criticos: list[str],
    avisos: list[str],
) -> None:
    """Agrega los problemas detectados al :class:`ResultadoValidacion`."""
    for mensaje in errores_criticos:
        resultado.problemas.append(ProblemaValidacion(
            fichero=ruta_fichero, mensaje=mensaje, critico=True,
        ))
    for mensaje in avisos:
        resultado.problemas.append(ProblemaValidacion(
            fichero=ruta_fichero, mensaje=mensaje, critico=False,
        ))


def _construir_coordinacion(
    bloque: Any,
) -> tuple[CoordinacionRequerida, list[str]]:
    """Construye :class:`CoordinacionRequerida` aplicando la regla 5."""
    errores: list[str] = []
    if bloque is None or bloque == MODALIDAD_INDIVIDUAL:
        return coordinacion_individual(), errores
    if isinstance(bloque, str):
        if bloque == MODALIDAD_COLABORATIVA:
            errores.append(
                "la coordinación colaborativa requiere el bloque "
                "{modalidad, grupos_minimos, ventana_segundos}, "
                "no la cadena 'colaborativa'"
            )
        else:
            errores.append(
                f"valor de 'coordinacion_requerida' desconocido: {bloque!r}; "
                f"esperado 'individual' o un bloque colaborativo"
            )
        return coordinacion_individual(), errores
    if not isinstance(bloque, dict):
        errores.append(
            "'coordinacion_requerida' debe ser 'individual' o un "
            "diccionario con 'modalidad: colaborativa'"
        )
        return coordinacion_individual(), errores

    modalidad = bloque.get("modalidad")
    if modalidad != MODALIDAD_COLABORATIVA:
        errores.append(
            f"si 'coordinacion_requerida' es un diccionario, "
            f"'modalidad' debe ser '{MODALIDAD_COLABORATIVA}'; "
            f"se encontró {modalidad!r}"
        )
        return coordinacion_individual(), errores

    grupos_minimos = bloque.get("grupos_minimos")
    if (
        not isinstance(grupos_minimos, int)
        or grupos_minimos < GRUPOS_MINIMOS_COLABORATIVA
    ):
        errores.append(
            f"'grupos_minimos' debe ser un entero ≥ "
            f"{GRUPOS_MINIMOS_COLABORATIVA}; se encontró {grupos_minimos!r}"
        )
        grupos_minimos_valido = GRUPOS_MINIMOS_COLABORATIVA
    else:
        grupos_minimos_valido = grupos_minimos

    ventana = bloque.get("ventana_segundos")
    ventana_valida: Optional[float]
    if ventana is None:
        ventana_valida = None
    elif (
        not isinstance(ventana, (int, float))
        or ventana < VENTANA_COLABORATIVA_MINIMA_SEGUNDOS
        or ventana > VENTANA_COLABORATIVA_MAXIMA_SEGUNDOS
    ):
        errores.append(
            f"'ventana_segundos', si se declara, debe estar entre "
            f"{VENTANA_COLABORATIVA_MINIMA_SEGUNDOS} y "
            f"{VENTANA_COLABORATIVA_MAXIMA_SEGUNDOS}; "
            f"se encontró {ventana!r}"
        )
        ventana_valida = None
    else:
        ventana_valida = float(ventana)

    if errores:
        return coordinacion_individual(), errores
    return (
        coordinacion_colaborativa(
            grupos_minimos=grupos_minimos_valido,
            ventana_segundos=ventana_valida,
        ),
        errores,
    )


def _construir_criterio_aceptacion(
    bloque: Any,
) -> tuple[CriterioAceptacion, list[str]]:
    """Construye :class:`CriterioAceptacion` aplicando la regla 6."""
    errores: list[str] = []
    if not isinstance(bloque, dict):
        errores.append(
            "'criterio_aceptacion' debe ser un diccionario con al "
            "menos 'estados_finales_aceptables'"
        )
        return (
            CriterioAceptacion(estados_finales_aceptables=("resuelta",)),
            errores,
        )

    estados_raw = bloque.get("estados_finales_aceptables")
    if not isinstance(estados_raw, list) or not estados_raw:
        errores.append(
            "'estados_finales_aceptables' debe ser una lista no vacía"
        )
        estados_validos: tuple[EstadoFinal, ...] = (EstadoFinal.RESUELTA,)
    else:
        invalidos = [
            e for e in estados_raw
            if not isinstance(e, str) or e not in ESTADOS_FINALES_VALIDOS
        ]
        if invalidos:
            errores.append(
                f"'estados_finales_aceptables' contiene valores fuera "
                f"de {sorted(ESTADOS_FINALES_VALIDOS)}: {invalidos!r}"
            )
            estados_validos = (EstadoFinal.RESUELTA,)
        else:
            estados_validos = tuple(EstadoFinal(e) for e in estados_raw)

    roles_raw = bloque.get("roles_requeridos") or []
    if not isinstance(roles_raw, list):
        errores.append("'roles_requeridos' debe ser una lista (o estar ausente)")
        roles_validos: tuple[RolAgente, ...] = ()
    else:
        roles_invalidos = [
            r for r in roles_raw
            if not isinstance(r, str) or r not in ROLES_VALIDOS_EN_CRITERIO
        ]
        if roles_invalidos:
            errores.append(
                f"'roles_requeridos' contiene valores fuera de "
                f"{sorted(ROLES_VALIDOS_EN_CRITERIO)}: {roles_invalidos!r}"
            )
            roles_validos = ()
        else:
            roles_validos = tuple(RolAgente(r) for r in roles_raw)

    acciones_raw = bloque.get("acciones_requeridas") or []
    if not isinstance(acciones_raw, list):
        errores.append("'acciones_requeridas' debe ser una lista (o estar ausente)")
        acciones_validas: tuple[str, ...] = ()
    else:
        acciones_invalidas = [
            a for a in acciones_raw
            if not isinstance(a, str) or not PATRON_ACCION_SNAKE_CASE.match(a)
        ]
        if acciones_invalidas:
            errores.append(
                f"'acciones_requeridas' contiene valores que no respetan "
                f"snake_case: {acciones_invalidas!r}"
            )
            acciones_validas = ()
        else:
            acciones_validas = tuple(acciones_raw)

    if errores:
        return (
            CriterioAceptacion(
                estados_finales_aceptables=estados_validos,
                roles_requeridos=roles_validos,
                acciones_requeridas=acciones_validas,
            ),
            errores,
        )
    return (
        CriterioAceptacion(
            estados_finales_aceptables=estados_validos,
            roles_requeridos=roles_validos,
            acciones_requeridas=acciones_validas,
        ),
        errores,
    )
