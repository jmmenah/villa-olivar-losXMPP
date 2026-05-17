"""Pruebas unitarias del descubrimiento de grupos en el registro REST.

Validan tres piezas complementarias del cliente:

1. La función pura :func:`cliente_pruebas.agrupar_descriptores_por_grupo`,
   que toma una lista plana de descriptores y la transforma en una
   lista de :class:`GrupoDescubierto`.
2. La función pura ``_aplanar_catalogo_por_rol``, que convierte la
   estructura ``{rol: [descriptor, ...]}`` que devuelve realmente
   el registro REST en una lista plana, añadiendo el campo ``rol``
   a los descriptores que no lo traen.
3. El método :meth:`ClienteCoordinador.descubrir_grupos`, que
   compone una llamada HTTP a
   ``/proyectos/{proyecto}/agentes``, aplana la respuesta y agrupa
   por ``grupo``.

Todas las pruebas son **de simulación** (nivel N1 del plan): usan
``httpx.MockTransport`` o construyen estructuras en memoria. No
requieren ningún servidor real.
"""

from __future__ import annotations

from typing import Any

import httpx
import pytest

from cliente_pruebas import (
    ClienteCoordinador,
    GrupoDescubierto,
    NOMBRE_PROYECTO_POR_DEFECTO,
    agrupar_descriptores_por_grupo,
)
from cliente_pruebas.cliente import _aplanar_catalogo_por_rol


URL_REGISTRO_FALSO = "http://registro-de-prueba.invalid:8020"

# Ruta esperada del catálogo del proyecto por defecto.
RUTA_CATALOGO_ESPERADA = f"/proyectos/{NOMBRE_PROYECTO_POR_DEFECTO}/agentes"


def _descriptor(
    id_agente: str,
    grupo: str,
    rol: str,
    url_a2a: str,
) -> dict[str, Any]:
    """Compone un descriptor con la forma que devuelve el registro."""
    descriptor = {
        "id": id_agente,
        "grupo": grupo,
        "rol": rol,
        "url_a2a": url_a2a,
        "url_agent_card": f"{url_a2a}/.well-known/agent.json",
    }
    return descriptor


# ─────────────────────────────────────────────────────────────────
#  Función pura: agrupar_descriptores_por_grupo
# ─────────────────────────────────────────────────────────────────


class TestAgrupacionPura:
    """Pruebas de la función pura, sin red."""

    def test_lista_vacia_devuelve_lista_vacia(self) -> None:
        resultado = agrupar_descriptores_por_grupo([])
        assert resultado == []

    def test_descriptores_sin_grupo_se_descartan(self) -> None:
        descriptores = [
            {"id": "a", "rol": "centralita", "url_a2a": "http://a"},
            {"id": "b", "grupo": "", "rol": "centralita", "url_a2a": "http://b"},
            _descriptor("c", "g01", "centralita", "http://10.0.0.11:8110"),
        ]
        resultado = agrupar_descriptores_por_grupo(descriptores)
        assert len(resultado) == 1
        assert resultado[0].id_grupo == "g01"

    def test_construye_un_grupo_con_centralita_y_publicos(self) -> None:
        descriptores = [
            _descriptor("c1", "g01", "centralita", "http://10.0.0.11:8110"),
            _descriptor("b1", "g01", "bomberos", "http://10.0.0.11:8120"),
            _descriptor("s1", "g01", "sanitario", "http://10.0.0.11:8130"),
        ]
        resultado = agrupar_descriptores_por_grupo(descriptores)
        assert len(resultado) == 1
        grupo = resultado[0]
        assert isinstance(grupo, GrupoDescubierto)
        assert grupo.id_grupo == "g01"
        assert grupo.url_centralita == "http://10.0.0.11:8110"
        assert grupo.publicos_por_rol == {
            "bomberos": "http://10.0.0.11:8120",
            "sanitario": "http://10.0.0.11:8130",
        }
        assert len(grupo.descriptores) == 3

    def test_grupo_sin_centralita_tiene_url_centralita_none(self) -> None:
        descriptores = [
            _descriptor("b1", "g02", "bomberos", "http://10.0.0.12:8120"),
            _descriptor("p1", "g02", "policia", "http://10.0.0.12:8140"),
        ]
        resultado = agrupar_descriptores_por_grupo(descriptores)
        assert resultado[0].url_centralita is None
        assert "centralita" not in resultado[0].publicos_por_rol

    def test_varios_grupos_se_devuelven_ordenados_alfabeticamente(self) -> None:
        descriptores = [
            _descriptor("c1", "z-tarde", "centralita", "http://10.0.0.99:8110"),
            _descriptor("c2", "a-pronto", "centralita", "http://10.0.0.10:8110"),
            _descriptor("c3", "m-medio", "centralita", "http://10.0.0.50:8110"),
        ]
        resultado = agrupar_descriptores_por_grupo(descriptores)
        ids = [g.id_grupo for g in resultado]
        assert ids == ["a-pronto", "m-medio", "z-tarde"]

    def test_descriptor_no_dict_se_ignora_silenciosamente(self) -> None:
        descriptores = [
            "string suelto",
            None,
            42,
            _descriptor("c", "g01", "centralita", "http://localhost:8110"),
        ]
        resultado = agrupar_descriptores_por_grupo(descriptores)  # type: ignore[arg-type]
        assert len(resultado) == 1
        assert resultado[0].id_grupo == "g01"


