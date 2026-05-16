"""Tests de integración de las fases F1+F2+F3 con simuladores HTTP.

Ejercitan la cadena completa que el supervisor del Nivel 3 ejecuta
cuando arranca contra el registro REST y las Centralitas de los
grupos públicos:

1. **F1 — descubrimiento.** ``ClienteRegistroSupervisor`` consulta
   ``GET /proyectos/{proyecto}/agentes/{rol}`` para cinco roles y
   ``actualizar_catalogo_de_grupos`` construye el catálogo
   ``dict[str, GrupoEvaluado]`` con la regla acumulativa del §7.2.
2. **F2 — sondeo.** ``ClienteSondeoPublicos`` envía ``tasks/send``
   con ``ConsultaEstado`` a cada agente público y refresca su
   ``estado_observado``.
3. **F3 — inyección.** ``OrquestadorInyeccion`` lanza un escenario
   individual contra una Centralita y un escenario colaborativo
   contra dos; los seguimientos se cierran con el estado terminal
   que devuelven los stubs.

Todo se hace con :class:`httpx.MockTransport`, que intercepta las
peticiones HTTP y devuelve respuestas controladas por el test.
Ningún test toca la red real ni necesita un registro arrancado.
"""

from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone

import httpx
import pytest

from agente_profesor.comportamientos.descubrimiento_a2a import (
    ClienteRegistroSupervisor,
    actualizar_catalogo_de_grupos,
)
from agente_profesor.comportamientos.inyector import (
    ClienteInyectorAlertas,
    OrquestadorInyeccion,
)
from agente_profesor.comportamientos.sondeo import (
    ClienteSondeoPublicos,
    aplicar_estado_observado,
)
from agente_profesor.dominio import (
    CriterioAceptacion,
    Escenario,
    EstadoObservado,
    GrupoEvaluado,
    PresenciaRegistro,
    ROLES_ESPECIALISTAS,
    ROL_CENTRALITA,
    coordinacion_colaborativa,
    coordinacion_individual,
)
from agente_profesor.seguimientos import EstadoSeguimiento


# ─── Fábricas comunes ───────────────────────────────────────────────────────

INSTANTE = datetime(2026, 5, 16, 17, 32, 11, tzinfo=timezone.utc)


def _inscripcion(
    *, id_: str, grupo: str, rol: str, url_a2a: str,
) -> dict:
    """Construye una inscripción tal como la entrega el registro REST."""
    return {
        "id": id_,
        "grupo": grupo,
        "rol": rol,
        "url_a2a": url_a2a,
        "url_agent_card": f"{url_a2a}/.well-known/agent-card.json",
    }


def _escenario_individual_test() -> Escenario:
    return Escenario(
        id="h3-e5-incendio",
        hito_evaluado="H3-E5",
        descripcion="Incendio con víctima",
        alerta_emergencia={
            "texto": "Incendio en la calle Mayor 14",
        },
        criterio_aceptacion=CriterioAceptacion(
            estados_finales_aceptables=("resuelta",),
            roles_requeridos=("bomberos",),
        ),
        coordinacion_requerida=coordinacion_individual(),
    )


def _escenario_colaborativo_test() -> Escenario:
    return Escenario(
        id="h5-e1-cooperacion",
        hito_evaluado="H5-E1",
        descripcion="Cooperación inter-grupo",
        alerta_emergencia={
            "texto": "Incidente colaborativo",
        },
        criterio_aceptacion=CriterioAceptacion(
            estados_finales_aceptables=("resuelta",),
        ),
        coordinacion_requerida=coordinacion_colaborativa(
            grupos_minimos=2, ventana_segundos=0.05,
        ),
    )


# ─── Construcción del MockTransport del registro REST ──────────────────────

