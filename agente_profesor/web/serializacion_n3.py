"""Serialización del modelo Nivel 3 al JSON que consume el panel.

Toma el catálogo de grupos del supervisor (``dict[str, GrupoEvaluado]``
mantenido por la tarea de descubrimiento de F1 y enriquecido por el
sondeo de F2) y devuelve la estructura plana que la barra lateral, la
cabecera de cada grupo y la pestaña *Estados de agentes* esperan.

La serialización es una función **pura** (no toca HTTP ni el reloj):
recibe el catálogo y devuelve un diccionario nuevo. Eso facilita los
tests y permite reutilizar la salida desde los handlers de estado en
vivo y los de consulta histórica con el mismo contrato.

Decisiones de diseño aplicadas (plan §7):

- La barra lateral es **acumulativa**: un grupo descubierto al menos
  una vez en la sesión se conserva aunque deje de figurar en el
  registro. La presencia ``ausente`` lo marca como no inyectable pero
  no lo borra de la lista.
- La presencia se calcula desde ``GrupoEvaluado.presencia_en_registro``
  (que ya aplica la regla centrada en la Centralita del §7.2). El
  flag ``inyectable`` se deriva de ahí.
- La cabecera incluye la **composición pública observada** (lista de
  roles que aparecieron en el registro al menos una vez) y los
  **roles privados esperados** (informativos, deducidos por el
  contrato del §4).
- La pestaña *Estados de agentes* expone únicamente los **públicos**;
  los privados solo aparecen como etiqueta informativa en la cabecera.
"""

from __future__ import annotations

from typing import Iterable, Optional

from agente_profesor.dominio import (
    AgentePublico,
    EstadoObservado,
    GrupoEvaluado,
    PresenciaRegistro,
    ROL_CENTRALITA,
    deducir_roles_privados_esperados,
)


# ─── Constantes de presentación ──────────────────────────────────────────────

# Tope de especialistas públicos por grupo: el modelo del N3 fija dos
# especialistas públicos por contrato (plan §4). Se usa para calcular
# ``publicos_esperados`` cuando el grupo no ha registrado todavía a
# todos sus públicos, y para detectar el caso "parcial" en el que falta
# uno de los dos esperados.
TOTAL_PUBLICOS_ESPERADOS_POR_GRUPO: int = 2 + 1  # 2 especialistas + Centralita


# Estados que el panel cuenta como OK / KO en las píldoras del sidebar.
# Coinciden con los del autómata N3 (`seguimientos.py`). Se mantienen
# como conjuntos congelados para que el orden de iteración no afecte a
# las pruebas.
ESTADOS_SEGUIMIENTO_OK: frozenset[str] = frozenset({"RESUELTO"})
ESTADOS_SEGUIMIENTO_KO: frozenset[str] = frozenset({
    "RECHAZADO", "TIMEOUT", "FALLIDO", "INCOMPLETO",
})


# ─── Serializadores por entidad ─────────────────────────────────────────────

def serializar_publico(
    grupo_id: str, publico: AgentePublico,
) -> dict:
    """Serializa un :class:`AgentePublico` para la pestaña *Estados*.

    El diccionario resultante incluye el ``grupo`` (replicado por
    conveniencia del frontend, que muestra el rol agrupado por grupo)
    y todos los campos observables del agente público.
    """
    instante_observacion = publico.ultima_observacion
    iso_observacion = (
        instante_observacion.isoformat()
        if instante_observacion is not None
        else ""
    )
    resultado = {
        "grupo": grupo_id,
        "rol": publico.rol,
        "agente_id": publico.agente_id,
        "url_a2a": publico.url_a2a,
        "estado_observado": publico.estado_observado.value,
        "detalle_estado": publico.detalle_estado,
        "emergencia_actual": publico.emergencia_actual,
        "ultima_observacion": iso_observacion,
        "instante_primer_descubrimiento":
            publico.instante_primer_descubrimiento.isoformat(),
        "instante_ultima_presencia":
            publico.instante_ultima_presencia.isoformat(),
    }
    return resultado


def _rol_caido(grupo: GrupoEvaluado) -> Optional[str]:
    """Si la presencia es PARCIAL y falta un único rol, devuelve cuál.

    El estado PARCIAL del §7.2 cubre el caso "la Centralita responde
    pero alguno de los públicos esperados no está". Cuando ese caso se
    reduce a un único rol caído, el panel muestra el rol entre
    paréntesis. Si la regla no se puede particularizar (p. ej. faltan
    varios o aún no se ha observado ninguno), devuelve ``None`` y el
    panel se limita a la marca textual genérica.
    """
    if grupo.presencia_en_registro != PresenciaRegistro.PARCIAL:
        return None

    roles_publicos_observados_alguna_vez = {
        publico.rol for publico in grupo.publicos
        if publico.rol != ROL_CENTRALITA
    }
    roles_publicos_presentes_ahora = {
        publico.rol for publico in grupo.publicos
        if publico.rol != ROL_CENTRALITA
        and publico.estado_observado != EstadoObservado.NO_RESPONDE
    }
    caidos = sorted(
        roles_publicos_observados_alguna_vez
        - roles_publicos_presentes_ahora,
    )
    resultado: Optional[str] = None
    if len(caidos) == 1:
        resultado = caidos[0]
    return resultado


