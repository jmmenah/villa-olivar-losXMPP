"""Serialización de los catálogos de escenarios al JSON del panel.

Convierte las dos colecciones que el :class:`CargadorEscenarios`
mantiene en memoria (``escenarios_publicos`` y ``escenarios_examen``)
al diccionario que consume el diálogo *"Probar escenario"* del panel
y el banner del modo examen (plan §7.5 y §8.3).

La serialización es **pura** (no lee disco ni invoca al cargador):
recibe las dos listas y devuelve una estructura plana lista para
``web.json_response``. Esto facilita los tests y permite reutilizar
la misma salida desde el handler del catálogo y desde la respuesta a
*Recargar catálogos*.

Decisiones aplicadas:

- El campo ``alerta_texto`` recorta el ``texto`` de la
  ``alerta_emergencia`` para que el diálogo pueda mostrarlo en una
  línea (las descripciones largas viven en ``descripcion``).
- Los escenarios se agrupan por ``hito_evaluado`` para la pestaña
  *Hitos públicos* y la pestaña *Modo examen*. El orden de los hitos
  sigue el lexicográfico de su código (``H1-E1`` < ``H1-E2`` <
  ``H3-E5``…); dentro de cada hito los escenarios se ordenan por su
  ``id`` para producir resultados deterministas.
- El campo ``modo_examen_activo`` (bool) es la señal que el frontend
  usa para mostrar/ocultar la pestaña *Modo examen* (§7.5) y el
  banner de cabecera del panel.
"""

from __future__ import annotations

from collections import OrderedDict
from typing import Iterable, Optional

from agente_profesor.dominio import (
    Escenario,
    MODALIDAD_COLABORATIVA,
)


# ─── Constantes de presentación ─────────────────────────────────────────────

# Tope de caracteres del texto de la alerta que se previsualiza en el
# diálogo. Los YAML del catálogo pueden incluir textos largos en la
# descripción del incidente; el diálogo solo necesita un resumen.
LONGITUD_PREVISUALIZACION_ALERTA: int = 200


# ─── Serializador por escenario ────────────────────────────────────────────

def serializar_escenario(escenario: Escenario) -> dict:
    """Serializa un :class:`Escenario` al formato del diálogo.

    Devuelve un diccionario con los campos que la pestaña *Hitos
    públicos* o *Modo examen* presenta antes de la inyección: el
    identificador, el hito al que pertenece, una descripción corta,
    una previsualización del texto de la alerta y los metadatos de
    coordinación (modalidad, ``grupos_minimos``, ``ventana_segundos``).

    No expone ningún campo sensible del catálogo de examen más allá
    de los metadatos del escenario; el cuerpo completo del YAML se
    queda en disco y solo viaja a las Centralitas en el momento de
    inyectar.
    """
    coordinacion = escenario.coordinacion_requerida
    texto_alerta = escenario.alerta_emergencia.get("texto", "")
    if len(texto_alerta) > LONGITUD_PREVISUALIZACION_ALERTA:
        texto_alerta = (
            texto_alerta[:LONGITUD_PREVISUALIZACION_ALERTA].rstrip() + "…"
        )

    resultado = {
        "id": escenario.id,
        "hito_evaluado": escenario.hito_evaluado,
        "descripcion": escenario.descripcion,
        "alerta_texto": texto_alerta,
        "modalidad": coordinacion.modalidad,
        "grupos_minimos": coordinacion.grupos_minimos,
        "ventana_segundos": coordinacion.ventana_segundos,
        "es_colaborativo": coordinacion.es_colaborativa,
        "procedencia": escenario.procedencia,
        "roles_requeridos": list(
            escenario.criterio_aceptacion.roles_requeridos,
        ),
        "estados_finales_aceptables": list(
            escenario.criterio_aceptacion.estados_finales_aceptables,
        ),
    }
    return resultado


# ─── Agrupación por hito ────────────────────────────────────────────────────

def _agrupar_por_hito(
    escenarios: Iterable[Escenario],
) -> "OrderedDict[str, list[dict]]":
    """Agrupa los escenarios por ``hito_evaluado`` en orden estable.

    Los hitos se devuelven en orden lexicográfico de su código
    (``H1-E1`` antes que ``H3-E5``). Dentro de cada hito, los
    escenarios se ordenan por ``id`` para que el panel produzca
    siempre el mismo orden entre rondas (criterio de estabilidad
    visual aplicado también en el sidebar del §7.2).
    """
    por_hito: dict[str, list[Escenario]] = {}
    for escenario in escenarios:
        por_hito.setdefault(escenario.hito_evaluado, []).append(escenario)

    agrupados: "OrderedDict[str, list[dict]]" = OrderedDict()
    for hito in sorted(por_hito.keys()):
        escenarios_ordenados = sorted(
            por_hito[hito], key=lambda e: e.id,
        )
        agrupados[hito] = [
            serializar_escenario(escenario)
            for escenario in escenarios_ordenados
        ]
    return agrupados


# ─── Serializador raíz del catálogo ─────────────────────────────────────────

def serializar_catalogos(
    *,
    escenarios_publicos: list[Escenario],
    escenarios_examen: list[Escenario],
    grupos_publicos_inyectables: int,
) -> dict:
    """Construye el JSON del catálogo entero para el diálogo.

    Args:
        escenarios_publicos: Lista cargada por el cargador
            (``cargador.escenarios_publicos``).
        escenarios_examen: Lista cargada por el cargador
            (``cargador.escenarios_examen``). Vacía mientras la
            carpeta ``examen/`` no contenga ficheros.
        grupos_publicos_inyectables: Recuento de grupos cuya
            presencia en el registro permita inyectar (``inyectable``
            del serializador de F4). Lo usa el diálogo para
            deshabilitar los escenarios colaborativos cuando no haya
            grupos suficientes (§8.2).

    Returns:
        Diccionario con dos secciones (``publicos``, ``examen``)
        agrupadas por hito y dos campos de cabecera
        (``modo_examen_activo``, ``grupos_publicos_inyectables``)
        que el frontend usa para decidir la visibilidad de la pestaña
        *Modo examen* y la habilitación de los escenarios
        colaborativos.
    """
    publicos_por_hito = _agrupar_por_hito(escenarios_publicos)
    examen_por_hito = _agrupar_por_hito(escenarios_examen)

    resultado = {
        "publicos": {
            "total": len(escenarios_publicos),
            "por_hito": publicos_por_hito,
        },
        "examen": {
            "total": len(escenarios_examen),
            "por_hito": examen_por_hito,
        },
        "modo_examen_activo": len(escenarios_examen) > 0,
        "grupos_publicos_inyectables": grupos_publicos_inyectables,
    }
    return resultado


# ─── Resolución id → Escenario (para el handler de inyección) ───────────────

def resolver_escenario_por_id(
    escenarios: Iterable[Escenario], escenario_id: str,
) -> Optional[Escenario]:
    """Busca un escenario por su ``id`` en una colección.

    La búsqueda es una función pura sin efectos: el handler la usa
    para validar el cuerpo de un POST contra el catálogo cargado en
    memoria.
    """
    encontrado: Optional[Escenario] = next(
        (
            escenario for escenario in escenarios
            if escenario.id == escenario_id
        ),
        None,
    )
    return encontrado


def es_escenario_colaborativo(escenario: Escenario) -> bool:
    """Comprueba si un escenario requiere modalidad colaborativa."""
    resultado = (
        escenario.coordinacion_requerida.modalidad
        == MODALIDAD_COLABORATIVA
    )
    return resultado