class _FabricaRegistroMock:
    """Construye un ``MockTransport`` que imita ``GET /agentes/{rol}``.

    Cada instancia mantiene el diccionario ``inscripciones_por_rol``
    en memoria y devuelve la respuesta correspondiente al rol pedido.
    Los tests inyectan/reemplazan el diccionario para simular caídas
    o reincorporaciones de agentes entre rondas.
    """

    def __init__(self, proyecto: str = "villa-olivar") -> None:
        self.proyecto = proyecto
        self.inscripciones_por_rol: dict[str, list[dict]] = {
            rol: [] for rol in (
                ROL_CENTRALITA,
                *ROLES_ESPECIALISTAS,
            )
        }

    def construir_transporte(self) -> httpx.MockTransport:
        prefijo = f"/proyectos/{self.proyecto}/agentes/"

        def handler(request: httpx.Request) -> httpx.Response:
            ruta = request.url.path
            if request.method != "GET" or not ruta.startswith(prefijo):
                return httpx.Response(404, json={"error": "ruta desconocida"})
            rol = ruta[len(prefijo):]
            inscripciones = self.inscripciones_por_rol.get(rol, [])
            return httpx.Response(200, json=inscripciones)

        return httpx.MockTransport(handler)


# ─── Construcción del MockTransport de las Centralitas A2A ─────────────────

class _FabricaCentralitasMock:
    """Construye un ``MockTransport`` que imita ``POST /a2a`` de cada agente.

    Despacha por la ``url`` de la petición:

    - Si la URL contiene ``"falla"``, devuelve HTTP 500 (sondeo →
      ``no_responde``; inyección → ``fallido``).
    - Si la URL coincide con una Centralita registrada como
      "responde_resuelto", devuelve un ``InformeResolucion`` válido.
    - Si la URL coincide con una Centralita registrada como
      "responde_rechazado", devuelve una Task en ``failed``.
    """

    def __init__(self) -> None:
        # Para cada URL completa (incluyendo `/a2a`), un comportamiento:
        # "operativo" | "degradado" | "no_responde" | "informe" |
        # "rechazado" según corresponda al tipo de petición.
        self.publicos: dict[str, str] = {}
        # Para inyecciones: ``"informe"`` o ``"rechazado"`` o
        # ``"fallido"`` o ``"timeout"``.
        self.centralitas_inyeccion: dict[str, str] = {}

    def construir_transporte(self) -> httpx.MockTransport:
        def handler(request: httpx.Request) -> httpx.Response:
            url = str(request.url)
            if request.method != "POST":
                return httpx.Response(405)
            cuerpo = json.loads(request.content.decode("utf-8"))
            params = cuerpo.get("params", {}) or {}
            task_id = params.get("id", str(uuid.uuid4()))
            datos_parte = self._extraer_datapart(params)
            operacion = (datos_parte or {}).get("operacion", "")

            # Sondeo (ConsultaEstado): el comportamiento se busca en
            # `self.publicos`. Inyección (sin operacion): se busca en
            # `self.centralitas_inyeccion`.
            if operacion == "consultar_estado":
                comportamiento = self.publicos.get(url, "no_responde")
                rol_consulta = datos_parte.get(
                    "rol_destino", "centralita",
                )
                return self._respuesta_sondeo(
                    task_id, comportamiento, rol=rol_consulta,
                )
            comportamiento = self.centralitas_inyeccion.get(url, "fallido")
            return self._respuesta_inyeccion(
                task_id, comportamiento, datos_parte,
            )

        return httpx.MockTransport(handler)

    @staticmethod
    def _extraer_datapart(params: dict) -> dict:
        mensaje = params.get("message") or {}
        for parte in mensaje.get("parts", []) or []:
            if parte.get("type") == "data":
                return parte.get("data") or {}
        return {}

    def _respuesta_sondeo(
        self, task_id: str, comportamiento: str, rol: str = "centralita",
    ) -> httpx.Response:
        if comportamiento == "no_responde":
            return httpx.Response(503)
        if comportamiento == "degradado":
            return httpx.Response(200, json={"jsonrpc": "2.0", "id": "x"})
        # operativo: Task completed con EstadoAgente en
        # ``result.status.message.parts[0].data`` (contrato §5.2).
        # `agente_id` es obligatorio en el modelo Pydantic.
        estado_agente = {
            "agente_id": f"id-test-{rol}",
            "rol": rol,
            "estado": "libre",
            "emergencia_actual": None,
            "momento": datetime.now(timezone.utc).isoformat(),
        }
        return httpx.Response(200, json={
            "jsonrpc": "2.0",
            "id": "x",
            "result": {
                "id": task_id,
                "status": {
                    "state": "completed",
                    "message": {
                        "role": "agent",
                        "parts": [
                            {"type": "data", "data": estado_agente},
                        ],
                    },
                },
            },
        })

    def _respuesta_inyeccion(
        self, task_id: str, comportamiento: str, datapart: dict,
    ) -> httpx.Response:
        if comportamiento == "rechazado":
            return httpx.Response(200, json={
                "jsonrpc": "2.0", "id": "x",
                "result": {
                    "id": task_id,
                    "status": {"state": "failed"},
                },
            })
        if comportamiento == "fallido":
            return httpx.Response(500)
        # "informe": Task completed con InformeResolucion en
        # ``result.status.message.parts[0].data`` (contrato §3.3).
        # Cada `EventoTraza` cumple el esquema Pydantic completo
        # (`instante`, `agente_id`, `rol`, `visibilidad`, `accion`,
        # `detalle`) que el inyector valida con
        # `InformeResolucion.model_validate`.
        instante_traza = datetime.now(timezone.utc).isoformat()
        informe = {
            "id_emergencia": datapart.get("id_emergencia", task_id),
            "tipo_emergencia": "incendio",
            "prioridad": "alta",
            "estado_final": "resuelta",
            "traza_participacion": [
                {
                    "instante": instante_traza,
                    "agente_id": "bomberos-1",
                    "rol": "bomberos",
                    "visibilidad": "publico",
                    "accion": "evaluar_situacion",
                    "detalle": "valoración inicial in situ",
                },
                {
                    "instante": instante_traza,
                    "agente_id": "sanitario-1",
                    "rol": "sanitario",
                    "visibilidad": "publico",
                    "accion": "atender_evacuados",
                    "detalle": "evaluación rápida de los evacuados",
                },
            ],
        }
        return httpx.Response(200, json={
            "jsonrpc": "2.0",
            "id": "x",
            "result": {
                "id": task_id,
                "status": {
                    "state": "completed",
                    "message": {
                        "role": "agent",
                        "parts": [
                            {"type": "data", "data": informe},
                        ],
                    },
                },
            },
        })


