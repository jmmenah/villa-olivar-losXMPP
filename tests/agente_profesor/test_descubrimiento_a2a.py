"""Tests unitarios del descubrimiento periódico de grupos (F1 del plan).

Cubren las tres piezas del módulo
``agente_profesor.comportamientos.descubrimiento_a2a``:

1. :class:`ClienteRegistroSupervisor` — el adaptador HTTP que
   consulta los cinco roles del registro REST y los agrupa por
   ``grupo``. Se prueba con ``httpx.MockTransport`` (built-in, sin
   ninguna dependencia adicional como ``respx``).
2. :func:`actualizar_catalogo_de_grupos` — la lógica pura que
   aplica la regla acumulativa del plan §7.2 al estado interno
   del supervisor. Se prueba con instantes deterministas.
3. :class:`TareaDescubrimiento` — el bucle ``asyncio`` que combina
   ambas piezas. Se prueba inyectando un cliente *stub* que no
   habla con la red.

La cobertura corresponde a la fase **F1** del plan
(`docs/agente_profesor/plan_adaptacion_nivel3.md` §12).
"""

from datetime import datetime, timedelta, timezone
from typing import Any

import httpx
import pytest

from agente_profesor.comportamientos.descubrimiento_a2a import (
    ClienteRegistroSupervisor,
    TareaDescubrimiento,
    actualizar_catalogo_de_grupos,
)
from agente_profesor.dominio import (
    AgentePublico,
    GrupoEvaluado,
    PresenciaRegistro,
    ROL_CENTRALITA,
)


# ─── Datos compartidos ─────────────────────────────────────────────────────

INSTANTE_T0 = datetime(2026, 5, 30, 17, 32, 11, tzinfo=timezone.utc)
INSTANTE_T1 = INSTANTE_T0 + timedelta(minutes=1)
INSTANTE_T2 = INSTANTE_T0 + timedelta(minutes=2)

URL_BASE_LOCAL = "http://localhost:8020"
PROYECTO = "villa-olivar"


def _inscripcion(
    rol: str, grupo: str, *, agente_id: str = "auto", puerto: int = 8110,
) -> dict[str, Any]:
    """Construye una inscripción al estilo de las que devuelve el registro."""
    return {
        "id": agente_id if agente_id != "auto" else f"{rol}-{grupo}",
        "grupo": grupo,
        "rol": rol,
        "url_a2a": f"http://10.0.0.1:{puerto}",
        "url_agent_card": f"http://10.0.0.1:{puerto}/.well-known/agent.json",
    }


def _vista_de_un_grupo_completo(grupo: str) -> dict[str, dict[str, list[dict[str, Any]]]]:
    """Vista al estilo `descubrir_grupos()` para un grupo con 3 públicos."""
    return {
        grupo: {
            "centralita": [_inscripcion("centralita", grupo, puerto=8110)],
            "bomberos":   [_inscripcion("bomberos",   grupo, puerto=8111)],
            "sanitario":  [_inscripcion("sanitario",  grupo, puerto=8112)],
            "policia":    [],
            "municipal":  [],
        },
    }


# ═══════════════════════════════════════════════════════════════════
#  ClienteRegistroSupervisor — adaptador HTTP
# ═══════════════════════════════════════════════════════════════════

def _crear_cliente_con_transport(
    inscripciones_por_ruta: dict[str, list[dict[str, Any]]],
    *,
    proyecto: str = PROYECTO,
) -> ClienteRegistroSupervisor:
    """Construye un cliente con un `httpx.MockTransport` predefinido.

    `inscripciones_por_ruta` mapea cada ruta `/proyectos/<P>/agentes/<rol>`
    a la respuesta JSON que el registro devolvería.
    """
    def gestor(request: httpx.Request) -> httpx.Response:
        ruta = str(request.url.path)
        if ruta in inscripciones_por_ruta:
            return httpx.Response(200, json=inscripciones_por_ruta[ruta])
        # Por defecto, el registro devuelve [] para roles sin
        # inscripciones; replicamos ese comportamiento.
        return httpx.Response(200, json=[])

    transporte = httpx.MockTransport(gestor)
    cliente_http = httpx.AsyncClient(
        base_url=URL_BASE_LOCAL, transport=transporte,
    )
    return ClienteRegistroSupervisor(
        url_base=URL_BASE_LOCAL,
        proyecto=proyecto,
        cliente_http=cliente_http,
    )