def _composicion_publica_observada(grupo: GrupoEvaluado) -> list[str]:
    """Lista de roles públicos observados en orden canónico.

    La Centralita aparece siempre primero (si está observada). Los
    especialistas se ordenan por el orden canónico de
    :data:`ROLES_ESPECIALISTAS`. La función es **acumulativa**: incluye
    a un público observado alguna vez aunque ahora no responda.
    """
    roles_observados = {publico.rol for publico in grupo.publicos}
    composicion: list[str] = []
    if ROL_CENTRALITA in roles_observados:
        composicion.append(ROL_CENTRALITA)
    # ``deducir_roles_privados_esperados`` devuelve los que NO están;
    # los que SÍ están son su complemento dentro de los especialistas.
    from agente_profesor.dominio import ROLES_ESPECIALISTAS
    for rol in ROLES_ESPECIALISTAS:
        if rol in roles_observados:
            composicion.append(rol)
    return composicion


def _contar_publicos_operativos(grupo: GrupoEvaluado) -> int:
    """Número de públicos cuyo último sondeo dejó estado OPERATIVO."""
    operativos = sum(
        1 for publico in grupo.publicos
        if publico.estado_observado == EstadoObservado.OPERATIVO
    )
    return operativos


def _contar_seguimientos_grupo(
    id_grupo: str, seguimientos: list[dict],
) -> tuple[int, int, int]:
    """Devuelve (total, ok, ko) restringidos al grupo dado."""
    seguimientos_del_grupo = [
        seguimiento for seguimiento in seguimientos
        if seguimiento.get("grupo", "") == id_grupo
    ]
    total = len(seguimientos_del_grupo)
    ok = sum(
        1 for seguimiento in seguimientos_del_grupo
        if seguimiento.get("estado", "") in ESTADOS_SEGUIMIENTO_OK
    )
    ko = sum(
        1 for seguimiento in seguimientos_del_grupo
        if seguimiento.get("estado", "") in ESTADOS_SEGUIMIENTO_KO
    )
    return total, ok, ko


def serializar_grupo(
    grupo: GrupoEvaluado, seguimientos: list[dict],
) -> dict:
    """Serializa un :class:`GrupoEvaluado` para la barra lateral y la cabecera.

    El diccionario resultante condensa todo lo que el frontend necesita
    para una entrada del sidebar (presencia, contadores de seguimientos,
    composición pública) y para la cabecera del grupo cuando el panel
    está en vista por grupo (composición + roles privados esperados).
    """
    composicion = _composicion_publica_observada(grupo)
    privados = deducir_roles_privados_esperados(composicion)
    total_segs, ok_segs, ko_segs = _contar_seguimientos_grupo(
        grupo.id_grupo, seguimientos,
    )
    publicos_operativos = _contar_publicos_operativos(grupo)

    presencia = grupo.presencia_en_registro.value
    inyectable = grupo.presencia_en_registro != PresenciaRegistro.AUSENTE

    resultado = {
        "id": grupo.id_grupo,
        "nombre": grupo.nombre,
        "presencia": presencia,
        "inyectable": inyectable,
        "url_centralita": grupo.url_centralita,
        "instante_primer_descubrimiento":
            grupo.instante_primer_descubrimiento.isoformat(),
        "instante_ultima_presencia":
            grupo.instante_ultima_presencia.isoformat(),
        "composicion_publica_observada": composicion,
        "roles_privados_esperados": privados,
        "rol_caido": _rol_caido(grupo),
        "publicos_operativos": publicos_operativos,
        "publicos_descubiertos": len(grupo.publicos),
        "publicos_esperados": TOTAL_PUBLICOS_ESPERADOS_POR_GRUPO,
        "seguimientos_total": total_segs,
        "seguimientos_ok": ok_segs,
        "seguimientos_ko": ko_segs,
    }
    return resultado


# ─── Serializador raíz del estado del panel ─────────────────────────────────

def serializar_grupos_y_estados(
    catalogo: dict[str, GrupoEvaluado],
    seguimientos: list[dict],
) -> dict:
    """Serializa el catálogo entero al formato que consume el frontend.

    Devuelve un diccionario con dos claves:

    - ``grupos``: lista de grupos en orden lexicográfico por
      ``id_grupo`` (estable entre rondas, lo que evita reordenar la
      barra lateral en cada actualización SSE).
    - ``estados_agentes``: lista plana de los **públicos** de todos
      los grupos, en el mismo orden de grupo y, dentro de cada grupo,
      con la Centralita primero y los especialistas en orden canónico.

    La función es pura: dos llamadas con la misma entrada producen
    la misma salida.
    """
    grupos_serializados: list[dict] = []
    estados_agentes: list[dict] = []

    ids_ordenados = sorted(catalogo.keys())
    for id_grupo in ids_ordenados:
        grupo = catalogo[id_grupo]
        grupos_serializados.append(serializar_grupo(grupo, seguimientos))
        for publico in _publicos_ordenados(grupo.publicos):
            estados_agentes.append(serializar_publico(id_grupo, publico))

    resultado = {
        "grupos": grupos_serializados,
        "estados_agentes": estados_agentes,
    }
    return resultado


def _publicos_ordenados(
    publicos: Iterable[AgentePublico],
) -> list[AgentePublico]:
    """Ordena los públicos: primero la Centralita, luego los especialistas.

    El orden de los especialistas sigue el canónico de
    :data:`ROLES_ESPECIALISTAS` (plan §4). Si un grupo registra dos
    veces el mismo rol (caso degenerado), se conservan ambos en el
    orden de aparición original para no enmascarar la incoherencia.
    """
    from agente_profesor.dominio import ROLES_ESPECIALISTAS

    rango_rol: dict[str, int] = {ROL_CENTRALITA: 0}
    for indice, rol in enumerate(ROLES_ESPECIALISTAS, start=1):
        rango_rol[rol] = indice

    publicos_lista = list(publicos)
    publicos_lista.sort(
        key=lambda publico: (
            rango_rol.get(publico.rol, len(rango_rol) + 1),
            publico.rol,
        ),
    )
    return publicos_lista