# ─── Tests de integración F1 → F2 → F3 ──────────────────────────────────────

@pytest.mark.hito_3
class TestIntegracionDescubrimientoSondeoInyeccion:
    """Cadena completa con simuladores HTTP."""

    async def test_dos_grupos_se_descubren_sondean_y_resuelven(self) -> None:
        # ── F1 — descubrimiento ────────────────────────────────────
        fab_registro = _FabricaRegistroMock()
        fab_registro.inscripciones_por_rol = {
            ROL_CENTRALITA: [
                _inscripcion(
                    id_="id-fenix-centralita", grupo="fenix",
                    rol=ROL_CENTRALITA,
                    url_a2a="http://10.0.0.1:8110",
                ),
                _inscripcion(
                    id_="id-ave-centralita", grupo="ave",
                    rol=ROL_CENTRALITA,
                    url_a2a="http://10.0.0.2:8210",
                ),
            ],
            "bomberos": [
                _inscripcion(
                    id_="id-fenix-bomberos", grupo="fenix",
                    rol="bomberos",
                    url_a2a="http://10.0.0.1:8111",
                ),
            ],
            "sanitario": [], "policia": [], "municipal": [],
        }
        cliente_registro_http = httpx.AsyncClient(
            transport=fab_registro.construir_transporte(),
            base_url="http://registro.local:8020",
        )
        cliente_registro = ClienteRegistroSupervisor(
            url_base="http://registro.local:8020",
            proyecto=fab_registro.proyecto,
            cliente_http=cliente_registro_http,
        )
        try:
            vista_registro = await cliente_registro.descubrir_grupos()
        finally:
            await cliente_registro.aclose()
            await cliente_registro_http.aclose()

        catalogo = actualizar_catalogo_de_grupos(
            {}, vista_registro, instante=INSTANTE,
        )
        assert set(catalogo.keys()) == {"fenix", "ave"}
        # Fénix tiene Centralita + un especialista público; Ave solo
        # Centralita. Ambos son inyectables (presencia ≠ AUSENTE).
        assert (
            catalogo["fenix"].presencia_en_registro
            != PresenciaRegistro.AUSENTE
        )
        assert (
            catalogo["ave"].presencia_en_registro
            != PresenciaRegistro.AUSENTE
        )

        # ── F2 — sondeo ────────────────────────────────────────────
        fab_centralitas = _FabricaCentralitasMock()
        # Fénix responde; Ave también; el bombero de Fénix responde
        # como operativo. Todos los publicos quedan en "operativo".
        for grupo_id, grupo in catalogo.items():
            for publico in grupo.publicos:
                fab_centralitas.publicos[
                    publico.url_a2a + "/a2a"
                ] = "operativo"

        cliente_a2a_http = httpx.AsyncClient(
            transport=fab_centralitas.construir_transporte(),
        )
        cliente_sondeo = ClienteSondeoPublicos(
            cliente_http=cliente_a2a_http,
        )
        try:
            for grupo in catalogo.values():
                for publico in grupo.publicos:
                    resultado = await cliente_sondeo.sondear_publico(
                        publico.url_a2a, publico.rol,
                    )
                    aplicar_estado_observado(
                        publico, resultado,
                        instante=INSTANTE,
                    )
        finally:
            await cliente_sondeo.aclose()

        for grupo in catalogo.values():
            for publico in grupo.publicos:
                assert (
                    publico.estado_observado == EstadoObservado.OPERATIVO
                ), (
                    f"{grupo.id_grupo}/{publico.rol} debería estar "
                    "operativo tras el sondeo"
                )

        # ── F3 — inyección individual ─────────────────────────────
        fab_centralitas.centralitas_inyeccion[
            catalogo["fenix"].url_centralita + "/a2a"
        ] = "informe"
        cliente_inyector_http = httpx.AsyncClient(
            transport=fab_centralitas.construir_transporte(),
        )
        cliente_inyector = ClienteInyectorAlertas(
            cliente_http=cliente_inyector_http,
        )
        try:
            orquestador = OrquestadorInyeccion(cliente_inyector)
            seguimiento_individual = (
                await orquestador.inyectar_individual(
                    escenario=_escenario_individual_test(),
                    grupo=catalogo["fenix"],
                )
            )
        finally:
            await cliente_inyector.aclose()
            await cliente_inyector_http.aclose()

        assert seguimiento_individual.estado == EstadoSeguimiento.RESUELTO
        assert seguimiento_individual.grupo == "fenix"
        assert seguimiento_individual.escenario_id == "h3-e5-incendio"
        assert seguimiento_individual.hito_evaluado == "H3-E5"
        assert len(seguimiento_individual.traza_participacion) == 2

    async def test_inyeccion_colaborativa_correlaciona_seguimientos(
        self,
    ) -> None:
        # Construimos directamente los grupos N3 (sin pasar por el
        # descubrimiento, ya cubierto en el test anterior) y sondeo.
        fab_centralitas = _FabricaCentralitasMock()
        grupos = {
            "fenix": _grupo_minimo(
                "fenix", "http://10.0.0.1:8110",
            ),
            "ave": _grupo_minimo(
                "ave", "http://10.0.0.2:8210",
            ),
        }
        for grupo in grupos.values():
            fab_centralitas.centralitas_inyeccion[
                grupo.url_centralita + "/a2a"
            ] = "informe"

        cliente_http = httpx.AsyncClient(
            transport=fab_centralitas.construir_transporte(),
        )
        cliente_inyector = ClienteInyectorAlertas(
            cliente_http=cliente_http,
        )
        try:
            orquestador = OrquestadorInyeccion(cliente_inyector)
            seguimientos = await orquestador.inyectar_colaborativo(
                escenario=_escenario_colaborativo_test(),
                grupos=[grupos["fenix"], grupos["ave"]],
            )
        finally:
            await cliente_inyector.aclose()
            await cliente_http.aclose()

        assert len(seguimientos) == 2
        # Mismo id_emergencia → correlación del lote
        ids = {s.id_emergencia for s in seguimientos}
        assert len(ids) == 1
        # Cada seguimiento marcado como colaborativo y resuelto
        for seguimiento in seguimientos:
            assert seguimiento.es_colaborativo is True
            assert seguimiento.estado == EstadoSeguimiento.RESUELTO

    async def test_grupo_que_no_responde_a_la_inyeccion_se_marca_fallido(
        self,
    ) -> None:
        fab = _FabricaCentralitasMock()
        grupo = _grupo_minimo("zafir", "http://10.0.0.3:8310")
        # Sin entrada en `centralitas_inyeccion` → comportamiento
        # "fallido" por defecto (HTTP 500).

        cliente_http = httpx.AsyncClient(
            transport=fab.construir_transporte(),
        )
        cliente_inyector = ClienteInyectorAlertas(
            cliente_http=cliente_http,
        )
        try:
            orquestador = OrquestadorInyeccion(cliente_inyector)
            seguimiento = await orquestador.inyectar_individual(
                escenario=_escenario_individual_test(),
                grupo=grupo,
            )
        finally:
            await cliente_inyector.aclose()
            await cliente_http.aclose()

        assert seguimiento.estado == EstadoSeguimiento.FALLIDO

    async def test_centralita_rechaza_la_inyeccion_marca_rechazado(
        self,
    ) -> None:
        fab = _FabricaCentralitasMock()
        grupo = _grupo_minimo("zafir", "http://10.0.0.3:8310")
        fab.centralitas_inyeccion[
            grupo.url_centralita + "/a2a"
        ] = "rechazado"

        cliente_http = httpx.AsyncClient(
            transport=fab.construir_transporte(),
        )
        cliente_inyector = ClienteInyectorAlertas(
            cliente_http=cliente_http,
        )
        try:
            orquestador = OrquestadorInyeccion(cliente_inyector)
            seguimiento = await orquestador.inyectar_individual(
                escenario=_escenario_individual_test(),
                grupo=grupo,
            )
        finally:
            await cliente_inyector.aclose()
            await cliente_http.aclose()

        assert seguimiento.estado == EstadoSeguimiento.RECHAZADO


def _grupo_minimo(id_grupo: str, url_centralita: str) -> GrupoEvaluado:
    """Atajo: grupo con solo Centralita, ya en estado ACTIVO."""
    from agente_profesor.dominio import AgentePublico
    centralita = AgentePublico(
        rol=ROL_CENTRALITA,
        url_a2a=url_centralita,
        agente_id=f"id-{id_grupo}-centralita",
        instante_primer_descubrimiento=INSTANTE,
        instante_ultima_presencia=INSTANTE,
        estado_observado=EstadoObservado.OPERATIVO,
    )
    return GrupoEvaluado(
        id_grupo=id_grupo,
        nombre=id_grupo.capitalize(),
        url_centralita=url_centralita,
        presencia_en_registro=PresenciaRegistro.ACTIVO,
        instante_primer_descubrimiento=INSTANTE,
        instante_ultima_presencia=INSTANTE,
        publicos=[centralita],
    )