@pytest.mark.hito_1
@pytest.mark.asyncio
class TestClienteRegistroSupervisorDescubrirPorRol:
    """Verifica la consulta a `/proyectos/<P>/agentes/<rol>`."""

    async def test_devuelve_la_lista_cruda_del_registro(self) -> None:
        """Sin transformar: lo que devuelve el registro pasa intacto al llamador."""
        respuestas = {
            f"/proyectos/{PROYECTO}/agentes/centralita": [
                _inscripcion("centralita", "fenix"),
            ],
        }
        cliente = _crear_cliente_con_transport(respuestas)
        try:
            inscripciones = await cliente.descubrir_agentes_por_rol("centralita")
        finally:
            await cliente.aclose()
        assert len(inscripciones) == 1
        assert inscripciones[0]["grupo"] == "fenix"
        assert inscripciones[0]["rol"] == "centralita"

    async def test_devuelve_lista_vacia_cuando_no_hay_inscripciones(self) -> None:
        """Sin inscripciones, el registro devuelve `[]` y el cliente también."""
        cliente = _crear_cliente_con_transport({})
        try:
            inscripciones = await cliente.descubrir_agentes_por_rol("bomberos")
        finally:
            await cliente.aclose()
        assert inscripciones == []

    async def test_propaga_codigo_de_error_del_registro(self) -> None:
        """Si el registro devuelve 503, el cliente levanta `HTTPError`."""
        def gestor(request: httpx.Request) -> httpx.Response:
            return httpx.Response(503, text="registro indisponible")
        cliente_http = httpx.AsyncClient(
            base_url=URL_BASE_LOCAL,
            transport=httpx.MockTransport(gestor),
        )
        cliente = ClienteRegistroSupervisor(
            url_base=URL_BASE_LOCAL, proyecto=PROYECTO,
            cliente_http=cliente_http,
        )
        try:
            with pytest.raises(httpx.HTTPError):
                await cliente.descubrir_agentes_por_rol("centralita")
        finally:
            await cliente.aclose()


