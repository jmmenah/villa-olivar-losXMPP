"""Métrica de coherencia colaborativa para lotes correlacionados.

Los escenarios colaborativos (plan §8.2) producen **N seguimientos**
que comparten el mismo ``id_emergencia``: el supervisor inyecta el
mismo escenario a N Centralitas dentro de una ventana acotada y abre
un seguimiento por (escenario, grupo destino). La pestaña *Resumen*
del panel (plan §12 F5) presenta sobre cada lote una **vista de
coherencia** que sintetiza si los grupos cooperaron como se esperaba.

La métrica elegida en esta primera implementación es la **resolución
uniforme** (decisión cerrada para F5):

- **Coherente** — todos los seguimientos del lote terminan en un
  ``estado_final`` listado por el ``criterio_aceptacion`` del
  escenario; además, la unión de las trazas cubre los
  ``roles_requeridos`` declarados.
- **Parcial** — al menos un seguimiento del lote acepta y al menos
  otro no acepta. La cooperación dio frutos en parte del aula pero
  no se pudo concluir como exitosa.
- **Incoherente** — ningún seguimiento del lote terminó en
  ``estado_final`` aceptable.

El módulo es **puro**: recibe los seguimientos ya serializados
(``a_dict``) y los datos del criterio, y devuelve la métrica como
diccionario. Los tests inyectan datos sintéticos y comparan la salida
con literales.
"""

from __future__ import annotations

from collections import defaultdict
from typing import Any, Iterable


# ─── Constantes simbólicas ──────────────────────────────────────────────────

# Etiquetas que el panel muestra como resultado de la coherencia.
# Se exponen para que los tests las usen como literal y el frontend
# las consume tal cual sin reabrir el módulo.
COHERENCIA_UNIFORME: str = "uniforme"
COHERENCIA_PARCIAL: str = "parcial"
COHERENCIA_INCOHERENTE: str = "incoherente"

# Tope mínimo de seguimientos para considerar un lote colaborativo.
# Un escenario colaborativo genera al menos dos seguimientos (uno por
# grupo destino, plan §8.2). Si solo aparece uno, no es un lote.
TAMANO_MINIMO_LOTE_COLABORATIVO: int = 2


# ─── Agrupación de seguimientos colaborativos ───────────────────────────────

def agrupar_lotes_colaborativos(
    seguimientos: Iterable[dict],
) -> "dict[str, list[dict]]":
    """Agrupa los seguimientos colaborativos por ``id_emergencia``.

    Solo entran al resultado los seguimientos marcados con
    ``es_colaborativo == True`` (atributo introducido por el modelo N3
    en F3) y que pertenezcan a un lote de al menos
    :data:`TAMANO_MINIMO_LOTE_COLABORATIVO` integrantes. Los
    seguimientos individuales (``es_colaborativo == False``) se
    descartan: sus métricas viven en la sección agregada del Resumen,
    no en la tabla colaborativa.

    El resultado se devuelve como diccionario ``{id_emergencia: lista
    de seguimientos}`` para que el caller (handler del Resumen o test)
    pueda iterar lote a lote y aplicar
    :func:`calcular_coherencia_lote` con el criterio del escenario.
    """
    candidatos: dict[str, list[dict]] = defaultdict(list)
    for seguimiento in seguimientos:
        if not seguimiento.get("es_colaborativo", False):
            continue
        id_emergencia = seguimiento.get("id_emergencia", "")
        if not id_emergencia:
            continue
        candidatos[id_emergencia].append(seguimiento)

    lotes = {
        id_emergencia: lista
        for id_emergencia, lista in candidatos.items()
        if len(lista) >= TAMANO_MINIMO_LOTE_COLABORATIVO
    }
    return lotes


# ─── Cálculo de la métrica del lote ─────────────────────────────────────────