# ─────────────────────────────────────────────────────────────────
#  Función pura: _aplanar_catalogo_por_rol
# ─────────────────────────────────────────────────────────────────


class TestAplanadoCatalogoPorRol:
    """Pruebas de la adaptación al formato real del registro REST."""

    def test_catalogo_vacio_devuelve_lista_vacia(self) -> None:
        catalogo = {
            "centralita": [], "bomberos": [], "sanitario": [],
            "policia": [], "municipal": [],
        }
        assert _aplanar_catalogo_por_rol(catalogo) == []

    def test_aplana_y_anade_rol_implicito(self) -> None:
        catalogo = {
            "centralita": [
                {"id": "c1", "grupo": "g01",
                 "url_a2a": "http://10.0.0.11:8110",
                 "url_agent_card": "http://10.0.0.11:8110/.well-known/agent.json"},
            ],
            "bomberos": [
                {"id": "b1", "grupo": "g01",
                 "url_a2a": "http://10.0.0.11:8120",
                 "url_agent_card": "http://10.0.0.11:8120/.well-known/agent.json"},
            ],
        }
        descriptores = _aplanar_catalogo_por_rol(catalogo)
        assert len(descriptores) == 2
        roles = {d["rol"] for d in descriptores}
        assert roles == {"centralita", "bomberos"}

    def test_respeta_el_rol_explicito_si_ya_viene(self) -> None:
        catalogo = {
            "centralita": [
                {"id": "c1", "grupo": "g01", "rol": "centralita",
                 "url_a2a": "http://10.0.0.11:8110"},
            ],
        }
        descriptores = _aplanar_catalogo_por_rol(catalogo)
        assert descriptores[0]["rol"] == "centralita"

    def test_estructura_no_dict_devuelve_lista_vacia(self) -> None:
        assert _aplanar_catalogo_por_rol([]) == []
        assert _aplanar_catalogo_por_rol("error") == []
        assert _aplanar_catalogo_por_rol(None) == []

    def test_categorias_con_lista_invalida_se_ignoran(self) -> None:
        catalogo = {
            "centralita": "no es una lista",
            "bomberos": [
                {"id": "b1", "grupo": "g01", "url_a2a": "http://a"},
            ],
        }
        descriptores = _aplanar_catalogo_por_rol(catalogo)
        assert len(descriptores) == 1
        assert descriptores[0]["rol"] == "bomberos"


# ─────────────────────────────────────────────────────────────────
#  ClienteCoordinador.descubrir_grupos (con MockTransport)
# ─────────────────────────────────────────────────────────────────


def _catalogo(*descriptores: dict[str, Any]) -> dict[str, list[dict[str, Any]]]:
    """Compone la estructura ``{rol: [descriptor, ...]}`` del registro real."""
    estructura: dict[str, list[dict[str, Any]]] = {
        "centralita": [], "bomberos": [], "sanitario": [],
        "policia": [], "municipal": [],
    }
    for d in descriptores:
        rol = d["rol"]
        # El registro real no incluye el campo `rol` dentro del
        # descriptor (lo lleva implícito en la clave). Probamos
        # esa misma forma para garantizar que el aplanado lo
        # añade.
        copia = {k: v for k, v in d.items() if k != "rol"}
        estructura.setdefault(rol, []).append(copia)
    return estructura


def _manejador_que_devuelve(cuerpo_json: Any) -> httpx.MockTransport:
    """Crea un MockTransport que responde a la ruta esperada."""
    def manejador(peticion: httpx.Request) -> httpx.Response:
        assert peticion.url.path == RUTA_CATALOGO_ESPERADA, (
            f"El cliente debe consultar {RUTA_CATALOGO_ESPERADA}, "
            f"no {peticion.url.path}"
        )
        return httpx.Response(200, json=cuerpo_json)
    return httpx.MockTransport(manejador)