@pytest.mark.hito_1
@pytest.mark.asyncio
class TestClienteRegistroSupervisorDescubrirGrupos:
    """Verifica la agregación de los cinco roles por `id_grupo`."""

    async def test_agrupa_inscripciones_por_grupo(self) -> None:
        """Un grupo con Centralita + Bomberos + Sanitario aparece junto."""
        respuestas = {
            f"/proyectos/{PROYECTO}/agentes/centralita": [
                _inscripcion("centralita", "fenix"),
            ],
            f"/proyectos/{PROYECTO}/agentes/bomberos": [
                _inscripcion("bomberos", "fenix"),
            ],
            f"/proyectos/{PROYECTO}/agentes/sanitario": [
                _inscripcion("sanitario", "fenix"),
            ],
        }
        cliente = _crear_cliente_con_transport(respuestas)
        try:
            vista = await cliente.descubrir_grupos()
        finally:
            await cliente.aclose()
        assert set(vista.keys()) == {"fenix"}
        assert len(vista["fenix"]["centralita"]) == 1
        assert len(vista["fenix"]["bomberos"]) == 1
        assert len(vista["fenix"]["sanitario"]) == 1
        assert vista["fenix"]["policia"] == []
        assert vista["fenix"]["municipal"] == []

    async def test_separa_dos_grupos_distintos_en_el_mismo_rol(self) -> None:
        """Dos centralitas de dos grupos no se mezclan."""
        respuestas = {
            f"/proyectos/{PROYECTO}/agentes/centralita": [
                _inscripcion("centralita", "fenix"),
                _inscripcion("centralita", "quercus"),
            ],
        }
        cliente = _crear_cliente_con_transport(respuestas)
        try:
            vista = await cliente.descubrir_grupos()
        finally:
            await cliente.aclose()
        assert set(vista.keys()) == {"fenix", "quercus"}
        assert len(vista["fenix"]["centralita"]) == 1
        assert len(vista["quercus"]["centralita"]) == 1

    async def test_caso_patologico_dos_centralitas_en_el_mismo_grupo(self) -> None:
        """Dos Centralitas para `fenix`: se reportan ambas (D2 las loguea)."""
        respuestas = {
            f"/proyectos/{PROYECTO}/agentes/centralita": [
                _inscripcion("centralita", "fenix", agente_id="cent-1"),
                _inscripcion("centralita", "fenix", agente_id="cent-2"),
            ],
        }
        cliente = _crear_cliente_con_transport(respuestas)
        try:
            vista = await cliente.descubrir_grupos()
        finally:
            await cliente.aclose()
        assert len(vista["fenix"]["centralita"]) == 2

    async def test_descarta_inscripciones_sin_campo_grupo(self) -> None:
        """Una inscripción mal formada (sin `grupo`) se descarta con aviso."""
        respuestas = {
            f"/proyectos/{PROYECTO}/agentes/centralita": [
                {"id": "x", "rol": "centralita"},  # falta 'grupo'
                _inscripcion("centralita", "fenix"),
            ],
        }
        cliente = _crear_cliente_con_transport(respuestas)
        try:
            vista = await cliente.descubrir_grupos()
        finally:
            await cliente.aclose()
        assert set(vista.keys()) == {"fenix"}

    async def test_un_rol_que_falla_no_aborta_la_ronda_completa(self) -> None:
        """Si el registro devuelve 500 para Bomberos, los demás roles se procesan."""
        def gestor(request: httpx.Request) -> httpx.Response:
            ruta = str(request.url.path)
            if ruta.endswith("/agentes/bomberos"):
                return httpx.Response(500, text="boom")
            if ruta.endswith("/agentes/centralita"):
                return httpx.Response(200, json=[
                    _inscripcion("centralita", "fenix"),
                ])
            return httpx.Response(200, json=[])

        cliente_http = httpx.AsyncClient(
            base_url=URL_BASE_LOCAL,
            transport=httpx.MockTransport(gestor),
        )
        cliente = ClienteRegistroSupervisor(
            url_base=URL_BASE_LOCAL, proyecto=PROYECTO,
            cliente_http=cliente_http,
        )
        try:
            vista = await cliente.descubrir_grupos()
        finally:
            await cliente.aclose()
        # La centralita de fenix se ha procesado a pesar del fallo
        # en bomberos: la ronda no se aborta entera.
        assert "fenix" in vista
        assert len(vista["fenix"]["centralita"]) == 1
        assert vista["fenix"]["bomberos"] == []


# ═══════════════════════════════════════════════════════════════════
#  actualizar_catalogo_de_grupos — lógica pura
# ═══════════════════════════════════════════════════════════════════

@pytest.mark.hito_1
class TestActualizarCatalogoCasoBase:
    """Casos elementales de la lógica acumulativa."""

    def test_catalogo_vacio_y_vista_vacia_no_produce_grupos(self) -> None:
        """Sin información, no hay grupos descubiertos."""
        resultado = actualizar_catalogo_de_grupos(
            {}, {}, instante=INSTANTE_T0,
        )
        assert resultado == {}

    def test_grupo_nuevo_se_incorpora_al_catalogo(self) -> None:
        """Primera vista de un grupo nuevo lo añade con presencia coherente."""
        resultado = actualizar_catalogo_de_grupos(
            {}, _vista_de_un_grupo_completo("fenix"),
            instante=INSTANTE_T0,
        )
        assert set(resultado.keys()) == {"fenix"}
        grupo = resultado["fenix"]
        assert grupo.id_grupo == "fenix"
        assert grupo.presencia_en_registro == PresenciaRegistro.ACTIVO
        assert grupo.url_centralita.endswith(":8110")
        # Centralita + dos especialistas observados:
        assert len(grupo.publicos) == 3
        assert grupo.instante_primer_descubrimiento == INSTANTE_T0
        assert grupo.instante_ultima_presencia == INSTANTE_T0

    def test_dos_grupos_distintos_se_incorporan_ambos(self) -> None:
        """Una vista con dos grupos da lugar a dos entradas en el catálogo."""
        vista = {
            **_vista_de_un_grupo_completo("fenix"),
            **_vista_de_un_grupo_completo("quercus"),
        }
        resultado = actualizar_catalogo_de_grupos(
            {}, vista, instante=INSTANTE_T0,
        )
        assert set(resultado.keys()) == {"fenix", "quercus"}