def calcular_coherencia_lote(
    seguimientos_del_lote: list[dict],
    *,
    estados_finales_aceptables: Iterable[str],
    roles_requeridos: Iterable[str] = (),
) -> dict:
    """Aplica la métrica de resolución uniforme a un lote colaborativo.

    Args:
        seguimientos_del_lote: Lista de seguimientos serializados
            (``Seguimiento.a_dict()``) que comparten el mismo
            ``id_emergencia`` y están marcados como
            ``es_colaborativo``.
        estados_finales_aceptables: Iterable con los valores de
            ``estado_final`` que el ``criterio_aceptacion`` del
            escenario admite.
        roles_requeridos: Iterable con los roles (Centralita,
            especialistas) que el ``criterio_aceptacion`` exige ver
            en la unión de las trazas del lote.

    Returns:
        Diccionario con el desglose del lote:
        ``total``, ``aceptables``, ``no_aceptables``,
        ``porcentaje_aceptables`` (entero 0–100),
        ``coherencia`` (uno de :data:`COHERENCIA_UNIFORME`/
        :data:`COHERENCIA_PARCIAL`/:data:`COHERENCIA_INCOHERENTE`),
        ``roles_cubiertos`` (lista en orden de aparición canónico),
        ``roles_no_cubiertos`` (los de ``roles_requeridos`` que no
        aparecen), ``cumple_roles`` (bool) y
        ``tabla_por_grupo`` (lista de filas con
        ``grupo``/``estado``/``estado_final``/``aceptado``).
    """
    estados_admisibles = frozenset(estados_finales_aceptables)
    total = len(seguimientos_del_lote)
    aceptables = 0
    no_aceptables = 0
    roles_cubiertos: set[str] = set()
    tabla_por_grupo: list[dict] = []

    for seguimiento in seguimientos_del_lote:
        informe = seguimiento.get("informe") or {}
        estado_final = informe.get("estado_final", "")
        aceptado = estado_final in estados_admisibles

        if aceptado:
            aceptables += 1
        else:
            no_aceptables += 1

        for evento in seguimiento.get("traza_participacion", []) or []:
            rol = (evento or {}).get("rol", "")
            if rol:
                roles_cubiertos.add(rol)

        tabla_por_grupo.append({
            "grupo": seguimiento.get("grupo", ""),
            "estado": seguimiento.get("estado", ""),
            "estado_final": estado_final,
            "aceptado": aceptado,
        })

    coherencia = _clasificar_coherencia(aceptables, no_aceptables)
    porcentaje_aceptables = (
        int(round(aceptables * 100 / total)) if total else 0
    )

    roles_requeridos_ordenados = list(roles_requeridos)
    roles_no_cubiertos = [
        rol for rol in roles_requeridos_ordenados
        if rol not in roles_cubiertos
    ]
    cumple_roles = (
        coherencia == COHERENCIA_UNIFORME and not roles_no_cubiertos
    )

    resultado = {
        "total": total,
        "aceptables": aceptables,
        "no_aceptables": no_aceptables,
        "porcentaje_aceptables": porcentaje_aceptables,
        "coherencia": coherencia,
        "roles_cubiertos": sorted(roles_cubiertos),
        "roles_requeridos": roles_requeridos_ordenados,
        "roles_no_cubiertos": roles_no_cubiertos,
        "cumple_roles": cumple_roles,
        "tabla_por_grupo": sorted(
            tabla_por_grupo, key=lambda fila: fila["grupo"],
        ),
    }
    return resultado


def _clasificar_coherencia(aceptables: int, no_aceptables: int) -> str:
    """Devuelve la clasificación de coherencia para un lote.

    - Uniforme: todos aceptables (``no_aceptables == 0``) y al menos
      uno aceptable. Si ``aceptables == 0`` el lote es incoherente
      aunque ``no_aceptables == 0`` no aplique (caso degenerado de
      lote vacío que la agrupación ya descarta).
    - Parcial: al menos uno aceptable y al menos uno no aceptable.
    - Incoherente: ningún aceptable.
    """
    if aceptables == 0:
        resultado = COHERENCIA_INCOHERENTE
    elif no_aceptables == 0:
        resultado = COHERENCIA_UNIFORME
    else:
        resultado = COHERENCIA_PARCIAL
    return resultado