class TestDescubrirGruposHttp:
    """Pruebas del método ``descubrir_grupos`` con transporte simulado."""

    @pytest.mark.asyncio
    async def test_registro_vacio_devuelve_lista_vacia(self) -> None:
        transporte = _manejador_que_devuelve(_catalogo())
        async with httpx.AsyncClient(transport=transporte) as cliente_http:
            cliente = ClienteCoordinador(
                cliente_http=cliente_http,
                url_registro=URL_REGISTRO_FALSO,
            )
            grupos = await cliente.descubrir_grupos()
        assert grupos == []

    @pytest.mark.asyncio
    async def test_registro_con_un_grupo_devuelve_un_grupodescubierto(self) -> None:
        catalogo = _catalogo(
            _descriptor("c1", "g01", "centralita", "http://10.0.0.11:8110"),
            _descriptor("b1", "g01", "bomberos", "http://10.0.0.11:8120"),
        )
        transporte = _manejador_que_devuelve(catalogo)
        async with httpx.AsyncClient(transport=transporte) as cliente_http:
            cliente = ClienteCoordinador(
                cliente_http=cliente_http,
                url_registro=URL_REGISTRO_FALSO,
            )
            grupos = await cliente.descubrir_grupos()
        assert len(grupos) == 1
        assert grupos[0].id_grupo == "g01"
        assert grupos[0].url_centralita == "http://10.0.0.11:8110"
        assert grupos[0].publicos_por_rol == {
            "bomberos": "http://10.0.0.11:8120",
        }

    @pytest.mark.asyncio
    async def test_registro_con_varios_grupos_los_separa(self) -> None:
        catalogo = _catalogo(
            _descriptor("c1", "g01", "centralita", "http://10.0.0.11:8110"),
            _descriptor("b1", "g01", "bomberos", "http://10.0.0.11:8120"),
            _descriptor("c2", "g02", "centralita", "http://10.0.0.12:8110"),
            _descriptor("p2", "g02", "policia", "http://10.0.0.12:8140"),
        )
        transporte = _manejador_que_devuelve(catalogo)
        async with httpx.AsyncClient(transport=transporte) as cliente_http:
            cliente = ClienteCoordinador(
                cliente_http=cliente_http,
                url_registro=URL_REGISTRO_FALSO,
            )
            grupos = await cliente.descubrir_grupos()
        assert [g.id_grupo for g in grupos] == ["g01", "g02"]
        assert grupos[0].publicos_por_rol == {"bomberos": "http://10.0.0.11:8120"}
        assert grupos[1].publicos_por_rol == {"policia": "http://10.0.0.12:8140"}

    @pytest.mark.asyncio
    async def test_nombre_proyecto_personalizado_aparece_en_la_ruta(self) -> None:
        """Con `nombre_proyecto="otro"`, la consulta va a `/proyectos/otro/agentes`."""
        peticiones: list[str] = []

        def manejador(peticion: httpx.Request) -> httpx.Response:
            peticiones.append(peticion.url.path)
            return httpx.Response(200, json=_catalogo())

        transporte = httpx.MockTransport(manejador)
        async with httpx.AsyncClient(transport=transporte) as cliente_http:
            cliente = ClienteCoordinador(
                cliente_http=cliente_http,
                url_registro=URL_REGISTRO_FALSO,
                nombre_proyecto="otro-proyecto",
            )
            await cliente.descubrir_grupos()
        assert peticiones == ["/proyectos/otro-proyecto/agentes"]

    @pytest.mark.asyncio
    async def test_sin_url_de_registro_lanza_value_error(self) -> None:
        async with httpx.AsyncClient() as cliente_http:
            cliente = ClienteCoordinador(cliente_http=cliente_http)
            with pytest.raises(ValueError):
                await cliente.descubrir_grupos()

    @pytest.mark.asyncio
    async def test_propaga_errores_http_del_registro(self) -> None:
        def manejador(_: httpx.Request) -> httpx.Response:
            return httpx.Response(503, text="Service Unavailable")
        transporte = httpx.MockTransport(manejador)
        async with httpx.AsyncClient(transport=transporte) as cliente_http:
            cliente = ClienteCoordinador(
                cliente_http=cliente_http,
                url_registro=URL_REGISTRO_FALSO,
            )
            with pytest.raises(httpx.HTTPStatusError):
                await cliente.descubrir_grupos()