@pytest.mark.hito_1
class TestActualizarCatalogoRolesPrivados:
    """Verifica la derivación automática de los roles privados esperados."""

    def test_dos_especialistas_publicos_dejan_dos_privados_esperados(self) -> None:
        """Bomberos + Sanitario observados → Policía + Municipal privados."""
        resultado = actualizar_catalogo_de_grupos(
            {}, _vista_de_un_grupo_completo("fenix"),
            instante=INSTANTE_T0,
        )
        assert resultado["fenix"].roles_privados_esperados == [
            "policia", "municipal",
        ]

    def test_solo_centralita_deja_los_cuatro_especialistas_como_privados(self) -> None:
        """Caso recién arrancado donde solo se ha visto la Centralita."""
        vista = {
            "fenix": {
                "centralita": [_inscripcion("centralita", "fenix")],
                "bomberos": [], "sanitario": [],
                "policia": [], "municipal": [],
            },
        }
        resultado = actualizar_catalogo_de_grupos(
            {}, vista, instante=INSTANTE_T0,
        )
        assert resultado["fenix"].roles_privados_esperados == [
            "bomberos", "sanitario", "policia", "municipal",
        ]


@pytest.mark.hito_1
class TestActualizarCatalogoReglaAcumulativa:
    """Verifica que la regla acumulativa del §7.2 se respeta a través de rondas."""

    def test_grupo_no_se_elimina_si_desaparece_de_la_vista(self) -> None:
        """Un grupo descubierto que desaparece queda en el catálogo como AUSENTE."""
        catalogo = actualizar_catalogo_de_grupos(
            {}, _vista_de_un_grupo_completo("fenix"),
            instante=INSTANTE_T0,
        )
        # Segunda ronda: el grupo ya no figura en el registro.
        catalogo_t1 = actualizar_catalogo_de_grupos(
            catalogo, {}, instante=INSTANTE_T1,
        )
        assert "fenix" in catalogo_t1
        assert catalogo_t1["fenix"].presencia_en_registro == PresenciaRegistro.AUSENTE

    def test_instante_primer_descubrimiento_se_conserva(self) -> None:
        """`instante_primer_descubrimiento` no se reescribe en rondas posteriores."""
        catalogo = actualizar_catalogo_de_grupos(
            {}, _vista_de_un_grupo_completo("fenix"),
            instante=INSTANTE_T0,
        )
        catalogo_t1 = actualizar_catalogo_de_grupos(
            catalogo, _vista_de_un_grupo_completo("fenix"),
            instante=INSTANTE_T1,
        )
        assert (
            catalogo_t1["fenix"].instante_primer_descubrimiento == INSTANTE_T0
        )

    def test_instante_ultima_presencia_se_actualiza_si_centralita_vuelve(self) -> None:
        """Si la Centralita sigue presente, `instante_ultima_presencia` avanza."""
        catalogo = actualizar_catalogo_de_grupos(
            {}, _vista_de_un_grupo_completo("fenix"),
            instante=INSTANTE_T0,
        )
        catalogo_t1 = actualizar_catalogo_de_grupos(
            catalogo, _vista_de_un_grupo_completo("fenix"),
            instante=INSTANTE_T1,
        )
        assert catalogo_t1["fenix"].instante_ultima_presencia == INSTANTE_T1

    def test_instante_ultima_presencia_no_avanza_si_centralita_cae(self) -> None:
        """`instante_ultima_presencia` se congela al valor del último avistamiento."""
        catalogo = actualizar_catalogo_de_grupos(
            {}, _vista_de_un_grupo_completo("fenix"),
            instante=INSTANTE_T0,
        )
        catalogo_t1 = actualizar_catalogo_de_grupos(
            catalogo, {}, instante=INSTANTE_T1,
        )
        # Centralita ausente en T1: el valor sigue siendo T0.
        assert catalogo_t1["fenix"].instante_ultima_presencia == INSTANTE_T0

    def test_grupo_que_reaparece_retoma_presencia_activa(self) -> None:
        """Un grupo AUSENTE que vuelve a publicarse pasa de nuevo a ACTIVO."""
        catalogo = actualizar_catalogo_de_grupos(
            {}, _vista_de_un_grupo_completo("fenix"),
            instante=INSTANTE_T0,
        )
        catalogo = actualizar_catalogo_de_grupos(
            catalogo, {}, instante=INSTANTE_T1,
        )
        assert catalogo["fenix"].presencia_en_registro == PresenciaRegistro.AUSENTE
        catalogo = actualizar_catalogo_de_grupos(
            catalogo, _vista_de_un_grupo_completo("fenix"),
            instante=INSTANTE_T2,
        )
        assert catalogo["fenix"].presencia_en_registro == PresenciaRegistro.ACTIVO

    def test_publicos_observados_se_conservan_aunque_caigan_en_una_ronda(self) -> None:
        """Un especialista ya conocido sigue en la lista aunque desaparezca."""
        catalogo = actualizar_catalogo_de_grupos(
            {}, _vista_de_un_grupo_completo("fenix"),
            instante=INSTANTE_T0,
        )
        roles_iniciales = sorted(a.rol for a in catalogo["fenix"].publicos)
        # Segunda ronda: solo aparece la Centralita.
        vista_t1 = {
            "fenix": {
                "centralita": [_inscripcion("centralita", "fenix")],
                "bomberos": [], "sanitario": [],
                "policia": [], "municipal": [],
            },
        }
        catalogo_t1 = actualizar_catalogo_de_grupos(
            catalogo, vista_t1, instante=INSTANTE_T1,
        )
        # Los públicos conocidos siguen en la lista (no se eliminan).
        roles_finales = sorted(a.rol for a in catalogo_t1["fenix"].publicos)
        assert roles_finales == roles_iniciales

    def test_caida_de_un_especialista_marca_presencia_parcial(self) -> None:
        """Centralita presente + algún especialista esperado caído → PARCIAL."""
        catalogo = actualizar_catalogo_de_grupos(
            {}, _vista_de_un_grupo_completo("fenix"),
            instante=INSTANTE_T0,
        )
        # Segunda ronda: solo Centralita + Bomberos.
        vista_t1 = {
            "fenix": {
                "centralita": [_inscripcion("centralita", "fenix")],
                "bomberos": [_inscripcion("bomberos", "fenix")],
                "sanitario": [], "policia": [], "municipal": [],
            },
        }
        catalogo_t1 = actualizar_catalogo_de_grupos(
            catalogo, vista_t1, instante=INSTANTE_T1,
        )
        assert (
            catalogo_t1["fenix"].presencia_en_registro
            == PresenciaRegistro.PARCIAL
        )

    def test_actualizacion_devuelve_un_dict_nuevo_no_mutado(self) -> None:
        """La función no muta el catálogo de entrada (purismo funcional)."""
        catalogo_entrada: dict[str, GrupoEvaluado] = {}
        resultado = actualizar_catalogo_de_grupos(
            catalogo_entrada,
            _vista_de_un_grupo_completo("fenix"),
            instante=INSTANTE_T0,
        )
        assert catalogo_entrada == {}      # entrada intacta
        assert resultado is not catalogo_entrada


