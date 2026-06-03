"""Helpers compartidos por los tests de integración del supervisor.

El módulo agrupa las primitivas que los tests del supervisor contra
escenarios reutilizan: construcción del supervisor en frío (sin
servidor web, sin descubrimiento, sin sondeo), simulación de las
Centralitas con :class:`httpx.MockTransport`, construcción de
informes que cumplen el contrato y serialización de respuestas
JSON-RPC bien formadas.

Está pensado como módulo privado del bloque de tests (su nombre
empieza por ``_`` para que pytest no intente recolectarlo). Lo
importan tanto los tests del catálogo público como los del catálogo
de examen.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Optional

import httpx

from agente_profesor.agente_supervisor import SupervisorEmergencias
from agente_profesor.comportamientos.inyector import (
    ClienteInyectorAlertas,
    OrquestadorInyeccion,
)
from agente_profesor.dominio import (
    AgentePublico,
    Escenario,
    EstadoObservado,
    GrupoEvaluado,
    PresenciaRegistro,
    ROL_CENTRALITA,
)
from agente_profesor.escenarios.cargador import CargadorEscenarios


# Marca temporal fija usada en mocks que no necesitan reloj real.
INSTANTE_TEST = datetime(2026, 5, 16, 17, 32, 11, tzinfo=timezone.utc)


# ─── Construcción de la respuesta de la Centralita simulada ─────────────────

def informe_correcto(
    escenario: Escenario, id_emergencia,
) -> dict[str, Any]:
    """`InformeResolucion` que cumple el ``criterio_aceptacion`` del escenario.

    Construye un ``EventoTraza`` por cada rol declarado en
    ``roles_requeridos`` con los seis campos obligatorios del modelo
    Pydantic (``instante``, ``agente_id``, ``rol``, ``visibilidad``,
    ``accion``, ``detalle``). Si el criterio no enumera roles, se
    incluye solo la Centralita; si no enumera acciones, se usa
    ``evaluar_situacion`` como acción genérica.
    """
    estados = escenario.criterio_aceptacion.estados_finales_aceptables
    estado_final = estados[0].value
    roles = list(escenario.criterio_aceptacion.roles_requeridos) or [
        ROL_CENTRALITA,
    ]
    acciones = list(
        escenario.criterio_aceptacion.acciones_requeridas,
    ) or ["evaluar_situacion"]

    traza: list[dict[str, Any]] = []
    for indice, rol in enumerate(roles):
        accion = acciones[indice % len(acciones)]
        traza.append({
            "instante": INSTANTE_TEST.isoformat(),
            "agente_id": f"id-simulado-{rol.value}",
            "rol": rol.value,
            "visibilidad": "publico",
            "accion": accion,
            "detalle": f"actuación simulada de {rol.value}",
        })

    return {
        "id_emergencia": str(id_emergencia),
        "tipo_emergencia": "incendio",
        "prioridad": "alta",
        "estado_final": estado_final,
        "traza_participacion": traza,
    }


def envoltura_jsonrpc_completed(
    informe: dict[str, Any], *, task_id: str = "task-mock",
) -> dict[str, Any]:
    """Envoltura JSON-RPC `Task completed` con el informe en el DataPart."""
    return {
        "jsonrpc": "2.0",
        "id": "req-mock",
        "result": {
            "id": task_id,
            "status": {
                "state": "completed",
                "message": {
                    "role": "agent",
                    "parts": [{"type": "data", "data": informe}],
                },
            },
        },
    }


def envoltura_jsonrpc_failed(
    *, task_id: str = "task-mock",
) -> dict[str, Any]:
    """Envoltura JSON-RPC `Task failed` (la Centralita rechaza la alerta)."""
    return {
        "jsonrpc": "2.0",
        "id": "req-mock",
        "result": {
            "id": task_id,
            "status": {"state": "failed"},
        },
    }


def gestor_para_escenario(
    escenario: Escenario,
    comportamiento: str,
) -> Callable[[httpx.Request], httpx.Response]:
    """`MockTransport`-handler que responde según un comportamiento etiquetado.

    Comportamientos admitidos:

    - ``"correcta"``: informe completo que cumple `criterio_aceptacion`.
    - ``"traza_vacia"``: informe correcto salvo `traza_participacion = []`.
    - ``"rechazada"``: Task `failed` (la Centralita rechaza la alerta).
    - ``"fallida_500"``: HTTP 500 sin cuerpo válido.
    - ``"informe_invalido"``: informe sin `id_emergencia` (rompe Pydantic).
    """
    from uuid import UUID

    def gestor(request: httpx.Request) -> httpx.Response:
        cuerpo = json.loads(request.content.decode("utf-8"))
        datapart = (
            cuerpo["params"]["message"]["parts"][0]["data"]
        )
        id_emergencia_runtime = UUID(datapart["id_emergencia"])

        if comportamiento == "correcta":
            return httpx.Response(
                200,
                json=envoltura_jsonrpc_completed(
                    informe_correcto(escenario, id_emergencia_runtime),
                ),
            )
        if comportamiento == "traza_vacia":
            informe = informe_correcto(escenario, id_emergencia_runtime)
            informe["traza_participacion"] = []
            return httpx.Response(
                200, json=envoltura_jsonrpc_completed(informe),
            )
        if comportamiento == "rechazada":
            return httpx.Response(200, json=envoltura_jsonrpc_failed())
        if comportamiento == "fallida_500":
            return httpx.Response(500)
        if comportamiento == "informe_invalido":
            informe = informe_correcto(escenario, id_emergencia_runtime)
            informe.pop("id_emergencia")
            return httpx.Response(
                200, json=envoltura_jsonrpc_completed(informe),
            )
        raise ValueError(
            f"comportamiento desconocido: {comportamiento!r}"
        )

    return gestor


def gestor_para_colaborativo(
    escenario: Escenario,
    comportamientos_por_grupo: dict[str, str],
) -> Callable[[httpx.Request], httpx.Response]:
    """Gestor que despacha por URL en escenarios colaborativos.

    ``comportamientos_por_grupo`` mapea ``{id_grupo: comportamiento}``.
    La URL del request lleva el id del grupo embebido (puertos
    asignados en :func:`grupo_simulado`), lo que permite responder
    distinto a cada Centralita del lote.
    """

    def gestor(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        for id_grupo, comportamiento in comportamientos_por_grupo.items():
            if f"/grupo-{id_grupo}/" in url:
                return gestor_para_escenario(
                    escenario, comportamiento,
                )(request)
        raise AssertionError(
            f"URL inesperada en lote colaborativo: {url}; grupos "
            f"esperados: {sorted(comportamientos_por_grupo)}"
        )

    return gestor


# ─── Construcción del grupo simulado ───────────────────────────────────────

def grupo_simulado(id_grupo: str) -> GrupoEvaluado:
    """Construye un :class:`GrupoEvaluado` con una Centralita pública.

    La URL incluye el segmento ``/grupo-{id}/`` para que el gestor
    colaborativo pueda discriminar respuestas por grupo.
    """
    centralita = AgentePublico(
        rol=ROL_CENTRALITA,
        url_a2a=f"http://centralitas.local/grupo-{id_grupo}",
        agente_id=f"id-{id_grupo}-centralita",
        instante_primer_descubrimiento=INSTANTE_TEST,
        instante_ultima_presencia=INSTANTE_TEST,
        estado_observado=EstadoObservado.OPERATIVO,
    )
    return GrupoEvaluado(
        id_grupo=id_grupo,
        nombre=id_grupo.capitalize(),
        url_centralita=centralita.url_a2a,
        presencia_en_registro=PresenciaRegistro.ACTIVO,
        instante_primer_descubrimiento=INSTANTE_TEST,
        instante_ultima_presencia=INSTANTE_TEST,
        publicos=[centralita],
    )


# ─── Construcción del supervisor en frío ────────────────────────────────────

def construir_supervisor(
    tmp_path: Path,
    gestor: Callable[[httpx.Request], httpx.Response],
    grupos: list[GrupoEvaluado],
    *,
    cargador: Optional[CargadorEscenarios] = None,
) -> SupervisorEmergencias:
    """Construye un supervisor con orquestador mockeado y cargador opcional.

    Args:
        tmp_path: Directorio para el almacén SQLite temporal.
        gestor: Función que el ``MockTransport`` invoca por cada
            petición HTTP del cliente del inyector.
        grupos: Grupos a registrar en
            ``supervisor.registro_grupos_evaluados`` (sin pasar por
            el descubrimiento real).
        cargador: Cargador ya inicializado a usar. Si es ``None``,
            se llama a ``supervisor._cargar_catalogo_escenarios()``
            que apunta al directorio canónico
            ``agente_profesor/escenarios/``.

    No arranca servidor web, descubrimiento ni sondeo.
    """
    config = {
        "identidad": {"nombre_visible": "profesor_test"},
        "web": {
            "puerto": 0, "host": "127.0.0.1",
            "auth_usuario": "", "auth_contrasena": "",
            "abrir_navegador": False,
        },
        "persistencia": {
            "ruta_db": str(tmp_path / "sup.db"),
            "descripcion_sesion": "test",
        },
        "perfil_registro_activo": "docker",
        "perfiles_registro": {
            "docker": {
                "url_base": "http://localhost:1",
                "proyecto": "villa-olivar",
                "timeout_descubrimiento": 0.5,
            },
        },
        "cadencias": {
            "redescubrimiento": 60, "sondeo_grupo": 30,
            "timeout_consulta_estado": 1, "timeout_inyeccion": 5,
            "timeout_inyeccion_colaborativa": 5,
            "ventana_colaborativa": 0.05,
        },
        "modo_arranque": "activo",
    }
    supervisor = SupervisorEmergencias(config)

    if cargador is None:
        supervisor._cargar_catalogo_escenarios()
    else:
        supervisor.cargador_escenarios = cargador

    cliente_http_mock = httpx.AsyncClient(
        transport=httpx.MockTransport(gestor),
    )
    supervisor._cliente_inyector = ClienteInyectorAlertas(
        cliente_http=cliente_http_mock,
        timeout_inyeccion_segundos=2.0,
        timeout_colaborativa_segundos=2.0,
    )
    supervisor.orquestador_inyeccion = OrquestadorInyeccion(
        supervisor._cliente_inyector,
        ventana_colaborativa_segundos=0.05,
    )
    for grupo in grupos:
        supervisor.registro_grupos_evaluados[grupo.id_grupo] = grupo
    return supervisor


async def cerrar_supervisor(supervisor: SupervisorEmergencias) -> None:
    """Cierra los recursos transitorios del supervisor."""
    if supervisor._cliente_inyector is not None:
        await supervisor._cliente_inyector.aclose()
    if supervisor.almacen is not None:
        supervisor.almacen.finalizar_ejecucion()
        supervisor.almacen.cerrar()
        supervisor.almacen = None


# ─── Aserciones auxiliares ─────────────────────────────────────────────────

def roles_en_traza(seguimiento) -> set[str]:
    """Devuelve el conjunto de roles que aparecen en la traza del informe."""
    informe = seguimiento.informe or {}
    return {
        (evento or {}).get("rol", "")
        for evento in informe.get("traza_participacion") or []
    } - {""}