# ═══════════════════════════════════════════════════════════════════
#  TareaDescubrimiento — bucle asíncrono
# ═══════════════════════════════════════════════════════════════════

class _ClienteSupervisorStub:
    """Stub de `ClienteRegistroSupervisor` para los tests del bucle."""

    def __init__(
        self, vistas_por_llamada: list[dict[str, dict[str, list[dict[str, Any]]]]],
    ) -> None:
        self._vistas = list(vistas_por_llamada)
        self.llamadas: int = 0

    async def descubrir_grupos(self) -> dict[str, dict[str, list[dict[str, Any]]]]:
        self.llamadas += 1
        if not self._vistas:
            return {}
        vista = self._vistas.pop(0) if len(self._vistas) > 1 else self._vistas[0]
        return vista

    async def aclose(self) -> None:
        return None


@pytest.mark.hito_1
@pytest.mark.asyncio
class TestTareaDescubrimiento:
    """Verifica el bucle periódico de descubrimiento."""

    async def test_arrancar_realiza_una_primera_ronda_inmediata(self) -> None:
        """No hace falta esperar la cadencia para tener el primer descubrimiento."""
        stub = _ClienteSupervisorStub(
            [_vista_de_un_grupo_completo("fenix")],
        )
        catalogo: dict[str, GrupoEvaluado] = {}
        tarea = TareaDescubrimiento(
            stub, catalogo, cadencia_segundos=3600,
        )
        try:
            await tarea.arrancar()
            assert "fenix" in catalogo
            assert stub.llamadas == 1
        finally:
            await tarea.detener()

    async def test_detener_finaliza_el_bucle_sin_error(self) -> None:
        """`detener()` cancela el bucle limpiamente."""
        stub = _ClienteSupervisorStub(
            [_vista_de_un_grupo_completo("fenix")],
        )
        catalogo: dict[str, GrupoEvaluado] = {}
        tarea = TareaDescubrimiento(
            stub, catalogo, cadencia_segundos=3600,
        )
        await tarea.arrancar()
        assert tarea.esta_corriendo()
        await tarea.detener()
        assert not tarea.esta_corriendo()

    async def test_ronda_descubrimiento_no_aborta_si_el_cliente_falla(self) -> None:
        """Un fallo HTTP en el cliente deja el catálogo intacto, no aborta."""
        # Cliente que siempre lanza HTTPError.
        class _ClienteQueFalla:
            async def descubrir_grupos(self) -> dict[str, Any]:
                raise httpx.ConnectError("registro caído")
            async def aclose(self) -> None:
                return None

        catalogo: dict[str, GrupoEvaluado] = {}
        tarea = TareaDescubrimiento(
            _ClienteQueFalla(), catalogo, cadencia_segundos=3600,
        )
        # No debe lanzar excepción aunque el cliente falle.
        await tarea.ronda_descubrimiento()
        assert catalogo == {}

    async def test_segunda_ronda_actualiza_el_mismo_catalogo_compartido(self) -> None:
        """La tarea trabaja in situ sobre el dict que se le inyecta."""
        stub = _ClienteSupervisorStub([
            _vista_de_un_grupo_completo("fenix"),
        ])
        catalogo: dict[str, GrupoEvaluado] = {}
        tarea = TareaDescubrimiento(
            stub, catalogo, cadencia_segundos=3600,
        )
        try:
            await tarea.arrancar()
            await tarea.ronda_descubrimiento()
            # El catálogo compartido sigue siendo el mismo objeto Python.
            assert "fenix" in catalogo
            assert stub.llamadas == 2
        finally:
            await tarea.detener()

    async def test_invoca_el_callback_de_fin_de_ronda(self) -> None:
        """Si se inyecta `al_terminar_ronda`, la tarea lo llama tras cada ronda."""
        stub = _ClienteSupervisorStub(
            [_vista_de_un_grupo_completo("fenix")],
        )
        catalogo: dict[str, GrupoEvaluado] = {}
        llamadas: list[int] = []
        tarea = TareaDescubrimiento(
            stub, catalogo, cadencia_segundos=3600,
            al_terminar_ronda=lambda: llamadas.append(1),
        )
        await tarea.ronda_descubrimiento()
        assert llamadas == [1]

    async def test_un_callback_que_falla_no_aborta_la_ronda(self) -> None:
        """Una excepción del callback se contiene: el catálogo se actualiza igual."""
        stub = _ClienteSupervisorStub(
            [_vista_de_un_grupo_completo("fenix")],
        )
        catalogo: dict[str, GrupoEvaluado] = {}

        def _callback_que_falla() -> None:
            raise RuntimeError("fallo simulado al refrescar el panel")

        tarea = TareaDescubrimiento(
            stub, catalogo, cadencia_segundos=3600,
            al_terminar_ronda=_callback_que_falla,
        )
        await tarea.ronda_descubrimiento()
        assert "fenix" in catalogo
